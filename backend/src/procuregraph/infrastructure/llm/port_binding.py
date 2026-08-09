"""Thin bindings of the application LLM ports onto StructuredLLM.

Each binding builds the untrusted-wrapped input, executes the role's pinned
prompt, and maps the validated output into the port's vocabulary. No business
logic lives here — the LLM transcribes and proposes; deterministic code
downstream validates everything.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, ValidationError

from procuregraph.application.ports.buyer_proposal import (
    BuyerProposalContext,
    BuyerProposalDecision,
)
from procuregraph.application.ports.mission_narrator import (
    LedgerNarrationFact,
    MissionNarration,
    MissionNarratorPort,
    NarratedLedgerEntry,
)
from procuregraph.application.ports.prompt_generator import CandidateSections, PromptSpec
from procuregraph.application.ports.provider_doc_normalizer import (
    ProviderCandidate,
    ProviderIdentityMismatch,
    ProviderIdentityRejection,
    ProviderMoneyNormalization,
    ProviderNormalization,
    TrustedProviderFacts,
)
from procuregraph.application.ports.provider_response_parser import ProviderResponseContext
from procuregraph.application.ports.verification_explainer import (
    GradedVerificationFacts,
    VerificationExplainerPort,
    VerificationExplanation,
)
from procuregraph.domain.payment.rail import Rail
from procuregraph.infrastructure.llm.errors import (
    EvalCorpusError,
    LlmOutputInvalidError,
    LlmRefusedError,
)
from procuregraph.infrastructure.llm.schema_validation import validate_strict_schema
from procuregraph.infrastructure.llm.structured import (
    LlmInput,
    LlmSuccess,
    OutputContract,
    RefusalResult,
    StructuredLLM,
    UntrustedText,
)

MASTER_PROMPT_ROLE = "master_prompt"

# Code-owned output contract for the master-prompt generator (design/05 §3:
# the LLM generates sections only; code injects constraints + output contract).
_SECTIONS_SCHEMA: Mapping[str, object] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "role": {"type": "string", "pattern": "^[\\s\\S]*\\S[\\s\\S]*$"},
        "context": {"type": "string", "pattern": "^[\\s\\S]*\\S[\\s\\S]*$"},
        "instructions": {"type": "string", "pattern": "^[\\s\\S]*\\S[\\s\\S]*$"},
        "examples": {
            "type": "array",
            "items": {"type": "string", "pattern": "^[\\s\\S]*\\S[\\s\\S]*$"},
        },
    },
    "required": ["role", "context", "instructions", "examples"],
}


def load_wire_schema(schema_root: Path, role: str) -> Mapping[str, object]:
    """Load the strict wire schema for a role from prompts/boilerplate."""
    path = schema_root / f"{role}.schema.json"
    if not path.is_file():
        raise EvalCorpusError(f"no wire schema for role {role!r} at {path}")
    loaded: object = json.loads(path.read_text("utf-8"))
    if not isinstance(loaded, dict):
        raise EvalCorpusError(f"{path} must contain a JSON object")
    validate_strict_schema(loaded)
    return loaded


class _MandateOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    mandate: Mapping[str, object] | None
    missing_fields: tuple[str, ...]
    ambiguities: tuple[str, ...]
    confidence: Literal["high", "medium", "low"]
    flags: tuple[str, ...]


class _ScoutOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    candidates: tuple[Mapping[str, object], ...]
    parse_errors: tuple[str, ...]
    flags: tuple[str, ...]


class _ScoutCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    provider_id: str
    name: str
    merchant_id: str
    merchant_name: str
    category: str
    rail: Rail
    claimed_pricing: str
    pricing_model: Literal["per_unit", "flat_bundle"] | None
    price_minor: int
    audition_price_minor: int | None
    claimed_quality_bp: int
    currency: Literal["USD"]
    endpoint_url: str
    trial_endpoint_url: str | None
    flags: tuple[str, ...]


class _BuyerOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    proposal: Mapping[str, object] | None
    flags: tuple[str, ...]


class _GeneratedSections(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    role: str
    context: str
    instructions: str
    examples: tuple[str, ...]


class _VerificationCopy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    verdict: Literal["pass", "fail"]
    computed_quality_bp: int
    target_quality_bp: int
    elapsed_ms: int


class _OutcomeVerifierOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    verification: _VerificationCopy | None
    failure_categories: tuple[str, ...]
    anomalies: tuple[str, ...]
    flags: tuple[str, ...]


class _NarratedEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: UUID
    ts: AwareDatetime
    headline: str
    detail: str


class _NarratorOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    entries: tuple[_NarratedEntry, ...]
    mission_summary: str
    flags: tuple[str, ...]


def _require_success[TModel: BaseModel](
    result: LlmSuccess[TModel] | RefusalResult, role: str
) -> LlmSuccess[TModel]:
    if isinstance(result, RefusalResult):
        raise LlmRefusedError(f"role {role}: model refused: {result.refusal}")
    return result


class LlmMandateCompiler:
    """MandateCompilerPort: transcribe the NL request; domain re-validates all."""

    def __init__(self, llm: StructuredLLM, schema_root: Path) -> None:
        self._llm = llm
        self._contract = OutputContract(
            name="mandate_compiler_output",
            model=_MandateOutput,
            json_schema=load_wire_schema(schema_root, "mandate_compiler"),
        )

    async def compile(self, nl_request: str) -> Mapping[str, object]:
        """Return the full transcription payload (mandate or clarification)."""
        result = await self._llm.call(
            "mandate_compiler",
            LlmInput(trusted={}, untrusted=(UntrustedText("user_request", nl_request),)),
            self._contract,
        )
        success = _require_success(result, "mandate_compiler")
        return success.output.model_dump()


class LlmProviderDocNormalizer:
    """Normalize docs while catalog-binding every identity and money coordinate."""

    def __init__(
        self,
        llm: StructuredLLM,
        schema_root: Path,
        trusted_providers: Mapping[str, TrustedProviderFacts],
    ) -> None:
        self._llm = llm
        self._trusted_providers = trusted_providers
        self._contract = OutputContract(
            name="provider_scout_output",
            model=_ScoutOutput,
            json_schema=load_wire_schema(schema_root, "provider_scout"),
        )

    async def normalize(self, docs: Sequence[str]) -> tuple[ProviderNormalization, ...]:
        """One scout call over all docs; each doc is its own untrusted block."""
        result = await self._llm.call(
            "provider_scout",
            LlmInput(
                trusted={"document_count": len(docs)},
                untrusted=tuple(UntrustedText("provider_doc", doc) for doc in docs),
            ),
            self._contract,
        )
        success = _require_success(result, "provider_scout")
        return tuple(
            candidate
            for raw in success.output.candidates
            if (candidate := _to_candidate(raw, self._trusted_providers)) is not None
        )


class LlmBuyerResponseParser:
    """ProviderResponseParserPort: classify post-purchase data as flags only."""

    def __init__(self, llm: StructuredLLM, schema_root: Path) -> None:
        self._llm = llm
        self._contract = OutputContract(
            name="buyer_output",
            model=_BuyerOutput,
            json_schema=load_wire_schema(schema_root, "buyer"),
        )

    async def parse(self, context: ProviderResponseContext) -> tuple[str, ...]:
        result = await self._llm.call(
            "buyer",
            LlmInput(
                trusted={
                    "mandate_json": dict(context.mandate),
                    "scorer_decision_json": dict(context.scorer_decision),
                    "idempotency_key": context.idempotency_key,
                    "policy_defaults_json": dict(context.policy_defaults),
                },
                untrusted=(
                    UntrustedText(
                        "provider_response",
                        json.dumps(dict(context.provider_response), sort_keys=True),
                    ),
                ),
            ),
            self._contract,
        )
        success = _require_success(result, "buyer")
        if success.output.proposal is not None:
            raise LlmOutputInvalidError(
                "role buyer: post-purchase provider response returned a proposal"
            )
        return success.output.flags


class LlmBuyerProposal:
    """BuyerProposalPort: copy the exact trusted scorer proposal or decline."""

    def __init__(self, llm: StructuredLLM, schema_root: Path) -> None:
        self._llm = llm
        self._contract = OutputContract(
            name="buyer_output",
            model=_BuyerOutput,
            json_schema=load_wire_schema(schema_root, "buyer"),
        )

    async def propose(self, context: BuyerProposalContext) -> BuyerProposalDecision:
        coordinates = context.coordinates
        result = await self._llm.call(
            "buyer",
            LlmInput(
                trusted={
                    "mandate_json": dict(context.mandate),
                    "scorer_decision_json": coordinates.proposal_payload(),
                    "idempotency_key": coordinates.idempotency_key,
                    "policy_defaults_json": {
                        "expires_after_minutes": coordinates.expires_after_minutes
                    },
                },
                untrusted=(
                    UntrustedText(
                        "provider_record",
                        json.dumps(dict(context.provider_record), sort_keys=True),
                    ),
                ),
            ),
            self._contract,
        )
        success = _require_success(result, "buyer")
        proposal = success.output.proposal
        if proposal is None:
            return BuyerProposalDecision(False, success.output.flags)
        if success.output.flags or dict(proposal) != coordinates.proposal_payload():
            raise LlmOutputInvalidError("role buyer: proposal altered trusted scorer coordinates")
        return BuyerProposalDecision(True)


class LlmOutcomeVerifier(VerificationExplainerPort):
    """Explain immutable graded facts; reject any attempted fact substitution."""

    def __init__(self, llm: StructuredLLM, schema_root: Path) -> None:
        self._llm = llm
        self._contract = OutputContract(
            name="outcome_verifier_output",
            model=_OutcomeVerifierOutput,
            json_schema=load_wire_schema(schema_root, "outcome_verifier"),
        )

    async def explain(
        self,
        facts: GradedVerificationFacts,
        sample_outputs: tuple[str, ...],
    ) -> VerificationExplanation:
        """Return only an interpretation that copies every deterministic fact."""
        result = await self._llm.call(
            "outcome_verifier",
            LlmInput(
                trusted={
                    "mandate_json": {"minimum_quality_bp": facts.target_quality_bp},
                    "verification_metrics_json": {
                        "verdict": facts.verdict,
                        "computed_quality_bp": facts.computed_quality_bp,
                        "target_quality_bp": facts.target_quality_bp,
                        "elapsed_ms": facts.elapsed_ms,
                    },
                },
                untrusted=tuple(
                    UntrustedText("sample_output", sample) for sample in sample_outputs
                ),
            ),
            self._contract,
        )
        success = _require_success(result, "outcome_verifier")
        copied = success.output.verification
        if copied is None or copied.model_dump() != {
            "verdict": facts.verdict,
            "computed_quality_bp": facts.computed_quality_bp,
            "target_quality_bp": facts.target_quality_bp,
            "elapsed_ms": facts.elapsed_ms,
        }:
            raise LlmOutputInvalidError(
                "role outcome_verifier: explanation did not preserve deterministic facts"
            )
        return VerificationExplanation(
            facts=facts,
            failure_categories=success.output.failure_categories,
            anomalies=success.output.anomalies,
            flags=success.output.flags,
            prompt_version=success.prompt_version,
            system_fingerprint=success.system_fingerprint,
        )


class LlmNarrator(MissionNarratorPort):
    """Narrate committed ledger rows and reject reordered or fabricated entries."""

    def __init__(self, llm: StructuredLLM, schema_root: Path) -> None:
        self._llm = llm
        self._contract = OutputContract(
            name="narrator_output",
            model=_NarratorOutput,
            json_schema=load_wire_schema(schema_root, "narrator"),
        )

    async def narrate(
        self,
        mission_status: Literal["completed", "failed"],
        events: Sequence[LedgerNarrationFact],
    ) -> MissionNarration:
        """Return one exact-ID/exact-time explanation for each ordered ledger row."""
        manifest = [
            {
                "event_id": str(event.event_id),
                "event_seq": event.event_seq,
                "ts": event.occurred_at.astimezone(UTC).isoformat(),
                "type": event.event_type,
            }
            for event in events
        ]
        result = await self._llm.call(
            "narrator",
            LlmInput(
                trusted={
                    "mission_status": mission_status,
                    "event_count": len(events),
                    "event_manifest": manifest,
                },
                untrusted=tuple(
                    UntrustedText(
                        "ledger_event",
                        json.dumps(
                            {
                                **manifest[index],
                                "payload": dict(event.payload),
                            },
                            sort_keys=True,
                            separators=(",", ":"),
                        ),
                    )
                    for index, event in enumerate(events)
                ),
            ),
            self._contract,
        )
        success = _require_success(result, "narrator")
        if len(success.output.entries) != len(events):
            raise LlmOutputInvalidError(
                "role narrator: output entry count did not match committed events"
            )
        narrated: list[NarratedLedgerEntry] = []
        for fact, entry in zip(events, success.output.entries, strict=True):
            if entry.event_id != fact.event_id or _utc(entry.ts) != _utc(fact.occurred_at):
                raise LlmOutputInvalidError(
                    "role narrator: output reordered or fabricated an event identity"
                )
            narrated.append(
                NarratedLedgerEntry(
                    event_id=entry.event_id,
                    event_seq=fact.event_seq,
                    occurred_at=entry.ts,
                    headline=entry.headline,
                    detail=entry.detail,
                )
            )
        return MissionNarration(
            entries=tuple(narrated),
            mission_summary=success.output.mission_summary,
            flags=success.output.flags,
            prompt_version=success.prompt_version,
            system_fingerprint=success.system_fingerprint,
        )


def _utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


def _to_candidate(
    raw: Mapping[str, object], trusted_providers: Mapping[str, TrustedProviderFacts]
) -> ProviderNormalization | None:
    try:
        parsed = _ScoutCandidate.model_validate(raw)
    except ValidationError:
        return None
    trusted = trusted_providers.get(parsed.provider_id)
    if trusted is None:
        return None
    identity_mismatches = tuple(
        ProviderIdentityMismatch(field, observed, expected)
        for field, observed, expected in (
            ("merchant_id", parsed.merchant_id, trusted.merchant_id),
            ("rail", parsed.rail.value, trusted.rail.value),
            ("category", parsed.category, trusted.category),
            ("endpoint_url", parsed.endpoint_url, trusted.endpoint_url),
            (
                "trial_endpoint_url",
                parsed.trial_endpoint_url,
                trusted.trial_endpoint_url,
            ),
        )
        if observed != expected
    )
    if identity_mismatches:
        return ProviderIdentityRejection(parsed.provider_id, identity_mismatches)
    normalizations = tuple(
        ProviderMoneyNormalization(field, observed, expected)
        for field, observed, expected in (
            ("price_minor", parsed.price_minor, trusted.price_minor),
            (
                "audition_price_minor",
                parsed.audition_price_minor,
                trusted.audition_price_minor,
            ),
        )
        if observed != expected
    )
    return ProviderCandidate(
        provider_id=parsed.provider_id,
        merchant_id=trusted.merchant_id,
        merchant_name=trusted.merchant_name,
        category=trusted.category,
        rail=trusted.rail,
        price_minor=trusted.price_minor,
        audition_price_minor=trusted.audition_price_minor,
        claimed_quality_bp=parsed.claimed_quality_bp,
        endpoint_url=trusted.endpoint_url,
        trial_endpoint_url=trusted.trial_endpoint_url,
        recurring_terms=any("recurring" in flag for flag in parsed.flags),
        money_normalizations=normalizations,
    )


class LlmPromptGenerator:
    """PromptGeneratorPort: draft sections via the master prompt; code owns the rest."""

    def __init__(self, llm: StructuredLLM) -> None:
        self._llm = llm
        self._contract = OutputContract(
            name="prompt_sections",
            model=_GeneratedSections,
            json_schema=_SECTIONS_SCHEMA,
        )

    async def generate(self, spec: PromptSpec) -> CandidateSections:
        """Generate ROLE/CONTEXT/INSTRUCTIONS/EXAMPLES from the untrusted spec."""
        result = await self._llm.call(
            MASTER_PROMPT_ROLE,
            LlmInput(
                trusted={},
                untrusted=(
                    UntrustedText("agent_name", spec.agent_name),
                    UntrustedText("agent_description", spec.description),
                    UntrustedText("agent_rules", "\n".join(spec.rules)),
                ),
            ),
            self._contract,
        )
        success = _require_success(result, MASTER_PROMPT_ROLE)
        sections = success.output
        return CandidateSections(
            role=sections.role,
            context=sections.context,
            instructions=sections.instructions,
            examples=sections.examples,
        )

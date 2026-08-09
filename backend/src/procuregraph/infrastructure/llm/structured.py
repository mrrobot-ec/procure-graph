"""StructuredLLM: the one way any role talks to the model (design/05 §1).

Every call: strict json_schema response format, temperature 0, fixed seed,
per-role max_tokens, parallel_tool_calls false, system_fingerprint captured,
refusals surfaced as typed results, output re-validated with Pydantic, and
untrusted content wrapped in XML tags with angle brackets escaped inside the
payload (injection defense #2, research/04 §5).
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Protocol

from pydantic import BaseModel, ValidationError

from procuregraph.infrastructure.llm.client import STRUCTURED_SEED, ChatClient, ChatRequest
from procuregraph.infrastructure.llm.errors import LlmOutputInvalidError, SchemaValidationError
from procuregraph.infrastructure.llm.metrics import PromptMetrics
from procuregraph.infrastructure.llm.schema_validation import (
    validate_json_text,
    validate_strict_schema,
)

_TAG_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,63}$")

DEFAULT_MODEL = "gpt-4o-mini"
DEFAULT_SEED = STRUCTURED_SEED  # matches the offline generation seed
ROLE_MAX_OUTPUT_TOKENS: Mapping[str, int] = {
    "mandate_compiler": 900,
    "provider_scout": 1_500,
    "buyer": 900,
    "outcome_verifier": 900,
    # A complete mission narration contains one schema-locked entry per
    # committed ledger row. The demo currently closes with roughly forty rows,
    # so 1,200 tokens can truncate otherwise-valid JSON before validation.
    "narrator": 4_000,
    "master_prompt": 3_000,
}

_LOGGER = logging.getLogger(__name__)


def escape_untrusted(content: str) -> str:
    """Escape markup inside untrusted payloads so tags cannot be forged."""
    return content.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


@dataclass(frozen=True)
class UntrustedText:
    """One untrusted payload and the XML tag it must be delivered inside."""

    tag: str
    content: str

    def __post_init__(self) -> None:
        if _TAG_PATTERN.fullmatch(self.tag) is None:
            raise ValueError(f"untrusted tag must match {_TAG_PATTERN.pattern}: {self.tag!r}")

    def render(self) -> str:
        """Render the wrapped block with the payload escaped."""
        return f"<{self.tag}>\n{escape_untrusted(self.content)}\n</{self.tag}>"


@dataclass(frozen=True)
class LlmInput:
    """A call's user content: trusted code-provided context + untrusted blocks."""

    trusted: Mapping[str, object]
    untrusted: tuple[UntrustedText, ...] = ()

    def render_trusted(self) -> str:
        """Render code-derived context separately at developer privilege."""
        return "TRUSTED CONTEXT (code-provided JSON):\n" + json.dumps(
            dict(self.trusted), sort_keys=True, separators=(",", ":")
        )

    def render_untrusted(self) -> str:
        """Render only escaped XML-wrapped data for the lowest-privilege message."""
        return "\n".join(block.render() for block in self.untrusted)

    def render(self) -> str:
        """Render a diagnostic view while transport keeps privileges separate."""
        return "\n".join(part for part in (self.render_trusted(), self.render_untrusted()) if part)


@dataclass(frozen=True)
class OutputContract[TOutput: BaseModel]:
    """The strict wire schema plus the Pydantic model used to re-validate."""

    name: str
    model: type[TOutput]
    json_schema: Mapping[str, object]


@dataclass(frozen=True)
class PromptSelection:
    """The exact pinned prompt a call executes (never 'latest')."""

    name: str
    version: str
    content: str


class PromptResolver(Protocol):
    """Port: maps a role to its pinned prompt selection."""

    def resolve(self, role: str) -> PromptSelection:
        """Return the pinned prompt for the role; unknown roles raise."""
        ...


@dataclass(frozen=True)
class LlmConfig:
    """Fixed decoding parameters for every structured call."""

    model: str = DEFAULT_MODEL
    seed: int = DEFAULT_SEED
    default_max_output_tokens: int = 800
    max_output_tokens: Mapping[str, int] = field(default_factory=lambda: ROLE_MAX_OUTPUT_TOKENS)

    def max_tokens_for(self, role: str) -> int:
        return self.max_output_tokens.get(role, self.default_max_output_tokens)


@dataclass(frozen=True)
class LlmSuccess[TOutput: BaseModel]:
    """A validated structured output plus its provenance."""

    role: str
    prompt_version: str
    output: TOutput
    raw_content: str
    system_fingerprint: str | None


@dataclass(frozen=True)
class RefusalResult:
    """The model refused; typed so callers must handle it (research/04 §1.2)."""

    role: str
    prompt_version: str
    refusal: str
    system_fingerprint: str | None


class StructuredLLM:
    """Executes one role's pinned prompt under the design/05 §1 usage contract."""

    def __init__(
        self,
        client: ChatClient,
        prompts: PromptResolver,
        metrics: PromptMetrics,
        config: LlmConfig | None = None,
        monotonic: Callable[[], float] = time.perf_counter,
    ) -> None:
        self._client = client
        self._prompts = prompts
        self._metrics = metrics
        self._config = config if config is not None else LlmConfig()
        self._monotonic = monotonic

    async def call[TOutput: BaseModel](
        self,
        role: str,
        input_payload: LlmInput,
        contract: OutputContract[TOutput],
    ) -> LlmSuccess[TOutput] | RefusalResult:
        """Run one structured call; returns success or a typed refusal."""
        prompt = self._prompts.resolve(role)
        validate_strict_schema(contract.json_schema)
        request = ChatRequest(
            model=self._config.model,
            system_prompt=prompt.content,
            user_content=input_payload.render_untrusted(),
            schema_name=contract.name,
            json_schema=contract.json_schema,
            temperature=0.0,
            seed=self._config.seed,
            max_tokens=self._config.max_tokens_for(role),
            trusted_content=input_payload.render_trusted(),
            parallel_tool_calls=False,
        )
        started = self._monotonic()
        try:
            reply = await self._client.complete(request)
        except Exception:
            self._observe(prompt, "transport_error", started)
            raise
        if reply.refusal is not None:
            self._observe(prompt, "refusal", started, reply.system_fingerprint)
            return RefusalResult(
                role=role,
                prompt_version=prompt.version,
                refusal=reply.refusal,
                system_fingerprint=reply.system_fingerprint,
            )
        if reply.content is None:
            self._observe(prompt, "invalid_output", started)
            raise LlmOutputInvalidError(f"role {role}: reply had neither content nor refusal")
        try:
            validate_json_text(reply.content, contract.json_schema)
            output = contract.model.model_validate_json(reply.content)
        except (SchemaValidationError, ValidationError) as error:
            self._observe(prompt, "invalid_output", started, reply.system_fingerprint)
            raise LlmOutputInvalidError(
                f"role {role}: output failed {contract.name} re-validation"
            ) from error
        self._observe(prompt, "ok", started, reply.system_fingerprint)
        return LlmSuccess(
            role=role,
            prompt_version=prompt.version,
            output=output,
            raw_content=reply.content,
            system_fingerprint=reply.system_fingerprint,
        )

    def _observe(
        self,
        prompt: PromptSelection,
        outcome: str,
        started: float,
        system_fingerprint: str | None = None,
    ) -> None:
        self._metrics.observe(prompt.name, prompt.version, outcome, self._monotonic() - started)
        _LOGGER.info(
            "structured_llm_call prompt_name=%s prompt_version=%s outcome=%s system_fingerprint=%s",
            prompt.name,
            prompt.version,
            outcome,
            system_fingerprint,
        )

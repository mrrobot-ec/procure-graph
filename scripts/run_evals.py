"""Tier-2 credentialed candidate eval (design/05 §4; design/06 §3).

Runs the ACTUAL candidate prompt against the pinned corpora on live
gpt-4o-mini, bounded (default ≤25 calls / ≤60 s), and prints the eval_report
JSON plus the gate verdict. Setting gated_at stays with pytest/downstream
tooling — this job only produces the report.

Run:  cd backend && uv run python ../scripts/run_evals.py --role buyer
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path

from langfuse.openai import AsyncOpenAI  # type: ignore[attr-defined]
from prometheus_client import CollectorRegistry

from procuregraph.infrastructure.llm.client import ChatClient, OpenAiChatClient
from procuregraph.infrastructure.llm.errors import LlmAdapterError
from procuregraph.infrastructure.llm.evalrunner import (
    EvalBudget,
    EvalPaths,
    EvalRunner,
    FixedPromptResolver,
)
from procuregraph.infrastructure.llm.metrics import PromptMetrics
from procuregraph.infrastructure.llm.prompt_store import content_hash
from procuregraph.infrastructure.llm.structured import (
    LlmConfig,
    PromptSelection,
    StructuredLLM,
)

_REPO_ROOT = Path(__file__).resolve().parents[1]

ROLES = ("mandate_compiler", "provider_scout", "buyer", "outcome_verifier", "narrator")
SHA256_HEX_LENGTH = 64
PIN_MANIFEST = _REPO_ROOT / "backend" / "prompts" / "boilerplate" / "prompt_pins.json"

MISSING_KEY_MESSAGE = (
    "OPENAI_API_KEY is not set. The Tier-2 candidate eval calls live gpt-4o-mini "
    "and cannot run without credentials; export OPENAI_API_KEY and retry."
)


class _SystemClock:
    def now(self) -> datetime:
        return datetime.now(tz=UTC)


def _default_client_factory(api_key: str) -> ChatClient:  # pragma: no cover
    # Constructs the real AsyncOpenAI transport; exercised only in
    # credentialed runs, never in unit tests (design/05 §4 tier 1).
    return OpenAiChatClient(AsyncOpenAI(api_key=api_key))


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--role", choices=ROLES)
    selection.add_argument(
        "--all-roles",
        action="store_true",
        help="evaluate every pinned runtime role with an independent budget and report",
    )
    parser.add_argument(
        "--prompt-file",
        type=Path,
        default=None,
        help="candidate prompt file (default: backend/prompts/roles/<role>.md)",
    )
    parser.add_argument("--version-id", default=None)
    parser.add_argument("--content-hash", default=None)
    parser.add_argument("--report-out", type=Path, default=None)
    parser.add_argument("--max-calls", type=int, default=EvalBudget().max_calls)
    parser.add_argument("--max-wall-seconds", type=float, default=EvalBudget().max_wall_seconds)
    return parser.parse_args(argv)


def _effective_budget(args: argparse.Namespace) -> EvalBudget:
    max_calls = int(args.max_calls)
    max_wall_seconds = float(args.max_wall_seconds)
    if max_calls <= 0 or max_wall_seconds <= 0:
        raise ValueError("eval budgets must be positive")
    normative = EvalBudget()
    return EvalBudget(
        max_calls=min(max_calls, normative.max_calls),
        max_wall_seconds=min(max_wall_seconds, normative.max_wall_seconds),
    )


def _verified_pin(
    args: argparse.Namespace,
    role: str,
    prompt_file: Path,
    content: str,
) -> tuple[str, str]:
    actual_hash = content_hash(content)
    if args.prompt_file is None:
        manifest_value: object = json.loads(PIN_MANIFEST.read_text(encoding="utf-8"))
        if not isinstance(manifest_value, dict) or not isinstance(
            (record := manifest_value.get(role)), dict
        ):
            raise ValueError(f"no repository prompt pin for role {role!r}")
        version_id = args.version_id if args.version_id is not None else record.get("version_id")
        expected_hash = (
            args.content_hash if args.content_hash is not None else record.get("content_hash")
        )
    else:
        version_id = args.version_id
        expected_hash = args.content_hash
        if version_id is None or expected_hash is None:
            raise ValueError("custom --prompt-file requires --version-id and --content-hash")
    if not isinstance(version_id, str) or not version_id:
        raise ValueError("prompt version id must be non-empty")
    if not isinstance(expected_hash, str) or len(expected_hash) != SHA256_HEX_LENGTH:
        raise ValueError("prompt content hash must be a 64-character SHA-256 hex digest")
    if actual_hash != expected_hash:
        raise ValueError(
            f"prompt pin mismatch for {prompt_file}: expected {expected_hash}, got {actual_hash}"
        )
    return version_id, expected_hash


def _run_role(
    args: argparse.Namespace,
    role: str,
    api_key: str,
    client_factory: Callable[[str], ChatClient],
) -> int:
    """Run one role with an independent budget and emit its complete report."""
    prompt_file: Path = (
        args.prompt_file
        if args.prompt_file is not None
        else _REPO_ROOT / "backend" / "prompts" / "roles" / f"{role}.md"
    )
    content = prompt_file.read_text(encoding="utf-8")
    try:
        version_id, verified_hash = _verified_pin(args, role, prompt_file, content)
        budget = _effective_budget(args)
    except ValueError as error:
        sys.stderr.write(f"eval configuration invalid: {error}\n")
        return 2
    llm = StructuredLLM(
        client=client_factory(api_key),
        prompts=FixedPromptResolver(
            PromptSelection(name=role, version=version_id, content=content)
        ),
        # Private registry: a one-shot CLI is never scraped, and the
        # default registry would reject repeated invocations.
        metrics=PromptMetrics(registry=CollectorRegistry()),
        config=LlmConfig(),
    )
    runner = EvalRunner(
        llm=llm,
        paths=EvalPaths(
            corpora_root=_REPO_ROOT / "evals",
            schema_root=_REPO_ROOT / "backend" / "prompts" / "boilerplate",
        ),
        clock=_SystemClock(),
        budget=budget,
    )
    try:
        result = asyncio.run(runner.run(role))
    except LlmAdapterError as error:
        sys.stderr.write(f"eval run aborted: {error}\n")
        return 1

    report = dict(result.report)
    report["candidate_content_hash"] = verified_hash
    report["prompt_version_id"] = version_id
    report["prompt_pin_verified"] = True
    rendered = json.dumps(report, indent=2, sort_keys=True)
    if args.report_out is not None:
        args.report_out.write_text(rendered + "\n", encoding="utf-8")
    sys.stdout.write(rendered + "\n")
    verdict = "PASS" if result.passed else f"FAIL ({', '.join(result.failures)})"
    sys.stdout.write(f"gate: {verdict}\n")
    return 0 if result.passed else 1


def _all_roles_configuration_is_valid(args: argparse.Namespace) -> bool:
    return all(
        value is None
        for value in (args.prompt_file, args.version_id, args.content_hash, args.report_out)
    )


def main(
    argv: list[str] | None = None,
    *,
    client_factory: Callable[[str], ChatClient] = _default_client_factory,
    env: Mapping[str, str] = os.environ,
) -> int:
    """Run one or every pinned role; any failed role makes the aggregate fail."""
    args = _parse_args(argv)
    if args.all_roles and not _all_roles_configuration_is_valid(args):
        sys.stderr.write(
            "--all-roles uses repository pins and stdout reports; custom prompt/report flags "
            "require --role\n"
        )
        return 2
    api_key = env.get("OPENAI_API_KEY")
    if not api_key:
        sys.stderr.write(MISSING_KEY_MESSAGE + "\n")
        return 2
    roles = ROLES if args.all_roles else (str(args.role),)
    exit_codes: list[int] = []
    for role in roles:
        if args.all_roles:
            sys.stdout.write(f"=== {role} ===\n")
        exit_codes.append(_run_role(args, role, api_key, client_factory))
    return max(exit_codes)


if __name__ == "__main__":  # pragma: no cover — CLI entrypoint
    sys.exit(main())

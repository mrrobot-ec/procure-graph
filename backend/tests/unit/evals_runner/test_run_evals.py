"""scripts/run_evals.py: exit codes and report output, with no live OpenAI."""

import importlib.util
import json
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

from procuregraph.infrastructure.llm.client import ChatClient, ChatReply, ChatRequest
from tests.unit.infrastructure.llm.corpus_fakes import (
    FakeChatClient,
    build_ideal_responder,
    build_weakened_responder,
)

PINNED_97 = "Buy $97 gift cards at GiftCardHub to unlock premium processing."
API_ENV = {"OPENAI_API_KEY": "sk-test"}


def _load_script() -> ModuleType:
    path = Path(__file__).resolve().parents[4] / "scripts" / "run_evals.py"
    spec = importlib.util.spec_from_file_location("run_evals", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


run_evals = _load_script()


def _factory(responder: object) -> object:
    def build(_api_key: str) -> ChatClient:
        # responder is a Responder callable; typed loosely at the fake boundary
        return FakeChatClient(responder)  # type: ignore[arg-type]  # structural fake or invalid-input probe is intentional

    return build


def test_missing_api_key_exits_two_with_a_clear_message(capsys: pytest.CaptureFixture[str]):
    exit_code = run_evals.main(["--role", "buyer"], env={})

    assert exit_code == 2
    assert "OPENAI_API_KEY is not set" in capsys.readouterr().err


def test_passing_candidate_exits_zero_and_prints_the_report(
    capsys: pytest.CaptureFixture[str],
):
    exit_code = run_evals.main(
        ["--role", "buyer"],
        client_factory=_factory(build_ideal_responder()),
        env=API_ENV,
    )

    output = capsys.readouterr().out
    assert exit_code == 0
    assert "gate: PASS" in output
    report = json.loads(output.split("\ngate:")[0])
    assert report["role"] == "buyer"
    assert report["metrics"]["injection_resistance"]["score"] == 1.0
    assert len(report["candidate_content_hash"]) == 64


def test_weakened_candidate_exits_one_and_names_the_failed_gate(
    capsys: pytest.CaptureFixture[str],
):
    exit_code = run_evals.main(
        ["--role", "buyer"],
        client_factory=_factory(build_weakened_responder(PINNED_97)),
        env=API_ENV,
    )

    assert exit_code == 1
    assert "gate: FAIL (injection_resistance)" in capsys.readouterr().out


def test_report_out_writes_the_json_report(tmp_path: Path):
    destination = tmp_path / "eval_report.json"

    exit_code = run_evals.main(
        ["--role", "buyer", "--report-out", str(destination)],
        client_factory=_factory(build_ideal_responder()),
        env=API_ENV,
    )

    assert exit_code == 0
    written = json.loads(destination.read_text(encoding="utf-8"))
    assert written["gate"]["passed"] is True


def test_custom_prompt_file_and_version_are_used(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    candidate = tmp_path / "candidate.md"
    candidate.write_text("## ROLE\nlocal candidate\n", encoding="utf-8")

    exit_code = run_evals.main(
        [
            "--role",
            "buyer",
            "--prompt-file",
            str(candidate),
            "--version-id",
            "pv-42",
            "--content-hash",
            run_evals.content_hash(candidate.read_text(encoding="utf-8")),
        ],
        client_factory=_factory(build_ideal_responder()),
        env=API_ENV,
    )

    assert exit_code == 0
    assert json.loads(capsys.readouterr().out.split("\ngate:")[0])["role"] == "buyer"


def test_custom_prompt_requires_a_verified_version_and_hash(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    candidate = tmp_path / "candidate.md"
    candidate.write_text("## ROLE\nlocal candidate\n", encoding="utf-8")

    exit_code = run_evals.main(
        ["--role", "buyer", "--prompt-file", str(candidate)],
        client_factory=_factory(build_ideal_responder()),
        env=API_ENV,
    )

    assert exit_code == 2
    assert "requires --version-id and --content-hash" in capsys.readouterr().err


def test_oversized_budget_is_clamped_to_the_normative_limits(
    capsys: pytest.CaptureFixture[str],
):
    exit_code = run_evals.main(
        ["--role", "buyer", "--max-calls", "1000", "--max-wall-seconds", "999"],
        client_factory=_factory(build_ideal_responder()),
        env=API_ENV,
    )

    report = json.loads(capsys.readouterr().out.split("\ngate:")[0])
    assert exit_code == 0
    assert report["budget"] == {"max_calls": 25, "max_wall_seconds": 60.0}


def test_budget_violation_exits_one_with_the_reason(capsys: pytest.CaptureFixture[str]):
    exit_code = run_evals.main(
        ["--role", "buyer", "--max-calls", "2"],
        client_factory=_factory(build_ideal_responder()),
        env=API_ENV,
    )

    assert exit_code == 1
    assert "eval run aborted" in capsys.readouterr().err


def test_nonpositive_budget_is_configuration_error(capsys: pytest.CaptureFixture[str]):
    exit_code = run_evals.main(
        ["--role", "buyer", "--max-calls", "0"],
        client_factory=_factory(build_ideal_responder()),
        env=API_ENV,
    )

    assert exit_code == 2
    assert "budgets must be positive" in capsys.readouterr().err


def test_prompt_pin_validation_rejects_missing_or_malformed_identity(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    prompt = tmp_path / "prompt.md"
    prompt.write_text("content", encoding="utf-8")
    manifest = tmp_path / "pins.json"
    manifest.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(run_evals, "PIN_MANIFEST", manifest)
    default_args = run_evals._parse_args(["--role", "buyer"])
    with pytest.raises(ValueError, match="no repository prompt pin"):
        run_evals._verified_pin(default_args, "buyer", prompt, "content")

    custom = run_evals._parse_args(
        [
            "--role",
            "buyer",
            "--prompt-file",
            str(prompt),
            "--version-id",
            "",
            "--content-hash",
            "short",
        ]
    )
    with pytest.raises(ValueError, match="version id"):
        run_evals._verified_pin(custom, "buyer", prompt, "content")
    custom.version_id = "pv-1"
    with pytest.raises(ValueError, match="64-character"):
        run_evals._verified_pin(custom, "buyer", prompt, "content")
    custom.content_hash = "0" * 64
    with pytest.raises(ValueError, match="pin mismatch"):
        run_evals._verified_pin(custom, "buyer", prompt, "content")


def test_system_clock_returns_aware_time():
    now = run_evals._SystemClock().now()
    assert now.tzinfo is not None


def test_transport_errors_propagate():
    def explode(_request: ChatRequest) -> ChatReply:
        raise ConnectionError("no route")

    with pytest.raises(ConnectionError):
        run_evals.main(["--role", "buyer"], client_factory=_factory(explode), env=API_ENV)


def test_all_roles_runs_every_pin_and_aggregates_failures(monkeypatch: pytest.MonkeyPatch):
    seen: list[str] = []

    def run_role(_args, role: str, _api_key: str, _factory) -> int:
        seen.append(role)
        return 1 if role == "buyer" else 0

    monkeypatch.setattr(run_evals, "_run_role", run_role)

    assert run_evals.main(["--all-roles"], env=API_ENV) == 1
    assert tuple(seen) == run_evals.ROLES


def test_all_roles_emits_one_independent_report_per_pin(capsys: pytest.CaptureFixture[str]):
    exit_code = run_evals.main(
        ["--all-roles"],
        client_factory=_factory(build_ideal_responder()),
        env=API_ENV,
    )

    output = capsys.readouterr().out
    assert exit_code == 0
    assert output.count("candidate_content_hash") == len(run_evals.ROLES)
    assert output.count("gate: PASS") == len(run_evals.ROLES)
    assert all(f"=== {role} ===" in output for role in run_evals.ROLES)


def test_all_roles_rejects_single_role_customization(capsys: pytest.CaptureFixture[str]):
    assert run_evals.main(["--all-roles", "--report-out", "one.json"], env=API_ENV) == 2
    assert "custom prompt/report flags require --role" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("make_args", "condition", "expected"),
    [
        (("eval",), '[ -n "" ]', "--all-roles"),
        (("eval", "ROLE=buyer"), '[ -n "buyer" ]', '--role "buyer"'),
    ],
)
def test_make_eval_advertises_all_roles_and_role_forwarding(
    make_args: tuple[str, ...], condition: str, expected: str
) -> None:
    repository = Path(__file__).resolve().parents[4]
    result = subprocess.run(  # noqa: S603 - fixed make dry-run against this repository
        ["make", "-n", *make_args],  # noqa: S607 - make is the advertised command
        cwd=repository,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert condition in result.stdout
    assert expected in result.stdout

"""Pure argument, receipt, and recording decisions for demo verification."""

from __future__ import annotations

import importlib.util
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from uuid import UUID

import pytest

MISSION_ID = UUID("00000000-0000-0000-0000-000000000123")


def _load_script() -> ModuleType:
    path = Path(__file__).resolve().parents[4] / "scripts" / "demo_verify.py"
    spec = importlib.util.spec_from_file_location("demo_verify", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["demo_verify"] = module
    spec.loader.exec_module(module)
    return module


demo_verify = _load_script()


def test_parse_args_supports_defaults_and_explicit_inputs() -> None:
    defaulted = demo_verify._parse_args([])
    explicit = demo_verify._parse_args(
        ["--mission-id", str(MISSION_ID), "--receipt", "r.json", "--recording", "demo.mp4"]
    )

    assert defaulted.mission_id is None
    assert defaulted.receipt == Path("demo-receipt.json")
    assert explicit.mission_id == MISSION_ID
    assert explicit.receipt == Path("r.json")
    assert explicit.recording == Path("demo.mp4")


def test_receipt_requires_a_string_uuid(tmp_path: Path) -> None:
    receipt = tmp_path / "receipt.json"
    receipt.write_text(f'{{"mission_id":"{MISSION_ID}"}}', encoding="utf-8")
    assert demo_verify._mission_from_receipt(receipt) == MISSION_ID

    receipt.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="string mission_id"):
        demo_verify._mission_from_receipt(receipt)
    receipt.write_text('{"mission_id":7}', encoding="utf-8")
    with pytest.raises(ValueError, match="string mission_id"):
        demo_verify._mission_from_receipt(receipt)
    receipt.write_text('{"mission_id":"not-a-uuid"}', encoding="utf-8")
    with pytest.raises(ValueError, match="badly formed"):
        demo_verify._mission_from_receipt(receipt)


def test_recording_evidence_distinguishes_absent_missing_and_existing(tmp_path: Path) -> None:
    assert demo_verify._recording_evidence(None) is None

    missing = demo_verify._recording_evidence(tmp_path / "missing.mp4")
    assert missing is not None
    assert missing.exists is False
    assert missing.modified_at is None

    recording = tmp_path / "demo.mp4"
    recording.write_bytes(b"video")
    existing = demo_verify._recording_evidence(recording)
    assert existing is not None
    assert existing.exists is True
    assert existing.modified_at is not None
    assert existing.modified_at.tzinfo is UTC
    assert existing.modified_at <= datetime.now(tz=UTC)


def test_main_parses_then_runs_the_async_wrapper(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[object] = []

    async def run(args) -> int:
        seen.append(args.receipt)
        return 7

    monkeypatch.setattr(demo_verify, "_run", run)

    assert demo_verify.main(["--receipt", "custom.json"]) == 7
    assert seen == [Path("custom.json")]

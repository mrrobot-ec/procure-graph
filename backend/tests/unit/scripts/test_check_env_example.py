"""The typed environment inventory remains mirrored by `.env.example`."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest


def _load_script() -> ModuleType:
    path = Path(__file__).resolve().parents[4] / "scripts" / "check_env_example.py"
    spec = importlib.util.spec_from_file_location("check_env_example", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_env_example"] = module
    spec.loader.exec_module(module)
    return module


check_env = _load_script()


def test_parser_ignores_comments_and_values() -> None:
    assert check_env.parse_example_names("# note\n A = one=two\n\nB=\n") == {"A", "B"}


def test_missing_rows_keep_mode_and_rationale() -> None:
    missing = check_env.missing_variables("OPENAI_API_KEY=secret\n")

    assert all(row.name != "OPENAI_API_KEY" for row in missing)
    assert all(row.mode and row.rationale for row in missing)


def test_repository_example_covers_the_inventory() -> None:
    repository = Path(__file__).resolve().parents[4]
    example = (repository / ".env.example").read_text(encoding="utf-8")

    assert check_env.missing_variables(example) == ()
    assert {row.name for row in check_env.ENVIRONMENT_INVENTORY} == check_env.parse_example_names(
        example
    )


def test_main_reports_success_and_missing_rows(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    complete = "\n".join(f"{row.name}=" for row in check_env.ENVIRONMENT_INVENTORY)
    (tmp_path / ".env.example").write_text(complete, encoding="utf-8")
    monkeypatch.setattr(check_env, "_REPOSITORY_ROOT", tmp_path)
    assert check_env.main() == 0
    assert "inventory: ok" in capsys.readouterr().out

    (tmp_path / ".env.example").write_text("OPENAI_API_KEY=\n", encoding="utf-8")
    assert check_env.main() == 1
    assert "OPENAI_MODEL" in capsys.readouterr().err

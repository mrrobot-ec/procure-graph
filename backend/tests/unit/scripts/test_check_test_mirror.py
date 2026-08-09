"""Pure source-to-test mirror decisions and deterministic reporting."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest


def _load_script() -> ModuleType:
    path = Path(__file__).resolve().parents[4] / "scripts" / "check_test_mirror.py"
    spec = importlib.util.spec_from_file_location("check_test_mirror", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_test_mirror"] = module
    spec.loader.exec_module(module)
    return module


mirror = _load_script()


def _roots(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    source = tmp_path / "backend/src/procuregraph"
    tests = tmp_path / "backend/tests/unit"
    source.mkdir(parents=True)
    tests.mkdir(parents=True)
    monkeypatch.setattr(mirror, "_REPOSITORY_ROOT", tmp_path)
    monkeypatch.setattr(mirror, "_SOURCE_ROOT", source)
    monkeypatch.setattr(mirror, "_UNIT_ROOT", tests)
    return source, tests


def test_expected_path_and_reviewed_exclusions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    source, _tests = _roots(tmp_path, monkeypatch)
    authored = source / "domain/value.py"
    authored.parent.mkdir(parents=True)

    assert mirror._expected_test(authored).name == "test_value.py"
    assert mirror._is_excluded(source / "__init__.py")
    assert mirror._is_excluded(source / "composition.py")
    assert not mirror._is_excluded(authored)


def test_missing_tests_are_sorted_and_main_reports_both_outcomes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source, tests = _roots(tmp_path, monkeypatch)
    for relative in ("z.py", "domain/a.py", "__init__.py"):
        path = source / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")
    expected = tests / "domain/test_a.py"
    expected.parent.mkdir(parents=True)
    expected.write_text("", encoding="utf-8")

    missing = mirror._missing_tests()
    assert missing == [
        (Path("backend/src/procuregraph/z.py"), Path("backend/tests/unit/test_z.py"))
    ]
    assert mirror.main() == 1
    assert "test_z.py" in capsys.readouterr().err

    (tests / "test_z.py").write_text("", encoding="utf-8")
    assert mirror.main() == 0
    assert "mirror: ok" in capsys.readouterr().out

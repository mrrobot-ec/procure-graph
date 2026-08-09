"""Fail when an authored backend module lacks its mirrored unit-test module."""

from __future__ import annotations

import sys
from pathlib import Path

_REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
_SOURCE_ROOT = _REPOSITORY_ROOT / "backend" / "src" / "procuregraph"
_UNIT_ROOT = _REPOSITORY_ROOT / "backend" / "tests" / "unit"

# Reviewed exclusions: keep this exact list short and attach a reason to every entry.
_EXCLUDED_MODULES = {
    Path("composition.py"): "process wiring is exercised through interfaces/api/test_app.py",
    Path("infrastructure/db/schema_notes.py"): "declarative constants; migration tests own DDL",
}
_EXCLUDED_FILENAMES = {
    "__init__.py": "package markers and curated export surfaces contain no runtime behavior",
}


def _expected_test(source: Path) -> Path:
    relative = source.relative_to(_SOURCE_ROOT)
    return _UNIT_ROOT / relative.parent / f"test_{relative.name}"


def _is_excluded(source: Path) -> bool:
    relative = source.relative_to(_SOURCE_ROOT)
    return relative in _EXCLUDED_MODULES or relative.name in _EXCLUDED_FILENAMES


def _missing_tests() -> list[tuple[Path, Path]]:
    return [
        (source.relative_to(_REPOSITORY_ROOT), _expected_test(source).relative_to(_REPOSITORY_ROOT))
        for source in sorted(_SOURCE_ROOT.rglob("*.py"))
        if not _is_excluded(source) and not _expected_test(source).is_file()
    ]


def main() -> int:
    """Report every missing mirror in deterministic source-path order."""
    missing = _missing_tests()
    if not missing:
        sys.stdout.write("backend source/test mirror: ok\n")
        return 0

    lines = ["backend source/test mirror: missing unit-test modules"]
    for source, expected in missing:
        lines.append(f"  {source} -> {expected}")
    sys.stderr.write("\n".join(lines) + "\n")
    return 1


if __name__ == "__main__":  # pragma: no cover - CI invokes the entrypoint
    raise SystemExit(main())

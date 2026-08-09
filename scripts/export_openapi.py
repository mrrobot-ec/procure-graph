"""Export ProcureGraph's deterministic OpenAPI document for TypeScript generation."""

from __future__ import annotations

import json
from pathlib import Path

from procuregraph.interfaces.api.app import create_app

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = REPOSITORY_ROOT / "backend" / "openapi.json"


def export_openapi(destination: Path = DEFAULT_OUTPUT) -> Path:
    """Write the application schema with stable ordering and a trailing newline."""
    document = create_app().openapi()
    destination.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return destination


if __name__ == "__main__":
    export_openapi()

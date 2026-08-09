"""make demo-verify: the executable §5 submission manifest against the live stack.

Thin wrapper: assembles the ManifestContext from the DB-backed query adapters
and the demo receipt, then delegates to the fully unit-tested engine in
procuregraph.interfaces.cli.verify. Run:

    cd backend && uv run python ../scripts/demo_verify.py [--receipt PATH]
        [--mission-id UUID] [--recording PATH]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import cast
from uuid import UUID

from fastapi.routing import APIRoute
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from procuregraph.domain.shared.ids import MissionId
from procuregraph.infrastructure.db.queries.ledger_queries import SqlLedgerQueries
from procuregraph.infrastructure.db.queries.mission_queries import SqlMissionQueries
from procuregraph.interfaces.api.sse import router as sse_router
from procuregraph.interfaces.cli.demo import collect_events
from procuregraph.interfaces.cli.verify import (
    ManifestContext,
    RecordingEvidence,
    verify,
)

_DEFAULT_DATABASE_URL = "postgresql+psycopg://app_rw:app_rw@localhost:15432/procuregraph"
_DEFAULT_RECEIPT = "demo-receipt.json"


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Executable §5 submission manifest")
    parser.add_argument("--mission-id", type=UUID, default=None)
    parser.add_argument("--receipt", type=Path, default=Path(_DEFAULT_RECEIPT))
    parser.add_argument("--recording", type=Path, default=None)
    return parser.parse_args(argv)


def _mission_from_receipt(receipt: Path) -> UUID:
    raw: object = json.loads(receipt.read_text("utf-8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("mission_id"), str):
        raise ValueError("demo receipt must contain a string mission_id")
    return UUID(cast(str, raw["mission_id"]))


def _recording_evidence(path: Path | None) -> RecordingEvidence | None:
    if path is None:
        return None
    exists = path.is_file()
    modified = datetime.fromtimestamp(path.stat().st_mtime, tz=UTC) if exists else None
    return RecordingEvidence(path=str(path), exists=exists, modified_at=modified)


async def _run(args: argparse.Namespace) -> int:  # pragma: no cover - live DB composition
    mission_uuid = (
        args.mission_id if args.mission_id is not None else _mission_from_receipt(args.receipt)
    )
    mission_id = MissionId(mission_uuid)
    engine = create_async_engine(os.environ.get("DATABASE_URL", _DEFAULT_DATABASE_URL))
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        missions = SqlMissionQueries(sessions)
        ledger = SqlLedgerQueries(sessions)
        context = ManifestContext(
            mission=await missions.get(mission_id),
            events=await collect_events(ledger, mission_id),
            summary=await ledger.summary(mission_id),
            environ=os.environ,
            api_routes=tuple(
                route.path for route in sse_router.routes if isinstance(route, APIRoute)
            ),
            recording=_recording_evidence(args.recording),
        )
    finally:
        await engine.dispose()
    exit_code, table = verify(context)
    sys.stdout.write(table)
    return exit_code


def main(argv: list[str] | None = None) -> int:
    """Entry point; exits nonzero when any §5 row lacks evidence."""
    return asyncio.run(_run(_parse_args(argv)))


if __name__ == "__main__":  # pragma: no cover - exercised by `make demo-verify`
    raise SystemExit(main())

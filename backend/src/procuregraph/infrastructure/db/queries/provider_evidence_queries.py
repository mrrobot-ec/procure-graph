"""PostgreSQL candidate-row adapter for cross-mission audition evidence."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import cast
from uuid import UUID

from sqlalchemy import Select, and_, distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from procuregraph.application.ports.provider_evidence_queries import (
    AuditionEventProof,
    ProviderEvidenceCandidate,
    ProviderEvidenceCandidateSet,
    ProviderEvidenceProfile,
    ReusableEvidenceQuery,
    VerificationEventProof,
)
from procuregraph.domain.scoring.evidence_class import EvidenceClass
from procuregraph.domain.shared.ids import MissionId, ProviderId, TaskId
from procuregraph.domain.shared.money import Money
from procuregraph.domain.shared.quality import BasisPoints
from procuregraph.infrastructure.db.row_types import PersistenceRow
from procuregraph.infrastructure.db.tables import auditions, events, mandates, provider_offers


class SqlProviderEvidenceQueries:
    """Return persistence candidates without making reuse-policy decisions."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def candidates(
        self, query: ReusableEvidenceQuery
    ) -> tuple[ProviderEvidenceCandidateSet, ...]:
        if not query.profile.provider_ids:
            return ()
        async with self._sessions() as session:
            rows = (await session.execute(_candidate_statement(query))).mappings().all()
        return _candidate_sets(rows)


def _candidate_statement(query: ReusableEvidenceQuery) -> Select[tuple[object, ...]]:
    source_mandates = mandates.alias("source_mandates")
    audition_events = events.alias("audition_events")
    verification_events = events.alias("verification_events")
    source_provider_ids = (
        select(func.array_agg(distinct(provider_offers.c.provider_id)))
        .where(provider_offers.c.mission_id == auditions.c.mission_id)
        .correlate(auditions)
        .scalar_subquery()
    )
    statement = (
        select(
            auditions.c.id.label("audition_id"),
            auditions.c.mission_id.label("source_mission_id"),
            auditions.c.task_id.label("source_task_id"),
            auditions.c.provider_id,
            auditions.c.evidence_class,
            auditions.c.quality_bp,
            auditions.c.latency_ms,
            auditions.c.cost_minor,
            auditions.c.created_at.label("observed_at"),
            source_mandates.c.status.label("source_status"),
            source_mandates.c.compiled["objective"].astext.label("source_objective"),
            source_mandates.c.compiled["quantity"].astext.label("source_quantity"),
            source_mandates.c.deadline_seconds.label("source_deadline_seconds"),
            source_provider_ids.label("source_provider_ids"),
            audition_events.c.seq.label("source_event_seq"),
            audition_events.c.occurred_at.label("source_event_occurred_at"),
            audition_events.c.payload.label("source_event_payload"),
            verification_events.c.seq.label("verification_event_seq"),
            verification_events.c.occurred_at.label("verification_occurred_at"),
        )
        .select_from(
            auditions.join(source_mandates, source_mandates.c.id == auditions.c.mission_id)
            .outerjoin(
                audition_events,
                and_(
                    audition_events.c.mission_id == auditions.c.mission_id,
                    audition_events.c.task_id == auditions.c.task_id,
                    audition_events.c.type == "audition.completed",
                ),
            )
            .outerjoin(
                verification_events,
                and_(
                    verification_events.c.mission_id == auditions.c.mission_id,
                    verification_events.c.type == "verification.completed",
                ),
            )
        )
        .where(auditions.c.mission_id != query.target_mission_id)
        .order_by(
            auditions.c.created_at.desc(),
            audition_events.c.seq.desc(),
            auditions.c.id,
            verification_events.c.seq.desc(),
        )
    )
    # These pins only reduce rows transferred. EvidenceReusePolicy rechecks both.
    if query.source_mission_id is not None:
        statement = statement.where(auditions.c.mission_id == query.source_mission_id)
    if query.audition_ids:
        statement = statement.where(auditions.c.id.in_(query.audition_ids))
    return cast("Select[tuple[object, ...]]", statement)


@dataclass
class _CandidateSetBuilder:
    source_mission_id: MissionId
    source_status: str
    profile: ProviderEvidenceProfile
    source_provider_ids: tuple[ProviderId, ...]
    verifications: dict[int, VerificationEventProof] = field(default_factory=dict)
    auditions: list[ProviderEvidenceCandidate] = field(default_factory=list)
    audition_keys: set[tuple[UUID, int | None]] = field(default_factory=set)

    def build(self) -> ProviderEvidenceCandidateSet:
        return ProviderEvidenceCandidateSet(
            source_mission_id=self.source_mission_id,
            source_status=self.source_status,
            profile=self.profile,
            source_provider_ids=self.source_provider_ids,
            verifications=tuple(self.verifications.values()),
            auditions=tuple(self.auditions),
        )


def _candidate_sets(rows: Sequence[PersistenceRow]) -> tuple[ProviderEvidenceCandidateSet, ...]:
    builders: dict[MissionId, _CandidateSetBuilder] = {}
    for row in rows:
        source_mission_id = MissionId(cast(UUID, row["source_mission_id"]))
        builder = builders.get(source_mission_id)
        if builder is None:
            source_provider_ids = cast(Sequence[object] | None, row["source_provider_ids"])
            providers = tuple(
                sorted(
                    (ProviderId(str(item)) for item in (source_provider_ids or ())),
                    key=str,
                )
            )
            builder = _CandidateSetBuilder(
                source_mission_id=source_mission_id,
                source_status=cast(str, row["source_status"]),
                profile=ProviderEvidenceProfile(
                    objective=cast(str, row["source_objective"]),
                    quantity=int(cast(str, row["source_quantity"])),
                    deadline_seconds=cast(int, row["source_deadline_seconds"]),
                    provider_ids=providers,
                ),
                source_provider_ids=providers,
            )
            builders[source_mission_id] = builder
        verification_seq = cast(int | None, row["verification_event_seq"])
        if verification_seq is not None:
            builder.verifications.setdefault(
                verification_seq,
                VerificationEventProof(
                    verification_seq,
                    cast(datetime, row["verification_occurred_at"]),
                ),
            )
        audition_id = cast(UUID, row["audition_id"])
        source_event_seq = cast(int | None, row["source_event_seq"])
        audition_key = (audition_id, source_event_seq)
        if audition_key in builder.audition_keys:
            continue
        builder.audition_keys.add(audition_key)
        builder.auditions.append(_candidate_model(row))
    return tuple(builder.build() for builder in builders.values())


def _candidate_model(row: PersistenceRow) -> ProviderEvidenceCandidate:
    source_event_seq = cast(int | None, row["source_event_seq"])
    proof = (
        AuditionEventProof(
            source_event_seq,
            cast(datetime, row["source_event_occurred_at"]),
            cast(dict[str, object], row["source_event_payload"]),
        )
        if source_event_seq is not None
        else None
    )
    return ProviderEvidenceCandidate(
        audition_id=cast(UUID, row["audition_id"]),
        source_task_id=TaskId(cast(UUID, row["source_task_id"])),
        provider_id=ProviderId(cast(str, row["provider_id"])),
        evidence_class=EvidenceClass(cast(str, row["evidence_class"])),
        quality=BasisPoints(cast(int, row["quality_bp"])),
        latency_ms=cast(int, row["latency_ms"]),
        cost=Money(cast(int, row["cost_minor"]), "USD"),
        observed_at=cast(datetime, row["observed_at"]),
        event_proof=proof,
    )


__all__ = ["SqlProviderEvidenceQueries"]

# ADR-001: Postgres outbox + LISTEN/NOTIFY + SSE — no Redpanda/Kafka

Status: accepted · Date: 2026-08-03 · Evidence: research/06-architecture-data.md §c

## Context

The question was raised whether ProcureGraph should use Redpanda (Kafka-compatible
streaming) for its event spine. The system needs: a durable, ordered event ledger per
mission; real-time push to the browser timeline; and the outbox guarantee (events publish
iff the transaction committed).

## Decision

No broker. The append-only `events` table doubles as evidence ledger AND outbox;
`pg_notify` fires on commit; one dedicated LISTEN connection per backend process fans out
in-process to the SSE endpoint (`sse-starlette`); clients resume via `Last-Event-ID`
replaying from the table.

## Rationale

1. The locked spec explicitly forbids Kafka microservices; a broker would violate scope.
2. Scale is one process, one mission, tens-to-hundreds of events per run. Redpanda's wins
   (partitioned throughput, consumer groups, cross-service replay) solve problems we don't
   have, and add compose services, startup ordering, and live-demo failure modes.
3. Durability + total order already come free: the table is the log; `(mandate_id, seq)`
   orders it; NOTIFY-on-commit IS the outbox guarantee.
4. NOTIFY payload limit (~8000 bytes) avoided by notifying the event id only; the
   broadcaster reads the row.

## Consequences

- One fewer failure mode on demo day; judges see Postgres doing what Postgres does best.
- The `EventPublisher` port keeps this reversible: Redis pub/sub or Redpanda can replace
  the broadcaster post-hackathon without touching domain/application code.
- Known trap avoided: never one LISTEN connection per SSE client.

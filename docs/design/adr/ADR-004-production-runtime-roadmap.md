# ADR-004: Production runtime roadmap (deliberately deferred beyond the hackathon)

Status: accepted as ROADMAP · Date: 2026-08-04 · Source: production-architecture review

## Context

A production review correctly noted that "production-grade" is not Redpanda or gRPC —
it is transaction boundaries, durable worker ownership, reconciliation semantics,
tenancy/security, and operational deployment. The two financial-correctness items from
that review (atomic authorize+reserve; unknown-settlement branching) were adopted into
the BUILD (design/01 §6 rev 5, design/02). Everything below is the deliberate deferral
list: what production requires, why we are not building it this week, and when each item
becomes correct. This document exists so "how does this scale?" has a written answer.

## Deferred: process separation (single-host Compose stays for the demo)

Target shape, same codebase, one immutable image, separate process roles:
API replicas (REST/SSE/webhooks, 202-Accepted on run) · mission workers claiming
durable `mission_runs` rows via `FOR UPDATE SKIP LOCKED` with lease + heartbeat +
monotonic fencing token · outbox dispatcher (event_deliveries consumer-inbox with
UNIQUE(consumer, event_id), retries, dead-letter, periodic poll recovery) · separate
eval worker pool · OTel Collector → real metrics/alerting (unknown payments,
reconciliation age, outbox lag, stuck missions, pool exhaustion) · KMS/HSM-backed
signing (no wallet keys in API containers).

Demo posture: in-process background execution + per-mission advisory lock is the
single-flight guard. Known limitation, stated honestly: advisory locks are
session-scoped and vanish with the session — acceptable for one demo host, not an
ownership mechanism for a fleet; lease + fencing replaces it in production.

## Deferred: platform hardening

Tenancy (organizations/users/memberships, `org_id` on every owned aggregate,
tenant-scoped uniqueness, optional RLS) · OIDC/JWT + RBAC + separation of duties;
`approval_decisions` referencing real user identities · SSRF-safe provider egress
(allowlisted destinations, DNS/IP validation, redirect + response-size limits, blocked
metadata/private ranges) · version-aware workflow deployment (paused missions resume on
their original compiled graph; we ship fail-loud version pinning only) · managed
multi-AZ Postgres, PITR, restore drills, expand/contract migrations · externally
anchored ledger roots (Monad anchoring remains rejected as a demo gimmick; as a
production tamper-evidence feature it is legitimate) · load/chaos/process-kill/
failover/webhook-replay/restore test suites beyond the 100% branch gate · container
hardening (multi-stage non-root images with pinned digests land in Task 0.1; read-only
FS, dropped capabilities, resource limits, SBOM, secret mounts are production work).

## Redpanda / gRPC adoption triggers (they are complements, not alternatives)

Redpanda goes BEHIND the Postgres outbox (never dual-write; Postgres stays
authoritative; partition by mission_id) only when: multiple independently deployed
consumers need every event, long-retention replay is required, analytics/reputation/
integrations scale independently, outbox polling threatens the OLTP SLO, or
multi-region distribution arrives. A single broker in Compose is not resilience
(production guidance: ≥3 dedicated brokers, TLS/SASL).

gRPC appears only after a real service split (candidate seams: provider intelligence/
scoring, outcome verification, signing service, shared rail gateway). Browser, Rain,
and x402 stay HTTP. Policy + budget reservation + financial journal are NEVER split
across gRPC services — that is the transaction boundary that makes the product safe.

## Round-10 additions to the deferral list (single-host fixes went into the build)

Adopted into the BUILD from the round-10 review: claim-then-act rail operations with
persisted signed payloads, business-ID-derived idempotency keys, no-blind-retry payment
nodes, settled→confirm_settlement topology fix, transactional webhook inbox, API
idempotency fingerprint semantics, global lock order. Remaining fleet machinery stays
deferred: `mission_runs` with lease/heartbeat/fencing tokens, `event_deliveries`
consumer inbox + DLQ, `eval_jobs` lease/fence, rail-operation leases for competing
workers, multi-replica kill-test matrix (lease-expiry fencing, stale-worker writes,
multi-replica x402 identifier races), single signing/nonce-allocation service for a
shared facilitator wallet, single-job migration deployment for replica fleets.

## The honest claim (verbatim, for docs and pitch Q&A)

> ProcureGraph is a **financially safe single-host architecture with explicit
> production multi-worker design.** It is not yet a fully idempotent, crash-safe,
> multi-worker production system — that is this ADR, with named triggers.

## Consequences

The hackathon build stays a modular monolith on Compose with the correctness fixes in
the build path. Every deferral above has a named trigger, so scaling conversations are
roadmap readings, not redesigns.

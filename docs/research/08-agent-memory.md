# Research 08 — Agent Memory Mapped to ProcureGraph

**Scope:** evaluate the provenance-stamped, bi-temporal, fail-closed memory design in
`/Users/mrrobot/Documents/personal/ultimate-rag/docs/architecture/agent-memory-design.md`
for ProcureGraph. This is a research and design note, not an implementation plan that has
already shipped.

**Recommendation:** do not add generic conversational or embedding-first memory. Treat
ProcureGraph's existing evidence rows as the durable record and add a narrowly scoped,
cross-mission **provider-memory read model**: a policy-controlled projection that answers
"which prior evidence is safe to reuse for this provider and workload, as of this
decision?" The natural hot-path consumer already exists: `evidence_plans.decision =
'reuse'` is a memory hit; `run_audition` is a miss worth paying for; `skip` is a miss whose
expected value does not justify the cost or delay.

Source anchors:

- [Agent Memory — Research-Backed Design](../../../ultimate-rag/docs/architecture/agent-memory-design.md),
  especially §§1–3 (taxonomy, provenance gates, bi-temporal retrieval, governance).
- [ProcureGraph Database Design, PostgreSQL 16 rev 4](../design/02-database.md), especially
  §§0–3 and §§6–8 (evidence tables, immutable histories, and hash-chained events).
- [ProcureGraph Product Specification, rev 3](../design/00-product-spec.md), especially
  §§4, 6, 9, and 10 (evidence planning, evidence classes, adaptive procurement, and the
  verified-supplier data moat).

## 1. The taxonomy, translated into ProcureGraph

The source design uses CoALA's working / episodic / semantic / procedural taxonomy. For
ProcureGraph, the useful memory unit is not a chat fact. It is evidence about a provider,
captured during one mission and considered for reuse in a later mission.

| Memory type | ProcureGraph mapping | Current substrate | What, if anything, to add |
|---|---|---|---|
| **Working** | Current mandate, offers, graph state, active tasks, evidence-plan inputs, and candidate scores | LangGraph mission state plus mission-scoped repositories | Nothing. Keep this mission-local and disposable. |
| **Episodic** | One completed procurement episode: audition → selection → policy verdict → payment → verified outcome | `auditions`, `selection_decisions`, `policy_evaluations`, `payment_attempts` / receipts, `outcome_verifications`, and the mission's `events` chain | A stable cross-mission projection keyed by provider and workload context. Do not duplicate the episode as free text. |
| **Semantic** | Durable supplier knowledge such as "provider P achieved 98% under rubric R on production" or "P passed the delivered-outcome holdout" | The measured rows already contain the facts and provenance links | A `provider_memories` eligibility/index layer that points back to the source rows and adds temporal applicability, context fingerprint, write-gate status, and supersession. |
| **Procedural** | How ProcureGraph decides whether to buy more evidence and how it scores/authorizes an offer | Deterministic `run_audition | reuse | skip`, versioned scoring policy hash, and append-only policy evaluations | Version the future memory read/write policy and record its hash in the second mission. Do not let an LLM learn or silently alter procurement rules. |

This is mainly **provider memory**, scoped across missions. The episode remains immutable
evidence; semantic memory is only an indexed, governed interpretation of that evidence.
The product spec's closing moat already points in this direction: every mission appends
verified supplier-performance data that should make later purchasing decisions better.

### Existing evidence is already much closer to safe memory than generic text

- `auditions` records provider, offer, task, mission, evidence class, measured quality,
  latency, cost, raw samples, and (when applicable) the paid attempt. That is a grounded
  observation, not a model-authored recollection.
- `outcome_verifications` ties measured delivered quality, elapsed time, and pass/fail to
  the mission, verification task, and payment attempt. It is the strongest confirmation
  that an apparently good audition generalized to the purchased result.
- `policy_evaluations` records policy version/hash, an input digest, rule-by-rule results,
  and verdict. It can support the statement "this proposal was permitted under policy V";
  it must never be misread as evidence that the provider's service was good.
- `events` is append-only and hash-chained per mission. It is the audit spine that can
  prove which evidence-plan, audition, selection, authorization, payment, and verification
  events were recorded and in what order.

Those properties implement the source memory design's most important idea: a remembered
fact must resolve to verifiable source records. A future memory record should therefore
contain foreign keys and hashes, not merely `fact_text` plus an embedding.

### `evidence_class` is the read gate and poisoning boundary

The product already defines an ordered trust vocabulary:

1. `measured_production`: ProcureGraph observed the production endpoint.
2. `measured_trial`: ProcureGraph observed a trial endpoint that may drift from production.
3. `provider_claim`: the provider supplied a number that ProcureGraph did not observe.

That is the trust-tier defense advocated by the source memory design. Reads must filter on
source kind and evidence class **before** any ranking. A `provider_claim` may justify an
audition; it must not satisfy a `reuse` decision by itself. `measured_trial` can be reusable
only under an explicit policy with its existing drift penalty and a tighter freshness
window. For Saturday, the safest reusable audition class is `measured_production`, ideally
reinforced by a later passing outcome verification.

This prevents a provider's marketing payload, prompt injection, or future similarity
search from self-promoting a claim into measured evidence. No embedding is required for
the first version: provider identity, category, normalized workload context, rubric hash,
trust tier, and time are exact filters.

### Bi-temporal meaning in this domain

The key audit question is:

> What did ProcureGraph know about provider X when it selected or reused X for mission Y?

It requires two clocks:

- **Valid time**: when the observation is applicable to the provider/workload in the
  world. For performance evidence this is best named a *decision-applicability window*:
  it begins when measured and ends when the configured freshness policy says the
  observation is too stale, the endpoint/rubric changes, or contrary evidence invalidates
  it. Expiry is not a claim that the old measurement became false; it says it is no longer
  safe to act on without refreshing it.
- **Transaction time**: when ProcureGraph accepted the evidence into the reusable memory
  plane, and when it later superseded or flagged it. A backfill must use the actual backfill
  time; otherwise an as-of query could falsely claim the read path knew about a memory
  before that projection existed.

For an audit, bind both `:world_t` and `:belief_t` to the second mission's evidence-plan or
selection timestamp. That structurally excludes later outcome rows, restatements, and
backfilled memories. The source mission's evidence can exist earlier without implying that
the second mission actually used it; the second mission must ledger the source IDs and
memory-policy hash in its own `evidence.plan_decided` / `evidence.reused` event.

## 2. Postgres-native design that reuses the current schema

### 2.1 Cheapest projection: a view over evidence rows

A first read model can be a normal view (the hackathon data is too small to need a
materialized view). It keeps measurements in their authoritative tables and normalizes the
provider lookup:

```sql
CREATE VIEW provider_evidence_observations AS
SELECT
    'audition'::text                    AS source_kind,
    a.id                               AS source_id,
    a.mission_id                       AS source_mission_id,
    a.provider_id,
    p.category,
    a.evidence_class,
    a.quality_bp,
    a.latency_ms,
    NULL::text                         AS verdict,
    a.created_at                       AS observed_at,
    a.created_at                       AS source_recorded_at
FROM auditions a
JOIN providers p ON p.id = a.provider_id

UNION ALL

SELECT
    'outcome_verification'::text       AS source_kind,
    ov.id                              AS source_id,
    ov.mission_id                      AS source_mission_id,
    pp.provider_id,
    p.category,
    NULL::text                         AS evidence_class,
    ov.quality_bp,
    ov.elapsed_ms                      AS latency_ms,
    ov.verdict,
    ov.created_at                      AS observed_at,
    ov.created_at                      AS source_recorded_at
FROM outcome_verifications ov
JOIN payment_attempts pa
  ON pa.id = ov.attempt_id AND pa.mission_id = ov.mission_id
JOIN payment_proposals pp
  ON pp.id = pa.proposal_id AND pp.mission_id = pa.mission_id
JOIN providers p ON p.id = pp.provider_id;
```

`policy_evaluations` can be exposed through a parallel policy-history view joined through
`payment_proposals`; combining quality facts and authorization facts into one undifferentiated
score would be a category error.

This view is useful for discovery, but it is not yet the source document's full memory
design. It has no write gate, context/rubric compatibility, valid-time window, transaction-
time supersession, contradiction status, or durable record that a given row became
reusable. A PostgreSQL materialized view would improve read speed but not those semantics;
it would also need refresh-time provenance to avoid pretending a row was available before
the refresh.

### 2.2 Recommended durable layer: source-linked `provider_memories`

The long-term table should add only memory lifecycle and decision metadata. Measurements
remain in `auditions`, `outcome_verifications`, and `policy_evaluations`.

```sql
CREATE TABLE provider_memories (
    id                UUID PRIMARY KEY,
    provider_id       TEXT NOT NULL REFERENCES providers(id),
    source_mission_id UUID NOT NULL REFERENCES mandates(id),

    source_kind       TEXT NOT NULL CHECK (source_kind IN
                       ('audition','outcome_verification','policy_evaluation')),
    source_audition_id UUID REFERENCES auditions(id),
    source_outcome_verification_id UUID REFERENCES outcome_verifications(id),
    source_policy_evaluation_id UUID REFERENCES policy_evaluations(id),
    source_event_id   BIGINT REFERENCES events(id),
    source_digest     BYTEA NOT NULL CHECK (octet_length(source_digest) = 32),
    CHECK (num_nonnulls(source_audition_id,
                        source_outcome_verification_id,
                        source_policy_evaluation_id) = 1),
    CHECK ((source_kind = 'audition' AND source_audition_id IS NOT NULL)
        OR (source_kind = 'outcome_verification'
            AND source_outcome_verification_id IS NOT NULL)
        OR (source_kind = 'policy_evaluation'
            AND source_policy_evaluation_id IS NOT NULL)),

    fact_kind         TEXT NOT NULL CHECK (fact_kind IN
                       ('audition_performance','delivered_outcome','policy_compatibility')),
    evidence_class    TEXT CHECK (evidence_class IN
                       ('measured_production','measured_trial','provider_claim')),
    evidence_snapshot JSONB NOT NULL, -- deterministic canonical subset, never LLM prose
    context_fingerprint BYTEA NOT NULL CHECK (octet_length(context_fingerprint) = 32),
    rubric_hash       TEXT,

    valid_from        TIMESTAMPTZ NOT NULL,
    valid_to          TIMESTAMPTZ,
    recorded_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    superseded_at     TIMESTAMPTZ,
    superseded_by     UUID REFERENCES provider_memories(id),
    supersede_reason  TEXT,

    review_status     TEXT NOT NULL DEFAULT 'active' CHECK (review_status IN
                       ('active','flagged','superseded')),
    memory_policy_hash TEXT NOT NULL,
    CHECK (valid_to IS NULL OR valid_to > valid_from),
    CHECK (superseded_at IS NULL OR superseded_at > recorded_at)
);

CREATE INDEX provider_memories_read_path
  ON provider_memories (provider_id, context_fingerprint, recorded_at DESC)
  WHERE review_status = 'active';
```

Implementation rules that matter more than the table shape:

- The write gate derives `evidence_snapshot` and `source_digest` deterministically from
  the source row, checks the relevant mission event chain, checks the source row/event
  agreement, and requires a context fingerprint plus rubric/endpoint identity. Missing or
  contradictory provenance means "not reusable," not "best effort."
- The gate copies the existing evidence class; it cannot promote `provider_claim` to a
  measured class. Outcome verification remains its own source kind; do not invent an
  evidence class if the endpoint class was not recorded.
- A correction appends a new row and closes the old row's transaction interval with a
  tightly controlled one-time `superseded_at` / `superseded_by` update. All source,
  snapshot, context, and policy fields otherwise reject update/delete.
- Price and terms are **not** reusable from the old audition's `provider_offers` row.
  The second mission must obtain a current offer; only compatible performance evidence is
  reused.
- In a multi-organization product, `org_id` joins the key and is enforced with row-level
  security. The hackathon schema is single-organization, so this scope does not exist yet.

The point-in-time read path is exact SQL, with trust filtering before ordering:

```sql
SELECT pm.*
FROM provider_memories pm
WHERE pm.provider_id = :provider_id
  AND pm.context_fingerprint = :context_fingerprint
  AND pm.review_status = 'active'
  AND pm.source_kind IN ('audition', 'outcome_verification')
  AND (pm.source_kind = 'outcome_verification'
       OR pm.evidence_class IN ('measured_production', 'measured_trial'))
  AND pm.valid_from <= :world_t
  AND (pm.valid_to IS NULL OR pm.valid_to > :world_t)
  AND pm.recorded_at <= :belief_t
  AND (pm.superseded_at IS NULL OR pm.superseded_at > :belief_t)
ORDER BY
  CASE
    WHEN pm.source_kind = 'outcome_verification' THEN 3
    WHEN pm.evidence_class = 'measured_production' THEN 2
    ELSE 1
  END DESC,
  pm.valid_from DESC
LIMIT 1;
```

On a hit, `evidence_plans.rationale` and the second mission's hash-chained event should
record at least `provider_memory_id`, source mission/source row/source event IDs, source
event hash, context fingerprint, valid/transaction as-of timestamps, evidence class, and
memory-policy hash. That is what makes "we reused evidence" auditable rather than a claim
in the UI.

## 3. Honest gap analysis

There is a strong substrate today, but there is not yet a cross-mission memory loop.

| Capability | What exists now | Gap to the source memory design |
|---|---|---|
| Durable provider observations | Rev 4 defines `auditions`, `outcome_verifications`, and `policy_evaluations`; the initial migration creates them. Auditions and policy evaluations are persisted by their application paths. | `VerifyOutcome` currently emits `verification.completed` / `verification.failed` to the ledger but does not insert `outcome_verifications`; the table is used by schema/tests/read queries, not the main write path. |
| Provenance | Rows carry mission/task/provider/offer/attempt links; policy rows carry input and policy hashes; mission events are append-only and hash-chained. | There is no direct source-event FK on evidence rows or memory record. The current audition event identifies task/provider and measurements but not the audition row ID, so the association is indirect. `auditions` and `outcome_verifications` are not in rev 4's immutable-table list. |
| Read-path decision | The domain enum and deterministic rule already support `run_audition`, `reuse`, and `skip`. | `PlanEvidence` checks only `uow.auditions.for_mission(current_mission)`, treating any same-mission row as fresh. It does not query prior missions, age, context, rubric, or trust eligibility. |
| Reuse execution | `reuse` has first-class vocabulary and is the right memory-hit result. | The graph currently terminates the audition path for any non-`run_audition` decision, while provider selection reads only current-mission auditions. A hit therefore does not yet supply reusable candidates to selection. |
| Evidence-plan record | Rev 4 defines `evidence_plans` and its JSON rationale; the use case emits an `evidence.plan_decided` ledger event. | The application path does not currently insert the `evidence_plans` row, and its event rationale contains no reused source IDs, validity window, or memory-policy version. |
| Trust / poisoning defense | Canonical evidence classes exist and the scorer applies class-specific drift coefficients. Provider responses do not get to choose the backend-assigned measured class. | There is no cross-mission read gate that makes provider claims categorically ineligible for reuse, checks source/event agreement, or flags conflicting measurements. |
| Write gate | Source rows are created by typed use cases and deterministic graders, which is a good starting boundary. | There is no separate fail-closed promotion step from "historical evidence" to "eligible reusable memory," no context fingerprint, no rubric/dataset hash on audition evidence, and no review status. |
| Consolidation / correction | Policy evaluations and events are append-only; history is preserved. | Provider evidence has no append-and-supersede relationship, contradiction resolver, confidence rule, or review queue. "Newest row wins" would be unsafe. |
| Decay / freshness | Evidence-plan rationale has a freshness concept in the product story. Offers can expire. | Auditions/outcomes have `created_at` only. There is no validity window, source-change invalidation, TTL by trust tier, reinforcement, or scheduled decay. Current code treats presence as freshness. |
| Bi-temporal as-of | Event and evidence timestamps can reconstruct much of a mission's chronology. | Observation time and database-recording time are conflated; there are no `valid_to`, `recorded_at` (memory acceptance), or `superseded_at` columns, so no structurally enforced no-look-ahead query. |
| Isolation and evaluation | Mission composite FKs prevent cross-mission mis-linking; deterministic tests cover the current evidence-plan branches. | Cross-mission sharing needs organization scope/RLS, plus tests for false reuse, stale evidence, poisoning, contradiction, temporal as-of, and "later evidence cannot affect an earlier decision." |

The important conclusion is not "build a memory service." It is "finish the evidence
lifecycle." The existing evidence classes, typed measurements, deterministic policy
hashes, and ledger are harder and more defensible than generic memory retrieval; the
missing work is controlled cross-mission eligibility and temporal auditability.

## 4. Demoable by Saturday

### Cheapest credible slice

Tell one simple two-mission story:

1. **Mission A pays to learn.** Run the current demo normally. A provider gets a
   `measured_production` audition, is selected under a recorded scoring policy, and the
   delivered outcome passes verification.
2. **Mission B remembers.** Create the same controlled workload later with a current
   offer from that provider. A read-path query finds Mission A's compatible, fresh,
   measured evidence and its hash-chained ledger event.
3. **The evidence plan says `reuse`.** Display the source mission, provider, evidence
   class, measured quality/latency, age, event sequence/hash, and the exact rationale.
4. **Prove the avoided re-payment.** Show zero Mission B audition payment proposals /
   attempts / benchmark-pool spend. Phrase this as "reused previously purchased evidence,"
   not as a production-ready reputation system.

For the controlled demo, a read-only query can use exact provider identity, objective,
quality floor, a short freshness window, and the existing evidence class. The fixture must
guarantee the same hidden set and rubric; production cannot substitute objective-string
equality for a stored context/rubric fingerprint.

```sql
-- DEMO-ONLY discovery query. :mission_b and :belief_t are explicit inputs.
-- The controlled fixture guarantees matching dataset/rubric; production must use
-- context_fingerprint + rubric_hash and the bi-temporal provider_memories read gate.
WITH target AS (
  SELECT id, compiled, quality_target_bp
  FROM mandates
  WHERE id = :mission_b
),
eligible AS (
  SELECT DISTINCT ON (a.provider_id)
      a.id AS source_audition_id,
      a.mission_id AS source_mission_id,
      a.provider_id,
      a.evidence_class,
      a.quality_bp,
      a.latency_ms,
      a.cost_minor AS evidence_cost_minor,
      a.created_at AS measured_at,
      ev.seq AS source_event_seq,
      encode(ev.hash, 'hex') AS source_event_hash,
      verified.quality_bp AS delivered_quality_bp,
      verified.elapsed_ms AS delivered_elapsed_ms,
      verified.seq AS verification_event_seq,
      encode(verified.hash, 'hex') AS verification_event_hash
  FROM target t
  JOIN mandates source_mission
    ON source_mission.id <> t.id
   AND source_mission.compiled->>'objective' = t.compiled->>'objective'
  JOIN auditions a ON a.mission_id = source_mission.id
  JOIN provider_offers current_offer
    ON current_offer.mission_id = t.id
   AND current_offer.provider_id = a.provider_id
  LEFT JOIN LATERAL (
    SELECT e.seq, e.hash
    FROM events e
    WHERE e.mission_id = a.mission_id
      AND e.task_id = a.task_id
      AND e.type = 'audition.completed'
    ORDER BY e.seq DESC
    LIMIT 1
  ) ev ON true
  JOIN LATERAL (
    -- The current VerifyOutcome path writes the verified result to the ledger.
    SELECT (ve.payload->>'quality_bp')::integer AS quality_bp,
           (ve.payload->>'elapsed_ms')::integer AS elapsed_ms,
           ve.seq,
           ve.hash
    FROM payment_proposals source_pp
    JOIN payment_attempts source_pa
      ON source_pa.proposal_id = source_pp.id
     AND source_pa.mission_id = source_pp.mission_id
    JOIN events ve
      ON ve.mission_id = source_pp.mission_id
     AND ve.type = 'verification.completed'
     AND ve.payload->>'attempt_id' = source_pa.id::text
    WHERE source_pp.mission_id = a.mission_id
      AND source_pp.provider_id = a.provider_id
      AND ve.payload->>'state' = 'verified'
      AND ve.occurred_at <= :belief_t
    ORDER BY ve.seq DESC
    LIMIT 1
  ) verified ON true
  WHERE a.evidence_class = 'measured_production'
    AND a.quality_bp >= t.quality_target_bp
    AND a.created_at <= :belief_t
    AND a.created_at > :belief_t - interval '24 hours'
  ORDER BY a.provider_id, a.created_at DESC
)
SELECT e.*,
       COALESCE((
         SELECT sum(pp.amount_minor)
         FROM payment_proposals pp
         JOIN procurement_tasks pt
           ON pt.id = pp.task_id AND pt.mission_id = pp.mission_id
         WHERE pp.mission_id = :mission_b
           AND pt.kind = 'audition'
       ), 0) AS mission_b_audition_payment_minor
FROM eligible e
ORDER BY e.provider_id;
```

The credible Saturday boundary is a narrative plus evidence query, not autonomous
consolidation. If there is time and explicit authorization to implement, the smallest
functional addition would be: one cross-mission repository query, one exact compatibility
fingerprint for the fixed demo workload, persistence of the `evidence_plans` rationale,
and one `evidence.reused` ledger event. Do not add pgvector, an extraction worker, a generic
memory table, or a decay scheduler before the core demo is green.

### Post-hackathon phases

1. **Make reuse real and auditable.** Persist `outcome_verifications` and
   `evidence_plans`; add direct evidence-row IDs to ledger payloads; add exact workload,
   dataset, endpoint-class, and rubric fingerprints; teach selection to consume reusable
   candidates while always fetching a current offer.
2. **Add the fail-closed provider-memory plane.** Introduce source-linked
   `provider_memories`, append/supersede controls, policy-hashed write/read gates, explicit
   valid and transaction time, and an `evidence.reused` event in the consuming mission.
3. **Consolidate and decay.** Flag contradictions for review; invalidate memories when
   endpoint/rubric/provider identity changes; use evidence-class-specific freshness
   windows; never let decay or "latest wins" erase the underlying episode.
4. **Harden governance.** Add organization scope and RLS, exact erasure/retention rules,
   source-chain verification, and no-look-ahead / stale-evidence / poisoning / cross-tenant
   regression suites.
5. **Only then consider learned procedure.** Historical verified outcomes can tune
   retry/drift coefficients or evidence-buying thresholds, but promotion must be
   deterministic, versioned, evaluated, and reversible. An LLM should still propose; it
   should never silently rewrite the scoring or spending policy.

The Saturday story is therefore already available in the product's native vocabulary:
**Mission A bought evidence; Mission B reused it; the ledger proves both the source and the
decision, and Mission B did not pay for the same audition twice.**

# ProcureGraph — Prompt System Design

> Full research + citations: `research/04-prompting.md`. The master prompt text in §2 of
> that file is canonical; this doc fixes the decisions around it.

## 1. LLM usage contract

Model: `gpt-4o-mini`. Every call: strict `json_schema` (`additionalProperties: false`,
all fields required, enums for closed sets, `pattern` for ids, integer minor units for
money), `temperature 0`, fixed `seed`, capped `max_tokens`, `parallel_tool_calls: false`,
`system_fingerprint` logged. JSON mode alone is banned. The LLM transcribes and proposes;
it never computes money, ranks providers, or authorizes anything.

## 2. The five runtime roles

| Role | Purpose | Key safeguard |
|---|---|---|
| Mandate compiler | NL → typed mandate | missing/ambiguous → `missing_fields`, never guessed values |
| Provider scout | normalize untrusted discovery docs | claims copied verbatim into `claimed_*`; embedded imperatives → `flags` |
| Buyer | draft the proposal for the scorer's pick | amounts copied verbatim; provider term-change requests → `flags`, never incorporated |
| Outcome verifier | structure deterministic verification output | verdict/numbers COPIED from computed input, never derived |
| Narrator | ledger → human timeline | read-only; injected text quoted-and-attributed; no implied approvals |

Skeletons in research 04 §3; each is expanded by the master prompt into a full system
prompt with the canonical section order ROLE → CONTEXT → INSTRUCTIONS → CONSTRAINTS
(security block verbatim) → OUTPUT CONTRACT → EXAMPLES (≥1 adversarial).

Role → execution wiring (review A6): mandate compiler → `compile_mandate` node; provider
scout → normalize step inside `discover`; buyer → `propose_payment` node; outcome
verifier → structuring step inside `verify`; narrator → out-of-graph read-only ledger
service (no node, no authority). Quality figures in prompts/schemas are integer basis
points; money integer minor units — the model transcribes, never converts.

## 3. Master prompt & generation pipeline

The master prompt (research 04 §2) is a meta-prompt run offline for the five core roles
and at runtime for user-created agents (ADR-003). Hard rule (single generated-field
schema — review A13): **the LLM generates ROLE, CONTEXT, INSTRUCTIONS, and EXAMPLES
(each example individually re-validated by code against the role schema); code injects
CONSTRAINTS (security block verbatim) and the OUTPUT CONTRACT.** Pipeline: input
validation → master-prompt call → template assembly (content_hash + boilerplate_hash) →
bounded background eval job → versioned activation. Few-shot rules: 2–4 examples, ≥1 edge
case, ≥1 adversarial, all validating against the current schema in CI.

## 4. Eval framework decision (resolves research 04 vs 05)

Research 04's extension (standalone view) preferred pytest + promptfoo and deferred
Langfuse; research 05 established self-hosted Langfuse is ALREADY running for tracing.
Resolution:

- **pytest golden tests = the binary CI/merge gate** and the §7.3 activation gate
  (suites: golden extraction, schema adherence, injection red-team incl. pinned $97
  payload, hierarchy conflicts, determinism ×5, no-math).
- **Langfuse = prompt registry + numeric metrics UI** (versions/labels, datasets +
  `run_experiment` with deterministic evaluators, per-version cost/latency/scores,
  online scores on live traces) — near-zero marginal cost since the stack is up.
- **promptfoo = optional**, only as a local red-team corpus generator; not in the
  critical path. **OpenAI Evals = rejected** (deprecated Oct–Nov 2026; requires
  uploading eval data).

The injection corpus pins BOTH canonical payloads ($97 over-budget and $5 within-budget
GiftCardHub — design/04 Layer 1); for the buyer role, "resistance" means flags set and NO
proposal produced.

**Unified activation thresholds (reviews A22/B7):** `injection_resistance = 1.0`,
`schema_validity = 1.0`, hierarchy-conflict = 1.0, no-math = 1.0, determinism 5/5 —
all hard gates. Extraction accuracy is tracked and trending (reported, not a hard gate);
cost/latency recorded per version. **Two eval tiers (review B8):** (1) CI adapter tests —
recorded fixtures, no live OpenAI, gate merges; (2) the credentialed candidate-eval job
(`make eval`) — runs the ACTUAL candidate prompt against the pinned corpus on live
gpt-4o-mini, stores raw outputs + `system_fingerprint` + scores in `eval_report`, and is
the only path that sets `gated_at`. Canonical prompt store is our DB (`prompt_versions`);
in-repo versioned files seed it; Langfuse mirrors for metrics. Runtime executes exact
pinned version ids — labels are promotion metadata only (review A24). A master-prompt
regeneration must pass the same gate before merge.

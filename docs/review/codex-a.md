1. [severity: high] `docs/design/00-product-spec.md:§4 Compiled mandate` — Money is expressed as dollar-valued `*_usd` fields (`20`, `1`, `15`), while `01-architecture`, `02-database`, and `05-prompts` require integer minor units and forbid model conversion — make the compiled contract use `*_minor` values (`2000`, `100`, `1500`) or document a separate boundary DTO and deterministic conversion before domain validation.

2. [severity: med] `docs/design/00-product-spec.md:§4 Compiled mandate / provider table` — Quality uses a 0–1 ratio (`minimum_quality: 0.95`) for the mandate but percent values/names (`98%`, `computed_quality_pct`) elsewhere, with no canonical conversion — standardize on ratio, percentage points, or basis points across schemas, DB columns, scorer inputs, and fixtures.

3. [severity: high] `docs/design/00-product-spec.md:§4 beats 3 and 7` — ExactFlow costs $18 but `max_final_purchase_usd` is $15, so it is not a valid offer and cannot support “Difference vs next valid offer: $6.00” — change the envelope/provider prices or stop calling ExactFlow the next valid offer.

4. [severity: med] `docs/design/00-product-spec.md:§4 providers / docs/design/01-architecture.md:§6` — ExactFlow and BudgetFlow receive measured paid benchmarks, but LegacyBatch wins using an unexplained seeded 96% value; the scorer therefore compares unlike evidence — define a LegacyBatch benchmark/evidence source and normalize confidence, or explicitly make all three quality inputs seeded offer claims.

5. [severity: high] `docs/design/01-architecture.md:§6 LangGraph topology` — The graph routes `select → authorize` without creating the `PROPOSED` aggregate, and routes a post-settlement injection `verify → authorize` without creating a new proposal; reusing the settled proposal would violate the §5 state machine — add a `propose_payment` node before every authorization and create a fresh proposal/payment ID for the injected request.

6. [severity: med] `docs/design/01-architecture.md:§2/§6 / docs/design/05-prompts.md:§2` — Five roles are called runtime roles, but the ports/topology wire only mandate compilation explicitly; `discover` is deterministic and there are no Provider Scout, Buyer, Outcome Verifier, or Narrator nodes/ports — wire each runtime role to a named use case/node or reclassify/remove unwired roles.

7. [severity: med] `docs/design/01-architecture.md:§5 / docs/design/02-database.md:§2` — Payment states are specified as uppercase domain values but persisted as lowercase CHECK values, with no serialization mapping — define one canonical enum representation or an explicit domain↔DB mapping and test every value/transition.

8. [severity: high] `docs/design/01-architecture.md:§6 bullet 6 / §9 / docs/design/03-observability.md:§1 / ADR-001` — The architecture calls LangGraph `astream(["updates","custom"])` the SSE bridge, while the other designs require SSE to stream committed ledger rows via LISTEN/NOTIFY with `Last-Event-ID` replay — make the public SSE endpoint ledger-only and specify how graph custom events are transactionally persisted before publication.

9. [severity: high] `docs/design/01-architecture.md:§3/§6 / docs/design/02-database.md:§2 / ADR-001:Decision` — Parallel `Send` branches can append events, but no atomic allocator serializes per-mandate `seq`, `prev_hash`, and `hash`; UNIQUE alone allows collisions and competing hash heads — add a locked per-mandate ledger-head row or equivalent transaction-safe append procedure.

10. [severity: low] `docs/design/01-architecture.md:§1` — The dev Rain base URL omits `/v1/issuing`; research/01 gives `https://api-dev.raincards.xyz/v1/issuing` — state both prod and dev base URLs in full.

11. [severity: high] `docs/design/01-architecture.md:§7 Rain / docs/design/06-testing.md:§1` — The design does not specify the research/01 §5 mock contract exactly: it omits the six-check first-hit order, four decline reasons, exact `simulate_authorization` signature, transaction-store behavior, event pairs, five-minute webhook window, seeded UUIDs, and injected clock — make research/01 §§4–5 normative in full or reproduce that complete contract so contract tests have an exact oracle.

12. [severity: med] `docs/design/01-architecture.md:§7/§9` — `POST /webhooks/rain — HMAC-verified` is unqualified, but research/01 says the HMAC headers, algorithm, and signature scheme are wholly inferred for the mock and unknown for real Rain — label this receiver contract mock-only and require the sandbox adapter to map the organizer-provided real scheme.

13. [severity: med] `docs/design/01-architecture.md:§8 / docs/design/05-prompts.md:§3` — Architecture says the master prompt generates only ROLE/CONTEXT/INSTRUCTIONS, while the prompt design and research/04 §7.1 also let it propose EXAMPLES — choose one generated-field schema and use it in the prompt generator port, strict schema, hashes, and eval fixtures.

14. [severity: high] `docs/design/00-product-spec.md:§4 budget pools / docs/design/02-database.md:§2` — The product promises arbitrary parent-child budget nodes, but adopted DDL has no parent column and constrains pools to three enum kinds with at most one of each — add hierarchy fields/invariants or remove the hierarchy claim for this build.

15. [severity: high] `docs/design/02-database.md:§1–§2` — The adopted double-entry DDL has only `available`/`reserved`/`spent` accounts tied to a pool, so an initial `allocate` journal has no funding/control counter-account and cannot establish a meaningful positive available balance while remaining balanced — add a mandate funding/equity account (and define debit/credit signs for every journal reason).

16. [severity: med] `docs/design/02-database.md:§1 Locking / research/06 §b DDL` — The design promises SQLAlchemy `version_id_col` on proposals, but `payment_proposals` has no version column — add a non-null version field to the DDL/mapping or remove the optimistic-locking claim.

17. [severity: low] `docs/design/02-database.md:§5` — “PKs + FKs get default btrees” is false in PostgreSQL; primary/unique constraints create indexes, foreign keys do not — list and create the required FK-side indexes explicitly.

18. [severity: med] `docs/design/02-database.md:§2 / docs/design/03-observability.md:§2` — The evidence table uses `mandate_id` while the correlation contract requires ledger `mission_id`, and no design defines whether mission and mandate are identical — standardize the aggregate/REST/graph/DDL ID or document a 1:1 mapping and use one correlation field everywhere.

19. [severity: med] `docs/design/02-database.md:§2` — `events.mandate_id` and `events.payment_id` have no FKs, and `payment_id` is not tied to a named table (`PaymentProposal` and `payment_attempts` both have IDs), so the DB cannot enforce the promised evidence chain — define `payment_id` precisely and add the applicable mandate/proposal/task references or immutable reference table.

20. [severity: med] `docs/design/02-database.md:§3` — “Prompts are immutable” is not enforced, and `active_prompt_fk` permits an agent to point at another agent’s prompt version — add UPDATE/DELETE protection plus a same-agent composite FK/trigger for the active version.

21. [severity: med] `docs/design/02-database.md:§3 / docs/design/04-guardrails.md:Layer 1` — Multiple active `spend_grants` for the same agent/scope are allowed and precedence is undefined; revoking an org-level (`mandate_id IS NULL`) grant would also freeze every mission despite the guardrail claiming a mission-only freeze — define effective-grant precedence, enforce active-grant uniqueness as appropriate, and model mission-scoped freeze separately from global revocation.

22. [severity: high] `docs/design/03-observability.md:§3 / docs/design/04-guardrails.md:Layer 6 / docs/design/05-prompts.md:§4` — Activation thresholds conflict: observability/prompts allow `schema_validity >= 0.95`, while architecture/guardrails/research/04 §7.3 require 100% — choose one threshold; the research activation gate specifies 1.0.

23. [severity: med] `docs/design/03-observability.md:§3 / docs/design/05-prompts.md:§4` — Observability makes Langfuse `run_experiment`/`make eval` responsible for setting `gated_at` and moving `production`, while prompt design says pytest is the activation authority and Langfuse is metrics UI — define one authoritative gate and make the other a reporting mirror.

24. [severity: high] `docs/design/03-observability.md:§3 / docs/design/01-architecture.md:§8 / docs/design/05-prompts.md:§4` — Runtime fetch by movable Langfuse label conflicts with “execute by version id, never latest,” and source of truth alternates among DB, repo files, and Langfuse — select one canonical store and fetch the exact immutable version recorded on the agent/mission; use labels only for promotion metadata.

25. [severity: med] `docs/design/04-guardrails.md:Layer 1 / docs/design/01-architecture.md:§6` — `RelevantToMandate` only verifies a `mandate_task_ref` linkage, which does not prove semantic relevance and cannot justify the demo’s “unrelated to mandate” reason when an injected proposal copies a valid ref — validate task category/selected provider/allowed purchase type deterministically or remove that reason.

26. [severity: med] `docs/design/04-guardrails.md:Layer 1 / docs/design/01-architecture.md:§6` — Every BLOCK is said to revoke authority, but invalid/ambiguous mandate compilation also routes to `policy_block`; ordinary input validation would therefore freeze the worker — separate validation/clarification failure from security-sensitive spend BLOCK, or gate freezing by reason/severity.

27. [severity: high] `docs/design/adr/ADR-003-user-created-agents.md:Decision 1 / docs/design/02-database.md:§3` — ADR-003 says `AgentDefinition` holds the budget envelope, while architecture/research and DDL put authority exclusively in separate human-approved `spend_grants` — amend the ADR so the aggregate has no embedded spend authority and references/evaluates grants separately.

28. [severity: low] `docs/design/00-product-spec.md:§9 / docs/design/06-testing.md:§4` — The locked spec states blanket 100% branch coverage, but the frontend strategy requires 100 only for `src/lib`/`src/state` and allows lower presentational thresholds — scope the locked claim to backend/domain logic or make the frontend gate match it.

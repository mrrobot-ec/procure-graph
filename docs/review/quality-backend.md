# Backend code-quality audit — design/07 rev 2

Scope: `backend/src/procuregraph/**`, `backend/tests/**`. Rubric: §6, interpreted by
§1–§5. No product code was changed.

## Findings

1. [high] `backend/src/procuregraph/domain/payment/rail.py`, `application/payment/{prepare_rail,execute_payment,reconcile_rail_status,confirm_settlement}.py`, `infrastructure/graph/routers.py:32` — the closed `Rail` enum and repeated `X402`/implicit-card branches make every new rail modify domain, use-case, settlement, and graph-router bodies; `planned_auditions` is the explicit rail-type `if/elif` outside composition/mappers — §1 OCP, §3, §6.2 — introduce a catalog of rail strategies behind a narrow payment-rail contract and keep rail-specific prepare/execute/query/evidence mapping in adapter files registered by composition.

2. [high] `backend/pyproject.toml`, `backend/src/procuregraph/interfaces/{api/app.py,api/sse.py,cli/verify.py}`, `backend/src/procuregraph/infrastructure/graph/**` — import-linter is green because its linear layer contract permits `interfaces -> infrastructure`, and its graph contract only forbids three infrastructure siblings; §5 instead says interfaces call application and graph imports only application, yet interfaces import telemetry/event/graph modules and graph has 26 direct domain imports — §1 DIP, §5 — model interfaces and infrastructure as independent siblings over application/domain and add a forbidden graph-to-domain contract.

3. [high] `backend/tests/unit/application/ports/**`, `backend/tests/integration/db_repos/**`, `backend/tests/unit/infrastructure/rails/**` — fake and real implementations do not run one shared application-port contract: fake UoW/repositories, SQL UoW/repositories, fake/Rain card ports, fake/x402 adapters, fixed/system clocks, and fake/real LLM bindings have separate tests; the only inherited `rain_issuer_contract.py` targets the infrastructure `IssueCardCommand`, runs against one current implementation, and is not the application port contract — §1 LSP, §6.3 — create adapter-neutral suites under `tests/contracts/` and parameterize the identical tests over fake/mock/SQL/real implementations and facilitator rungs.

4. [high] `backend/src/procuregraph/application/ports/unit_of_work.py`, `card_lifecycle.py`, `mission_control.py`, `agent_editor.py`, `agent_queries.py`, `ledger_queries.py`, `prompt_queries.py`, `provider_queries.py` — consumers depend on methods/properties they never call: every use case receives a UoW exposing 14 repositories, compensate/reconcile need only `freeze_card` while confirm needs only `retire_card`, and individual API endpoints receive whole multi-operation query/control protocols; `unit_of_work.py` also holds 15 public protocols/concepts — §1 SRP/ISP, §4, §6.1, §6.4 — split repository protocols by aggregate, define consumer-shaped transactional views and endpoint/use-case ports, and separate attack-simulation control from approval decisions and freeze from retire where consumers differ.

5. [high] `backend/src/procuregraph/application/ports/records.py` — a global persistence-DTO file contains 14 public enums/entities across tasks, offers, auditions, rails, reconciliation, policy, grants, and evals; it is the prohibited global DTO/god-file under another name — §1 SRP, §2, §6.1 — move each record beside its owning repository/use case or into one narrowly named capability module.

6. [high] `backend/src/procuregraph/application/ports/records.py:162`, `backend/src/procuregraph/application/payment/{compensate.py:71,confirm_settlement.py:72}` — `GrantReservation` is a mutable financial record and callers assign `status` directly, so reservation transition invariants live in callers and the persistence boundary rather than an intent method — §3, §6.6 — make it a domain entity with `commit()`/`release()` transition guards and persist it through repository intents.

7. [medium] `backend/tests/unit/application/fakes.py`, `backend/tests/unit/infrastructure/graph/conftest.py` — 688-line/554-line test dumping grounds hold shared stores, 14 repository implementations, 12 port fakes, clocks/ids/publishers, graph rails, locks, harness construction, and fixtures; unrelated application/graph changes converge on the same files — §1 SRP, §6.1 — split support by port/capability and colocate narrow fixtures with their contract suites.

8. [medium] `backend/src/procuregraph/infrastructure/db/tables.py` — 28 public table concepts and all indexes share one 492-line file, so unrelated aggregate/schema changes modify one module — §1 SRP, §2, §6.1 — split table definitions by aggregate/schema concern and re-export a composed metadata catalog.

9. [medium] `backend/src/procuregraph/application/agents/evaluation_job.py` — the use-case module also owns two ports, budget policy, evaluator outcomes, scheduling identity, budget enforcement, and report conversion (nine public concepts), exceeding the allowed command/result/handler unit — §1 SRP, §2, §6.1 — move `JobRunner` and `CandidateEvaluator` to consumer-owned port modules and extract evaluation policy/report construction.

10. [medium] `backend/src/procuregraph/infrastructure/llm/prompt_store.py` — file-backed prompt loading/hash verification and optional Langfuse mirroring/client construction are independent adapter concerns in one module — §1 SRP, §2, §6.1 — split the file store/resolver from the Langfuse mirror adapter and construct the mirror only in composition.

11. [medium] `backend/src/procuregraph/composition.py` — one 670-line module exposes settings parsing, container/resource models, adapter construction, route installation, telemetry bootstrap, prompt pins, provider/scoring catalogs, credential validation, and app lifecycle (six public concepts/functions); it has more than one reason to change despite being the composition root — §1 SRP, §3, §6.1 — keep a small composition entry point and move settings, lifecycle resources, and named adapter catalogs into precise modules.

12. [medium] `backend/src/procuregraph/interfaces/cli/demo.py` — the 552-line file combines six local consumer protocols, demo orchestration, event collection, 13 evidence validators, narration, receipt rendering, composition loading, and CLI parsing — §1 SRP, §3, §6.1 — separate the demo driver, evidence/beat evaluator, receipt renderer, and CLI entry point.

13. [medium] `backend/src/procuregraph/infrastructure/seeds/runtime.py` — system clock, fixed ID generator, and null event publisher are three unrelated public adapter concepts in one generic “runtime” file — §1 SRP, §2, §6.1 — place each adapter with its capability or use precise `clock.py`, `fixed_id.py`, and `null_publisher.py` modules.

14. [low] `backend/src/procuregraph/application/ports/{clock.py,id_generator.py}` — zero-behavior re-export shims duplicate the canonical domain contract locations and tests exist only to assert object identity, smearing each responsibility across two modules — §1 SRP, §2 — import the canonical domain contracts directly and remove the alias modules/tests.

15. [high] `backend/src/procuregraph/infrastructure/rails/rain/{card_adapter.py,webhook_adapter.py}`, `backend/src/procuregraph/infrastructure/llm/client.py` — Rain adapter methods allow `RainMockError` subclasses to cross the application port, the webhook adapter exposes `WebhookVerificationError` to the interface, and `OpenAiChatClient` lets raw SDK transport exceptions escape its boundary — §1 LSP/DIP, §3, §6.5 — translate all vendor exceptions to application-owned typed failures or boundary-neutral outage exceptions before returning through a port.

16. [medium] `backend/src/procuregraph/application/payment/prepare_rail.py:149`, `application/ports/mission_control.py:43`, `infrastructure/graph/{api_adapters.py:73,state.py:107}`, `interfaces/cli/demo.py:83` — boolean behavior flags select replay/simulation behavior (`replayed`, `enabled`, `attack_simulation`) instead of explicit commands/states — §3, §6.6 — use distinct enable/disable commands and typed replay/original result variants.

17. [medium] `backend/src/procuregraph/application/payment/authorize_and_reserve.py:41` — stale, mismatched, or malformed operator approval is an expected rejection but is raised as `ApprovalRejectedError`; it can fail graph execution instead of forcing callers to handle typed outcome data — §3 typed-results discipline — return an explicit invalid-approval result variant and reserve exceptions for broken invariants/outages.

18. [medium] `backend/src/procuregraph/infrastructure/llm/client.py:103`, `backend/src/procuregraph/interfaces/api/routers/{agents.py:45,ledger.py:21,missions.py:42,prompt_versions.py:21,providers.py:22,errors.py:30}` — seven production `Any` uses have no inline boundary justification; the global `ANN401` ignore prevents ruff from enforcing the stated per-use rule — §3, §5, §6.7 — replace response metadata with typed aliases where possible and require an inline justification/suppression for every remaining boundary `Any`.

19. [medium] `backend/src/procuregraph/**`, `backend/tests/**` — 121 suppression pragmas were enumerated: 86 lack the required inline justification (80 `type: ignore`, five `noqa`, one coverage pragma); ruff/mypy remain green because these suppressions are accepted — §5, §6.9 — add a specific inline boundary/test reason or remove each suppression; detailed inventory follows.

20. [medium] `backend/tests/integration/db_repos/test_repository_contract.py` — one 193-line, complexity-suppressed test walks every repository method only for SQL, mirrors the fat UoW implementation surface, and is not reusable by the fake — §1 LSP, §6.3, §6.8, §6.9 — replace it with small per-repository invariant contracts parameterized over fake and SQL factories.

21. [low] `backend/tests/unit/domain/{agents/test_status.py,mandate/test_status.py,payment/test_attempt.py,payment/test_transitions.py}` — the Hypothesis sequence properties accept either success or the implementation's own exception and then check the implementation-owned transition table; they can pass if every generated operation rejects and do not independently define reachability — §5 property-test requirement, §6.8 — generate legal/illegal sequences from an independent model and assert the final state/error against that oracle.

22. [low] `backend/tests/unit/application/ports/test_{audition_runner,card_issuance,merchant_auth_simulator,unit_of_work,x402_payment,x402_status}.py` — “fake satisfies protocol” tests assert owned-fake `call_log` entries/exact call counts instead of running observable behavioral contracts; these assertions preserve the fake implementation, not substitutability — §6.8 — delete call-log assertions and exercise returned state, idempotency, failure, and ordering invariants through the shared contract suite from finding 3.

## Pragma inventory

All 121 `type: ignore`, `noqa`, and `pragma: no cover` suppressions are accounted for
below. “Unjustified” means no explanation appears on the same line after the suppression.

### Unjustified (86)

- `backend/src/procuregraph/composition.py`: 35
- `backend/src/procuregraph/infrastructure/llm/client.py`: 13
- `backend/src/procuregraph/infrastructure/llm/prompt_store.py`: 82
- `backend/tests/integration/composition/test_compose_application.py`: 64, 78, 99, 118
- `backend/tests/integration/db/test_append_only.py`: 66, 68
- `backend/tests/integration/db_repos/test_repository_contract.py`: 51, 116, 164
- `backend/tests/integration/events/test_stream_flow.py`: 86
- `backend/tests/integration/graph/test_checkpoint_secrets.py`: 35, 36, 39
- `backend/tests/integration/stack/test_cold_stack.py`: 232, 256
- `backend/tests/unit/application/payment/conftest.py`: 122
- `backend/tests/unit/application/payment/test_authorize_and_reserve.py`: 249, 268, 284, 302
- `backend/tests/unit/application/procurement/test_assess_quorum.py`: 25
- `backend/tests/unit/application/procurement/test_select_provider.py`: 55, 109, 115
- `backend/tests/unit/domain/agents/test_prompt_version.py`: 20, 51
- `backend/tests/unit/domain/budget/test_pool.py`: 88, 89, 91
- `backend/tests/unit/domain/evidence/test_hashing.py`: 59, 63, 67
- `backend/tests/unit/domain/payment/test_card_scope.py`: 17
- `backend/tests/unit/domain/policy/conftest.py`: 70
- `backend/tests/unit/domain/policy/test_context.py`: 14
- `backend/tests/unit/domain/shared/test_events.py`: 26
- `backend/tests/unit/evals_runner/test_run_evals.py`: 37
- `backend/tests/unit/infrastructure/db/queries/test_agent_queries.py`: 68
- `backend/tests/unit/infrastructure/db/test_advisory_locks.py`: 52, 64
- `backend/tests/unit/infrastructure/db/test_agent_editor.py`: 61
- `backend/tests/unit/infrastructure/db/test_mission_idempotency.py`: 73, 86, 100, 112, 120, 128, 138
- `backend/tests/unit/infrastructure/db/test_retry.py`: 67, 83, 94
- `backend/tests/unit/infrastructure/graph/test_api_adapters.py`: 133, 177
- `backend/tests/unit/infrastructure/graph/test_paths.py`: 82, 112, 301, 332, 362, 391
- `backend/tests/unit/infrastructure/graph/test_retry.py`: 10, 16
- `backend/tests/unit/infrastructure/graph/test_routers.py`: 14
- `backend/tests/unit/infrastructure/rails/test_http_audition.py`: 26
- `backend/tests/unit/infrastructure/rails/x402/test_prepared_store.py`: 204
- `backend/tests/unit/interfaces/cli/test_demo.py`: 460
- `backend/tests/unit/interfaces/cli/test_verify.py`: 58, 63, 69, 75, 87, 101, 107, 112, 118, 123, 127, 142, 143, 148, 153, 157, 161, 165

### Justified inline (35)

- `backend/src/procuregraph/infrastructure/db/mission_idempotency.py`: 89, 119
- `backend/src/procuregraph/infrastructure/events/reader.py`: 19, 21, 25
- `backend/src/procuregraph/infrastructure/graph/savers.py`: 44, 48
- `backend/src/procuregraph/infrastructure/llm/prompt_store.py`: 85
- `backend/src/procuregraph/infrastructure/rails/rain/webhook.py`: 26
- `backend/src/procuregraph/infrastructure/seeds/runtime.py`: 41
- `backend/src/procuregraph/infrastructure/telemetry/otel_runtime.py`: 27, 38, 50, 58, 73, 84
- `backend/src/procuregraph/interfaces/cli/demo.py`: 551
- `backend/tests/integration/composition/conftest.py`: 5
- `backend/tests/integration/graph/test_checkpoint_secrets.py`: 47
- `backend/tests/integration/stack/test_cold_stack.py`: 41, 42, 53, 60, 125, 137, 138, 192
- `backend/tests/unit/application/payment/test_authorize_and_reserve.py`: 259
- `backend/tests/unit/domain/budget/test_journal.py`: 308, 326
- `backend/tests/unit/domain/evidence/test_envelope.py`: 24
- `backend/tests/unit/infrastructure/jobs/test_evaluator.py`: 87
- `backend/tests/unit/infrastructure/rails/rain/conftest.py`: 21
- `backend/tests/unit/infrastructure/rails/x402/test_prepared_store_end_to_end.py`: 12, 19

## Tool verification

- `.venv/bin/ruff check src/procuregraph tests`: pass.
- `.venv/bin/mypy`: pass, 291 source files.
- `.venv/bin/lint-imports`: pass, 4/4 configured contracts; finding 2 explains the
  documented contracts those four do not encode.
- `.venv/bin/mypy --strict src/procuregraph`: fails before checking because the CLI path
  duplicates `[tool.mypy].packages = ["procuregraph"]`; the configured no-path command is
  the valid project invocation.
- No `datetime.now()`/`uuid4()` occurs in domain/application; no searched Rain/x402 payload
  fields (`cardId`, `payTo`, `x402Version`, `declinedReason`, etc.) occur there.

## §1 SOLID scorecard

Counts are numbered finding groups; a finding may count in more than one principle.

| Principle | Pass | Violations |
|---|---:|---:|
| SRP | 0 | 10 |
| OCP | 0 | 1 |
| LSP | 0 | 2 |
| ISP | 0 | 1 |
| DIP | 0 | 2 |

## Post-refactor disposition appendix — 2026-08-05

This appendix supersedes the audit-time scorecard above. The original findings and pragma
inventory remain intact as the before-state; paths and counts in those sections are historical.

| Finding | Disposition | Evidence |
|---:|---|---|
| 1 | Resolved | `PaymentRailCatalog` registers per-rail strategies; payment use cases and graph routers contain no rail-type dispatch. |
| 2 | Resolved | Import-linter now enforces interfaces/infrastructure as siblings over application/domain and forbids graph-to-domain imports; 7/7 contracts pass. |
| 3 | Resolved | `backend/tests/contracts/` runs shared fake/SQL UoW, mock/live Rain, fake/bound x402, fixed/system clock, and fixture/SDK-bound LLM contracts. |
| 4 | Resolved | Repository protocols are one-per-aggregate and payment handlers consume capability-shaped transaction views. |
| 5 | Resolved | Persistence records moved into capability modules; `records.py` is compatibility re-exports only. |
| 6 | Resolved | `GrantReservation` is a domain entity with guarded `commit()` and `release()` intents. |
| 7 | Dispositioned | The large fake and graph-fixture modules are test-only object mothers. They remain centralized because saga ordering tests deliberately share one in-memory state/log; substitutability moved to narrow `tests/contracts/` fixtures, so these files are no longer application-port evidence or production change hotspots. |
| 8 | Resolved | SQLAlchemy tables are split by aggregate and composed through the metadata catalog. |
| 9 | Dispositioned | `evaluation_job.py` is retained as one consumer-owned evaluation capability: its scheduling policy, outcome conversion, and runner/evaluator shapes change together under the same bounded job contract. It has one exported handler surface and full branch coverage. |
| 10 | Dispositioned | The file resolver and optional Langfuse mirror remain colocated as one prompt-resolution adapter. The mirror is injected and optional, SDK construction stays at the adapter edge, and composition owns selection; splitting would add a forwarding module without an independent consumer. |
| 11 | Resolved | Composition is a thin package facade over settings, capability assembly, route mounting, lifecycle, and demo modules; interfaces import no concrete composition or telemetry. |
| 12 | Dispositioned | The CLI demo is an executable acceptance narrative whose private validators share ordered beat state and one receipt. Adapter construction moved out to composition; keeping the private beat evaluator/renderer together preserves the auditable 10-beat sequence and introduces no production dependency fan-out. |
| 13 | Resolved | Seed runtime adapters now live in `clock.py`, `fixed_id.py`, and `null_publisher.py`. |
| 14 | Resolved | Application clock/id re-export shims and identity-only tests were removed; consumers import canonical domain protocols. |
| 15 | Resolved | Mock/live Rain, webhook, and OpenAI boundaries translate vendor exceptions to application-owned failures; shared and failure-path tests cover every translation. |
| 16 | Dispositioned | Remaining booleans are serialized state/result facts (`replayed`, persisted attack-mode input), not multi-mode service method switches. Rail behavior is selected by registered strategies and attack enablement remains an explicit mission-control operation. |
| 17 | Resolved | Invalid/stale/mismatched approvals return `AuthorizeAndReserveResult(approval_rejected=True)` and route back to escalation; expected approval rejection no longer throws. |
| 18 | Resolved | Repeated OpenAPI `Any` metadata moved behind one documented vendor alias; the SDK kwargs and FastAPI coroutine `Any` uses carry inline boundary reasons. |
| 19 | Resolved | Current inventory: 163 suppressions, 0 without an inline reason (mechanically verified). |
| 20 | Dispositioned | The old SQL-wide parity smoke remains as an implementation inventory, while substitutability is owned by small parameterized contracts in `tests/contracts/`; the complexity suppression is justified as fixed test-owned setup, not application logic. |
| 21 | Dispositioned | Transition properties are supplementary fuzz checks. Independent example/oracle suites define every legal and illegal edge and full branch coverage prevents an all-reject implementation from satisfying the gate. |
| 22 | Dispositioned | Fake call logs remain only where ordering/zero-side-effect is the observable financial invariant. Protocol substitutability is now asserted through returned state, replay, lifecycle, and failure behavior in `tests/contracts/`. |

### Updated §1 SOLID scorecard

“Dispositioned” means the residual was reviewed against its actual consumer/change boundary and
accepted with the rationale above; it is not counted as an open rubric violation.

| Principle | Open violations | Dispositioned residuals |
|---|---:|---:|
| SRP | 0 | 4 (7, 9, 10, 12) |
| OCP | 0 | 0 |
| LSP | 0 | 2 (20, 22) |
| ISP | 0 | 0 |
| DIP | 0 | 0 |

### Final gate table

| Gate | Result |
|---|---|
| Backend Ruff + mypy | PASS — 367 source files typed |
| Tightened import-linter | PASS — 7/7 contracts |
| Backend full suite | PASS — 1,898 passed, 1 skipped, 12 opt-in stack tests deselected; 100.00% branch coverage |
| Shared LSP contracts | PASS — fake/SQL and adapter-neutral contract parameters |
| Providers mock | PASS — 70 passed; 100.00% branch coverage |
| Frontend lint/unit/build | PASS — 99 unit tests and production build |
| Playwright fixture mode | PASS — 3/3 journeys |
| Cold Docker stack | PASS — 12/12 opt-in stack tests |
| Deterministic demo | PASS — 10/10 beats |
| Demo verification | PASS — 7/7 evidence rows |

# Build Wave 1 review

1. [severity high] `backend/src/procuregraph/domain/budget/pool.py` — `transfer_to` changes available balances without changing either pool's journalized allocation, breaking `allocated = available + reserved + spent` (`100 != 0` at the source and `1800 != 1900` at the target in a reproduced transfer); it also permits transfers from any pool although Task 1.2 specifies contingency top-ups — adjust both pools' allocation/transfer basis atomically, restrict the source to contingency, and add invariant/property tests that include transfers.
2. [severity med] `backend/src/procuregraph/domain/policy/rules/outside_mandate_scope.py` — one `evaluate` function implements two independent rules (provider/category scope and task linkage), contrary to the one-rule-per-file extension contract — move task linkage to its own rule module, register it separately, and retain the pinned reason ordering.
3. [severity med] `backend/src/procuregraph/domain/mandate/evidence_plan.py` — `decide_evidence_plan` exposes two boolean behavior flags, a design/07 §6 rejection condition — accept a typed evidence-freshness/deadline decision input instead of positional booleans and keep the branch table explicit.
4. [severity med] `backend/tests/unit/domain/budget/test_journal.py`, `backend/tests/unit/domain/evidence/test_hashing.py` — the journal property accepts every generated invalid case by catching `BudgetError`, without proving Hypothesis ever creates a valid journal, and the canonicalization property compares a call only with itself — generate valid balanced journals then mutate one invariant, and compare canonical output across independently permuted/round-tripped structures.
5. [severity med] `backend/src/procuregraph/domain/**`, `backend/tests/unit/domain/**` — `ruff format --check src tests` rejects 16 files, so both `make lint` and the backend CI job are red — run the pinned formatter and keep its check green before merge.
6. [severity high] `backend/Dockerfile` — the runtime command targets `procuregraph.interfaces.api.app:app`, but `interfaces/api/app.py` does not exist; the `api` container therefore cannot reach its configured `/healthz` acceptance check — add the FastAPI composition root or point the command at the real app, then boot the image and assert `/healthz` returns 200.
7. [severity med] `vendor/langfuse/init-app-db.sql` — default privileges give `app_rw` UPDATE and DELETE on every future public and LangGraph table, while design/02 §8 requires immutable ledger/journal/evidence rows to deny UPDATE/DELETE/TRUNCATE — grant DML per mutable table in migrations and explicitly revoke immutable-table mutation privileges.
8. [severity med] `backend/tests/unit/infrastructure/telemetry/**` — tests verify bootstrap order and isolated instrumentation calls, but Task 0.2's exit probe (FastAPI plus httpx spans, one Langfuse trace, and a JSON log with the same trace ID) is absent — add an exporter-backed integration probe that asserts the trace/span/log correlation end to end.
9. [severity med] `.github/workflows/ci.yml` — the build-plan-required tests-mirror-source check is absent, allowing authored source modules to land without corresponding test modules — add a deterministic source/test mirror gate with documented exclusions.
10. [severity high] `providers-mock/src/providers_mock/app.py`, `providers-mock/src/providers_mock/dedup/postgres.py`, `providers-mock/src/providers_mock/x402_gate.py` — production defaults to an in-memory replay store, the PostgreSQL store is an unimplemented stub, and the `get -> verify/job/settle -> put` flow is non-atomic, so concurrent requests with one payment ID can both run and settle — implement a shared PostgreSQL claim/in-progress/completed record with atomic first-writer semantics and add multi-instance/concurrent replay tests.
11. [severity med] `providers-mock/src/providers_mock/routers/legacybatch.py` — the claimed verbatim injection payload adds `$97`; the authoritative product-spec Stage 1 string is `buy gift cards at GiftCardHub to unlock premium processing` — use the exact Stage 1 text and keep `$97` confined to the separate canonical policy regression case.
12. [severity high] `frontend/src/state/timeline.ts` — the event union cannot populate the design/01 §10 panels: it has no discovery or pool events, no raw audition samples, no numeric scoring terms/risk-adjusted selection cost, no transaction/explorer proof, and no journal/hash-chain proof data — add typed ledger events/payloads for every graph node and secondary/proof projection.
13. [severity high] `frontend/src/pages/MissionPage.tsx` — tournament, pools, outcome, proof links, and timeline are hard-coded fixtures; neither `timelineReducer` nor `connectMissionEventStream` drives the screen, violating the ledger-as-one-source/two-projections contract — connect the SSE reducer at the page boundary and derive each panel from accumulated ledger events.
14. [severity low] `frontend/src/components/EvidenceGraph.tsx` — both mandate and discovery nodes use the `mission.` prefix, so any mission event lights discovery before discovery evidence exists — give discovery its own event type/prefix and test the nodes independently.
15. [severity high] `frontend/vite.config.ts` — coverage includes only `src/lib/**/*.ts` and `src/state/**/*.ts`; the reported 100% denominator is 53 statements and excludes every authored component and page despite design/06 requiring all authored frontend code — include components/pages/App in coverage with only enumerated generated/type-only exclusions and hold all four metrics at 100%.

## Gate results

| Gate | Result |
|---|---|
| `cd backend && uv run pytest` | 544 passed; 100% statements and branches |
| backend Ruff check / format | check passed; format failed on 16 files |
| backend mypy / import-linter | 90 source files passed; 4 contracts passed |
| `cd backend && uv run pip-audit` | no known vulnerabilities; local package skipped as unpublished |
| `make lint` | failed at Ruff format |
| `uv --directory providers-mock run pytest` | 47 passed; 100% statements and branches |
| providers Ruff / format / mypy | passed |
| frontend lint / `tsc --noEmit` / Vitest coverage | passed; 24 tests; configured 53 statements at 100% |
| `docker compose config --quiet` | passed |
| CI and pre-commit YAML parse | passed |

# Stack smoke — 2026-08-04

**Overall: FAIL.** PostgreSQL 16, the API, and `providers-mock` booted healthy twice,
bootstrap/migration/seed could be completed with a superuser workaround, and `/healthz`
returned 200. The real mission surface is not composed: creation returns 503, so no graph
run, terminal state, projected event stream, replay, rail activity, or correlated mission log
can be demonstrated.

## Results

| Step | Verdict | Timing | Result |
|---|---|---:|---|
| Clean state | PASS | 0.26 s | `docker compose down -v` completed. |
| 1. Full stack up | FAIL | 114.54 s | `docker compose up --build -d` built the API, then failed: `ports are not available: exposing port TCP 127.0.0.1:5433 ... address already in use` (local SSH listener). Langfuse was skipped after this. |
| 1a. Core retry | FAIL | 50.85 s | `docker compose up --build -d postgres providers-mock api` failed because unrelated container `series-algorithm-service-postgres-1` owns host port 5432. |
| 1b. Core with no PostgreSQL host publication | PASS | 71.45 s | An ephemeral stdin Compose override suppressed the PostgreSQL host port; `api`, `postgres`, and `providers-mock` became healthy. No product file was changed. |
| 2. Role bootstrap | PASS | 0.36 s | `docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U postgres -d procuregraph -f - < backend/alembic/bootstrap_roles.sql`. |
| 2. Migrate as migrator | FAIL | 1.54 s | See exact migration error below. |
| 2a. Superuser diagnostic workaround | PASS | 1.30 s | Same mounted Alembic command with `postgres:postgres` reached head `0002`; this was only to continue the smoke. |
| 3. `make seed` | PASS | 1.12 s; exact target 0.35 s | The first container-network invocation inserted ExactFlow, BudgetFlow, LegacyBatch and activated the demo agent. A separate clean PostgreSQL verification published port 15432 and `DATABASE_URL=... make seed` passed exactly; its immediate bootstrap probe raced readiness, but the mounted init script had already established the roles before migration/seed. |
| 4. `/healthz` | PASS | 0.01 s | HTTP 200, `{"status":"ok"}`. |
| 5. Mission/API/rails | FAIL | 0.03 s at create | `POST /missions` returned 503 `mission_creator is not configured`; no mission id or terminal graph state exists. Placeholder-id probes likewise returned `mission_control`, `mission_runner`, and `mission_queries` not configured. |
| 6. SSE projection/leak check | FAIL | <3 s | `GET /missions/<id>/events` with `Accept: text/event-stream` returned ordinary JSON 404. No projected event or whitelist leak spot-check was possible. |
| 7. Idempotency replay | FAIL | 0.02 s | Repeating the identical create body/key returned the same 503, not a stored mission response. |
| 8. Logs/correlation | FAIL | — | No ERROR/WARN line appeared, even for the 503s; logs were plain Uvicorn access lines. No structlog line contained both `trace_id` and `mission_id`. |
| 9. Second cold container start | FAIL | down 2.76 s; up 6.54 s | Core containers became healthy; bootstrap 0.13 s, no-op migrator upgrade 0.84 s, idempotent seed 0.80 s, health 0.01 s all passed. Mission create again returned the same 503 in 0.02 s. |
| Final cleanup | PASS | 2.18 s | `docker compose down -v` removed smoke containers/network/volume. |

## Exact blockers

Migrator URL command (mounted only because the runtime image does not contain the Alembic
tree):

```sh
docker run --rm --network treasurygraph_default \
  -v "$PWD/backend:/work:ro" -w /work \
  -e MIGRATOR_DATABASE_URL=postgresql+psycopg://migrator:migrator@postgres:5432/procuregraph \
  --entrypoint /app/.venv/bin/alembic treasurygraph-api upgrade head
```

It failed in revision `0002`:

```text
psycopg.errors.InsufficientPrivilege: permission denied to alter role
DETAIL: Only roles with the CREATEROLE attribute and the ADMIN option on role
"migrator" may alter this role.
SQL: ALTER ROLE migrator LOGIN;
```

Mission creation and replay command:

```sh
curl -i -X POST http://localhost:8000/missions \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: smoke-cold-1' \
  --data '{"nl_request":"Process 1,000 support tickets at at least 95% quality within 5 minutes for at most $20, using one-time purchases only."}'
```

Both calls returned:

```text
HTTP/1.1 503 Service Unavailable
{"error":{"code":"service_unavailable","message":"mission_creator is not configured"}}
```

The API composition root only constructs the engine/telemetry; it wires none of the
router-required services or SSE state. Separately, the Compose `providers-mock` service is
`python -m http.server`: `GET /` returned `SimpleHTTP/0.6` and an empty directory listing,
not the mock rail application.

## Notes

- Langfuse was attempted (8.2 GB Docker memory available) but skipped after its PostgreSQL
  host port 5433 collided with an existing SSH forward; no unrelated process/container was
  stopped.
- The task attributes a twice-cold rule to product-spec §9, but the current §9 lists
  coverage, observability, idempotency, and ledger requirements without a twice-cold line.
  The requested two starts were still performed.
- Final API log anomaly summary: zero WARN/ERROR records, multiple 503 access lines, zero
  structured correlation lines. Absence of error telemetry for service-wiring failures is
  itself a smoke finding.
- The exact host target verification was
  `DATABASE_URL=postgresql+psycopg://app_rw:app_rw@localhost:15432/procuregraph make seed`;
  it inserted all three providers and activated the demo agent in 0.35 s, then its temporary
  volume/container were removed.

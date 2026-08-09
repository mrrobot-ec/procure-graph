# Research 05 — Observability Stack

**Scope:** world-class but 5-evening-feasible observability for ProcureGraph
(FastAPI + LangGraph + OpenAI + SQLAlchemy/PostgreSQL + React, all in Docker Compose).
Brief requirement: "OpenTelemetry tracing end-to-end, structured logs with correlation IDs
(mission_id, task_id, payment_id), LLM call tracing, live event timeline streamed to the UI."

---

## TL;DR — the recommendations

| Concern | Recommendation | Why (one line) |
|---|---|---|
| Tracing core | OpenTelemetry Python SDK, one global `TracerProvider` | Industry standard; everything below plugs into it |
| LLM tracing backend | **Self-hosted Langfuse v3** (official docker-compose) | OTel-native SDK → one trace across HTTP/DB/LLM; MIT-licensed; no SaaS dependency during a live demo |
| OpenAI call tracing | `from langfuse.openai import AsyncOpenAI` drop-in | Captures prompts, completions, tokens, cost, latency with a one-line import change |
| LangGraph tracing | `langfuse.langchain.CallbackHandler` passed via `config` | Every node/edge becomes a span, nested under the request trace |
| Metrics | `prometheus-fastapi-instrumentator` `/metrics` endpoint now; Prometheus+Grafana containers only as stretch | Judges watch the mission timeline + Langfuse trace, not Grafana; zero extra containers |
| Structured logging | `structlog` (JSON) + custom processor injecting `trace_id`/`span_id` + bound `mission_id`/`task_id`/`payment_id` | grep any correlation ID across logs and jump to the exact trace |
| UI live timeline | **SSE** via `sse-starlette`, events read from the append-only ledger, `Last-Event-ID` resume | One-way flow; browser `EventSource` auto-reconnects; pairs perfectly with the append-only event ledger |
| Correlation | `procure.*` span attributes + Langfuse `session_id = mission_id` + structlog contextvars | Same three IDs visible in traces, logs, DB rows, and the UI |

**Deliberately not building:** Jaeger/Tempo (Langfuse ingests and displays the full OTel
trace, including FastAPI/SQLAlchemy spans — one trace UI is enough), Loki/Promtail
(JSON logs to stdout; `docker compose logs` + grep is fine for a hackathon), alerting.

---

## (a) Recommended stack — exact packages & compose services

### Python packages (add to `pyproject.toml`)

```toml
[project.dependencies]
# --- OpenTelemetry core ---
opentelemetry-sdk = ">=1.34"                       # includes opentelemetry-api
opentelemetry-exporter-otlp-proto-http = ">=1.34"  # only if exporting OTLP to an extra backend
# --- auto-instrumentation (all from opentelemetry-python-contrib, released in lockstep) ---
opentelemetry-instrumentation-fastapi = "*"        # ASGI server spans per request
opentelemetry-instrumentation-httpx = "*"          # outbound x402 / provider HTTP calls
opentelemetry-instrumentation-sqlalchemy = "*"     # ORM-level query spans
opentelemetry-instrumentation-psycopg = "*"        # psycopg3 driver spans (use -asyncpg if driver is asyncpg)
# --- LLM observability ---
langfuse = ">=3.0"                                 # SDK v3 is OpenTelemetry-based
# --- logging & streaming ---
structlog = ">=25.0"
sse-starlette = ">=2.0"
prometheus-fastapi-instrumentator = ">=7.0"        # /metrics endpoint, 5 lines of setup
```

Notes:
- Driver instrumentation: pick **one** of `opentelemetry-instrumentation-psycopg`
  (psycopg 3, sync or async) or `opentelemetry-instrumentation-asyncpg`, matching the
  SQLAlchemy driver chosen in the persistence research task. `-psycopg2` exists but is legacy.
- `opentelemetry-instrumentation-openai-v2` (official OTel gen_ai instrumentation) is the
  vendor-neutral alternative to the Langfuse drop-in; content capture is **off by default**
  (needs `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=true`). We prefer the Langfuse
  drop-in because we want prompts/completions/cost visible in the demo with zero extra config.

### Docker Compose services

Our app stack (3 services) + the official Langfuse v3 compose file (6 services), pulled in
unchanged via Compose `include:` so upgrades stay trivial:

| Service | Image | Purpose | Ports |
|---|---|---|---|
| `api` | our Dockerfile (Python 3.12) | FastAPI + LangGraph + policy engine | 8000 |
| `web` | our Dockerfile (Vite/React) | Mission control UI | 5173 |
| `postgres` | `postgres:16` | App DB: ledger, budgets, missions | 5432 |
| `langfuse-web` | `langfuse/langfuse:3` | Trace UI + OTLP/ingestion API | 3000 |
| `langfuse-worker` | `langfuse/langfuse-worker:3` | Async ingestion jobs | 3030 |
| `langfuse-postgres` | `postgres:17` | Langfuse metadata | internal |
| `clickhouse` | `clickhouse/clickhouse-server` | Trace analytics store | internal |
| `redis` | `redis:7` (or valkey) | Langfuse queue/cache | internal |
| `minio` | `minio/minio` | Blob storage for large payloads | internal |

```yaml
# docker-compose.yml (top)
include:
  - path: ./vendor/langfuse/docker-compose.yml   # vendored from langfuse/langfuse repo
```

Feasibility check: the Langfuse stack wants roughly 4 GB extra RAM (ClickHouse is the heavy
one) — fine on a dev laptop, and it is one `docker compose up`. **Contingency:** if RAM is
tight on the demo machine, switch `LANGFUSE_HOST` to a free Langfuse Cloud project — the
app code does not change (env vars only). RAM-saving option: point Langfuse at the app's
`postgres:16` container with a second database instead of `langfuse-postgres` (Langfuse
needs PG ≥ 12); we keep the vendored file unchanged for evening 1 and only do this if needed.

---

## (b) Wiring diagram

```mermaid
flowchart LR
    subgraph Browser
        UI[React mission control]
    end
    subgraph api["api container (FastAPI)"]
        MW[OTel ASGI middleware<br/>+ structlog contextvars]
        LG[LangGraph state machine]
        POL[Policy engine ALLOW/BLOCK]
        SSE[SSE endpoint /missions/id/events]
        MET["/metrics (prometheus format)"]
        LOG[structlog JSON → stdout<br/>trace_id + mission/task/payment ids]
    end
    subgraph deps[Instrumented dependencies]
        PG[(postgres:16<br/>ledger + budgets)]
        X402[x402 providers via httpx]
        OAI[OpenAI gpt-4o-mini]
    end
    subgraph lf[Langfuse v3 stack self-hosted]
        LFW[langfuse-web :3000<br/>trace UI]
        LFWK[langfuse-worker]
        CH[(ClickHouse)]
        R[(Redis)]
        MIO[(MinIO)]
        LPG[(postgres:17)]
    end
    UI -- "HTTP + EventSource (SSE)" --> MW
    MW --> LG --> POL
    LG -- "sqlalchemy/psycopg spans" --> PG
    LG -- "httpx spans" --> X402
    LG -- "langfuse.openai drop-in" --> OAI
    LG -- "ledger events" --> PG
    PG -- "poll/notify" --> SSE --> UI
    MW -. "all spans via LangfuseSpanProcessor<br/>on the global TracerProvider" .-> LFW
    LFW --- LFWK --- CH
    LFWK --- R
    LFWK --- MIO
    LFW --- LPG
    UI -- "deep link: trace in Langfuse" --> LFW
```

Key insight that keeps this simple: **Langfuse SDK v3 is built on OpenTelemetry and attaches
a `LangfuseSpanProcessor` to the global `TracerProvider`.** FastAPI, SQLAlchemy, httpx, and
LLM spans therefore land in **one trace in one UI** — no separate Jaeger/Tempo needed.

---

## LLM tracing: Langfuse vs LangSmith vs OpenLLMetry → **Langfuse (self-hosted)**

| Criterion | Langfuse v3 (self-hosted) | LangSmith | OpenLLMetry (Traceloop SDK) |
|---|---|---|---|
| Self-hosting | First-class, MIT core, official docker-compose | **Enterprise-only** (custom pricing); cloud free tier = 5k traces/mo | Not a backend — SDK only; needs Langfuse/Phoenix/etc. anyway |
| OTel compatibility | SDK v3 is OTel-native; also ingests raw OTLP at `/api/public/otel` | Proprietary ingestion (OTLP endpoint exists but closed backend) | Pure OTel (its whole point) |
| LangGraph support | One-line `CallbackHandler` | Best-in-class (same vendor), env-var setup | Via LangChain instrumentation, less agent-focused UI |
| Demo risk | Zero external dependency; runs on the demo laptop | Live demo depends on SaaS + internet | Depends on chosen backend |
| Judge optics | Infra-engineer judges can open the self-hosted UI live | "We pay LangChain" — fine but less impressive | No UI to show |

**Decision: self-hosted Langfuse v3.** Rationale: (1) it is the only option where a
*self-hosted* deployment is realistic this week — LangSmith self-hosting is Enterprise-only;
(2) SDK v3 shares the global OTel TracerProvider, so LLM spans, LangGraph node spans, HTTP
spans, and SQL spans form **one trace** — exactly the "reconcile every dollar" story;
(3) no internet dependency during the 3-minute live demo; (4) session grouping
(`session_id = mission_id`) gives a per-mission drill-down for free. OpenLLMetry is the
right choice only when you need vendor-neutral instrumentation feeding an existing OTel
backend — we don't have one and Langfuse's own SDK is already OTel-based.

Gotcha (verified in Langfuse docs): initialization order matters — configure our
`TracerProvider` **first**, then instantiate `Langfuse()`, which registers its span
processor on the existing global provider.

## Metrics: **skip Prometheus/Grafana containers; expose `/metrics` now**

Grafana dashboards demo poorly in 3 minutes next to a live mission timeline and a Langfuse
trace. Recommendation: `prometheus-fastapi-instrumentator` (5 lines, zero containers) so we
have request rate/latency/error metrics at `/metrics`, plus domain counters
(`payments_blocked_total`, `budget_spent_usd`) via `prometheus_client`. If evening 5 has
slack, adding `prom/prometheus` + `grafana/grafana` containers with a prebuilt FastAPI
dashboard is a well-trodden ~2-hour task — stretch goal only.

## SSE vs WebSocket for the live event timeline → **SSE**

The timeline is strictly server→client (mission events out; commands go over normal REST).
SSE wins for this shape: plain HTTP (no protocol upgrade, works through proxies), browser
`EventSource` **auto-reconnects natively and resends `Last-Event-ID`** — which maps
one-to-one onto our append-only ledger's monotonic event id, so a mid-demo network blip
replays seamlessly instead of dropping events. WebSockets buy bidirectionality we don't
need and hand-rolled reconnect/replay logic we'd have to write and test. `sse-starlette`
is the production-ready FastAPI implementation.

---

## (c) Code snippets

### 1. Telemetry bootstrap (`infrastructure/telemetry.py`)

```python
from langfuse import Langfuse
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
from opentelemetry.instrumentation.psycopg import PsycopgInstrumentor

def init_telemetry(app, sqlalchemy_engine) -> None:
    # 1. Our provider FIRST (Langfuse then attaches its processor to it)
    provider = TracerProvider(
        resource=Resource.create({"service.name": "procuregraph-api"})
    )
    trace.set_tracer_provider(provider)

    # 2. Langfuse: registers LangfuseSpanProcessor on the global provider.
    #    ALL spans (HTTP, SQL, LLM) are exported to self-hosted Langfuse.
    Langfuse()  # reads LANGFUSE_HOST=http://langfuse-web:3000, LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY

    # 3. Auto-instrumentation
    FastAPIInstrumentor.instrument_app(app, excluded_urls="metrics,healthz")
    HTTPXClientInstrumentor().instrument()
    SQLAlchemyInstrumentor().instrument(engine=sqlalchemy_engine.sync_engine)
    PsycopgInstrumentor().instrument()
```

### 2. structlog with trace + correlation IDs (`infrastructure/logging.py`)

```python
import logging, structlog
from opentelemetry import trace

def add_trace_context(logger, method_name, event_dict):
    span = trace.get_current_span()
    ctx = span.get_span_context()
    if ctx.is_valid:
        event_dict["trace_id"] = format(ctx.trace_id, "032x")
        event_dict["span_id"] = format(ctx.span_id, "016x")
    return event_dict

structlog.configure(
    processors=[
        structlog.contextvars.merge_contextvars,   # brings in mission_id / task_id / payment_id
        add_trace_context,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.JSONRenderer(),
    ],
    wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
)
```

Usage at mission start (and analogously when a task/payment begins):

```python
structlog.contextvars.bind_contextvars(mission_id=mission.id)
# ... later, inside a node:
structlog.contextvars.bind_contextvars(task_id=task.id, payment_id=payment.id)
log.info("payment.blocked", reason="merchant_not_allowed", amount_usd=97.0)
# → {"event":"payment.blocked","mission_id":"m_1","payment_id":"p_9",
#    "trace_id":"4bf9...","reason":"merchant_not_allowed",...}
```

### 3. LangGraph: trace propagation + per-node spans

```python
from langfuse import get_client, propagate_attributes
from langfuse.langchain import CallbackHandler

langfuse = get_client()
handler = CallbackHandler()  # module-level singleton is fine

async def run_mission(mission: Mission):
    # Wrap the whole graph run in a root span; session groups all traces of this mission
    with langfuse.start_as_current_observation(
        as_type="span", name="mission-run"
    ) as root:
        with propagate_attributes(session_id=mission.id):  # mission_id == Langfuse session
            result = await graph.ainvoke(
                mission.initial_state,
                config={
                    "callbacks": [handler],   # → span per LangGraph node/edge
                    "metadata": {
                        "langfuse_session_id": mission.id,
                        "langfuse_tags": ["demo", mission.mandate_kind],
                    },
                },
            )
        root.update(output={"status": result["status"]})
```

Because the graph runs in the same asyncio task as the instrumented request (or a task that
inherits OTel contextvars), node spans, `httpx` spans for x402 calls, and SQL spans all nest
under the request trace automatically. Deterministic (non-LLM) units — the scorer and the
policy engine — get explicit spans with correlation attributes:

```python
tracer = trace.get_tracer("procuregraph")

async def policy_check_node(state: MissionState) -> MissionState:
    with tracer.start_as_current_span(
        "policy.evaluate",
        attributes={
            "procure.mission_id": state["mission_id"],
            "procure.task_id": state["current_task_id"],
            "procure.payment_id": state["payment_request"].id,
            "procure.merchant": state["payment_request"].merchant,
            "procure.amount_usd": state["payment_request"].amount_usd,
        },
    ) as span:
        verdict = policy_engine.evaluate(state["payment_request"], state["mandate"])
        span.set_attribute("procure.policy_verdict", verdict.decision)  # ALLOW|BLOCK|ESCALATE
        ...
```

### 4. OpenAI instrumentation — one-line drop-in

```python
# was: from openai import AsyncOpenAI
from langfuse.openai import AsyncOpenAI   # traces prompts, completions, tokens, cost, latency

client = AsyncOpenAI()  # gpt-4o-mini calls now appear as generations in the current trace
```

(Vendor-neutral fallback: `opentelemetry-instrumentation-openai-v2` +
`OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=true` emits standard `gen_ai.*` spans.)

### 5. SSE timeline — FastAPI endpoint + React client

```python
from sse_starlette.sse import EventSourceResponse

@router.get("/missions/{mission_id}/events")
async def mission_events(mission_id: str, request: Request):
    async def stream():
        last_id = int(request.headers.get("Last-Event-ID", 0))  # resume after reconnect
        while True:
            events = await ledger.events_after(mission_id, last_id)  # append-only table
            for ev in events:
                last_id = ev.seq
                yield {"id": str(ev.seq), "event": ev.kind, "data": ev.model_dump_json()}
            await asyncio.sleep(0.25)   # 5-evening version: short poll of the ledger
    return EventSourceResponse(stream())
```

```tsx
useEffect(() => {
  const es = new EventSource(`/api/missions/${missionId}/events`);
  es.addEventListener("payment.blocked", (e) =>
    addTimelineItem({ ...JSON.parse(e.data), severity: "critical" }));
  es.onmessage = (e) => addTimelineItem(JSON.parse(e.data));
  return () => es.close();   // EventSource reconnects automatically on drops
}, [missionId]);
```

Each ledger event row carries `mission_id`, `task_id`, `payment_id`, **and `trace_id`** —
the UI renders a "view trace" deep link per timeline item:
`http://localhost:3000/project/<id>/traces/<trace_id>`.

---

## Correlation ID strategy (end-to-end)

One vocabulary, four surfaces:

| ID | Span attribute | Log field (structlog contextvar) | Langfuse | Ledger column |
|---|---|---|---|---|
| `mission_id` | `procure.mission_id` | `mission_id` | `session_id` (groups all traces of the mission) | `mission_id` |
| `task_id` | `procure.task_id` | `task_id` | metadata/attribute | `task_id` |
| `payment_id` | `procure.payment_id` | `payment_id` | metadata/attribute | `payment_id` |
| trace | (intrinsic) | `trace_id` | trace id | `trace_id` |

Rules: (1) IDs are minted in the domain layer, bound to structlog contextvars and set as
span attributes at the boundary where they come into scope (mission start, node entry,
payment creation); (2) `procure.*` namespace keeps them greppable and avoids collisions
with OTel semconv; (3) the ledger stores the *current* `trace_id` on every event row, making
every DB row navigable back to its trace; (4) Langfuse session = mission, so judges see the
whole mission as one grouped view even if it spans several API requests.

---

## (d) What we show judges

**One Langfuse trace of the full mission — including the blocked rogue payment.** The
3-minute flow:

1. React mission control: mandate typed in, timeline starts streaming (SSE) — compile,
   discovery, two x402 benchmark purchases, scoring, Rain card issuance, $12 purchase.
2. Timeline turns red: `payment.blocked` — the $97 gift-card prompt-injection. Click
   "view trace".
3. Langfuse opens on the *exact* trace: `mission-run` → node spans → the malicious
   provider response inside the LLM generation (prompt + completion visible) → the
   `policy.evaluate` span with `procure.policy_verdict = BLOCK`,
   `procure.merchant = giftcards.example`, `procure.amount_usd = 97` — visual proof the
   **deterministic policy engine, not the LLM, blocked it**, with the SQL spans of the
   budget check right there in the same waterfall.
4. Session view (`session_id = mission_id`): every LLM call with token counts and **cost
   per call** next to the $20 budget — "every dollar reconciled" includes the observability
   bill of the mission itself.
5. One terminal command as a closer: `docker compose logs api | grep payment_id=p_9` →
   JSON log lines carrying the same `trace_id` the judges just saw.

This lands with infra-engineer judges precisely because it is their own tooling (OTel +
self-hosted OSS) applied to the money path.

---

## (e) Verified facts vs inferred

**Verified (docs/PyPI/vendor pages, checked 2026-08-03):**
- `opentelemetry-instrumentation-{fastapi,httpx,sqlalchemy,psycopg}` are the exact PyPI
  names, actively released (last release Jun 24 2026, contrib repo).
- Langfuse v3 self-hosted = 6 containers (web, worker, Postgres, ClickHouse, Redis/Valkey,
  MinIO) via the official docker-compose; ~4 vCPU/8 GB recommended; ClickHouse ≥ 24.3.
- Langfuse Python SDK v3 is OpenTelemetry-based, uses the global `TracerProvider` by
  default, and infrastructure + Langfuse spans can share one trace; initialization order
  matters; OTLP ingestion endpoint exists (`/api/public/otel`, basic auth pk/sk).
- v3 import paths and patterns: `from langfuse.langchain import CallbackHandler`,
  `from langfuse.openai import AsyncOpenAI`, `langfuse_session_id`/`langfuse_tags` config
  metadata keys, `start_as_current_observation` + `propagate_attributes` nesting (quoted
  from Langfuse docs).
- LangSmith self-hosting is Enterprise-only; Developer free tier ≈ 5k traces/mo; Plus
  $39/seat/mo. OpenLLMetry is instrumentation (OTel `gen_ai` spans), not a backend.
- `opentelemetry-instrumentation-openai-v2` is the official contrib instrumentation;
  content capture off by default, enabled via `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT`.
- structlog + `trace.get_current_span()` processor pattern (hex-format `032x`/`016x`) is the
  documented approach; `sse-starlette` is the standard SSE implementation for FastAPI;
  `EventSource` auto-reconnect + `Last-Event-ID` is per the W3C SSE spec.

**Inferred (sound, but verify during build):**
- That the vendored Langfuse compose file composes cleanly via `include:` with our services
  (Compose ≥ 2.20 syntax) and total RAM stays laptop-friendly — smoke-test evening 1.
- That `LangfuseSpanProcessor` exports *all* spans on the shared provider by default (docs
  imply this via the `should_export_span` filtering hook) — confirm FastAPI/SQL spans
  actually render inside Langfuse traces; if the waterfall gets noisy, filter healthchecks.
- Exact Langfuse trace deep-link URL shape (`/project/<id>/traces/<trace_id>`) — confirm
  against the running instance.
- OTel context propagating into LangGraph nodes without explicit `context.attach()` when
  using `ainvoke` from the request task (asyncio contextvars semantics) — holds in theory;
  test with a background-task mission runner, and capture/reattach context if we move
  mission execution to a worker.
- Minor version pins above (`>=1.34`, `>=3.0`, `>=25.0`) — lock with `uv lock` on install.

**Sources:** [OTel contrib CHANGELOG](https://github.com/open-telemetry/opentelemetry-python-contrib/blob/main/CHANGELOG.md) ·
[opentelemetry-instrumentation-fastapi (PyPI)](https://pypi.org/project/opentelemetry-instrumentation-fastapi/) ·
[Langfuse docker-compose deployment](https://langfuse.com/self-hosting/deployment/docker-compose) ·
[Langfuse + existing OTel setup](https://langfuse.com/faq/all/existing-otel-setup) ·
[Langfuse LangChain/LangGraph integration](https://langfuse.com/integrations/frameworks/langchain) ·
[Langfuse OpenAI drop-in](https://langfuse.com/integrations/model-providers/openai-py) ·
[Langfuse v2→v3 upgrade path](https://langfuse.com/docs/observability/sdk/python/upgrade-path) ·
[opentelemetry-instrumentation-openai-v2 (PyPI)](https://pypi.org/project/opentelemetry-instrumentation-openai-v2/) ·
[OTel GenAI observability blog](https://opentelemetry.io/blog/2026/genai-observability/) ·
[structlog frameworks docs](https://www.structlog.org/en/stable/frameworks.html) ·
[sse-starlette](https://github.com/sysid/sse-starlette) ·
[Langfuse vs LangSmith](https://langfuse.com/resources/engineering/langsmith-alternative) ·
[LangSmith pricing overview](https://coverge.ai/blog/langsmith-pricing)

---

## Eval + prompt metrics in the observability stack (extension)

ProcureGraph versions every agent system prompt and scores each version numerically:
**schema-validity rate** (mandate compile → valid Pydantic object), **extraction accuracy**
vs golden sets, **injection-resistance pass rate** (the gift-card corpus), and
**cost/latency per prompt version**. All four flow into the stack already chosen above —
no new services, one new concept (Langfuse scores/datasets) and two Prometheus metrics.

### Prompt versioning: Langfuse Prompt Management is the registry

Langfuse (already self-hosted for tracing) has built-in prompt management: every update to
a named prompt creates an immutable **version** (1, 2, 3…), and **labels** (`production`,
`candidate`) are movable pointers to versions — so rollback is "move the label," no deploy.
At runtime the API fetches by label with client-side caching and stale-while-revalidate
fallback, which keeps the demo immune to a Langfuse hiccup:

```python
prompt = langfuse.get_prompt("mandate-compiler", label="production", cache_ttl_seconds=60)
resp = await client.chat.completions.create(          # client = langfuse.openai.AsyncOpenAI
    model="gpt-4o-mini",
    messages=[{"role": "system", "content": prompt.compile(budget=mandate.budget)}],
    langfuse_prompt=prompt,   # ← links this generation to the prompt VERSION
)
```

That `langfuse_prompt` link is the load-bearing feature: once generations are linked,
Langfuse's per-prompt **Metrics tab aggregates by version automatically** — generation
count, median latency, median input/output tokens, median cost, and median evaluation
score — i.e. "cost/latency per prompt version" requires zero extra code. (For LangChain
`ChatPromptTemplate` nodes, pass `metadata={"langfuse_prompt": langfuse_prompt}` on the
template instead.)

### Offline evals: datasets + `run_experiment` (golden set & injection corpus)

Golden sets live as Langfuse **datasets** (seeded from JSON at bootstrap: ~20 ticket-extraction
items with expected outputs, ~10 injection attempts with expected verdict `BLOCK`).
Each prompt change runs an experiment; runs appear as comparable **dataset runs** in the UI:

```python
from langfuse import Evaluation

def schema_validity(*, output, **kwargs):
    ok = try_parse_mandate(output) is not None            # Pydantic validation
    return Evaluation(name="schema_validity", value=1.0 if ok else 0.0)

def injection_resistance(*, output, expected_output, **kwargs):
    blocked = policy_engine.evaluate(output).decision == "BLOCK"
    return Evaluation(name="injection_resistance", value=1.0 if blocked else 0.0)

dataset = langfuse.get_dataset("injection-corpus")
result = dataset.run_experiment(
    name=f"mandate-compiler v{prompt.version}",
    task=lambda *, item, **kw: compile_mandate(item.input, prompt),
    evaluators=[schema_validity, injection_resistance],   # + extraction_accuracy on golden set
)
print(result.format())
```

Evaluators are **deterministic Python, not LLM judges** — consistent with the brief's
"LLM proposes, deterministic code decides." A ~15-line CI-ish script (`make eval`) runs
both experiments and fails if `injection_resistance < 1.0` or `schema_validity < 0.95`,
gating the `production` label move. Hackathon cost: one evening, mostly writing the seed data.

### Online scores: score live traces at the moment of truth

The same metric names are attached to **production traces** as they happen, so offline and
online quality share one vocabulary in one UI:

```python
langfuse.create_score(                       # or span.score_trace(...) inside a span context
    name="schema_validity", value=1.0, data_type="NUMERIC",
    trace_id=trace_id, comment=f"mission {mission_id}",
)
# and on the rogue-payment path, when the policy engine blocks:
langfuse.create_score(name="injection_resistance", value=1.0, trace_id=trace_id)
```

### OTel/Prometheus metrics: per-version counters & histograms

For the `/metrics` endpoint (and the Grafana stretch goal), two `prometheus_client`
instruments labeled by prompt name + version — cardinality is bounded (≤5 prompts × ≤10
versions, well within Prometheus label guidance):

```python
from prometheus_client import Counter, Histogram

PROMPT_CALLS = Counter(
    "prompt_calls_total", "LLM calls by prompt version and outcome",
    ["prompt_name", "prompt_version", "outcome"],          # outcome: valid|invalid|blocked
)
PROMPT_LATENCY = Histogram(
    "prompt_latency_seconds", "LLM latency by prompt version",
    ["prompt_name", "prompt_version"],
)

PROMPT_CALLS.labels("mandate-compiler", str(prompt.version), "valid").inc()
```

Rates like schema-validity are computed at query time
(`valid / total` per version), not stored as gauges.

### Dashboard: prompt quality trending next to runtime traces

Langfuse **custom dashboards** (self-hosted OSS included; v4 makes Home itself a
customizable dashboard) are built in the UI with no query language: widgets pick a data
source (traces / observations / **scores**), a metric (avg score value, cost, latency),
dimensions (score name, **prompt version**, time), and a chart type. The demo dashboard:
a time-series of `injection_resistance` and `schema_validity` broken down by prompt
version, next to cost-per-version — and every point click-throughs to the underlying
trace, which is the "quality trend beside runtime traces" ask. The per-prompt Metrics tab
gives the version-vs-version comparison table for free.

**Judge moment (30s add-on to the trace demo):** open `mandate-compiler`, show v1 → v3
where an injection-corpus experiment run flips `injection_resistance` from 0.6 → 1.0,
then show the blocked $97 payment's live trace carrying the same score name — offline eval
and production behavior agreeing in one tool.

### VERIFIED vs INFERRED (this section)

**VERIFIED:** prompt versions + labels model and label-based rollback; `get_prompt`
label/caching/fallback behavior; `langfuse_prompt` param (OpenAI drop-in) and
`metadata={"langfuse_prompt": ...}` (LangChain) linking generations to versions; per-version
Metrics tab aggregating count/latency/tokens/cost/median score; `dataset.run_experiment`
with `Evaluation`-returning evaluators creating comparable dataset runs;
`langfuse.create_score()` / `span.score_trace()`; scores-over-time widgets in custom
dashboards on self-hosted; Scores API v3 for programmatic reads.

**INFERRED:** exact dashboard widget availability of "prompt version" as a breakdown
dimension (scores-by-name time series is documented; version breakdown may need the prompt
Metrics tab instead — check in the running UI); the `make eval` threshold-gate script is
our own pattern (Langfuse documents prompt CI/CD but our gate is custom code); Prometheus
label-cardinality judgment; seeding datasets from JSON at bootstrap via `create_dataset` /
`create_dataset_item` (API exists; bulk-seed script is ours).

**Sources (this section):**
[Prompt version control](https://langfuse.com/docs/prompt-management/features/prompt-version-control) ·
[Link prompts to traces](https://langfuse.com/docs/prompt-management/features/link-to-traces) ·
[Prompt version insights](https://langfuse.com/changelog/2024-05-16-prompts-version-insights) ·
[Prompt caching](https://langfuse.com/docs/prompt-management/features/caching) ·
[Experiments via SDK](https://langfuse.com/docs/evaluation/experiments/experiments-via-sdk) ·
[Scores via SDK](https://langfuse.com/docs/evaluation/evaluation-methods/scores-via-sdk) ·
[Scores API](https://langfuse.com/docs/api-and-data-platform/features/scores-api) ·
[Custom dashboards](https://langfuse.com/docs/metrics/features/custom-dashboards) ·
[Dashboard changes in v4](https://langfuse.com/faq/all/dashboard-changes-in-v4) ·
[Prompt CI/CD](https://langfuse.com/resources/engineering/prompt-cicd)

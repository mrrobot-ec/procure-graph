# Research 03 — LangGraph Patterns for the ProcureGraph State Machine

Researched 2026-08-03 against live docs (docs.langchain.com, reference.langchain.com) and PyPI.
Legend: **[VERIFIED]** = checked against current docs/PyPI today. **[INFERRED]** = my synthesis /
recommendation built on verified primitives; validate during implementation.

---

## (a) Packages and versions

**[VERIFIED]** as of 2026-08-03 (PyPI):

| Package | Version | Notes |
|---|---|---|
| `langgraph` | 1.2.10 (2026-07-28) | 1.0 GA Oct 2025; 1.2 (May 2026) added node timeouts, `error_handler`, `set_node_defaults`, event-streaming v3. Py 3.10–3.13. |
| `langgraph-checkpoint-postgres` | 3.1.1 (2026-07-30) | Pulls `psycopg>=3.2`, `psycopg-pool>=3.2`, `orjson`. |
| `langgraph-checkpoint` | >=4.1,<5 (transitive) | Do **not** pin <3.0 — CVE-2025-64439 (RCE in JsonPlusSerializer "json" fallback mode). |
| `langchain-openai` | 1.4.1 | Needs `openai>=2.45,<3`, `langchain-core>=1.5.1,<2` (compatible with langgraph's `langchain-core<2,>=1.4.7`). |
| `langfuse` | 4.14.2 | v4 SDK (Mar 2026), OTel-native. Optional but recommended. |

Suggested `pyproject.toml` pins **[INFERRED]**:

```toml
langgraph = "~=1.2.10"
langgraph-checkpoint-postgres = "~=3.1.1"
langchain-openai = "~=1.4.1"
langfuse = "~=4.14.2"          # or LangSmith; see §Observability
psycopg = {version = "~=3.2", extras = ["binary", "pool"]}
```

---

## (b) Recommended graph topology

**[INFERRED]** (topology is ours; every primitive used is verified below).

Design rules from the brief: the LLM only appears in `compile_mandate` (NL → typed mandate) and
in provider-response parsing; **all** money math and ALLOW/BLOCK/ESCALATE decisions are a
deterministic domain service (`PolicyEngine`) called *inside* nodes. `authorize` is the single
chokepoint node for the final purchase; benchmark micro-payments run their own policy check
against the $1 benchmark pool inside the benchmark subgraph. Escalation = `interrupt()` (human
in the loop); policy-block freezes worker authority and still flows into `reconcile` so the
evidence ledger is always completed.

```mermaid
flowchart TD
    S((START)) --> CM[compile_mandate<br/>LLM + json_schema strict]
    CM -->|mandate valid| D[discover<br/>deterministic registry]
    CM -->|invalid / over budget| PB[policy_block]
    D -->|Send per x402 provider| B
    subgraph B[benchmark subgraph]
        BA[check_benchmark_policy] --> BP[pay_benchmark x402<br/>idempotent] --> BS[score_sample<br/>deterministic]
    end
    B --> SEL[select<br/>deterministic scorer]
    SEL --> AUTH{authorize<br/>PolicyEngine}
    AUTH -->|ALLOW| P[purchase<br/>Rain card or x402, idempotent]
    AUTH -->|BLOCK| PB
    AUTH -->|ESCALATE| ESC[escalate<br/>interrupt]
    ESC -->|human approves| P
    ESC -->|human rejects| PB
    P --> V[verify<br/>seeded test set]
    V -->|outcome ok| R[reconcile<br/>evidence ledger]
    V -->|provider requests more spend<br/>e.g. prompt injection| AUTH
    V -->|hard failure| ESC
    PB --> R
    R --> E((END))
```

The prompt-injection demo beat (step 6 of the brief) is the `V -->|new spend| AUTH` edge: the
malicious "$97 gift cards" request re-enters the *same* deterministic gate and gets BLOCK →
`policy_block` freezes the worker → `reconcile` records it. One gate, replayed on screen.

---

## (c) Minimal code per pattern

### State: TypedDict envelope + Pydantic domain values

**[VERIFIED]** LangGraph supports `TypedDict` (recommended by docs), `dataclass`, and Pydantic
`BaseModel` state; Pydantic state is documented as less performant, and checkpoint serialization
of Pydantic-heavy state has known bloat reports (langgraph issue #7714).
**[INFERRED]** recommendation: TypedDict for the graph state, with already-validated Pydantic
domain objects (Mandate, Quote, PaymentReceipt) stored as plain dicts (`model_dump()`) so
checkpoints stay small, JSON-serializable, and schema-drift-tolerant. Money as int cents.

```python
from typing import Annotated
from typing_extensions import TypedDict
from operator import add

class MissionState(TypedDict, total=False):
    mission_id: str
    mandate: dict                                  # CompiledMandate.model_dump()
    providers: list[dict]
    benchmarks: Annotated[list[dict], add]         # reducer: parallel Send branches append
    selected: dict
    policy_decision: str                           # "ALLOW" | "BLOCK" | "ESCALATE"
    payment: dict
    verification: dict
    events: Annotated[list[dict], add]             # append-only mini-ledger mirror
```

**[VERIFIED]** Keys written concurrently by parallel branches **must** have a reducer
(`Annotated[..., add]` / `add_messages`), otherwise `InvalidUpdateError`.

### Graph wiring, conditional edges, Send, Command

**[VERIFIED]** all APIs below (`langgraph.graph.StateGraph`, `langgraph.types.Send/Command`):

```python
from langgraph.graph import StateGraph, START, END
from langgraph.types import Send, Command

def route_after_authorize(state: MissionState) -> str:
    return {"ALLOW": "purchase", "BLOCK": "policy_block",
            "ESCALATE": "escalate"}[state["policy_decision"]]

def fan_out_benchmarks(state: MissionState):
    return [Send("benchmark", {"provider": p, "mission_id": state["mission_id"]})
            for p in state["providers"] if p["rail"] == "x402"]

builder = StateGraph(MissionState)
builder.add_node("compile_mandate", compile_mandate)
builder.add_node("benchmark", benchmark_subgraph)      # compiled subgraph as node
# ... other nodes ...
builder.add_edge(START, "compile_mandate")
builder.add_conditional_edges("discover", fan_out_benchmarks, ["benchmark"])
builder.add_conditional_edges("authorize", route_after_authorize,
                              ["purchase", "policy_block", "escalate"])
```

**[VERIFIED]** A node may instead return `Command(update={...}, goto="node")` to combine state
update + routing (`Command(goto=..., graph=Command.PARENT)` to jump out of a subgraph). Prefer
plain conditional edges where possible — they're easier to unit-test as pure functions.

### Subgraphs

**[VERIFIED]** A compiled subgraph passed to `add_node` shares overlapping state keys
automatically; use a wrapper function to translate when schemas differ. Subgraphs inherit the
parent checkpointer by default (`checkpointer=None` → per-invocation persistence, recommended);
`checkpointer=True` accumulates per-thread; `checkpointer=False` disables (breaks interrupts
inside the subgraph). **[INFERRED]** For the benchmark subgraph keep the default.

### PostgreSQL checkpointer + FastAPI lifespan

**[VERIFIED]** `AsyncPostgresSaver.from_conn_string()` is an async context manager and
`await checkpointer.setup()` must run once to create tables (`thread_id` ≤ 255 chars).
**[INFERRED]** wire-up — keep the context open for the whole app lifetime:

```python
from contextlib import asynccontextmanager
from fastapi import FastAPI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

@asynccontextmanager
async def lifespan(app: FastAPI):
    async with AsyncPostgresSaver.from_conn_string(settings.database_url) as cp:
        await cp.setup()                      # idempotent migrations, run once at boot
        app.state.graph = build_graph().compile(checkpointer=cp)
        yield

app = FastAPI(lifespan=lifespan)

# every invocation is keyed by mission:
config = {"configurable": {"thread_id": mission_id}}
result = await app.state.graph.ainvoke(inputs, config)
```

Passing a `psycopg_pool.AsyncConnectionPool` to the constructor is the alternative when you
already manage a pool; `serde=` accepts a custom serializer (e.g. `EncryptedSerializer`). **[VERIFIED]**

### Interrupts / human-in-the-loop (escalation path)

**[VERIFIED]** `interrupt()` pauses the run (requires checkpointer); payload must be
JSON-serializable; resume by re-invoking with `Command(resume=value)` on the **same thread_id**;
the interrupt surfaces as `result["__interrupt__"]` from `invoke`/`ainvoke`:

```python
from langgraph.types import interrupt, Command

def escalate(state: MissionState) -> dict:
    decision = interrupt({                       # value returned on resume
        "reason": "policy_escalation",
        "requested": state["selected"],
        "policy_context": state["policy_decision"],
    })
    return {"policy_decision": "ALLOW" if decision["approved"] else "BLOCK"}

# API layer: first call returns interrupt payload; approval endpoint resumes:
out = await graph.ainvoke(inputs, config)
if "__interrupt__" in out:
    payload = out["__interrupt__"][0].value      # show in UI
resumed = await graph.ainvoke(Command(resume={"approved": True}), config)
```

**[VERIFIED]** Critical semantics: on resume the node **re-runs from its top** (execution does
not continue at the interrupt line) → side effects before an `interrupt()` must be idempotent.
Never wrap `interrupt()` in a broad `try/except` (it is implemented via an exception); keep
interrupt order/count deterministic per node. Static `interrupt_before=["purchase"]` at compile
time is a good demo safety net.

### Streaming → FastAPI SSE

**[VERIFIED]** Stream modes: `values`, `updates`, `messages`, `custom`, `checkpoints`, `tasks`,
`debug`. Nodes emit custom timeline events via `get_stream_writer()`. `astream_events` v2 is
still supported; 1.2 introduced `stream_events(..., version="v3")` (typed projections) but it is
**experimental** — **[INFERRED]** use plain `astream` with mode tuples for the hackathon:

```python
from langgraph.config import get_stream_writer

async def purchase(state: MissionState) -> dict:
    writer = get_stream_writer()
    writer({"type": "payment.started", "mission_id": state["mission_id"]})
    ...

from fastapi.responses import StreamingResponse
import json

@app.post("/missions/{mission_id}/run")
async def run_mission(mission_id: str):
    config = {"configurable": {"thread_id": mission_id}}
    async def gen():
        async for mode, chunk in app.state.graph.astream(
            inputs, config, stream_mode=["updates", "custom"]
        ):
            yield f"event: {mode}\ndata: {json.dumps(chunk, default=str)}\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache",
                                      "X-Accel-Buffering": "no"})
```

**[VERIFIED]** With multiple modes, `astream` yields `(mode, chunk)` tuples. `updates` gives
`{node_name: state_delta}` — exactly what the live timeline UI needs.

### Node retries, timeouts, error handlers (langgraph ≥1.2)

**[VERIFIED]**:

```python
from langgraph.types import RetryPolicy, TimeoutPolicy, Command

builder.add_node(
    "purchase", purchase,
    retry_policy=RetryPolicy(max_attempts=3, backoff_factor=2.0,
                             retry_on=(httpx.HTTPStatusError, TimeoutError)),
    timeout=TimeoutPolicy(run_timeout=120),          # async nodes only
    error_handler=purchase_error_handler,            # runs after retries exhausted
)

def purchase_error_handler(state: MissionState, error) -> Command:
    return Command(update={"policy_decision": "ESCALATE",
                           "events": [{"type": "payment.failed", "err": str(error)}]},
                   goto="escalate")

builder.set_node_defaults(retry_policy=RetryPolicy(max_attempts=2))  # graph-wide
```

Default `retry_on` skips programmer errors (`ValueError`, `TypeError`, …) and retries HTTP 5xx
for `requests`/`httpx`. Sync nodes cannot take timeouts (compile-time error) — make nodes async.

### Idempotent side effects across checkpoint resumes

**[VERIFIED]** Durability modes on any invoke/stream call: `durability="exit" | "async" | "sync"`
(default `"async"`). After a crash/resume, the current node **replays from its start** — LLM
calls, HTTP calls, payments included. **[INFERRED]** policy for ProcureGraph:

- Run with `durability="sync"` (checkpoint written before each next step; payment graph > perf).
- Every external payment call takes a **deterministic idempotency key** derived from state, not
  from time/random: `f"{mission_id}:{node}:{provider_id}"`. Check-then-act against our own
  Postgres ledger before calling out:

```python
async def pay_benchmark(state, *, payments: PaymentsPort) -> dict:
    key = f"{state['mission_id']}:benchmark:{state['provider']['id']}"
    if (existing := await payments.find(key)):            # replay-safe short-circuit
        return {"benchmarks": [existing.receipt]}
    receipt = await payments.pay_x402(..., idempotency_key=key)
    return {"benchmarks": [receipt.model_dump()]}
```

- Ledger insert and receipt write happen in one ACID transaction; the x402/Rain adapters must
  also pass the key upstream so a retry after a sent-but-uncheckpointed payment dedupes remotely.

### OpenAI structured outputs (mandate compiler)

**[VERIFIED]** `with_structured_output` defaults to `method="json_schema"` (OpenAI Structured
Outputs API, supported by gpt-4o-mini); `strict=True` guarantees schema-exact output; Pydantic
schema in → validated Pydantic instance out; `include_raw=True` adds `raw/parsed/parsing_error`:

```python
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

class CompiledMandate(BaseModel):
    outcome: str
    budget_total_cents: int = Field(ge=0)
    pool_benchmark_cents: int
    pool_purchase_cents: int
    pool_contingency_cents: int
    deadline_seconds: int
    quality_target_pct: float

llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)
compile_llm = llm.with_structured_output(CompiledMandate, method="json_schema", strict=True)

async def compile_mandate(state: MissionState) -> dict:
    mandate = await compile_llm.ainvoke(state["raw_mandate"])   # -> CompiledMandate
    checked = PolicyEngine.validate_mandate(mandate)            # deterministic gate
    return {"mandate": mandate.model_dump(), "policy_decision": checked.decision}
```

**[INFERRED]** Strict mode rejects some schema shapes (all fields required, no open dicts,
limited unions) — keep mandate schemas flat with explicit fields; the LLM proposes numbers, the
`PolicyEngine` re-derives pool sums itself (never trust LLM arithmetic, per brief).

### Observability

**[VERIFIED]** Langfuse v3+/v4 SDK is OTel-native; LangGraph is traced exactly like LangChain —
pass the callback handler per invocation. **[INFERRED]** correlation-ID propagation via metadata:

```python
from langfuse.langchain import CallbackHandler   # langfuse 4.x import path — confirm at install

config = {
    "configurable": {"thread_id": mission_id},
    "callbacks": [CallbackHandler()],
    "metadata": {"mission_id": mission_id, "task_id": task_id},  # lands on traces
    "run_name": "procure-mission",
}
```

Because Langfuse v4 sits on OpenTelemetry, it can export into our existing OTel collector
(brief mandates OTel end-to-end); alternatively LangSmith (`LANGSMITH_TRACING=true`) or
`openinference-instrumentation-langchain` feed a plain OTel backend. **[VERIFIED]** known async
pitfall: OTel "Token created in different Context" warnings when handlers cross task contexts —
create the handler per request, not as a module global. Custom `get_stream_writer()` events
double as the UI timeline feed, so tracing and demo UX share one event vocabulary. **[INFERRED]**

---

## (d) Pitfalls checklist

1. **[VERIFIED]** Node replay on resume: everything before an `interrupt()` or after the last
   checkpoint re-executes. All payment nodes must be idempotent (ledger check + idempotency key).
2. **[VERIFIED]** `interrupt()` uses an internal exception — a broad `try/except` in the node
   swallows it and hangs the pattern. Catch specific exceptions only.
3. **[VERIFIED]** CVE-2025-64439: RCE in `langgraph-checkpoint` <3.0 JsonPlusSerializer "json"
   fallback. Our pins pull ≥4.1 — never downgrade.
4. **[VERIFIED]** `AsyncPostgresSaver.from_conn_string()` is a context manager; letting it exit
   in a startup hook closes the connection under the compiled graph. Hold it open in `lifespan`.
5. **[VERIFIED]** `.setup()` is not called automatically — no tables, cryptic first-run errors.
6. **[VERIFIED]** Pydantic models as top-level graph state: slower, checkpoint bloat, and only
   the graph *input* is validated. Use TypedDict + `model_dump()`ed values (see §c).
7. **[VERIFIED]** Everything in state must survive JsonPlusSerializer (ormsgpack + JSON
   fallback): no live clients, locks, or exceptions in state. Keep it primitives.
8. **[VERIFIED]** Parallel `Send` branches writing the same key without a reducer →
   `InvalidUpdateError` at runtime, not compile time. Reducers on `benchmarks`/`events`.
9. **[VERIFIED]** Timeouts only work on async nodes (compile-time error on sync); default
   durability is `"async"` — set `durability="sync"` explicitly for payment runs.
10. **[VERIFIED]** `stream_events`/`version="v3"` is experimental in 1.2 — don't build the SSE
    bridge on it days before a demo; use `astream` mode tuples (stable across 1.x).
11. **[VERIFIED]** `thread_id` must stay under 255 chars; use bare mission UUIDs.
12. **[INFERRED]** Don't put secrets (Rain card PANs, x402 keys) into state — checkpoints
    persist them to Postgres forever. Keep credentials in adapters; state holds references.
13. **[INFERRED]** Subgraph with `checkpointer=False` silently breaks `interrupt()` inside it.
14. **[VERIFIED]** Langfuse/OTel handlers as module globals cause cross-context token errors
    under asyncio — construct per request.

---

## (e) Testing patterns (100% node & edge coverage)

**[INFERRED]** strategy, built on verified APIs. Three layers, no live LLM or network anywhere:

**1. Nodes as pure(ish) functions.** Nodes take state and injected ports (LLM port, payments
port, clock) via closures/factories — call them directly, no LangGraph runtime needed:

```python
async def test_compile_mandate_blocks_over_budget():
    node = make_compile_mandate(llm=StubMandateLLM(budget_total_cents=9_700_00))
    out = await node({"raw_mandate": "buy gift cards", "mission_id": "m1"})
    assert out["policy_decision"] == "BLOCK"
```

Stub the LLM at the *port* boundary (a fake returning canned `CompiledMandate` fixtures from
`tests/fixtures/*.json`). For chains that need a real `BaseChatModel`, langchain-core ships
`GenericFakeChatModel` / `FakeListChatModel` (confirm import path at install). Use `AsyncMock`,
never `MagicMock`, for async ports.

**2. Routers as pure functions = edge coverage.** Every conditional edge is a named function;
parameterize over its full output range so each edge target is a test case:

```python
@pytest.mark.parametrize("decision,target", [
    ("ALLOW", "purchase"), ("BLOCK", "policy_block"), ("ESCALATE", "escalate")])
def test_route_after_authorize(decision, target):
    assert route_after_authorize({"policy_decision": decision}) == target
```

Plus a **topology lock test** so refactors can't silently drop an edge:

```python
def test_graph_topology():
    g = build_graph().compile()
    edges = {(e.source, e.target) for e in g.get_graph().edges}
    assert ("authorize", "policy_block") in edges           # etc. for all edges
```

**3. Path tests through the compiled graph.** Compile with `InMemorySaver` + stub ports; run
each end-to-end path (happy, block, escalate-approve, escalate-reject, injection-block) and
assert the visited node sequence from `updates` streaming:

```python
async def test_injection_is_blocked():
    graph = build_graph(ports=stub_ports(injected_response=GIFT_CARD_ATTACK)) \
        .compile(checkpointer=InMemorySaver())
    visited = [node async for node, _ in run_collecting_updates(graph, HAPPY_INPUTS)]
    assert "policy_block" in visited and visited.index("purchase") < visited.index("policy_block")

async def test_escalation_resume():
    cfg = {"configurable": {"thread_id": "t1"}}
    out = await graph.ainvoke(ESCALATION_INPUTS, cfg)
    assert out["__interrupt__"][0].value["reason"] == "policy_escalation"
    out = await graph.ainvoke(Command(resume={"approved": False}), cfg)
    assert out["policy_decision"] == "BLOCK"
```

**Resume/idempotency test (the one that matters for payments):** stub payments port raises
after "payment sent" on first call; re-invoke same `thread_id`; assert exactly one ledger row.

Coverage bookkeeping: nodes/routers are plain functions → `coverage.py` measures them like any
code; the topology test plus one path test per router branch gives edge coverage that coverage
tooling can't see on `add_conditional_edges` mappings. CI needs no Postgres for these
(InMemorySaver); one integration test against dockerized Postgres exercises
`AsyncPostgresSaver.setup()` + resume.

---

## Sources

- PyPI: [langgraph](https://pypi.org/project/langgraph/), [langgraph-checkpoint-postgres](https://pypi.org/project/langgraph-checkpoint-postgres/), [langchain-openai](https://pypi.org/project/langchain-openai/), [langfuse](https://pypi.org/project/langfuse/)
- [Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api) · [Use graph API (retries/timeouts/errors)](https://docs.langchain.com/oss/python/langgraph/use-graph-api) · [Persistence](https://docs.langchain.com/oss/python/langgraph/persistence) · [Durable execution](https://docs.langchain.com/oss/python/langgraph/durable-execution) · [Streaming](https://docs.langchain.com/oss/python/langgraph/streaming) · [Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts) · [Subgraphs](https://docs.langchain.com/oss/python/langgraph/use-subgraphs)
- [Checkpoints reference](https://reference.langchain.com/python/langgraph/checkpoints) · [with_structured_output](https://reference.langchain.com/python/langchain-openai/chat_models/ChatOpenAI/with_structured_output) · [stream_events](https://reference.langchain.com/python/langgraph/pregel/main/Pregel/stream_events)
- [CVE-2025-64439 advisory](https://github.com/langchain-ai/langgraph/security/advisories/GHSA-wwqv-p2pp-99h5) · [checkpoint bloat issue #7714](https://github.com/langchain-ai/langgraph/issues/7714)
- [Langfuse LangChain/LangGraph integration](https://langfuse.com/integrations/frameworks/langchain) · [Langfuse OTel](https://langfuse.com/integrations/native/opentelemetry)
- [LangChain/LangGraph 1.0 announcement](https://www.langchain.com/blog/langchain-langgraph-1dot0)

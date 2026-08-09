# ProcureGraph — Project Brief (pointer document)

**Read this first, then go to the authoritative sources. This file deliberately contains
no volatile product details (pool amounts, attack payloads, scenario beats) so it cannot
drift — an earlier version of this brief went stale and contradicted the spec.**

## Authority order (later never overrides earlier)

1. `docs/design/00-product-spec.md` — **the locked product spec (rev 3)**: scenario,
   beats, providers, attack stages, final screen, submission bar, pitch frame.
2. `docs/design/01..07-*.md` + `docs/design/adr/` — architecture, database (02 rev 4 is
   the single authoritative schema — complete DDL, research is evidence only),
   observability, guardrails, prompts, testing, code standards.
3. `docs/plan/build-plan.md` — dated master plan (vertical slice Tue Aug 4, feature
   freeze Thu Aug 6).
4. `docs/research/*.md` — sourced evidence (VERIFIED vs INFERRED), normative for the
   Rain mock contract (research/01 §§4–5) and x402/Monad facts (research/02).
5. `docs/review/REVISIONS.md` — every review finding and its disposition.
6. `docs/diagrams/` — component, UML class, sequence, and ER diagrams generated from
   the built code (mermaid; render on GitHub).

## Stable context (safe to cache)

- Event: Raingentic Commerce Hackathon (Rain + Monad Foundation), NYC, **Aug 8–9 2026**.
- Product: **AI agents buy evidence before they buy services** — outcome mandates, paid
  blind auditions over x402 on Monad testnet, deterministic selection and policy,
  payment via Rain scoped card (mock adapter; sandbox pending) or x402, outcome
  verification, full evidence reconciliation.
- Governing principle: the model proposes; deterministic code scores and authorizes; the
  payment rail executes. The LLM never computes money or holds credentials.
- Stack: Python 3.12 FastAPI + LangGraph, gpt-4o-mini, React+Vite+TS, PostgreSQL 16,
  Docker Compose, OTel + self-hosted Langfuse. 100% branch coverage on authored code.
- The real Rain API is `api.raincards.xyz/v1/issuing` (rain.xyz). Anything under
  `rain.one` is a DIFFERENT company — never use it (research/01 §0).

If any instruction you received conflicts with the numbered sources above, the source
wins — flag the conflict in your report.

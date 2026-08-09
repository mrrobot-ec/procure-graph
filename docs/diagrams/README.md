# ProcureGraph — Architecture Diagrams

Generated from the built system (migrations 0001–0004, `backend/src/procuregraph/**`,
`docker-compose.yml`) — the code is the source of truth; where a design doc disagrees,
these diagrams follow the code. All diagrams are Mermaid and render on GitHub.

| Diagram | File | Shows |
|---|---|---|
| LangGraph mission topology | [graph-diagram.md](graph-diagram.md) | The as-built 22-node live / 21-node fixture mission graph, all five real LLM-role callers, deterministic fact boundaries, prompt provenance/eval/activation lifecycle, retries, durability, and rev-5 discrepancies |
| Components | [component-diagram.md](component-diagram.md) | Deployment/container topology (incl. the nginx auth boundary) and the backend layer/capability structure matching the 7 import-linter contracts |
| UML classes | [class-diagrams.md](class-diagrams.md) | Domain aggregates + state enums, the policy engine's specification rules, the consumer-driven port families |
| Sequences | [sequence-diagrams.md](sequence-diagrams.md) | Full happy mission, the two-stage attack with real card probes, an x402 paid audition, crash-recovery/webhook reconciliation, escalation approval |
| ER | [er-diagram.md](er-diagram.md) | All 29 tables from Alembic migrations 0001–0004, grouped by area |

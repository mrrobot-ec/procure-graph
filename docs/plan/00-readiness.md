# External Readiness — credentials, environment, and go-live checks

> Companion to build-plan.md. Rule: **external services plug in near the end;
> correctness architecture cannot be bolted on near the end.** Everything internal
> builds against mocks/fakes now; each external capability has a smoke test run EARLY
> (so credentials can't surprise us) and full integration LATE.

## Environment inventory (.env.example mirrors this)

**OpenAI** (needed for Tier-2 evals + live demo; CI uses fixtures only):
`OPENAI_API_KEY` (project-scoped, service account; API billing ≠ ChatGPT subscription),
`OPENAI_MODEL` (pinned). Verify: one Structured Outputs call with our exact schema;
one 25-call/60s burst within rate limits. One key serves all roles.

**Rain sandbox package** (awaiting organizers — likely more than a key):
`RAIN_API_BASE_URL`, `RAIN_API_KEY`, `RAIN_USER_ID` (pre-KYC test identity),
`RAIN_COMPANY_ID`, `RAIN_PRODUCT_ID`/`RAIN_PRODUCT_REF`, `RAIN_WEBHOOK_SECRET`,
sandbox funding/spending-power config, ACL entitlement, authorization-simulator
procedure. The docs-access code is a dev aid, never a runtime secret. **The single most
important organizer question: does the sandbox provide a test authorization/merchant
that can produce pending/completed/declined/reversed transactions?** If not, the
merchant-auth simulator stays mock and is labeled honestly.

**Monad / x402**: `MONAD_RPC_URL`, `MONAD_CHAIN_ID=10143`, `MONAD_USDC_ADDRESS`,
`X402_FACILITATOR_URL`, `X402_BUYER_PRIVATE_KEY`, `X402_SPARE_BUYER_PRIVATE_KEY`,
`X402_SELLER_ADDRESS`; self-hosted-facilitator rung adds
`X402_FACILITATOR_SIGNER_PRIVATE_KEY` (needs MON for gas). Never reuse one wallet
across buyer/seller/signer roles. Buyer needs USDC, not MON (facilitator pays gas).

**Public webhook endpoint** (gap surfaced 2026-08-04): Rain must reach
`https://<public-host>/webhooks/rain` — plan: cloudflared/ngrok tunnel from the demo
laptop; fallback: tiny staging deploy. Webhook test set: valid/invalid signature,
expired timestamp, duplicate id, same-id-different-payload, out-of-order, webhook vs
polling race, receiver restart replay.

**Langfuse** (self-hosted via compose; cloud fallback):
`LANGFUSE_HOST`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`,
`OTEL_EXPORTER_OTLP_ENDPOINT`.

**Local-only secrets** (generated, never external): `DATABASE_URL`,
`MIGRATOR_DATABASE_URL`, `LANGGRAPH_DATABASE_URL`, `APP_ENCRYPTION_KEY`,
`API_AUTH_SECRET`, `MOCK_RAIN_WEBHOOK_SECRET`. Separate Postgres roles per design/02 §8.

## Rain adapter conformance pass (runs once credentials arrive; disabled-by-default live tests)

authenticate → get balances/spending power → issue scoped card (idempotency key) →
retrieve card → allowed authorization → merchant-mismatch authorization → observe
transaction + webhook → freeze card → verify declined-while-frozen → retire card →
replay issuance with same key (must not duplicate). Passing this + the existing port
contract suite = integration done; failures adjust ONE infrastructure mapper, never
domain/application code.

## Minimum readiness gate (before the demo depends on live services)

1. OpenAI structured-output call succeeds (exact schema, pinned model).
2. 25-call eval burst within limits/time budget.
3. Buyer + spare wallets ≥ $2 testnet USDC; RPC returns chain 10143.
4. Facilitator `/supported` lists `eip155:10143` + `exact`.
5. Real $0.05 ExactFlow x402 audition settlement; receipt visible in explorer.
6. Payment-identifier replay does not double-charge.
7. Rain: list cards + spending power.        (post-sandbox)
8. Rain: issue → lock → cancel scoped card.  (post-sandbox)
9. Rain: authorization transaction visible.  (post-sandbox, or honest mock)
10. Rain webhook reaches the public endpoint. (post-sandbox)
11. One Langfuse trace spans FastAPI + LangGraph + OpenAI + HTTP + SQL with shared
    mission_id/trace_id/prompt-version/policy-verdict + working UI deep link.
12. Full compose stack cold-starts twice cleanly.

## Fixture set the demo depends on (no credentials required — build now)

Provider fixtures (ExactFlow/BudgetFlow/LegacyBatch), hidden audition set + disjoint
verification holdout, expected scores + deterministic tie-breaks, $97 over-budget and
$5 within-budget injection payloads, approve/reject fixtures, Rain webhook fixtures,
x402 success/rejected/timeout/duplicate fixtures, seeded IDs + fake clock, one known
settlement tx hash for explorer-link fallback.

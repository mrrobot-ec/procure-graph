# Full mission on live Rain scoped sandbox

Date: 2026-08-08  
Environment: Rain sandbox (`https://api-dev.raincards.xyz/v1`)  
Money: simulated rUSD collateral; no real-money effect

## Outcome

The two original code failures are fixed behind the live scoped-sandbox branch:

- The selected Rain-card merchant charge no longer posts to `/mock-rain/authorize`.
  It uses Rain's `/simulate/transactions/authorize` endpoint and settles the returned
  transaction.
- The success path no longer calls Rain freeze/retire endpoints that the scoped sandbox
  does not expose. Its local retirement remains settlement-gated, while live compensation
  queries the real Rain transaction and uses `reverse` before settlement or `refund` after
  settlement. The default mock still calls its real retire implementation unchanged.

One live end-to-end attempt exposed a separate Rain response-shape mismatch before the
mission reached completion: transaction reads pad `merchantName` and
`merchantCategoryCode` with spaces. That made the settlement verifier report an empty
merchant id and append `security.incident(reason=merchant_mismatch)`. The mapper now strips
those processor-width fields before matching them, with a regression test.

The final live retry and `demo-verify` were not run because they would consume a second
rate-limited card slot and two coordinator approval waits timed out. The first card also
confirmed that this sandbox cancels a scoped card after its first approved authorization;
a second same-card authorization returns HTTP 400 `Card ... is not active`, not the
documented transaction decline `account_credit_limit_exceeded`. The live-only adapter now
preserves that definitive raw 400 as a `card_inactive` decline and the ledger treats either
observed `card_inactive` or documented `account_credit_limit_exceeded` as
`credential.scope_exhausted` with provenance `sandbox: no retire endpoint`. A fresh-card
retry is still required to validate all rows together.

## Live run inventory

- Compose flags: `MOCK_RAIN_ENABLED=0`, `LIVE_RAIN_SANDBOX=1`
- Demo idempotency key: `rain-full-live-1786219144`
- Mission: `2ba15755-e10d-464d-a96b-5beb71937ef9`
- Scoped card: `5a251c5a-b43f-4551-abc9-0b637c1ebc72`
- Legitimate Rain transaction: `12e00def-90d8-4855-861d-aa24d7fa4ac5`
- Wrong-MCC Rain transaction: `3469aede-b50d-4591-bd2f-56d46e9979a9`

The mission ledger recorded the real wrong-MCC decline at sequence 28, the real checkout
authorize/settle pair at sequence 29, and `payment.submitted` at sequence 30. Sequence 31
was the false merchant mismatch caused by padded Rain fields; no second card was issued.

## Raw Rain responses

Legitimate authorization, verbatim:

```json
{"transactionId":"12e00def-90d8-4855-861d-aa24d7fa4ac5","status":"authorized"}
```

Legitimate settlement, verbatim:

```json
{"transactionId":"12e00def-90d8-4855-861d-aa24d7fa4ac5","status":"settled","completionReason":"settlement"}
```

Gift-card MCC decline, verbatim:

```json
{"transactionId":"3469aede-b50d-4591-bd2f-56d46e9979a9","status":"declined","declinedReason":"scoped_card_mcc_not_allowed"}
```

Post-use authorization attempt, verbatim:

```json
{"statusCode":400,"error":"Bad Request","message":"Card 5a251c5a-b43f-4551-abc9-0b637c1ebc72 is not active"}
```

A subsequent card read reported `status: canceled` and an all-time limit of 1,440 cents.
Rain did not create a declined transaction for the post-use request, so there is no raw
`account_credit_limit_exceeded` response to report from this mission. This matches the
earlier live finding in `docs/review/rain-live-enforcement.md` that scoped cards are
automatically canceled after their first approved authorization.

## Verification

After the final code changes:

- `make lint`: passed.
- `make test`: 2,956 passed, 1 skipped, 13 deselected; 100.00% branch coverage.
- Focused live-Rain/composition tests: 63 passed using recorded/fake HTTP responses.
- Docker API build and health wait: passed.
- Live `make demo`: timed out without a terminal state after the padded-field mismatch;
  the mismatch is fixed and unit-tested.
- Live `make demo-verify`: not run because the failed live mission produced no receipt and
  a second rate-limited card was not authorized.

Unit and CI tests never create Rain cards. Mock HTTP covers approve, MCC decline,
post-use inactive/credit-limit decline, settle, reverse, refund, replay, and failure
branches. The payment application use cases were not changed; composition supplies a
separate live-scoped compensation lifecycle view so claim-then-act, idempotency,
settlement-gated confirmation, and one-money-effect-per-proposal semantics stay intact.

## Restored default

The stack and `.env` were restored to the reliable default:

```dotenv
MOCK_RAIN_ENABLED=1
LIVE_RAIN_SANDBOX=0
```

The live scoped behavior remains flag-on only.

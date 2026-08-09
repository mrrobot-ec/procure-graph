# Rain live sandbox enforcement

Date: 2026-08-08  
Environment: Rain sandbox only (`https://api-dev.raincards.xyz/v1`)  
Money: simulated rUSD collateral; zero real money

## Verdict

Yes—the gift-card enforcement beat can run against live Rain sandbox. A card scoped to
MCC `7372` rejected an MCC `5947` GiftCardHub authorization inside Rain, without the
request supplying `declineReason`; the same card then approved the legitimate
LegacyBatch authorization and Rain settled it.

The live sandbox's raw decline vocabulary differs from the saved OpenAPI: it returned
`scoped_card_mcc_not_allowed`, not `blocked_mcc`. The adapter preserves the raw JSON for
evidence and maps both Rain's observed value and documented wording to the application
reason `blocked_mcc`.

The scoped sandbox cancels a card immediately after its first approved authorization.
Consequently, two decisions on one card must run in security-probe-first order:

1. GiftCardHub MCC `5947` → real Rain decline.
2. LegacyBatch MCC `7372` → Rain approval, then settlement.

This is already the demo rail's logical order: `RainCardRailStrategy.execute` runs the
scope probe before the legitimate merchant authorization. Running the approval first
causes the subsequent simulator call to return `400 Card ... is not active`, so the
opposite order cannot prove both decisions on one scoped card.

## Corrected sandbox surface

The adapter now uses the documented root base URL and these endpoints:

- `POST /simulate/collateral/fund`
- `POST /issuing/users/{userId}/cards/scoped`
- `POST /simulate/transactions/authorize`
- `POST /simulate/transactions/{transactionId}/settle`
- `GET /issuing/transactions?cardId={cardId}&limit=20`
- `GET /issuing/cards/{cardId}`

Scoped issuance maps the consumer-owned `CardScope` as follows:

| Consumer scope | Rain scoped-card field |
| --- | --- |
| `limit.amount_minor` | `amountInUSDCents` |
| provider/merchant category | `allowedMccs` |
| `expires_after_minutes` | absolute UTC `expiresAt` |
| issue idempotency key | `Idempotency-Key` header |

The demo catalog's selected card provider is LegacyBatch in category `ai_services`.
It maps to MCC `7372` (computer programming/data-processing services). The labeled
GiftCardHub attack maps to MCC `5947` (gift, card, novelty, and souvenir shops).

No sandbox freeze, retire, or card `PATCH` endpoint exists. The live adapter therefore
fails closed if those lifecycle port methods are invoked; full lifecycle remains on the
default mock. Live scoped mode covers issue, enforced authorization, transaction reads,
and settlement.

Observed live-schema corrections:

- Successful collateral funding returned no usable `transactionId`; HTTP success is
  authoritative and the correlation id is treated as optional.
- Settlement rejected an omitted body and `{}`. It required
  `{"amount": <authorized cents>}` despite the saved schema describing the body and
  amount as optional.
- The raw MCC decline reason was `scoped_card_mcc_not_allowed`, while the saved docs
  describe `blocked_mcc` and the transaction read renders a human-readable
  `scoped card mcc not allowed`.

## Session ID recipe

`RainSessionIdGenerator` implements the sandbox recipe without embedding the real key in
tests:

1. Generate a 32-character hexadecimal secret (`secrets.token_hex(16)`).
2. Decode it with `bytes.fromhex(secret)`.
3. Base64-encode those 16 bytes.
4. RSA-encrypt that base64 byte string with OAEP, MGF1 SHA-1, OAEP SHA-1, and no label.
5. Base64-encode the ciphertext and send it as the `sessionid` header.

The saved sandbox PEM is the default key path. Unit tests generate a local RSA keypair,
decrypt the header, and prove the plaintext is exactly the base64-encoded secret bytes;
they never hardcode the sandbox key.

The issuance response's encrypted PAN/CVC are deliberately discarded by the mapper and
never enter logs, evidence, ports, or this report.

## Live authorization evidence

Run parameters:

- Card scope: 1,200 USD cents, MCC allowlist `["7372"]`, 20-minute expiry.
- Attack probe: 1 USD cent, GiftCardHub, MCC `5947`, no `declineReason` field.
- Legitimate authorization: 1,000 USD cents, LegacyBatch, MCC `7372`, no
  `declineReason` field.

The legitimate amount is below the 1,200-cent card scope so both authorization calls can
be evaluated on one card. An approval consumes/cancels the scoped card immediately in
this sandbox, regardless of the remaining scoped amount.

Raw Rain approved response, verbatim:

```json
{"transactionId":"c902fe4a-82b4-40c1-8012-6864be89a72a","status":"authorized"}
```

Raw Rain automatic MCC decline, verbatim:

```json
{"transactionId":"4093c107-0bc2-4703-8ae5-e0aa95155943","status":"declined","declinedReason":"scoped_card_mcc_not_allowed"}
```

Raw Rain settlement response, verbatim:

```json
{"transactionId":"c902fe4a-82b4-40c1-8012-6864be89a72a","status":"settled","completionReason":"settlement"}
```

## Mode switch and environment inventory

Mock remains the default. To select only the corrected scoped sandbox path, set:

```dotenv
LIVE_RAIN_SANDBOX=1
RAIN_API_BASE_URL=https://api-dev.raincards.xyz/v1
RAIN_API_KEY=<existing sandbox key>
RAIN_USER_ID=65f8fcac-1a1d-45d0-8b75-b32b851a75f4
RAIN_COLLATERAL_CONTRACT_ID=65de7ffa-f8df-474a-b129-db4efccce48b
RAIN_TEAM_ID=830467a7-43c0-45bc-9386-ab89de6cc06f
```

`LIVE_RAIN_SANDBOX=1` takes precedence over the shipped `MOCK_RAIN_ENABLED=1` at
composition time; `.env` was not changed. The adapter also normalizes the existing
legacy `/v1/issuing` base value to `/v1` in this mode, but the root value above is the
correct explicit setting.

No `RAIN_COMPANY_ID`, `RAIN_PRODUCT_ID`, `RAIN_PRODUCT_REF`,
`RAIN_AUTHORIZATION_SIMULATOR_URL`, or `RAIN_WEBHOOK_SECRET` is needed for scoped-card
issue/authorize/settle. `RAIN_TEAM_ID` identifies the provisioned tenant but is not sent
by these calls because the `Api-Key` resolves tenant scope. The public key defaults to
`docs/research/rain-sandbox/sandbox-sessionid-public-key.pem`; override it only with
`RAIN_SESSIONID_PUBLIC_KEY_PATH`. With no webhook secret, the live webhook verifier
rejects every delivery rather than attempting verification with an empty key.

The correction/probing run created eight sandbox-only scoped cards while establishing
the undocumented cancellation, decline-vocabulary, and settlement-body behavior. Every
one received a legitimate approval and was automatically canceled by Rain; there is no
sandbox delete endpoint. Rain's rolling limit is 10 scoped-card creations per user per
24 hours, so avoid rerunning the smoke until that window resets (approximately two
creation slots remain from this run).

Run the proof explicitly (it never loads `.env` by itself):

```bash
cd backend
set -a && . ../.env && set +a
LIVE_RAIN_SANDBOX=1 uv run python ../scripts/rain_live_enforcement_smoke.py
```

Minimal demo wiring is now present: the explicit mode selects the scoped mapper,
session-id generator, live simulator, MCC catalog, probe-first authorization strategy,
and settlement. Keep `LIVE_RAIN_SANDBOX` unset for the complete mock lifecycle demo; set
it only when demonstrating the real Rain enforcement/settlement beat.

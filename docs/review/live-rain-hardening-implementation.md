# Live Rain deep-hardening implementation

Date: 2026-08-08

Status: priorities 1, 2, and 3 implemented and locally verified. The card-slot-burning
full-live end-to-end validation was deliberately not run; it remains the next coordinated step.

## Finding dispositions

| Finding | Disposition | Evidence of the implemented invariant |
| --- | --- | --- |
| B4 | Complete | Sandbox authorization requests carry durable `procuregraph` operation markers. Scoped-live reconciliation requires an exact idempotency marker, merchant, amount, and card stream; tagged probes and untagged/ambiguous scoped rows hold rather than release funds. Mirror tests cover probe-decline-then-crash and duplicate candidates. |
| S3 | Complete | Scoped live Rain settles first, then calls the payment-free, transaction-bound LegacyBatch fulfillment endpoint. The exact JSON object is bounded to 64 KiB and persisted as a provider-response artifact. Both OpenAI and fixture parser modes derive flags from that artifact, while live-scoped mission startup seeds no attack flags. |
| B5 | Complete | `CardRollbackPort` exposes typed inspect/reverse/refund operations, backed by distinct `reverse_payment` and `refund_payment` durable operation types. Compensation proves no effect, reversal, or refund at the issuer before releasing local funds; timeout, ambiguity, unsupported APIs, and unverified responses all hold funds. |
| B3 | Complete | Every active-scope and post-retirement probe uses a unique `probe_authorization` operation. The exact request and stable issuer idempotency key commit before authorization; proposal locking plus the unique operation prevents concurrent duplicate calls, and expired claims replay the same key. |
| S1 | Complete | Scoped issuance seals and persists the exact method, path, payload, idempotency header, and original `sessionid` in the claimed issue-card operation before POST. Recovery replays the persisted request byte-identically; a crash-after-accept test compares both HTTP bodies and session headers. |
| S2 | Complete | `prove_card_retirement` is a graph node between `retire_credential` and provider-response parsing/flag recording. It performs the issuer re-authorization proof under the durable probe claim and fails the graph step if the retired card authorizes. Terminal demo evidence collection is now read-only. |
| S9 | Complete | Application consumers use the issuer-neutral `CardAuthorizationPort`; `MerchantAuthSimulatorPort` remains a mock-only contract. Live Rain adapters no longer implement the mock simulator port. |
| S10 | Complete | Probe persistence moved to `infrastructure/db/card_probe_repository.py`, and claim/authorize/complete sequencing moved to the `ProbeCardAuthorization` application use case. The composition root now only constructs and wires those capabilities. |
| N2 | Complete | The former live Rain mapper was split into legacy, scoped-card, simulator, shared-support, and value-object modules behind the unchanged `LiveRainMapper` facade. Probe SQL/sequencing was removed from the composition god file, reducing `composition/rails.py` to wiring and deployment selection. |

## Failure-order mirrors

- Probe decline followed by proposal recovery: the probe cannot be selected and the reservation remains held.
- Concurrent probe callers: one durable claim produces one authorization.
- Crash after Rain accepts scoped issuance: recovery repeats the exact body, session, and idempotency identity.
- Refund timeout: proposal and reservation remain executing/reserved until verified recovery.
- Reverse/refund response loss: provider query proof finalizes the stranded operation before local release.
- Re-auth beat: the graph orders retirement, issuer proof, artifact parsing, and injection-flag recording.
- Real response honesty: LegacyBatch fulfillment is transaction-bound, idempotent, and parsed instead of using a preseeded live flag.

## Verification

- `make lint`: passed Ruff, format, mypy, all seven import contracts.
- `make test`: 3,044 passed, 1 skipped, 13 deselected; 100.00% statement and branch coverage.
- `providers-mock`: Ruff, format, mypy, and 81 tests passed at 100.00% statement and branch coverage.
- Live Rain conformance/full-live E2E: not run, so no Rain card slot was consumed.

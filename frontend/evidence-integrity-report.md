# Frontend evidence-integrity remediation

Date: 2026-08-08

Scope: all nine blocking findings in `docs/review/audit-frontend.md`, plus findings 12, 14, and 15, the complete compromise-off fixture seam, and the requested browser evidence.

## Per-finding evidence

1. **Signed mandate equals the wire request.** `src/components/NewMissionView.tsx` now constructs one typed `MissionCreateRequest`, serializes that exact object in `MANDATE TO BE SIGNED`, and passes the same object reference to `onCreate`. `NewMissionView.test.tsx` checks the edited slug, title, quality floor, deadline, categories, and preview-to-submit equality; `e2e/evidence-integrity.spec.ts` intercepts the real client request and compares the preview JSON to the POST body.

2. **Attack evidence is block-scoped and exactly correlated.** `src/state/viewModel.ts` creates one `AttackRecord` per `policy.blocked` event, with reasons/stats/proof scoped to that event. A proposal is attached only when merchant and amount match and the causal path is either direct adjacency or a matching `policy.escalated.merchantAmountDigest`; ambiguity fails closed. The shipped GiftCardHub block therefore never renders the unrelated LegacyBatch proposal, while `src/components/AttackView.tsx` hides the proposal panel when no match exists. Unit and Playwright tests cover direct, digest-linked, ambiguous, and wrong-merchant cases.

3. **Event hashes are no longer called a chain, and destinations are real links.** `Proof` models `eventHash` independently and has no chain field. `src/components/ProofDrawer.tsx` labels the value `EVENT HASH`, explicitly withholds chain verification because the SSE contract lacks previous-hash/anchor evidence, and renders settlement explorer destinations as actual `a[href]` controls. Trace values are hidden because no resolvable trace URL exists. Ledger rows open the exact event proof by immutable sequence. Unit and Playwright tests assert the absence of `HASH CHAIN` and the presence of an HTTPS explorer anchor.

4. **Every public event type is mapped deliberately.** `classifyRegister()` is an exhaustive switch over `MissionEvent['type']`; discovery/audition/policy/injection/agent/credential-decline types now land in visible trust registers instead of disappearing. Runtime bypass of the public union throws. Attack records also project the independent `credential.auth_declined` control, and `AttackView` renders its real payload, sequence, and proof action.

5. **Tournament claims stay untrusted until selection.** `src/state/projections.ts` uses a discriminated `TournamentRow`: discovery rows are `pending` with a claimed price, while authoritative decision and price exist only on scored `selection.completed` rows. `src/state/viewModel.ts` computes the next-valid comparison from integer minor units with deterministic price/provider ordering; `TournamentView` only renders the VM fact and performs no currency parsing.

6. **Financial facts reconcile or disappear.** `deriveOutcome()` takes benchmark and purchase spend from their named pool commitments, requires every commit to carry journal IDs, ties aggregate commitments to settlements and `mission.completed` totals, and checks spent plus remaining against the mandate budget. `MissionHeader` consumes integer-backed `ReconciledFinancials`; it no longer parses display currency or infers “evidence fees” as `total - purchase`. Unreconciled totals, benchmark, purchase, and remaining values stay hidden.

7. **SSE is runtime-validated and fail-closed.** `src/state/eventSchema.ts` defines a strict Zod discriminated union for every public event, including exact schema version, safe integer sequence, required data/proof fields, URLs/timestamps, and expected mission ID. `src/lib/sse.ts` closes invalid streams and routes them to `onInvalid`; the controller displays `SSE DATA REJECTED`. `timelineReducer` owns one mission, rejects cross-mission events, deduplicates sequence replay, and records sequence gaps. Unit tests run every shipped event through the runtime schema and cover malformed JSON, invalid safe integers, missing fields, wrong mission IDs, and reducer contamination; Playwright injects a syntactically valid malformed SSE envelope.

8. **REST snapshots are transport-only.** `buildMissionViewModel()` derives header money, quality, title, status, and mission ID solely from ledger events. The REST snapshot is retained only under `transport` and is never rendered as ledger evidence or given a proof affordance. Tests assert that a snapshot-only model has an empty ledger-derived header.

9. **Side navigation uses observed identity/telemetry.** `SideNav` receives the ledger-derived mission ID and reducer-derived sequence-gap count. It renders the real mission ID, hides a zero gap count, and reports observed sequence gaps instead of a hard-coded “0 dropped.” Transport interruption and schema rejection have distinct labels.

10. **Compromise-off fixture is clean.** The fixture filter removes credential decline, injection, policy block, and agent freeze events together. Unit and Playwright tests verify that no residual GiftCardHub/attack evidence remains when `simulate_compromised_model` is off.

12. **Proof drawer traps focus and makes the app inert.** The drawer sets the application background `inert` and `aria-hidden`, locks body scrolling, wraps Tab/Shift+Tab within the dialog, retains Escape/backdrop close, and restores prior focus/background state. Unit tests cover the focus loop, empty focusable set, restoration variants, and missing background; Playwright exercises the real loop and inert state.

14. **Dead paths/assets are removed and App is composition-only.** Retired `approvalCandidate` code/tests and unused hero/React/Vite assets are deleted. Unused runtime mission-request configuration and retired projection exports are gone. API/stream/reducer sequencing and mission-row projection moved into `src/hooks/useMissionController.ts`; `App.tsx` now composes views and routes proof/navigation actions.

15. **The non-persisting action is honestly labeled.** “Save as draft” is now “Discard” everywhere and still performs the existing cancel navigation.

## Verification

- `npm run lint`: pass, zero warnings.
- `npm run build`: pass; TypeScript app/node checks and Vite production build.
- `npm test -- --run --coverage`: 25 files / 90 tests; 100% statements (655/655), branches (623/623), functions (234/234), and lines (618/618).
- `npm run test:e2e`: 6/6 Chromium tests pass, including mandate field-to-wire equality, attack correlation, real proof links/focus containment, malformed SSE rejection, compromise-off absence, and reconnect/gap behavior.
- `docker compose up -d --build --wait web`: pass; web and dependencies healthy.
- Built-container fixture smoke at `http://127.0.0.1:4173/?fixture=1`: rendered mission ID `mission-demo`, hid the uncorrelated LegacyBatch proposal, rendered the GiftCardHub credential-decline control, exposed the real ExactFlow explorer URL, omitted hash-chain language, and showed the `Discard` action.

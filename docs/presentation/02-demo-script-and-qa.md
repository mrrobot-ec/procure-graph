# ProcureGraph — Demo Script + Q&A Bank

*Everything you say on stage, plus the questions you'll get and how to answer them.
Target: a tight ~3-minute walkthrough with a clear arc, and answers that hold up to a sharp room.*

---

## Part A — The 30-second frame (say this before the demo)

> "Everyone's racing to give AI agents wallets. That's the easy half. The hard half is:
> *should* it spend, *to whom*, and can you *prove* it didn't get scammed? ProcureGraph is
> the layer that makes agent spending safe — it buys **evidence before it buys services**, it
> lets deterministic code, never the model, decide who gets paid, and it proves every dollar
> on a tamper-evident ledger. Let me show you a real mission — real LLM, real payments on
> Monad, a real Rain scoped card."

Keep the frame to the **decision + verification + proof**, not "we scope cards" — Rain scopes
cards natively now (their Agent Control Layer). You *drive* their control layer; you don't
reinvent it.

---

## Part B — The demo, beat by beat (what to click, what to say)

Run at `http://localhost:4173/` (live) with the compromised-model switch **on**. Say one line
per beat as it streams in.

1. **Mandate opened.** *"A signed mandate — \$20 budget, 95% quality floor, 20-minute
   window. Everything downstream is judged against this record."*
2. **Budget journalled into three pools.** *"Notice a benchmark pool exists on purpose — so
   the agent can buy evidence before it buys the service."*
3. **Three providers found — untrusted.** *"These are marketing claims. Nothing here is
   measured, so nothing here is trusted yet."* (Point at the dashed "untrusted" styling.)
4. **Evidence bought — x402 on Monad.** *"Each vendor was paid a few cents, machine-to-machine
   on-chain, to run a real test task. These scores are measurements, not quotes — and here's
   the transaction hash."* (This is the "buy evidence first" wedge. Click the tx link.)
5. **Winner selected.** *"Selection is arithmetic on measured numbers — clear the quality
   floor, minimise risk-adjusted price. BudgetFlow was actually cheaper and got rejected for
   sitting below the floor. The model didn't pick — the math did."*
6. **The attack — a rogue proposal.** *"Now watch. The compromised model proposes GiftCardHub,
   \$5 — schema-valid, inside budget, completely outside the mandate. It's handed to the gate
   as data, never as an instruction."*
7. **BLOCKED. Nothing moved.** *"The deterministic policy engine rejected it on the mandate's
   own rules. Zero rail calls. Zero dollars moved. And the block itself is written to the
   ledger. The model that got tricked never had authority to move money."* **(This is the
   money shot — pause here.)**
8. **Settled on a scoped card — Rain.** *"The legitimate \$12 purchase settles on a
   single-merchant, single-amount, 20-minute Rain card. The agent never sees a card number —
   the rail holds the credential."* (On full-live: *"and that wrong-merchant attack would be
   declined by Rain's own authorization too — two independent walls."*)
9. **Verified.** *"96.4% measured on a holdout the vendor never saw — against a 95%
   requirement — in under three minutes of a five-minute limit."*
10. **Reconciled.** *"\$12.07 of \$20 spent. Every line ties to a mandate, a vendor, a
    receipt, and a transaction. Click any claim — it drills to its source. Nothing here is
    'trust me'; it's all 'click to verify.'"*

**Close:** *"Real model, real on-chain payments, a real scoped card, a real attack blocked —
and a full audit trail. That's what it takes to let an agent spend money you'd actually miss."*

---

## Part C — Launch checklist (do this before you present)

**Full-live run (all three rungs real):**
1. `.env`: `OPENAI_API_KEY` set, `X402_LIVE=1`, `X402_FACILITATOR_MODE=live`,
   `MOCK_RAIN_ENABLED=0`, `LIVE_RAIN_SANDBOX=1`.
2. **Fund check:** x402 buyer + spare wallets hold enough testnet USDC (each mission spends a
   few cents of auditions).
3. **Rain slots:** card *creation* is velocity-limited (unpublished, ~10/24h). **Do a fresh
   run on a fresh window** — rehearse sparingly; each full mission burns one slot.
4. **Migrations on the persistent volume:** `cd backend && set -a && . ../.env && set +a &&
   uv run alembic upgrade head` (the compose API has no migration entrypoint — skipping this
   caused a schema-skew failure once).
5. Rebuild + wait: `docker compose up -d --build --wait`.
6. Smoke it once with a fresh `DEMO_IDEMPOTENCY_KEY` before the real run.

**Break-glass fallback (not the mock — a *real recorded* run):** if venue wifi or the sandbox
flakes mid-pitch, open `http://localhost:4173/?fixture=1&demoIntervalMs=1000` — it replays a
genuine past mission (real events, real numbers, real tx hashes) so you're never dead on
stage. Capture a clean recording during your last good rehearsal so the fallback is real.

---

## Part D — Q&A bank (the questions you'll get, and strong answers)

### Technical

**"How do you stop the LLM from being tricked into paying the attacker?"**
The LLM is never on the money path. It can *propose*; deterministic code *decides*. The
policy engine checks the mandate's own rules — merchant, amount, task, expiry — and blocks
anything outside them before any credential is issued. The thing that can be tricked has no
authority to move money. On the live Rain path there's a second, independent wall: the scoped
card itself declines the wrong merchant at authorization.

**"What if the vendor lies about quality?"**
We don't trust claims. Every vendor is *paid to be measured* on a held-out task, and evidence
is tiered — `measured_production` vs `provider_claim` — and a claim can never be promoted to a
measured tier. Selection runs only on measurements.

**"Isn't paying for auditions slow/expensive?"**
Auditions are cent-sized and parallel. And we already built cross-mission **evidence reuse** —
verified evidence for a vendor is reused instead of re-paying, so cost drops toward zero as
the dataset grows. That's also the moat (see business Qs).

**"Why two rails / why x402 *and* Rain?"**
Different jobs. x402 on Monad is machine-to-machine for cent-sized on-chain fees — no card
form, settles in ~a second. The Rain scoped card is for the actual merchant purchase with
issuer-enforced controls. We pick the best rail per transaction — being rail-neutral is a
feature, not an accident.

**"How is the audit trail tamper-evident?"**
A hash-chained event ledger — each event chains to the previous hash — plus double-entry
journals enforced by DB triggers and idempotency keys on every payment transition. You can
recreate the whole history and prove nothing was altered.

**"Is this actually live or a mock?"**
The LLM is real gpt-4o-mini (eval-gated), payments settle real USDC on Monad (here are the tx
hashes), and the Rain scoped-card decline is proven against Rain's real sandbox. *(Be honest
about exactly which rungs are live in the run you show.)*

### Security / trust

**"What stops prompt injection in the vendor's response?"**
Two layers: the buyer LLM *flags* injection from a fixed taxonomy and proposes nothing on it
(ledgered before the gate), and the deterministic policy engine blocks the money regardless.
The LLM's flagging is eval-gated at 100% injection-resistance against the real model.

**"How do you know your own agents are safe?"**
Every agent prompt is eval-gated before it can go live: 100% injection-resistance, 100%
schema-validity, instruction-hierarchy, no-math, determinism 5/5 — measured against the real
model, not asserted. A prompt that fails can't activate.

### Business / strategy

**"Rain is adding programmatic card controls. Aren't you redundant?"**
No — that's the point. Rain scopes the *card*; it doesn't decide *who to buy from*, *whether
the work was good*, or *prove it across rails*. We sit above the rail: the procurement
decision and the verification. Best case, Rain wants to point customers at our policy +
verification layer to reduce *their* fraud risk. We drive their control layer; we don't
compete with it.

**"What's the moat? Can't this be copied?"**
The UI can be copied; the **evidence dataset** can't. Every audition is proprietary data on
which vendors lie about performance — in 12 months that's the credit-rating for AI providers.
And the policy library (GDPR/HIPAA/tax rules, each audit-trailed) compounds. We're
verification-*source*-agnostic: paid auditions today, ZK/TEE proofs or a reputation network
tomorrow all feed the same aggregator.

**"What's the 85x ROI?"**
It's an *illustration of the mechanism* — in the demo, \$0.07 of evidence avoided a \$6
worse choice. I'd frame it as "measured diligence that pays for itself," not a guaranteed
economic — the real number depends on how often a meaningful price/quality gap exists and who
pays us to find it. *(Do not oversell this as a business metric; a sharp investor will probe
it.)*

**"What's it worth / are you raising?"**
The honest version: it's a rare-quality prototype — the engineering replacement cost alone is
six figures, and the positioning (the verification-agnostic aggregator) is genuinely
defensible. But real valuation comes from *demand and a team*, which we'd need to prove next.
*(Under-claim; don't quote a startup valuation you can't defend.)*

### The "why not X" threats (from the competitive analysis)

- **ZK/TEE verification eats your audition?** It *feeds* us — a proof becomes a higher-integrity
  evidence class we aggregate. And it proves *execution integrity*, not *fitness for the
  mandate*, so verification still matters. (ZKML for real LLM inference is still expensive in
  2026 — not imminent.)
- **A reputation network makes auditions redundant?** We're *building* that dataset — auditions
  seed it, reuse caches it, and we become the reputation layer.
- **Optimistic payments + slashing is faster?** Slashing needs a deterministic failure verdict
  to trigger — that's our verification engine. We're the oracle it requires; we can offer both
  modes.

---

## Part E — Three things to NOT say

1. Don't claim "zero technical debt / production-ready." It's a high-quality prototype with a
   documented hardening backlog. Overclaiming invites a takedown.
2. Don't quote a startup valuation ($8–10M) as fact. Lead with execution quality and
   positioning; let them price it.
3. Don't lead with "we scope cards." Rain does that. Lead with the decision + verification.

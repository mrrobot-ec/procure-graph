# ProcureGraph — Frontend Redesign Brief (for the designer)

*Hand this to the designer. It says what the screen is for, who it's for, the jobs it must
do, and the feeling it must create — not how to build it.*

## One line

ProcureGraph is an autonomous agent that spends a company's money to buy services — and this
screen is the **glass box** that makes every decision it makes legible, provable, and
trustworthy to a human watching.

## Who's watching

Two audiences, same need:
- **Right now (hackathon):** judges who must believe, in ~3 minutes, that an AI is spending
  real money *safely*.
- **In production:** a treasury/ops person who will not let an agent touch a corporate card
  unless they can see exactly what it did and why.

Both are asking the same question: *"Can I trust this thing with money?"* The whole UI exists
to answer **yes, and here's the receipt.**

## The core idea the UI must sell

**The model proposes; deterministic code decides; the payment rail executes.** The AI never
moves money or holds a credential — it only suggests, and rigid rules approve or block. If the
design makes that separation *visible*, we win. If it looks like "an AI that pays for things,"
we lose. The emotional target is **calm control**, not flashy automation.

## The five jobs the screen must do

1. **Tell the mission as a story you can watch happen.** A mission moves through beats —
   mandate created → providers benchmarked → winner selected → payment authorized → service
   run → outcome verified → reconciled. This is a *timeline*, not a dashboard. It should feel
   like watching a decision unfold live (it streams over SSE), each beat landing as it happens.

2. **Make "it bought evidence before it bought the service" obvious.** The differentiator is
   that the agent *pays small fees to benchmark providers* (real on-chain micro-payments) and
   then picks the winner by **math, not vibes**. Show the tournament: candidates, their
   measured scores, the one that won, and the *number* behind it. The losing/floor-rejected
   provider should be visible too.

3. **Land the attack moment.** The signature beat: a provider tries a prompt-injection / gift-
   card scam, and the deterministic policy engine **blocks it before any money moves** — with
   machine-readable reasons, zero rail calls. This is the dramatic peak. It needs its own
   visual treatment: the threat, the block, the reasons, and "nothing was spent." (On the live
   Rain path there are *two* real blocks to show — the policy engine rejecting the proposal,
   and the Rain scoped card itself declining the wrong merchant.)

4. **Prove the outcome with real numbers.** At the end: quality achieved vs. the target (e.g.
   96.4% vs. 95%), total spent vs. budget, and a reconciliation that ties every dollar to a
   mandate, a provider, a receipt, and an on-chain transaction. These must read as *facts on
   the ledger*, with links to the actual blockchain explorer and trace — never as decorative
   stats.

5. **Let a skeptic drill into any claim.** Every number, every decision, every payment has a
   provenance trail (a hash-chained evidence ledger + distributed traces). A judge or auditor
   should be able to click any claim and see *where it came from*. "Trust me" is the enemy;
   "click to verify" is the product.

## UX principles (the non-negotiables)

- **Evidence-first, fail-closed.** Nothing is shown unless it's backed by a real ledger event.
  If the evidence isn't there, the claim is hidden — never faked. (This is already enforced in
  code; the design must honor it, not paper over gaps with placeholder numbers.)
- **Live, not loaded.** The mission streams in real time. Design for motion and arrival —
  events appearing, beats completing — with graceful reconnect.
- **Two visual registers.** *Untrusted* (what a provider/LLM said) and *authoritative* (what
  deterministic code decided and the ledger recorded) should look different. The user should
  always know which side of the trust line they're looking at.
- **Money is serious.** Restraint over spectacle. Clear typography, real figures, explorer
  links. It should feel like a payments/treasury tool a CFO would respect, not a crypto demo.
- **The trace is the hero, not chrome.** The proof drawer / evidence links are the product's
  soul. Make them first-class, not a hidden dev tool.

## What exists today (so the redesign improves, not restarts)

The current app already has: a live mission timeline, an evidence/proof drawer with trace
links, the tournament/selection view, the attack-blocked state, an outcome card with
ledger-backed totals, and on-chain settlement links. It's correct but utilitarian. The
redesign's job is to make it **legible and compelling** — to turn a correct evidence dump into
a story a non-technical judge can follow and *feel the safety of* — without breaking the
evidence-first, fail-closed contract underneath.

## What to give the designer with this brief

- A live run to watch (the demo) so they see the beats and the pacing.
- The list of real event types the timeline can show (from the ledger), so the design maps to
  data that actually exists.
- The two-audience framing above — design for the judge's 3 minutes *and* the ops person's
  audit, because they're the same trust need at different speeds.

## The one-sentence design goal

**Make an autonomous agent spending real money feel not scary but *auditable* — a glass box
where the model advises, the rules decide, the chain settles, and a human can verify every
step.**

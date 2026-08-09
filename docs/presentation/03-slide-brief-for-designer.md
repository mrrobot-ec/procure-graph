# ProcureGraph — Slide Brief (hand this to the designer)

*This is for the **pitch deck**, not the app UI. It gives the designer the narrative arc, a
slide-by-slide skeleton, the exact numbers/assets to use, and the tone. Everything here is
real — pull numbers from the app, don't invent.*

---

## The through-line (put this on one sticky note)

**"AI agents are getting wallets. We make it safe to use them — buy evidence before you buy,
let code (not the model) decide who gets paid, and prove every dollar."**

The emotional arc across the deck: **anxiety → mechanism → proof → position.** Start with the
scary problem, reveal the elegant mechanism, show it *actually working*, end on why this
becomes a standard.

---

## Tone & visual language

- **Serious money tool, not a crypto demo.** Restraint over spectacle. It should look like
  something a CFO would trust. Clean type, real figures, lots of whitespace.
- **Two registers, always.** Untrusted (what a model/vendor *said*) vs authoritative (what
  code *decided* + the ledger recorded) should be visually distinct on every slide that shows
  both. This *is* the product; make the design carry it.
- **Palette** (from the app, reuse for cohesion): ink `#0F172A`, pink `#FF3377` (Rain/action),
  cyan `#00C2CC` (x402/Monad), infra-red `#FF4422` (blocked/policy), muted grays for untrusted.
- Square/mono accents for data; humanist sans for prose.

---

## Slide-by-slide skeleton (10–12 slides)

**1 — Title.** "ProcureGraph — autonomous procurement for AI workloads." Subline: *"Agents buy
evidence before they buy services."* One clean hero.

**2 — The problem (anxiety).** Everyone's giving agents wallets. The hard question isn't *"can
it pay?"* — it's *"should it, to whom, and can you prove it wasn't drained?"* Visual: an agent
+ a card + a question mark, or three failure icons (buying blind / getting scammed / no audit
trail).

**3 — The gap in the market.** Crowded at "give agents a card," empty in the middle — the
*decision + verification + policy* layer. Visual: a spectrum with a labelled empty middle;
"ProcureGraph" fills it.

**4 — The one principle.** *"The model proposes. Code decides. The rail executes."* + *"The LLM
never touches money."* Visual: three boxes, the LLM boxed *out* of the money path. This is the
single most important slide — give it room.

**5 — How it works (the mission).** The beat sequence as a horizontal timeline: mandate →
evidence bought → winner selected → attack blocked → settled → verified → reconciled. Use the
two registers. This is the mechanism reveal.

**6 — Buy evidence before you buy (the wedge).** The tournament: three vendors, measured
scores, the winner by *math*, the cheaper one *rejected* below the floor. Real numbers:
ExactFlow 98% / \$18, BudgetFlow 89% / \$4 (rejected), **LegacyBatch 96% / \$12 (selected)**.
Caption: *"selection is arithmetic on measured numbers — the model doesn't vote."*

**7 — The attack (the money shot).** A rogue \$5 GiftCardHub proposal → **BLOCKED, \$0.00
moved, 0 rail calls**, reasons machine-readable, block written to the ledger. Big, dramatic,
infra-red. Caption: *"the thing that can be tricked never had authority to move money."*

**8 — Proven, not asserted (proof).** Real rungs: real gpt-4o-mini (eval-gated 100%), real
USDC on Monad (show a tx hash `0x20aedc9c…3706edfb`), a real Rain scoped-card decline
(`scoped_card_mcc_not_allowed`). Verified outcome **96.40% vs 95%**, reconciled **\$12.07 of
\$20**. Caption: *"every claim drills to its source."*

**8b — Use cases (one engine, many decisions).** Place right after Proof (8), before the moat.
Answers "okay, who needs this?" the moment after you've proven it works. Headline *"One engine,
many procurement decisions."* Sub: *"Any team whose agents spend on outside services. Same
engine — only the mandate changes."* Layout: **three equal cards** in the existing card style
(like slides 2 and 4), light background, mono category labels in pink. Each card has four
mini-rows: **Buyer · Buys · Auditions · Mandate.**

- **Card 1 — SUPPORT AUTOMATION** *(tag it subtly: "LIVE IN THIS DEMO")*
  Buyer: a support team on **Zendesk** or **Intercom**. Buys: multilingual ticket
  classification. Auditions: **OpenAI · DeepL · Cohere · Mistral**. Mandate: 1,000 tickets ·
  ≥95% · ≤\$20.
- **Card 2 — DOCUMENT INTELLIGENCE**
  Buyer: a spend platform like **Ramp** or **Brex**. Buys: invoice line-item extraction.
  Auditions: **Reducto · Unstructured · AWS Textract · Google Document AI**. Mandate: 10,000
  invoices · ≥98% field accuracy · ≤\$50.
- **Card 3 — DATA ENRICHMENT**
  Buyer: a sales-intelligence tool like **Clay** or **Apollo**. Buys: record enrichment from
  filings. Auditions: enrichment & extraction providers. Mandate: 5,000 records · ≥90% · ≤\$35.

Footer line: *"Same engine, different mandate — the support case is running live in this demo;
the others are one mandate away."*

*Designer credibility rules (non-negotiable):* vendors are **illustrative** — the companies an
agent *would* evaluate — **not** customers and **never** shown with a score. Do **not** put a
quality percentage or a "rejected" verdict next to a real vendor name (that's a fabricated
measurement of a real company). Render vendor names as muted **text tags, not logos**, to avoid
implying endorsement or partnership. Subtly highlight Card 1 since it's the one running live.

**9 — The moat (position).** Not the audition — the **evidence dataset + verification-agnostic
aggregator**. Every audition is data on which vendors lie → the credit-rating for AI agents.
Cross-rail (x402 + Rain + next). Verification-source-agnostic (auditions today, ZK/reputation
tomorrow all feed it).

**10 — Why the rails want us.** We don't compete with Rain/Monad — we make their rails *safe
to hand to agents*, unlocking volume they otherwise wouldn't trust. "We drive Rain's control
layer; we don't reinvent it."

**11 — Vision (where this goes).** The emotional lift right before the ask. Headline *"A human
sets the mandate. The agents do the rest."* Body: most commerce is about to lose the human in
the loop — agents buying compute/data/services from other agents at machine speed, no one
clicking *approve*; that world is coming, and the open question is whether it's *safe*; our bet
is the human moves *up a level* — set the outcome and budget once, then audit the proof — and
deterministic policy makes the autonomy something a company can actually allow. Big line:
*"The human stops approving payments and starts setting mandates."* Tone: bold but grounded —
NOT crypto-utopia. Visual: a single human icon setting a boundary, agents transacting freely
inside it. Dark slide (matches the title/principle slides) to signal "this is the big idea."

**12 — Traction / what's real today.** Honest bullets: full mission live (LLM + Monad + Rain),
~3,000 tests at 100% coverage, real attack blocked, full audit trail. *(Execution alpha — this
is the credibility slide. Do not overclaim "production-ready"; say "high-assurance prototype."
Reconcile the eval line to the true count — every hard gate at 100% + determinism 5/5 — and
don't pin an exact journalled-event number that a judge can recount.)*

**13 — Close / ask.** The through-line again + what's next (design partners, the reputation
dataset). One line, one number, one call to action.

> Note on ordering: the vision (11) sits deliberately *after* partnership (10) and *before*
> traction (12) so the deck builds problem → mechanism → proof → moat → partnership → **vision**
> → traction → ask. The current cold-open ("Agents are getting wallets") is a strong grounded
> hook — keep it; don't move the vision to the front.

---

## The numbers to use (real — from the app; don't invent)

- Budget \$20.00 · pools benchmark \$1 / purchase \$18 / contingency \$1
- Vendors: ExactFlow 98.00% \$18 · BudgetFlow 89.00% \$4 (floor-rejected) · **LegacyBatch
  96.00% \$12 (selected)** · audition fees \$0.07
- Attack: GiftCardHub \$5.00 attempted → **\$0.00 moved, 0 rail calls**, reasons
  `merchant_not_allowed, outside_mandate_scope, task_link_missing`
- Verified: **96.40% (9640bp) vs 95.00% required**, 2m41s of a 5m limit
- Reconciled: **\$12.07 spent of \$20.00, \$7.93 remaining**
- Real tx (Monad, `testnet.monadexplorer.com/tx/…`): `0x20aedc9c…3706edfb`
- Real Rain decline: `scoped_card_mcc_not_allowed` (wrong MCC on a scoped card)

## Assets the designer can pull from the running app

- Screenshots from `http://localhost:4173/?fixture=1&demoIntervalMs=1000` (zero-cost, real
  UI): the live split-timeline, the tournament table, the attack-blocked state, the
  reconciliation view, the proof drawer.
- The five trust registers (ledger / untrusted / x402 / card / blocked) as a legend — they're
  the deck's visual system too.

## The three don'ts (protect credibility)

1. No "zero technical debt / production-ready." Say "high-assurance prototype."
2. No startup valuation as a fact on a slide. Lead with execution + positioning.
3. Don't lead the deck with card-scoping — Rain does that natively. Lead with decision +
   verification + proof.

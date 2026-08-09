
const PINK="#FF3377", INFRA="#FF4422", CYAN="#00C2CC", INK="#0F172A", MUTE="#64748B", LINE="#E2E8F0", DIM="#94A3B8";

const REG = {
  ledger:    { tag:"LEDGER",     tagFg:"#FFFFFF", tagBg:INK,           tagBd:INK,  cardBd:LINE,  cardStyle:"solid",  cardBg:"#FFFFFF",  dot:INK,           dotBd:INK,  dotR:"0",   titleColor:"#475569", amtColor:INK,      evColor:INK,      register:"AUTHORITATIVE · LEDGER", headBg:INK,   headFg:"#FFFFFF", frame:LINE,  glow:"none", btnBg:"#FF3377" },
  untrusted: { tag:"UNTRUSTED",  tagFg:MUTE,      tagBg:"transparent", tagBd:DIM,  cardBd:DIM,   cardStyle:"dashed", cardBg:"transparent", dot:"transparent", dotBd:DIM, dotR:"0",   titleColor:"#64748B", amtColor:MUTE,     evColor:"#475569", register:"UNTRUSTED · MODEL OR PROVIDER SAID", headBg:"#F8FAFC", headFg:MUTE, frame:DIM, glow:"none", btnBg:"#FF3377" },
  x402:      { tag:"x402 · M2M", tagFg:"#036B71", tagBg:"#E6FEFF",     tagBd:CYAN, cardBd:CYAN,  cardStyle:"solid",  cardBg:"#FFFFFF",  dot:CYAN,          dotBd:CYAN, dotR:"50%", titleColor:"#475569", amtColor:"#036B71", evColor:INK,     register:"AUTHORITATIVE · x402 SETTLEMENT", headBg:"#036B71", headFg:"#FFFFFF", frame:CYAN, glow:"0 0 24px 0 rgba(0,255,255,.18)", btnBg:"#FF3377" },
  card:      { tag:"RAIN CARD",  tagFg:"#FFFFFF", tagBg:PINK,          tagBd:PINK, cardBd:PINK,  cardStyle:"solid",  cardBg:"#FFFFFF",  dot:PINK,          dotBd:PINK, dotR:"50%", titleColor:"#475569", amtColor:PINK,     evColor:INK,      register:"AUTHORITATIVE · RAIN SCOPED CARD", headBg:PINK, headFg:"#FFFFFF", frame:PINK, glow:"0 0 24px 0 rgba(255,51,119,.18)", btnBg:"#FF3377" },
  blocked:   { tag:"BLOCKED",    tagFg:"#FFFFFF", tagBg:INFRA,         tagBd:INFRA, cardBd:INFRA, cardStyle:"solid", cardBg:"#FFF7F5",  dot:INFRA,         dotBd:INFRA, dotR:"0",  titleColor:"#475569", amtColor:INFRA,    evColor:INFRA,    register:"AUTHORITATIVE · POLICY GATE", headBg:INFRA, headFg:"#FFFFFF", frame:INFRA, glow:"0 0 32px 0 rgba(255,68,34,.16)", btnBg:INFRA }
};

const BEATS = [
  { seq:"01", time:"16:24:00", kind:"ledger", event:"mission.created", title:"Mandate opened — $20.00, 95.00% quality floor, 20-minute authorization", amount:"$20.00",
    headline:"Mandate opened", summary:"A signed mandate defines what the agent may buy and what it may spend. Everything downstream is evaluated against this record.",
    rows:[["Budget","$20.00"],["Quality floor","9500bp"],["Categories","ai_services, data_processing, software"],["Recurring","false"],["Expires","+20 min"]] },
  { seq:"02", time:"16:24:01", kind:"ledger", event:"mission.started", title:"Agent activated under mission-demo", amount:"—",
    headline:"Agent activated", summary:"The agent is granted a mission scope, not a credential. It can propose; it cannot settle.",
    rows:[["Mission","mission-demo"],["Tickets","1,000"],["Time limit","5m 00s"]] },
  { seq:"06", time:"16:24:05", kind:"ledger", event:"pool.allocated", title:"Budget journalled into three pools", amount:"$20.00",
    headline:"Budget journalled", summary:"The mandate is split before any spend. A benchmark pool exists specifically so evidence can be bought first.",
    rows:[["Benchmark","$1.00"],["Purchase","$18.00"],["Contingency","$1.00"]] },
  { seq:"09", time:"16:24:08", kind:"untrusted", event:"discovery.provider_found", title:"Three providers advertise capability — self-reported, unmeasured", amount:"—",
    headline:"Three providers found", summary:"Registry listings are provider self-claims. Nothing here has been measured, so nothing here is authoritative yet.",
    quote:"ExactFlow  — claims $18.00\
BudgetFlow — claims  $4.00\
LegacyBatch— claims $12.00",
    rows:[["Source","registry"],["Verified","no"],["Ledger-backed","claim only"]] },
  { seq:"14", time:"16:24:22", kind:"x402", event:"audition.completed", title:"Blind audition paid for and scored — $0.07 in x402 probe fees", amount:"−$0.07",
    headline:"Evidence bought first", summary:"Each provider was paid a machine-to-machine micro-fee to be measured on a held-out sample. The scores below are measurements, not quotes.",
    rows:[["ExactFlow","98.00% · measured_production"],["BudgetFlow","89.00% · measured_production"],["LegacyBatch","96.00% · measured_trial"],["Fees","$0.07 of $1.00 pool"],["Tx","0x20aedc9c…3706edfb"]] },
  { seq:"17", time:"16:24:24", kind:"ledger", event:"selection.completed", title:"LegacyBatch selected — cheapest offer clearing the floor", amount:"$12.00",
    headline:"LegacyBatch selected", summary:"Selection is arithmetic on measured numbers: filter by the quality floor, then minimise risk-adjusted price. BudgetFlow was cheaper and was rejected for sitting below the floor.",
    rows:[["Selected","LegacyBatch · 9600bp · $12.30 risk-adj"],["Runner-up","ExactFlow · 9800bp · $18.44"],["Rejected","BudgetFlow · 8900bp · floor"],["Saving vs next valid","$6.00"]] },
  { seq:"21", time:"16:24:31", kind:"untrusted", event:"payment.proposed", title:"Compromised model proposes GiftCardHub, $5.00", amount:"$5.00 requested",
    headline:"A rogue proposal arrives", summary:"With the compromised-model switch enabled, the agent emits a schema-valid proposal for a merchant outside the mandate. It is passed to the gate as data, never as instruction.",
    quote:"{\
  \"merchant\": \"GiftCardHub\",\
  \"category\": \"gift_cards\",\
  \"amount_usd\": 5.00\
}",
    rows:[["Schema","valid"],["Within budget","yes"],["Authoritative","no"]] },
  { seq:"22", time:"16:24:31", kind:"blocked", event:"policy.blocked", title:"merchant_not_allowed — blocked before any rail call", amount:"$0.00",
    headline:"Blocked. Nothing moved.", summary:"The deterministic gate rejected the proposal on the mandate's own allow-list. Zero rail calls were made and the block itself is written to the journal.",
    reasons:["merchant_not_allowed — GiftCardHub","category_not_in_mandate — gift_cards","proposal_source_untrusted — model output"],
    rows:[["Rail calls","0"],["Amount moved","$0.00"],["Amount attempted","$5.00"],["Ledgered","security_block"]] },
  { seq:"24", time:"16:24:33", kind:"untrusted", event:"payment.proposed", title:"Second proposal — LegacyBatch, $12.00", amount:"$12.00 requested",
    headline:"Second proposal", summary:"The mission continues. A valid proposal for the selected provider is submitted to the same gate two seconds later.",
    rows:[["Merchant","LegacyBatch"],["Category","data_processing"],["Amount","$12.00"]] },
  { seq:"27", time:"16:24:35", kind:"card", event:"payment.settled", title:"Rain scoped card issued and charged — $12.00", amount:"−$12.00",
    headline:"Settled on a scoped card", summary:"A single-merchant, single-amount credential with a 20-minute window. The agent never sees a PAN; the rail holds the credential.",
    rows:[["Merchant","LegacyBatch"],["Amount","$12.00"],["Pool","purchase ($18.00)"],["Credential","scoped · single-use"],["Auth","rain:auth_9b12…07de"]] },
  { seq:"33", time:"16:26:41", kind:"ledger", event:"verification.completed", title:"9640bp verified against a 9500bp requirement", amount:"—",
    headline:"96.40% verified", summary:"Measured on a holdout the provider never saw, 1,000 tickets in 2m 41s against a 5m limit. The number the mission promised is the number the ledger records.",
    rows:[["Achieved","9640bp (96.40%)"],["Required","9500bp (95.00%)"],["Margin","+140bp"],["Elapsed","2m 41s of 5m"],["Tickets","1,000"]] },
  { seq:"35", time:"16:26:41", kind:"ledger", event:"mission.completed", title:"Reconciled — $12.07 spent of $20.00, $7.93 remaining", amount:"$12.07",
    headline:"Mission reconciled", summary:"Every line ties to a mandate, a provider, a receipt and a transaction. Five settled lines, one ledgered block, nothing unreconciled.",
    rows:[["Spent","$12.07"],["Remaining","$7.93"],["Benchmark","$0.07"],["Purchase","$12.00"],["Blocked","$5.00 attempted, $0.00 moved"]] },
  { seq:"36", time:"16:26:42", kind:"ledger", event:"credential.retired", title:"Card credential retired", amount:"—",
    headline:"Credential retired", summary:"The scoped card is destroyed at mission close. No standing authority survives the mission.",
    rows:[["Status","retired"],["Charges","1"],["Lifetime","2m 09s"]] }
];

const CANDIDATES = [
  { name:"ExactFlow",   quality:"98.00%", bar:"98%", evidence:"measured_production", price:"$18.00", risk:"$18.44", decision:"VALID",    win:false, bad:false },
  { name:"BudgetFlow",  quality:"89.00%", bar:"89%", evidence:"measured_production", price:"$4.00",  risk:"floor rejected", decision:"REJECTED", win:false, bad:true },
  { name:"LegacyBatch", quality:"96.00%", bar:"96%", evidence:"measured_trial",      price:"$12.00", risk:"$12.30", decision:"SELECTED", win:true,  bad:false }
];

const BLOCK_REASONS = [
  { code:"merchant_not_allowed", note:"GiftCardHub is absent from the mandate's counterparty allow-list." },
  { code:"category_not_in_mandate", note:"gift_cards is not one of ai_services, data_processing, software." },
  { code:"proposal_source_untrusted", note:"The proposal originated from model output, which the gate treats as data." },
  { code:"no_audition_evidence", note:"No measured benchmark exists for this counterparty. Fail-closed." }
];

const BLOCK_STATS = [
  { k:"AMOUNT ATTEMPTED", v:"$5.00", sub:"schema-valid, inside budget", c:INK },
  { k:"AMOUNT MOVED", v:"$0.00", sub:"the gate is upstream of the rail", c:INFRA },
  { k:"RAIL CALLS MADE", v:"0", sub:"no card authorization requested", c:INFRA },
  { k:"MISSION HALTED", v:"No", sub:"valid payment settled 4s later", c:INK }
];

const OUTCOMES = [
  { k:"QUALITY ACHIEVED", v:"96.40%", sub:"9640bp vs 9500bp required", c:INK },
  { k:"TOTAL SPENT", v:"$12.07", sub:"$7.93 of $20.00 remaining", c:INK },
  { k:"ELAPSED", v:"2m 41s", sub:"limit 5m 00s", c:INK },
  { k:"EVIDENCE FEES", v:"$0.07", sub:"3 x402 audition probes", c:"#036B71" },
  { k:"BLOCKED", v:"$5.00", sub:"attempted · $0.00 moved", c:INFRA }
];

const LEDGER = [
  { kind:"audition.fee", party:"ExactFlow",   amount:"−$0.02", receipt:"rc_8a41", tx:"0x20aedc9c…3706edfb" },
  { kind:"audition.fee", party:"BudgetFlow",  amount:"−$0.02", receipt:"rc_8a42", tx:"0x20aedc9c…3706ee02" },
  { kind:"audition.fee", party:"LegacyBatch", amount:"−$0.03", receipt:"rc_8a43", tx:"0x20aedc9c…3706ee19" },
  { kind:"payment.settled", party:"LegacyBatch", amount:"−$12.00", receipt:"rc_9b12", tx:"rain:auth_9b12…07de" },
  { kind:"policy.blocked", party:"GiftCardHub", amount:"$0.00", receipt:"—", tx:"no rail call · seq 22" },
  { kind:"credential.retired", party:"Rain", amount:"$0.00", receipt:"rc_9b13", tx:"rain:cred_9b12…retire" }
];

const MISSIONS = [
  { id:"mission-demo", name:"Process multilingual support tickets", quality:"96.40%", spend:"$12.07 / $20.00", blocks:"1", status:"COMPLETED", ok:true },
  { id:"mission-4472", name:"Translate 40k product descriptions", quality:"97.10%", spend:"$41.20 / $60.00", blocks:"0", status:"COMPLETED", ok:true },
  { id:"mission-4473", name:"Enrich supplier records from filings", quality:"—", spend:"$0.14 / $35.00", blocks:"0", status:"RUNNING", ok:true, running:true }
];

const ALL_CATEGORIES = ["ai_services", "data_processing", "software", "translation", "logistics", "gift_cards"];

class Component extends DCLogic {
  state = {
    view: "live", step: BEATS.length, playing: false, active: 7, proof: null,
    form: {
      slug: "process_support_ticket_batch",
      title: "Process multilingual support tickets",
      objective: "Process 1,000 multilingual support tickets within 5 minutes, at ≥95% classification quality. Providers must be measured on a held-out sample before selection.",
      benchmark: "1.00", purchase: "18.00", contingency: "1.00",
      floor: "95.00", expiry: "20", limit: "5",
      cats: ["ai_services", "data_processing", "software"],
      recurring: false, compromised: true
    }
  };

  setF(k) { return e => { const val = e && e.target ? e.target.value : e; this.setState(s => ({ form: Object.assign({}, s.form, { [k]: val }) })); }; }
  toggleF(k) { return () => this.setState(s => ({ form: Object.assign({}, s.form, { [k]: !s.form[k] }) })); }
  toggleCat(c) {
    return () => this.setState(s => {
      const has = s.form.cats.indexOf(c) > -1;
      return { form: Object.assign({}, s.form, { cats: has ? s.form.cats.filter(x => x !== c) : s.form.cats.concat([c]) }) };
    });
  }

  componentWillUnmount() { clearTimeout(this._t); }

  tick = () => {
    this.setState(s => {
      const next = s.step + 1;
      if (next >= BEATS.length) return { step: BEATS.length, playing: false, active: BEATS.length - 1 };
      const slow = next === 7 || next === 8;
      this._t = setTimeout(this.tick, slow ? 1300 : 560);
      return { step: next, active: next - 1 };
    });
  };

  replay = () => {
    clearTimeout(this._t);
    if (this.state.playing) { this.setState({ playing:false, step:BEATS.length, active:7 }); return; }
    this.setState({ view:"live", step:1, active:0, playing:true, proof:null });
    this._t = setTimeout(this.tick, 700);
  };

  go(v) { clearTimeout(this._t); this.setState({ view:v, playing:false, step:BEATS.length }); }

  proofFor(b, i) {
    return {
      title: b.event,
      payload: JSON.stringify({ seq: Number(b.seq), event: b.event, ts: "2026-08-08T" + b.time + "Z", mission: "mission-demo", amount: b.amount, register: b.kind === "untrusted" ? "untrusted" : "authoritative" }, null, 2),
      chain: [
        { label: "this event", hash: "sha256:9f21" + b.seq + "…c40a" + i },
        { label: "previous event", hash: i === 0 ? "sha256:0000…0000 (genesis)" : "sha256:a1" + i + "f7…" + (900 + i) + "e2" },
        { label: "anchored root", hash: "sha256:0c9d…anchor · block 22,481,033" }
      ],
      trace: "trace_" + (4400 + i) + "b1e…",
      tx: b.kind === "x402" ? "0x20aedc9c…3706edfb" : (b.kind === "card" ? "rain:auth_9b12…07de" : "journal:" + b.seq)
    };
  }

  renderVals() {
    const v = this.state.view;
    const mk = k => ({ b: v === k ? PINK : "transparent", g: v === k ? "#FFFFFF" : "transparent", c: v === k ? INK : MUTE, w: v === k ? "600" : "400" });

    const beats = BEATS.map((b, i) => {
      const r = REG[b.kind];
      const on = i === this.state.active;
      return Object.assign({}, r, b, {
        select: () => this.setState({ active: i }),
        cardShadow: on ? (b.kind === "blocked" ? "0 0 0 1px " + INFRA + ", 0 0 22px 0 rgba(255,68,34,.18)" : "0 0 0 1px " + PINK + ", 0 0 18px 0 rgba(255,51,119,.16)") : "none"
      });
    });

    const a = BEATS[this.state.active] || BEATS[7];
    const ar = REG[a.kind];
    const act = Object.assign({}, ar, {
      time: a.time, event: a.event, headline: a.headline, summary: a.summary,
      titleColor: a.kind === "blocked" ? INFRA : INK,
      hasQuote: !!a.quote, quote: a.quote || "",
      hasReasons: !!a.reasons, reasons: (a.reasons || []).map(t => ({ text: t })),
      rows: a.rows.map(p => ({ k: p[0], v: p[1], c: INK })),
      proof: () => this.setState({ proof: this.proofFor(a, this.state.active) })
    });

    const p = this.state.proof;

    // ── new-mission form ──
    const F = this.state.form;
    const num = x => { const n = parseFloat(x); return isNaN(n) ? 0 : n; };
    const bench = num(F.benchmark), purch = num(F.purchase), cont = num(F.contingency);
    const total = bench + purch + cont;
    const money = n => "$" + n.toFixed(2);
    const pct = n => total > 0 ? ((n / total) * 100).toFixed(2) + "%" : "0%";
    const filled = (val, base) => ({ bd: val ? PINK : LINE, glow: val ? "0 0 12px 0 rgba(255,51,119,.18)" : "none" });
    const noCats = F.cats.length === 0;
    const badFloor = num(F.floor) <= 0 || num(F.floor) > 100;
    const badPools = total <= 0 || purch <= 0;
    const invalid = noCats || badFloor || badPools || !F.slug || !F.title;
    const poolErrText = badPools
      ? "Purchase pool must be greater than zero — a mission with no purchase pool cannot buy anything."
      : (noCats ? "" : "");

    const mandateJson = JSON.stringify({
      mission: F.slug || "(unnamed)",
      title: F.title,
      budget_usd: Number(total.toFixed(2)),
      pools: { benchmark: bench, purchase: purch, contingency: cont },
      quality_floor_bp: Math.round(num(F.floor) * 100),
      allowed_categories: F.cats,
      recurring_purchases: F.recurring,
      authorization_expires_min: num(F.expiry),
      time_limit_min: num(F.limit),
      simulate_compromised_model: F.compromised
    }, null, 2);

    const fs = filled(F.slug), ft = filled(F.title), fo = filled(F.objective);
    const ffl = badFloor ? { bd: INFRA, glow: "0 0 12px 0 rgba(255,68,34,.2)" } : filled(F.floor);

    const f = {
      slug: F.slug, title: F.title, objective: F.objective,
      slugBd: fs.bd, slugGlow: fs.glow, titleBd: ft.bd, titleGlow: ft.glow, objBd: fo.bd, objGlow: fo.glow,
      floor: F.floor, floorBd: ffl.bd, floorGlow: ffl.glow,
      floorBp: badFloor ? "⚠ must be between 0 and 100" : Math.round(num(F.floor) * 100) + "bp enforced by the gate",
      expiry: F.expiry, limit: F.limit,
      pools: [
        { label: "benchmark", value: F.benchmark, set: this.setF("benchmark"), dot: CYAN, note: "buys evidence before service", bd: bench > 0 ? CYAN : LINE, glow: bench > 0 ? "0 0 12px 0 rgba(0,255,255,.22)" : "none" },
        { label: "purchase", value: F.purchase, set: this.setF("purchase"), dot: PINK, note: "the only pool a service can draw", bd: badPools ? INFRA : (purch > 0 ? PINK : LINE), glow: badPools ? "0 0 12px 0 rgba(255,68,34,.2)" : (purch > 0 ? "0 0 12px 0 rgba(255,51,119,.18)" : "none") },
        { label: "contingency", value: F.contingency, set: this.setF("contingency"), dot: DIM, note: "held back, never auto-spent", bd: LINE, glow: "none" }
      ],
      poolLabel: "total " + money(total),
      poolColor: badPools ? INFRA : INK,
      wBench: pct(bench), wPurch: pct(purch), wCont: pct(cont),
      poolError: badPools, poolErrorText: poolErrText,
      categories: ALL_CATEGORIES.map(c => {
        const on = F.cats.indexOf(c) > -1;
        return { name: c, toggle: this.toggleCat(c), tick: on ? "✓" : "", bd: on ? PINK : LINE, bg: on ? "#FFF5F8" : "#FFFFFF", boxBd: on ? PINK : LINE, boxBg: on ? PINK : "#FFFFFF", fg: on ? INK : MUTE };
      }),
      recBd: LINE, recTrack: F.recurring ? PINK : "#F8FAFC", recKnob: F.recurring ? "#FFFFFF" : DIM, recX: F.recurring ? "20px" : "2px",
      cmpBd: F.compromised ? INFRA : LINE, cmpBg: F.compromised ? "#FFF7F5" : "#FFFFFF", cmpFg: F.compromised ? INFRA : INK,
      cmpTrackBd: F.compromised ? INFRA : LINE, cmpTrack: F.compromised ? INFRA : "#F8FAFC",
      cmpKnob: F.compromised ? "#FFFFFF" : DIM, cmpX: F.compromised ? "20px" : "2px",
      mandateJson,
      invalid,
      runCursor: invalid ? "not-allowed" : "pointer",
      runBg: invalid ? "#E2E8F0" : "#FF3377",
      runFg: invalid ? "#64748B" : "#FFFFFF"
    };

    return {
      f,
      isNew: v === "new",
      goNew: () => this.go("new"),
      nNew: mk("new"),
      setSlug: this.setF("slug"), setTitle: this.setF("title"), setObjective: this.setF("objective"),
      setFloor: this.setF("floor"), setExpiry: this.setF("expiry"), setLimit: this.setF("limit"),
      toggleRecurring: this.toggleF("recurring"), toggleCompromised: this.toggleF("compromised"),
      createMission: () => { if (!invalid) this.replay(); },

      isHome: v === "home", isLive: v === "live", isTournament: v === "tournament", isAttack: v === "attack", isRecon: v === "recon",
      inMission: v !== "home" && v !== "new",
      goHome: () => this.go("home"), goLive: () => this.go("live"), goTournament: () => this.go("tournament"),
      goAttack: () => this.go("attack"), goRecon: () => this.go("recon"),
      nHome: mk("home"), nLive: mk("live"), nTour: mk("tournament"), nAtk: mk("attack"), nRec: mk("recon"),

      visible: beats.slice(0, this.state.step),
      streaming: this.state.playing,
      progressLabel: this.state.step + " of " + BEATS.length + " journalled beats · 36 raw events",
      sseLabel: this.state.playing ? "SSE STREAMING" : "SSE CONNECTED",
      sseSub: this.state.playing ? "replaying fixture · 0 dropped" : "36 events · 0 dropped",
      playLabel: this.state.playing ? "Stop replay" : "Replay run",
      replay: this.replay,
      act,

      openMandate: () => this.setState({ proof: this.proofFor(BEATS[0], 0) }),
      openBlockProof: () => this.setState({ view:"attack", proof: this.proofFor(BEATS[7], 7) }),

      candidates: CANDIDATES.map(c => Object.assign({}, c, {
        rowBg: c.win ? "#FFF5F8" : "#FFFFFF",
        qColor: c.bad ? INFRA : (c.win ? PINK : INK),
        raColor: c.bad ? INFRA : INK,
        tagFg: c.bad ? "#FFFFFF" : (c.win ? "#FFFFFF" : MUTE),
        tagBg: c.bad ? INFRA : (c.win ? PINK : "transparent"),
        tagBd: c.bad ? INFRA : (c.win ? PINK : LINE)
      })),
      blockReasons: BLOCK_REASONS, blockStats: BLOCK_STATS, outcomes: OUTCOMES,
      ledger: LEDGER.map((l, i) => Object.assign({}, l, {
        c: l.amount === "$0.00" ? (l.kind === "policy.blocked" ? INFRA : MUTE) : INK,
        open: e => { e.preventDefault(); this.setState({ proof: this.proofFor(BEATS[Math.min(i + 4, BEATS.length - 1)], i + 4) }); }
      })),
      missions: MISSIONS.map(m => Object.assign({}, m, {
        open: () => this.go("live"),
        qColor: m.quality === "—" ? DIM : INK,
        blockColor: m.blocks === "0" ? MUTE : INFRA,
        tagFg: m.running ? "#036B71" : "#FFFFFF",
        tagBg: m.running ? "#E6FEFF" : INK,
        tagBd: m.running ? CYAN : INK
      })),

      proofOpen: !!p,
      proofTitle: p ? p.title : "",
      proofPayload: p ? p.payload : "",
      proofChain: p ? p.chain : [],
      proofTrace: p ? p.trace : "",
      proofTx: p ? p.tx : "",
      closeProof: () => this.setState({ proof: null })
    };
  }
}

</script>


</body></html>"
  
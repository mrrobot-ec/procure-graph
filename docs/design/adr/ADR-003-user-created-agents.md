# ADR-003: User-created agents with master-prompt-generated, eval-gated system prompts

Status: accepted · Date: 2026-08-03

## Context

Users must be able to create additional worker agents at runtime (e.g. a new "Data Vendor
Scout") by supplying a name, a natural-language description, and rules. Every agent needs a
system prompt, spending constraints, and observability. Hand-written prompts per agent do
not scale and drift in quality; unconstrained generated prompts are a security risk in a
system that moves money.

## Decision

1. **Agent Registry bounded context.** An `AgentDefinition` aggregate holds: name,
   description, user rules, status (`draft → evaluating → active → frozen`), and a
   reference to the active `PromptVersion`. **It holds NO spend authority** (rev 2,
   codex review A27/B18): budget envelopes live exclusively in separate human-approved
   `spend_grants` records (mission-scoped grants take precedence over org-level; see
   design/02 §3), which the policy engine reads at decision time.
2. **Prompts are generated, never free-typed.** A versioned MASTER PROMPT takes the user's
   description + rules and produces the agent's system prompt. Non-negotiable boilerplate
   is injected by code, not by the model: injection-defense preamble, data-vs-instruction
   delimiters, the no-spend-authority clause ("your output is a proposal; deterministic
   policy decides"), and the structured output contract.
3. **Eval gate before activation.** A candidate prompt version must pass the automated
   eval suite (schema-validity rate, golden-set extraction accuracy, injection-resistance
   tests) above configured thresholds before status can become `active`. Scores are stored
   per `PromptVersion` so quality is a number, not an opinion.
4. **No authority escalation path.** Generated prompts cannot name merchants, raise
   limits, or alter policy; the policy engine reads budgets/envelopes from the database,
   never from prompt text. Freezing an agent (e.g. after a blocked rogue proposal) is a
   database state change that dispatch respects regardless of prompt content.

## Consequences

- Creating an agent is a demo-able flow: describe → generate → eval scores appear →
  activate — strong differentiation, and it exercises the same guardrails as the core loop.
- Every prompt change is measurable and reversible (versioned, scored, auditable).
- Extra build cost is bounded: one aggregate, one generation service, one eval runner
  reusing the mission eval harness. Details in 05-prompts.md and 04-guardrails.md.

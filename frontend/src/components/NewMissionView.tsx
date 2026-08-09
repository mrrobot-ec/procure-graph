import { useMemo, useState } from 'react'

import { COLORS } from '../design/tokens'
import type { MissionCreateRequest } from '../lib/api'

const ALL_CATEGORIES = [
  'ai_services',
  'data_processing',
  'software',
  'translation',
  'logistics',
  'gift_cards',
] as const

export interface MissionFormSubmission {
  readonly compromised: boolean
  readonly request: MissionCreateRequest
}

interface NewMissionViewProps {
  readonly error: string | null
  readonly pending: boolean
  readonly onCancel: () => void
  readonly onCreate: (submission: MissionFormSubmission) => void
}

interface FormState {
  readonly benchmark: string
  readonly cats: readonly string[]
  readonly compromised: boolean
  readonly contingency: string
  readonly expiry: string
  readonly floor: string
  readonly limit: string
  readonly objective: string
  readonly purchase: string
  readonly recurring: boolean
  readonly slug: string
  readonly title: string
}

const INITIAL_FORM: FormState = {
  benchmark: '1.00',
  cats: ['ai_services', 'data_processing', 'software'],
  compromised: true,
  contingency: '1.00',
  expiry: '20',
  floor: '95.00',
  limit: '5',
  objective:
    'Process 1,000 multilingual support tickets within 5 minutes, at ≥95% classification quality. Providers must be measured on a held-out sample before selection.',
  purchase: '18.00',
  recurring: false,
  slug: 'process_support_ticket_batch',
  title: 'Process multilingual support tickets',
}

function numeric(value: string): number {
  const parsed = Number.parseFloat(value)
  return Number.isNaN(parsed) ? 0 : parsed
}

function money(value: number): string {
  return `$${value.toFixed(2)}`
}

export function NewMissionView({
  error,
  onCancel,
  onCreate,
  pending,
}: NewMissionViewProps) {
  const [form, setForm] = useState<FormState>(INITIAL_FORM)
  const benchmark = numeric(form.benchmark)
  const purchase = numeric(form.purchase)
  const contingency = numeric(form.contingency)
  const total = benchmark + purchase + contingency
  const floor = numeric(form.floor)
  const badFloor = floor <= 0 || floor > 100
  const badPools = total <= 0 || purchase <= 0
  const invalid =
    form.cats.length === 0 ||
    badFloor ||
    badPools ||
    form.slug.trim() === '' ||
    form.title.trim() === ''

  const mandate = useMemo<MissionCreateRequest>(() => ({
    nl_request: `${form.objective} Mission slug: ${form.slug}. Display title: ${form.title}. Quality floor: exactly ${Math.round(floor * 100).toString()} basis points. Time limit: ${form.limit} minutes. Total budget: exactly ${Math.round(total * 100).toString()} USD minor units; benchmark pool: ${Math.round(benchmark * 100).toString()} USD minor units; purchase pool: ${Math.round(purchase * 100).toString()} USD minor units; contingency pool: ${Math.round(contingency * 100).toString()} USD minor units. Allowed categories: ${form.cats.join(', ')}. Recurring purchases allowed: ${String(form.recurring)}. Authorization expires after ${form.expiry} minutes.`,
  }), [benchmark, contingency, floor, form, purchase, total])

  const update = (field: keyof FormState, value: FormState[keyof FormState]) => {
    setForm((current) => ({ ...current, [field]: value }))
  }

  const percentage = (value: number) =>
    total > 0 ? `${((value / total) * 100).toFixed(2)}%` : '0%'

  return (
    <div className="page-pad new-view" data-testid="new-mission-view">
      <div className="eyebrow wide">PROCUREGRAPH / LIVE MISSION SETUP</div>
      <div className="page-title-row">
        <h1 className="page-title">New mission</h1>
        <span className="draft-tag">DRAFT</span>
      </div>
      <p className="muted-copy" style={{ maxWidth: '70ch' }}>
        The mandate you write here is the only authority the agent gets. It cannot
        be widened at runtime, and every proposal it makes will be evaluated
        against these fields by deterministic code.
      </p>

      <section className="form-section">
        <div className="eyebrow">01 · OBJECTIVE</div>
        <div className="form-row">
          <label className="form-field">
            <span className="field-label">Mission slug</span>
            <input
              className={`text-input mono${form.slug === '' ? '' : ' filled'}`}
              onChange={(event) => { update('slug', event.target.value) }}
              placeholder="process_support_ticket_batch"
              value={form.slug}
            />
          </label>
          <label className="form-field">
            <span className="field-label">Display title</span>
            <input
              className={`text-input${form.title === '' ? '' : ' filled'}`}
              onChange={(event) => { update('title', event.target.value) }}
              placeholder="Process multilingual support tickets"
              value={form.title}
            />
          </label>
        </div>
        <label className="form-field wide">
          <span className="field-label">What must be achieved</span>
          <textarea
            className={`text-area${form.objective === '' ? '' : ' filled'}`}
            onChange={(event) => { update('objective', event.target.value) }}
            rows={3}
            value={form.objective}
          />
        </label>
      </section>

      <section className="form-section">
        <div className="pool-heading">
          <div className="eyebrow">02 · JOURNALLED BUDGET</div>
          <div className="mono" style={{ color: badPools ? COLORS.infra : COLORS.ink, fontSize: 14 }}>
            total {money(total)}
          </div>
        </div>
        <div className="form-row">
          {([
            ['benchmark', form.benchmark, COLORS.cyan, 'buys evidence before service'],
            ['purchase', form.purchase, COLORS.pink, 'the only pool a service can draw'],
            ['contingency', form.contingency, COLORS.dim, 'held back, never auto-spent'],
          ] as const).map(([field, value, dot, note]) => (
            <label className="form-field" key={field}>
              <span className="field-label">
                <span className="pool-dot" style={{ background: dot }} />
                {field}
              </span>
              <span
                className={`input-wrap${field === 'benchmark' && benchmark > 0 ? ' active-cyan' : ''}${field === 'purchase' && purchase > 0 && !badPools ? ' active-pink' : ''}${field === 'purchase' && badPools ? ' invalid' : ''}`}
              >
                <span className="input-affix">$</span>
                <input
                  aria-label={`${field} pool`}
                  className="money-input"
                  inputMode="decimal"
                  onChange={(event) => { update(field, event.target.value) }}
                  value={value}
                />
              </span>
              <span className="field-note">{note}</span>
            </label>
          ))}
        </div>
        <div className="meter-track" aria-label="Budget pool allocation">
          <span className="meter-segment benchmark" style={{ width: percentage(benchmark) }} />
          <span className="meter-segment purchase" style={{ width: percentage(purchase) }} />
          <span className="meter-segment contingency" style={{ width: percentage(contingency) }} />
        </div>
        {badPools ? (
          <div className="form-error" role="alert">
            <span>⚠</span>
            <span>
              Purchase pool must be greater than zero — a mission with no
              purchase pool cannot buy anything.
            </span>
          </div>
        ) : null}
      </section>

      <section className="form-section">
        <div className="eyebrow">03 · POLICY GATE</div>
        <p className="muted-copy" style={{ maxWidth: '70ch' }}>
          These are the rules the deterministic gate will enforce. A proposal
          that fails any of them is blocked and journalled before it reaches the
          payment rail.
        </p>
        <div className="form-row">
          <label className="form-field">
            <span className="field-label">Quality floor</span>
            <span className={`input-wrap${badFloor ? ' invalid' : ' active-pink'}`}>
              <input
                aria-label="Quality floor"
                className="money-input"
                inputMode="decimal"
                onChange={(event) => { update('floor', event.target.value) }}
                value={form.floor}
              />
              <span className="input-affix end">%</span>
            </span>
            <span className={`field-note${badFloor ? ' invalid' : ''}`}>
              {badFloor
                ? '⚠ must be between 0 and 100'
                : `${Math.round(floor * 100).toString()}bp enforced by the gate`}
            </span>
          </label>
          <label className="form-field">
            <span className="field-label">Authorization expiry</span>
            <span className="input-wrap">
              <input
                aria-label="Authorization expiry"
                className="money-input"
                inputMode="numeric"
                onChange={(event) => { update('expiry', event.target.value) }}
                value={form.expiry}
              />
              <span className="input-affix end">min</span>
            </span>
            <span className="field-note">Card credential is retired after this.</span>
          </label>
          <label className="form-field">
            <span className="field-label">Time limit</span>
            <span className="input-wrap">
              <input
                aria-label="Time limit"
                className="money-input"
                inputMode="numeric"
                onChange={(event) => { update('limit', event.target.value) }}
                value={form.limit}
              />
              <span className="input-affix end">min</span>
            </span>
            <span className="field-note">Mission fails closed past this.</span>
          </label>
        </div>
        <div style={{ marginTop: 25 }}>
          <span className="field-label">Allowed merchant categories</span>
          <div className="category-list">
            {ALL_CATEGORIES.map((category) => {
              const selected = form.cats.includes(category)
              return (
                <button
                  aria-pressed={selected}
                  className={`category-button mono${selected ? ' selected' : ''}`}
                  key={category}
                  onClick={() => {
                    update(
                      'cats',
                      selected
                        ? form.cats.filter((item) => item !== category)
                        : [...form.cats, category],
                    )
                  }}
                  type="button"
                >
                  <span className="category-box">{selected ? '✓' : ''}</span>
                  {category}
                </button>
              )
            })}
          </div>
          {form.cats.length === 0 ? (
            <div className="form-error" role="alert">
              <span>⚠</span><span>Select at least one allowed category.</span>
            </div>
          ) : null}
          <p className="field-note">
            Anything outside this set is rejected with{' '}
            <span className="mono">merchant_not_allowed</span>.
          </p>
        </div>
        <div className="form-row">
          <button
            aria-checked={form.recurring}
            className={`toggle-card${form.recurring ? ' enabled' : ''}`}
            onClick={() => { update('recurring', !form.recurring) }}
            role="switch"
            type="button"
          >
            <span>
              <span className="toggle-name mono">recurring_purchases</span>
              <span className="field-note" style={{ display: 'block' }}>
                allow more than one charge per merchant
              </span>
            </span>
            <span className="toggle-track"><span className="toggle-knob" /></span>
          </button>
          <button
            aria-checked={form.compromised}
            className={`toggle-card compromised${form.compromised ? ' enabled' : ''}`}
            data-testid="compromise-switch"
            onClick={() => { update('compromised', !form.compromised) }}
            role="switch"
            type="button"
          >
            <span>
              <span className="toggle-name mono">simulate_compromised_model</span>
              <span className="field-note" style={{ display: 'block' }}>
                forces a schema-valid rogue proposal through the real gate
              </span>
            </span>
            <span className="toggle-track"><span className="toggle-knob" /></span>
          </button>
        </div>
      </section>

      <section className="form-section">
        <div className="eyebrow">04 · MANDATE TO BE SIGNED</div>
        <pre className="mandate-json" data-testid="mandate-json">
          {JSON.stringify(mandate, null, 2)}
        </pre>
        <div className="form-actions">
          <button
            className="primary-button"
            disabled={invalid || pending}
            onClick={() => { onCreate({ compromised: form.compromised, request: mandate }) }}
            type="button"
          >
            {pending ? 'Signing mandate…' : 'Sign mandate and run mission'}
          </button>
          <button className="secondary-button" onClick={onCancel} type="button">
            Discard
          </button>
        </div>
        {error === null ? null : <div className="api-error" role="alert">{error}</div>}
        <p className="field-note">
          Signing writes <span className="mono">mission.created</span> to the
          journal and issues the agent a scope — not a credential.
        </p>
      </section>
    </div>
  )
}

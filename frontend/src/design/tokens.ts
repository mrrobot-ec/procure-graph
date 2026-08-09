export const COLORS = {
  canvas: '#F8FAFC',
  cardTint: '#FFF5F8',
  cyan: '#00C2CC',
  cyanDark: '#036B71',
  cyanTint: '#E6FEFF',
  dim: '#94A3B8',
  ink: '#0F172A',
  infra: '#FF4422',
  infraTint: '#FFF7F5',
  line: '#E2E8F0',
  mute: '#64748B',
  pink: '#FF3377',
  slate: '#475569',
  white: '#FFFFFF',
} as const

export const TYPOGRAPHY = {
  body: "'Archivo', Inter, sans-serif",
  mono: "'JetBrains Mono', monospace",
} as const

export interface RegisterTokens {
  readonly amount: string
  readonly button: string
  readonly cardBackground: string
  readonly cardBorder: string
  readonly cardBorderStyle: 'dashed' | 'solid'
  readonly dot: string
  readonly dotBorder: string
  readonly dotRadius: string
  readonly event: string
  readonly frame: string
  readonly glow: string
  readonly headerBackground: string
  readonly headerForeground: string
  readonly label: string
  readonly tagBackground: string
  readonly tagBorder: string
  readonly tagForeground: string
  readonly title: string
}

export const REGISTER_TOKENS: Readonly<Record<Register, RegisterTokens>> = {
  ledger: {
    amount: COLORS.ink,
    button: COLORS.pink,
    cardBackground: COLORS.white,
    cardBorder: COLORS.line,
    cardBorderStyle: 'solid',
    dot: COLORS.ink,
    dotBorder: COLORS.ink,
    dotRadius: '0',
    event: COLORS.ink,
    frame: COLORS.line,
    glow: 'none',
    headerBackground: COLORS.ink,
    headerForeground: COLORS.white,
    label: 'AUTHORITATIVE · LEDGER',
    tagBackground: COLORS.ink,
    tagBorder: COLORS.ink,
    tagForeground: COLORS.white,
    title: COLORS.slate,
  },
  untrusted: {
    amount: COLORS.mute,
    button: COLORS.pink,
    cardBackground: 'transparent',
    cardBorder: COLORS.dim,
    cardBorderStyle: 'dashed',
    dot: 'transparent',
    dotBorder: COLORS.dim,
    dotRadius: '0',
    event: COLORS.slate,
    frame: COLORS.dim,
    glow: 'none',
    headerBackground: COLORS.canvas,
    headerForeground: COLORS.mute,
    label: 'UNTRUSTED · MODEL OR PROVIDER SAID',
    tagBackground: 'transparent',
    tagBorder: COLORS.dim,
    tagForeground: COLORS.mute,
    title: COLORS.mute,
  },
  x402: {
    amount: COLORS.cyanDark,
    button: COLORS.pink,
    cardBackground: COLORS.white,
    cardBorder: COLORS.cyan,
    cardBorderStyle: 'solid',
    dot: COLORS.cyan,
    dotBorder: COLORS.cyan,
    dotRadius: '50%',
    event: COLORS.ink,
    frame: COLORS.cyan,
    glow: '0 0 24px 0 rgba(0,255,255,.18)',
    headerBackground: COLORS.cyanDark,
    headerForeground: COLORS.white,
    label: 'AUTHORITATIVE · x402 SETTLEMENT',
    tagBackground: COLORS.cyanTint,
    tagBorder: COLORS.cyan,
    tagForeground: COLORS.cyanDark,
    title: COLORS.slate,
  },
  card: {
    amount: COLORS.pink,
    button: COLORS.pink,
    cardBackground: COLORS.white,
    cardBorder: COLORS.pink,
    cardBorderStyle: 'solid',
    dot: COLORS.pink,
    dotBorder: COLORS.pink,
    dotRadius: '50%',
    event: COLORS.ink,
    frame: COLORS.pink,
    glow: '0 0 24px 0 rgba(255,51,119,.18)',
    headerBackground: COLORS.pink,
    headerForeground: COLORS.white,
    label: 'AUTHORITATIVE · RAIN SCOPED CARD',
    tagBackground: COLORS.pink,
    tagBorder: COLORS.pink,
    tagForeground: COLORS.white,
    title: COLORS.slate,
  },
  blocked: {
    amount: COLORS.infra,
    button: COLORS.infra,
    cardBackground: COLORS.infraTint,
    cardBorder: COLORS.infra,
    cardBorderStyle: 'solid',
    dot: COLORS.infra,
    dotBorder: COLORS.infra,
    dotRadius: '0',
    event: COLORS.infra,
    frame: COLORS.infra,
    glow: '0 0 32px 0 rgba(255,68,34,.16)',
    headerBackground: COLORS.infra,
    headerForeground: COLORS.white,
    label: 'AUTHORITATIVE · POLICY GATE',
    tagBackground: COLORS.infra,
    tagBorder: COLORS.infra,
    tagForeground: COLORS.white,
    title: COLORS.slate,
  },
}
import type { Register } from '../state/viewModel'

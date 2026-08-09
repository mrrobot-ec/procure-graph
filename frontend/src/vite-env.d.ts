/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string
  readonly VITE_FIXTURE_MODE?: string
  readonly VITE_SSE_BASE_URL?: string
}

interface ProcureGraphRuntimeConfig {
  readonly apiBaseUrl: string
  readonly fixtureMode: boolean
  readonly sseBaseUrl: string
}

interface Window {
  readonly __PROCUREGRAPH_CONFIG__?: Partial<ProcureGraphRuntimeConfig>
}

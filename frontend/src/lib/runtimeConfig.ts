export type AppMode = 'fixture' | 'live'

export interface RuntimeConfig {
  readonly apiBaseUrl: string
  readonly fixtureMode: boolean
  readonly sseBaseUrl: string
}

export interface AppConfig {
  readonly apiBaseUrl: string
  readonly mode: AppMode
  readonly sseBaseUrl: string
}

export function resolveAppConfig(
  search: string,
  env: ImportMetaEnv,
  runtime: Partial<RuntimeConfig> = {},
): AppConfig {
  const params = new URLSearchParams(search)
  const fixtureRequested =
    params.get('fixture') === '1' ||
    params.get('mode') === 'fixture' ||
    env.VITE_FIXTURE_MODE === '1' ||
    runtime.fixtureMode === true

  return {
    apiBaseUrl: runtime.apiBaseUrl ?? env.VITE_API_BASE_URL ?? '/api',
    mode: fixtureRequested ? 'fixture' : 'live',
    sseBaseUrl:
      runtime.sseBaseUrl ??
      env.VITE_SSE_BASE_URL ??
      runtime.apiBaseUrl ??
      env.VITE_API_BASE_URL ??
      '/api',
  }
}

export function missionStreamUrl(baseUrl: string, missionId: string): string {
  const root = baseUrl.replace(/\/$/u, '')
  return `${root}/missions/${encodeURIComponent(missionId)}/events`
}

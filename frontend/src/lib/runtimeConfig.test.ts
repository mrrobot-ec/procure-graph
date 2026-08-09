import { describe, expect, it } from 'vitest'

import { missionStreamUrl, resolveAppConfig } from './runtimeConfig'

describe('resolveAppConfig', () => {
  it('defaults normal entry to the live same-origin API', () => {
    expect(resolveAppConfig('', {} as ImportMetaEnv)).toEqual({
      apiBaseUrl: '/api',
      mode: 'live',
      sseBaseUrl: '/api',
    })
  })

  it('accepts explicit fixture query and build flags only', () => {
    expect(resolveAppConfig('?fixture=1', {} as ImportMetaEnv).mode).toBe('fixture')
    expect(resolveAppConfig('?mode=fixture', {} as ImportMetaEnv).mode).toBe('fixture')
    expect(resolveAppConfig('', { VITE_FIXTURE_MODE: '1' } as ImportMetaEnv).mode).toBe('fixture')
  })

  it('lets runtime configuration override build-time endpoints', () => {
    expect(
      resolveAppConfig(
        '',
        {
          VITE_API_BASE_URL: '/build-api',
          VITE_SSE_BASE_URL: '/build-sse',
        } as ImportMetaEnv,
        {
          apiBaseUrl: '/runtime-api',
          fixtureMode: true,
          sseBaseUrl: '/runtime-sse',
        },
      ),
    ).toEqual({
      apiBaseUrl: '/runtime-api',
      mode: 'fixture',
      sseBaseUrl: '/runtime-sse',
    })
    expect(
      resolveAppConfig('', { VITE_API_BASE_URL: '/build-api' } as ImportMetaEnv).sseBaseUrl,
    ).toBe('/build-api')
  })
})

describe('missionStreamUrl', () => {
  it('normalizes the base and encodes the mission id', () => {
    expect(missionStreamUrl('/api/', 'mission/one')).toBe('/api/missions/mission%2Fone/events')
  })
})

import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

const devApiProxy = process.env.VITE_DEV_API_PROXY

export default defineConfig({
  plugins: [react()],
  ...(devApiProxy === undefined
    ? {}
    : {
        server: {
          proxy: {
            '/api': { changeOrigin: true, target: devApiProxy },
          },
        },
      }),
  test: {
    // Playwright runs under its own runner per design/06 §4; never merge it with Vitest.
    exclude: ['e2e/**', 'node_modules/**'],
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    coverage: {
      provider: 'v8',
      // ALL authored code is in the denominator (design/06); every exclusion
      // below is enumerated and justified — nothing else may be added without
      // a reason next to it.
      include: ['src/**/*.{ts,tsx}'],
      exclude: [
        // test modules are not product code
        'src/**/*.test.{ts,tsx}',
        // vitest environment bootstrap + test-only fixture helpers
        'src/test/**',
        // DOM mount bootstrap: no logic beyond createRoot, exercised by `vite build`
        'src/main.tsx',
        // ambient type declarations only — no runtime statements
        'src/vite-env.d.ts',
        // generated OpenAPI declarations contain no authored runtime logic
        'src/lib/api-generated/**',
      ],
      reporter: ['text', 'json-summary'],
      thresholds: {
        branches: 100,
        functions: 100,
        lines: 100,
        statements: 100,
      },
    },
  },
})

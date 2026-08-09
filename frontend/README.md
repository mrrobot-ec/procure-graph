# ProcureGraph frontend

The normal entry is live: it creates and reads a mission through the generated
OpenAPI client, lets the operator set attack simulation while the mission is
still a draft, runs it, then subscribes to that mission's ledger SSE stream.
Use `/?fixture=1` only for the labeled deterministic fixture replay used by the
three Playwright journeys.

Runtime containers read `WEB_API_BASE_URL`, `WEB_SSE_BASE_URL`, and
`WEB_FIXTURE_MODE` through `runtime-config.js`; the
Compose defaults proxy both API and SSE traffic through same-origin `/api`.

`openapi-typescript` uses a package override because its stale TypeScript 5 peer range has not yet caught up with this repository's verified TypeScript 6 compiler.

This template provides a minimal setup to get React working in Vite with HMR and some Oxlint rules.

Currently, two official plugins are available:

- [@vitejs/plugin-react](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react) uses [Oxc](https://oxc.rs)
- [@vitejs/plugin-react-swc](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react-swc) uses [SWC](https://swc.rs/)

## React Compiler

The React Compiler is not enabled on this template because of its impact on dev & build performances. To add it, see [this documentation](https://react.dev/learn/react-compiler/installation).

## Expanding the Oxlint configuration

If you are developing a production application, we recommend enabling type-aware lint rules by installing `oxlint-tsgolint` and editing `.oxlintrc.json`:

```json
{
  "$schema": "./node_modules/oxlint/configuration_schema.json",
  "plugins": ["react", "typescript", "oxc"],
  "options": {
    "typeAware": true
  },
  "rules": {
    "react/rules-of-hooks": "error",
    "react/only-export-components": ["warn", { "allowConstantExport": true }]
  }
}
```

See the [Oxlint rules documentation](https://oxc.rs/docs/guide/usage/linter/rules) for the full list of rules and categories.

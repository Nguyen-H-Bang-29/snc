# SNC frontend

SvelteKit 3 + TypeScript SPA (`adapter-static`, fallback `200.html`), installable PWA. Contract: `../docs/SPEC.md`, `../docs/openapi.yaml`.

```sh
nvm use               # Node 26 (.nvmrc at repo root)
npm install
npm run dev           # proxies /api to $SNC_API_ORIGIN (default http://localhost:8000)
npm run gen:api       # regenerate src/lib/api/schema.d.ts after the OpenAPI changes on main
npm run check && npm run lint
npx vitest run        # unit
npx playwright test   # e2e against the production build, API stubbed with page.route
npm run build         # -> build/ (Caddy: try_files {path} /200.html)
```

Layout: `src/lib/api` (typed openapi-fetch client + RFC 9457 errors), `src/lib/{format,calendar,events}.ts`
(pure helpers, VND as integers, display tz Asia/Ho_Chi_Minh), `src/lib/components`, `src/service-worker`
(precaches the app shell; never caches `/api`). Imports use `#lib/....js` subpath imports with explicit extensions.
Env (`src/env.ts`, see `.env.example`): `PUBLIC_GOOGLE_ENABLED` (build-time, default off).
PWA icons: edit `static/icon.svg`, then `node scripts/gen-icons.mjs`.

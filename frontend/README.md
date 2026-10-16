# SAM frontend scaffold

Vite + React + TypeScript, feature-based structure. Standalone CodexImmortal Products
component; no CI/AX identifier. Scaffold only: no backend integration, generated API
client, or tests exist yet. Nothing here demonstrates model capability.

## Requirements

- Node.js >= 20.11 and npm
- (Only for `npm run generate:api`) the local SAM FastAPI backend running at `SAM_API_URL`

## Commands

| Command | Purpose |
|---|---|
| `npm install` | Install dependencies |
| `npm run dev` | Dev server at http://127.0.0.1:5173; proxies `/api` and `/events` to the backend |
| `npm run build` | Typecheck both tsconfigs, then production build |
| `npm run typecheck` | `tsc --noEmit` for app and node configs |
| `npm run lint` | Biome check, including import-boundary rules |
| `npm run test` | Vitest component/hook tests (`src/**/*.test.tsx`) |
| `npm run e2e` | Playwright (`tests/e2e`; not yet written) |
| `npm run generate:api` | Export backend `openapi.json`, then run orval into `src/api/generated` |

## Structure rules (enforced by biome, not just convention)

- `design-system` and `shared` are leaves; `features` never import each other; `app` composes.
- Import only `@/features/<name>`, never deeper paths.
- `src/api/generated` is machine-written by orval; regenerate after backend route changes —
  a stale frontend fails typecheck rather than silently drifting.
- `src/api/client.ts` is the only network boundary; no component-level `fetch`.

## Notes

- `api/generated` is empty until the backend exposes `/openapi.json`; the app runs without it.
- Session handling in `src/api/client.ts` is provisional pending the backend auth design.
- `VITE_*` variables are public by definition: never place secrets in them.
- The token palette targets WCAG 2.2 AA text contrast; re-verify after any color change.

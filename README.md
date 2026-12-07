# SNC

A private, mobile-first web app for a small circle of friends (about 40 people) to do two things:

- **Gatherings**: schedule events (badminton first, generic by design) and RSVP in one tap, with capacity,
  guests, a first-fit waitlist and weekly series.
- **Bills**: split a cost; each debtor pays the creditor directly by scanning a VietQR (or the creditor's own QR
  image) and marks it paid. Payment status is tracked with a full history.

Membership is by invite only. Members form an invite tree, and whoever invited you (or anyone above them) can
help you or cut you off. There is no admin panel. The UI is Vietnamese; money is integer VND.

The live deployment is at <https://snc.sarl>.

## How the project is organised

The contract comes first: [`docs/SPEC.md`](docs/SPEC.md) is the product and domain spec, and
[`docs/openapi.yaml`](docs/openapi.yaml) is the API. Backend and frontend are built against them, and tests on
both sides fail when the code and the contract disagree.

| Path | What |
|---|---|
| `docs/` | `SPEC.md`, `openapi.yaml`, `FINDINGS.md` (cross-team issues), `NEXT_ITERATION.md` (plan), `DEMO.md` (demo run sheet) |
| `backend/` | Python 3.12, FastAPI, SQLAlchemy 2 (async, psycopg 3), Alembic, Pydantic v2, Postgres 16 (`ltree`, `citext`) |
| `frontend/` | SvelteKit + TypeScript, static SPA (`adapter-static`), PWA; API types generated from `openapi.yaml` |
| `deploy/` | Fly.io: one app serving API and SPA, self-run Postgres, Cloudflare R2 for images. See [`deploy/README.md`](deploy/README.md) |

## Run it locally

You need Docker, [uv](https://docs.astral.sh/uv/) and Node 26 (`.nvmrc`).

Backend, from `backend/`:

```bash
cp .env.example .env                  # once
docker compose up -d --wait           # Postgres on :54329, Mailpit inbox on http://127.0.0.1:8025
uv run alembic upgrade head
uv run uvicorn snc.main:app --reload  # http://127.0.0.1:8000, API docs at /api/docs when SNC_DEBUG=true
uv run python -m snc.admin create-root you@example.com "Your name"   # the first member of a group
```

Frontend, from `frontend/`:

```bash
npm ci
npm run dev                           # http://localhost:5173, proxies /api and /media to the backend
```

Sign in at http://localhost:5173 with the root's email; the login code arrives in Mailpit. More on the frontend
in [`frontend/README.md`](frontend/README.md).

## Checks

```bash
# backend/
uv run ruff format . && uv run ruff check . && uv run pyright
uv run pytest --cov                   # needs Docker (testcontainers starts its own Postgres)

# frontend/
npm run check && npm run lint
npm run check:api                     # generated types match docs/openapi.yaml
npm test                              # Vitest, then Playwright
```

## Changing things

- **Contract first.** A behaviour change starts as a change to `SPEC.md` and `openapi.yaml`, then the code
  follows. After editing `openapi.yaml`, run `npm run gen:api` in `frontend/`.
- **`main` is always deployable.** A change that needs both a backend and a frontend half goes through a
  `feat/...` branch and reaches `main` in one merge; a change that stands alone goes to `main` by PR.
- **Deploys** are manual, from `main`: see [`deploy/README.md`](deploy/README.md).

The working rules in full, including how the backend and frontend worktrees coordinate through
`docs/FINDINGS.md`, are in [`CLAUDE.md`](CLAUDE.md) and [`backend/CLAUDE.md`](backend/CLAUDE.md).

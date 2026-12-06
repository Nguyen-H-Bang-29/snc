# Next iteration plan (drafted 2026-12-06, SPEC v0.10)

Working doc, not part of the contract. SPEC.md / openapi.yaml stay the source of truth.

## Where we are

| Area | State |
|---|---|
| main | SPEC v0.10. v0.9 + v0.10 commits **not pushed** (origin/main = v0.8). |
| backend | 6 commits ahead of v0.8; 18 of 44 operations implemented (OTP sign-in, getMe, tree, invites create, password reset links). **v0.10 (background OTP send) in progress, uncommitted**: 1 failing test (`test_health::test_failed_probe_reopens_for_a_full_window`), `test_server_errors.py` imports removed `delivery_problem`, 1 ruff E501, 8 pyright errors. Otherwise 258 tests pass. Local branch was rebased: differs from origin/backend (PR #1). |
| frontend | **Nothing committed**: the whole `frontend/` dir is untracked. SvelteKit SPA with home (calendar + debts) and login; typed client from OpenAPI. check, lint and 23 unit tests are green; schema.d.ts matches v0.10. Branch base is v0.9. |
| infra | Mail live (Resend, `mail.snc.sarl`). No Google OAuth client, no server, no `deploy/`, app host not chosen. |

## Pre-flight (do first, small)

1. **frontend: commit now.** Untracked work does not survive another object-store corruption. Then rebase onto main (v0.10).
2. **backend: finish v0.10** in the session that started it (health test, server_errors import, ruff, pyright), commit.
3. Push main; `git push --force-with-lease` backend (PR #1 retitle: it now reaches v0.10); push frontend.

## Decisions (2026-12-06)

- D1 **Events first.** Bills (C*, A7 payment methods, `listBanks`, pay-QR) are the iteration after.
- D2 Host: **`https://snc.sarl`** (apex). Local-only until deploy lands.
- D3 Hosting: **Fly.io**, region `sin`. Postgres **self-run on Fly** (`postgres:16` Machine + volume). SPEC v0.11 §1, §7.
- D4 Sign-in: **OTP + password**; Google off (404 when unconfigured, button hidden). SPEC v0.11 §4.
- Spec gaps settled in v0.11: per-IP limit 60 / IP / 15 min shared by OTP + password endpoints, client IP from
  `Fly-Client-IP`. `getBalances` needs no spec change: implement it for real (zeros until bills exist).

## Goal

> A real member is invited, signs in on `https://snc.sarl` and uses **gatherings** end to end.

## Backend brief (`snc-backend`, after rebasing onto main v0.11)

1. Finish and commit v0.10 (background OTP send) first.
2. v0.11: per-IP limiter (shared budget, `SNC_CLIENT_IP_HEADER`), Google 404 when unconfigured.
3. Identity: `passwordLogin`, `passwordSignup`, `setPassword`, `logout`, `updateMe` (display name only;
   bank fields with bills), `lookupInvite`, `listInvites`, `revokeInvite`, `listUsers`.
4. Events, all 9 (B1-B5, B7-B9), with property-style tests for the first-fit waitlist (B4).
5. `getBalances` real query. Leave all other bills ops stubbed.
6. Serve the SPA build (static + `200.html` fallback, cache headers per §7) behind a setting, so the API image can host it.

## Frontend brief (`snc-frontend`)

1. Commit the existing work now; rebase onto main v0.11; `npm run gen:api`.
2. `PUBLIC_GOOGLE_ENABLED` flag (off). Routes: `/i/[token]` (A2), `/login` password + OTP (A3),
   `/reset/[token]` (A9), `/me` (A8, logout), `/tree` (A4, A6), `/invites` (A1, A5),
   `/events/new` (B1), `/events/[id]` (B2-B9).
3. Home: debt card works against the real `getBalances` (zeros until bills).
4. Playwright: invite -> signup -> home; login (password, OTP); create event -> join -> waitlist promote.

## Deploy brief (on main, `deploy/`)

- `Dockerfile`, `fly.toml` (app, `sin`, release command `alembic upgrade head`), `db/fly.toml` (Postgres).
- Secrets via `fly secrets set`: `SNC_DATABASE_URL`, `SNC_SMTP_URL`, `SNC_MAIL_FROM`,
  `SNC_PUBLIC_BASE_URL=https://snc.sarl`, `SNC_CLIENT_IP_HEADER=fly-client-ip`.
- `fly certs add snc.sarl`; Cloudflare A/AAAA (DNS only) to the app's IPs. Then `snc.admin create-root`.
- Open: off-Fly destination for nightly `pg_dump` (e.g. Cloudflare R2 free tier, same account as DNS).

## Done when

- In-scope operations have no `not_implemented()`; `test_contract.py` green; ruff + pyright strict clean; coverage >= 80 %.
- Playwright e2e: invite -> signup -> home; login (password, OTP); create event -> join -> waitlist promote.
- Deployed; 2-3 real members invited and signed in on their phones.

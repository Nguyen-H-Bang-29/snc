# Next iteration plan: first real use (status 2026-12-07 02:10 UTC, SPEC v0.19)

Working doc, not part of the contract. SPEC.md / openapi.yaml stay the source of truth.
Previous plans (events, bills) are in git history: `git log -p -- docs/NEXT_ITERATION.md`.

## Where we are

| Area | State |
|---|---|
| main | SPEC v0.19 (cancelled events leave home), implemented by PRs #9 (backend) and #10 (frontend), merged 2026-12-07; **not deployed yet**. FINDINGS open: F8 (deploy leftovers). |
| backend | Bills, payment methods, media on R2, QR crop and groups are merged (PRs #6, #8). Only `googleStart` / `googleCallback` are still stubs (off by design, 404 without a client id). v0.19 list filter merged (PR #9). |
| frontend | Bills screens, payment methods, series / repeat UI, icon set are merged (PRs #4, #7). v0.19 home cleanup and the 360 px date/time fix merged (PR #10); the date/time pair still needs a look on a real phone. |
| infra | `https://snc.sarl`: Fly release v4, machine updated 2026-12-06 14:52 UTC, i.e. after PR #8 merged and before v0.19. The image carries no commit label, so "v0.18 is live" is inferred from the time, not checked. R2 media bucket and secrets provisioned (F8). No `sweep-media` machine yet. Mail and daily Drive backup live. |

## Goal

> A real badminton session is announced, joined, split and settled through the app by real members on their phones.

The bills iteration's code is done; its "done when" is not, because nothing has been used for real yet.

## Phase 1: v0.19 (F11)

~~Backend filter, frontend cleanup~~ merged 2026-12-07 (PRs #9, #10; F11 resolved). Left: redeploy
(`deploy/README.md`), then cancel an event on production and check that home drops it while its link still
opens it marked **Đã huỷ**.

## Phase 2: deploy leftovers (F8)

- Create the scheduled `sweep-media` machine as written in `deploy/README.md` (after the Phase 1 deploy, so it
  runs the current image).
- Bang: confirm the Cloudflare bootstrap token is revoked in the dashboard.
- Confirm what production runs: `list-groups` works there only from v0.18 on.

## Phase 3: acceptance with real people

1. **VietQR with real apps**: scan generated codes with at least 3 Vietnamese banking apps (e.g. Vietcombank,
   Techcombank, MB); bank, account, amount and memo must prefill. Unit tests can't prove this.
2. Prod smoke test: weekly event (4 weeks), join, edit "this and following", cancel one (gone from home), bill it,
   mark paid.
3. Invite 2-3 real members on their phones: the first real 360 px check.
4. Demo (`docs/DEMO.md`): create the demo root, seed on demo day, rehearse once. Needs v0.18 in production and
   item 1 for the app used on stage.

## Carried review follow-ups (LOW)

- backend: FastAPI `version` is still the literal `"0.9.0"` in `main.py`; take it from the contract.
- backend: `compose.yaml` still has the literal dev DB password; use `${SNC_DB_PASSWORD:-snc-dev-only}` (GitGuardian).
- backend: purge expired sessions / OTPs / ended impersonations (no such command in `snc.admin` yet).
- backend: single `Set-Cookie` on `impersonateUser` (not re-checked for this update).

## Done when

- F11 and F8 resolved; production runs v0.19 and that is verified, not inferred.
- No `not_implemented()` left except Google; contract test green; ruff + pyright strict clean; coverage >= 80 %.
- Playwright: host cancels an event and home no longer shows it.
- Real-app VietQR check passed (3 banks); a real badminton session settled through the app.

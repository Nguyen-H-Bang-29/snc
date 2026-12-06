# Cross-worktree findings

Things one worktree noticed about another (`backend`, `frontend`, `main`/contract, shared dev
environment). The owner acts on them; the finder does **not** patch the other tree.

Rules
- Lives on `main` only. Read it from the main checkout (`/home/bang/projects/snc/docs/FINDINGS.md`),
  not from a worktree's rebased copy, which may be stale.
- Append new entries at the top of **Open** with the next id. Give evidence the owner can verify
  (file:line, request/response, command), the expected behaviour with its SPEC/openapi reference,
  and how the finder is coping in the meantime.
- Owner resolves by moving the entry to **Resolved** with the fixing commit sha. If the finding is
  really a spec gap, resolve it with the spec change instead (SPEC changes happen on `main`).

## Open

_(none)_

## Resolved

### F1 · backend · `my_rsvp` returns the left row instead of null (2026-12-06)
- **Resolved** backend commit `fix: a left RSVP reads as no RSVP in my_rsvp (FINDINGS F1)`: `view()` and the listing skip `left` rows; the test now
  asserts null on leave, `getEvent` and `listEvents`.
- **From** frontend · **Owner** backend
- **Contract** `docs/openapi.yaml` EventSummary.my_rsvp: "The caller's RSVP, or null if none or
  left." SPEC §5 RSVP: leave sets `status = left`.
- **Observed** After `DELETE /events/{id}/rsvp`, the response's `my_rsvp` is the row with
  `status: "left"`. `GET /events/{id}` and `GET /events` do the same.
  - `src/snc/events.py` `view()`: `mine = next(r for r in rsvps if r.user.id == caller.user_id)`
    does not filter out `left`.
  - The listing's `mine` dict has the same issue.
  - `tests/test_events_api.py` (around line 230) asserts `my_rsvp.status == "left"`, so the test
    encodes the deviation.
- **Fix** Treat `left` as no RSVP in both places, then update the test.
- **Meanwhile** The frontend's `activeRsvp()` (`frontend/src/lib/rsvp.ts`) maps a left row to null,
  so it works with both shapes. Its e2e fake reproduces the current backend behaviour.

### F2 · env · shared dev DB written to concurrently (2026-12-06)
- **Resolved** (no code change) Confirmed: at 03:03:57 the backend set root's dev password once
  through a temporary session (`PUT /me/password` ends the user's other sessions, SPEC §4), which
  logged out the frontend's root session, and then ran `seed_dev.py`. Root now has a password, so the
  seed only signs in and never touches other sessions again. Reseeding needs a fresh DB, which is
  destructive: the backend will announce it here first.
- **From** frontend · **Owner** whoever runs seeds/scripts against `snc-dev-db-1` (likely backend)
- **Observed** At 2026-12-06 03:03:57–59 UTC, 7 users (Lan, Tuấn, Hà, Quân, Đức, Mai, Linh) were
  created in the dev DB while the frontend was running a live smoke test. The root user's freshly
  issued session (OTP sign-in at about 03:03:45) disappeared in the same window. The next request
  (`POST /events/{id}/repeat`) got 401. Retrying with a new session returned 201.
- **Ask** Announce reseeds or other destructive scripts here before running them, or run them
  against a separate database. Don't delete sessions of existing users as a side effect of seeding.
- **Likely cause** `backend/scripts/seed_dev.py` (8dd5ce5) needs root to have a password already, set
  with `PUT /me/password`. That call ends all of root's other sessions (SPEC §4), so it's working as
  specified, but it silently logs out anyone else using the dev DB as root.
- **Meanwhile** The frontend reads a 401 during a live smoke test as "session gone, re-sign-in",
  not as an app bug.

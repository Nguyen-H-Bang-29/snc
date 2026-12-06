# Next iteration plan: bills (drafted 2026-12-06, SPEC v0.12)

Working doc, not part of the contract. SPEC.md / openapi.yaml stay the source of truth.
The previous plan (events iteration) is in git history: `git log -p -- docs/NEXT_ITERATION.md`.

## Where we are

| Area | State |
|---|---|
| main | SPEC v0.12. PR #3 (backend) and #2 (frontend) merged 2026-12-06 (`a1bb9ad`); FINDINGS has no open entries. |
| backend | 405 tests, 96 % coverage. Done: sign-in (OTP, password), invites, tree, reset links, impersonation, events + RSVP/waitlist, `getBalances`, SPA serving. **Stubs (501):** all bills ops except `getBalances`, `listBanks`, `updateMe` with `bank`, `putPayQr` / `deletePayQr` / `getPayQr`, Google (404 by design). |
| frontend | 52 unit + 33 e2e. Done: home, login, invite, reset, welcome, me, invites, tree, events (list/new/detail), impersonation banner. **No bills or payment-method screens.** |
| infra | **Deployed 2026-12-06** (`a1bb9ad`): `https://snc.sarl` on Fly `snc-sarl` (1 machine, sin) + `snc-sarl-db`; health check passing, migrations ran as release command. Root user not created yet. Mail live. No off-Fly backup yet. |

## Phase 0: close the events iteration (before bills code lands)

Its "done when" is not met until real people use it.

1. ~~**First deploy**~~ done 2026-12-06. Remaining: `snc.admin create-root`, then the smoke test. Originally: from main: `fly deploy -c deploy/fly.toml --dockerfile deploy/Dockerfile --ha=false .`, then
   `snc.admin create-root`. Smoke test: OTP mail arrives (SPF/DKIM/DMARC pass), password sign-in, create event, join.
2. Invite 2-3 real members on their phones (360 px check in a real browser, which no review has done yet).
3. **Off-Fly backup before any money data exists**: nightly `pg_dump` from a scheduled Machine to the chosen
   destination (D5), plus one restore drill into a scratch DB.
4. Review follow-ups (LOW, from PR #2/#3 reviews):
   - backend: single `Set-Cookie` on `impersonateUser`; purge expired sessions / OTPs / ended impersonations;
     FastAPI `version` from the contract; dev DB password via `${SNC_DB_PASSWORD:-snc-dev-only}` (GitGuardian).
   - frontend: a 401 on a mutation (RSVP, event, invite actions) goes to `/login?next=` like loads do.
5. Worktrees fast-forward `backend` / `frontend` to main (merge commits kept their SHAs).

## Goal

> A member sets up how they receive money once, splits a badminton session's cost from the event page, and every
> debtor pays by scanning a VietQR that their banking app accepts, then taps **Đã trả**.

## Scope

**Backend**
- Payment methods (A7): `updateMe` bank fields (BIN must be in the snapshot, account name normalised), `putPayQr`
  (magic bytes, size, re-encode with Pillow, strip metadata), `deletePayQr`, `getPayQr` (own content type, `nosniff`),
  the `payment_method_in_use` 409 invariant. All stay 403 while impersonating (v0.12).
- `listBanks` from a committed snapshot under `src/snc/data/` with provenance in `data/README.md`.
- Bills: `previewBill` / `createBill` (largest-remainder split at 1,000 ₫, creditor residue, `exact` sum check,
  creditor-as-participant rule), `getBill` (shares + log), `listBills` (mine, `include_settled`), `replaceBill`
  (only while no share is paid), `voidBill`, `setShareStatus` (debtor or creditor), `getSharePayment`.
- VietQR: EMVCo MPM builder + CRC-16/CCITT-FALSE as a pure module. Property tests for the split invariant
  (`Σ shares + residue = total`) and golden payloads.

**Frontend**
- Me → "Nhận tiền": bank picker (search `listBanks`), account no / name, QR image upload with preview, remove.
- `/bills` (C8, show-settled toggle, create button), `/bills/new` (C1: equal/exact, live `previewBill`, participant
  picker from `listUsers`; no payment method → prompt instead of form), prefill from an event (B10).
- `/bills/[id]` (C2-C4, C6, C7): own share + QR rendered from the payload, copyable memo/amount for the image
  method, **Đã trả**, creditor toggles, history timeline, **Nhắc** share text, edit while unpaid, void.
- Home debt card links to the bills (C5).

**Acceptance with real apps:** scan generated VietQR codes with at least 3 different Vietnamese banking apps
(e.g. Vietcombank, Techcombank, MB) and confirm bank, account, amount and memo prefill. Unit tests can't prove this.

## SPEC v0.13 (adopted 2026-12-06): notes per worktree

Read SPEC §4 *VietQR*, *Bill numbers*, *Static QR* on main before starting.

**backend**
- G1 memo: implement the debtor-name ASCII fold exactly as §4 says (NFD, drop marks, `đ/Đ`, upper-case, collapse
  non-alnum, trim, cut to 25 with no trailing space). Golden tests: `Nguyễn Thị Ánh Đào`, a name that needs cutting,
  a name that folds to empty.
- G2 images: read dimensions from the header (Pillow `Image.open` is lazy) and 422 above 4096 x 4096 before
  `load()`; set `Image.MAX_IMAGE_PIXELS` accordingly; PNG → PNG with alpha, JPEG → JPEG q90, no metadata out.
- G3 banks: commit the filtered snapshot under `src/snc/data/` with source URL + date in `data/README.md`;
  `updateMe` rejects a BIN not in it (422).
- G4: `bills.no` stays a sequence; never renumber, voided bills keep theirs.
- openapi 0.13.0 only changes `putPayQr`'s description (no schema change): `npm run gen:api` is a no-op for types.

**frontend**
- G1: show the memo exactly as the API returns it (`SharePayment.memo`); never rebuild it client-side.
- G2: pre-check upload size (≤ 1 MiB) and, when cheap, dimensions (≤ 4096 px) before `PUT /me/pay-qr`; still handle
  413 / 415 / 422 problem responses with Vietnamese messages.
- G3: bank picker searches `short_name`, `code` and `name` from `listBanks`; cache it for the session.

## Decisions

- D5 Off-Fly backup: **Google Drive**, done 2026-12-06: daily `pg_dump` overwrites one Drive file shared with a
  service account (OAuth publishing needed brand verification, so no OAuth); Drive revisions give ~30 days;
  restore drill passed. See `deploy/README.md`.
- D6 G1-G4 adopted as SPEC v0.13.

## Done when

- No `not_implemented()` left except Google; contract test green; ruff + pyright strict clean; coverage >= 80 %.
- Playwright: payment method setup; event → bill → debtor marks paid → creditor sees settled.
- Real-app VietQR check passed (3 banks); deployed; a real badminton session settled through the app.

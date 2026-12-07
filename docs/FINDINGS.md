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
  really a spec gap, resolve it with the spec change instead (made from the main checkout: on `main`, or on the
  feature branch when the change needs more than one worktree, see CLAUDE.md *Feature branches*).

## Open

### F16 · backend + frontend · invite links are reusable (SPEC v0.23 A1, §4 Invites, openapi 0.23.0) (2026-12-07)
- **From** main (asked by the user) · **Owner** backend (rule, migration), frontend (invite list, copy)
- **Contract** SPEC v0.23 A1, §4 *Invites*, §5; openapi: `Invite.status` is `active | expired | revoked`
  (`pending` and `redeemed` are gone); `Invite.redeemed_by` / `redeemed_at` are replaced by `joined`
  (`[{user, joined_at}]`, oldest first); the problem code `invite_redeemed` and `revokeInvite`'s 409 are removed.
  **Migration:** add `users.invite_id` (fk, null), backfill it from `invites.redeemed_by`, then drop
  `invites.redeemed_by` and `redeemed_at`.
- **Expected**
  - **Backend:** `invites.join` no longer marks the invite used; it sets `users.invite_id`. Redeemable = not
    expired, not revoked, inviter active. `revokeInvite` is 204 in every state of an own invite. `listInvites`
    returns `joined` (`joined_at` = the user's `created_at`). Drop `invite_redeemed` from `errors.py`. Tests: two
    people join with one link (also concurrently), join after revoke and after expiry fail with `invite_invalid`,
    revoke after joins keeps the members, the group-isolation matrix still passes.
  - **Frontend:** regenerate `schema.d.ts`. `InviteList`: status copy for `active`, a link shows everyone who
    joined (not one name), and **revoke** stays available on an active link that already has joins.
    `InviteCreator` / share copy: say the link works for several people for 7 days. Remove the
    `invite_redeemed` message from `messages.ts`. e2e: a link with two joins; revoke it.
- **Meanwhile** production invites stay single-use until both halves deploy. The halves are not compatible with
  each other's old version (`status` values and `joined` change), so merge and deploy them together.

### F15 · backend + frontend · optional event end time (SPEC v0.22 §4 End time, openapi 0.22.0) (2026-12-07)
- **From** main (asked by the user) · **Owner** backend (column, rules, ics), frontend (form, display)
- **Contract** SPEC v0.22 B1, B7, B8, §4 *End time*, §5, §8; openapi: `EventFields.ends_at` (Timestamp or null),
  `EventSummary.ends_at` (required, nullable), `updateEvent` and `getEventIcs` descriptions. **Migration:**
  `events.ends_at timestamptz null`, no backfill.
- **Expected**
  - **Backend:** the column with a CHECK (`ends_at > starts_at AND ends_at <= starts_at + interval '24 hours'`);
    422 on the resulting event otherwise. `updateEvent`: `starts_at` moved without `ends_at` shifts the end too;
    `ends_at: null` clears (use `model_fields_set`); `scope=following` applies the tapped event's new duration to
    each affected event. `repeat_weeks` and `repeatEvent` copy the duration. `ics.py` emits DTEND when set.
    Tests: the bounds, shift on start-only patch, clear, `following` over a series with mixed durations, copies,
    DTEND present and absent.
  - **Frontend:** regenerate `schema.d.ts`. `EventForm` gets an optional end **time of day** (label e.g.
    **Kết thúc**, empty by default); an end at or before the start time means the next day; send `ends_at` as a
    full timestamp, `null` when cleared on edit. Show the range (`19:00–21:00`) on `EventCard`, the event page
    and in the share text (`eventShare.ts`). The form must still fit one phone screen at 360 px (B1), and three
    native date/time inputs in one row will not (F12): keep the date on its own row or pair start with end.
    Check the new input on an iPhone, as for F12.
- **Meanwhile** nothing shows an end time; `ends_at` is absent from responses until the backend lands, so read it
  as optional (`event.ends_at ?? null`) if the frontend merges first.

### F8 · main (deploy) · media bucket for static QR images (SPEC v0.16 §4 Media storage, §7) (2026-12-06)
- **From** backend · **Owner** main (deploy)
- **Done** (by the backend session, with Bang's temporary token, 2026-12-06)
  - **R2:** bucket `snc-media` (location APAC), custom domain `img.snc.sarl` (SSL active), `r2.dev` disabled.
  - **`snc.sarl` zone:** Smart Tiered Cache on; response-header transform rule "SNC media: nosniff" on
    `img.snc.sarl`.
  - **Two tokens:**
    - `snc-media-r2 (snc-sarl API)`: Workers R2 Storage Bucket Item Write, `snc-media` only; its S3 keys
      are derived from it.
    - `snc-cache-purge (snc-sarl API)`: Cache Purge on `snc.sarl` only.
  - **Fly secrets staged on `snc-sarl`:** `SNC_MEDIA_S3_ENDPOINT`, `SNC_MEDIA_BUCKET`, `SNC_MEDIA_S3_KEY_ID`,
    `SNC_MEDIA_S3_SECRET`, `SNC_MEDIA_PUBLIC_URL`, `SNC_CF_ZONE_ID`, `SNC_CF_PURGE_TOKEN`. They go live
    with the next deploy.
  - **Smoke test** (object put, then fetched through `img.snc.sarl`):
    - responses: 200, `image/png`, `public, max-age=31536000, immutable`, `nosniff`;
    - `cf-cache-status`: MISS, then HIT;
    - after purge and delete: 404.
- **Still open**
  - **`deploy/README.md`:** documented 2026-12-06 (Media section, `fly.toml` secret list). Still to run after the
    backend PR deploys: create the scheduled `sweep-media` machine as written there.
  - **Temporary token:** `~/.config/snc-cf-bootstrap` is deleted (checked 2026-12-06). Bang: confirm the
    bootstrap token itself is revoked in the Cloudflare dashboard (no remaining token can list tokens).

## Resolved

### F13 · backend + frontend · one-off bill reminder by email, Nhắc removed (SPEC v0.20 C6, openapi 0.20.0) (2026-12-07)
- **Resolved** backend `539234c` (PR #12): `POST /bills?remind=true` mails each debtor once after commit, capped by
  `SNC_REMINDER_DAILY_CAP`; `created` carries `reminded`. Frontend `4f5f536` (PR #13): the **Gửi email nhắc** checkbox,
  **Nhắc** removed. Both merged and deployed (Fly v6) 2026-12-07.
- **From** main (asked by the user) · **Owner** backend (send), frontend (checkbox, cleanup)
- **Contract** SPEC v0.20 §1 Notifications, C1, C6, §4 *Bill reminder*, §6, §8; openapi `createBill` gains the
  query parameter `remind` (boolean, default false); `BillLogEntry.payload` of `created` gains `reminded`.
  `BillDraft` is unchanged. No migration.
- **Expected**
  - **Backend:** `POST /bills?remind=true` queues one Vietnamese email per participant with amount > 0 other
    than the creditor, sent after commit in the background; failures are logged with a masked address. A
    deployment-wide cap (`SNC_REMINDER_DAILY_CAP`, default 50 per rolling 24 h), all or nothing per bill.
    `created` payload carries `reminded` (0 without the flag or over the cap). Nothing on `replaceBill` or
    `previewBill`.
  - **Frontend:** regenerate `schema.d.ts`. The create-bill form ends with a checkbox **Gửi email nhắc**, off by
    default, sent as `?remind=true`; not shown when editing. Remove the **Nhắc** button
    (`src/routes/bills/[id]/+page.svelte:164`) and its share text (`src/lib/bills.ts:193`, spec and e2e). The
    history line for `created` says how many were emailed when `payload.reminded > 0`.
- **Frontend done** `4f5f536` (PR #13): types from openapi 0.20.0; the create form ends with **Gửi email nhắc**
  (off by default, `?remind=true` when ticked, not on edit); the **Nhắc** button and `remindText` are gone; the
  `created` history line says how many were emailed. The entry stays open for the backend half.
- **Meanwhile** the backend ignores an unknown query parameter, so `?remind=true` is harmless before it lands.

### F12 · frontend · event form date/time inputs still break on iOS (iPhone 17, Safari and Brave) (2026-12-07)
- **Resolved** frontend `de04e61` (PR #13), deployed in Fly v6; closed by Bang 2026-12-07.
- **From** main (reported by Bang on his phone, after the v5 deploy of `d96b560`) · **Owner** frontend
- **Evidence**
  - Production serves the PR #10 fix: `EventForm` CSS has `.pair { grid-template-columns: minmax(0,1fr) minmax(0,1fr) }`
    and `min-width: 0` on `input[type=date|time]`. Bang still sees the problem on an iPhone 17 in Safari and in
    Brave (both WebKit on iOS), so it is not a stale build.
  - Chromium is fine: `/events/new` rendered from `main` at 360 and 320 px (mobile emulation) has no horizontal
    scroll; date and time are 158 px each in a 328 px row at 360.
  - Likely cause (not reproduced: no iOS WebKit here, and Playwright's Linux WebKit does not draw iOS date
    controls): `frontend/src/lib/components/EventForm.svelte` styles the two inputs without
    `appearance: none`. iOS draws native date/time inputs as inline-flex controls sized by their inner
    `::-webkit-date-and-time-value`, which ignores `width: 100%` / `min-width: 0` and centres the value.
- **Expected** At 360 px on iOS Safari the Ngày / Giờ pair fits its row like the other fields (CLAUDE.md: mobile-first
  at 360 px). Try on the two inputs: `-webkit-appearance: none; appearance: none; display: block;
  max-width: 100%; box-sizing: border-box`, plus `::-webkit-date-and-time-value { text-align: start }`. Keep
  the 16 px font (no focus zoom) and the 52 px min-height (an empty iOS date input collapses otherwise).
  Check on a real iPhone before closing: the e2e suite runs Chromium only, so it can't catch this.
- **Symptom** (Bang's screenshot, iPhone 17 Safari, vi locale, `/events/new`): the two grid columns are right
  (the Ngày and Giờ labels sit at 4 % and 52 % of the width), but each input is wider than its column. The date
  input ("ngày 7 thg 12, 2026") runs across the gap and touches the time input; the time input ("19:00") runs
  off the right edge of the screen, its right border not visible. Both values are centred. Every other field
  ends at the normal right margin, so only `input[type=date|time]` ignore `width: 100%`.
- **Fix attempt** `de04e61` (PR #13): the proposed CSS on the two inputs (`appearance: none`, `display: block`,
  `max-width: 100%`, start-aligned value); font and min-height kept. Chromium at 360 px unchanged (158 px each,
  pickers intact). Not checked on iOS: stays open until Bang confirms on his iPhone after the deploy.
- **Meanwhile** The form works; only its layout is off on iOS.

### F14 · frontend · any going attendee can create a bill from an event (SPEC v0.21 B10, openapi 0.21.0) (2026-12-07)
- **Resolved** frontend `3b46f0e` (PR #14): **Tạo hoá đơn** shows for the host or a caller whose own RSVP is `going`;
  comments fixed; types from openapi 0.21.0; e2e covers host, going, not joined, waitlist, and a going non-host
  creating the bill as creditor.
- **From** main (asked by the user) · **Owner** frontend
- **Contract** SPEC v0.21 B10; openapi 0.21.0 changes only the `BillDraft` description (no schema change, no
  migration). Whoever creates the bill is the creditor; an event may have several bills.
- **Expected**
  - Regenerate `schema.d.ts` (doc comment only).
  - `src/routes/events/[id]/+page.svelte:162`: show **Tạo hoá đơn** to the host **or** to a caller whose own RSVP
    is `going` (not `waitlist`), instead of `isHost` only. Edit, cancel and the rest stay host-only.
  - `billFromEvent` (`src/lib/bills.ts:149`) already takes the creator as `me`; fix its comment and the one at
    `+page.svelte:163` ("the host is the creditor"). The creator is preselected iff they are going (§4 Money),
    which for a non-host attendee is always.
  - e2e: a going non-host sees the button and lands on the prefilled form with themselves as creditor; a
    waitlisted or not-joined non-host does not see it.
- **Backend** Nothing to change: `bills._check_refs` (`backend/src/snc/bills.py:76`) only requires the event to
  be in the caller's group, so a non-host `event_id` already works. A test pinning that would be welcome.
- **Meanwhile** a non-host can already do it by opening `/bills/new?event=<id>` by hand.

### F11 · backend + frontend · cancelled events leave home (SPEC v0.19 B9, openapi 0.19.0) (2026-12-06)
- **Resolved** backend `0f7ad34` (PR #9): `events.list_page` filters `cancelled_at` in SQL for both scopes, so
  pages stay full; test cancels with `this` and `following`, and `getEvent` still returns them. Frontend
  `0fa8e36` (PR #10): types from openapi 0.19.0; the home load drops cancelled events from both scopes;
  `EventCard` loses its cancelled state; e2e covers cancel, back, card gone. Both merged 2026-12-07; production
  shows the change after the next deploy.
- **From** main · **Owner** backend (filter), frontend (cleanup)
- **Contract** SPEC v0.19 §1 Product, B9; openapi `listEvents` description, `cancelEvent` summary. No schema
  change, no migration.
- **Expected**
  - **Backend:** `listEvents` (both scopes) returns no event with `cancelled_at` set, so pages stay full and the
    cursor skips them. `getEvent` is unchanged: a cancelled event still loads by id, marked. Test: cancel one
    event of a series (`this` and `following`), then neither scope lists it and `getEvent` still returns it.
  - **Frontend:** regenerate `schema.d.ts`. Home (list, calendar dots, "Vừa diễn ra") must show no cancelled
    event; the client-side filter in `src/lib/events.ts:36` becomes redundant but harmless. The event page keeps
    its **Đã huỷ** state (`RsvpPanel.svelte:53`, `eventShare.ts:22`). Also make the home view drop a cancelled
    event right after the host cancels it (no stale card on going back).

### F10 · backend · groups: isolation by tree, create-root any time (SPEC v0.18 §4 Groups) (2026-12-06)
- **Resolved** PR #8, backend `29c413a` "feat: groups as separate invite trees, isolation in one module (SPEC v0.18)":
  `snc/isolation.py` holds all group logic; `tests/test_isolation.py` derives its matrix from openapi.
- **From** main · **Owner** backend
- **Contract** SPEC v0.18 §4 *Groups*, §2, §8; openapi 0.18.0 Conventions. No schema change, no migration.
- **Expected**
  - Group of a user = `subpath(path, 0, 1)`. Scope every listing and id lookup to the caller's group (users by
    `path <@`, events via the host, bills via the creditor); a foreign id behaves exactly like an unknown one.
  - Isolation test matrix: a member of a second tree against the first tree's ids, for every operation that
    takes one.
  - `snc.admin create-root` drops its fresh-database check; add `list-groups` (root, email, member count).
- **Frontend** Nothing to do: no field or copy changes.


### F9 · frontend · new upload error `qr_not_found` (SPEC v0.17, openapi 0.17.0) (2026-12-06)
- **Resolved** frontend `abb9c25` (PR #7): `qr_not_found` mapped in `messages.ts`; after saving, the page shows the returned `pay_qr_url` with "Đã lưu. Đây là mã người trả sẽ quét."; e2e covers both.
- **From** backend · **Owner** frontend
- **Evidence** `PUT /me/pay-qr` now answers 422 `qr_not_found` when the image has no readable QR code (e.g. the
  app icon was uploaded as a QR on the dev DB today). On success the stored image is only the QR, square and
  straightened, so `pay_qr_url` no longer shows the bank name or account holder from a screenshot.
- **Expected** Regenerate types; map `qr_not_found` in `src/lib/api/messages.ts` to Vietnamese copy, e.g.
  "Không tìm thấy mã QR trong ảnh. Hãy chọn ảnh chụp rõ mã QR." The preview after upload should use the
  returned `pay_qr_url`, not the local file, so the member sees what payers will see.
- **Meanwhile** Until mapped, the generic 422 message shows.

### F7 · frontend · static QR moves to a media URL (SPEC v0.16, openapi 0.16.0) (2026-12-06)
- **Resolved** frontend `abb9c25` (PR #7): types from openapi 0.17.0; `<img>` straight from `pay_qr_url` / `image_url`, no cache-busting; Vite proxies `/media`. Live: upload → `/media/pay-qr/…png` served 200 via :5173.
- **From** backend · **Owner** frontend
- **Evidence** openapi 0.16.0:
  - `Me.has_pay_qr` is replaced by `Me.pay_qr_url`, an absolute URI or null.
  - `GET /users/{id}/pay-qr` (`getPayQr`) is removed.
  - `SharePayment.image_url` is now an absolute URI on the media origin `https://img.snc.sarl` (same-origin
    `/media/...` in dev).
- **Expected**
  - Regenerate the types.
  - Render `<img src>` straight from `pay_qr_url` / `image_url`: no credentials needed, and they are
    immutable, so no cache-busting.
  - "Has a QR" becomes `pay_qr_url !== null`.
  - If a CSP is added, allow the media origin in `img-src`.
  - Dev: the backend's local store makes `pay_qr_url` = `SNC_PUBLIC_BASE_URL` + `/media/...`
    (e.g. `http://localhost:5173/media/pay-qr/<key>.png`), so the Vite dev server must proxy `/media`
    to the backend like `/api`.
- **Meanwhile** Until the backend PR lands, the old fields keep working.

### F4 · frontend · fullwidth plus may render with a CJK fallback font (2026-12-06)
- **Resolved** frontend `abb9c25` (PR #7): lucide SVG icons replace `＋ ‹ › −`; `static/icon.svg` draws the "S" as a path.
- **From** backend · **Owner** frontend
- **Evidence** `src/routes/+page.svelte:39-40` use `＋` (U+FF0B FULLWIDTH PLUS SIGN). The system stack
  (`tokens.css` `--font`) has no CJK face, so Android/Windows pick a fallback (Noto Sans CJK, Yu Gothic…)
  for that glyph alone, with a different width and baseline. `‹ ›` (U+2039/203A) are in every Latin
  font and are fine. `static/icon.svg` draws its "S" with `font-family="system-ui"`, so the favicon
  differs per platform.
- **Expected** Inline SVG icons (stroke = `currentColor`, `aria-hidden` kept as now), and the "S" in
  `icon.svg` converted to a path.
- **Meanwhile** Cosmetic only; a11y labels are correct.

### F3 · frontend · PNG app icons have transparent corners (2026-12-06)
- **Resolved** frontend `abb9c25` (PR #7): `scripts/gen-icons.mjs` renders full-bleed opaque PNGs (corner pixel = #14532d); the SVG favicon stays rounded.
- **From** backend · **Owner** frontend
- **Evidence** Pixel (0,0) and (2,2) are RGBA `(0,0,0,0)` in `static/icon-180.png`, `icon-192.png` and
  `icon-512.png` (the rounded rect is baked in). iOS fills transparency in `apple-touch-icon` with black, so
  the home-screen icon gets black corners. `manifest.webmanifest` also lists `icon-512.png` as
  `purpose: maskable`, which must be full-bleed (W3C Manifest §icon purpose; safe zone = centre circle of
  40 % radius), so Android masks show the transparent corners.
- **Expected** Full-bleed square PNGs (no rounding, no alpha) for 180 and the maskable 512; keep the
  rounded SVG for the favicon if wanted.
- **Meanwhile** Only visible after "Add to Home Screen".

### F6 · main/contract · repeating takes one tap per week, and duplicates inside a series (2026-12-06)
- **Resolved** SPEC v0.15 §4 *Series* / B2 (contract); backend implementation follows. Decisions: `weeks` is any
  1-12 (the user asked for "n weeks"; the UI keeps chips 1 / 4 / 8 / 12, so 2 taps for one week); the anchor
  skips a cancelled tail, as proposed.
- **From** frontend (raised by the user: "one click per repeat is onerous") · **Owner** main, then backend + frontend
- **Problem**
  - B2 `repeatEvent` makes exactly one copy at +7 days. Extending a weekly game by a month is four taps and
    four page loads, and the frontend can't batch it: looping the call isn't atomic, and the contract defines
    one copy.
  - From any session but the last of a series, +7 days lands on a date the series already has. The result is
    a duplicate session, not an extension (backend `events.repeat` copies from the tapped event).
- **Proposal** (needs SPEC/openapi on `main`):
  - `POST /events/{id}/repeat` takes an optional body `{weeks: 1 | 4 | 8 | 12}`, default 1. Existing
    bodiless calls are unchanged. The options are the same as B1 `repeat_weeks`.
  - Anchor: in a series, copies go after the series' **latest non-cancelled** occurrence, one per week. Fields
    come from the tapped event, and the caller is host. Outside a series, copies go after the tapped event,
    which then gets a series id, as today.
  - All or nothing in one transaction. Responds 201 with the first new copy (`Location` too).
  - B2 copy: "Repeat" asks how many weeks (1 / 4 / 8 / 12). That is *2 taps* for any count, instead of 1 tap
    per week.
- **For frontend** "Lặp lại" opens the same bottom sheet pattern as the edit scope, with the four chips; after
  success it goes to the first new copy. Nothing to build until the contract lands.
- **Open questions for the user**
  - Is 2 taps for a single week acceptable? The alternative is a 1-tap "Lặp lại tuần sau" plus a separate
    "Lặp lại nhiều tuần".
  - Should cancelled tail occurrences be skipped as the anchor (proposed), or should repeating continue after
    them?

### F5 · main/contract · weekly copies need a series reference for batch edit (2026-12-06)
- **Resolved** SPEC v0.14 §4 *Series* (contract); backend implementation follows. **Frontend**: Edit/Cancel scope sheet (B9).
- **From** backend (asked by the user) · **Owner** main, then backend + frontend
- **Problem** B1 `repeat_weeks` and B2 `repeatEvent` create independent copies (SPEC §3 B1: "no series").
  Moving the weekly badminton from 19:00 to 19:30, changing the court or cancelling the rest of the
  run means editing every copy by hand (seed data: 5 badminton copies).
- **Proposal** (needs a SPEC/openapi change on `main`; not started, `main` is mid-edit):
  - `events.series_id uuid null`. Copies made by `repeat_weeks` share a new series id; `repeatEvent` puts
    the copy in the source's series (giving the source one if it has none). Existing copies stay
    `null`: they can't be told apart from look-alike one-offs reliably.
  - `Event.series_id: Uuid | null`, so the UI knows when to ask about scope.
  - `updateEvent` and `cancelEvent` take `?scope=this|following` (default `this`). `following` = this event and
    every later, not-cancelled event in the series **hosted by the caller** (a repeat by someone else is
    theirs to edit). Fields apply to each; `starts_at` applies as the **shift** from this event's old
    time, so dates keep their weekly spacing. Capacity follows B4 per event (raise promotes, lower
    never demotes). Response unchanged (this event); the client refetches lists.
  - No "all, including past": past occurrences are history.
- **For frontend** When `series_id` is set, Edit and Cancel open a sheet: "Chỉ buổi này" / "Buổi này và
  các buổi sau" (default the first). Nothing to build until the contract lands; this is the heads-up.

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

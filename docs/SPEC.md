# SNC — Master Spec

Status: **draft v0.23** (2026-12-07: an invite link is reusable: any number of people can join with it until it
expires (7 d) or is revoked;
v0.22: an event can have an optional end time (`ends_at`), shown as a time range,
kept as a duration across a series, and exported as DTEND;
v0.21: anyone going to an event, not only its host, can create a bill from it
(B10); whoever creates it is the creditor;
v0.20: a bill can email its debtors once, when it is created (a checkbox on the
form, C6); the **Nhắc** share text is gone;
v0.19: cancelled events leave home, its list and its calendar: `listEvents`
no longer returns them; opened by link they still show, marked;
v0.18: one deployment can hold several separate invite trees ("groups"), an
operator-only notion that members never see; every operation stays inside the caller's tree;
v0.17: a static QR upload must contain a readable QR code (else 422
`qr_not_found`); the server keeps only the QR, straightened and cropped;
v0.16: static QR images live in object storage (Cloudflare R2) and are served from
the media origin `https://img.snc.sarl` through Cloudflare's cache at unguessable URLs; `Me.pay_qr_url` replaces
`has_pay_qr`, `getPayQr` is removed;
v0.15: "Repeat" adds n weeks (1-12) after the series' last open occurrence;
v0.14: weekly copies form a series; edit/cancel "this" or "this and following";
v0.13: bills groundwork: VietQR memo rule, image decode limits, bank snapshot source,
bill numbering;
v0.12: managers can impersonate members they manage (A10), with banner, audit and a 1 h cap;
v0.11: hosting on Fly.io at `https://snc.sarl`, self-run Postgres; per-IP limit numbers and
client-IP source; Google sign-in optional and off this iteration;
v0.10: OTP mail sent in the background; 503 only while the relay is known down;
v0.9: password login + manager-issued reset links, so email is not a single point of failure;
v0.8: weekly repeat on create, home = calendar + debts, secondary in Me;
v0.7: no event end time, RSVP cutoff or late-leave this iteration;
v0.6: bill creator = creditor, payment method required up front;
v0.5: static QR fallback to VietQR, bills list = mine + show-settled; v0.4.x: member-visible tree, subtree management, peer invites, 5xx problem responses).
This file and `docs/openapi.yaml` are the contract between the `backend` and `frontend` worktrees. **Edit only on `main`**; worktrees rebase onto it.

## 1. Product

Private, mobile-browser-first web app for a circle of ~40 people. One deployment can host several such circles
without them knowing about each other (§4 Groups); to a member there is only their own. Two features at launch:

1. **Gatherings** — schedule events (badminton first, generic by design), RSVP in one tap.
2. **Bills** — split a cost, each debtor pays the creditor directly via VietQR (or the creditor's own QR image), track payment status with history.

Design principle: every primary action is ≤ 2 taps from home. Home shows only the frequent
things: create event / bill, *what you owe* (with Trả), a month calendar of upcoming events and the
event list (tap a day to filter). Cancelled events appear nowhere on home: not in the list, the calendar or
the recent events. Secondary use cases (bills list, member tree, invites, payment
details, sign-out) live in **Me**.

### Decisions (locked)

| Topic | Decision |
|---|---|
| Hosting rights | Any active member can host events and create bills. |
| Bill creditor | The creator is always the creditor: you only bill for money owed to you. Creating a bill requires a payment method (bank account or QR image); you cannot remove your last one while you are the creditor of an open bill. |
| Guests | No guest accounts. Guests are "+N" on a member's RSVP; that member owns their share. |
| Tree visibility | Every active member sees the whole tree (names; emails are root-only). |
| Cutting | Any active member may cut/uncut nodes in their **strict subtree** (root: everyone else). Cutting a member cuts their **whole branch**. Reversible (uncut restores the branch). |
| Invites | Any active member with `can_invite` may invite, placing the invitee as **child** (under me, default) or **peer** (under my parent; not for root). `can_invite` is toggled by any ancestor. No quotas. |
| Event cost | Events carry no money. Costs are always a bill, optionally spawned from an event. |
| Settlement | One transfer per (bill, debtor) → creditor. **No netting** across bills. |
| Receiving money | Bank account → **VietQR** generated per share (amount + memo prefilled). Otherwise an uploaded **static QR image** (any bank or wallet; debtor types amount + memo). VietQR takes priority when both are set. |
| Payment status | `unpaid` / `paid`; **either** debtor or creditor may set it. Every change is logged. |
| Locale | Vietnamese UI only, VND only, display tz `Asia/Ho_Chi_Minh`. Code/identifiers in English. |
| Notifications | Email only, and only two kinds: the login code (OTP) and the one-off bill reminder (C6). No push, nothing scheduled. Event share links/text (B7) still go into existing chat groups. |
| Hosting | Fly.io, region `sin`: one app (the API also serves the SPA build) + one self-run Postgres 16 Machine with a volume, on Fly's private network. Same origin `https://snc.sarl` for SPA and API. |

## 2. Actors

- **Operator** — runs the deployment from the command line; the only one who knows there can be several groups.
- **Root** — owner, top of an invite tree; manages every other node of it.
- **Member** — joined via invite; active iff no ancestor (inclusive) is revoked; manages their strict subtree
  (cut/uncut, `can_invite`).
- **Cut member** — cannot log in; still appears by name in history; their bill shares stay open.

## 3. User stories

### A. Identity & invite tree
- **A1** Member creates an invite link (reusable until it expires after 7 d or is revoked), placing everyone who
  joins with it as child (default) or peer, and shares it, e.g. once into a group chat. *2 taps.*
- **A2** Invitee opens link → Google, email + new password, or email OTP → confirm display name → home. *~3 actions.*
- **A3** Returning user signs in with Google, email + password, or OTP; session lasts 30 d sliding.
- **A8** Member sets or changes a password in Me (current password required once one is set).
- **A9** Forgot password and no email: anyone who manages the member (§4 manage rule) creates a one-time reset
  link and sends it over Zalo/Messenger; the member opens it, sets a new password and is signed in. *2 taps.*
- **A10** A manager helps a member hands-on (RSVP or update a profile for someone without a phone): in **Me**,
  from the member tree, they pick a node they manage and tap **Xem với tư cách …**, then use the app as that member.
  Every screen shows a banner "Đang xem với tư cách <tên> · Thoát"; **Thoát** ends it and returns to their own
  account. The member can see in Me who acted as them and when. *2 taps in, 1 tap out.*
- **A4** Any member views the tree; cuts/uncuts a node they manage (affects its whole subtree). *2 taps + confirm.*
- **A5** Member sees whom they invited, including peers placed under their parent.
- **A6** Member toggles `can_invite` for a node they manage.
- **A7** Member sets how they receive money, once: bank (from NAPAS BIN list) + account number + account name
  for VietQR, and/or an uploaded QR image (PNG/JPEG ≤ 1 MiB) from any bank or wallet app. VietQR wins if both.

### B. Gatherings
- **B1** Host creates an event: title, date + start time, location; optional end time (§4 End time), capacity,
  activity (free text, default "Cầu lông") and notes, and "repeat weekly" for 4 / 8 / 12 weeks, which creates that many
  copies, each +7 days, linked as one **series** (§4 Series). *1 form, fits one
  phone screen.*
- **B2** "Repeat" asks how many weeks (chips 1 / 4 / 8 / 12, default 4) and appends that many weekly copies to the
  event's series, RSVPs empty (§4 Series). *2 taps for any count.*
- **B3** Member taps **Join** / **Leave**. *1 tap.* Join is the only RSVP action: no maybe/decline, no confirm dialog.
- **B4** If your units (1 + guests) don't fit the remaining capacity, Join puts you on the waitlist.
  Any leave (or capacity increase) promotes waitlisted entries in join order, **skipping entries that
  don't fit** (first-fit), so one large group never blocks smaller ones.
- **B5** Member sets +N guests with a stepper. *1 tap per guest.*
- **B6** *(Deferred: RSVP cutoff and late-leave flag, see §8.)*
- **B7** Share button produces text with link, time (a range when the event has an end time), place, roster,
  open spots.
- **B8** Download `.ics` for an event: DTSTART, and DTEND when the event has an end time.
- **B9** Host edits or cancels an event. A cancelled event disappears from home (list, calendar dots, recent
  events) for everyone; opened by its link (shared, or from a bill) it still shows, marked **Đã huỷ**. In a series, Edit and Cancel
  first ask **Chỉ buổi này** (default) / **Buổi này và các buổi sau**. *+1 tap.*
- **B10** The host, or anyone going (not waitlisted), taps **Create bill** on an event → bill form prefilled with
  going attendees and their guests; whoever creates the bill is the creditor (often the person who paid for the
  court is not the host). An event may have several bills, e.g. court and drinks paid by different people.

### C. Bills
- **C1** Member makes a bill for money owed to them (creator = creditor): title, total (VND), participants, split
  (`equal` by units | `exact` amounts), optional link to an event. Standalone bills are first-class. Without a
  payment method the form is replaced by a prompt to add one (§4). The form ends with one checkbox, off by
  default: **Gửi email nhắc** (C6).
- **C2** Debtor opens the bill → sees own amount + the creditor's QR (VietQR with amount and memo prefilled, or
  the static image with amount and memo to copy) → pays in their app → taps **Đã trả**. *2 taps.*
- **C3** Creditor can mark any share paid/unpaid too (cash, or correcting a mistake).
- **C4** Bill page shows per-share status and a full history timeline (who did what, when).
- **C5** Home: total *you owe* and *you're owed*, listing open shares.
- **C6** Reminder: if the creditor ticked **Gửi email nhắc** while creating the bill, each debtor gets one email
  (who asks, what for, their amount, a link to the bill). That is the only reminder: there is no reminder
  button, no share text, and nothing is sent on edit or later (§4 Bill reminder).
- **C7** The creditor can edit a bill only while **no share is paid**; otherwise void and recreate.
  Voiding is logged and keeps the bill readable.
- **C8** Bills list of *my* bills (creditor or debtor), open ones by default; one "show settled"
  checkbox adds settled and voided bills. A create-bill button sits on the list.

## 4. Domain rules & invariants

**Tree.** `users.path` is a Postgres `ltree` of ancestor ids (root = `u1`, child = `u1.u7`).
`active(u) ⇔ ¬∃a: a.path @> u.path ∧ a.revoked_at IS NOT NULL`. Cut = set `revoked_at` on one node
and delete sessions of its subtree (`path <@ node.path`). Subtree queries use a GiST index on `path`.
Root cannot be cut.

**Groups (operator-only).** A deployment may hold several invite trees, each started by the operator with
`python -m snc.admin create-root EMAIL NAME` (allowed any time, not only on a fresh database). A **group** is
simply one root's tree: the users whose `path` starts with that root's label (`subpath(path, 0, 1)`). There is no
groups table, column or name, and nothing in the API or UI mentions groups; `python -m snc.admin list-groups`
shows the operator each root with its member count. **Isolation:** every operation sees only the caller's group:
users by `path`, events by their host's, bills by their creditor's (RSVPs, shares and log rows by their event or
bill). Listings (`getTree`, `listUsers`, `listEvents`, `listBills`, `getBalances`, `listInvites`) are filtered,
and an id from another group, in a path or in a body (bill participants, `event_id`), gets exactly the response
of an unknown id: 404 `not_found`, or 422 in a body. The tree rules need no extra check (ancestry never crosses
groups; "root" means the caller's root). A person belongs to one group: email is unique per deployment, and an
existing user who verifies an OTP with another group's invite is signed in to their own group and does not
join through the invite. **Accepted leaks**, which reveal only that *some* account or bill exists elsewhere: password
signup with an address used in another group gets 409 `email_taken`; `bills.no` stays one global sequence, so a
group's bill numbers skip those used by others (gaps were already allowed).

**Manage rule.** `manages(c, t) ⇔ active(c) ∧ c.path @> t.path ∧ c ≠ t` (strict ancestor; root manages
everyone else). Required for cut, uncut and `can_invite` changes. Nobody manages themselves, an ancestor or a
peer. Any member may read the tree; `email` is returned only to root.

**Invites.** An invite can be redeemed any number of times while it is **active**: not expired (7 d from
creation), not revoked, and its inviter active. Each redemption creates one user and records the invite on them
(`users.invite_id`); the invite itself does not change, so two people may join with it at the same moment.
Revoking (by the inviter) stops further joins and leaves those who already joined untouched; revoking twice, or
an expired invite, is a harmless 204. There is no cap on joins per link ("No quotas", §1): the inviter sees
everyone who joined with each link (A5) and anyone managing them can cut them. The token is shown once, at
creation, and stored hashed, so a link cannot be copied again later: create a new one.

**Placement.** An invite carries `placement = child | peer`. On each redemption the invitee's `parent_id` is the
inviter (`child`) or the inviter's parent (`peer`); `invited_by` is always the inviter. A peer is therefore
managed by the shared parent, not by whoever invited them. Root cannot create `peer` invites (422). Paths never
change after creation. An invite is redeemable only while its inviter is active.

**Sessions.** Opaque random token in cookie `__Host-snc_session` (`HttpOnly; Secure; SameSite=Lax; Path=/`); DB stores SHA-256 of it.
Every authenticated request checks `active(user)` — revocation is immediate. No JWTs.

**OTP.** 6 digits, stored hashed, 10 min TTL, max 5 attempts, ≤ 5 sends/email/hour and per-IP limit.
OTP and Google login only succeed for an existing active user **or** with a valid invite token.
Google: require `email_verified = true`; bind `google_sub` on first login. Google is **optional**: when
`SNC_GOOGLE_CLIENT_ID` is unset, `googleStart` and `googleCallback` return 404 `not_found`, and the frontend hides the
button (build-time flag `PUBLIC_GOOGLE_ENABLED`). The current iteration ships with OTP and password only.

**Password.** Any of Google, OTP or password signs in; none depends on the others. Hash with **Argon2id**
(RFC 9106 §4, second recommended option: m = 64 MiB, t = 3, p = 1; parameters stored in the PHC string so they can
be raised later). Policy per NIST SP 800-63B §3.1.1.2: 8–128 characters, no composition rules, reject the 10k most
common passwords. Login with an unknown email and with a wrong password return the same 400
`credentials_invalid` and both run a hash (dummy hash for unknown emails) so timing does not reveal accounts.
Throttle: 10 failures / account / 15 min and the per-IP limit → 429 with `Retry-After`. Password signup needs a
valid invite; the email is then *unverified* (`email_verified_at` null) until the first OTP or Google login with it.
Signing up with an email that already has an account → 409 `email_taken` (only invite holders can probe this).
Setting, changing or resetting a password deletes all of the user's other sessions.

**Per-IP limit.** One shared budget for `otp/request`, `otp/verify`, `password/login` and `password/signup`:
60 requests / IP / 15 min (sliding) → 429 with `Retry-After`. Deliberately loose: Vietnamese mobile carriers put
many subscribers behind CGNAT, and members often sign in from the same venue Wi-Fi; the per-email and
per-account limits above do the real work. Client IP = the `Fly-Client-IP` header (set by Fly's proxy) when
`SNC_CLIENT_IP_HEADER=fly-client-ip`, otherwise the TCP peer address. `X-Forwarded-For` is never trusted.

**Reset links.** `POST /users/{id}/password-reset` (manage rule, so root can reset anyone except itself; root
recovers via Google/OTP). Token: 32 random bytes, stored as SHA-256, single use, 24 h, and a new one replaces any
unused one. Redeeming requires the target to be active. The link carries no secret beyond the token, so it is
as sensitive as a session: the UI says to send it only to that person.

**Impersonation (A10).** `POST /users/{id}/impersonate` requires the manage rule (so nobody impersonates root,
themselves, an ancestor or a peer) and an active target (a cut member: 403 `forbidden`). It creates a session for the target linked to an `impersonations` row
(actor, target, started, expires = +1 h, **not** sliding) and moves the caller's own session token into a second cookie
`__Host-snc_impersonator` (same attributes, lifetime = what is left of the actor's own session, so **Thoát** still
works after the 1 h lapses). Every request on that session re-checks `active(target)` **and**
`manages(actor, target)`, so cutting the actor or the target ends it at once. While impersonating, `setPassword`,
`createPasswordReset`, `logout`, a nested `impersonate` and any change to the member's payment details
(`updateMe` with `bank`, `putPayQr`, `deletePayQr`) return 403 `impersonation_forbidden`, so a manager can never
redirect a member's incoming payments; everything else acts
as the target, and `Me.impersonated_by` names the actor so the UI shows the banner. `POST /auth/impersonation/end`
needs only the impersonator cookie (so it also works after the 1 h expiry): it deletes the impersonation session,
stamps `ended_at` (so `ended_at` is null when it lapsed or was cut short by a cut or a password change), restores the actor's cookie and returns the actor's `Me`; 401 if the actor's own session is gone
(both cookies cleared), 409 `not_impersonating` without the cookie. Actions taken while impersonating are recorded
as the target's (e.g. bill log actor); the `impersonations` rows are the audit trail, and
`GET /me/impersonations` shows a member the last 30 days of impersonations of them.
Delivery: `otp/request` stores the code, returns 204 and sends the mail in the background, so its response time does
not depend on whether the email is eligible. A send that still fails transiently after its retries deletes the OTP
row (the send budget is not consumed); a *permanent* rejection (e.g. 550 unknown mailbox) is logged and the row kept.
Either way the client sees nothing, so the UI offers "resend" and says the code only reaches registered emails.
While the relay is *known down* (the last 3 sends all failed transiently, within 5 min), `otp/request` returns 503
`email_unavailable` with `Retry-After` for every request: it depends on relay health only, never on the email.
Best effort: a code whose send was pending when the process stopped is lost; the user requests another.

**Money.** Integer VND (`bigint`), never floats. Units: member share = 1 + guests (event-derived) or 1.
`equal` split uses the **largest-remainder method** at 1,000 ₫ granularity: floor each share to
1,000 ₫, then distribute the remaining 1,000 ₫ chunks to the largest fractional remainders
(ties → earliest participant); any sub-1,000 ₫ residue is absorbed by the creditor. Invariant:
`Σ shares + creditor_residue = total`. `exact` split must sum to total exactly (422 otherwise).
The creditor is a participant only if selected (selected by default; in event prefill iff they
went). If selected, their units count in the split and their share is recorded `paid` from creation;
if not, the total is split among the other participants only.

**Series.** `events.series_id` (uuid, null for one-off events) links weekly copies. `createEvent` with
`repeat_weeks` gives all copies one new series id; `repeatEvent` (`weeks` 1-12, default 1) appends
`weeks` copies, one per week, after the **anchor**: the series' latest non-cancelled occurrence (the tapped event
itself if it has no series, or if every occurrence is cancelled). Copies take the tapped event's fields, the
anchor's start + k·7 days, and the caller as host; a tapped event without a series gets one first. All or nothing;
concurrent repeats of one series are serialised, so they never pick the same anchor. Events created before v0.14 stay unlinked. `updateEvent` and
`cancelEvent` take `scope = this | following` (default `this`). `following` = this event plus every event of
the same series with a later `starts_at` that is **hosted by the caller** and not cancelled (a repeat made by
someone else is theirs). The patch applies to each, except `starts_at`, which applies as the **shift** from this
event's old start, so the weekly spacing is kept; capacity changes follow B4 per event. All or nothing, in one
transaction; the response is this event. On an event without a series, `following` is the same as `this`.
Past occurrences are never touched by `following` unless this event itself is past.

**End time.** `events.ends_at` is optional (null = open-ended, as every event before v0.22). When set:
`starts_at < ends_at ≤ starts_at + 24 h` (422 otherwise), checked on the event as it would be after the request.
The form asks for a time of day only: an end at or before the start time means the next day (a game from 22:00
to 00:30). It is stored and returned as a full UTC timestamp like `starts_at`. What is kept is the **duration**:
- `updateEvent` that moves `starts_at` without sending `ends_at` moves the end by the same shift; sending
  `ends_at: null` clears it.
- With `scope=following`, `ends_at` in the patch applies to each affected event as this event's new duration
  (its new end minus its new start), `null` clears it on each, and a `starts_at` shift moves each event's end too.
- Copies made by `repeat_weeks` and `repeatEvent` take the tapped event's duration.
`ends_at` changes nothing else: listing scopes, "recent" on home and the waitlist still go by `starts_at`.
Wherever a start time is shown (home, event page, share text) an event with an end shows the range, e.g.
`19:00–21:00`.

**RSVP.** One row per (event, user); Join/Leave are the only actions. Leave sets `status = left` and
`left_at`; the row is kept but not shown in the roster. Re-joining is a fresh join: `joined_at` resets
(back of the waitlist queue), `guests = 0`, `left_at` cleared. Raising guests while `going` is rejected (409) if the extra units
don't fit; capacity `null` = unlimited.

**Payment status.** Per share: `unpaid | paid`, with `status_set_by`, `status_set_at`.
Allowed actors: the debtor and the creditor. Bill is *settled* when all shares are `paid`.

**History.** Append-only `bill_log` (actor, kind, share, payload JSON, timestamp) for:
`created, edited, voided, share_paid, share_unpaid`. Never updated or deleted.

**Bill reminder.** `POST /bills?remind=true` (default `false`) emails every participant with a share
(amount > 0) other than the creditor, once, in Vietnamese: the creditor's name, the bill title and number, the
recipient's own amount, and a link to the bill page (`/bills/{id}`, where the QR is). No QR, bank details or other
people's amounts in the mail. The `created` log entry records `reminded`: the number of emails queued (0 without
the flag), so the history shows it. `PUT /bills/{id}` and `POST /bills/preview` take no such flag.
Delivery is best effort, like OTP: the mails go out in the background after the bill is committed; a failure is
logged (masked address) and changes nothing for the client. To protect the login-code quota of the mail relay,
a deployment sends at most `SNC_REMINDER_DAILY_CAP` (default 50) reminder emails per rolling 24 h; a bill whose
reminders do not fit under the cap is created normally with `reminded: 0` and sends none (all or nothing per
bill). Login codes never count against this cap.

**VietQR.** Server generates the EMVCo MPM payload (EMVCo QRCPS-MPM v1.1; NAPAS VietQR profile):
tag 38 with GUID `A000000727`, BIN + account, service `QRIBFTTA`; currency 704; amount; country VN;
62.08 purpose = ASCII memo `SNC B<bill_no> <name-ascii>` (≤ 25 chars); tag 63 CRC-16/CCITT-FALSE.
`<name-ascii>` is the **debtor's** display name folded to ASCII: Unicode NFD, drop combining marks, `đ/Đ` → `d/D`,
upper-case, every run of non-`[A-Z0-9]` → one space, trimmed, then cut so the whole memo is ≤ 25 chars (no
trailing space). The image method shows the same memo for copying.
Frontend renders the payload string as a QR. Bank list is a static JSON snapshot in the repo, taken from
`https://api.vietqr.io/v2/banks` keeping only `transferSupported = 1`, mapped `bin`/`code`/`shortName`/`name` →
`Bank.bin`/`code`/`short_name`/`name`; refreshed by hand, snapshot date recorded with it.

**Bill numbers.** `bills.no` is one global sequence, gaps allowed (e.g. a failed insert); a voided bill keeps its
number and numbers are never reused.

**Static QR.** A member may upload one QR image (`image/png` or `image/jpeg`, ≤ 1 MiB, type checked by magic
bytes, never by name; at most 4096 × 4096 px, checked from the header before full decode, else 422, as a
decompression-bomb guard). The server re-encodes it (PNG → PNG keeping alpha, JPEG → JPEG quality 90; EXIF
orientation applied first) to strip metadata (EXIF location etc.). The image must contain a readable QR code
(ISO/IEC 18004), else 422 `qr_not_found`; any payload is accepted (bank VietQR or a wallet's QR), and when there
are several the largest is used. The server stores **only the QR**: the region inside its four corners plus a
quiet zone of at least 4 modules (ISO/IEC 18004; taken from the image, white where the image ends; transparency
flattened onto white), warped to an upright square, so a screenshot or tilted photo becomes a clean code. If that crop no longer decodes, the whole re-encoded image is
stored instead.

**Media storage.** Re-encoded images are objects in an S3-compatible bucket (production: Cloudflare R2), never in
Postgres. Key = `pay-qr/<32 hex chars from a CSPRNG (128 bits)>.png|.jpg`, a new key for every upload, never
reused, carrying nothing about the owner. Objects are stored with their content type and
`Cache-Control: public, max-age=31536000, immutable`, and are served from the **media origin**
`https://img.snc.sarl` (R2 custom domain, Cloudflare cache, `X-Content-Type-Options: nosniff` added at the edge;
the `r2.dev` URL stays disabled). The URL is a **capability**: anyone holding it can view the image, without a
session. Accepted because the image is a payment QR its owner hands to payers anyway; the API gives the URL only to
authenticated members (`Me.pay_qr_url` to the owner, `SharePayment.image_url` to a debtor or the creditor).
Replace and delete: the user row changes in the request's transaction (the new object is written before it
commits); after commit the old object is deleted and its URL purged from Cloudflare's cache, best effort, logged on
failure. A browser that already has the old image may keep showing it from its own cache. Objects that no user
references and are older than 1 h are deleted by an operator sweep (`python -m snc.admin sweep-media`), which
also catches uploads whose transaction failed. Images are not in the `pg_dump` backups; if the bucket is lost,
members re-upload. **Payment method resolution** per share: creditor has a
bank account → `vietqr`; else has an image → `image` (same memo, shown for copying; amount shown for typing).
**Invariant:** the creditor of every open bill has a payment method. `POST /bills` returns 409
`creditor_no_payment` when the caller has neither; removing one's last method (`PATCH /me {bank: null}` with no
image, or `DELETE /me/pay-qr` with no bank) returns 409 `payment_method_in_use` while they are the creditor of
an open bill.

**Time.** Store `timestamptz` (UTC). Display `Asia/Ho_Chi_Minh`.

## 5. Data model (Postgres 16, extensions: `ltree`, `citext`)

```
users(id uuid pk, display_name text, email citext unique, google_sub text unique null,
      parent_id uuid fk null, invited_by uuid fk null, invite_id uuid fk null, path ltree unique,
      can_invite bool default true,
      revoked_at timestamptz null, bank_bin text null, bank_account_no text null,
      bank_account_name text null, pay_qr_key text unique null,
      password_hash text null, password_set_at null, email_verified_at null, created_at)
password_resets(token_hash bytea pk, user_id fk, created_by fk, expires_at, consumed_at null, created_at)
invites(id uuid pk, token_hash bytea unique, inviter_id fk, placement child|peer default child, expires_at,
        revoked_at null, created_at)   -- who joined: users.invite_id
sessions(token_hash bytea pk, user_id fk, created_at, expires_at, last_seen_at, impersonation_id fk null)
impersonations(id bigserial pk, actor_id fk, target_id fk, started_at, expires_at, ended_at null)
email_otps(id pk, email citext, code_hash bytea, expires_at, attempts int, consumed_at null, created_at)
events(id uuid pk, host_id fk, title, activity, starts_at, ends_at null, location, capacity int null,
       notes, series_id uuid null, cancelled_at null, created_at, updated_at)   -- index (series_id, starts_at)
rsvps(event_id fk, user_id fk, guests int ≥0, status going|waitlist|left, joined_at,
      left_at null, pk(event_id,user_id))
bills(id uuid pk, no serial unique, title, event_id fk null, creditor_id fk,
      total_vnd bigint >0, split equal|exact, creditor_residue_vnd bigint, voided_at null, created_at)
bill_shares(bill_id fk, debtor_id fk, units int ≥1, amount_vnd bigint ≥0, status unpaid|paid,
            status_set_by fk null, status_set_at null, pk(bill_id,debtor_id))
bill_log(id bigserial pk, bill_id fk, actor_id fk, kind, debtor_id null, payload jsonb, at)
```

## 6. API outline (JSON, prefix `/api`) — to be formalised in `docs/openapi.yaml`

| Method & path | Purpose |
|---|---|
| `POST /auth/otp/request` · `POST /auth/otp/verify` | Email OTP (verify accepts optional `invite_token`) |
| `GET /auth/google/start?invite=` · `GET /auth/google/callback` | Google OIDC |
| `POST /auth/password/login` · `POST /auth/password/signup` (invite) · `PUT /me/password` | Password (§4) |
| `POST /users/{id}/password-reset` · `GET /auth/password-reset/{token}` · `POST /auth/password-reset` | Manager-issued reset link |
| `POST /auth/logout` · `GET /me` · `PATCH /me` | Session, profile, bank info |
| `POST /users/{id}/impersonate` · `POST /auth/impersonation/end` · `GET /me/impersonations` | Impersonation (§4, A10) |
| `PUT /me/pay-qr` (raw image body) · `DELETE /me/pay-qr` | Static QR image (§4); viewed at its media URL |
| `GET /invites/lookup/{token}` | Public: inviter name, validity |
| `POST /invites` `{placement}` · `GET /invites` · `DELETE /invites/{id}` | Manage own invites |
| `GET /tree` · `POST /users/{id}/cut` · `POST /users/{id}/uncut` · `PATCH /users/{id}` | Tree: any member. Mutations: manage rule (§4) |
| `GET /users` | Active members (creditor / participant pickers) |
| `GET /events?scope=upcoming\|past` · `POST /events` · `GET/PATCH /events/{id}` | Events |
| `POST /events/{id}/cancel` · `POST /events/{id}/repeat` · `GET /events/{id}/ics` | Event actions |
| `PUT /events/{id}/rsvp` `{guests}` · `DELETE /events/{id}/rsvp` | Join/update/leave |
| `GET /bills?include_settled=` · `POST /bills?remind=` · `GET/PUT /bills/{id}` · `POST /bills/{id}/void` | Bills (PUT = full draft replacement) |
| `POST /bills/preview` | Compute split without saving (form live preview; no bill exists yet) |
| `PUT /bills/{id}/shares/{debtor_id}/status` `{status}` | Mark paid/unpaid |
| `GET /bills/{id}/shares/{debtor_id}/payment` | How to pay one share: VietQR payload or static image (§4) |
| `GET /balances` | Home: owe / owed |
| `GET /banks` | NAPAS BIN list |

Share text (B7) is composed client-side from API data; no endpoint. The bill reminder (C6) is an email sent by
`POST /bills?remind=true`.

Errors: RFC 9457 `application/problem+json` with a machine-readable `code`; validation (schema or domain) is 422.
Any operation may return 500 `internal_error` (unexpected failure; no internals in the body) and 503
`service_unavailable` (e.g. database unreachable) with `Retry-After`; `otp/request` adds 503 `email_unavailable` (§4). Mutations require `Content-Type: application/json`
(+ SameSite=Lax cookie) as CSRF defence; no CORS (same origin). Sole exception: `PUT /me/pay-qr` takes
`image/png` or `image/jpeg`. That is also not a CORS-safelisted type, so a cross-site request still needs a
preflight, which fails without CORS: the same defence holds.

## 7. Stack & layout

- `backend/` — Python 3.12, uv, FastAPI, SQLAlchemy 2 (async, psycopg 3), Alembic, Pydantic v2,
  Authlib (OIDC), pytest + testcontainers-postgres. ruff + pyright strict.
- `frontend/` — SvelteKit + TypeScript, `adapter-static` SPA, PWA manifest, types generated from
  `docs/openapi.yaml` via `openapi-typescript`. Vitest + Playwright.
- `deploy/` — Fly.io. `Dockerfile` (multi-stage: build the SPA, then the API image, which serves the SPA build as
  static files with `200.html` fallback for non-`/api` paths; `/_app/immutable/*` cached immutable, everything else
  `no-cache`), `fly.toml` for the app (region `sin`, TLS at Fly's proxy, cert for `snc.sarl` via `fly certs`,
  Cloudflare DNS only), `db/fly.toml` for Postgres (official `postgres:16` image + volume, `ltree` + `citext`,
  private network only), media bucket (Cloudflare R2, location hint Asia-Pacific; custom domain `img.snc.sarl`,
  Smart Tiered Cache on, a response-header rule adding `X-Content-Type-Options: nosniff`; the API holds an R2 token
  scoped to that bucket and a zone token that may only purge cache), nightly `pg_dump` from a scheduled Machine to storage off Fly (destination TBD) on top of
  Fly's daily volume snapshots. Migrations run as the release command (`alembic upgrade head`). Local dev keeps
  `backend/compose.yaml`; in dev the media store is a local directory the API serves under `/media/`, so
  `pay_qr_url` is same-origin there. The SPA loads QR images from the media origin: a CSP, if one is added, must
  allow it in `img-src`.
- Worktrees: `~/projects/snc-backend` (branch `backend`), `~/projects/snc-frontend` (branch `frontend`).

## 8. Out of scope (v1)

Netting, bank-webhook reconciliation, push/email notifications (besides OTP and the one-off bill reminder, C6), repeated or scheduled reminders, recurring series,
multi-currency, i18n, guest accounts, invite quotas, groups visible in the app (names, switching, membership in
more than one), Postgres row-level security for groups (isolation is enforced in the API and proven by a
cross-group test per operation that takes an id). Deferred to a later iteration: RSVP cutoff and the
`late_leave` flag (B6).

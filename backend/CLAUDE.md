# SNC backend (extends ../CLAUDE.md)

Python 3.12 · uv · FastAPI · SQLAlchemy 2 async (psycopg 3) · Alembic · Pydantic v2 · Postgres 16.

## Commands (run from `backend/`)

```bash
cp .env.example .env                  # once
docker compose up -d --wait           # Postgres :54329, Mailpit SMTP :1025 / inbox http://127.0.0.1:8025
uv run alembic upgrade head
uv run uvicorn snc.main:app --reload  # http://127.0.0.1:8000/api/docs when SNC_DEBUG=true

uv run ruff format . && uv run ruff check . && uv run pyright   # must be clean
uv run pytest --cov                   # needs Docker (testcontainers spins its own PG 16)
uv run alembic check                  # models ↔ migrations drift
```

## Layout

- `src/snc/main.py` app factory · `settings.py` env (`SNC_*`) · `db.py` engine + per-request txn
- `errors.py` RFC 9457 problems; raise `ApiError(status, code)` with a `ProblemCode`
- `middleware.py` 415 guard (CSRF, SPEC §6); only `PUT /me/pay-qr` takes image/png|jpeg (`_EXCEPTIONS`) · `auth.py` session cookie → `Principal`
- `isolation.py` SPEC v0.18 §4 Groups, the **only** place that knows about groups (a group = one
  root's tree, first ltree label). Load by id only via `isolation.user/event/bill` (foreign id = the
  404 of an unknown id); listings add `users_in/events_in/bills_in`. `tests/test_isolation.py`
  derives its matrix from openapi; `tests/test_admin.py` fails on a by-id load of Event/Bill elsewhere.
- `tree.py` SPEC §4 tree rules: `active_clause` (shared with auth), manage rule, cut/uncut
- `invites.py` create/lookup/list/revoke and `join` (the only place a user is created from an
  invite; OTP and password signup share it). Links are reusable (SPEC v0.23): `join` share-locks
  the invite and sets `users.invite_id`, the invite row is never written by a join · `lock_email` advisory lock per address
- `impersonation.py` SPEC §4 Impersonation (A10): start/end/history; `auth.resolve` re-checks the
  manage rule per request; `impersonation.forbid(me)` guards the member's own acts
- `password_auth.py` login/signup/change + per-account failure throttle (in process) · `tokens.py` random token + SHA-256 at rest
- `passwords.py` Argon2id hash/verify (+ `*_async`, threadpool) and NIST policy; tests patch
  `passwords.PARAMS = TEST_PARAMS` · `password_reset.py` manager-issued links (SPEC §4)
- `otp.py` email codes (SPEC §4 OTP): request/verify, invite redemption on first login
- `ratelimit.py` in-process sliding window · `client_ip.py` client IP (`SNC_CLIENT_IP_HEADER`) and
  the `ip_budget` route dependency (SPEC v0.11 per-IP limit); tests get a fresh budget per client fixture
- `events.py` gatherings + RSVPs; `first_fit` is the pure B4 waitlist rule (Hypothesis-tested);
  `check_end` + `update` hold the SPEC v0.22 end-time rules (the duration is what is kept);
  every RSVP mutation locks the event row · `ics.py` RFC 5545 export · `balances.py` home C5
- `bills.py` bill writes (create/replace/void/share status/payment); every mutation locks the bill
  row · `bill_views.py` wire views + C8 list (keyset on `bills.no`) · pure: `split.py`
  (largest remainder), `vietqr.py` (EMVCo payload, CRC, memo), `textfold.py` (ASCII fold)
- `reminders.py` SPEC v0.20 C6 one-off bill reminder: `DailyBudget` (in-process cap,
  `SNC_REMINDER_DAILY_CAP`), `compose`, background `deliver`; `bills.create` decides who is mailed
- `pay_methods.py` bank account / static QR + the §4 invariant (user row lock, shared with
  `bills.create`) · `qrimage.py` sniff + re-encode (Pillow) + find/straighten/crop the QR (zxing-cpp; tests build codes with `tests/qr.py`) · `banks.py` NAPAS snapshot loader
- `media.py` SPEC §4 Media storage (obstore): `MediaStore` put/remove/discard/listing, random
  keys, Cloudflare purge; `Media` dependency. Replaced objects are discarded in a BackgroundTask,
  i.e. after COMMIT. Dev = local dir mounted at `/media` (`media_files.py`); tests get a
  `MemoryStore` per test (`conftest._fresh_limits`) and a SeaweedFS container for real S3.
- `admin.py sweep-media [--dry-run]` deletes unreferenced objects older than 1 h
- `spa.py` serves the SPA build when `SNC_SPA_DIR` is set (200.html fallback, immutable `_app/immutable`)
- `admin.py` operator CLI: `uv run python -m snc.admin create-root EMAIL NAME` (each call starts a
  group), `list-groups`
- `data/` package data (common-password list; provenance in `data/README.md`)
- `mail/` email: `contract.py` (port + guarantees), `smtp.py`, `templates.py`, `deps.py` (`Mailer`)
- `models.py` ORM (SPEC §5) · `schemas/` wire models (mirror `components.schemas`)
- `routers/` one function per OpenAPI operation; `operation_id` must equal the spec's
- `migrations/versions/` hand-reviewed; never import `snc.*` from a migration

## Rules

- `tests/test_contract.py` fails if a route/operationId/success status diverges from
  `docs/openapi.yaml`. Fix the code, or propose a spec change on `main` — never edit the spec here.
- `not_implemented()` (501) is scaffolding; it is not in the contract and must not ship.
- Request models: `RequestModel` (strict, extra=forbid). FastAPI validates the parsed dict in
  Python mode, so timestamps/UUIDs in bodies must be `Timestamp` / `WireUuid` (`Strict(False)`).
  Every mutation, DELETE included, needs `Content-Type: application/json` (SPEC §6). Optional-vs-null matters on PATCH:
  use `model_fields_set`.
- Enumerations are `text` + `CHECK`, not PG enums. `bill_log` is append-only via trigger.
- Every connection runs with `timezone=UTC`; `Timestamp` rejects naive input and emits UTC.
- Never move imports under `TYPE_CHECKING`: FastAPI/Pydantic resolve annotations at runtime.
- Email: depend on `Mailer` / `EmailSender`, never on `SmtpEmailSender`. Any new implementation
  must be added to the parametrized suite in `tests/mail/test_contract.py`. Endpoint tests use
  `tests.fakes.MemoryEmailSender` via `app.dependency_overrides[get_email_sender]`.
- 5xx: unhandled → 500 `internal_error`; DB outage (SQLSTATE 08/53/57, refused connect) → 503
  `service_unavailable`. `DbSession` uses `scope="function"` so COMMIT failures reach the client.
  OTP mail goes out after the response (`otp.deliver` via `BackgroundTasks`); 503 `email_unavailable`
  only while `mail.health.RelayHealth` says the relay is down (SPEC v0.10 §4 Delivery).
- Never log subjects/bodies (OTP codes) or full addresses; use `mask_address`.

## Integrations & environment (state as of 2026-12-06)

Secrets come only from env / `.env` (git-ignored, mode 600). Never commit them or echo them in logs.

**Mail (OTP) — provisioned, verified.**
- Provider: Resend, sending domain `mail.snc.sarl` (region `ap-northeast-1`). DNS lives in the
  Cloudflare zone `snc.sarl`; records are managed outside this repo.
- Prod env: `SNC_SMTP_URL=smtps://resend:<key>@smtp.resend.com:465` (implicit TLS) and
  `SNC_MAIL_FROM="SNC <no-reply@mail.snc.sarl>"`. The key (`snc-backend-smtp`) is
  sending-only and scoped to `mail.snc.sarl`.
- The From address MUST be `@mail.snc.sarl`. The apex `snc.sarl` is locked down
  (SPF `-all`, DMARC `p=reject; sp=reject`), so mail from the apex is rejected. The subdomain
  has its own DMARC (`p=none`, relaxed); tightening it is a DNS change, not a code change.
- Free tier: 100 emails/day, 3,000/month. The SPEC §4 OTP rate limits must keep real traffic
  far below that. The only other mail is the bill reminder (SPEC v0.20 C6), capped at
  `SNC_REMINDER_DAILY_CAP` (default 50/24 h); don't add more outgoing mail without revisiting this.
- A developer's local `.env` may point at Resend (real mail, uses quota) or Mailpit (the
  commented line). Tests never use either: SMTP tests use the in-process server in
  `tests/mail/smtp_server.py`, endpoint tests `MemoryEmailSender`. Never add a test that
  reaches a real relay.

**Still to do on the backend side.**
- VietQR acceptance: scan a generated payload with 3 real banking apps (manual; NEXT_ITERATION).
- Google OIDC: optional and off this iteration (SPEC v0.11). Empty `SNC_GOOGLE_CLIENT_ID` →
  `googleStart` / `googleCallback` answer 404 `not_found`; the real flow is still a stub.
- Media (SPEC v0.16): R2 bucket `snc-media` behind `https://img.snc.sarl`, provisioned
  2026-12-06 (FINDINGS F8); `SNC_MEDIA_*` / `SNC_CF_*` are Fly secrets on `snc-sarl`. Images are
  not in `pg_dump`. `sweep-media` still needs a schedule (deploy).
- Bank list: committed snapshot `src/snc/data/banks.json` (2026-12-06, provenance in
  `data/README.md`); refresh by hand, never fetch at runtime.
- Public origin: `https://snc.sarl` on Fly.io (SPEC v0.11 §1/§7); `SNC_CLIENT_IP_HEADER=fly-client-ip` there.
- `deploy/` (SPEC §7: Caddy, Compose, `pg_dump` backups) does not exist yet.

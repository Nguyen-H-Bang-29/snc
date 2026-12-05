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
- `tree.py` SPEC §4 tree rules: `active_clause` (shared with auth), manage rule, cut/uncut,
  invites · `tokens.py` random token + SHA-256 at rest
- `mail/` email: `contract.py` (port + guarantees), `smtp.py`, `templates.py`, `deps.py` (`Mailer`)
- `models.py` ORM (SPEC §5) · `schemas/` wire models (mirror `components.schemas`)
- `routers/` one function per OpenAPI operation; `operation_id` must equal the spec's
- `migrations/versions/` hand-reviewed; never import `snc.*` from a migration

## Rules

- `tests/test_contract.py` fails if a route/operationId/success status diverges from
  `docs/openapi.yaml`. Fix the code, or propose a spec change on `main` — never edit the spec here.
- `not_implemented()` (501) is scaffolding; it is not in the contract and must not ship.
- Request models: `RequestModel` (strict, extra=forbid). Optional-vs-null matters on PATCH:
  use `model_fields_set`.
- Enumerations are `text` + `CHECK`, not PG enums. `bill_log` is append-only via trigger.
- Every connection runs with `timezone=UTC`; `Timestamp` rejects naive input and emits UTC.
- Never move imports under `TYPE_CHECKING`: FastAPI/Pydantic resolve annotations at runtime.
- Email: depend on `Mailer` / `EmailSender`, never on `SmtpEmailSender`. Any new implementation
  must be added to the parametrized suite in `tests/mail/test_contract.py`. Endpoint tests use
  `tests.fakes.MemoryEmailSender` via `app.dependency_overrides[get_email_sender]`.
- 5xx: unhandled → 500 `internal_error`; DB outage (SQLSTATE 08/53/57, refused connect) → 503
  `service_unavailable`. `DbSession` uses `scope="function"` so COMMIT failures reach the client.
  OTP send: `mail.deps.delivery_problem()` (transient → 503 `email_unavailable`, permanent → 204).
- Never log subjects/bodies (OTP codes) or full addresses; use `mask_address`.

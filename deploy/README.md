# Deploy (Fly.io, SPEC v0.11 §7)

Two Fly apps in region `sin`, on one private network:

| App | What | Public |
|---|---|---|
| `snc-sarl` | API + SPA (`deploy/Dockerfile`, `deploy/fly.toml`), exactly **one** machine | `https://snc.sarl` |
| `snc-sarl-db` | `postgres:16` + volume `pgdata` (`deploy/db/fly.toml`) | no (`snc-sarl-db.internal:5432`) |

Why one API machine: per-IP / per-account limits, relay health and pending OTP sends are in process
memory (SPEC §4). Always pass `--ha=false`; never `fly scale count` above 1 until they move to Postgres.

## One-time setup

```bash
fly apps create snc-sarl-db && fly apps create snc-sarl
fly volumes create pgdata -a snc-sarl-db -r sin -s 1 --snapshot-retention 14 -y

# Generated password, never echoed; same value goes into the API's DATABASE_URL.
PW=$(openssl rand -hex 24)
printf 'POSTGRES_PASSWORD=%s\n' "$PW" | fly secrets import -a snc-sarl-db --stage
printf 'SNC_DATABASE_URL=postgresql+psycopg://snc:%s@snc-sarl-db.internal:5432/snc\n' "$PW" \
  | fly secrets import -a snc-sarl --stage
unset PW
printf 'SNC_SMTP_URL=%s\n' "smtps://resend:<sending key>@smtp.resend.com:465" | fly secrets import -a snc-sarl --stage

fly deploy -c deploy/db/fly.toml --ha=false

fly ips allocate-v6 -a snc-sarl          # dedicated IPv6 (free); IPv4 stays shared (free)
fly certs add snc.sarl -a snc-sarl        # then Cloudflare (DNS only): A -> shared v4, AAAA -> v6
```

## Deploy the app

Build context must contain `backend/`, `frontend/` and `deploy/` (i.e. main after the worktree PRs merge):

```bash
fly deploy -c deploy/fly.toml --dockerfile deploy/Dockerfile --ha=false .
```

The release command runs `alembic upgrade head` before the new machine takes traffic.
First deploy only: `fly ssh console -a snc-sarl -C 'python -m snc.admin create-root <email> "<name>"'`.

## Operations

- Logs: `fly logs -a snc-sarl`. DB shell: `fly ssh console -a snc-sarl-db -C 'psql -U snc snc'`.
- Backups, two layers:
  - Fly volume snapshots, daily, 14 days (`fly volumes snapshots list <vol> -a snc-sarl-db`).
  - Off Fly: app `snc-sarl-backup`, machine `backup-daily` (`--schedule daily`, `deploy/backup/`) runs
    `pg_dump -Fc` as the read-only role `snc_backup` (`pg_read_all_data`) and overwrites one Google Drive file,
    `snc-backup.dump`, owned by Bang and shared (Editor) with service account `snc-bak@sport-n-culture`. Drive
    keeps ~30 days of revisions; the file description holds the timestamp and sha256. Secrets:
    `PGPASSWORD`, `GDRIVE_SA_JSON_B64`, `GDRIVE_FILE_ID`. Logs: `fly logs -a snc-sarl-backup` (look for
    `backup ok`). Nothing alerts on failure: check the file's "Last modified" now and then.
  - Restore: Drive → file → Manage versions → download one, then
    `pg_restore --no-owner --no-privileges -d <empty db> <file>`. Drill done 2026-12-06 (counts matched prod).
  - Update the job: `cd deploy/backup && fly machine run . --dockerfile Dockerfile -a snc-sarl-backup ...`
    with the same `--schedule daily` flags and env, then destroy the old machine.
- Local image check: build the context above with `docker build -f deploy/Dockerfile .`.

## Media (static QR images, SPEC v0.16 §4 Media storage)

- Cloudflare R2 bucket `snc-media` (APAC), served only through the custom domain `https://img.snc.sarl`
  (`r2.dev` disabled). Zone `snc.sarl`: Smart Tiered Cache on; transform rule "SNC media: nosniff" adds
  `X-Content-Type-Options: nosniff` on `img.snc.sarl`. Set up 2026-12-06 (docs/FINDINGS.md F8).
- Tokens (Cloudflare dashboard → API Tokens), both least-privilege:
  - `snc-media-r2 (snc-sarl API)`: R2 object write on `snc-media` only. S3 key id = token id, S3 secret =
    sha256(token value).
  - `snc-cache-purge (snc-sarl API)`: Cache Purge on `snc.sarl` only.
- API secrets on `snc-sarl`: `SNC_MEDIA_BUCKET`, `SNC_MEDIA_S3_ENDPOINT`, `SNC_MEDIA_S3_KEY_ID`,
  `SNC_MEDIA_S3_SECRET`, `SNC_MEDIA_PUBLIC_URL`, `SNC_CF_ZONE_ID`, `SNC_CF_PURGE_TOKEN`. A bucket implies
  `SNC_MEDIA_BACKEND=s3`; if any of them is missing the app refuses to start rather than writing to local disk.
- **Not in the backups.** `pg_dump` holds only object keys. If the bucket is lost, members re-upload; a restored
  DB whose keys point at missing objects shows broken images until they do.
- Orphan sweep (objects no user references, older than 1 h, e.g. from failed requests):
  ```bash
  fly ssh console -a snc-sarl -C 'python -m snc.admin sweep-media --dry-run'   # then without --dry-run
  ```
  Scheduled, daily, as a machine in the API app (it inherits the app's secrets; no service, exits when done):
  ```bash
  IMG=$(fly image show -a snc-sarl --json | jq -r '.[0] | "\(.Registry)/\(.Repository):\(.Tag)"')
  fly machine run "$IMG" python -m snc.admin sweep-media -a snc-sarl --schedule daily \
    --name sweep-media --region sin --vm-size shared-cpu-1x --vm-memory 256 --restart no
  ```
  It keeps the image it was created with; re-create it when `snc.admin` or the schema changes. Logs:
  `fly logs -a snc-sarl` (look for `sweep-media`).
- Rotating a token: create the new one, `fly secrets set`, deploy, then revoke the old one.

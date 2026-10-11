# PaperDesk — deployment guide

This guide supersedes `docs/DEPLOYMENT.md`. Read the **status** section first: some steps have not been run
in this sandbox, and those are marked.

## 0. Status of what is verified

| Area | Status (2026-10-11) |
|---|---|
| Backend tests, SQLite | 329 passed, 1 skipped (`docs/evidence/pytest_sqlite_final.log`) |
| Backend tests, PostgreSQL 17.11 | 329 passed, 1 skipped (`docs/evidence/pytest_postgres_final.log`). The owner's compose file pins **16**; not run on 16 (R-91) |
| Frontend production build | `npm run build` passes (`docs/evidence/npm_build_production.log`) |
| Migrations 0020 and 0021, upgrade, downgrade and upgrade again | Verified on SQLite (dev.db copy) and PostgreSQL |
| Bank restore (insert-only and `--replace`) | Verified on a fresh migrated PostgreSQL database and on a SQLite copy |
| Migration script SQLite → PostgreSQL | Demonstrated end to end against `paperdesk_verify` (counts match) |
| Fresh extract of the code bundle | `bootstrap.sh` and the API start from `/tmp`, health check reports schema head |
| **Docker images and `docker compose config`** | **NOT verified.** Docker is not available in the build sandbox (R-90). Run them on your server first |
| **Vercel deployment** | **NOT verified.** No Vercel account was used. The build passes locally |
| **Neon** | **NOT verified.** The script works against any PostgreSQL 16+ URL. No Neon project was created |

## 1. Choose a target

**Option A — one server with Docker Compose (recommended).** Caddy serves HTTPS and routes `/api` to FastAPI and
the rest to Next.js. PostgreSQL runs inside the stack with nightly backups. Needs Docker with the compose plugin, a
domain pointing at the server, and ports 80 and 443 open.

**Option B — split hosting.** The API runs anywhere that can reach PostgreSQL (for example on a small VM or a
container host). The database is Neon. The web app is on Vercel with `NEXT_PUBLIC_API_URL` pointing at the API.

## 2. Configuration you must set

Copy the template and fill in the values. The template is `.env.example` (root). Keep filled-in copies out of git.

```bash
cp .env.example deploy/.env.production        # Option A (compose reads this file)
chmod 600 deploy/.env.production
```

Generate the JWT secret (at least 32 characters; production refuses the development key):

```bash
python3 -c "import secrets;print(secrets.token_urlsafe(48))"
```

Rules enforced at start-up in production (`backend/app/startup_guard.py`):

- `APP_ENV=production` refuses to start with a development JWT secret, with the development seed passwords
  (`super123`, `principal123`, `physics123`, `student123`), with a SQLite `DATABASE_URL`, or with a schema that is
  not at the newest migration.
- Blank values fall back to the development defaults **only** outside production. In production a blank password or
  secret stays blank and the server refuses to start.
- Passwords are never put on the command line. `create-user` prompts for them.

### Database URL

PaperDesk accepts `postgres://`, `postgresql://` and `postgresql+psycopg://`. It rewrites them to psycopg.

| Where | URL | Why |
|---|---|---|
| Neon (Option B) | `postgresql://USER:PASS@ep-xxxx.REGION.aws.neon.tech/paperdesk?sslmode=require` | TLS. Production adds `sslmode=require` if you leave it out |
| Neon migrations | Use the **direct** (non-pooled) URL | Migrations do not work through the pooler |
| Compose, internal database (Option A) | `postgresql+psycopg://…@postgres:5432/paperdesk?sslmode=disable` | Set in `docker-compose.prod.yml`. The database has no TLS and stays on the internal network (R-89) |
| Local PostgreSQL, no TLS | `postgresql://paperdesk:PASS@localhost:5432/paperdesk?sslmode=disable` | Only on a private machine |

### Browser and CORS

- Option A: nothing to set. Caddy serves both the web app and `/api` on one origin, so `NEXT_PUBLIC_API_URL` stays empty.
- Option B: set `CORS_ORIGINS=https://YOUR-VERCEL-DOMAIN` on the API, and `NEXT_PUBLIC_API_URL=https://YOUR-API-DOMAIN`
  on Vercel **before the build**. Next.js bakes `NEXT_PUBLIC_*` values in at build time, so change it and redeploy.

## 3. Option A — Docker Compose on one server

```bash
git clone <repo> /opt/paperdesk && cd /opt/paperdesk      # or unpack the bundle
cp .env.example deploy/.env.production && chmod 600 deploy/.env.production
$EDITOR deploy/.env.production                            # every CHANGE ME / blank required value
scripts/deploy.sh                                         # back up, migrate, build, start, health check
```

`scripts/deploy.sh` does, in order: builds the new images, backs up the database, runs
`alembic upgrade head` with the **new** code, starts the containers, and checks `/api/health`. If a step fails it
stops and the previous containers keep running.

Then, once:

```bash
docker compose -f docker-compose.prod.yml --env-file deploy/.env.production \
  exec fastapi create-user --email owner@yourschool.pk --name "Platform owner" --role super_admin
```

Reference data (SLOs, patterns) is loaded by `python -m app.seed`. Run it **once** after the first migration, inside the
API container. It refuses development passwords in production. This step was not run against a production-mode database
in this sandbox, so check the counts it prints.

Check: `curl -s https://YOUR-DOMAIN/api/health` must show `"schema_current": true` and
`"schema_revision"` equal to `"schema_head"`.

Logs go to stdout (level from `LOG_LEVEL`, default `INFO`): `docker compose -f … logs -f fastapi`.

## 4. Option B — Neon + API host + Vercel

1. **Neon.** Create a project. Copy the direct connection string (with `sslmode=require`).
2. **Schema.** On your machine, from the repo root, with the direct URL:
   ```bash
   cd backend && ALEMBIC_DATABASE_URL='postgresql://…?sslmode=require' .venv/bin/alembic upgrade head
   ```
3. **Bank.** Move the owner's bank with the migration script (it reads SQLite, never writes to it):
   ```bash
   NEON_DATABASE_URL='postgresql://…?sslmode=require' scripts/migrate_sqlite_to_neon.sh backend/dev.db
   ```
   It backs up the source, exports the bank, runs the migrations, restores the rows the migrations do not carry
   (insert-only), and checks the counts. It exits non-zero if the counts differ.
4. **API.** Run the API as a service, for example:
   ```bash
   cd backend && APP_ENV=production DATABASE_URL='postgresql://…?sslmode=require' \
     CORS_ORIGINS='https://YOUR-VERCEL-DOMAIN' APP_BASE_URL='https://YOUR-API-DOMAIN' \
     JWT_SECRET='…' LOG_LEVEL=INFO \
     .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers
   ```
   Put it behind HTTPS (a reverse proxy or the host's TLS).
5. **Web.** Import the repo into Vercel with the root set to `frontend/` (it reads `frontend/vercel.json`). Set
   `NEXT_PUBLIC_API_URL=https://YOUR-API-DOMAIN` and deploy. Confirm with a login on the Vercel URL.

## 5. Backups

| Option | What runs | Where it goes | Restore |
|---|---|---|---|
| A | `backup` service (nightly, `BACKUP_HOUR_UTC`), plus `scripts/backup.sh` on demand | `./backups/*.dump`, pruned after `BACKUP_RETENTION_DAYS` | `pg_restore` into a fresh database, then `alembic current` |
| A | cron entry for `scripts/backup.sh` (example in the script) | same | same |
| B | Neon point-in-time restore / branches | Neon | create a branch from the time you need |
| Both | the bank as a file: `python backend/scripts/export_bank.py --database-url … --out-dir backend/exports` | `backend/exports/` (keep off git) | `scripts/restore_bank.sh --bank …` |

Keep at least one off-server copy of the bank export and the latest dump.

## 6. Restoring the question bank

```bash
scripts/restore_bank.sh --bank backend/exports/bank_YYYYMMDD-HHMMSS.json --dry-run     # shows the plan, changes nothing
scripts/restore_bank.sh --bank backend/exports/bank_YYYYMMDD-HHMMSS.json               # insert-only (default)
```

- Default: inserts questions whose `code` is missing, with their options. Existing rows are left as they are.
- `--replace`: updates rows that differ (each change audited, with before and after values) and **archives** rows
  that are not in the export. Nothing is hard-deleted. Refused if it would archive more than 20% of live rows,
  unless you add `--force-large-archive`.
- Before any write, the current bank is exported to `backups/pre-restore-*.json`.
- `backend/dev.db` is refused unless `PAPERDESK_ALLOW_DEV_DB_IMPORT=1` is set (owner sign-off).

## 7. Upgrades and rollback

- Upgrade: `scripts/deploy.sh` (Option A) or redeploy the API and run `alembic upgrade head` first (Option B).
- Roll back the schema one step with `alembic downgrade -1` **only** if the last migration is known to be reversible.
  Migration 0021 clears tags on draft rows. Migration 0020 removes the options it wrote to UrduMMLU drafts. Both
  downgrades were tested on SQLite and PostgreSQL. Take a backup first.
- Roll back the application by redeploying the previous image or commit. Restore the database from the matching
  backup if the schema also changed.

## 8. Health and smoke test

- `GET /api/health` returns `status`, `database`, `dialect`, `app_env`, `schema_revision`, `schema_head`,
  `schema_current`. Anything other than `"status": "ok"` and `"schema_current": true` is a failed deploy.
- Log in as the super admin. Open **Platform review** and check the counts on the three tabs.
- Approving a `us-benchmark` row needs a reason. Bulk approve never takes those rows.

## 9. Known gaps for the first production deploy

- Docker images, `docker compose config` and Caddy certificate issuance are unverified here (R-90).
- PostgreSQL 16 (the compose pin) has not been run in this sandbox. The sandbox runs 17 (R-91).
- Vercel and Neon have not been exercised with real accounts.
- The 12 quarantined Ustad 360 rows are in the bank export and in `seed_data/tier_b_seed.json` (R-92).
- Read `RISK_REGISTER.md` (R-84 to R-93) before go-live.

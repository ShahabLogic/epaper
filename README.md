# PaperDesk

PaperDesk builds Pakistani board-style exam papers from a question bank. It has a FastAPI backend, a Next.js web app,
and a PostgreSQL (production) or SQLite (development) database. The previous README is kept at
`docs/ARCHIVE_README_pre_production.md`.

- **Deploying?** Read [`DEPLOY.md`](DEPLOY.md). It lists what has and has not been verified.
- **Risks and open decisions:** [`RISK_REGISTER.md`](RISK_REGISTER.md). Production-turn report: `docs/PRODUCTION_TURN_REPORT.md`.
- **Data sources and licences:** [`DATA_SOURCES.md`](DATA_SOURCES.md).

## Quick start (development)

Needs Python 3.11+ and Node 18+. No Docker, no database server.

```bash
scripts/bootstrap.sh                 # venv, npm packages, .env from .env.example, dev database migrated to head
scripts/run_dev.sh                   # API on :8000 and web on :3000
```

Open http://localhost:3000. Development seeds the demo accounts at start-up:

| Role | Email | Password |
|---|---|---|
| Super admin | super@paperdesk.pk | super123 |
| School admin | principal@school.pk | principal123 |
| Teacher | teacher@school.pk | physics123 |
| Student | student@school.pk | student123 |

These passwords are for development only. Production refuses them.

To load the owner's question bank into a fresh development database, pass an export:
`scripts/bootstrap.sh --bank backend/exports/bank_YYYYMMDD-HHMMSS.json`.

## Production

Use Docker Compose on one server (Caddy, FastAPI, Next.js, PostgreSQL 16, nightly backups), or split hosting
(API on a host, PostgreSQL on Neon, web on Vercel). Both are described in [`DEPLOY.md`](DEPLOY.md).

Production refuses to start with a development JWT secret, development passwords, a SQLite database, or a schema that
is not at the newest migration. `/api/health` reports the schema state.

## Repository layout

| Path | What it is |
|---|---|
| `backend/app/` | FastAPI application: routers, models, startup guard, PDF and DOCX rendering, review workflow |
| `backend/migrations/` | Alembic migrations. Data migrations read JSON from `migrations/data/` |
| `backend/scripts/` | `export_bank.py` (read-only bank export), `restore_bank.py` (insert-only by default), `bank_counts.py` |
| `backend/tests/` | pytest suite. `test_ui_*.py` are browser tests and need the UI stack |
| `frontend/` | Next.js app. `lib/api.ts` is the only place that builds API URLs |
| `scripts/` | `bootstrap.sh`, `run_dev.sh`, `make_bundle.sh`, `restore_bank.sh`, `migrate_sqlite_to_neon.sh`, `deploy.sh`, `backup.sh` |
| `deploy/` | Caddy configuration and the backup loop used by the compose stack |
| `docker-compose.prod.yml` | Production stack (Option A in `DEPLOY.md`) |
| `docs/` | Reports, evidence logs and research notes |
| `seed_data/` | Seed content loaded in development |

Board PDFs, OCR output and processed board-sourced data are **not** in the repository or the code bundle. The
migration data files in `backend/migrations/data/` do hold draft questions from licensed open sources (CC-BY and
CC-BY-SA), because the migrations need them to rebuild the bank (R-93). See `DATA_SOURCES.md` for attribution.

## Tests

```bash
cd backend
.venv/bin/python -m pytest tests -q --ignore-glob='tests/test_ui_*'     # SQLite
PAPERDESK_TEST_DATABASE_URL='postgresql+psycopg://USER:PASS@localhost:5432/paperdesk_test' \
  .venv/bin/python -m pytest tests -q --ignore-glob='tests/test_ui_*'  # PostgreSQL (throwaway database)
bash ../scripts/run_ui_tests.sh                                          # browser tests (starts its own stack)
```

The test suite refuses to open `backend/dev.db`, and refuses a PostgreSQL database named like the dev database.

Latest results are in `docs/evidence/`: `pytest_sqlite_final.log`, `pytest_postgres_final.log` and `pytest_ui_final.log`.

## Bank operations

| Task | Command |
|---|---|
| Export the bank (read-only) | `backend/.venv/bin/python backend/scripts/export_bank.py --database-url URL --out-dir backend/exports` |
| Show the bank counts | `backend/.venv/bin/python backend/scripts/bank_counts.py --database-url URL` |
| Restore from an export (plan only) | `scripts/restore_bank.sh --bank FILE --dry-run` |
| Restore from an export (insert-only) | `scripts/restore_bank.sh --bank FILE` |
| Move the SQLite bank to PostgreSQL | `NEON_DATABASE_URL=URL scripts/migrate_sqlite_to_neon.sh backend/dev.db` |
| Build a code bundle | `scripts/make_bundle.sh` (writes `bundles/`, excludes secrets, databases, backups and board data) |

## Licence

Code: see the repository licence file, if one is present. Question content keeps the licence of its source. Each row
records its source and licence, and `DATA_SOURCES.md` lists them. Do not publish content without checking those
licences.

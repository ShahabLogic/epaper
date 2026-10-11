> **Superseded.** The production deployment guide is now `DEPLOY.md` at the repo root. It covers both Docker Compose on one server and split hosting (Neon and Vercel), and says which steps are unverified. Keep this file only as history.

# PaperDesk — Production Deployment

This is the procedure for running PaperDesk on a single Linux server with Docker. Everything
runs on that one host: Caddy (HTTPS), the FastAPI API, the Next.js web app, PostgreSQL 16, and a
nightly backup service. No managed platform is used, and no database is managed outside the host.

Status of what is verified is recorded in §10. Read that before you rely on a step.

---

## 1. What runs

| Service    | Image                        | Role                                                          |
|------------|------------------------------|---------------------------------------------------------------|
| `caddy`    | `caddy:2`                    | Public entry point. HTTPS, `/api/*` to the API, everything else to the web app. |
| `fastapi`  | built from `backend/`        | The API. Uvicorn with 2 workers, `APP_ENV=production`. Runs as uid 10001. |
| `nextjs`   | built from `frontend/`       | The web app, Next.js standalone server. Runs as uid 10001.     |
| `postgres` | `postgres:16`                | The database. Data lives in the `pgdata` volume.               |
| `backup`   | `postgres:16`                | Nightly `pg_dump` into `./backups`, with 7-day rotation.       |

Only Caddy publishes ports (80 and 443). The API, web app and database are reachable only on the
internal Docker network.

Files that make up the deployment:

- `docker-compose.prod.yml`: the stack.
- `backend/Dockerfile`, `frontend/Dockerfile`: multi-stage builds. Final images contain no tests,
  no source-control data and no dev dependencies.
- `deploy/Caddyfile`: routing and HTTPS.
- `deploy/backup-loop.sh`: the nightly backup loop inside the `backup` service.
- `.env.example`: every setting, with the ones you must change marked `CHANGE ME`.
- `scripts/deploy.sh`: deploy or upgrade.
- `scripts/backup.sh`: on-demand backup, verified, for cron.
- `scripts/verify_prod_stack.py`: end-to-end check of a running stack.

---

## 2. Before you start

You need:

- A Linux server with at least 2 GB RAM and 10 GB free disk. The PDF renderer (WeasyPrint) and
  the database are the main consumers.
- Docker Engine with the Compose v2 plugin (`docker compose version` must work).
- A DNS `A` record for your domain pointing at the server, and inbound ports 80 and 443 open.
  Caddy needs port 80 for the certificate challenge.
- An SMTP account for sending invitations (see §5). Use a transactional provider on a domain you
  control, and set up SPF, DKIM and DMARC for that domain.
- Your user in the `docker` group, or the ability to run `sudo docker`.

Get the code onto the server, for example by cloning your repository to `/opt/paperdesk`.

---

## 3. First-time setup

```bash
cd /opt/paperdesk
cp .env.example deploy/.env.production
chmod 600 deploy/.env.production
```

Edit `deploy/.env.production` and replace every `CHANGE ME`. The required values are:

| Setting | How to produce it |
|---------|-------------------|
| `PAPERDESK_DOMAIN`, `APP_BASE_URL` | Your public domain, e.g. `paper.school.pk`. `APP_BASE_URL` is the address written into invitation emails. |
| `POSTGRES_PASSWORD` | `python3 -c "import secrets;print(secrets.token_urlsafe(24))"` |
| `JWT_SECRET` | `python3 -c "import secrets;print(secrets.token_urlsafe(48))"`. Must be at least 32 characters and must not be a development key. |
| `SMTP_*`, `SMTP_FROM` | From your mail provider. See §5. |

The API refuses to start in production when `JWT_SECRET` is missing, short or a development key,
and when a seed account uses a known development password. See `backend/app/startup_guard.py`.

Keep `deploy/.env.production` out of version control. It is the only file that holds secrets.

---

## 4. Deploy

```bash
scripts/deploy.sh
```

The script does the following in order, and stops at the first failure:

1. Pulls the latest code (`git pull --ff-only`) when the directory is a git checkout. Set
   `SKIP_PULL=1` to deploy what is already on disk.
2. Builds the `fastapi` and `nextjs` images.
3. Starts `postgres` and waits until it is healthy.
4. **Backs up the database** with `scripts/backup.sh`. This is the restore point if the migration
   goes wrong.
5. Runs `alembic upgrade head` with the new code, in a one-off container.
6. Starts or replaces every service and waits for each health check.
7. Checks `/api/health` inside the API container, within 30 seconds (`HEALTH_TIMEOUT`).
8. Optionally checks a public URL, when `PUBLIC_HEALTH_URL` is set.

If step 5 fails, the old containers are still running. The new code never served traffic against
an unmigrated database.

To use a different env file: `ENV_FILE=/secure/paperdesk.env scripts/deploy.sh`.

### 4.1 Create accounts

The production database starts empty. Nothing is seeded automatically. Create real accounts:

```bash
docker compose -f docker-compose.prod.yml --env-file deploy/.env.production \
  exec fastapi create-user --email principal@school.pk --name "Principal" \
  --role school_admin --school "Your School Name"
```

Roles: `super_admin`, `school_admin`, `teacher`, `student`. A non-super-admin needs `--school`.
The password is prompted for, so it does not appear in shell history. `--password` is available
for scripted use. A duplicate email is refused with exit code 1.

### 4.2 Demo content (optional)

To load the demo school, question bank and board patterns, set the `*_EMAIL` and `*_PASSWORD`
values in the env file to strong, real values, then run:

```bash
docker compose -f docker-compose.prod.yml --env-file deploy/.env.production \
  exec fastapi python -m app.seed
```

Passwords that match the development list are refused. Change every seed password before any
deployment that real people use, and remove the demo accounts when you no longer need them.

---

## 5. Email (invitations)

`MAIL_ADAPTER` selects how invitations are delivered:

- `log`: nothing is sent. The invitation link is written to the log. Use this only to test.
- `smtp`: sends through `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` and
  `SMTP_TLS`. Production uses this.

Invitation tokens are stored hashed. The email contains the link built from `APP_BASE_URL`, so set
that to the public address. Links expire after `INVITE_EXPIRE_HOURS` (default 72).

**Testing SMTP without sending real mail.** Use Mailpit or MailHog, which catch every message and
deliver nothing. Point `SMTP_HOST` at it, with `SMTP_PORT=1025` and `SMTP_TLS=false`. The sandbox
verification used `mailhog/mailhog`. See §10.

---

## 6. Backups and restore

### 6.1 Nightly backup (automatic)

The `backup` service runs `deploy/backup-loop.sh`. It writes `./backups/paperdesk-<UTC>.dump`
once a day at `BACKUP_HOUR_UTC` (default 02:00 UTC). It deletes dumps older than
`BACKUP_RETENTION_DAYS` (default 7). Dumps are in PostgreSQL custom format.

Check that it is scheduled:

```bash
docker compose -f docker-compose.prod.yml --env-file deploy/.env.production logs --tail=5 backup
```

### 6.2 On-demand backup (cron on the host)

```bash
scripts/backup.sh
```

This dumps, then lists the dump with `pg_restore --list` to confirm it is readable. A dump that
fails the check is deleted and the script exits non-zero.

Example crontab entry, run as the user that owns the checkout:

```
30 2 * * * cd /opt/paperdesk && scripts/backup.sh >> /var/log/paperdesk-backup.log 2>&1
```

### 6.3 Copy backups off the server

Every backup on this host is lost if the host is lost. Copy `./backups` to a second location at
least daily, for example with `rsync` to another machine or to encrypted object storage you
control. Local backups protect against mistakes and bad deploys, not against losing the server.

### 6.4 Restore

Restore into a **new, scratch database first**, check the counts, and only then switch over:

```bash
DUMP=backups/paperdesk-20261010-020001.dump
C="docker compose -f docker-compose.prod.yml --env-file deploy/.env.production"
$C exec -T postgres sh -c 'createdb -U "$POSTGRES_USER" restore_check && pg_restore -U "$POSTGRES_USER" --no-owner -d restore_check' < "$DUMP"
$C exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d restore_check -tAc "select count(*) from users"'
$C exec -T postgres sh -c 'dropdb -U "$POSTGRES_USER" restore_check'
```

To replace the live database with a dump, stop the API first (`$C stop fastapi nextjs`), recreate
the database, restore into it, then start the services again. Do this only after a failed
deploy or confirmed data loss, and keep the current database dump as well.

---

## 7. Rollback

- **Code only.** Check out the previous good commit, then run `SKIP_PULL=1 scripts/deploy.sh`.
  The deploy script migrates to `head` again, which is harmless when the schema has not changed.
- **Schema changed.** Migrations are forward-only. If a migration broke things, restore the
  pre-deploy backup that `deploy.sh` wrote in step 4 (see §6.4), then redeploy the previous code.
  The backup is named with the time of that deploy.

Record the commit you deployed and the backup name each time you deploy.

---

## 8. Verify a running stack

```bash
python3 scripts/verify_prod_stack.py --env-file deploy/.env.production --base https://paper.school.pk
```

This checks, through Caddy over HTTPS:

- `/api/health` returns 200.
- The root `/` redirects to `/login` with a `Location` header.
- `/login` renders the sign-in form.
- The API and web containers run as a non-root user.
- A wrong password is refused with 401.
- The teacher account from the env file signs in and receives a token.
- A paper is generated and its PDF downloads as a real PDF.

Add `--seed` only on a fresh stack, to load the demo content first. Pass `--report` to save the
results as JSON.

---

## 9. Operating notes and known limits

- **Health check depth.** `/api/health` returns a static `{"status":"ok"}` and does not check the
  database. The deploy script therefore confirms the API process is up, and
  `verify_prod_stack.py` exercises the database through login and paper generation. A database
  outage will not show up on `/api/health` alone. Add a database ping to the endpoint before
  relying on it for external monitoring.
- **Single host.** There is no failover. Downtime during a host failure lasts until the host or
  its data is restored.
- **Workers.** The API runs with 2 Uvicorn workers. Raise `--workers` in `backend/Dockerfile`
  only after load testing.
- **Logs.** Container logs go to Docker's default driver. Rotate them with the Docker daemon's
  `log-opts` (for example `max-size` and `max-file`), or the host disk will fill.
- **Secrets.** `deploy/.env.production` holds all secrets in plain text on the host. Restrict its
  permissions to the deploy user (`chmod 600`).
- **Development mode.** `docker-compose.prod.yml` runs `next start` in a standalone build, with no
  hot reload and no source mounts. The development server (`npm run dev`, port 3000) is not used.
- **Demo panel.** The demo sign-in panel is a development feature. It appears on development
  builds only, not in production.
- **Redirect at the root.** `frontend/app/page.tsx` is rendered per request. Without
  `dynamic = 'force-dynamic'`, Next prerenders `/` at build time and serves a 307 with no
  `Location` header. This happened on the first production build and is covered by
  `backend/tests/test_ui_root_redirect.py` and by `verify_prod_stack.py`.

---

## 10. Verification record

Verified on the sandbox host (Debian GNU/Linux 13 trixie, Docker Engine 26.1.5, Compose 2.26.1). The sandbox user is not in the docker group, so every docker command ran as `sudo -n docker`. Logs are in
`docs/evidence/prod-stack/`.

| Requirement | Result | Evidence |
|-------------|--------|----------|
| Images build (multi-stage, non-root) | Both built. API runs as uid 10001 and has no `tests/` or `*.db` files. | `image_build.log` |
| Stack boots, every service healthy | Yes, including `postgres:16`, `caddy:2`, `backup`. | `deploy_run4.log` |
| Migrations on Postgres 16 | `upgrade head` applied all 12 revisions on a fresh volume (`deploy_run1.log`). A pre-migration backup ran before the redeploy (`deploy_run4.log`). | `deploy_run1.log`, `deploy_run4.log` |
| `/api/health` returns 200 | 200 inside the container and through Caddy over HTTPS. | `verify_run2.log` |
| `/` renders login | 307 to `/login` with a Location header, after the fix in §9. Before the fix: `root_redirect_before_fix.txt`. | `verify_run2.log`, `root_redirect_before_fix.txt` |
| PDF generated in the container | 201 from `/api/papers/generate`, then a real PDF download (222 KB, `%PDF-`). | `verify_run2.log`, `verify_report.sample.pdf` |
| Backup yields a valid dump | Dump is listed by `pg_restore --list`, restores into a scratch database, and row counts match the live database (users 6, questions 149, papers 1, audit_log 2). | `backup_run1.log`, `backup_restore_list.txt` |
| `create-user` in the container | Creates an account, refuses a duplicate with exit 1, and the new account signs in. | `create_user_check.log` |

Not verified in the sandbox:

- A real public domain and a publicly trusted Let's Encrypt certificate. The sandbox used
  Caddy's internal CA for `localhost`.
- A real SMTP provider. Mail was tested against MailHog only (§5).
- Long-running soak or load behaviour.

### 10.1 Re-verification, MEGA-TURN #4 (2026-10-10)

The sandbox was reset between sessions. Docker was reinstalled (`docker.io` 26.1.5), and `postgres:16`
(16.15) and `mailhog/mailhog` were recreated on loopback. The earlier stack images did not survive, so the
backend image was rebuilt from `backend/Dockerfile`.

| Check | Result | Evidence |
|-------|--------|----------|
| Backend image builds from scratch | Built. Runs as uid 10001. | `docs/evidence/prod-stack/openpyxl_image_build.log` |
| `openpyxl` present in the image | **Fixed.** `openpyxl` was imported at runtime by XLSX import but missing from `backend/requirements.txt`, so a fresh image would have failed on XLSX upload. Added `openpyxl>=3.1`. The image now imports it. | `openpyxl_image_build.log` |
| Sample report PDF renders | Page 1 checked visually: header, instructions, licence footer, watermark. | `docs/evidence/prod-stack/verify_report.sample.p1.png` |
| Postgres suite, non-UI, on a verified-empty DB | 245 passed, EXIT 0. `dev.db` hash unchanged. | `docs/evidence/pg16_nonui_fresh_run2.log` |
| Postgres suite, UI, on a verified-empty DB | 50 passed, EXIT 0. The API and the Next dev server both boot and serve the tests. Sign-in is covered by `test_ui_auth_session`. | `docs/evidence/pg16_ui_fresh_run2.log` |
| SQLite suite, non-UI | 245 passed, EXIT 0. | `docs/evidence/sqlite_nonui_fresh_run1.log` |
| SQLite suite, UI | 50 passed, EXIT 0. | `docs/evidence/sqlite_ui_fresh_run1.log` |

Earlier Postgres runs marked INVALID (`pg16_nonui_run_final2.INVALID.txt`) used a database the reset had not
cleared. They are kept as evidence and are not counted.

Not re-run this session: the full Docker Compose stack (`scripts/deploy.sh` and `verify_prod_stack.py`).
The §10 table above still reflects the earlier run. Repeat it before a real deployment, because the
backend image changed.

### 10.2 Migration 0002 literal diff (MEGA-TURN #5, Phase 0.4)

- **File:** `backend/migrations/versions/0002_slice2_multitenancy.py`, step 6 ("adopt all existing data into Demo School").
- **Change:** the demo-school `INSERT` (the branch that runs on an empty `schools` table) changed from integer literals `1` / `0` to bound booleans `True` / `False` for `is_active` and `enable_tier_b_pool`. The inline comment at that line gives the reason: "Postgres rejects integers in BOOLEAN columns."
- **Effect:** none on SQLite, where `1`/`0` and `True`/`False` store the same values. On Postgres, the old literals would fail the migration.
- **Limit of this record:** the pre-change text is not recoverable. The repository has no git history, and no copy of the earlier file exists in the workspace or backups. This section records the change as the current file and its comment describe it.

# Deploying to production

One Linux server runs the whole stack with Docker Compose:

```
Internet ──443──▶ caddy ──▶ web (gunicorn, 3 workers) ──▶ db (PostgreSQL 16)
         (HTTPS,                     │                 └─▶ redis (rate limits)
          automatic                  └── scheduler (daily jobs)
          certificates)              migrate (runs once per deploy, then exits)
```

| Piece | What it does |
|---|---|
| `caddy` | The only container reachable from outside. Gets and renews Let's Encrypt certificates, redirects HTTP to HTTPS, adds security headers, caps request size at 1 MB, and keeps no access log. |
| `web` | Django under gunicorn. Before starting it runs `check --deploy` and **refuses to start** if the setup is unsafe, for example with no Redis or no PostgreSQL. Port 8000 is never published. |
| `migrate` | Applies database migrations as the database **owner**, then exits. `web` waits until it has finished. |
| `scheduler` | Every day at `SCHEDULER_HOUR`: deletes old lookup logs, clears expired sessions, checks the audit chain, and sends its latest hash off-server. |
| `db` | PostgreSQL. Its first start creates two roles: `verify_owner` (migrations only) and `verify_app` (everything else). |
| `redis` | Rate-limit counters, shared by every worker. Nothing is persisted. |

App containers run as a non-root user, on a read-only filesystem, with all Linux capabilities dropped.

## How the audit log is protected
- **Running app (`verify_app`):** it can read the audit log and add to it, but it **cannot edit, delete or wipe audit rows, switch off the trigger, or change tables.** That holds even if the web app is broken into.
- **Owner role (`verify_owner`):** even the owner can't edit audit rows, because the database trigger refuses. In principle the owner could drop the trigger, which is why:
- **Off-server anchor:** every day the latest entry number and hash are sent to `AUDIT_ANCHOR_WEBHOOK`. Anyone holding an older anchor can show that history wasn't rewritten afterwards.

**Known limit:** the app must be able to change the register itself, such as officer records. Someone with the app's database password could change an officer record **directly in the database**, skipping the two-person approval, and no audit entry would be written. Protect the database credentials, and consider PostgreSQL-level auditing (the `pgaudit` extension) on the register tables.

## Server requirements
- Ubuntu 24.04 LTS or similar, 2 vCPUs, 4 GB RAM and 40 GB disk are enough for a pilot.
- Docker Engine with the Compose plugin.
- A DNS record for your domain pointing at the server.
- Firewall open only on 22 (SSH, keys only), 80 and 443.
- **Data location:** under the Nigeria Data Protection Act, prefer hosting in Nigeria. Otherwise, document the legal basis for transferring data abroad.

## First deployment
```bash
git clone https://github.com/harryetukudo/officer-verify.git /srv/officer-verify
cd /srv/officer-verify
cp .env.example .env && chmod 600 .env
nano .env   # set DOMAIN, ADMIN_URL and every CHANGE-ME (generate each secret separately)
docker compose up -d --build
docker compose ps        # web should become "healthy", migrate "exited (0)"
```

Create the first administrator. They set up their authenticator app at first login:

```bash
docker compose run --rm web createsuperuser
```

Then open `https://<DOMAIN>/<ADMIN_URL>`.

## Updating
```bash
cd /srv/officer-verify
deploy/backup.sh                 # always back up first
git pull
docker compose up -d --build     # migrate runs before the new web starts
```

## Backups
- `deploy/backup.sh` writes `backups/verify-<UTC time>.dump`. Run it daily from the host's cron:
  ```
  15 3 * * * cd /srv/officer-verify && deploy/backup.sh >> /var/log/officer-verify-backup.log 2>&1
  ```
- **Copy the backups off the server, encrypted**, for example with `restic` or `rclone` to storage in another location. The script never deletes anything, so set a retention period (at least 30 days off-server) and prune by hand or with your backup tool.
- **Test a restore every quarter.** `deploy/restore.sh backups/<file>.dump` stops the app, restores, restarts, and checks the audit chain.

## Monitoring
- **Uptime:** watch `https://<DOMAIN>/` from outside. `/healthz` is deliberately not reachable from outside; Docker uses it internally, and `docker compose ps` shows the result.
- **Logs:** `docker compose logs -f web scheduler`. Send them to your log service and **alert on any `ERROR` line**, above all `AUDIT CHAIN BROKEN` and `Could not deliver audit anchor`.
- **Disk space** on the server, and whether the backups arrived off-server.

## Privacy built into the logs
- gunicorn logs only the path and status: no query string (so no service number someone looked up) and no IP address.
- Caddy keeps no access log.
- Lookup logs in the database store only salted hashes of IP addresses and phone numbers, and are deleted after `LOOKUP_LOG_RETENTION_DAYS` (default 90).

## Secrets
- `.env` holds every secret. Keep it `chmod 600`, owned by root, and out of git; `.gitignore` already excludes it.
- Each container receives only the database password it needs: the web app never sees the owner or superuser passwords.
- Rotating `SECRET_KEY` logs out every admin and makes existing card QR codes invalid, so reissue cards afterwards.

## What has been tested
The image build and `docker compose up` could not be run in the environment where this was written, because Docker Hub's download limit was reached. Everything else was rehearsed there outside Docker, with the same configuration:
- the role script on a fresh PostgreSQL;
- migrations as the owner;
- gunicorn with this config, running as `verify_app`, behind Caddy with this Caddyfile;
- Redis rate limits, including made-up `X-Forwarded-For` headers;
- the scheduler and the anchor webhook;
- a backup, a change, a restore, and audit writes afterwards.

The CI workflow builds the image on every push. **Watch the first `docker compose up` on the server closely.**

# Deployment guide

One Linux server with Docker is enough to start. Suggested starting size: 2 processors, 4 GB memory,
40 GB disk. This is an estimate until `PERFORMANCE_REPORT.md` has results from the real server.

1. Point your domain name at the server, and open only ports 80, 443 and SSH in its firewall.
2. Copy the project there. Copy `.env.example` to `.env`, fill it in, and run `chmod 600 .env`.
3. Set the email settings, or invitations and password resets will not arrive.
4. Run `docker compose up --build -d`. Database changes are applied first; the API starts only if they succeed.
5. Open your address. Caddy obtains the HTTPS certificate by itself.
6. Set up backups before entering real data: `BACKUP_AND_RECOVERY.md`.

**Updating:** back up, get the new version, run `docker compose up --build -d`.

**Going back:** return to the previous version and start it again. If the update changed the
database, restore the backup taken before it. Never delete the database to fix a failed update.

**Watching it:** `docker compose ps` shows health and `docker compose logs api worker` shows problems.
Measurements are at `api:8000/metrics`, reachable only from inside the server.

## Not done yet
Deployment has been tested with containers on a development machine, not on a public server.

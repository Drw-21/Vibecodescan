# Deployment guide

One Linux server with Docker is enough. Judging from the [measurements](PERFORMANCE_REPORT.md) on 4
processors, 2 processors and 4 GB memory should be enough for about 100 people at once, and 4
processors and 8 GB for about 500. This is an estimate: measure again on the real server.

## First time
1. Point your domain name at the server. Open only ports 80, 443 and SSH in its firewall.
2. Copy the project there. Copy `.env.example` to `.env`, fill it in, and run `chmod 600 .env`.
3. Set the email settings, or invitations and password resets will not arrive.
4. Run `docker compose up --build -d --wait`. Database changes are applied first, and the API starts
   only if they succeed.
5. Open your address. Caddy obtains the HTTPS certificate by itself.
6. **Before entering real data**, set up backups and practise a restore:
   [BACKUP_AND_RECOVERY.md](BACKUP_AND_RECOVERY.md).

## Updating
1. `docker compose run --rm backup once`
2. Get the new version, then `docker compose up --build -d --wait`.

The API was unavailable for about 5 seconds in the drills. Tills keep selling offline meanwhile.

## Going back
Return to the previous version and run `docker compose up --build -d --wait`. If the update changed
the database, restore the backup from step 1. Never delete the database to fix a failed update.

## Watching it
| Look at | For |
|---|---|
| `docker compose ps` | Every part should be "healthy" or "up". `backup` turns unhealthy after 26 hours without a backup |
| `docker compose logs --since 1h api worker` | Problems. Each has a `request_id`, which the person also sees |
| `docker compose logs postgres` | Questions to the database that took over a second |
| `api:8000/metrics`, only from inside | Request times and errors, `businessos_turned_away_total` (too busy) and `businessos_rate_limiter_errors_total` (Redis is down) |

Use an outside uptime service on `https://YOUR-ADDRESS/api/v1/auth/me`. The answer **401** means that
the API and its database work. Nothing sends alerts by itself yet.

## What happens when a part fails
Measured with `load-tests/drills.py` while 8 tills were selling without a pause:

| Broken | Effect on selling |
|---|---|
| Redis, or the worker, for 8 s | None. Background work waited and was then done |
| Every free database connection taken | None |
| Database stopped for 8 s | Sales failed until about 1 second after it was back |
| Database or API killed | Sales failed for 1 and 5 seconds |

No answered sale was missing and none was made twice.

## Not done yet
This was tested with containers on a development machine, in production mode with HTTPS, but not on a
public server with a real domain name.

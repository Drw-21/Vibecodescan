# Backup and recovery

A backup is made every night at 03:30 Kampala time and encrypted on the server. The key that opens it
is **not** on the server, so a thief who gets in cannot read the backups. Backups of the last 14 days are
kept, and the first of each month for a year.

At worst, one day of work is lost if the server is destroyed. Sales still waiting on tills are not
affected.

## Set up, once
1. Make the key. The private key is saved in the file `private.asc`:
   ```sh
   mkdir -p backups
   docker compose run --rm -T backup make-key > private.asc
   ```
2. Move `private.asc` off the server to **two** safe places, such as a password manager and a USB stick
   in a safe. Then delete it from the server. **Without it, no backup can ever be opened.**
3. In `.env`, set `COMPOSE_PROFILES=backup`. Run `docker compose up -d`. The first backup is made at once.
4. Copy the `backups` folder to another place every day, for example from another computer with
   `sudo rsync -a server:/path/to/project/backups/ ./businessos-backups/`. A backup on the same server does
   not help if that server is lost.

## Make one now
`docker compose run --rm backup once`

## Restore
Restoring never overwrites the current data. It fills a new database first, and you decide after looking.

1. `docker compose run --rm -T backup restore FILE-NAME < private.asc`
2. Compare the numbers it prints with what you expect. `accounts_difference` must be 0.
3. Put it in use:
   ```sh
   docker compose stop api worker scheduler backup
   docker compose run --rm backup switch
   docker compose up -d --wait
   ```
4. Delete `private.asc` from the server again. The previous database is kept under the name
   `businessos_before_…`. Remove it only when you are sure.

**On a new server:** follow the deployment guide with the **same** `BUSINESSOS_SECRET_KEY` (keep a copy
of `.env` with the private key; two-step sign-in depends on it), copy the backup into `backups`, then restore.

## Restore drill, 27 December 2026
On test data with 50 businesses and 206,141 sales, a database of about 1 GB:

| Step | Result |
|---|---|
| Backup | 9 seconds, 89 MB. People could keep working |
| Backup without a key, restore with a wrong key, switching while in use | Refused, nothing changed |
| Restore into a new database | 22 seconds |
| After switching | Same number of sales; a mistake made after the backup was gone; the books of every business agreed; row security and protective triggers were all present; selling worked |

The first tries of this drill failed and showed two faults in the backup script, which are fixed. One
would have made most backups fail. Repeat the drill every three months, with your own backup.

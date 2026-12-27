#!/bin/bash
# Encrypted backups. Run through docker compose; docs/BACKUP_AND_RECOVERY.md explains each step.
#   make-key       print a new private key (keep it away from the server), save the public one
#   once           make one backup now
#   loop           make one every night, and remove old ones
#   healthy        succeed only if the newest backup is less than 26 hours old
#   restore FILE   read the private key from standard input, restore into a NEW database, check it
#   switch         put the restored database in use. The old one is renamed, never deleted
set -euo pipefail
umask 077
folder=/backups
public_key=$folder/public-key.asc
database=${PGDATABASE:?}
restored=${database}_restored
GNUPGHOME=$(mktemp -d)
export GNUPGHOME
part=
# Only this run's own files: Docker runs "healthy" while a backup is being written.
trap 'rm -rf "$GNUPGHOME" ${part:+"$part"}' EXIT
say() { echo "$(date -u +%FT%TZ) $*" >&2; }
encrypt_tool() { gpg --batch --quiet --trust-model always "$@"; }
is_restored() { psql -d postgres -Atc "SELECT 1 FROM pg_database WHERE datname = '$restored'"; }

once() {
  [ -s "$public_key" ] || { say "No $public_key. Run make-key first."; return 1; }
  local name pipe checking dumped=yes readable=yes
  name=$database-$(date -u +%Y%m%d-%H%M%S).dump.gpg
  part=$folder/.$name.part
  pipe=$GNUPGHOME/pipe
  rm -f "$pipe" && mkfifo "$pipe"
  # While it is being encrypted, the same data is read back in full, to know it can be restored.
  # "cat" takes the last bytes, which pg_restore leaves unread.
  { pg_restore --file=/dev/null && cat > /dev/null; } < "$pipe" &
  checking=$!
  pg_dump --format=custom --no-owner | tee "$pipe" |
    encrypt_tool --compress-algo none --recipient-file "$public_key" --encrypt > "$part" ||
    dumped=no
  wait "$checking" || readable=no
  if [ $dumped = no ] || [ $readable = no ] || [ ! -s "$part" ]; then
    rm -f "$part"
    say "BACKUP FAILED (written: $dumped, could be read back: $readable)"; return 1
  fi
  sync "$part"
  mv "$part" "$folder/$name"
  part=
  say "saved $name, $(stat -c %s "$folder/$name") bytes"
}

# Keeps every backup of the last weeks, and the first of each month for a year.
remove_old() {
  local file day
  # Left behind if the power failed during a backup.
  find "$folder" -maxdepth 1 -name '.*.part' -mmin +1440 -delete
  find "$folder" -maxdepth 1 -name '*.dump.gpg' -mtime "+${BACKUP_KEEP_DAYS:-14}" | while read -r file; do
    day=$(basename "$file" | sed -E 's/.*-([0-9]{8})-[0-9]{6}\.dump\.gpg/\1/')
    if [ "${day:6:2}" != 01 ] || [ -n "$(find "$file" -mtime +366)" ]; then
      rm -f "$file"; say "removed old $(basename "$file")"
    fi
  done
}

case ${1:-} in
make-key)
  [ ! -e "$public_key" ] || { say "A key exists already. Old backups need it, so it is not replaced."; exit 1; }
  gpg --batch --quiet --passphrase '' --quick-generate-key 'BusinessOS backup' default default never
  gpg --batch --armor --export-secret-keys
  gpg --batch --armor --export > "$public_key"
  say "Public key saved. Keep the private key printed above somewhere safe, NOT on this server."
  ;;
once) once ;;
loop)
  trap 'exit 0' TERM INT
  while true; do
    if [ -s "$public_key" ] && ! "$0" healthy 2>/dev/null; then once || true; fi
    remove_old
    # Until 00:30 UTC, which is 03:30 in Kampala.
    sleep $(($(date -u -d 'tomorrow 00:30' +%s) - $(date +%s))) & wait $!
    once || { sleep 600 & wait $!; once || true; }
  done
  ;;
healthy)
  [ -n "$(find "$folder" -maxdepth 1 -name '*.dump.gpg' -mmin -1560)" ] || { say "No backup in 26 hours"; exit 1; }
  ;;
restore)
  file=$folder/$(basename "${2:?Name the backup file}")
  [ -f "$file" ] || { say "There is no $file"; exit 1; }
  encrypt_tool --import
  if [ -n "$(is_restored)" ]; then
    say "$restored exists already. Rename or remove it yourself first."; exit 1
  fi
  psql -qd postgres -c "CREATE DATABASE $restored"
  encrypt_tool --decrypt "$file" |
    pg_restore --exit-on-error --no-owner --single-transaction --dbname "$restored"
  psql -qd "$restored" -c "GRANT USAGE ON SCHEMA public TO businessos_app" -c "ANALYZE"
  say "restored into $restored. Compare these with what you expect:"
  psql -d "$restored" <<'SQL'
SELECT (SELECT count(*) FROM organizations) AS businesses, (SELECT count(*) FROM users) AS people,
       (SELECT count(*) FROM sales) AS sales, (SELECT max(created_at) FROM sales) AS newest_sale,
       (SELECT coalesce(sum(debit) - sum(credit), 0) FROM journal_lines) AS accounts_difference,
       (SELECT version_num FROM alembic_version) AS version;
SQL
  ;;
switch)
  old=${database}_before_$(date -u +%Y%m%d_%H%M%S)
  [ -n "$(is_restored)" ] || { say "Restore a backup first."; exit 1; }
  if [ "$(psql -d postgres -Atc "SELECT count(*) FROM pg_stat_activity WHERE datname = '$database'")" != 0 ]; then
    say "Something still uses the database. Stop api, worker, scheduler and backup first."; exit 1
  fi
  psql -v ON_ERROR_STOP=1 -qd postgres --single-transaction \
    -c "ALTER DATABASE $database RENAME TO $old" -c "ALTER DATABASE $restored RENAME TO $database"
  say "The restored database is in use. The previous one is kept as $old."
  ;;
*) sed -n '2,9p' "$0"; exit 2 ;;
esac

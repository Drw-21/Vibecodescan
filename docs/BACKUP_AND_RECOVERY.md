# Backup and recovery

**Planned for Phase 10:** encrypted automatic backups with a tested restore script. Until then, make
a backup by hand and keep a copy away from the server:

```sh
docker compose exec -T postgres pg_dump -U businessos_owner -Fc businessos > businessos-$(date +%F).dump
```

This command is standard PostgreSQL, but the full restore drill has not been done yet.

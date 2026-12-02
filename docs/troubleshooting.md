# Troubleshooting

## The initial administrator does not exist

Inspect the one-off service log:

```bash
docker compose logs bootstrap-admin
```

If no administrator was created, run:

```bash
docker compose run --rm bootstrap-admin
```

The job is idempotent. It does not reset the password of an existing username. To recover a lost password, use an authenticated application flow or a deliberate database administrator operation.

## Startup stops at migration

Inspect `migrate`:

```bash
docker compose logs migrate
```

The runner records migration checksums in `_schema_migrations`. A checksum mismatch means an already-applied file changed. Restore the original file and add a new migration for the new change.

For a database created by a pre-ledger version of this project, `MIGRATION_STRATEGY=auto` adopts the complete existing schema when the `sys_user.must_change_password` marker is present. Use `MIGRATION_STRATEGY=strict` when you want startup to require an explicit migration ledger.

## Port already allocated

Set unused host ports in `.env`:

```dotenv
MYSQL_BIND_PORT=23306
API_BIND_PORT=28000
WEB_BIND_PORT=23000
WEB_ORIGIN=http://localhost:23000
```

Then rerun:

```bash
docker compose up -d --build --wait
```

## The seed command refuses to run

This is the default safety behavior when business users or records already exist. Use a new database/volume for an additional dataset, or intentionally replace local data:

```bash
docker compose --profile tools run --rm seed --reset --yes
```

Administrators, roles, profile rules and migration history are preserved.

## AI entry is missing

This is expected when Dify is not configured. Check that all four browser variables are set:

```dotenv
VITE_DIFY_BASE=
VITE_DIFY_APP_SITE=
VITE_DIFY_APP_STUDENT=
VITE_DIFY_APP_EMPLOYEE=
```

`VITE_*` values are compiled into the static frontend. Rebuild the Web service after changing them. Also verify the public share code belongs to a published Dify app.

## Reset a disposable local environment

The following deletes the Compose database volume and should only be used when all local data may be discarded:

```bash
docker compose down -v
docker compose up -d --build --wait
```

For a machine-readable migration state, inspect:

```sql
SELECT filename, status, applied_at, duration_ms, error_message
FROM _schema_migrations
ORDER BY filename;
```

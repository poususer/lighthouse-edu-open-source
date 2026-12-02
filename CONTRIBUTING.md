# Contributing

## Development flow

1. Create a focused branch from `main`.
2. Keep database changes in a new numbered file under `migrations/`.
3. Do not edit a migration after it has been applied to a shared environment.
4. Do not commit `.env`, API keys, database dumps, uploads or generated build output.
5. Run backend tests and the web production build before submitting changes.

```bash
docker compose run --rm --build --no-deps api python -m pytest -q
cd web
npm ci
npm run build
```

Windows also supports:

```powershell
.\scripts\verify.ps1 -Smoke
```

## Database changes

New columns and tables require a new SQL file whose filename sorts after the current migrations. The runner records the file checksum. If an applied migration changes, startup fails by design; add a new migration instead.

Fresh business data belongs in `backend/app/seeding/`, not in an ordinary schema migration. Schema migrations may insert system configuration required for the application, but must not add customer, student, course, lead or activity records.

## Pull requests

Describe the behavior changed, the verification performed and any migration or configuration impact. Avoid mixing unrelated formatting, refactoring and feature work in one change.

Use Conventional Commit messages, for example:

```text
feat: add student material review
fix: retry expired chat token
docs: clarify Dify startup
```

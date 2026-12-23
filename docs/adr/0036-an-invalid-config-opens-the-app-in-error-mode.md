# An invalid config or a failed database update opens the app in error mode

Amends the backend convention that an invalid config file stops the app. Decided with the user on 23/12/2026 (#259).

The app ran in Docker with a restart policy, so a config error at startup made the backend restart in a loop and the page show only a proxy error: the file and field were in `docker compose logs`, which the user had to know to open. Now an invalid or half-written config, or a database update that fails, **starts a minimal app instead**: `/api/health` answers `status: "error"` with each problem's file, field and message, every other `/api` route answers 503 `error.startupFailed`, and nothing else starts (no database, scheduler, Telegram or jobs). The page shows "Lodestar non è partito" with the problems in place of the six pages. Fixing the file and restarting brings the app back. The app is still never half-configured: error mode runs no feature at all.

Before a schema update the database is copied to the backups folder (`lodestar-pre-migration-<rev>-<time>.db`, never pruned), and migrations run with foreign keys off, then `PRAGMA foreign_key_check`, so a table rebuild can't delete or orphan rows. A failed update names that copy.

## Considered Options

- **Keep stopping the app** with the message in the log: simple, but a restart loop the user only understands from the logs.
- **Start with the last valid config:** the app would run on files the user has changed and doesn't see, against "the YAML is the source of truth".

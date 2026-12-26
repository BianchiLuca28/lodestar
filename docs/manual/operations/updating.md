# Updating Lodestar

## Steps

1. **Back up:** `make backup`.
2. **Get the new version:** `git pull` in the project folder.
3. **Read what changed:** the merged pull requests on GitHub, and `config.example/` for new settings (`git diff HEAD@{1} -- config.example`).
4. **Rebuild and start:** `make start`. It rebuilds and replaces the running containers; your data stays.

At startup the backend applies database migrations on its own: the schema is brought up to date and your data is kept. Migrations only move forward. Before an update changes the schema, the database is copied to the backups folder as `lodestar-pre-migration-<revision>-<time>.db` (or `data/backups/` when backups are off); these copies are never removed automatically. If the update fails, the app opens with the error and the copy's name.

## If a new setting is required

New settings usually have defaults, so your `config/` keeps working. When one is required, the app opens its error page ("Lodestar non è partito"), naming it:

```
settings.yaml → portfolio.trade_fees: Field required
```

Add it from `config.example/` and its page in this manual, then start again.

## Going back

1. `git checkout <the previous version>`.
2. Restore the backup from step 1 (`make restore FILE=…`): a newer database may not work with older code.
3. `make start`.

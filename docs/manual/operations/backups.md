# Backups and restore

Everything you've entered lives in one file, `data/lodestar.db`. Lodestar copies it on its own; you only need to act to restore.

## What happens automatically

With a `folder` target enabled in `settings.yaml → backup` (the example has `backups`, meaning `data/backups/`):

- At startup and then every hour, Lodestar checks the newest backup. If it's over a day old, it makes a new one. A PC that's off for a week gets a backup as soon as it starts.
- A backup is a complete copy of the database, taken safely while the app runs: `lodestar-YYYYMMDD-HHMMSS.db` (the time is UTC).
- Receipt photos (`data/receipts/`) are copied into the backup folder's `receipts/` as they arrive. Each copy is written under a temporary `.partial` name and renamed when complete, so a copy cut short never looks like a photo or a backup; leftover `.partial` files are removed at the next run.
- **An unplugged drive:** if the backup folder doesn't exist and neither does the folder that contains it (`E:/Lodestar/backups` with no `E:` drive), Lodestar doesn't create it, so backups never land on the PC's own disk by mistake. Backups pause, the log says why, and `/api/health` shows it under `backup.error`. They resume on their own once the drive is back. A new folder inside a folder that exists is created as usual.
- **Kept:** the newest backup of each of the last 30 days that have one, and of each of the last 12 months. Older ones are deleted.

Without an enabled `folder` target, no backups are made. `s3` targets are reserved for a later phase.

## What a backup contains

| Included | Not included |
| --- | --- |
| The ledger, drafts, balance checks, trades, instruments, prices, planned expenses, digests, sent alerts, chat conversations, the course index, bank formats | `config/` (your YAML and plan: keep your own copy, or put the folder in a synced drive) |
| Receipt photos (copied separately) | `knowledge/` (your course files: you already have them) |
| | `data/logs/` (the agents' step logs) |
| | `.env` (your Telegram token) |

For a copy outside your PC, point `path` at an absolute folder that a cloud drive syncs, such as `C:/Users/you/OneDrive/lodestar-backups`.

## Make a backup now

```
make backup
```

Do it before an update or before a big change such as an import.

## Restore a backup

1. Stop Lodestar: `docker compose stop backend` (or Ctrl+C on `make dev`).
2. Pick a backup in `data/backups/`.
3. Run:

   ```
   make restore FILE=data/backups/lodestar-20261201-080000.db
   ```

   Type `si` to confirm. The backup is checked before anything changes; the current database is kept next to it as `lodestar.db.before-restore-YYYYMMDD-HHMMSS`, so a restore can be undone. Receipt photos missing from `data/receipts/` are copied back from the backup folder.
4. Start Lodestar again (`make dev`). Migrations bring an older backup up to date.

Anything entered after the backup was taken is not in it: re-enter it, or keep the replaced database.

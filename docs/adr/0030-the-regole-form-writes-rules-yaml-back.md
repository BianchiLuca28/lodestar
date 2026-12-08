# The Regole form writes rules.yaml back in place

The plan's thresholds are edited from Piano's Regole form (#169), so the app now writes one config file: `rules.yaml`. The new rules are checked with the same models and cross-checks as at startup, then written with `ruamel.yaml` in round-trip mode, changing only the values in place so the user's comments, key order and inline style survive. The previous file is kept as `rules.yaml.bak`, and the new one replaces it atomically (a temporary file in the same folder, then `os.replace`). The running app switches to the new rules without a restart. Because an atomic replace needs the folder writable, Docker mounts `config/` read-write. The app code writes only `rules.yaml`, its `.bak` and the temporary file; every other config file stays hand-edited. Kinds, their order and `plan_section` can't change from the form.

## Considered Options

- Keep `config/` read-only and store the form's values in the database, overriding the YAML: two sources of truth for the same threshold, and the file would no longer say what the app uses.
- Mount only `rules.yaml` read-write: a bind-mounted single file can't be replaced atomically, and there'd be nowhere to keep the backup.
- Re-dump the whole file with PyYAML: the user's comments and layout would be lost on the first save.

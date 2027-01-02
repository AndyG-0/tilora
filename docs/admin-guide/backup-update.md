# Updates, Backups & Maintenance

This guide explains how to perform software updates, backup and restore your configuration and database, and manage Tilora services.

---

## Release Channels

Tilora ships on two channels:

- **stable** (default) — tagged `vX.Y.Z` releases.
- **edge** — every change on `main` that passes CI. Newest features first; expect the occasional bug.

**Docker / Podman:** set `TILORA_VERSION` for `docker-compose.prod.yml` — `latest`/`stable` (default), a pinned `vX.Y.Z`, or `edge`:

```bash
TILORA_VERSION=edge podman compose -f docker-compose.prod.yml pull
TILORA_VERSION=edge podman compose -f docker-compose.prod.yml up -d
```

**Native installs:** the channel is saved as `TILORA_CHANNEL` in `backend/.env`. Switch with `tilora update --channel edge` (or `--channel stable`). Moving from edge back to stable keeps your current version until the next stable release catches up, instead of rolling back past database changes.

**Settings → Software update** shows `(edge build <commit>)` next to the version when running edge.

---

## In-App One-Click Update

Native systemd installations support one-click updates directly from the dashboard:

1. Navigate to **Settings → Software update**.
2. Tap **Check for updates** to compare your current version against GitHub releases.
3. If an update is available, tap **Update now**.
4. The backend moves to the newest code on your release channel, rebuilds the frontend, restarts both services, and the dashboard automatically reconnects when ready.

---

## Standalone CLI Update

You can also run updates from an SSH shell:

```bash
tilora update                    # stays on your saved channel
tilora update --channel edge     # switch channels (saved for next time)
bash ~/tilora/deploy/update.sh   # same, without the CLI
```

---

## Backup & Restore

### What to Back Up
Tilora stores all persistent state in two directories:
- **`backend/data/storage.db`** (or `backend/storage.db`): SQLite database containing users, sessions, personal widget settings, and cached indexes.
- **`backend/config/dashboard.yaml`**: Your custom widget definitions.
- **`backend/.env`**: Secret keys and environment configuration.

### Creating a Snapshot
```bash
# Create a timestamped backup archive
tar -czvf ~/tilora-backup-$(date +%Y%m%d).tar.gz \
  -C ~/tilora backend/config/dashboard.yaml backend/.env backend/data/storage.db
```

### Restoring a Snapshot
```bash
sudo systemctl stop tilora-backend tilora-frontend
tar -xzvf tilora-backup-YYYYMMDD.tar.gz -C ~/tilora/
sudo systemctl start tilora-backend tilora-frontend
```

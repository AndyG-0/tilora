# Architecture

Tilora is a household dashboard: a FastAPI backend that owns every widget's
data and settings, a SvelteKit frontend that renders the tiles, and a small
CLI for native installs. This file describes how those pieces talk to each
other and which boundaries the code keeps. How to add a plugin, the four
settings tiers and the test conventions are in
[CONTRIBUTING.md](CONTRIBUTING.md); user and admin docs are in `docs/`.

## Components

```
browser ──HTTP (cookies)──> frontend (SvelteKit, adapter-node, :3000/:5173)
   │                              serves the UI only
   └──────HTTP (REST, JSON)───> backend (FastAPI, :8000)
                                  ├─ app/api/*        routers, one per area
                                  ├─ app/plugins/*    one Plugin subclass per widget type
                                  ├─ app/integrations/* clients for outside services
                                  ├─ app/ai/*         assistant, tools, MCP client (litellm)
                                  ├─ app/storage/     SQLite (db/) + in-memory TTL cache
                                  └─ APScheduler      plugin jobs, cache sweep, update check
cli/ (tilora) ──git, systemctl, uv, npm──> a native install on the same host
```

- **Frontend** (`frontend/`): SvelteKit with `adapter-node`. The browser
  calls the backend **directly** at `PUBLIC_API_BASE_URL`, read at run time
  through `$env/dynamic/public`. The Node server doesn't proxy the API.
  Every backend call goes through `frontend/src/lib/api.ts`. Shared client
  state lives in Svelte stores in `frontend/src/lib/stores/`. Each widget
  type has a `<Name>Tile.svelte` and a `<Name>Detail.svelte` under
  `frontend/src/lib/components/`, registered in the component maps of
  `routes/+page.svelte` and `routes/widget/[id]/+page.svelte`.
- **Backend** (`backend/app/`): `main.py` builds the app. At startup
  (`lifespan`) it runs the SQLite migrations, loads `dashboard.yaml`
  (`DASHBOARD_CONFIG_PATH`) and the UI-added widgets, instantiates one
  plugin per enabled widget into `plugins.base.registry`, registers the
  plugins' scheduled jobs, and starts APScheduler. Routers live in
  `app/api/`. `/api/health` does a real database round trip.
- **Plugins** (`app/plugins/<type>/plugin.py`): a `Plugin` subclass
  (`plugins/base.py`) per widget type, mapped from the `type` string in
  `plugins/registry_types.py`. A plugin provides `get_summary()` (the tile),
  `get_detail()` (drill-down), optional `get_ai_tools()`, and optional
  lifecycle hooks (`jobs()`, `needs_reschedule()`, `run_now()`) that
  `app/scheduler.py` and `app/api/widgets.py` call generically.
- **Integrations** (`app/integrations/*_client.py`): thin async `httpx`
  (or protocol) clients for Jellyfin, Synology, Pi-hole, CalDAV, iCloud and
  the rest. Plugins and routers call these; integrations don't import
  plugins or routers. (`nasa_open_api_client.py` imports `plugins.health`
  for a status helper; it's the one exception.)
- **AI layer** (`app/ai/`): `provider.py` wraps `litellm`, so the model is a
  setting. The assistant gathers tools from the plugins (`get_ai_tools`),
  from web tools, and from configured MCP servers (`mcp_client.py`).
- **CLI** (`cli/`, the `tilora` command): manages a native systemd install:
  status, update, logs, config, doctor, kiosk. It doesn't import backend
  code. It shells out to `git`, `systemctl`, `uv` and `npm`, using the same
  paths and env file as `deploy/install.sh`.
- **Deploy** (`deploy/`): `install.sh`, `update.sh` and systemd units for
  native installs. `docker-compose.yml` builds from source.
  `docker-compose.prod.yml` pulls the GHCR images. `.preview/` holds the
  throwaway review copy started for each PR (demo data, no secrets).

## State and data

- **SQLite** (`DB_PATH`, WAL mode): users, devices, sessions, widget settings
  overrides, UI-added widgets, layouts, app settings, per-plugin tables.
  Schema in `app/storage/db/schema.py`, ordered migrations in
  `app/storage/db/migrations.py`. All access goes through functions in
  `app.storage.db`. Connections are plain and unpooled (`_connect`).
- **Secrets at rest** (API keys, integration passwords) are encrypted with
  the key at `SECRET_KEY_PATH` (`app/crypto.py`). The settings API never
  returns them, only a `has_<key>` flag.
- **`dashboard.yaml`**: the admin's curated widgets, read at startup.
  Runtime edits go to the database and are layered on top. The file
  isn't rewritten.
- **In-memory cache** (`app/storage/cache.py`): per-process TTL cache for
  summary/detail responses. Keys end in `:{locale}`, and personal widgets
  also key on the user. It's lost on restart, so it's a cache, not storage.
- **Files**: iCloud session, HDHomeRun media cache and NASA images go
  under the directories set in `config.py` (all under `/app/data` in Docker).
- **Auth**: a device cookie plus a session cookie (`app/auth.py`), PIN
  hashes with PBKDF2, admin and member roles. Cookie names carry
  `COOKIE_NAME_PREFIX` so previews sharing a host don't collide.

## Boundaries

- The browser gets its data from the backend's REST API, through
  `frontend/src/lib/api.ts` plus a few media/caption URLs built from
  `PUBLIC_API_BASE_URL` (HDHomeRun player). The one direct outside call is
  public weather radar (RainViewer, `WeatherMap.svelte`). The frontend
  never holds or forwards a service credential.
- SQL lives in `app/storage/db`. Routers and plugins call its functions and
  never open their own connection. Schema changes are new migrations
  appended to `_MIGRATIONS`, never edits to old ones.
- Widget-specific behavior belongs in the plugin. Generic code
  (`scheduler.py`, `api/widgets.py`) calls the `Plugin` hooks (`jobs()`,
  `needs_reschedule()`, `run_now()`) instead of branching on a widget type.
  `scheduler.schedule_immediate_user_photo_index` is a Photos-specific
  helper that predates the hooks.
- Per-user data is read through `scoped_plugin()`/`with_settings()`, which
  give each request a fresh instance. The shared registry singleton is
  never mutated per request.
- Writes to `"network"`-scope widget settings and to the admin tier are
  checked on the backend (`require_write_access`, `get_current_admin`). A
  hidden button in the frontend is a convenience, never the check.
- A fetch of a URL someone else chose (bookmark favicons, RSS feeds, pages
  the AI assistant reads through SearXNG) goes through
  `app/integrations/safe_http.py`'s guarded transport. Reuse it rather than
  adding another guard.
- The CLI and the deploy scripts share no code with the backend. The rules
  that must agree are duplicated on purpose and marked "keep them in step":
  the release-tag selection in `update_check.py`, `install.sh`, `update.sh`
  and `cli/src/tilora_cli/releases.py`.

## Releases and versions

- Every push to `main` runs the unit tests in `.github/workflows/edge.yml`,
  builds both images once (`linux/amd64`), pushes `:edge` and
  `:sha-<12 hex>`, and moves the git tag `edge`.
- `.github/workflows/promote.yml` runs `scripts/release.sh stable`. It
  retags the edge images (no rebuild), creates the `vX.Y.Z` GitHub release
  and moves the `stable` tag. The bump comes from PR labels.
- The version is only the git tag. There is no `VERSION` file. The images
  carry only their commit (`TILORA_COMMIT`), because a promoted image is
  byte-for-byte the edge build, and `TILORA_CHANNEL` comes from the
  environment at run time. `app/update_check.py` asks GitHub's compare API
  how the running commit relates to the latest release: behind or diverged
  means an update is available. Native installs show `git describe`;
  Docker shows the release when the commit is the release commit, or
  `X.Y.Z-N-g<sha>` past it.

## Non-obvious choices

- **No proxy in front of the API.** The frontend and backend can run on
  different hosts without a rebuild, at the cost of CORS (`CORS_ORIGIN`) and
  the backend's port being directly reachable on the LAN. There's no auth
  in front of the bind address. The published port is the perimeter (see
  the README's network notes).
- **SQLite, unpooled.** One household and a few screens. Writes are rare.
- **Responsive layouts, not per-device layouts.** Layout is keyed by
  (user, breakpoint). Per-device layout was removed in migration 021 (see
  CONTRIBUTING's settings tiers).
- **Plugins in-tree.** There is no third-party plugin loading yet (see
  `docs/marketplace-design.md`).

## Known issues

The larger debt is tracked in `TODO.md` ("Architecture & Security"): the
session-authenticated clients duplicate their login/retry logic, the
systemd unit's `ReadWritePaths` covers the whole backend tree, and the
Artificial Analysis refetch has no lock. Also:

- `cli/pyproject.toml`, `backend/pyproject.toml` and `frontend/package.json`
  still carry a `version` from before releases became tags. It is package
  metadata only. Nothing reads it for the app's version.
- The backend image copies `uv` from `ghcr.io/astral-sh/uv:latest`, which
  is not pinned.

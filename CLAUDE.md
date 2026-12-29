# CLAUDE.md

How to work in this repo. The design and its boundaries are in
[ARCHITECTURE.md](ARCHITECTURE.md). Step-by-step patterns (adding a plugin,
settings tiers, i18n, theming, previews, releasing) are in
[CONTRIBUTING.md](CONTRIBUTING.md). Don't repeat them here.

## Install, run, test

Python 3.14 with `uv`, Node 24 with `npm`.

```bash
./dev.sh                     # backend :8000 + frontend :5173 together (copies the .env examples on first run)

cd backend && uv sync
uv run ruff check . && uv run ruff format --check . && uv run pytest

cd cli && uv sync
uv run ruff check . && uv run ruff format --check . && uv run pytest

cd frontend && npm ci
npm run lint && npm run format:check && npm run check && npm run test
npm run test:e2e             # Playwright; boots its own backend + vite (`npx playwright install chromium webkit` once)

bash deploy/test-install.sh  # installer tests (mocked git/systemctl)
shellcheck deploy/*.sh dev.sh docs.sh scripts/*.sh backend/docker-entrypoint.sh
```

These are the CI jobs in `.github/workflows/ci.yml`. `./scripts/ci-check.sh`
runs the backend and frontend ones locally. `.preview/e2e` is the preview
smoke suite (Playwright 1.63.0), run against a deployed preview.

## Layout

- `backend/app/`: `main.py` (app + startup), `api/` (routers), `plugins/<type>/`
  (one widget type each, mapped in `plugins/registry_types.py`),
  `integrations/` (outside-service clients), `ai/`, `storage/db/`
  (SQLite schema, migrations, queries), `storage/cache.py`, `config.py`
  (settings, env vars), `update_check.py` (version and in-app update),
  `preview/` (demo seed + dashboard for `.preview/`).
- `backend/tests/`: pytest, one file per module or plugin.
  `backend/config/dashboard.example.yaml` is the sample widget config.
- `frontend/src/`: `routes/` (dashboard, `widget/[id]`, settings, setup,
  login, reports), `lib/api.ts` (the only API client), `lib/stores/`,
  `lib/components/{tiles,details,settings,...}`, `lib/i18n/locales/*.json`,
  `lib/themes/*.css`. `frontend/e2e/` is the Playwright suite.
- `cli/src/tilora_cli/`: the `tilora` command for native installs.
- `deploy/`: installer, updater, systemd units. `docs/` is the mkdocs site.
  `.preview/` holds the PR preview contract. `scripts/release.sh` promotes
  edge to stable.

## Conventions

- Python: ruff (line length 120, `target-version = "py314"`). Every module
  gets `logger = logging.getLogger(__name__)`. Log caught exceptions, never
  `except: pass`. Errors to the client are `HTTPException`s, not logged twice.
- New widget type: follow CONTRIBUTING's "Adding a plugin". Background work
  goes in the `Plugin` hooks, not in `scheduler.py`. SQL goes in
  `app/storage/db`. A schema change is a new migration at the end of
  `_MIGRATIONS`.
- Frontend: Svelte 5 + TypeScript, ESLint + Prettier, `logger.ts` instead of
  `console.*`, every user-facing string through svelte-i18n in all four
  locales (`en`, `es`, `fr`, `de`). The backend's `app/locales/*.json` need
  the same keys.
- Tests: new behavior gets a test, and a bug fix gets a test that fails
  without it. Backend tests use the `tmp_db` fixture and mock HTTP with
  `respx`. Frontend component tests sit next to the component and mock
  `$lib/api` with `vi.mock`.
- PRs: label them (`feature`, `bug`, `breaking`, `dependencies`, ...). The
  labels pick the next version and sort the release notes
  (`.github/release.yml`).

## Gotchas

- Starting the backend outside tests needs a dashboard config:
  `DASHBOARD_CONFIG_PATH=config/dashboard.example.yaml` or a copied
  `config/dashboard.yaml` (gitignored). Otherwise startup raises
  `FileNotFoundError`.
- There's no `VERSION` file. Versions are git tags made by the Promote
  workflow. The `version` fields in `pyproject.toml`/`package.json` are not
  the release version and are not bumped.
- Images are built once, on edge, and promoted by retagging. Never add a
  build arg that differs by channel or version. Runtime settings come from
  the environment.
- Tests monkeypatch `app.storage.db.DB_PATH` and `_MIGRATIONS`, so
  `_connect`/`init_db` must stay in `app/storage/db/__init__.py`.
- Tests never start APScheduler. Before `start()`, `add_job(...,
  replace_existing=True)` only queues the job, so assert on the `add_job`
  calls.
- `uv run --with pytest-cov pytest --cov` leaves `.coverage`/`coverage.xml`
  untracked in `backend/` (not gitignored). Stage files by path and don't
  commit them.
- The release-tag rules (plain `vX.Y.Z` only, never `-rc`) are duplicated in
  `backend/app/update_check.py`, `deploy/install.sh`, `deploy/update.sh` and
  `cli/src/tilora_cli/releases.py`. Change them together.
- jsdom rounds CSS numbers to 6 significant digits. Compare inline-style
  numbers with `toBeCloseTo`.

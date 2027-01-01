# Contributing

## Dev setup

```bash
./dev.sh
```

This copies `backend/.env.example` → `backend/.env` and
`frontend/.env.example` → `frontend/.env` on first run (fill in an AI
provider key in `backend/.env` afterwards), then runs `uv sync` +
`uvicorn --reload` for the backend and `npm install` + `vite dev` for the
frontend together. Backend: http://localhost:8000. Frontend:
http://localhost:5173.

To run either side alone:

```bash
cd backend && uv sync && uv run uvicorn app.main:app --reload --port 8000
cd frontend && npm install && npm run dev
```

To run the documentation site locally with live reload:

```bash
./docs.sh   # Serves documentation at http://localhost:8080
```


## Adding a plugin

Every widget is a `Plugin` subclass (`backend/app/plugins/base.py`):
`get_summary()` for the dashboard tile, `get_detail()` for the tap-to-drill-down
view, and an optional `get_ai_tools()` if the AI layer should be able to call
into it. `backend/app/plugins/weather/plugin.py` is the canonical example —
copy its shape for a new plugin.

To wire a new plugin in:

1. `backend/app/plugins/<name>/plugin.py` — the `Plugin` subclass. `id` must
   be unique and stable; it's used in URLs and config.
2. `backend/app/plugins/registry_types.py` — add `"<name>": YourPlugin` to
   `PLUGIN_CLASSES_BY_TYPE`.
3. `backend/config/dashboard.yaml` — add a widget entry (`id`, `type`,
   `layout`, `settings`). New widgets should ship `enabled: false` so they
   don't disturb an existing user's grid layout until they opt in and
   position them.
4. `frontend/src/lib/components/tiles/<Name>Tile.svelte` and
   `frontend/src/lib/components/details/<Name>Detail.svelte` — registered in
   the `tileComponents`/`detailComponents` maps in both
   `frontend/src/routes/+page.svelte` and
   `frontend/src/routes/widget/[id]/+page.svelte`.

If the plugin needs a user-supplied API key or OAuth client (like
`tmdb_api_key`, `discord_bot_token`, or the Google Calendar client
id/secret), follow the BYO-credentials pattern: add the field to `Settings`
and `APP_SETTINGS_KEYS` in `backend/app/config.py`, add it to `_SECRET_KEYS`
in `backend/app/api/settings.py` if it's a secret (never returned in plain
text over the API — only a `has_<key>` boolean), and add an input for it in
`frontend/src/routes/settings/+page.svelte`.

If the plugin does background work (polling, indexing, a scheduled prompt),
override the optional lifecycle hooks on `Plugin` instead of touching
`app/scheduler.py` or `app/api/widgets.py`. AI Insights, Photos, Speedtest
and Weather are the examples:

- `jobs()` returns `JobSpec`s (stable `id`, async `func`, APScheduler
  `trigger`, extra `add_job` `options`). They're registered at startup and
  when the widget is added from the UI, and removed when it's deleted. Keep
  the `id` unchanged across releases (e.g. `speedtest:{widget_id}`); it's how
  a job is replaced and removed.
- `needs_reschedule(changed_keys)` returns True when a settings PATCH
  touching those keys should re-register the jobs (e.g. a new interval).
- `run_now()` plus `supports_run_now = True` lets `POST
  /api/widgets/{id}/run` trigger the work on demand. Like a job body, it
  must catch and log its own errors.

A widget's stored rows are deleted on removal by `db._WIDGET_SCOPED_TABLES`,
so a new widget-scoped table belongs in that list.

After any mutation that changes a widget's cached data, invalidate its cache
entries: `cache.delete(f"summary:{widget_id}")` /
`cache.delete(f"detail:{widget_id}")` (or `_cache_key(...)` for a
`"personal"`-scope widget — see below).

### Settings tiers

Tilora is a shared household dashboard with multiple physical screens
("devices") and multiple household members ("users"), so "a setting" isn't
one thing — it lands in one of four tiers depending on *who* it belongs to
and *where* it should follow them. Getting the tier wrong is what causes bugs
like a tile one person added showing up (or being uneditable) for someone
else.

1. **Admin** — one value for the whole household, controlled only by an
   admin. Examples: user management (`backend/app/api/admin.py`), app-wide
   config in `Settings`/`app_settings` (`PATCH /api/settings`, gated
   household-wide by `Depends(get_current_admin)` on the whole router —
   *nobody* non-admin can even read it), and shared service credentials in
   the `network_integrations` table (NAS/router/media-server host+creds,
   Docker/Podman socket, HDHomeRun tuner address — see
   `app.plugins.network_settings`). This tier is unrelated to
   `Plugin.settings_scope` below; it's admin-only end to end, with no
   per-user or per-device read path at all.
2. **User-level** — belongs to one household member and follows them to
   *any* device they log into. This is `Plugin.settings_scope = "personal"`
   (`backend/app/plugins/base.py`), stored per-user in
   `widget_user_settings` (or a dedicated table for data that isn't simple
   key/value settings, e.g. `user_credentials` for iCloud Apple ID/password,
   `packages.user_id` for tracked deliveries). Examples: which RSS feeds to
   follow, Steam/Goodreads account linkage, iCloud Photos login, package
   tracking numbers, 2048/Wordle high scores, AI voice selection. The
   dashboard itself lives here too: `widget_layout` (position/size, keyed
   `(user_id, breakpoint)` — `wide`/`narrow`, so a phone still gets its own
   arrangement), `hidden_widget_ids` (a shared tile this user opted out of)
   and `custom_widgets.owner_user_id` (who a UI-added tile belongs to — see
   "Tile visibility" below). Any
   logged-in user can read and write their own settings; there's nothing to
   gate in the UI, since `GET .../summary|detail` already returns the
   requesting user's own data via the session cookie.
3. **Widget settings** — belongs to one widget *instance*, sourced from its
   `dashboard.yaml` entry or `custom_widgets.settings` row and keyed by
   widget id: it's the base layer every widget reads from, e.g. *which*
   subset of your user-level RSS feed catalog this particular tile displays
   is an ordinary settings key on that widget instance, not a new mechanism.
   Whether household members share this widget's value or each get their
   own is `Plugin.settings_scope: ClassVar[Literal["network", "personal"]]`
   (`backend/app/plugins/base.py`), which defaults to `"network"` (one
   shared value, e.g. a NAS/router/media-server host+credentials, stored in
   `widget_settings` or a `network_integrations` row) — this is tier 1's
   admin-only-write rule, but enforced per widget: any logged-in user can
   `GET .../summary|detail`, only an admin can `PATCH .../settings`
   (`backend/app/auth.py`'s `require_write_access` 403s a non-admin). On the
   frontend, gate the corresponding `<Name>Detail.svelte`'s edit controls
   behind `$user?.role === 'admin'` (see `SynologyDetail.svelte`) — a UX
   nicety only, since the backend enforces the real check. Setting
   `settings_scope = "personal"` instead makes this tier 2 (see above) —
   just that one class attribute; no other code changes are needed as long
   as `__init__` stays cheap and side-effect-free (true for every plugin
   today), since personalization works by constructing a fresh instance per
   request via `Plugin.with_settings()`/`scoped_plugin()` rather than
   mutating the shared registry singleton.
4. **Device** — belongs to one (user, device) *pair*: today that's only
   `screensaver_settings` ("Enable on this device"), since whether a screen
   should idle into a screensaver depends on which physical screen it is.
   Layout used to live here too, but per-device layouts were dropped
   (migration 021) as too costly to maintain: responsive breakpoints cover
   different screen sizes, and someone who wants a different arrangement on
   one particular screen signs that screen into a separate profile. Don't
   reintroduce per-device layout or per-device widget settings without
   revisiting that decision.

**Tile visibility** (which of the above governs whether a tile even
*appears*): `dashboard.yaml` widgets are visible to everyone by default —
opt-out, per user, via `hidden_widget_ids` — so a brand-new user starts
from the admin's curated dashboard rather than blank. Widgets added through
the UI are private — opt-in — to the user who created them (or the user an
admin assigned them to), via `custom_widgets.owner_user_id`, and appear on
every device that user signs into. Legacy
custom widgets predating this scheme have `NULL` owner columns and stay
visible to everyone, since there's no historical owner to attribute them to.
Deleting a widget you own fully removes it (registry, layout, settings,
photo index); deleting one you don't own just hides it for you — see
`remove_widget` in `backend/app/api/widgets.py`. Deleting a user fully
removes the private widgets they owned (`purge_user_custom_widgets`).

`settings_scope` is normally a fixed `ClassVar`, but it can be a `@property`
instead when a plugin's own settings determine which household members
should share a value — `PhotosPlugin` is the one example today:
`"personal"` only when `provider == "icloud_private"` (a connected Apple
ID), `"network"` for every other photo source (local folder,
`icloud_shared`, Immich), since those have nothing user-specific to
protect.

When in doubt about which tier a new setting belongs in, ask two questions:
would every household member expect the *same* answer, or their *own*
(tier 1/3 vs. tier 2)? And would someone expect the same answer on *every
screen* they use, or does it belong to *this* physical screen (tier 2/3 vs.
tier 4)? Reach for tier 4 only for properties of the screen itself (like
the screensaver); "I want a different layout here" is answered by a
separate profile, not a new device-scoped setting.

## Theming

Themes are CSS-variable sets in `frontend/src/lib/themes/*.css`, selected via
`:root[data-theme='<id>']`. To add one: create the CSS file (see
`dark.css` for the variable set to define), import it in
`frontend/src/routes/+layout.svelte`, and add `{id, name}` to `_THEMES` in
`backend/app/api/theme.py`.

## Internationalization (i18n)

Supported locales are English (`en`, default/fallback), Spanish (`es`),
French (`fr`), and German (`de`).

Frontend catalogs live in `frontend/src/lib/i18n/locales/*.json` (flat
dotted keys, e.g. `weather.detail.title`), loaded by
[svelte-i18n](https://github.com/kaisermann/svelte-i18n) via
`frontend/src/lib/i18n/index.ts`. In a component, `import { _ } from
'svelte-i18n'` and replace literal text with `{$_('namespace.key')}`
(`{$_('sports.live_status', { values: { status } })}` for interpolation).
Inside `<script>` code (not markup), read the formatter with `get(_)('key')`
from `svelte/store` — see `WeatherDetail.svelte`'s error-message assignments
for the pattern.

Backend catalogs live in `backend/app/locales/*.json`, looked up via
`app.i18n.t(key, locale, **params)` (dotted-key lookup, `str.format()`
interpolation, falls back to English then to the key itself). A plugin
reads the current request's locale from `self.locale` (threaded through by
`scoped_plugin`) and passes it to `t()`; see `weather/plugin.py` and
`sports/plugin.py`. Widget REST responses are cached per-locale — the cache
key always ends with `:{locale}` — so a plugin never needs to worry about a
translated response leaking to a request in a different language.

To translate a plugin: replace its hardcoded strings with `t()` calls, add
the new keys to all four `backend/app/locales/*.json` files, and do the
matching `$_()` migration plus key additions in all four
`frontend/src/lib/i18n/locales/*.json` files for its tile/detail
components. `TODO.md` tracks which plugins/components still need this.

To add a fifth language: mirror the `en` JSON file in both locale
directories, then add the language code to `SUPPORTED_LOCALES` in
`backend/app/i18n.py`, the `register()` calls in
`frontend/src/lib/i18n/index.ts`, and the `<option>` list in the Settings
page's Language `<select>`.

## Testing

**Backend** (pytest + `respx` for httpx mocking):

```bash
cd backend && uv run pytest
```

Use the `tmp_db` fixture for any test touching SQLite — it isolates a fresh
database per test. Plugin tests instantiate the plugin directly
(`Plugin({"id": ..., "settings": {...}})`) and assert on
`get_summary()`/`get_detail()`; API tests use FastAPI's `TestClient`. See
`backend/tests/test_alert_plugin.py` and `backend/tests/test_api_alerts.py`
for the shape.

**Frontend** (vitest + `@testing-library/svelte`):

```bash
cd frontend && npm run check   # svelte-check
cd frontend && npm test        # vitest run
```

Component tests live next to the component (`AlertTile.svelte` +
`AlertTile.test.ts`). Mock `$lib/api` and `$app/navigation` with
`vi.mock`/`vi.hoisted` rather than hitting the real backend — see
`frontend/src/lib/components/tiles/AlertTile.test.ts`.

**Frontend e2e** (Playwright, `frontend/e2e/`):

```bash
cd frontend && npx playwright install --with-deps chromium webkit  # once
cd frontend && npm run test:e2e
```

Covers interactions that need a real browser's Pointer Event pipeline —
currently just dashboard tile drag-to-rearrange, resize, and delete
(`dashboard-tiles.spec.ts`) — which vitest/jsdom can't exercise, since jsdom
doesn't run a layout/rendering engine at all. `playwright.config.ts` boots a
real backend (`uv run uvicorn`) against an isolated temp SQLite db plus a
minimal fixture `dashboard.yaml`, and the dev frontend, then runs the suite
under two projects: `desktop-chromium` (mouse, wide viewport) and
`mobile-safari` (WebKit, `iPhone 14` profile — touch input, narrow
viewport). Add a case here when a bug is specific to real
layout/rendering/pointer behavior rather than component logic; add a vitest
case instead when jsdom can express it.

Note `mobile-safari` differs from `desktop-chromium` on two independent
axes at once — engine (WebKit vs Chromium) *and* viewport width (narrow vs
wide) — so a failure that's specific to one axis can look like it's about
the other. The bug this suite was originally written for (tiles not
draggable/resizable on an iPhone) turned out to be three narrow-viewport
CSS/layout bugs that reproduce identically with a mouse at the same
viewport width, not a WebKit/touch-specific issue at all — see
`frontend/src/lib/layout.ts` and the narrow-breakpoint styles in
`+page.svelte` for the fixes. If you're chasing a `mobile-safari`-only
failure, check whether it reproduces on `desktop-chromium` resized to
≤700px before assuming it's WebKit- or touch-specific.

`dragGesture` in `dashboard-tiles.spec.ts` dispatches synthetic
`PointerEvent`s (with `pointerType` set explicitly) rather than using
`page.mouse`/real touch input, because the app's drag/resize code listens
exclusively to Pointer Events and WebKit only synthesizes those from
*trusted* native touch input — a JS-dispatched `TouchEvent` never reaches
them. The tradeoff: this can't exercise WebKit's native gesture-recognition
or `pointercancel` behavior (e.g. the touch system preempting a drag for a
scroll), since Playwright's public API has no way to produce trusted
multi-step touch input. This suite catches pointerType-conditional
app-logic bugs but not native-gesture-cancellation bugs.

CI (`.github/workflows/ci.yml`) runs all three suites (backend, frontend,
frontend e2e) on every push; a PR should pass all of them before merge.
`./scripts/ci-check.sh` runs everything the `backend` and `frontend` CI jobs
run, in the same order, so you can catch a failure locally before pushing.

## Logging

**Backend**: every module gets its own `logger = logging.getLogger(__name__)`;
root config (level, format) is set once in `app/logging_config.py`, driven by
`Settings.log_level` (default `INFO`). Log caught exceptions instead of
swallowing them — an empty `except: pass`/fallback-and-move-on block hides
real failures from anyone debugging later. Pick the level by severity:
`logger.warning(...)` (with `exc_info=True` if the traceback is useful) for a
handled-but-notable failure that degrades a widget's data, `logger.debug(...)`
for an expected/frequent internal fallback, `logger.exception(...)` for an
aborted operation where the traceback itself matters. Don't add logging to
exceptions that are already surfaced to the caller (e.g. converted straight
to an `HTTPException`) — those aren't silent.

**Frontend**: use `frontend/src/lib/logger.ts`'s `logger.debug/info/warn/error`
instead of raw `console.*`. `debug`/`info` are dev-only (`import.meta.env.DEV`);
`warn`/`error` also log in production. See `api.ts`'s request-failure throws
or `PhotoDetail.svelte`'s `saveDirectory`/`startConnect` for the pattern —
log the caught error before converting it to a UI-facing message.

## Commits / PRs

Keep commits self-contained (one plugin, one feature) and prefer a clear
"why" in the message over restating the diff. PRs should note any manual
verification done (e.g. "enabled the widget in `dashboard.yaml` and checked
the tile/detail view") alongside the automated test results, since plugin
UI rendering isn't covered by the backend suite.

## Preview copies

Each PR can be started as a throwaway preview copy on the maintainer's
homelab server by [claude-queue](https://github.com/AndyG-0/claude-queue)'s
runner, which links it from the PR. The contract lives in `.preview/`:

- `.preview/preview.toml`: which service the PR links to (`entry`), the
  exposed ports and health paths, the `seed` command and the `login` line
  shown on the PR.
- `.preview/compose.yaml`: the same images as `docker-compose.yml`, minus
  everything a throwaway copy must not have: no published ports, no host
  paths or `backend/.env`, no container socket, no `/dev/dri`, no API keys.
  The runner sets only `PREVIEW_ID`, `PREVIEW_PROFILE` and
  `PREVIEW_URL_<SERVICE>`.

A preview runs the `demo` profile: fake data and no secrets. It uses
`backend/app/preview/dashboard.yaml` (only widgets that need no account,
key or LAN device), and `backend/app/preview/seed.py` adds a fake household
once the stack is healthy: "Alex (demo)" (admin, PIN 1234) and "Sam (demo)"
(member, no PIN), with a To-Do list, a shopping list and an alert. The seed
refuses to run without `PREVIEW_PROFILE` and does nothing once any profile
exists, so it never overwrites what a reviewer changed. Each preview gets
its own cookie names (`COOKIE_NAME_PREFIX=tilora_${PREVIEW_ID}`), so logging
in to one preview doesn't log you out of another on the same host.

When `docker-compose.yml` changes its services, env vars or health checks,
update `.preview/compose.yaml` to match, then check it with claude-queue's
`scripts/preview-lint.py <path to this repo>`. `backend/tests/test_preview.py`
covers the seed, the preview dashboard and the contract files.

### Preview smoke tests

`.preview/e2e/` is a small Playwright suite that the runner runs against
every deploy of a demo preview, after the seed, and reports on the PR as the
`claude-queue/preview-e2e` check. It runs in the `e2e` compose service,
which `up` never starts, and reaches the app at `BASE_URL` the way a browser
does. It logs in as the demo profiles and covers the main paths: the
login screen, PIN login, the to-do and shopping lists, per-person lists, and
no errors in the console on the main pages.

A preview keeps its data across commits, and reviewers use it too. So each
test creates what it needs under a unique name, never counts rows or
assumes a clean database, and removes what it added. The browser devices it
registers are named "E2E browser ..." and forgotten afterwards.
`@playwright/test` is pinned to an exact version that must match the
`mcr.microsoft.com/playwright:v<version>-noble` tag in
`.preview/e2e/Dockerfile` (a backend test checks this).

To run it against a local preview copy:

```bash
# 1. Start a preview copy. compose.yaml publishes no ports (the runner does),
#    so add a small override that publishes them, e.g. preview.ports.yaml
#    outside the repo:
#      services:
#        backend:  { ports: ["18000:8000"] }
#        frontend: { ports: ["13000:3000"] }
export PREVIEW_ID=local PREVIEW_PROFILE=demo \
  PREVIEW_URL_FRONTEND=http://127.0.0.1:13000 PREVIEW_URL_BACKEND=http://127.0.0.1:18000
docker compose -p tilora-preview -f .preview/compose.yaml -f preview.ports.yaml up -d --build --wait
docker compose -p tilora-preview -f .preview/compose.yaml -f preview.ports.yaml \
  exec backend uv run --no-sync python -m app.preview.seed

# 2. Run the suite from your machine...
cd .preview/e2e && npm ci && npx playwright install chromium
BASE_URL=http://127.0.0.1:13000 npx playwright test

# ...or in its own container, as the runner does. 127.0.0.1 inside that
# container is the container itself, so use an address both your browser and
# containers reach (e.g. your LAN IP) for both PREVIEW_URL_* values.
docker compose -p tilora-preview -f .preview/compose.yaml -f preview.ports.yaml \
  --profile e2e run --rm --no-deps e2e npx playwright test

# 3. Tear down (-v deletes the preview's data).
docker compose -p tilora-preview -f .preview/compose.yaml -f preview.ports.yaml down -v
```

## Releasing

There are two release channels (see README's "Release channels"):

- **edge**: automatic. Every push to `main` runs the unit tests in
  `.github/workflows/edge.yml`, builds both images once for
  `linux/amd64`, pushes them to GHCR as `:edge` and
  `:sha-<12 hex of the commit>`, and then moves the git tag `edge` to the
  commit. Native installs on the edge channel follow `main`. Nothing to do
  beyond merging.
- **stable**: deliberate, and never a rebuild. Run the **Promote** workflow
  (Actions tab, then "Run workflow", or
  `gh workflow run promote.yml -f channel=stable`). It runs
  `scripts/release.sh stable`, which takes the commit tagged `edge`,
  retags its `:sha-` images as `:vX.Y.Z`, `:stable` and `:latest`, creates
  the `vX.Y.Z` GitHub release with notes generated from the merged PRs
  (grouped by `.github/release.yml`), and moves the git tag `stable`.
  Native stable installs move to the new tag on their next update.

The version is the git tag, nothing else. The next one is picked from the
labels of the PRs merged since the last `vX.Y.Z` tag: `breaking` is a
major bump, `feature` or `enhancement` a minor one, anything else a patch.
So label PRs when you open them; the Promote workflow's `version` input
overrides the choice. There is no `VERSION` file and nothing is committed
for a release: the version fields in `backend/pyproject.toml`,
`cli/pyproject.toml` and `frontend/package.json` are package metadata,
not the release version. The running app learns its version from the tags:
native installs use `git describe`, and Docker images, which only know
their commit (`TILORA_COMMIT`), ask GitHub how that commit compares with
the latest release (`backend/app/update_check.py`). `scripts/release.sh
stable --dry-run` shows what a promotion would do without changing
anything (needs your own `gh` login).

The release script and both workflows are copies of claude-queue's
templates; keep them that way so every repo releases the same way. The CLI
isn't published as its own artifact. It ships as source, installed by
`deploy/install.sh`/`deploy/update.sh` via `uv tool install --editable`,
and `tilora --version` prints the install's `git describe`.

## Out of scope for now

Distributing plugins as installable third-party packages (a marketplace/plugin
store) isn't settled yet — see `TODO.md` and the design proposal in
[`docs/marketplace-design.md`](docs/marketplace-design.md). Until that
lands, new plugins live in-tree under `backend/app/plugins/`.

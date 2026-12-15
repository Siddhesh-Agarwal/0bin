# AGENTS.md

## Commands

- Setup: `uv sync` (CI uses `uv sync --locked`; keep `uv.lock` in sync with `pyproject.toml` when changing dependencies).
- Test: `uv run pytest`; single test: `uv run pytest tests/test_routes.py::test_name -q`.
- Lint: `uv run ruff check .`
- Dependency audit: `uv run pip-audit --ignore-vuln PYSEC-2020-216`. The ignore is intentional: Beaker's advisory range says all versions forever, while 0bin uses file-backed server-side sessions, not the affected serialized-cookie path.
- Build: `uv build` (uses `uv_build`, not setuptools; flat `zerobin/` module layout).
- Rebuild committed frontend bundles: `./compress.sh` (requires Node.js; pinned `sass`/`uglify-js` are fetched via `npx` when absent). Edit the source CSS/JS (`zerobin/static/css/style.css`, `zerobin/static/js/behavior.js`, etc.), never the `.min.*` outputs directly.

## Versioning and packaging

- The version is duplicated in `pyproject.toml` (`project.version`) and `zerobin/VERSION`; `zerobin.__version__` reads `VERSION` and `tests/test_packaging.py` checks it against installed metadata. `dodo.py`'s bump task updates both.
- `requires-python = ">=3.11"`. Removed deps that must not come back: `distutils`, clize, bleach, appdirs, lockfile, Paste (as a server dependency).
- `zerobin/views/` and `zerobin/static/` live inside the module and are packaged automatically; there is no `MANIFEST.in`/`setup.cfg`/`setup.py`.

## Application wiring and quirks

- CLI entrypoint is `zerobin.cli:main` (argparse). No arguments defaults to `runserver`; preserve subcommand and flag names. Default WSGI server is Waitress (`--server paste` only works if Paste is installed separately).
- `zerobin/routes.py` calls `ensure_app_context()` at import to build the module-level `app`. `get_app()` resolves the requested config/data dirs and rebuilds a fresh Bottle app plus Beaker `SessionMiddleware` via `_build_wsgi_app()`, so routes, `ADMIN_URL` (derived from the secret key), and the session store follow the resolved dirs. Use `get_app()` rather than the module-level `app` when overriding dirs.
- `zerobin.utils.settings` is a process-wide singleton (`SettingsContainer`). `ensure_app_context()` honours `ZEROBIN_DATA_DIR` / `ZEROBIN_CONFIG_DIR`; defaults come from `platformdirs`.
- Bottle routes use 0.13 `<name>` syntax, not deprecated `:name` (which emits a deprecation warning).
- Admin POSTs (`login/`, paste delete, `logout/`) require a session-bound CSRF token. Any admin template edit must keep a hidden `csrf_token` input. Session cookies are HttpOnly, SameSite=Lax; `ZEROBIN_SECURE_COOKIES` enables Secure.
- Paste file format: line 1 expiration, line 2 encrypted content, line 3 JSON metadata. Keep it and existing instances' data compatible. Timestamps are stored as aware UTC; legacy naive timestamps are parsed as local time.
- Titles and BTC tip addresses are sanitized with `nh3.clean(..., tags=set())` (all tags and script bodies removed). Paste IDs must match `^[A-Za-z0-9+_-]{4,64}$`; `Paste.get_path()` raises `ValueError` otherwise.
- Client crypto uses vendored SJCL 1.0.9 (`zerobin/static/js/sjcl.js`). `behavior.js` injects `iter = 1000` when a ciphertext JSON omits `iter` because older pastes were created with the 2012 SJCL default; new ciphertexts use 10000. Do not remove that fallback without a migration. `compress.sh` strips `"use strict";` from SJCL because all JS is concatenated into one file.

## Tests

- `tests/conftest.py` sets temporary `ZEROBIN_*` env vars before importing `zerobin`, resets the settings singleton per test, and clears `Paste.DIR_CACHE` (class-level cache). The config dir stays stable for the whole session so `ADMIN_URL` remains valid; only the data dir is isolated per test.
- Route tests use WebTest against `get_app()`; admin URLs come from `zerobin.routes.ADMIN_LOGIN_URL` and `settings.ADMIN_URL`.
- `tests/test_paste.py` covers legacy naive timestamp loading and burn-after-reading behavior; `tests/test_routes.py` covers CSRF and 404 status expectations.

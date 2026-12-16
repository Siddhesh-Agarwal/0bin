# 0bin: a client side encrypted pastebin

> **Note:** the original project is abandoned and the `0bin.net` domain was
> dropped and later bought by scammers. **Do not trust `0bin.net`.** This code
> is maintained as a self-hostable fork; run your own instance.

0bin is a pastebin that encrypts user content in the browser and runs without
a database. It is a Python implementation of the [zerobin project](https://github.com/sebsauvage/ZeroBin/),
originally created by sebsauvage under the [WTFPL licence](http://en.wikipedia.org/wiki/WTFPL).

![0bin screenshot](screenshot.png)

## How it works

When creating a paste:

- the browser generates a random key;
- the content is encrypted with this key using AES-256;
- the encrypted content is sent to the server;
- the browser adds the key to the URL hash (`#`).

When reading a paste:

- the browser requests the paste URL;
- because the key is in the URL hash, it is never sent to the server;
- the browser decrypts the content with the key;
- the content is displayed and syntax-highlighted on the client side.

Because the key never reaches the server, the operator cannot read pastes and
it does not appear in server logs.

## Features

- client-side encryption and decryption;
- automatic syntax highlighting (no language selection needed);
- expiration: burn after reading, 1 day, 1 month, or never;
- paste cloning;
- file upload for large pastes;
- copy-to-clipboard and email link;
- per-browser previous-paste history;
- reader mode;
- file-based storage, no database required.

## Requirements

- Python 3.11 or newer.
- [uv](https://docs.astral.sh/uv/) for development and building packages.
- Node.js only if you want to rebuild the minified CSS/JS assets.

## Installation

From this repository, using [uv](https://docs.astral.sh/uv/):

```bash
uv sync
uv run zerobin
```

Or install the package into any Python environment with pip:

```bash
python -m pip install .
```

Or run a packaged `zerobin.pyz` from a release:

```bash
python zerobin.pyz
```

On Windows you may need `py -3.11`, and on macOS/Linux `python3.11`,
depending on your setup.

## Usage

Commands are explicit; running `zerobin` with no arguments shows help. Start the embedded server (Uvicorn) with:

```bash
zerobin runserver --host 127.0.0.1 --port 3255
# or via the module entry point
python -m zerobin --help
# print the version
zerobin --version
```

When working from a uv-managed checkout, prefix commands with `uv run`, for
example `uv run zerobin infos` or `uv run pytest`.

Available commands:

| Command | Description |
| --- | --- |
| `zerobin runserver` | Start the embedded web server. Flags: `--host`, `--port` (0-65535), `--config-dir`, `--data-dir`, `--debug/--no-debug`, `--server uvicorn`. |
| `zerobin infos` | Print the generated admin URL and configured directories. Flags: `--config-dir`, `--data-dir`. |
| `zerobin set-admin-password` | Prompt for the admin password twice with hidden input and store its scrypt hash. Flags: `--config-dir`, `--data-dir`. |
| `zerobin delete-paste [--quiet] [--config-dir PATH] [--data-dir PATH] PASTE...` | Delete pastes by ID or URL. |
| `zerobin clean-expired-pastes` | Delete expired pastes and empty paste directories. Flags: `--dry-run`, `--verbose`, `--config-dir`, `--data-dir`. |

Use `zerobin --version` to print the installed version and `zerobin COMMAND --help` for details.

The web app is ASGI-based (FastAPI) and runs on Uvicorn by default; `--server`
only accepts `uvicorn`. For production you can serve the ASGI app directly
with Uvicorn or another ASGI server:

```bash
uvicorn zerobin.asgi:app --host 127.0.0.1 --port 3255
```

`zerobin.wsgi:app` remains as a compatibility alias for the same ASGI app.

### Environment variables

| Variable | Purpose |
| --- | --- |
| `ZEROBIN_HOST` / `ZEROBIN_PORT` | Server bind address and port. |
| `ZEROBIN_DATA_DIR` / `ZEROBIN_CONFIG_DIR` | Override the data and config directories. |
| `ZEROBIN_DEBUG` | Enable debug mode (`true`/`false`). |
| `ZEROBIN_DISPLAY_COUNTER` | Show or hide the paste counter. |
| `ZEROBIN_REFRESH_COUNTER` | Counter refresh interval in seconds. |
| `ZEROBIN_MAX_SIZE` | Maximum paste payload size. |
| `ZEROBIN_PASTE_ID_LENGTH` | Paste ID length (minimum 4). |
| `ZEROBIN_SECURE_COOKIES` | Mark the session cookie `Secure` (enable behind HTTPS). |

### Admin

The admin URL is derived from the instance's secret key. Run `zerobin infos` to
print it, and set a password with `zerobin set-admin-password`. Admin login,
paste deletion, and logout forms include a session-bound CSRF token.

### Configuration

On first run the following are created:

- a data directory with `pastes/` and `sessions/`;
- a config directory with `secret_key`, `admin_password`, a default `settings.py`,
  and a `custom_views/` directory.

Directories follow the platform conventions (via `platformdirs`), e.g. on Linux
`~/.local/share/0bin` and `~/.config/0bin`. You can override them with the
`--data-dir`, `--config-dir`, or `ZEROBIN_*_DIR` options.

## Upgrading from 1.0.5

- Python 3.11 or newer is required.
- The web layer migrated from Bottle/Beaker/Waitress to FastAPI + Starlette +
  Uvicorn, with Pydantic form validation and Jinja2 templates. `--server` now
  accepts only `uvicorn` (the default); `zerobin.asgi:app` is the ASGI app and
  `zerobin.wsgi:app` remains as an alias.
- Custom templates in `custom_views/` must be converted from Bottle
  SimpleTemplate to Jinja2. Server blocks use `[% ... %]` (comments `[# ... #]`)
  so the existing Vue `{% ... %}` delimiters keep working; `{{ ... }}` remains
  a server-side expression. The packaged templates show the converted syntax.
- Admin sessions are now signed cookies (`zerobin.session`) instead of Beaker
  server-side files, so admins have to log in again after upgrading.
- Admin login/delete/logout forms now require a hidden `csrf_token` input. If
  you use custom admin templates in your config dir, add it.
- Timestamps are stored in UTC; pastes written by 1.0.5 are still read as local
  time.
- The vendored SJCL was updated from the 2012 build to 1.0.9. Existing ciphertexts
  still decrypt: the client restores the legacy 1000-iteration PBKDF2 parameter
  when the `iter` field is missing. New pastes use 10000 iterations.
- Packaging now uses uv's native `uv_build` backend instead of setuptools;
  `uv.lock` pins development dependencies.
- Existing paste files, config files, and secret keys continue to work in place.

## Development

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and sync
the project with its locked dependencies and dev tools:

```bash
uv sync --locked
```

The version lives in both `pyproject.toml` and `zerobin/VERSION`; keep them in
sync when bumping it.

Run the tests and linter:

```bash
uv run pytest
uv run ruff check .
```

Check for dependency vulnerabilities:

```bash
uv run pip-audit
```

Build the distribution packages into `dist/`:

```bash
uv build
```

Rebuild the minified CSS/JS assets. Node.js is required; `sass` and `uglify-js`
are fetched through `npx` when they are not installed:

```bash
./compress.sh
```

Add or upgrade a dependency with `uv add <package>` (updates `pyproject.toml`
and `uv.lock`). Continuous integration uses uv to run ruff, pytest on Python
3.11–3.14, and pip-audit. Dependabot is configured for Python dependencies and
GitHub Actions.

## Contributors

- Siddhesh Agarwal ([siddhesh.agarwal@gmail.com](mailto:siddhesh.agarwal@gmail.com))

## Credits and license

- Based on the [zerobin project](https://github.com/sebsauvage/ZeroBin/) by
  sebsauvage.
- Licensed under the [WTFPL](http://en.wikipedia.org/wiki/WTFPL)
  (see [LICENSE](LICENSE)).
- Uses [FastAPI](https://fastapi.tiangolo.com/),
  [Starlette](https://www.starlette.io/), [Pydantic](https://docs.pydantic.dev/),
  [Uvicorn](https://www.uvicorn.org/), [Jinja2](https://jinja.palletsprojects.com/),
  [nh3](https://github.com/messense/nh3), [platformdirs](https://github.com/tox-dev/platformdirs),
  and [filelock](https://github.com/tox-dev/filelock).
- Client-side cryptography uses [SJCL](https://github.com/bitwiseshiftleft/sjcl);
  the UI is built with Vue 2 and google-code-prettify.

## Credits

This project is a fork of [ZeroBin](https://github.com/sebsauvage/ZeroBin/),
originally created by [sebsauvage](https://github.com/sebsauvage).

I have made modifications, improvements and additional contributions.

The original project was released under the WTFPL.

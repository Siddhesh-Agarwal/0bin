#!/usr/bin/env python3

"""Command line interface for 0bin."""

import os
import re
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer
import uvicorn

import zerobin
from zerobin.paste import Paste
from zerobin.routes import get_app
from zerobin.utils import (
    SettingsValidationError,
    ensure_app_context,
    hash_password,
    settings,
)

app = typer.Typer(
    name="zerobin",
    help="A client side encrypted pastebin.",
    no_args_is_help=True,
    add_completion=False,
)

MIN_PORT = 0
MAX_PORT = 65535

ConfigDirOption = Annotated[
    str | None,
    typer.Option(
        "--config-dir",
        metavar="PATH",
        help="Directory for settings, secrets and custom views.",
    ),
]
DataDirOption = Annotated[
    str | None,
    typer.Option(
        "--data-dir",
        metavar="PATH",
        help="Directory for pastes and sessions.",
    ),
]
PortOption = Annotated[
    int | None,
    typer.Option("--port", min=MIN_PORT, max=MAX_PORT, help="Port to bind the server to."),
]


class Server(StrEnum):
    UVICORN = "uvicorn"


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"0bin V{zerobin.__version__}")
        raise typer.Exit


@app.callback()
def _application(
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=_version_callback,
            is_eager=True,
            help="Show the version and exit.",
        ),
    ] = False,
) -> None:
    """Run 0bin commands."""


@app.command()
def runserver(  # noqa: PLR0913, PLR0917
    host: Annotated[
        str | None,
        typer.Option("--host", help="Host to bind the server to."),
    ] = None,
    port: PortOption = None,
    config_dir: ConfigDirOption = None,
    data_dir: DataDirOption = None,
    debug: Annotated[
        bool | None,
        typer.Option("--debug/--no-debug", help="Enable or disable debug mode."),
    ] = None,
    server: Annotated[
        Server,
        typer.Option("--server", help="ASGI server adapter to use."),
    ] = Server.UVICORN,
) -> None:
    """Start the embedded web server."""
    try:
        updated_settings, web_app = get_app(
            debug=debug,
            config_dir=config_dir,
            data_dir=data_dir,
        )
        resolved_host = host or os.environ.get(
            "ZEROBIN_HOST", updated_settings.HOST
        )
        if port is None:
            port_value = int(os.environ.get("ZEROBIN_PORT", updated_settings.PORT))
        else:
            port_value = port
        if not MIN_PORT <= port_value <= MAX_PORT:
            raise ValueError(
                f"PORT must be between {MIN_PORT} and {MAX_PORT}, got {port_value}"
            )
    except (SettingsValidationError, ValueError) as err:
        typer.echo(f"Configuration error: {err}", err=True)
        raise typer.Exit(1) from err

    updated_settings.HOST = resolved_host
    updated_settings.PORT = str(port_value)

    if updated_settings.DEBUG:
        typer.echo(
            f"Admin URL for dev: http://{updated_settings.HOST}:{updated_settings.PORT}"
            f"{updated_settings.ADMIN_URL}"
        )
        typer.echo()
        if config_dir:
            os.environ["ZEROBIN_CONFIG_DIR"] = config_dir
        if data_dir:
            os.environ["ZEROBIN_DATA_DIR"] = data_dir
        os.environ["ZEROBIN_DEBUG"] = "true"
        uvicorn.run(
            "zerobin.asgi:app",
            host=updated_settings.HOST,
            port=port_value,
            reload=True,
        )
    else:
        uvicorn.run(web_app, host=updated_settings.HOST, port=port_value)


# The regex parses the URL and separates the paste's ID from the decryption key.
# After '/paste/', the paste ID is followed by '#', then the decryption key.
paste_url = re.compile(r"/paste/(?P<paste_id>[^#]+)#")


def unpack_paste(paste: str) -> str:
    """Take either the ID or the URL of a paste, and return its ID."""
    try_url = paste_url.search(paste)

    if try_url:
        return try_url.group("paste_id")
    return paste


@app.command()
def delete_paste(
    pastes: Annotated[list[str], typer.Argument(help="Paste IDs or URLs to remove.")],
    quiet: Annotated[
        bool,
        typer.Option("--quiet", help="Don't print anything."),
    ] = False,
    config_dir: ConfigDirOption = None,
    data_dir: DataDirOption = None,
) -> None:
    """Remove pastes, given their IDs or URLs."""
    ensure_app_context(config_dir=config_dir, data_dir=data_dir)

    for paste_uuid in map(unpack_paste, pastes):
        try:
            Paste.load(paste_uuid).delete()

            if not quiet:
                typer.echo(f"Paste {paste_uuid} is removed")

        except ValueError:
            if not quiet:
                typer.echo(f"Paste {paste_uuid} doesn't exist")


@app.command()
def infos(
    config_dir: ConfigDirOption = None,
    data_dir: DataDirOption = None,
) -> None:
    """Print the admin URL and the configured directories."""
    ensure_app_context(config_dir=config_dir, data_dir=data_dir)
    typer.echo(f"Zerobin version: {zerobin.__version__}")
    typer.echo(f"Admin URL (to moderate pastes): {settings.ADMIN_URL}")
    typer.echo(f"Data dir (pastes and counter): {settings.DATA_DIR}")
    typer.echo(
        f"Config dir (config file, secret key, admin password and custom views): "
        f"{settings.CONFIG_DIR}"
    )
    typer.echo(
        f"Static files dir (to configure apache, nginx, etc.): "
        f"{settings.STATIC_FILES_ROOT}"
    )


@app.command()
def set_admin_password(
    config_dir: ConfigDirOption = None,
    data_dir: DataDirOption = None,
) -> None:
    """Set the admin password (prompted with hidden input)."""
    password = typer.prompt(
        "Admin password",
        hide_input=True,
        confirmation_prompt=True,
    )
    if not password.strip():
        typer.echo("Password cannot be empty.", err=True)
        raise typer.Exit(1)

    ensure_app_context(config_dir=config_dir, data_dir=data_dir)
    settings.ADMIN_PASSWORD_FILE.write_bytes(hash_password(password))


def _clean_expired_paste_files(dry_run: bool, verbose: bool) -> None:
    typer.echo("Deleting expired pastes...")
    count = 0
    for paste in Paste.iter_all():
        if paste.has_expired:
            if not dry_run:
                paste.delete()
            if verbose:
                typer.echo(f"{paste.path} has expired")
            count += 1
    if dry_run:
        typer.echo(f"{count} pastes would have been deleted")
    else:
        typer.echo(f"{count} pastes deleted")


def _clean_empty_paste_dirs(dry_run: bool, verbose: bool) -> None:
    typer.echo("Deleting empty paste directories...")
    directories = sorted(
        (path for path in settings.PASTE_FILES_ROOT.rglob("*") if path.is_dir()),
        key=lambda path: len(path.parts),
        reverse=True,
    )
    count = 0
    removed: set[Path] = set()
    for path in directories:
        try:
            if any(entry not in removed for entry in path.iterdir()):
                continue
            if not dry_run:
                path.rmdir()
            removed.add(path)
            if verbose:
                typer.echo(f"{path} is empty")
            count += 1
        except OSError as err:
            typer.echo(f'Error while processing "{path}": {err}', err=True)
    if dry_run:
        typer.echo(f"{count} directories would have been deleted")
    else:
        typer.echo(f"{count} directories deleted")


@app.command()
def clean_expired_pastes(
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", help="Show what would be deleted without deleting."),
    ] = False,
    verbose: Annotated[
        bool,
        typer.Option("--verbose", help="Print each deleted item."),
    ] = False,
    config_dir: ConfigDirOption = None,
    data_dir: DataDirOption = None,
) -> None:
    """Delete expired pastes and empty paste directories."""
    ensure_app_context(config_dir=config_dir, data_dir=data_dir)
    _clean_expired_paste_files(dry_run, verbose)
    _clean_empty_paste_dirs(dry_run, verbose)
    typer.echo("Done")


def main() -> None:
    app()


if __name__ == "__main__":
    main()

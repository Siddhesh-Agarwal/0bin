"""
    Script including controller, routing, and dependency management.
"""

import os
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from time import monotonic
from typing import Any
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from zerobin import ROOT_DIR, __version__
from zerobin.paste import Paste
from zerobin.utils import (
    SettingsContainer,
    SettingsValidationError,
    check_csrf,
    check_password,
    ensure_app_context,
    get_csrf_token,
    settings,
    strtobool,
)

ensure_app_context()


GLOBAL_CONTEXT: dict[str, Any] = {
    "settings": settings,
    "VERSION": __version__,
    "pastes_count": Paste.get_pastes_count(),
    "refresh_counter": datetime.now(UTC),
}


ADMIN_LOGIN_URL: str = settings.ADMIN_URL + "login/"
MIN_PASTE_ID_LENGTH = 4
LOGIN_MAX_FAILURES = 5
LOGIN_FAILURE_WINDOW_SECONDS = 15 * 60
LOGIN_MAX_TRACKED_CLIENTS = 1024


class PasteCreateData(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    content: str
    expiration: str = "burn_after_reading"
    title: str = ""
    btc_tip_address: str = Field(default="", alias="btcTipAddress")

    @field_validator("content")
    @classmethod
    def validate_encrypted_payload(cls, value: str) -> str:
        if '{"iv":' not in value or not (0 < len(value) < settings.MAX_SIZE):
            raise ValueError("Wrong data payload.")
        return value


class PasteCreated(BaseModel):
    status: str = "ok"
    paste: str
    owner_key: str


class PasteError(BaseModel):
    status: str = "error"
    message: str


class PasteDeleted(BaseModel):
    status: str = "ok"
    message: str


def _build_templates() -> Environment:
    loader = FileSystemLoader(
        [
            str(settings.CUSTOM_VIEWS_DIR),
            str(ROOT_DIR / "views"),
        ]
    )
    return Environment(
        loader=loader,
        autoescape=True,
        block_start_string="[%",
        block_end_string="%]",
        comment_start_string="[#",
        comment_end_string="#]",
    )


def _build_app() -> FastAPI:  # noqa: PLR0915
    """Build the FastAPI app and session middleware for the current settings.

    Routes (including the admin URL derived from the secret key) and the
    session secret are bound when the app is built, so ``get_app()`` must build
    a fresh app after ``ensure_app_context()`` has resolved config/data dirs.
    """
    global ADMIN_LOGIN_URL  # noqa: PLW0603

    admin_url = settings.ADMIN_URL
    ADMIN_LOGIN_URL = admin_url + "login/"
    admin_login_url = ADMIN_LOGIN_URL
    templates = _build_templates()
    login_failures: dict[str, list[float]] = {}

    def recent_login_failures(client_ip: str, now: float) -> list[float]:
        cutoff = now - LOGIN_FAILURE_WINDOW_SECONDS
        recent = [
            stamp for stamp in login_failures.get(client_ip, []) if stamp > cutoff
        ]
        if recent:
            login_failures[client_ip] = recent
        else:
            login_failures.pop(client_ip, None)
        return recent

    def record_login_failure(client_ip: str, now: float) -> None:
        if (
            client_ip not in login_failures
            and len(login_failures) >= LOGIN_MAX_TRACKED_CLIENTS
        ):
            oldest = min(login_failures, key=lambda key: login_failures[key][-1])
            login_failures.pop(oldest, None)
        login_failures.setdefault(client_ip, []).append(now)

    app = FastAPI(title="0bin", docs_url=None, redoc_url=None, openapi_url=None)

    def render(name: str, status_code: int = 200, **extra: object) -> HTMLResponse:
        template = templates.get_template(name)
        return HTMLResponse(
            template.render(**GLOBAL_CONTEXT, **extra),
            status_code=status_code,
        )

    @app.get("/", response_class=HTMLResponse)
    async def index() -> HTMLResponse:
        return render("home.tpl")

    @app.get(admin_url, response_class=HTMLResponse)
    @app.post(admin_url, response_class=HTMLResponse)
    async def admin(request: Request) -> Response:
        session = request.session
        if not session or not session.get("is_authenticated"):
            return RedirectResponse(admin_login_url, status_code=303)

        if request.method == "POST":
            form = await request.form()
            if not check_csrf(session, form.get("csrf_token")):
                return Response("Invalid CSRF token", status_code=403)

            paste_id = form.get("paste", "")
            if paste_id:
                try:
                    if not isinstance(paste_id, str):
                        raise TypeError("Invalid paste id")
                    if "/paste/" in paste_id:
                        paste_id = urlparse(paste_id).path.split("/paste/")[-1]
                    paste = Paste.load(paste_id)
                    paste.delete()
                except (TypeError, ValueError, FileNotFoundError):
                    return render(
                        "admin.tpl",
                        status="error",
                        message=f"Cannot find paste '{paste_id}'",
                        csrf_token=get_csrf_token(session),
                    )

                return render(
                    "admin.tpl",
                    status="ok",
                    message="Paste deleted",
                    csrf_token=get_csrf_token(session),
                )

        return render(
            "admin.tpl",
            status="ok",
            message="",
            csrf_token=get_csrf_token(session),
        )

    @app.get(admin_login_url, response_class=HTMLResponse)
    @app.post(admin_login_url, response_class=HTMLResponse)
    async def login(request: Request) -> Response:
        session = request.session

        if request.method == "POST":
            form = await request.form()
            if not check_csrf(session, form.get("csrf_token")):
                return Response("Invalid CSRF token", status_code=403)

            client_ip = request.client.host if request.client else "unknown"
            now = monotonic()
            failures = recent_login_failures(client_ip, now)
            if len(failures) >= LOGIN_MAX_FAILURES:
                retry_after = max(
                    1,
                    int(LOGIN_FAILURE_WINDOW_SECONDS - (now - failures[0])),
                )
                return Response(
                    "Too many login attempts. Try again later.",
                    status_code=429,
                    headers={"Retry-After": str(retry_after)},
                )

            password = form.get("password")
            if password:
                if not isinstance(password, str) or not check_password(password):
                    record_login_failure(client_ip, now)
                    return render(
                        "login.tpl",
                        status="error",
                        message="Wrong password",
                        csrf_token=get_csrf_token(session),
                    )

                login_failures.pop(client_ip, None)
                session["is_authenticated"] = True
                return RedirectResponse(admin_url, status_code=303)

        return render(
            "login.tpl",
            status="ok",
            message="",
            csrf_token=get_csrf_token(session),
        )

    @app.post(admin_url + "logout/")
    async def logout(request: Request) -> Response:
        session = request.session
        form = await request.form()
        if not check_csrf(session, form.get("csrf_token")):
            return Response("Invalid CSRF token", status_code=403)
        session["is_authenticated"] = False
        return RedirectResponse("/", status_code=303)

    @app.post("/paste/create", response_model=PasteCreated | PasteError)
    async def create_paste(request: Request) -> PasteCreated | PasteError:
        form = await request.form()
        content = form.get("content", "")
        expiration = form.get("expiration", "burn_after_reading")
        title = form.get("title", "")
        btc_tip_address = form.get("btcTipAddress", "")
        if not (
            isinstance(content, str)
            and isinstance(expiration, str)
            and isinstance(title, str)
            and isinstance(btc_tip_address, str)
        ):
            return PasteError(message="Wrong data payload.")
        try:
            data = PasteCreateData(
                content=content,
                expiration=expiration,
                title=title,
                btcTipAddress=btc_tip_address,
            )
        except ValidationError:
            return PasteError(message="Wrong data payload.")

        for _ in range(5):
            paste = Paste(
                expiration=data.expiration,
                content=data.content,
                uuid_length=settings.PASTE_ID_LENGTH,
                title=data.title,
                btc_tip_address=data.btc_tip_address,
            )
            try:
                paste.save()
                break
            except FileExistsError:
                continue
        else:
            return PasteError(message="Could not create paste. Please try again.")

        # If refresh time elapsed pick up, update the counter
        if settings.DISPLAY_COUNTER:

            paste.increment_counter()

            now = datetime.now(UTC)
            timeout = GLOBAL_CONTEXT["refresh_counter"] + timedelta(
                seconds=settings.REFRESH_COUNTER
            )
            if timeout < now:
                GLOBAL_CONTEXT["pastes_count"] = Paste.get_pastes_count()
                GLOBAL_CONTEXT["refresh_counter"] = now

        return PasteCreated(
            status="ok",
            paste=paste.uuid,
            owner_key=paste.owner_key,
        )

    @app.get("/paste/{paste_id}", response_class=HTMLResponse)
    async def display_paste(paste_id: str) -> HTMLResponse:
        now = datetime.now(UTC)
        keep_alive = False
        try:
            paste = Paste.load(paste_id)
            # Delete the paste if it expired:
            if isinstance(paste.expiration, datetime):
                if paste.expiration < now:
                    paste.delete()
                    raise ValueError()
            elif isinstance(paste.expiration, str):
                # burn_after_reading contains the paste creation date
                # if this read appends 10 seconds after the creation date
                # we don't delete the paste because it means it's the redirection
                # to the paste that happens during the paste creation
                try:
                    stamp = paste.expiration.split("#")[1]
                    keep_alive = now < Paste.parse_expiration(stamp) + timedelta(
                        seconds=10
                    )
                except IndexError:
                    keep_alive = False
                if not keep_alive:
                    paste.delete()
            else:
                paste.delete()

        except (TypeError, ValueError):
            raise HTTPException(status_code=404)

        return render("paste.tpl", paste=paste, keep_alive=keep_alive)

    @app.delete("/paste/{paste_id}", response_model=PasteDeleted)
    async def delete_paste(paste_id: str, request: Request) -> PasteDeleted | Response:
        try:
            paste = Paste.load(paste_id)
        except (TypeError, ValueError):
            raise HTTPException(status_code=404)

        form = await request.form()
        if paste.owner_key != form.get("owner_key", None):
            return Response("Wrong owner key", status_code=403)

        paste.delete()

        return PasteDeleted(status="ok", message="Paste deleted")

    app.mount(
        "/static",
        StaticFiles(directory=str(settings.STATIC_FILES_ROOT)),
        name="static",
    )

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        request: Request, exc: StarletteHTTPException
    ) -> Response:
        if exc.status_code == HTTPStatus.NOT_FOUND:
            return render("404.tpl", status_code=HTTPStatus.NOT_FOUND)
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)

    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.SECRET_KEY,
        session_cookie="zerobin.session",
        max_age=300,
        same_site="lax",
        https_only=strtobool(os.environ.get("ZEROBIN_SECURE_COOKIES", "false")),
    )

    return app


def get_app(
    debug: bool | None = None,
    config_dir: str | os.PathLike[str] | None = "",
    data_dir: str | os.PathLike[str] | None = "",
) -> tuple[SettingsContainer, FastAPI]:
    """
        Return a tuple (settings, app) configured using passed
        parameters and/or a setting file.
    """

    data_dir = data_dir or os.environ.get("ZEROBIN_DATA_DIR")
    config_dir = config_dir or os.environ.get("ZEROBIN_CONFIG_DIR")

    ensure_app_context(config_dir=config_dir, data_dir=data_dir)

    if debug is None:
        settings.DEBUG = bool(
            strtobool(os.environ.get("ZEROBIN_DEBUG", str(settings.DEBUG)))
        )
    else:
        settings.DEBUG = debug

    settings.DISPLAY_COUNTER = strtobool(
        os.environ.get("ZEROBIN_DISPLAY_COUNTER", settings.DISPLAY_COUNTER)
    )
    settings.REFRESH_COUNTER = int(
        os.environ.get("ZEROBIN_REFRESH_COUNTER", settings.REFRESH_COUNTER)
    )
    settings.MAX_SIZE = int(os.environ.get("ZEROBIN_MAX_SIZE", settings.MAX_SIZE))
    settings.PASTE_ID_LENGTH = int(
        os.environ.get("ZEROBIN_PASTE_ID_LENGTH", settings.PASTE_ID_LENGTH)
    )

    if settings.PASTE_ID_LENGTH < MIN_PASTE_ID_LENGTH:
        raise SettingsValidationError(
            f"PASTE_ID_LENGTH cannot be lower than {MIN_PASTE_ID_LENGTH}"
        )

    return settings, _build_app()


app = _build_app()

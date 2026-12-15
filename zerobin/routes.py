"""
    Script including controller, rooting, and dependency management.
"""

import os
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from beaker.middleware import SessionMiddleware
from bottle import (
    Bottle,
    HTTPError,
    HTTPResponse,
    redirect,
    request,
    static_file,
    view,
)

from zerobin import __version__
from zerobin.paste import Paste
from zerobin.utils import (
    SettingsValidationError,
    check_csrf,
    check_password,
    ensure_app_context,
    get_csrf_token,
    settings,
    strtobool,
)

ensure_app_context()


GLOBAL_CONTEXT = {
    "settings": settings,
    "VERSION": __version__,
    "pastes_count": Paste.get_pastes_count(),
    "refresh_counter": datetime.now(timezone.utc),
}


ADMIN_LOGIN_URL = settings.ADMIN_URL + "login/"


@view("home")
def index():
    return GLOBAL_CONTEXT


@view("faq")
def faq():
    return GLOBAL_CONTEXT


@view("buy_bitcoin")
def buy_bitcoin():
    return GLOBAL_CONTEXT


@view("admin")
def admin():
    session = request.environ.get("beaker.session")
    if not session or not session.get("is_authenticated"):
        redirect(ADMIN_LOGIN_URL)

    if request.method == "POST":
        if not check_csrf(session, request.forms.get("csrf_token")):
            return HTTPResponse(status=403, body="Invalid CSRF token")

        paste_id = request.forms.get("paste", "")
        if paste_id:
            try:
                if "/paste/" in paste_id:
                    paste_id = urlparse(paste_id).path.split("/paste/")[-1]
                paste = Paste.load(paste_id)
                paste.delete()
            except (TypeError, ValueError, FileNotFoundError):
                return {
                    "status": "error",
                    "message": f"Cannot find paste '{paste_id}'",
                    "csrf_token": get_csrf_token(session),
                    **GLOBAL_CONTEXT,
                }

            return {
                "status": "ok",
                "message": "Paste deleted",
                "csrf_token": get_csrf_token(session),
                **GLOBAL_CONTEXT,
            }

    return {
        "status": "ok",
        "message": "",
        "csrf_token": get_csrf_token(session),
        **GLOBAL_CONTEXT,
    }


@view("login")
def login():
    session = request.environ.get("beaker.session")

    if request.method == "POST":
        if not check_csrf(session, request.forms.get("csrf_token")):
            return HTTPResponse(status=403, body="Invalid CSRF token")

        password = request.forms.get("password")
        if password:
            if not check_password(password):
                return {
                    "status": "error",
                    "message": "Wrong password",
                    "csrf_token": get_csrf_token(session),
                    **GLOBAL_CONTEXT,
                }

            session["is_authenticated"] = True
            session.save()

            redirect(settings.ADMIN_URL)

    return {
        "status": "ok",
        "csrf_token": get_csrf_token(session),
        **GLOBAL_CONTEXT,
    }


def logout():
    session = request.environ.get("beaker.session")
    if not check_csrf(session, request.forms.get("csrf_token")):
        return HTTPResponse(status=403, body="Invalid CSRF token")
    session["is_authenticated"] = False
    session.save()
    redirect("/")


def create_paste():

    # Reject what is too small, too big, or what does not seem encrypted to
    # limit a abuses
    content = request.forms.get("content", "")
    if '{"iv":' not in content or not (0 < len(content) < settings.MAX_SIZE):
        return {"status": "error", "message": "Wrong data payload."}

    expiration = request.forms.get("expiration", "burn_after_reading")
    title = request.forms.get("title", "")
    btc_tip_address = request.forms.get("btcTipAddress", "")

    paste = Paste(
        expiration=expiration,
        content=content,
        uuid_length=settings.PASTE_ID_LENGTH,
        title=title,
        btc_tip_address=btc_tip_address,
    )
    paste.save()

    # If refresh time elapsed pick up, update the counter
    if settings.DISPLAY_COUNTER:

        paste.increment_counter()

        now = datetime.now(timezone.utc)
        timeout = GLOBAL_CONTEXT["refresh_counter"] + timedelta(
            seconds=settings.REFRESH_COUNTER
        )
        if timeout < now:
            GLOBAL_CONTEXT["pastes_count"] = Paste.get_pastes_count()
            GLOBAL_CONTEXT["refresh_counter"] = now

    return {"status": "ok", "paste": paste.uuid, "owner_key": paste.owner_key}


@view("paste")
def display_paste(paste_id):

    now = datetime.now(timezone.utc)
    keep_alive = False
    try:
        paste = Paste.load(paste_id)
        # Delete the paste if it expired:
        if not isinstance(paste.expiration, datetime):
            # burn_after_reading contains the paste creation date
            # if this read appends 10 seconds after the creation date
            # we don't delete the paste because it means it's the redirection
            # to the paste that happens during the paste creation
            try:
                keep_alive = paste.expiration.split("#")[1]
                keep_alive = Paste.parse_expiration(keep_alive)
                keep_alive = now < keep_alive + timedelta(seconds=10)
            except IndexError:
                keep_alive = False
            if not keep_alive:
                paste.delete()

        elif paste.expiration < now:
            paste.delete()
            raise ValueError()

    except (TypeError, ValueError):
        raise HTTPError(404)

    return {"paste": paste, "keep_alive": keep_alive, **GLOBAL_CONTEXT}


def delete_paste(paste_id):

    try:
        paste = Paste.load(paste_id)
    except (TypeError, ValueError):
        raise HTTPError(404)

    if paste.owner_key != request.forms.get("owner_key", None):
        return HTTPResponse(status=403, body="Wrong owner key")

    paste.delete()

    return {
        "status": "ok",
        "message": "Paste deleted",
    }


@view("404")
def error404(code):
    return GLOBAL_CONTEXT


def server_static(filename):
    return static_file(filename, root=settings.STATIC_FILES_ROOT)


def _build_wsgi_app():
    """Build a Bottle app and Beaker session middleware for the current settings.

    Routes (including the admin URL derived from the secret key) and the
    session store are bound when the app is built, so ``get_app()`` must build
    a fresh app after ``ensure_app_context()`` has resolved config/data dirs.
    """
    global ADMIN_LOGIN_URL

    admin_url = settings.ADMIN_URL
    ADMIN_LOGIN_URL = admin_url + "login/"

    site = Bottle()
    site.route("/", callback=index)
    site.get("/faq/", callback=faq)
    site.route("/buy_bitcoin", callback=buy_bitcoin)
    site.get(admin_url, callback=admin)
    site.post(admin_url, callback=admin)
    site.get(ADMIN_LOGIN_URL, callback=login)
    site.post(ADMIN_LOGIN_URL, callback=login)
    site.post(admin_url + "logout/", callback=logout)
    site.post("/paste/create", callback=create_paste)
    site.get("/paste/<paste_id>", callback=display_paste)
    site.delete("/paste/<paste_id>", callback=delete_paste)
    site.error(404, callback=error404)
    site.get("/static/<filename:path>", callback=server_static)

    return SessionMiddleware(
        site,
        {
            "session.type": "file",
            "session.cookie_expires": 300,
            "session.data_dir": settings.SESSIONS_DIR,
            "session.auto": True,
            "session.httponly": True,
            "session.samesite": "Lax",
            "session.secure": strtobool(
                os.environ.get("ZEROBIN_SECURE_COOKIES", "false")
            ),
        },
    )


def get_app(debug=None, config_dir="", data_dir=""):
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

    if settings.PASTE_ID_LENGTH < 4:
        raise SettingsValidationError("PASTE_ID_LENGTH cannot be lower than 4")

    return settings, _build_wsgi_app()


app = _build_wsgi_app()

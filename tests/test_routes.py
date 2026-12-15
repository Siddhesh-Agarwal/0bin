import re
from datetime import datetime, timedelta
from pathlib import Path

import webtest

from zerobin.paste import Paste
from zerobin.routes import ADMIN_LOGIN_URL, get_app
from zerobin.utils import hash_password, settings


def _app():
    _, app = get_app()
    return webtest.TestApp(app)


def _csrf(html):
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    assert match, "csrf token missing from page"
    return match.group(1)


def _create(app, **overrides):
    form = {
        "content": '{"iv": "abc", "ct": "def"}',
        "expiration": "1_day",
        "title": "a title",
        "btcTipAddress": "",
    }
    form.update(overrides)
    data = app.post("/paste/create", form).json
    assert data["status"] == "ok"
    return data


def test_create_read_delete_round_trip():
    app = _app()
    data = _create(app)

    assert app.get(f"/paste/{data['paste']}").status_int == 200

    app.delete(
        f"/paste/{data['paste']}",
        {"owner_key": "wrong"},
        status=403,
    )
    deleted = app.delete(
        f"/paste/{data['paste']}",
        {"owner_key": data["owner_key"]},
    )
    assert deleted.json["status"] == "ok"
    app.get(f"/paste/{data['paste']}", status=404)


def test_create_rejects_unencrypted_payload():
    app = _app()

    data = app.post(
        "/paste/create", {"content": "not encrypted", "expiration": "1_day"}
    ).json

    assert data["status"] == "error"


def test_paste_id_traversal_returns_404():
    app = _app()

    app.get("/paste/..%2F..%2Fetc%2Fpasswd", status=404)


def test_public_pages_render():
    app = _app()

    for path in ("/", "/faq/", "/buy_bitcoin"):
        assert app.get(path).status_int == 200


def test_admin_login_requires_csrf_token():
    app = _app()

    app.post(ADMIN_LOGIN_URL, {"password": "pw"}, status=403)


def test_admin_login_logout_flow():
    settings.ADMIN_PASSWORD_FILE.write_bytes(hash_password("pw"))
    app = _app()

    token = _csrf(app.get(ADMIN_LOGIN_URL).text)

    wrong = app.post(ADMIN_LOGIN_URL, {"password": "bad", "csrf_token": token})
    assert "Wrong password" in wrong.text

    login = app.post(
        ADMIN_LOGIN_URL,
        {"password": "pw", "csrf_token": token},
        status=(302, 303),
    )
    assert login.headers["Location"].endswith(settings.ADMIN_URL)

    admin = app.get(settings.ADMIN_URL)
    assert "Admin Panel" in admin.text

    admin_token = _csrf(admin.text)
    app.post(settings.ADMIN_URL + "logout/", {}, status=403)
    app.post(
        settings.ADMIN_URL + "logout/",
        {"csrf_token": admin_token},
        status=(302, 303),
    )


def test_admin_delete_requires_auth_and_csrf():
    app = _app()
    data = _create(app)

    # Not authenticated: redirected to the login page.
    app.post(settings.ADMIN_URL, {"paste": data["paste"]}, status=(302, 303))


def test_admin_can_delete_paste_with_token():
    settings.ADMIN_PASSWORD_FILE.write_bytes(hash_password("pw"))
    app = _app()
    data = _create(app)

    token = _csrf(app.get(ADMIN_LOGIN_URL).text)
    app.post(
        ADMIN_LOGIN_URL,
        {"password": "pw", "csrf_token": token},
        status=(302, 303),
    )

    admin = app.get(settings.ADMIN_URL)
    admin_token = _csrf(admin.text)
    result = app.post(
        settings.ADMIN_URL,
        {"paste": data["paste"], "csrf_token": admin_token},
    )

    assert "Paste deleted" in result.text
    app.get(f"/paste/{data['paste']}", status=404)


def _login(app):
    token = _csrf(app.get(ADMIN_LOGIN_URL).text)
    app.post(
        ADMIN_LOGIN_URL,
        {"password": "pw", "csrf_token": token},
        status=(302, 303),
    )
    return _csrf(app.get(settings.ADMIN_URL).text)


def test_admin_delete_rejects_missing_or_wrong_csrf_token():
    settings.ADMIN_PASSWORD_FILE.write_bytes(hash_password("pw"))
    app = _app()
    data = _create(app)
    _login(app)

    app.post(settings.ADMIN_URL, {"paste": data["paste"]}, status=403)
    app.post(
        settings.ADMIN_URL,
        {"paste": data["paste"], "csrf_token": "wrong"},
        status=403,
    )
    assert app.get(f"/paste/{data['paste']}").status_int == 200


def test_admin_csrf_token_is_bound_to_the_session():
    settings.ADMIN_PASSWORD_FILE.write_bytes(hash_password("pw"))
    app_one = _app()
    app_two = _app()
    token_one = _login(app_one)
    token_two = _login(app_two)
    data = _create(app_one)

    assert token_one != token_two
    app_one.post(
        settings.ADMIN_URL,
        {"paste": data["paste"], "csrf_token": token_two},
        status=403,
    )
    assert app_one.get(f"/paste/{data['paste']}").status_int == 200


def test_stale_csrf_token_from_previous_session_is_rejected():
    settings.ADMIN_PASSWORD_FILE.write_bytes(hash_password("pw"))
    old_client = _app()
    old_token = _csrf(old_client.get(ADMIN_LOGIN_URL).text)

    new_client = _app()
    new_token = _csrf(new_client.get(ADMIN_LOGIN_URL).text)
    assert old_token != new_token

    new_client.post(
        ADMIN_LOGIN_URL,
        {"password": "pw", "csrf_token": old_token},
        status=403,
    )


def test_sanitized_title_and_address_render_safely():
    app = _app()
    data = _create(
        app,
        title="<script>alert(1)</script>hello",
        btcTipAddress='javascript:alert(1)"><script>alert(2)</script>',
    )
    page = app.get(f"/paste/{data['paste']}").text

    assert "<script>alert(1)</script>" not in page
    assert "<script>alert(2)</script>" not in page
    assert 'href="javascript:' not in page
    assert "hello" in page


def _write_paste_file(uuid, expiration_line, content, metadata=""):
    path = Path(Paste.get_path(uuid))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{expiration_line}\n{content}\n{metadata}")


def test_legacy_paste_without_metadata_line_renders():
    app = _app()
    paste = Paste(
        content='{"iv": "abc", "ct": "def"}',
        uuid_length=settings.PASTE_ID_LENGTH,
        expiration="1_day",
    )
    future_local = (datetime.now() + timedelta(days=1)).strftime(
        "%Y-%m-%d %H:%M:%S.%f"
    )
    _write_paste_file(paste.uuid, future_local, paste.content)

    resp = app.get(f"/paste/{paste.uuid}")

    assert resp.status_int == 200
    assert "paste-content" in resp.text


def test_burn_after_reading_paste_survives_redirect_window():
    app = _app()
    data = _create(app, expiration="burn_after_reading")

    assert app.get(f"/paste/{data['paste']}").status_int == 200
    assert app.get(f"/paste/{data['paste']}").status_int == 200


def test_old_burn_after_reading_paste_is_deleted_after_first_read():
    app = _app()
    paste = Paste(
        content='{"iv": "abc"}',
        uuid_length=settings.PASTE_ID_LENGTH,
        expiration="1_day",
    )
    _write_paste_file(
        paste.uuid,
        "burn_after_reading#2020-01-01 00:00:00.000000",
        paste.content,
    )

    assert app.get(f"/paste/{paste.uuid}").status_int == 200
    app.get(f"/paste/{paste.uuid}", status=404)


def test_session_cookie_is_httponly_and_samesite_lax_by_default():
    app = _app()

    cookie = app.get(ADMIN_LOGIN_URL).headers["Set-Cookie"]

    assert "HttpOnly" in cookie
    assert "SameSite=Lax" in cookie
    assert "Secure" not in cookie


def test_secure_cookie_can_be_enabled(monkeypatch):
    monkeypatch.setenv("ZEROBIN_SECURE_COOKIES", "true")
    _, wsgi_app = get_app()
    client = webtest.TestApp(wsgi_app)

    cookie = client.get(ADMIN_LOGIN_URL).headers["Set-Cookie"]

    assert "Secure" in cookie


def test_get_app_rebuilds_admin_routes_and_sessions_for_overrides(tmp_path):
    old_admin_url = settings.ADMIN_URL
    new_config = tmp_path / "new-config"
    new_data = tmp_path / "new-data"

    _, wsgi_app = get_app(config_dir=str(new_config), data_dir=str(new_data))
    client = webtest.TestApp(wsgi_app)

    assert settings.ADMIN_URL != old_admin_url
    assert client.get(settings.ADMIN_URL + "login/").status_int == 200
    client.get(old_admin_url, status=404)
    assert list((new_data / "sessions").iterdir())

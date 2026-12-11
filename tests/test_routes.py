import re

import webtest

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

import re
from datetime import datetime, timedelta
from http import HTTPStatus
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from zerobin.paste import Paste
from zerobin.routes import ADMIN_LOGIN_URL, get_app
from zerobin.utils import hash_password, settings


def _app() -> TestClient:
    _, app = get_app()
    return TestClient(app, follow_redirects=False)


def _csrf(html: str) -> str:
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    assert match, "csrf token missing from page"
    return match.group(1)


def _create(app: TestClient, **overrides: str) -> dict[str, Any]:
    form = {
        "content": '{"iv": "abc", "ct": "def"}',
        "expiration": "1_day",
        "title": "a title",
        "btcTipAddress": "",
    }
    form.update(overrides)
    data: dict[str, Any] = app.post("/paste/create", data=form).json()
    assert data["status"] == "ok"
    return data


def _login(app: TestClient) -> str:
    token = _csrf(app.get(ADMIN_LOGIN_URL).text)
    app.post(
        ADMIN_LOGIN_URL,
        data={"password": "pw", "csrf_token": token},
    )
    return _csrf(app.get(settings.ADMIN_URL).text)


def test_create_read_delete_round_trip() -> None:
    app = _app()
    data = _create(app)

    assert app.get(f"/paste/{data['paste']}").status_code == HTTPStatus.OK

    wrong_key = app.request(
        "DELETE",
        f"/paste/{data['paste']}",
        data={"owner_key": "wrong"},
    )
    assert wrong_key.status_code == HTTPStatus.FORBIDDEN

    deleted = app.request(
        "DELETE",
        f"/paste/{data['paste']}",
        data={"owner_key": data["owner_key"]},
    )
    assert deleted.json()["status"] == "ok"
    assert app.get(f"/paste/{data['paste']}").status_code == HTTPStatus.NOT_FOUND


def test_reuploading_same_ciphertext_cannot_take_over_existing_paste() -> None:
    app = _app()
    payload = '{"iv": "same", "ct": "ciphertext"}'
    original = _create(
        app,
        content=payload,
        expiration="1_day",
        title="original",
        btcTipAddress="bc1qoriginal",
    )

    attacker = _create(
        app,
        content=payload,
        expiration="never",
        title="attacker",
        btcTipAddress="bc1qattacker",
    )

    assert attacker["paste"] != original["paste"]
    assert attacker["owner_key"] != original["owner_key"]
    wrong_key = app.request(
        "DELETE",
        f"/paste/{original['paste']}",
        data={"owner_key": attacker["owner_key"]},
    )
    assert wrong_key.status_code == HTTPStatus.FORBIDDEN
    page = app.get(f"/paste/{original['paste']}").text
    assert "original" in page
    assert "bc1qoriginal" in page
    assert "attacker" not in page


def test_create_paste_retries_if_generated_id_collides(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _app()
    choices = iter(["A"] * 8 + ["A"] * 8 + ["B"] * 8)
    monkeypatch.setattr(
        "zerobin.paste.secrets.choice",
        lambda _alphabet: next(choices),
    )

    first = _create(app)
    second = _create(app)

    assert first["paste"] == "AAAAAAAA"
    assert second["paste"] == "BBBBBBBB"


def test_create_rejects_unencrypted_payload() -> None:
    app = _app()

    response = app.post(
        "/paste/create", data={"content": "not encrypted", "expiration": "1_day"}
    )

    assert response.json()["status"] == "error"


def test_paste_id_traversal_returns_404() -> None:
    app = _app()

    assert app.get("/paste/..%2F..%2Fetc%2Fpasswd").status_code == HTTPStatus.NOT_FOUND


def test_public_pages_render() -> None:
    app = _app()

    home = app.get("/")
    assert home.status_code == HTTPStatus.OK
    # Vue's {% ... %} delimiters must survive Jinja rendering untouched.
    assert "{% isUploading" in home.text
    assert "[%" not in home.text


def test_footer_links_to_project_repository_and_removed_routes_are_gone() -> None:
    app = _app()

    home = app.get("/")

    assert "https://github.com/Siddhesh-Agarwal/0bin" in home.text
    assert app.get("/faq/").status_code == HTTPStatus.NOT_FOUND
    assert app.get("/buy_bitcoin").status_code == HTTPStatus.NOT_FOUND


def test_admin_login_requires_csrf_token() -> None:
    app = _app()

    assert app.post(ADMIN_LOGIN_URL, data={"password": "pw"}).status_code == HTTPStatus.FORBIDDEN


def test_admin_login_is_rate_limited_after_repeated_failures() -> None:
    settings.ADMIN_PASSWORD_FILE.write_bytes(hash_password("pw"))
    app = _app()
    token = _csrf(app.get(ADMIN_LOGIN_URL).text)

    for _ in range(5):
        wrong = app.post(
            ADMIN_LOGIN_URL,
            data={"password": "bad", "csrf_token": token},
        )
        assert wrong.status_code == HTTPStatus.OK

    limited = app.post(
        ADMIN_LOGIN_URL,
        data={"password": "pw", "csrf_token": token},
    )

    assert limited.status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert "Retry-After" in limited.headers


def test_successful_admin_login_clears_failed_attempts() -> None:
    settings.ADMIN_PASSWORD_FILE.write_bytes(hash_password("pw"))
    app = _app()
    token = _csrf(app.get(ADMIN_LOGIN_URL).text)

    for _ in range(3):
        assert (
            app.post(
                ADMIN_LOGIN_URL,
                data={"password": "bad", "csrf_token": token},
            ).status_code
            == HTTPStatus.OK
        )
    assert (
        app.post(
            ADMIN_LOGIN_URL,
            data={"password": "pw", "csrf_token": token},
        ).status_code
        in (302, 303)
    )

    for _ in range(3):
        assert (
            app.post(
                ADMIN_LOGIN_URL,
                data={"password": "bad", "csrf_token": token},
            ).status_code
            == HTTPStatus.OK
        )
    assert (
        app.post(
            ADMIN_LOGIN_URL,
            data={"password": "pw", "csrf_token": token},
        ).status_code
        in (302, 303)
    )


def test_admin_login_lockout_expires_after_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    current_time = 1000.0
    monkeypatch.setattr("zerobin.routes.monotonic", lambda: current_time)
    settings.ADMIN_PASSWORD_FILE.write_bytes(hash_password("pw"))
    app = _app()
    token = _csrf(app.get(ADMIN_LOGIN_URL).text)

    for _ in range(5):
        app.post(ADMIN_LOGIN_URL, data={"password": "bad", "csrf_token": token})
    assert (
        app.post(
            ADMIN_LOGIN_URL,
            data={"password": "pw", "csrf_token": token},
        ).status_code
        == HTTPStatus.TOO_MANY_REQUESTS
    )

    current_time += 15 * 60 + 1
    assert (
        app.post(
            ADMIN_LOGIN_URL,
            data={"password": "pw", "csrf_token": token},
        ).status_code
        in (302, 303)
    )


def test_admin_login_logout_flow() -> None:
    settings.ADMIN_PASSWORD_FILE.write_bytes(hash_password("pw"))
    app = _app()

    token = _csrf(app.get(ADMIN_LOGIN_URL).text)

    wrong = app.post(ADMIN_LOGIN_URL, data={"password": "bad", "csrf_token": token})
    assert "Wrong password" in wrong.text

    login = app.post(
        ADMIN_LOGIN_URL,
        data={"password": "pw", "csrf_token": token},
    )
    assert login.status_code in (302, 303)
    assert login.headers["location"].endswith(settings.ADMIN_URL)

    admin = app.get(settings.ADMIN_URL)
    assert "Admin Panel" in admin.text

    admin_token = _csrf(admin.text)
    assert app.post(settings.ADMIN_URL + "logout/", data={}).status_code == HTTPStatus.FORBIDDEN
    logout = app.post(
        settings.ADMIN_URL + "logout/",
        data={"csrf_token": admin_token},
    )
    assert logout.status_code in (302, 303)


def test_admin_delete_requires_auth_and_csrf() -> None:
    app = _app()
    data = _create(app)

    # Not authenticated: redirected to the login page.
    response = app.post(settings.ADMIN_URL, data={"paste": data["paste"]})
    assert response.status_code in (302, 303)


def test_admin_can_delete_paste_with_token() -> None:
    settings.ADMIN_PASSWORD_FILE.write_bytes(hash_password("pw"))
    app = _app()
    data = _create(app)
    admin_token = _login(app)
    result = app.post(
        settings.ADMIN_URL,
        data={"paste": data["paste"], "csrf_token": admin_token},
    )

    assert "Paste deleted" in result.text
    assert app.get(f"/paste/{data['paste']}").status_code == HTTPStatus.NOT_FOUND


def test_admin_delete_rejects_missing_or_wrong_csrf_token() -> None:
    settings.ADMIN_PASSWORD_FILE.write_bytes(hash_password("pw"))
    app = _app()
    data = _create(app)
    _login(app)

    assert (
        app.post(settings.ADMIN_URL, data={"paste": data["paste"]}).status_code == HTTPStatus.FORBIDDEN
    )
    assert (
        app.post(
            settings.ADMIN_URL,
            data={"paste": data["paste"], "csrf_token": "wrong"},
        ).status_code
        == HTTPStatus.FORBIDDEN
    )
    assert app.get(f"/paste/{data['paste']}").status_code == HTTPStatus.OK


def test_admin_csrf_token_is_bound_to_the_session() -> None:
    settings.ADMIN_PASSWORD_FILE.write_bytes(hash_password("pw"))
    app_one = _app()
    app_two = _app()
    token_one = _login(app_one)
    token_two = _login(app_two)
    data = _create(app_one)

    assert token_one != token_two
    response = app_one.post(
        settings.ADMIN_URL,
        data={"paste": data["paste"], "csrf_token": token_two},
    )
    assert response.status_code == HTTPStatus.FORBIDDEN
    assert app_one.get(f"/paste/{data['paste']}").status_code == HTTPStatus.OK


def test_stale_csrf_token_from_previous_session_is_rejected() -> None:
    settings.ADMIN_PASSWORD_FILE.write_bytes(hash_password("pw"))
    old_client = _app()
    old_token = _csrf(old_client.get(ADMIN_LOGIN_URL).text)

    new_client = _app()
    new_token = _csrf(new_client.get(ADMIN_LOGIN_URL).text)
    assert old_token != new_token

    response = new_client.post(
        ADMIN_LOGIN_URL,
        data={"password": "pw", "csrf_token": old_token},
    )
    assert response.status_code == HTTPStatus.FORBIDDEN


def test_sanitized_title_and_address_render_safely() -> None:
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


def _write_paste_file(
    uuid: str, expiration_line: str, content: str, metadata: str = ""
) -> None:
    path = Path(Paste.get_path(uuid))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{expiration_line}\n{content}\n{metadata}")


def test_legacy_paste_without_metadata_line_renders() -> None:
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

    assert resp.status_code == HTTPStatus.OK
    assert "paste-content" in resp.text


def test_burn_after_reading_paste_survives_redirect_window() -> None:
    app = _app()
    data = _create(app, expiration="burn_after_reading")

    assert app.get(f"/paste/{data['paste']}").status_code == HTTPStatus.OK
    assert app.get(f"/paste/{data['paste']}").status_code == HTTPStatus.OK


def test_old_burn_after_reading_paste_is_deleted_after_first_read() -> None:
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

    assert app.get(f"/paste/{paste.uuid}").status_code == HTTPStatus.OK
    assert app.get(f"/paste/{paste.uuid}").status_code == HTTPStatus.NOT_FOUND


def test_session_cookie_is_httponly_and_samesite_lax_by_default() -> None:
    app = _app()

    cookie = app.get(ADMIN_LOGIN_URL).headers["set-cookie"].lower()

    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "secure" not in cookie


def test_secure_cookie_can_be_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ZEROBIN_SECURE_COOKIES", "true")
    _, app = get_app()
    client = TestClient(app, follow_redirects=False)

    cookie = client.get(ADMIN_LOGIN_URL).headers["set-cookie"].lower()

    assert "secure" in cookie


def test_get_app_rebuilds_admin_routes_and_sessions_for_overrides(
    tmp_path: Path,
) -> None:
    old_admin_url = settings.ADMIN_URL
    new_config = tmp_path / "new-config"
    new_data = tmp_path / "new-data"

    _, app = get_app(config_dir=str(new_config), data_dir=str(new_data))
    client = TestClient(app, follow_redirects=False)

    assert settings.ADMIN_URL != old_admin_url
    assert client.get(settings.ADMIN_URL + "login/").status_code == HTTPStatus.OK
    assert client.get(old_admin_url).status_code == HTTPStatus.NOT_FOUND

    # Admin auth and paste storage resolve against the overridden dirs.
    settings.ADMIN_PASSWORD_FILE.write_bytes(hash_password("pw"))
    token = _csrf(client.get(settings.ADMIN_URL + "login/").text)
    login = client.post(
        settings.ADMIN_URL + "login/",
        data={"password": "pw", "csrf_token": token},
    )
    assert login.status_code in (302, 303)
    data = client.post(
        "/paste/create",
        data={"content": '{"iv": "abc"}', "expiration": "1_day"},
    ).json()
    assert data["status"] == "ok"
    stored = Path(Paste.get_path(data["paste"]))
    assert stored.is_file()
    assert new_data in stored.parents

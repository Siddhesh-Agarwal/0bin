import datetime as dt
import os
from pathlib import Path

import pytest
from fastapi import FastAPI
from typer.testing import CliRunner, Result

import zerobin
from zerobin.cli import app
from zerobin.paste import Paste
from zerobin.utils import check_password, ensure_app_context, settings

runner = CliRunner()
EXIT_USAGE_ERROR = 2


def _make_paste(
    *,
    content: str = '{"iv": "abc", "ct": "def"}',
    expiration: str | dt.datetime = "1_day",
) -> Paste:
    return Paste(
        content=content,
        uuid_length=settings.PASTE_ID_LENGTH,
        expiration=expiration,
        title="",
        btc_tip_address="",
    )


def _invoke_runserver(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    args: list[str] | None = None,
) -> tuple[Result, list[tuple[tuple[object, ...], dict[str, object]]]]:
    calls: list[tuple[tuple[object, ...], dict[str, object]]] = []

    def fake_run(*call_args: object, **call_kwargs: object) -> None:
        calls.append((call_args, call_kwargs))

    monkeypatch.setattr("zerobin.cli.uvicorn.run", fake_run)
    argv = [
        "runserver",
        "--config-dir",
        str(tmp_path / "config"),
        "--data-dir",
        str(tmp_path / "data"),
        *(args or []),
    ]
    result = runner.invoke(app, argv)
    return result, calls


def test_no_arguments_shows_help_instead_of_starting_server(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_if_called(*args: object, **kwargs: object) -> None:
        raise AssertionError("uvicorn.run should not be called")

    monkeypatch.setattr("zerobin.cli.uvicorn.run", fail_if_called)
    result = runner.invoke(app, [])

    assert result.exit_code != 0
    assert "Usage:" in result.output
    for command in (
        "runserver",
        "delete-paste",
        "infos",
        "set-admin-password",
        "clean-expired-pastes",
    ):
        assert command in result.output


def test_root_version_flag() -> None:
    result = runner.invoke(app, ["--version"])

    assert result.exit_code == 0
    assert result.output.strip() == f"0bin V{zerobin.__version__}"


def test_unknown_command_is_rejected() -> None:
    result = runner.invoke(app, ["not-a-command"])

    assert result.exit_code == EXIT_USAGE_ERROR
    assert "No such command" in result.output


def test_runserver_defaults_to_configured_host_and_port(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.delenv("ZEROBIN_HOST", raising=False)
    monkeypatch.delenv("ZEROBIN_PORT", raising=False)
    result, calls = _invoke_runserver(monkeypatch, tmp_path)

    assert result.exit_code == 0
    assert len(calls) == 1
    call_args, call_kwargs = calls[0]
    assert isinstance(call_args[0], FastAPI)
    assert call_kwargs == {"host": "127.0.0.1", "port": 3255}


def test_runserver_uses_environment_host_and_port(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("ZEROBIN_HOST", "192.0.2.10")
    monkeypatch.setenv("ZEROBIN_PORT", "4567")
    result, calls = _invoke_runserver(
        monkeypatch,
        tmp_path,
        ["--host", "0.0.0.0", "--port", "8080"],
    )

    assert result.exit_code == 0
    _, call_kwargs = calls[0]
    assert call_kwargs == {"host": "0.0.0.0", "port": 8080}

    result, calls = _invoke_runserver(monkeypatch, tmp_path)
    assert result.exit_code == 0
    _, call_kwargs = calls[0]
    assert call_kwargs == {"host": "192.0.2.10", "port": 4567}


def test_runserver_rejects_invalid_port_and_server(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    result, calls = _invoke_runserver(
        monkeypatch,
        tmp_path,
        ["--port", "70000"],
    )
    assert result.exit_code == EXIT_USAGE_ERROR
    assert calls == []

    result, calls = _invoke_runserver(
        monkeypatch,
        tmp_path,
        ["--port", "-1"],
    )
    assert result.exit_code == EXIT_USAGE_ERROR
    assert calls == []

    result, calls = _invoke_runserver(
        monkeypatch,
        tmp_path,
        ["--server", "gunicorn"],
    )
    assert result.exit_code == EXIT_USAGE_ERROR
    assert calls == []


@pytest.mark.parametrize("port", [0, 65535])
def test_runserver_accepts_port_boundaries(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    port: int,
) -> None:
    result, calls = _invoke_runserver(
        monkeypatch,
        tmp_path,
        ["--port", str(port)],
    )

    assert result.exit_code == 0
    _, call_kwargs = calls[0]
    assert call_kwargs["port"] == port


def test_runserver_reports_configuration_errors(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("ZEROBIN_PASTE_ID_LENGTH", "1")
    result, calls = _invoke_runserver(monkeypatch, tmp_path)

    assert result.exit_code == 1
    assert "Configuration error" in result.output
    assert calls == []


def test_runserver_reports_invalid_environment_port(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("ZEROBIN_PORT", "not-a-port")
    monkeypatch.delenv("ZEROBIN_HOST", raising=False)
    result, calls = _invoke_runserver(monkeypatch, tmp_path)

    assert result.exit_code == 1
    assert "Configuration error" in result.output
    assert calls == []


def test_runserver_rejects_out_of_range_environment_port(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("ZEROBIN_PORT", "70000")
    monkeypatch.delenv("ZEROBIN_HOST", raising=False)
    result, calls = _invoke_runserver(monkeypatch, tmp_path)

    assert result.exit_code == 1
    assert "Configuration error" in result.output
    assert calls == []


def test_runserver_debug_enables_reload_and_propagates_environment(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    config_dir = tmp_path / "config"
    data_dir = tmp_path / "data"
    monkeypatch.delenv("ZEROBIN_CONFIG_DIR", raising=False)
    monkeypatch.delenv("ZEROBIN_DATA_DIR", raising=False)
    monkeypatch.delenv("ZEROBIN_DEBUG", raising=False)
    result, calls = _invoke_runserver(
        monkeypatch,
        tmp_path,
        ["--debug", "--host", "0.0.0.0", "--port", "8080"],
    )

    assert result.exit_code == 0
    assert len(calls) == 1
    call_args, call_kwargs = calls[0]
    assert call_args == ("zerobin.asgi:app",)
    assert call_kwargs == {
        "host": "0.0.0.0",
        "port": 8080,
        "reload": True,
    }
    assert Path(os.environ["ZEROBIN_CONFIG_DIR"]) == config_dir
    assert Path(os.environ["ZEROBIN_DATA_DIR"]) == data_dir
    assert os.environ["ZEROBIN_DEBUG"] == "true"
    assert "Admin URL for dev:" in result.output


def test_runserver_debug_default_comes_from_environment_and_no_debug_overrides(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("ZEROBIN_DEBUG", "true")
    monkeypatch.delenv("ZEROBIN_CONFIG_DIR", raising=False)
    monkeypatch.delenv("ZEROBIN_DATA_DIR", raising=False)
    result, calls = _invoke_runserver(monkeypatch, tmp_path)

    assert result.exit_code == 0
    assert calls[0][0] == ("zerobin.asgi:app",)
    assert calls[0][1]["reload"] is True

    result, calls = _invoke_runserver(monkeypatch, tmp_path, ["--no-debug"])
    assert result.exit_code == 0
    assert isinstance(calls[0][0][0], FastAPI)
    assert "reload" not in calls[0][1]


def test_delete_paste_accepts_ids_and_urls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paste_by_id = _make_paste(content="paste-by-id")
    paste_by_id.save()
    paste_by_url = _make_paste(content="paste-by-url")
    paste_by_url.save()

    url = f"https://example.com/paste/{paste_by_url.uuid}#decryption-key"
    result = runner.invoke(
        app,
        ["delete-paste", paste_by_id.uuid, url],
    )

    assert result.exit_code == 0
    assert f"Paste {paste_by_id.uuid} is removed" in result.output
    assert f"Paste {paste_by_url.uuid} is removed" in result.output
    assert not Path(Paste.get_path(paste_by_id.uuid)).exists()
    assert not Path(Paste.get_path(paste_by_url.uuid)).exists()


def test_delete_paste_quiet_suppresses_output() -> None:
    paste = _make_paste()
    paste.save()

    result = runner.invoke(app, ["delete-paste", "--quiet", paste.uuid])

    assert result.exit_code == 0
    assert result.output == ""
    assert not Path(Paste.get_path(paste.uuid)).exists()


def test_delete_paste_reports_missing_paste() -> None:
    result = runner.invoke(app, ["delete-paste", "abcd"])

    assert result.exit_code == 0
    assert "Paste abcd doesn't exist" in result.output


def test_delete_paste_requires_at_least_one_paste() -> None:
    result = runner.invoke(app, ["delete-paste"])

    assert result.exit_code == EXIT_USAGE_ERROR


def test_delete_paste_uses_configured_data_dir(tmp_path: Path) -> None:
    data_dir = tmp_path / "custom-data"
    ensure_app_context(data_dir=data_dir)
    paste = _make_paste()
    paste.save()
    paste_path = Path(Paste.get_path(paste.uuid))

    result = runner.invoke(
        app,
        ["delete-paste", "--data-dir", str(data_dir), paste.uuid],
    )

    assert result.exit_code == 0
    assert not paste_path.exists()


def test_empty_directory_options_fall_back_to_environment() -> None:
    result = runner.invoke(
        app,
        ["infos", "--config-dir", "", "--data-dir", ""],
    )

    assert result.exit_code == 0
    assert (
        f"Data dir (pastes and counter): {Path(os.environ['ZEROBIN_DATA_DIR'])}"
        in result.output
    )
    assert (
        "Config dir (config file, secret key, admin password and custom views): "
        f"{Path(os.environ['ZEROBIN_CONFIG_DIR'])}"
    ) in result.output


def test_infos_prints_paths_and_admin_url(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    data_dir = tmp_path / "data"
    result = runner.invoke(
        app,
        [
            "infos",
            "--config-dir",
            str(config_dir),
            "--data-dir",
            str(data_dir),
        ],
    )

    assert result.exit_code == 0
    assert f"Zerobin version: {zerobin.__version__}" in result.output
    assert "Admin URL (to moderate pastes): /admin/" in result.output
    assert f"Data dir (pastes and counter): {data_dir}" in result.output
    assert f"Config dir (config file, secret key, admin password and custom views): {config_dir}" in result.output
    assert "Static files dir" in result.output


def test_set_admin_password_prompts_hidden_with_confirmation(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    data_dir = tmp_path / "data"
    result = runner.invoke(
        app,
        [
            "set-admin-password",
            "--config-dir",
            str(config_dir),
            "--data-dir",
            str(data_dir),
        ],
        input="s3cret-value\ns3cret-value\n",
    )

    assert result.exit_code == 0
    assert "s3cret-value" not in result.output
    assert (config_dir / "admin_password").exists()
    assert check_password("s3cret-value") is True
    assert check_password("wrong") is False


def test_set_admin_password_rejects_empty_password(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    result = runner.invoke(
        app,
        ["set-admin-password", "--config-dir", str(config_dir)],
        input="   \n   \n",
    )

    assert result.exit_code != 0
    assert not (config_dir / "admin_password").exists()


def test_set_admin_password_aborted_prompt_writes_nothing(tmp_path: Path) -> None:
    config_dir = tmp_path / "config"
    result = runner.invoke(
        app,
        ["set-admin-password", "--config-dir", str(config_dir)],
        input="first\nsecond\n",
    )

    assert result.exit_code != 0
    assert not (config_dir / "admin_password").exists()


def test_set_admin_password_rejects_positional_argument() -> None:
    result = runner.invoke(app, ["set-admin-password", "hunter2"])

    assert result.exit_code == EXIT_USAGE_ERROR


def _setup_cleanup_data(tmp_path: Path) -> tuple[Path, Path, Paste, Paste]:
    config_dir = tmp_path / "config"
    data_dir = tmp_path / "data"
    ensure_app_context(config_dir=config_dir, data_dir=data_dir)
    expired = _make_paste(
        content="expired-paste",
        expiration=dt.datetime.now(dt.UTC) - dt.timedelta(days=1),
    )
    expired.save()
    live = _make_paste(content="live-paste", expiration="1_day")
    live.save()
    return config_dir, data_dir, expired, live


def test_clean_expired_pastes_dry_run_changes_nothing(tmp_path: Path) -> None:
    config_dir, data_dir, expired, live = _setup_cleanup_data(tmp_path)
    empty_dir = settings.PASTE_FILES_ROOT / "aa" / "bb"
    empty_dir.mkdir(parents=True)

    result = runner.invoke(
        app,
        [
            "clean-expired-pastes",
            "--dry-run",
            "--verbose",
            "--config-dir",
            str(config_dir),
            "--data-dir",
            str(data_dir),
        ],
    )

    assert result.exit_code == 0
    assert "has expired" in result.output
    assert "1 pastes would have been deleted" in result.output
    assert "2 directories would have been deleted" in result.output
    assert Path(Paste.get_path(expired.uuid)).exists()
    assert Path(Paste.get_path(live.uuid)).exists()
    assert empty_dir.exists()


def test_clean_expired_pastes_deletes_expired_and_nested_empty_dirs(
    tmp_path: Path,
) -> None:
    config_dir, data_dir, expired, live = _setup_cleanup_data(tmp_path)
    empty_dir = settings.PASTE_FILES_ROOT / "aa" / "bb"
    empty_dir.mkdir(parents=True)
    paste_root = settings.PASTE_FILES_ROOT
    sessions_dir = settings.SESSIONS_DIR

    result = runner.invoke(
        app,
        [
            "clean-expired-pastes",
            "--config-dir",
            str(config_dir),
            "--data-dir",
            str(data_dir),
        ],
    )

    assert result.exit_code == 0
    assert "1 pastes deleted" in result.output
    assert "directories deleted" in result.output
    assert not Path(Paste.get_path(expired.uuid)).exists()
    assert Path(Paste.get_path(live.uuid)).exists()
    assert not empty_dir.exists()
    assert not (paste_root / "aa").exists()
    assert paste_root.exists()
    assert sessions_dir.exists()
    assert data_dir.exists()


import pytest

from zerobin.cli import build_parser, main


def test_no_arguments_dispatches_to_runserver(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, object] = {}

    def fake_runserver(**kwargs: object) -> None:
        seen.update(kwargs)

    monkeypatch.setattr("zerobin.cli.runserver", fake_runserver)
    main([])

    assert seen["host"] == ""
    assert seen["server"] == "uvicorn"


def test_runserver_flags_are_preserved() -> None:
    args = build_parser().parse_args(
        [
            "runserver",
            "--host",
            "0.0.0.0",
            "--port",
            "8080",
            "--config-dir",
            "/cfg",
            "--data-dir",
            "/data",
            "--debug",
            "true",
            "--server",
            "uvicorn",
        ]
    )

    assert args.host == "0.0.0.0"
    assert args.port == "8080"
    assert args.config_dir == "/cfg"
    assert args.data_dir == "/data"
    assert args.debug == "true"
    assert args.server == "uvicorn"


def test_runserver_defaults() -> None:
    args = build_parser().parse_args(["runserver"])

    assert args.host == ""
    assert args.port == ""
    assert args.debug is None
    assert args.server == "uvicorn"
    assert args.version is False


def test_version_flag_is_available() -> None:
    args = build_parser().parse_args(["runserver", "--version"])
    assert args.version is True


def test_delete_paste_accepts_multiple_ids_and_quiet() -> None:
    args = build_parser().parse_args(["delete-paste", "--quiet", "abc", "def"])

    assert args.pastes == ["abc", "def"]
    assert args.quiet is True


def test_clean_expired_pastes_flags() -> None:
    args = build_parser().parse_args(
        ["clean-expired-pastes", "--dry-run", "--verbose", "--data-dir", "/d"]
    )

    assert args.dry_run is True
    assert args.verbose is True
    assert args.data_dir == "/d"


def test_set_admin_password_positional() -> None:
    args = build_parser().parse_args(["set-admin-password", "hunter2"])
    assert args.password == "hunter2"


def test_unknown_subcommand_defaults_to_runserver(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, object] = {}

    monkeypatch.setattr("zerobin.cli.runserver", lambda **kw: seen.update(kw))
    main(["--host", "1.2.3.4"])

    assert seen["host"] == "1.2.3.4"


@pytest.mark.parametrize(
    "argv",
    [["infos"], ["runserver"], ["delete-paste", "x"], ["clean-expired-pastes"]],
)
def test_subcommands_parse(argv: list[str]) -> None:
    assert build_parser().parse_args(argv).command is not None

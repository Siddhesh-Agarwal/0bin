import datetime as dt
import hashlib
from pathlib import Path

import pytest

from zerobin.paste import Paste
from zerobin.utils import settings


def _make_paste(
    content: str = '{"iv": "abc", "ct": "def"}',
    *,
    expiration: str | dt.datetime | None = None,
    title: str = "",
    btc_tip_address: str = "",
) -> Paste:
    return Paste(
        content=content,
        uuid_length=settings.PASTE_ID_LENGTH,
        expiration=expiration,
        title=title,
        btc_tip_address=btc_tip_address,
    )


def test_save_and_load_round_trip() -> None:
    paste = _make_paste(expiration="1_day", title="hello", btc_tip_address="bc1qxyz")
    paste.save()

    loaded = Paste.load(paste.uuid)

    assert loaded.content == paste.content
    assert loaded.title == "hello"
    assert loaded.btc_tip_address == "bc1qxyz"
    assert loaded.expiration == paste.expiration


def test_owner_key_round_trips_through_save_and_load() -> None:
    paste = _make_paste(expiration="1_day")
    paste.save()

    loaded = Paste.load(paste.uuid)

    assert loaded.owner_key == paste.owner_key


def test_legacy_paste_without_stored_owner_key_keeps_derived_key() -> None:
    paste = _make_paste(expiration="1_day")
    path = Path(Paste.get_path(paste.uuid))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{paste.expiration}\n{paste.content}\n{{}}\n")

    loaded = Paste.load(paste.uuid)

    expected = hashlib.sha256(
        (settings.SECRET_KEY + paste.uuid).encode("ascii")
    ).hexdigest()
    assert loaded.owner_key == expected


def test_save_refuses_to_overwrite_existing_paste() -> None:
    paste = _make_paste()
    path = Path(Paste.get_path(paste.uuid))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("existing\n")

    with pytest.raises(FileExistsError):
        paste.save()

    assert path.read_text() == "existing\n"


def test_title_and_address_are_stripped_of_html() -> None:
    paste = _make_paste(
        title="<script>alert(1)</script>safe",
        btc_tip_address="<b>bc1q</b>",
    )

    # nh3 drops tag markup and dangerous script bodies, keeps safe text.
    assert paste.title == "safe"
    assert paste.btc_tip_address == "bc1q"


@pytest.mark.parametrize(
    "bad_id",
    ["../etc/passwd", "a/b", "..", "abc", "", "x" * 65, "abc.def", "abcd\n"],
)
def test_get_path_rejects_unsafe_ids(bad_id: str) -> None:
    with pytest.raises(ValueError):
        Paste.get_path(bad_id)


def test_get_path_accepts_generated_ids() -> None:
    paste = _make_paste()
    assert Paste.get_path(paste.uuid).endswith(paste.uuid)


def test_legacy_naive_local_timestamp_is_interpreted_as_local_time() -> None:
    paste = _make_paste()
    paste_path = Path(Paste.get_path(paste.uuid))
    paste_path.parent.mkdir(parents=True, exist_ok=True)
    legacy_stamp = "2020-01-01 00:00:00.000000"
    paste_path.write_text(f"{legacy_stamp}\n{paste.content}\n{{}}\n")

    loaded = Paste.load(paste.uuid)

    assert loaded.expiration.tzinfo is not None
    assert loaded.expiration.astimezone(
        dt.UTC
    ).timestamp() == pytest.approx(
        dt.datetime(2020, 1, 1).astimezone().astimezone(dt.UTC).timestamp()
    )


def test_burn_after_reading_keeps_the_creation_stamp() -> None:
    paste = _make_paste(expiration="burn_after_reading")
    paste.save()

    loaded = Paste.load(paste.uuid)

    assert loaded.expiration.startswith("burn_after_reading#")
    assert loaded.has_expired is False


def test_expired_paste_reports_expiry() -> None:
    paste = _make_paste()
    paste.expiration = dt.datetime.now(dt.UTC) - dt.timedelta(seconds=1)
    paste.save()

    assert Paste.load(paste.uuid).has_expired is True


def test_counter_increments_under_lock() -> None:
    _make_paste().increment_counter()
    _make_paste().increment_counter()

    assert Paste.get_pastes_count() == "2"

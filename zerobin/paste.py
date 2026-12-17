import hashlib
import json
import os
import re
import secrets
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar, Self

import nh3
from filelock import FileLock

from zerobin.utils import settings

PASTE_ID_RE = re.compile(r"[A-Za-z0-9+_-]{4,64}")
PASTE_ID_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+_-"
MAX_GENERATED_PASTE_ID_LENGTH = 27

SECONDS_PER_MINUTE = 60
SECONDS_PER_HOUR = 60 * SECONDS_PER_MINUTE
SECONDS_PER_DAY = 24 * SECONDS_PER_HOUR


class Paste:
    """
        A paste object to deal with the file opening/parsing/saving and the
        calculation of the expiration date.
    """

    DIR_CACHE: ClassVar[set[str | tuple[str, str]]] = set()

    DURATIONS: ClassVar[dict[str, int]] = {
        "1_day": 24 * 3600,
        "1_month": 30 * 24 * 3600,
        "never": 365 * 24 * 3600 * 100,
    }

    def __init__(  # noqa: PLR0913, PLR0917
        self,
        uuid: str | None = None,
        uuid_length: int | None = None,
        content: str | None = None,
        expiration: str | datetime | None = None,
        title: str = "",
        btc_tip_address: str = "",
        owner_key: str | None = None,
    ) -> None:

        self.content: str = content or ""
        self.expiration: str | datetime | None = self.get_expiration(expiration)
        self.title: str = nh3.clean(title, tags=set())[:60]
        self.btc_tip_address: str = nh3.clean(btc_tip_address, tags=set())[:50]

        generated_uuid = not uuid
        if generated_uuid:
            # Use an unguessable server-generated id so uploading the same
            # ciphertext cannot target an existing paste.
            length = min(
                uuid_length or MAX_GENERATED_PASTE_ID_LENGTH,
                MAX_GENERATED_PASTE_ID_LENGTH,
            )
            uuid = "".join(secrets.choice(PASTE_ID_ALPHABET) for _ in range(length))
        assert uuid is not None
        self.uuid: str = uuid

        if owner_key is None:
            if generated_uuid:
                owner_key = secrets.token_hex(32)
            else:
                # Legacy pastes did not store an owner key; keep deriving the
                # old value so their existing owners can still delete them.
                owner_key = self._legacy_owner_key(uuid)
        self._owner_key = owner_key

    def get_expiration(
        self, expiration: str | datetime | None
    ) -> datetime | str | None:
        """
            Return a date at which the Paste will expire
            or if it should be destroyed after first reading.

            Do not modify the value if it's already a date object or
            if it's burn_after_reading
        """

        if isinstance(expiration, str) and expiration in self.DURATIONS:
            return datetime.now(UTC) + timedelta(
                seconds=self.DURATIONS[expiration]
            )
        return expiration

    @classmethod
    def build_path(cls, *dirs: str) -> str:
        """
            Generic static content path builder. Return a path to
            a location in the static content file dir.
        """
        return os.path.join(settings.PASTE_FILES_ROOT, *dirs)

    @classmethod
    def get_path(cls, uuid: str) -> str:
        """
            Return the file path of a paste given uuid.

            Reject anything that is not a plain paste id so a crafted id can
            never walk outside the paste directory.
        """
        if not isinstance(uuid, str) or not PASTE_ID_RE.fullmatch(uuid):
            raise ValueError(f"Invalid paste id: {uuid!r}")
        return cls.build_path(uuid[:2], uuid[2:4], uuid)

    @property
    def path(self) -> str:
        """
            Return the file path for this path. Use get_path().
        """
        return self.get_path(self.uuid)

    @staticmethod
    def _legacy_owner_key(uuid: str) -> str:
        payload = (settings.SECRET_KEY + uuid).encode("ascii")
        return hashlib.sha256(payload).hexdigest()

    @property
    def owner_key(self) -> str:
        """
            Return a key that gives you admin rights on this paste
        """
        return self._owner_key

    @staticmethod
    def parse_expiration(value: str) -> datetime:
        """
            Parse a stored expiration timestamp.

            New pastes store an ISO 8601 value with a UTC offset. Pastes
            written before the UTC migration store a naive value in the
            server's local time, which is what we assume for those.
        """
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            parsed = parsed.astimezone()
        return parsed

    @classmethod
    def load_from_file(cls, path: str | os.PathLike[str]) -> "Paste":
        """
            Return an instance of the paste object with the content of the
            given file.
        """
        try:
            with open(path) as paste:
                uuid = os.path.basename(path)
                stored_expiration = next(paste).strip()
                content = next(paste).strip()
                try:
                    metadata: dict[str, Any] = json.loads(next(paste).strip())
                except (StopIteration, json.decoder.JSONDecodeError):
                    metadata = {}
                expiration: str | datetime
                if "burn_after_reading" not in stored_expiration:
                    expiration = cls.parse_expiration(stored_expiration)
                else:
                    expiration = stored_expiration

        except StopIteration:
            raise TypeError(f"File {path} is malformed")
        except OSError:
            raise ValueError(f"Can not open paste from file {path}")

        stored_owner_key = metadata.get("owner_key")
        return Paste(
            uuid=uuid,
            expiration=expiration,
            content=content,
            title=" ".join(metadata.get("title", "").split()),
            btc_tip_address=" ".join(metadata.get("btc_tip_address", "").split()),
            owner_key=(
                stored_owner_key
                if isinstance(stored_owner_key, str) and stored_owner_key
                else None
            ),
        )

    @classmethod
    def load(cls, uuid: str) -> "Paste":
        """
            Return an instance of the paste object with the content of the
            file matching this uuid. Use load_from_file() and get_path()
        """
        return cls.load_from_file(cls.get_path(uuid))

    def increment_counter(self) -> None:
        """
            Increment pastes counter.

            It uses a lock file to prevent multi access to the file.
        """
        path = settings.PASTE_FILES_ROOT
        counter_file = os.path.join(path, "counter")

        with FileLock(counter_file + ".lock"):
            # Read the value from the counter
            try:
                with open(counter_file) as fcounter:
                    counter_value = int(fcounter.read(50)) + 1
            except (ValueError, OSError):
                counter_value = 1

            # write new value to counter
            with open(counter_file, "w") as fcounter:
                fcounter.write(str(counter_value))

    def save(self) -> Self:
        """
            Save the content of this paste to a file.
        """
        head, tail = self.uuid[:2], self.uuid[2:4]

        # the static files are saved in project_dir/static/xx/yy/uuid
        # xx and yy are generated from the uuid (see get_path())
        # we need to check if they are created before writting
        # but since we want to prevent too many writes, we create
        # an in memory cache that will hold the result of this check for
        # each worker. If the dir is not in cache, we check the FS, and
        # if the dir is not in there, we create the dir
        if head not in self.DIR_CACHE:

            self.DIR_CACHE.add(head)

            if not os.path.isdir(self.build_path(head)):
                os.makedirs(self.build_path(head, tail))
                self.DIR_CACHE.add((head, tail))

        if (head, tail) not in self.DIR_CACHE:
            path = self.build_path(head, tail)
            self.DIR_CACHE.add((head, tail))
            if not os.path.isdir(path):
                os.mkdir(path)

        # add a timestamp to burn after reading to allow
        # a quick period of time where you can redirect to the page without
        # deleting the paste
        if "burn_after_reading" == self.expiration:
            expiration = f"{self.expiration}#{datetime.now(UTC)}"
        else:
            expiration = str(self.expiration)

        # write the paste without ever overwriting an existing file
        metadata: dict[str, str] = {"owner_key": self._owner_key}
        if self.title:
            metadata["title"] = self.title
        if self.btc_tip_address:
            metadata["btc_tip_address"] = self.btc_tip_address
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(expiration + "\n")
            f.write(self.content + "\n")
            f.write(json.dumps(metadata) + "\n")

        return self

    @classmethod
    def get_pastes_count(cls) -> str:
        """
            Return the number of created pastes.
            (must have option DISPLAY_COUNTER enabled for the pastes to be
             be counted)
        """
        counter_file = os.path.join(settings.PASTE_FILES_ROOT, "counter")
        try:
            count = int(open(counter_file).read(50))
        except OSError:
            count = 0
        return f"{count:,}"

    @property
    def humanized_expiration(self) -> str | None:
        """
            Return the expiration date in a human friendly format.

            In 3 minutes, or in 3 days or the 23/01/2102
        """
        try:
            expiration = self.expiration - datetime.now(UTC)
            # in_seconds doesn't exist in python 2.6
            expiration = expiration.days * 24 * 60 * 60 + expiration.seconds

        except TypeError:
            return None

        if expiration < SECONDS_PER_MINUTE:
            return f"in {expiration} s"

        if expiration < SECONDS_PER_HOUR:
            return f"in {int(expiration / SECONDS_PER_MINUTE)} m"

        if expiration < SECONDS_PER_DAY:
            return f"in {int(expiration / SECONDS_PER_HOUR)} h"

        if expiration < SECONDS_PER_DAY * 10:
            return f"in {int(expiration / SECONDS_PER_DAY)} days(s)"

        return f"the {self.expiration.strftime('%m/%d/%Y')}"

    def delete(self) -> None:
        """
            Delete the paste file.
        """
        os.remove(self.path)

    @classmethod
    def iter_all(
        cls, on_error: Callable[[Exception], object] = lambda e: e
    ) -> Iterator["Paste"]:
        for p in settings.PASTE_FILES_ROOT.rglob("*"):
            if p.is_file() and "counter" not in str(p):
                try:
                    yield Paste.load_from_file(p)
                except (TypeError, ValueError) as e:
                    on_error(e)

    @property
    def has_expired(self) -> bool:
        try:
            return self.expiration < datetime.now(UTC)
        except TypeError:
            return False

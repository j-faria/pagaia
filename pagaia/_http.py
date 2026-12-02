"""Turn common Gaia archive HTTP errors (outage, login needed) into short, clear errors."""
from __future__ import annotations

import os
import re
import time
from typing import Callable, TypeVar

T = TypeVar("T")
_TRANSIENT = {502, 503, 504}
_ARCHIVE_URL = "https://gea.esac.esa.int/archive/"


class LoginRequired(PermissionError):
    """The Gaia archive refused the request (HTTP 401/403): a login is probably needed."""


class ArchiveUnavailable(ConnectionError):
    """The Gaia archive answered with a temporary server error (maintenance, overload)."""


def _status(exc: BaseException) -> int | None:
    """HTTP status of an exception from requests, urllib or astroquery, if any."""
    for obj in (getattr(exc, "response", None), exc):
        for attr in ("status_code", "code"):
            value = getattr(obj, attr, None)
            if isinstance(value, int):
                return value
    # astroquery's TAP errors only carry the status in the message: "Error 503:\n<html>..."
    m = re.search(r"\bError\s+(\d{3})\b", str(exc)[:200])
    return int(m[1]) if m else None


def call_with_retry(func: Callable[[], T], what: str, retries: int | None = None,
                    delay: float = 3.0) -> T:
    """Call ``func``; retry on 502/503/504, then raise :class:`ArchiveUnavailable`.

    Other errors are re-raised untouched. The number of retries defaults to 1
    and can be changed with the ``PAGAIA_RETRIES`` environment variable.
    """
    if retries is None:
        retries = int(os.environ.get("PAGAIA_RETRIES", "1"))
    for attempt in range(retries + 1):
        try:
            return func()
        except Exception as exc:
            status = _status(exc)
            if status in (401, 403):
                raise LoginRequired(
                    f"The Gaia archive refused the request ({what}: HTTP {status}); "
                    "this data probably requires a login. Run pagaia.login() once: "
                    "your credentials are then saved for later sessions."
                ) from None
            if status not in _TRANSIENT:
                raise
            if attempt < retries:
                time.sleep(delay * 2 ** attempt)
                continue
            raise ArchiveUnavailable(
                f"The Gaia archive is temporarily unavailable ({what}: HTTP {status}); "
                f"this is usually maintenance or overload, so try again later. "
                f"Archive notices: {_ARCHIVE_URL}"
            ) from None
    raise AssertionError("unreachable")

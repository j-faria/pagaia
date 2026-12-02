"""Gaia archive login with persistent credentials.

* the username is stored in a small JSON config file (it is not secret);
* the password is stored in the operating system's keyring (via the optional
  ``keyring`` package), never in a plain-text file;
* astroquery's login session only lives inside one Python process, so
  :func:`get_gaia` logs in again automatically, once per process, when
  credentials are stored.

For headless machines or CI, set ``PAGAIA_GAIA_USER`` and ``PAGAIA_GAIA_PASSWORD``.
"""
from __future__ import annotations

import getpass
import json
import os
import warnings
from pathlib import Path

from ._aliases import config_path as _alias_path

_SERVICE = "pagaia:gaia-archive"
_attempted = False  # has the automatic login been tried in this process?


# --- storage ---------------------------------------------------------------
def _config_file() -> Path:
    # Next to the alias file, so PAGAIA_ALIAS_FILE also relocates this one.
    return _alias_path().with_name("config.json")


def _read_config() -> dict:
    try:
        data = json.loads(_config_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_config(data: dict) -> None:
    path = _config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _saved_user() -> str | None:
    return os.environ.get("PAGAIA_GAIA_USER") or _read_config().get("gaia_user")


def _keyring():
    try:
        import keyring
        return keyring
    except ImportError:
        return None


def _stored_password(user: str) -> str | None:
    env = os.environ.get("PAGAIA_GAIA_PASSWORD")
    if env:
        return env
    kr = _keyring()
    if kr is None:
        return None
    try:
        return kr.get_password(_SERVICE, user)
    except Exception:  # no usable keyring backend (e.g. headless Linux)
        return None


def _remember(user: str, password: str) -> None:
    config = _read_config()
    config["gaia_user"] = user
    try:
        _write_config(config)
    except OSError as exc:
        warnings.warn(f"could not save the Gaia username ({exc})", stacklevel=3)
    kr = _keyring()
    if kr is None:
        warnings.warn(
            "the 'keyring' package is not installed, so the password was not saved; "
            "install it with: pip install 'pagaia[login]'",
            stacklevel=3,
        )
        return
    try:
        kr.set_password(_SERVICE, user, password)
    except Exception as exc:
        warnings.warn(f"could not store the password in the system keyring ({exc})", stacklevel=3)


# --- public API ------------------------------------------------------------
def login(user: str | None = None, *, remember: bool = True, ask: bool = False) -> None:
    """Log in to the Gaia archive.

    The username and password are taken from, in order: 
        the arguments, 
        the environment (``PAGAIA_GAIA_USER`` / ``PAGAIA_GAIA_PASSWORD``), 
        the saved config and the system keyring, 
        and finally a prompt. 
    A password you type is saved to the keyring (use ``remember=False`` to avoid
    that), so later sessions log in automatically. 
    Use ``ask=True`` to ignore the stored password, e.g. after changing it.
    """
    global _attempted
    from astroquery.gaia import Gaia

    user = user or _saved_user() or input("Gaia archive username: ").strip()
    password = None if ask else _stored_password(user)
    typed = password is None
    if typed:
        password = getpass.getpass(f"Gaia archive password for {user}: ")

    Gaia.login(user=user, password=password)
    _attempted = True
    if typed and remember:
        _remember(user, password)


def logout(forget: bool = False) -> None:
    """Log out; with ``forget=True`` also delete the stored username and password"""
    global _attempted
    from astroquery.gaia import Gaia

    try:
        Gaia.logout()
    except Exception:
        pass  # not logged in
    _attempted = True  # don't log in again automatically in this session
    if forget:
        user = _saved_user()
        kr = _keyring()
        if user and kr is not None:
            try:
                kr.delete_password(_SERVICE, user)
            except Exception:
                pass  # nothing stored
        config = _read_config()
        if config.pop("gaia_user", None) is not None:
            try:
                _write_config(config)
            except OSError:
                pass


def get_gaia():
    """Return astroquery's ``Gaia``, logged in if credentials are stored.

    Without stored credentials this is the anonymous client, so DR3 keeps
    working with no setup. Called by every function that queries the archive.
    """
    global _attempted
    from astroquery.gaia import Gaia

    if not _attempted:
        _attempted = True
        user = _saved_user()
        password = _stored_password(user) if user else None
        if user and password:
            try:
                Gaia.login(user=user, password=password)
            except Exception as exc:
                warnings.warn(
                    f"automatic Gaia archive login for {user!r} failed ({exc}); "
                    "continuing anonymously. Run pagaia.login(ask=True) to fix it.",
                    stacklevel=2,
                )
    return Gaia

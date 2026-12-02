"""
Python tools for the analysis of Gaia data
"""

__all__ = ["add_alias", "list_aliases", "query_many"]

from importlib.metadata import version, PackageNotFoundError
try:
    __version__ = version(__name__)
except PackageNotFoundError:
    __version__ = None

from ._aliases import add_alias, list_aliases
from ._auth import login, logout
from . import _resolve
from .epoch import query_many

__getattr__ = _resolve.make_getattr(
    __name__,
    {
        "DR4": _resolve.TableSpec("gaiadr4.gaia_source"),
        "DR3": _resolve.TableSpec("gaiadr3.gaia_source"),
    },
)
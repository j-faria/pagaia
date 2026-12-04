"""
Python tools for the analysis of Gaia data
"""

__all__ = [
    "add_alias", "list_aliases", 
    "query_many", "query_many_nss", "query_many_epoch",
]

from importlib.metadata import version, PackageNotFoundError
try:
    __version__ = version(__name__)
except PackageNotFoundError:
    __version__ = None

import logging
log = logging.getLogger()

from ._aliases import add_alias, list_aliases
from ._auth import login, logout
from ._resolve import TableSpec, make_api

__getattr__, query_many = make_api(
    __name__,
    {
        "DR4": TableSpec("gaiadr4.gaia_source"),
        "DR3": TableSpec("gaiadr3.gaia_source"),
    },
)

# Batch queries for the other tables, importable from the top level too.
from .epoch import query_many as query_many_epoch  # noqa: E402
from .nss import query_many as query_many_nss  # noqa: E402
from .rvs import query_many as query_many_rvs  # noqa: E402

query_many_epoch.__name__ = "query_many_epoch"
query_many_nss.__name__ = "query_many_nss"
query_many_rvs.__name__ = "query_many_rvs"

"""Fetching many rows of a TAP table with as few archive queries as possible."""
from __future__ import annotations

import re
import warnings
from collections import OrderedDict
from typing import Any, Iterable

from ._auth import get_gaia
from ._http import call_with_retry

_CHUNK = 1000        # ids per ADQL query (sync jobs are capped at 2000 rows)
_CACHE_SIZE = 4096   # rows kept in memory

_cache: OrderedDict[tuple[str, str, int], Any] = OrderedDict()

# table -> columns whose VOTable declaration astropy cannot parse (found at run time)
_BAD_COLUMNS: dict[str, set[str]] = {}
_FIELD_RE = re.compile(r"in field '([^']+)'")


def _unparsable_field(exc: Exception) -> str | None:
    """Name of the column if ``exc`` is an astropy VOTable parse error, else None."""
    if not type(exc).__module__.startswith("astropy.io.votable"):
        return None
    m = _FIELD_RE.search(str(exc))
    return m[1] if m else None


def _run_query(Gaia, table: str, id_column: str, chunk: list[int], verbose: bool = False):
    """``SELECT * ... WHERE id IN (...)``, leaving out columns astropy cannot parse.

    The archive may declare an invalid size for some column (seen in DR4:
    ``original_solution_types`` with size '50x'), which makes astropy refuse the
    whole VOTable. We then retry with an explicit column list without it, and
    remember that for the rest of the session.
    """
    ids = ", ".join(map(str, chunk))  # only ints, so no injection risk
    for _ in range(5):  # each pass can drop one more column
        bad = _BAD_COLUMNS.get(table, set())
        if bad:
            meta = call_with_retry(lambda: Gaia.load_table(table), f"metadata of {table}")
            select = ", ".join(c.name for c in meta.columns if c.name not in bad)
        else:
            select = "*"
        query = f"SELECT {select} FROM {table} WHERE {id_column} IN ({ids})"
        try:
            return call_with_retry(
                lambda: Gaia.launch_job(query, verbose=verbose).get_results(), f"TAP query on {table}"
            )
        except ValueError as exc:
            name = _unparsable_field(exc)
            if name is None or name in bad or name == id_column:
                raise
            _BAD_COLUMNS.setdefault(table, set()).add(name)
            warnings.warn(
                f"column {name!r} of {table} cannot be read (the archive declares an "
                f"invalid VOTable size for it, {exc.args[0] if exc.args else exc}); "
                "it is left out of the results",
                stacklevel=4,
            )
    raise RuntimeError(f"too many unreadable columns in {table}: {sorted(_BAD_COLUMNS[table])}")


def fetch_many(table: str, id_column: str, ids: Iterable[int], verbose: bool = False) -> dict[int, Any]:
    """Return ``{source_id: row}`` for the ids that exist in ``table``.

    Rows already fetched in this session come from an in-memory cache; the
    rest are requested in chunks of ``_CHUNK`` ids.
    """
    wanted = list(dict.fromkeys(int(i) for i in ids))  # dedupe, keep order
    found: dict[int, Any] = {}
    missing: list[int] = []
    for sid in wanted:
        key = (table, id_column, sid)
        if key in _cache:
            _cache.move_to_end(key)
            found[sid] = _cache[key]
        else:
            missing.append(sid)

    if missing:
        # Imported lazily so `import pagaia` stays fast and offline-safe.
        Gaia = get_gaia()

        for start in range(0, len(missing), _CHUNK):
            chunk = missing[start:start + _CHUNK]
            rows = _run_query(Gaia, table, id_column, chunk, verbose)
            for row in rows:
                sid = int(row[id_column])
                if sid not in found:  # if a table has several rows per id, keep the first
                    found[sid] = row
                    _cache[(table, id_column, sid)] = row
        while len(_cache) > _CACHE_SIZE:
            _cache.popitem(last=False)
    return found

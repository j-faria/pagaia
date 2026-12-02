"""Fetching many rows of a TAP table with as few archive queries as possible."""
from __future__ import annotations

from collections import OrderedDict
from typing import Any, Iterable

from ._auth import get_gaia
from ._http import call_with_retry


_CHUNK = 1000        # ids per ADQL query (sync jobs are capped at 2000 rows)
_CACHE_SIZE = 4096   # rows kept in memory

_cache: OrderedDict[tuple[str, str, int], Any] = OrderedDict()


def fetch_many(table: str, id_column: str, ids: Iterable[int]) -> dict[int, Any]:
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
            # Only ints reach the query, so there is no injection risk.
            query = f"SELECT * FROM {table} WHERE {id_column} IN ({', '.join(map(str, chunk))})"
            rows = call_with_retry(
                lambda: Gaia.launch_job(query).get_results(), f"TAP query on {table}"
            )
            for row in rows:
                sid = int(row[id_column])
                if sid not in found:  # if a table has several rows per id, keep the first
                    found[sid] = row
                    _cache[(table, id_column, sid)] = row
        while len(_cache) > _CACHE_SIZE:
            _cache.popitem(last=False)
    return found

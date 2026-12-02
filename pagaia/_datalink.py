"""Fetching DataLink products (epoch time series), which are not in the TAP tables."""
from __future__ import annotations

import re
from typing import Any, Iterable

_CHUNK = 200  # sources per DataLink request


def fetch_series(spec, ids: Iterable[int]) -> dict[int, Any]:
    """Return ``{source_id: astropy Table}`` for the ids that have the product.

    ``spec`` is a TableSpec with ``retrieval_type`` (e.g. "EPOCH_PHOTOMETRY"),
    ``archive_release`` (e.g. "Gaia DR3") and ``data_structure``.
    Sources without the product are simply absent from the result.
    """
    # Imported lazily so `import pagaia` stays fast and offline-safe.
    from astroquery.gaia import Gaia
    Gaia.login() # TODO: implement better login logic

    wanted = list(dict.fromkeys(int(i) for i in ids))
    out: dict[int, Any] = {}
    for start in range(0, len(wanted), _CHUNK):
        chunk = wanted[start:start + _CHUNK]
        result = Gaia.load_data(
            ids=chunk,
            data_release=spec.archive_release,
            retrieval_type=spec.retrieval_type,
            data_structure=spec.data_structure,
            format="votable",
            # verbose=True,
            # output_file=None,
        )
        wanted_set = set(chunk)
        for key, products in result.items():
            # Keys look like "EPOCH_PHOTOMETRY-Gaia DR3 <source_id>.xml": the id is
            # the last number in the key.
            numbers = re.findall(r"\d+", key)
            if not numbers or int(numbers[-1]) not in wanted_set or not products:
                continue
            product = products[0]
            if hasattr(product, "to_table"):
                table = product.to_table()
            else:
                table = product.get_first_table().to_table()

            table.meta = {p.ID: (p.value, p.unit) for p in product.params}

            out[int(numbers[-1])] = table

    return out

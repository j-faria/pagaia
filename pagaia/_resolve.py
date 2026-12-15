from __future__ import annotations

import importlib.util
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

from . import _batch, _datalink, _simbad
from ._aliases import add_alias, get_ids
from ._columns import ColumnAccessor

_RELEASE_PREFIX_RE = re.compile(r"^(?P<release>DR\d+)_(?P<rest>.+)$")
_DIGITS_RE = re.compile(r"^[0-9]+$")


@dataclass(frozen=True)
class TableSpec:
    """Where to look for a given release in a given module.

    Ordinary tables are queried with ADQL on ``table``. For DataLink products
    (epoch time series, not available through TAP) set ``retrieval_type``;
    then ``table`` is only a label.
    """
    table: str                                 # e.g. "gaiadr3.gaia_source"
    id_column: str = "source_id"
    retrieval_type: str | None = None          # e.g. "EPOCH_ASTROMETRY" (DataLink)
    archive_release: str | None = None         # e.g. "Gaia DR4" (DataLink)
    data_structure: str = 'DATAMODEL_STANDARD' # DataLink data structure (DATAMODEL_STANDARD or DATAMODEL_GAIA)
    target_cls: type | None = None             # default: Target / SeriesTarget


@dataclass
class Target:
    """Information about a single Gaia source in one table."""
    release: str
    source_id: int
    table: str
    data: Any                   # astropy.table.Row
    meta: dict = field(default_factory=dict)

    def __post_init__(self):
        self.val = ColumnAccessor(self, "")
        self.err = ColumnAccessor(self, "_error")

    @property
    def columns(self):
        return self.data.colnames

    @property
    def simbad_url(self):
        url = "https://simbad.cfa.harvard.edu/simbad/sim-id?Ident={}"
        name = f"Gaia+{self.release}+{self.source_id}"
        return url.format(name)

    def summary(self):
        import numpy as np
        L = max([len(c) for c in self.columns])
        for c in self.columns:
            if c == 'correlations':
                print(f'{c:>{L}s} : [...]')
                continue
            v = self.data[c]
            print(f'{c:>{L}s} : {v}')

    def __getitem__(self, key: str):
        return self.data[key]

    def __repr__(self) -> str:
        return f"<Target {self.release}_{self.source_id} ({self.table})>"


class SeriesTarget(Target):
    """
    A source with a time series (DataLink product): ``data`` is an astropy Table
    """

    def __repr__(self) -> str:
        return (f"<{type(self).__name__} {self.release}_{self.source_id} "
                f"({self.table}, {len(self.data)} rows)>")


class EpochTarget(SeriesTarget):
    """Epoch astrometry: one row per transit of the source."""

    def bin(self, output_file=None, write_ra_dec=True, _OLD=False, **kwargs):
        """
        Bin the epoch astrometry per transit. By default this uses the algortihm 
        from the nsstoolsdr4 package.
        If `output_file` is provided, the binned data are written there (no
        check if file exists!).
        If `write_ra_dec`, the coordinates are included in the file too.
        """
        from nsstoolsdr4 import create_binned_epoch_astrometry
        from ._binning import line_prepender

        if _OLD:
            from ._binning import bin_epochs
            return bin_epochs(self.data, output_file=output_file, **kwargs)

        t = self.data.copy()

        if 'source_id' not in t.columns:
            t['source_id'] = self.source_id

        if 'ra0' not in t.columns:
            if 'ra0' in t.meta:
                t['ra0'] = t.meta['ra0'][0]
            else:
                raise ValueError('table is missing `ra0` column or metadata')
        if 'dec0' not in t.columns:
            if 'dec0' in t.meta:
                t['dec0'] = t.meta['dec0'][0]
            else:
                raise ValueError('table is missing `dec0` column or metadata')

        RA = t['ra0'][0]
        DEC = t['dec0'][0]

        binned = create_binned_epoch_astrometry(t.to_pandas())

        if output_file is not None:
            with open(output_file, 'w') as f:
                f.write('# ' + ' '.join([
                    'obs_time_rjd',
                    'centroid_pos_al',
                    'centroid_pos_error_al',
                    'scan_pos_angle',
                    'parallax_factor_al',
                    'transit_id',
                ]) + '\n')

                for i, transit in enumerate(binned.transit_id):
                    f.write(str(binned.time_jd[i] - 24e5) + ' ')
                    f.write(str(binned.pos_al[i]) + ' ')
                    f.write(str(binned.pos_al_err[i]) + ' ')
                    f.write(str(binned.scan_angle[i]) + ' ')
                    f.write(str(binned.parallax_factor[i]) + ' ')
                    f.write(str(binned.transit_id[i]) + '\n')

            if write_ra_dec:
                line_prepender(output_file, f'# DEC: {DEC}')
                line_prepender(output_file, f'# RA: {RA}')

        return binned


    @staticmethod
    def from_table(
        source: str | Path | 'Table',
        release: str = "DR4",
        table: str = "epoch_astrometry",
    ) -> list[EpochTarget]:
        """Create one EpochTarget per Gaia source_id in an XML table.

        Parameters
        ----------
        source : str, Path, or astropy.table.Table
            Gaia epoch astrometry XML file or an already-loaded Astropy table.
        release : str
            Gaia data release (e.g. "DR3", "DR4").
        table : str
            Name identifying the table.

        Returns
        -------
        list[EpochTarget]
            One EpochTarget per unique source_id.
        """
        from pathlib import Path
        from typing import Iterable
        import numpy as np
        from astropy.table import Table

        if isinstance(source, Table):
            data = source
        else:
            data = Table.read(source, format="votable")

        if "source_id" not in data.colnames:
            raise ValueError("Input table does not contain a 'source_id' column")

        source_ids = data["source_id"]

        if np.any(source_ids.mask) if hasattr(source_ids, "mask") else False:
            raise ValueError("The source_id column contains masked values")

        targets = []

        for source_id in dict.fromkeys(map(int, source_ids)):
            mask = source_ids == source_id
            epoch_data = data[mask]

            targets.append(
                EpochTarget(
                    release=release,
                    source_id=source_id,
                    table=table,
                    data=epoch_data,
                )
            )

        return targets




def _release_number(release: str) -> int:
    return int(release[2:])


def _is_submodule(module_name: str, name: str) -> bool:
    """
    True for e.g. `nss` in `from pagaia import nss`, which must not hit Simbad
    """
    try:
        return importlib.util.find_spec(f"{module_name}.{name}") is not None
    except (ImportError, ValueError, AttributeError):
        return False


def make_api(
    module_name: str,
    specs: dict[str, TableSpec],
    fetch_many: Callable[[str, str, list[int]], dict[int, Any]] = _batch.fetch_many,
    fetch_series: Callable[[TableSpec, list[int]], dict[int, Any]] = _datalink.fetch_series,
    lookup: Callable[[str], dict[str, int]] = _simbad.resolve,
    default_release: str = "DR4",
) -> tuple[Callable[[str], Target], Callable[..., list[Target]]]:
    """Build ``(__getattr__, query_many)`` for a module.

    ``__getattr__`` supports names like:
      * ``DR3_4472832130942575872``  explicit release + Gaia id
      * ``DR3_Barnards_Star``        explicit release + alias
      * ``Barnards_Star``            alias; uses the newest release (among the
                                     ones this module supports) that has an id

    Names that are not known aliases are looked up in SIMBAD (``lookup``) and
    the Gaia ids found are saved as aliases, so each name is resolved over the
    network only once per machine.

    ``default_release`` is used for bare ids in ``query_many``
    """

    def simbad_ids(rest: str, known: dict[str, int]) -> dict[str, int]:
        # Never go to the network for private/dunder probes or for submodules.
        if rest.startswith("_") or _is_submodule(module_name, rest):
            return known
        # Only add releases we don't have yet, so we never overwrite user aliases.
        found = {r: i for r, i in lookup(rest).items() if r not in known}
        for release, source_id in found.items():
            try:
                add_alias(rest.replace("_", " "), source_id, release)
            except ValueError:
                pass  # not usable as an alias name, but still good for this call
        return {**known, **found}

    def resolve(name: str) -> tuple[str, int]:
        """Turn a name into ``(release, source_id)``; raises AttributeError."""
        # Dunder probes (__path__, __wrapped__, ...) must never hit the alias
        # registry, because normalization would strip the underscores.
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(f"module {module_name!r} has no attribute {name!r}")

        m = _RELEASE_PREFIX_RE.match(name)
        release, rest = (m["release"], m["rest"]) if m else (None, name)

        if release is not None and release not in specs:
            raise AttributeError(
                f"module {module_name!r} has no data for release {release!r}; "
                f"available: {', '.join(sorted(specs))}"
            )

        if release is not None and _DIGITS_RE.match(rest):
            return release, int(rest)

        ids = get_ids(rest)
        if not ids:
            ids = simbad_ids(rest, ids)
            if not ids:
                raise AttributeError(f"module {module_name!r} has no attribute {name!r}")
        if release is None:
            # Newest supported release for which the alias has an id.
            candidates = sorted(specs, key=_release_number, reverse=True)
            release = next((r for r in candidates if r in ids), None)
            if release is None:
                raise AttributeError(
                    f"alias {rest!r} has ids for {', '.join(sorted(ids))} but "
                    f"module {module_name!r} only supports {', '.join(sorted(specs))}"
                )
        elif release not in ids:
            # The alias may have been cached before this release existed
            # (e.g. DR4): ask SIMBAD again for the missing release.
            ids = simbad_ids(rest, ids)
            if release not in ids:
                raise AttributeError(
                    f"alias {rest!r} has no {release} source_id "
                    f"(registered: {', '.join(sorted(ids))})"
                )
        return release, ids[release]

    def load_targets(
            pairs: list[tuple[str, int]], 
            missing: str = "raise",
            verbose: bool = False,
        ) -> list[Target]:
        """Load ``(release, source_id)`` pairs with one request per release."""
        by_release: dict[str, list[int]] = {}
        for release, source_id in pairs:
            by_release.setdefault(release, []).append(source_id)

        data: dict[str, dict[int, Any]] = {}
        for release, ids in by_release.items():
            spec = specs[release]
            if spec.retrieval_type:
                data[release] = fetch_series(spec, ids, verbose)
            else:
                data[release] = fetch_many(spec.table, spec.id_column, ids, verbose)

        absent = [(r, i) for r, i in pairs if i not in data[r]]
        if absent and missing == "raise":
            raise LookupError(
                f"{len(absent)} source(s) not found: "
                + ", ".join(f"{r}_{i} ({specs[r].table})" for r, i in absent)
            )
        targets = []
        for release, source_id in pairs:
            if source_id in data[release]:
                spec = specs[release]
                cls = spec.target_cls or (SeriesTarget if spec.retrieval_type else Target)
                targets.append(cls(release, source_id, spec.table, data[release][source_id]))
        return targets

    def __getattr__(name: str) -> Target:
        # The query runs right away, so a missing source fails at import time.
        return load_targets([resolve(name)])[0]

    def query_many(
        items: Iterable[int | str], 
        release: str | None = None, 
        missing: str = "raise",
        verbose: bool = False,
    ) -> list[Target]:
        """Fetch many sources with one archive request per release.

        ``items`` may mix Gaia ids (int or digit string), names such as
        ``"DR3_123"`` and aliases / SIMBAD-resolvable names. 
        
        Returns the Targets in input order. 
        
        Bare ids use ``release`` (default ``default_release``). 
        
        With ``missing="skip"`` sources that are not found are dropped instead
        of raising ``LookupError``.
        """
        if missing not in ("raise", "skip"):
            raise ValueError("missing must be 'raise' or 'skip'")
        if release is not None:
            release = release.upper()
            if release not in specs:
                raise ValueError(
                    f"module {module_name!r} has no data for release {release!r}; "
                    f"available: {', '.join(sorted(specs))}"
                )
        bare = release or (default_release if default_release in specs
                           else max(specs, key=_release_number))

        pairs: list[tuple[str, int]] = []
        for item in items:
            text = str(item).strip()
            if _DIGITS_RE.match(text):
                text = f"{bare}_{text}"
            elif release is not None and not _RELEASE_PREFIX_RE.match(text):
                text = f"{release}_{text}"
            try:
                pairs.append(resolve(text))
            except AttributeError as exc:
                raise ValueError(str(exc)) from None
        return load_targets(pairs, missing, verbose)

    return __getattr__, query_many


def make_getattr(*args, **kwargs) -> Callable[[str], Target]:
    """
    Backward-compatible wrapper: just the module-level ``__getattr__``
    """
    return make_api(*args, **kwargs)[0]

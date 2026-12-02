"""Epoch time series (DataLink products), e.g. ``from pagaia.epoch import DR4_123``.

Until DR4 is out, DR3 maps to *epoch photometry*, which is delivered the same
way (DataLink) and lets you test the plumbing. Its Targets are plain
SeriesTargets; only DR4 gives EpochTargets with ``.bin()``.
"""
from ._resolve import EpochTarget, SeriesTarget, TableSpec, make_api

__getattr__, query_many = make_api(
    __name__,
    {
        "DR3": TableSpec(
            "gaiadr3.epoch_photometry",
            retrieval_type="EPOCH_PHOTOMETRY",
            archive_release="Gaia DR3",
            target_cls=SeriesTarget,
        ),
        "DR4": TableSpec(
            "gaiadr4.epoch_astrometry",
            retrieval_type="EPOCH_ASTROMETRY",
            archive_release="Gaia DR4",  # unverified until DR4 is online
            target_cls=EpochTarget,
        ),
    },
)

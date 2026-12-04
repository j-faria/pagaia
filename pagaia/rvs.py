from ._resolve import EpochTarget, TableSpec, make_api

__getattr__, query_many = make_api(
    __name__,
    {
        "DR4": TableSpec(
            "gaiadr4.epoch_rvs",
            retrieval_type="EPOCH_PARAMETERS_RVS_SINGLE",
            archive_release="Gaia DR4",
            target_cls=EpochTarget,
        ),
    },
)

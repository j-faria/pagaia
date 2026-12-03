from ._resolve import TableSpec, make_api

__getattr__, query_many = make_api(
    __name__,
    {
        "DR4": TableSpec("gaiadr4.nss_two_body_orbit"),
        "DR3": TableSpec("gaiadr3.nss_two_body_orbit"),
    },
)
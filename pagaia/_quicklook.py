__all__ = ['find', 'xmatch', 'LOCAL_TABLES']

from pathlib import Path
from enum import StrEnum

class LOCAL_TABLES(StrEnum):
    NSS_ACCELERATION_ASTRO = 'nss_acceleration_astro'
    NSS_TWO_BODY_ORBIT = 'nss_two_body_orbit'


def find(source_id: int | list[int], table=LOCAL_TABLES.NSS_TWO_BODY_ORBIT):
    import duckdb
    data = Path(__file__).resolve().parent / 'data'
    parquet = (data / f'{table.value}.parquet').as_posix()
    if isinstance(source_id, list):
        return duckdb.sql(
                f"SELECT * FROM '{parquet}' WHERE source_id IN {tuple(source_id)};"
        )    
    return duckdb.sql(
        f"SELECT * FROM '{parquet}' WHERE source_id = {source_id};"
    )


def xmatch(dr3_source_id: int | list[int]):
    import duckdb
    data = Path(__file__).resolve().parent / 'data'
    parquet = (data / 'dr3_neighbourhood.parquet').as_posix()
    if isinstance(dr3_source_id, (tuple, list)):
        return duckdb.sql(
            f"SELECT * FROM '{parquet}' WHERE dr3_source_id IN {tuple(dr3_source_id)};"
        )
    else:
        return duckdb.sql(
            f"SELECT * FROM '{parquet}' WHERE dr3_source_id = {dr3_source_id};"
        )

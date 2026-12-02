"""Binning of epoch astrometry """
from __future__ import annotations

import numpy as np

def as_int64(series):
    import pandas as pd
    """ convert a pandas column to int64 """
    assert pd.api.types.is_integer_dtype(series.dtype), \
           f'{series.name} has dtype {series.dtype}, expected an integer type'
    return series.to_numpy(dtype=np.int64)

def save_table(filename, df):
    """ save DataFrame to a file, being careful with integer columns """
    import pandas as pd
    fmt = [
        '%d' if pd.api.types.is_integer_dtype(t) else '%.9f'
        for t in df.dtypes
    ] 
    np.savetxt(filename, df.to_records(index=False), fmt=fmt,
               header=' '.join(df.columns))


def bin_epochs(table, output_file=None, **kwargs):
    """Bin the epoch astrometry in ``table`` (one row per transit).

    ``table`` is the astropy Table from the DataLink product. Per the DR4 draft
    data model, each row is one source_id/transit_id pair, and the per-CCD
    columns are arrays of length 10:

      obs_time_tcb (ns since J2010.0 TCB), scan_pos_angle (deg),
      centroid_pos_al / centroid_pos_error_al (mas), used_by_agis_al,
      calculated_pos_ac, colour_factor_al ...

    while obs_time_bary_corr, zeta, parallax_factor_al/ac and
    nu_eff_used_in_astrometry are per transit. ra0, dec0 and
    agis_source_excess_noise are per source (repeated on every row).
    """
    # TODO: not very efficient yet
    from scipy.stats import binned_statistic
    import pandas as pd

    RA, DEC = None, None
    if 'ra0' in table.meta:
        RA = table.meta['ra0']
    if 'dec0' in table.meta:
        DEC = table.meta['dec0']
        
    table = table.to_pandas()
    if RA is None:
        RA = table['ra0'].values[0]
    if DEC is None:
        DEC = table['dec0'].values[0]


    def per_ccd(col, dtype, fill): 
        stacked = np.ma.vstack(list(table[col].values)).astype(dtype)
        assert stacked.shape[1] == 10, 'expected SM + AF1-AF9'
        return stacked[:, 1:].filled(fill) 

    obs_time_tcb = per_ccd('obs_time_tcb', float, np.nan)
    n_ccd = obs_time_tcb.shape[1] 

    def per_transit(values): 
        return np.repeat(values, n_ccd)

    df = pd.DataFrame({
        'obs_time_mjd':          55197.0 + obs_time_tcb.ravel() / 86400e9, 
        'centroid_pos_al':       per_ccd('centroid_pos_al', float, np.nan).ravel(),
        'centroid_pos_error_al': per_ccd('centroid_pos_error_al', float, np.nan).ravel(),
        'scan_pos_angle':        np.deg2rad(per_ccd('scan_pos_angle', float, np.nan).ravel()), 
        'parallax_factor_al':    per_transit(table['parallax_factor_al'].to_numpy(float, na_value=np.nan)),
        'ipd_error_al':          per_ccd('ipd_error_al', float, np.nan).ravel(),
        'used_by_agis_al':       per_ccd('used_by_agis_al', bool, False).ravel(),
        'transit_id':            per_transit(table['transit_id']),
    })

    df = df.sort_values('obs_time_mjd', kind='stable', ignore_index=True) 

    finite = np.isfinite(df.select_dtypes('float')).all(axis=1) 
    df = df[finite]

    print(len(df), 'CCD observations')

    df = df[df['used_by_agis_al']] 

    print(len(df), 'used by AGIS')

    transit_id = df['transit_id'].to_numpy(dtype=np.int64)

    uid, indices, label = np.unique(transit_id,
                                    return_index=True,
                                    return_inverse=True)

    bins = np.arange(uid.size + 1) - 0.5
    
    def binned(values, statistic):
        result = binned_statistic(label, values, statistic=statistic, bins=bins)
        assert np.array_equal(result.binnumber, label + 1), 'something went wrong...'
        return result.statistic

    
    time = binned(df['obs_time_mjd'].to_numpy(), 'mean')

    
    position = df['centroid_pos_al'].to_numpy()
    position_binned = binned(position, 'median')

    seed, nboot = 42, 100    
    rng = np.random.default_rng(seed) 
    def bootstrap_error(x):
        medians = np.median(
            rng.choice(x, size=(nboot, x.size), replace=True), 
            axis=1
        )
        return np.std(medians)

    error_binned = binned(position, bootstrap_error)

    
    floor = binned(df['ipd_error_al'].to_numpy(),
                   lambda x: np.median(x) / np.sqrt(x.size))
    error_binned = np.maximum(error_binned, floor)

    binned_df = pd.DataFrame({
        'obs_time_mjd':          time,
        'centroid_pos_al':       position_binned,
        'centroid_pos_error_al': error_binned,
        'scan_pos_angle':        df['scan_pos_angle'].to_numpy()[indices], 
        'parallax_factor_al':    df['parallax_factor_al'].to_numpy()[indices],
        'transit_id':            uid,
    }).sort_values('obs_time_mjd', ignore_index=True) 

    print(len(binned_df), 'after binning')

    if output_file is not None:
        print('saving to', output_file)
        save_table(output_file, binned_df)

    return (RA, DEC), df, binned_df
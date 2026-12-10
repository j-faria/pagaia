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

# Source - https://stackoverflow.com/a/5917395
# Posted by eyquem, modified by community. See post 'Timeline' for change history
# Retrieved 2026-12-08, License - CC BY-SA 3.0
def line_prepender(filename, line):
    with open(filename, 'r+') as f:
        content = f.read()
        f.seek(0, 0)
        f.write(line.rstrip('\r\n') + '\n' + content)



# ------------------------------------------------------------------
# STEP 1: AstroTransitSigmaClipping
# ------------------------------------------------------------------
# Reject outlying CCD observations independently for each transit.
#
# Requirements:
#   - At least 5 valid CCD observations before clipping.
#   - The median AL position is used as the central value.
#   - The scatter is estimated from the MAD:
#
#       MAD = median(|x_i - median(x)|)
#
#       sigma = 1.4826 * MAD
#
#     The factor 1.4826 makes the MAD consistent with the standard deviation for
#     normally distributed data.
#
#   - Reject observations further than 3 sigma from the median.
#   - At least 5 observations must remain after clipping. Otherwise, reject the
#     entire transit.
#
# If MAD == 0, the estimated scatter is zero. In that case, only observations
# exactly equal to the median are retained. This is an explicit convention for
# the degenerate MAD case.

MIN_CCD_BEFORE_CLIPPING = 5
MIN_CCD_AFTER_CLIPPING = 5
CLIPPING_SIGMA = 3.0
MAD_NORMALIZATION = 1.4826

def sigma_clip_transit(group):
    """Return a boolean mask identifying valid CCD observations.

    The mask is indexed like the input group. If the transit does not
    satisfy either minimum-observation requirement, all observations
    are rejected.
    """

    x = group['centroid_pos_al'].to_numpy()

    # Reject the entire transit if there are too few CCD observations
    # before applying the clipping algorithm.
    if len(x) < MIN_CCD_BEFORE_CLIPPING:
        return np.zeros(len(x), dtype=bool)

    # Robust central position and robust estimate of the scatter.
    median = np.median(x)
    mad = np.median(np.abs(x - median))
    sigma = MAD_NORMALIZATION * mad

    # Identify observations within the clipping threshold.
    if sigma > 0:
        keep = np.abs(x - median) <= CLIPPING_SIGMA * sigma
    else:
        keep = (x == median)

    # A transit must retain at least 5 CCD observations.
    # Otherwise, reject the entire transit rather than keeping
    # a potentially unreliable partial transit.
    if np.count_nonzero(keep) < MIN_CCD_AFTER_CLIPPING:
        return np.zeros(len(x), dtype=bool)

    return keep




def bin_epochs(table, output_file=None, convert_tcb_to_tdb=False, 
               write_ra_dec=True, **kwargs):
    """Bin the epoch astrometry in ``table`` (one row per transit).

    ``table`` is the astropy Table from the DataLink product. Per the DR4 data
    model, each row is one source_id/transit_id pair, and the per-CCD columns
    are arrays of length 10.

    If `output_file` is provided, this function saves two CSV files with values
    before and after binning.

    Output times are in Reduced Julian days. Scale is TCB, unless
    `convert_tcb_to_tdb` is True.
    """
    import pandas as pd
    from astropy.time import Time
    from astropy.units import deg

    RA, DEC = None, None
    if 'ra0' in table.meta:
        RA = table.meta['ra0']
    if 'dec0' in table.meta:
        DEC = table.meta['dec0']
        
    table = table.to_pandas()
    if RA is None:
        RA = table['ra0'].values[0], deg
    if DEC is None:
        DEC = table['dec0'].values[0], deg


    def per_ccd(col, dtype, fill): 
        stacked = np.ma.vstack(list(table[col].values)).astype(dtype)
        assert stacked.shape[1] == 10, f'{col}: expected SM + AF1-AF9'
        # this would remove SM, but used_by_agis_al filter takes care of that
        # return stacked[:, 1:].filled(fill) 
        # get the stacked 10 CCD values
        return stacked.filled(fill) 

    def per_transit(values): 
        return np.repeat(values, n_ccd)

    # obs_time_tcb: unit='ns' description='effective observing time as TCB'
    obs_time_tcb = per_ccd('obs_time_tcb', int, 0)
    n_ccd = obs_time_tcb.shape[1]

    # obs_time_bary_corr: [float32] unit='ns' description='barycentric correction to obsTimeTcb'
    obs_time_bary_corr = per_transit(table['obs_time_bary_corr']).to_numpy(np.float32)

    # section 2.1 of https://www.aanda.org/articles/aa/pdf/forth/aa62807-26.pdf
    obs_time = obs_time_tcb.ravel() + obs_time_bary_corr

    R = 2400000.0
    JD2010 = 2455197.5    # Julian Day, 1 January 2010, 00:00:00
    RJD2010 = JD2010 - R  # Reduced Julian Day

    df = pd.DataFrame({
        # obs_time_rjd: units='reduced julian day' scale='tcb' 
        'obs_time_rjd':          RJD2010 + obs_time.ravel() / 86400e9,
        'centroid_pos_al':       per_ccd('centroid_pos_al', float, np.nan).ravel(),
        'centroid_pos_error_al': per_ccd('centroid_pos_error_al', float, np.nan).ravel(),
        'scan_pos_angle':        np.deg2rad(per_ccd('scan_pos_angle', float, np.nan).ravel()), 
        'parallax_factor_al':    per_transit(table['parallax_factor_al'].to_numpy(float, na_value=np.nan)),
        'ipd_error_al':          per_ccd('ipd_error_al', float, np.nan).ravel(),
        'used_by_agis_al':       per_ccd('used_by_agis_al', bool, False).ravel(),
        'transit_id':            per_transit(table['transit_id']),
    })

    # Remove CCD observations containing non-finite floating-point quantities.
    # This includes the AL position, its formal uncertainty, observation time,
    # scan angle and parallax factor.
    #
    # The AL uncertainty must also be strictly positive because it will be used
    # to calculate inverse-variance weights (1 / sigma^2).
    finite = np.isfinite(df.select_dtypes('float')).all(axis=1) 
    df = df[finite].copy()
    df = df[df['centroid_pos_error_al'] > 0].copy()
    print(len(df), 'valid CCD observations (counting SM)')

    # Keep only CCD observations actually used by AGIS in the AL solution.
    # Across-scan observations are therefore not included in the binning.
    df = df[df['used_by_agis_al']] 
    print(len(df), 'used by AGIS')

    # Sort 
    df = df.sort_values('obs_time_rjd', kind='stable', ignore_index=True) 

    # Change time scale from TCB to TDB
    if convert_tcb_to_tdb:
        df['obs_time_rjd'] = Time(
            R + df['obs_time_rjd'], format='jd', scale='tcb'
        ).tdb.value - R

    # Preserve the AGIS-selected CCD table for the function return value
    # and optional output. Following filters operate on a copy.
    df_agis = df.copy()


    # move transit_id column to last before saving
    df_agis['transit_id'] = df_agis.pop('transit_id')

    if output_file is not None:
        print('saving to', output_file)
        save_table(output_file, df_agis)
        if write_ra_dec:
            line_prepender(output_file, f'# RA: {RA[0]}')
            line_prepender(output_file, f'# DEC: {DEC[0]}')


    # STEP 1: AstroTransitSigmaClipping
    # ---------------------------------

    # Apply the clipping independently to every transit.
    keep_mask = np.zeros(len(df), dtype=bool)

    for transit_id, group in df.groupby('transit_id', sort=False):
        indices = group.index.to_numpy()
        keep_mask[indices] = sigma_clip_transit(group)

    df_clipped = df.loc[keep_mask].copy()

    rejected_ccd = len(df) - len(df_clipped)

    msg = f'{len(df_clipped)} CCD observations after sigma clipping'
    msg += f' {rejected_ccd} CCF observations were rejected'
    print(msg)

    print(
        df['transit_id'].nunique() - df_clipped['transit_id'].nunique(),
        'transits rejected by sigma clipping'
    )


    # ------------------------------------------------------------------
    # STEP 2: TransitTooCloseObmtFilter
    # ------------------------------------------------------------------
    # Reject both transits when two consecutive astrometric transits are
    # separated by less than the expected time separation between Gaia's two
    # fields of view, allowing for a tolerance.
    #
    # Gaia's basic angle is approximately 106.5 degrees and its nominal
    # spin rate is 60 arcsec/s. This corresponds to:
    #
    #   106.5 deg * 3600 arcsec/deg / 60 arcsec/s = 6390 s
    #
    #   expected separation = 106.5 minutes = 1.775 hours.
    #
    # With a tolerance of 0.1 hours, the minimum allowed separation is:
    #
    #   1.775 - 0.1 = 1.675 hours.
    #
    # Both transits in a pair violating this condition are rejected.

    EXPECTED_FOV_SEPARATION_HOURS = 106.5 / 60.0
    FOV_SEPARATION_TOLERANCE_HOURS = 0.1

    MIN_TRANSIT_SEPARATION_HOURS = EXPECTED_FOV_SEPARATION_HOURS - FOV_SEPARATION_TOLERANCE_HOURS

    # Calculate one representative time per transit.
    # At this stage, the unweighted mean is sufficient for identifying
    # temporally close pairs.
    transit_times = (
        df_clipped.groupby('transit_id', sort=False)['obs_time_rjd']
        .mean()
        .sort_values()
    )

    # Consecutive transit time differences, converted from days to hours.
    transit_ids = transit_times.index.to_numpy()
    times = transit_times.to_numpy()
    delta_t_hours = np.diff(times) * 24.0

    # Find all adjacent pairs that violate the minimum separation.
    too_close = delta_t_hours < MIN_TRANSIT_SEPARATION_HOURS

    # Reject BOTH members of every offending pair.
    rejected_transits = set()

    for i in np.flatnonzero(too_close):
        rejected_transits.add(transit_ids[i])
        rejected_transits.add(transit_ids[i + 1])

    # Remove every CCD observation belonging to a rejected transit.
    close_mask = ~df_clipped['transit_id'].isin(rejected_transits)

    df_filtered = df_clipped.loc[close_mask].copy()

    print(len(rejected_transits), 'transits rejected by the close-transit filter')
    print(df_filtered['transit_id'].nunique(), 'transits remaining after all filters')


    # ------------------------------------------------------------------
    # STEP 3: AstroTransitWeightedMean
    # ------------------------------------------------------------------
    # Combine the remaining CCD observations into one astrometric
    # measurement per transit.
    #
    # The weights are defined from the formal AL centroid uncertainties:
    #
    #       w_i = 1 / sigma_i^2
    #
    # Total weight:
    #   W = sum(w_i)
    # Weighted AL position:   
    #   x_bar = sum(w_i * x_i) / W
    # Associated uncertainty: 
    #   sigma_x_bar = sqrt(sum(w_i^2 * sigma_i^2)) / W
    # Since w_i = 1 / sigma_i^2, this simplifies to:
    #   sigma_x_bar = 1 / sqrt(W)
    #
    # Observation time is also calculated as a weighted mean.
    #
    # Scan position angle is an angular quantity, so an ordinary arithmetic mean
    # is not appropriate. Instead, use a weighted circular mean:
    #       S = sum(w_i * sin(theta_i))
    #       C = sum(w_i * cos(theta_i))
    #       theta_bar = atan2(S, C)
    #
    # The parallax factor is a transit-level quantity in the DR4 data model, so
    # we retain its first value within each transit.

    def bin_transit(group):
        """Calculate the weighted astrometric measurement for one transit."""

        # CCD-level quantities.
        x = group['centroid_pos_al'].to_numpy()
        sigma = group['centroid_pos_error_al'].to_numpy()
        t = group['obs_time_rjd'].to_numpy()
        theta = group['scan_pos_angle'].to_numpy()

        # Inverse-variance weights and their sum
        weights = 1.0 / sigma**2
        total_weight = np.sum(weights)

        # Weighted AL centroid position
        position = np.sum(weights * x) / total_weight

        # Formal uncertainty of the weighted mean
        position_error = 1.0 / np.sqrt(total_weight)

        # Weighted mean observation time
        mean_time = np.sum(weights * t) / total_weight

        # Weighted circular mean scan position angle
        S = np.sum(weights * np.sin(theta))
        C = np.sum(weights * np.cos(theta))
        mean_angle = np.arctan2(S, C)

        return {
            'transit_id': group['transit_id'].iloc[0],
            'obs_time_rjd': mean_time,
            'centroid_pos_al': position,
            'centroid_pos_error_al': position_error,
            'scan_pos_angle': mean_angle,
            'parallax_factor_al': group['parallax_factor_al'].iloc[0],
        }

    # Produce exactly one output row per surviving transit
    binned_df = pd.DataFrame([
        bin_transit(group)
        for _, group in df_filtered.groupby('transit_id', sort=False)
    ])

    # Restore chronological ordering
    binned_df = binned_df.sort_values('obs_time_rjd', ignore_index=True)

    print(len(binned_df), 'observations after binning')

    # move transit_id column to last before saving
    binned_df['transit_id'] = binned_df.pop('transit_id')

    if output_file is not None:
        file = ''.join(output_file.split('.')[:-1]) + '.bin.txt'
        print('saving to', file)
        save_table(file, binned_df)
        if write_ra_dec:
            line_prepender(file, f'# RA: {RA[0]}')
            line_prepender(file, f'# DEC: {DEC[0]}')

    return (RA, DEC), df_agis, binned_df

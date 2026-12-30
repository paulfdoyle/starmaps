#!/usr/bin/env python3
"""Audit the local catalog without downloading or changing source data."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

import astropy.units as u
import numpy as np
import pandas as pd
from astropy.coordinates import SkyCoord

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from starmaps.catalog import load_catalog
from starmaps.reference_catalog import read_heasarc_catalog


def compare_reference(raw, reference_path, stars):
    reference = read_heasarc_catalog(reference_path)
    merged = raw.merge(reference, on='hr', suffixes=('_local', '_reference'))
    local = SkyCoord(ra=merged.ra_decdeg.to_numpy(float) * u.deg,
                     dec=merged.dec_decdeg.to_numpy(float) * u.deg)
    source = SkyCoord(ra=merged.ra.to_numpy(float) * u.deg,
                      dec=merged.dec.to_numpy(float) * u.deg)
    sep = local.separation(source).arcsec
    magnitude_difference = abs(merged.mag - merged.vmag)
    mismatched = magnitude_difference > 0.100001
    missing_photometry = merged.mag.isna() & merged.vmag.notna()
    parallax_rows = (merged.parallax > 0) & (merged.plx > 0)
    expected_recovery = set(merged.loc[missing_photometry & (merged.vmag <= 6.5), 'hr'].astype(int))
    sky = stars.loc[stars.mag <= 6.5]
    sky_hr = set(sky.hr.astype(int))
    reference_bright = set(reference.loc[reference.vmag <= 6.5, 'hr'].astype(int))
    raw_hr = set(raw.hr.astype(int))
    exclusions = [
        {'hr': hr, 'reason': ('missing local HR entry' if hr not in raw_hr
                             else 'existing local magnitude exceeds 6.5; retained pending photometry review')}
        for hr in sorted(reference_bright - sky_hr)
    ]
    return {
        'file': reference_path.name,
        'url': 'https://heasarc.gsfc.nasa.gov/FTP/heasarc/dbase/tdat_files/heasarc_bsc5p.tdat.gz',
        'sha256': hashlib.sha256(reference_path.read_bytes()).hexdigest(),
        'rows': len(reference), 'matched_hr_rows': len(merged),
        'missing_hr_ids': sorted(set(reference.hr.astype(int)) - set(raw.hr.astype(int))),
        'j2000_position_separation_arcsec': {
            'median': float(np.nanmedian(sep)), 'max': float(np.nanmax(sep)),
            'count_gt_1': int((sep > 1).sum()),
        },
        'magnitude_difference_gt_0_1_count': int(mismatched.sum()),
        'magnitude_difference_gt_0_1_hr_ids': merged.loc[mismatched, 'hr'].astype(int).tolist(),
        'magnitude_difference_max': float(magnitude_difference.max()),
        'missing_local_mag_with_reference_available_count': int(missing_photometry.sum()),
        'missing_local_mag_reference_le_6_5_count': int((missing_photometry & (merged.vmag <= 6.5)).sum()),
        'runtime_bright_photometry_recovered_hr_ids': sorted(expected_recovery & sky_hr),
        'runtime_bright_photometry_still_missing_hr_ids': sorted(expected_recovery - sky_hr),
        'reference_bright_rows': len(reference_bright),
        'reference_bright_rows_in_sun_sky': len(reference_bright & sky_hr),
        'remaining_reference_bright_exclusions': exclusions,
        'local_to_reference_positive_parallax_ratio_median': float(
            (merged.loc[parallax_rows, 'plx'] / merged.loc[parallax_rows, 'parallax']).median()),
        'interpretation': 'Missing bright photometry is supplied at runtime by HR. Existing magnitudes are preserved; remaining coverage differences are listed explicitly.',
    }


def audit(path, reference_path=None):
    raw = pd.read_json(path)
    stars = load_catalog(path, reference_path=reference_path)
    numeric = raw.apply(lambda column: pd.to_numeric(column, errors='coerce'))
    markers = numeric.hip.isin([99998, 99999])
    regular = numeric.loc[~markers]
    required = ['ra_decdeg', 'dec_decdeg', 'mag', 'dist']
    invalid = (~np.isfinite(regular[required]).all(axis=1)
               | ~regular.ra_decdeg.between(0, 360, inclusive='left')
               | ~regular.dec_decdeg.between(-90, 90) | (regular.dist <= 0))
    valid = regular.loc[~invalid]
    eq = SkyCoord(ra=valid.ra_decdeg.to_numpy(float) * u.deg,
                  dec=valid.dec_decdeg.to_numpy(float) * u.deg)
    gal = SkyCoord(l=valid.GLON.to_numpy(float) * u.deg,
                   b=valid.GLAT.to_numpy(float) * u.deg, frame='galactic')
    sep = eq.separation(gal.icrs).arcsec
    residual = valid.mag - (valid.absmag + 5 * np.log10(valid.dist) - 5)
    old_columns = ['hip', 'mag', 'ra_decdeg', 'dec_decdeg', 'plx', 'pmra', 'pmdec',
                   'dist', 'absmag', 'kR', 'kG', 'kB', 'x', 'y', 'z', 'GLON',
                   'GLAT', 'C', 'sy_pnum', 'proper', 'info', 'name_constellation', 'lum']
    old_retained = raw[old_columns].replace('', np.nan).notna().all(axis=1)
    report = {
        'catalog': path.name,
        'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
        'status': 'Internal consistency audited; source accuracy and completeness need verification',
        **stars.attrs,
        'previous_loader_retained_rows': int(old_retained.sum()),
        'renderable_stars_mag_le_6_5': int((stars.mag <= 6.5).sum()),
        'renderable_stars_mag_gt_6_5': int((stars.mag > 6.5).sum()),
        'stars_without_hip_retained': int((stars.hip < 0).sum()),
        'rejected_hr_ids': regular.loc[~regular.hr.isin(stars.hr), 'hr'].astype(int).tolist(),
        'galactic_vs_equatorial_separation_arcsec': {
            'median': float(np.nanmedian(sep)), 'p95': float(np.nanpercentile(sep, 95)),
            'max': float(np.nanmax(sep)),
        },
        'stored_xyz_negative_declination_positive_z': int(((valid.dec_decdeg < 0) & (valid.z > 0)).sum()),
        'distance_modulus_abs_residual_mag': {
            'median': float(np.nanmedian(abs(residual))),
            'max': float(np.nanmax(abs(residual))),
            'count_gt_0_1': int((abs(residual) > 0.1).sum()),
        },
        'review_notes': [
            'Original x/y/z are unused: many negative declinations have positive z.',
            'RA/Dec are assumed J2000, approximated as ICRS; epoch/frame provenance needs confirmation.',
            'Rounded Galactic coordinates are cross-checks, not rendering inputs.',
            'Distance-modulus agreement is internal consistency, not independent distance validation.',
            'plx units and merge provenance must be established before parallax can validate distances.',
            'info prose was generated by legacy ChatGPT scripts and contains factual contradictions.',
            'Sky-only stars have unit directions but no physical position or inferred distance.',
            'Missing bright photometry is recovered; existing source photometry differences and absent HR entries remain explicit exclusions.',
            'Close doubles, variables, extinction, limiting magnitude and viewing conditions affect naked-eye appearance.',
        ],
    }
    if reference_path is not None:
        report['heasarc_bsc5p_comparison'] = compare_reference(numeric, reference_path, stars)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--catalog', type=Path, default=ROOT / 'data/processed/updated_merged_star_exo_data.json')
    parser.add_argument('--reference', type=Path, default=ROOT / 'data/raw/heasarc_bsc5p.tdat.gz')
    parser.add_argument('--output', type=Path, help='Write report JSON; default prints to stdout')
    args = parser.parse_args()
    report = json.dumps(audit(args.catalog, args.reference), indent=2, allow_nan=False) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(report)
        print(f'Wrote {args.output}')
    else:
        print(report, end='')


if __name__ == '__main__':
    main()

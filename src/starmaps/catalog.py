"""Prepare physical positions and independent sky directions from local catalogs."""

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd
import astropy.units as u
from astropy.coordinates import SkyCoord

from starmaps.reference_catalog import DEFAULT_BSC_REFERENCE, read_heasarc_catalog


def sky_view_rotation(ra_deg, dec_deg):
    """World-to-view rotation: target centered, celestial north up, east left.

    World axes are Galactic; camera axes are screen right, screen down, forward.
    The determinant is +1, so the view cannot mirror a constellation.
    """
    ra, dec = np.radians([ra_deg, dec_deg])
    forward = np.array([np.cos(dec) * np.cos(ra), np.cos(dec) * np.sin(ra), np.sin(dec)])
    east = np.array([-np.sin(ra), np.cos(ra), 0.])
    north = np.cross(forward, east)
    basis = SkyCoord(ra=[0, 90, 0] * u.deg, dec=[0, 0, 90] * u.deg,
                     frame='icrs').galactic.cartesian.xyz.value
    return np.array([-basis @ east, -basis @ north, basis @ forward])


def load_catalog(path, *, reference_path=DEFAULT_BSC_REFERENCE):
    """Return stars with valid directions and photometry, even without distance.

    RA/Dec are catalog J2000 directions, approximated as ICRS. The stored x/y/z
    and rounded GLON/GLAT are deliberately not used as authoritative positions.
    Missing bright-star photometry is filled by HR from the pinned BSC source;
    existing magnitudes are preserved. Pass reference_path=None to disable this.
    Unknown distances and physical x/y/z stay NaN. Unit direction_x/y/z are
    available for every row. No input file is modified; counts are in df.attrs.
    """
    df = pd.read_json(path)
    input_rows = len(df)
    required = ['ra_decdeg', 'dec_decdeg', 'mag']
    missing = set(required) - set(df.columns)
    if missing:
        raise ValueError(f"Catalog lacks required columns: {', '.join(sorted(missing))}")
    numeric_defaults = {
        'dist': np.nan, 'hip': np.nan, 'hr': np.nan, 'plx': np.nan, 'pmra': np.nan,
        'pmdec': np.nan, 'absmag': np.nan, 'kR': 1., 'kG': 1., 'kB': 1.,
        'C': -1, 'sy_pnum': 0, 'lum': np.nan,
    }
    for column in required + list(numeric_defaults):
        df[column] = pd.to_numeric(df.get(column, numeric_defaults.get(column)), errors='coerce')
    df['magnitude_source'] = 'local merged catalog: mag'
    supplemented = pd.Series(False, index=df.index)
    if reference_path is not None:
        reference = read_heasarc_catalog(reference_path).set_index('hr')
        source_mag = df.hr.map(reference.vmag)
        supplemented = ~np.isfinite(df.mag) & np.isfinite(source_mag) & (source_mag <= 6.5)
        df.loc[supplemented, 'mag'] = source_mag[supplemented]
        checksum = hashlib.sha256(Path(reference_path).read_bytes()).hexdigest()
        df.loc[supplemented, 'magnitude_source'] = [
            f'HEASARC BSC5P (V/50/catalog): HR {int(hr)} vmag; sha256:{checksum}'
            for hr in df.loc[supplemented, 'hr']
        ]
        # Only supplemented stars may borrow missing directions; never replace
        # valid, more precise local coordinates or infer a distance from BSC.
        for column, source_column, lower, upper in [
            ('ra_decdeg', 'ra', 0, 360), ('dec_decdeg', 'dec', -90, 90),
        ]:
            invalid = ~np.isfinite(df[column]) | ~df[column].between(lower, upper)
            if column == 'ra_decdeg':
                invalid |= df[column] == 360
            fill = supplemented & invalid
            df.loc[fill, column] = df.loc[fill, 'hr'].map(reference[source_column])
    # These are reference markers appended to this file, not catalog stars.
    markers = df.hip.isin([99998, 99999])
    valid = (np.isfinite(df[required]).all(axis=1)
             & df.ra_decdeg.between(0, 360, inclusive='left')
             & df.dec_decdeg.between(-90, 90))
    rejected = int((~valid & ~markers).sum())
    df = df.loc[valid & ~markers].copy()
    if df.empty:
        raise ValueError('Catalog has no stars with valid RA, Dec and magnitude')
    df['distance_known'] = np.isfinite(df.dist) & (df.dist > 0)
    df.loc[~df.distance_known, ['dist', 'absmag']] = np.nan
    for column, default in [('proper', ''), ('info', ''), ('name_constellation', '')]:
        df[column] = df.get(column, pd.Series(default, index=df.index)).fillna(default).astype(str)
    # Preserve unidentified stars; negative internal IDs cannot collide with HIP IDs.
    fallback_ids = -df.hr.where(np.isfinite(df.hr) & (df.hr > 0),
                                pd.Series(1000000 + np.arange(len(df)), index=df.index))
    df['hip'] = df.hip.fillna(fallback_ids)
    unnamed = df.proper.str.strip().eq('')
    df.loc[unnamed, 'proper'] = [
        f'HR {int(hr)}' if np.isfinite(hr) else f'Catalog row {index}'
        for index, hr in df.loc[unnamed, 'hr'].items()
    ]
    for column, default in numeric_defaults.items():
        if np.isfinite(default):
            df[column] = df[column].fillna(default)
    missing_abs = ~np.isfinite(df.absmag) & df.distance_known
    df.loc[missing_abs, 'absmag'] = (df.loc[missing_abs, 'mag']
                                   - 5 * np.log10(df.loc[missing_abs, 'dist']) + 5)
    eq = SkyCoord(ra=df.ra_decdeg.to_numpy(float) * u.deg,
                  dec=df.dec_decdeg.to_numpy(float) * u.deg, frame='icrs')
    gal = eq.galactic
    df['GLON'], df['GLAT'] = gal.l.deg, gal.b.deg
    directions = gal.cartesian.xyz.value
    df['direction_x'], df['direction_y'], df['direction_z'] = directions
    df['x'], df['y'], df['z'] = directions * df.dist.to_numpy(float)[None, :]
    # Membership comes from sky boundaries, never generated descriptive prose.
    df['name_constellation'] = eq.get_constellation(short_name=True)
    df.attrs.update(input_rows=input_rows, rejected_rows=rejected,
                    reference_markers=int(markers.sum()), loaded_rows=len(df),
                    supplemented_photometry_rows=int(supplemented.loc[df.index].sum()),
                    external_eligible_rows=int(df.distance_known.sum()),
                    sky_only_rows=int((~df.distance_known).sum()))
    return df

import hashlib
import json
import unittest
from pathlib import Path

import astropy.units as u
import numpy as np
from astropy.coordinates import SkyCoord

from scripts.validate_catalog import audit
from starmaps.reference_catalog import read_heasarc_catalog
import pandas as pd
from starmaps.catalog import load_catalog
from starmaps.bco1 import galactic_to_equatorial_proper


ROOT = Path(__file__).resolve().parents[1]


class ReferenceCatalogTests(unittest.TestCase):
    def test_every_missing_bright_magnitude_is_recovered_by_hr(self):
        reference = read_heasarc_catalog(ROOT / 'data/raw/heasarc_bsc5p.tdat.gz').set_index('hr')
        path = ROOT / 'data/processed/updated_merged_star_exo_data.json'
        raw = pd.read_json(path)
        for column in ['hr', 'mag', 'dist', 'ra_decdeg', 'dec_decdeg']:
            raw[column] = pd.to_numeric(raw[column], errors='coerce')
        expected = set(raw.loc[raw.mag.isna() & (raw.hr.map(reference.vmag) <= 6.5), 'hr'].astype(int))
        self.assertEqual(len(expected), 51)
        stars = load_catalog(path).set_index('hr')
        recovered = stars.loc[sorted(expected)]
        self.assertEqual(set(stars.loc[stars.magnitude_source.str.startswith('HEASARC')].index), expected)
        np.testing.assert_array_equal(recovered.mag, reference.loc[sorted(expected), 'vmag'])
        self.assertTrue((recovered.mag <= 6.5).all())
        self.assertFalse(recovered.distance_known.any())
        self.assertTrue(recovered[['dist', 'absmag', 'x', 'y', 'z']].isna().all().all())
        self.assertTrue(recovered.magnitude_source.str.contains('sha256:122628cde2d8bedf', regex=False).all())
        # Existing photometry and precise local directions must survive the fill.
        original = raw.loc[raw.hr.isin(stars.index)].set_index('hr')
        known_mag = original.mag.notna()
        np.testing.assert_array_equal(stars.loc[original.index[known_mag], 'mag'], original.loc[known_mag, 'mag'])
        np.testing.assert_array_equal(recovered.ra_decdeg, original.loc[sorted(expected), 'ra_decdeg'])
        np.testing.assert_array_equal(recovered.dec_decdeg, original.loc[sorted(expected), 'dec_decdeg'])

    def test_catalog_completeness_accounts_for_remaining_reference_differences(self):
        report = audit(ROOT / 'data/processed/updated_merged_star_exo_data.json',
                       ROOT / 'data/raw/heasarc_bsc5p.tdat.gz')
        coverage = report['heasarc_bsc5p_comparison']
        self.assertEqual(coverage['runtime_bright_photometry_still_missing_hr_ids'], [])
        self.assertEqual(len(coverage['runtime_bright_photometry_recovered_hr_ids']), 51)
        self.assertEqual(coverage['reference_bright_rows'], 8404)
        self.assertEqual(coverage['reference_bright_rows_in_sun_sky'], 8307)
        exclusions = coverage['remaining_reference_bright_exclusions']
        self.assertEqual(len(exclusions), 97)
        self.assertEqual([row['hr'] for row in exclusions if row['reason'] == 'missing local HR entry'], [596])
        self.assertEqual(len(report['rejected_hr_ids']), report['rejected_rows'])

    def test_rendered_directions_agree_with_pinned_bsc_source(self):
        path = ROOT / 'data/raw/heasarc_bsc5p.tdat.gz'
        manifest = json.loads((ROOT / 'data/raw/heasarc_bsc5p.source.json').read_text())
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), manifest['sha256'])
        reference = read_heasarc_catalog(path)
        self.assertEqual(len(reference), 9110)
        stars = load_catalog(ROOT / 'data/processed/updated_merged_star_exo_data.json')
        joined = stars.merge(reference, on='hr', suffixes=('_local', '_reference'))
        self.assertEqual(len(joined), len(stars))
        # Use the independent trigonometric converter, not the loader's Astropy path.
        ra, dec = galactic_to_equatorial_proper(joined.GLON.to_numpy(float), joined.GLAT.to_numpy(float))
        rendered = SkyCoord(ra=ra * u.deg, dec=dec * u.deg)
        source = SkyCoord(ra=joined.ra.to_numpy(float) * u.deg, dec=joined.dec.to_numpy(float) * u.deg)
        self.assertLess(float(np.max(rendered.separation(source).arcsec)), 0.7)


if __name__ == '__main__':
    unittest.main()

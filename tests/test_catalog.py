import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from astropy.coordinates import SkyCoord
import astropy.units as u

from starmaps.catalog import load_catalog, sky_view_rotation


CATALOG = Path(__file__).resolve().parents[1] / 'data/processed/updated_merged_star_exo_data.json'


class CatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stars = load_catalog(CATALOG)

    def test_catalog_retains_unnamed_stars_and_excludes_reference_markers(self):
        self.assertEqual(self.stars.attrs, dict(input_rows=9111, rejected_rows=30,
                                              reference_markers=2, loaded_rows=9079,
                                              supplemented_photometry_rows=51,
                                              external_eligible_rows=9028, sky_only_rows=51))
        self.assertEqual(int((self.stars.mag <= 6.5).sum()), 8390)
        self.assertEqual(int((self.stars.hip < 0).sum()), 82)
        self.assertTrue(self.stars.hip.is_unique)
        self.assertFalse(self.stars.hip.isin([99998, 99999]).any())
        physical = self.stars.loc[self.stars.distance_known]
        np.testing.assert_allclose(np.linalg.norm(physical[['x', 'y', 'z']], axis=1),
                                   physical.dist, rtol=1e-12)
        np.testing.assert_allclose(np.linalg.norm(self.stars[['direction_x', 'direction_y', 'direction_z']], axis=1),
                                   1., atol=1e-12)
        sky_only = self.stars.loc[~self.stars.distance_known]
        self.assertTrue(sky_only[['dist', 'absmag', 'x', 'y', 'z']].isna().all().all())

    def test_missing_optional_metadata_does_not_remove_a_star(self):
        rows = [dict(ra_decdeg=266.4051, dec_decdeg=-28.936175, mag=1, dist=10,
                     proper='', info='', name_constellation='', x=999, y=999, z=999),
                dict(ra_decdeg=10, dec_decdeg=100, mag=1, dist=10),
                dict(ra_decdeg=10, dec_decdeg=0, mag=1, dist=-1)]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'catalog.json'
            path.write_text(json.dumps(rows))
            stars = load_catalog(path, reference_path=None)
        self.assertEqual(len(stars), 2)
        self.assertEqual(stars.attrs['rejected_rows'], 1)
        # Published Galactic-center J2000 direction should lie along Galactic +X.
        np.testing.assert_allclose(stars[['x', 'y', 'z']].to_numpy(float)[0], [10, 0, 0], atol=2e-5)
        self.assertEqual(stars.name_constellation.iloc[0], 'Sgr')
        self.assertAlmostEqual(stars.absmag.iloc[0], 1)
        self.assertFalse(stars.distance_known.iloc[1])
        self.assertTrue(np.isnan(stars.dist.iloc[1]))

    def test_distance_is_optional_for_sky_catalog(self):
        rows = [dict(ra_decdeg=10, dec_decdeg=-20, mag=4)]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'catalog.json'
            path.write_text(json.dumps(rows))
            stars = load_catalog(path, reference_path=None)
        self.assertEqual(len(stars), 1)
        self.assertEqual(stars.attrs['external_eligible_rows'], 0)
        self.assertEqual(stars.attrs['sky_only_rows'], 1)
        self.assertTrue(stars[['dist', 'absmag', 'x', 'y', 'z']].isna().all().all())

    def test_orion_pair_separations_survive_data_pipeline(self):
        hips = [25930, 26311, 26727, 24436, 27989, 25336, 27366]
        source = {int(row['hip']): row for row in json.loads(CATALOG.read_text())
                  if row.get('hip') in hips}
        stars = self.stars.set_index('hip').loc[hips]
        xyz = stars[['x', 'y', 'z']].to_numpy(float)
        unit = xyz / np.linalg.norm(xyz, axis=1)[:, None]
        ra = np.radians([source[hip]['ra_decdeg'] for hip in hips])
        dec = np.radians([source[hip]['dec_decdeg'] for hip in hips])
        eq = np.column_stack((np.cos(dec) * np.cos(ra), np.cos(dec) * np.sin(ra), np.sin(dec)))
        np.testing.assert_allclose(unit @ unit.T, eq @ eq.T, atol=1e-12)
        self.assertTrue(stars.name_constellation.eq('Ori').all())

    def test_north_up_east_left_camera_is_not_mirrored(self):
        rotation = sky_view_rotation(84, -2)
        np.testing.assert_allclose(rotation @ rotation.T, np.eye(3), atol=1e-12)
        self.assertAlmostEqual(np.linalg.det(rotation), 1)
        directions = SkyCoord(ra=[84, 85, 84] * u.deg, dec=[-2, -2, -1] * u.deg,
                              frame='icrs').galactic.cartesian.xyz.value.T
        view = directions @ rotation.T
        np.testing.assert_allclose(view[0], [0, 0, 1], atol=1e-12)
        self.assertLess(view[1, 0], 0)  # increasing RA (east) goes left
        self.assertLess(view[2, 1], 0)  # increasing Dec (north) goes up


if __name__ == '__main__':
    unittest.main()

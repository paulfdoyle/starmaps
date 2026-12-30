"""Small offline fixtures for the normalized catalogue measurement contract."""

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

HAS_ARROW = importlib.util.find_spec('pyarrow') is not None
if HAS_ARROW:
    import pyarrow as pa
    import pyarrow.parquet as pq
    from starmaps.normalized_catalog import normalized_tables, verify_tables, distance_policy, photometric_scope, normalize_hipparcos
    from starmaps.hipparcos_download import ROOT, parse_hipparcos_file, file_sha256


@unittest.skipUnless(HAS_ARROW, 'Install requirements-catalog.txt for catalogue normalization tests')
class NormalizedCatalogTests(unittest.TestCase):
    def setUp(self):
        root = ROOT / 'data/raw/fixtures/hipparcos'
        self.stars = parse_hipparcos_file(root / 'hip_main.dat', root / 'ReadMe')

    def test_native_values_all_fields_nulls_bands_and_epoch_survive(self):
        self.stars['Vmag'].mask[0] = True
        self.stars['CombMag'][1] = '*'
        self.stars['m_Hpmag'][1] = 'B'
        tables = normalized_tables(self.stars)
        checks = verify_tables(tables)
        self.assertEqual(checks['source_records'], 5)
        self.assertEqual(checks['all_native_fields_retained'], 78)
        self.assertEqual(checks['photometric_records'], 20)
        self.assertEqual(tables['astrometry'].schema.field('parallax_mas').metadata[b'unit'], b'mas')
        self.assertEqual(tables['astrometry']['reference_epoch_jyear'].to_pylist(), [1991.25] * 5)
        photo = tables['photometry'].to_pylist()
        self.assertIsNone(photo[0]['magnitude'])
        self.assertEqual(photo[1]['scope'], 'combined')
        self.assertEqual(photo[6]['scope'], 'component')
        self.assertEqual(photo[6]['component_label'], 'B')
        self.assertIsNone(photo[0]['error_mag'])  # No fabricated V uncertainty.
        self.assertEqual(tables['source_measurements']['Vmag'].null_count, 1)

    def test_parquet_preserves_every_table_value_type_and_metadata(self):
        tables = normalized_tables(self.stars)
        with tempfile.TemporaryDirectory() as directory:
            for name, table in tables.items():
                path = Path(directory) / f'{name}.parquet'
                pq.write_table(table, path, compression='snappy')
                self.assertTrue(table.equals(pq.read_table(path), check_metadata=True), name)

    def test_distance_policy_has_correct_units_threshold_and_null_behavior(self):
        self.assertEqual(distance_policy(100, 1), (10, 0.1, 'accepted_snr10'))
        self.assertEqual(distance_policy(10, 1), (100, 10, 'accepted_snr10'))
        for parallax, error, status in [(None, 1, 'missing_parallax'), (-1, 1, 'nonpositive_parallax'),
                (0, 1, 'nonpositive_parallax'), (10, None, 'missing_or_invalid_error'),
                (10, 0, 'missing_or_invalid_error'), (9.99, 1, 'low_snr')]:
            self.assertEqual(distance_policy(parallax, error), (None, None, status))

    def test_scopes_are_not_assumed_single_when_unspecified(self):
        self.assertEqual(photometric_scope(None), ('unspecified', None))
        self.assertEqual(photometric_scope('*'), ('combined', None))
        self.assertEqual(photometric_scope('-'), ('multiple_uncorrected', None))
        self.assertEqual(photometric_scope('B'), ('component', 'B'))

    def test_large_numeric_ids_are_exact_across_normalization_and_parquet(self):
        # Contract test for future catalogues, not a real HIP identifier.
        value = 9007199254740993
        self.stars['HIP'][0] = self.stars['HIP_repeat'][0] = value
        tables = normalized_tables(self.stars)
        self.assertEqual(tables['sources']['source_numeric_id'].type, pa.uint64())
        self.assertEqual(tables['sources']['source_numeric_id'][0].as_py(), value)
        self.assertEqual(tables['sources']['source_id'][0].as_py(), str(value))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'source.parquet'
            pq.write_table(tables['sources'], path)
            self.assertEqual(pq.read_table(path)['source_numeric_id'][0].as_py(), value)

    def test_broken_cross_table_keys_photometry_and_astrometry_are_rejected(self):
        tables = normalized_tables(self.stars)
        for name in ('astrometry', 'distances', 'photometry'):
            changed = dict(tables)
            changed[name] = tables[name].slice(1)
            with self.subTest(name=name), self.assertRaises(ValueError):
                verify_tables(changed)
        changed = dict(tables)
        table = tables['astrometry']
        i = table.schema.get_field_index('pm_ra_cosdec_mas_per_year')
        changed['astrometry'] = table.set_column(i, table.schema.field(i), pa.array([999.] * 5))
        with self.assertRaisesRegex(ValueError, 'Source astrometry mismatch'):
            verify_tables(changed)

    def test_unverified_or_checksum_changed_snapshot_never_publishes_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            snapshot = root / 'source'
            snapshot.mkdir()
            manifest = {'catalog_id': 'I/239', 'table': 'hip_main.dat', 'status': 'unverified', 'files': {}}
            (snapshot / 'manifest.json').write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, 'verified complete'):
                normalize_hipparcos(snapshot, output_dir=root / 'output')
            manifest.update(status='verified_source_complete_candidate_only', files={'catalog.ecsv.gz': {'sha256': 'wrong'}})
            (snapshot / 'catalog.ecsv.gz').write_bytes(b'changed source')
            (snapshot / 'manifest.json').write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, 'checksum/path mismatch'):
                normalize_hipparcos(snapshot, output_dir=root / 'output')
            self.assertFalse((root / 'output').exists())


if __name__ == '__main__':
    unittest.main()

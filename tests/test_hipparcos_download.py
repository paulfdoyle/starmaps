"""Offline transport, source fidelity and complete-selection tests for Hipparcos."""

import io
import gzip
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

from astropy.table import Table
import astropy.units as u
import numpy as np

from starmaps import hipparcos_download as hip
from starmaps.catalog_download import DEFAULT_BSC_REFERENCE, assert_table_roundtrip


FIXTURE = hip.ROOT / 'data/raw/fixtures/hipparcos'
VALIDATE_TABLE = hip.validate_hipparcos_table


def validate_fixture(table):
    return VALIDATE_TABLE(table, expected_rows=5, expected_hip_ids={1, 2, 3, 4, 5})


class HipparcosParserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.table = hip.parse_hipparcos_file(FIXTURE / 'hip_main.dat', FIXTURE / 'ReadMe')
        cls.raw = (FIXTURE / 'hip_main.dat').read_bytes()
        cls.readme = (FIXTURE / 'ReadMe').read_text()

    def test_native_fields_units_masks_and_coordinate_epoch_are_preserved(self):
        table = self.table
        provenance = json.loads((FIXTURE / 'source.json').read_text())
        for name, checksum in provenance['files'].items():
            self.assertEqual(hip.file_sha256(FIXTURE / name), checksum)
        self.assertEqual(len(table.colnames), 78)
        self.assertEqual(table.meta['coordinates']['reference_epoch_jyear'], 1991.25)
        self.assertEqual(table['pmRA'].unit, u.mas / u.yr)
        self.assertEqual(table['F1'].unit, u.percent)
        self.assertEqual(table['rho'].unit, u.arcsec)
        self.assertEqual(table['Period'].unit, u.d)
        self.assertEqual(table['HIP'].dtype.kind, 'i')
        np.testing.assert_array_equal(table['HIP'], table['HIP_repeat'])
        self.assertAlmostEqual(table['RAdeg'][0], 0.00091185)
        self.assertAlmostEqual(table['Plx'].quantity[0].to_value(u.arcsec), 0.00354)
        self.assertEqual(table['Vmag'][0], 9.10)
        self.assertNotEqual(table['Vmag'][0], table['Hpmag'][0])
        self.assertTrue(table['Period'].mask.all())
        self.assertEqual(table['Plx'].meta['source_field'], 'H11')
        self.assertEqual(table['Plx'].meta['source_unit'], 'mas')
        self.assertEqual(table['HIP_repeat'].meta['source_label'], '---')

    def test_all_columns_metadata_and_masks_survive_compressed_ecsv(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'catalog.ecsv.gz'
            with gzip.open(path, 'wt', encoding='utf-8') as stream:
                self.table.write(stream, format='ascii.ecsv')
            self.assertEqual(path.read_bytes()[:2], b'\x1f\x8b')
            restored = Table.read(path, format='ascii.ecsv')
            assert_table_roundtrip(self.table, restored)

    def test_small_response_cannot_be_accepted_as_complete(self):
        with self.assertRaisesRegex(ValueError, 'expected 118218 rows, received 5'):
            hip.validate_hipparcos_table(self.table)

    def test_full_size_with_noncontiguous_ids_is_valid_but_missing_extra_or_duplicate_rows_fail(self):
        table = self.table[np.arange(hip.EXPECTED_ROWS) % len(self.table)]
        ids = np.array(sorted(hip.reference_hip_ids()))
        table['HIP'][:] = ids
        table['HIP_repeat'][:] = ids
        report = hip.validate_hipparcos_table(table)
        self.assertEqual(report['rows'], 118218)
        self.assertEqual(report['unique_hip_ids'], 118218)
        self.assertEqual(report['hip_max'], 120416)
        with self.assertRaisesRegex(ValueError, 'Incomplete'):
            hip.validate_hipparcos_table(table[:-1])
        with self.assertRaisesRegex(ValueError, 'Incomplete'):
            hip.validate_hipparcos_table(table[np.r_[np.arange(len(table)), 0]])
        original = int(ids[-1])
        absent = min(set(range(1, 120417)) - set(ids))
        table['HIP'][-1] = table['HIP_repeat'][-1] = absent
        with self.assertRaisesRegex(ValueError, 'membership mismatch'):
            hip.validate_hipparcos_table(table)
        table['HIP'][-1] = table['HIP_repeat'][-1] = original
        table['HIP'][-1] = table['HIP'][0]
        table['HIP_repeat'][-1] = table['HIP_repeat'][0]
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            hip.validate_hipparcos_table(table)

    def test_exact_membership_reference_matches_original_vizier_response(self):
        provenance = json.loads((FIXTURE / 'membership.source.json').read_text())
        for name, checksum in provenance['files'].items():
            self.assertEqual(hip.file_sha256(FIXTURE / name), checksum)
        table = Table.read(FIXTURE / 'membership.vot.gz', format='votable')
        self.assertEqual(len(table), 118218)
        self.assertEqual(set(map(int, table['HIP'])), hip.reference_hip_ids())
        self.assertNotEqual(hip.reference_hip_ids(), set(range(1, 118219)))
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / 'hip_ids.txt.gz').write_bytes(gzip.compress(b'1\n2\n'))
            with patch.object(hip, 'MEMBERSHIP_REFERENCE_DIR', Path(directory)):
                with self.assertRaisesRegex(ValueError, 'checksum mismatch'):
                    hip.reference_hip_ids()

    def test_missing_directions_photometry_and_nonpositive_parallaxes_are_retained(self):
        table = self.table.copy()
        table['RAdeg'].mask[0] = table['DEdeg'].mask[0] = True
        table['Vmag'].mask[1] = True
        table['Plx'][2:4] = [-1, 0]
        table['Plx'].mask[4] = True
        report = validate_fixture(table)
        self.assertEqual(report['rows'], 5)
        self.assertEqual(report['missing_direction_rows'], 1)
        self.assertEqual(report['direction_and_vmag_rows'], 3)
        self.assertEqual(report['nonpositive_parallax_rows'], 2)
        self.assertEqual(report['masked_values']['Plx'], 1)
        self.assertEqual(table['Plx'][2], -1)

    def test_bad_ids_units_coordinates_and_wrong_catalogue_fail(self):
        mutations = [
            ('repeated', lambda t: t['HIP_repeat'].__setitem__(0, 99)),
            ('masked', lambda t: t['HIP'].mask.__setitem__(0, True)),
            ('float', lambda t: t.replace_column('HIP', t['HIP'].astype(float))),
            ('unit', lambda t: setattr(t['Plx'], 'unit', u.arcsec)),
            ('RA', lambda t: t['RAdeg'].__setitem__(0, 360)),
            ('Dec', lambda t: t['DEdeg'].__setitem__(0, -91)),
            ('missing pair', lambda t: t['RAdeg'].mask.__setitem__(0, True)),
            ('catalogue', lambda t: t['Catalog'].__setitem__(0, 'T')),
            ('nonfinite', lambda t: t['Vmag'].__setitem__(0, np.nan)),
        ]
        for name, mutate in mutations:
            with self.subTest(name=name):
                table = self.table.copy()
                mutate(table)
                with self.assertRaises(ValueError):
                    validate_fixture(table)

    def test_changed_schema_truncated_invalid_and_appended_source_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'hip_main.dat'
            readme = Path(directory) / 'ReadMe'
            for content in [self.raw[:-1], self.raw + b'junk', self.raw.replace(b'9.10', b'nope', 1),
                            self.raw.replace(b'H|', b'H ', 1), self.raw.replace(b'H|', b'\xff|', 1)]:
                with self.subTest(content=content[:15]):
                    path.write_bytes(content)
                    with self.assertRaises(ValueError):
                        hip.parse_hipparcos_file(path, FIXTURE / 'ReadMe')
            for content in [self.readme.replace('I/239', 'I/311', 1),
                            self.readme.replace('450     118218', '450     118217', 1),
                            self.readme.replace('(H77)', '(H78)', 1)]:
                readme.write_text(content)
                with self.assertRaises(ValueError):
                    hip.read_source_schema(readme)


class FakeResponse(io.BytesIO):
    def __init__(self, data, *, status=200, headers=None, url=hip.SOURCE_BASE_URL + hip.SOURCE_TABLE):
        super().__init__(data)
        self.status = status
        self.headers = headers if headers is not None else {'Content-Length': str(len(data))}
        self.url = url
        self.read_sizes = []

    def geturl(self):
        return self.url

    def read(self, size=-1):
        if size < 0:
            raise AssertionError('Network response must be streamed with bounded reads')
        self.read_sizes.append(size)
        return super().read(size)


class HipparcosTransportTests(unittest.TestCase):
    def test_streaming_and_short_response_retry_preserve_http_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'data'
            complete = FakeResponse(b'complete source', headers={'Content-Length': '15', 'ETag': 'version'})
            opener = Mock(side_effect=[FakeResponse(b'short', headers={'Content-Length': '100'}), complete])
            sleep = Mock()
            with patch.object(hip, 'CHUNK_BYTES', 4):
                info = hip.fetch_file('https://example.test/data', path, max_bytes=100,
                                      opener=opener, sleep=sleep)
            self.assertEqual(path.read_bytes(), b'complete source')
            self.assertEqual(info['attempts'], 2)
            self.assertEqual(info['sha256'], hip.file_sha256(path))
            self.assertEqual(info['response_headers']['ETag'], 'version')
            self.assertTrue(all(size <= 4 for size in complete.read_sizes))
            sleep.assert_called_once_with(1)
            self.assertEqual(opener.call_args.kwargs['timeout'], 30)
            self.assertFalse(path.with_name('data.part').exists())

    def test_size_status_encoding_and_redirect_failures_leave_no_files(self):
        responses = [FakeResponse(b'123', headers={'Content-Length': '1000'}),
                     FakeResponse(b'1234', headers={}), FakeResponse(b'', headers={}),
                     FakeResponse(b'123', status=206), FakeResponse(b'123', url='http://example.test'),
                     FakeResponse(b'123', headers={'Content-Encoding': 'gzip'})]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'data'
            for response in responses:
                with self.subTest(response=response), self.assertRaises(ValueError):
                    hip.fetch_file('https://example.test', path, max_bytes=3,
                                   opener=Mock(return_value=response), sleep=Mock())
                self.assertEqual(list(Path(directory).iterdir()), [])

    def test_transient_and_permanent_errors_and_timeouts_are_bounded(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'data'
            temporary = HTTPError('https://example.test', 503, 'unavailable', {}, io.BytesIO())
            opener = Mock(side_effect=[temporary, FakeResponse(b'ok')])
            info = hip.fetch_file('https://example.test', path, max_bytes=10, opener=opener, sleep=Mock())
            self.assertEqual(info['attempts'], 2)
            path.unlink()
            for error in [HTTPError('https://example.test', 404, 'missing', {}, io.BytesIO()), URLError('timeout')]:
                opener = Mock(side_effect=error)
                with self.assertRaises(OSError):
                    hip.fetch_file('https://example.test', path, max_bytes=10, retries=1, opener=opener, sleep=Mock())
                self.assertEqual(opener.call_count, 1 if isinstance(error, HTTPError) else 2)
                self.assertFalse(path.exists())
            for timeout in [0, -1, np.nan, 121]:
                with self.assertRaises(ValueError):
                    hip.fetch_file('https://example.test', path, max_bytes=10, timeout=timeout)


class HipparcosSnapshotTests(unittest.TestCase):
    def test_candidate_bundle_is_immutable_and_preserves_inputs(self):
        inputs = [hip.DEFAULT_CURRENT_CATALOG, DEFAULT_BSC_REFERENCE, FIXTURE / 'hip_main.dat', FIXTURE / 'ReadMe']
        before = {path: hip.file_sha256(path) for path in inputs}
        with tempfile.TemporaryDirectory() as directory:
            # Only publication mechanics use the five-row fixture. The real CLI
            # and the full-size completeness test above enforce all 118,218 rows.
            with patch.object(hip, 'validate_hipparcos_table', side_effect=validate_fixture):
                first, report = hip.create_hipparcos_snapshot(output_dir=directory,
                                                             input_file=FIXTURE / 'hip_main.dat',
                                                             readme_file=FIXTURE / 'ReadMe')
                manifest = json.loads((first / 'manifest.json').read_text())
                checksums = {path.name: hip.file_sha256(path) for path in first.iterdir()}
                second, _ = hip.create_hipparcos_snapshot(output_dir=directory,
                                                         input_file=FIXTURE / 'hip_main.dat',
                                                         readme_file=FIXTURE / 'ReadMe')
            self.assertNotEqual(first, second)
            self.assertFalse(report['runtime_catalog_changed'])
            self.assertEqual(manifest['acquisition']['hip_main.dat']['mode'], 'local_import')
            for name, info in manifest['files'].items():
                self.assertEqual(hip.file_sha256(first / name), info['sha256'])
            self.assertEqual(checksums, {path.name: hip.file_sha256(path) for path in first.iterdir()})
            restored = Table.read(first / 'catalog.ecsv.gz', format='ascii.ecsv')
            self.assertEqual((first / 'catalog.ecsv.gz').read_bytes()[:2], b'\x1f\x8b')
            self.assertEqual(restored['Plx'].unit, u.mas)
            self.assertEqual((first / 'ReadMe').read_bytes(), (FIXTURE / 'ReadMe').read_bytes())
            self.assertEqual((first / 'hip_main.dat').read_bytes(), (FIXTURE / 'hip_main.dat').read_bytes())
        self.assertEqual(before, {path: hip.file_sha256(path) for path in inputs})

    def test_invalid_source_and_failed_publication_leave_no_partial_snapshots(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'snapshots'
            with self.assertRaisesRegex(ValueError, 'Incomplete'):
                hip.create_hipparcos_snapshot(output_dir=output, input_file=FIXTURE / 'hip_main.dat',
                                              readme_file=FIXTURE / 'ReadMe')
            self.assertEqual(list(output.iterdir()), [])
            with patch.object(hip, 'validate_hipparcos_table', side_effect=validate_fixture), \
                 patch.object(Table, 'write', side_effect=OSError('disk full')):
                with self.assertRaisesRegex(OSError, 'disk full'):
                    hip.create_hipparcos_snapshot(output_dir=output, input_file=FIXTURE / 'hip_main.dat',
                                                  readme_file=FIXTURE / 'ReadMe')
            self.assertEqual(list(output.iterdir()), [])
            with self.assertRaisesRegex(ValueError, 'both --input-file and --readme'):
                hip.create_hipparcos_snapshot(output_dir=output, input_file=FIXTURE / 'hip_main.dat')

    def test_cli_outside_repository_rejects_incomplete_source_and_missing_readme(self):
        script = hip.ROOT / 'scripts/download_catalog.py'
        with tempfile.TemporaryDirectory() as directory:
            arguments = [sys.executable, str(script), '--catalog', 'hipparcos',
                         '--input-file', str(FIXTURE / 'hip_main.dat'), '--output-dir', str(Path(directory) / 'output')]
            result = subprocess.run(arguments + ['--readme', str(FIXTURE / 'ReadMe')], cwd=directory,
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 1)
            self.assertIn('expected 118218 rows', result.stderr)
            self.assertEqual(list((Path(directory) / 'output').iterdir()), [])
            result = subprocess.run(arguments, cwd=directory, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 2)
            self.assertIn('requires both', result.stderr)


if __name__ == '__main__':
    unittest.main()

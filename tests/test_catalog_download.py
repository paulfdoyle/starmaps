import contextlib
import gzip
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

import astropy.units as u
from astropy.table import Table
import numpy as np

from scripts.download_catalog import main as download_main
from starmaps import catalog_download as acquisition


class CatalogDownloadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = acquisition.DEFAULT_BSC_REFERENCE.read_bytes()
        cls.table, cls.header = acquisition.parse_bsc_export(cls.raw)

    def test_complete_source_retains_all_hr_entries_and_51_recovered_stars(self):
        report = acquisition.validate_bsc_table(self.table)
        self.assertEqual(set(map(int, self.table['hr'])), set(range(1, 9111)))
        self.assertEqual(report['stellar_rows'], 9096)
        self.assertEqual(report['nonstellar_rows'], 14)
        self.assertEqual(report['bright_stellar_rows'], 8404)
        missing_mag = set(map(int, self.table['hr'][np.ma.getmaskarray(self.table['vmag'])]))
        self.assertEqual(missing_mag, acquisition.NONSTELLAR_HR_IDS)
        original = json.loads(acquisition.DEFAULT_CURRENT_CATALOG.read_text())
        originally_missing = {int(row['hr']) for row in original if row.get('mag') in ('', None)}
        recovered_bright = originally_missing & set(report['bright_hr_ids'])
        self.assertEqual(len(recovered_bright), 51)
        self.assertTrue({283, 1880, 1949, 8559} <= recovered_bright)
        self.assertIn(596, report['bright_hr_ids'])

    def test_native_units_metadata_and_nullable_identifiers_are_preserved(self):
        self.assertEqual(len(self.table.colnames), 53)
        self.assertEqual(self.table['ra'].unit, u.deg)
        self.assertEqual(self.table['dec'].unit, u.deg)
        self.assertEqual(self.table['parallax'].unit, u.arcsec)
        self.assertEqual(self.table['pmra'].unit, u.arcsec / u.yr)
        self.assertEqual(self.table['vmag'].unit, u.mag)
        self.assertEqual(self.table['m_sep'].unit, u.arcsec)
        self.assertIn(self.table['hd'].dtype.kind, 'iu')
        self.assertGreater(self.table['hd'].mask.sum(), 0)
        self.assertEqual(self.table['ra'].meta['source_declaration'], 'float8:.5f_degree')
        self.assertEqual(self.table.meta['source_metadata']['catalog_bibcode'], '<V/50/catalog>')
        self.assertEqual(self.table.meta['source_metadata']['equinox'], '2000')
        self.assertIn('no ICRS transformation', self.table.meta['coordinates']['ra_dec'])
        # A known anchor catches the arcseconds / milliarcseconds scale error.
        index = int(np.flatnonzero(np.asarray(self.table['hr']) == 2491)[0])
        self.assertAlmostEqual(self.table['parallax'].quantity[index].to_value(u.mas), 375)
        self.assertAlmostEqual(float(self.table['dec'][index]), -16.7161)
        self.assertEqual(float(self.table['vmag'][index]), -1.46)

    def test_completeness_rejects_missing_duplicate_extra_and_noninteger_ids(self):
        with self.assertRaisesRegex(ValueError, 'Incomplete BSC membership'):
            acquisition.validate_bsc_table(self.table[:-1])
        duplicate = self.table.copy()
        duplicate['hr'][0] = duplicate['hr'][1]
        with self.assertRaisesRegex(ValueError, 'Duplicate HR'):
            acquisition.validate_bsc_table(duplicate)
        wrong = self.table.copy()
        wrong['hr'][0] = 99998
        with self.assertRaisesRegex(ValueError, 'unexpected HR'):
            acquisition.validate_bsc_table(wrong)
        wrong = self.table.copy()
        wrong['hr'] = wrong['hr'].astype(float)
        with self.assertRaisesRegex(ValueError, 'unmasked integers'):
            acquisition.validate_bsc_table(wrong)

    def test_missing_stellar_photometry_positions_and_wrong_units_fail(self):
        index = int(np.flatnonzero(np.asarray(self.table['hr']) == 283)[0])
        missing = self.table.copy()
        missing['vmag'].mask[index] = True
        with self.assertRaisesRegex(ValueError, 'stellar V magnitudes'):
            acquisition.validate_bsc_table(missing)
        missing = self.table.copy()
        missing['ra'].mask[index] = True
        with self.assertRaisesRegex(ValueError, 'stellar coordinates'):
            acquisition.validate_bsc_table(missing)
        invalid = self.table.copy()
        invalid['dec'][index] = -100
        with self.assertRaisesRegex(ValueError, 'coordinates'):
            acquisition.validate_bsc_table(invalid)
        wrong = self.table.copy()
        wrong['parallax'].unit = u.mas
        with self.assertRaisesRegex(ValueError, 'unexpected units for parallax'):
            acquisition.validate_bsc_table(wrong)

    def test_parser_rejects_truncation_wrong_table_and_corrupt_rows(self):
        text = gzip.decompress(self.raw).decode()
        malformed = [self.raw[:100], b'<html>service unavailable</html>',
                     gzip.compress(text.replace('<END>', '').encode()),
                     gzip.compress(text.replace('table_name = heasarc_bsc5p', 'table_name = another_catalog').encode()),
                     gzip.compress(text.replace('TOTAL ROWS: 9110', 'TOTAL ROWS: 9111').encode())]
        head, body = text.split('<DATA>\n', 1)
        lines = body.splitlines()
        lines[0] = lines[0].rsplit('|', 2)[0] + '|'
        malformed.append(gzip.compress((head + '<DATA>\n' + '\n'.join(lines)).encode()))
        for data in malformed:
            with self.subTest(length=len(data)), self.assertRaises(ValueError):
                acquisition.parse_bsc_export(data)

    def test_ecsv_roundtrip_preserves_every_value_mask_and_source_field(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'candidate.ecsv'
            self.table.write(path, format='ascii.ecsv')
            restored = Table.read(path, format='ascii.ecsv')
            acquisition.assert_table_roundtrip(self.table, restored)
            self.assertEqual(acquisition.validate_bsc_table(restored)['bright_stellar_rows'], 8404)
            restored['parallax'].unit = u.mas
            with self.assertRaisesRegex(ValueError, 'round trip changed'):
                acquisition.assert_table_roundtrip(self.table, restored)

    def test_new_snapshots_are_verified_and_cannot_overwrite_current_catalog(self):
        current_hash = acquisition.sha256(acquisition.DEFAULT_CURRENT_CATALOG.read_bytes())
        reference_hash = acquisition.sha256(acquisition.DEFAULT_BSC_REFERENCE.read_bytes())
        with tempfile.TemporaryDirectory() as directory:
            first, report = acquisition.create_bsc_snapshot(
                output_dir=directory, input_file=acquisition.DEFAULT_BSC_REFERENCE)
            self.assertEqual(report['status'], 'verified_against_pinned_reference')
            self.assertFalse(report['runtime_catalog_changed'])
            self.assertEqual(report['completeness']['bright_stellar_rows'], 8404)
            comparison = report['current_catalog_comparison']
            self.assertEqual(comparison['current_runtime_bright_rows'], 8390)
            self.assertEqual(len(comparison['candidate_bright_not_in_current_sky_hr_ids']), 97)
            self.assertEqual(len(comparison['current_sky_not_in_candidate_bright_hr_ids']), 83)
            self.assertEqual(comparison['hr_ids_absent_from_original_json'], [596])
            hashes = {path.name: acquisition.sha256(path.read_bytes()) for path in first.iterdir()}
            manifest = json.loads((first / 'manifest.json').read_text())
            self.assertEqual(manifest['acquisition']['mode'], 'local_import')
            self.assertEqual(manifest['columns'], 53)
            for name, metadata in manifest['files'].items():
                self.assertEqual(metadata['sha256'], hashes[name])
            second, _ = acquisition.create_bsc_snapshot(
                output_dir=directory, input_file=acquisition.DEFAULT_BSC_REFERENCE)
            self.assertNotEqual(first, second)
            self.assertEqual(hashes, {path.name: acquisition.sha256(path.read_bytes()) for path in first.iterdir()})
            self.assertEqual(len(list(Path(directory).iterdir())), 2)
        self.assertEqual(acquisition.sha256(acquisition.DEFAULT_CURRENT_CATALOG.read_bytes()), current_hash)
        self.assertEqual(acquisition.sha256(acquisition.DEFAULT_BSC_REFERENCE.read_bytes()), reference_hash)

    def test_changed_valid_source_is_saved_for_review_and_cli_returns_nonzero(self):
        text = gzip.decompress(self.raw).decode()
        head, body = text.split('<DATA>\n', 1)
        names = self.table.colnames
        lines = body.splitlines()
        for i, line in enumerate(lines):
            values = line.split('|')
            if len(values) == len(names) + 1 and values[names.index('hr')] == '2491':
                values[names.index('vmag')] = '-1.45'
                lines[i] = '|'.join(values)
                break
        changed = gzip.compress((head + '<DATA>\n' + '\n'.join(lines) + '\n').encode())
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'changed.gz'
            source.write_bytes(changed)
            output = Path(directory) / 'snapshots'
            with contextlib.redirect_stdout(io.StringIO()):
                status = download_main(['--input-file', str(source), '--output-dir', str(output)])
            self.assertEqual(status, 2)
            snapshot, = output.iterdir()
            report = json.loads((snapshot / 'verification.json').read_text())
            self.assertEqual(report['status'], 'requires_review')
            self.assertEqual(report['pinned_reference']['changed_hr_ids_by_field']['vmag'], [2491])
            self.assertFalse(report['runtime_catalog_changed'])

    def test_invalid_input_and_failed_write_never_publish_partial_snapshots(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bad = root / 'bad.gz'
            bad.write_bytes(self.raw[:100])
            with self.assertRaises(ValueError):
                acquisition.create_bsc_snapshot(output_dir=root / 'snapshots', input_file=bad)
            self.assertFalse((root / 'snapshots').exists())
            with patch.object(Table, 'write', side_effect=OSError('disk full')):
                with self.assertRaisesRegex(OSError, 'disk full'):
                    acquisition.create_bsc_snapshot(output_dir=root / 'snapshots',
                                                    input_file=acquisition.DEFAULT_BSC_REFERENCE)
            self.assertEqual(list((root / 'snapshots').iterdir()), [])

    def test_launcher_works_outside_repo_and_failure_has_nonzero_exit(self):
        script = acquisition.ROOT / 'scripts/download_catalog.py'
        with tempfile.TemporaryDirectory() as directory:
            bad = Path(directory) / 'bad.gz'
            bad.write_bytes(b'not gzip')
            result = subprocess.run([sys.executable, str(script), '--input-file', str(bad),
                                     '--output-dir', str(Path(directory) / 'output')],
                                    cwd=directory, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 1)
            self.assertIn('Catalog acquisition failed', result.stderr)
            self.assertFalse((Path(directory) / 'output').exists())


class FakeResponse(io.BytesIO):
    status = 200

    def __init__(self, data, headers=None):
        super().__init__(data)
        self.headers = headers if headers is not None else {'Content-Length': str(len(data))}

    def geturl(self):
        return acquisition.BSC_URL


class CatalogTransportTests(unittest.TestCase):
    def test_transient_failure_retries_and_preserves_http_metadata(self):
        error = HTTPError(acquisition.BSC_URL, 503, 'unavailable', {}, io.BytesIO())
        response = FakeResponse(b'export', {'Content-Length': '6', 'ETag': 'snapshot-v1'})
        opener = Mock(side_effect=[error, response])
        sleep = Mock()
        data, info = acquisition.fetch_bsc(opener=opener, sleep=sleep)
        self.assertEqual(data, b'export')
        self.assertEqual(info['attempts'], 2)
        self.assertEqual(info['response_headers']['ETag'], 'snapshot-v1')
        sleep.assert_called_once_with(1)
        self.assertEqual(opener.call_args.kwargs['timeout'], 30)

    def test_permanent_error_is_not_retried_and_timeouts_are_bounded(self):
        error = HTTPError(acquisition.BSC_URL, 404, 'not found', {}, io.BytesIO())
        opener = Mock(side_effect=error)
        with self.assertRaisesRegex(OSError, 'HTTP 404'):
            acquisition.fetch_bsc(opener=opener, sleep=Mock())
        self.assertEqual(opener.call_count, 1)
        opener = Mock(side_effect=URLError('timeout'))
        sleep = Mock()
        with self.assertRaisesRegex(OSError, 'after 3 attempt'):
            acquisition.fetch_bsc(opener=opener, sleep=sleep, retries=2)
        self.assertEqual(opener.call_count, 3)
        self.assertEqual(sleep.call_count, 2)

    def test_short_response_is_retried_and_size_limits_reject_oversized_downloads(self):
        opener = Mock(side_effect=[FakeResponse(b'bad', {'Content-Length': '10'}), FakeResponse(b'complete')])
        data, info = acquisition.fetch_bsc(opener=opener, sleep=Mock())
        self.assertEqual(data, b'complete')
        self.assertEqual(info['attempts'], 2)
        with patch.object(acquisition, 'MAX_DOWNLOAD_BYTES', 2):
            for headers in [{'Content-Length': '3'}, {}]:
                with self.subTest(headers=headers), self.assertRaisesRegex(ValueError, 'size limit'):
                    acquisition.fetch_bsc(opener=Mock(return_value=FakeResponse(b'abc', headers)), sleep=Mock())


if __name__ == '__main__':
    unittest.main()

"""Offline Gaia selection, TAP completeness, checkpoint and unit-fidelity tests."""

from dataclasses import replace
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import re
import runpy
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request

from astropy.io.votable import from_table, writeto
from astropy.io.votable.tree import Info
from astropy.table import Table, MaskedColumn
import astropy.units as u
import numpy as np

from starmaps import gaia_download as gaia
from starmaps.catalog_download import assert_table_roundtrip
from starmaps.tap_client import TapClient, TapHTTPError
from starmaps.gaia_recovery import split_timed_out_partitions

FIXTURE = gaia.ROOT / 'data/raw/fixtures/gaia-dr4'


def write_votable(table, path, *, status='OK', trailing_status=None):
    result = from_table(table)
    result.resources[0].infos.append(Info(name='QUERY_STATUS', value=status))
    if trailing_status:
        result.resources[0].infos.append(Info(name='QUERY_STATUS', value=trailing_status))
    writeto(result, str(path))


def fixture_table():
    schema, _ = gaia.read_result(FIXTURE / 'schema-zero.vot')
    values = {
        'source_id': [9007199254740993, 9007199254740995, 9007199254740997],
        'ref_epoch': [2017., 2017., 2017.], 'ra': [10., 180., 359.], 'dec': [-20., 0., 40.],
        'parallax': [None, 15., 20.], 'parallax_error': [None, 1., 1.],
        'parallax_over_error': [None, 15., 20.], 'phot_g_mean_mag': [11., 12., None],
        'unreliable_astrometry': [False, None, True],
    }
    table = Table(masked=True)
    for name, (kind, _) in gaia.FIELDS.items():
        supplied = values.get(name, [1, 1, 1] if kind == 'integer' else [False, True, False]
                              if kind == 'boolean' else ['A', 'G', 'A'] if kind == 'string' else [1., 1., 1.])
        mask = [value is None for value in supplied]
        dtype = str if kind == 'string' else schema[name].dtype
        filled = [value if value is not None else '' if kind == 'string' else 0 for value in supplied]
        table[name] = MaskedColumn(filled, dtype=dtype, mask=mask, unit=schema[name].unit,
                                   description=schema[name].description)
    return table


class FakeTap:
    base_url = 'https://example.test/tap'

    def __init__(self):
        self.table = fixture_table()
        self.jobs = {}
        self.submissions = 0
        self.fail_once = False
        self.duplicate_ids = False

    def select(self, query):
        selected = np.ones(len(self.table), dtype=bool)
        for column, operator in [('phot_g_mean_mag', '<='), ('parallax', '>='), ('parallax_over_error', '>='), ('ra', '>='), ('ra', '<'), ('source_id', '>='), ('source_id', '<')]:
            matches = re.findall(r'\b' + column + r'\s*' + re.escape(operator) + r'\s*(-?[0-9.]+)', query)
            for value in matches:
                values = np.asarray(self.table[column])
                limit = int(value) if column == 'source_id' else float(value)
                if column == 'source_id' and limit == 2**63:
                    good = np.ones(len(values), dtype=bool)
                else:
                    good = values <= limit if operator == '<=' else values >= limit if operator == '>=' else values < limit
                selected &= good & ~np.ma.getmaskarray(self.table[column])
        return self.table[selected]

    def sync(self, query, path, **kwargs):
        if 'TOP 0' in query:
            table = self.table[:0]
        elif 'GROUP BY bin_id' in query:
            selected = self.select(query)
            divisor = re.search(r'FLOOR\(source_id / (\d+)\)', query)
            values = np.asarray(selected['source_id']) // int(divisor[1]) if divisor else np.floor(np.asarray(selected['ra']))
            bins, counts = np.unique(values, return_counts=True)
            table = Table({'bin_id': bins, 'n': counts.astype(np.int64)})
        else:
            table = Table({'n': [len(self.select(query))]}, dtype=[np.int64])
        write_votable(table, path)
        return {'sha256': gaia.file_sha256(path), 'bytes': Path(path).stat().st_size}

    def download(self, url, path, *, max_bytes):
        if url.endswith('/capabilities'):
            Path(path).write_text('<capabilities><outputLimit><hard unit="row">1000</hard></outputLimit></capabilities>')
        else:
            job = self.jobs[url.rsplit('/results', 1)[0]]
            job['consumed'] = True
            table = self.select(job['query'])
            if self.duplicate_ids and len(table):
                table['source_id'][0] = 9007199254740993
            write_votable(table, path)
        return {'sha256': gaia.file_sha256(path), 'bytes': Path(path).stat().st_size}

    def submit(self, query, path, *, maxrec, run_id):
        if sum(not job.get('consumed', False) for job in self.jobs.values()) >= 2:
            raise AssertionError('Prefetch must not exceed two outstanding data jobs')
        self.submissions += 1
        url = self.base_url + '/async/' + str(self.submissions)
        self.jobs[url] = {'query': query, 'phase': 'PENDING'}
        Path(path).write_text('<job/>')
        return url, {'run_id': run_id}

    def describe(self, url, path):
        if self.fail_once:
            self.fail_once = False
            raise TimeoutError('temporary polling interruption')
        job = self.jobs[url]
        Path(path).write_text('<job/>')
        return {**job, 'result_url': url + '/results/result', 'http': {}}

    def start(self, url, path):
        self.jobs[url]['phase'] = 'COMPLETED'
        Path(path).write_text('<phase>RUN</phase>')


class GaiaTests(unittest.TestCase):
    def test_live_schema_and_saved_counts_are_genuine_and_complete(self):
        source = json.loads((FIXTURE / 'source.json').read_text())
        for name, checksum in source['files'].items():
            self.assertEqual(gaia.file_sha256(FIXTURE / name), checksum)
        table, fields = gaia.read_result(FIXTURE / 'schema-zero.vot')
        gaia.validate_schema(table)
        self.assertEqual(len(fields), 23)
        self.assertEqual(len(table), 0)
        self.assertEqual(gaia.read_result(FIXTURE / 'sky-count.vot')[0]['n'][0], 3052346)
        self.assertEqual(gaia.read_result(FIXTURE / 'nearby-count.vot')[0]['n'][0], 8670689)

    def test_real_transport_sample_preserves_all_native_units_metadata_and_large_ids(self):
        table, fields = gaia.read_result(FIXTURE / 'transport-two-rows.vot')
        gaia.validate_schema(table)
        self.assertEqual(len(table), 2)
        self.assertTrue(all(int(value) > 2**53 for value in table['source_id']))
        self.assertEqual(len(fields), 23)
        with tempfile.TemporaryDirectory() as directory:
            import gzip
            path = Path(directory) / 'typed.ecsv.gz'
            with gzip.open(path, 'wt', encoding='utf-8') as stream:
                table.write(stream, format='ascii.ecsv')
            assert_table_roundtrip(table, Table.read(path, format='ascii.ecsv'))

    def test_selection_units_ids_and_unknown_sky_distance_are_preserved(self):
        table = fixture_table()[:2]
        part = {'sample': 'sky', 'bounds': [0, 360], 'expected_rows': 2}
        ids = gaia.validate_partition(table, part, gaia.GaiaConfig())
        self.assertEqual(ids[0], '9007199254740993')
        self.assertTrue(table['parallax'].mask[0])
        self.assertEqual(table['parallax'].unit, u.mas)
        self.assertEqual(table['pmra'].unit, u.mas/u.yr)
        changed = table.copy()
        changed['parallax'].unit = u.arcsec
        with self.assertRaisesRegex(ValueError, 'Wrong Gaia units'):
            gaia.validate_partition(changed, part, gaia.GaiaConfig())
        changed = table.copy()
        changed.replace_column('source_id', changed['source_id'].astype(float))
        with self.assertRaisesRegex(ValueError, 'datatype'):
            gaia.validate_partition(changed, part, gaia.GaiaConfig())

    def test_overflow_error_missing_status_multiple_tables_and_external_streams_fail(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'data.vot'
            for status, trailing in [('OVERFLOW', None), ('ERROR', None), ('OK', 'OVERFLOW')]:
                write_votable(fixture_table(), path, status=status, trailing_status=trailing)
                with self.assertRaisesRegex(ValueError, 'status'):
                    gaia.read_result(path)
            path.write_text('<VOTABLE><RESOURCE><TABLE/></RESOURCE></VOTABLE>')
            with self.assertRaisesRegex(ValueError, 'status'):
                gaia.read_result(path)
            path.write_text('<VOTABLE><INFO name="QUERY_STATUS" value="OK"/><TABLE/><TABLE/></VOTABLE>')
            with self.assertRaisesRegex(ValueError, 'exactly one'):
                gaia.read_result(path)
            path.write_text('<VOTABLE><INFO name="QUERY_STATUS" value="OK"/><TABLE><STREAM href="https://other.test/data"/></TABLE></VOTABLE>')
            with self.assertRaisesRegex(ValueError, 'External'):
                gaia.read_result(path)
            path.write_text('<VOTABLE><RESOURCE>')
            with self.assertRaisesRegex(ValueError, 'truncated'):
                gaia.read_result(path)

    def test_missing_duplicate_wrong_selection_and_ra_boundary_rows_fail(self):
        part = {'sample': 'sky', 'bounds': [0, 180], 'expected_rows': 1}
        gaia.validate_partition(fixture_table()[:1], part, gaia.GaiaConfig())
        for table in [fixture_table()[:0], fixture_table()[1:2]]:
            with self.assertRaises(ValueError):
                gaia.validate_partition(table, part, gaia.GaiaConfig())
        table = fixture_table()[:2]
        table['source_id'][1] = table['source_id'][0]
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            gaia.validate_partition(table, {'sample': 'sky', 'bounds': [0, 360], 'expected_rows': 2}, gaia.GaiaConfig())
        with self.assertRaisesRegex(ValueError, 'selection'):
            gaia.validate_partition(fixture_table()[:1], {'sample': 'nearby', 'bounds': [0, 360], 'expected_rows': 1}, gaia.GaiaConfig())

    def test_estimates_and_disk_or_row_budgets_stop_before_bulk_fetch(self):
        config = gaia.GaiaConfig()
        plan = gaia.estimate(config, {'sky': 3052346, 'nearby': 8670689})
        self.assertEqual(plan['selected_rows_with_sample_overlap'], 11723035)
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, 'max-total-rows'):
                gaia.check_space(plan, config, directory)
            plan = gaia.estimate(config, {'sky': 1})
            with patch.object(gaia.shutil, 'disk_usage', return_value=type('Disk', (), {'free': 1})()):
                with self.assertRaisesRegex(OSError, 'Insufficient'):
                    gaia.check_space(plan, config, directory)

    def test_full_mock_pipeline_counts_partitions_overlap_metadata_and_immutability(self):
        before = gaia.file_sha256(gaia.DEFAULT_CURRENT_CATALOG)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            client = FakeTap()
            work = gaia.create_work(gaia.GaiaConfig(max_partition_rows=1, reserve_bytes=0), tap_url=client.base_url, work_parent=root/'work')
            state = gaia.plan_download(work, client)
            self.assertEqual(state['counts'], {'sky': 2, 'nearby': 2})
            self.assertEqual(client.submissions, 0)  # Planning must never create data jobs.
            first, report = gaia.fetch_download(work, client, output_dir=root/'out', sleep=lambda _: None)
            self.assertEqual(report['sample_rows'], {'sky': 2, 'nearby': 2})
            self.assertEqual(report['overlap_source_ids'], 1)
            self.assertEqual(report['distinct_source_ids'], 3)
            manifest = json.loads((first/'manifest.json').read_text())
            for name, info in manifest['files'].items():
                self.assertEqual(gaia.file_sha256(first/name), info['sha256'])
            typed = next(first.glob('*.ecsv.gz'))
            self.assertEqual(typed.read_bytes()[:2], b'\x1f\x8b')
            self.assertIn('fields', Table.read(typed, format='ascii.ecsv').meta)
            baseline = root / 'baseline.json'
            baseline.write_text(json.dumps({'runtime_files': {
                str(gaia.DEFAULT_CURRENT_CATALOG.relative_to(gaia.ROOT)): before}}))
            audit = runpy.run_path(str(gaia.ROOT / 'scripts/verify_gaia_snapshot.py'))['verify']
            with redirect_stdout(io.StringIO()):
                audited = audit(first, baseline)
            self.assertEqual(audited['sample_rows'], {'sky': 2, 'nearby': 2})
            self.assertEqual(audited['overlap_source_ids'], 1)
            self.assertEqual(audited['native_units']['parallax'], 'mas')
            self.assertEqual(audited['missing_parallax_rows_retained'], {'sky': 1, 'nearby': 0})
            self.assertEqual(audited['native_quality_flags_retained']['nearby']['unreliable_astrometry'],
                             {'true': 1, 'false': 0, 'missing': 1})
            submissions = client.submissions
            again, _ = gaia.fetch_download(work, client, output_dir=root/'out')
            self.assertEqual(again, first)
            self.assertEqual(client.submissions, submissions)
            typed.write_bytes(typed.read_bytes() + b'corrupt')
            with self.assertRaisesRegex(ValueError, 'checksum, size or path mismatch'):
                audit(first, baseline)
        self.assertEqual(gaia.file_sha256(gaia.DEFAULT_CURRENT_CATALOG), before)

    def test_source_id_partitions_use_exact_integer_bounds_and_cover_domain(self):
        with tempfile.TemporaryDirectory() as directory:
            client = FakeTap()
            client.table['source_id'] = np.array([2**55 - 1, 2**55 + 1, 2**56 + 1], dtype=np.int64)
            # ID partitions also retain missing sky directions for later review.
            client.table['ra'].mask = True
            config = gaia.GaiaConfig(partition_axis='source_id', max_partition_rows=1, reserve_bytes=0)
            work = gaia.create_work(config, tap_url=client.base_url, work_parent=Path(directory)/'work')
            state = gaia.plan_download(work, client)
            for sample in config.selections():
                parts = [part for part in state['partitions'] if part['sample'] == sample]
                self.assertEqual(parts[0]['bounds'][0], 0)
                self.assertEqual(parts[-1]['bounds'][1], 2**63)
                self.assertTrue(all(type(value) is int for part in parts for value in part['bounds']))
                self.assertTrue(all(left['bounds'][1] == right['bounds'][0] for left, right in zip(parts, parts[1:])))
            _, report = gaia.fetch_download(work, client, output_dir=Path(directory)/'out', sleep=lambda _: None)
            self.assertEqual(report['sample_rows'], {'sky': 2, 'nearby': 2})
            self.assertEqual(report['distinct_source_ids'], 3)
            part = {'sample': 'sky', 'axis': 'source_id', 'bounds': [2**55, 2**56], 'expected_rows': 1}
            gaia.validate_partition(client.table[1:2], part, config)
            with self.assertRaisesRegex(ValueError, 'source_id partition'):
                gaia.validate_partition(client.table[:1], part, config)
            part['bounds'][0] = float(2**55)
            with self.assertRaisesRegex(ValueError, 'exact integers'):
                gaia.validate_partition(client.table[1:2], part, config)

    def test_confirmed_timeout_recovery_preserves_counts_and_completed_prefetch(self):
        class TimeoutTap(FakeTap):
            message = 'Maximum execution time (60 s) reached. Job aborted.'

            def start(self, url, path):
                super().start(url, path)
                if url.endswith('/1'):
                    self.jobs[url]['phase'] = 'ABORTED'
                    self.jobs[url]['consumed'] = True

            def describe(self, url, path):
                job = super().describe(url, path)
                if job['phase'] == 'ABORTED':
                    Path(path).write_text('<job><message>' + self.message + '</message></job>')
                return job

        with tempfile.TemporaryDirectory() as directory:
            client = TimeoutTap()
            config = gaia.GaiaConfig(partition_axis='source_id', reserve_bytes=0)
            work = gaia.create_work(config, tap_url=client.base_url, work_parent=Path(directory)/'work')
            gaia.plan_download(work, client)
            with self.assertRaisesRegex(ValueError, 'phase ABORTED'):
                gaia.fetch_download(work, client, output_dir=Path(directory)/'out')
            original_prefetch = gaia.load_state(work)['partitions'][1]['job_url']
            self.assertEqual(split_timed_out_partitions(work, client, sleep=lambda _: None), 1)
            recovered = gaia.load_state(work)
            self.assertEqual(recovered['partitions'][0]['bounds'][1], recovered['partitions'][1]['bounds'][0])
            self.assertEqual(sum(p['expected_rows'] for p in recovered['partitions'] if p['sample'] == 'sky'), 2)
            self.assertEqual(recovered['superseded_partitions'][0]['phase'], 'ABORTED')
            self.assertEqual(recovered['partitions'][2]['job_url'], original_prefetch)
            # Completed cached results do not occupy a remote execution slot.
            client.jobs[original_prefetch]['consumed'] = True
            _, report = gaia.fetch_download(work, client, output_dir=Path(directory)/'out', sleep=lambda _: None)
            self.assertEqual(report['sample_rows'], {'sky': 2, 'nearby': 2})
            self.assertEqual(client.submissions, 4)

        with tempfile.TemporaryDirectory() as directory:
            client = TimeoutTap()
            client.message = 'Job aborted by user request'
            work = gaia.create_work(config, tap_url=client.base_url, work_parent=Path(directory)/'work')
            gaia.plan_download(work, client)
            with self.assertRaisesRegex(ValueError, 'phase ABORTED'):
                gaia.fetch_download(work, client, output_dir=Path(directory)/'out')
            original = gaia.load_state(work)['partitions']
            with self.assertRaisesRegex(ValueError, 'Only confirmed service execution-limit'):
                split_timed_out_partitions(work, client)
            self.assertEqual(gaia.load_state(work)['partitions'], original)

    def test_known_job_resume_does_not_submit_twice_and_unknown_submission_stops(self):
        with tempfile.TemporaryDirectory() as directory:
            client = FakeTap()
            work = gaia.create_work(gaia.GaiaConfig(sample='sky', reserve_bytes=0), tap_url=client.base_url, work_parent=directory)
            gaia.plan_download(work, client)
            client.fail_once = True
            with self.assertRaises(TimeoutError):
                gaia.fetch_download(work, client, output_dir=Path(directory)/'out')
            self.assertEqual(client.submissions, 1)
            gaia.fetch_download(work, client, output_dir=Path(directory)/'out', sleep=lambda _: None)
            self.assertEqual(client.submissions, 1)
            state = gaia.load_state(work)
            state['phase'] = 'fetching'
            state['partitions'][0].update(phase='submission_unknown', job_url=None)
            gaia.save_json(work/'state.json', state)
            with self.assertRaisesRegex(ValueError, 'Indeterminate'):
                gaia.fetch_download(work, client, output_dir=Path(directory)/'out')
            self.assertEqual(client.submissions, 1)

    def test_cross_partition_duplicates_never_publish_a_candidate(self):
        with tempfile.TemporaryDirectory() as directory:
            client = FakeTap()
            client.duplicate_ids = True
            work = gaia.create_work(gaia.GaiaConfig(sample='sky', max_partition_rows=1, reserve_bytes=0),
                                    tap_url=client.base_url, work_parent=Path(directory)/'work')
            gaia.plan_download(work, client)
            with self.assertRaisesRegex(ValueError, 'across partitions'):
                gaia.fetch_download(work, client, output_dir=Path(directory)/'out', sleep=lambda _: None)
            self.assertFalse((Path(directory)/'out').exists())

    def test_grouped_count_planner_splits_an_oversized_bin_and_covers_boundaries(self):
        with tempfile.TemporaryDirectory() as directory:
            client = FakeTap()
            client.table['ra'][1] = 10.5  # Two sky records in a single one-degree bin.
            work = gaia.create_work(gaia.GaiaConfig(sample='sky', max_partition_rows=1, reserve_bytes=0),
                                    tap_url=client.base_url, work_parent=Path(directory)/'work')
            state = gaia.plan_download(work, client)
            self.assertEqual(sum(p['expected_rows'] for p in state['partitions']), 2)
            self.assertTrue(all(p['expected_rows'] <= 1 for p in state['partitions']))
            bounds = [p['bounds'] for p in state['partitions']]
            self.assertEqual(bounds[0][0], 0)
            self.assertEqual(bounds[-1][1], 360)
            self.assertTrue(all(left[1] == right[0] for left, right in zip(bounds, bounds[1:])))
            self.assertEqual(client.submissions, 0)
            _, report = gaia.fetch_download(work, client, output_dir=Path(directory)/'out', sleep=lambda _:None)
            self.assertEqual(report['sample_rows'], {'sky': 2})


class FakeResponse(io.BytesIO):
    status = 200
    def __init__(self, data, *, url='https://example.test/tap/data', headers=None):
        super().__init__(data)
        self.url = url
        self.headers = headers if headers is not None else {'Content-Length': str(len(data))}
    def geturl(self): return self.url
    def read(self, size=-1):
        if size < 0: raise AssertionError('Unbounded network read')
        return super().read(size)


class TapTransportTests(unittest.TestCase):
    def test_structure_transport_preserves_bounded_failure_details_without_fast_retries(self):
        from starmaps.gaia_structure import StructureTapClient
        with tempfile.TemporaryDirectory() as directory:
            response=HTTPError('https://example.test/tap/sync',503,'busy',
                {'Retry-After':'90','Set-Cookie':'must not retain'},io.BytesIO(b'queue busy '*1000))
            opener=Mock(side_effect=response)
            client=StructureTapClient('https://example.test/tap',opener=opener)
            path=Path(directory)/'failed.vot'
            with self.assertRaises(TapHTTPError) as caught:client.sync('SELECT COUNT(*) FROM a',path)
            details=caught.exception.details
            self.assertEqual(details['retry_after_seconds'],90)
            self.assertEqual(details['query_name'],'failed')
            self.assertLessEqual(len(details['body_excerpt']),2048)
            self.assertNotIn('Set-Cookie',details['headers'])
            self.assertEqual(opener.call_count,1)
            self.assertEqual(client.network_requests,1)
            self.assertFalse(path.exists())
    def test_read_only_retries_bounded_bytes_and_no_post_retries(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'data'
            opener = Mock(side_effect=[HTTPError('https://example.test',503,'busy',{},io.BytesIO()), FakeResponse(b'ok')])
            client = TapClient('https://example.test/tap', opener=opener, sleep=lambda _:None)
            info = client.download('https://example.test/tap/data', path, max_bytes=10)
            self.assertEqual(info['attempts'], 2)
            self.assertEqual(opener.call_args.args[0].get_header('Cache-control'), 'no-cache')
            path.unlink()
            opener = Mock(side_effect=TimeoutError())
            client.opener = opener
            with self.assertRaises(OSError): client.download('https://example.test/tap/data',path,max_bytes=10,form={'PHASE':'RUN'})
            self.assertEqual(opener.call_count,1)
            self.assertFalse(path.exists())
            client.opener = Mock(return_value=FakeResponse(b'oversized'))
            with self.assertRaises(ValueError): client.download('https://example.test/tap/data',path,max_bytes=2)
            self.assertFalse(path.exists())

    def test_job_urls_cannot_leak_credentials_to_another_host(self):
        client = TapClient('https://example.test/tap', token='not-a-real-token')
        with self.assertRaises(ValueError): client.check_url('https://other.test/job')
        with self.assertRaises(ValueError): client.check_url('http://example.test/job')
        request = Request('https://example.test/tap/data', headers={'Authorization': 'Token hidden'})
        with self.assertRaises(ValueError):
            client.redirect_handler.redirect_request(request, None, 303, 'redirect', {}, 'https://other.test/data')


if __name__ == '__main__':
    unittest.main()

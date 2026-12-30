"""Offline UWS fault injection, native completeness and transport boundaries."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.request import Request

from starmaps import gaia_async as a, gaia_structure as s
from starmaps.gaia_galaxy import query
from starmaps.hipparcos_download import file_sha256
from starmaps.tap_client import TapClient
from test_gaia_structure import FakeSpatialTap
import test_gaia_structure

BASE = 'https://tap.test/tap'


def receipt(path):
    return {'sha256': file_sha256(path), 'bytes': Path(path).stat().st_size}


class UwsServer:
    """The server's jobs outlive any one client instance."""
    def __init__(self):
        self.jobs, self.posts, self.starts, self.gets = {}, 0, 0, 0
        self.native = FakeSpatialTap()
        self.fail = None
        self.phase = None
        self.execution_timeout = False
        self.validator = TapClient(BASE)
        self.check_job_url = self.validator.check_job_url
        self.check_url = self.validator.check_url

    def trip(self, stage):
        if self.fail == stage:
            self.fail = None
            raise OSError('TAP transport failed: injected '+stage)

    def submit(self, q, path, *, maxrec, run_id, on_job_url):
        self.posts += 1
        url = BASE+'/async/'+str(self.posts)
        self.jobs[url] = {'query': q, 'parameters': {'runid': run_id, 'maxrec': str(maxrec)}, 'running': False}
        self.trip('creation-before-location')
        on_job_url(url)
        self.trip('creation-after-location')
        Path(path).write_text('created '+url)
        return url, receipt(path)

    def describe(self, url, path):
        self.trip('poll')
        job = self.jobs[url]
        phase = self.phase or ('COMPLETED' if job['running'] else 'PENDING')
        message = '<message>Maximum execution time (60 s) reached. Job aborted.</message>' if self.execution_timeout else ''
        Path(path).write_text(f'<job><phase>{phase}</phase>{message}</job>')
        return {**job, 'phase': phase, 'result_url': url+'/results/result', 'http': receipt(path)}

    def start(self, url, path):
        self.starts += 1
        self.jobs[url]['running'] = True
        self.trip('start')
        Path(path).write_text('RUN '+url)
        return receipt(path)

    def download(self, url, path, *, max_bytes):
        self.gets += 1
        self.trip('result')
        return self.native.sync(self.jobs[url.split('/results/')[0]]['query'], path, max_bytes=max_bytes)


class AsyncTests(unittest.TestCase):
    def client(self, server, guard=lambda pending: None, **kwargs):
        return a.ResumableAsyncTapClient(BASE, transport=server, guard=guard, sleep=lambda _: None, **kwargs)

    def test_exact_id_timeout_split_keeps_native_evidence_membership_and_resume(self):
        parts = test_gaia_structure.StructureTests().small_parts()
        with tempfile.TemporaryDirectory() as d, patch.object(s, 'strata', lambda: iter(parts)):
            work, output = Path(d)/'work', Path(d)/'out'
            server = UwsServer(); original = server.describe
            def describe(url, path):
                job = server.jobs[url]
                ids = job['query'].split('IN (')[-1].split(')')[0].split(',')
                timed_out = 'source_id IN (' in job['query'] and len(ids) > 1
                server.phase = 'ABORTED' if timed_out else None
                server.execution_timeout = timed_out
                return original(url, path)
            args = dict(work=work, output=output, reserve=0, progress=lambda *a, **k: None)
            with patch.object(server, 'describe', side_effect=describe):
                result = s.acquire(2, coverage_quota=2, client=self.client(server), **args)
                state = json.loads((work/'state.json').read_text())
                self.assertEqual(state['completed_rows'], 4)
                before = server.posts
                self.assertIsNone(a.ResumableAsyncTapClient.active(work))
                s.acquire(2, coverage_quota=2, client=self.client(server), **args)
                self.assertEqual(server.posts, before)
            completed, ids = s.verify_committed(work, state)
            self.assertEqual(len(ids), 4)
            for part in completed.values():
                splits = [f for f in part['files'] if f.endswith('.split.json')]
                self.assertEqual(len(splits), 2)  # Main and AP batches both timed out.
                native = s.pq.read_table(work/(s.data_prefix(part)+'-measurements.parquet'))
                acquisition = json.loads(native.schema.metadata[b'acquisition_json'])
                self.assertEqual(acquisition['http']['operation'], 'local_exact_id_batch_assembly')
                for split_name in splits:
                    split = json.loads((work/split_name).read_text())
                    self.assertTrue(set(split['evidence']) <= set(part['files']))
                    self.assertFalse((work/split_name.replace('.split.json', '.vot')).exists())
                self.assertTrue((result/(s.data_prefix(part)+'-measurements-a.vot')).exists())

    def test_split_commit_crash_resumes_children_without_replacing_terminal_parent(self):
        with tempfile.TemporaryDirectory() as d:
            work = Path(d); server = UwsServer(); server.phase = 'ABORTED'; server.execution_timeout = True
            ids = [int(x) for x in server.native.table['source_id'][:2]]
            client = self.client(server)
            args = (client, work, 'measurements', s.FIELDS, 'gaiadr4.gaia_source', ids)
            options = dict(maxrec=3, max_bytes=16*s.MIB, order='random_index')
            with patch.object(client, 'acknowledge_split', side_effect=OSError('crash after split commit')):
                with self.assertRaisesRegex(OSError, 'split commit'):
                    s.query_exact_ids(*args, **options)
            self.assertEqual(server.posts, 1)
            parent = (work/'measurements.uws.json').read_bytes()
            server.phase = None; server.execution_timeout = False
            server.fail = 'result'
            with self.assertRaises(OSError):
                s.query_exact_ids(*args, **options)
            self.assertEqual(server.posts, 2)
            table, _, _, _ = s.query_exact_ids(*args, **options)
            self.assertEqual(list(table['source_id']), ids)
            self.assertEqual(server.posts, 3)
            self.assertEqual((work/'measurements.uws.json').read_bytes(), parent)
            before = server.posts
            split = json.loads((work/'measurements.split.json').read_text())
            split['children'][0]['ids'] = [ids[1]]
            (work/'measurements.split.json').write_text(json.dumps(split))
            with self.assertRaisesRegex(ValueError, 'Changed exact-ID split'):
                s.query_exact_ids(*args, **options)
            self.assertEqual(server.posts, before)

    def test_exact_id_split_rejects_missing_sources_and_native_unit_changes(self):
        for fault in ('missing', 'units'):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as d:
                work = Path(d); server = UwsServer(); server.phase = 'ABORTED'; server.execution_timeout = True
                ids = [int(x) for x in server.native.table['source_id'][:2]]
                args = (self.client(server), work, 'measurements', s.FIELDS, 'gaiadr4.gaia_source', ids)
                options = dict(maxrec=3, max_bytes=16*s.MIB, order='random_index')
                with patch.object(args[0], 'acknowledge_split', side_effect=OSError('stop')):
                    with self.assertRaises(OSError): s.query_exact_ids(*args, **options)
                server.phase = None; server.execution_timeout = False
                original = server.native.sync
                def corrupt(q, path, **kwargs):
                    if str(ids[1]) in q:
                        if fault == 'missing': server.native.table = server.native.table[:1]
                        else: server.native.table['distance_gspphot'].unit = 'kpc'
                    return original(q, path, **kwargs)
                with patch.object(server.native, 'sync', side_effect=corrupt):
                    with self.assertRaisesRegex(ValueError, 'Incomplete exact-ID|Changed native schema/units'):
                        s.query_exact_ids(*args, **options)

    def test_timeout_split_does_not_release_live_jobs_or_accept_changed_evidence(self):
        for fault in ('running', 'evidence'):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as d:
                work = Path(d); server = UwsServer(); server.phase = 'ABORTED'; server.execution_timeout = True
                ids = [int(x) for x in server.native.table['source_id'][:2]]
                client = self.client(server)
                args = (client, work, 'measurements', s.FIELDS, 'gaiadr4.gaia_source', ids)
                options = dict(maxrec=3, max_bytes=16*s.MIB)
                with patch.object(client, 'acknowledge_split', side_effect=OSError('stop')):
                    with self.assertRaises(OSError): s.query_exact_ids(*args, **options)
                if fault == 'running':
                    path = work/'measurements.uws.json'; job = json.loads(path.read_text())
                    job['server_phase'] = 'EXECUTING'; path.write_text(json.dumps(job))
                else:
                    (work/'measurements-uws-status.xml').write_text(
                        '<job><phase>ABORTED</phase><message>Maximum execution time CHANGED</message></job>')
                with self.assertRaisesRegex(ValueError, 'confirmed execution-limit|Changed timeout evidence'):
                    s.query_exact_ids(*args, **options)
                self.assertEqual(server.posts, 1)
                self.assertEqual(a.ResumableAsyncTapClient.active(work)['name'], 'measurements')

    def test_reviewed_timeout_retirement_requires_delete_and_absence_for_same_job(self):
        for fault in (None, 'not_absent', 'wrong_job'):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as d:
                work = Path(d); server = UwsServer(); server.phase = 'ABORTED'; server.execution_timeout = True
                ids = [int(x) for x in server.native.table['source_id'][:2]]
                client = self.client(server)
                args = (client, work, 'measurements', s.FIELDS, 'gaiadr4.gaia_source', ids)
                options = dict(maxrec=3, max_bytes=16*s.MIB, order='random_index')
                with patch.object(client, 'acknowledge_split', side_effect=OSError('stop')):
                    with self.assertRaises(OSError): s.query_exact_ids(*args, **options)
                path = work/'measurements.uws.json'; job = json.loads(path.read_text())
                job.update(server_phase='EXECUTING', phase_history=[{'phase':'ABORTED'}]); a.durable_json(path, job)
                (work/job['status_file']).write_text('<job><phase>EXECUTING</phase><endTime>2026-12-24T23:54:38Z</endTime>'
                    '<errorSummary type="fatal"><message>Maximum execution time reached</message></errorSummary></job>')
                url = job['job_url']; deletion = 'delete.json'; absence = 'absence.json'
                a.durable_json(work/deletion, {'job_url':url,'method':'DELETE','http_status':303,'headers':{'Location':BASE+'/async'}})
                a.durable_json(work/absence, {'job_url':url if fault != 'wrong_job' else url+'wrong',
                    'details':{'status':404 if fault != 'not_absent' else 200,'method':'GET'}})
                split = json.loads((work/'measurements.split.json').read_text())
                split['retirement'] = {'delete_receipt':deletion,'absence_receipt':absence}
                for f in [path.name,job['status_file'],deletion,absence]:split['evidence'][f] = receipt(work/f)
                a.durable_json(work/'measurements.split.json', split)
                if fault:
                    with self.assertRaisesRegex(ValueError, 'confirmed execution-limit'):client.acknowledge_split(work,'measurements')
                    self.assertIsNotNone(client.active(work))
                else:
                    server.phase = None; server.execution_timeout = False
                    table, _, info, files = s.query_exact_ids(*args, **options)
                    self.assertEqual(list(table['source_id']), ids)
                    self.assertIn(deletion,files);self.assertIn(absence,files)
                    self.assertIsNone(client.active(work))
                    child = json.loads((work/'measurements-a.uws.json').read_text())
                    self.assertNotIn('ORDER BY', child['query'])
                    self.assertEqual(info['http']['components'][0]['http']['local_row_sort'],'random_index')

    def test_changed_rank_hint_resumes_exact_saved_job_without_a_second_submission(self):
        parts=test_gaia_structure.StructureTests().small_parts()
        with tempfile.TemporaryDirectory() as d,patch.object(s,'strata',lambda:iter(parts)):
            work,output=Path(d)/'work',Path(d)/'out';server=UwsServer();original=server.submit
            def stop_rank(q,*args,**kwargs):
                result=original(q,*args,**kwargs)
                if 'source_id, random_index FROM' in q:server.fail='poll'
                return result
            args=dict(work=work,output=output,reserve=0,progress=lambda *a,**k:None)
            with patch.object(s,'estimated_rank_span',return_value=50_000_000),patch.object(server,'submit',side_effect=stop_rank):
                with self.assertRaises(OSError):s.acquire(2,coverage_quota=1,client=self.client(server),**args)
            saved=a.ResumableAsyncTapClient.active(work)
            query_before=server.jobs[saved['job_url']]['query']
            with patch.object(s,'estimated_rank_span',return_value=9_000_000_000):
                s.acquire(2,coverage_quota=1,client=self.client(server),**args)
            journal=json.loads((work/saved['journal']).read_text())
            self.assertEqual(journal['job_url'],saved['job_url'])
            self.assertEqual(journal['phase'],'DOWNLOADED')
            self.assertEqual(sum(j['query']==query_before for j in server.jobs.values()),1)
            self.assertEqual(json.loads((work/'state.json').read_text())['completed_rows'],4)

    def test_raise_final_and_coverage_targets_finishes_saved_old_job_without_resubmitting(self):
        parts=test_gaia_structure.StructureTests().small_parts()
        with tempfile.TemporaryDirectory() as d,patch.object(s,'strata',lambda:iter(parts)):
            work,output=Path(d)/'work',Path(d)/'out';server=UwsServer();original=server.submit
            def stop_count(q,*args,**kwargs):
                result=original(q,*args,**kwargs)
                if 'COUNT(*)' in q:server.fail='poll'
                return result
            args=dict(work=work,output=output,reserve=0,progress=lambda *a,**k:None)
            with patch.object(server,'submit',side_effect=stop_count):
                with self.assertRaises(OSError):s.acquire(2,coverage_quota=1,client=self.client(server),**args)
            saved=a.ResumableAsyncTapClient.active(work)
            result=s.acquire(4,coverage_quota=2,client=self.client(server),**args)
            state=json.loads((work/'state.json').read_text())
            self.assertEqual((state['quota_per_stratum'],state['legacy_quota_per_stratum'],state['completed_rows']),(4,2,6))
            self.assertTrue((work/'state-before-q4.json').exists())
            journal=json.loads((work/saved['journal']).read_text())
            self.assertEqual((journal['job_url'],journal['phase']),(saved['job_url'],'DOWNLOADED'))
            self.assertEqual(state['coverage_quota'],2)
            self.assertIsNone(a.ResumableAsyncTapClient.active(work))

    def test_interrupted_creation_poll_start_result_resume_same_job(self):
        for stage in ('creation-after-location', 'poll', 'start', 'result'):
            with self.subTest(stage=stage), tempfile.TemporaryDirectory() as d:
                work = Path(d); server = UwsServer(); server.fail = stage
                with self.assertRaises(OSError):
                    query(self.client(server), work, 'schema', 'SELECT TOP 0 *')
                self.assertEqual(server.posts, 1)
                self.assertTrue(a.ResumableAsyncTapClient.active(work))
                table, _, info = query(self.client(server), work, 'schema', 'SELECT TOP 0 *')
                self.assertEqual(len(table), 0)
                self.assertEqual((server.posts, server.starts), (1, 1))
                self.assertIsNone(a.ResumableAsyncTapClient.active(work))
                self.assertEqual(info['http']['uws']['phase'], 'COMPLETED')
                journal = work/'schema.uws.json'; before = journal.read_bytes()
                query(self.client(server), work, 'schema', 'SELECT TOP 0 *')
                self.assertEqual(journal.read_bytes(), before)
                self.assertEqual(server.posts, 1)

    def test_uncertain_creation_blocks_duplicates_and_can_adopt_matching_job(self):
        with tempfile.TemporaryDirectory() as d:
            work = Path(d); server = UwsServer(); server.fail = 'creation-before-location'
            with self.assertRaises(OSError):
                query(self.client(server), work, 'schema', 'SELECT TOP 0 *')
            with self.assertRaisesRegex(ValueError, 'outcome unknown'):
                query(self.client(server), work, 'schema', 'SELECT TOP 0 *')
            self.assertEqual(server.posts, 1)
            self.client(server).adopt(work, 'schema', BASE+'/async/1')
            query(self.client(server), work, 'schema', 'SELECT TOP 0 *')
            self.assertEqual(server.posts, 1)

    def test_job_identity_and_adoption_reject_wrong_query_runid_or_maxrec(self):
        for field in ('query', 'runid', 'maxrec'):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as d:
                work = Path(d); server = UwsServer(); server.fail = 'creation-before-location'
                with self.assertRaises(OSError):
                    query(self.client(server), work, 'schema', 'SELECT TOP 0 *')
                job = server.jobs[BASE+'/async/1']
                if field == 'query': job['query'] = 'SELECT TOP 1 *'
                else: job['parameters'][field] = 'wrong'
                with self.assertRaisesRegex(ValueError, 'differs from checkpoint'):
                    self.client(server).adopt(work, 'schema', BASE+'/async/1')
                self.assertFalse(json.loads((work/'schema.uws.json').read_text()).get('job_url'))
                self.assertEqual(server.posts, 1)

    def test_receipt_gap_recovers_only_journalled_result(self):
        with tempfile.TemporaryDirectory() as d:
            work = Path(d); server = UwsServer(); client = self.client(server)
            with patch('starmaps.gaia_galaxy.save_json', side_effect=OSError('crash before source receipt')):
                with self.assertRaises(OSError):
                    query(client, work, 'schema', 'SELECT TOP 0 *')
            self.assertTrue((work/'schema.vot').exists())
            query(self.client(server), work, 'schema', 'SELECT TOP 0 *')
            self.assertEqual((server.posts, server.gets), (1, 1))
            (work/'schema.source.json').unlink()
            (work/'schema.vot').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'Unverified'):
                query(self.client(server), work, 'schema', 'SELECT TOP 0 *')

    def test_crash_after_result_hash_before_rename_needs_no_new_get(self):
        with tempfile.TemporaryDirectory() as d:
            work = Path(d); server = UwsServer(); replace = a.os.replace
            def crash(source, target):
                if Path(target).name == 'schema.vot':
                    raise OSError('injected rename crash')
                return replace(source, target)
            with patch.object(a.os, 'replace', side_effect=crash):
                with self.assertRaises(OSError):
                    query(self.client(server), work, 'schema', 'SELECT TOP 0 *')
            query(self.client(server), work, 'schema', 'SELECT TOP 0 *')
            self.assertEqual((server.posts, server.gets), (1, 1))

    def test_guard_blocks_submission_and_resume_result_writes(self):
        with tempfile.TemporaryDirectory() as d:
            work = Path(d); server = UwsServer()
            def full(_): raise OSError('free-space reserve reached')
            with self.assertRaisesRegex(OSError, 'reserve'):
                query(self.client(server, guard=full), work, 'schema', 'SELECT TOP 0 *')
            self.assertEqual(server.posts, 0)
            server.fail = 'result'
            with self.assertRaises(OSError):
                query(self.client(server), work, 'schema', 'SELECT TOP 0 *')
            with self.assertRaisesRegex(OSError, 'reserve'):
                query(self.client(server, guard=full), work, 'schema', 'SELECT TOP 0 *')
            self.assertEqual((server.posts, server.gets), (1, 1))

    def test_terminal_jobs_stop_and_running_jobs_pause_without_replacement(self):
        for phase in ('ERROR', 'ABORTED', 'EXECUTING'):
            with self.subTest(phase=phase), tempfile.TemporaryDirectory() as d:
                work = Path(d); server = UwsServer(); server.phase = phase
                error = OSError if phase == 'EXECUTING' else ValueError
                for _ in range(2):
                    with self.assertRaises(error):
                        query(self.client(server, max_wait=0), work, 'schema', 'SELECT TOP 0 *')
                self.assertEqual(server.posts, 1)
                self.assertEqual(server.starts, 0)
                with self.assertRaisesRegex(ValueError, 'active asynchronous query'):
                    query(self.client(server), work, 'different', 'SELECT TOP 0 *')
                self.assertEqual(server.posts, 1)

    def test_full_async_native_acquisition_and_active_cell_resume_ignore_cooldown(self):
        parts = test_gaia_structure.StructureTests().small_parts()
        with tempfile.TemporaryDirectory() as d, patch.object(s, 'strata', lambda: iter(parts)):
            work, output = Path(d)/'work', Path(d)/'out'
            work.mkdir(); output.mkdir()
            server = UwsServer()
            # Use real science fixtures and all original membership/unit checks.
            args = dict(work=work, output=output, reserve=0, progress=lambda *a, **k: None)
            original = server.submit
            def interrupt(q, *args, **kwargs):
                result = original(q, *args, **kwargs)
                if 'COUNT(*)' in q:
                    server.fail = 'poll'
                return result
            with patch.object(server, 'submit', side_effect=interrupt):
                with self.assertRaises(OSError) as caught:
                    s.acquire(2, coverage_quota=1, client=self.client(server), **args)
            self.assertTrue(caught.exception.details['async_active_job'])
            saved_url = a.ResumableAsyncTapClient.active(work)['job_url']
            result = s.acquire(2, coverage_quota=1, client=self.client(server), **args)
            manifest = json.loads((result/'manifest.json').read_text())
            self.assertEqual(manifest['completed_rows'], 4)
            self.assertEqual(sum(j['query'].count('COUNT(*)') > 0 for j in server.jobs.values()), 12)
            self.assertIn(saved_url, server.jobs)
            for part in manifest['partitions']:
                jobs = [f for f in part['files'] if f.endswith('.uws.json')]
                self.assertTrue(jobs)
                for f, info in part['files'].items():
                    self.assertEqual(file_sha256(result/f), info['sha256'])
            before = server.posts
            s.acquire(2, coverage_quota=1, client=self.client(server), **args)
            self.assertEqual(server.posts, before)

    def test_redirect_saves_location_before_get_and_scopes_job_url(self):
        client = TapClient(BASE); seen = []
        client.on_job_url = seen.append
        request = Request(BASE+'/async', data=b'QUERY=SELECT')
        result = client.redirect_handler.redirect_request(request, None, 303, 'See Other', {}, BASE+'/async/42')
        self.assertEqual(seen, [BASE+'/async/42'])
        self.assertEqual(result.get_method(), 'GET')
        for url in ('https://other.test/tap/async/1', BASE+'/async/1/results/result', BASE+'/async/1?x=y'):
            with self.assertRaises(ValueError):
                client.check_job_url(url)


if __name__ == '__main__':
    unittest.main()

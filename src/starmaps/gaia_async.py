"""One resumable UWS query at a time, behind the existing checked TAP interface.

Only immutable, downloaded results enter catalogue evidence. A write-ahead job
journal and active pointer survive socket failures, SIGINT and process restarts.
Uncertain creation is deliberately not retried without a verified job URL.
"""
import json
import os
from pathlib import Path
import re
import time
import uuid
import xml.etree.ElementTree as ET

from starmaps.catalog_download import utc_now
from starmaps.hipparcos_download import file_sha256
from starmaps.tap_client import TapClient, local_name

MIB = 1024**2


class ExecutionLimitExceeded(ValueError):
    """A confirmed terminal service timeout; its partial result is unusable."""


def execution_limit(path):
    root = ET.parse(path).getroot()
    phase = next((e.text for e in root.iter() if local_name(e.tag) == 'phase'), None)
    return (phase or '').strip() == 'ABORTED' and any(
        'maximum execution time' in (e.text or '').lower()
        for e in root.iter() if local_name(e.tag) == 'message')


def durable_json(path, value):
    path = Path(path)
    temp = path.with_name(path.name+'.tmp')
    with temp.open('w') as stream:
        stream.write(json.dumps(value, indent=2, allow_nan=False)+'\n')
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)
    descriptor = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


class ResumableAsyncTapClient:
    """Use under the acquisition workspace lock; no parallel job submissions."""
    def __init__(self, base_url, *, guard, transport=None, sleep=time.sleep,
                 monotonic=time.monotonic, max_wait=300, poll_seconds=1, progress=None):
        self.transport = transport or TapClient(base_url, timeout=70, retries=0)
        self.base_url = base_url.rstrip('/')
        self.guard, self.sleep, self.monotonic = guard, sleep, monotonic
        self.max_wait, self.poll_seconds = max_wait, poll_seconds
        self.progress = progress
        self.network_requests, self.network_seconds = 0, 0.

    def _call(self, method, *args, **kwargs):
        started = self.monotonic()
        self.network_requests += 1  # UWS operations; redirects are part of an operation.
        try:
            return getattr(self.transport, method)(*args, **kwargs)
        finally:
            self.network_seconds += self.monotonic()-started

    @staticmethod
    def active(work):
        path = Path(work)/'.uws-active.json'
        return json.loads(path.read_text()) if path.exists() else None

    def _save(self, path, job):
        self.guard(2*MIB)  # Atomic JSON replacement plus a bounded diagnostic.
        durable_json(path, job)

    def _point(self, path, job):
        pointer = path.parent/'.uws-active.json'
        active = self.active(path.parent)
        if active and active['name'] != job['name']:
            raise ValueError('Resume the active asynchronous query before starting another: '+active['name'])
        self._save(pointer, {'name': job['name'], 'journal': path.name,
                             'job_url': job.get('job_url'), 'run_id': job['run_id']})

    @staticmethod
    def _clear(path, job):
        pointer = path.parent/'.uws-active.json'
        if pointer.exists() and json.loads(pointer.read_text())['name'] == job['name']:
            pointer.unlink()

    @staticmethod
    def _check(job, adql, maxrec, max_bytes, base_url):
        if (job['query'], job['maxrec'], job['max_bytes'], job['tap_url']) != (adql, maxrec, max_bytes, base_url):
            raise ValueError('Changed asynchronous query/checkpoint')

    @staticmethod
    def _verify_description(job, description):
        # Do not lowercase literals or collapse whitespace inside quoted ADQL.
        if not isinstance(description.get('query'), str) or description['query'].strip() != job['query'].strip():
            raise ValueError('Asynchronous job query differs from checkpoint')
        parameters = description.get('parameters', {})
        if parameters.get('runid') != job['run_id'] or parameters.get('maxrec') != str(job['maxrec']):
            raise ValueError('Asynchronous job RUNID/MAXREC differs from checkpoint')

    def _receipt(self, path, job):
        info = dict(job['result_http'])
        evidence = [path.name]
        for key in ('creation_file', 'status_file', 'start_file'):
            if job.get(key):
                evidence.append(job[key])
        info['uws'] = {'job_url': job['job_url'], 'run_id': job['run_id'],
                       'files': sorted(evidence), 'phase': 'COMPLETED'}
        return info

    def recover_receipt(self, adql, path, *, maxrec, max_bytes):
        path = Path(path)
        journal = path.with_suffix('.uws.json')
        if not journal.exists():
            raise ValueError('Unreceipted result has no asynchronous journal; preserve and inspect: '+str(path))
        job = json.loads(journal.read_text())
        self._check(job, adql, maxrec, max_bytes, self.base_url)
        info = job.get('result_http')
        if not info or not path.exists() or path.stat().st_size != info['bytes'] or file_sha256(path) != info['sha256']:
            raise ValueError('Unverified asynchronous result/checkpoint')
        if job['phase'] != 'DOWNLOADED':
            job['phase'] = 'DOWNLOADED'
            self._save(journal, job)
        self._clear(journal, job)
        return self._receipt(journal, job)

    def adopt(self, work, name, job_url):
        """Repair uncertain creation only after matching the service's parameters."""
        if not re.fullmatch(r'[A-Za-z0-9_-]+', name):
            raise ValueError('Invalid query name')
        path = Path(work)/(name+'.uws.json')
        job = json.loads(path.read_text())
        self.transport.check_job_url(job_url)
        if job.get('job_url') == job_url and job.get('adopted_utc'):
            return  # The runner may retry after an unrelated later failure.
        if job.get('job_url') or job.get('result_http'):
            raise ValueError('Only an uncertain submission without a URL can be adopted')
        self._point(path, job)
        temp = path.with_name(name+'-uws-adopt.pending.xml')
        temp.unlink(missing_ok=True)
        self.guard(3*MIB)
        description = self._call('describe', job_url, temp)
        self._verify_description(job, description)
        status = path.with_name(name+'-uws-status.xml')
        os.replace(temp, status)
        job.update(job_url=job_url, phase='CREATED', status_file=status.name,
                   adopted_utc=utc_now(), status_http=description['http'])
        self._save(path, job)
        self._point(path, job)

    def acknowledge_split(self, work, name):
        """Release only a proven timeout with a durable, hash-bound split plan.

        The parent job and its evidence stay immutable. This is safe to replay
        after a crash between committing the split plan and clearing the pointer.
        It never releases a running job or an uncertain submission.
        """
        work = Path(work)
        path = work/(name+'.uws.json')
        job = json.loads(path.read_text())
        split = json.loads((work/(name+'.split.json')).read_text())
        self._check(job, split['query'], split['maxrec'], split['max_bytes'], self.base_url)
        for filename, info in split['evidence'].items():
            if Path(filename).name != filename or file_sha256(work/filename) != info['sha256']:
                raise ValueError('Changed timeout evidence')
        if path.name not in split['evidence'] or job['status_file'] not in split['evidence']:
            raise ValueError('Missing terminal timeout evidence')
        terminal = job.get('server_phase') == 'ABORTED' and execution_limit(work/job['status_file'])
        if not terminal and split.get('retirement'):
            # Explicit operator recovery only: a service may contradict its own
            # earlier fatal/end-time descriptor. Never infer that it stopped.
            # Require successful DELETE plus a subsequent GET 404 for this URL.
            retirement = split['retirement']
            filenames = [retirement.get(k) for k in ('delete_receipt', 'absence_receipt')]
            if not all(f in split['evidence'] for f in filenames):
                raise ValueError('Missing reviewed timeout retirement evidence')
            deletion, absence = [json.loads((work/f).read_text()) for f in filenames]
            root = ET.parse(work/job['status_file']).getroot()
            ended = any((e.text or '').strip() for e in root if local_name(e.tag) == 'endTime')
            fatal_timeout = any(local_name(e.tag) == 'errorSummary' and e.get('type') == 'fatal'
                and any('maximum execution time' in (m.text or '').lower() for m in e.iter()
                        if local_name(m.tag) == 'message') for e in root)
            terminal = (ended and fatal_timeout
                and any(h['phase'] == 'ABORTED' for h in job.get('phase_history', []))
                and deletion.get('job_url') == absence.get('job_url') == job.get('job_url')
                and deletion.get('method') == 'DELETE' and deletion.get('http_status') == 303
                and deletion.get('headers', {}).get('Location') == self.base_url+'/async'
                and absence.get('details', {}).get('status') == 404
                and absence.get('details', {}).get('method') == 'GET')
        if (not terminal or job.get('result_http') or not job.get('job_url')
                or split.get('parent_job_url') != job['job_url']):
            raise ValueError('Only a confirmed execution-limit abortion may be split')
        active = self.active(work)
        if active and active['name'] == name:
            if active.get('job_url') != job['job_url'] or active['run_id'] != job['run_id']:
                raise ValueError('Changed active timeout identity')
            self._clear(path, job)

    def sync(self, adql, path, *, maxrec=1000, max_bytes=MIB):
        path = Path(path)
        if not re.fullmatch(r'[A-Za-z0-9_-]+', path.stem):
            raise ValueError('Invalid query name')
        journal = path.with_suffix('.uws.json')
        job = json.loads(journal.read_text()) if journal.exists() else None
        if path.exists():
            return self.recover_receipt(adql, path, maxrec=maxrec, max_bytes=max_bytes)
        if job:
            self._check(job, adql, maxrec, max_bytes, self.base_url)
        else:
            self.guard(max_bytes+4*MIB)
            job = {'format': 'starmaps.tap-uws-query', 'version': 1, 'name': path.stem,
                   'tap_url': self.base_url, 'query': adql, 'maxrec': maxrec, 'max_bytes': max_bytes,
                   'run_id': 'starmaps-'+uuid.uuid4().hex, 'phase': 'PREPARED', 'created_utc': utc_now()}
            self._point(journal, job)
            self._save(journal, job)
        self._point(journal, job)
        try:
            return self._run(path, journal, job)
        except OSError as error:
            error.details = {**getattr(error, 'details', {}), 'query_name': path.stem,
                'query': adql, 'async_active_job': True, 'job_url': job.get('job_url'),
                'run_id': job['run_id']}
            raise

    def _run(self, path, journal, job):
        if not job.get('job_url'):
            if job['phase'] != 'PREPARED':
                raise ValueError('Asynchronous submission outcome unknown; do not resubmit. '
                    f'Reconcile RUNID {job["run_id"]}; use --adopt-async-job {job["name"]} JOB_URL')
            job['phase'] = 'SUBMITTING'
            self._save(journal, job)  # Write intent BEFORE the only creation POST.
            created = path.with_name(path.stem+'-uws-created.xml')
            def remember(url):
                self.transport.check_job_url(url)
                if job.get('job_url') and job['job_url'] != url:
                    raise ValueError('Creation returned conflicting job URLs')
                job.update(job_url=url, phase='CREATED')
                self._save(journal, job)
                self._point(journal, job)
            self.guard(3*MIB)
            url, http = self._call('submit', job['query'], created, maxrec=job['maxrec'],
                                   run_id=job['run_id'], on_job_url=remember)
            remember(url)
            job.update(creation_file=created.name, creation_http=http)
            self._save(journal, job)
        self.transport.check_job_url(job['job_url'])
        if job['phase'] == 'DOWNLOADED':
            raise ValueError('Downloaded asynchronous result is missing; preserve and inspect '+str(path))
        pending = path.with_name(path.stem+'-uws-result.pending.vot')
        if job.get('result_http'):
            # Crash after receipt persistence but before atomic promotion.
            candidate = path if path.exists() else pending
            info = job['result_http']
            if candidate.exists():
                if candidate.stat().st_size != info['bytes'] or file_sha256(candidate) != info['sha256']:
                    raise ValueError('Changed asynchronous pending result')
                os.replace(candidate, path)
                return self.recover_receipt(job['query'], path, maxrec=job['maxrec'], max_bytes=job['max_bytes'])
        began, delay = self.monotonic(), self.poll_seconds
        while True:
            status = path.with_name(path.stem+'-uws-status.xml')
            temp = path.with_name(path.stem+'-uws-status.pending.xml')
            temp.unlink(missing_ok=True)
            self.guard(3*MIB)
            description = self._call('describe', job['job_url'], temp)
            self._verify_description(job, description)
            os.replace(temp, status)
            phase = description['phase'].upper()
            if phase != job.get('server_phase'):
                job.setdefault('phase_history', []).append({'phase': phase, 'time_utc': utc_now()})
                job['phase_history'] = job['phase_history'][-64:]
                if self.progress:
                    self.progress(f'UWS {job["name"]}: {phase}; {job["job_url"]}', flush=True)
            job.update(server_phase=phase, status_file=status.name, status_http=description['http'],
                       polls=job.get('polls', 0)+1)
            self._save(journal, job)
            if phase == 'COMPLETED':
                result_url = description.get('result_url')
                if not result_url:
                    raise ValueError('Completed asynchronous job has no result')
                self.transport.check_url(result_url)
                self.guard(job['max_bytes']+3*MIB)
                pending.unlink(missing_ok=True)  # No receipt: interrupted GET, not a new job.
                http = self._call('download', result_url, pending, max_bytes=job['max_bytes'])
                if job.get('result_http') and http['sha256'] != job['result_http']['sha256']:
                    raise ValueError('Asynchronous result changed on resume')
                # Fsync result before journalling its hash; journal before rename.
                with pending.open('rb') as stream:
                    os.fsync(stream.fileno())
                job.update(result_http=http, phase='RESULT_SAVED')
                self._save(journal, job)
                os.replace(pending, path)
                return self.recover_receipt(job['query'], path, maxrec=job['maxrec'], max_bytes=job['max_bytes'])
            if phase in ('ERROR', 'ABORTED'):
                error = ExecutionLimitExceeded if phase == 'ABORTED' and execution_limit(status) else ValueError
                raise error(f'Asynchronous job {phase}; inspect {status}. No replacement was submitted.')
            if phase == 'PENDING':
                # A confirmed PENDING phase permits RUN even after an uncertain
                # earlier start response; queued/running jobs are never restarted.
                start = path.with_name(path.stem+'-uws-start.xml')
                if start.exists():
                    raise ValueError('Job remained PENDING after a confirmed RUN; inspect '+str(status))
                job['phase'] = 'STARTING'
                self._save(journal, job)
                self.guard(3*MIB)
                http = self._call('start', job['job_url'], start)
                job.update(start_file=start.name, start_http=http, phase='RUN_REQUESTED')
                self._save(journal, job)
                continue
            if phase not in ('QUEUED', 'EXECUTING', 'HELD', 'SUSPENDED'):
                raise ValueError('Unexpected asynchronous phase: '+phase)
            if self.monotonic()-began >= self.max_wait:
                raise OSError('TAP transport failed: asynchronous job still active; resume saved job')
            self.sleep(min(delay, 10))
            delay = min(max(delay*2, 1), 10)

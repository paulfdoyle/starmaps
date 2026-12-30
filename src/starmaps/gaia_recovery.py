"""Split confirmed execution-limit failures without repeating successful work."""

import copy
from pathlib import Path
import time
from uuid import uuid4
import xml.etree.ElementTree as ET

from starmaps.gaia_download import (
    FIELDS, SOURCE_TABLE, GaiaConfig, count, file_sha256, load_state, save_json,
)
from starmaps.tap_client import local_name


def split_timed_out_partitions(work, client, *, sleep=time.sleep):
    work = Path(work)
    state = load_state(work)
    config = GaiaConfig(**state['config'])
    if config.partition_axis != 'source_id' or client.base_url != state['tap_url']:
        raise ValueError('Timeout recovery requires the saved source-ID plan and service')
    recovery_id = uuid4().hex[:12]
    save_json(work / f'recovery-{recovery_id}-before.json', state)
    timed_out = []
    # Finish observing the existing two-job window before creating new jobs.
    # A completed prefetched result stays available and will not be resubmitted.
    for part in state['partitions']:
        if part['phase'] == 'verified' or not part.get('job_url'):
            continue
        path = work / f'{part["id"]}-recovery-{recovery_id}.xml'
        deadline = time.monotonic() + config.job_wait_seconds
        while True:
            path.unlink(missing_ok=True)
            job = client.describe(part['job_url'], path)
            if not job['query'] or ' '.join(job['query'].lower().split()) != ' '.join(part['query'].lower().split()):
                raise ValueError('Recovery job query differs from the saved plan')
            if job['phase'] in ('COMPLETED', 'ABORTED', 'ERROR', 'ARCHIVED', 'UNKNOWN'):
                break
            if time.monotonic() >= deadline:
                raise TimeoutError('Prefetched job still active; checkpoint retained')
            sleep(2)
        part.update(phase=job['phase'], last_job_http=job['http'])
        if job['phase'] == 'COMPLETED':
            continue
        messages = [element.text or '' for element in ET.parse(path).getroot().iter()
                    if local_name(element.tag) == 'message']
        if job['phase'] != 'ABORTED' or not any('maximum execution time' in message.lower() for message in messages):
            raise ValueError('Only confirmed service execution-limit abortions can be split automatically')
        if part['expected_rows'] <= 1 or part.get('split_depth', 0) >= 12:
            raise ValueError('Timed-out partition cannot be reduced further within the recovery limit')
        part['terminal_description'] = {'file': path.name, 'sha256': file_sha256(path)}
        timed_out.append(part['id'])
    if not timed_out:
        raise ValueError('No confirmed timed-out partitions to split')
    replacements = []
    for part in state['partitions']:
        if part['id'] not in timed_out:
            replacements.append(part)
            continue
        lo, hi = part['bounds']
        if type(lo) is not int or type(hi) is not int or hi - lo < 2:
            raise ValueError('Cannot subdivide non-integer or exhausted source-ID bounds')
        mid = (lo + hi) // 2
        predicate = config.selections()[part['sample']]
        left = count(work, state, client, f'({predicate}) AND source_id >= {lo} AND source_id < {mid}')
        if not 0 <= left <= part['expected_rows']:
            raise ValueError('Inconsistent subdivision count')
        children = []
        for suffix, bounds, rows in [('a', [lo, mid], left), ('b', [mid, hi], part['expected_rows'] - left)]:
            selection = f'({predicate}) AND source_id >= {bounds[0]} AND source_id < {bounds[1]}'
            child = {'id': part['id'] + suffix, 'sample': part['sample'], 'axis': 'source_id',
                     'bounds': bounds, 'expected_rows': rows, 'predicate': selection,
                     'phase': 'planned', 'run_id': 'starmaps-' + uuid4().hex,
                     'query': f'SELECT {", ".join(FIELDS)} FROM {SOURCE_TABLE} WHERE {selection}',
                     'parent_partition': part['id'], 'split_depth': part.get('split_depth', 0) + 1}
            children.append(child)
        state.setdefault('superseded_partitions', []).append(copy.deepcopy(part))
        replacements.extend(children)
    state['partitions'] = replacements
    state.setdefault('recoveries', []).append({'id': recovery_id, 'parents': timed_out,
        'method': 'Confirmed execution-limit failures only; exact integer bisection and retained count query',
        'recovery_module_sha256': file_sha256(__file__)})
    save_json(work / 'state.json', state)
    return len(timed_out)

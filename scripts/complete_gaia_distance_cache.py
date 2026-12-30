#!/usr/bin/env python3
"""Complete uncached full-Gaia fits alongside the I/O-bound point renderer."""
import gc
import json
from pathlib import Path
import time

import pyarrow as pa
from gaia_diagnostic_io import guard, now, save
from render_full_gaia_galaxy_prior import DEFAULT_OUTPUT, prefetch_files, process_file, validate_fast_sampler


def main():
    output = DEFAULT_OUTPUT
    inputs = json.loads((output/'inputs.json').read_text())
    assert not inputs['fingerprint']['test_subset']
    proofs = inputs['files']
    states = [(p, (output/'distances'/(Path(p['file']).stem+'.json')).exists()) for p in proofs]
    available = [p for p, exists in states if exists]
    pending = list(reversed([p for p, exists in states if not exists]))
    start = len(available)
    validation = output/'fit-worker-validation'
    validation.mkdir(exist_ok=True)
    validate_fast_sampler(validation)
    storage = Path(json.loads((output/'storage.json').read_text())['root'])
    rows = sum(p['rows'] for p in available)
    started = time.monotonic()
    print(f'{start} complete fit files reused; completing {len(proofs)-start} remaining files', flush=True)
    for completed, info, loaded in prefetch_files(pending, output, 0, workers=4):
        index = start+completed
        guard(output); guard(storage)
        result = process_file(info, output, loaded)
        del result, loaded
        rows += info['rows']
        if index%5==0 or index==len(proofs):
            report = {'phase': 'completing_full_distance_cache', 'files': index, 'total_files': len(proofs),
                      'source_rows_with_saved_distance_or_nan': rows, 'elapsed_seconds': time.monotonic()-started,
                      'updated_utc': now()}
            save(output/'fit-progress.json', report)
            print(f'{index}/{len(proofs)} fit files · {rows:,} source rows accounted', flush=True)
        if index%10==0:
            gc.collect(); pa.default_memory_pool().release_unused()
    print('All full-catalogue distance files are complete', flush=True)


if __name__=='__main__':
    main()

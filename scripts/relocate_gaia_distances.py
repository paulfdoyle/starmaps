#!/usr/bin/env python3
"""Move only this diagnostic's derived distance blobs to verified T5 shards."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import shutil
import time

import numpy as np
from gaia_diagnostic_io import save, now

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT/'datasets/gaia-light-diagnostics/full-galaxy-prior'
BASE = Path('/Volumes/STARMAP/starmaps-data/catalogues/galactic-catalogues/gaia-galaxy-prior-full-v1')


def main():
    started = time.monotonic()
    chunks = BASE/'chunks'
    chunks.mkdir(parents=True, exist_ok=True)
    save(OUTPUT/'storage.json', {'status': 'migrating', 'mode': 'sharded-external',
         'root': str(chunks), 'native_inputs_moved': False, 'started_utc': now()})
    proofs = json.loads((OUTPUT/'inputs.json').read_text())['files']
    # Reverse native order lets resumed projection read the earlier cached
    # files locally while the later files are moved in the background.
    receipts = [OUTPUT/'distances'/(Path(p['file']).stem+'.json') for p in reversed(proofs)]
    receipts = [p for p in receipts if p.exists()]

    def one(receipt):
        record = json.loads(receipt.read_text())
        logical = OUTPUT/record['distance_file']
        physical = chunks/logical.stem[7:9]/logical.name
        physical.parent.mkdir(parents=True, exist_ok=True)
        expected = record['distance_sha256']
        payload = None
        if physical.exists():
            candidate = physical.read_bytes()
            if hashlib.sha256(candidate).hexdigest()==expected:
                payload = candidate
        if payload is None:
            previous = BASE/'distances'/logical.name
            if previous.exists() and previous.stat().st_size==record['source_rows']*8:
                candidate = previous.read_bytes()
                if hashlib.sha256(candidate).hexdigest()==expected:
                    previous.replace(physical)
                    payload = candidate
        if payload is None:
            payload = logical.read_bytes()
            assert hashlib.sha256(payload).hexdigest()==expected
            pending = physical.with_suffix('.copy-part')
            pending.write_bytes(payload)
            readback = pending.read_bytes()
            assert hashlib.sha256(readback).hexdigest()==expected
            pending.replace(physical)
            payload = readback
        values = np.frombuffer(payload, dtype='<f8')
        missing = np.isnan(values)
        assert len(values)==record['source_rows'] and int(missing.sum())==record['unplaced_nan_rows']
        placed = values[~missing]
        assert np.all(np.isfinite(placed)&(placed>0))
        link = logical.with_suffix('.migration-link')
        link.unlink(missing_ok=True)
        link.symlink_to(physical)
        link.replace(logical)
        stat = physical.stat()
        return logical.name, {'sha256': expected, 'bytes': stat.st_size, 'modified_ns': stat.st_mtime_ns,
             'rows': len(values), 'nan_rows': int(missing.sum()),
             'max_distance_kpc': float(placed.max()) if len(placed) else 0.,
             'beyond_240_kpc': int((placed>240).sum()), 'path': str(physical)}

    verified = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        for i, (name, check) in enumerate(pool.map(one, receipts), 1):
            verified[name] = check
            if i%100==0 or i==len(receipts):
                save(OUTPUT/'storage-progress.json', {'files_verified': i, 'total_files': len(receipts),
                     'elapsed_seconds': time.monotonic()-started})
                print(f'Moved and verified {i}/{len(receipts)} cached distance files', flush=True)
    save(OUTPUT/'migration-readback.json', {'status': 'passed', 'checked_utc': now(), 'files': verified})
    previous = BASE/'distances'
    if previous.exists():
        shutil.rmtree(previous)
    save(OUTPUT/'storage.json', {'status': 'complete', 'mode': 'sharded-external',
         'root': str(chunks), 'native_inputs_moved': False, 'files_verified': len(verified),
         'completed_utc': now(), 'elapsed_seconds': time.monotonic()-started})
    print('Derived cache relocation complete', flush=True)


if __name__=='__main__':
    main()

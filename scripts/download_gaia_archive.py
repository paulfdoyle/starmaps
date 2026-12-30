#!/usr/bin/env python3
"""Unattended bounded all-row native Gaia bulk projections; resumable raw input."""
import argparse
from pathlib import Path
import sys
import time
import json
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from starmaps.gaia_archive import run
from starmaps.gaia_bulk_transport import transient

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,default=ROOT/'data/raw/candidates/gaia-archive-v1')
    p.add_argument('--worker',type=int,default=0);p.add_argument('--workers',type=int,default=2)
    p.add_argument('--cap-gib',type=int);p.add_argument('--max-files',type=int)
    p.add_argument('--reuse',type=Path,action='append',default=[ROOT/'data/raw/in-progress/gaia-structure-v2/bulk-v1'])
    a=p.parse_args()
    if a.cap_gib is None:
        plan=ROOT/'data/processed/planning/gaia_archive_allocation.json'
        allocation=json.loads(plan.read_text()) if plan.exists() else {}
        cap=allocation.get('cap_bytes_by_worker',{}).get(str(a.worker),allocation.get('cap_bytes_per_worker',150*1024**3))
        a.cap_gib=int(cap/1024**3)
    while True:
        try:
            run(a.root,worker=a.worker,workers=a.workers,cap_gib=a.cap_gib,reuse=a.reuse,max_files=a.max_files)
            break
        except Exception as error:
            if not transient(error):raise
            print(f'Transient network failure; retaining resume checkpoint: {error}',file=sys.stderr,flush=True)
            time.sleep(60)

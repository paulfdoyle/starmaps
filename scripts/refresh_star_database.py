#!/usr/bin/env python3
"""Index completed full Gaia projections and publish native viewer annotations."""
import argparse,json,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from starmaps.catalogue_db import refresh_archive
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db',type=Path,default=ROOT/'data/processed/star-database/catalogues.duckdb')
    p.add_argument('--archive',type=Path,default=ROOT/'data/raw/candidates/gaia-archive-v1')
    p.add_argument('--watch',action='store_true');p.add_argument('--interval',type=int,default=900)
    a=p.parse_args()
    if a.interval<60:p.error('Interval must be at least 60 seconds')
    previous=None
    while True:
        proofs=sorted(str(p) for p in a.archive.glob('worker-*/retained/*.json'))
        if proofs!=previous:
            print(json.dumps(refresh_archive(a.db,a.archive),indent=2),flush=True);previous=proofs
        if not a.watch:break
        time.sleep(a.interval)

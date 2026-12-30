#!/usr/bin/env python3
"""Download and verify the complete pinned BeSSeL/VERA publication tables."""
import argparse
import json
import os
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from starmaps.maser_tracers import WORK, build

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--work',type=Path,default=WORK)
    p.add_argument('--staging-dir',type=Path)
    a=p.parse_args()
    staging=a.staging_dir
    storage=a.work/'storage.json'
    if staging is None and storage.exists():
        candidate=Path(json.loads(storage.read_text())['external_staging'])
        if os.path.ismount(Path(*candidate.parts[:3])):staging=candidate/'maser-tracers'
    report=build(a.work,staging)
    print(json.dumps({k:v for k,v in report.items() if k!='raw_sources'},indent=2))

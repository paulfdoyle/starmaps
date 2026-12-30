#!/usr/bin/env python3
"""Build an atomic queryable index over verified local scientific catalogues."""
import argparse
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from starmaps.catalogue_db import build

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,default=ROOT/'data/processed/star-database/catalogues.duckdb')
    p.add_argument('--work',type=Path,default=ROOT/'data/raw/in-progress/gaia-structure-v2')
    p.add_argument('--exoplanets',type=Path)
    a=p.parse_args();print(json.dumps(build(a.output,work=a.work,exoplanets=a.exoplanets),indent=2))

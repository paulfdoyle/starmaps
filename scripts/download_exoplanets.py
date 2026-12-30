#!/usr/bin/env python3
"""Download and verify the bounded confirmed NASA composite planet catalogue."""
import argparse
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from starmaps.exoplanet_download import acquire

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,default=ROOT/'data/raw/candidates/nasa-exoplanets/pscomppars-v1')
    print(json.dumps(acquire(p.parse_args().output),indent=2))

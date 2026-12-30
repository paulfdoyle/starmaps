#!/usr/bin/env python3
"""Apply an authorized larger Gaia acquisition budget and staged density target."""
import argparse
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from starmaps.acquisition_budget import expand

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reserve-gib',type=float,default=10)
    parser.add_argument('--quota',type=int,default=4096)
    parser.add_argument('--coverage-quota',type=int,default=256)
    args=parser.parse_args()
    print(json.dumps(expand(args.reserve_gib,final_quota=args.quota,coverage_quota=args.coverage_quota),indent=2))

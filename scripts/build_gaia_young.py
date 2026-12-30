#!/usr/bin/env python3
"""Build exact-ID hot-star parents and verified nearby young-star tracer profiles."""
import argparse
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from starmaps.gaia_young import WORK, extract_parent_base
from starmaps.gaia_young_sample import build_sample

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work', type=Path, default=WORK)
    parser.add_argument('--stage', choices=['base','sample','all'], default='all')
    args = parser.parse_args()
    if args.stage in ['base','all']:
        extract_parent_base(args.work)
    if args.stage in ['sample','all']:
        build_sample(args.work)

#!/usr/bin/env python3
"""Download native Gaia DR4 ap_hot and bounded quality/extinction enrichment."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from starmaps.gaia_young import WORK, download_hot, download_enrichment

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work', type=Path, default=WORK)
    parser.add_argument('--workers', type=int, default=8, choices=range(1, 9))
    parser.add_argument('--stage', choices=['hot', 'enrich', 'all'], default='all')
    args = parser.parse_args()
    if args.stage in ['hot', 'all']:
        download_hot(args.work, args.workers)
    if args.stage in ['enrich', 'all']:
        download_enrichment(args.work)

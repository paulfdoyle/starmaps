#!/usr/bin/env python3
"""Review Gaia quality and export candidate decisions without changing the app."""

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from starmaps.gaia_quality import build_review_cache, review


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--snapshot', type=Path, help='Build a new analysis cache, then stop')
    parser.add_argument('--diagnostics', type=Path)
    parser.add_argument('--probe', type=Path)
    parser.add_argument('--baseline', type=Path, default=ROOT/'data/processed/planning/gaia_dr4_acquisition_baseline.json')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.snapshot:
        report = build_review_cache(args.snapshot, args.cache)
    else:
        if not (args.diagnostics and args.probe and args.output):
            parser.error('Review requires --diagnostics, --probe and a new --output directory')
        report = review(args.cache, args.diagnostics, args.probe, args.baseline, args.output)
    print(json.dumps({key: report[key] for key in ('status', 'eligible_nearby_rows', 'sample_rows') if key in report}, indent=2))


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""Download and verify the full Gaia DR4 very-bright product; optionally enable Rust sky use."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from starmaps.gaia_vbs import WORK, OUTPUT, create_snapshot, register_snapshot
from starmaps.catalogue_sources import DEFAULT_COLLECTION


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work-dir', type=Path, default=WORK)
    parser.add_argument('--output-dir', type=Path, default=OUTPUT)
    parser.add_argument('--collection', type=Path, default=DEFAULT_COLLECTION)
    parser.add_argument('--register', action='store_true', help='Enable verified supplement in Rust Gaia Sun sky; keep Current default')
    args = parser.parse_args()
    path = create_snapshot(args.work_dir, args.output_dir, collection=args.collection)
    if args.register: register_snapshot(path, collection=args.collection)
    print(path)
    print('Complete native product retained; unchanged Hipparcos V fallback is labelled; no supplement 3D distances approved.')


if __name__ == '__main__': main()

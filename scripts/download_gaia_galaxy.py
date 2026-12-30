#!/usr/bin/env python3
"""Download an extendable Gaia survey sample, preserving a hard disk reserve."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from starmaps.gaia_galaxy import acquire, WORK, OUTPUT, GIB


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rows', type=int, default=1_000_000)
    parser.add_argument('--work-dir', type=Path, default=WORK)
    parser.add_argument('--output-dir', type=Path, default=OUTPUT)
    parser.add_argument('--max-workspace-gib', type=float, default=8)
    parser.add_argument('--reserve-gib', type=float, default=100)
    args = parser.parse_args()
    path = acquire(args.rows, work=args.work_dir, output=args.output_dir,
                   max_bytes=int(args.max_workspace_gib*GIB), reserve=int(args.reserve_gib*GIB))
    print(path, flush=True)


if __name__ == '__main__':
    main()

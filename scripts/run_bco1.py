#!/usr/bin/env python3
"""Run the BCO1 star visualization."""
from __future__ import annotations

import sys
import argparse
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from starmaps.bco1 import main


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--catalogue', choices=('legacy', 'hipparcos-1997', 'gaia-dr4'), default='legacy',
                        help='Initial catalogue (default: Bright star catalogue)')
    parser.add_argument('--view', choices=('external', 'sky'), default='external')
    parser.add_argument('--max-stars', type=int, default=20000,
                        help='Imported external-view sprite budget after radius filtering (default: 20000); bright sky is uncapped')
    parser.add_argument('--collection', type=Path, default=None, help='Alternate verified catalogue collection JSON')
    args = parser.parse_args()
    if args.max_stars < 1:
        parser.error('--max-stars must be positive')
    options = vars(args)
    if args.collection is None:
        options.pop('collection')
    main(**options)

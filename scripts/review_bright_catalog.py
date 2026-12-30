#!/usr/bin/env python3
"""Review bright-set changes using saved BSC and Hipparcos data; no network or promotion."""

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from starmaps.catalog_review import DEFAULT_OUTPUT, build_review, write_review


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidate', type=Path, required=True, help='Verified BSC snapshot directory')
    parser.add_argument('--output-dir', type=Path, default=DEFAULT_OUTPUT, help='Directory without existing review outputs')
    args = parser.parse_args(argv)
    try:
        rows, summary = build_review(args.candidate)
        output = write_review(rows, summary, args.output_dir)
    except (ValueError, OSError, KeyError) as error:
        print(f'Catalog review failed: {error}', file=sys.stderr)
        return 1
    print(f"Reviewed {len(rows)} entries: {summary['actions']}. Outputs: {output}")
    print('The current catalog and renderer inputs are unchanged.')
    return 0


if __name__ == '__main__':
    sys.exit(main())

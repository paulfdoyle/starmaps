#!/usr/bin/env python3
"""Normalize a verified Hipparcos or reviewed Gaia snapshot to a new candidate."""

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path)
    parser.add_argument('--catalog', choices=['hipparcos', 'gaia-dr4'])
    parser.add_argument('--review', type=Path, help='Gaia quality-review output directory')
    parser.add_argument('--diagnostics', type=Path, help='Verified Gaia core diagnostic supplement')
    args = parser.parse_args(argv)
    try:
        import json
        source = json.loads((args.snapshot / 'manifest.json').read_text())
        catalog = args.catalog or ('gaia-dr4' if source.get('table') == 'gaiadr4.gaia_source' else 'hipparcos')
        if catalog == 'gaia-dr4':
            if not args.review or not args.diagnostics:
                parser.error('Gaia normalization requires --review and --diagnostics')
            from starmaps.gaia_normalized import DEFAULT_OUTPUT_DIR, normalize_gaia
            destination, report = normalize_gaia(args.snapshot, args.review, args.diagnostics,
                output_dir=args.output_dir or DEFAULT_OUTPUT_DIR, progress=lambda s: print(s, flush=True))
        else:
            if args.review or args.diagnostics:
                parser.error('--review and --diagnostics apply to Gaia only')
            from starmaps.normalized_catalog import DEFAULT_OUTPUT_DIR, normalize_hipparcos
            destination, report = normalize_hipparcos(args.snapshot, output_dir=args.output_dir or DEFAULT_OUTPUT_DIR)
    except (ImportError, ValueError, OSError, KeyError) as error:
        print(f'Normalization failed: {error}', file=sys.stderr)
        return 1
    print(f'Normalized candidate: {destination}')
    print(report['status'], report['checks'])
    print('Current app inputs unchanged.')
    return 0


if __name__ == '__main__':
    sys.exit(main())

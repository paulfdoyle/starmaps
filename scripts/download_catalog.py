#!/usr/bin/env python3
"""Download BSC5P, Hipparcos or bounded Gaia DR4 candidates with provenance."""

import argparse
from pathlib import Path
import sys
import json
import os
import shutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from starmaps.catalog_download import (
    DEFAULT_BSC_REFERENCE, DEFAULT_CURRENT_CATALOG, DEFAULT_OUTPUT_DIR,
    create_bsc_snapshot,
)
from starmaps.hipparcos_download import (
    DEFAULT_OUTPUT_DIR as HIPPARCOS_OUTPUT_DIR, create_hipparcos_snapshot,
)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--catalog', choices=['bsc5', 'hipparcos', 'gaia-dr4'], default='bsc5', help='Source adapter (default: bsc5)')
    parser.add_argument('--output-dir', type=Path, help='Parent for a new unique candidate snapshot; defaults by catalogue')
    parser.add_argument('--input-file', type=Path, help='Import source.tdat.gz (BSC) or native hip_main.dat (Hipparcos) offline')
    parser.add_argument('--readme', type=Path, help='Original CDS ReadMe, required for offline Hipparcos import')
    parser.add_argument('--reference', type=Path, help='BSC only: pinned raw source used for verification')
    parser.add_argument('--current-catalog', type=Path, default=DEFAULT_CURRENT_CATALOG, help='Existing runtime JSON, read only for comparison')
    parser.add_argument('--timeout', type=float, default=30, help='HTTP timeout in seconds (0 < timeout <= 120)')
    parser.add_argument('--retries', type=int, default=2, help='Transient HTTP retry count (0 to 5)')
    parser.add_argument('--sample', choices=['sky', 'nearby', 'both'], help='Gaia sample (default: both)')
    parser.add_argument('--partition-axis', choices=['ra', 'source_id'], help='Gaia partition index (default: ra; source_id recommended for ESA)')
    parser.add_argument('--sky-limit-g', type=float, help='Gaia G cutoff (default: 12)')
    parser.add_argument('--nearby-radius-pc', type=float, help='Gaia inverse-parallax selection radius (default: 100 pc)')
    parser.add_argument('--nearby-min-snr', type=float, help='Explicit nearby parallax_over_error cut (default: 0, no quality cut)')
    parser.add_argument('--max-total-rows', type=int, help='Gaia row budget, counting sample overlap (default: 5000000)')
    parser.add_argument('--max-partition-rows', type=int, help='Gaia row budget per query (default: 200000)')
    parser.add_argument('--max-download-gib', type=float, help='Gaia retained raw-result budget (default: 8 GiB)')
    parser.add_argument('--reserve-gib', type=float, help='Free disk reserve (default: 1 GiB)')
    parser.add_argument('--tap-url', help='Gaia HTTPS TAP service (default: official ESA service)')
    parser.add_argument('--gaia-work-dir', type=Path, help='Parent directory for new Gaia checkpoints')
    parser.add_argument('--resume', type=Path, help='Resume an existing Gaia checkpoint directory')
    parser.add_argument('--job-wait', type=float, help='Wait limit per UWS job in seconds (default: 600)')
    parser.add_argument('--plan-only', action='store_true', help='Gaia: fetch schema/counts and save a plan without data jobs')
    parser.add_argument('--estimate-only', action='store_true', help='Gaia: report configured-cap disk estimate without network')
    parser.add_argument('--split-timed-out', action='store_true', help='Gaia source-ID plans: subdivide confirmed execution-limit failures and resume')
    args = parser.parse_args(argv)
    if args.catalog == 'gaia-dr4':
        if args.input_file or args.readme or args.reference:
            parser.error('Gaia uses TAP/checkpoints; offline imports are not supported by this adapter')
        if args.current_catalog != DEFAULT_CURRENT_CATALOG:
            parser.error('Gaia records the active default catalogue; --current-catalog is for the other adapters')
        if args.plan_only and args.estimate_only:
            parser.error('Choose either --plan-only or --estimate-only')
        return run_gaia(args)
    gaia_flags = ('sample', 'partition_axis', 'sky_limit_g', 'nearby_radius_pc', 'nearby_min_snr', 'max_total_rows',
                  'max_partition_rows', 'max_download_gib', 'reserve_gib', 'tap_url', 'gaia_work_dir', 'resume', 'job_wait')
    if args.plan_only or args.estimate_only or args.split_timed_out or any(getattr(args, name) is not None for name in gaia_flags):
        parser.error('Gaia selection/planning flags require --catalog gaia-dr4')
    if args.catalog == 'hipparcos' and args.reference is not None:
        parser.error('--reference applies to BSC5P only')
    if args.catalog == 'bsc5' and args.readme is not None:
        parser.error('--readme applies to Hipparcos only')
    if args.catalog == 'hipparcos' and (args.input_file is None) != (args.readme is None):
        parser.error('Offline Hipparcos import requires both --input-file and --readme')
    try:
        if args.catalog == 'hipparcos':
            destination, report = create_hipparcos_snapshot(
                output_dir=args.output_dir or HIPPARCOS_OUTPUT_DIR,
                input_file=args.input_file, readme_file=args.readme,
                current_path=args.current_catalog, timeout=args.timeout, retries=args.retries)
        else:
            destination, report = create_bsc_snapshot(
                output_dir=args.output_dir or DEFAULT_OUTPUT_DIR, input_file=args.input_file,
                reference_path=args.reference or DEFAULT_BSC_REFERENCE, current_path=args.current_catalog,
                timeout=args.timeout, retries=args.retries)
    except (ValueError, OSError) as error:
        print(f'Catalog acquisition failed: {error}', file=sys.stderr)
        return 1
    print(f'Candidate snapshot: {destination}')
    if args.catalog == 'hipparcos':
        print(f"Verification: {report['status']}; {report['completeness']['rows']} HIP entries; "
              f"{report['completeness']['source_fields']} native fields")
    else:
        print(f"Verification: {report['status']}; {report['completeness']['rows']} HR entries; "
              f"{report['completeness']['bright_stellar_rows']} stars at V <= 6.5")
    print('The current catalog and renderer inputs are unchanged.')
    return 0 if report['status'] in ('verified_against_pinned_reference', 'verified_source_complete_candidate_only') else 2


def run_gaia(args):
    from starmaps.gaia_download import (DEFAULT_OUTPUT_DIR as GAIA_OUTPUT_DIR, DEFAULT_WORK_DIR,
        GaiaConfig, GIB, TAP_URL, create_work, estimate, fetch_download, load_state, plan_download)
    from starmaps.tap_client import TapClient
    work = None
    try:
        if args.resume:
            work = args.resume
            state = load_state(work)
            config = GaiaConfig(**state['config'])
            tap_url = state['tap_url']
            overrides = ('sample', 'partition_axis', 'sky_limit_g', 'nearby_radius_pc', 'nearby_min_snr', 'max_total_rows',
                         'max_partition_rows', 'max_download_gib', 'reserve_gib', 'tap_url', 'gaia_work_dir', 'job_wait')
            if any(getattr(args, name) is not None for name in overrides):
                raise ValueError('Resume uses saved service, selection and budgets; do not override those flags')
        else:
            defaults = GaiaConfig()
            config = GaiaConfig(**{name: getattr(args, name) if getattr(args, name) is not None else getattr(defaults, name)
                for name in ('sample', 'partition_axis', 'sky_limit_g', 'nearby_radius_pc', 'nearby_min_snr', 'max_total_rows', 'max_partition_rows')},
                max_download_bytes=int(args.max_download_gib * GIB) if args.max_download_gib is not None else defaults.max_download_bytes,
                reserve_bytes=int(args.reserve_gib * GIB) if args.reserve_gib is not None else defaults.reserve_bytes,
                job_wait_seconds=args.job_wait if args.job_wait is not None else defaults.job_wait_seconds).validate()
            tap_url = args.tap_url or TAP_URL
        if args.estimate_only:
            print(json.dumps(estimate(config, free_bytes=shutil.disk_usage(ROOT).free), indent=2))
            return 0
        if work is None:
            work = create_work(config, tap_url=tap_url, work_parent=args.gaia_work_dir or DEFAULT_WORK_DIR)
        print(f'Gaia checkpoint: {work}', flush=True)
        client = TapClient(tap_url, timeout=args.timeout, retries=args.retries, token=os.environ.get('GAIA_TAP_TOKEN'))
        state = load_state(work)
        if 'counts' not in state:
            state = plan_download(work, client)
        print(json.dumps(state['estimate'], indent=2), flush=True)
        if args.plan_only:
            print('Plan saved; no source-data jobs submitted. Current app inputs unchanged.')
            return 0
        while True:
            try:
                destination, report = fetch_download(work, client, output_dir=args.output_dir or GAIA_OUTPUT_DIR,
                    progress=lambda message: print(message, flush=True))
                break
            except ValueError as error:
                if not args.split_timed_out or str(error) != 'UWS job cannot be downloaded in phase ABORTED':
                    raise
                from starmaps.gaia_recovery import split_timed_out_partitions
                print('Checking confirmed service timeouts before subdividing failed ranges...', flush=True)
                split = split_timed_out_partitions(work, client)
                print(f'Subdivided {split} timed-out ranges; retaining all verified partitions.', flush=True)
        print(f'Candidate snapshot: {destination}')
        print(json.dumps(report, indent=2))
        return 0
    except (ValueError, OSError, KeyError, OverflowError) as error:
        if work is not None and (work / 'state.json').exists():
            saved = load_state(work)
            if 'estimate' in saved:
                print(json.dumps(saved['estimate'], indent=2))
            print(f'Checkpoint retained: {work}', file=sys.stderr)
        print(f'Gaia acquisition failed: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())

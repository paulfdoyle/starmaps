#!/usr/bin/env python3
"""Read-only full audit of a published Gaia selection candidate and app inputs."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))


def verify(snapshot, baseline):
    import numpy as np
    from astropy.table import Table
    from starmaps.gaia_download import GaiaConfig, FIELDS, read_result, validate_partition
    from starmaps.hipparcos_download import file_sha256
    from starmaps.catalog_download import utc_now

    manifest = json.loads((snapshot / 'manifest.json').read_text())
    if manifest.get('status') != 'verified_bounded_selections_candidate_only' or manifest.get('table') != 'gaiadr4.gaia_source':
        raise ValueError('Expected a published verified Gaia DR4 selection candidate')
    for name, info in manifest['files'].items():
        if Path(name).name != name or file_sha256(snapshot / name) != info['sha256'] or (snapshot / name).stat().st_size != info['bytes']:
            raise ValueError(f'Candidate checksum, size or path mismatch: {name}')
    config = GaiaConfig(**manifest['config']).validate()
    jobs = json.loads((snapshot / 'queries-and-jobs.json').read_text())
    totals = {sample: 0 for sample in config.selections()}
    missing_parallax = dict(totals)
    nonpositive_parallax = dict(totals)
    epochs = {sample: set() for sample in totals}
    quality_flags = {sample: {name: {'true': 0, 'false': 0, 'missing': 0}
                    for name in ('unreliable_astrometry', 'unreliable_g_photometry')}
                    for sample in totals}
    units = None
    with tempfile.TemporaryDirectory(prefix='starmaps-gaia-audit-') as temporary:
        with closing(sqlite3.connect(Path(temporary) / 'ids.sqlite')) as db:
            db.execute('CREATE TABLE ids (sample TEXT, source_id TEXT, PRIMARY KEY(sample,source_id)) WITHOUT ROWID')
            for part in jobs['partitions']:
                raw, fields = read_result(snapshot / (part['id'] + '.vot'))
                typed = Table.read(snapshot / (part['id'] + '.ecsv.gz'), format='ascii.ecsv')
                ids = validate_partition(typed, part, config)
                validate_partition(raw, part, config)
                if typed.meta.get('fields') != fields or typed.meta.get('query') != part['query']:
                    raise ValueError('Typed query/source-field metadata mismatch')
                for name in FIELDS:
                    left, right = raw[name], typed[name]
                    mask = np.ma.getmaskarray(left)
                    if (left.unit != right.unit or left.description != right.description or left.meta != right.meta
                            or left.dtype.kind != right.dtype.kind
                            or not np.array_equal(mask, np.ma.getmaskarray(right))
                            or not np.array_equal(np.asarray(left)[~mask], np.asarray(right)[~mask])):
                        raise ValueError(f'Raw/typed value, mask, datatype, unit or metadata mismatch: {name}')
                db.executemany('INSERT INTO ids VALUES (?,?)', ((part['sample'], value) for value in ids))
                db.commit()
                totals[part['sample']] += len(typed)
                mask = np.ma.getmaskarray(typed['parallax'])
                missing_parallax[part['sample']] += int(mask.sum())
                nonpositive_parallax[part['sample']] += int((~mask & (np.asarray(typed['parallax']) <= 0)).sum())
                epoch_mask = np.ma.getmaskarray(typed['ref_epoch'])
                epochs[part['sample']].update(map(float, np.unique(np.asarray(typed['ref_epoch'])[~epoch_mask])))
                for name, counts in quality_flags[part['sample']].items():
                    flag = typed[name]
                    mask = np.ma.getmaskarray(flag)
                    values = np.asarray(flag, dtype=bool)
                    counts['true'] += int((~mask & values).sum())
                    counts['false'] += int((~mask & ~values).sum())
                    counts['missing'] += int(mask.sum())
                units = {name: str(typed[name].unit) if typed[name].unit is not None else None for name in FIELDS}
                print(f'Audited {part["id"]} ({part["sample"]}): {len(typed)} rows', flush=True)
            indexed = dict(db.execute('SELECT sample, COUNT(*) FROM ids GROUP BY sample'))
            if totals != manifest['sample_rows'] or totals != jobs['counts'] or totals != indexed:
                raise ValueError('Sample counts or unique membership totals disagree')
            overlap = db.execute("SELECT COUNT(*) FROM ids a JOIN ids b ON a.source_id=b.source_id WHERE a.sample='sky' AND b.sample='nearby'").fetchone()[0]
    runtime = json.loads(baseline.read_text())['runtime_files']
    for name, checksum in runtime.items():
        if file_sha256(ROOT / name) != checksum:
            raise ValueError(f'Active app input changed: {name}')
    return {'status': 'verified_full_gaia_candidate_audit', 'verified_utc': utc_now(),
        'snapshot': str(snapshot.resolve()), 'manifest_sha256': file_sha256(snapshot / 'manifest.json'),
        'selections': config.selections(), 'sample_rows': totals, 'distinct_source_ids': sum(totals.values()) - overlap,
        'overlap_source_ids': overlap, 'partitions_audited': len(jobs['partitions']),
        'native_units': units, 'native_reference_epochs_jyear': {sample: sorted(values) for sample, values in epochs.items()},
        'missing_parallax_rows_retained': missing_parallax, 'nonpositive_parallax_rows_retained': nonpositive_parallax,
        'native_quality_flags_retained': quality_flags,
        'raw_to_typed_fidelity': 'all values, masks, units, datatype kinds, descriptions and field metadata passed',
        'active_app_and_catalogue_unchanged': True, 'runtime_files': runtime,
        'limitations': ['Complete declared source selections, not a complete physical or stellar census.',
                        'Native G/BP/RP and ref_epoch preserved; no band conversion, distance inference or activation.']}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot', type=Path, required=True)
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.output.exists():
            raise FileExistsError('Audit output already exists')
        report = verify(args.snapshot, args.baseline)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('x') as stream:
            json.dump(report, stream, indent=2, allow_nan=False)
            stream.write('\n')
    except (ValueError, OSError, KeyError, sqlite3.IntegrityError) as error:
        print(f'Gaia audit failed: {error}', file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())

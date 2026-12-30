#!/usr/bin/env python3
"""Bounded, release-aware native Gaia DR4 / StarHorse APOGEE comparison.

Keeps the candidate, association evidence and native measurements separate from
the active catalogue. Ambiguous cross-release matches are explicitly held.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import shutil
import sys

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from starmaps.gaia_async import ResumableAsyncTapClient, durable_json
from starmaps.gaia_download import TAP_URL, read_result
from starmaps.gaia_galaxy import native_arrow
from starmaps.hipparcos_download import file_sha256
from verify_starhorse_sample import audit as audit_starhorse

MIB = 2**20
TABLE = 'gaiadr4.dr3_neighbourhood'
XM_FIELDS = ['source_id', 'dr3_source_id', 'angular_distance',
             'magnitude_difference', 'proper_motion_propagation', 'probable_match']


def guard(root, pending=0):
    if shutil.disk_usage(root).free-pending < 20*2**30:
        raise OSError('20 GiB working reserve reached')
    if sum(p.stat().st_size for p in root.rglob('*') if p.is_file())+pending > 512*MIB:
        raise OSError('512 MiB comparison workspace cap reached')


def query(out, name, adql, *, count=False):
    work = out/'tap'
    work.mkdir(exist_ok=True)
    path = work/(name+'.vot')
    client = ResumableAsyncTapClient(TAP_URL, guard=lambda pending=0: guard(out, pending),
        max_wait=600, poll_seconds=2, progress=print)
    limit, cap = (2, MIB) if count else (500000, 64*MIB)
    info = client.sync(adql, path, maxrec=limit, max_bytes=cap)
    durable_json(path.with_suffix('.source.json'), {'query': adql, 'http': info})
    assert file_sha256(path) == info['sha256']
    table, definitions = read_result(path)
    if count:
        assert len(table) == 1 and len(table.colnames) == 1
        return int(table[table.colnames[0]][0])
    result = native_arrow(table, definitions, source_table=TABLE)
    assert result.schema.names == XM_FIELDS
    assert result['source_id'].type == result['dr3_source_id'].type == pa.int64()
    assert result.schema.field('angular_distance').metadata[b'unit'] == b'mas'
    pq.write_table(result, path.with_suffix('.parquet'), compression='zstd')
    return result


def all_neighbours(out, label, column, ids):
    assert column in ['source_id', 'dr3_source_id']
    ids = sorted(set(map(int, ids)))
    assert ids and len(ids) <= 15000 and ids[0] > 0
    predicate = column+' IN ('+','.join(map(str, ids))+')'
    expected = query(out, label+'-count', 'SELECT count(*) AS n FROM '+TABLE+' WHERE '+predicate, count=True)
    assert expected < 500000
    rows = query(out, label, 'SELECT '+','.join(XM_FIELDS)+' FROM '+TABLE+' WHERE '+predicate)
    assert len(rows) == expected
    assert set(rows[column].to_pylist()) <= set(ids)
    keys = list(zip(rows['source_id'].to_pylist(), rows['dr3_source_id'].to_pylist()))
    assert len(set(keys)) == len(keys)
    durable_json(out/(label+'-completeness.json'), {'requested_ids': len(ids),
        'counted_rows': expected, 'returned_rows': len(rows), 'duplicate_pairs': 0,
        'all_requested_ids': [str(i) for i in ids], 'missing_neighbours_are_retained_as_unmatched': True})
    return rows


def release_matches(native_rows, forward, reverse):
    """Use official probable flag, unique in BOTH complete directions."""
    nearby = defaultdict(list)
    probable = defaultdict(list)
    backwards = defaultdict(list)
    for row in forward:
        nearby[row['dr3_source_id']].append(row)
        if row['probable_match'] is True:
            probable[row['dr3_source_id']].append(row)
    for row in reverse:
        if row['probable_match'] is True:
            backwards[row['source_id']].append(row)
    matches = []
    for row in native_rows:
        old = row['GaiaEDR3']
        new = None
        if old is None or old <= 0:
            status = 'missing_native_gaia_id'
        elif not nearby[old]:
            status = 'no_official_neighbour'
        elif not probable[old]:
            status = 'no_probable_match'
        elif len(probable[old]) > 1:
            status = 'ambiguous_multiple_dr4_matches'
        else:
            candidate = probable[old][0]
            if len(backwards[candidate['source_id']]) != 1:
                status = 'ambiguous_reverse_match'
            else:
                assert backwards[candidate['source_id']][0]['dr3_source_id'] == old
                new = candidate['source_id']
                status = 'unique_reciprocal_probable'
        matches.append({'recno': row['recno'], 'apogee_id': row['APOGEE'],
            'gaia_edr3_id': old, 'gaia_dr4_id': new, 'status': status})
    accepted = [r for r in matches if r['gaia_dr4_id'] is not None]
    assert len({r['gaia_dr4_id'] for r in accepted}) == len(accepted)
    return matches


def match(args):
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    guard(out)
    check = audit_starhorse(args.starhorse)
    durable_json(out/'starhorse-input-audit.json', check)
    manifest = json.loads((args.starhorse/'manifest.json').read_text())
    native = pa.concat_tables([pq.read_table(args.starhorse/(p['name']+'.parquet')) for p in manifest['partitions']])
    assert len(native) == manifest['completed_rows']
    pq.write_table(native, out/'starhorse-native.parquet', compression='zstd')
    rows = native.to_pylist()
    old = [r['GaiaEDR3'] for r in rows if r['GaiaEDR3'] is not None and r['GaiaEDR3'] > 0]
    assert len(old) == len(set(old))
    forward = all_neighbours(out, 'edr3-to-dr4', 'dr3_source_id', old)
    candidates = [r['source_id'] for r in forward.to_pylist() if r['probable_match'] is True]
    reverse = all_neighbours(out, 'dr4-to-edr3', 'source_id', candidates)
    matches = release_matches(rows, forward.to_pylist(), reverse.to_pylist())
    typed = pa.Table.from_pylist(matches)
    assert typed['gaia_edr3_id'].type == typed['gaia_dr4_id'].type == pa.int64()
    pq.write_table(typed, out/'release-matches.parquet', compression='zstd')
    report = {'status': 'verified_official_reciprocal_release_association',
        'starhorse_manifest': str((args.starhorse/'manifest.json').resolve()),
        'starhorse_manifest_sha256': file_sha256(args.starhorse/'manifest.json'),
        'starhorse_rows': len(native), 'positive_unique_edr3_ids': len(old),
        'all_forward_neighbours': len(forward), 'all_reverse_neighbours': len(reverse),
        'statuses': dict(Counter(r['status'] for r in matches)),
        'changed_identifiers_in_accepted_matches': sum(r['gaia_edr3_id'] != r['gaia_dr4_id'] for r in matches if r['gaia_dr4_id'] is not None),
        'note': 'Same numeric ID alone is not used as an association. Ambiguous matches remain held; official probable matches are evidence, not absolute physical identity guarantees.'}
    durable_json(out/'match-report.json', report)
    print(json.dumps(report, indent=2), flush=True)


def extract(args):
    out = args.output.resolve()
    guard(out)
    manifest_path = args.full_render/'inputs.json'
    inputs = json.loads(manifest_path.read_text())
    render = json.loads((args.full_render/'report.json').read_text())
    assert render['status'] == 'complete' and file_sha256(manifest_path) == render['input_manifest_sha256']
    generation = args.full_render/'importer-generation.json'
    assert file_sha256(generation) == inputs['importer_generation_sha256']
    verified = json.loads(generation.read_text())['state']['verified_files']
    matches = pq.read_table(out/'release-matches.parquet').to_pylist()
    ids = np.array(sorted(r['gaia_dr4_id'] for r in matches if r['gaia_dr4_id'] is not None), dtype=np.int64)
    assert len(ids) == len(np.unique(ids))
    evidence = {'input_manifest': str(manifest_path.resolve()),
                'input_manifest_sha256': file_sha256(manifest_path), 'requested_ids': len(ids), 'products': {}}
    for kind in ['source', 'ap']:
        parts = []
        file_count = groups_read = rehashed = 0
        schema = None
        for info in inputs['files']:
            if info['entry']['product'] != kind:
                continue
            lo, hi = np.searchsorted(ids, info['id_min']), np.searchsorted(ids, info['id_max'], side='right')
            if hi == lo:
                continue
            guard(out)
            path = Path(info['path'])
            stat = path.stat()
            assert stat.st_size == info['bytes']
            saved = verified[info['entry']['url']]
            if stat.st_mtime_ns != saved['modified_ns'] or stat.st_size != saved['bytes']:
                assert file_sha256(path) == info['sha256']
                rehashed += 1
            native = pq.ParquetFile(path)
            assert native.metadata.num_rows == info['rows']
            assert native.schema_arrow.field('distance_gspphot').metadata[b'unit'] == b'pc'
            wanted = ids[lo:hi]
            for rg in range(native.metadata.num_row_groups):
                stats = native.metadata.row_group(rg).column(0).statistics
                assert native.schema.column(0).name == 'source_id' and stats.has_min_max
                first, last = np.searchsorted(wanted, stats.min), np.searchsorted(wanted, stats.max, side='right')
                if first == last:
                    continue
                target = wanted[first:last]
                native_ids = native.read_row_group(rg, columns=['source_id'], use_threads=False)['source_id'].to_numpy()
                assert native_ids.dtype == np.int64 and np.all(native_ids[1:] > native_ids[:-1])
                loc = np.searchsorted(native_ids, target)
                valid = loc < len(native_ids)
                valid[valid] &= native_ids[loc[valid]] == target[valid]
                if not valid.any():
                    continue
                chosen = native.read_row_group(rg, use_threads=False).take(pa.array(loc[valid]))
                if schema is None:
                    schema = chosen.schema
                else:
                    assert chosen.schema.equals(schema, check_metadata=False)
                    for a, b in zip(chosen.schema, schema):
                        assert a.metadata == b.metadata
                parts.append(chosen)
                groups_read += 1
            file_count += 1
            if file_count % 100 == 0:
                print(json.dumps({'product': kind, 'files_examined': file_count,
                    'matched_rows': sum(len(p) for p in parts), 'row_groups_read': groups_read}), flush=True)
        assert parts, 'No native Gaia rows found'
        result = pa.concat_tables(parts)
        selected_ids = result['source_id'].to_numpy()
        assert len(np.unique(selected_ids)) == len(result) and set(map(int, selected_ids)) <= set(map(int, ids))
        result = result.replace_schema_metadata({'catalogue': 'Gaia', 'release': 'DR4',
            'source_table': 'gaiadr4.gaia_source' if kind == 'source' else 'gaiadr4.ap_xp',
            'row_selection': 'exact requested DR4 IDs from official reciprocal probable associations',
            'input_manifest_sha256': evidence['input_manifest_sha256'],
            'native_columns_preserved': 'all retained native columns and field metadata'})
        pq.write_table(result, out/('gaia-'+kind+'-native.parquet'), compression='zstd')
        evidence['products'][kind] = {'rows': len(result), 'files_examined': file_count,
            'matched_row_groups_read': groups_read, 'changed_mtime_files_rehashed': rehashed,
            'missing_requested_ids': [str(i) for i in sorted(set(map(int, ids))-set(map(int, selected_ids)))],
            'sha256': file_sha256(out/('gaia-'+kind+'-native.parquet'))}
    evidence['verification_scope'] = 'Native hashes reused from completed all-file rehash and importer evidence only while size/mtime agree; changed files rehashed. Exact native selected row IDs and all field metadata preserved.'
    durable_json(out/'extraction-report.json', evidence)
    print(json.dumps(evidence, indent=2), flush=True)


def ordered(values):
    return all(v is not None and np.isfinite(v) and v > 0 for v in values) and all(a <= b for a, b in zip(values, values[1:]))


def analyse(args):
    out = args.output.resolve()
    guard(out)
    protected_names = ['data/processed/catalogue_sources.json', 'data/processed/updated_merged_star_exo_data.json', 'data/raw/heasarc_bsc5p.tdat.gz']
    protected = {name: file_sha256(ROOT/name) for name in protected_names}
    sh = pq.read_table(out/'starhorse-native.parquet')
    gs = pq.read_table(out/'gaia-source-native.parquet')
    ga = pq.read_table(out/'gaia-ap-native.parquet')
    assert sh.schema.field('Dist50').metadata[b'unit'] == b'kpc'
    assert gs.schema.field('distance_gspphot').metadata[b'unit'] == ga.schema.field('distance_gspphot').metadata[b'unit'] == b'pc'
    source = {r['source_id']: r for r in gs.to_pylist()}
    ap = {r['source_id']: r for r in ga.to_pylist()}
    matches = {r['recno']: r for r in pq.read_table(out/'release-matches.parquet').to_pylist()}
    combined = []
    for r in sh.to_pylist():
        match = matches[r['recno']]
        s, a = source.get(match['gaia_dr4_id'], {}), ap.get(match['gaia_dr4_id'], {})
        sd = [r['Dist'+suffix] for suffix in ['05', '16', '50', '84', '95']]
        gd = [a.get('distance_gspphot'+suffix) for suffix in ['_lower', '', '_upper']]
        d = s.get('distance_gspphot')
        if ordered(gd):
            assert d == gd[1], 'Native Gaia source/AP distance mismatch'
        pair = ordered(sd) and ordered(gd) and d is not None and np.isfinite(d) and d > 0
        row = {**{'sh_'+k: v for k, v in r.items()}, **match,
               **{'g4_'+field.name: s.get(field.name) for field in gs.schema},
               **{'g4ap_'+field.name: a.get(field.name) for field in ga.schema}}
        probability = s.get('classprob_dsc_combmod_star')
        ra, dec = s.get('ra'), s.get('dec')
        direction = ra is not None and dec is not None and np.isfinite(ra) and np.isfinite(dec) and 0 <= ra < 360 and -90 <= dec <= 90
        base = pair and direction and s.get('ref_epoch') == 2017.5 and probability is not None and np.isfinite(probability) and probability >= .9
        row.update(paired_ordered_distances=pair, gaia_viewer_base_eligible=bool(base),
            starhorse_native_bad_flag='BAD' in (r['OutputFlag'] or ''),
            gaia_distance_kpc=float(d)/1000 if d is not None and np.isfinite(d) and d > 0 else None,
            gaia_lower_kpc=float(gd[0])/1000 if ordered(gd) else None,
            gaia_upper_kpc=float(gd[2])/1000 if ordered(gd) else None,
            gaia_over_starhorse_distance=float(d)/1000/r['Dist50'] if pair else None,
            native_intervals_overlap=bool(max(gd[0]/1000, r['Dist16']) <= min(gd[2]/1000, r['Dist84'])) if pair else None)
        combined.append(row)
    joined = pa.Table.from_pylist(combined)
    native_fields = {prefix+field.name: field for prefix, table in [('sh_', sh), ('g4_', gs), ('g4ap_', ga)] for field in table.schema}
    fields = [pa.field(f.name, native_fields[f.name].type, metadata=native_fields[f.name].metadata)
              if f.name in native_fields else
              pa.field(f.name, f.type, metadata={'unit': 'kpc' if f.name.endswith('_kpc') else '1'}) for f in joined.schema]
    joined = joined.cast(pa.schema(fields, metadata={
        'scope': 'bounded diagnostic sample; no active catalogue substitution',
        'identity': 'native releases kept distinct; official reciprocal probable DR3-DR4 associations',
        'gaia_conversion': 'derived kpc = native pc / 1000; native values retained separately',
        'weights': 'none applied; matched subset of an equal-stratum StarHorse sample'}))
    pq.write_table(joined, out/'matched-measurements.parquet', compression='zstd')
    paired = [r for r in combined if r['paired_ordered_distances']]
    clean = [r for r in paired if not r['starhorse_native_bad_flag']]
    def summary(rows):
        if not rows:
            return {'rows': 0}
        ratio = np.array([r['gaia_over_starhorse_distance'] for r in rows])
        return {'rows': len(rows), 'gaia_over_starhorse_p16_p50_p84': np.quantile(ratio, [.16, .5, .84]).tolist(),
            'fraction_within_20_percent': float(np.mean(abs(ratio-1) <= .2)),
            'fraction_gaia_below_half_starhorse': float(np.mean(ratio < .5)),
            'native_interval_overlap_fraction': float(np.mean([r['native_intervals_overlap'] for r in rows]))}
    bins = []
    for lo, hi in zip([0, 1, 3, 6, 10, 16, 25, 50], [1, 3, 6, 10, 16, 25, 50, np.inf]):
        bins.append({'starhorse_distance_kpc': [lo, None if np.isinf(hi) else hi],
                     **summary([r for r in clean if lo <= r['sh_Dist50'] < hi])})
    snr10 = [r for r in clean if r['g4_parallax'] is not None and r['g4_parallax_error'] is not None
             and r['g4_parallax_error'] > 0 and r['g4_parallax']/r['g4_parallax_error'] >= 10]
    report = {'status': 'verified_native_matched_distance_comparison',
        'association': json.loads((out/'match-report.json').read_text()),
        'rows_retained_in_comparison': len(combined), 'gaia_source_rows_found': len(gs), 'gaia_ap_rows_found': len(ga),
        'all_paired': summary(paired), 'paired_without_starhorse_BAD': summary(clean),
        'paired_without_BAD_and_native_parallax_snr10': summary(snr10),
        'starhorse_distance_bins_without_BAD': bins,
        'gaia_viewer_base_eligible_among_pairs': sum(r['gaia_viewer_base_eligible'] for r in paired),
        'unique_matched_but_no_ordered_distance_pair': sum(r['gaia_dr4_id'] is not None and not r['paired_ordered_distances'] for r in combined),
        'output_flag_counts_all_starhorse': dict(Counter(r['sh_OutputFlag'] or '' for r in combined)),
        'matched_table_sha256': file_sha256(out/'matched-measurements.parquet'),
        'free_gib': shutil.disk_usage(out).free/2**30,
        'limits': ['The matched bounded sample is not a representative sample of all Gaia stars.',
                   'Original StarHorse N/k weights do not calibrate the matched or filtered subset; no weights used.',
                   'StarHorse uses Gaia EDR3 parallaxes as well as spectroscopy/photometry; this is not independent ground truth.',
                   'Percentile overlap is descriptive; shared observations and systematic errors invalidate a simple independent-sigma interpretation.',
                   'Native BAD flags are only excluded in labelled sensitivity subsets; no new viewer cut or distance substitution.']}
    diagnostics = {}
    for label, rows in [('all_without_BAD', clean), ('native_parallax_snr10', snr10),
                        ('starhorse_10_to_25_kpc', [r for r in clean if 10 <= r['sh_Dist50'] < 25]),
                        ('starhorse_at_least_25_kpc', [r for r in clean if r['sh_Dist50'] >= 25])]:
        diagnostics[label] = summary(rows)
        if rows:
            diagnostics[label].update(
                fraction_gaia_within_5_kpc=float(np.mean([r['gaia_distance_kpc'] < 5 for r in rows])),
                fraction_starhorse_within_5_kpc=float(np.mean([r['sh_Dist50'] < 5 for r in rows])),
                median_gaia_fractional_interval_halfwidth=float(np.median([
                    (r['gaia_upper_kpc']-r['gaia_lower_kpc'])/(2*r['gaia_distance_kpc']) for r in rows])),
                median_starhorse_fractional_interval_halfwidth=float(np.median([
                    (r['sh_Dist84']-r['sh_Dist16'])/(2*r['sh_Dist50']) for r in rows])))
    report['conditional_diagnostics_without_BAD'] = diagnostics
    durable_json(out/'comparison-report.json', report)
    comparison_plots(out, combined, clean, bins)
    assert {name: file_sha256(ROOT/name) for name in protected_names} == protected
    assert json.loads((ROOT/'data/processed/catalogue_sources.json').read_text())['active_app_default'] == 'legacy'
    guard(out)
    durable_json(out/'preservation.json', {'current_default': 'legacy', 'protected_hashes': protected,
        'native_catalogues_unchanged': True, 'free_gib': shutil.disk_usage(out).free/2**30})
    print(json.dumps({k: v for k, v in report.items() if k not in ['output_flag_counts_all_starhorse', 'limits']}, indent=2), flush=True)


def comparison_plots(out, all_rows, rows, bins):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from astropy.coordinates import SkyCoord
    from astropy import units as u
    sh = np.array([r['sh_Dist50'] for r in rows])
    gd = np.array([r['gaia_distance_kpc'] for r in rows])
    ratio = gd/sh
    parallax = np.array([r['g4_parallax'] if r['g4_parallax'] is not None else np.nan for r in rows])
    error = np.array([r['g4_parallax_error'] if r['g4_parallax_error'] is not None else np.nan for r in rows])
    with np.errstate(divide='ignore', invalid='ignore'):
        snr = parallax/error
    colours = np.log10(np.clip(np.nan_to_num(snr, nan=.1), .1, 1000))
    fig, axes = plt.subplots(2, 2, figsize=(12, 9), constrained_layout=True)
    ax = axes[0, 0]
    points = ax.scatter(sh, gd, c=colours, s=4, alpha=.5, cmap='viridis', rasterized=True)
    low, high = min(sh.min(), gd.min())*.8, max(sh.max(), gd.max())*1.2
    ax.plot([low, high], [low, high], '--', color='black', linewidth=.8)
    ax.set(xscale='log', yscale='log', xlim=(low, high), ylim=(low, high),
           xlabel='StarHorse median distance (kpc)', ylabel='Gaia DR4 GSP-Phot median (kpc)', title='Same officially associated stars')
    fig.colorbar(points, ax=ax, label='log10 native parallax SNR (≤0 mapped to lower colour)')
    ax = axes[0, 1]
    ax.scatter(sh, ratio, s=3, alpha=.25, color='#226c9a', rasterized=True)
    for group in bins:
        if group['rows'] < 10:
            continue
        lo, hi = group['starhorse_distance_kpc']
        x = np.median(sh[(sh >= lo) & (sh < (hi if hi is not None else np.inf))])
        p16, p50, p84 = group['gaia_over_starhorse_p16_p50_p84']
        ax.errorbar(x, p50, yerr=[[p50-p16], [p84-p50]], fmt='o', color='black', capsize=3)
    ax.axhline(1, color='black', linestyle='--', linewidth=.8)
    ax.set(xscale='log', yscale='log', xlabel='StarHorse distance (kpc)', ylabel='Gaia / StarHorse distance',
           title='Black bars: 16–84% spread of ratios, not error on median')
    ax = axes[1, 0]
    av = np.array([r['sh_AV50'] if r['sh_AV50'] is not None else np.nan for r in rows])
    points = ax.scatter(av, ratio, c=np.log10(sh), s=3, alpha=.4, cmap='plasma', rasterized=True)
    fig.colorbar(points, ax=ax, label='log10 StarHorse distance (kpc)')
    ax.axhline(1, color='black', linestyle='--', linewidth=.8)
    ax.set(yscale='log', xlabel='Native StarHorse AV50 (mag)', ylabel='Gaia / StarHorse distance',
           title='Extinction association; not a controlled causal test')
    ax = axes[1, 1]
    edges = np.geomspace(.01, max(r['sh_Dist50'] for r in all_rows if r['sh_Dist50'] is not None)*1.1, 35)
    total = [r['sh_Dist50'] for r in all_rows if r['sh_Dist50'] is not None and r['sh_Dist50'] > 0]
    paired = [r['sh_Dist50'] for r in all_rows if r['paired_ordered_distances']]
    ax.hist(total, bins=edges, histtype='step', label='All retained StarHorse sample')
    ax.hist(paired, bins=edges, histtype='step', label='Has ordered distance pair')
    ax.set(xscale='log', xlabel='StarHorse distance (kpc)', ylabel='Actual retained records', title='Paired-distance availability in the bounded sample')
    ax.legend(fontsize=8)
    fig.suptitle(f'{len(rows):,} matched pairs without native StarHorse BAD flags · no new distance estimates')
    fig.supxlabel('EDR3→DR4 associations are reciprocal unique probable matches. Shared Gaia information; neither catalogue is treated as truth.', fontsize=9)
    fig.savefig(out/'distance-comparison.png', dpi=170)
    plt.close(fig)
    ra, dec = np.array([r['g4_ra'] for r in rows]), np.array([r['g4_dec'] for r in rows])
    positions = []
    for distance in [gd, sh]:
        xyz = SkyCoord(ra=ra*u.deg, dec=dec*u.deg, distance=distance*u.kpc).galactic.cartesian.xyz.to_value(u.kpc)
        xyz[0] -= 8.2
        positions.append(xyz)
    fig, axes = plt.subplots(2, 2, figsize=(11, 10), constrained_layout=True)
    for col, xyz in enumerate(positions):
        for row, y in enumerate([1, 2]):
            ax = axes[row, col]
            shown = (abs(xyz[0]) < 30) & (abs(xyz[y]) < 30)
            ax.scatter(xyz[0], xyz[y], s=2, alpha=.5, color='#165984', rasterized=True)
            ax.scatter([-8.2], [0], marker='*', s=65, color='#ffce2f', edgecolors='black', linewidths=.5, label='Sun')
            ax.scatter([0], [0], marker='+', s=65, color='#22aabc', label='GC guide')
            ax.set(xlim=(-30, 30), ylim=(-30, 30), aspect='equal', xlabel='Galactic x (kpc)', ylabel=f'Galactic {"y" if y == 1 else "z"} (kpc)',
                   title=f'{"Gaia GSP-Phot" if col == 0 else "StarHorse/APOGEE"} · {"face-on" if row == 0 else "edge-on"}\n{int(shown.sum()):,} in frame / {len(rows):,} paired stars')
            if row == col == 0:
                ax.legend(fontsize=8)
    fig.suptitle('Distance effect for the same matched stars · common native DR4 directions')
    fig.supxlabel('Distance-effect diagnostic only: the initial sky/distance quotas bias point density. Same stars in both columns; no catalogue substitution.', fontsize=9)
    fig.savefig(out/'matched-face-edge.png', dpi=170)
    plt.close(fig)


def footprint(args):
    """Use the COMPLETE six-field index, not the quota-selected full records."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.colors import LogNorm
    from astropy.coordinates import SkyCoord
    from astropy import units as u
    from starmaps.starhorse_download import read_asu, validate_schema, INDEX_FIELDS
    from starmaps.starhorse_download import native_arrow as sh_arrow
    out = args.output.resolve()
    guard(out)
    manifest = json.loads((args.starhorse/'manifest.json').read_text())
    indices = []
    for label in ['before', 'after']:
        path = args.starhorse/f'index-{label}.vot'
        assert file_sha256(path) == manifest['files'][path.name]['sha256']
        table, fields = read_asu(path)
        table.sort('recno')
        validate_schema(table, INDEX_FIELDS)
        assert len(table) == manifest['expected_parent_rows']
        indices.append(table)
    for name in INDEX_FIELDS:
        np.testing.assert_array_equal(np.ma.getmaskarray(indices[0][name]), np.ma.getmaskarray(indices[1][name]))
        np.testing.assert_equal(np.asarray(indices[0][name]), np.asarray(indices[1][name]))
    table = indices[0]
    native = sh_arrow(table, fields, {'scope': 'complete original six-field index; before/after match'})
    pq.write_table(native, out/'starhorse-complete-thin-index.parquet', compression='zstd')
    l, b, d = [np.asarray(np.ma.filled(table[n], np.nan), dtype=np.float64)
               for n in ['GLON', 'GLAT', 'Dist50']]
    valid = np.isfinite(l) & (l >= 0) & (l <= 360) & np.isfinite(b) & (abs(b) <= 90) & np.isfinite(d) & (d > 0)
    xyz = SkyCoord(l=l[valid]*u.deg, b=b[valid]*u.deg, distance=d[valid]*u.kpc,
                   frame='galactic').cartesian.xyz.to_value(u.kpc)
    xyz[0] -= 8.2
    gaia = np.load(args.full_render/'count-maps.npz')
    edges = np.linspace(-30, 30, 1201)
    maps = {}
    fig, axes = plt.subplots(2, 2, figsize=(12, 10), constrained_layout=True)
    for row, y in enumerate([1, 2]):
        in_frame = (xyz[0] >= -30) & (xyz[0] < 30) & (xyz[y] >= -30) & (xyz[y] < 30)
        sh, _, _ = np.histogram2d(xyz[0, in_frame], xyz[y, in_frame], bins=[edges, edges])
        assert int(sh.sum()) == int(in_frame.sum())
        maps['starhorse_'+str(y)] = sh.astype(np.int64)
        gd = gaia['detail_'+('face' if row == 0 else 'edge')]
        for col, values in enumerate([gd, sh]):
            ax = axes[row, col]
            art = ax.imshow(np.ma.masked_less_equal(values.T, 0), origin='lower', extent=[-30, 30, -30, 30],
                interpolation='nearest', aspect='equal', cmap='magma', norm=LogNorm(vmin=1, vmax=max(2, values.max())))
            ax.scatter([-8.2], [0], color='#4fe7ed', marker='*', s=65, edgecolor='black', linewidth=.5, label='Sun')
            ax.scatter([0], [0], color='#43caff', marker='+', s=65, label='GC guide')
            ax.set_facecolor('#060a0e')
            ax.set(xlabel='Galactic x (kpc)', ylabel=f'Galactic {"y" if y == 1 else "z"} (kpc)',
                   title=f'{"Gaia full eligible parent" if col == 0 else "StarHorse full thin-index parent"}\n{int(values.sum()):,} records in this 2D frame')
            fig.colorbar(art, ax=ax, shrink=.8, label='Actual records / 50-pc pixel; independent log scales')
            if row == col == 0:
                ax.legend(fontsize=8)
    fig.suptitle('Full stored parent footprints · no spatial thinning or expansion weights')
    fig.supxlabel('Different populations and targeting: not an equal-sample distance test. StarHorse thin index has no per-star quality/uncertainty fields; no quality approval.', fontsize=9)
    fig.savefig(out/'full-parent-footprints.png', dpi=170)
    plt.close(fig)
    np.savez_compressed(out/'starhorse-footprint-counts.npz', **maps)
    result = {'status': 'verified_complete_native_thin_index_diagnostic', 'parent_rows': len(table),
              'finite_positive_native_median_and_direction': int(valid.sum()), 'held': int((~valid).sum()),
              'duplicate_apogee_identifiers': len(table)-len(set(map(str, table['APOGEE']))),
              'fraction_within_5_kpc_of_sun': float(np.mean(d[valid] < 5)),
              'fraction_abs_z_below_1_kpc': float(np.mean(abs(xyz[2]) < 1)),
              'source_before_after_identical': True,
              'scope': 'All six-field index rows, not the 9979 quota sample. Uncertainties/flags absent outside acquired full-record sample; not an approved replacement distance catalogue.',
              'thin_index_sha256': file_sha256(out/'starhorse-complete-thin-index.parquet')}
    durable_json(out/'full-footprint-report.json', result)
    print(json.dumps(result, indent=2), flush=True)


def main():
    if not __debug__:
        raise RuntimeError('Assertions required')
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--starhorse', type=Path, default=ROOT/'data/raw/candidates/starhorse-apogee-dr17/starhorse-apogee-dr17-q8-v1-7be8a5ea14c0d74d')
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--stage', choices=['match', 'extract', 'analyse', 'footprint'], default='match')
    p.add_argument('--full-render', type=Path, default=ROOT/'data/processed/galaxy_preview_verification/full-unthinned-20261225T172657Z')
    args = p.parse_args()
    {'match': match, 'extract': extract, 'analyse': analyse, 'footprint': footprint}[args.stage](args)


if __name__ == '__main__':
    main()

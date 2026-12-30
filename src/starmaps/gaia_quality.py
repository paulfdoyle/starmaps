"""Read-only Gaia quality investigation; no app activation or normalization."""

import json
import os
from pathlib import Path

import numpy as np

from starmaps.catalog_download import utc_now
from starmaps.gaia_download import FIELDS, GaiaConfig, validate_partition
from starmaps.hipparcos_download import file_sha256

POLICY_ID = 'gaia_dr4_static_snr100_flagclear_ruwe14_gof3_unblended_cov_v1'
POLICY = {
    'id': POLICY_ID, 'purpose': 'conservative static 3D candidate selection, not certified true accuracy',
    'frame': 'ICRS', 'epoch_jyear_tcb': 2017.5, 'minimum_native_snr': 100,
    'minimum_bias_corrected_snr': 100, 'maximum_ruwe': 1.4, 'maximum_gof_al': 3,
    'astrometry_origin': 'all_source_astrometry', 'astrometric_params': 95,
    'unreliable_astrometry': False, 'blended': 0,
    'distance_method': '1000/(native_parallax_mas - native_tentative_parallax_bias_mas)',
    'distance_error_scope': 'linearized formal uncertainty only; bias/calibration/model uncertainty not included',
    'correlation_psd_tolerance': 1e-6,
    'photometry_affects_geometry': False, 'radial_velocity_required_at_native_epoch': False,
    'activation': 'none; all rejected measurements retained for review',
}


def quality_checks(columns, diagnostics):
    """Return ordered pass masks; unknown measurements always fail their checks."""
    c, d = columns, diagnostics
    n = len(c['source_id'])
    with np.errstate(divide='ignore', invalid='ignore'):
        snr = c['parallax'] / c['parallax_error']
        corrected = c['parallax'] - d['tentative_parallax_bias']
        corrected_snr = corrected / c['parallax_error']
    finite_measurement = (np.isfinite(c['parallax']) & (c['parallax'] > 0)
                          & np.isfinite(c['parallax_error']) & (c['parallax_error'] > 0)
                          & np.isfinite(c['parallax_over_error'])
                          & np.isclose(snr, c['parallax_over_error'], rtol=5e-6, atol=0))
    direction = (np.isfinite(c['ra']) & (c['ra'] >= 0) & (c['ra'] < 360)
                 & np.isfinite(c['dec']) & (abs(c['dec']) <= 90)
                 & (c['ref_epoch'] == 2017.5))
    cov_valid = np.ones(n, dtype=bool)
    for name in ('ra_error', 'dec_error'):
        cov_valid &= np.isfinite(d[name]) & (d[name] > 0)
    for name in ('ra_dec_corr', 'ra_parallax_corr', 'dec_parallax_corr'):
        cov_valid &= np.isfinite(d[name]) & (abs(d[name]) <= 1)
    indices = np.flatnonzero(cov_valid)
    matrix = np.tile(np.eye(3), (len(indices), 1, 1))
    for (i, j), name in zip(((0, 1), (0, 2), (1, 2)),
                            ('ra_dec_corr', 'ra_parallax_corr', 'dec_parallax_corr')):
        matrix[:, i, j] = matrix[:, j, i] = d[name][indices]
    cov_valid[indices] &= np.linalg.eigvalsh(matrix)[:, 0] >= -POLICY['correlation_psd_tolerance']
    return {
        'invalid_direction_or_epoch': direction,
        'invalid_parallax_error_or_snr': finite_measurement,
        'flagged_or_unknown_astrometry': np.asarray(c['unreliable_astrometry'], dtype=object) == False,
        'non_agis_or_non_6p_solution': (c['astrometry_origin'] == 'all_source_astrometry') & (c['astrometric_params'] == 95),
        'winning_identity_mismatch': c['winner_matches'],
        'native_snr_below_100': np.isfinite(snr) & (snr >= 100) & (c['parallax_over_error'] >= 100),
        'ruwe_missing_or_above_1_4': np.isfinite(c['ruwe']) & (c['ruwe'] > 0) & (c['ruwe'] <= 1.4),
        'gof_missing_or_above_3': np.isfinite(d['astrometric_gof_al']) & (d['astrometric_gof_al'] <= 3),
        'blended_or_unknown': d['blended'] == 0,
        'missing_or_invalid_position_covariance': cov_valid,
        'missing_bias_or_corrected_snr_below_100': (np.isfinite(corrected) & (corrected > 0)
            & np.isfinite(d['tentative_parallax_bias']) & np.isfinite(corrected_snr) & (corrected_snr >= 100)),
    }


def arrow_columns(table):
    import pyarrow.compute as pc
    result = {name: table[name].to_numpy() for name, (kind, _) in FIELDS.items() if kind == 'float'}
    result.update(source_id=table['source_id'].to_numpy(),
                  astrometric_params=table['astrometric_params'].to_numpy(),
                  astrometry_origin=np.array(table['astrometry_origin'].to_pylist()),
                  unreliable_astrometry=np.array(table['unreliable_astrometry'].to_pylist(), dtype=object),
                  winner_matches=pc.fill_null(pc.equal(table['source_id'], table['winning_source_id_astro']), False).to_numpy())
    return result


def load_diagnostics(directory, ids):
    from astropy.table import Table
    directory = Path(directory)
    manifest = json.loads((directory / 'manifest.json').read_text())
    if manifest.get('status') != 'verified_frozen_candidate_diagnostics':
        raise ValueError('Expected a complete verified diagnostic supplement')
    names = ('ra_error', 'dec_error', 'ra_dec_corr', 'ra_parallax_corr', 'dec_parallax_corr',
             'astrometric_gof_al', 'tentative_parallax_bias', 'blended')
    values = {name: np.full(len(ids), np.nan) for name in names}
    order = np.argsort(ids)
    sorted_ids = ids[order]
    seen = set()
    for part in manifest['parts']:
        for key, checksum in [('raw', part['http']['sha256']), ('typed', part['typed_sha256'])]:
            name = part[key]
            if Path(name).name != name or file_sha256(directory / name) != checksum:
                raise ValueError('Diagnostic supplement checksum/path mismatch')
        table = Table.read(directory / part['typed'], format='ascii.ecsv')
        new_ids = np.asarray(table['source_id'])
        if new_ids.dtype.kind not in 'iu' or len(new_ids) != part['rows']:
            raise ValueError('Invalid diagnostic identity/count')
        where = np.searchsorted(sorted_ids, new_ids)
        if np.any(where == len(ids)) or not np.array_equal(sorted_ids[where], new_ids):
            raise ValueError('Diagnostic ID missing from frozen selection')
        if seen.intersection(map(int, new_ids)):
            raise ValueError('Duplicate diagnostic identity')
        seen.update(map(int, new_ids))
        for name in names:
            values[name][order[where]] = np.ma.filled(table[name].astype(float), np.nan)
    if len(seen) != manifest['requested_rows']:
        raise ValueError('Incomplete diagnostic supplement')
    return values, manifest


def summarize(table):
    """Population statistics over a complete frozen selection, no sampled rates."""
    import pyarrow.compute as pc
    c = arrow_columns(table)
    flags = c['unreliable_astrometry']
    groups = table.group_by(['astrometry_origin', 'unreliable_astrometry']).aggregate([('source_id', 'count')]).to_pylist()
    quantiles = {}
    for name in ('phot_g_mean_mag', 'parallax', 'parallax_error', 'parallax_over_error', 'ruwe'):
        quantiles[name] = {}
        for label, mask in [('flagged', flags == True), ('clear', flags == False), ('unknown', flags == None)]:
            values = c[name][mask & np.isfinite(c[name])]
            quantiles[name][label] = dict(zip(('p05', 'median', 'p95'), map(float, np.quantile(values, [.05, .5, .95])))) if len(values) else None
    bins = []
    for lo, hi in [(-10, 12), (12, 16), (16, 18), (18, 20), (20, 100)]:
        mask = (c['phot_g_mean_mag'] >= lo) & (c['phot_g_mean_mag'] < hi)
        bins.append({'g_range': [lo, hi], 'rows': int(mask.sum()), 'flagged': int((mask & (flags == True)).sum())})
    return {'rows': len(table), 'by_origin_and_flag': groups, 'quantiles': quantiles, 'by_g_magnitude': bins,
            'flagged_seapipe_winning_self': int(((flags == True) & (c['astrometry_origin'] == 'gaia_source_environment') & c['winner_matches']).sum())}


def summarize_probe(directory):
    from astropy.table import Table, vstack
    directory = Path(directory)
    receipt = json.loads((directory / 'sampling.json').read_text())
    if receipt.get('status') != 'verified_requested_diagnostic_ids_and_snapshot_values':
        raise ValueError('Expected verified diagnostic probe')
    tables = []
    for batch in receipt['batches']:
        if file_sha256(directory / batch['file']) != batch['http']['sha256'] or file_sha256(directory / batch['typed']) != batch['typed_sha256']:
            raise ValueError('Probe checksum mismatch')
        tables.append(Table.read(directory / batch['typed'], format='ascii.ecsv'))
    table = vstack(tables, metadata_conflicts='silent')
    v = lambda name: np.ma.filled(table[name].astype(float), np.nan)
    g = v('phot_g_mean_mag')
    gamma = np.minimum(10, 10 ** (.2 * np.maximum.reduce([6-g, np.zeros(len(table)), g-18])))
    ratio = v('astrometric_sigma5d_max') / gamma
    triggers = {
        'large_5d_uncertainty': ratio > 1.2,
        'insufficient_visibility': v('visibility_periods_used') < np.maximum(10, np.minimum(25, 5 + 40*ratio)),
        'duplicate_large_parallax_near_ecliptic': ((v('duplicated_source') == 1) & (v('blended') == 0)
            & (abs(v('parallax')) > 90) & (abs(v('ecl_lat')) < 15)),
    }
    valid = ((np.asarray(table['astrometry_origin']).astype(str) == 'all_source_astrometry')
             & np.isfinite(v('unreliable_astrometry')) & (v('astro_pipeline') == 3)
             & (v('quality_flag') == 0) & (v('astrometric_params') == 95))
    predicted = np.logical_or.reduce(list(triggers.values()))
    return {'scope': receipt['scope'], 'rows': len(table), 'agis_tested': int(valid.sum()),
            'agis_flagged': int((valid & (v('unreliable_astrometry') == 1)).sum()),
            'rule_mismatches': int((valid & (predicted != (v('unreliable_astrometry') == 1))).sum()),
            'overlapping_trigger_counts': {name: int((valid & mask).sum()) for name, mask in triggers.items()},
            'sampling_manifest_sha256': file_sha256(directory / 'sampling.json')}


def review(cache, diagnostics, probe, baseline, output):
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq
    cache, output = Path(cache), Path(output)
    provenance = json.loads((cache / 'cache.json').read_text())
    if file_sha256(cache / 'measurements.parquet') != provenance['parquet_sha256']:
        raise ValueError('Analysis cache checksum mismatch')
    source = Path(provenance['snapshot'])
    if file_sha256(source / 'manifest.json') != provenance['source_manifest_sha256']:
        raise ValueError('Source manifest changed')
    runtime = json.loads(Path(baseline).read_text())['runtime_files']
    from starmaps.catalog_download import ROOT
    for name, checksum in runtime.items():
        if file_sha256(ROOT / name) != checksum:
            raise ValueError('Active app input changed: ' + name)
    if output.exists():
        raise FileExistsError('Review output already exists')
    populations = {}
    for sample in ('sky', 'nearby'):
        table = pq.read_table(cache / 'measurements.parquet', filters=[('sample', '=', sample)])
        if len(table) != provenance['sample_rows'][sample]:
            raise ValueError('Analysis cache row count mismatch')
        populations[sample] = summarize(table)
        if sample == 'nearby':
            nearby = table
    c = arrow_columns(nearby)
    d, supplement = load_diagnostics(diagnostics, c['source_id'])
    if supplement['source_manifest_sha256'] != provenance['source_manifest_sha256']:
        raise ValueError('Diagnostic supplement belongs to a different snapshot')
    checks = quality_checks(c, d)
    eligible = np.ones(len(nearby), dtype=bool)
    reason_mask = np.zeros(len(nearby), dtype=np.uint32)
    disposition = np.full(len(nearby), 'core_static_3d', dtype='U64')
    waterfall, bit_definitions = [], {}
    for bit, (reason, passed) in enumerate(checks.items()):
        disposition[eligible & ~passed] = reason
        eligible &= passed
        reason_mask[~passed] |= np.uint32(1 << bit)
        bit_definitions[str(bit)] = reason
        waterfall.append({'check': reason, 'remaining': int(eligible.sum())})
    with np.errstate(divide='ignore', invalid='ignore'):
        computed_snr = c['parallax'] / c['parallax_error']
        corrected = c['parallax'] - d['tentative_parallax_bias']
        distance = 1000 / corrected
        distance_error = 1000*c['parallax_error']/corrected**2
    screening = {}
    flags = c['unreliable_astrometry']
    base = ((flags == False) & (c['astrometry_origin'] == 'all_source_astrometry')
            & (c['astrometric_params'] == 95) & c['winner_matches']
            & checks['invalid_direction_or_epoch'] & checks['invalid_parallax_error_or_snr'])
    for threshold in (10, 20, 50, 100):
        screening[str(threshold)] = {'flag_clear_native_only': int((base & (computed_snr >= threshold) & (c['parallax_over_error'] >= threshold)).sum()),
            'ruwe_thresholds': {str(ruwe): int((base & (computed_snr >= threshold) & (c['parallax_over_error'] >= threshold)
                & (c['ruwe'] > 0) & (c['ruwe'] <= ruwe)).sum()) for ruwe in (1.2, 1.4, 2.)},
            'scope': 'pre-screening only; additional diagnostics not complete for lower-SNR alternatives'}
    probe_summary = summarize_probe(probe)
    report = {'status': 'reviewed_candidate_policy_only_no_activation', 'created_utc': utc_now(),
        'policy': POLICY, 'source_manifest_sha256': provenance['source_manifest_sha256'],
        'cache_sha256': provenance['parquet_sha256'], 'supplement_manifest_sha256': file_sha256(Path(diagnostics)/'manifest.json'),
        'populations': populations, 'diagnostic_probe': probe_summary,
        'prescreening_sensitivity': screening, 'waterfall': waterfall,
        'eligible_nearby_rows': int(eligible.sum()), 'dispositions': {str(k): int(v) for k,v in zip(*np.unique(disposition, return_counts=True))},
        'reason_bits': bit_definitions, 'overlapping_failures': {name: int((~passed).sum()) for name, passed in checks.items()},
        'eligible_with_photometry_warning': int((eligible & pc.fill_null(nearby['unreliable_g_photometry'], True).to_numpy()).sum()),
        'eligible_without_radial_velocity': int((eligible & ~np.isfinite(c['radial_velocity'])).sum()),
        'eligible_corrected_distance_above_100pc': int((eligible & (distance > 100)).sum()),
        'max_bias_fraction_in_eligible': float(np.max(abs(d['tentative_parallax_bias'][eligible]/c['parallax'][eligible]))) if eligible.any() else None,
        'precision_scope': 'SNR>=100 gives <=1% quoted random radial precision, not a bound on true 3D error; tentative bias uncertainty is unavailable',
        'epoch_scope': 'Static barycentric ICRS at J2017.5 TCB only; no propagation or covariance evolution',
        'limitations': ['No independent truth catalogue or empirical calibration of absolute accuracy.',
            'Flags can reject good sources; special-model and flagged records require separate review, not deletion.',
            'Source identity is not proof of one physical single star; no crossmatch or deblending.',
            'Sky completeness remains independent of this 3D policy; incomplete sampled diagnostics are never generalized as population trigger rates.'],
        'active_app_and_catalogue_unchanged': True, 'runtime_files': runtime,
        'producer_sha256': file_sha256(__file__)}
    output.mkdir(parents=True)
    schema_metadata = {b'purpose': b'quality-review dispositions only; no normalized catalogue or app activation',
                       b'policy': json.dumps(POLICY).encode(), b'reason_bits': json.dumps(bit_definitions).encode(),
                       b'source_manifest_sha256': provenance['source_manifest_sha256'].encode()}
    decisions = pa.table({'source_id': nearby['source_id'], 'eligible_static_3d': pa.array(eligible),
        'disposition': pa.array(disposition), 'reason_mask': pa.array(reason_mask),
        'astrometry_origin': nearby['astrometry_origin'], 'unreliable_astrometry': nearby['unreliable_astrometry'],
        'unreliable_g_photometry': nearby['unreliable_g_photometry'],
        'native_distance_pc': pa.array(1000/c['parallax'], mask=~eligible),
        'tentative_bias_corrected_distance_pc': pa.array(distance, mask=~eligible),
        'formal_distance_sigma_pc': pa.array(distance_error, mask=~eligible)})
    decisions = decisions.replace_schema_metadata(schema_metadata)
    decisions = decisions.cast(pa.schema([
        field.with_metadata({b'unit': b'pc' if field.name.endswith('_pc') else b'1'})
        for field in decisions.schema], metadata=schema_metadata))
    path = output / 'nearby_decisions.parquet'
    pq.write_table(decisions, path, compression='zstd')
    if not decisions.equals(pq.read_table(path), check_metadata=True):
        raise ValueError('Decision table roundtrip mismatch')
    import gzip
    with gzip.open(output / 'core_source_ids.txt.gz', 'wt') as stream:
        for value in sorted(map(int, c['source_id'][eligible])):
            stream.write(str(value) + '\n')
    for name, checksum in runtime.items():
        if file_sha256(ROOT / name) != checksum:
            raise ValueError('Active app input changed during review: ' + name)
    report['files'] = {p.name: {'sha256': file_sha256(p), 'bytes': p.stat().st_size} for p in output.iterdir()}
    (output / 'report.json').write_text(json.dumps(report, indent=2, allow_nan=False) + '\n')
    return report


def build_review_cache(snapshot, output):
    """Project verified native measurements into an analysis-only Arrow cache."""
    import pyarrow as pa
    import pyarrow.parquet as pq
    from astropy.table import Table

    snapshot, output = Path(snapshot), Path(output)
    manifest_path = snapshot / 'manifest.json'
    manifest = json.loads(manifest_path.read_text())
    if (manifest.get('status') != 'verified_bounded_selections_candidate_only'
            or manifest.get('table') != 'gaiadr4.gaia_source'):
        raise ValueError('Expected a verified Gaia candidate')
    jobs = json.loads((snapshot / 'queries-and-jobs.json').read_text())
    config = GaiaConfig(**manifest['config']).validate()
    for name, info in manifest['files'].items():
        if Path(name).name != name or file_sha256(snapshot / name) != info['sha256']:
            raise ValueError('Source snapshot checksum/path mismatch')
    output.mkdir(parents=True, exist_ok=True)
    destination = output / 'measurements.parquet'
    if destination.exists() or (output / 'cache.json').exists():
        raise FileExistsError('Review cache already exists')
    temporary = output / 'measurements.parquet.partial'
    totals = {sample: 0 for sample in config.selections()}
    writer = None
    try:
        for part in jobs['partitions']:
            table = Table.read(snapshot / (part['id'] + '.ecsv.gz'), format='ascii.ecsv')
            validate_partition(table, part, config)
            arrays, fields = [], []
            for name in FIELDS:
                col = table[name]
                dtype = pa.string() if col.dtype.kind in 'US' else pa.from_numpy_dtype(col.dtype)
                values = np.asarray(col).tolist() if col.dtype.kind in 'US' else np.asarray(col)
                arrays.append(pa.array(values, mask=np.ma.getmaskarray(col), type=dtype))
                fields.append(pa.field(name, dtype, metadata={b'unit': str(col.unit or '1').encode()}))
            arrays.append(pa.array([part['sample']] * len(table), type=pa.string()))
            fields.append(pa.field('sample', pa.string()))
            schema = pa.schema(fields, metadata={
                b'purpose': b'quality review only; native measurements; not a normalized catalogue',
                b'source_manifest_sha256': file_sha256(manifest_path).encode(),
                b'frame': b'ICRS; native per-row ref_epoch in Julian years TCB',
            })
            arrow = pa.Table.from_arrays(arrays, schema=schema)
            if writer is None:
                writer = pq.ParquetWriter(temporary, schema, compression='zstd')
            writer.write_table(arrow)
            totals[part['sample']] += len(table)
            print(f'Review cache: {part["id"]} ({part["sample"]}), {len(table)} rows', flush=True)
        if totals != manifest['sample_rows']:
            raise ValueError('Review cache membership count mismatch')
        writer.close()
        writer = None
        os.rename(temporary, destination)
        report = {'purpose': 'analysis cache only; no normalization or activation',
                  'created_utc': utc_now(), 'snapshot': str(snapshot.resolve()),
                  'source_manifest_sha256': file_sha256(manifest_path), 'sample_rows': totals,
                  'parquet_sha256': file_sha256(destination), 'producer_sha256': file_sha256(__file__)}
        (output / 'cache.json').write_text(json.dumps(report, indent=2) + '\n')
        return report
    finally:
        if writer is not None:
            writer.close()
        temporary.unlink(missing_ok=True)

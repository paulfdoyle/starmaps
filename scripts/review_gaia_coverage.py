#!/usr/bin/env python3
"""Account for acquired Gaia records, external holds and Orion's missing measurements."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
import numpy as np
import pyarrow.compute as pc
import pyarrow.parquet as pq
from starmaps.catalogue_sources import load_collection, select_catalogue
from starmaps.gaia_download import read_result
from starmaps.gaia_vbs import verify_snapshot
from starmaps.hipparcos_download import file_sha256


def main():
    source = select_catalogue('gaia-dr4')
    normalized = Path(source['normalized'])
    manifest = json.loads((normalized/'manifest.json').read_text())
    records = normalized/'records.parquet'
    assert file_sha256(records) == manifest['files']['records.parquet']['sha256']
    counts = dict(acquired=0, approved_3d=0, sky_sample=0, nearby_sample=0,
                  positive_native_parallax=0, native_snr_at_least_10=0,
                  preliminary_clear_standard_snr10_ruwe14=0,
                  preliminary_clear_standard_snr10_ruwe14_outside_nearby=0,
                  preliminary_clear_standard_snr100_ruwe14_outside_nearby=0)
    cols = ['source_numeric_id', 'winning_source_id_astro', 'parallax', 'parallax_error',
            'unreliable_astrometry', 'astrometric_params', 'astrometry_origin', 'ruwe',
            'in_sky_sample', 'in_nearby_sample', 'external_core_eligible']
    for batch in pq.ParquetFile(records).iter_batches(columns=cols):
        c = {name: batch.column(name).to_numpy(zero_copy_only=False) for name in cols}
        p, e = c['parallax'], c['parallax_error']
        positive = np.isfinite(p) & (p > 0) & np.isfinite(e) & (e > 0)
        with np.errstate(divide='ignore', invalid='ignore'):
            snr = p/e
        preliminary = (positive & (snr >= 10) & (c['unreliable_astrometry'] == False)
            & (c['astrometric_params'] == 95) & (c['astrometry_origin'] == 'all_source_astrometry')
            & pc.fill_null(pc.equal(batch.column('winning_source_id_astro'), batch.column('source_numeric_id')), False).to_numpy(zero_copy_only=False)
            & np.isfinite(c['ruwe'])
            & (c['ruwe'] > 0) & (c['ruwe'] <= 1.4))
        for key, mask in [('approved_3d', c['external_core_eligible']), ('sky_sample', c['in_sky_sample']),
                ('nearby_sample', c['in_nearby_sample']), ('positive_native_parallax', positive),
                ('native_snr_at_least_10', positive & (snr >= 10)),
                ('preliminary_clear_standard_snr10_ruwe14', preliminary),
                ('preliminary_clear_standard_snr10_ruwe14_outside_nearby', preliminary & ~c['in_nearby_sample']),
                ('preliminary_clear_standard_snr100_ruwe14_outside_nearby', preliminary & (snr >= 100) & ~c['in_nearby_sample'])]:
            counts[key] += int(np.count_nonzero(mask))
        counts['acquired'] += batch.num_rows
    native_path = ROOT/'data/raw/reviews/gaia-galaxy/orion-main-distance.vot'
    evidence = json.loads(native_path.with_suffix('.source.json').read_text())
    assert file_sha256(native_path) == evidence['http']['sha256']
    native, _ = read_result(native_path)
    registry = load_collection()
    vbs_path = Path(registry['sky_supplements']['gaia-dr4']['manifest']).parent
    verify_snapshot(vbs_path)
    vbs = json.loads((vbs_path/'sky-records.json').read_text())['rows']
    targets = json.loads((ROOT/'data/processed/orion_comparison/analysis.json').read_text())['named_targets']
    cases = []
    for target in targets:
        if not target['outline']:
            continue
        special = next((r for r in vbs if r['hip_id'] == str(target['hip'])), None)
        if special:
            assert special['native_parallax_mas'] is None
            cases.append({'star': target['name'], 'source_id': special['source_id'],
                'gaia_product': 'bright_source_astrometry', 'native_parallax_mas': None,
                'sky_status': 'restored by verified Rust VBS supplement',
                'external_reason': 'Published position-only solution; Gaia provides no parallax in this product'})
        else:
            candidate = target['gaia_candidate']
            assert candidate['associated_within_2_arcsec']
            source_id = candidate['record']['source_numeric_id']
            match = native[native['source_id'] == source_id]
            assert len(match) == 1
            r = match[0]; p, e = float(r['parallax']), float(r['parallax_error'])
            cases.append({'star': target['name'], 'source_id': str(source_id), 'gaia_product': 'gaia_source',
                'native_parallax_mas': p, 'native_parallax_error_mas': e, 'native_snr': p/e,
                'naive_inverse_parallax_pc_diagnostic_only': 1000/p,
                'distance_gspphot_pc_model_estimate': float(r['distance_gspphot']),
                'unreliable_astrometry': bool(r['unreliable_astrometry']), 'ruwe': float(r['ruwe']),
                'astrometric_gof_al': float(r['astrometric_gof_al']), 'sky_status': 'already present',
                'external_reason': 'Outside acquired nearby review (parallax <10 mas); below SNR100 policy' if p < 10 else
                    'Below nearby acquisition SNR10; astrometry flagged unreliable; RUWE/goodness of fit fail precision core'})
    assert counts['acquired'] == 4858776 and counts['approved_3d'] == 190782 and len(cases) == 7
    output = ROOT/'data/processed/gaia_coverage_review'
    output.mkdir(parents=True, exist_ok=True)
    report = {'status': 'verified_selection_and_orion_coverage_accounting', 'counts': counts, 'orion': cases,
        'source_manifest_sha256': file_sha256(normalized/'manifest.json'),
        'fresh_orion_evidence_sha256': evidence['http']['sha256'],
        'limits': ['Preliminary candidates have not passed full covariance/bias/blending/goodness-of-fit review; no automatic 3D approval.',
                   'Main-source Orion associations for Mintaka/Saiph remain the reviewed positional candidates; binaries need component-aware interpretation.',
                   'This reports selection coverage, not the completeness of Gaia against all physical Galactic stars.']}
    (output/'report.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()

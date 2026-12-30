#!/usr/bin/env python3
"""Apply the published dynamical-age criterion without fitting arm curves."""
import json
from collections import Counter
from pathlib import Path
import sys

import numpy as np
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from starmaps.gaia_async import durable_json
from starmaps.hipparcos_download import file_sha256


def main():
    work = ROOT / 'datasets/cepheid-tracers'
    publication = work / 'processed/v1/manifest.json'
    manifest = json.loads(publication.read_text())
    native = publication.parent / manifest['native_file']
    assert file_sha256(native) == manifest['native_sha256']
    table = pq.read_table(native)
    assert len(table) == manifest['native_rows'] == 3424
    values = table.to_pydict()
    l, b = [np.deg2rad(values[name]) for name in ('glon', 'glat')]
    distance = np.asarray(values['d-av']) / 1000
    q, age = [np.asarray(values[name], dtype=float) for name in ('Q', 'age')]
    # Drimmel et al. 2025, Eq. 4, using their 8.277-kpc solar radius.
    # This selection frame does not alter the viewer's 8.2-kpc guide.
    x = distance * np.cos(l) * np.cos(b) - 8.277
    y = distance * np.sin(l) * np.cos(b)
    radius = np.hypot(x, y)
    age_limit = np.sqrt(2) * np.pi * radius / 0.2314
    known_q = np.isfinite(q) & (q != 9999)
    quality = known_q & (q < 5)
    dynamic = quality & np.isfinite(age) & (age < age_limit)
    extreme = distance > 50
    modulus_checks = {}
    native = table.to_pylist()
    for method in ['all', 'un', 'av']:
        present = [r for r in native if r['d-'+method] is not None and r['d-'+method] > 0]
        failed = []
        for r in present:
            predicted_pc = 10 ** (r['mu-'+method]/5+1)
            # Native distances are integer pc; distance moduli have 0.001-mag precision.
            tolerance_pc = .5 + predicted_pc * (10**(.0005/5)-1)
            if abs(r['d-'+method]-predicted_pc) > tolerance_pc:
                failed.append(r['survey-source-id'])
        assert not failed, 'Native distance/modulus inconsistency requires review'
        modulus_checks[method] = {'positive_native_distances':len(present),
                                 'outside_native_rounding_tolerance':len(failed)}
    report = {
        'publication': 'https://arxiv.org/html/2406.09127v2',
        'source_native_sha256': manifest['native_sha256'],
        'native_rows': len(table), 'paper_parent_rows': 3425,
        'known_q_lt5_rows': int(quality.sum()), 'missing_q_rows': int((~known_q).sum()),
        'known_q_ge5_rows': int((known_q & (q >= 5)).sum()),
        'formula': 'age_Myr < sqrt(2)*pi*R_cylindrical_kpc/0.2314',
        'selection_sun_gc_radius_kpc': 8.277,
        'dynamically_young_rows': int(dynamic.sum()), 'paper_dynamically_young_rows': 2857,
        'dynamically_young_older_than_200_myr': int((dynamic & (age > 200)).sum()),
        'known_q_lt5_age_le200_rows': int((quality & (age <= 200)).sum()),
        'native_distance_over50kpc_rows': int(extreme.sum()),
        'dynamic_distance_over50kpc_rows': int((dynamic & extreme).sum()),
        'distance_modulus_checks': modulus_checks,
        'extreme_native_mode_counts':dict(Counter(values['mode'][i] for i in np.flatnonzero(extreme))),
        'extreme_distance_explanation_status':'The native pc distances agree with the independently supplied native distance moduli within their encoding precision; the large values are not a pc/kpc conversion error. Eleven of twelve have overtone-containing native modes, which is a review clue, not a reclassification. A bounded query for their actual Gaia DR3 astrometry returned HTTP 503; physical membership is unresolved.',
        'extreme_rows_for_review': [
            {'survey': values['survey-source'][i], 'id': values['survey-source-id'][i],
             'distance_pc': values['d-av'][i], 'error_pc': values['e_d-av'][i],
             'Q_native': values['Q'][i], 'age_myr': values['age'][i],
             'passes_known_q_and_dynamic_age': bool(dynamic[i])}
            for i in np.flatnonzero(extreme)],
        'membership_reproduction': 'Not certified: the pinned published MRT has 3424 rows, while Paper II describes 3425. No matching published selected-ID list has been established.',
        'limits': 'The published Q/dynamical-age criterion still admits extreme native distances. Preserve them with review flags; do not certify Galactic membership, remove/relocate stars to improve structure, or fit/impose arm curves. No viewer data or startup defaults changed.'
    }
    assert report['known_q_lt5_rows'] == 3357
    assert report['dynamically_young_rows'] == 2856
    assert report['dynamic_distance_over50kpc_rows'] == 10
    durable_json(work / 'verification/published-selection-review.json', report)
    print(json.dumps({k:v for k,v in report.items() if k != 'extreme_rows_for_review'}, indent=2))


if __name__ == '__main__':
    main()

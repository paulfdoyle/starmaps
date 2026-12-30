"""Offline, evidence-based review of bright-set changes. Never promote data."""

from collections import Counter
import csv
import json
import math
from pathlib import Path

from astropy.table import Table
import numpy as np

from starmaps.catalog_download import (
    DEFAULT_BSC_REFERENCE, DEFAULT_CURRENT_CATALOG, ROOT, compare_current_catalog,
    sha256, validate_bsc_table,
)


DEFAULT_HIP = ROOT / 'data/raw/reviews/bright_catalog/hipparcos_subset.vot'
DEFAULT_ALRESCHA = DEFAULT_HIP.with_name('hipparcos_alrescha.vot')
DEFAULT_ARCHIVE = ROOT / 'archive/legacy_datasets/datasets/star_database_colors.json'
DEFAULT_OUTPUT = ROOT / 'data/processed/bright_catalog_review'
HIP_DOC = 'https://heasarc.gsfc.nasa.gov/W3Browse/catalog/hipparcos.html'
BSC_DOC = 'https://heasarc.gsfc.nasa.gov/W3Browse/star-catalog/bsc5p.html'
T_CRB_DOC = 'https://vsx.aavso.org/vsx/index.php?oid=10602&view=detail.top'

# These are reviewed exceptions, not automatic replacements for photometry.
SPECIAL_NOTES = {
    596: ('Missing component row; Alrescha system already represented by HR 595 / HIP 9487. '
          'Do not add its flux to an existing combined-light magnitude.'),
    5958: ('Recurrent nova: documented range 2.0–10.8 V. BSC 2.00 is not a suitable '
           'permanent ordinary-sky magnitude; neither value is a live observation.'),
    1893: ('ESA warns that HIP 26220 main photometry is affected by the Trapezium; '
           'component measurements belong in the Double and Multiple Systems Annex.'),
    230: ('Combined-light flag supports a scope difference, but BSC HR 230+231 flux sum '
          '(6.30 V) does not fully explain current 5.55 V; independent photometry needed.'),
    365: ('Combined-light flag does not by itself explain the full 1.96 mag gap; '
          'verify component identity and independent photometry.'),
    5385: ('Combined-light interpretation is supported by BSC HR 5385+5386 flux sum '
           '(4.92 V), near current 4.86 V. Not an exact calibration match.'),
    282: ('BSC HR 282+283 flux sum is 5.62 V, near current 5.69 V; '
          'consistent with the explicit Hipparcos combined-light flag.'),
    5756: 'Hipparcos photometry refers to component B; verify component-to-HR association.',
    8493: 'Hipparcos photometry refers to component B; verify component-to-HR association.',
    6926: 'Multiple-star component scope requires checking; do not assume variability explains the gap.',
    8265: 'Multiple-star component scope requires checking; Hipparcos classifies this entry as constant.',
    8603: 'Hipparcos photometry refers to component B; verify component-to-HR association.',
}


def scalar(value):
    """Convert Astropy/NumPy scalars without converting masks to fake values."""
    if np.ma.is_masked(value) or value is None:
        return None
    if isinstance(value, np.generic):
        value = value.item()
    return value.strip() if isinstance(value, str) else value


def combined_magnitude(magnitudes):
    """Sum fluxes of distinct components in the same photometric band."""
    values = list(magnitudes)
    if not values or not all(math.isfinite(value) for value in values):
        raise ValueError('At least one finite component magnitude is required')
    brightest = min(values)
    return brightest - 2.5 * math.log10(sum(10 ** (-0.4 * (v - brightest)) for v in values))


def checked_hipparcos(path):
    """Require a complete, uniquely keyed response matching its saved provenance."""
    path = Path(path)
    provenance = json.loads(path.with_suffix('.source.json').read_text())
    if provenance['catalog'] != 'I/239/hip_main' or sha256(path.read_bytes()) != provenance['sha256']:
        raise ValueError('Hipparcos source identity or checksum mismatch')
    table = Table.read(path, format='votable')
    ids = list(map(int, table['HIP']))
    if len(set(ids)) != len(ids) or set(ids) != set(provenance['requested_hip_ids']):
        raise ValueError('Hipparcos response has duplicate, missing or unexpected HIP IDs')
    return {int(row['HIP']): row for row in table}, provenance


def triage(row):
    """Prioritize evidence for review; a flag is not a proven physical cause."""
    if row['current_vmag'] is None:
        return 'missing_component_row', 'Check system/component representation before adding a point.'
    if row['hr'] == 5958:
        return 'recurrent_nova', 'Choose an explicit ordinary-state or dated variability policy.'
    if row['hr'] == 1893:
        return 'contaminated_multiple_photometry', 'Review corrected component photometry in the Hipparcos annex.'
    if row['hip_combined_v']:
        return 'combined_light', 'Resolve system versus component flux before accepting exclusion/addition.'
    if row['hip_hvar_type'] == 'D' or row['hr'] in (5756, 8493, 6926, 8265, 8603):
        return 'component_scope', 'Check component identity and photometric scope; D is duplicity-induced.'
    if row['hip_hvar_type'] == 'P':
        return 'periodic_variable', 'Review V-band light curve and define representative magnitude/epoch.'
    if row['hip_hvar_type'] in ('U', 'M') or row['bsc_variable_id']:
        return 'variability_evidence', 'Check variability evidence; flag alone does not explain the magnitude gap.'
    if abs(row['delta_vmag']) <= 0.100001:
        return 'small_threshold_crossing', 'Small source difference crosses V=6.5; retain provenance and uncertainty.'
    return 'unresolved_photometry', 'Obtain independent V photometry and confirm component scope before replacement.'


def build_review(candidate, *, current_path=DEFAULT_CURRENT_CATALOG,
                 reference_path=DEFAULT_BSC_REFERENCE, hip_path=DEFAULT_HIP,
                 archive_path=DEFAULT_ARCHIVE, alrescha_path=DEFAULT_ALRESCHA):
    candidate = Path(candidate)
    manifest = json.loads((candidate / 'manifest.json').read_text())
    for name in ('catalog.ecsv', 'source.tdat.gz'):
        if sha256((candidate / name).read_bytes()) != manifest['files'][name]['sha256']:
            raise ValueError(f'Candidate checksum mismatch: {name}')
    table = Table.read(candidate / 'catalog.ecsv', format='ascii.ecsv')
    validate_bsc_table(table)
    comparison = compare_current_catalog(table, current_path, reference_path)
    bsc = {int(row['hr']): row for row in table}
    current = {int(row['hr']): row for row in json.loads(Path(current_path).read_text())
               if row.get('hip') not in (99998, 99999)}
    archive = {int(row['hr']): row for row in json.loads(Path(archive_path).read_text())}
    hip, hip_provenance = checked_hipparcos(hip_path)
    alrescha, alrescha_provenance = checked_hipparcos(alrescha_path)
    rows = []
    for action, key in [('added', 'candidate_bright_not_in_current_sky_hr_ids'),
                        ('excluded', 'current_sky_not_in_candidate_bright_hr_ids')]:
        for hr in comparison[key]:
            source, old = bsc[hr], current.get(hr)
            old_v = float(old['mag']) if old is not None else None
            hip_id = int(old['hip']) if old is not None else None
            if hip_id is not None and hip_id not in hip:
                raise ValueError(f'Missing Hipparcos evidence for HIP {hip_id}')
            evidence = hip.get(hip_id)
            get = lambda name: scalar(evidence[name]) if evidence is not None else None
            new_v = float(source['vmag'])
            row = {
                'action': action, 'hr': hr, 'hip': hip_id, 'hd': scalar(source['hd']),
                'current_name': old.get('proper', '') if old else '',
                'bsc_name': scalar(source['alt_name']),
                'current_vmag': old_v, 'candidate_vmag': new_v,
                'delta_vmag': round(new_v - old_v, 6) if old_v is not None else None,
                'hip_vmag': get('Vmag'), 'hip_v_source': get('r_Vmag'),
                'current_matches_hip_v': abs(old_v - get('Vmag')) < 0.00001 if old else None,
                'archive_vmag': archive[hr].get('mag') if hr in archive else None,
                'current_matches_archive_v': old_v == archive.get(hr, {}).get('mag') if old else None,
                'hd_matches_hip': scalar(source['hd']) == get('HD') if old else None,
                'hip_combined_v': get('CombMag') == '*', 'hip_hvar_type': get('HvarType'),
                'hip_coarse_variability_flag': get('VarFlag'),
                'hip_hp_median_mag': get('Hpmag'), 'hip_hp_5th_percentile_mag': get('Hpmax'),
                'hip_hp_95th_percentile_mag': get('HPmin'),
                'hip_hp_photometry_reference': get('m_Hpmag'),
                'hip_component_ids': get('m_HIP'), 'hip_component_count': get('Ncomp'),
                'hip_separation_arcsec': get('rho'), 'hip_double_solution': get('MultFlag'),
                'bsc_vmag_code': scalar(source['vmag_code']),
                'bsc_vmag_uncertainty_flag': scalar(source['vmag_uncert']),
                'bsc_variable_id': scalar(source['var_id']),
                'bsc_component_ids': scalar(source['m_id']),
                'bsc_component_count': scalar(source['m_cnt']),
                'bsc_separation_arcsec': scalar(source['m_sep']),
                'review_note': SPECIAL_NOTES.get(hr, ''),
                'evidence_url': (T_CRB_DOC if hr == 5958 else
                                 f'https://hipparcos-tools.cosmos.esa.int/cgi-bin/HIPcatalogueSearch.pl?hipId={hip_id}'
                                 if hip_id else 'https://www.stelledoppie.it/index2.php?iddoppia=7550&menu=29'),
            }
            row['review_category'], row['recommendation'] = triage(row)
            rows.append(row)
    comparable = [row for row in rows if row['delta_vmag'] is not None]
    absolute = [abs(row['delta_vmag']) for row in comparable]
    pair_examples = []
    for ids in ((595, 596), (282, 283), (5385, 5386), (230, 231)):
        pair_examples.append({'hr_ids': list(ids), 'component_vmag': [float(bsc[i]['vmag']) for i in ids],
                              'summed_vmag': combined_magnitude(float(bsc[i]['vmag']) for i in ids)})
    summary = {
        'policy': 'HR-entry comparison at V <= 6.5; no promotion or photometry corrections',
        'runtime_catalog_changed': False,
        'inputs': {
            'candidate_directory': str(candidate.resolve().relative_to(ROOT)) if candidate.resolve().is_relative_to(ROOT) else str(candidate.resolve()),
            'candidate_manifest_sha256': sha256((candidate / 'manifest.json').read_bytes()),
            'candidate_ecsv_sha256': sha256((candidate / 'catalog.ecsv').read_bytes()),
            'current_sha256': comparison['sha256'],
            'reference_sha256': sha256(Path(reference_path).read_bytes()),
            'hipparcos_sha256': hip_provenance['sha256'],
            'hipparcos_retrieved_utc': hip_provenance['retrieved_utc'],
            'archive_sha256': sha256(Path(archive_path).read_bytes()),
            'alrescha_hipparcos_sha256': alrescha_provenance['sha256'],
        },
        'current_bright_entries': comparison['current_runtime_bright_rows'],
        'candidate_bright_entries': comparison['candidate_bright_rows'],
        'shared_bright_entries': comparison['current_runtime_bright_rows'] - sum(r['action'] == 'excluded' for r in rows),
        'actions': dict(Counter(r['action'] for r in rows)),
        'missing_current_hr_ids': [r['hr'] for r in rows if r['current_vmag'] is None],
        'comparable_entries': len(comparable),
        'current_matches_hip_v': sum(r['current_matches_hip_v'] for r in comparable),
        'max_current_hip_v_difference_mag': max(abs(r['current_vmag'] - r['hip_vmag']) for r in comparable),
        'current_matches_archive_v': sum(r['current_matches_archive_v'] for r in comparable),
        'hd_matches_hip': sum(r['hd_matches_hip'] for r in comparable),
        'abs_delta_bins_mag': {
            '0_to_0.10_inclusive': sum(v <= 0.100001 for v in absolute),
            'over_0.10_to_0.20': sum(0.100001 < v <= 0.200001 for v in absolute),
            'over_0.20_to_0.50': sum(0.200001 < v <= 0.500001 for v in absolute),
            'over_0.50_to_1.00': sum(0.500001 < v <= 1.000001 for v in absolute),
            'over_1.00': sum(v > 1.000001 for v in absolute),
        },
        'evidence_counts_overlap': {
            'hip_combined_v': sum(r['hip_combined_v'] for r in rows),
            'hip_hvar_types': dict(Counter(r['hip_hvar_type'] or '(blank)' for r in comparable)),
            'hip_v_sources': dict(Counter(r['hip_v_source'] for r in comparable)),
            'bsc_vmag_codes': dict(Counter(r['bsc_vmag_code'] or '(blank)' for r in rows)),
            'bsc_variable_identifier_present': sum(bool(r['bsc_variable_id']) for r in rows),
        },
        'triage_categories': dict(Counter(r['review_category'] for r in rows)),
        'pair_flux_examples_not_automatic_groups': pair_examples,
        'alrescha_context': {
            'hip': 9487, 'current_hr_595_vmag': float(current[595]['mag']),
            'hip_vmag': scalar(alrescha[9487]['Vmag']),
            'hip_combined_v': scalar(alrescha[9487]['CombMag']) == '*',
            'hip_component_separation_arcsec': scalar(alrescha[9487]['rho']),
            'archive_hr_596_vmag': archive[596]['mag'],
        },
        'limitations': [
            '179 source-value matches establish photometric correspondence, not the undocumented original ingestion path.',
            'Flags identify evidence and review priorities, not a proven cause for every delta.',
            'Hp-band percentiles are not V-band ranges or full extrema.',
            'HR counts are not counts of distinct naked-eye points; unresolved systems require explicit treatment.',
        ],
        'documentation': {'hipparcos': HIP_DOC, 'bsc': BSC_DOC, 't_crb': T_CRB_DOC},
    }
    return rows, summary


def write_review(rows, summary, output_dir=DEFAULT_OUTPUT):
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    # Refuse existing outputs: retain each reviewed result rather than silently replacing it.
    destinations = [output / name for name in ('entries.csv', 'entries.md', 'summary.json')]
    if any(path.exists() for path in destinations):
        raise FileExistsError('Review outputs already exist; select a new --output-dir')
    with destinations[0].open('x', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    lines = ['# Bright-set membership review', '',
             'Generated by `scripts/review_bright_catalog.py`. ΔV = BSC − current; negative means brighter.', '',
             'Categories are evidence-based triage, not proof of the cause or approval to replace a value. '
             'See `docs/bright_catalog_comparison.md` for definitions and findings. '
             'The CSV preserves all source flags, Hp-band fields, recommendations and evidence links.', '']
    for action in ('added', 'excluded'):
        selected = sorted((r for r in rows if r['action'] == action),
                          key=lambda r: abs(r['delta_vmag']) if r['delta_vmag'] is not None else float('inf'), reverse=True)
        lines += [f'## {action.title()} ({len(selected)})', '',
                  '| HR | HIP | Name | Current V | BSC V | ΔV | Review evidence |',
                  '| --- | --- | --- | ---: | ---: | ---: | --- |']
        for row in selected:
            fmt = lambda value: f'{value:.2f}' if value is not None else 'absent'
            variable = row['bsc_variable_id'] or ''
            label = (variable if any(c.isalpha() for c in variable) else
                     row['bsc_name'] or row['current_name'] or '').replace('|', '/')
            evidence = row['review_category'].replace('_', ' ')
            if row['review_note']:
                evidence += ': ' + row['review_note']
            lines.append(f"| {row['hr']} | {row['hip'] or '—'} | {label} | {fmt(row['current_vmag'])} | "
                         f"{fmt(row['candidate_vmag'])} | {fmt(row['delta_vmag'])} | {evidence} |")
        lines.append('')
    destinations[1].write_text('\n'.join(lines), encoding='utf-8')
    destinations[2].write_text(json.dumps(summary, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    return output

"""Choose complete bulk cells by coverage gain and remaining transfer cost.

This changes acquisition order only. Scientific cuts, complete-cell population
counts, random prefixes and publication verification stay in gaia_bulk.
"""
from collections import Counter, defaultdict
from fractions import Fraction

from starmaps import gaia_structure as g
from starmaps.gaia_bulk import cell_plan

POLICY = ('Missing sky cells, then unvisited sky-cell/distance pairs, then coverage '
          'upgrades, then detail; prefer local work and least remaining bytes per '
          'coverage gain, weighted toward less-covered sky faces and distance ranges; '
          'recompute after each verified cell; preserve all resume checkpoints')


def cell_schedule(store, manifests, state, target, *, cells=None):
    """Return a deterministic queue without network calls or catalogue writes.

    Completion/zero populations come only from the caller's verified checkpoint.
    Cache and partial-file sizes are cost hints, never evidence of completeness.
    """
    coverage = state['coverage_quota']
    g.require(1 <= coverage <= target <= 4096, 'Invalid bulk scheduling quota')
    allowed = set(range(192) if cells is None else cells)
    g.require(all(isinstance(c, int) and 0 <= c < 192 for c in allowed), 'Invalid bulk scheduling cell')
    completed = {p['id']: p for p in state['partitions']}
    g.require(len(completed) == len(state['partitions']), 'Duplicate scheduling stratum')
    parts = defaultdict(list)
    retained_ranges, coverage_ranges, detail_ranges = Counter(), Counter(), Counter()
    retained_faces, coverage_faces, detail_faces = Counter(), Counter(), Counter()
    for part in g.strata():
        shell = g.SHELLS_PC.index(part['distance_lo_pc'])
        cell = part['cell']
        old = completed.get(part['id'])
        parts[cell].append((part, shell, old))
        if old is not None:
            retained_ranges[shell] += 1
            retained_faces[cell // 16] += 1
            if old['sample_rows'] >= min(coverage, old['population_rows']):
                coverage_ranges[shell] += 1
                coverage_faces[cell // 16] += 1
            if old['sample_rows'] >= min(target, old['population_rows']):
                detail_ranges[shell] += 1
                detail_faces[cell // 16] += 1

    candidates = []
    for cell in sorted(allowed):
        entries = parts[cell]
        missing = [shell for _, shell, old in entries if old is None]
        coverage_short = [shell for _, shell, old in entries
                          if old is None or old['sample_rows'] < min(coverage, old['population_rows'])]
        target_short = [shell for _, shell, old in entries
                        if old is None or old['sample_rows'] < min(target, old['population_rows'])]
        if not target_short:
            continue
        if missing:
            tier = 0 if len(missing) == 9 else 1
            gain_shells, range_counts, face_counts = missing, retained_ranges, retained_faces
            stage = 'missing_sky_cell' if tier == 0 else 'missing_pairs'
        elif coverage_short:
            tier, stage = 2, 'coverage_upgrade'
            gain_shells, range_counts, face_counts = coverage_short, coverage_ranges, coverage_faces
        else:
            tier, stage = 3, 'detail_upgrade'
            gain_shells, range_counts, face_counts = target_short, detail_ranges, detail_faces
        plan = cell_plan(manifests, cell)
        g.require(plan['source'] and plan['ap'], 'Missing scheduled cell inventory')
        files = [entry for group in plan.values() for entry in group]
        remaining = sum(store.remaining_bytes(entry) for entry in files)
        # Exact fractions keep ties reproducible. Normalize to roughly one
        # unit per pair near complete coverage; weaker ranges/faces gain more.
        gain = sum((Fraction(193, range_counts[shell] + 1) for shell in gain_shells), Fraction())
        gain *= Fraction(145, face_counts[cell // 16] + 1)
        key = (tier, remaining != 0, Fraction(remaining, 1) / gain, -len(gain_shells), cell)
        candidates.append((key, {'cell': cell, 'stage': stage, 'missing_shells': missing,
            'undercoverage_shells': coverage_short, 'target_shells': target_short,
            'gain_pairs': len(gain_shells), 'weighted_pair_gain': float(gain),
            'remaining_transfer_bytes': remaining, 'full_cell_bytes': sum(e['bytes'] for e in files)}))
    return [entry for _, entry in sorted(candidates, key=lambda item: item[0])]


def proof_repair_cells(state):
    """Only migrate pre-proof bulk entries; avoid rewriting every cached cell."""
    return sorted({p['cell'] for p in state['partitions']
        if p.get('acquisition_route') == 'official_bulk_parquet_complete_cell'
        and not any(name.endswith('-candidates.parquet') for name in p['files'])})

#!/usr/bin/env python3
"""Prepare Great Attractor coverage frames with one placement per linked ID.

Reads the immutable unified-map cache; writes comparison artifacts only. Run:
  .venv/bin/python scripts/build_galaxy_coverage_comparison.py
Then run the ignored integrated_great_attractor_common_distance_comparison
Rust test and scripts/make_galaxy_blink.py --common-distance.
No installed application or native catalogue is changed.
"""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from build_unified_galaxy_map import RECORD

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / 'datasets/performance/unified-galaxies/region-previews'
SOURCES = [('hecate', 'HECATE', 1), ('ned', 'NED-LVS', 2), ('glade', 'GLADE+', 4)]


def build(cache, output):
    pointer_bytes = (cache / 'index.json').read_bytes()
    pointer = json.loads(pointer_bytes)
    root = Path(pointer['path'])
    manifest = json.loads((root / 'manifest.json').read_text())
    previous = json.loads((output / 'great-attractor-hecate-readable-comparison.json').read_text())
    geometry = {k: previous['map'][k] for k in
                ['camera_rows', 'target_mpc', 'view_scale_mpc', 'plot_rect', 'generation', 'local_volume']}
    assert geometry['generation'] == manifest['generation'] == pointer['generation']
    target = np.asarray(geometry['target_mpc'])
    radius = geometry['view_scale_mpc']
    data = np.memmap(root / 'leaves.bin', dtype=RECORD, mode='r')
    selected, totals = [], {key: 0 for key, _, _ in SOURCES}
    for start in range(0, len(data), 500_000):
        chunk = data[start:start + 500_000]
        # The all-three-source winner is selected ONCE, independently of the
        # dataset currently being displayed. The existing publisher's ranking
        # prefers independent-distance categories, then spectroscopic/native
        # over photometric estimates, with deterministic source/row ties.
        reference = chunk[(chunk['masks'] & (1 << 7)) != 0]
        for key, _, bit in SOURCES:
            totals[key] += int(np.count_nonzero(reference['members'] & bit))
        delta = reference['xyz'].astype(np.float64) - target
        selected.append(reference[np.einsum('ij,ij->i', delta, delta) <= radius ** 2].copy())
    records = np.concatenate(selected)
    records.sort(order='id')
    assert len(np.unique(records['id'])) == len(records), 'Reference ID duplicated'
    assert (records['members'] & 7).all()
    multiplicity = np.asarray([int(m & 7).bit_count() for m in records['members']])
    coordinates = {int(r['id']): r['xyz'].tobytes() for r in records}
    sources, positions = [], []
    for row in records:
        positions.append(dict(id=str(int(row['id'])), xyz_mpc=row['xyz'].tolist(),
                              membership_mask=int(row['members']) & 7,
                              distance_source=int(row['source']), method=int(row['method'])))
    for key, label, bit in SOURCES:
        subset = records[(records['members'] & bit) != 0]
        points = np.zeros((len(subset), 4), dtype='<f4')
        points[:, :3] = subset['xyz']
        points[:, 3] = 8 + subset['method']  # One galaxy, existing GPU weight encoding.
        point_path = output / f'great-attractor-{key}-common-distance.points'
        point_path.write_bytes(points.tobytes())
        ids = subset['id'].astype('<u8')
        id_path = point_path.with_suffix('.ids')
        id_path.write_bytes(ids.tobytes())
        # Round-trip the actual GPU payload: shared IDs must be bit-identical,
        # including their angular placement, in every source frame.
        decoded = np.fromfile(point_path, dtype='<f4').reshape(-1, 4)
        decoded_ids = np.fromfile(id_path, dtype='<u8')
        assert len(decoded_ids) == len(decoded) == len(subset)
        for identity, point in zip(decoded_ids, decoded):
            assert point[:3].tobytes() == coordinates[int(identity)]
        linked = sum(int(int(m) & 7).bit_count() > 1 for m in subset['members'])
        sources.append(dict(key=key, label=label, mask=bit, entries=len(subset),
                            linked_entries=linked, unmatched_entries=len(subset) - linked,
                            global_reference_membership=totals[key],
                            reference_from_another_source=int(np.count_nonzero(subset['source'] != bit)),
                            points=point_path.name, ids=id_path.name,
                            points_sha256=hashlib.sha256(point_path.read_bytes()).hexdigest(),
                            ids_sha256=hashlib.sha256(id_path.read_bytes()).hexdigest()))
    policy = dict(
        mode='fixed_all_source_reference_before_region_selection',
        selection='One existing all-HECATE/NED-LVS/GLADE+ distance solution per linked identity; fixed xyz before the 32 Mpc sphere cut',
        ranking='Existing publisher policy: independent-distance categories first, then spectroscopic/native before photometric; source and row break ties',
        membership='Native galaxy-type catalogue membership, including a linked member with no eligible distance of its own; not a claim of independent distance measurement',
        unmatched='Unlinked entries keep their only available eligible placement. Conservative matching is incomplete; extra points need not be extra unique galaxies',
        provenance='The chosen native radial-distance solution is a display reference, not a new distance measurement or common comoving reconstruction',
        native_data_changed=False,
        verification='Each shared ID has byte-identical Float32 xyz in every generated GPU input')
    result = dict(format='starmaps.galaxy-coverage-comparison.v1', map=geometry,
                  brightness=previous['brightness'], distance_policy=policy,
                  union_entries=len(records), linked_entries=int(np.count_nonzero(multiplicity > 1)),
                  all_three_entries=int(np.count_nonzero((records['members'] & 7) == 7)),
                  membership_masks={str(mask): int(np.count_nonzero((records['members'] & 7) == mask))
                                    for mask in range(1, 8)},
                  sources=sources, reference_positions='great-attractor-common-distance-positions.json',
                  scope='Read-only immutable cache scan; standalone comparison inputs; installed app untouched')
    (output / result['reference_positions']).write_text(json.dumps(positions, indent=2) + '\n')
    (output / 'great-attractor-common-distance-input.json').write_text(json.dumps(result, indent=2) + '\n')
    assert (cache / 'index.json').read_bytes() == pointer_bytes, 'Cache generation changed during comparison'
    print(json.dumps({k: result[k] for k in ['union_entries', 'linked_entries', 'all_three_entries', 'sources']}, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=Path.home() / 'Library/Caches/Starmaps/unified-galaxies-v1')
    parser.add_argument('--output', type=Path, default=DEFAULT)
    args = parser.parse_args()
    build(args.cache, args.output)

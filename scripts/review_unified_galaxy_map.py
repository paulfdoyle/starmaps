#!/usr/bin/env python3
"""Read-only population/structure audit for a unified extragalactic overview.

.venv/bin/python scripts/review_unified_galaxy_map.py --output datasets/galaxy-data-review/unified-view

Reads existing published Arrow catalogues, never photographs or source writers.
Only the selected output directory is written. Native distances are preserved;
the plot is an observed-count diagnostic, not a cosmological reconstruction.
"""
import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time

import numpy as np
import pyarrow as pa
import pyarrow.ipc as ipc

ROOT = Path(__file__).resolve().parents[1]
NUMERIC = ['ra_deg', 'dec_deg', 'distance_mpc', 'flags', 'kind', 'method']
DETAILS = ['native_id', 'native_name', 'native_aliases', 'source_row', 'ra_deg',
           'dec_deg', 'distance_mpc', 'error_mpc', 'native_type', 'native_method', 'flags', 'kind']
RADII = [1, 2, 5, 10, 20, 50, 100, 200, 1000]
M31_RA, M31_DEC = 10.684708, 41.26875
ANCHORS = {'NGC0224': 'Andromeda', 'NGC4486': 'Virgo region reference galaxy',
           'NGC1399': 'Fornax region reference galaxy', 'NGC4696': 'Centaurus region reference galaxy',
           'NGC1275': 'Perseus region reference galaxy', 'NGC4889': 'Coma region reference galaxy',
           'ESO137-006': 'Norma / Great Attractor region reference galaxy'}


def supergalactic_basis():
    from astropy.coordinates import SkyCoord
    import astropy.units as u
    return np.asarray(SkyCoord(ra=[0, 90, 0] * u.deg,
                               dec=[0, 0, 90] * u.deg,
                               frame='icrs').supergalactic.cartesian.xyz)


def audit(output):
    output.mkdir(parents=True, exist_ok=True)
    index_path = ROOT / 'datasets/extragalactic-render/index.json'
    index_bytes = index_path.read_bytes()
    sources = json.loads(index_bytes)['collections']
    sources.append(json.loads((ROOT / 'datasets/sga-2020/render-source.json').read_text()))
    basis = supergalactic_basis()
    edges = np.linspace(-100., 100., 401)
    histograms = {}
    summaries, neighbours, anchors = [], [], []
    for source in sources:
        started = time.monotonic()
        key = source['source']
        summary = dict(source=key, label=source['label'], published_records=source['records'],
                       published_galaxy_class_records=source['galaxy_records'], rows_read=0,
                       galaxy_class_records=0, galaxy_distance_records=0,
                       galaxy_sky_only_records=0, flagged_unreliable_distance_records=0,
                       method_counts={}, within_native_mpc={str(r): 0 for r in RADII},
                       within_one_mpc_by_method={}, very_near_examples=[],
                       slice_records=0, m31_nearby_records=0,
                       slice_scope='Galaxy class, usable native D <= 100 Mpc, |SGZ| <= 15 Mpc; no completeness correction',
                       part_count=len(source['parts']), source_bytes=sum(p['bytes'] for p in source['parts']))
        histogram = np.zeros((400, 400), dtype=np.int64)
        maximum_distance = 0.
        for part_number, part in enumerate(source['parts']):
            path = Path(part['path'])
            assert path.stat().st_size == part['bytes'], f'Published source size changed: {path}'
            with pa.memory_map(str(path), 'r') as mapped:
                full = ipc.open_file(mapped)
                options = ipc.IpcReadOptions(included_fields=[full.schema.get_field_index(n) for n in NUMERIC])
                reader = ipc.open_file(mapped, options=options)
                for batch_number in range(reader.num_record_batches):
                    batch = reader.get_batch(batch_number)
                    values = {n: np.asarray(batch.column(n)) for n in NUMERIC}
                    ra, dec, d = (values[n] for n in NUMERIC[:3])
                    flags, kind, method = (values[n] for n in NUMERIC[3:])
                    galaxy = kind == 0
                    usable = galaxy & ((flags & 11) == 3) & np.isfinite(d) & (d > 0.)
                    sky = galaxy & ((flags & 1) != 0)
                    summary['rows_read'] += len(ra)
                    summary['galaxy_class_records'] += int(galaxy.sum())
                    summary['galaxy_distance_records'] += int(usable.sum())
                    summary['galaxy_sky_only_records'] += int((sky & ~usable).sum())
                    summary['flagged_unreliable_distance_records'] += int((usable & ((flags & 4) != 0)).sum())
                    if usable.any():
                        maximum_distance = max(maximum_distance, float(d[usable].max()))
                    for m, count in zip(*np.unique(method[usable], return_counts=True)):
                        token = str(int(m))
                        summary['method_counts'][token] = summary['method_counts'].get(token, 0) + int(count)
                    for radius in RADII:
                        summary['within_native_mpc'][str(radius)] += int((usable & (d <= radius)).sum())
                    for m in np.unique(method[usable & (d <= 1.)]):
                        token = str(int(m))
                        totals = summary['within_one_mpc_by_method'].setdefault(token, dict(rows=0, flagged_unreliable=0))
                        close = usable & (d <= 1.) & (method == m)
                        totals['rows'] += int(close.sum())
                        totals['flagged_unreliable'] += int((close & ((flags & 4) != 0)).sum())
                    local = usable & (d <= 100.)
                    rr, dd = np.deg2rad(ra[local]), np.deg2rad(dec[local])
                    xyz = np.vstack((np.cos(dd)*np.cos(rr), np.cos(dd)*np.sin(rr), np.sin(dd))) * d[local]
                    sg = basis @ xyz
                    slab = np.abs(sg[2]) <= 15.
                    histogram += np.histogram2d(sg[0, slab], sg[1, slab], bins=(edges, edges))[0].astype(np.int64)
                    summary['slice_records'] += int(slab.sum())
                    angular_cosine = (np.sin(np.deg2rad(dec))*np.sin(np.deg2rad(M31_DEC))
                        + np.cos(np.deg2rad(dec))*np.cos(np.deg2rad(M31_DEC))*np.cos(np.deg2rad(ra-M31_RA)))
                    nearby = ((flags & 1) != 0) & (angular_cosine >= np.cos(np.deg2rad(5.))) & np.isfinite(d) & (d > 0.) & (d <= 2.)
                    if key == 'sga':
                        # SGA supplies no native D; these are angular candidates,
                        # not assertions of physical association with M31.
                        nearby = ((flags & 1) != 0) & (angular_cosine >= np.cos(np.deg2rad(2.)))
                    indices = np.flatnonzero(nearby)
                    extremely_near = np.flatnonzero(usable & (d < .001))[:max(0, 5-len(summary['very_near_examples']))]
                    if len(indices) or len(extremely_near) or key == 'hecate':
                        details = full.get_batch(batch_number)
                        for row in indices:
                            item = {n: details.column(n)[int(row)].as_py() for n in DETAILS}
                            item.update(source=key, part=part_number, batch=batch_number,
                                        angular_separation_deg=float(np.rad2deg(np.arccos(np.clip(angular_cosine[row], -1, 1)))),
                                        association='angular_only_unknown_distance' if key == 'sga' else 'native_distance_and_angular_window')
                            neighbours.append(item)
                        summary['m31_nearby_records'] += len(indices)
                        for row in extremely_near:
                            summary['very_near_examples'].append({n: details.column(n)[int(row)].as_py() for n in DETAILS})
                        if key == 'hecate':
                            for row, name in enumerate(details.column('native_name').to_pylist()):
                                if name in ANCHORS:
                                    anchor = {n: details.column(n)[row].as_py() for n in DETAILS}
                                    anchor.update(role=ANCHORS[name], source=key,
                                                  membership_policy='Camera reference only; not a group membership list')
                                    anchors.append(anchor)
            print(f"{key}: {part_number+1}/{len(source['parts'])} parts", flush=True)
        assert summary['rows_read'] == source['records']
        assert summary['galaxy_class_records'] == source['galaxy_records']
        assert int(histogram.sum()) == summary['slice_records']
        summary['maximum_native_distance_mpc'] = maximum_distance or None
        summary['elapsed_seconds'] = time.monotonic() - started
        summary['occupied_slice_bins'] = int(np.count_nonzero(histogram))
        histograms[key] = histogram
        summaries.append(summary)
    report = dict(format='starmaps.unified-galaxy-review.v1', utc=datetime.now(timezone.utc).isoformat(),
                  input_index_sha256=hashlib.sha256(index_bytes).hexdigest(),
                  total_source_records=sum(s['rows_read'] for s in summaries),
                  counts_are='Source records, NOT unique physical galaxies; cross-catalogue overlap is not removed.',
                  coordinate_policy='Native catalogue radial values in Mpc; not a common comoving-distance reconstruction.',
                  neighbourhood_policy='Within 5 degrees of M31 and 2 native Mpc; SGA instead within 2 degrees with unknown radial placement.',
                  input_parts=[dict(source=s['source'], path=p['path'], sha256=p['sha256'], rows=p['rows']) for s in sources for p in s['parts']],
                  sources=summaries)
    (output / 'inventory.json').write_text(json.dumps(report, indent=2, allow_nan=False) + '\n')
    (output / 'm31-neighbourhood.json').write_text(json.dumps(neighbours, indent=2, allow_nan=False) + '\n')
    (output / 'region-reference-galaxies.json').write_text(json.dumps(anchors, indent=2, allow_nan=False) + '\n')
    classifications = []
    for path in (ROOT / 'datasets/extragalactic-acquisition/sources').glob('openngc-*.csv'):
        with path.open() as stream:
            for row in csv.DictReader(stream, delimiter=';'):
                if row.get('Name') in {'NGC0205', 'NGC0206', 'NGC0221', 'NGC0224'}:
                    classifications.append(dict(source_path=str(path), **{n: row.get(n) for n in ['Name', 'Type', 'RA', 'Dec', 'M']}))
    (output / 'm31-supporting-classifications.json').write_text(json.dumps(classifications, indent=2) + '\n')
    np.savez_compressed(output / 'observed-count-slices.npz', edges_mpc=edges, **histograms)
    plot(output, summaries, histograms, edges)
    return report


def plot(output, summaries, histograms, edges):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.colors import LogNorm
    fig, axes = plt.subplots(1, 3, figsize=(15, 5), sharex=True, sharey=True, constrained_layout=True)
    maximum = max(histograms[k].max() for k in ['hecate', 'ned', 'glade'])
    for ax, key in zip(axes, ['hecate', 'ned', 'glade']):
        data = np.ma.masked_equal(histograms[key].T, 0)
        image = ax.pcolormesh(edges, edges, data, cmap='magma', norm=LogNorm(vmin=1, vmax=maximum), rasterized=True)
        summary = next(s for s in summaries if s['source'] == key)
        ax.set_title(f"{summary['label']}\n{summary['slice_records']:,} observed source records", fontsize=10)
        ax.set_aspect('equal')
        ax.set_xlabel('Supergalactic X · native-distance Mpc')
        ax.plot(0, 0, '+', color='#3198ce', ms=7)
    axes[0].set_ylabel('Supergalactic Y · native-distance Mpc')
    fig.colorbar(image, ax=axes, shrink=.72, label='Records per 0.5 × 0.5 Mpc cell (log scale)')
    fig.suptitle('Actual catalogue centres · D ≤ 100 Mpc · |SGZ| ≤ 15 Mpc\n'
                 'Separate overlapping catalogues; native distances preserved. Gaps are not proof of voids.', fontsize=12)
    fig.savefig(output / 'observed-structure.png', dpi=160)
    plt.close(fig)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'datasets/galaxy-data-review/unified-view')
    args = parser.parse_args()
    result = audit(args.output)
    print(json.dumps(result['sources'], indent=2))

#!/usr/bin/env python3
"""Full stored Gaia archive projections, without viewer LOD or sample weights.

Pins the database's explicit verified product list, rechecks hashes/units/IDs,
joins source/AP by exact int64 ID within native regions, and accumulates maps.
Only small count maps and provenance are written; native data are read-only.
Run with .venv/bin/python; requires requirements-analysis.txt.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import time

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
from astropy.coordinates import SkyCoord
from astropy import units as u

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ['source_id', 'ra', 'dec', 'ref_epoch', 'distance_gspphot',
          'classprob_dsc_combmod_star', 'parallax', 'parallax_error',
          'ruwe', 'unreliable_astrometry']
AP = ['source_id', 'distance_gspphot', 'distance_gspphot_lower',
      'distance_gspphot_upper', 'teff_gspphot', 'logg_gspphot']
SELECTIONS = ['all_model', 'matched_ordered_interval', 'formal_precision',
              'hot_candidates', 'hot_formal_precision', 'strict_astrometry']
VIEWS = {'face': (1, (-30., 30., -30., 30.), (600, 600)),
         'edge': (2, (-30., 30., -10., 10.), (600, 200)),
         'local': (1, (-14.2, -2.2, -6., 6.), (480, 480))}
SHELLS = np.array([0, .3, 1, 3, 5, 6, 8, 10, 16, 25, 50, 100, np.inf])


def now():
    return datetime.now(timezone.utc).isoformat()


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def save(path, value):
    pending = path.with_suffix(path.suffix + '.part')
    pending.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')
    pending.replace(path)


def guard(path):
    if shutil.disk_usage(path).free < 20 * 1024**3:
        raise OSError('Stopped diagnostic to preserve 20 GiB working reserve')


def array(table, name):
    return table[name].to_numpy(zero_copy_only=False)


def matched_indices(source_ids, ap_ids):
    """Both arrays must be strictly ascending unique int64 identities."""
    idx = np.searchsorted(ap_ids, source_ids)
    matched = idx < len(ap_ids)
    matched[matched] &= ap_ids[idx[matched]] == source_ids[matched]
    return np.flatnonzero(matched), idx[matched]


def bin_points(x, y, extent, shape):
    xlo, xhi, ylo, yhi = extent
    nx, ny = shape
    # Half-open bounds are explicit, including in the accompanying counters.
    keep = (x >= xlo) & (x < xhi) & (y >= ylo) & (y < yhi)
    ix = np.floor((x[keep] - xlo) * nx / (xhi - xlo)).astype(np.int64)
    iy = np.floor((y[keep] - ylo) * ny / (yhi - ylo)).astype(np.int64)
    return np.bincount(ix * ny + iy, minlength=nx*ny).reshape(nx, ny)


def read_group(proofs, columns):
    tables = []
    for info in sorted(proofs, key=lambda p: p['id_min']):
        path = Path(info['path'])
        assert path.stat().st_size == info['bytes']
        assert digest(path) == info['sha256'], f'Changed verified file: {path}'
        native = pq.ParquetFile(path)
        assert native.metadata.num_rows == info['rows']
        for field in columns:
            expected = ('deg' if field in ['ra', 'dec'] else
                        'pc' if field.startswith('distance_') else
                        'mas' if field in ['parallax', 'parallax_error'] else
                        'K' if field == 'teff_gspphot' else None)
            if expected:
                assert native.schema_arrow.field(field).metadata[b'unit'].decode() == expected
        table = native.read(columns=columns, use_threads=False)
        ids = array(table, 'source_id')
        assert ids.dtype == np.int64 and not table['source_id'].null_count
        assert len(ids) == info['rows'] and np.all(ids[1:] > ids[:-1])
        assert int(ids[0]) == info['id_min'] and int(ids[-1]) == info['id_max']
        tables.append(table)
    table = pa.concat_tables(tables)
    ids = array(table, 'source_id')
    assert np.all(ids[1:] > ids[:-1])
    return table


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, default=ROOT/'data/processed/star-database/catalogues.duckdb')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    guard(args.output)
    started = time.monotonic()
    with duckdb.connect(str(args.db), read_only=True) as db:
        dbmeta = dict(db.execute('SELECT key,value FROM build_metadata').fetchall())
        rows = db.execute("SELECT path,sha256,rows FROM products WHERE starts_with(product_id,'archive-') AND path IS NOT NULL").fetchall()
    groups = defaultdict(lambda: {'source': [], 'ap': []})
    pinned = []
    for path, sha, count in rows:
        info = json.loads(Path(path).with_suffix('.json').read_text())
        assert info['status'] == 'verified' and info['all_native_rows_retained']
        assert info['sha256'] == sha and info['rows'] == count
        assert info['entry']['url'].startswith('https://cdn.gea.esac.esa.int/Gaia/gdr4/')
        info['path'] = path
        groups[info['entry']['region']][info['entry']['product']].append(info)
        pinned.append(info)
    for product in ['source', 'ap']:
        ordered = sorted((p['id_min'], p['id_max']) for p in pinned if p['entry']['product'] == product)
        assert all(a[1] < b[0] for a, b in zip(ordered, ordered[1:])), 'Overlapping IDs'
    manifest = {'format': 'starmaps.full-gaia-feasibility-inputs.v1', 'pinned_utc': now(),
                'database': str(args.db.resolve()), 'database_metadata': dbmeta, 'files': pinned}
    save(args.output/'inputs.json', manifest)
    rotation = SkyCoord(x=[1, 0, 0]*u.pc, y=[0, 1, 0]*u.pc, z=[0, 0, 1]*u.pc,
                        representation_type='cartesian', frame='icrs').galactic.cartesian.xyz.to_value(u.pc)
    maps = {(s, v): np.zeros(shape, dtype=np.int64)
            for s in SELECTIONS for v, (_, _, shape) in VIEWS.items()}
    totals = Counter()
    metrics = {s: {'rows': 0, 'sun_within_5_kpc': 0, 'sun_within_2_kpc': 0,
                   'abs_z_below_1_kpc': 0, 'beyond_centre_x_positive': 0,
                   'centre_within_2_kpc': 0, 'sum_xyz': np.zeros(3),
                   'sum_xyz2': np.zeros(3), 'distance_shells': np.zeros(len(SHELLS)-1, dtype=np.int64)}
               for s in SELECTIONS}
    max_coordinate_error = 0.
    source_cells = np.zeros(192, dtype=np.int64)
    model_cells = np.zeros(192, dtype=np.int64)
    pairs = np.zeros((192, len(SHELLS)-1), dtype=np.int64)
    region_report = []
    for number, (region, products) in enumerate(sorted(groups.items()), 1):
        guard(args.output)
        if not products['source']:
            # Still recheck the complete pinned input set, including AP-only regions.
            read_group(products['ap'], AP)
            totals['ap_rows'] += sum(p['rows'] for p in products['ap'])
            totals['ap_only_rows'] += sum(p['rows'] for p in products['ap'])
            region_report.append({'region': region, 'source': 0, 'ap': sum(p['rows'] for p in products['ap']), 'matched': 0})
            continue
        src = read_group(products['source'], SOURCE)
        ids = array(src, 'source_id')
        totals['source_rows'] += len(src)
        source_cells += np.bincount(ids >> 55, minlength=192)
        ra, dec, d, star = [array(src, n) for n in ['ra', 'dec', 'distance_gspphot', 'classprob_dsc_combmod_star']]
        valid_direction = np.isfinite(ra) & (ra >= 0) & (ra < 360) & np.isfinite(dec) & (dec >= -90) & (dec <= 90)
        distance = np.isfinite(d) & (d > 0)
        stellar = np.isfinite(star) & (star >= .9)
        all_model = valid_direction & distance & stellar
        totals['source_anyclass_finite_positive_model_distance'] += int((distance & valid_direction).sum())
        totals['source_stellar_candidates'] += int(stellar.sum())
        good = np.flatnonzero(all_model)
        assert np.all(array(src, 'ref_epoch')[good] == 2017.5)
        # Construct unit vectors from native ICRS, then independent Astropy rotation.
        a, b = np.deg2rad(ra[good]), np.deg2rad(dec[good])
        dist = d[good].astype(np.float64) / 1000
        unit = np.array([np.cos(b)*np.cos(a), np.cos(b)*np.sin(a), np.sin(b)])
        xyz = (rotation @ unit) * dist
        xyz[0] -= 8.2
        if len(good):
            chosen = np.linspace(0, len(good)-1, min(8, len(good)), dtype=int)
            ref = SkyCoord(ra=ra[good[chosen]]*u.deg, dec=dec[good[chosen]]*u.deg,
                           distance=dist[chosen]*u.kpc).galactic.cartesian.xyz.to_value(u.kpc)
            ref[0] -= 8.2
            error = float(np.max(np.abs(xyz[:, chosen] - ref)))
            assert error < 1e-10
            max_coordinate_error = max(max_coordinate_error, error)
        masks = {s: np.zeros(len(good), dtype=bool) for s in SELECTIONS}
        masks['all_model'][:] = True
        matched_count = 0
        if products['ap']:
            ap = read_group(products['ap'], AP)
            ai = array(ap, 'source_id')
            totals['ap_rows'] += len(ap)
            si, aj = matched_indices(ids, ai)
            matched_count = len(si)
            totals['joined_rows'] += matched_count
            totals['ap_only_rows'] += len(ap) - matched_count
            # Exact IDs, not row alignment or an angular crossmatch.
            mi, mj = matched_indices(ids[good], ai)
            native = array(ap, 'distance_gspphot')[mj]
            np.testing.assert_array_equal(native, d[good[mi]])
            lo, hi = [array(ap, n)[mj] for n in ['distance_gspphot_lower', 'distance_gspphot_upper']]
            ordered = np.isfinite(lo) & np.isfinite(hi) & (lo > 0) & (lo <= native) & (native <= hi)
            masks['matched_ordered_interval'][mi] = ordered
            par, err = [array(src, n)[good[mi]] for n in ['parallax', 'parallax_error']]
            snr = np.divide(par, err, out=np.full(len(par), np.nan), where=np.isfinite(err) & (err > 0))
            relative = (hi.astype(np.float64)-lo)/(2*native.astype(np.float64))
            formal = ordered & np.isfinite(relative) & (relative <= .2) & np.isfinite(snr) & (snr >= 10)
            masks['formal_precision'][mi] = formal
            teff, gravity = [array(ap, n)[mj] for n in ['teff_gspphot', 'logg_gspphot']]
            hot = ordered & np.isfinite(teff) & (teff >= 10000) & np.isfinite(gravity) & (gravity >= 3.5)
            masks['hot_candidates'][mi] = hot
            masks['hot_formal_precision'][mi] = hot & formal
            ruwe = array(src, 'ruwe')[good[mi]]
            known_reliable = pc.fill_null(pc.equal(src['unreliable_astrometry'], False), False).to_numpy()[good[mi]]
            masks['strict_astrometry'][mi] = formal & known_reliable & np.isfinite(ruwe) & (ruwe <= 1.4)
            del ap
        region_report.append({'region': region, 'source': len(src),
                              'ap': sum(p['rows'] for p in products['ap']), 'matched': matched_count})
        model_cells += np.bincount(ids[good] >> 55, minlength=192)
        shell = np.searchsorted(SHELLS, dist, side='right')-1
        pairs += np.bincount((ids[good] >> 55)*(len(SHELLS)-1)+shell,
                             minlength=pairs.size).reshape(pairs.shape)
        for selection, mask in masks.items():
            pos, dd = xyz[:, mask], dist[mask]
            m = metrics[selection]
            m['rows'] += len(dd)
            m['sun_within_5_kpc'] += int((dd < 5).sum())
            m['sun_within_2_kpc'] += int((dd < 2).sum())
            m['abs_z_below_1_kpc'] += int((np.abs(pos[2]) < 1).sum())
            m['beyond_centre_x_positive'] += int((pos[0] > 0).sum())
            m['centre_within_2_kpc'] += int((np.linalg.norm(pos, axis=0) < 2).sum())
            m['sum_xyz'] += pos.sum(axis=1)
            m['sum_xyz2'] += (pos*pos).sum(axis=1)
            m['distance_shells'] += np.histogram(dd, SHELLS)[0]
            for view, (axis, extent, shape) in VIEWS.items():
                maps[selection, view] += bin_points(pos[0], pos[axis], extent, shape)
        if number % 25 == 0 or number == len(groups):
            progress = {'utc': now(), 'regions_done': number, 'regions': len(groups),
                        'counts': dict(totals), 'all_model_rows': metrics['all_model']['rows'],
                        'elapsed_seconds': round(time.monotonic()-started, 1)}
            save(args.output/'progress.json', progress)
            print(json.dumps(progress), flush=True)
        del src
    for s, m in metrics.items():
        n = m['rows']
        assert int(m['distance_shells'].sum()) == n
        if n:
            centre = m['sum_xyz']/n
            var = m['sum_xyz2']/n-centre**2
            m['centroid_kpc'] = centre.tolist()
            m['vertical_to_inplane_rms_ratio'] = float(np.sqrt(var[2]/var[:2].mean()))
            for key in ['sun_within_5_kpc', 'sun_within_2_kpc', 'abs_z_below_1_kpc',
                        'beyond_centre_x_positive', 'centre_within_2_kpc']:
                m['fraction_'+key] = m[key]/n
        m.pop('sum_xyz'); m.pop('sum_xyz2')
        m['distance_shells'] = m['distance_shells'].tolist()
        m['map_count_in_bounds'] = {v: int(maps[s, v].sum()) for v in VIEWS}
    expected = Counter()
    for p in pinned:
        expected[p['entry']['product']+'_rows'] += p['rows']
    assert all(totals[k] == v for k, v in expected.items())
    assert totals['ap_only_rows'] + totals['joined_rows'] == totals['ap_rows']
    assert int(source_cells.sum()) == totals['source_rows']
    assert int(pairs.sum()) == metrics['all_model']['rows'] == int(model_cells.sum())
    report = {'format': 'starmaps.full-gaia-feasibility.v1', 'status': 'complete',
              'completed_utc': now(), 'pinned_utc': manifest['pinned_utc'],
              'input_manifest_sha256': digest(args.output/'inputs.json'),
              'counts': dict(totals), 'metrics': metrics, 'regions': region_report,
              'source_sky_cells': source_cells.tolist(), 'model_sky_cells': model_cells.tolist(),
              'shell_edges_kpc': [None if np.isinf(v) else float(v) for v in SHELLS],
              'sky_cell_distance_counts': pairs.tolist(),
              'max_independent_coordinate_error_kpc': max_coordinate_error,
              'elapsed_seconds': time.monotonic()-started,
              'method': 'Every qualifying pinned archive row contributes once. No LOD, rank cap, expansion weights, smoothing, extinction correction, new distances or synthetic stars. Half-open map bounds; out-of-bounds counts reported.',
              'selections': {
                  'all_model': 'Finite native ICRS and positive native source GSP-Phot distance; native stellar probability >=0.9. No AP/interval requirement.',
                  'matched_ordered_interval': 'all_model plus exact AP ID match and finite positive ordered distance lower <= value <= upper; same native distance.',
                  'formal_precision': 'matched_ordered_interval plus (upper-lower)/(2*distance)<=0.2 and native parallax/parallax_error>=10. Precision proxy, not accuracy certification.',
                  'hot_candidates': 'matched_ordered_interval plus native GSP-Phot Teff>=10000 K and logg>=3.5. Exploratory hot high-gravity candidates, not a validated OB catalogue or measured ages.',
                  'hot_formal_precision': 'hot_candidates AND formal_precision.',
                  'strict_astrometry': 'formal_precision plus non-null unreliable_astrometry=false and finite RUWE<=1.4.'},
              'distance_warning': 'Native GSP-Phot is model-inferred, not direct parallax distance. Official DR4 docs warn intervals are underestimated. Unknown distances remain excluded. No coordinate accuracy implied by formal selection.'}
    save(args.output/'report.json', report)
    np.savez_compressed(args.output/'count-maps.npz', **{s+'__'+v: a for (s, v), a in maps.items()})
    plot(maps, report, args.output)
    print(json.dumps({'status': 'complete', 'counts': dict(totals),
                      'selection_counts': {s: m['rows'] for s, m in metrics.items()},
                      'elapsed_seconds': report['elapsed_seconds']}), flush=True)


def plot(maps, report, output):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.colors import LogNorm
    panels = [('all_model', 'All model-distance star candidates'),
              ('formal_precision', 'Formal interval <=20% + parallax S/N >=10'),
              ('hot_candidates', 'Exploratory hot high-gravity candidates'),
              ('hot_formal_precision', 'Hot candidates + formal precision cuts')]
    for views, filename, size in [(['face', 'edge'], 'full-archive-face-edge.png', (19, 9)),
                                  (['local'], 'local-hot-star-check.png', (19, 5))]:
        fig, axes = plt.subplots(len(views), len(panels), figsize=size, squeeze=False, constrained_layout=True)
        for row, view in enumerate(views):
            axis, extent, shape = VIEWS[view]
            for col, (selection, label) in enumerate(panels):
                ax = axes[row, col]
                image = maps[selection, view].T
                art = ax.imshow(np.ma.masked_less_equal(image, 0), origin='lower', extent=extent,
                                interpolation='nearest', cmap='magma',
                                norm=LogNorm(vmin=1, vmax=max(2, image.max())), aspect='equal')
                ax.set_facecolor('#060a0e')
                ax.scatter([-8.2], [0], color='#4fe7ed', edgecolor='black', linewidth=.5, s=60, marker='*', label='Sun')
                ax.scatter([0], [0], color='#43caff', s=55, marker='+', label='Centre guide')
                ax.set(xlabel='Galactic x (kpc)', ylabel='Galactic '+('z' if axis == 2 else 'y')+' (kpc)',
                       title=label+'\n'+f"{report['metrics'][selection]['rows']:,} records; {int(image.sum()):,} in frame")
                fig.colorbar(art, ax=ax, shrink=.65, label='actual records / pixel')
                if row == 0 and col == 0:
                    ax.legend(loc='upper left', fontsize=7)
        fig.suptitle(f"Full pinned verified Gaia archive: {report['counts']['source_rows']:,} source rows inspected · no display thinning")
        fig.supxlabel('Native model distances; no smoothing or survey correction. Hot subset is exploratory, not confirmed OB stars. '
                      'Dark regions can reflect selection/coverage, not empty space.', fontsize=9)
        fig.savefig(output/filename, dpi=150)
        plt.close(fig)


if __name__ == '__main__':
    main()

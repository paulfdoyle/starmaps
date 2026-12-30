#!/usr/bin/env python3
"""Apply the Galaxy posterior to all retained Gaia rows and rasterise every point.

No source sampling, spatial LOD, population weights or invented no-distance
positions. Outputs are resumable per-native-file float64 distances and exact
integer star-colour point buffers. Native source data remain read-only.
"""
import argparse
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
import gc
import hashlib
import fcntl
import json
from pathlib import Path
import shutil
import time

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
from numba import njit, prange

from gaia_diagnostic_io import digest, guard, now, save
from starmaps.gaia_light import edsd_mode
from starmaps.galaxy_distance import DEFAULT_PRIOR, distance_posterior, source_quantiles
from starmaps.galaxy_distance_stream import posterior_draws
from starmaps.star_colours import PALETTE, BP_RP_BOUNDARIES

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT/'datasets/gaia-light-diagnostics/full-galaxy-prior-render'
FIELDS = ['source_id', 'ra', 'dec', 'parallax', 'parallax_error', 'distance_gspphot',
          'classprob_dsc_combmod_star', 'unreliable_astrometry', 'ruwe',
          'phot_bp_mean_mag', 'phot_rp_mean_mag']
METHODS = ['original', 'fixed_hybrid_stars', 'galaxy_stars', 'galaxy_all_sources']
LABELS = ['Original Gaia catalogue selection', 'Previous hybrid · fixed 5 kpc prior / mode',
          'Galaxy model · full stellar selection', 'Galaxy model · all positioned sources']
EXPECTED = 2000033276
WIDTH, HEIGHT = 2048, 1536
EXTENT = (-30., 30., -22.5, 22.5)
ROTATION = np.array([[-.054875657712591654, -.8734370519556157, -.48383507361671546],
                     [.49410943719272676, -.44482972122329517, .7469821839866674],
                     [-.8676661375596576, -.19807633727300053, .4559838136873017]])


def directions(ra, dec):
    r, d = np.deg2rad(ra), np.deg2rad(dec)
    return ROTATION@np.array([np.cos(d)*np.cos(r), np.cos(d)*np.sin(r), np.sin(d)])


@njit(cache=True, parallel=True)
def project_every_point(buffers, dirs, native, baseline, revised, stars, colour):
    n = len(native)
    counts = np.zeros((8, 2), dtype=np.int64)
    for channel in prange(8):
        method, axis = channel//2, 1+channel%2
        frame = buffers[method, channel%2]
        for i in range(n):
            if method<3 and not stars[i]:
                continue
            dist = native[i] if method==0 else (baseline[i] if method==1 else revised[i])
            if not math_is_positive_finite(dist):
                continue
            x = dirs[0, i]*dist-8.2
            y = dirs[axis, i]*dist
            if EXTENT[0]<=x<EXTENT[1] and EXTENT[2]<=y<EXTENT[3]:
                ix = int((x-EXTENT[0])*WIDTH/(EXTENT[1]-EXTENT[0]))
                iy = int((y-EXTENT[2])*HEIGHT/(EXTENT[3]-EXTENT[2]))
                frame[colour[i], iy, ix] += 1
                counts[channel, 0] += 1
            else:
                counts[channel, 1] += 1
    return counts


@njit(cache=True)
def math_is_positive_finite(value):
    return np.isfinite(value) and value>0


def metric(distance, selection):
    d = distance[selection]
    d = d[np.isfinite(d)&(d>0)]
    return {'rows': len(d), 'within_5_kpc': int((d<5).sum()),
            'within_9_5_to_10_5_kpc': int(((d>=9.5)&(d<10.5)).sum()),
            'within_2_kpc': int((d<2).sum())}


def pin_inputs(output, max_files):
    cache = ROOT/'data/processed/candidates/galaxy-preview/archive-centre-v2'
    pointer = json.loads((cache/'latest.json').read_text())
    snapshot = cache/pointer['snapshot']
    assert digest(snapshot)==pointer['sha256']
    state = json.loads(snapshot.read_text())['state']
    assert not state['summary']['incomplete_footprint']
    proofs = sorted([info for group in state['evidence'].values() for info in group
                     if info['entry']['product']=='source'], key=lambda p:p['id_min'])
    assert sum(p['rows'] for p in proofs)==EXPECTED
    assert all(a['id_max']<b['id_min'] for a,b in zip(proofs, proofs[1:]))
    if max_files:
        proofs = proofs[:max_files]
    paths = {p.name:p for p in (ROOT/'data/raw/candidates/gaia-archive-v1').glob('worker-*/retained/source*.parquet')}
    for info in proofs:
        info['path'] = str(paths[info['file']].resolve())
        info['verified_stat'] = state['verified_files'][info['entry']['url']]
    fingerprint = {'format': 'starmaps.full-gaia-galaxy-posterior.v1',
                   'source_generation_sha256': pointer['sha256'],
                   'reference_model_sha256': digest(ROOT/'src/starmaps/galaxy_distance.py'),
                   'streaming_model_sha256': digest(ROOT/'src/starmaps/galaxy_distance_stream.py'),
                   'model': DEFAULT_PRIOR.parameters(), 'seed': 20261227, 'tolerance': 2e-6,
                   'expected_all_source_rows': EXPECTED, 'test_subset': bool(max_files),
                   'selected_source_files': len(proofs), 'projection': [WIDTH, HEIGHT, *EXTENT]}
    input_path = output/'inputs.json'
    if input_path.exists():
        previous = json.loads(input_path.read_text())
        assert previous['fingerprint']==fingerprint, 'Different model/input generation; choose a fresh output directory'
    else:
        save(input_path, {'fingerprint': fingerprint, 'files': proofs, 'created_utc': now()})
        shutil.copy2(snapshot, output/'importer-generation.json')
    return proofs, fingerprint


def validate_fast_sampler(output):
    base = ROOT/'datasets/gaia-light-diagnostics/galaxy-prior'
    verification = json.loads((base/'verification.json').read_text())
    assert digest(base/'star-points.npz')==verification['point_buffers_sha256']
    assert verification['fingerprint']['parameters']==DEFAULT_PRIOR.parameters()
    a = np.load(base/'star-points.npz')
    infer = a['distance_evidence_code']!=1
    p, e, dirs = a['parallax_mas'][infer], a['parallax_error_mas'][infer], a['direction'][:, infer]
    u = source_quantiles(a['source_ids'][infer])
    started = time.monotonic()
    draw, status, evaluations, boundary = posterior_draws(p, e, dirs, u)
    assert np.all(status==0)
    error = abs(draw-a['galaxy_inferred_draw'])/a['galaxy_inferred_draw']
    assert error.max()<.002 and np.quantile(error, .99)<.0003
    result = {'status': 'passed', 'actual_sources_checked': len(p),
              'same_source_ids_and_quantiles': True,
              'maximum_fractional_distance_error': float(error.max()),
              'p99_fractional_distance_error': float(np.quantile(error, .99)),
              'maximum_boundary_probability': float(boundary.max()),
              'reference_source_sha256': verification['point_buffers_sha256'],
              'elapsed_seconds': time.monotonic()-started}
    save(output/'sampler-validation.json', result)
    print('Sampler validation: '+json.dumps(result), flush=True)


def load_file(info, output):
    path = Path(info['path'])
    stat = path.stat()
    assert stat.st_size==info['bytes']==info['verified_stat']['bytes']
    unchanged = stat.st_mtime_ns==info['verified_stat']['modified_ns']
    if not unchanged:
        assert digest(path)==info['sha256']
    native = pq.ParquetFile(path)
    assert native.metadata.num_rows==info['rows'] and native.metadata.num_columns==37
    for field, unit in [('ra', 'deg'), ('dec', 'deg'), ('parallax', 'mas'),
                        ('parallax_error', 'mas'), ('distance_gspphot', 'pc')]:
        assert native.schema_arrow.field(field).metadata[b'unit'].decode()==unit
    table = native.read(columns=FIELDS, use_threads=False)
    receipt = output/'distances'/(path.stem+'.json')
    cached = None
    if receipt.exists():
        evidence = json.loads(receipt.read_text())
        payload = (output/evidence['distance_file']).read_bytes()
        assert len(payload)==8*info['rows']
        assert hashlib.sha256(payload).hexdigest()==evidence['distance_sha256']
        cached = evidence, payload
    return table, unchanged, cached


def prefetch_files(proofs, output, start, workers=12):
    """Bound input memory to a few files; numerical integration stays serial."""
    iterator = iter(enumerate(proofs[start:], start+1))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending = deque()
        for _ in range(workers):
            try:
                index, info = next(iterator)
            except StopIteration:
                break
            pending.append((index, info, pool.submit(load_file, info, output)))
        while pending:
            index, info, future = pending.popleft()
            data = future.result()
            try:
                next_index, next_info = next(iterator)
                pending.append((next_index, next_info, pool.submit(load_file, next_info, output)))
            except StopIteration:
                pass
            yield index, info, data


def _process_loaded_file(info, output, loaded=None):
    table, unchanged, cached = load_file(info, output) if loaded is None else loaded
    path = Path(info['path'])
    ids = table['source_id'].to_numpy()
    assert ids.dtype==np.int64 and len(ids)==info['rows'] and np.all(ids[1:]>ids[:-1])
    assert int(ids[0])==info['id_min'] and int(ids[-1])==info['id_max']
    a = {field:table[field].to_numpy(zero_copy_only=False).astype(float)
         for field in FIELDS if field not in ['source_id', 'unreliable_astrometry']}
    good = np.isfinite(a['ra'])&np.isfinite(a['dec'])&(a['ra']>=0)&(a['ra']<360)&(abs(a['dec'])<=90)
    assert good.all(), 'Invalid direction must be explicitly held before projection'
    dirs = directions(a['ra'], a['dec'])
    p, e = a['parallax'], a['parallax_error']
    usable = np.isfinite(p)&np.isfinite(e)&(e>0)
    snr = np.divide(p, e, out=np.full(len(p), -np.inf), where=usable)
    clear = pc.fill_null(pc.equal(table['unreliable_astrometry'], False), False).to_numpy()
    strong = usable&(snr>=10)&clear&np.isfinite(a['ruwe'])&(a['ruwe']>0)&(a['ruwe']<=1.4)
    nd = a['distance_gspphot']/1000.
    native_valid = np.isfinite(nd)&(nd>0)
    nd[~native_valid] = np.nan
    preferred = native_valid&~strong
    infer = usable&~preferred
    unplaced = ~usable&~native_valid
    stars = np.isfinite(a['classprob_dsc_combmod_star'])&(a['classprob_dsc_combmod_star']>=.9)
    assert np.all(preferred|infer|unplaced)
    baseline = np.full(len(ids), np.nan)
    baseline[preferred] = nd[preferred]
    baseline[infer] = edsd_mode(p[infer], e[infer], 5.)
    relative = Path('distances')/(path.stem+'.f64')
    logical = output/relative
    stored = logical
    receipt = logical.with_suffix('.json')
    if not receipt.exists() and (output/'storage.json').exists():
        storage = json.loads((output/'storage.json').read_text())
        if storage.get('mode')=='sharded-external':
            stored = Path(storage['root'])/path.stem[7:9]/logical.name
            stored.parent.mkdir(parents=True, exist_ok=True)
    check_error = 0.
    ref_rows = retried = 0
    maximum_domain = 240.
    if cached is not None:
        evidence, payload = cached
        assert evidence['input_sha256']==info['sha256'] and evidence['source_rows']==len(ids)
        revised = np.frombuffer(payload, dtype='<f8').copy()
        check_error = evidence['reference_max_fractional_error']
        ref_rows = evidence['reference_rows_checked']
        retried = evidence['numerical_reference_retries']
        maximum_domain = evidence.get('maximum_integration_domain_kpc', 240.)
    else:
        revised = np.full(len(ids), np.nan)
        revised[preferred] = nd[preferred]
        if infer.any():
            u = source_quantiles(ids[infer])
            distance, status, evaluations, boundary = posterior_draws(p[infer], e[infer], dirs[:, infer], u)
            failed = status!=0
            retried = int(failed.sum())
            for extended in [960., 3840., 15360., 61440.]:
                if not failed.any():
                    break
                maximum_domain = extended
                retry, codes, _, _ = posterior_draws(p[infer][failed], e[infer][failed],
                    dirs[:, infer][:, failed], u[failed], maximum_kpc=extended)
                distance[failed], status[failed] = retry, codes
                failed = status!=0
            if failed.any():
                # Never turn an integration failure into a silently omitted or
                # boundary-clamped source. Retry using the reference quadrature.
                distance[failed] = distance_posterior(p[infer][failed], e[infer][failed],
                    dirs[:, infer][:, failed], u[failed], resolution=2, maximum_kpc=maximum_domain)['draw']
            assert np.all(np.isfinite(distance)&(distance>0))
            revised[infer] = distance
            chosen = np.unique(np.linspace(0, len(distance)-1, min(16, len(distance)), dtype=int))
            ref = distance_posterior(p[infer][chosen], e[infer][chosen], dirs[:, infer][:, chosen],
                                     u[chosen], resolution=2, maximum_kpc=maximum_domain)['draw']
            error = abs(distance[chosen]-ref)/ref
            check_error = float(error.max())
            ref_rows = len(chosen)
            assert check_error<.005, f'Reference mismatch {path.name}: {check_error}'
        pending = stored.with_suffix('.part')
        revised.astype('<f8').tofile(pending)
        pending.replace(stored)
        if stored!=logical:
            link = logical.with_suffix('.link-part')
            link.unlink(missing_ok=True)
            link.symlink_to(stored)
            link.replace(logical)
        save(receipt, {'input_sha256': info['sha256'], 'source_file': info['file'],
                       'source_rows': len(ids), 'source_id_min': int(ids[0]), 'source_id_max': int(ids[-1]),
                       'distance_file': str(relative), 'distance_sha256': digest(stored),
                       'units': 'kpc', 'row_order': 'Exact matching native source-file order; source IDs remain in the pinned native file.',
                       'unplaced_nan_rows': int(unplaced.sum()),
                       'reference_rows_checked': ref_rows, 'reference_max_fractional_error': check_error,
                       'numerical_reference_retries': retried, 'maximum_integration_domain_kpc': maximum_domain})
    np.testing.assert_array_equal(np.isfinite(revised), ~unplaced)
    np.testing.assert_array_equal(revised[preferred], nd[preferred])
    colour = a['phot_bp_mean_mag']-a['phot_rp_mean_mag']
    bins = np.searchsorted(BP_RP_BOUNDARIES, colour, side='right').astype(np.uint8)
    bins[~np.isfinite(colour)|(colour < -1)|(colour > 5)] = 2
    totals = Counter(source_rows=len(ids), source_files=1, unchanged_previously_hashed_files=int(unchanged),
                     usable_parallax=int(usable.sum()), native_distance_fallback=int((~usable&native_valid).sum()),
                     unplaced_no_distance=int(unplaced.sum()), stellar_probability_ge_09=int(stars.sum()),
                     stellar_unplaced=int((stars&unplaced).sum()),
                     preferred_native=int(preferred.sum()), strong_parallax=int(strong.sum()),
                     other_parallax=int((infer&~strong).sum()), inferred_rows=int(infer.sum()),
                     reference_rows_checked=ref_rows, numerical_reference_retries=retried)
    counts = [metric(nd, stars), metric(baseline, stars), metric(revised, stars),
              metric(revised, np.ones(len(ids), dtype=bool))]
    return dirs, nd, baseline, revised, stars, bins, totals, counts, check_error


def process_file(info, output, loaded=None):
    loaded = load_file(info, output) if loaded is None else loaded
    if loaded[2] is not None:
        return _process_loaded_file(info, output, loaded)
    stem = Path(info['file']).stem
    receipt = output/'distances'/(stem+'.json')
    with (output/'distances'/(stem+'.fit.lock')).open('a+b') as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        if receipt.exists():
            evidence = json.loads(receipt.read_text())
            payload = (output/evidence['distance_file']).read_bytes()
            assert hashlib.sha256(payload).hexdigest()==evidence['distance_sha256']
            loaded = (loaded[0], loaded[1], (evidence, payload))
        return _process_loaded_file(info, output, loaded)


def verify_buffers(output, report):
    maps = np.load(output/'point-colour-counts.npy', mmap_mode='r')
    assert maps.shape==(4, 2, 7, HEIGHT, WIDTH) and maps.dtype==np.uint32
    for method, name in enumerate(METHODS):
        for axis, view in enumerate(['face', 'edge']):
            inside = int(maps[method, axis].sum(dtype=np.uint64))
            recorded = report['frames'][name+'_'+view]
            assert inside==recorded['inside']
            assert inside+recorded['outside']==report['metrics'][name]['rows']
    assert report['counts']['source_rows']==sum(p['source_rows'] for p in report['distance_files'])
    assert report['counts']['source_rows']==report['counts']['preferred_native']+report['counts']['inferred_rows']+report['counts']['unplaced_no_distance']
    if not report['test_subset']:
        assert report['counts']['source_rows']==EXPECTED
        assert report['counts']['source_files']==2813
        assert report['counts']['stellar_probability_ge_09']==1633296910
        assert report['counts']['unplaced_no_distance']==143753786
        assert report['metrics']['original']['rows']==975641818
        assert report['metrics']['galaxy_all_sources']['rows']==EXPECTED-143753786
    assert report['metrics']['fixed_hybrid_stars']['rows']==report['metrics']['galaxy_stars']['rows']
    return {'status': 'passed', 'no_source_sampling': True, 'every_positioned_source_rasterised_once_per_view': True,
            'source_routes_reconcile_exactly': True, 'matched_stellar_ids_same_membership': True,
            'integer_colour_buffer_sums_match_inside_counts': True,
            'buffer_sha256': digest(output/'point-colour-counts.npy'),
            'distance_files': len(report['distance_files']),
            'native_inputs_modified': False, 'test_subset': report['test_subset']}


def checkpoint(output, maps, index, fingerprint, totals, metrics, inside_outside, max_error, elapsed):
    """Seal a projection checkpoint, keeping the previous one until it verifies."""
    stem = f'projection-checkpoint-{index:04d}'
    pending = output/(stem+'.part.npy')
    destination = output/(stem+'.npy')
    maps.flush()
    np.save(pending, maps)
    pending.replace(destination)
    save(output/(stem+'.json'), {'fingerprint': fingerprint, 'completed_files': index,
        'file': destination.name, 'sha256': digest(destination), 'counts': dict(totals),
        'metrics': {k:dict(v) for k,v in metrics.items()},
        'inside_outside': inside_outside.tolist(), 'max_error': max_error, 'elapsed_seconds': elapsed})
    for previous in output.glob('projection-checkpoint-*.json'):
        if previous.name!=stem+'.json':
            old = json.loads(previous.read_text())
            (output/old['file']).unlink(missing_ok=True)
            previous.unlink()


def render(output, report):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from PIL import Image
    maps = np.load(output/'point-colour-counts.npy', mmap_mode='r')
    palette = np.asarray(PALETTE, dtype=float)/255.
    images = {}
    background = np.array([6, 10, 14])/255.
    white = 25000.*(4096/WIDTH)**2
    for axis, view in enumerate(['face', 'edge']):
        buffers = []
        for method, name in enumerate(METHODS):
            total = maps[method, axis].sum(axis=0, dtype=np.uint64)
            rgb = np.zeros((HEIGHT, WIDTH, 3), dtype=np.float64)
            for colour in range(7):
                for channel in range(3):
                    rgb[:, :, channel] += maps[method, axis, colour]*palette[colour, channel]
            rgb /= np.maximum(total, 1)[:, :, None]
            intensity = np.clip(np.log1p(total)/np.log1p(white), 0, 1)**(1/2.2)
            rgb = rgb*intensity[:, :, None] + background*(1-intensity[:, :, None])
            rgb = np.clip(rgb, 0, 1)
            path = output/(name+'-'+view+'-points.png')
            Image.fromarray((rgb[::-1]*255+.5).astype(np.uint8)).save(path)
            images[path.name] = digest(path)
            buffers.append((rgb*255+.5).astype(np.uint8))
        for prefix, first, second in [('original-vs-galaxy-model-full', 0, 2),
                                      ('original-vs-all-source-galaxy-model-full', 0, 3),
                                      ('fixed-vs-galaxy-model-full', 1, 2),
                                      ('stellar-vs-all-sources-full', 2, 3)]:
            fig, axes = plt.subplots(1, 2, figsize=(24.2, 11.7), dpi=180, facecolor='#060a0e')
            fig.subplots_adjust(left=.01, right=.99, top=.88, bottom=.12, wspace=.02)
            for ax, method in zip(axes, [first, second]):
                ax.imshow(buffers[method], origin='lower', extent=EXTENT, interpolation='nearest')
                ax.set_axis_off()
                for x, label in [(-8.2, 'Sun'), (0., 'GC guide')]:
                    ax.scatter([x], [0], s=30, facecolors='none', edgecolors='#a7edff', linewidths=1)
                    ax.annotate(label, (x, 0), xytext=(5, 8), textcoords='offset points', color='#c4f6ff', fontsize=10)
                metric = report['metrics'][METHODS[method]]
                frame = report['frames'][METHODS[method]+'_'+view]
                ax.set_title(LABELS[method]+'\n'+f"{metric['rows']:,} positioned · {100*metric['within_5_kpc']/metric['rows']:.2f}% within 5 kpc of Sol"
                             +'\n'+f"{frame['inside']:,} in image · {frame['outside']:,} outside camera",
                             color='white', fontsize=13, pad=12)
            subtitle = ('Exact same stellar source IDs; only parallax-based distances change' if first==1
                        else ('Stellar and all-source selections differ; every positioned source contributes' if first==2
                              else 'Original and expanded selections differ; every eligible source contributes'))
            fig.text(.5, .065, subtitle+' | 60 kpc wide | no thinning or population expansion weights',
                     color='#becdd4', ha='center', fontsize=11)
            fig.text(.5, .035, 'Native BP–RP star colours; shared logarithmic exposure for overlapping point glyphs | posterior draws are possible placements',
                     color='#becdd4', ha='center', fontsize=10)
            if report['test_subset']:
                fig.text(.5, .01, 'TEST SUBSET — not the full catalogue', color='orange', ha='center', fontsize=12)
            # Keep each native point-buffer pixel represented in the saved
            # comparison: nearest-neighbour downsizing would omit faint pixels.
            fig.canvas.draw()
            assert all(ax.bbox.width>=WIDTH and ax.bbox.height>=HEIGHT for ax in axes)
            path = output/(prefix+'-'+view+'.png')
            fig.savefig(path, dpi=180, facecolor=fig.get_facecolor())
            plt.close(fig)
            images[path.name] = digest(path)
    save(output/'images.json', {'rendered_utc': now(), 'images_sha256': images,
                               'common_exposure_white_points_per_pixel': white,
                               'point_buffer_pixel_size_pc': 60000/WIDTH,
                               'comparison_preserves_native_point_pixel_resolution': True,
                               'no_spatial_smoothing': True,
                               'colour': 'Observed BP–RP palette, not a density colour map. Intensity is overlapping equal-brightness glyphs, not calibrated flux.'})


def main(args):
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    if args.render_only:
        report = json.loads((output/'manifest.json').read_text())
        assert report['status']=='complete'
        assert digest(output/'point-colour-counts.npy')==json.loads((output/'verification.json').read_text())['buffer_sha256']
        render(output, report)
        return
    guard(output)
    if shutil.disk_usage(output).free < (20+19)*2**30:
        raise OSError('Need space for full distance cache and the existing 20 GiB working reserve')
    (output/'distances').mkdir(exist_ok=True)
    proofs, fingerprint = pin_inputs(output, args.max_files)
    validate_fast_sampler(output)
    work_path = output/'point-colour-counts.work.npy'
    maps = np.lib.format.open_memmap(work_path, mode='w+', dtype=np.uint32,
                                    shape=(4, 2, 7, HEIGHT, WIDTH))
    totals = Counter()
    metrics = {name:Counter() for name in METHODS}
    inside_outside = np.zeros((8, 2), dtype=np.int64)
    max_error = 0.
    initial_files = 0
    previous_elapsed = 0.
    for candidate in sorted(output.glob('projection-checkpoint-*.json'), reverse=True):
        saved = json.loads(candidate.read_text())
        if saved['fingerprint']==fingerprint and digest(output/saved['file'])==saved['sha256']:
            np.copyto(maps, np.load(output/saved['file'], mmap_mode='r'))
            totals = Counter(saved['counts'])
            metrics = {k:Counter(v) for k,v in saved['metrics'].items()}
            inside_outside = np.asarray(saved['inside_outside'], dtype=np.int64)
            initial_files = saved['completed_files']
            max_error = saved['max_error']
            previous_elapsed = saved['elapsed_seconds']
            print(f'Resuming verified projection checkpoint at {initial_files} files', flush=True)
            break
    cached_at_start = len(list((output/'distances').glob('source-*.json')))
    external_storage = None
    if (output/'storage.json').exists():
        storage = json.loads((output/'storage.json').read_text())
        if storage.get('mode')=='sharded-external':
            external_storage = Path(storage['root'])
    print(f'{cached_at_start} verified distance files available to reuse; prior fits will not be repeated', flush=True)
    started = time.monotonic()
    for index, info, loaded in prefetch_files(proofs, output, initial_files):
        guard(output)
        guard(output/'distances')
        if external_storage is not None:
            guard(external_storage)
        try:
            dirs, native, baseline, revised, stars, colours, counts, local, error = process_file(info, output, loaded)
            inside_outside += project_every_point(maps, dirs, native, baseline, revised, stars, colours)
        except Exception as exc:
            save(output/'error.json', {'file': info['file'], 'index': index, 'error': str(exc),
                                       'completed_files_this_pass': index-1, 'checked_utc': now()})
            raise
        totals += counts
        for name, value in zip(METHODS, local):
            metrics[name] += Counter(value)
        max_error = max(max_error, error)
        if index%5==0 or index==len(proofs) or index==1:
            elapsed = time.monotonic()-started
            progress = {'phase': 'full_catalogue_scan', 'files': index, 'total_files': len(proofs),
                        'counts': dict(totals), 'metrics': {k:dict(v) for k,v in metrics.items()},
                        'elapsed_seconds': previous_elapsed+elapsed,
                        'estimated_remaining_seconds': elapsed*(len(proofs)-index)/(index-initial_files),
                        'distance_files_available_at_start': cached_at_start,
                        'max_fractional_reference_error': max_error, 'test_subset': bool(args.max_files),
                        'updated_utc': now()}
            save(output/'progress.json', progress)
            print(f"{index}/{len(proofs)} files · {totals['source_rows']:,} rows · {elapsed:.1f}s · ETA {progress['estimated_remaining_seconds']/60:.1f}min", flush=True)
        if index%10==0:
            gc.collect()
            pa.default_memory_pool().release_unused()
        if index%100==0 or index==len(proofs):
            checkpoint(output, maps, index, fingerprint, totals, metrics, inside_outside,
                       max_error, previous_elapsed+time.monotonic()-started)
    # Persist exact count buffers, with no floating point or lossy compression.
    maps.flush()
    del maps
    work_path.replace(output/'point-colour-counts.npy')
    distance_files = [json.loads((output/'distances'/(Path(p['file']).stem+'.json')).read_text()) for p in proofs]
    report = {'format': 'starmaps.full-gaia-galaxy-prior.v1', 'status': 'complete',
              'completed_utc': now(), 'test_subset': bool(args.max_files), 'fingerprint': fingerprint,
              'counts': dict(totals), 'metrics': {k:dict(v) for k,v in metrics.items()},
              'distance_files': distance_files, 'frames': {},
              'posterior': 'Same direction-dependent thin/thick disc, bulge and stellar halo as the sample diagnostic. Source-ID seeded posterior draws. Preferred native GSP-Phot distances held fixed.',
              'rendering': 'Every positioned source contributes one equal-brightness BP–RP-coloured point to each projection; overlapping points share a common logarithmic exposure. No source sampling or invented stars.',
              'unplaced': 'No usable parallax/error and no positive native model distance: retained as NaN, accounted separately, not assigned a prior-only 3D position.',
              'stellar_selection': 'Native classprob_dsc_combmod_star >= 0.9, with original f32 values promoted to f64 before comparison.',
              'reference_checks': {'full_file_reference_max_fractional_error': max_error},
              'limitations': ['Geometric model, not Gaia magnitude-selection/dust/crowding correction.',
                             'Posterior draws are possible placements; no precise weak-star distance claim.',
                             'Native model uncertainty is not available in the retained sample fields.',
                             'All-source frame includes unclassified/nonstellar records under a stellar prior; prefer the stellar frame for star-structure interpretation.'],
              'elapsed_seconds': time.monotonic()-started}
    for i, name in enumerate(METHODS):
        for j, view in enumerate(['face', 'edge']):
            report['frames'][name+'_'+view] = dict(zip(['inside', 'outside'], map(int, inside_outside[i*2+j])))
    verification = verify_buffers(output, report)
    save(output/'manifest.json', report)
    save(output/'verification.json', verification)
    render(output, report)
    for path in output.glob('projection-checkpoint-*.json'):
        saved = json.loads(path.read_text())
        (output/saved['file']).unlink(missing_ok=True)
        path.unlink()
    save(output/'progress.json', {'phase': 'complete', 'source_rows': totals['source_rows'],
                                  'test_subset': bool(args.max_files), 'elapsed_seconds': time.monotonic()-started})
    print(json.dumps({'status': 'complete', 'counts': dict(totals), 'metrics': report['metrics'],
                      'elapsed_seconds': time.monotonic()-started}, indent=2), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument('--max-files', type=int, default=0, help='Explicitly labelled test subset only')
    parser.add_argument('--render-only', action='store_true')
    main(parser.parse_args())

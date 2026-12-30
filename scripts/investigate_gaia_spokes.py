#!/usr/bin/env python3
"""Partition every retained Gaia source by distance evidence and diagnose rays.

Reuses the verified full-catalogue distances. Does not fit new distances or alter
the catalogue. Point buffers, angular counts and polar counts are unthinned.
"""
import argparse
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
import gc
import hashlib
import json
from pathlib import Path
import time

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from gaia_diagnostic_io import digest, guard, now, save
from render_full_gaia_galaxy_prior import ROOT, DEFAULT_OUTPUT as PARENT, EXPECTED, directions
from starmaps.gaia_spokes import (GROUPS, LABELS, CLOUDS, CONE_DISTANCE_EDGES,
    SKY_HEIGHT, LONGITUDE_BINS, RADIAL_BINS, RADIAL_MAX_KPC, EXTENT,
    evidence_partition, cloud_cones, accumulate)
from starmaps.star_colours import PALETTE, BP_RP_BOUNDARIES

DEFAULT_OUTPUT = ROOT/'datasets/gaia-light-diagnostics/full-distance-evidence'
WIDTH, HEIGHT = 2048, 1536
FIELDS = ['source_id', 'ra', 'dec', 'l', 'b', 'parallax', 'parallax_error',
          'distance_gspphot', 'classprob_dsc_combmod_star', 'unreliable_astrometry',
          'ruwe', 'phot_bp_mean_mag', 'phot_rp_mean_mag']
COUNT_NAMES = ['rows', 'within_2_kpc', 'within_5_kpc', 'within_9_5_to_10_5_kpc',
               'face_inside', 'face_outside', 'edge_inside', 'edge_outside', 'polar_outside']


def load_one(info, receipt):
    path = Path(info['path'])
    stat = path.stat()
    assert stat.st_size==info['verified_stat']['bytes']
    if stat.st_mtime_ns!=info['verified_stat']['modified_ns']:
        assert digest(path)==info['sha256']
    native = pq.ParquetFile(path)
    assert native.metadata.num_rows==info['rows'] and native.metadata.num_columns==37
    for field, unit in [('ra', 'deg'), ('dec', 'deg'), ('l', 'deg'), ('b', 'deg'),
                        ('parallax', 'mas'), ('parallax_error', 'mas'), ('distance_gspphot', 'pc')]:
        assert native.schema_arrow.field(field).metadata[b'unit'].decode()==unit
    table = native.read(columns=FIELDS, use_threads=False)
    assert receipt['input_sha256']==info['sha256'] and receipt['source_rows']==info['rows']
    payload = (PARENT/receipt['distance_file']).read_bytes()
    assert len(payload)==8*info['rows'] and hashlib.sha256(payload).hexdigest()==receipt['distance_sha256']
    return table, payload


def prefetch(proofs, receipts, start, workers=8):
    iterator = iter(enumerate(proofs[start:], start+1))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending = deque()
        for _ in range(workers):
            try:
                index, info = next(iterator)
            except StopIteration:
                break
            pending.append((index, info, pool.submit(load_one, info, receipts[info['file']])))
        while pending:
            index, info, future = pending.popleft()
            loaded = future.result()
            try:
                ni, nf = next(iterator)
                pending.append((ni, nf, pool.submit(load_one, nf, receipts[nf['file']])))
            except StopIteration:
                pass
            yield index, info, loaded


def process(table, payload):
    ids = table['source_id'].to_numpy()
    assert ids.dtype==np.int64 and np.all(ids[1:]>ids[:-1])
    a = {name:table[name].to_numpy(zero_copy_only=False).astype(float)
         for name in FIELDS if name not in ['source_id', 'unreliable_astrometry']}
    dirs = directions(a['ra'], a['dec'])
    l, b = np.deg2rad(a['l']), np.deg2rad(a['b'])
    assert np.all(np.isfinite(l)&np.isfinite(b))
    native_dirs = np.array([np.cos(b)*np.cos(l), np.cos(b)*np.sin(l), np.sin(b)])
    separation = np.sqrt(np.sum((dirs-native_dirs)**2, axis=0))
    maximum_separation = float(separation.max()*206264.806247)
    assert maximum_separation<.25, f'Native Galactic directions disagree: {maximum_separation} arcsec'
    clear = pc.fill_null(pc.equal(table['unreliable_astrometry'], False), False).to_numpy()
    nd = a['distance_gspphot']/1000.
    base, stars, snr, quality = evidence_partition(a['parallax'], a['parallax_error'], nd,
                                                 a['classprob_dsc_combmod_star'], clear, a['ruwe'])
    revised = np.frombuffer(payload, dtype='<f8')
    assert np.all(np.isfinite(revised[base!=255])&(revised[base!=255]>0))
    np.testing.assert_array_equal(revised[base==2], nd[base==2])
    cloud = cloud_cones(dirs)
    colour = a['phot_bp_mean_mag']-a['phot_rp_mean_mag']
    bins = np.searchsorted(BP_RP_BOUNDARIES, colour, side='right').astype(np.uint8)
    bins[~np.isfinite(colour)|(colour < -1)|(colour > 5)] = 2
    totals = Counter(source_rows=len(ids), source_files=1, stellar_rows=int(stars.sum()),
                     stellar_unplaced=int((stars&(base==255)).sum()),
                     all_unplaced=int(np.isnan(revised).sum()))
    return dirs, a['parallax'], revised, base, stars, snr, quality, cloud, bins, totals, maximum_separation


def seal_checkpoint(output, points, arrays, index, fingerprint, totals, counts, separation):
    stem = f'checkpoint-{index:04d}'
    points.flush()
    path = output/(stem+'.npy')
    with path.with_suffix('.npy.part').open('wb') as stream:
        np.save(stream, points)
    path.with_suffix('.npy.part').replace(path)
    np.savez(output/(stem+'.npz'), **arrays)
    save(output/(stem+'.json'), {'fingerprint': fingerprint, 'files': index,
         'point_file': path.name, 'point_sha256': digest(path),
         'hist_file': stem+'.npz', 'hist_sha256': digest(output/(stem+'.npz')),
         'totals': dict(totals), 'counts': counts.tolist(), 'max_direction_error_arcsec': separation})
    for old in output.glob('checkpoint-*.json'):
        if old.stem!=stem:
            saved = json.loads(old.read_text())
            (output/saved['point_file']).unlink(missing_ok=True)
            (output/saved['hist_file']).unlink(missing_ok=True)
            old.unlink()


def verify(output, report):
    points = np.load(output/'point-colour-counts.npy', mmap_mode='r')
    hist = np.load(output/'angular-counts.npz')
    for group, name in enumerate(GROUPS):
        metric = report['groups'][name]
        rows = metric['rows']
        assert int(hist['sky'][group].sum(dtype=np.uint64))==rows
        assert int(hist['polar'][group].sum(dtype=np.uint64))+metric['polar_outside']==rows
        for view in ['face', 'edge']:
            axis = 0 if view=='face' else 1
            assert int(points[group, axis].sum(dtype=np.uint64))==metric[view+'_inside']
            assert metric[view+'_inside']+metric[view+'_outside']==rows
    assert int(hist['sky'][-1].sum(dtype=np.uint64))==report['totals']['stellar_rows']
    for view in range(2):
        for colour in range(7):
            assert np.array_equal(points[5, view, colour].astype(np.uint64)+points[6, view, colour],
                                  points[1, view, colour])
    parent = json.loads((PARENT/'manifest.json').read_text())
    placed = sum(report['groups'][GROUPS[g]]['rows'] for g in [0, 1, 2])
    if report['test_subset']:
        assert placed==report['totals']['stellar_rows']-report['totals']['stellar_unplaced']
    else:
        assert placed==parent['metrics']['galaxy_stars']['rows']
    original = np.load(PARENT/'point-colour-counts.npy', mmap_mode='r')
    for view in range(2):
        for colour in range(7):
            combined = (points[1, view, colour].astype(np.uint64)+points[2, view, colour]
                        +points[4, view, colour])
            if report['test_subset']:
                assert np.all(combined<=original[2, view, colour])
            else:
                assert np.array_equal(combined, original[2, view, colour]), 'Partition failed to reproduce parent image'
    if not report['test_subset']:
        assert report['totals']['source_rows']==EXPECTED
        assert report['totals']['stellar_rows']==parent['counts']['stellar_probability_ge_09']
        assert report['totals']['stellar_unplaced']==parent['counts']['stellar_unplaced']
        assert report['totals']['all_unplaced']==parent['counts']['unplaced_no_distance']
    result = {'status': 'passed', 'checked_utc': now(), 'test_subset': report['test_subset'],
              'every_source_counted': report['totals']['source_rows'],
              'every_palette_projection_conserved': True,
              'disjoint_evidence_partitions_reproduce_parent_model_image_exactly': not report['test_subset'],
              'quality_subgroups_reproduce_other_parallax_image_exactly': True,
              'native_Galactic_directions_independently_checked_for_every_row': True,
              'max_direction_error_arcsec': report['max_direction_error_arcsec'],
              'point_buffer_sha256': digest(output/'point-colour-counts.npy'),
              'angular_buffer_sha256': digest(output/'angular-counts.npz')}
    save(output/'verification.json', result)
    return result


def smooth_periodic(values, bins=31):
    return sum(np.roll(values, i) for i in range(-bins//2+1, bins//2+1))/bins


def angular_analysis(output, report):
    data = np.load(output/'angular-counts.npz')
    result = {'longitude_bin_degrees': 360/LONGITUDE_BINS,
              'annuli_projected_kpc': [[2,5],[5,10],[10,20],[20,40]], 'groups': {}}
    for group, name in enumerate(GROUPS):
        profile = data['sky'][group].sum(axis=0, dtype=np.uint64).astype(float)
        reference = smooth_periodic(profile)
        ratio = np.divide(profile, reference, out=np.zeros_like(profile), where=reference>0)
        peaks = []
        for index in np.argsort(ratio)[::-1]:
            if profile[index]<100 or any(min(abs(index-p['bin']), LONGITUDE_BINS-abs(index-p['bin']))<6 for p in peaks):
                continue
            peaks.append({'bin': int(index), 'longitude_deg': (int(index)+.5)*360/LONGITUDE_BINS,
                          'sources': int(profile[index]), 'ratio_to_15_5_degree_mean': float(ratio[index])})
            if len(peaks)==8:
                break
        profiles, annulus_rows = [], []
        for low, high in result['annuli_projected_kpc']:
            values = data['polar'][group, int(low*4):int(high*4)].sum(axis=0, dtype=np.uint64).astype(float)
            annulus_rows.append(int(values.sum()))
            logp = np.log1p(values)
            profiles.append(logp-smooth_periodic(logp))
        corr = np.corrcoef(profiles)
        result['groups'][name] = {'observed_longitude_peaks': peaks,
            'annulus_rows': annulus_rows,
            'angular_high_pass_correlations': [[float(v) if np.isfinite(v) else None for v in row] for row in corr],
            'cone_distance_counts': data['cone_distance'][group].tolist()}
    save(output/'angular-analysis.json', result)


def render(output, report):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from PIL import Image
    plt.rcParams.update({'text.color': 'white', 'axes.labelcolor': 'white',
                         'xtick.color': '#c5d5df', 'ytick.color': '#c5d5df'})
    points = np.load(output/'point-colour-counts.npy', mmap_mode='r')
    hist = np.load(output/'angular-counts.npz')
    palette = np.asarray(PALETTE, dtype=float)/255.
    background = np.array([6, 10, 14])/255.
    images = {}
    white = 100000.
    for view, viewname in enumerate(['face', 'edge']):
        rgb_buffers = []
        for group, name in enumerate(GROUPS):
            total = points[group, view].sum(axis=0, dtype=np.uint64)
            rgb = np.einsum('cyx,ck->yxk', points[group, view], palette, optimize=True)
            rgb /= np.maximum(total, 1)[:, :, None]
            intensity = np.clip(np.log1p(total)/np.log1p(white), 0, 1)**(1/2.2)
            rgb = rgb*intensity[:, :, None]+background*(1-intensity[:, :, None])
            rgb = np.clip(rgb*255+.5, 0, 255).astype(np.uint8)
            rgb_buffers.append(rgb)
            path = output/(name+'-'+viewname+'-points.png')
            Image.fromarray(rgb[::-1]).save(path)
            images[path.name] = digest(path)
        comparisons = [('parallax-vs-galaxy-model', 0, 1), ('native-vs-galaxy-model', 2, 1),
                       ('strict-parallax-vs-galaxy-model', 3, 1), ('strong-same-ids-no-prior-vs-prior', 0, 4),
                       ('other-parallax-quality', 5, 6), ('other-parallax-cloud-cones', 1, 7)]
        for prefix, first, second in comparisons:
            for zoom in ([False, True] if prefix=='parallax-vs-galaxy-model' and view==0 else [False]):
                fig, axes = plt.subplots(1, 2, figsize=(24.2, 11.7), dpi=180, facecolor='#060a0e')
                fig.subplots_adjust(left=.01, right=.99, top=.88, bottom=.12, wspace=.02)
                for ax, group in zip(axes, [first, second]):
                    ax.imshow(rgb_buffers[group], origin='lower', extent=EXTENT, interpolation='nearest')
                    ax.set_axis_off()
                    if zoom:
                        ax.set_xlim(-18.2, 1.8); ax.set_ylim(-10., 10.)
                    for x, label in [(-8.2, 'Sun'), (0., 'GC guide')]:
                        ax.scatter([x], [0], s=30, facecolors='none', edgecolors='#a7edff', linewidths=1)
                        ax.annotate(label, (x, 0), xytext=(5, 8), textcoords='offset points', color='#c4f6ff', fontsize=10)
                    metric = report['groups'][GROUPS[group]]
                    ax.set_title(LABELS[group]+'\n'+f"{metric['rows']:,} sources · {100*metric['within_5_kpc']/metric['rows']:.2f}% within 5 kpc of Sol"
                                 +'\n'+f"{metric[viewname+'_inside']:,} in full image · {metric[viewname+'_outside']:,} outside full camera",
                                 fontsize=12, pad=12)
                note = ('Identical source IDs; inverse parallax versus the saved posterior draws' if first==0 and second==4
                        else ('Cloud cones: LMC radius 8°; SMC radius 5°; direction masks are not membership tests' if second==7
                              else 'Different distance-evidence selections; population, brightness and sky selection differ'))
                fig.text(.5, .065, note, ha='center', color='#becdd4', fontsize=11)
                fig.text(.5, .035, f"{'20' if zoom else '60'} kpc wide · every selected source contributes · native BP–RP colours · common logarithmic overlap exposure",
                         ha='center', color='#becdd4', fontsize=11)
                if report['test_subset']:
                    fig.text(.5, .01, 'TEST SUBSET — not the full catalogue', ha='center', color='orange', fontsize=12)
                fig.canvas.draw()
                if not zoom:
                    assert all(ax.bbox.width>=WIDTH and ax.bbox.height>=HEIGHT for ax in axes)
                suffix = '-local' if zoom else ''
                path = output/(prefix+'-'+viewname+suffix+'.png')
                fig.savefig(path, facecolor=fig.get_facecolor(), dpi=180)
                plt.close(fig)
                images[path.name] = digest(path)
    # Equal-solid-angle observed sky: no distances enter either coordinate.
    fig, axes = plt.subplots(3, 1, figsize=(16, 13), dpi=150, facecolor='#060a0e')
    vmax = max(int(hist['sky'][g].max()) for g in [0, 2, 1])
    for ax, group in zip(axes, [0, 2, 1]):
        image = np.roll(hist['sky'][group], LONGITUDE_BINS//2, axis=1)
        ax.imshow(np.log1p(image), origin='lower', extent=(-180,180,-1,1), aspect='auto',
                  cmap='magma', vmin=0, vmax=np.log1p(vmax), interpolation='nearest')
        for name, longitude, latitude, _ in CLOUDS:
            x = (longitude+180)%360-180
            ax.scatter([x], [np.sin(np.deg2rad(latitude))], s=65, edgecolors='cyan', facecolors='none')
            ax.annotate(name, (x,np.sin(np.deg2rad(latitude))), xytext=(8,5), textcoords='offset points', color='cyan')
        ax.set_title(LABELS[group], fontsize=12)
        ax.set_ylabel('sin(Galactic latitude)')
        ax.set_xlabel('Galactic longitude (degrees)')
    fig.suptitle('Observed sky directions only · equal solid-angle pixels · shared log-count scale', color='white')
    fig.tight_layout(rect=(0,0,1,.97))
    path = output/'observed-sky-directions.png'
    fig.savefig(path, facecolor=fig.get_facecolor()); plt.close(fig)
    images[path.name] = digest(path)
    fig, axes = plt.subplots(3, 1, figsize=(16, 14), dpi=150, facecolor='#060a0e')
    for ax, group in zip(axes, [0, 2, 1]):
        density = hist['polar'][group].astype(float)
        density /= np.maximum(density.sum(axis=1), 1)[:, None]
        density = np.roll(density, LONGITUDE_BINS//2, axis=1)
        ax.imshow(np.log10(np.maximum(density,1e-6)), origin='lower', aspect='auto',
                  extent=(-180,180,0,RADIAL_MAX_KPC), vmin=-4.5, vmax=-1.5, cmap='magma', interpolation='nearest')
        ax.set_ylim(0,40)
        for name, longitude, _, _ in CLOUDS:
            x=(longitude+180)%360-180
            ax.axvline(x, color='cyan', lw=.6, alpha=.7)
            ax.text(x+1, 37, name, color='cyan', fontsize=9, rotation=90, va='top')
        ax.set_title(LABELS[group], fontsize=12)
        ax.set_ylabel('Projected distance from Sol (kpc)')
        ax.set_xlabel('Galactic longitude (degrees)')
    fig.suptitle('Radial coherence of angular structure · each distance row normalized separately\n'
                 'Shared log fraction per 0.5° longitude bin; compare patterns, not total populations', color='white')
    fig.tight_layout(rect=(0,0,1,.95))
    path=output/'longitude-distance-spokes.png'
    fig.savefig(path, facecolor=fig.get_facecolor()); plt.close(fig)
    images[path.name]=digest(path)
    save(output/'images.json', {'rendered_utc': now(), 'images_sha256': images,
         'common_exposure_white_points_per_pixel': white,
         'comparison_preserves_native_point_pixel_resolution': True})


def write_report(output, report):
    body = '# Full Gaia distance-evidence and radial-spoke investigation\n\n'
    body += f"Processed **{report['totals']['source_rows']:,} source rows**, without thinning. "
    body += ('**TEST SUBSET**, not the full dataset.\n\n' if report['test_subset'] else
             'The distance files are reused from the verified full-model run; no new distances were fitted.\n\n')
    body += '![High-quality parallax and Galaxy-inferred stars](parallax-vs-galaxy-model-face.png)\n\n'
    body += '| Distance evidence | Sources | Within 5 kpc |\n| --- | ---: | ---: |\n'
    for i in range(8):
        metric=report['groups'][GROUPS[i]]
        body += f"| {LABELS[i]} | {metric['rows']:,} | {100*metric['within_5_kpc']/max(metric['rows'],1):.4f}% |\n"
    body += ('\nThe first three rows partition the exact positioned stellar membership of the preceding full run. '
             'The remaining rows are overlapping controls, not additional stars. All use native stellar probability ≥0.9. '
             'The observational control requires parallax S/N≥10, explicitly clear unreliable-astrometry flag and '
             '0<RUWE≤1.4. Its positions use inverse measured parallax and no spatial distance prior. '
             'The ≥20 control tightens the formal fractional parallax error from 10% to 5%. '
             'These cuts reduce uncertainty but do not certify systematic-error-free distances or a complete population. '
             'No unprovided zero-point correction or uncertainty calibration has been invented.\n\n')
    body += ('Native GSP-Phot distances are model-derived, not geometric ground truth. They remain unchanged where the '
             'previous hybrid preferred them. Other-parallax sources have no preferred native distance and do not '
             'pass the strong-parallax selection; their positions are the saved Galaxy-prior posterior draws. '
             'Different evidence samples have different magnitude, colour, distance and angular selections.\n\n')
    body += '![Native model and our Galaxy-prior distances](native-vs-galaxy-model-face.png)\n\n'
    body += '![Observed sky directions before distance placement](observed-sky-directions.png)\n\n'
    body += '![Angular structure versus distance](longitude-distance-spokes.png)\n\n'
    body += ('The sky panels contain no distance coordinate. The polar panels normalize each projected-radius row '
             'separately, highlighting angular coherence without confusing the groups’ radial selection functions. '
             'Correlations, angular peaks and direction-cone distance histograms are in [angular-analysis.json](angular-analysis.json). '
             'A cone is a direction mask, not a membership assignment. Foreground Milky Way stars are included.\n\n')
    body += '![Other-parallax stars with and without Cloud direction cones](other-parallax-cloud-cones-face.png)\n\n'
    body += ('The high-quality sample is also rendered with its exact same source IDs and saved model draws '
             'in [inverse-parallax versus posterior control](strong-same-ids-no-prior-vs-prior-face.png). '
             'Other controls: [S/N≥20](strict-parallax-vs-galaxy-model-face.png), '
             '[nearby zoom](parallax-vs-galaxy-model-face-local.png), '
             '[astrometric quality](other-parallax-quality-face.png), '
             '[edge-on](parallax-vs-galaxy-model-edge.png).\n\n')
    body += ('Verification requires exact reproduction of every original stellar-model palette pixel when the '
             'strong-parallax posterior, native and other-parallax partitions are added. This checks both '
             'membership and coordinate projection independently of the appearance. Every frame reconciles '
             'inside plus outside counts, every cached distance file is read and hashed, and every source’s '
             'rotated equatorial direction is compared with native Galactic coordinates. '
             'See [verification](verification.json) and [manifest](manifest.json).\n')
    (output/'results.md').write_text(body)


def main(args):
    output=args.output.resolve(); output.mkdir(parents=True, exist_ok=True)
    if args.render_only:
        report=json.loads((output/'manifest.json').read_text())
        assert digest(output/'point-colour-counts.npy')==json.loads((output/'verification.json').read_text())['point_buffer_sha256']
        render(output,report); write_report(output,report); return
    guard(output)
    inputs=json.loads((PARENT/'inputs.json').read_text())
    parent=json.loads((PARENT/'manifest.json').read_text())
    readback=json.loads((PARENT/'readback-verification.json').read_text())
    assert readback['status']=='passed' and readback['manifest_sha256']==digest(PARENT/'manifest.json')
    assert parent['status']=='complete' and parent['counts']['source_rows']==EXPECTED
    proofs=inputs['files'][:args.max_files] if args.max_files else inputs['files']
    receipts={v['source_file']:v for v in parent['distance_files']}
    fingerprint={'format':'starmaps.full-gaia-spokes.v1', 'parent_manifest_sha256':digest(PARENT/'manifest.json'),
         'input_sha256':digest(PARENT/'inputs.json'), 'module_sha256':digest(ROOT/'src/starmaps/gaia_spokes.py'),
         'generator_sha256':digest(Path(__file__)), 'files':len(proofs), 'test_subset':bool(args.max_files),
         'groups':GROUPS, 'projection':[WIDTH,HEIGHT,*EXTENT], 'cloud_direction_cones':CLOUDS}
    if (output/'inputs.json').exists():
        assert json.loads((output/'inputs.json').read_text())['fingerprint']==fingerprint, 'Use a fresh output directory for changed analysis'
    else:
        save(output/'inputs.json', {'fingerprint':fingerprint, 'source_files':proofs, 'created_utc':now()})
    work=output/'point-colour-counts.work.npy'
    points=np.lib.format.open_memmap(work, mode='w+', dtype=np.uint32, shape=(8,2,7,HEIGHT,WIDTH))
    arrays={'sky':np.zeros((9,SKY_HEIGHT,LONGITUDE_BINS),dtype=np.uint32),
            'polar':np.zeros((8,RADIAL_BINS,LONGITUDE_BINS),dtype=np.uint32),
            'cone_distance':np.zeros((8,2,len(CONE_DISTANCE_EDGES)-1),dtype=np.uint64)}
    totals=Counter(); counts=np.zeros((8,9),dtype=np.int64); separation=0.; start=0
    for path in sorted(output.glob('checkpoint-*.json'), reverse=True):
        saved=json.loads(path.read_text())
        if saved['fingerprint']==fingerprint and digest(output/saved['point_file'])==saved['point_sha256']:
            assert digest(output/saved['hist_file'])==saved['hist_sha256']
            np.copyto(points,np.load(output/saved['point_file'],mmap_mode='r'))
            with np.load(output/saved['hist_file']) as a:
                arrays={k:a[k].copy() for k in arrays}
            totals=Counter(saved['totals']); counts=np.asarray(saved['counts'],dtype=np.int64)
            separation=saved['max_direction_error_arcsec']; start=saved['files']
            print(f'Resuming at {start} native files',flush=True); break
    started=time.monotonic()
    for index, info, loaded in prefetch(proofs,receipts,start):
        guard(output)
        data=process(*loaded)
        dirs,p,revised,base,stars,snr,quality,cloud,colours,local,error=data
        counts+=accumulate(points,arrays['sky'],arrays['polar'],arrays['cone_distance'],
                           dirs,p,revised,base,stars,snr,quality,cloud,colours)
        assert len(base)==info['rows']
        totals+=local; separation=max(separation,error)
        del data,loaded
        if index%10==0 or index==len(proofs):
            progress={'phase':'full_evidence_scan','files':index,'total_files':len(proofs),
                      'source_rows':totals['source_rows'],'elapsed_seconds':time.monotonic()-started,
                      'max_direction_error_arcsec':separation,'updated_utc':now()}
            save(output/'progress.json',progress)
            print(f"{index}/{len(proofs)} files · {totals['source_rows']:,} rows · {progress['elapsed_seconds']:.1f}s",flush=True)
            gc.collect(); pa.default_memory_pool().release_unused()
        if index%400==0:
            seal_checkpoint(output,points,arrays,index,fingerprint,totals,counts,separation)
    points.flush(); del points
    work.replace(output/'point-colour-counts.npy')
    np.savez(output/'angular-counts.npz',**arrays)
    report={'status':'complete','completed_utc':now(),'test_subset':bool(args.max_files),
            'fingerprint':fingerprint,'totals':dict(totals), 'max_direction_error_arcsec':separation,
            'groups':{name:dict(zip(COUNT_NAMES,map(int,counts[i]))) for i,name in enumerate(GROUPS)},
            'cloud_cones':CLOUDS,'cone_distance_edges_kpc':CONE_DISTANCE_EDGES[:-1].tolist()+['infinity'],
            'elapsed_seconds':time.monotonic()-started}
    # Tests of partial runs use their partial membership, not complete-parent counts.
    if args.max_files:
        report['parent_full_stellar_rows']=parent['metrics']['galaxy_stars']['rows']
    save(output/'manifest.json',report)
    verify(output,report)
    angular_analysis(output,report)
    render(output,report)
    write_report(output,report)
    for path in output.glob('checkpoint-*.json'):
        saved=json.loads(path.read_text()); (output/saved['point_file']).unlink(); (output/saved['hist_file']).unlink(); path.unlink()
    save(output/'progress.json',{'phase':'complete','source_rows':totals['source_rows'],'completed_utc':now()})
    print(json.dumps({'status':'complete','totals':dict(totals),'groups':report['groups'],
                      'max_direction_error_arcsec':separation},indent=2),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=DEFAULT_OUTPUT)
    parser.add_argument('--max-files',type=int,default=0)
    parser.add_argument('--render-only',action='store_true')
    main(parser.parse_args())

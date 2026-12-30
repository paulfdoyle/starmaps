#!/usr/bin/env python3
"""Compare a Galaxy spatial prior and posterior draws on identical Gaia stars.

Run with PYTHONPATH=src .venv/bin/python scripts/render_gaia_galaxy_prior.py.
Only previously verified local source samples are read. Scientific catalogues,
the Earth-sky light map and the historical comparison are not modified.
"""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import time

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pyarrow.compute as pc
import pyarrow.ipc as ipc

from render_gaia_star_points import ROOT, directions, rgb, save, sha
from starmaps.gaia_light import edsd_mode
from starmaps.galaxy_distance import DEFAULT_PRIOR, distance_posterior, source_quantiles

BASE = ROOT/'datasets/gaia-light-diagnostics/star-points'
OUT = ROOT/'datasets/gaia-light-diagnostics/galaxy-prior'
BACKGROUND = '#060a0e'
EXTENT = (-30., 30., -22.5, 22.5)


def load_sources():
    report = json.loads((BASE/'verification.json').read_text())
    evidence = json.loads((BASE/'source-sample.json').read_text())
    assert report['status'] == 'verified'
    assert sha(BASE/'star-points.npz') == report['point_buffers_sha256']
    assert sha(BASE/'source-sample.arrow') == evidence['sha256'] == report['source_sample']['sha256']
    source = ipc.open_file(BASE/'source-sample.arrow').read_all()
    np.testing.assert_array_equal(source['random_index'].to_numpy(),
                                  np.arange(*evidence['selected_random_index_interval'], dtype=np.int64))
    old = dict(np.load(BASE/'star-points.npz'))
    ids = source['source_id'].to_numpy()
    assert ids.dtype == np.int64 and len(np.unique(ids)) == len(ids)
    order = np.argsort(ids)
    selected = order[np.searchsorted(ids[order], old['hybrid_ids'])]
    table = source.take(selected)
    np.testing.assert_array_equal(table['source_id'].to_numpy(), old['hybrid_ids'])
    assert len(table) == len(np.unique(old['hybrid_ids'])) == 200000
    a = {name: table[name].to_numpy(zero_copy_only=False).astype(float)
         for name in ['ra', 'dec', 'parallax', 'parallax_error', 'ruwe',
                      'distance_gspphot', 'phot_bp_mean_mag', 'phot_rp_mean_mag',
                      'classprob_dsc_combmod_star']}
    dirs = directions(a['ra'], a['dec'])
    colours = rgb(a['phot_bp_mean_mag'], a['phot_rp_mean_mag'])
    np.testing.assert_array_equal(colours, old['hybrid_rgb'])
    native_valid = np.isfinite(a['distance_gspphot']) & (a['distance_gspphot']>0)
    p, e = a['parallax'], a['parallax_error']
    usable = np.isfinite(p) & np.isfinite(e) & (e>0)
    snr = np.divide(p, e, out=np.full(len(p), -np.inf), where=usable)
    clear = pc.fill_null(pc.equal(table['unreliable_astrometry'], False), False).to_numpy()
    strong = usable & (snr>=10) & clear & np.isfinite(a['ruwe']) & (a['ruwe']>0) & (a['ruwe']<=1.4)
    code = np.where(strong, 0, np.where(native_valid, 1, 2))
    np.testing.assert_array_equal(code, old['hybrid_distance_method'])
    infer = code != 1
    assert np.all(usable[infer])
    assert np.all(a['classprob_dsc_combmod_star']>=.9)
    original_distance = np.where(infer, np.nan, a['distance_gspphot']/1000.)
    original_distance[infer] = edsd_mode(p[infer], e[infer], 5.)
    original_coords = dirs*original_distance
    original_coords[0] -= 8.2
    np.testing.assert_allclose(original_coords, old['hybrid'], rtol=2e-12, atol=1e-10)
    return old, a, dirs, colours, code, original_distance, evidence


def integrate(p, e, dirs, u, model, label):
    chunks = []
    started = time.monotonic()
    for start in range(0, len(p), 4096):
        stop = min(start+4096, len(p))
        chunks.append(distance_posterior(p[start:stop], e[start:stop], dirs[:, start:stop],
                                         u[start:stop], model=model))
        progress = {'phase': label, 'sources': stop, 'total_sources': len(p),
                    'elapsed_seconds': time.monotonic()-started}
        save(OUT/'progress.json', progress)
        if start%16384 == 0 or stop == len(p):
            print(f'{label}: {stop:,}/{len(p):,} stars · {progress["elapsed_seconds"]:.1f}s', flush=True)
    return {key: np.concatenate([chunk[key] for chunk in chunks]) for key in chunks[0]}


def cloud(ax, coords, colours, axis):
    ax.set_facecolor(BACKGROUND)
    ax.set_aspect('equal')
    ax.set(xlim=EXTENT[:2], ylim=EXTENT[2:])
    ax.set_axis_off()
    keep = ((coords[0]>=EXTENT[0]) & (coords[0]<EXTENT[1])
            & (coords[axis]>=EXTENT[2]) & (coords[axis]<EXTENT[3]))
    x, y = coords[0, keep], coords[axis, keep]
    ax.scatter(x, y, s=.72, c=colours[keep], alpha=.12, linewidths=0, rasterized=True)
    ax.scatter(x, y, s=.10, c=colours[keep], alpha=.85, linewidths=0, rasterized=True)
    for x, label, colour in [(-8.2, 'Sun', '#b7f9ff'), (0., 'GC guide', '#87d5eb')]:
        ax.scatter([x], [0], s=25, facecolors='none', edgecolors=colour, linewidths=.8, zorder=5)
        ax.annotate(label, (x, 0), xytext=(5, 7), textcoords='offset points',
                    color=colour, fontsize=9, zorder=6)
    return int(keep.sum())


def render(coords, colours, old, counts):
    images = {}
    def finish(fig, name, extra):
        path = OUT/name
        fig.savefig(path, dpi=180, facecolor=BACKGROUND)
        plt.close(fig)
        images[name] = {'sha256': sha(path), 'extent_kpc': EXTENT, **extra}

    for axis, view in [(1, 'face'), (2, 'edge')]:
        for prefix, left, title, caption in [
            ('fixed-prior-vs-galaxy-model-stars', coords['edsd_mode'], 'Previous hybrid · fixed 5 kpc prior / mode',
             'Exact same 200,000 Gaia source IDs | native distances held fixed | parallax-based positions are posterior draws'),
            ('original-vs-galaxy-model-stars', old['original'], 'Original Gaia catalogue selection',
             '200,000 actual Gaia sources per panel | original and expanded selections differ | same camera, scale, colours and glyphs')]:
            fig, axes = plt.subplots(1, 2, figsize=(18, 7.4), facecolor=BACKGROUND)
            fig.subplots_adjust(left=.01, right=.99, top=.89, bottom=.08, wspace=.015)
            n0 = cloud(axes[0], left, old['original_rgb'] if prefix.startswith('original') else colours, axis)
            n1 = cloud(axes[1], coords['galaxy_draw'], colours, axis)
            axes[0].set_title(title, color='white', fontsize=15, pad=14)
            axes[1].set_title('Galaxy spatial prior · posterior realisation', color='white', fontsize=15, pad=14)
            fig.text(.5, .04, caption, ha='center', color='#b9c9d0', fontsize=10)
            fig.text(.5, .015, '60 kpc wide | observed directions and BP–RP colours | inferred distances; not a measured Galaxy shape',
                     ha='center', color='#b9c9d0', fontsize=10)
            finish(fig, f'{prefix}-{view}.png', {'sources_each': 200000, 'on_screen': [n0, n1],
                   'same_source_ids': prefix.startswith('fixed')})
        fig = plt.figure(figsize=(12, 9), facecolor=BACKGROUND)
        ax = fig.add_axes([0, .04, 1, .96])
        n = cloud(ax, coords['galaxy_draw'], colours, axis)
        fig.text(.5, .015, 'Galaxy-prior posterior realisation · 200,000 Gaia source IDs · 60 kpc wide',
                 color='#b9c9d0', ha='center', fontsize=11)
        finish(fig, f'galaxy-model-star-field-{view}.png', {'sources': 200000, 'on_screen': n})

    fig, axes = plt.subplots(2, 2, figsize=(18, 14), facecolor=BACKGROUND)
    fig.subplots_adjust(left=.01, right=.99, top=.95, bottom=.06, wspace=.015, hspace=.12)
    choices = [('edsd_mode', 'Fixed 5 kpc prior · single mode'),
               ('galaxy_mode', 'Galaxy spatial prior · single mode'),
               ('edsd_draw', 'Fixed 5 kpc prior · posterior realisation'),
               ('galaxy_draw', 'Galaxy spatial prior · posterior realisation')]
    for ax, (key, title) in zip(axes.flat, choices):
        cloud(ax, coords[key], colours, 1)
        ax.set_title(title, color='white', fontsize=16, pad=12)
    fig.text(.5, .025, 'Same 200,000 IDs, native distances, colours, glyphs and 60 kpc camera | columns change prior; rows change uncertainty representation',
             color='#b9c9d0', ha='center', fontsize=10)
    finish(fig, 'prior-vs-uncertainty-control.png', {'same_source_ids': True, 'sources_each': 200000})

    fig, ax = plt.subplots(figsize=(11, 5), layout='constrained')
    bins = np.arange(0, 30.001, .25)
    for key, label, colour in [('edsd_mode', 'Fixed prior / mode', '#cc6500'),
                               ('galaxy_mode', 'Galaxy prior / mode', '#8260ac'),
                               ('edsd_draw', 'Fixed prior / draw', '#8d9aab'),
                               ('galaxy_draw', 'Galaxy prior / draw', '#008b8b')]:
        ax.stairs(counts[key]['radial_histogram'], bins, label=label, color=colour, linewidth=1.5)
    ax.set(xlabel='Heliocentric distance (kpc)', ylabel='Actual source IDs per 0.25 kpc bin',
           title='Same Gaia sources: the 10 kpc pile-up is sensitive to prior and point summary', xlim=(0, 30))
    ax.legend()
    ax.grid(alpha=.15)
    path = OUT/'distance-distribution-control.png'
    fig.savefig(path, dpi=180)
    plt.close(fig)
    images[path.name] = {'sha256': sha(path)}
    return images


def main(seed):
    OUT.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    old, a, dirs, colours, code, baseline, evidence = load_sources()
    infer = code != 1
    ids = old['hybrid_ids']
    u = source_quantiles(ids[infer], seed=seed)
    p, e = a['parallax'][infer], a['parallax_error'][infer]
    d = dirs[:, infer]
    fingerprint = {'sample_sha256': evidence['sha256'], 'baseline_sha256': sha(BASE/'star-points.npz'),
                   'model_code_sha256': sha(ROOT/'src/starmaps/galaxy_distance.py'), 'seed': seed,
                   'parameters': DEFAULT_PRIOR.parameters()}
    cache_path = OUT/'posterior-cache.npz'
    cache_meta = OUT/'posterior-cache.json'
    if cache_path.exists() and cache_meta.exists():
        cache = json.loads(cache_meta.read_text())
    else:
        cache = {}
    if cache.get('fingerprint') == fingerprint and cache.get('sha256') == sha(cache_path):
        data = np.load(cache_path)
        galaxy = {k.removeprefix('galaxy_'): data[k] for k in data.files if k.startswith('galaxy_')}
        edsd = {k.removeprefix('edsd_'): data[k] for k in data.files if k.startswith('edsd_')}
        print('Reusing verified posterior integrations', flush=True)
    else:
        galaxy = integrate(p, e, d, u, DEFAULT_PRIOR, 'Galaxy spatial posterior')
        edsd = integrate(p, e, d, u, None, 'EDSD posterior control')
        np.savez_compressed(cache_path, **{'galaxy_'+k: v for k, v in galaxy.items()},
                            **{'edsd_'+k: v for k, v in edsd.items()})
        save(cache_meta, {'fingerprint': fingerprint, 'sha256': sha(cache_path)})
    np.testing.assert_allclose(edsd['mode'], baseline[infer], rtol=2e-6)
    # Independent grid refinement, sampling both strong and weak measurements.
    check = np.linspace(0, len(p)-1, 1024, dtype=int)
    refined = distance_posterior(p[check], e[check], d[:, check], u[check], resolution=2)
    convergence = {}
    for key in ['q16', 'median', 'q84', 'draw']:
        relative = np.abs(refined[key]-galaxy[key][check])/refined[key]
        convergence[key] = {'maximum_relative_change': float(relative.max()),
                            'p99_relative_change': float(np.quantile(relative, .99))}
        assert relative.max()<.01 and np.quantile(relative, .99)<.002, (key, convergence[key])
    # Parameter sensitivity is reported rather than tuned to make the view look
    # less Sol-centric. This is a geometric experiment, not a population fit.
    sensitivity = {}
    for name, model in [
        ('compact_disc_half_bulge', replace(DEFAULT_PRIOR, thin_length=2.1, thick_length=3.0,
                                           bulge_amplitude=DEFAULT_PRIOR.bulge_amplitude/2)),
        ('extended_disc_double_bulge', replace(DEFAULT_PRIOR, thin_length=3.1, thick_length=4.2,
                                              bulge_amplitude=DEFAULT_PRIOR.bulge_amplitude*2))]:
        trial = distance_posterior(p[check], e[check], d[:, check], u[check], model=model)
        relative = np.abs(trial['median']-galaxy['median'][check])/galaxy['median'][check]
        sensitivity[name] = {'sample_rows': len(check), 'parameters': model.parameters(),
                             'median_fractional_distance_change': float(np.median(relative)),
                             'fraction_median_distances_change_over_25_percent': float(np.mean(relative>.25))}
    distances = {'edsd_mode': baseline}
    for key, post, summary in [('galaxy_mode', galaxy, 'mode'), ('galaxy_draw', galaxy, 'draw'),
                               ('edsd_draw', edsd, 'draw')]:
        distances[key] = baseline.copy()
        distances[key][infer] = post[summary]
    coords = {}
    counts = {}
    buffers = {'source_ids': ids, 'direction': dirs, 'rgb': colours,
               'distance_evidence_code': code, 'parallax_mas': a['parallax'],
               'parallax_error_mas': a['parallax_error'], 'inferred_source_ids': ids[infer]}
    for key, distance in distances.items():
        xyz = old['hybrid'].copy()
        xyz[:, infer] = dirs[:, infer]*distance[infer]
        xyz[0, infer] -= 8.2
        np.testing.assert_array_equal(xyz[:, ~infer], old['hybrid'][:, ~infer])
        delta = xyz.copy(); delta[0] += 8.2
        np.testing.assert_allclose(delta/distance, dirs, rtol=2e-9, atol=2e-9)
        assert np.all(np.isfinite(xyz))
        coords[key] = xyz
        buffers[key+'_xyz_kpc'] = xyz
        buffers[key+'_distance_kpc'] = distance
        counts[key] = {
            'sources': len(ids),
            'within_5_kpc_percent': float(np.mean(distance<5)*100),
            'within_9_5_to_10_5_kpc_percent': float(np.mean((distance>=9.5)&(distance<10.5))*100),
            'weak_fallback_within_9_5_to_10_5_kpc_percent': float(np.mean((distance[code==2]>=9.5)&(distance[code==2]<10.5))*100),
            'radial_histogram': np.histogram(distance, bins=np.arange(0, 30.001, .25))[0].tolist(),
            'distance_percentiles_kpc': np.quantile(distance, [.16, .5, .84, .99]).tolist()}
    for key, value in galaxy.items():
        buffers['galaxy_inferred_'+key] = value
    np.savez_compressed(OUT/'star-points.npz', **buffers)
    images = render(coords, colours, old, counts)
    report = {
        'format': 'starmaps.gaia-galaxy-prior-points.v1', 'status': 'verified',
        'generator': 'scripts/render_gaia_galaxy_prior.py', 'sample_only': True,
        'full_source_catalogue_refit': False, 'sources_each': len(ids),
        'exact_same_expanded_source_ids': True, 'native_distances_held_fixed': int((code==1).sum()),
        'strong_parallax_rows_refit': int((code==0).sum()), 'weak_parallax_fallback_rows_refit': int((code==2).sum()),
        'unplaced_sources': 'Same omissions as original point diagnostic: no new individual positions without distance evidence.',
        'fingerprint': fingerprint, 'input_provenance': evidence,
        'posterior': 'p(r | parallax,direction) proportional to r^2 rho_MW(R,z) exp[-(parallax-1/r)^2/(2 error^2)]',
        'rendering': 'One continuous individual-source glyph plus halo per source. Reproducible posterior draws for parallax-based distances; native GSP-Phot point estimates held fixed.',
        'uncertainty': 'Draws are possible placements, not measured locations; native-distance uncertainty is unavailable in this source sample and is not fabricated.',
        'parameters': DEFAULT_PRIOR.parameters(), 'source_seed': seed,
        'limitations': ['Geometric sensitivity diagnostic, not a calibrated Gaia selection or luminosity-function model.',
                       'No extinction, crowding or magnitude-completeness correction; observed angular selection persists.',
                       'Bulge relative count amplitude approximates a mass ratio; halo core/taper are explicit regularisations.',
                       'No spiral arms or bar orientation assumed; no artificial stretching or completeness weights.',
                       'Formal Gaia errors are used, including flagged measurements; no unverified parallax zero-point calibration.'],
        'references': ['https://arxiv.org/abs/astro-ph/0510520', 'https://arxiv.org/abs/1608.00971',
                       'https://arxiv.org/abs/2012.05220'],
        'numerical_convergence': {'sources_checked': len(check), 'double_resolution': convergence,
                                  'maximum_boundary_probability': float(galaxy['boundary_probability'].max())},
        'parameter_sensitivity': sensitivity, 'metrics': counts,
        'point_buffers_sha256': sha(OUT/'star-points.npz'), 'images': images,
        'elapsed_seconds': time.monotonic()-started}
    save(OUT/'verification.json', report)
    save(OUT/'progress.json', {'phase': 'complete', 'sources_each': len(ids)})
    print(json.dumps({key: value for key, value in report.items()
                      if key in ['status', 'sources_each', 'native_distances_held_fixed',
                                 'strong_parallax_rows_refit', 'weak_parallax_fallback_rows_refit',
                                 'numerical_convergence', 'parameter_sensitivity', 'elapsed_seconds']}, indent=2))
    print(json.dumps({key: {k: v for k, v in value.items() if k != 'radial_histogram'}
                      for key, value in counts.items()}, indent=2), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed', type=int, default=20261227, help='Reproducible source-ID draw seed')
    args = parser.parse_args()
    main(args.seed)

#!/usr/bin/env python3
"""Split and render every remaining SMC other-parallax ray source, without sampling."""
import json
from collections import Counter
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from numba import njit, prange

from gaia_diagnostic_io import digest, save, now
from build_kinematic_memberships import array_dict, parameters, logbf_for, prior_values, spatial_term
from starmaps.kinematic_membership import probabilities
from starmaps.smc_components import classify, GROUPS
from starmaps.star_colours import PALETTE, BP_RP_BOUNDARIES
from render_full_gaia_galaxy_prior import directions

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT/'datasets/gaia-light-diagnostics/kinematic-membership'
PUBLIC = ROOT/'datasets/gaia-light-diagnostics/full-kinematic-membership-comparison'
AUDIT = ROOT/'datasets/gaia-light-diagnostics/residual-cloud-beams'
OUT = ROOT/'datasets/gaia-light-diagnostics/smc-residual-components'
EXTENT = np.array([-15., 25., -55., 5.])
WIDTH, HEIGHT = 768, 1024
NAMES = ['All remaining model-distance sources', 'Likely foreground / other field sources',
         'Ambiguous membership', 'Unusable under joint-astrometry cuts']
FIELDS = ['source_id', 'ra', 'dec', 'l', 'b', 'parallax', 'parallax_error',
          'pmra', 'pmdec', 'pmra_error', 'pmdec_error', 'parallax_pmra_corr',
          'parallax_pmdec_corr', 'pmra_pmdec_corr', 'ruwe', 'unreliable_astrometry',
          'phot_g_mean_mag', 'phot_bp_mean_mag', 'phot_rp_mean_mag',
          'classprob_dsc_combmod_star', 'classprob_dsc_combmod_galaxy',
          'classprob_dsc_combmod_quasar', 'published_group_id', 'published_applied',
          'published_smc_score']


@njit(cache=True, parallel=True)
def accumulate(points, dirs, distance, stars, colours, group):
    counts = np.zeros((2, 4, 2, 2), dtype=np.int64)
    h, w = points.shape[-2:]
    for channel in prange(16):
        population = channel//8; panel = (channel % 8)//2; view = channel % 2
        for i in range(len(distance)):
            if population and not stars[i]:
                continue
            if panel and group[i] != panel-1:
                continue
            x = dirs[0, i]*distance[i]-8.2
            y = dirs[view+1, i]*distance[i]
            if EXTENT[0] <= x < EXTENT[1] and EXTENT[2] <= y < EXTENT[3]:
                ix = int((x-EXTENT[0])*w/(EXTENT[1]-EXTENT[0]))
                iy = int((y-EXTENT[2])*h/(EXTENT[3]-EXTENT[2]))
                points[population, panel, view, colours[i], iy, ix] += 1
                counts[population, panel, view, 0] += 1
            else:
                counts[population, panel, view, 1] += 1
    return counts


def extract_and_count():
    extraction = json.loads((AUDIT/'extraction.json').read_text())
    proof = json.loads((PUBLIC/'readback-verification.json').read_text())
    assert proof['status'] == 'passed'
    inference = json.loads((WORK/'inference-manifest.json').read_text())
    assert digest(WORK/'inference-manifest.json') == proof['inference_manifest_sha256']
    predictions = {x['native_file']: x for x in inference['prediction_files']}
    enriched = {x['native_file']: x for x in json.loads((WORK/'enriched-manifest.json').read_text())['files']}
    model_path = PUBLIC/'model-parameters/host-00002.json'
    model = json.loads(model_path.read_text()); member, field_models = parameters(model)
    overrides = pq.read_table(WORK/'new-member-overrides.parquet', columns=['source_id', 'distance_kpc', 'group_id'])
    ids = overrides['source_id'].to_numpy(); new_distance = overrides['distance_kpc'].to_numpy(); new_group = overrides['group_id'].to_numpy()
    groups = {g['group_id']: g for g in json.loads((WORK/'host-definitions.json').read_text())['hosts']}
    near_clusters = [g for g in groups.values() if g['kind'] != 'cloud' and g['distance_kpc'] < 50.24]
    OUT.mkdir(parents=True, exist_ok=True); (OUT/'sources').mkdir(exist_ok=True)
    points = np.lib.format.open_memmap(OUT/'point-colour-counts.npy', mode='w+', dtype=np.uint32,
                                     shape=(2, 4, 2, 7, HEIGHT, WIDTH))
    frames = np.zeros((2, 4, 2, 2), dtype=np.int64)
    category_counts = np.zeros((2, 3), dtype=np.int64)
    radial = np.zeros((2, 3, 70), dtype=np.int64)
    totals = Counter(); reasons = Counter(); reference = Counter(); saved_files = []
    prediction_cross = np.zeros((3, 5), dtype=np.int64)
    probability_hist = np.zeros(7, dtype=np.int64)
    probability_edges = np.array([0., .05, .5, .9, .99, .999, 1.0000000001])
    for number, item in enumerate(extraction['files']):
        pf = pq.ParquetFile(AUDIT/item['file']); ci = pf.schema_arrow.get_field_index('cloud')
        if all(pf.metadata.row_group(r).column(ci).statistics.max == 0 for r in range(pf.metadata.num_row_groups)):
            continue
        before = pf.read(columns=['source_id', 'cloud', 'zone', 'corrected_distance_kpc', 'distance_origin'])
        select = (before['cloud'].to_numpy() == 1)&(before['zone'].to_numpy() < 2)
        if not select.any():
            continue
        before = before.filter(pa.array(select)); target_ids = before['source_id'].to_numpy()
        distance = before['corrected_distance_kpc'].to_numpy().copy()
        pos = np.searchsorted(ids, target_ids); found = pos < len(ids)
        found[found] &= ids[pos[found]] == target_ids[found]
        distance[found] = new_distance[pos[found]]
        origin = before['distance_origin'].to_numpy().copy()
        origin[found] = np.where(new_group[pos[found]] <= 2, 4, 5)
        beam = np.isfinite(distance)&(distance >= 2)&(distance < 50.24)
        totals['complete_inner_beam'] += int(beam.sum())
        for code, label in [(0, 'native_Gaia_GSPPhot'), (1, 'our_strong_parallax_posterior'),
                            (3, 'dedicated_Cloud_fit'), (4, 'Cloud_host_depth'), (5, 'cluster_host_depth')]:
            reference[label] += int((beam&(origin == code)).sum())
        core = beam&(origin == 2)&~found
        if not core.any():
            continue
        target_ids = target_ids[core]; distance = distance[core]
        record = enriched[item['native_file']]
        assert digest(WORK/record['file']) == record['sha256']
        native = pq.read_table(WORK/record['file'], columns=FIELDS)
        ni = native['source_id'].to_numpy(); where = np.searchsorted(ni, target_ids)
        np.testing.assert_array_equal(ni[where], target_ids)
        native = native.take(pa.array(where)); a = array_dict(native)
        entry = predictions[item['native_file']]; prediction_path = Path(entry['file'])
        assert digest(prediction_path) == entry['sha256']
        prediction = pq.read_table(prediction_path)
        pi = prediction['source_id'].to_numpy(); position = np.searchsorted(pi, target_ids)
        np.testing.assert_array_equal(pi[position], target_ids)
        pred = array_dict(prediction.take(pa.array(position)))
        assert not (pred['decision'] == 1).any()
        assert np.all(a['published_group_id'] == 0)
        logbf, valid, x, z, radius, y, e = logbf_for(a, member, field_models, model['host'])
        raw_probability = probabilities(logbf+spatial_term(model['host'], radius),
                                        prior_values(model, x, z, a['phot_g_mean_mag']))
        raw_probability[~valid] = np.nan; logbf[~valid] = np.nan
        clear = np.array([v is False or isinstance(v, (bool, np.bool_)) and not v for v in a['unreliable_astrometry']])
        parallax_sigma = np.sqrt(a['parallax_error'].astype(float)**2+.02**2+(6/62.8**2)**2)
        foreground_parallax = (clear&(a['ruwe'] > 0)&(a['ruwe'] <= 1.4)
                               &((a['parallax']-1/62.8)/parallax_sigma >= 3))
        foreground_cluster = np.zeros(len(native), dtype=bool)
        for g in near_clusters:
            foreground_cluster |= ((pred['best_host_group_id'] == g['group_id'])
                                   &(pred['competing_host_score'] >= .95)
                                   &(pred['kinematic_log_bayes_factor'] >= np.log(3)))
        nonstellar = (a['classprob_dsc_combmod_galaxy'] >= .9)|(a['classprob_dsc_combmod_quasar'] >= .9)
        category, field_evidence = classify(valid, foreground_parallax, foreground_cluster,
                                            raw_probability, logbf, nonstellar)
        stars = np.isfinite(a['classprob_dsc_combmod_star'])&(a['classprob_dsc_combmod_star'] >= .9)
        colour = a['phot_bp_mean_mag'].astype(float)-a['phot_rp_mean_mag'].astype(float)
        bins = np.searchsorted(BP_RP_BOUNDARIES, colour, side='right').astype(np.uint8)
        bins[~np.isfinite(colour)|(colour < -1)|(colour > 5)] = 2
        frames += accumulate(points, directions(a['ra'], a['dec']), distance, stars, bins, category)
        for p, mask in enumerate([np.ones(len(native), dtype=bool), stars]):
            category_counts[p] += np.bincount(category[mask], minlength=3)
            for c in range(3):
                radial[p, c] += np.histogram(distance[mask&(category == c)], bins=np.arange(71))[0]
        for c in range(3):
            prediction_cross[c] += np.bincount(pred['decision'][category == c], minlength=5)
        probability_hist[:6] += np.histogram(raw_probability[valid], bins=probability_edges)[0]
        probability_hist[6] += int((~valid).sum())
        bad = ~valid
        missing_motion = ~np.isfinite(a['pmra'])|~np.isfinite(a['pmdec'])
        bad_motion_error = ~np.isfinite(a['pmra_error'])|~np.isfinite(a['pmdec_error'])|(a['pmra_error'] <= 0)|(a['pmdec_error'] <= 0)
        bad_correlation = np.zeros(len(native), dtype=bool)
        for field in ['parallax_pmra_corr', 'parallax_pmdec_corr', 'pmra_pmdec_corr']:
            bad_correlation |= ~np.isfinite(a[field])|(np.abs(a[field]) > 1)
        bad_ruwe = ~np.isfinite(a['ruwe'])|(a['ruwe'] <= 0)|(a['ruwe'] > 3)
        known_cov_bad = missing_motion|bad_motion_error|bad_correlation|bad_ruwe
        reasons.update(unusable_missing_motion=int((bad&missing_motion).sum()),
                       unusable_missing_or_invalid_motion_error=int((bad&bad_motion_error).sum()),
                       unusable_missing_or_invalid_correlations=int((bad&bad_correlation).sum()),
                       unusable_missing_ruwe=int((bad&~np.isfinite(a['ruwe'])).sum()),
                       unusable_ruwe_above_3=int((bad&(a['ruwe'] > 3)).sum()),
                       unusable_other_covariance_or_data_failure=int((bad&~known_cov_bad).sum()),
                       likely_field_with_foreground_parallax=int(((category == 0)&foreground_parallax).sum()),
                       likely_field_with_foreground_cluster_support=int(((category == 0)&foreground_cluster).sum()),
                       likely_field_with_raw_field_likelihood_support=int(((category == 0)&field_evidence).sum()),
                       explicit_nonstellar_sources=int(nonstellar.sum()),
                       ambiguous_above_half_SMC_probability=int(((category == 1)&(raw_probability >= .5)).sum()),
                       ambiguous_above_90percent_SMC_probability=int(((category == 1)&(raw_probability >= .9)).sum()),
                       ambiguous_above_99percent_SMC_probability=int(((category == 1)&(raw_probability >= .99)).sum()),
                       original_field_label_now_ambiguous=int(((category == 1)&(pred['decision'] == 3)).sum()),
                       fainter_than_g20_5=int((a['phot_g_mean_mag'] > 20.5).sum()),
                       missing_bp_rp=int((~np.isfinite(colour)).sum()))
        result = native
        for name, value in {'current_distance_kpc': distance, 'diagnostic_group': category,
                            'valid_joint_astrometry': valid, 'raw_smc_probability': raw_probability,
                            'raw_smc_log_bayes_factor': logbf, 'foreground_parallax_evidence': foreground_parallax,
                            'foreground_cluster_evidence': foreground_cluster, 'raw_field_evidence': field_evidence,
                            'explicit_nonstellar': nonstellar, 'stored_decision': pred['decision'],
                            'stored_best_host_id': pred['best_host_group_id'],
                            'stored_competing_host_score': pred['competing_host_score'],
                            'stored_foreground_score': pred['foreground_score_within_tested_models']}.items():
            result = result.append_column(name, pa.array(value))
        target = OUT/'sources'/item['native_file']; pq.write_table(result, target, compression='zstd')
        saved_files.append({'file': str(target.relative_to(OUT)), 'rows': len(result), 'sha256': digest(target),
                            'enriched_sha256': record['sha256'], 'prediction_sha256': entry['sha256']})
        totals['remaining_model_distance_beam'] += len(result)
        print('SMC sources classified', totals['remaining_model_distance_beam'], flush=True)
    expected = json.loads((PUBLIC/'remaining-beam-counts.json').read_text())['clouds'][1]
    assert totals['complete_inner_beam'] == expected['inner_beam_after']
    assert totals['remaining_model_distance_beam'] == expected['uncorrected_other_parallax_beam_after']
    assert category_counts[0].sum() == totals['remaining_model_distance_beam']
    assert sum(reference.values())+totals['remaining_model_distance_beam'] == totals['complete_inner_beam']
    points.flush(); del points
    np.savez(OUT/'counts.npz', category_counts=category_counts, frames=frames, radial=radial,
             stored_decision_cross_tab=prediction_cross, smc_probability_histogram=probability_hist)
    report = {'status': 'complete', 'completed_utc': now(), 'source_sampling': False,
              'definition': 'SMC-centred 5-degree cone; assigned distance 2–50.24 kpc; remaining other-parallax Galaxy-prior placements only.',
              'totals': dict(totals), 'categories': dict(zip(GROUPS, map(int, category_counts[0]))),
              'stellar_selection_categories': dict(zip(GROUPS, map(int, category_counts[1]))),
              'reasons_overlapping': dict(reasons), 'other_distance_evidence_in_full_inner_beam': dict(reference),
              'files': saved_files, 'smc_model_sha256': digest(model_path),
              'inference_manifest_sha256': digest(WORK/'inference-manifest.json'),
              'diagnostic_module_sha256': digest(ROOT/'src/starmaps/smc_components.py'),
              'renderer_sha256': digest(__file__), 'point_buffer_sha256': digest(OUT/'point-colour-counts.npy')}
    save(OUT/'manifest.json', report)
    return report


def render(report):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    maps = np.load(OUT/'point-colour-counts.npy', mmap_mode='r')
    palette = np.asarray(PALETTE)/255.; background = np.array([6, 10, 14])/255.; white = 10000.
    counts = np.load(OUT/'counts.npz')['category_counts']; hashes = {}
    def rgb(array):
        n = array.sum(0, dtype=np.uint64); c = np.einsum('cyx,ck->yxk', array, palette, optimize=True)
        c /= np.maximum(n, 1)[:, :, None]
        light = np.minimum(np.log1p(n)/np.log1p(white), 1.)**(1/2.2)
        return np.clip(255*(c*light[:, :, None]+background*(1-light[:, :, None]))+.5, 0, 255).astype(np.uint8)
    for pop, population in enumerate(['all', 'stellar']):
        for view, viewname in enumerate(['face', 'edge']):
            images = [rgb(maps[pop, g, view]) for g in range(4)]
            for overview in [False, True]:
                panels = [0, 1, 2, 3] if overview else [1, 2, 3]
                fig, axes = plt.subplots(1, len(panels), figsize=(7.8*len(panels), 13), dpi=160, facecolor='#060a0e')
                fig.subplots_adjust(left=.01, right=.99, top=.88, bottom=.13, wspace=.04)
                for ax, g in zip(axes, panels):
                    ax.imshow(images[g], origin='lower', extent=EXTENT, interpolation='nearest'); ax.set_axis_off()
                    for x, y, name in [(-8.2, 0., 'Sun'), (0., 0., 'GC guide')]:
                        ax.scatter(x, y, s=22, facecolors='none', edgecolors='#a7edff')
                        ax.annotate(name, (x, y), xytext=(4, 7), textcoords='offset points', color='#c4f6ff', fontsize=9)
                    l, b, d = np.deg2rad(302.8084), np.deg2rad(-44.3277), 62.8
                    x = d*np.cos(b)*np.cos(l)-8.2; y = d*(np.cos(b)*np.sin(l) if view == 0 else np.sin(b))
                    ax.scatter(x, y, s=38, facecolors='none', edgecolors='#a7edff')
                    ax.annotate('SMC guide · 62.8 kpc', (x, y), xytext=(-80, -16), textcoords='offset points', color='#c4f6ff', fontsize=9)
                    n = int(counts[pop].sum()) if g == 0 else int(counts[pop, g-1])
                    ax.set_title(NAMES[g]+f'\n{n:,} sources', color='white', fontsize=12, pad=12)
                fig.suptitle('What remains in the SMC model-distance spoke? · '+('all source classifications' if pop == 0 else 'native stellar probability ≥0.9'), color='white', fontsize=15, y=.96)
                fig.text(.5, .075, 'Same frame and logarithmic exposure | every selected source contributes | no sampling or spatial smoothing', ha='center', color='#becdd4', fontsize=11)
                fig.text(.5, .045, '5° sky cone; assigned distance 2–50.24 kpc | positions retain the existing Galaxy-model distances | SMC guide lies beyond the selected interval', ha='center', color='#becdd4', fontsize=10)
                fig.canvas.draw(); assert all(ax.bbox.width >= WIDTH and ax.bbox.height >= HEIGHT for ax in axes)
                name = f'smc-components-{population}-{viewname}'+('-overview' if overview else '')+'.png'
                fig.savefig(OUT/name, dpi=160, facecolor=fig.get_facecolor()); plt.close(fig); hashes[name] = digest(OUT/name)
    radial = np.load(OUT/'counts.npz')['radial']
    fig, ax = plt.subplots(figsize=(12, 5), constrained_layout=True)
    ax.stackplot(np.arange(70)+.5, radial[0], labels=NAMES[1:], colors=['#247c56', '#e3a334', '#9543b0'], step='mid')
    ax.axvline(50.24, color='gray', ls='--', label='Inner-beam boundary')
    ax.axvline(62.8, color='black', ls=':', label='SMC adopted centre distance')
    ax.set(xlim=(0, 70), xlabel='Existing assigned heliocentric distance (kpc)', ylabel='Sources per 1-kpc bin', title='Remaining SMC model-distance spoke: complete population, no distance refitting')
    ax.legend(fontsize=9); name = 'smc-components-distance-profile.png'; fig.savefig(OUT/name, dpi=170); plt.close(fig); hashes[name] = digest(OUT/name)
    save(OUT/'images.json', {'images_sha256': hashes, 'white_per_pixel': white,
                            'common_exposure': True, 'source_sampling': False})


def main():
    report = extract_and_count(); render(report)
    print(json.dumps({k:report[k] for k in ['totals', 'categories', 'reasons_overlapping', 'other_distance_evidence_in_full_inner_beam']}, indent=2), flush=True)


if __name__ == '__main__':
    main()

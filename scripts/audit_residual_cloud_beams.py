#!/usr/bin/env python3
"""Audit the exact retained sources in the corrected Magellanic-Cloud rays.

Conservative Parquet coordinate bounds examine every pinned native file; exact
directions select the Cloud cones and adjacent annuli. Saved distances and saved
membership changes are reused, never refitted or changed by this investigation.
"""
import json
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from decimal import Decimal

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
from astropy.coordinates import SkyCoord
import astropy.units as u

from gaia_diagnostic_io import digest, guard, now, save
from starmaps.cloud_beams import (ORIGINS, REASONS, cone_box, intersects_box,
                                 angular_separation, baseline_origin)
from starmaps.gaia_spokes import CLOUDS

ROOT = Path(__file__).resolve().parents[1]
PARENT = ROOT/'datasets/gaia-light-diagnostics/full-galaxy-prior-render'
MEMBER = ROOT/'datasets/gaia-light-diagnostics/full-membership-comparison'
INPUT = ROOT/'datasets/gaia-light-diagnostics/membership-inputs'
OUT = ROOT/'datasets/gaia-light-diagnostics/residual-cloud-beams'
HOST_DISTANCE = [49.6, 62.8]
FIELDS = ['source_id', 'ra', 'dec', 'l', 'b', 'parallax', 'parallax_error',
          'distance_gspphot', 'classprob_dsc_combmod_star',
          'classprob_dsc_combmod_galaxy', 'classprob_dsc_combmod_quasar',
          'unreliable_astrometry', 'ruwe', 'phot_g_mean_mag',
          'phot_bp_mean_mag', 'phot_rp_mean_mag', 'pmra', 'pmdec']


def definitions():
    result = []
    for i, (_, longitude, latitude, radius) in enumerate(CLOUDS):
        centre = SkyCoord(l=longitude*u.deg, b=latitude*u.deg, frame='galactic').icrs
        result.append({'name': ['LMC', 'SMC'][i], 'ra': centre.ra.deg,
                       'dec': centre.dec.deg, 'l': longitude, 'b': latitude,
                       'radius': radius, 'outer_radius': 1.5*radius,
                       'core_radius': 2., 'host_kpc': HOST_DISTANCE[i]})
    return result


def inspect_file(job):
    index, proof, clouds = job
    path = Path(proof['path']); stat = path.stat()
    assert stat.st_size == proof['verified_stat']['bytes']
    if stat.st_mtime_ns != proof['verified_stat']['modified_ns']:
        assert digest(path) == proof['sha256']
    native = pq.ParquetFile(path)
    assert native.metadata.num_rows == proof['rows']
    fields = [native.schema_arrow.get_field_index(n) for n in ['ra', 'dec']]
    boxes = [cone_box(c['ra'], c['dec'], c['outer_radius']+1e-8) for c in clouds]
    possible = False
    for k in range(native.metadata.num_row_groups):
        stats = [native.metadata.row_group(k).column(j).statistics for j in fields]
        if any(s is None or not s.has_min_max for s in stats):
            possible = True; break
        a, d = stats
        if any(intersects_box(a.min, a.max, d.min, d.max, box) for box in boxes):
            possible = True; break
    return index, proof, possible


def extract(clouds):
    source = json.loads((PARENT/'inputs.json').read_text())
    baseline = json.loads((PARENT/'manifest.json').read_text())
    membership = json.loads((MEMBER/'manifest.json').read_text())
    proof = json.loads((MEMBER/'readback-verification.json').read_text())
    assert proof['status'] == 'passed' and proof['source_rows'] == 2000033276
    assert digest(MEMBER/'manifest.json') == proof['manifest_sha256']
    fingerprint = {'script_sha256': digest(Path(__file__)),
                   'module_sha256': digest(ROOT/'src/starmaps/cloud_beams.py'),
                   'baseline_manifest_sha256': digest(PARENT/'manifest.json'),
                   'membership_manifest_sha256': digest(MEMBER/'manifest.json'),
                   'cloud_input_sha256': digest(INPUT/'cloud-data.parquet')}
    if (OUT/'extraction.json').exists():
        saved = json.loads((OUT/'extraction.json').read_text())
        assert saved['fingerprint'] == fingerprint
        for item in saved['files']:
            assert digest(OUT/item['file']) == item['sha256']
        print('Reused verified complete cone extraction', flush=True)
        return saved
    files = source['files']; assert sum(f['rows'] for f in files) == 2000033276
    jobs = [(i, f, clouds) for i, f in enumerate(files)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        candidates = [x for x in pool.map(inspect_file, jobs) if x[2]]
    print('Conservative native-coordinate bounds:', len(candidates), '/', len(files),
          'files require exact cone testing', flush=True)
    distance_files = {x['source_file']: x for x in baseline['distance_files']}
    change_files = {x['source_file']: x for x in membership['change_files']}
    lookup = pq.read_table(INPUT/'cloud-data.parquet', columns=['source_id', 'probability_lmc', 'probability_smc'])
    order = np.argsort(lookup['source_id'].to_numpy())
    cloud_ids = lookup['source_id'].to_numpy()[order]
    cloud_scores = [lookup[n].to_numpy()[order] for n in ['probability_lmc', 'probability_smc']]
    del lookup, order
    output = []; totals = Counter(native_files_examined=len(files), native_rows_covered=2000033276)
    for number, (index, info, _) in enumerate(candidates, 1):
        guard(OUT)
        path = Path(info['path']); native = pq.ParquetFile(path)
        for field, unit in [('ra', 'deg'), ('dec', 'deg'), ('distance_gspphot', 'pc'), ('parallax', 'mas')]:
            assert native.schema_arrow.field(field).metadata[b'unit'].decode() == unit
        t = native.read(columns=FIELDS, use_threads=False)
        ids = t['source_id'].to_numpy(); assert ids.dtype == np.int64 and np.all(ids[1:] > ids[:-1])
        ra, dec = [t[n].to_numpy() for n in ['ra', 'dec']]
        separation = [angular_separation(ra, dec, c['ra'], c['dec']) for c in clouds]
        flags = [angle <= c['outer_radius'] for angle, c in zip(separation, clouds)]
        assert not np.any(flags[0]&flags[1]), 'Audit cones must be disjoint'
        keep = flags[0]|flags[1]
        totals['native_rows_read'] += len(ids)
        if not keep.any():
            continue
        r = distance_files[info['file']]
        payload = (PARENT/r['distance_file']).read_bytes()
        import hashlib
        assert hashlib.sha256(payload).hexdigest() == r['distance_sha256']
        old = np.frombuffer(payload, dtype='<f8'); assert len(old) == len(ids)
        revised = old.copy(); group = np.zeros(len(ids), dtype=np.int32)
        method = np.zeros(len(ids), dtype=np.uint8); applied = np.zeros(len(ids), dtype=bool)
        has_candidate = np.zeros(len(ids), dtype=bool)
        entry = change_files.get(info['file'])
        if entry:
            assert digest(MEMBER/entry['file']) == entry['sha256']
            patch = pq.read_table(MEMBER/entry['file'])
            patch_ids = patch['source_id'].to_numpy(); pos = np.searchsorted(ids, patch_ids)
            np.testing.assert_array_equal(ids[pos], patch_ids)
            np.testing.assert_array_equal(old[pos], patch['previous_distance_kpc'].to_numpy())
            revised[pos] = patch['applied_distance_kpc'].to_numpy()
            group[pos] = patch['group_id'].to_numpy(); method[pos] = patch['method'].to_numpy()
            applied[pos] = patch['applied'].to_numpy(); has_candidate[pos] = True
        old, revised, group, method, applied, has_candidate = [x[keep] for x in [old, revised, group, method, applied, has_candidate]]
        t = t.filter(pa.array(keep)); a = {n: t[n].to_numpy() for n in FIELDS if n != 'unreliable_astrometry'}
        clear = pc.fill_null(pc.equal(t['unreliable_astrometry'], False), False).to_numpy()
        origin, snr = baseline_origin(a['parallax'].astype(float), a['parallax_error'].astype(float),
                                     a['distance_gspphot'].astype(float)/1000., clear, a['ruwe'])
        assert np.all(np.isfinite(old[origin != 6])&(old[origin != 6] > 0))
        assert np.all(np.isnan(old[origin == 6]))
        np.testing.assert_array_equal(old[origin == 0], a['distance_gspphot'][origin == 0].astype(float)/1000.)
        current = origin.copy()
        current[applied&(method == 1)] = 3; current[applied&(method == 2)] = 4
        current[applied&(method >= 3)] = 5
        cloud = flags[1][keep].astype(np.uint8)
        angle = np.where(cloud == 0, separation[0][keep], separation[1][keep])
        cone_radius = np.array([c['radius'] for c in clouds])[cloud]
        zone = np.where(angle <= 2., 0, np.where(angle <= cone_radius, 1, 2)).astype(np.uint8)
        pos = np.searchsorted(cloud_ids, a['source_id']); found = pos < len(cloud_ids)
        found[found] &= cloud_ids[pos[found]] == a['source_id'][found]
        score = np.full(len(t), np.nan)
        for c in range(2):
            select = found&(cloud == c)
            score[select] = cloud_scores[c][pos[select]]
        reason = np.full(len(t), 7, dtype=np.uint8)
        reason[found] = 6
        reason[found&np.isfinite(score)&(score <= .01)] = 5
        reason[found&np.isfinite(score)&(score > .01)] = 8
        reason[has_candidate&~applied&(method <= 2)] = 3
        reason[has_candidate&~applied&(method >= 3)] = 4
        reason[applied&(method == 1)] = 0; reason[applied&(method == 2)] = 1
        reason[applied&(method >= 3)] = 2
        result = t
        for name, value in {'cloud': cloud, 'angular_separation_deg': angle, 'zone': zone,
                            'baseline_distance_kpc': old, 'corrected_distance_kpc': revised,
                            'baseline_origin': origin, 'distance_origin': current,
                            'membership_reason': reason, 'host_score_in_downloaded_input': score,
                            'membership_group_id': group, 'membership_method': method,
                            'membership_applied': applied, 'parallax_snr': snr,
                            'explicit_clear_astrometry': clear,
                            'native_file_index': np.full(len(t), index, dtype=np.int16)}.items():
            result = result.append_column(name, pa.array(value))
        target = Path('sources')/info['file']; pq.write_table(result, OUT/target, compression='zstd')
        output.append({'file': str(target), 'sha256': digest(OUT/target), 'rows': len(result),
                       'native_file': info['file'], 'native_sha256': info['sha256'],
                       'baseline_distance_sha256': r['distance_sha256'],
                       'membership_patch_sha256': entry['sha256'] if entry else None})
        totals['selected_rows'] += len(result)
        if number % 10 == 0 or number == len(candidates):
            print('Extracted', number, '/', len(candidates), 'native files;', totals['selected_rows'], 'exact sources', flush=True)
    report = {'status': 'complete', 'completed_utc': now(), 'fingerprint': fingerprint,
              'totals': dict(totals), 'conservative_candidate_files': len(candidates),
              'clouds': clouds, 'origins': ORIGINS, 'reasons': REASONS, 'files': output,
              'selection': 'Exact spherical separation: core 0–2 deg; outer cone to 8/5 deg; adjacent control annulus to 12/7.5 deg.',
              'coverage': 'Every pinned native file checked by conservative exact RA/Dec row-group extrema. Missing extrema force inclusion; exact native directions select rows. No ID-pixel approximation and no source sampling.'}
    save(OUT/'extraction.json', report)
    import shutil
    shutil.copyfile(Path(__file__), OUT/'extraction-generator.py')
    return report


def analyse(extraction, clouds):
    # all / stellar; cloud; angular zone; radial range; origin / reason
    origin_counts = np.zeros((2, 2, 3, 4, len(ORIGINS)), dtype=np.int64)
    reason_counts = np.zeros((2, 2, 3, 4, len(REASONS)), dtype=np.int64)
    quality_counts = np.zeros((2, 2, 3, 4, 6), dtype=np.int64)
    hist = np.zeros((2, 2, 4, 192, 400), dtype=np.uint64)
    radial = np.zeros((2, 2, 3, len(ORIGINS), 160), dtype=np.uint64)
    # zero is all sources; the remaining ranges partition finite positive r
    range_labels = ['all_rows_including_unplaced', 'nearer_than_2_kpc', 'inner_beam_2_to_0.8_host', 'at_or_beyond_0.8_host']
    for index, file in enumerate(extraction['files']):
        t = pq.read_table(OUT/file['file']); a = {n: t[n].to_numpy() for n in t.column_names if n != 'unreliable_astrometry'}
        r = a['corrected_distance_kpc']; valid = np.isfinite(r)&(r > 0)
        star = np.isfinite(a['classprob_dsc_combmod_star'])&(a['classprob_dsc_combmod_star'] >= .9)
        threshold = .8*np.array(HOST_DISTANCE)[a['cloud']]
        ranges = [np.ones(len(r), dtype=bool), valid&(r < 2), valid&(r >= 2)&(r < threshold), valid&(r >= threshold)]
        usable = np.isfinite(a['parallax'])&np.isfinite(a['parallax_error'])&(a['parallax_error'] > 0)
        quality = a['explicit_clear_astrometry']&np.isfinite(a['ruwe'])&(a['ruwe'] > 0)&(a['ruwe'] <= 1.4)
        compatible = usable&(np.abs(a['parallax']-1/np.array(HOST_DISTANCE)[a['cloud']]) <= 2*a['parallax_error'])
        q = [usable&(np.abs(a['parallax_snr']) < 2), usable&(a['parallax'] <= 0),
             quality, compatible, ~a['explicit_clear_astrometry'],
             usable&(a['parallax_snr'] >= 10)&quality]
        for population, selection in enumerate([np.ones(len(r), dtype=bool), star]):
            for c, cloud in enumerate(clouds):
                for z in range(3):
                    base = selection&(a['cloud'] == c)&(a['zone'] == z)
                    for j, rm in enumerate(ranges):
                        take = base&rm
                        origin_counts[population, c, z, j] += np.bincount(a['distance_origin'][take], minlength=len(ORIGINS))
                        reason_counts[population, c, z, j] += np.bincount(a['membership_reason'][take], minlength=len(REASONS))
                        quality_counts[population, c, z, j] += [int((take&test).sum()) for test in q]
                    for origin in range(len(ORIGINS)):
                        take = base&valid&(a['distance_origin'] == origin)
                        radial[population, c, z, origin] += np.histogram(r[take], bins=np.arange(161))[0].astype(np.uint64)
                inside = selection&(a['cloud'] == c)&(a['zone'] < 2)&valid
                for panel, test in enumerate([np.ones(len(r), dtype=bool), a['distance_origin'] == 0,
                                               (a['distance_origin'] == 1)|(a['distance_origin'] == 2),
                                               (a['distance_origin'] >= 3)&(a['distance_origin'] <= 5)]):
                    take = inside&test
                    value, _, _ = np.histogram2d(a['b'][take]-cloud['b'], r[take],
                         bins=[np.linspace(-cloud['radius'], cloud['radius'], 193), np.linspace(0, 100, 401)])
                    hist[population, c, panel] += value.astype(np.uint64)
        if index % 20 == 0:
            print('Analysed extracted source files', index+1, '/', len(extraction['files']), flush=True)
    assert int(origin_counts[0, :, :, 0].sum()) == extraction['totals']['selected_rows']
    assert np.array_equal(origin_counts.sum(axis=-1), reason_counts.sum(axis=-1))
    assert np.array_equal(origin_counts[:, :, :, 0, :6].sum(axis=-1), origin_counts[:, :, :, 1:, :6].sum(axis=(-1, -2)))
    np.savez_compressed(OUT/'counts.npz', origins=origin_counts, reasons=reason_counts, quality=quality_counts,
                        distance_angle_images=hist, radial=radial)
    save(OUT/'count-definitions.json', {'population': ['all_source_classifications', 'stellar_probability_ge_0.9'],
        'clouds': ['LMC', 'SMC'], 'zones': ['central_2_degree_core', 'rest_of_8_or_5_degree_cone', 'adjacent_control_annulus'],
        'radial_ranges': range_labels, 'origins': ORIGINS, 'membership_reasons': REASONS,
        'quality_flags_overlapping': ['absolute_parallax_snr_below_2', 'nonpositive_parallax', 'clear_astrometry_and_ruwe_le_1.4',
                                    'parallax_within_2_formal_sigma_of_host', 'astrometry_flag_not_explicitly_clear', 'strong_quality_parallax_snr_ge_10'],
        'note': 'Parallax consistency is not membership proof. The adopted inner-beam interval isolates the apparent foreground part, not true physical foreground.'})
    return origin_counts, reason_counts, quality_counts, hist, radial


def plots(hist, radial, clouds):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.colors import LogNorm
    images = []
    for pop, population in enumerate(['all', 'stellar']):
        fig, axes = plt.subplots(2, 4, figsize=(22, 10), constrained_layout=True)
        maximum = max(10, hist[pop].max())
        for c, cloud in enumerate(clouds):
            for j, title in enumerate(['All corrected placements', 'Native Gaia GSP-Phot', 'Our Galaxy-prior posterior', 'Cloud / cluster member distances']):
                ax = axes[c, j]
                im = ax.imshow(np.ma.masked_equal(hist[pop, c, j], 0), origin='lower', aspect='auto',
                     extent=[0, 100, -cloud['radius'], cloud['radius']], cmap='magma', norm=LogNorm(vmin=1, vmax=maximum), interpolation='nearest')
                ax.axvline(cloud['host_kpc'], color='#00b5c8', lw=1, ls='--')
                ax.axvspan(2, .8*cloud['host_kpc'], color='cyan', alpha=.055)
                ax.set_title(title+f"\n{hist[pop,c,j].sum():,} sources in plotted range", fontsize=10)
                ax.set_xlabel('Assigned heliocentric distance (kpc)')
                if j == 0:
                    ax.set_ylabel(cloud['name']+' · Galactic latitude offset (deg)')
        fig.colorbar(im, ax=axes, label='Sources per distance–angle cell; common logarithmic scale', shrink=.8)
        fig.suptitle('What still forms the Cloud spokes? · '+('all source classifications' if pop == 0 else 'fixed stellar-probability ≥0.9 selection')
                     +'\nComplete cone populations, no sampling or spatial smoothing · dashed lines: adopted Cloud-centre distances', fontsize=13)
        name=f'cloud-beam-distance-origins-{population}.png'; fig.savefig(OUT/name, dpi=160); plt.close(fig); images.append(name)
    fig, axes = plt.subplots(1, 2, figsize=(15, 5), constrained_layout=True)
    centres = np.arange(160)+.5
    for c, cloud in enumerate(clouds):
        ax = axes[c]; radius = np.deg2rad(cloud['radius']); outer = np.deg2rad(cloud['outer_radius'])
        area = 2*np.pi*(1-np.cos(radius))*(180/np.pi)**2
        control_area = 2*np.pi*(np.cos(radius)-np.cos(outer))*(180/np.pi)**2
        counts = radial[0, c, :2].sum(axis=0)
        for indices, label, colour in [([0], 'Native Gaia GSP-Phot', '#d78100'), ([1, 2], 'Our Galaxy posterior', '#396dcd'), ([3, 4, 5], 'Member distances', '#117a65')]:
            ax.stairs(counts[indices].sum(axis=0)/area, np.arange(161), label=label, color=colour)
        control = radial[0, c, 2, :3].sum(axis=0)/control_area
        ax.stairs(control, np.arange(161), color='gray', ls='--', label='Adjacent annulus: native + our posterior')
        ax.axvline(cloud['host_kpc'], color='black', ls=':', lw=1)
        ax.set(xlim=(0, 100), yscale='log', ylim=(.05, None), title=cloud['name']+' direction',
               xlabel='Assigned heliocentric distance (kpc)', ylabel='Sources per square degree per 1-kpc bin')
        ax.legend(fontsize=8)
    fig.suptitle('Residual beam populations versus adjacent sky · all sources, equal angular-area normalisation\nAnnuli are controls, not guaranteed member-free foreground fields', fontsize=11)
    name='cloud-beam-radial-profiles.png'; fig.savefig(OUT/name, dpi=170); plt.close(fig); images.append(name)
    save(OUT/'images.json', {'images': {name: digest(OUT/name) for name in images}, 'source_sampling': False})


def report(extraction, origins, reasons, quality):
    import duckdb
    db = duckdb.connect(); db.execute('SET threads=4'); db.read_parquet(str(OUT/'sources/*.parquet')).create_view('beam_sources')
    query = '''SELECT * EXCLUDE(ranking) FROM (SELECT source_id,cloud,ra,dec,phot_g_mean_mag,
      parallax,parallax_error,parallax_snr,ruwe,distance_gspphot,corrected_distance_kpc,
      distance_origin,membership_reason,host_score_in_downloaded_input,classprob_dsc_combmod_star,
      row_number() OVER(PARTITION BY cloud,distance_origin ORDER BY source_id) AS ranking
      FROM beam_sources WHERE zone=0 AND corrected_distance_kpc>=2
      AND corrected_distance_kpc < CASE cloud WHEN 0 THEN 39.68 ELSE 50.24 END)
      WHERE ranking<=3 ORDER BY cloud,distance_origin,source_id'''
    examples = db.execute(query).to_arrow_table()
    import pyarrow.csv as csv
    csv.write_csv(examples, OUT/'example-residual-source-ids.csv')
    inner_filter = '''zone<2 AND corrected_distance_kpc>=2
        AND corrected_distance_kpc<CASE cloud WHEN 0 THEN 39.68 ELSE 50.24 END'''
    breakdown = db.execute(f'''SELECT cloud,distance_origin,membership_reason,count(*) AS sources,
        count_if(phot_g_mean_mag>20.5) AS fainter_than_classifier_limit,
        count_if(phot_g_mean_mag<=20.5 AND
          (phot_bp_mean_mag IS NULL OR NOT isfinite(phot_bp_mean_mag)
           OR phot_rp_mean_mag IS NULL OR NOT isfinite(phot_rp_mean_mag))) AS bright_missing_bp_rp,
        count_if(NOT isfinite(phot_g_mean_mag) OR phot_g_mean_mag IS NULL) AS missing_g,
        count_if(abs(parallax_snr)<2) AS weak_parallax_snr,
        count_if(parallax_error>CASE cloud WHEN 0 THEN 5/49.6 ELSE 5/62.8 END) AS parallax_error_above_5_times_host_parallax,
        median(phot_g_mean_mag) AS median_g,median(parallax_error) AS median_parallax_error_mas,
        median(pmra) AS median_pmra,median(pmdec) AS median_pmdec
        FROM beam_sources WHERE {inner_filter}
        GROUP BY cloud,distance_origin,membership_reason ORDER BY cloud,distance_origin,membership_reason''').to_arrow_table()
    pq.write_table(breakdown,OUT/'inner-beam-breakdown.parquet',compression='zstd')
    # Confirm whether absent *downloaded* scores are truly absent from the
    # archive table, rather than silently treating an incomplete export as truth.
    archive = OUT/'archive-checks/cloud-finite-low-scores.parquet'
    archive_check = None
    if archive.exists():
        db.read_parquet(str(archive)).create_view('extra_scores')
        db.read_parquet(str(INPUT/'cloud-data.parquet')).create_view('downloaded_scores')
        overlap = db.execute('SELECT count(*) FROM extra_scores JOIN downloaded_scores USING(source_id)').fetchone()[0]
        from astropy.table import Table
        native_total=int(Table.read(OUT/'archive-checks/raw/cloud-table-total.fits')['n'][0])
        downloaded_unique=db.execute('SELECT count(DISTINCT source_id) FROM downloaded_scores').fetchone()[0]
        assert downloaded_unique==23801425
        complete_rows = downloaded_unique+218123-overlap
        assert overlap == 155 and complete_rows == native_total
        extra_inner = db.execute(f'''SELECT b.cloud,count(*) FROM beam_sources b JOIN extra_scores x USING(source_id)
             WHERE b.membership_reason=7 AND {inner_filter} GROUP BY b.cloud''').fetchall()
        archive_check = {'native_table_rows':native_total,'original_downloaded_rows':23801425,
            'finite_low_score_query_rows':218123,'overlap_ids':overlap,'union_rows':complete_rows,
            'previously_missing_low_score_ids_in_inner_beams':{str(c):n for c,n in extra_inner},
            'all_original_and_supplemental_ids_are_native_archive_query_results':True,
            'native_count_result_sha256':digest(OUT/'archive-checks/raw/cloud-table-total.fits'),
            'finite_low_score_query_sha256':digest(archive)}
        save(OUT/'archive-score-coverage.json',archive_check)
    group_names = {g['group_id']:g['name'] for g in json.loads((INPUT/'override-groups.json').read_text())['groups']}
    cluster_groups = db.execute(f'''SELECT cloud,membership_group_id,count(*) AS n FROM beam_sources
        WHERE {inner_filter} AND distance_origin=5 GROUP BY cloud,membership_group_id ORDER BY n DESC''').fetchall()
    save(OUT/'inner-beam-cluster-groups.json',{'groups':[{'cloud':['LMC','SMC'][c],'group_id':g,'name':group_names[g],'sources':n} for c,g,n in cluster_groups]})
    hosts={g['group_id']:g for g in json.loads((INPUT/'override-groups.json').read_text())['groups']}
    cluster_directions=[]
    for gid,radius in [(11,.3),(13,.15)]:
        g=hosts[gid]
        direction=(f"(sin(radians(dec))*sin(radians({g['dec']}))+cos(radians(dec))*"
                   f"cos(radians({g['dec']}))*cos(radians(ra-{g['ra']})))>=cos(radians({radius}))")
        values=db.execute(f'''SELECT CASE WHEN membership_applied AND membership_group_id={gid}
          THEN 'accepted_cluster_members' WHEN distance_origin=2 AND corrected_distance_kpc>{2*g['distance_kpc']}
          THEN 'other_weak_posterior_beyond_twice_cluster_distance' ELSE 'other' END AS population,
          count(*) AS sources,median(pmra) AS median_pmra,median(pmdec) AS median_pmdec,
          median(corrected_distance_kpc) AS median_distance_kpc
          FROM beam_sources WHERE cloud=1 AND {direction} GROUP BY population ORDER BY population''').to_arrow_table().to_pylist()
        cluster_directions.append({'name':g['name'],'radius_deg':radius,'host_distance_kpc':g['distance_kpc'],'populations':values})
    save(OUT/'foreground-cluster-direction-check.json',{'clusters':cluster_directions,
         'note':'Angular masks and median proper motions are population diagnostics, not additional member assignments.'})
    kinematics = db.execute(f'''SELECT cloud,
        CASE WHEN membership_applied AND membership_method<=2 THEN 'applied_Cloud_members'
             WHEN {inner_filter} AND membership_reason=7 THEN 'inner_beam_absent_from_original_Cloud_input'
             ELSE 'other' END AS population,
        count(*) AS sources,median(phot_g_mean_mag) AS median_g,
        median(pmra) AS median_pmra,median(pmdec) AS median_pmdec,
        median(parallax_error) AS median_parallax_error,
        median(parallax_snr) AS median_parallax_snr
        FROM beam_sources WHERE zone=0 GROUP BY cloud,population ORDER BY cloud,population''').to_arrow_table()
    pq.write_table(kinematics,OUT/'core-population-kinematics.parquet',compression='zstd')
    summary = {'status': 'complete', 'completed_utc': now(), 'source_coverage': extraction['totals'],
               'archive_score_coverage':archive_check,'inner_beam_breakdown':breakdown.to_pylist(),
               'core_population_kinematics':kinematics.to_pylist(),
               'foreground_cluster_direction_checks':cluster_directions,'clouds': []}
    body = '# Why the Magellanic-Cloud spokes remain\n\n'
    body += ('Every retained native file was checked using conservative RA/Dec extrema, then exact directions selected the Cloud cones and adjacent annuli. '
             f"The audit contains **{extraction['totals']['selected_rows']:,} exact source IDs**, without sampling. It reads the saved corrected distances and membership patches; no distances were refitted.\n\n")
    body += '![Distance provenance in the Cloud directions](cloud-beam-distance-origins-all.png)\n\n'
    body += ('The columns separate actual distance provenance. Native GSP-Phot is a Gaia pipeline **model distance**, not direct geometry. '
             'The Galaxy-prior column is our code, including posterior draws for the strong-parallax subset. '
             'The membership column uses dedicated Cloud fits or host-distance/depth assumptions. Directions and source identities are native Gaia data.\n\n')
    body += ('The published classifier base sample imposes **G<20.5**. Its scores therefore do not cover every retained source in these directions. '
             'The same paper explicitly describes ordinary GSP-Phot fits converging to foreground Milky Way dwarf solutions for Cloud stars, '
             'and motivates dedicated Cloud-specific refits. [Gaia DR4 Cloud paper, §§2.1 and 6.1.1](https://arxiv.org/abs/2612.04025).\n\n')
    for c, cloud in enumerate(extraction['clouds']):
        inner = origins[0,c,:2,2].sum(axis=0); core = origins[0,c,0,2]
        why = reasons[0,c,:2,2].sum(axis=0); qual = quality[0,c,:2,2].sum(axis=0)
        item = {'name':cloud['name'], 'inner_beam_definition_kpc':[2,.8*cloud['host_kpc']],
                'cone_radius_deg':cloud['radius'], 'inner_beam_sources':int(inner.sum()),
                'inner_beam_distance_origins':dict(zip(ORIGINS,map(int,inner))),
                'central_2_degree_core_origins':dict(zip(ORIGINS,map(int,core))),
                'inner_beam_membership_reasons':dict(zip(REASONS,map(int,why))),
                'inner_beam_quality_counts':dict(zip(['abs_snr_lt2','nonpositive_parallax','clear_flag_and_good_ruwe','formally_host_compatible_2sigma','flag_not_explicitly_clear','strong_quality_snr_ge10'],map(int,qual)))}
        summary['clouds'].append(item)
        details=[row for row in breakdown.to_pylist() if row['cloud']==c]
        absent=[row for row in details if row['membership_reason']==7]
        item['absent_from_original_input_fainter_than_g20_5']=sum(row['fainter_than_classifier_limit'] or 0 for row in absent)
        item['absent_from_original_input_bright_missing_bp_rp']=sum(row['bright_missing_bp_rp'] or 0 for row in absent)
        item['absent_from_original_input_missing_g']=sum(row['missing_g'] or 0 for row in absent)
        body += f"## {cloud['name']} direction\n\n"
        body += (f"The operational inner beam is **2–{.8*cloud['host_kpc']:.2f} kpc**, in the {cloud['radius']:g}° sky cone. "
                 'This is an apparent foreground interval in assigned distance, not a physical membership label.\n\n')
        body += '| Distance provenance | Entire inner beam | Central 2° core |\n| --- | ---: | ---: |\n'
        for i,label in enumerate(ORIGINS):
            body += f'| {label} | {inner[i]:,} | {core[i]:,} |\n'
        body += '\n| Membership-layer disposition in the inner beam | Sources |\n| --- | ---: |\n'
        for i,label in enumerate(REASONS):
            body += f'| {label} | {why[i]:,} |\n'
        body += (f"\n{qual[0]:,} have |parallax S/N|<2; {qual[1]:,} have non-positive parallaxes. "
                 f"{qual[5]:,} meet the strong-quality S/N≥10 control. {qual[3]:,} are within two formal parallax errors of the host parallax. "
                 'These diagnostics overlap, and formal compatibility alone does not establish membership.\n\n')
        body += (f"Of the {why[7]:,} inner-beam sources absent from the original Cloud input, "
                 f"**{item['absent_from_original_input_fainter_than_g20_5']:,} are fainter than G=20.5** "
                 f"and **{item['absent_from_original_input_bright_missing_bp_rp']:,} are brighter but lack BP/RP photometry**. "
                 f"Another {item['absent_from_original_input_missing_g']:,} lack finite G.\n\n")
    if archive_check:
        body += ('The archive-level check counted **24,019,393** rows in the full membership table. '
                 'The previous download plus the additional finite-low-score query exactly cover that count, including 155 overlapping IDs. '
                 f"The newly checked low-score rows contribute **{sum(archive_check['previously_missing_low_score_ids_in_inner_beams'].values()):,}** "
                 'previously unaccounted inner-beam IDs. See [the complete score-coverage check](archive-score-coverage.json).\n\n')
    body+=('## Foreground cluster rays and population kinematics\n\n'
           'Not every apparent Cloud-direction source belongs to a Cloud. The corrected SMC cone contains '
           '106,004 accepted NGC 104 (47 Tuc) members and 13,442 NGC 362 members in the inner-beam interval. '
           'Additional unassigned sources align with those cluster directions.\n\n'
           '| Cluster direction | Angular radius | Accepted cluster distance | Other weak-posterior sources beyond twice that distance | Their median assigned distance |\n'
           '| --- | ---: | ---: | ---: | ---: |\n')
    for g in cluster_directions:
        v=next(x for x in g['populations'] if x['population']=='other_weak_posterior_beyond_twice_cluster_distance')
        body+=f"| {g['name']} | {g['radius_deg']}° | {g['host_distance_kpc']:.2f} kpc | {v['sources']:,} | {v['median_distance_kpc']:.2f} kpc |\n"
    body+=('\nThe unassigned distant populations have proper-motion medians close to the accepted cluster populations; '
           'they are not automatically additional members. The [full cluster-direction check](foreground-cluster-direction-check.json) '
           'retains both medians.\n\n'
           'Within each central 2° Cloud field, the inner-beam population missing from the original membership input has '
           'proper-motion medians close to the corrected Cloud population. Its median formal parallax error is '
           'about 1.07 mas in the LMC field and 0.89 mas in the SMC field, much larger than the expected '
           'Cloud parallaxes of 0.020 and 0.016 mas. This supports a substantial unresolved Cloud population, '
           'while individual memberships remain unvalidated. See [kinematic summaries](core-population-kinematics.parquet).\n\n')
    body += ('![Distance profiles and adjacent controls](cloud-beam-radial-profiles.png)\n\n'
             '[Exact source examples](example-residual-source-ids.csv) · [Machine-readable findings](findings.json) · '
             '[Stellar-only provenance image](cloud-beam-distance-origins-stellar.png) · [Definitions and count arrays](count-definitions.json).\n\n'
             'A missing input score means only that this downloaded membership input supplies no finite host score. '
             'Absence from the downloaded membership query is separately labelled; it is not asserted to prove absence from the complete archive table. '
             'A low score is not proof of Milky Way membership. Do not assign every source in a Cloud direction the Cloud distance.\n')
    # DuckDB count_if uses HUGEINT, which Arrow exposes as Decimal(38,0).
    def decimal_number(value):
        if isinstance(value, Decimal):
            return int(value) if value == value.to_integral_value() else float(value)
        raise TypeError(type(value).__name__)
    summary = json.loads(json.dumps(summary, default=decimal_number, allow_nan=False))
    save(OUT/'findings.json', summary); (OUT/'results.md').write_text(body)
    print(json.dumps(summary,indent=2),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report-existing',action='store_true',help='Rebuild reporting from the sealed, rehashed extraction and count arrays')
    args=parser.parse_args()
    OUT.mkdir(exist_ok=True,parents=True); (OUT/'sources').mkdir(exist_ok=True)
    if args.report_existing:
        extraction=json.loads((OUT/'extraction.json').read_text())
        assert digest(OUT/'extraction-generator.py')==extraction['fingerprint']['script_sha256']
        assert digest(ROOT/'src/starmaps/cloud_beams.py')==extraction['fingerprint']['module_sha256']
        for item in extraction['files']:
            assert digest(OUT/item['file'])==item['sha256']
        counts=np.load(OUT/'counts.npz')
        report(extraction,counts['origins'],counts['reasons'],counts['quality'])
        return
    clouds=definitions(); extraction=extract(clouds)
    origins,reasons,quality,hist,radial=analyse(extraction,clouds)
    plots(hist,radial,clouds); report(extraction,origins,reasons,quality)


if __name__ == '__main__':
    main()

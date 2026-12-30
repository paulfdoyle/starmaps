#!/usr/bin/env python3
"""Independent native-parent, global-prefix, quality-cut and GPU verification."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
import duckdb
import numpy as np
import pyarrow.ipc as ipc
from astropy.coordinates import SkyCoord
from astropy import units as u
from starmaps.hipparcos_download import file_sha256


def quote(path):
    return "'"+str(path).replace("'", "''")+"'"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=ROOT/'data/processed/candidates/galaxy-preview/archive-population-v1')
    parser.add_argument('--archive', type=Path, default=ROOT/'data/raw/candidates/gaia-archive-v1')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    pinned = args.output/'pinned-cache'
    pinned.mkdir()
    for _ in range(10):
        try:
            pointer = json.loads((args.cache/'latest.json').read_text())
            raw = (args.cache/pointer['snapshot']).read_bytes()
            manifest = json.loads(raw)
            os.link(args.cache/manifest['arrow'], pinned/manifest['arrow'])
            break
        except FileNotFoundError:
            continue
    else:
        raise RuntimeError('No stable published population generation')
    (pinned/pointer['snapshot']).write_bytes(raw)
    (pinned/'latest.json').write_text(json.dumps(pointer))
    assert file_sha256(pinned/pointer['snapshot']) == pointer['sha256']
    assert file_sha256(pinned/manifest['arrow']) == manifest['arrow_sha256']
    state = manifest['state']
    summary = state['summary']
    assert summary['policy'] == 'gaia_dr4_gspphot_ordered_interval_global_random_prefix_v1'
    table = ipc.open_file(pinned/manifest['arrow']).read_all()
    ids = table['source_id'].to_numpy()
    ranks = table['random_index'].to_numpy()
    assert len(table) == min(summary['valid_3d_rows'], summary['max_points'])
    assert len(np.unique(ids)) == len(ids)
    assert np.all((ranks[1:] > ranks[:-1]) | ((ranks[1:] == ranks[:-1]) & (ids[1:] > ids[:-1])))
    assert np.all(table['population'].to_numpy() == summary['valid_3d_rows'])
    assert np.all(table['sample_rows'].to_numpy() == len(table))
    for field in ['distance_pc', 'lower_pc', 'upper_pc']:
        assert table.schema.field(field).metadata[b'unit'] == b'pc'
    assert table.schema.field('parallax_error_mas').metadata[b'unit'] == b'mas'
    c = duckdb.connect()
    c.execute("SET memory_limit='2GB'")
    c.execute("SET max_temp_directory_size='4GB'")
    c.execute('SET threads=2')
    c.register('chosen', table)
    files = {p.name: p for p in args.archive.glob('worker-*/retained/*.parquet')}
    counts = np.zeros(7, dtype=np.int64)
    for region, proofs in state['evidence'].items():
        paths = {'source': [], 'ap': []}
        for proof in proofs:
            path = files[proof['file']]
            assert path.stat().st_size == proof['bytes'] and file_sha256(path) == proof['sha256']
            paths[proof['entry']['product']].append(path)
        for kind in ['source', 'ap']:
            c.execute('CREATE OR REPLACE TEMP VIEW '+('src' if kind == 'source' else 'ap')+
                      ' AS SELECT * FROM read_parquet(['+','.join(map(quote, paths[kind]))+'],union_by_name=true)')
        native = c.execute('SELECT (SELECT count(*) FROM src),(SELECT count(*) FROM ap),'
                           '(SELECT count(*) FROM src JOIN ap USING(source_id))').fetchone()
        counts[:3] += native
        valid = '''src.classprob_dsc_combmod_star>=0.9 AND isfinite(src.classprob_dsc_combmod_star)
          AND isfinite(src.ra) AND src.ra>=0 AND src.ra<360 AND isfinite(src.dec) AND src.dec BETWEEN -90 AND 90
          AND isfinite(ap.distance_gspphot) AND ap.distance_gspphot>0
          AND src.distance_gspphot=ap.distance_gspphot AND src.ref_epoch=2017.5
          AND isfinite(ap.distance_gspphot_lower) AND isfinite(ap.distance_gspphot_upper)
          AND ap.distance_gspphot_lower>0 AND ap.distance_gspphot_lower<=ap.distance_gspphot
          AND ap.distance_gspphot<=ap.distance_gspphot_upper'''
        parent, prefix, missing = c.execute(f'''SELECT count(*),
          count(*) FILTER(WHERE src.random_index<? OR (src.random_index=? AND src.source_id<=?)),
          count(*) FILTER(WHERE (src.random_index<? OR (src.random_index=? AND src.source_id<=?)) AND chosen.source_id IS NULL)
          FROM src JOIN ap USING(source_id) LEFT JOIN chosen ON src.source_id=chosen.source_id WHERE {valid}''',
          [int(ranks[-1]), int(ranks[-1]), int(ids[-1])]*2).fetchone()
        assert missing == 0
        counts[3:6] += [parent, prefix, missing]
        matches = [('ra_deg','src.ra'),('dec_deg','src.dec'),('random_index','src.random_index'),
                   ('distance_pc','ap.distance_gspphot'),('lower_pc','ap.distance_gspphot_lower'),('upper_pc','ap.distance_gspphot_upper'),
                   ('g_mag','src.phot_g_mean_mag'),('bp_mag','src.phot_bp_mean_mag'),('rp_mag','src.phot_rp_mean_mag'),
                   ('parallax_mas','src.parallax'),('parallax_error_mas','src.parallax_error'),
                   ('ra_error_mas','src.ra_error'),('dec_error_mas','src.dec_error'),
                   ('native_type','ap.spectraltype_espels'),('type_flag','CAST(ap.flags_espels_spectraltype AS VARCHAR)'),
                   ('type_mode','CAST(ap.spectraltype_espels_processmode AS VARCHAR)')]
        mismatch = ' OR '.join(f'ch.{a} IS DISTINCT FROM {b}' for a,b in matches)
        rows, bad = c.execute(f'''SELECT count(*),count(*) FILTER(WHERE {mismatch})
          FROM chosen ch JOIN src ON ch.source_id=src.source_id JOIN ap ON ch.source_id=ap.source_id WHERE ch.region=?''', [region]).fetchone()
        assert bad == 0
        counts[6] += rows
        print(f'Verified native region {region}: {parent:,} eligible, {rows:,} prefix points', flush=True)
    assert counts.tolist() == [summary['source_rows'], summary['ap_rows'], summary['joined_rows'],
                               summary['valid_3d_rows'], len(table), 0, len(table)]
    assert counts[1]-counts[2] == summary['ap_only_rows']
    c.close()
    d = table['distance_pc'].to_numpy()
    lo, hi = [table[n].to_numpy() for n in ['lower_pc','upper_pc']]
    p, e = [table[n].to_numpy() for n in ['parallax_mas','parallax_error_mas']]
    interval = (hi-lo)/(2*d) <= .2
    with np.errstate(divide='ignore', invalid='ignore'):
        parallax = np.isfinite(p) & np.isfinite(e) & (e>0) & (p/e>=10)
    kinds = np.array(table['native_type'].to_pylist(), dtype=object)
    presets = [('all', [], np.ones(len(d), dtype=bool)),
               ('interval20', ['--max-distance-half-width','.2'], interval),
               ('parallax10', ['--min-parallax-snr','10'], parallax),
               ('both', ['--max-distance-half-width','.2','--min-parallax-snr','10'], interval & parallax),
               ('type-and-quality', ['--star-type','K','--max-distance-half-width','.2'], interval & (kinds=='K'))]
    binary = str(ROOT/'target/release/starmaps-app')
    base = [binary,'--catalogue','galaxy-preview','--archive-cache',str(pinned),'--galaxy-data','archive','--gc-radius-kpc','all']
    selected = {}
    for name, flags, mask in presets:
        path = args.output/(name+'-audit.json')
        subprocess.run(base+flags+['--max-stars','50000','--audit',str(path)], cwd=ROOT, check=True, timeout=120)
        report = json.loads(path.read_text())
        expected = ids[mask][:50000]
        assert report['requested_scene']['ids'] == [str(i) for i in expected]
        assert report['requested_scene']['eligible'] == int(mask.sum())
        assert report['galaxy_distribution'] == 'population_random_prefix'
        selected[name] = {'eligible_retained_sample': int(mask.sum()), 'verified_draw_prefix': len(expected)}
    sky = SkyCoord(ra=table['ra_deg'].to_numpy()*u.deg,dec=table['dec_deg'].to_numpy()*u.deg,distance=d*u.pc)
    icrs = sky.cartesian.xyz.to_value(u.pc)
    lookup = {str(v): i for i,v in enumerate(ids)}
    captures = {}
    for name, flags in [('face-on',[]), ('edge-on',['--galaxy-edge-on']),
                        ('quality-both',['--max-distance-half-width','.2','--min-parallax-snr','10'])]:
        image = args.output/(name+'.png')
        subprocess.run(base+flags+['--max-stars','200000','--smoke-screenshot',str(image)], cwd=ROOT, check=True, timeout=180)
        frame = json.loads(image.with_suffix('.json').read_text())
        assert frame['archive']['fingerprint'] == summary['fingerprint'] and not frame['include_nearby_core']
        assert not frame['density_overlay']['enabled'] and frame['clip_shape']=='rectangle'
        pivot = np.array(frame['orbit_target_icrs_pc'])
        reference = SkyCoord(l=0*u.deg,b=0*u.deg,distance=8200*u.pc,frame='galactic').icrs.cartesian.xyz.to_value(u.pc)
        np.testing.assert_allclose(pivot, reference, atol=1e-6)
        x,y,z = np.array(frame['camera_rows']) @ (icrs-pivot[:,None])
        left,top,w,h = frame['plot_rect']
        depth = 3*frame['view_scale_pc']+z
        xy = np.array([left+w/2+x*min(w,h)*1.32/depth,top+h/2+y*min(w,h)*1.32/depth])
        errors = [float(np.max(np.abs(xy[:,lookup[g['id']]]-g['logical_xy']))) for g in frame['glyph_checks']]
        assert len(errors)==64 and max(errors)<.003
        captures[name] = {'selected':frame['scene_records'],'on_screen':frame['on_screen_glyphs'],
                          'max_projection_error_logical_px':max(errors),'centre_camera_unchanged':True}
    xyz = sky.galactic.cartesian.xyz.to_value(u.kpc)
    xyz[0]-=8.2
    sample_bands = np.array(summary['galactocentric_band_point_rows'])
    probability = np.array(summary['galactocentric_band_parent_rows'])/summary['valid_3d_rows']
    sigma = np.sqrt(len(table)*probability*(1-probability)*(summary['valid_3d_rows']-len(table))/max(1,summary['valid_3d_rows']-1))
    zscore = np.abs(sample_bands-len(table)*probability)/np.maximum(1,sigma)
    assert zscore.max()<6
    result = {'status':'verified_exact_population_prefix_native_values_quality_filters_and_GPU',
              'summary':summary,'native_parent_and_prefix_counts':counts.tolist(),
              'every_retained_native_measurement_exact':True,'exact_global_prefix_without_missing_native_ids':True,
              'quality_filters_before_draw_budget':selected,'captures':captures,
              'max_Galactocentric_band_sampling_deviation_sigma':float(zscore.max()),
              'population_sample_fraction_abs_z_below_1_kpc':float((abs(xyz[2])<1).mean()),
              'population_sample_fraction_within_5_kpc_of_sun':float((d<5000).mean()),
              'limits':'Represents only eligible classified model-distance candidates in processed native regions. Formal cuts do not remove all distance bias; no fabricated stars or inverse-parallax substitution.'}
    (args.output/'verification.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k!='summary'},indent=2))


if __name__=='__main__':
    main()

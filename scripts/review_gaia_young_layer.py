#!/usr/bin/env python3
"""Verify the complete selected union, compare profiles and check real Rust glyphs."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

import duckdb
import numpy as np
import pyarrow.parquet as pq
from astropy.coordinates import SkyCoord
from astropy import units as u

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from starmaps.hipparcos_download import file_sha256
from starmaps.gaia_async import durable_json

PROFILES=['nearby_ob_candidates','younger_hot_candidates','parallax_snr10','model_age_upper_200myr','next_best_parameters']
PROTECTED=['data/processed/catalogue_sources.json','data/processed/updated_merged_star_exo_data.json','data/raw/heasarc_bsc5p.tdat.gz']


def verify_glyph_pixels(out,name):
    from PIL import Image
    frame=json.loads((out/(name+'.json')).read_text())
    pixels=np.asarray(Image.open(out/(name+'.png')).convert('RGB'))
    scale=frame['pixels_per_point']
    peaks=[]
    for point in frame['glyph_checks']:
        x,y=np.rint(np.array(point['logical_xy'])*scale).astype(int)
        patch=pixels[max(0,y-4):y+5,max(0,x-4):x+5]
        assert patch.size and int(patch.max())>35, ('No rendered star near expected glyph',point['id'])
        peaks.append(int(patch.max()))
    assert peaks
    return {'checked_png_glyph_neighbourhoods':len(peaks),'minimum_peak_channel':min(peaks),
            'scope':'Actual GPU PNG pixels near each audited star centre; overlapping glyphs may share pixels.'}


def review(cache,out,captures):
    out.mkdir(parents=True,exist_ok=True)
    assert shutil.disk_usage(out).free>=20*2**30
    protected={name:file_sha256(ROOT/name) for name in PROTECTED}
    m=json.loads((cache/'manifest.json').read_text())
    assert m['status']=='verified' and m['catalogue']=='gaia-dr4'
    path=cache/m['file'];assert file_sha256(path)==m['sha256']
    parent=json.loads(Path(m['parent_manifest']).read_text())
    assert file_sha256(m['parent_manifest'])==m['parent_manifest_sha256']
    table=pq.read_table(path)
    assert len(table)==m['rows'] and len(set(table['source_id'].to_pylist()))==len(table)
    c=duckdb.connect();c.execute("SET memory_limit='2GB'");c.execute('SET threads=2');c.execute("SET max_temp_directory_size='1GB'")
    c.register('layer',table)
    quoted=','.join("'"+p['path'].replace("'","''")+"'" for p in parent['files'])
    c.execute('CREATE VIEW parent AS SELECT * FROM read_parquet(['+quoted+'])')
    union=' OR '.join(PROFILES)
    assert c.execute('SELECT count(*) FROM (SELECT source_id FROM parent WHERE '+union+' EXCEPT SELECT source_id FROM layer)').fetchone()[0]==0
    assert c.execute('SELECT count(*) FROM (SELECT source_id FROM layer EXCEPT SELECT source_id FROM parent WHERE '+union+')').fetchone()[0]==0
    differences=' OR '.join('p.'+name+' IS DISTINCT FROM l.'+name for name in table.schema.names)
    assert c.execute('SELECT count(*) FROM parent p JOIN layer l USING(source_id) WHERE '+differences).fetchone()[0]==0
    native_schema=pq.read_schema(parent['files'][0]['path'])
    for field in native_schema:
        assert table.schema.field(field.name).equals(field,check_metadata=True)
    summaries={}
    coords=SkyCoord(ra=table['s_ra'].to_numpy()*u.deg,dec=table['s_dec'].to_numpy()*u.deg,
                    distance=table['a_distance_gspphot'].to_numpy()*u.pc)
    xyz=coords.galactic.cartesian.xyz.to_value(u.kpc)
    derived=np.array([table['galactic_'+a+'_pc'].to_numpy()/1000 for a in ['x','y','z']]);derived[0]+=8.2
    error=float(np.max(abs(xyz-derived)));assert error<1e-9
    distance=table['a_distance_gspphot'].to_numpy().astype(np.float64)/1000
    alternate=table['inverse_corrected_parallax_high_snr_pc'].to_numpy().astype(np.float64)/1000
    for name in PROFILES:
        mask=table[name].to_numpy();assert int(mask.sum())==m['profiles'][name]
        shifted=xyz[:,mask]*(alternate[mask]/distance[mask])
        delta=np.linalg.norm(shifted-xyz[:,mask],axis=0)*1000
        summaries[name]={'rows':int(mask.sum()),'within_1_2_3_5_kpc':[int(np.sum(distance[mask]<=r)) for r in [1,2,3,5]],
            'median_distance_kpc':float(np.median(distance[mask])),
            'parallax_model_displacement_p50_p90_pc':np.quantile(delta,[.5,.9]).tolist(),
            'native_spectral_classes':dict(zip(*[a.tolist() for a in np.unique(np.array(table['a_spectraltype_espels'].to_pylist())[mask],return_counts=True)]))}
    plots(table,xyz,out,summaries)
    result={'status':'verified_complete_young_layer_native_values_membership_and_coordinates',
        'publication_manifest_sha256':file_sha256(cache/'manifest.json'),'published_union_rows':len(table),
        'all_110_native_and_derived_columns_types_units_nulls_match':True,'missing_or_extra_union_ids':0,
        'max_independent_coordinate_error_kpc':error,'profiles':summaries,
        'scope':'Nearby candidate profiles. Selection truncates distance and height; not volume complete. Parallax comparison shares Gaia inputs.',
        'published_map_reference':{'url':'https://arxiv.org/html/2206.06207v3','figures':[12,13],
            'coordinate_convention':'Sun at (0,0), x toward GC, y toward l=90 degrees; kpc',
            'comparison':'Qualitative morphology and selection sensitivity only; different release, cuts and distance inference; no numerical arm-match claim.'}}
    if captures:
        binary=ROOT/'target/release/starmaps-app'
        ids=table['source_id'].to_pylist();lookup={str(value):i for i,value in enumerate(ids)}
        checks={}
        base=[str(binary),'--catalogue','galaxy-preview','--galaxy-data','young','--young-cache',str(cache),
              '--max-stars','300000','--gc-radius-kpc','all']
        for profile in PROFILES:
            path=out/(profile+'-audit.json')
            subprocess.run(base+['--young-profile',profile,'--audit',str(path)],check=True,cwd=ROOT,timeout=120)
            audit=json.loads(path.read_text())
            expected={str(value) for value,keep in zip(ids,table[profile].to_pylist()) if keep}
            assert set(audit['requested_scene']['ids'])==expected
            assert audit['requested_scene']['rows']==audit['requested_scene']['eligible']==len(expected)
            assert audit['young_layer']['sha256']==m['sha256'] and audit['galaxy_display']['sky_quotas_applied'] is False
        budget_path=out/'budget-97-audit.json'
        subprocess.run(base+['--max-stars','97','--audit',str(budget_path)],check=True,cwd=ROOT,timeout=120)
        limited=json.loads(budget_path.read_text())['requested_scene']
        primary={str(value) for value,keep in zip(ids,table['younger_hot_candidates'].to_pylist()) if keep}
        assert limited['rows']==len(set(limited['ids']))==97
        assert limited['eligible']==len(primary) and set(limited['ids'])<=primary
        result['draw_budget_97_verification']={'selected_profile_rows':len(primary),'drawn_rows':97,'only_qualifying_real_ids':True}
        for name,flags in [('hotter-face',[]),('hotter-edge',['--galaxy-edge-on']),('broader-face',['--young-profile','nearby_ob_candidates'])]:
            image=out/(name+'.png')
            subprocess.run(base+flags+['--smoke-screenshot',str(image)],check=True,cwd=ROOT,timeout=180)
            frame=json.loads(image.with_suffix('.json').read_text())
            profile=frame['young_profile'];expected=m['profiles'][profile]
            assert frame['scene_records']==frame['eligible']==frame['on_screen_glyphs']==expected
            assert frame['young_layer']['sha256']==m['sha256'] and frame['clip_shape']=='rectangle'
            assert not frame['density_overlay']['enabled'] and not frame['include_nearby_core']
            assert frame['auto_refresh_enabled'] is False
            camera=np.array(frame['camera_rows']);pivot=np.array(frame['orbit_target_icrs_pc']);left,top,w,h=frame['plot_rect']
            errors=[]
            for point in frame['glyph_checks']:
                i=lookup[point['id']];assert table[profile][i].as_py() and point['layer']=='young_tracer_candidate'
                x,y,z=camera@(coords.cartesian.xyz.to_value(u.pc)[:,i]-pivot)
                depth=3*frame['view_scale_pc']+z
                xy=np.array([left+w/2+x*min(w,h)*1.32/depth,top+h/2+y*min(w,h)*1.32/depth])
                errors.append(float(np.max(abs(xy-point['logical_xy']))))
            assert errors and max(errors)<.003
            checks[name]={'selected_and_drawn_individual_stars':expected,'glyph_positions_checked':len(errors),
                          'max_projection_error_logical_px':max(errors),**verify_glyph_pixels(out,name)}
        image=out/'current-default.png'
        subprocess.run([str(binary),'--smoke-screenshot',str(image)],check=True,cwd=ROOT,timeout=120)
        assert json.loads(image.with_suffix('.json').read_text())['catalogue']=='legacy'
        result['rust_profiles_and_gpu_projection']=checks
        result['normal_startup_verified_current']=True
    assert protected=={name:file_sha256(ROOT/name) for name in PROTECTED}
    assert json.loads((ROOT/'data/processed/catalogue_sources.json').read_text())['active_app_default']=='legacy'
    result.update(protected_hashes=protected,current_default='legacy',free_gib=shutil.disk_usage(out).free/2**30)
    assert result['free_gib']>=10
    durable_json(out/'layer-verification.json',result)
    print(json.dumps(result,indent=2))


def plots(table,xyz,out,stats):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    for title,filename,panels in [
        ('Gaia DR4 nearby young-tracer candidates · selection sensitivity','profile-comparison.png',
         [(PROFILES[0],1,'Broader hot O/B/A'),(PROFILES[1],1,'Hotter proxy'),(PROFILES[2],1,'Parallax S/N ≥10'),(PROFILES[3],1,'Model-age upper ≤200 Myr')]),
        ('Gaia DR4 individual stars · face-on and edge-on','face-edge-individual.png',
         [(PROFILES[0],1,'Broader hot O/B/A · face-on'),(PROFILES[1],1,'Hotter proxy · face-on'),(PROFILES[0],2,'Broader hot O/B/A · edge-on'),(PROFILES[1],2,'Hotter proxy · edge-on')])]:
        fig,axes=plt.subplots(2,2,figsize=(11,9),constrained_layout=True)
        for ax,(profile,axis,label) in zip(axes.flat,panels):
            selected=table[profile].to_numpy();x,y=xyz[0,selected],xyz[axis,selected]
            ax.scatter(x,y,s=.35 if len(x)>50000 else 1,c='#77caff',alpha=.65,linewidths=0,rasterized=True)
            ax.scatter([0],[0],marker='*',s=90,c='#ffe064',edgecolors='black',linewidths=.5,label='Sun')
            ax.set_facecolor('#060a0e');ax.set(xlim=(-5.5,5.5),ylim=(-5.5,5.5) if axis==1 else (-.35,.35),
                xlabel='Heliocentric Galactic x (kpc)',ylabel=f'Galactic {"y" if axis==1 else "z"} (kpc)',title=f'{label} · {stats[profile]["rows"]:,} measured sources')
            if axis==1:ax.set_aspect('equal')
            ax.annotate('GC direction →',xy=(5.3,0),ha='right',va='bottom',color='#cccccc',fontsize=8)
            ax.legend(loc='upper left',fontsize=8);ax.grid(alpha=.1)
        fig.suptitle(title)
        fig.supxlabel('Native GSP-Phot median distances ≤5 kpc; |z|<300 pc is a selection cut, not a measured scale height.\n'
                      'Same x/y orientation as published Gaia Fig. 12. Individual points; no fitted arms, smoothing or population correction.',fontsize=9)
        fig.savefig(out/filename,dpi=180);plt.close(fig)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--cache',type=Path,default=ROOT/'data/processed/candidates/gaia-young-layer/v1')
    p.add_argument('--output',type=Path,default=ROOT/'data/processed/gaia-young-verification/layer-20261225')
    p.add_argument('--capture',action='store_true')
    a=p.parse_args();review(a.cache.resolve(),a.output.resolve(),a.capture)

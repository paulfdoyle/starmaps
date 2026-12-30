#!/usr/bin/env python3
"""Independent native-table, local Gaia comparison and Rust overlay verification."""
import argparse
from collections import Counter
import json
from pathlib import Path
import shutil
import subprocess
import sys

import numpy as np
import pyarrow.parquet as pq
from astropy.coordinates import SkyCoord
from astropy import units as u

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from starmaps.maser_tracers import WORK,parse_reid,parse_vera
from starmaps.hipparcos_download import file_sha256
from starmaps.gaia_async import durable_json

PROTECTED={'data/processed/catalogue_sources.json':'f99ef295613f7f33f9e42137629da0cfd9eae0a79d01af5cd21bf15a1fc55df8',
 'data/processed/updated_merged_star_exo_data.json':'424bdc9a15e285b4370b68e146f6dcdd076e68d90866a1e94b774a5aaa5e72d8',
 'data/raw/heasarc_bsc5p.tdat.gz':'122628cde2d8bedf7e16ddf5f888167ac58c04b5592d6155408ce297f3073931'}
YOUNG=ROOT/'data/processed/candidates/gaia-young-layer/v1'


def selected(rows,catalogue,min_snr=5):
    return [r for r in rows if r['catalogue']==catalogue and r['position_icrs_pc'] is not None
            and r['parallax_snr']>=min_snr and (catalogue!='vera2020' or r['native_type']=='SFR')]


def galactic(rows):
    c=SkyCoord(ra=np.array([r['ra_deg'] for r in rows])*u.deg,dec=np.array([r['dec_deg'] for r in rows])*u.deg,
               distance=np.array([r['distance_pc'] for r in rows])*u.pc)
    xyz=c.galactic.cartesian.xyz.to_value(u.kpc);xyz[0]-=8.2
    return xyz


def review(work,out,capture):
    out.mkdir(parents=True,exist_ok=True);assert shutil.disk_usage(out).free>=20*2**30
    for name,digest in PROTECTED.items():assert file_sha256(ROOT/name)==digest
    cache=work/'processed/v1';manifest=json.loads((cache/'manifest.json').read_text())
    for name,receipt in manifest['raw_sources'].items():
        path=work/'raw'/name;assert file_sha256(path)==receipt['sha256'] and path.stat().st_size==receipt['bytes']
    assert file_sha256(cache/'tracers.json')==manifest['sha256']
    rows=json.loads((cache/'tracers.json').read_text())['entries']
    assert len(rows)==len({r['id'] for r in rows})==298
    for cat,source in [('reid2019',parse_reid(work/'raw/reid2019-mrt.txt')),
                       ('vera2020',parse_vera(work/'raw/vera2020-publisher.html',work/'raw/vera2020-arxiv-source.tar.gz'))]:
        native=pq.read_table(cache/(cat+'-native.parquet'))
        assert native.equals(source,check_metadata=True)
        assert len(native)==manifest['catalogue_rows'][cat]
        assert file_sha256(cache/(cat+'-native.parquet'))==manifest['native_files'][cat]['sha256']
    # Independent Angle conversion, inverse-parallax arithmetic and XYZ checks.
    geometry_error=0.
    for r in rows:
        sky=SkyCoord(ra=r['ra_hms'],dec=r['dec_dms'],unit=(u.hourangle,u.deg),frame='icrs')
        assert abs(sky.ra.deg-r['ra_deg'])<1e-12 and abs(sky.dec.deg-r['dec_deg'])<1e-12
        p,e=r['parallax_mas'],r['parallax_error_mas']
        if p is None or e is None or p<=0 or e<=0:
            assert r['distance_pc'] is r['position_icrs_pc'] is None
            continue
        assert r['distance_pc']==1000/p and r['lower_pc']==1000/(p+e)
        assert r['upper_pc']==(1000/(p-e) if p>e else None)
        ref=SkyCoord(ra=sky.ra,dec=sky.dec,distance=(1000/p)*u.pc).cartesian.xyz.to_value(u.pc)
        geometry_error=max(geometry_error,float(np.max(abs(ref-r['position_icrs_pc']))))
    assert geometry_error<1e-7
    ym=json.loads((YOUNG/'manifest.json').read_text());assert file_sha256(YOUNG/ym['file'])==ym['sha256']
    table=pq.read_table(YOUNG/ym['file']);keep=table['younger_hot_candidates'].to_numpy();t=table.filter(keep)
    g=SkyCoord(ra=t['s_ra'].to_numpy()*u.deg,dec=t['s_dec'].to_numpy()*u.deg,
               distance=t['a_distance_gspphot'].to_numpy()*u.pc).galactic.cartesian.xyz.to_value(u.kpc);g[0]-=8.2
    assert len(t)==12842
    result={'status':'verified_native_radio_tracers_and_separate_Gaia_comparison','publication_sha256':manifest['sha256'],
        'catalogue_entry_counts':manifest['catalogue_rows'],'vera_native_types':manifest['vera_native_types'],
        'unknown_distance_entries_retained':manifest['unknown_distance_rows'],
        'native_tables_all_values_types_units_nulls_and_reference_metadata_preserved':True,
        'max_independent_coordinate_error_pc':geometry_error,'young_profile_rows':len(t),
        'young_publication_sha256':ym['sha256'],'catalogues':{}}
    proximity=[]
    for cat in ['reid2019','vera2020']:
        radio=selected(rows,cat);xyz=galactic(radio)
        distance=np.array([r['distance_pc']/1000 for r in radio])
        local=(distance<=5)&(abs(xyz[2])<.3)
        nearest=[]
        for r,v in zip(np.array(radio,dtype=object)[local],xyz[:,local].T):
            sep=float(np.sqrt(np.min(np.sum((g-v[:,None])**2,axis=0)))*1000)
            nearest.append(sep)
            proximity.append({'radio_entry':r['id'],'name':r['name'],'published_arm':r['native_arm'],
                              'nearest_hotter_Gaia_point_separation_pc':sep,
                              'interpretation':'Population proximity only; no physical-object identity match or new Gaia arm assignment'})
        l=np.arctan2(xyz[1],xyz[0]+8.2)%(2*np.pi)
        stats={'selected_parallax_snr5':len(radio),'source_distance_range_kpc':[float(distance.min()),float(distance.max())],
            'within_5_kpc_of_sun':int(np.sum(distance<=5)),
            'within_Gaia_layer_5kpc_abs_z300pc':int(local.sum()),
            'beyond_GC_plane_x_positive':int(np.sum(xyz[0]>0)),
            'longitude_quadrants':np.bincount((l/(np.pi/2)).astype(int),minlength=4).tolist(),
            'nearby_region_nearest_Gaia_point_p16_p50_p84_pc':np.quantile(nearest,[.16,.5,.84]).tolist(),
            'nearby_regions_with_Gaia_point_within_100pc':int(np.sum(np.array(nearest)<=100)),
            'native_arm_counts':dict(Counter(r['native_arm'] or 'not supplied' for r in radio))}
        result['catalogues'][cat]=stats
    durable_json(out/'population-proximity-not-identity.json',proximity)
    plot_comparison(rows,g,out)
    if capture:
        binary=ROOT/'target/release/starmaps-app'
        base=[str(binary),'--catalogue','galaxy-preview','--galaxy-data','young','--max-stars','300000','--gc-radius-kpc','all']
        baseline=out/'gaia-alone-audit.json'
        subprocess.run(base+['--audit',str(baseline)],check=True,cwd=ROOT,timeout=120)
        gaia=json.loads(baseline.read_text())['requested_scene']['ids'];assert len(gaia)==12842
        for cat in ['reid2019','vera2020']:
            path=out/(cat+'-audit.json');cmd=base+['--maser-tracers','--maser-cache',str(cache),'--maser-catalogue',cat]
            subprocess.run(cmd+['--audit',str(path)],check=True,cwd=ROOT,timeout=120)
            audit=json.loads(path.read_text());assert audit['requested_scene']['ids']==gaia
            assert set(audit['radio_tracers']['ids'])=={r['id'] for r in selected(rows,cat)}
        captures={}
        for name,extra in [('global-face',['--galaxy-focus','core','--view-scale','22000']),
                           ('global-edge',['--galaxy-focus','core','--view-scale','22000','--galaxy-edge-on']),
                           ('nearby-face',[]),('vera-nearby',['--maser-catalogue','vera2020'])]:
            image=out/(name+'.png')
            subprocess.run(base+['--maser-tracers','--maser-cache',str(cache)]+extra+['--smoke-screenshot',str(image)],
                           check=True,cwd=ROOT,timeout=180)
            frame=json.loads(image.with_suffix('.json').read_text());radio=frame['radio_tracers']
            assert frame['scene_records']==frame['eligible']==12842 and frame['clip_shape']=='rectangle'
            assert radio['selected_entries']==len(selected(rows,radio['catalogue']))
            assert radio['publications_are_alternatives_not_added'] and radio['gaia_star_count_unchanged']
            camera=np.array(frame['camera_rows']);pivot=np.array(frame['orbit_target_icrs_pc']);left,top,w,h=frame['plot_rect']
            byid={r['id']:r for r in rows};errors=[]
            from PIL import Image
            pixels=np.asarray(Image.open(image).convert('RGB'));scale=frame['pixels_per_point']
            for point in radio['glyph_checks']:
                r=byid[point['id']];assert r['catalogue']==radio['catalogue']
                reference=SkyCoord(ra=r['ra_deg']*u.deg,dec=r['dec_deg']*u.deg,distance=r['distance_pc']*u.pc).cartesian.xyz.value
                x,y,z=camera@(reference-pivot);depth=3*frame['view_scale_pc']+z
                expected=np.array([left+w/2+x*min(w,h)*1.32/depth,top+h/2+y*min(w,h)*1.32/depth])
                errors.append(float(np.max(abs(expected-point['logical_xy']))))
                px,py=np.rint(np.array(point['logical_xy'])*scale).astype(int)
                patch=pixels[max(0,py-12):py+13,max(0,px-12):px+13];assert patch.size and int(patch.max())>70
            assert errors and max(errors)<.003
            if name.startswith('global'):assert radio['on_screen_markers']==radio['selected_entries']
            captures[name]={'selected_radio':radio['selected_entries'],'on_screen_radio':radio['on_screen_markers'],
                            'gaia_stars_still_selected':12842,'checked_radio_positions_and_pixels':len(errors),
                            'max_projection_error_logical_px':max(errors)}
        result['rust_overlay_and_gpu_checks']=captures
        image=out/'current-default.png';subprocess.run([str(binary),'--smoke-screenshot',str(image)],check=True,cwd=ROOT,timeout=120)
        frame=json.loads(image.with_suffix('.json').read_text());assert frame['catalogue']=='legacy' and frame['radio_tracers']['enabled'] is False
        result['normal_startup_Current_radio_off_verified']=True
    for name,digest in PROTECTED.items():assert file_sha256(ROOT/name)==digest
    result.update(protected_hashes_unchanged=True,current_default='legacy',internal_free_gib=shutil.disk_usage(ROOT).free/2**30)
    external=Path('/Volumes/STARMAP')
    if external.is_mount():result['external_free_gib']=shutil.disk_usage(external).free/2**30
    assert result['internal_free_gib']>=10
    durable_json(out/'verification.json',result)
    print(json.dumps(result,indent=2))


def plot_comparison(rows,gaia,out):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection
    radio=selected(rows,'reid2019');xyz=galactic(radio)
    fig,axes=plt.subplots(2,2,figsize=(13,10),constrained_layout=True)
    colours=plt.get_cmap('tab20');arms=sorted({r['native_arm'] for r in radio});palette={a:colours(i%20) for i,a in enumerate(arms)}
    for ax,axis,local,title in [(axes[0,0],1,False,'Face-on · global measured tracer footprint'),
                               (axes[0,1],1,True,'Face-on · Gaia nearby comparison'),
                               (axes[1,0],2,False,'Edge-on · global measured tracer footprint'),
                               (axes[1,1],2,True,'Edge-on · Gaia nearby comparison')]:
        offset=8.2 if local else 0.
        ax.set_facecolor('#080c12')
        ax.scatter(gaia[0]+offset,gaia[axis],s=.5,c='#8dacc2',alpha=.5,linewidths=0,label='Gaia hotter candidates (12,842)')
        for arm in arms:
            mask=np.array([r['native_arm']==arm for r in radio]);ax.scatter(xyz[0,mask]+offset,xyz[axis,mask],
                marker='D',s=24,c=[palette[arm]],edgecolors='black',linewidths=.35,label=arm)
        segments=[]
        for r in radio:
            if r['lower_pc'] is not None and r['upper_pc'] is not None:
                endpoints=SkyCoord(ra=[r['ra_deg']]*2*u.deg,dec=[r['dec_deg']]*2*u.deg,
                    distance=np.array([r['lower_pc'],r['upper_pc']])*u.pc).galactic.cartesian.xyz.to_value(u.kpc);endpoints[0]-=8.2
                segments.append(np.column_stack([endpoints[0]+offset,endpoints[axis]]))
        ax.add_collection(LineCollection(segments,colors='#b5c3cc',linewidths=.5,alpha=.45))
        ax.scatter([-8.2+offset],[0],marker='*',s=100,c='#ffe064',edgecolors='black',linewidths=.5)
        if not local:ax.scatter([0],[0],marker='+',s=90,c='#66edeb')
        ax.set(xlim=(-5.5,5.5) if local else (-25,25),ylim=((-5.5,5.5) if axis==1 else (-.8,.8)) if local else ((-25,25) if axis==1 else (-1.5,1.5)),
            xlabel=('Heliocentric ' if local else 'GC-guide ')+'Galactic x (kpc)',ylabel=f'Galactic {"y" if axis==1 else "z"} (kpc)',title=title)
        if axis==1:ax.set_aspect('equal')
        ax.grid(alpha=.12)
    from matplotlib.lines import Line2D
    handles,labels=axes[0,0].get_legend_handles_labels()
    handles.extend([Line2D([],[],marker='*',color='#ffe064',linestyle='',markersize=9),
                    Line2D([],[],marker='+',color='#66edeb',linestyle='',markersize=9)])
    labels.extend(['Sun','Galactic-centre guide'])
    fig.legend(handles,labels,loc='outside lower center',ncols=7,fontsize=8,title_fontsize=9,
        title='Diamonds: native radio arm assignments. Bars: transformed parallax-error limits, not distance posteriors.\n'
              'Sun=(−8.2,0,0) kpc; centre guide=(0,0,0). Gaia ≤5 kpc, |z|<300 pc; radio footprint incomplete and northern-biased.')
    fig.suptitle(f'{len(radio)} measured Reid 2019 BeSSeL/VERA tracer entries · parallax S/N ≥5\nIndividual radio markers over unchanged Gaia hotter candidates; no fitted arms or missing-star fill')
    fig.savefig(out/'radio-vs-gaia-young.png',dpi=180);plt.close(fig)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--work',type=Path,default=WORK);p.add_argument('--output',type=Path,default=WORK/'verification')
    p.add_argument('--capture',action='store_true');a=p.parse_args();review(a.work.resolve(),a.output.resolve(),a.capture)

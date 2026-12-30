#!/usr/bin/env python3
"""Render individual catalogue stars, not density pixels, for Gaia comparison."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import time

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.ipc as ipc
import pyarrow.parquet as pq

from starmaps.gaia_light import edsd_mode
from starmaps.star_colours import PALETTE, BP_RP_BOUNDARIES

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'datasets/gaia-light-diagnostics/star-points'
FIELDS = ['source_id','random_index','ra','dec','parallax','parallax_error',
          'distance_gspphot','phot_g_mean_mag','phot_bp_mean_mag','phot_rp_mean_mag',
          'ruwe','unreliable_astrometry','classprob_dsc_combmod_star']
ROTATION = np.array([[-.054875657712591654,-.8734370519556157,-.48383507361671546],
                     [.49410943719272676,-.44482972122329517,.7469821839866674],
                     [-.8676661375596576,-.19807633727300053,.4559838136873017]])
POINTS = 200000


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def save(path, data):
    path.write_text(json.dumps(data,indent=2,allow_nan=False)+'\n')


def original():
    root=ROOT/'data/processed/candidates/galaxy-preview/archive-population-v1'
    pointer=json.loads((root/'latest.json').read_text())
    generation=root/pointer['snapshot'];assert sha(generation)==pointer['sha256']
    m=json.loads(generation.read_text());path=root/m['arrow']
    assert sha(path)==m['arrow_sha256']
    table=ipc.open_file(path).read_all()
    assert len(table)==1000000
    table=table.take(pc.sort_indices(table,sort_keys=[('random_index','ascending'),('source_id','ascending')])).slice(0,POINTS)
    return table,{'manifest_sha256':pointer['sha256'],'arrow_sha256':m['arrow_sha256'],
                  'parent_rows':m['state']['summary']['valid_3d_rows'],'policy':m['state']['summary']['policy']}


def sample_source(limit):
    cache=ROOT/'data/processed/candidates/galaxy-preview/archive-centre-v2'
    pointer=json.loads((cache/'latest.json').read_text());generation=cache/pointer['snapshot']
    assert sha(generation)==pointer['sha256']
    state=json.loads(generation.read_text())['state']
    assert not state['summary']['incomplete_footprint']
    proofs=sorted([p for group in state['evidence'].values() for p in group if p['entry']['product']=='source'],key=lambda p:p['id_min'])
    paths={p.name:p for p in (ROOT/'data/raw/candidates/gaia-archive-v1').glob('worker-*/retained/source*.parquet')}
    assert sum(p['rows']for p in proofs)==2000033276
    start=time.monotonic()
    def one(info):
        path=paths[info['file']];s=path.stat();previous=state['verified_files'][info['entry']['url']]
        assert s.st_size==info['bytes']==previous['bytes']
        rehashed=False
        if s.st_mtime_ns!=previous['modified_ns']:
            assert sha(path)==info['sha256'];rehashed=True
        native=pq.ParquetFile(path);assert native.metadata.num_rows==info['rows']
        for field,unit in [('ra','deg'),('dec','deg'),('parallax','mas'),('parallax_error','mas'),('distance_gspphot','pc')]:
            assert native.schema_arrow.field(field).metadata[b'unit'].decode()==unit
        result=pq.read_table(path,columns=FIELDS,filters=[('random_index','>=',0),('random_index','<',limit)],use_threads=False)
        return result,rehashed
    tables=[];rehashed=0
    with ThreadPoolExecutor(max_workers=4)as pool:
        for i,(table,checked)in enumerate(pool.map(one,proofs),1):
            tables.append(table);rehashed+=checked
            if i%100==0 or i==len(proofs):
                save(OUT/'progress.json',{'phase':'selecting_real_source_rows','files':i,'total_files':len(proofs),'elapsed_seconds':time.monotonic()-start})
                print(f'{i}/{len(proofs)} native files · {time.monotonic()-start:.0f}s',flush=True)
    table=pa.concat_tables(tables)
    table=table.take(pc.sort_indices(table,sort_keys=[('random_index','ascending')]))
    rank=table['random_index'].to_numpy();ids=table['source_id'].to_numpy()
    np.testing.assert_array_equal(rank,np.arange(limit,dtype=np.int64))
    assert ids.dtype==np.int64 and len(np.unique(ids))==limit
    return table,{'source_generation_sha256':pointer['sha256'],'selected_random_index_interval':[0,limit],
        'sample_rows':len(table),'native_files_checked':len(proofs),'native_files_rehashed_after_stat_change':rehashed,
        'unchanged_files':'Size and nanosecond mtime match the complete previously SHA-256-verified importer generation.',
        'exact_complete_random_index_interval_verified':True,'exact_unique_int64_source_ids':True,
        'elapsed_seconds':time.monotonic()-start}


def directions(ra,dec):
    r,d=np.deg2rad(ra),np.deg2rad(dec)
    return ROTATION@np.array([np.cos(d)*np.cos(r),np.cos(d)*np.sin(r),np.sin(d)])


def rgb(bp,rp):
    c=bp-rp
    bins=np.searchsorted(BP_RP_BOUNDARIES,c,side='right')
    bins[~np.isfinite(c)|(c < -1)|(c > 5)]=2
    return np.array(PALETTE,dtype=float)[bins]/255.


def build():
    OUT.mkdir(parents=True,exist_ok=True)
    old,old_provenance=original()
    old_rank=old['random_index'].to_numpy()
    limit=max(500000,int(old_rank.max())+1)
    source_path=OUT/'source-sample.arrow'
    if source_path.exists():
        evidence=json.loads((OUT/'source-sample.json').read_text())
        assert evidence['selected_random_index_interval']==[0,limit]and sha(source_path)==evidence['sha256']
        source=ipc.open_file(source_path).read_all()
    else:
        source,evidence=sample_source(limit)
        with ipc.new_file(source_path,source.schema)as writer:writer.write_table(source)
        evidence['sha256']=sha(source_path);save(OUT/'source-sample.json',evidence)
    a={field:source[field].to_numpy(zero_copy_only=False).astype(np.float64,copy=False)
       for field in FIELDS if field not in ['source_id','random_index','unreliable_astrometry']}
    ids=source['source_id'].to_numpy();rank=source['random_index'].to_numpy()
    p,e=a['parallax'],a['parallax_error']
    usable=np.isfinite(p)&np.isfinite(e)&(e>0)
    snr=np.divide(p,e,out=np.full(len(p),-np.inf),where=usable)
    clear=pc.fill_null(pc.equal(source['unreliable_astrometry'],False),False).to_numpy()
    strong=usable&(snr>=10)&clear&np.isfinite(a['ruwe'])&(a['ruwe']>0)&(a['ruwe']<=1.4)
    native=a['distance_gspphot']/1000.
    native_valid=np.isfinite(native)&(native>0)
    distance=np.full(len(p),np.nan)
    distance[usable]=edsd_mode(p[usable],e[usable],5.)
    prefer_native=native_valid&~strong
    distance[prefer_native]=native[prefer_native]
    star=np.isfinite(a['classprob_dsc_combmod_star'])&(a['classprob_dsc_combmod_star']>=.9)
    positioned=np.isfinite(distance)&(distance>0)
    selected=np.flatnonzero(star&positioned)[:POINTS]
    assert len(selected)==POINTS and np.all(rank[1:]>rank[:-1])
    # Exact same stars as the original view, as a second controlled comparison.
    paired=old_rank.astype(np.int64)
    np.testing.assert_array_equal(ids[paired],old['source_id'].to_numpy())
    np.testing.assert_array_equal(native[paired],old['distance_pc'].to_numpy()/1000.)
    assert np.all(star[paired]&positioned[paired])
    direction=directions(a['ra'],a['dec'])
    points=direction*distance;points[0]-=8.2
    old_points=directions(old['ra_deg'].to_numpy(),old['dec_deg'].to_numpy())*(old['distance_pc'].to_numpy()/1000.)
    old_points[0]-=8.2
    palette=rgb(a['phot_bp_mean_mag'],a['phot_rp_mean_mag'])
    old_palette=rgb(old['bp_mag'].to_numpy(),old['rp_mag'].to_numpy())
    np.testing.assert_array_equal(palette[paired],old_palette)
    np.savez_compressed(OUT/'star-points.npz',original_ids=old['source_id'].to_numpy(),original=old_points,
        original_rgb=old_palette,paired_ids=ids[paired],paired_hybrid=points[:,paired],
        hybrid_ids=ids[selected],hybrid=points[:,selected],hybrid_rgb=palette[selected],
        hybrid_distance_method=np.where(strong[selected],0,np.where(native_valid[selected],1,2)))
    fig_records={}
    background='#060a0e'
    extent=(-30.,30.,-22.5,22.5)
    def cloud(ax,coords,colours,axis):
        ax.set_facecolor(background);ax.set_aspect('equal')
        ax.set(xlim=extent[:2],ylim=extent[2:]);ax.set_axis_off()
        # Each marker is one exact source ID, placed continuously at its own
        # projected coordinates. No count bins, colour-density map or smoothing.
        visible=(coords[0]>=extent[0])&(coords[0]<extent[1])&(coords[axis]>=extent[2])&(coords[axis]<extent[3])
        xx,yy=coords[0,visible],coords[axis,visible];col=colours[visible]
        ax.scatter(xx,yy,s=.72,c=col,alpha=.12,marker='o',linewidths=0,rasterized=True)
        ax.scatter(xx,yy,s=.10,c=col,alpha=.85,marker='o',linewidths=0,rasterized=True)
        for x,label,color in [(-8.2,'Sun','#b7f9ff'),(0.,'GC guide','#87d5eb')]:
            ax.scatter([x],[0],s=25,facecolors='none',edgecolors=color,linewidths=.8,zorder=5)
            ax.annotate(label,(x,0),xytext=(5,7),textcoords='offset points',color=color,fontsize=9,zorder=6)
        return int(visible.sum())
    for axis,label in [(1,'face'),(2,'edge')]:
        fig,axes=plt.subplots(1,2,figsize=(18,7.4),facecolor=background)
        plt.subplots_adjust(left=.01,right=.99,top=.89,bottom=.07,wspace=.015)
        n_old=cloud(axes[0],old_points,old_palette,axis)
        n_new=cloud(axes[1],points[:,selected],palette[selected],axis)
        axes[0].set_title('Original Gaia star points',color='white',fontsize=17,pad=14)
        axes[1].set_title('Expanded Gaia hybrid star points',color='white',fontsize=17,pad=14)
        fig.text(.5,.025,'200,000 real Gaia source IDs per panel | same star-candidate cut, camera, scale and glyphs | 60 kpc wide',ha='center',color='#b9c9d0',fontsize=11)
        path=OUT/f'original-vs-hybrid-stars-{label}.png';fig.savefig(path,dpi=180,facecolor=background);plt.close(fig)
        fig_records[path.name]={'original_points':POINTS,'hybrid_points':POINTS,'original_on_screen':n_old,'hybrid_on_screen':n_new,'camera_extent_kpc':extent,'axis':label,'sha256':sha(path)}
        fig=plt.figure(figsize=(12,9),facecolor=background);ax=fig.add_axes([0,0,1,1])
        cloud(ax,points[:,selected],palette[selected],axis)
        path=OUT/f'hybrid-star-field-{label}.png';fig.savefig(path,dpi=200,facecolor=background);plt.close(fig)
        fig_records[path.name]={'source_points':POINTS,'on_screen':n_new,'camera_extent_kpc':extent,'axis':label,'sha256':sha(path)}
    fig,axes=plt.subplots(1,2,figsize=(18,7.4),facecolor=background)
    plt.subplots_adjust(left=.01,right=.99,top=.89,bottom=.07,wspace=.015)
    cloud(axes[0],old_points,old_palette,1);cloud(axes[1],points[:,paired],old_palette,1)
    axes[0].set_title('Original positions',color='white',fontsize=17,pad=14)
    axes[1].set_title('Hybrid positions: exact same stars',color='white',fontsize=17,pad=14)
    fig.text(.5,.025,'Same 200,000 Gaia source IDs, colours, camera and glyphs | isolates distance changes from catalogue expansion',ha='center',color='#b9c9d0',fontsize=11)
    path=OUT/'same-stars-distance-comparison.png';fig.savefig(path,dpi=180,facecolor=background);plt.close(fig)
    fig_records[path.name]={'source_points_each':POINTS,'exact_same_source_ids':True,'sha256':sha(path)}
    delta=np.abs(distance[paired]-native[paired])/native[paired]
    report={'status':'verified','generator':'scripts/render_gaia_star_points.py','rendering':'Individual source-coordinate scatter glyphs with faint halos; no spatial histogram, density colour, interpolation or smoothing.',
            'source_sample':evidence,'original_sample':old_provenance,'point_budget_each':POINTS,
            'star_probability_min':.9,'expanded_sample_selected_random_index_max':int(rank[selected].max()),
            'no_distance_handling':'No fabricated positions for prior-only records. These are excluded from point rendering and remain in the separate statistical diagnostic.',
            'sample_source_rows':len(source),'sample_no_distance':int((~positioned).sum()),'sample_star_candidates':int(star.sum()),
            'point_population_no_distance_rows_held_in_full_catalogue':143753786,
            'same_stars_changed_distance_gt_1_percent':int((delta>.01).sum()),
            'same_stars_changed_distance_gt_10_percent':int((delta>.1).sum()),
            'same_stars_original_within_5_kpc_percent':float(np.mean(native[paired]<5)*100),
            'same_stars_hybrid_within_5_kpc_percent':float(np.mean(distance[paired]<5)*100),
            'expanded_hybrid_sample_within_5_kpc_percent':float(np.mean(distance[selected]<5)*100),
            'colour':'Same existing native BP-RP illustrative palette in both panels; not density colour.',
            'distance_method':'Existing hybrid: strong formal parallax posterior; otherwise available native GSP-Phot; then weak-parallax EDSD L=5 mode. No prior-only single-star placements.',
            'point_buffers_sha256':sha(OUT/'star-points.npz'),'images':fig_records}
    save(OUT/'verification.json',report)
    save(OUT/'progress.json',{'phase':'complete','point_budget_each':POINTS})
    print(json.dumps({k:v for k,v in report.items()if k in ['status','point_budget_each','same_stars_changed_distance_gt_1_percent','same_stars_changed_distance_gt_10_percent','same_stars_original_within_5_kpc_percent','same_stars_hybrid_within_5_kpc_percent','expanded_hybrid_sample_within_5_kpc_percent','images']},indent=2),flush=True)


if __name__=='__main__':build()

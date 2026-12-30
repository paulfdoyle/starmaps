#!/usr/bin/env python3
"""Read every retained Gaia row, comparing published and inferred memberships."""
import json
import time
import hashlib
from pathlib import Path
from collections import Counter,deque
from concurrent.futures import ThreadPoolExecutor
import gc

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from gaia_diagnostic_io import digest,save,now,guard
from render_full_gaia_galaxy_prior import ROOT,directions
from starmaps.membership_render import project,EXTENTS
from starmaps.star_colours import PALETTE,BP_RP_BOUNDARIES

WORK=ROOT/'datasets/gaia-light-diagnostics/kinematic-membership'
OUT=ROOT/'datasets/gaia-light-diagnostics/kinematic-render-work'
BASE=ROOT/'datasets/gaia-light-diagnostics/full-galaxy-prior-render'
PUB=ROOT/'datasets/gaia-light-diagnostics/full-membership-comparison'
METHODS=['current_all','extended_all','current_stars','extended_stars']
FIELDS=['source_id','ra','dec','classprob_dsc_combmod_star','phot_bp_mean_mag','phot_rp_mean_mag']
WIDTH,HEIGHT=2048,1536


def load(info,receipt,published):
    path=Path(info['path']);stat=path.stat();assert stat.st_size==info['verified_stat']['bytes']
    if stat.st_mtime_ns!=info['verified_stat']['modified_ns']:assert digest(path)==info['sha256']
    pf=pq.ParquetFile(path);assert pf.metadata.num_rows==info['rows'] and pf.metadata.num_columns==37
    native=pf.read(columns=FIELDS,use_threads=False)
    payload=(BASE/receipt['distance_file']).read_bytes()
    assert len(payload)==8*len(native) and hashlib.sha256(payload).hexdigest()==receipt['distance_sha256']
    patch=None
    if published:
        assert digest(PUB/published['file'])==published['sha256']
        patch=pq.read_table(PUB/published['file'],columns=['source_id','applied_distance_kpc'])
    return native,payload,patch


def render(report):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    points=np.load(OUT/'point-colour-counts.npy',mmap_mode='r')
    previous=np.load(PUB/'point-colour-counts.npy',mmap_mode='r')
    palette=np.asarray(PALETTE)/255.;background=np.array([6,10,14])/255.;images={}
    def rgb(array,white):
        n=array.sum(0,dtype=np.uint64);c=np.einsum('cyx,ck->yxk',array,palette,optimize=True)
        c/=np.maximum(n,1)[:,:,None];level=np.clip(np.log1p(n)/np.log1p(white),0,1)**(1/2.2)
        return np.clip(255*(c*level[:,:,None]+background*(1-level[:,:,None]))+.5,0,255).astype(np.uint8)
    for camera,cameraname in enumerate(['galaxy','wide']):
        extent=EXTENTS[camera];width=extent[1]-extent[0];white=100000*(width/60)**2
        for view,viewname in enumerate(['face','edge']):
            colours=[rgb(points[m,camera,view],white) for m in range(4)]
            for first,population in [(0,'all'),(2,'stellar')]:
                fig,axes=plt.subplots(1,2,figsize=(24.2,11.7),dpi=180,facecolor='#060a0e')
                fig.subplots_adjust(left=.01,right=.99,top=.88,bottom=.12,wspace=.02)
                for ax,m,title in zip(axes,[first,first+1],['Current published-member model','Extended astrometric memberships']):
                    ax.imshow(colours[m],origin='lower',extent=extent,interpolation='nearest');ax.set_axis_off()
                    for x,label in [(-8.2,'Sun'),(0.,'GC guide')]:
                        ax.scatter(x,0,s=30,facecolors='none',edgecolors='#a7edff');ax.annotate(label,(x,0),xytext=(5,8),textcoords='offset points',color='#c4f6ff',fontsize=10)
                    if camera:
                        for name,l,b,r in [('LMC',280.4652,-32.8884,49.6),('SMC',302.8084,-44.3277,62.8)]:
                            l,b=np.deg2rad([l,b]);x=r*np.cos(b)*np.cos(l)-8.2;y=r*(np.cos(b)*np.sin(l) if view==0 else np.sin(b))
                            ax.scatter(x,y,s=45,facecolors='none',edgecolors='#a7edff');ax.annotate(name+' guide',(x,y),xytext=(6,6),textcoords='offset points',color='#c4f6ff',fontsize=10)
                    metric=report['metrics'][METHODS[m]];frame=report['frames'][METHODS[m]][camera][view]
                    ax.set_title(title+'\n'+f"{metric['rows']:,} placed · {100*metric['within_5_kpc']/metric['rows']:.2f}% within 5 kpc of Sol"
                        +'\n'+f'{frame[0]:,} in image · {frame[1]:,} outside camera',color='white',fontsize=12,pad=12)
                selection='All positioned source classifications' if first==0 else 'Fixed native stellar-probability ≥0.9 selection'
                fig.text(.5,.065,selection+f' | {width:g} kpc wide | full retained catalogue | no source sampling',ha='center',color='#becdd4',fontsize=11)
                fig.text(.5,.035,'New memberships and physical depths are model-inferred | native BP–RP colours | identical logarithmic overlap exposure',ha='center',color='#becdd4',fontsize=10)
                name=f'current-vs-extended-{population}-{cameraname}-{viewname}.png';fig.savefig(OUT/name,dpi=180,facecolor=fig.get_facecolor());plt.close(fig);images[name]=digest(OUT/name)
            if camera:
                fig,axes=plt.subplots(1,3,figsize=(27,8),dpi=160,facecolor='#060a0e');fig.subplots_adjust(left=.01,right=.99,top=.9,bottom=.12,wspace=.02)
                for ax,data,title in zip(axes,[previous[0,camera,view],points[0,camera,view],points[1,camera,view]],
                      ['Original Galaxy-prior distances','Published Cloud / cluster members','Extended astrometric memberships']):
                    ax.imshow(rgb(data,white),origin='lower',extent=extent,interpolation='nearest');ax.set_axis_off();ax.set_title(title,color='white',fontsize=13)
                    ax.scatter(-8.2,0,s=20,facecolors='none',edgecolors='cyan')
                fig.text(.5,.05,'All positioned sources | 160 kpc wide | same native directions, source colours and overlap exposure',ha='center',color='#becdd4')
                name=f'original-published-extended-wide-{viewname}.png';fig.savefig(OUT/name,dpi=160,facecolor=fig.get_facecolor());plt.close(fig);images[name]=digest(OUT/name)
    save(OUT/'images.json',{'images_sha256':images,'source_sampling':False})


def main():
    OUT.mkdir(exist_ok=True);(OUT/'changes').mkdir(exist_ok=True)
    while not (WORK/'inference-manifest.json').exists():
        print('Waiting for validated inferred-member layer',flush=True);time.sleep(20)
    inference=json.loads((WORK/'inference-manifest.json').read_text())
    assert digest(WORK/inference['override_file'])==inference['override_sha256']
    overrides=pq.read_table(WORK/inference['override_file']);o={n:overrides[n].to_numpy() for n in overrides.column_names}
    assert np.all(o['source_id'][1:]>o['source_id'][:-1]) and o['source_id'].dtype==np.int64
    source=json.loads((BASE/'inputs.json').read_text());parent=json.loads((PUB/'manifest.json').read_text())
    receipts={x['source_file']:x for x in json.loads((BASE/'manifest.json').read_text())['distance_files']}
    published={x['source_file']:x for x in parent['change_files']}
    fingerprint={'format':'starmaps.full-kinematic-membership-render.v1','inference_manifest_sha256':digest(WORK/'inference-manifest.json'),
         'source_manifest_sha256':digest(BASE/'inputs.json'),'published_manifest_sha256':digest(PUB/'manifest.json'),
         'renderer_sha256':digest(__file__),'projection_sha256':digest(ROOT/'src/starmaps/membership_render.py')}
    points=np.lib.format.open_memmap(OUT/'points.work.npy',mode='w+',dtype=np.uint32,shape=(4,2,2,7,HEIGHT,WIDTH))
    metrics={name:Counter() for name in METHODS};frames=np.zeros((4,2,2,2),dtype=np.int64);totals=Counter();seen=np.zeros(len(overrides),dtype=bool)
    changes=[];start=0
    for path in sorted(OUT.glob('checkpoint-*.json'),reverse=True):
        c=json.loads(path.read_text())
        if c['fingerprint']==fingerprint and digest(OUT/c['point_file'])==c['point_sha256']:
            np.copyto(points,np.load(OUT/c['point_file'],mmap_mode='r'))
            aux=np.load(OUT/c['aux_file']);frames=aux['frames'].copy();seen=aux['seen'].copy()
            metrics={k:Counter(v) for k,v in c['metrics'].items()};totals=Counter(c['totals']);changes=c['changes'];start=c['files']
            print('Resumed full catalogue checkpoint',start,flush=True);break
    def prefetch():
        iterator=iter(enumerate(source['files'][start:],start+1))
        with ThreadPoolExecutor(max_workers=8) as pool:
            pending=deque()
            for _ in range(8):
                try:i,p=next(iterator)
                except StopIteration:break
                pending.append((i,p,pool.submit(load,p,receipts[p['file']],published.get(p['file']))))
            while pending:
                i,p,future=pending.popleft();data=future.result()
                try:ni,np_=next(iterator);pending.append((ni,np_,pool.submit(load,np_,receipts[np_['file']],published.get(np_['file']))))
                except StopIteration:pass
                yield i,p,data
    begun=time.monotonic()
    for index,info,(native,payload,patch) in prefetch():
        guard(OUT);ids=native['source_id'].to_numpy();assert ids.dtype==np.int64 and np.all(ids[1:]>ids[:-1])
        get=lambda n:native[n].to_numpy().astype(float)
        old=np.frombuffer(payload,dtype='<f8').copy()
        if patch is not None:
            p=patch['source_id'].to_numpy();where=np.searchsorted(ids,p);np.testing.assert_array_equal(ids[where],p)
            old[where]=patch['applied_distance_kpc'].to_numpy()
        new=old.copy();lo=np.searchsorted(o['source_id'],ids[0]);hi=np.searchsorted(o['source_id'],ids[-1],side='right')
        target_ids=o['source_id'][lo:hi];where=np.searchsorted(ids,target_ids)
        np.testing.assert_array_equal(ids[where],target_ids);seen[lo:hi]=True
        new[where]=o['distance_kpc'][lo:hi]
        star=get('classprob_dsc_combmod_star');stars=np.isfinite(star)&(star>=.9)
        ra,dec=get('ra'),get('dec');colour=get('phot_bp_mean_mag')-get('phot_rp_mean_mag')
        bins=np.searchsorted(BP_RP_BOUNDARIES,colour,side='right').astype(np.uint8);bins[~np.isfinite(colour)|(colour < -1)|(colour > 5)]=2
        frames+=project(points,directions(ra,dec),old,new,stars,bins)
        for method,name in enumerate(METHODS):
            distance=old if method%2==0 else new;valid=np.isfinite(distance)&(distance>0)
            if method>=2:valid&=stars
            metrics[name].update(rows=int(valid.sum()),within_5_kpc=int((valid&(distance<5)).sum()),within_2_kpc=int((valid&(distance<2)).sum()))
        totals.update(source_rows=len(ids),source_files=1,new_members=len(where),newly_placed=int((~np.isfinite(old[where])).sum()))
        if len(where):
            change=pa.table({'source_id':ids[where],'ra':ra[where],'dec':dec[where],'previous_distance_kpc':old[where],
                'applied_distance_kpc':new[where],'stellar_selection':stars[where],'colour_bin':bins[where],
                'group_id':o['group_id'][lo:hi],'model_score':o['model_score'][lo:hi]})
            path=OUT/'changes'/info['file'];pq.write_table(change,path,compression='zstd')
            changes.append({'file':str(path.relative_to(OUT)),'rows':len(change),'sha256':digest(path),'native_file':info['file']})
        if index%20==0 or index==len(source['files']):
            print(index,'/',len(source['files']),'native files;',totals['source_rows'],'rows;',totals['new_members'],'inferred memberships;',round(time.monotonic()-begun,1),'s',flush=True)
            save(OUT/'progress.json',{'phase':'full_catalogue_projection','files':index,'counts':dict(totals),'updated_utc':now()});gc.collect();pa.default_memory_pool().release_unused()
        if index%400==0:
            stem=f'checkpoint-{index:04d}';points.flush();np.save(OUT/(stem+'.npy'),points);np.savez(OUT/(stem+'.npz'),frames=frames,seen=seen)
            save(OUT/(stem+'.json'),{'fingerprint':fingerprint,'files':index,'point_file':stem+'.npy','point_sha256':digest(OUT/(stem+'.npy')),
                'aux_file':stem+'.npz','metrics':{k:dict(v) for k,v in metrics.items()},'totals':dict(totals),'changes':changes})
            for path in OUT.glob('checkpoint-*.json'):
                if path.stem!=stem:
                    c=json.loads(path.read_text());(OUT/c['point_file']).unlink();(OUT/c['aux_file']).unlink();path.unlink()
    assert totals['source_rows']==2000033276 and totals['new_members']==len(overrides) and seen.all()
    assert metrics['current_all']['rows']==parent['metrics']['membership_all']['rows']
    assert metrics['current_stars']['rows']==parent['metrics']['membership_stars']['rows']
    points.flush();del points;(OUT/'points.work.npy').replace(OUT/'point-colour-counts.npy')
    maps=np.load(OUT/'point-colour-counts.npy',mmap_mode='r');previous=np.load(PUB/'point-colour-counts.npy',mmap_mode='r')
    assert np.array_equal(maps[0],previous[1]) and np.array_equal(maps[2],previous[3])
    for method,name in enumerate(METHODS):
        for camera in range(2):
            for view in range(2):
                assert int(maps[method,camera,view].sum(dtype=np.uint64))==int(frames[method,camera,view,0])
                assert int(frames[method,camera,view].sum())==metrics[name]['rows']
    report={'status':'complete','completed_utc':now(),'source_sampling':False,'fingerprint':fingerprint,'counts':dict(totals),
        'metrics':{k:dict(v) for k,v in metrics.items()},'frames':{n:frames[i].tolist() for i,n in enumerate(METHODS)},'change_files':changes,
        'baseline_both_cameras_both_views_both_populations_reproduce_published_membership_render_exactly':True,
        'point_buffer_sha256':digest(OUT/'point-colour-counts.npy')}
    save(OUT/'manifest.json',report);render(report)
    for path in OUT.glob('checkpoint-*.json'):
        c=json.loads(path.read_text());(OUT/c['point_file']).unlink();(OUT/c['aux_file']).unlink();path.unlink()
    save(OUT/'progress.json',{'phase':'complete','counts':dict(totals),'completed_utc':now()})
    print(json.dumps({'status':'complete','counts':dict(totals),'metrics':report['metrics']},indent=2),flush=True)


if __name__=='__main__':main()

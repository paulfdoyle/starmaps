#!/usr/bin/env python3
"""Render all retained Gaia rows with sparse membership-distance alternatives."""
import argparse
from collections import Counter,deque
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

from gaia_diagnostic_io import digest,guard,now,save
from render_full_gaia_galaxy_prior import ROOT,DEFAULT_OUTPUT as PARENT,EXPECTED,directions
from starmaps.membership_distance import contradictory_parallax,unit_vectors,CLOUD_FOOTPRINTS,CLOUD_FOOTPRINT_GUARD_DEG
from starmaps.membership_render import EXTENTS,project
from starmaps.star_colours import PALETTE,BP_RP_BOUNDARIES

INPUT=ROOT/'datasets/gaia-light-diagnostics/membership-inputs'
DEFAULT=ROOT/'datasets/gaia-light-diagnostics/full-membership-comparison'
WIDTH,HEIGHT=2048,1536
METHODS=['current_all','membership_all','current_stars','membership_stars']
FIELDS=['source_id','ra','dec','classprob_dsc_combmod_star','phot_bp_mean_mag','phot_rp_mean_mag']
QUALITY=['parallax','parallax_error','ruwe','unreliable_astrometry']
GROUP_STATS=['matched','applied','parallax_veto','newly_placed','stellar_applied','previous_within5','revised_within5']


def load(info,receipt,has_members):
    path=Path(info['path']);stat=path.stat()
    assert stat.st_size==info['verified_stat']['bytes']
    if stat.st_mtime_ns!=info['verified_stat']['modified_ns']:assert digest(path)==info['sha256']
    native=pq.ParquetFile(path)
    assert native.metadata.num_rows==info['rows'] and native.metadata.num_columns==37
    for field in ['ra','dec']:
        assert native.schema_arrow.field(field).metadata[b'unit']==b'deg'
    table=native.read(columns=FIELDS+(QUALITY if has_members else []),use_threads=False)
    payload=(PARENT/receipt['distance_file']).read_bytes()
    assert len(payload)==8*info['rows'] and hashlib.sha256(payload).hexdigest()==receipt['distance_sha256']
    return table,payload


def prefetch(proofs,receipts,overrides,start,workers=8):
    iterator=iter(enumerate(proofs[start:],start+1))
    ids=overrides['source_id']
    def item(index,info,pool):
        lo,hi=np.searchsorted(ids,[info['id_min'],info['id_max']],side='left')
        hi=int(np.searchsorted(ids,info['id_max'],side='right'))
        return index,info,int(lo),hi,pool.submit(load,info,receipts[info['file']],hi>lo)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending=deque()
        for _ in range(workers):
            try:i,p=next(iterator)
            except StopIteration:break
            pending.append(item(i,p,pool))
        while pending:
            i,p,lo,hi,future=pending.popleft();loaded=future.result()
            try:ni,np_=next(iterator);pending.append(item(ni,np_,pool))
            except StopIteration:pass
            yield i,p,lo,hi,loaded


def checkpoint(output,points,index,fingerprint,totals,metrics,frames,group_stats,seen,changes):
    stem=f'checkpoint-{index:04d}';path=output/(stem+'.npy')
    points.flush()
    with path.with_suffix('.npy.part').open('wb') as stream:np.save(stream,points)
    path.with_suffix('.npy.part').replace(path)
    np.savez(output/(stem+'.npz'),frames=frames,group_stats=group_stats,seen=seen)
    save(output/(stem+'.json'),{'fingerprint':fingerprint,'files':index,'point_file':path.name,'sha256':digest(path),
         'aux_file':stem+'.npz','aux_sha256':digest(output/(stem+'.npz')),'totals':dict(totals),
         'metrics':{k:dict(v) for k,v in metrics.items()},'changes':changes})
    for old in output.glob('checkpoint-*.json'):
        if old.stem!=stem:
            saved=json.loads(old.read_text());(output/saved['point_file']).unlink();(output/saved['aux_file']).unlink();old.unlink()


def render(output,report,groups):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from PIL import Image
    points=np.load(output/'point-colour-counts.npy',mmap_mode='r')
    palette=np.asarray(PALETTE,dtype=float)/255.;background=np.array([6,10,14])/255.
    hashes={}
    for camera,cameraname in enumerate(['galaxy','local-group']):
        extent=EXTENTS[camera];wide=extent[1]-extent[0];white=100000.*(wide/60.)**2
        for view,viewname in enumerate(['face','edge']):
            rgbs=[]
            for method in range(4):
                counts=points[method,camera,view].sum(axis=0,dtype=np.uint64)
                rgb=np.einsum('cyx,ck->yxk',points[method,camera,view],palette,optimize=True)
                rgb/=np.maximum(counts,1)[:,:,None]
                intensity=np.clip(np.log1p(counts)/np.log1p(white),0,1)**(1/2.2)
                rgb=rgb*intensity[:,:,None]+background*(1-intensity[:,:,None])
                rgbs.append(np.clip(rgb*255+.5,0,255).astype(np.uint8))
            for prefix,first in [('current-vs-membership-all',0),('current-vs-membership-stellar',2)]:
                fig,axes=plt.subplots(1,2,figsize=(24.2,11.7),dpi=180,facecolor='#060a0e')
                fig.subplots_adjust(left=.01,right=.99,top=.88,bottom=.12,wspace=.02)
                for ax,method in zip(axes,[first,first+1]):
                    ax.imshow(rgbs[method],origin='lower',extent=extent,interpolation='nearest');ax.set_axis_off()
                    for x,label in [(-8.2,'Sun'),(0.,'GC guide')]:
                        ax.scatter([x],[0],s=30,facecolors='none',edgecolors='#a7edff',linewidths=1)
                        ax.annotate(label,(x,0),xytext=(5,8),textcoords='offset points',color='#c4f6ff',fontsize=10)
                    if camera==1:
                        for name,l,b,r in [('LMC',280.4652,-32.8884,49.6),('SMC',302.8084,-44.3277,62.8)]:
                            lr,br=np.deg2rad([l,b]);x=r*np.cos(br)*np.cos(lr)-8.2
                            y=r*(np.cos(br)*np.sin(lr) if view==0 else np.sin(br))
                            ax.scatter([x],[y],s=45,facecolors='none',edgecolors='#a7edff',linewidths=.8)
                            ax.annotate(name+' guide',(x,y),xytext=(6,6),textcoords='offset points',color='#c4f6ff',fontsize=10)
                    m=report['metrics'][METHODS[method]]
                    frame=report['frames'][METHODS[method]][camera][view]
                    title=('Current Galaxy model' if method%2==0 else 'Cloud- and cluster-membership distances')
                    ax.set_title(title+'\n'+f"{m['rows']:,} placed · {100*m['within_5_kpc']/m['rows']:.2f}% within 5 kpc of Sol"
                                 +'\n'+f"{frame[0]:,} in image · {frame[1]:,} outside camera",color='white',fontsize=12,pad=12)
                population='All positioned source classifications' if first==0 else 'Fixed native stellar-probability ≥0.9 selection'
                fig.text(.5,.065,population+f' | {wide:g} kpc wide | every selected source contributes | no catalogue sampling',
                         ha='center',color='#becdd4',fontsize=11)
                fig.text(.5,.035,'Published member identities; explicit host-distance/depth assumptions | native BP–RP colours | shared overlap exposure',
                         ha='center',color='#becdd4',fontsize=10)
                if report['test_subset']:fig.text(.5,.01,'TEST SUBSET — not the full catalogue',ha='center',color='orange')
                fig.canvas.draw();assert all(ax.bbox.width>=WIDTH and ax.bbox.height>=HEIGHT for ax in axes)
                path=output/(prefix+'-'+cameraname+'-'+viewname+'.png')
                fig.savefig(path,dpi=180,facecolor=fig.get_facecolor());plt.close(fig);hashes[path.name]=digest(path)
    save(output/'images.json',{'images_sha256':hashes,'completed_utc':now(),'source_sampling':False,
         'colours':'Native BP–RP; common logarithmic equal-source overlap exposure within each camera',
         'white_per_pixel':[100000.,100000.*(160/60)**2]})


def main(args):
    output=args.output.resolve();output.mkdir(parents=True,exist_ok=True);(output/'changes').mkdir(exist_ok=True)
    if args.render_only:
        report=json.loads((output/'manifest.json').read_text());render(output,report,{});return
    while not (INPUT/'override-preparation.json').exists():
        print('Waiting for complete membership-distance input layer',flush=True);time.sleep(20)
    guard(output)
    preparation=json.loads((INPUT/'override-preparation.json').read_text())
    assert digest(INPUT/'candidate-overrides.parquet')==preparation['override_sha256']
    table=pq.read_table(INPUT/'candidate-overrides.parquet')
    overrides={n:table[n].to_numpy(zero_copy_only=False) for n in table.column_names};del table
    assert overrides['source_id'].dtype==np.int64 and np.all(overrides['source_id'][1:]>overrides['source_id'][:-1])
    groups=json.loads((INPUT/'override-groups.json').read_text())['groups'];maxgroup=max(g['group_id'] for g in groups)
    host_distance=np.zeros(maxgroup+1);host_support=np.zeros(maxgroup+1)
    for g in groups:host_distance[g['group_id']]=g['distance_kpc'];host_support[g['group_id']]=g['support_kpc']
    source=json.loads((PARENT/'inputs.json').read_text());parent=json.loads((PARENT/'manifest.json').read_text())
    proofs=source['files'][:args.max_files] if args.max_files else source['files']
    receipts={x['source_file']:x for x in parent['distance_files']}
    fingerprint={'format':'starmaps.full-gaia-membership-distances.v1','parent_manifest_sha256':digest(PARENT/'manifest.json'),
       'overrides_sha256':preparation['override_sha256'],'groups_sha256':digest(INPUT/'override-groups.json'),
       'generator_sha256':digest(Path(__file__)),'projection_module_sha256':digest(ROOT/'src/starmaps/membership_render.py'),
       'distance_module_sha256':digest(ROOT/'src/starmaps/membership_distance.py'),'projection':[WIDTH,HEIGHT],
       'cameras_kpc':EXTENTS.tolist(),'test_subset':bool(args.max_files),'files':len(proofs)}
    if (output/'inputs.json').exists():assert json.loads((output/'inputs.json').read_text())['fingerprint']==fingerprint
    else:save(output/'inputs.json',{'fingerprint':fingerprint,'created_utc':now(),'source_files':proofs})
    points=np.lib.format.open_memmap(output/'points.work.npy',mode='w+',dtype=np.uint32,shape=(4,2,2,7,HEIGHT,WIDTH))
    totals=Counter();metrics={n:Counter() for n in METHODS};frames=np.zeros((4,2,2,2),dtype=np.int64)
    group_stats=np.zeros((maxgroup+1,len(GROUP_STATS)),dtype=np.int64)
    seen=np.zeros(len(overrides['source_id']),dtype=np.bool_);changes=[];start=0
    for path in sorted(output.glob('checkpoint-*.json'),reverse=True):
        saved=json.loads(path.read_text())
        if saved['fingerprint']==fingerprint and digest(output/saved['point_file'])==saved['sha256']:
            assert digest(output/saved['aux_file'])==saved['aux_sha256']
            np.copyto(points,np.load(output/saved['point_file'],mmap_mode='r'))
            with np.load(output/saved['aux_file']) as aux:
                frames=aux['frames'].copy();group_stats=aux['group_stats'].copy();seen=aux['seen'].copy()
            totals=Counter(saved['totals']);metrics={k:Counter(v) for k,v in saved['metrics'].items()};changes=saved['changes'];start=saved['files']
            print('Resumed verified checkpoint',start,flush=True);break
    started=time.monotonic()
    for index,info,lo,hi,loaded in prefetch(proofs,receipts,overrides,start):
        guard(output);native,payload=loaded
        ids=native['source_id'].to_numpy();assert ids.dtype==np.int64 and len(ids)==info['rows'] and np.all(ids[1:]>ids[:-1])
        assert int(ids[0])==info['id_min'] and int(ids[-1])==info['id_max']
        get=lambda n:native[n].to_numpy(zero_copy_only=False).astype(float)
        ra,dec=get('ra'),get('dec');dirs=directions(ra,dec)
        probability=get('classprob_dsc_combmod_star');stars=np.isfinite(probability)&(probability>=.9)
        colour=get('phot_bp_mean_mag')-get('phot_rp_mean_mag')
        bins=np.searchsorted(BP_RP_BOUNDARIES,colour,side='right').astype(np.uint8)
        bins[~np.isfinite(colour)|(colour < -1)|(colour > 5)]=2
        previous=np.frombuffer(payload,dtype='<f8');revised=previous.copy()
        if hi>lo:
            local_ids=overrides['source_id'][lo:hi];positions=np.searchsorted(ids,local_ids)
            found=positions<len(ids);found[found]&=ids[positions[found]]==local_ids[found]
            selected=np.arange(lo,hi)[found];position=positions[found];gids=overrides['group_id'][selected]
            for cloud_index,(cra,cdec,radius) in enumerate(CLOUD_FOOTPRINTS):
                check=gids==cloud_index+1
                if check.any():
                    centre=unit_vectors(np.array([cra]),np.array([cdec]))[:,0]
                    actual=unit_vectors(ra[position[check]],dec[position[check]])
                    assert np.all(actual.T@centre>=np.cos(np.deg2rad(radius+CLOUD_FOOTPRINT_GUARD_DEG))), 'Cloud classifier used outside its native domain'
            seen[selected]=True
            clear=pc.fill_null(pc.equal(native['unreliable_astrometry'],False),False).to_numpy()[position]
            veto=contradictory_parallax(get('parallax')[position],get('parallax_error')[position],get('ruwe')[position],
                                        clear,host_distance[gids],host_support[gids])
            applied=~veto;revised[position[applied]]=overrides['distance_kpc'][selected[applied]]
            old=previous[position];new=revised[position]
            local_columns=[np.ones(len(selected),dtype=np.bool_),applied,veto,applied&~np.isfinite(old),
                 applied&stars[position],applied&np.isfinite(old)&(old<5),applied&np.isfinite(new)&(new<5)]
            for c,mask in enumerate(local_columns):group_stats[:,c]+=np.bincount(gids[mask],minlength=maxgroup+1)
            totals.update(membership_matched=len(selected),membership_applied=int(applied.sum()),parallax_veto=int(veto.sum()),
                          newly_placed=int((applied&~np.isfinite(old)).sum()),stellar_newly_placed=int((applied&~np.isfinite(old)&stars[position]).sum()))
            if len(selected):
                change=pa.table({'source_id':ids[position],'ra':ra[position],'dec':dec[position],
                  'previous_distance_kpc':old,'applied_distance_kpc':new,'membership_distance_kpc':overrides['distance_kpc'][selected],
                  'group_id':gids,'method':overrides['method'][selected],'membership_probability':overrides['probability'][selected],
                  'applied':applied,'stellar_selection':stars[position],'colour_bin':bins[position]})
                relative=Path('changes')/(Path(info['file']).stem+'.parquet');pq.write_table(change,output/relative,compression='zstd')
                changes.append({'file':str(relative),'rows':len(change),'sha256':digest(output/relative),
                                'source_file':info['file'],'source_sha256':info['sha256'],'parent_distance_sha256':receipts[info['file']]['distance_sha256']})
        frames+=project(points,dirs,previous,revised,stars,bins)
        for method,name in enumerate(METHODS):
            distance=previous if method%2==0 else revised
            valid=np.isfinite(distance)&(distance>0)
            if method>=2:valid&=stars
            metrics[name].update(rows=int(valid.sum()),within_5_kpc=int((valid&(distance<5)).sum()),within_2_kpc=int((valid&(distance<2)).sum()))
        totals.update(source_rows=len(ids),source_files=1)
        if index%10==0 or index==len(proofs):
            save(output/'progress.json',{'phase':'full_membership_projection','files':index,'total_files':len(proofs),'counts':dict(totals),'updated_utc':now()})
            print(f"{index}/{len(proofs)} files · {totals['source_rows']:,} rows · {totals['membership_applied']:,} memberships applied · {time.monotonic()-started:.1f}s",flush=True)
            gc.collect();pa.default_memory_pool().release_unused()
        if index%400==0:checkpoint(output,points,index,fingerprint,totals,metrics,frames,group_stats,seen,changes)
    points.flush();del points;(output/'points.work.npy').replace(output/'point-colour-counts.npy')
    pq.write_table(pa.table({'source_id':overrides['source_id'][~seen]}),output/'unmatched-membership-ids.parquet',compression='zstd')
    report={'status':'complete','completed_utc':now(),'test_subset':bool(args.max_files),'fingerprint':fingerprint,
        'counts':dict(totals),'metrics':{n:dict(v) for n,v in metrics.items()},'frames':{n:frames[i].tolist() for i,n in enumerate(METHODS)},
        'group_statistics':[{**g,**dict(zip(GROUP_STATS,map(int,group_stats[g['group_id']])))} for g in groups if group_stats[g['group_id'],0]>0],
        'change_files':changes,'candidate_membership_rows':len(seen),'unmatched_membership_rows':int((~seen).sum()),'elapsed_seconds':time.monotonic()-started}
    if not args.max_files:
        assert totals['source_rows']==EXPECTED and metrics['current_all']['rows']==parent['metrics']['galaxy_all_sources']['rows']
        assert metrics['current_stars']['rows']==parent['metrics']['galaxy_stars']['rows']
        assert metrics['membership_all']['rows']==metrics['current_all']['rows']+totals['newly_placed']
        assert metrics['membership_stars']['rows']==metrics['current_stars']['rows']+totals['stellar_newly_placed']
    maps=np.load(output/'point-colour-counts.npy',mmap_mode='r')
    for method in range(4):
        for camera in range(2):
            for view in range(2):
                assert int(maps[method,camera,view].sum(dtype=np.uint64))==frames[method,camera,view,0]
                assert int(frames[method,camera,view].sum())==metrics[METHODS[method]]['rows']
    if not args.max_files:
        original=np.load(PARENT/'point-colour-counts.npy',mmap_mode='r')
        assert np.array_equal(maps[0,0],original[3]) and np.array_equal(maps[2,0],original[2])
    save(output/'manifest.json',report)
    save(output/'verification.json',{'status':'passed','completed_utc':now(),'all_projection_counts_conserved':True,
         'baseline_all_source_and_stellar_images_reproduce_parent_exactly':not bool(args.max_files),
         'point_buffer_sha256':digest(output/'point-colour-counts.npy')})
    render(output,report,groups)
    for path in output.glob('checkpoint-*.json'):
        d=json.loads(path.read_text());(output/d['point_file']).unlink();(output/d['aux_file']).unlink();path.unlink()
    save(output/'progress.json',{'phase':'complete','counts':dict(totals),'completed_utc':now()})
    print(json.dumps({'status':'complete','counts':dict(totals),'metrics':report['metrics']},indent=2),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,default=DEFAULT)
    p.add_argument('--max-files',type=int,default=0);p.add_argument('--render-only',action='store_true');main(p.parse_args())

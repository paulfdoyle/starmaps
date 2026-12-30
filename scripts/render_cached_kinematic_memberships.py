#!/usr/bin/env python3
"""Exact full-catalogue render from verified buffers and every changed source.

No source sampling: unchanged contributions come from the verified full Gaia
projection. All changed sources are directly projected before/after; their old
contributions are subtracted and the new contributions added to every pixel.
"""
import json
import time
import hashlib
from collections import Counter
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from gaia_diagnostic_io import digest,save,now,guard
from render_full_kinematic_memberships import ROOT,WORK,OUT,BASE,PUB,METHODS,WIDTH,HEIGHT,render,directions
from starmaps.membership_render import project
from starmaps.star_colours import BP_RP_BOUNDARIES


def main():
    OUT.mkdir(exist_ok=True);(OUT/'changes').mkdir(exist_ok=True)
    while not (WORK/'inference-manifest.json').exists():
        print('Waiting for validated inferred-member layer',flush=True);time.sleep(20)
    inference=json.loads((WORK/'inference-manifest.json').read_text())
    parent=json.loads((PUB/'manifest.json').read_text());proof=json.loads((PUB/'readback-verification.json').read_text())
    assert proof['status']=='passed' and proof['source_rows']==2000033276
    previous_proof=json.loads((PUB/'verification.json').read_text())
    assert digest(PUB/'point-colour-counts.npy')==previous_proof['point_buffer_sha256']
    assert digest(WORK/'new-member-overrides.parquet')==inference['override_sha256']
    table=pq.read_table(WORK/'new-member-overrides.parquet');o={n:table[n].to_numpy() for n in table.column_names}
    assert o['source_id'].dtype==np.int64 and np.all(o['source_id'][1:]>o['source_id'][:-1])
    originals=json.loads((BASE/'inputs.json').read_text())['files'];native_lookup={p['file']:p for p in originals}
    distances={p['source_file']:p for p in json.loads((BASE/'manifest.json').read_text())['distance_files']}
    patches={p['source_file']:p for p in parent['change_files']}
    enriched={p['native_file']:p for p in json.loads((WORK/'enriched-manifest.json').read_text())['files']}
    previous=np.load(PUB/'point-colour-counts.npy',mmap_mode='r')
    points=np.lib.format.open_memmap(OUT/'points.work.npy',mode='w+',dtype=np.uint32,shape=previous.shape)
    np.copyto(points[0],previous[1]);np.copyto(points[2],previous[3])
    changed=np.lib.format.open_memmap(OUT/'changed-source-contributions.work.npy',mode='w+',dtype=np.uint32,shape=previous.shape)
    metrics={name:Counter(parent['metrics']['membership_stars' if i>=2 else 'membership_all']) for i,name in enumerate(METHODS)}
    frames=np.array([parent['frames']['membership_all'],parent['frames']['membership_all'],parent['frames']['membership_stars'],parent['frames']['membership_stars']],dtype=np.int64)
    seen=np.zeros(len(table),dtype=bool);changes=[];totals=Counter(source_rows=2000033276,source_files=len(originals),new_members=0,newly_placed=0,native_rows_read_for_changes=0)
    selected_files=[p for p in originals if np.searchsorted(o['source_id'],p['id_max'],side='right')>np.searchsorted(o['source_id'],p['id_min'])]
    begun=time.monotonic()
    for number,info in enumerate(selected_files,1):
        guard(OUT);lo=np.searchsorted(o['source_id'],info['id_min']);hi=np.searchsorted(o['source_id'],info['id_max'],side='right');ids=o['source_id'][lo:hi]
        for attempt in range(10):
            try:
                entry=enriched[info['file']]
                t=pq.read_table(WORK/entry['file'],columns=['source_id','ra','dec','classprob_dsc_combmod_star','phot_bp_mean_mag','phot_rp_mean_mag','published_group_id'])
                native_ids=pq.read_table(info['path'],columns=['source_id'])['source_id'].to_numpy()
                receipt=distances[info['file']];payload=(BASE/receipt['distance_file']).read_bytes()
                break
            except OSError:
                if attempt==9:raise
                print('Retrying reconnected distance storage',info['file'],attempt+1,flush=True);time.sleep(2)
        assert hashlib.sha256(payload).hexdigest()==receipt['distance_sha256']
        original_positions=np.searchsorted(native_ids,ids);np.testing.assert_array_equal(native_ids[original_positions],ids)
        old=np.frombuffer(payload,dtype='<f8')[original_positions];new=o['distance_kpc'][lo:hi]
        pos=np.searchsorted(t['source_id'].to_numpy(),ids);np.testing.assert_array_equal(t['source_id'].to_numpy()[pos],ids)
        t=t.take(pa.array(pos));assert not t['published_group_id'].to_numpy().any()
        if info['file'] in patches:
            published_ids=pq.read_table(PUB/patches[info['file']]['file'],columns=['source_id'])['source_id'].to_numpy()
            assert not np.intersect1d(ids,published_ids).size
        get=lambda n:t[n].to_numpy().astype(float)
        ra,dec=get('ra'),get('dec');pstar=get('classprob_dsc_combmod_star');stars=np.isfinite(pstar)&(pstar>=.9)
        colour=get('phot_bp_mean_mag')-get('phot_rp_mean_mag');bins=np.searchsorted(BP_RP_BOUNDARIES,colour,side='right').astype(np.uint8)
        bins[~np.isfinite(colour)|(colour < -1)|(colour > 5)]=2
        local_frames=project(changed,directions(ra,dec),old,new,stars,bins)
        frames[1]+=local_frames[1]-local_frames[0];frames[3]+=local_frames[3]-local_frames[2]
        for pop,index in [(np.ones(len(ids),dtype=bool),1),(stars,3)]:
            before=np.isfinite(old)&(old>0)&pop;after=np.isfinite(new)&(new>0)&pop
            metrics[METHODS[index]].update(rows=int(after.sum()-before.sum()),
                within_5_kpc=int((after&(new<5)).sum()-(before&(old<5)).sum()),
                within_2_kpc=int((after&(new<2)).sum()-(before&(old<2)).sum()))
        result=pa.table({'source_id':ids,'ra':ra,'dec':dec,'previous_distance_kpc':old,'applied_distance_kpc':new,
                        'stellar_selection':stars,'colour_bin':bins,'group_id':o['group_id'][lo:hi],'model_score':o['model_score'][lo:hi]})
        target=OUT/'changes'/info['file'];pq.write_table(result,target,compression='zstd')
        changes.append({'file':str(target.relative_to(OUT)),'rows':len(result),'sha256':digest(target),'native_file':info['file']})
        seen[lo:hi]=True;totals.update(new_members=len(ids),newly_placed=int((~np.isfinite(old)).sum()),native_rows_read_for_changes=len(native_ids))
        if number%10==0 or number==len(selected_files):
            print('Updated',number,'/',len(selected_files),'native regions;',totals['new_members'],'changed sources;',round(time.monotonic()-begun,1),'s; full 2,000,033,276-row buffers retained',flush=True)
            save(OUT/'progress.json',{'phase':'exact_full_catalogue_updates','native_regions':number,'counts':dict(totals),'updated_utc':now()})
    assert seen.all() and totals['new_members']==len(table)
    for pop in range(2):
        base=pop*2
        for camera in range(2):
            for view in range(2):
                for colour in range(7):
                    result=points[base,camera,view,colour].astype(np.int64)-changed[base,camera,view,colour]+changed[base+1,camera,view,colour]
                    assert (result>=0).all();points[base+1,camera,view,colour]=result
    points.flush();del points;changed.flush();del changed
    (OUT/'points.work.npy').replace(OUT/'point-colour-counts.npy');(OUT/'changed-source-contributions.work.npy').unlink()
    points=np.load(OUT/'point-colour-counts.npy',mmap_mode='r')
    assert np.array_equal(points[0],previous[1]) and np.array_equal(points[2],previous[3])
    for i,name in enumerate(METHODS):
        for camera in range(2):
            for view in range(2):
                assert int(points[i,camera,view].sum(dtype=np.uint64))==int(frames[i,camera,view,0])
                assert int(frames[i,camera,view].sum())==metrics[name]['rows']
    report={'status':'complete','completed_utc':now(),'source_sampling':False,
      'render_mode':'Exact full-catalogue cached rendering: retain every unchanged contribution; directly project all changed sources before/after and replace their contributions.',
      'fingerprint':{'generator_sha256':digest(__file__),'inference_manifest_sha256':digest(WORK/'inference-manifest.json'),
                     'parent_manifest_sha256':digest(PUB/'manifest.json'),'parent_full_buffer_sha256':previous_proof['point_buffer_sha256']},
      'counts':dict(totals),'metrics':{k:dict(v) for k,v in metrics.items()},'frames':{n:frames[i].tolist() for i,n in enumerate(METHODS)},
      'change_files':changes,'baseline_both_cameras_both_views_both_populations_reproduce_published_membership_render_exactly':True,
      'point_buffer_sha256':digest(OUT/'point-colour-counts.npy')}
    save(OUT/'manifest.json',report);render(report)
    save(OUT/'progress.json',{'phase':'complete','counts':dict(totals),'completed_utc':now()})
    print(json.dumps({'status':'complete','counts':dict(totals),'metrics':report['metrics']},indent=2),flush=True)


if __name__=='__main__':main()

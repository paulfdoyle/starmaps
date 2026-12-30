#!/usr/bin/env python3
"""Prepare a release-consistent model/parallax hybrid correction, then publish."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import time
import numpy as np
import pyarrow.compute as pc
import pyarrow.parquet as pq
from audit_gaia_galaxy_feasibility import digest,guard,now,save
from starmaps.gaia_light import edsd_mode,accumulate_projection

ROOT=Path(__file__).resolve().parents[1]
LABEL='Best-effort hybrid · strong parallax / native model / explicit prior fallback'


def prepare(output,workers):
    guard(output)
    started=time.monotonic()
    cache=ROOT/'data/processed/candidates/galaxy-preview/archive-centre-v2'
    pointer=json.loads((cache/'latest.json').read_text());snapshot=cache/pointer['snapshot']
    assert digest(snapshot)==pointer['sha256']
    state=json.loads(snapshot.read_text())['state'];assert not state['summary']['incomplete_footprint']
    proofs=sorted([p for group in state['evidence'].values() for p in group if p['entry']['product']=='source'],key=lambda p:p['id_min'])
    paths={p.name:p for p in (ROOT/'data/raw/candidates/gaia-archive-v1').glob('worker-*/retained/source*.parquet')}
    fields=['l','b','parallax','parallax_error','distance_gspphot','unreliable_astrometry','ruwe']
    def one(info):
        path=paths[info['file']]
        assert path.stat().st_size==info['bytes'] and digest(path)==info['sha256']
        native=pq.ParquetFile(path);assert native.metadata.num_rows==info['rows']
        delta=np.zeros((2,800,800));replaced=old_near=new_near=strong_rows=source_rows=0
        outside=np.zeros(2)
        for batch in native.iter_batches(columns=fields,batch_size=262144,use_threads=False):
            a={k:batch.column(k).to_numpy(zero_copy_only=False).astype(np.float64,copy=False) for k in fields if k!='unreliable_astrometry'}
            p,e,d=a['parallax'],a['parallax_error'],a['distance_gspphot']/1000
            usable=np.isfinite(p)&np.isfinite(e)&(e>0)
            snr=np.divide(p,e,out=np.full(len(p),-np.inf),where=usable)
            clear=pc.fill_null(pc.equal(batch.column('unreliable_astrometry'),False),False).to_numpy(zero_copy_only=False)
            strong=usable&(snr>=10)&clear&np.isfinite(a['ruwe'])&(a['ruwe']>0)&(a['ruwe']<=1.4)
            valid=np.isfinite(a['l'])&np.isfinite(a['b'])&(abs(a['b'])<=90)
            keep=usable&np.isfinite(d)&(d>0)&~strong&valid
            source_rows+=len(p);strong_rows+=int(strong.sum())
            if not keep.any():continue
            broad=edsd_mode(p[keep],e[keep],5.)
            native_distance=d[keep]
            replaced+=int(keep.sum());old_near+=int((broad<5).sum());new_near+=int((native_distance<5).sum())
            l,b=np.deg2rad(a['l'][keep]),np.deg2rad(a['b'][keep])
            dirs=np.array([np.cos(b)*np.cos(l),np.cos(b)*np.sin(l),np.sin(b)])
            for i,axis in enumerate((1,2)):
                outside[i]+=accumulate_projection(delta[i],dirs,native_distance,axis,60.)
                outside[i]+=accumulate_projection(delta[i],dirs,broad,axis,60.,-1.)
        assert np.all(abs(delta.sum(axis=(1,2))+outside)<.01)
        return delta,outside,source_rows,replaced,old_near,new_near,strong_rows
    delta=np.zeros((2,800,800));outside=np.zeros(2)
    totals=np.zeros(5,dtype=np.int64)
    with ThreadPoolExecutor(max_workers=workers)as pool:
        for i,result in enumerate(pool.map(one,proofs),1):
            delta+=result[0];outside+=result[1];totals+=result[2:]
            if i%50==0 or i==len(proofs):
                guard(output);save(output/'hybrid-progress.json',{'phase':'scan','files':i,'total_files':len(proofs),'source_rows':int(totals[0]),'elapsed_seconds':time.monotonic()-started})
                print(f'{i}/{len(proofs)} hybrid files · {totals[0]:,} rows · {time.monotonic()-started:.0f}s',flush=True)
    assert totals[0]==2000033276
    np.savez_compressed(output/'hybrid-correction.npz',delta=delta,outside=outside)
    save(output/'hybrid-correction.json',{'format':'starmaps.gaia-hybrid-correction.v1','status':'complete',
         'source_rows':int(totals[0]),'replaced_broad_with_native':int(totals[1]),'old_within_5_kpc':int(totals[2]),
         'native_within_5_kpc':int(totals[3]),'strong_parallax_rows':int(totals[4]),'files_rehashed':len(proofs),
         'importer_generation_sha256':pointer['sha256'],'correction_sha256':digest(output/'hybrid-correction.npz'),
         'elapsed_seconds':time.monotonic()-started,'completed_utc':now()})


def publish(output):
    path=output/'manifest.json';d=json.loads(path.read_text());c=json.loads((output/'hybrid-correction.json').read_text())
    assert d['status']=='complete' and not d['test_subset'] and c['source_rows']==d['native_source_rows']==2000033276
    inputs=json.loads((output/'inputs.json').read_text())
    assert inputs['generation_sha256']==c['importer_generation_sha256']
    assert digest(output/'hybrid-correction.npz')==c['correction_sha256']
    data=np.load(output/'hybrid-correction.npz')
    assert 'hybrid' not in d['methods'],'Hybrid already published'
    for i,axis in enumerate(('face','edge')):
        broad=next(f for f in d['frames']if f['id']=='best_broad_'+axis)
        assert digest(output/broad['file'])==broad['sha256']
        values=np.fromfile(output/broad['file'],dtype='<f8').reshape(800,800)+data['delta'][i]
        assert np.all(np.isfinite(values)) and np.all(values>=0)
        outside=broad['rows_outside_frame']+float(data['outside'][i])
        assert outside>=0 and abs(values.sum()+outside-broad['population_rows'])<.01
        name='hybrid_'+axis+'.f64';values.astype('<f8').tofile(output/name)
        d['frames'].append({'id':'hybrid_'+axis,'method':'hybrid','axis':axis,'file':name,'sha256':digest(output/name),
            'rows_in_frame':float(values.sum()),'rows_outside_frame':outside,'population_rows':broad['population_rows'],'maximum':float(values.max())})
    d['methods']['hybrid']=LABEL
    d['metrics']['hybrid']={'rows':d['metrics']['best_broad']['rows'],
        'within_5_kpc':d['metrics']['best_broad']['within_5_kpc']-c['old_within_5_kpc']+c['native_within_5_kpc']}
    d['diagnostics']['hybrid']=c
    d['diagnostics']['hybrid']['method']='Keep L=5 parallax posterior when S/N>=10, explicit clear astrometry flag and 0<RUWE<=1.4. Otherwise prefer positive native GSP-Phot distance when present. Remaining sources keep the explicitly labelled L=5 parallax/native/prior-only fallback. No cross-release joins.'
    save(path,d)
    save(output/'hybrid-progress.json',{'phase':'complete','source_rows':c['source_rows']})
    print(json.dumps({'status':'published','source_rows':c['source_rows'],'replaced_broad_with_native':c['replaced_broad_with_native'],'metrics':d['metrics']['hybrid']},indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,default=ROOT/'datasets/gaia-light-diagnostics/v1');p.add_argument('--workers',type=int,default=4);p.add_argument('--publish',action='store_true');a=p.parse_args()
    if a.publish:publish(a.output)
    else:prepare(a.output,a.workers)

#!/usr/bin/env python3
"""Fit validated astrometric host/foreground mixtures and infer new members."""
import argparse
import json
import time
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor,ThreadPoolExecutor,as_completed

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from scipy.special import expit

from gaia_diagnostic_io import digest,save,now,guard
from starmaps.cloud_beams import cone_box
from starmaps.galaxy_distance import source_quantiles
from starmaps.kinematic_membership import (coordinates,measurements,fit_members,fit_field,
    member_logpdf,field_logpdf,magnitude_bin,probabilities,fit_fraction)
from starmaps.membership_distance import contradictory_parallax,cloud_distances,cluster_distances

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'datasets/gaia-light-diagnostics/kinematic-membership'
TRAIN_FIELDS=['source_id','ra','dec','parallax','parallax_error','pmra','pmdec','pmra_error','pmdec_error',
 'parallax_pmra_corr','parallax_pmdec_corr','pmra_pmdec_corr','ruwe','unreliable_astrometry',
 'phot_g_mean_mag','phot_bp_mean_mag','phot_rp_mean_mag','published_group_id','published_applied',
 'published_lmc_score','published_smc_score','classprob_dsc_combmod_galaxy','classprob_dsc_combmod_quasar']


def array_dict(table):
    return {n:table[n].to_numpy(zero_copy_only=False) for n in table.column_names}


def json_arrays(x):
    if isinstance(x,np.ndarray):return x.tolist()
    if isinstance(x,(np.integer,np.floating)):return x.item()
    raise TypeError(type(x).__name__)


def write_json(path,value):
    save(path,json.loads(json.dumps(value,default=json_arrays,allow_nan=False)))


def enrich():
    while not (OUT/'candidate-covariance-manifest.json').exists():
        print('Waiting for recovered candidate covariances',flush=True);time.sleep(20)
    manifest=json.loads((OUT/'candidate-manifest.json').read_text());result=[]
    (OUT/'enriched').mkdir(exist_ok=True)
    def one(record):
        t=pq.read_table(OUT/record['file']);assert digest(OUT/record['file'])==record['sha256']
        covpath=OUT/'covariances'/record['native_file'];cov=pq.read_table(covpath)
        receipt=json.loads((OUT/'receipts'/(record['native_file']+'.json')).read_text());assert digest(covpath)==receipt['sha256']
        ids=t['source_id'].to_numpy();position=np.searchsorted(cov['source_id'].to_numpy(),ids)
        np.testing.assert_array_equal(cov['source_id'].to_numpy()[position],ids)
        for field in cov.column_names:
            if field!='source_id':t=t.append_column(field,cov[field].take(pa.array(position)))
        target=OUT/'enriched'/record['native_file'];guard(OUT)
        verified=False
        if target.exists():
            try:
                previous=pq.read_table(target);assert len(previous)==len(t) and previous.column_names==t.column_names
                for field in t.column_names:np.testing.assert_equal(previous[field].to_numpy(),t[field].to_numpy())
                verified=True
            except Exception:verified=False
        if not verified:
            pending=target.with_suffix('.part');pq.write_table(t,pending,compression='zstd');pending.replace(target)
        return {'file':str(target.relative_to(OUT)),'native_file':record['native_file'],'rows':len(t),
                       'sha256':digest(target),'candidate_sha256':record['sha256'],'covariance_sha256':receipt['sha256']}
    with ThreadPoolExecutor(max_workers=4) as pool:
        for i,record in enumerate(pool.map(one,manifest['files'])):
            result.append(record)
            if i%20==0:print('Enriched candidate files',i+1,'/',len(manifest['files']),flush=True)
    save(OUT/'enriched-manifest.json',{'status':'complete','completed_utc':now(),'files':result,'rows':sum(r['rows'] for r in result),
        'candidate_manifest_sha256':digest(OUT/'candidate-manifest.json')})


def box_sql(host):
    intervals,(lo,hi)=cone_box(host['ra'],host['dec'],host['control_radius_deg']+1e-8)
    ras=' OR '.join(f'(ra BETWEEN {a} AND {b})' for a,b in intervals)
    return f'dec BETWEEN {lo} AND {hi} AND ({ras})'


def cosine_sql(host):
    return f"(sin(radians(dec))*sin(radians({host['dec']}))+cos(radians(dec))*cos(radians({host['dec']}))*cos(radians(ra-{host['ra']})))"


def sampled(db,host,condition,limit):
    query=f'''SELECT {','.join(TRAIN_FIELDS)} FROM sources WHERE {box_sql(host)}
        AND {cosine_sql(host)}>=cos(radians({host['control_radius_deg']}))
        AND ({condition}) ORDER BY hash(source_id) LIMIT {int(limit)}'''
    return db.execute(query).to_arrow_table()


def logbf_for(a,member,fields,host):
    y,e,valid=measurements(a);x,z,r=coordinates(a['ra'],a['dec'],host['ra'],host['dec'])
    logbf=member_logpdf(y,e,x,z,member)-field_logpdf(y,e,a['phot_g_mean_mag'],fields)
    logbf[~valid]=-1e6
    return logbf,valid,x,z,r,y,e


def spatial_term(host,r):
    if host['kind']=='cloud':return np.zeros(len(r))
    scale=np.rad2deg(np.arctan(host['half_light_pc']/1000/host['distance_kpc']))
    normalization=1-1/(1+(host['radius_deg']/scale)**2)
    return np.log(host['radius_deg']**2/(scale**2*normalization))-2*np.log1p((r/scale)**2)


def prior_values(model,x,z,g):
    b=magnitude_bin(g)
    if model['host']['kind']!='cloud':return np.asarray(model['fractions'])[b]
    grid=np.asarray(model['prior_grid']);step=model['grid_step'];origin=model['grid_origin']
    ix=np.clip(((x-origin)/step).astype(int),0,grid.shape[0]-1)
    iz=np.clip(((z-origin)/step).astype(int),0,grid.shape[1]-1)
    return grid[ix,iz,b]


def parameters(model):
    m={k:np.asarray(v) if k in ['coefficients','covariance'] else v for k,v in model['member'].items()}
    f=[{k:np.asarray(v) for k,v in t.items()} for t in model['field']]
    return m,f


def score(a,model):
    host=model['host'];member,fields=parameters(model)
    logbf,valid,x,z,r,y,e=logbf_for(a,member,fields,host)
    prior=prior_values(model,x,z,a['phot_g_mean_mag'])
    p=probabilities(logbf+spatial_term(host,r),prior)
    # Published classifications are preserved; the new layer extends coverage.
    allowed=valid&(r<=host['radius_deg'])&(a['published_group_id']==0)
    allowed&=~(a['classprob_dsc_combmod_galaxy']>=.5)&~(a['classprob_dsc_combmod_quasar']>=.5)
    if host['kind']=='cloud':
        key='published_lmc_score' if host['group_id']==1 else 'published_smc_score'
        allowed&=~np.isfinite(a[key])
    clear=np.array([v is False or isinstance(v,(bool,np.bool_)) and not v for v in a['unreliable_astrometry']])
    veto=contradictory_parallax(a['parallax'].astype(float),a['parallax_error'].astype(float),a['ruwe'],clear,
            np.full(len(p),host['distance_kpc']),np.full(len(p),host['support_kpc']))
    allowed&=~veto
    selected=allowed&(p>=model['threshold'])&(logbf>=np.log(3))
    return p,logbf,allowed,selected,r


def fit_host(host):
    host=host.copy()
    if host['kind']!='cloud':
        tidal=np.rad2deg(np.arctan(host['tidal_radius_pc']/1000/host['distance_kpc']))
        host['control_inner_deg']=max(1.15*host['radius_deg'],1.15*tidal)
        host['control_radius_deg']=max(host['control_radius_deg'],1.5*tidal)
    target=OUT/'models'/f"host-{host['group_id']:05d}.json"
    fingerprint={'generator_sha256':digest(Path(__file__)),
      'kernel_sha256':digest(ROOT/'src/starmaps/kinematic_membership.py'),
      'enriched_manifest_sha256':digest(OUT/'enriched-manifest.json'),
      'training_spatial_index_sha256':digest(OUT/'training-spatial-index.json'),
      'host_definitions_sha256':digest(OUT/'host-definitions.json')}
    if target.exists():
        cached=json.loads(target.read_text())
        old=cached.get('fingerprint',{})
        equivalent=[OUT/'training-generator-before-strict-refinement.py',OUT/'training-generator-before-io-resume.py']
        if (cached.get('fingerprint')!=fingerprint
            and all(old.get(k)==v for k,v in fingerprint.items() if k!='generator_sha256')
            and any(p.exists() and digest(p)==old.get('generator_sha256') for p in equivalent)):
            cached['cache_transfer']={'reason':'Completed model reused after transient storage failure; numeric kernel, data, host definitions and default threshold grid are unchanged.',
                'resume_generator_sha256':fingerprint['generator_sha256']}
            write_json(target,cached)
            return cached['validation']
        if host['kind']=='cloud' and cached.get('fingerprint')!=fingerprint:
            old=cached['fingerprint'];index=json.loads((OUT/'training-spatial-index.json').read_text())
            assert old['kernel_sha256']==fingerprint['kernel_sha256'] and old['enriched_manifest_sha256']==fingerprint['enriched_manifest_sha256']
            assert digest(OUT/'training-generator-initial.py')==old['generator_sha256']
            assert index['all_supplemental_ids_outside_both_Cloud_control_regions']
            cached['cache_transfer']={'reason':'Cloud query domain and statistical algorithm unchanged; added cluster controls are all outside both Cloud control regions. Conservative file bounds only prune irrelevant source files.',
                 'current_generator_sha256':fingerprint['generator_sha256'],'training_spatial_index_sha256':fingerprint['training_spatial_index_sha256']}
            write_json(target,cached)
            return cached['validation']
        assert cached.get('fingerprint')==fingerprint
        return cached['validation']
    db=duckdb.connect();db.execute('SET threads=2');db.execute("SET memory_limit='2GB'")
    indexed=json.loads((OUT/'training-spatial-index.json').read_text())['files']
    intervals,(low,high)=cone_box(host['ra'],host['dec'],host['control_radius_deg']+1e-8)
    paths=[]
    for r in indexed:
        (al,ah),(dl,dh)=r['bounds_ra_dec']
        if dh>=low and dl<=high and any(ah>=l and al<=v for l,v in intervals):paths.append(str(OUT/r['file']))
    db.execute('SET enable_progress_bar=false')
    db.read_parquet(paths,union_by_name=True).create_view('sources')
    inside=f"{cosine_sql(host)}>=cos(radians({host['radius_deg']}))"
    positive=f'published_group_id={host["group_id"]} AND published_applied AND {inside}'
    anchors=array_dict(sampled(db,host,positive,50000))
    y,e,valid=measurements(anchors);x,z,r=coordinates(anchors['ra'],anchors['dec'],host['ra'],host['dec'])
    split=source_quantiles(anchors['source_id'],seed=20261229)
    train=valid&(split<.8);validation=valid&~(split<.8)
    summary={'group_id':host['group_id'],'name':host['name'],'kind':host['kind'],'status':'rejected',
             'valid_known_anchors':int(valid.sum()),'training_members':int(train.sum()),'heldout_members':int(validation.sum())}
    if train.sum()<80 or validation.sum()<20:
        summary['reason']='insufficient_valid_covariance_anchors';write_json(target,{'validation':summary,'fingerprint':fingerprint});return summary
    member=fit_members(y[train],e[train],x[train],z[train],host['kind']=='cloud')
    # Independent negative-control astrometry is held out by exact-ID hashing.
    outside=f'{cosine_sql(host)}<cos(radians({host.get("control_inner_deg",host["radius_deg"]*1.15)}))'
    if host['kind']=='cloud':
        key='published_lmc_score' if host['group_id']==1 else 'published_smc_score'
        negative=f'({outside} OR ({inside} AND isfinite({key}) AND {key}<=0.01))'
        other=[h for h in json.loads((OUT/'host-definitions.json').read_text())['hosts'] if h['kind']=='cloud' and h['group_id']!=host['group_id']][0]
        negative+=f' AND NOT ({cosine_sql(other)}>=cos(radians({other["radius_deg"]})))'
    else:negative=outside+' AND published_group_id=0'
    field_tables=[]
    for condition in ['phot_g_mean_mag<18.5','phot_g_mean_mag>=18.5 AND phot_g_mean_mag<20.5',
                      '(phot_g_mean_mag>=20.5 OR phot_g_mean_mag IS NULL)']:
        field_tables.append(sampled(db,host,negative+' AND '+condition,10000))
    field_sample=array_dict(pa.concat_tables(field_tables));fy,fe,fvalid=measurements(field_sample)
    fsplit=source_quantiles(field_sample['source_id'],seed=20261229)<.8
    fg=magnitude_bin(field_sample['phot_g_mean_mag']);fields=[]
    for b in range(3):
        take=fvalid&fsplit&(fg==b)
        if take.sum()<150:take=fvalid&fsplit
        fields.append(fit_field(fy[take],fe[take],seed=host['group_id']*10+b))
    sample=array_dict(sampled(db,host,inside,120000));db.close()
    logbf,good,sx,sz,sr,sy,se=logbf_for(sample,member,fields,host)
    label=sample['published_applied']&(sample['published_group_id']==host['group_id'])
    # Only training labels influence mixture amplitudes; held-out IDs remain unlabeled.
    label&=source_quantiles(sample['source_id'],seed=20261229)<.8
    negative_labels=(sample['published_group_id']!=0)&~(sample['published_group_id']==host['group_id'])
    if host['kind']=='cloud':negative_labels|=np.isfinite(sample[key])&(sample[key]<=.01)
    negative_labels&=source_quantiles(sample['source_id'],seed=20261229)<.8
    bins=magnitude_bin(sample['phot_g_mean_mag']);model={'host':host,'member':member,'field':fields,'fingerprint':fingerprint,
        'minimum_kinematic_bayes_factor':3.,'threshold':.95,'spatial_prior':'magnitude-dependent mixture fraction'}
    spatial=spatial_term(host,sr)
    if host['kind']=='cloud':
        step=2.;origin=-np.ceil(host['radius_deg']/step)*step;size=int(-2*origin/step)+1
        ix=np.clip(((sx-origin)/step).astype(int),0,size-1);iz=np.clip(((sz-origin)/step).astype(int),0,size-1)
        global_f=fit_fraction(logbf[good],positive=label[good],negative=negative_labels[good])
        grid=np.full((size,size,3),global_f)
        for i in range(size):
            for j in range(size):
                for b in range(3):
                    take=good&(ix==i)&(iz==j)&(bins==b)
                    if take.sum()<30:take=good&(np.abs(ix-i)<=1)&(np.abs(iz-j)<=1)&(bins==b)
                    if take.sum()>=30:grid[i,j,b]=fit_fraction(logbf[take],initial=global_f,positive=label[take],negative=negative_labels[take])
        model.update(prior_grid=grid,grid_step=step,grid_origin=origin)
    else:
        model['fractions']=[fit_fraction((logbf+spatial)[good&(bins==b)],positive=label[good&(bins==b)],
             negative=negative_labels[good&(bins==b)]) if (good&(bins==b)).sum()>=30 else .1 for b in range(3)]
    # Validation at genuine anchor positions. Foreground controls are injected
    # at independently selected target positions to avoid a trivial annulus test.
    rng=np.random.default_rng(host['group_id']+20261229)
    val={k:v[validation] for k,v in anchors.items()};vl=logbf_for(val,member,fields,host)
    prior=prior_values(model,vl[2],vl[3],val['phot_g_mean_mag'])
    vp=probabilities(vl[0]+spatial_term(host,vl[4]),prior)
    control=fvalid&~fsplit
    if control.sum()<150:raise ValueError('Insufficient held-out foreground controls')
    controls={k:v[control] for k,v in field_sample.items()}
    put=rng.integers(0,len(sample['source_id']),len(controls['source_id']))
    controls['ra']=sample['ra'][put];controls['dec']=sample['dec'][put]
    cl=logbf_for(controls,member,fields,host)
    cp=probabilities(cl[0]+spatial_term(host,cl[4]),prior_values(model,cl[2],cl[3],controls['phot_g_mean_mag']))
    target_prior=prior_values(model,sx,sz,sample['phot_g_mean_mag'])
    target_p=probabilities(logbf+spatial,target_prior)
    chosen=None
    for threshold in host.get('score_threshold_grid',[.95,.98,.99,.995,.999]):
        recall=float(((vp>=threshold)&(vl[0]>=np.log(3))).mean())
        hits=int(((cp>=threshold)&(cl[0]>=np.log(3))).sum());n=len(cp)
        phat=hits/n;z95=1.96
        upper=(phat+z95*z95/(2*n)+z95*np.sqrt(phat*(1-phat)/n+z95*z95/(4*n*n)))/(1+z95*z95/n)
        expected_foreground=float(np.sum(1-target_p[good]))
        selected=int(((target_p>=threshold)&(logbf>=np.log(3))&good).sum())
        fdr_upper=upper*expected_foreground/max(selected,1)
        if recall>=.5 and phat<=.01 and fdr_upper<=.05:
            chosen=(threshold,recall,phat,upper,fdr_upper,hits,n);break
    if chosen is None:
        summary.update(reason='failed_heldout_recall_or_foreground_purity_checks',maximum_member_recall=float(((vp>=.95)&(vl[0]>=np.log(3))).mean()),
                       minimum_control_false_positive_fraction=float(((cp>=.999)&(cl[0]>=np.log(3))).mean()))
        write_json(target,{'validation':summary,'fingerprint':fingerprint});return summary
    threshold,recall,fpr,upper,fdr_upper,hits,n=chosen;model['threshold']=threshold
    # Noise-augment held-out member astrometry using real faint-source error
    # matrices. This is a stress test, not faint-source ground truth.
    faint=good&(sample['phot_g_mean_mag']>=20.5)
    faint_recall=None
    if faint.sum()>=100:
        vi=np.flatnonzero(validation)[:2000];ti=rng.choice(np.flatnonzero(faint),len(vi),replace=True)
        target_e=se[ti];delta=target_e-e[vi];ev,vec=np.linalg.eigh(delta)
        extra=(vec*np.maximum(ev,0)[:,None,:])@np.swapaxes(vec,1,2)
        noise=np.einsum('nij,nj->ni',vec*np.sqrt(np.maximum(ev,0))[:,None,:],rng.normal(size=(len(vi),3)))
        noisy=y[vi]+noise;ne=e[vi]+extra
        ng=np.full(len(vi),20.8);nx,nz,nr=coordinates(anchors['ra'][vi],anchors['dec'][vi],host['ra'],host['dec'])
        bf=member_logpdf(noisy,ne,nx,nz,member)-field_logpdf(noisy,ne,ng,fields)
        pp=probabilities(bf+spatial_term(host,nr),prior_values(model,nx,nz,ng))
        faint_recall=float(((pp>=threshold)&(bf>=np.log(3))).mean())
    summary.update(status='accepted',threshold=threshold,heldout_member_recall=recall,
         injected_foreground_false_positive_fraction=fpr,foreground_false_positive_upper95=upper,
         estimated_false_discovery_upper95=fdr_upper,heldout_foreground_controls=n,false_positive_controls=hits,
         noise_augmented_faint_member_recall=faint_recall,noise_augmentation_is_not_faint_ground_truth=True)
    model['validation']=summary;write_json(target,model);return summary


def train():
    while not (OUT/'enriched-manifest.json').exists():print('Waiting for enriched candidates',flush=True);time.sleep(20)
    while not (OUT/'training-spatial-index.json').exists():print('Waiting for physical foreground controls',flush=True);time.sleep(20)
    (OUT/'models').mkdir(exist_ok=True)
    hosts=json.loads((OUT/'host-definitions.json').read_text())['hosts'];results=[]
    with ProcessPoolExecutor(max_workers=4) as pool:
        pending={pool.submit(fit_host,h):h for h in hosts}
        for future in as_completed(pending):
            h=pending[future]
            try:result=future.result()
            except Exception as error:
                if any(w in str(error) for w in ['Device not configured','Could not read','No such file','IO Error','process in the process pool']):raise
                result={'group_id':h['group_id'],'name':h['name'],'status':'rejected','reason':str(error)}
                write_json(OUT/'models'/f"host-{h['group_id']:05d}.json",{'validation':result})
            results.append(result);print(len(results),'/',len(hosts),result['name'],result['status'],result.get('reason',''),flush=True)
            save(OUT/'training-progress.json',{'results':results,'updated_utc':now()})
    save(OUT/'training-manifest.json',{'status':'complete','completed_utc':now(),'results':results,
         'accepted_models':sum(r['status']=='accepted' for r in results),'enriched_manifest_sha256':digest(OUT/'enriched-manifest.json')})


def main():
    p=argparse.ArgumentParser();p.add_argument('stage',choices=['enrich','train']);a=p.parse_args()
    enrich() if a.stage=='enrich' else train()


if __name__=='__main__':main()

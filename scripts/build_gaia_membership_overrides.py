#!/usr/bin/env python3
"""Build sparse DR4 distance alternatives from published member identities."""
import json
from pathlib import Path
import time

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from gaia_diagnostic_io import digest, now, save
from starmaps.membership_distance import cloud_distances,cluster_distances,CLOUD_DISTANCE_KPC,CLOUD_DEPTH_KPC,CLOUD_SCORE_CUT

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'datasets/gaia-light-diagnostics/membership-inputs'


def main():
    for name in ['cloud-data.parquet','cluster-crossmatch.parquet']:
        while not (OUT/name).exists() or not (OUT/Path(name).with_suffix('.receipt.json')).exists():
            print('Waiting for complete verified '+name,flush=True);time.sleep(20)
    while not (OUT/'cloud-native-coordinates.json').exists():
        print('Waiting for exact native Cloud-domain coordinates',flush=True);time.sleep(10)
    db=duckdb.connect()
    db.read_parquet(str(OUT/'cluster-crossmatch.parquet')).distinct().create_view('crossmatch')
    db.read_parquet(str(OUT/'cluster-candidates.parquet')).create_view('candidates')
    # Count both endpoints over every probable counterpart, including DR3
    # objects outside the uploaded member set. A subset-only uniqueness check
    # would silently accept blends with non-member neighbours.
    db.execute('CREATE TEMP TABLE unique_pairs AS SELECT *,count(*) OVER(PARTITION BY source_id) AS n4,'
               'count(*) OVER(PARTITION BY dr3_source_id) AS n3 FROM crossmatch '
               'WHERE source_id>0 AND dr3_source_id>0 AND probable_match=true')
    cluster=db.execute('SELECT p.source_id,p.dr3_source_id,c.* EXCLUDE(dr3_source_id),p.angular_distance,'
        'p.magnitude_difference,p.proper_motion_propagation FROM unique_pairs p JOIN candidates c USING(dr3_source_id) '
        'WHERE p.n4=1 AND p.n3=1 AND p.angular_distance<60 AND p.magnitude_difference>=-0.25 AND p.magnitude_difference<=0.35').df()
    assert cluster.source_id.dtype==np.dtype('int64') and cluster.dr3_source_id.dtype==np.dtype('int64')
    ambiguity=cluster.groupby('source_id').group_id.nunique()
    ambiguous=ambiguity[ambiguity>1].index.to_numpy(dtype=np.int64)
    cluster=cluster[~cluster.source_id.isin(ambiguous)].drop_duplicates('source_id').copy()
    hosts=json.loads((OUT/'cluster-hosts.json').read_text())['hosts']
    lookup={h['group_id']:h for h in hosts}
    attrs=lambda field:np.array([lookup[int(i)][field] for i in cluster.group_id],dtype=float)
    mean=attrs('distance_kpc');rh=attrs('half_light_pc');rt=attrs('tidal_radius_pc')
    distances,methods=cluster_distances(cluster.source_id.to_numpy(dtype=np.int64),cluster.ra.to_numpy(),cluster.dec.to_numpy(),
        attrs('ra'),attrs('dec'),mean,rh,rt)
    cluster_rows=len(cluster)
    changed_release_ids=int((cluster.source_id!=cluster.dr3_source_id).sum())
    cluster.to_parquet(OUT/'accepted-cluster-associations.parquet',index=False)
    cl={'source_id':cluster.source_id.to_numpy(dtype=np.int64),'distance_kpc':distances,
        'group_id':cluster.group_id.to_numpy(dtype=np.int32)+10,'method':methods,
        'probability':cluster.probability.to_numpy(dtype=np.float32)}
    del cluster
    clouds=pq.read_table(OUT/'cloud-data.parquet')
    get=lambda name:clouds[name].to_numpy(zero_copy_only=False)
    ids=get('source_id');assert ids.dtype==np.int64
    coords=pq.read_table(OUT/'cloud-native-coordinates.parquet')
    coord_ids=coords['source_id'].to_numpy();position=np.searchsorted(coord_ids,ids)
    found=position<len(coord_ids);found[found]&=coord_ids[position[found]]==ids[found]
    ra=np.full(len(ids),np.nan);dec=ra.copy()
    ra[found]=coords['ra'].to_numpy()[position[found]];dec[found]=coords['dec'].to_numpy()[position[found]]
    eligible,gid,distance,method=cloud_distances(ids,get('probability_lmc'),get('probability_smc'),
          get('distance_gspphot').astype(float)/1000.,get('distance_gspphot_lower').astype(float)/1000.,
          get('distance_gspphot_upper').astype(float)/1000.,ra,dec,score_cut=CLOUD_SCORE_CUT)
    outside_domain_count=int((~eligible).sum())
    cloud_clean_counts={name:int((eligible&(gid==i+1)).sum()) for i,name in enumerate(['LMC','SMC'])}
    assert cloud_clean_counts=={'LMC':14013185,'SMC':2356728}, (
        'Incomplete published clean Cloud selection; include the finite-score supplement',cloud_clean_counts)
    conflict=np.intersect1d(ids[eligible],cl['source_id'])
    eligible &=~np.isin(ids,conflict)
    keep_cluster=~np.isin(cl['source_id'],conflict)
    cloud={'source_id':ids[eligible],'distance_kpc':distance[eligible],'group_id':gid[eligible].astype(np.int32),
           'method':method[eligible],'probability':np.fmax(get('probability_lmc')[eligible],get('probability_smc')[eligible]).astype(np.float32)}
    combined={key:np.concatenate([cloud[key],cl[key][keep_cluster]]) for key in cloud}
    order=np.argsort(combined['source_id'])
    result=pa.table({key:value[order] for key,value in combined.items()})
    final_ids=result['source_id'].to_numpy();assert np.all(final_ids[1:]>final_ids[:-1])
    pq.write_table(result,OUT/'candidate-overrides.parquet',compression='zstd')
    group_records=[{'group_id':i+1,'name':name,'kind':'cloud','distance_kpc':float(CLOUD_DISTANCE_KPC[i]),
                    'support_kpc':float(CLOUD_DEPTH_KPC[i]),'distance_source':'Gaia DR4 dedicated Cloud refits; literature host-distance/depth fallback'}
                   for i,name in enumerate(['LMC','SMC'])]
    for host in hosts:
        group_records.append({**host,'group_id':host['group_id']+10,
            'support_kpc':float(np.hypot((host['distance_upper_kpc']-host['distance_lower_kpc'])/2,host['tidal_radius_pc']/1000.))})
    save(OUT/'override-groups.json',{'groups':group_records,'Cloud_fallback_depths_are_assumed_kpc':CLOUD_DEPTH_KPC.tolist(),
         'methods':{'1':'Dedicated DR4 Cloud GSP-Phot median, with valid ordered bounds and within 0.5–1.5 host-centre distance',
                    '2':'Host-centred distance draw; assumed physical LOS sigma 2 kpc LMC / 6 kpc SMC',
                    '3':'Published cluster distance plus truncated Plummer physical depth',
                    '4':'Published cluster point distance; outer-member LOS depth unresolved'},
         'cluster_distance_errors_are_shared_not_independent_member_depth':True,
         'contradictory_high_quality_DR4_parallaxes':'Retain baseline when formal discrepancy exceeds five combined parallax/group-support sigmas; checked during full scan.'})
    save(OUT/'override-preparation.json',{'completed_utc':now(),'candidate_overrides':len(result),
        'Cloud_query_rows':len(ids),'Cloud_unavailable_low_scores_or_outside_classifier_domain':outside_domain_count,
        'Cloud_classifier_footprints_ICRS':[[81.28,-69.78,15.],[12.75,-73.12,10.]],
        'Cloud_membership_uses_exact_native_RA_Dec_within_classifier_domains':True,
        'Cloud_clean_selection':'Finite native score S>0.01, as in the publication; native host footprint with 0.05-degree tolerance for rounded centres.',
        'Cloud_clean_member_counts_before_conflicts':cloud_clean_counts,
        'Cloud_published_clean_reference_counts':{'LMC':14013185,'SMC':2356728},
        'cluster_unique_release_and_host_associations':cluster_rows,'cluster_multiple_host_ids_rejected':len(ambiguous),
        'cluster_unique_native_dr3_candidate_ids':int(db.execute('SELECT count(DISTINCT dr3_source_id) FROM candidates').fetchone()[0]),
        'native_candidate_dr3_ids_with_probable_counterparts':int(db.execute('SELECT count(DISTINCT p.dr3_source_id) FROM unique_pairs p JOIN candidates c USING(dr3_source_id)').fetchone()[0]),
        'release_associations_with_changed_source_id':changed_release_ids,
        'Cloud_cluster_conflict_ids_rejected':len(conflict),
        'methods':{str(int(k)):int(v) for k,v in zip(*np.unique(result['method'].to_numpy(),return_counts=True))},
        'override_sha256':digest(OUT/'candidate-overrides.parquet'),
        'source_hashes':{n:digest(OUT/n) for n in ['cloud-data.parquet','cloud-native-coordinates.parquet','cluster-crossmatch.parquet','cluster-candidates.parquet','cluster-hosts.json']}})
    print((OUT/'override-preparation.json').read_text(),flush=True)


if __name__=='__main__':main()

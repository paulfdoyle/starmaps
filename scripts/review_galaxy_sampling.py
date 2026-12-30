#!/usr/bin/env python3
"""Audit spatial sampling and benchmark quota/weight effects against a complete index.

The StarHorse control tests reconstruction of that survey's own published model
positions. It is not independent validation of physical Galactic distances.
"""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
import numpy as np
import pyarrow.parquet as pq
from starmaps.gaia_structure import WORK, data_prefix
from starmaps.starhorse_download import read_asu


def xyz(l,b,d):
    l,b=np.deg2rad(l),np.deg2rad(b)
    return np.array([d*np.cos(b)*np.cos(l)-8.2,d*np.cos(b)*np.sin(l),d*np.sin(b)])


def main():
    state=json.loads((WORK/'state.json').read_text());coordinates=[];relative=[];absolute=[];flags=[]
    quotas=Counter();bands=Counter()
    for p in state['partitions']:
        q=p.get('sample_quota',state.get('legacy_quota_per_stratum',state['quota_per_stratum']))
        quotas[q]+=p['sample_rows'];bands[p['distance_lo_pc']]+=1
        if not p['sample_rows']:continue
        native=pq.read_table(WORK/(data_prefix(p)+'-measurements.parquet'))
        ap=pq.read_table(WORK/(data_prefix(p)+'-ap.parquet'))
        coordinates.append(xyz(native['l'].to_numpy(),native['b'].to_numpy(),native['distance_gspphot'].to_numpy()/1000))
        by_id={r['source_id']:r for r in ap.to_pylist()}
        for r in native.to_pylist():
            a=by_id[r['source_id']];lo,hi,d=a['distance_gspphot_lower'],a['distance_gspphot_upper'],a['distance_gspphot']
            if lo is not None and hi is not None and np.isfinite(lo) and np.isfinite(hi) and 0<lo<=d<=hi:
                absolute.append((hi-lo)/2000);relative.append((hi-lo)/(2*d))
            flags.append(r['unreliable_astrometry'])
    v=np.concatenate(coordinates,axis=1);dense=[p for p in state['partitions'] if p.get('sample_quota',state.get('legacy_quota_per_stratum',state['quota_per_stratum']))==256]
    az=np.arctan2(v[1],v[0]);radius=np.hypot(v[0],v[1])
    result={'status':'audited_sampling_geometry_not_certification_of_galactic_structure',
        'gaia':{'rows':state['completed_rows'],'verified_pairs':len(state['partitions']),'planned_pairs':state['strata_count'],
            'pair_coverage_fraction':len(state['partitions'])/state['strata_count'],
            'sky_cells':len({p['cell'] for p in state['partitions']}),'distance_ranges':len(bands),
            'rows_by_native_quota':dict(quotas),'dense_legacy_cells':[p['cell'] for p in dense],
            'dense_legacy_distance_ranges_pc':sorted({(p['distance_lo_pc'],p['distance_hi_pc']) for p in dense}),
            'dense_legacy_share':sum(p['sample_rows'] for p in dense)/state['completed_rows'],
            'galactocentric_azimuth_counts_12_sectors':np.histogram(az,bins=np.linspace(-np.pi,np.pi,13))[0].tolist(),
            'galactocentric_radius_edges_kpc':[0,2,4,8,12,16,24,40,100,200],
            'galactocentric_radius_counts':np.histogram(radius,[0,2,4,8,12,16,24,40,100,200])[0].tolist(),
            'formal_relative_half_interval_quantiles_16_50_84':np.quantile(relative,[.16,.5,.84]).tolist(),
            'formal_half_interval_kpc_quantiles_16_50_84':np.quantile(absolute,[.16,.5,.84]).tolist(),
            'native_unreliable_astrometry_rows':sum(v is True for v in flags)},
        'interpretation':['Early patches are 28 contiguous ICRS HEALPix cells in one heliocentric shell, not evidence for two physical Galactic components.',
            'The grid covers observer direction and model distance, not uniform Galactic volume or mass density.',
            'Equal plotted quotas require N/k weighting for parent-population density; unknown pairs cannot be treated as zero population.',
            'GSP-Phot DR4 has sky-dependent mock-catalogue distance priors and published limitations; small formal intervals do not establish true accuracy.']}
    sh=json.loads((ROOT/'data/processed/starhorse_apogee_verification/report.json').read_text())
    index,_=read_asu(Path(sh['snapshot'])/'index-before.vot')
    ids=np.asarray(index['GaiaEDR3'],dtype=np.int64);d=np.asarray(index['Dist50'],dtype=float)
    ok=(ids>0)&np.isfinite(d)&(d>0)&(d<100.001)
    ids=ids[ok];d=d[ok];locators=np.asarray(index['recno'])[ok]
    v=xyz(np.asarray(index['GLON'])[ok],np.asarray(index['GLAT'])[ok],d)
    group=(ids>>55)*9+np.searchsorted([0,.3,1,3,6,10,16,25,50,100.001],d,side='right')-1
    assert np.all((group>=0)&(group<1728))
    ranks=np.array([int.from_bytes(hashlib.sha256(f'starmaps-sampling-control|{i}|{r}'.encode()).digest()[:8],'big') for i,r in zip(ids,locators)],dtype=np.uint64)
    order=np.lexsort((ranks,group));group=group[order];v=v[:,order]
    unique,starts,counts=np.unique(group,return_index=True,return_counts=True)
    local_rank=np.arange(len(group))-np.repeat(starts,counts)
    parent_counts=np.bincount(group,minlength=1728)
    # 2 kpc face-on pixels inside a +/-30 kpc box, with |z| <=3 kpc.
    inside=(abs(v[0])<30)&(abs(v[1])<30)&(abs(v[2])<=3)
    pixels=(np.floor((v[0]+30)/2).astype(int)*30+np.floor((v[1]+30)/2).astype(int))
    parent=np.bincount(pixels[inside],minlength=900);parent_norm=parent/parent.sum()
    benchmarks=[]
    for quota in [8,64,256,1024,4096]:
        selected=local_rank<quota
        k=np.minimum(quota,parent_counts)
        weights=parent_counts[group[selected]]/k[group[selected]]
        assert np.isclose(weights.sum(),len(group))
        good=inside[selected];chosen_pixels=pixels[selected][good]
        weighted=np.bincount(chosen_pixels,weights=weights[good],minlength=900)
        unweighted=np.bincount(chosen_pixels,minlength=900)
        benchmarks.append({'quota':quota,'selected_rows':int(selected.sum()),
            'weighted_total_variation_2kpc_xy':float(.5*np.abs(weighted/weighted.sum()-parent_norm).sum()),
            'unweighted_total_variation_2kpc_xy':float(.5*np.abs(unweighted/unweighted.sum()-parent_norm).sum()),
            'fraction_parent_pixels_with_at_least_20_records_hit':float(np.count_nonzero((parent>=20)&(weighted>0))/np.count_nonzero(parent>=20))})
    result['controlled_benchmark']={'parent':'Complete published StarHorse/APOGEE index with positive EDR3 identity and 0<model distance<100.001 kpc',
        'rows':len(group),'populated_pairs':len(unique),'full_parent_xy_rows':int(parent.sum()),
        'geometry':'ICRS HEALPix level 2 from EDR3 source IDs x same nine distance shells; native Galactic model positions',
        'scope':'Internal sampling/weight reconstruction test for another survey; not distance accuracy, true Milky Way density, DR4 selection calibration or spiral-arm validation',
        'benchmarks':benchmarks}
    output=ROOT/'data/processed/galaxy_sampling_review';output.mkdir(parents=True,exist_ok=True)
    (output/'report.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))


if __name__=='__main__':main()

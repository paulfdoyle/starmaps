#!/usr/bin/env python3
"""Compare a pinned Rust preview with every copied native measurement and Astropy."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
import numpy as np
import pyarrow.ipc as ipc
import pyarrow.parquet as pq
from astropy.coordinates import SkyCoord
from astropy import units as u
from starmaps.hipparcos_download import file_sha256
from starmaps.gaia_download import read_result
from starmaps.star_colours import colour_bin, BP_RP_BOUNDARIES


def verify(cache, run_viewer=True):
    cache=Path(cache).resolve()
    m=json.loads((cache/'manifest.json').read_text())
    assert m['format']=='starmaps.galaxy-preview' and m['version']==1
    for name,info in m['files'].items():
        assert (cache/name).stat().st_size==info['bytes'] and file_sha256(cache/name)==info['sha256']
    with ipc.open_file(cache/'stars.arrow') as reader:
        table=reader.read_all()
    assert table.schema.metadata[b'frame']==b'ICRS' and table.schema.metadata[b'epoch_scale']==b'TCB'
    assert table.schema.metadata[b'reference_epoch_jyear']==b'2017.5'
    rows={r['source_id']:r for r in table.to_pylist()}
    assert len(rows)==len(table)==m['summary']['rows']
    max_direction=0.;max_position=0.;negative=0;held=0;hist=[0]*7
    sky=[];seen=set()
    for part in m['completed_partitions']:
        n=part['sample_rows']
        for suffix in ('-count-before.vot','-count-after.vot'):
            count,_=read_result(cache/'native'/(part.get('data_prefix',part['id'])+suffix));assert int(count['n'][0])==part['population_rows']
        if not n:continue
        native=pq.read_table(cache/'native'/(part.get('data_prefix',part['id'])+'-measurements.parquet'))
        ap=pq.read_table(cache/'native'/(part.get('data_prefix',part['id'])+'-ap.parquet'))
        assert len(native)==len(ap)==n
        assert native.schema.metadata[b'source_table']==b'gaiadr4.gaia_source'
        assert ap.schema.metadata[b'source_table']==b'gaiadr4.ap_xp'
        for name,unit in [('distance_gspphot','pc'),('distance_gspphot_lower','pc'),('distance_gspphot_upper','pc')]:
            assert ap.schema.field(name).metadata[b'unit'].decode()==unit
        ap={r['source_id']:r for r in ap.to_pylist()}
        count,_=read_result(cache/'native'/(part.get('data_prefix',part['id'])+'-rank-count.vot'));assert int(count['n'][0])==n
        for r in native.to_pylist():
            source_id=r['source_id'];assert source_id not in seen;seen.add(source_id)
            c=rows[source_id];a=ap[source_id]
            assert c['stratum']==part['id'] and c['random_index']==r['random_index']
            for dest,source in [('distance_pc','distance_gspphot'),('lower_pc','distance_gspphot_lower'),('upper_pc','distance_gspphot_upper')]:
                np.testing.assert_equal(c[dest],a[source])
            for dest,source in [('g_mag','phot_g_mean_mag'),('bp_mag','phot_bp_mean_mag'),('rp_mag','phot_rp_mean_mag'),('parallax_mas','parallax'),('parallax_error_mas','parallax_error')]:
                np.testing.assert_equal(c[dest],r[source])
            assert c['unreliable_astrometry']==r['unreliable_astrometry']
            assert c['population']==part['population_rows'] and c['sample_rows']==n
            assert c['population_weight']==part['population_rows']/n
            assert c['inclusion_probability']==n/part['population_rows']
            p=SkyCoord(ra=r['ra']*u.deg,dec=r['dec']*u.deg,frame='icrs')
            expected=p.cartesian.xyz.value
            actual=np.array([c['direction_'+axis] for axis in 'xyz'])
            max_direction=max(max_direction,float(np.max(abs(actual-expected))))
            assert np.max(abs(actual-expected))<2e-14
            lo,hi=c['lower_pc'],c['upper_pc'];d=c['distance_pc']
            good=lo is not None and hi is not None and np.isfinite(lo) and np.isfinite(hi) and 0<lo<=d<=hi
            assert c['renderable']==good
            if good:
                actual=np.array([c['position_'+axis+'_pc'] for axis in 'xyz'])
                error=float(np.max(abs(actual-expected*d)));max_position=max(max_position,error)
                assert error<1e-8
                gal=SkyCoord(ra=r['ra']*u.deg,dec=r['dec']*u.deg,distance=d*u.pc,frame='icrs').galactic.cartesian.xyz.value
                gal[0]-=8200. # Same declared Galactic-centre reference, independent Astropy rotation.
                x,y,z=gal*[1,-1,-1]
                factor=3*30000/(3*30000+z)*700*.44/30000
                if 90000+z>300: # Match the diagnostic camera's near-plane clipping.
                    sky.append((str(source_id),[500+x*factor,350+y*factor]))
            else:
                held+=1;assert all(c['position_'+axis+'_pc'] is None for axis in 'xyz')
            negative+=int(r['parallax'] is not None and r['parallax']<0)
            bp,rp=r['phot_bp_mean_mag'],r['phot_rp_mean_mag']
            index=colour_bin(None if bp is None or rp is None else float(bp)-float(rp),BP_RP_BOUNDARIES)[0]
            hist[index]+=1
    assert seen==set(rows) and held==m['summary']['held_invalid_interval']
    max_pixels=None
    output=ROOT/'data/processed/galaxy_preview_verification'/cache.name
    output.mkdir(parents=True,exist_ok=True)
    if run_viewer:
        audit=output/'viewer.json'
        subprocess.run([str(ROOT/'target/release/starmaps-app'),'--catalogue','galaxy-preview','--no-nearby-core','--galaxy-cache',str(cache),'--audit',str(audit)],check=True,cwd=ROOT)
        v=json.loads(audit.read_text());assert v['galaxy']==m['summary'] and v['colour_histogram']==hist
        points={r['id']:r['xy'] for r in v['model_points']}
        max_pixels=max((float(np.max(abs(np.array(points[source_id])-xy))) for source_id,xy in sky),default=0.)
        assert len(points)==len(sky) and max_pixels<1e-8
    report={'status':'verified_rust_model_preview_against_all_native_records_and_astropy','cache':str(cache),
        'rows_compared':len(rows),'completed_strata':len(m['completed_partitions']),'planned_strata':1728,
        'held_invalid_interval':held,'negative_native_parallaxes_preserved':negative,
        'max_direction_error':max_direction,'max_position_error_pc':max_position,'max_face_on_projection_error_px':max_pixels,
        'units_masks_intervals_weights_exact_ids_and_native_files':'passed','partial':m['summary']['partial']}
    (output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--cache',type=Path,required=True)
    args=parser.parse_args();print(json.dumps(verify(args.cache),indent=2))


if __name__=='__main__':main()

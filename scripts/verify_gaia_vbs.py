#!/usr/bin/env python3
"""Independently verify Rust's Gaia/VBS merge, fallback bands and 3D exclusion."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
import numpy as np
import pyarrow.parquet as pq
from astropy.coordinates import SkyCoord
from astropy import units as u
from starmaps.catalogue_sources import DEFAULT_COLLECTION,load_collection
from starmaps.gaia_download import read_result
from starmaps.gaia_vbs import verify_snapshot
from starmaps.hipparcos_download import file_sha256
from starmaps.orion_review import analytic_projection
from starmaps.star_colours import colour_bin,spectral_class,BV_BOUNDARIES
from starmaps.viewer_catalogues import load_imported_catalogue,SIndex


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--collection',type=Path,default=DEFAULT_COLLECTION)
    args=parser.parse_args()
    registry=load_collection(args.collection)
    descriptor=registry['sky_supplements']['gaia-dr4']
    path=Path(descriptor['manifest']).parent
    manifest=verify_snapshot(path)
    require_hash=file_sha256(path/'manifest.json')
    if require_hash!=descriptor['manifest_sha256']:raise ValueError('Supplement manifest changed')
    output=ROOT/'data/processed/gaia_vbs_verification'
    output.mkdir(parents=True,exist_ok=True)
    protected=[Path(registry['sources']['legacy']['path']),ROOT/'data/raw/heasarc_bsc5p.tdat.gz']
    before={str(p.relative_to(ROOT)):file_sha256(p) for p in protected}
    for mode,extra in [('combined',[]),('main-only',['--no-vbs'])]:
        subprocess.run([str(ROOT/'target/release/starmaps-app'),'--collection',str(args.collection),
                        '--catalogue','gaia-dr4','--audit',str(output/(mode+'.json')),*extra],check=True,cwd=ROOT)
    combined=json.loads((output/'combined.json').read_text())
    pure=json.loads((output/'main-only.json').read_text())
    native,_=read_result(path/'full.vot');names={n.lower():n for n in native.colnames}
    payload=json.loads((path/'sky-records.json').read_text())
    lookup=json.loads((path/'lookup.json').read_text())['rows']
    gaia=load_imported_catalogue('gaia-dr4',args.collection).scene('sky',100,200000).rows
    base_ids=set(str(int(value)) for value in gaia[:,SIndex.HIP])
    expected=set();duplicates=set();aliases=set()
    for row in payload['rows']:
        if row['alias_of'] is not None:aliases.add(row['source_id']);continue
        if row['source_id'] in base_ids or row['matched_source_id'] in base_ids:
            duplicates.add(row['source_id']);continue
        expected.add(row['source_id'])
    extras={row['id']:row for row in combined['supplement_records']}
    assert set(extras)==expected and len(expected)==38 and len(duplicates)==10 and len(aliases)==1
    summary=combined['sky_supplement']
    assert (summary['native_rows'],summary['distinct_targets'],summary['alias_rows_suppressed'],
            summary['existing_main_rows_kept'],summary['added_sky_only'])==(49,48,1,10,38)
    assert combined['bright_sky']==pure['bright_sky']+38==11886
    assert combined['external_eligible']==pure['external_eligible']==190782
    assert combined['external_100pc_eligible']==pure['external_100pc_eligible']==190782
    assert combined['supplement_in_external']==pure['supplement_in_external']==0
    assert combined['external_sample']==pure['external_sample']
    # Read fallback values independently from the original verified native table.
    hip_source=registry['sources']['hipparcos-1997']
    hip=pq.read_table(Path(hip_source['normalized'])/'source_measurements.parquet',
                      columns=['HIP','Vmag','SpType','B-V','CombMag']).to_pylist()
    hip={int(row['HIP']):row for row in hip}
    native_by_id={str(int(r[names['source_id']])):r for r in native}
    points={row['id']:row for row in combined['orion_camera_forward_points']}
    max_error=0.0
    for source_id,star in extras.items():
        r=native_by_id[source_id]
        expected_direction=SkyCoord(ra=float(r['ra'])*u.deg,dec=float(r['dec'])*u.deg,frame='icrs').cartesian.xyz.value
        np.testing.assert_allclose(star['direction'],expected_direction,rtol=0,atol=2e-15)
        h=hip[int(lookup[source_id]['hip_id'])]
        assert star['magnitude']==h['Vmag'] and star['magnitude_band']=='V'
        assert 'Hipparcos' in star['magnitude_source'] and 'fallback' in star['magnitude_source']
        assert 'not Gaia G' in star['magnitude_source'] and 'bright_source_astrometry' in star['astrometry_source']
        assert star['position'] is None and star['distance_pc'] is None and star['sky_supplement']
        kind=spectral_class(h['SpType'])
        palette=kind if kind>=0 else colour_bin(h['B-V'],BV_BOUNDARIES)[0]
        assert star['palette']==palette
        xy,depth=analytic_projection([float(r['ra'])],[float(r['dec'])],84,-2,
                                    1000/(2*np.tan(np.radians(30))),(500,350))
        if depth[0]>.01:
            assert source_id in points
            max_error=max(max_error,float(np.linalg.norm(np.array(points[source_id]['xy'])-xy[0])))
    assert max_error<1e-8
    outline={'27989','24436','25336','26311','26727'}
    restored={row['name']:row['source_id'] for row in payload['rows'] if row['hip_id'] in outline}
    assert len(restored)==5 and set(restored.values())<=set(extras)
    assert {'3220756843825383936','3011968416163350272'}<=set(points) # Mintaka / Saiph retained.
    assert before=={str(p.relative_to(ROOT)):file_sha256(p) for p in protected}
    report={'status':'verified_complete_vbs_native_data_and_rust_sky_integration',
            'snapshot':str(path),'manifest_sha256':require_hash,'native_rows':49,'native_fields':62,
            'distinct_targets':48,'alias_rows_preserved_not_rendered':1,'main_matches_kept':10,
            'added_sky_only_with_hipparcos_v_fallback':38,'main_only_bright_sky':pure['bright_sky'],
            'combined_bright_sky':combined['bright_sky'],'external_eligible_unchanged':190782,
            'supplement_in_external_even_at_infinite_radius':0,'max_supplement_projection_error_px':max_error,
            'restored_orion_stars':restored,'unchanged_inputs':before,
            'photometry':'Johnson V fallback, labelled per record; no G conversion; published G estimates not used',
            'native_completeness':manifest['checks']}
    (output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()

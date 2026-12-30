#!/usr/bin/env python3
"""Compare a pre-upgrade export; independently recover image UV from all meshes."""
import argparse
import json
import math
from pathlib import Path

import numpy as np

from catalogue import DEFAULT_DATA, now, sha256
from image_models import decode_grid, verify_model

MEASUREMENTS=('pgc','name','display_name','ra_deg','dec_deg','distance_mpc','distance_error_mpc',
              'distance_lo68_mpc','distance_hi68_mpc','distance_method','distance_measurements',
              'semi_major_arcmin','semi_minor_arcmin','position_angle_deg','hubble_t','morphology',
              'b_mag','x_mpc','y_mpc','z_mpc','physical_diameter_kpc','source_id','native_json')


def axes(ra,dec):
    a,d=math.radians(ra),math.radians(dec)
    return (np.array([math.cos(d)*math.cos(a),math.cos(d)*math.sin(a),math.sin(d)]),
            np.array([-math.sin(a),math.cos(a),0.]),
            np.array([-math.sin(d)*math.cos(a),-math.sin(d)*math.sin(a),math.cos(d)]))


def recovered_uv(g,model,grid):
    # Independent inverse projection. Recover tangent rays from quantized world
    # vertices, project into the publisher's pointing, then undo image rotation.
    gl,ge,gn=axes(g['ra_deg'],g['dec_deg'])
    registration=model['registration'];cl,ce,cn=axes(registration['centre_ra_deg'],registration['centre_dec_deg'])
    factor=(g['physical_diameter_kpc']/2000)/g['distance_mpc']
    rays=gl+(grid[:,:3]@ge)[:,None]*factor*ge+(grid[:,:3]@gn)[:,None]*factor*gn
    e=(rays@ce)/(rays@cl);n=(rays@cn)/(rays@cl)
    angle=math.radians(registration['north_left_deg']);sx=2*math.tan(math.radians(registration['fov_width_deg'])/2);sy=2*math.tan(math.radians(registration['fov_height_deg'])/2)
    return .5+(-e*math.cos(angle)-n*math.sin(angle))/sx,.5+(e*math.sin(angle)-n*math.cos(angle))/sy


def verify(data,baseline=None):
    data=Path(data).resolve();payload=json.loads((data/'galaxies.json').read_text());rows={g['pgc']:g for g in payload['galaxies']}
    preserved=0;old_hash=None
    if baseline:
        baseline=Path(baseline);old_hash=sha256(baseline);old=json.loads(baseline.read_text());before={g['pgc']:g for g in old['galaxies']}
        assert rows.keys()==before.keys(),'Galaxy identities changed'
        for pgc,g in rows.items():
            previous=before[pgc]
            for field in MEASUREMENTS:assert g[field]==previous[field],f'PGC {pgc} measurement changed: {field}'
            for photo in [dict(path=previous['image_path'],sha256=previous['image_sha256']),*previous.get('details',{}).get('observations',[])]:
                assert sha256(data/photo['path'])==photo['sha256'],'Previous image bytes changed'
                # Priority display crops are retained as the primary thumbnail;
                # other originals must also remain selectable in the inspector.
                assert g['image_path']==photo['path'] or any(p['path']==photo['path'] and p['sha256']==photo['sha256'] for p in g['details']['observations']),'Previous observation inaccessible'
                preserved+=1
    max_error=0.;vertices=0;models=0;terms={}
    for g in rows.values():
        model=g.get('details',{}).get('image_model');assert model,f"Missing image model: {g['pgc']}"
        verify_model(g,model,data)
        terms[model['license_label']]=terms.get(model['license_label'],0)+1
        for level in ('preview','detail'):
            segments,grid=decode_grid(data/model[level]['path']);u,v=recovered_uv(g,model,grid)
            vv,uu=np.meshgrid(np.linspace(0,1,segments+1),np.linspace(0,1,segments+1),indexing='ij')
            error=max(float(np.abs(u-uu.ravel()).max()*model['texture']['width']),float(np.abs(v-vv.ravel()).max()*model['texture']['height']))
            assert error<.06,f"Source registration error: PGC {g['pgc']} {error} pixels"
            max_error=max(max_error,error);vertices+=len(grid)
        models+=1
    report=dict(ok=True,created_at=now(),galaxies=len(rows),baseline_json_sha256=old_hash,
                original_measurement_fields_compared=len(MEASUREMENTS),original_images_byte_identical_and_accessible=preserved,
                verified_models=models,base_vertices_independently_recovered=vertices,
                maximum_image_plane_error_source_pixels=max_error,model_source_terms=terms,
                scope='Independent inverse TAN/rotation check on every preview/detail base vertex. Depth remains illustrative; this does not establish a unique physical 3D solution.')
    (data/'quality-preservation.json').write_text(json.dumps(report,indent=2)+'\n');return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--data',type=Path,default=DEFAULT_DATA);parser.add_argument('--baseline',type=Path)
    args=parser.parse_args();print(json.dumps(verify(args.data,args.baseline),indent=2))

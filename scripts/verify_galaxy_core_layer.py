#!/usr/bin/env python3
"""Verify combined Gaia membership, uncertainty fidelity, deduplication and GPU projection."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'src')]
import numpy as np
import pyarrow as pa
import pyarrow.ipc as ipc
from astropy.coordinates import SkyCoord,Distance
from astropy import units as u
from starmaps.hipparcos_download import file_sha256
from starmaps.star_colours import colour_bin,BP_RP_BOUNDARIES
from scripts.verify_galaxy_preview import verify as verify_models


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--cache',type=Path,required=True);args=p.parse_args();cache=args.cache.resolve()
    model_report=verify_models(cache)
    out=ROOT/'data/processed/galaxy_preview_verification/combined';out.mkdir(parents=True,exist_ok=True)
    audit=out/'viewer.json'
    subprocess.run([str(ROOT/'target/release/starmaps-app'),'--catalogue','galaxy-preview','--include-nearby-core','--sample-per-stratum','4096','--galaxy-cache',str(cache),
                    '--radius','100000','--max-stars','1000000','--audit',str(audit)],check=True,cwd=ROOT)
    actual=json.loads(audit.read_text());layers=actual['galaxy_layers'];proof=layers['nearby_core'];core_path=Path(proof['cache'])
    assert file_sha256(core_path)==proof['cache_sha256']
    with ipc.open_file(cache/'stars.arrow') as reader:models={r['source_id']:r for r in reader.read_all().to_pylist()}
    core_ids=set();coords={};phot_hist=[0]*7;membership=hashlib.sha256();measurements=hashlib.sha256();max_position=0.;max_sigma=0.
    fields=['source_numeric_id','ra','dec','distance_pc','linearized_error_pc','review_linearized_error_pc','parallax','parallax_error','tentative_parallax_bias',
            'ra_error','dec_error','ra_dec_corr','ra_parallax_corr','dec_parallax_corr',*[f'direction_{a}' for a in 'xyz'],*[f'position_{a}_pc' for a in 'xyz'],
            'phot_g_mean_mag','phot_bp_mean_mag','phot_rp_mean_mag']
    with ipc.open_file(core_path) as reader:
        for i in range(reader.num_record_batches):
            batch=reader.get_batch(i);t=pa.Table.from_batches([batch]).filter(batch.column('external_eligible')).select(fields)
            if not len(t):continue
            corrected=t['parallax'].to_numpy()-t['tentative_parallax_bias'].to_numpy()
            expected_d=Distance(parallax=corrected*u.mas).pc
            point=SkyCoord(ra=t['ra'].to_numpy()*u.deg,dec=t['dec'].to_numpy()*u.deg,distance=expected_d*u.pc,frame='icrs')
            positions=np.column_stack([t[f'position_{a}_pc'].to_numpy() for a in 'xyz'])
            error=np.max(abs(point.cartesian.xyz.value.T-positions));max_position=max(max_position,float(error));assert error<2e-10
            sigma=1000*t['parallax_error'].to_numpy().astype(np.float64)/corrected**2
            err=np.max(abs(sigma-t['linearized_error_pc'].to_numpy()));max_sigma=max(max_sigma,float(err));assert err<1e-12
            for r in t.to_pylist():
                ident=r['source_numeric_id'];assert ident not in core_ids;core_ids.add(ident);membership.update(f'{ident}\n'.encode())
                values=[r[x] for x in fields[1:20]]
                measurements.update(struct.pack('<Q19d',ident,*values))
                for name in fields[20:]:
                    value=r[name];measurements.update(bytes([int(value is not None)]))
                    if value is not None:measurements.update(struct.pack('<d',value))
                coords[ident]=(r['ra'],r['dec'],r['distance_pc'])
                bp,rp=r['phot_bp_mean_mag'],r['phot_rp_mean_mag']
                phot_hist[colour_bin(None if bp is None or rp is None else bp-rp,BP_RP_BOUNDARIES)[0]]+=1
    assert len(core_ids)==proof['rows']==190782
    assert membership.hexdigest()==proof['membership_sha256']
    assert measurements.hexdigest()==proof['measurements_sha256']
    for ident,r in models.items():
        if ident not in core_ids:
            bp,rp=r['bp_mag'],r['rp_mag'];phot_hist[colour_bin(None if bp is None or rp is None else bp-rp,BP_RP_BOUNDARIES)[0]]+=1
            coords[ident]=(r['ra_deg'],r['dec_deg'],r['distance_pc'])
    assert phot_hist==actual['colour_histogram']
    overlap=core_ids&models.keys();union=core_ids|models.keys()
    assert len(overlap)==layers['overlapping_gaia_ids'] and len(union)==layers['unique_rows']
    requested=list(map(int,actual['requested_scene']['ids']));assert len(requested)==len(set(requested))
    expected=core_ids|{k for k,r in models.items() if r['renderable'] and r['distance_pc']<=100000}
    assert set(requested)==expected and core_ids<=set(requested)
    for r in actual['overlap_measurements']:
        ident=int(r['id']);assert ident in overlap
        native=models[ident];core=r['core'];assert core['source_id']==ident
        for name,value in [('distance_pc','distance_pc'),('lower_pc','lower_pc'),('upper_pc','upper_pc'),('population_weight','population_weight')]:
            np.testing.assert_equal(r['model'][name],native[value])
        np.testing.assert_allclose(r['display_position_pc'],core['position_pc'],rtol=0,atol=0)
        assert r['model']['distance_pc']==native['distance_pc']
    assert actual['requested_scene']['layers']['nearby_core']==190782
    images=ROOT/'assets/images/generated/galaxy-preview';frames=[]
    import pygame
    selected=str(next(iter(overlap))) if overlap else str(next(iter(core_ids)))
    for name,radius in [('combined-galaxy',100000),('combined-nearby-core',100)]:
        image=images/(name+'.png')
        subprocess.run([str(ROOT/'target/release/starmaps-app'),'--catalogue','galaxy-preview','--include-nearby-core','--sample-per-stratum','4096','--galaxy-cache',str(cache),
                        '--radius',str(radius),'--galaxy-focus','sun' if radius==100 else 'core',
                        '--max-stars','1000000','--inspect-id',selected,'--smoke-screenshot',str(image)],check=True,cwd=ROOT,timeout=90)
        frame=json.loads(image.with_suffix('.json').read_text());eligible=len(expected)
        assert frame['scene_records']==eligible and frame['on_screen_glyphs']>0
        assert frame['selected_layer']=='nearby_core'
        assert frame['galaxy_layers']['nearby_core']['measurements_sha256']==proof['measurements_sha256']
        pixels=pygame.surfarray.array3d(pygame.image.load(str(image))).transpose(1,0,2);errors=[];checked_core=0
        for glyph in frame['glyph_checks']:
            ident=int(glyph['id']);ra,dec,d=coords[ident]
            gal=SkyCoord(ra=ra*u.deg,dec=dec*u.deg,distance=d*u.pc,frame='icrs').galactic.cartesian.xyz.value
            if radius!=100:gal[0]-=8200.
            x,y,z=gal*[1,-1,-1]
            left,top,w,h=frame['plot_rect'];scale=min(w,h)*.44/radius*(3*radius)/(3*radius+z)
            expected_xy=np.array([left+w/2+x*scale,top+h/2+y*scale]);xy=np.array(glyph['logical_xy'])
            errors.append(float(np.max(abs(expected_xy-xy))));assert glyph['layer']==('nearby_core' if ident in core_ids else 'model_distance')
            checked_core+=int(ident in core_ids)
            px,py=np.rint(xy*frame['pixels_per_point']).astype(int);sample=pixels[max(0,py-2):py+3,max(0,px-2):px+3,:].astype(float)
            assert sample.size and np.max(abs(sample-[6,10,14]))>5
        assert len(errors)==64 and max(errors)<.002
        if radius==100:assert checked_core>0
        frames.append({'image':str(image),'radius_pc':radius,'rendered_unique_stars':eligible,'drawn_layers':frame['drawn_layers'],
            'checked_pixel_regions':len(errors),'checked_nearby_core_pixels':checked_core,'max_projection_error_logical_px':max(errors)})
    report={'status':'verified_full_combined_gaia_core_and_model_layers','core_rows':len(core_ids),'model_rows':len(models),
        'duplicate_gaia_ids_drawn_once':len(overlap),'unique_rows':len(union),'all_core_measurements_and_uncertainty_inputs_fingerprint':measurements.hexdigest(),
        'max_core_position_error_pc':max_position,'max_core_sigma_error_pc':max_sigma,'model_source_verification':model_report,
        'disk_policy':'Core cache read in place; no additional core data or automatic snapshot copies','frames':frames}
    (out/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))


if __name__=='__main__':main()

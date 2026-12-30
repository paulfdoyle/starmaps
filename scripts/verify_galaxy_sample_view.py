#!/usr/bin/env python3
"""Check real balanced prefixes and native GPU zoom with an isolated centre fixture."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'src'),str(ROOT/'tests')]
import numpy as np
import pyarrow.ipc as ipc
from astropy.coordinates import SkyCoord, CartesianRepresentation
from astropy import units as u
import pygame
from starmaps import gaia_structure as acquisition
from starmaps.hipparcos_download import file_sha256
from test_structure_import import HoldsTap

BINARY=ROOT/'target/release/starmaps-app'
CENTRE_ID='9007199254740993'


def command(extra):
    # Pin the original balanced-render regression independently of the user's
    # configured overview detail. Dense acquisition can raise that preference.
    if 'galaxy-preview' in extra and '--sample-per-stratum' not in extra:
        extra=[*extra,'--sample-per-stratum','8']
    result=subprocess.run([str(BINARY),*map(str,extra)],cwd=ROOT,capture_output=True,text=True,timeout=90)
    if result.returncode:raise RuntimeError(result.stdout+result.stderr)


def inspect_pixels(path,frame,records,*,edge=False):
    pixels=pygame.surfarray.array3d(pygame.image.load(str(path))).transpose(1,0,2)
    errors=[]
    for glyph in frame['glyph_checks']:
        r=records[glyph['id']]
        if 'ra_deg' in r:
            v=SkyCoord(ra=r['ra_deg']*u.deg,dec=r['dec_deg']*u.deg,distance=r['distance_pc']*u.pc,frame='icrs').galactic.cartesian.xyz.value
        else:
            v=np.array(r['galactic_pc'],dtype=float)
        v[0]-=8200.
        x,y,z=v[[0,2,1]]*[1,-1,1] if edge else v*[1,-1,-1]
        left,top,w,h=frame['plot_rect'];depth=3*frame['view_scale_pc']+z
        assert depth>frame['view_scale_pc']*.0001
        expected=np.array([left+w/2+x*min(w,h)*1.32/depth,top+h/2+y*min(w,h)*1.32/depth])
        xy=np.array(glyph['logical_xy']);errors.append(float(np.max(abs(expected-xy))))
        px,py=np.rint(xy*frame['pixels_per_point']).astype(int)
        sample=pixels[max(0,py-2):py+3,max(0,px-2):px+3,:].astype(float)
        assert sample.size and np.max(abs(sample-[6,10,14]))>5
    assert errors and max(errors)<.003
    return {'checked_glyphs':len(errors),'max_astropy_projection_error_logical_px':max(errors)}


def centre_fixture(root):
    class CentreTap(HoldsTap):
        def __init__(self):
            super().__init__(False)
            self.points={}
            for i,v in enumerate([[8200.,0.,0.],[8200.1,0.,0.],[8200.,.1,.1]]):
                gal=SkyCoord(CartesianRepresentation(np.array(v)*u.pc),frame='galactic')
                self.table['ra'][i]=gal.icrs.spherical.lon.deg
                self.table['dec'][i]=gal.icrs.spherical.lat.deg
                self.table['l'][i]=gal.spherical.lon.deg
                self.table['b'][i]=gal.spherical.lat.deg
                self.table['distance_gspphot'][i]=gal.spherical.distance.to_value(u.pc)
                self.points[str(self.table['source_id'][i])]={'galactic_pc':v}
            for i in range(3,6):
                r=self.table[i]
                self.points[str(r['source_id'])]={'ra_deg':float(r['ra']),'dec_deg':float(r['dec']),'distance_pc':float(r['distance_gspphot'])}
    client=CentreTap()
    parts=[dict(id=f'cell-{i:02d}-shell-{4+2*i:02d}',cell=i,healpix_nested_level=2,
        source_id_lo=i*2**55,source_id_hi=(i+1)*2**55,
        distance_lo_pc=6000 if i==0 else 16000,distance_hi_pc=10000 if i==0 else 25000) for i in range(2)]
    with patch.object(acquisition,'strata',lambda:iter(parts)):
        acquisition.acquire(3,work=root/'work',output=root/'raw',reserve=0,client=client,progress=lambda *a,**k:None)
    path=root/'work/state.json';state=json.loads(path.read_text());state.update(strata_count=1728,maximum_rows=1728*3)
    path.write_text(json.dumps(state));return root/'work',client.points


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--cache',type=Path,required=True)
    args=parser.parse_args();cache=args.cache.resolve()
    output=ROOT/'data/processed/galaxy_preview_verification/sample-view';output.mkdir(parents=True,exist_ok=True)
    images=ROOT/'assets/images/generated/galaxy-sample';images.mkdir(parents=True,exist_ok=True)
    protected=[ROOT/'data/processed/catalogue_sources.json',ROOT/'data/processed/updated_merged_star_exo_data.json',ROOT/'data/raw/heasarc_bsc5p.tdat.gz']
    before={str(p.relative_to(ROOT)):file_sha256(p) for p in protected}
    manifest_hash=file_sha256(cache/'manifest.json')
    with ipc.open_file(cache/'stars.arrow') as reader:table=reader.read_all()
    records={str(r['source_id']):r for r in table.to_pylist()}
    groups=defaultdict(list)
    for r in records.values():
        if r['renderable']:groups[r['stratum']].append(r)
    chosen={str(r['source_id']) for g in groups.values() for r in sorted(g,key=lambda r:(r['random_index'],r['source_id']))[:8]}
    first=None
    for scale in [30000,1]:
        path=output/f'audit-{scale}.json'
        command(['--catalogue','galaxy-preview','--galaxy-cache',cache,'--view-scale',scale,'--audit',path])
        v=json.loads(path.read_text());assert v['galaxy_layers'] is None
        assert set(v['requested_scene']['ids'])==chosen
        assert v['galaxy_display']['selected_core_rows']==0
        if first is None:first=v
        else:assert v['requested_scene']['ids']==first['requested_scene']['ids']
        for group in v['galaxy_display']['strata']:
            assert group['selected_rows']==min(8,group['drawable_rows'])
            if group['drawable_rows']==group['acquired_rows']:
                assert group['display_population_weight']==group['population_rows']/group['selected_rows']
    frames=[]
    for name,extra,edge in [('balanced-face-on',[],False),('balanced-edge-on',['--galaxy-edge-on'],True)]:
        path=images/(name+'.png')
        command(['--catalogue','galaxy-preview','--galaxy-cache',cache,'--smoke-screenshot',path,*extra])
        frame=json.loads(path.with_suffix('.json').read_text())
        assert frame['scene_records']==len(chosen) and frame['drawn_layers']['nearby_core']==0
        frames.append({'image':str(path),'view_scale_pc':frame['view_scale_pc'],**inspect_pixels(path,frame,records,edge=edge)})
    # Known synthetic star at the target is essential: current real sampling
    # does not guarantee a star inside each tiny central field.
    datasets=ROOT/'datasets';datasets.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=datasets,prefix='.verify-galaxy-zoom-') as d:
        root=Path(d);work,fixture_records=centre_fixture(root)
        source_hashes={p.name:file_sha256(p) for p in work.iterdir() if p.is_file()}
        ids=None
        for scale in [30000,8199,1000,100,2,1,.01]:
            path=images/(f'centre-{scale}.png')
            command(['--catalogue','galaxy-preview','--structure-work-dir',work,'--view-scale',scale,'--inspect-id',CENTRE_ID,'--smoke-screenshot',path])
            frame=json.loads(path.with_suffix('.json').read_text())
            assert frame['view_scale_pc']==scale and frame['scene_records']==6
            assert frame['selected_id']==CENTRE_ID and not frame['include_nearby_core']
            assert any(r['id']==CENTRE_ID for r in frame['glyph_checks'])
            assert frame['galaxy_display']['selected_core_rows']==0
            headless=root/'audit.jsonaudit'
            command(['--catalogue','galaxy-preview','--structure-work-dir',work,'--view-scale',scale,'--audit',headless])
            current=json.loads(headless.read_text())['requested_scene']['ids']
            if ids is None:ids=current
            else:assert current==ids
            frames.append({'fixture':'synthetic, not added to live data','image':str(path),'view_scale_pc':scale,
                           **inspect_pixels(path,frame,fixture_records)})
        assert source_hashes=={p.name:file_sha256(p) for p in work.iterdir() if p.is_file()}
    current=images/'current-default.png'
    command(['--view','sky','--smoke-screenshot',current])
    frame=json.loads(current.with_suffix('.json').read_text());assert frame['catalogue']=='legacy' and frame['scene_records']==8390
    assert before=={str(p.relative_to(ROOT)):file_sha256(p) for p in protected}
    assert file_sha256(cache/'manifest.json')==manifest_hash
    report={'status':'verified_balanced_sample_only_preview_and_continuous_centre_zoom','cache':str(cache),
        'acquired_model_rows':len(records),'balanced_model_points':len(chosen),'represented_cell_range_pairs':len(groups),
        'default_nearby_core_rows':0,'display_cap_per_pair':8,'source_data_and_native_weights_unchanged':True,
        'same_selected_ids_at_all_tested_scales':True,'current_remains_default':True,'frames':frames,
        'limits':'A sparse real sample can leave small fields empty; synthetic centre fixture tests camera correctness without inventing live stars.'}
    (output/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))


if __name__=='__main__':main()

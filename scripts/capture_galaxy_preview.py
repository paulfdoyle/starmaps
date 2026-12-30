#!/usr/bin/env python3
"""Capture real Rust GPU previews and compare glyph centres with Astropy and pixels."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
import numpy as np
import pyarrow.ipc as ipc
from astropy.coordinates import SkyCoord
from astropy import units as u
import pygame
from starmaps.hipparcos_download import file_sha256


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--cache',type=Path,required=True)
    args=parser.parse_args();cache=args.cache.resolve()
    with ipc.open_file(cache/'stars.arrow') as reader:table=reader.read_all()
    rows={str(r['source_id']):r for r in table.to_pylist()}
    eligible=sum(r['renderable'] for r in rows.values())
    inspect=next(key for key,r in rows.items() if r['renderable'] and r['distance_pc']<=30000)
    protected=[ROOT/'data/processed/catalogue_sources.json',ROOT/'data/processed/updated_merged_star_exo_data.json',ROOT/'data/raw/heasarc_bsc5p.tdat.gz']
    before={str(p.relative_to(ROOT)):file_sha256(p) for p in protected}
    output=ROOT/'assets/images/generated/galaxy-preview';output.mkdir(parents=True,exist_ok=True)
    frames=[]
    for name,extra,expected in [('face-on',['--inspect-id',inspect],eligible),('edge-on',['--galaxy-edge-on'],eligible),('spatial-budget',['--max-stars','1000'],min(1000,eligible)),('current-default',[],8390)]:
        with tempfile.TemporaryDirectory(dir=output,prefix='.capture-') as d:
            path=Path(d)/(name+'.png')
            command=[str(ROOT/'target/release/starmaps-app')]
            if name=='current-default':command+=['--view','sky']
            else:command+=['--catalogue','galaxy-preview','--no-nearby-core','--sample-per-stratum','4096','--galaxy-cache',str(cache),*extra]
            subprocess.run([*command,'--smoke-screenshot',str(path)],check=True,cwd=ROOT,timeout=60)
            frame=json.loads(path.with_suffix('.json').read_text())
            assert frame['scene_records']==expected and frame['on_screen_glyphs']>0
            pixels=pygame.surfarray.array3d(pygame.image.load(str(path))).transpose(1,0,2)
            max_error=0.;checked=0
            for point in frame['glyph_checks']:
                actual=np.array(point['logical_xy'],dtype=float)
                if name!='current-default':
                    r=rows[point['id']]
                    gal=SkyCoord(ra=r['ra_deg']*u.deg,dec=r['dec_deg']*u.deg,distance=r['distance_pc']*u.pc,frame='icrs').galactic.cartesian.xyz.value
                    gal[0]-=8200.
                    x,y,z=gal*[1,-1,-1] if name!='edge-on' else gal[[0,2,1]]*[1,-1,1]
                    left,top,w,h=frame['plot_rect'];radius=frame['radius_pc']
                    factor=min(w,h)*.44/radius*(3*radius)/(3*radius+z)
                    expected_xy=np.array([left+w/2+x*factor,top+h/2+y*factor])
                    max_error=max(max_error,float(np.max(abs(actual-expected_xy))))
                px,py=np.rint(actual*frame['pixels_per_point']).astype(int)
                sample=pixels[max(0,py-2):py+3,max(0,px-2):px+3,:].astype(float)
                assert sample.size and np.max(abs(sample-[6,10,14]))>5
                checked+=1
            assert checked>0 and max_error<.002
            if name=='current-default':
                assert frame['catalogue']=='legacy' and frame['galaxy'] is None and frame['automatic_refreshes']==0
            else:
                assert frame['catalogue']=='galaxy-preview' and frame['radius_pc']==30000 and frame['galaxy']['partial']
                assert not frame['auto_refresh_enabled'] and frame['automatic_refreshes']==0
            frame.update(image=str((output/path.name).relative_to(ROOT)),checked_glyph_pixels=checked,max_native_projection_error_logical_px=max_error)
            path.replace(output/path.name);path.with_suffix('.json').replace((output/path.name).with_suffix('.json'))
            frames.append(frame)
    assert before=={str(p.relative_to(ROOT)):file_sha256(p) for p in protected}
    report={'status':'verified_four_native_gpu_views_and_glyph_pixels','cache':str(cache),'frames':frames,'unchanged_inputs':before}
    (output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(output/'report.json')


if __name__=='__main__':main()

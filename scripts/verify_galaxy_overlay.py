#!/usr/bin/env python3
"""Check star-first GPU rendering and perspective overlay against native data."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'src')]
import numpy as np
import pygame
from verify_galaxy_density import native
from verify_galaxy_sample_view import inspect_pixels
from starmaps.hipparcos_download import file_sha256

BINARY=ROOT/'target/release/starmaps-app'
WORK=ROOT/'data/raw/in-progress/gaia-structure-v2'


def reference(frame,data,directions,edge):
    overlay=frame['density_overlay'];m=overlay['map'];v=m['view'];w,h=m['width'],m['height'];size=np.asarray(v['size'])
    d,lo,hi,weight=data[:,2:].T;valid=np.isfinite(lo)&np.isfinite(hi)&(lo>0)&(lo<=d)&(d<=hi)
    def histogram(distance,mass):
        gal=directions*distance[:,None]-np.array([8200.,0.,0.])
        xyz=gal[:,[0,2,1]]*[1,-1,1] if edge else gal*[1,-1,-1]
        depth=3*v['scale_pc']+xyz[:,2]
        xy=size/2+min(size)*1.32*xyz[:,:2]/depth[:,None]
        ix=np.floor(xy[:,0]/size[0]*w).astype(int);iy=np.floor(xy[:,1]/size[1]*h).astype(int)
        ok=valid&(depth>max(v['scale_pc']*.0001,1e-8))&(ix>=0)&(ix<w)&(iy>=0)&(iy<h)
        return np.bincount(iy[ok]*w+ix[ok],weights=mass[ok],minlength=w*h)
    median=histogram(d,weight);spread=np.zeros_like(median)
    for t in (np.arange(17)+.5)/17:
        distance=np.exp((1-2*t)*np.log(lo)+2*t*np.log(d)) if t<.5 else np.exp((2-2*t)*np.log(d)+(2*t-1)*np.log(hi))
        spread+=histogram(distance,weight/17)
    np.testing.assert_allclose(m['median_weight'],median,rtol=3e-12,atol=weight.sum()*3e-13)
    np.testing.assert_allclose(m['spread_weight'],spread,rtol=3e-12,atol=weight.sum()*3e-13)
    assert overlay['projection']=='star_camera_perspective' and overlay['units']=='relative_projected_N_over_k'
    assert overlay['opacity']==.12 and overlay['max_opacity']==.25
    assert overlay['stars_drawn_above'] and not overlay['coverage_overlay']
    assert np.isclose(sum(overlay['display_weights']),median.sum(),rtol=3e-13)
    return {'native_rows':len(data),'relative_visible_weight':float(median.sum()),
            'max_absolute_overlay_bin_error':float(max(np.max(abs(median-m['median_weight'])),np.max(abs(spread-m['spread_weight']))))}


def main():
    out=ROOT/'data/processed/galaxy_preview_verification/star-overlay';out.mkdir(parents=True,exist_ok=True)
    assert shutil.disk_usage(out).free>10*2**30+64*2**20
    protected=[ROOT/'data/processed/catalogue_sources.json',ROOT/'data/processed/updated_merged_star_exo_data.json',ROOT/'data/raw/heasarc_bsc5p.tdat.gz']
    hashes={str(p.relative_to(ROOT)):file_sha256(p) for p in protected}
    (ROOT/'datasets').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/'datasets',prefix='overlay-verification-') as name:
        pin=Path(name);raw=(WORK/'state.json').read_bytes();state=json.loads(raw);(pin/'state.json').write_bytes(raw)
        for filename in {f for p in state['partitions'] for f in p['files']}:(pin/filename).symlink_to((WORK/filename).resolve())
        data,directions,_=native(pin,state)
        import pyarrow.parquet as pq
        records={}
        for p in state['partitions']:
            if not p['sample_rows']:continue
            for r in pq.read_table(pin/(p.get('data_prefix',p['id'])+'-measurements.parquet')).to_pylist():
                records[str(r['source_id'])]={'ra_deg':r['ra'],'dec_deg':r['dec'],'distance_pc':r['distance_gspphot']}
        frames={};checks=[]
        for name,extra,edge in [('stars',[],False),('overlay',['--density-overlay'],False),
                               ('stars-edge',['--galaxy-edge-on'],True),('overlay-edge',['--galaxy-edge-on','--density-overlay'],True),
                               ('legacy-density-alias',['--galaxy-mode','density'],False),('coverage',['--galaxy-mode','coverage'],False)]:
            image=out/(name+'.png')
            subprocess.run([str(BINARY),'--catalogue','galaxy-preview','--structure-work-dir',str(pin),
                            '--smoke-screenshot',str(image),*extra],cwd=ROOT,check=True,timeout=90,stdout=subprocess.DEVNULL)
            f=json.loads(image.with_suffix('.json').read_text());frames[name]=f
            if name=='coverage':
                assert f['on_screen_glyphs']==0 and not f['density_overlay']['enabled']
                assert f['galaxy_density']['map']['input_records']==state['completed_rows'];continue
            assert f['galaxy_mode']=='stars' and f['scene_records']>0 and f['on_screen_glyphs']>0
            check={'name':name,**inspect_pixels(image,f,records,edge=edge)}
            if f['density_overlay']['enabled']:check.update(reference(f,data,directions,edge))
            else:assert f['galaxy_density'] is None
            checks.append(check);print(check,flush=True)
        for plain,over in [('stars','overlay'),('stars','legacy-density-alias'),('stars-edge','overlay-edge')]:
            a,b=frames[plain],frames[over]
            assert a['plot_rect']==b['plot_rect'],'Overlay controls resized the star viewport'
            assert a['camera_rows']==b['camera_rows'] and a['glyph_checks']==b['glyph_checks']
            assert a['scene_records']==b['scene_records'] and a['on_screen_glyphs']==b['on_screen_glyphs']
            assert a['colour_histogram']==b['colour_histogram'] and a['galaxy_display']==b['galaxy_display']
            images=[pygame.surfarray.array3d(pygame.image.load(str(out/(n+'.png')))).transpose(1,0,2).astype(int) for n in [plain,over]]
            for g in a['glyph_checks']:
                x,y=np.rint(np.asarray(g['logical_xy'])*a['pixels_per_point']).astype(int)
                peaks=[im[y-2:y+3,x-2:x+3].sum(axis=2).max() for im in images]
                assert peaks[1]>=peaks[0]-3,'Overlay dimmed a star glyph'
            left,top,w,h=a['plot_rect'];ppp=a['pixels_per_point']
            sl=(slice(int(top*ppp),int((top+h)*ppp)),slice(int(left*ppp),int((left+w)*ppp)))
            delta=images[1][sl]-images[0][sl]
            assert delta.max()>0,'Overlay made no visible contribution'
        subprocess.run([str(BINARY),'--audit',str(out/'current-default.json')],cwd=ROOT,check=True,stdout=subprocess.DEVNULL)
        assert json.loads((out/'current-default.json').read_text())['catalogue']=='legacy'
        (out/'pinned-state.json').write_bytes(raw)
    assert hashes=={str(p.relative_to(ROOT)):file_sha256(p) for p in protected}
    report={'status':'verified_individual_stars_and_optional_aligned_subtle_overlay','frames':checks,
            'unchanged_star_positions_colours_membership_and_brightness':True,'viewport_unchanged_on_toggle':True,
            'coverage_separate':True,'overlay_off_by_default':True,'opacity':.12,'opacity_cap':.25,
            'current_default_unchanged':True,'protected_hashes':hashes}
    (out/'report.json').write_text(json.dumps(report,indent=2)+'\n')


if __name__=='__main__':main()

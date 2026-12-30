#!/usr/bin/env python3
"""Independently check Rust weighted maps, HEALPix coverage and native GPU pixels.

Pins the live atomic checkpoint using temporary symlinks to immutable evidence.
Does not query Gaia, write native files or produce snapshot copies.
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
import numpy as np
import pyarrow.parquet as pq
from astropy.coordinates import SkyCoord, CartesianRepresentation
from astropy import units as u
from astropy_healpix import HEALPix
import pygame
from starmaps.hipparcos_download import file_sha256

HP=HEALPix(nside=4,order='nested',frame='icrs')
BINARY=ROOT/'target/release/starmaps-app'


def native(work,state):
    values=[];known=np.zeros((9,192),dtype=bool)
    for p in state['partitions']:
        shell=state['shell_edges_pc'].index(p['distance_lo_pc']);known[shell,p['cell']]=True
        if not p['sample_rows']:continue
        assert p['population_weight']==p['population_rows']/p['sample_rows']
        prefix=p.get('data_prefix',p['id'])
        ap={r['source_id']:r for r in pq.read_table(work/(prefix+'-ap.parquet')).to_pylist()}
        for r in pq.read_table(work/(prefix+'-measurements.parquet')).to_pylist():
            a=ap[r['source_id']]
            values.append((r['source_id'],r['ra'],r['dec'],r['distance_gspphot'],
                           a['distance_gspphot_lower'],a['distance_gspphot_upper'],p['population_weight']))
    ids=np.array([v[0] for v in values],dtype=np.uint64)
    data=np.asarray([v[1:] for v in values],dtype=float)
    assert np.isclose(data[:,5].sum(),sum(p['population_rows'] for p in state['partitions']),rtol=3e-13)
    coords=SkyCoord(ra=data[:,0]*u.deg,dec=data[:,1]*u.deg,frame='icrs')
    assert np.array_equal(HP.skycoord_to_healpix(coords),ids>>np.uint64(55))
    return data,coords.galactic.cartesian.xyz.value.T,known


def reference(map_,data,directions,known,*,edge):
    view=map_['view'];w,h=map_['width'],map_['height'];size=np.asarray(view['size'])
    scale=view['scale_pc'];factor=min(size)*.44/scale;target=np.array([8200.,0.,0.])
    area=(size[0]/w/factor)*(size[1]/h/factor)/1e6
    assert np.isclose(area,map_['pixel_area_kpc2'],rtol=3e-15)
    d,lo,hi,weight=data[:,2:].T
    valid=np.isfinite(lo)&np.isfinite(hi)&(lo>0)&(lo<=d)&(d<=hi)
    def histogram(distance,mass):
        v=directions*distance[:,None]-target
        xyz=v[:,[0,2,1]]*[1,-1,1] if edge else v*[1,-1,-1]
        xy=size/2+xyz[:,:2]*factor
        ix=np.floor(xy[:,0]/size[0]*w).astype(int);iy=np.floor(xy[:,1]/size[1]*h).astype(int)
        inside=valid&(np.abs(xyz[:,2])<=view['half_depth_pc'])&(ix>=0)&(ix<w)&(iy>=0)&(iy<h)
        return np.bincount((iy[inside]*w+ix[inside]),weights=mass[inside],minlength=w*h)
    median=histogram(d,weight)
    spread=np.zeros_like(median)
    for t in (np.arange(17)+.5)/17:
        distance=np.exp((1-2*t)*np.log(lo)+2*t*np.log(d)) if t<.5 else np.exp((2-2*t)*np.log(d)+(2*t-1)*np.log(hi))
        spread+=histogram(distance,weight/17)
    np.testing.assert_allclose(map_['median_weight'],median,rtol=3e-12,atol=weight.sum()*3e-13)
    np.testing.assert_allclose(map_['spread_weight'],spread,rtol=3e-12,atol=weight.sum()*3e-13)
    assert np.isclose(map_['input_weight'],weight.sum(),rtol=3e-13)
    assert np.isclose(map_['held_weight'],weight[~valid].sum(),rtol=3e-13)
    # Independent Galactic Cartesian -> ICRS/HEALPix, rather than Rust's
    # inverse camera matrix and its ang2pix implementation.
    xx,yy=np.meshgrid(((np.arange(w)+.5)/w-.5)*size[0]/factor,((np.arange(h)+.5)/h-.5)*size[1]/factor)
    xx=xx.ravel();yy=yy.ravel();count=np.zeros(w*h);accounted=np.zeros(w*h)
    for depth in view['half_depth_pc']*(2*(np.arange(128)+.5)/128-1):
        depth=np.full(w*h,depth)
        xyz=np.array([xx+8200.,depth,-yy]) if edge else np.array([xx+8200.,-yy,-depth])
        distance=np.linalg.norm(xyz,axis=0)
        shell=np.searchsorted([0,300,1000,3000,6000,10000,16000,25000,50000,100001],distance,side='right')-1
        good=(distance>0)&(shell>=0)&(shell<9)
        cells=HP.skycoord_to_healpix(SkyCoord(CartesianRepresentation(xyz*u.pc),frame='galactic').icrs)
        count+=good;accounted[good]+=known[shell[good],cells[good]]
    coverage=np.divide(accounted,count,out=np.full_like(count,-1.),where=count>0)
    np.testing.assert_allclose(map_['coverage_fraction'],coverage,rtol=0,atol=1e-14)
    return {'native_rows':len(data),'area_kpc2':area,'median_weight':float(median.sum()),
            'spread_weight':float(spread.sum()),'input_weight':float(weight.sum()),
            'unknown_columns':int(np.sum(coverage==0)),'partial_columns':int(np.sum((coverage>0)&(coverage<1))),
            'complete_columns':int(np.sum(coverage==1)),
            'max_absolute_weight_error':float(max(np.max(abs(median-map_['median_weight'])),np.max(abs(spread-map_['spread_weight']))))}


def presentation_reference(frame):
    density=frame['galaxy_density'];m=density['map'];p=density['presentation']
    w,h=m['width'],m['height'];style=p['style']
    support=(np.asarray(m['coverage_fraction'])>0)|(np.asarray(m['median_weight'])>0)|(np.asarray(m['spread_weight'])>0)
    support=support.reshape(h,w)
    def soften(values):
        a=np.asarray(values).reshape(h,w)
        if not style['smooth']:return a.ravel()
        total=np.zeros_like(a);output=np.zeros_like(a);offsets=[]
        for dy in range(-3,4):
            for dx in range(-3,4):
                source=(slice(max(0,-dy),min(h,h-dy)),slice(max(0,-dx),min(w,w-dx)))
                target=(slice(max(0,dy),min(h,h+dy)),slice(max(0,dx),min(w,w+dx)))
                weight=np.exp(-(dx*dx+dy*dy)/(2*.85**2))
                total[source]+=weight*support[target];offsets.append((source,target,weight))
        for source,target,weight in offsets:
            output[target]+=np.divide(a[source],total[source],out=np.zeros_like(a[source]),where=total[source]>0)*weight*support[target]
        output[total==0]+=a[total==0]
        assert np.isclose(output.sum(),a.sum(),rtol=3e-13)
        assert not np.any(output[~support])
        return output.ravel()
    median=soften(m['median_weight']);spread=soften(m['spread_weight'])
    tolerance=max(sum(m['median_weight']),sum(m['spread_weight']))*3e-13
    np.testing.assert_allclose(p['median_weight'],median,rtol=3e-12,atol=tolerance)
    np.testing.assert_allclose(p['spread_weight'],spread,rtol=3e-12,atol=tolerance)
    positive=np.sort((spread if style['spread'] else median)[(spread if style['spread'] else median)>0])
    cap=positive[int((len(positive)-1)*.999)]/m['pixel_area_kpc2']/style['exposure'] if len(positive) else 0
    assert np.isclose(p['display_cap'],cap,rtol=3e-12)
    assert p['hatching'] is False and p['raw_map_unchanged']
    return median,spread,support.ravel(),cap


def pixels(path,frame):
    density=frame['galaxy_density'];m=density['map'];w,h=m['width'],m['height'];area=m['pixel_area_kpc2']
    median,spread,support,cap=presentation_reference(frame);style=density['presentation']['style']
    checked=matched=0
    image=pygame.surfarray.array3d(pygame.image.load(str(path))).transpose(1,0,2).astype(int)
    left,top,pw,ph=frame['plot_rect'];ppp=frame['pixels_per_point']
    def sample(values,x,y):
        nx,ny=int(np.floor(x+.5)),int(np.floor(y+.5));nx=np.clip(nx,0,w-1);ny=np.clip(ny,0,h-1)
        if not support[ny*w+nx]:return 0.
        x,y=np.clip(x,0,w-1),np.clip(y,0,h-1);ix,iy=int(np.floor(x)),int(np.floor(y));fx,fy=x-ix,y-iy
        v=total=0.
        for xx,wx in [(ix,1-fx),(min(ix+1,w-1),fx)]:
            for yy,wy in [(iy,1-fy),(min(iy+1,h-1),fy)]:
                i=yy*w+xx
                if support[i]:v+=values[i]*wx*wy;total+=wx*wy
        return v/total if total>0 else 0.
    for y in range(0,h,2):
        for x in range(0,w,2):
            # Keep separate legend/inset/scale-bar overlays out of raster tests.
            if (y+.375)/h*ph>ph-190:continue
            px=int(round((left+(x+.375)/w*pw)*ppp));py=int(round((top+(y+.375)/h*ph)*ppp))
            tx=int(np.floor(((px+.5)/ppp-left)/pw*w*4));ty=int(np.floor(((py+.5)/ppp-top)/ph*h*4))
            if style['layer']=='Coverage':
                f=m['coverage_fraction'][(ty//4)*w+tx//4]
                rgb=np.array([6,10,14]) if f<0 else (np.array([24,28,35])*(1-np.sqrt(f))+np.array([154,182,198])*np.sqrt(f)).astype(int)
            else:
                xx,yy=(tx+.5)/4-.5,(ty+.5)/4-.5
                a,b=sample(median,xx,yy)/area,sample(spread,xx,yy)/area
                if style['layer']=='Uncertainty':
                    strength=(a+b)/2;change=abs(a-b)/(a+b) if a+b else 0
                    opacity=np.clip(np.arcsinh(300*strength/cap)/np.arcsinh(300),0,1) if cap>0 else 0
                    rgb=((np.array([32,44,64])*(1-change)+np.array([192,136,157])*change)*opacity+np.array([6,10,14])*(1-opacity)).astype(int)
                else:
                    value=b if style['spread'] else a
                    if value<=0 or cap<=0:rgb=np.array([6,10,14])
                    else:
                        t=np.clip(np.arcsinh(300*value/cap)/np.arcsinh(300),0,1);i=min(int(np.floor(t*4)),3);f=t*4-i
                        stops=np.array([[6,10,14],[21,32,49],[56,76,94],[152,128,98],[248,218,166]])
                        rgb=(stops[i]*(1-f)+stops[i+1]*f).astype(int)
            actual=image[py,px];checked+=1;matched+=int(np.max(abs(actual-rgb))<=2)
    assert checked>100 and matched/checked>.98,(checked,matched)
    return {'checked_gpu_pixels':checked,'matched_expected_colours':matched,'match_fraction':matched/checked,
            'presentation_weight_conservation_and_empty_gaps':True,'raw_map_unchanged':True}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work',type=Path,default=ROOT/'data/raw/in-progress/gaia-structure-v2')
    parser.add_argument('--no-gpu',action='store_true');args=parser.parse_args()
    out=ROOT/'data/processed/galaxy_preview_verification/density';out.mkdir(parents=True,exist_ok=True)
    assert shutil.disk_usage(out).free>10*2**30+64*2**20,'Preserve 10 GiB floor before verification output'
    protected=[ROOT/'data/processed/catalogue_sources.json',ROOT/'data/processed/updated_merged_star_exo_data.json',ROOT/'data/raw/heasarc_bsc5p.tdat.gz']
    hashes={str(p.relative_to(ROOT)):file_sha256(p) for p in protected}
    scratch=ROOT/'datasets';scratch.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=scratch,prefix='density-verification-') as name:
        pin=Path(name);raw=(args.work/'state.json').read_bytes();state=json.loads(raw);(pin/'state.json').write_bytes(raw)
        files={f for p in state['partitions'] for f in p['files']}
        for f in files:(pin/f).symlink_to((args.work/f).resolve())
        data,directions,known=native(pin,state)
        frames=[]
        cases=[('density-face',[]),('density-median',['--density-median']),('density-edge',['--galaxy-edge-on']),('distance-sensitivity',[]),('density-raw',['--density-raw']),('coverage',[])]
        for name,extra in cases:
            mode='uncertainty' if name=='distance-sensitivity' else 'coverage' if name=='coverage' else 'density-map'
            dest=out/(name+'.json')
            command=[str(BINARY),'--catalogue','galaxy-preview','--galaxy-mode',mode,'--structure-work-dir',str(pin),
                     '--sample-per-stratum','1','--max-stars','1',*extra]
            if args.no_gpu:command+=['--audit',str(dest)]
            else:command+=['--smoke-screenshot',str(dest.with_suffix('.png'))]
            subprocess.run(command,cwd=ROOT,check=True,timeout=90,stdout=subprocess.DEVNULL)
            frame=json.loads(dest.read_text());m=frame['galaxy_density']['map']
            check=reference(m,data,directions,known,edge='--galaxy-edge-on' in extra)
            assert m['input_records']==state['completed_rows'] and m['accounted_strata']==len(state['partitions'])
            if not args.no_gpu:
                assert frame['scene_records']==1 and frame['on_screen_glyphs']==0
                check.update(pixels(dest.with_suffix('.png'),frame))
            frames.append({'name':name,**check});print(name,check,flush=True)
        subprocess.run([str(BINARY),'--audit',str(out/'current-default.json')],cwd=ROOT,check=True,stdout=subprocess.DEVNULL)
        assert json.loads((out/'current-default.json').read_text())['catalogue']=='legacy'
        (out/'pinned-state.json').write_bytes(raw)
    assert hashes=={str(p.relative_to(ROOT)):file_sha256(p) for p in protected}
    result={'status':'verified_rust_density_against_independent_native_astropy_healpix_and_numpy',
        'frames':frames,'native_rows':state['completed_rows'],'native_partitions':len(state['partitions']),
        'point_scene_budget_does_not_thin_density':True,'current_default_unchanged':True,'protected_hashes':hashes,
        'scientific_scope':'N/k weighted selected-source model projection. Interval-spread illustration inside native p16..p84, not a posterior or density confidence bound. Geometric coverage probes, not survey completeness.'}
    (out/'report.json').write_text(json.dumps(result,indent=2)+'\n')


if __name__=='__main__':main()

#!/usr/bin/env python3
"""Verify complete light/diagnostic buffers and optionally native GPU captures."""
import argparse
import json
from pathlib import Path
import numpy as np
from audit_gaia_galaxy_feasibility import digest, save

ROOT=Path(__file__).resolve().parents[1]


def verify(output,captures=None):
    d=json.loads((output/'manifest.json').read_text());c=d['counts'];sky=d['sky']
    assert d['status']=='complete' and not d['test_subset']
    assert c['source_rows']==d['native_source_rows']==d['expected_main_rows']==2000033276
    assert sum(c[k] for k in ['usable_parallax','native_distance_fallback','prior_only','invalid_direction'])==c['source_rows']
    assert digest(output/'inputs.json')==d['input_manifest_sha256']
    inputs=json.loads((output/'inputs.json').read_text())
    assert sum(p['rows'] for p in inputs['files'])==c['source_rows']
    assert len(inputs['files'])==d['source_files_verified']==2813
    for path,sha in d['protected_inputs'].items(): assert digest(ROOT/path)==sha
    assert digest(output/sky['rgb_file'])==sky['rgb_sha256']
    assert digest(output/sky['counts_file'])==sky['counts_sha256']
    counts=np.fromfile(output/sky['counts_file'],dtype='<u8').reshape(sky['height'],sky['width'])
    rgb=np.fromfile(output/sky['rgb_file'],dtype='<f4').reshape(sky['height'],sky['width'],3)
    assert int(counts.sum())+c['invalid_direction']==c['source_rows']
    assert np.all(np.isfinite(rgb)) and np.all(rgb>=0)
    arrays=np.load(output/'count-and-flux.npz')
    np.testing.assert_array_equal(counts,arrays['sky_counts'])
    expected=arrays['rgb_flux']/(4*np.pi/(sky['width']*sky['height']))
    np.testing.assert_array_equal(rgb,expected.astype('<f4'))
    recovered=float((rgb.astype(float)@np.array([.2126,.7152,.0722])).sum()*(4*np.pi/(sky['width']*sky['height'])))
    assert abs(recovered/c['sky_flux_g15_units']-1)<1e-6
    frames={}
    assert len(d['frames'])==18 and len(d['methods'])==9 and 'hybrid' in d['methods']
    for f in d['frames']:
        assert f['file']==f['id']+'.f64' and digest(output/f['file'])==f['sha256']
        values=np.fromfile(output/f['file'],dtype='<f8').reshape(800,800)
        assert np.all(np.isfinite(values)) and np.all(values>=0)
        assert abs(float(values.sum())-f['rows_in_frame'])<.01
        assert abs(f['rows_in_frame']+f['rows_outside_frame']-f['population_rows'])<.01
        frames[f['id']]=values
    for axis in ['face','edge']:
        np.testing.assert_array_equal(frames['best_broad_'+axis],
            frames['supported_'+axis]+frames['uncertain_'+axis]+frames['fallback_'+axis])
        assert np.all(frames['stellar_'+axis]<=frames['best_broad_'+axis])
        assert abs(next(f for f in d['frames']if f['id']=='hybrid_'+axis)['population_rows']-(c['source_rows']-c['invalid_direction']))<.01
    hybrid=json.loads((output/'hybrid-correction.json').read_text())
    assert hybrid['source_rows']==c['source_rows'] and hybrid['files_rehashed']==2813
    assert digest(output/'hybrid-correction.npz')==hybrid['correction_sha256']
    correction=np.load(output/'hybrid-correction.npz')
    for i,axis in enumerate(('face','edge')):
        np.testing.assert_array_equal(frames['hybrid_'+axis],frames['best_broad_'+axis]+correction['delta'][i])
    result={'status':'passed','native_source_rows':c['source_rows'],'faint_sources':c['sky_faint_rows'],
            'all_sources_accounted_in_angular_map':True,'all_source_distance_routes_reconcile':True,
            'faint_flux_conserved_relative_error':abs(recovered/c['sky_flux_g15_units']-1),
            'all_raster_hashes_and_sums_verified':True,'broad_map_equals_supported_plus_uncertain_plus_fallback':True,
            'original_catalogue_inputs_unchanged':True,
            'within_5_kpc_percent':{k:100*v['within_5_kpc']/v['rows'] for k,v in d['metrics'].items()}}
    if captures:
        on=json.loads((captures/'sky-on.json').read_text());off=json.loads((captures/'sky-off.json').read_text())
        assert on['gaia_faint_sky']['ready'] and on['gaia_faint_sky']['enabled']
        assert not off['gaia_faint_sky']['enabled']
        for field in ['catalogue','sky','scene_records','eligible','on_screen_glyphs','glyph_checks','camera_rows','plot_rect']:
            assert on[field]==off[field],field
        assert on['scene_records']==8390
        # Independent sky direction samples must land at the camera ray that
        # sampled the background, using Astropy-derived observer geometry.
        from astropy.coordinates import SkyCoord,EarthLocation,AltAz
        from astropy.time import Time
        from astropy import units as u
        from astropy.utils import iers
        iers.conf.auto_download=False;iers.conf.auto_max_age=None
        observer=on['earth_observer']['observer']
        location=EarthLocation.from_geodetic(observer['longitude_deg']*u.deg,observer['latitude_deg']*u.deg,observer['height_m']*u.m)
        horizontal=AltAz(obstime=Time(on['earth_observer']['utc']),location=location,pressure=0*u.hPa)
        rect=on['plot_rect'];scale=512/max(rect[2:]);w=max(8,round(rect[2]*scale));h=max(8,round(rect[3]*scale))
        focal=max(w,h)/(2*np.tan(np.deg2rad(on['fov_deg'])/2))
        maximum_direction_error=0.
        for check in on['gaia_faint_sky']['projection_checks']:
            icrs=check['icrs']
            coord=SkyCoord(ra=np.arctan2(icrs[1],icrs[0])*u.rad,dec=np.arcsin(np.clip(icrs[2],-1,1))*u.rad,frame='icrs')
            ref=coord.galactic.cartesian.xyz.value
            assert np.max(abs(ref-check['galactic']))<1e-12
            observed=coord.transform_to(horizontal)
            az,alt=observed.az.rad,observed.alt.rad
            enu=np.array([np.cos(alt)*np.sin(az),np.cos(alt)*np.cos(az),np.sin(alt)])
            ray=np.array(on['camera_rows'])@enu
            x,y=check['texture_pixel'];expected_ray=np.array([(x+.5-w/2)/focal,(y+.5-h/2)/focal,1.]);expected_ray/=np.linalg.norm(expected_ray)
            maximum_direction_error=max(maximum_direction_error,float(np.max(abs(ray-expected_ray))))
        assert maximum_direction_error<1e-7
        from PIL import Image
        on_pixels=np.array(Image.open(captures/'sky-on.png'))
        off_pixels=np.array(Image.open(captures/'sky-off.png'))
        changed=int(np.any(on_pixels[:,:,:3]!=off_pixels[:,:,:3],axis=2).sum())
        assert changed>10000
        background_matches=0
        for check in on['gaia_faint_sky']['projection_checks']:
            x,y=[round(v*on['pixels_per_point']) for v in check['logical_xy']]
            actual=on_pixels[y,x,:3].astype(int)
            background_matches+=int(np.max(abs(actual-np.array(check['rgb'])))<=3)
        assert background_matches>=max(3,len(on['gaia_faint_sky']['projection_checks'])//2)
        result['gpu_sky']={'bright_star_scene_and_screen_positions_identical':True,
                           'bright_stars':on['scene_records'],'sky_projection_checks':len(on['gaia_faint_sky']['projection_checks']),
                           'independent_astropy_max_direction_error':maximum_direction_error,
                           'changed_image_pixels':changed,
                           'verified_background_gpu_colours':background_matches,
                           'background_render_ms':on['gaia_faint_sky']['last_background_render_ms']}
        diagnostic_checks=[]
        stops=np.array([[6,10,14],[42,26,80],[155,44,110],[242,121,64],[255,244,177]],dtype=float)
        for path in sorted(captures.glob('diagnostic-*.json')):
            capture=json.loads(path.read_text());diag=capture['gaia_distance_diagnostics']
            assert diag['ready']and diag['native_source_rows']==2000033276
            pixels=np.array(Image.open(path.with_suffix('.png')))
            image=frames[diag['method']+'_'+diag['axis']]
            maximum=np.log1p(image.max())
            cx,cy,cw,ch=diag['canvas'];vx,vy,vw,vh=diag['viewport'];ppp=capture['pixels_per_point']
            checked=matched=0
            for iy in range(230,600,37):
                for ix in range(230,600,37):
                    x=cx+(ix+.5)/800*cw;y=cy+(799-iy+.5)/800*ch
                    if not(vx+10<x<vx+vw-10 and vy+10<y<vy+vh-20):continue
                    value=image[iy,ix];t=np.clip(np.log1p(value)/maximum,0,1)*4
                    k=min(3,int(t));f=t-k;expected=np.array(stops[k]*(1-f)+stops[k+1]*f,dtype=np.uint8)
                    actual=pixels[round(y*ppp),round(x*ppp),:3]
                    matched+=int(np.max(abs(actual.astype(int)-expected.astype(int)))<=2);checked+=1
            assert checked>=10 and matched>=checked*.75,(path,checked,matched)
            diagnostic_checks.append({'capture':path.stem,'pixels_checked':checked,'pixels_matched':matched})
        assert len(diagnostic_checks)>=6
        result['gpu_diagnostics']=diagnostic_checks
    save(output/'verification.json',result)
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,default=ROOT/'datasets/gaia-light-diagnostics/v1')
    p.add_argument('--captures',type=Path)
    a=p.parse_args();verify(a.output,a.captures)

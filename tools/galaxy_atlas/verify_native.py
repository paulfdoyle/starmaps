#!/usr/bin/env python3
"""Capture real native windows; independently check centres and model projection."""
import argparse
import json
import math
import subprocess
from pathlib import Path
from catalogue import DEFAULT_DATA, ROOT, sha256


def project(position, view, mode):
    left, top, width, height = view['plot_rect']
    vector = position if mode=='sky' else [a-b for a,b in zip(position,view['target_mpc'])]
    x,y,z = [sum(a*b for a,b in zip(axis,vector)) for axis in view['camera_rows']]
    if mode=='sky':
        focal=max(width,height)/(2*math.tan(math.radians(view['fov_deg'])/2))
        return [left+width/2+focal*x/z,top+height/2+focal*y/z]
    radius=view['view_scale_mpc']
    factor=min(width,height)*.44/radius*(1 if view.get("projection")=="orthographic_inspection" else 3*radius/(3*radius+z))
    return [left+width/2+x*factor,top+height/2+y*factor]


def main(data=DEFAULT_DATA):
    data=data.resolve()
    out=data/'native-verification';out.mkdir(parents=True,exist_ok=True)
    executable=ROOT/'target/release/starmaps-app'
    protected=[ROOT/'data/processed/updated_merged_star_exo_data.json',ROOT/'data/raw/heasarc_bsc5p.tdat.gz']
    before={str(p):sha256(p) for p in protected}
    payload=json.loads((data/'galaxies.json').read_text())
    rows={g['pgc']:g for g in payload['galaxies']}
    for pgc in (2557,3085,17223):
        assert pgc in rows
    export_hash=sha256(data/'galaxies.json')
    frames=[];max_error=0.;model_samples=0
    scenarios=[('map',('MilkyWay',None),'review-milky-way'),('map',None,'galaxies'),('sky',None,'galaxies-sky'),('images',None,'galaxies-images'),
               ('map',('M31',2557),'review-m31'),('map',('LMC',17223),'review-lmc'),('map',('SMC',3085),'review-smc'),('map',('M51',47404),'review-m51'),('map',('NGC1300',next(g['pgc'] for g in rows.values() if g['name']=='NGC1300')),'review-ngc1300')]
    for mode,focus,name in scenarios:
        image=out/(name+'.png')
        command=[str(executable),'--catalogue','galaxies','--galaxies-catalogue','illustrated','--galaxies-dir',str(data),'--galaxies-view',mode,'--smoke-screenshot',str(image)]
        if focus: command+=['--inspect-id',focus[0]]
        subprocess.run(command,cwd=ROOT,timeout=90,check=True)
        report=json.loads(image.with_suffix('.json').read_text())
        view=report['extragalactic'];collection=view['collection']
        assert report['catalogue']=='galaxies' and report['units']=='Mpc'
        assert collection['objects']==collection['verified_images']==view['textures']==collection['models']==len(rows)
        assert collection['verified_observations']==sum(len(g.get('details',{}).get('observations',[])) for g in rows.values())
        assert collection['export_sha256']==export_hash
        assert collection['image_guided_models']==len(rows)
        assert collection['stellar_records']==0 and not view['stellar_filters_applied']
        assert view['on_screen']>0 and view['view']==mode
        mw=bool(focus and focus[0]=='MilkyWay')
        if mode=='map':
            assert view['flight_seconds']==2.5 and view['home_reference']['locator_visible']==(not mw)
            assert abs(math.dist(view['home_reference']['origin_mpc'],[0,0,0])-.0082)<1e-10
            assert view['default_orbit_pivot_mpc']==view['home_reference']['origin_mpc']
            if not focus:
                reference=view['milky_way_model']
                assert reference['illustrative'] and reference['diameter_kpc']==30 and reference['radius_mpc']==.015 and reference['size_boost']==1
                assert reference['points']>0 and reference['drawn']>0
                assert view['target_mpc']==reference['centre_mpc']
                for point in reference['samples']:
                    world=[a+b*.015 for a,b in zip(reference['centre_mpc'],point['offset_unit'])]
                    assert max(abs(a-b) for a,b in zip(world,point['world_position_mpc']))<1e-10
                    assert max(abs(a-b) for a,b in zip(project(world,view,mode),point['logical_xy']))<.001
            assert abs(sum(v*v for v in view['home_reference']['direction_right_down_forward'])-1)<1e-8
            if not focus: assert view['home_reference']['world_marker_visible']
        if mode=='images':
            assert view['on_screen']<len(rows),'Gallery counts visible cards, not the whole collection'
        else:
            assert view['glyph_checks'] or mw
            for glyph in view['glyph_checks']:
                g=rows[glyph['pgc']];ra,dec=math.radians(g['ra_deg']),math.radians(g['dec_deg'])
                position=[g['distance_mpc']*math.cos(dec)*math.cos(ra),g['distance_mpc']*math.cos(dec)*math.sin(ra),g['distance_mpc']*math.sin(dec)]
                assert max(abs(a-b) for a,b in zip(position,glyph['position_mpc']))<1e-8
                error=max(abs(a-b) for a,b in zip(project(position,view,mode),glyph['logical_xy']))
                max_error=max(max_error,error);assert error<.001
            if mode=='map':
                assert view['photo_surfaces_in_scene']==0
                assert view['overview_detail_cached']<=view['overview_detail_limit']==4
                assert view['representation']==('volumetric_points' if focus else 'adaptive_volumetric_points')
                assert (view['model_particles']>90_000) if focus else 0<view['model_particles']<=view['overview_point_budget']==240000
                if not focus:
                    assert view['overview_models']
                    assert all(e['diameter_pixels']<=max(9,e['physical_diameter_pixels'])+1e-8 for e in view['overview_models'])
                    assert all(e['points'] in (96,384,1536,6144,24576,100000) for e in view['overview_models'])
                    assert all(e['display_radius_mpc']>=e['physical_radius_mpc'] for e in view['overview_models'])
                points=view['milky_way_model']['samples'] if mw else view['model_checks']
                assert points
                if mw:
                    assert view['milky_way_selected'] and view['milky_way_model']['points']==100000
                    assert view['sun_marker']['visible'] and view['sun_marker']['world_position_mpc']==[0,0,0]
                    assert max(abs(a-b) for a,b in zip(project([0,0,0],view,mode),view['sun_marker']['logical_xy']))<.001
                for point in points:
                    g=None if mw else rows[point['pgc']]
                    centre=view['milky_way_model']['centre_mpc'] if mw else [g[k] for k in ('x_mpc','y_mpc','z_mpc')]
                    world=[a+b*point['model_radius_mpc'] for a,b in zip(centre,point['offset_unit'])]
                    assert max(abs(a-b) for a,b in zip(world,point['world_position_mpc']))<1e-10
                    error=max(abs(a-b) for a,b in zip(project(world,view,mode),point['logical_xy']))
                    max_error=max(max_error,error);assert error<.001;model_samples+=1
                    if focus:
                        assert abs(point['model_radius_mpc']-(.015 if mw else g['physical_diameter_kpc']/2000))<1e-12
        if focus:
            assert not view['transition_active']
            trace=view['transition_samples'];assert len(trace)>=5 and trace[0]['progress']==0 and trace[-1]['progress']==1
            assert all(p['scale']>0 and 0<=p['perspective']<=1 for p in trace)
            assert all(a['progress']<=b['progress'] for a,b in zip(trace,trace[1:]))
            assert trace[-1]['elapsed_seconds']>=2.5
            assert trace[0]['perspective']==1 and trace[-1]['perspective']==0
            assert view['inspection'] and view['detail_ready'] and view['generated_points']==100_000
            assert view['on_screen']==1
            if focus[0] in ('M31','M51','NGC1300'): assert view['disc_points']>0 and view['bulge_points']>0
            assert view['selected_pgc']==focus[1] and view['physical_scale']
        frames.append(dict(mode=mode,focus=focus[0] if focus else None,objects=len(rows),on_screen=view['on_screen'],model_particles=view['model_particles'],image=str(image.relative_to(ROOT)),gpu=report['gpu']))
    image=out/'review-nearby-gaia.png'
    subprocess.run([str(executable),'--catalogue','galaxies','--galaxies-catalogue','illustrated','--galaxies-dir',str(data),'--inspect-id','Sun','--smoke-screenshot',str(image)],cwd=ROOT,timeout=90,check=True)
    star_report=json.loads(image.with_suffix('.json').read_text());view=star_report['extragalactic'];near=view['nearby_gaia']
    snapshot=json.loads((data/'nearby-gaia.json').read_text());snapshot_manifest=json.loads((data/'nearby-gaia-manifest.json').read_text())
    assert sha256(data/'nearby-gaia.json')==snapshot_manifest['sha256']
    assert near['active'] and near['stars']==len(snapshot['stars'])==23702 and near['radius_pc']==50 and near['mix']==1
    assert view['orbit_pivot_mpc']==view['target_mpc']==[0,0,0] and view['scroll_out_returns']
    assert not near['error'] and view['sun_marker']['visible'] and view['on_screen']>20000
    assert near['checks']
    for point in near['checks']:
        source=snapshot['stars'][point['particle']]
        world=[x/1e6 for x in source['position_pc']]
        assert max(abs(a-b) for a,b in zip(world,point['world_position_mpc']))<1e-12
        assert max(abs(a-b) for a,b in zip(project(world,view,'map'),point['logical_xy']))<.001
    frames.append(dict(mode='nearby-gaia',focus='Sun',objects=near['stars'],on_screen=view['on_screen'],image=str(image.relative_to(ROOT)),gpu=star_report['gpu']))
    image=out/'review-gaia-star.png'
    source_id='5853498713190525696'
    subprocess.run([str(executable),'--catalogue','galaxies','--galaxies-catalogue','illustrated','--galaxies-dir',str(data),'--inspect-id','StarSurface:'+source_id,'--smoke-screenshot',str(image)],cwd=ROOT,timeout=90,check=True)
    capture=json.loads(image.with_suffix('.json').read_text());view=capture['extragalactic']
    selected=view['selected_star'];source=next(s for s in snapshot['stars'] if s['source_id']==source_id)
    assert selected==source and selected['names'][0]=='Proxima Cen'
    assert abs(selected['distance_pc']-1.3019390038477743)<1e-12
    assert selected['g_mag']==9.022175788879395 and 'Proxima Cen b' in selected['planets']
    world=[v/1e6 for v in source['position_pc']]
    assert view['orbit_pivot_mpc']==view['target_mpc']==world
    marker=view['star_marker']
    assert marker['source_id']==source_id and marker['world_position_mpc']==world
    assert max(abs(a-b) for a,b in zip(project(world,view,'map'),marker['logical_xy']))<.001
    assert view['nearby_gaia']['active'] and view['nearby_gaia']['stars']==23702
    assert view['sun_marker']['visible'] and not view['transition_active']
    assert view['transition_samples'][-1]['elapsed_seconds']>=2.5
    assert view['scroll_out_returns'] and view['on_screen']>0
    surface=view['stellar_surface'];radius=source['stellar_parameters']['radius_solar']['value']*6.957e8/3.0856775814913673e22
    expected_pixels=min(view['plot_rect'][2:])*.44*radius/view['view_scale_mpc']
    assert surface['visible'] and surface['lod']=='photosphere' and surface['physical_scale']
    assert abs(surface['radius_mpc']-radius)<1e-28 and abs(surface['radius_logical_pixels']-expected_pixels)<.001
    assert source['rgb']==[255,182,103] and surface['radius_solar']==.141
    frames.append(dict(mode='gaia-star',focus=selected['names'][0],source_id=source_id,objects=23702,on_screen=view['on_screen'],image=str(image.relative_to(ROOT)),gpu=capture['gpu']))
    unknown=next(s for s in snapshot['stars'] if not (s.get('stellar_parameters') or {}).get('radius_solar'))
    hot=max((s for s in snapshot['stars'] if (s.get('stellar_parameters') or {}).get('radius_solar') and s['stellar_parameters'].get('temperature_k')),key=lambda s:s['stellar_parameters']['temperature_k']['value'])
    for tag,source in [('unknown-radius',unknown),('hotter-star',hot)]:
        image=out/('review-'+tag+'.png')
        subprocess.run([str(executable),'--catalogue','galaxies','--galaxies-catalogue','illustrated','--galaxies-dir',str(data),'--inspect-id','StarSurface:'+source['source_id'],'--smoke-screenshot',str(image)],cwd=ROOT,timeout=90,check=True)
        capture=json.loads(image.with_suffix('.json').read_text());view=capture['extragalactic'];surface=view['stellar_surface']
        assert view['selected_star']==source
        if tag=='unknown-radius':
            assert not surface['visible'] and source['stellar_parameters'] is None
        else:
            radius=source['stellar_parameters']['radius_solar']['value']*6.957e8/3.0856775814913673e22
            assert surface['visible'] and abs(surface['radius_mpc']-radius)<1e-28
            assert source['rgb']!=[255,182,103]
        frames.append(dict(mode=tag,source_id=source['source_id'],name=source['names'],image=str(image.relative_to(ROOT)),gpu=capture['gpu']))
    # Planetary systems: compare physical AU positions against an independent
    # Newton solution, then independently project the recorded body centres.
    proxima=next(s for s in snapshot['stars'] if s['source_id']=='5853498713190525696')
    published=next((host,i) for host in snapshot['stars'] for i,p in enumerate(host['planetary_system']) if p['semi_major_au'] and p['radius_earth'] and p['radius_earth']['origin']=='published')
    missing=next((host,i) for host in snapshot['stars'] for i,p in enumerate(host['planetary_system']) if p['semi_major_au'] and p['radius_earth'] is None)
    eccentric=max((host for host in snapshot['stars'] if any(p['semi_major_au'] and p['eccentricity'] for p in host['planetary_system'])),key=lambda host:max((p['eccentricity']['value'] for p in host['planetary_system'] if p['semi_major_au'] and p['eccentricity']),default=0))
    cases=[('proxima-system',proxima,None),('proxima-b',proxima,next(i for i,p in enumerate(proxima['planetary_system']) if p['name']=='Proxima Cen b')),('published-planet',*published),('planet-radius-unavailable',*missing),('eccentric-system',eccentric,None)]
    au_mpc=149597870700/3.0856775814913673e22;planet_samples=0;max_planet_projection_error=0.
    for tag,host,index in cases:
        image=out/('review-'+tag+'.png')
        focus=('Gaia:'+host['source_id']) if index is None else 'Planet:'+host['source_id']+':'+host['planetary_system'][index]['name']
        subprocess.run([str(executable),'--catalogue','galaxies','--galaxies-catalogue','illustrated','--galaxies-dir',str(data),'--inspect-id',focus,'--smoke-screenshot',str(image)],cwd=ROOT,timeout=90,check=True)
        capture=json.loads(image.with_suffix('.json').read_text());view=capture['extragalactic'];system=view['planetary_system']
        assert view['selected_star']==host and system['physical_orbit_scale'] and system['simulation_days']==0
        assert len(system['planets'])==sum(p['semi_major_au'] is not None for p in host['planetary_system'])
        ra,dec=math.radians(host['ra_deg']),math.radians(host['dec_deg']);origin=[x/1e6 for x in host['position_pc']]
        east=[-math.sin(ra),math.cos(ra),0];north=[-math.sin(dec)*math.cos(ra),-math.sin(dec)*math.sin(ra),math.cos(dec)];radial=[math.cos(dec)*math.cos(ra),math.cos(dec)*math.sin(ra),math.sin(dec)]
        for point in system['planets']:
            p=host['planetary_system'][point['index']];a=p['semi_major_au']['value'];e=(p['eccentricity'] or {}).get('value',0);inc=math.radians((p['inclination_deg'] or {}).get('value',0));mean=(.6+point['index']*2.399963229728653)%(2*math.pi);angle=mean if e<.8 else math.pi
            for _ in range(40):angle-=(angle-e*math.sin(angle)-mean)/(1-e*math.cos(angle))
            x,y=a*(math.cos(angle)-e),a*math.sqrt(1-e*e)*math.sin(angle)
            offset=[east[k]*x+(north[k]*math.cos(inc)+radial[k]*math.sin(inc))*y for k in range(3)]
            assert max(abs(a-b) for a,b in zip(offset,point['offset_au']))<1e-10
            world=[origin[k]+offset[k]*au_mpc for k in range(3)]
            assert max(abs(a-b) for a,b in zip(world,point['world_position_mpc']))<1e-20
            if point['logical_xy']:
                error=max(abs(a-b) for a,b in zip(project(point['world_position_mpc'],view,'map'),point['logical_xy']));max_planet_projection_error=max(max_planet_projection_error,error);assert error<.002
            planet_samples+=1
        if index is not None:
            selected=host['planetary_system'][index];assert view['selected_planet']==selected
            point=next(p for p in system['planets'] if p['index']==index);assert view['target_mpc']==point['world_position_mpc']
            if selected['radius_earth']:
                radius=selected['radius_earth']['value']*6378100/3.0856775814913673e22;assert point['surface']['visible'];assert abs(point['surface']['radius_mpc']-radius)<1e-28;assert point['surface']['radius_origin']==selected['radius_earth']['origin']
            else:assert not point['surface']['visible']
        frames.append(dict(mode=tag,source_id=host['source_id'],planet=view['selected_planet']['name'] if view['selected_planet'] else None,image=str(image.relative_to(ROOT)),gpu=capture['gpu']))
    current=out/'current-regression.png'
    subprocess.run([str(executable),'--catalogue','legacy','--radius','100','--smoke-screenshot',str(current)],cwd=ROOT,timeout=90,check=True)
    star=json.loads(current.with_suffix('.json').read_text())
    assert star['catalogue']=='legacy' and star['scene_records']>0 and star['on_screen_glyphs']>0
    assert before=={str(p):sha256(p) for p in protected}
    assert sha256(data/'galaxies.json')==export_hash
    report=dict(ok=True,galaxies=len(rows),export_sha256=export_hash,frames=frames,
                model_samples_independently_projected=model_samples,planet_samples_independently_verified=planet_samples,max_planet_projection_error_logical_pixels=max_planet_projection_error,max_independent_projection_error_logical_pixels=max_error,
                current_stellar_scene_records=star['scene_records'],protected_stellar_inputs_unchanged=True,
                scope='Actual native GPU captures, catalogue-centre checks, physical D25 model radii and independent model/centre projection. Interactive controls are checked separately.')
    (out/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--data',type=Path,default=DEFAULT_DATA)
    main(parser.parse_args().data)

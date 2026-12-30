#!/usr/bin/env python3
"""Independently verify native Solar System GPU captures and physical units.

First build the viewer, then run this script. Captures are saved in the atlas.
"""
import json
import math
import subprocess
from pathlib import Path
from verify_native import project
ROOT=Path(__file__).resolve().parents[2]
DATA=ROOT/'datasets/galaxy_atlas'

def independent_position(planet):
    if planet.get('states'):
        return planet['states'][0][1:4]
    a,e,inc,longitude,peri,node=planet['solar_orbit']['elements']
    mean=math.radians(longitude-peri)%(2*math.pi)
    eccentric=mean
    for _ in range(20):
        eccentric-=(eccentric-e*math.sin(eccentric)-mean)/(1-e*math.cos(eccentric))
    x=a*(math.cos(eccentric)-e);y=a*math.sqrt(1-e*e)*math.sin(eccentric)
    # Explicit three rotations rather than the runtime's expanded matrix.
    w=math.radians(peri-node);inc=math.radians(inc);node=math.radians(node)
    x,y=math.cos(w)*x-math.sin(w)*y,math.sin(w)*x+math.cos(w)*y
    y,z=math.cos(inc)*y,math.sin(inc)*y
    x,y=math.cos(node)*x-math.sin(node)*y,math.sin(node)*x+math.cos(node)*y
    eps=math.radians(23.43928)
    return [x,math.cos(eps)*y-math.sin(eps)*z,math.sin(eps)*y+math.cos(eps)*z]

def main():
    out=DATA/'native-verification';reference=json.loads((DATA/'solar-system.json').read_text())
    checks=[];max_error=0.
    for query,name in [('SolarSystem','review-solar-system'),('Planet:Sun:Earth','review-solar-earth'),('Planet:Sun:Jupiter','review-solar-jupiter')]:
        image=out/(name+'.png')
        subprocess.run([str(ROOT/'target/release/starmaps-app'),'--catalogue','galaxies','--galaxies-catalogue','illustrated','--galaxies-dir',str(DATA),'--inspect-id',query,'--smoke-screenshot',str(image)],cwd=ROOT,check=True,timeout=120)
        view=json.loads(image.with_suffix('.json').read_text())['extragalactic']
        assert view['selected_star']['source_id']=='Sun'
        assert view['nearby_gaia']['stars']==23702
        planets=view['planetary_system']['planets'];assert len(planets)==8
        for actual in planets:
            planet=reference['star']['planetary_system'][actual['index']]
            expected=independent_position(planet)
            assert actual['name']==planet['name']
            assert max(abs(a-b) for a,b in zip(actual['offset_au'],expected))<1e-12
            world=[v*149597870700/3.0856775814913673e22 for v in expected]
            assert max(abs(a-b) for a,b in zip(actual['world_position_mpc'],world))<1e-23
            if actual['logical_xy']:
                error=max(abs(a-b) for a,b in zip(project(world,view,'map'),actual['logical_xy']))
                max_error=max(max_error,error);assert error<.002
            radius=planet['radius_earth']['value']*6378100/3.0856775814913673e22
            surface=actual['surface']
            if surface and 'radius_mpc' in surface:
                assert abs(surface['radius_mpc']/radius-1)<1e-14
        if query=='SolarSystem':
            assert view['selected_planet'] is None
            assert view['target_mpc']==[0,0,0]
        else:
            selected=view['selected_planet'];assert selected['name']==query.split(':')[-1]
            body=next(p for p in planets if p['name']==selected['name'])
            assert body['surface']['visible'] and 80<body['surface']['radius_logical_pixels']<250
            assert view['target_mpc']==body['world_position_mpc']
        checks.append({'query':query,'capture':str(image.relative_to(DATA)),'verified_planets':len(planets)})
    report={'ok':True,'checks':checks,'max_independent_projection_error_logical_pixels':max_error,'scope':'Actual native Metal captures; independent Newton/rotation orbital positions and physical radius/projection checks.'}
    (out/'solar-report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
if __name__=='__main__':main()

#!/usr/bin/env python3
"""Capture real native textured Solar System bodies and verify source geometry."""
import json
import math
import subprocess
from pathlib import Path
from verify_native import project
ROOT=Path(__file__).resolve().parents[2]
DATA=ROOT/'datasets/galaxy_atlas'
def main():
    out=DATA/'native-verification';reference=json.loads((DATA/'solar-system.json').read_text());planets=reference['star']['planetary_system'];scale=149597870700/3.0856775814913673e22;max_error=0.;checks=[]
    for query,name in [('Planet:Sun:Saturn','review-rich-saturn'),('Planet:Sun:Moon/Phobos','review-rich-phobos'),('Planet:Sun:Moon/Moon','review-rich-moon'),('Planet:Sun:Moon/Titan','review-rich-titan'),('Planet:Sun:Craft/Voyager 1','review-rich-voyager'),('SolarBelts','review-rich-belts')]:
        image=out/(name+'.png');subprocess.run([str(ROOT/'target/release/starmaps-app'),'--catalogue','galaxies','--galaxies-catalogue','illustrated','--galaxies-dir',str(DATA),'--inspect-id',query,'--smoke-screenshot',str(image)],cwd=ROOT,check=True,timeout=120)
        view=json.loads(image.with_suffix('.json').read_text())['extragalactic'];system=view['planetary_system'];assert system['simulation_days']==reference['epoch_days'];assert len(system['planets'])==13
        for actual in system['planets']+system['moons']:
            parent=planets[actual['index']];mi=actual.get('moon_index');source=parent if mi is None else parent['moons'][mi]
            expected=source['states'][0][1:4];world=[x*scale for x in expected]
            if mi is not None:world=[v+parent['states'][0][i+1]*scale for i,v in enumerate(world)]
            assert max(abs(a-b) for a,b in zip(world,actual['world_position_mpc']))<1e-24
            if actual['logical_xy']:
                error=max(abs(a-b) for a,b in zip(project(world,view,'map'),actual['logical_xy']));max_error=max(max_error,error);assert error<.002
            if actual['surface'] and actual['surface'].get('visible'):
                assert actual['surface']['textured']==bool(source.get('texture'));assert actual['surface']['shape_axes_km']==source['shape_axes_km'];assert abs(actual['surface']['radius_mpc']/(source['radius_earth']['value']*6378100/3.0856775814913673e22)-1)<1e-14
        if 'Moon/' in query:
            moon=query.split('/')[-1];assert view['selected_planet']['name']==moon;body=next(m for m in system['moons'] if m['name']==moon);assert body['surface']['visible'] and body['surface']['textured'];assert view['target_mpc']==body['world_position_mpc']
        elif 'Craft/' in query:
            assert view['selected_spacecraft']=='Voyager 1';craft=next(c for c in system['spacecraft'] if c['name']=='Voyager 1');assert view['target_mpc']==craft['world_position_mpc'];assert craft['symbolic_marker']
        elif query=='SolarBelts':assert system['belt_points_drawn']>6500
        else:assert next(p for p in system['planets'] if p['name']=='Saturn')['surface']['rings']
        checks.append({'query':query,'capture':str(image.relative_to(DATA)),'verified_planet_and_moon_positions':len(system['planets'])+len(system['moons'])})
    report={'ok':True,'checks':checks,'max_independent_projection_error_logical_pixels':max_error,'scope':'Native Metal captures; physical ellipsoid dimensions, verified map loading, source Horizons state coordinates and independent projected positions.'};(out/'rich-solar-report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
if __name__=='__main__':main()

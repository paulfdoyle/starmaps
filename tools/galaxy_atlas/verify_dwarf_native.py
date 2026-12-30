#!/usr/bin/env python3
"""Native Metal dwarf captures, independent source coordinates and moon framing."""
import json
import subprocess
from pathlib import Path
from verify_native import project
ROOT=Path(__file__).resolve().parents[2];DATA=ROOT/'datasets/galaxy_atlas'
def main():
    out=DATA/'native-verification';reference=json.loads((DATA/'solar-system.json').read_text());planets=reference['star']['planetary_system'];scale=149597870700/3.0856775814913673e22;max_error=0.;checks=[]
    for query,name in [(f'Planet:Sun:{n}','review-dwarf-'+n.lower())for n in ['Pluto','Ceres','Eris','Haumea','Makemake']]+[('Planet:Sun:Moon/Charon','review-dwarf-charon'),('Planet:Sun:Moons/Saturn','review-dwarf-saturn-moons'),('Planet:Sun:Moons/Pluto','review-dwarf-pluto-moons')]:
        image=out/(name+'.png');subprocess.run([str(ROOT/'target/release/starmaps-app'),'--catalogue','galaxies','--galaxies-catalogue','illustrated','--galaxies-dir',str(DATA),'--inspect-id',query,'--smoke-screenshot',str(image)],cwd=ROOT,check=True,timeout=120)
        view=json.loads(image.with_suffix('.json').read_text())['extragalactic'];system=view['planetary_system'];assert system['simulation_days']==reference['epoch_days'];assert len(system['planets'])==13;assert view['return_flight_seconds']==4.5
        for actual in system['planets']+system['moons']:
            parent=planets[actual['index']];mi=actual.get('moon_index');source=parent if mi is None else parent['moons'][mi];world=[x*scale for x in source['states'][0][1:4]]
            if mi is not None:world=[v+parent['states'][0][i+1]*scale for i,v in enumerate(world)]
            assert max(abs(a-b) for a,b in zip(world,actual['world_position_mpc']))<1e-24
            if actual['logical_xy']:
                error=max(abs(a-b) for a,b in zip(project(world,view,'map'),actual['logical_xy']));max_error=max(max_error,error);assert error<.002
            if actual['surface'] and actual['surface'].get('visible'):
                assert actual['surface']['textured']==bool(source.get('texture'));assert actual['surface']['shape_axes_km']==source['shape_axes_km'];assert abs(actual['surface']['radius_mpc']/(source['radius_earth']['value']*6378100/3.0856775814913673e22)-1)<1e-14
        if 'Moons/' in query:
            expected=17 if query.endswith('Saturn')else 5;assert view['moon_system_active'];assert len(system['moons'])==expected
            x,y,w,h=view['plot_rect'];assert all(m['logical_xy'] and x<=m['logical_xy'][0]<=x+w and y<=m['logical_xy'][1]<=y+h for m in system['moons'])
        else:
            assert not system['host_surface'].get('visible',False), 'The Sun must not obscure the inspected dwarf or moon'
            selected=view['selected_planet'];body=next(p for p in system['planets']+system['moons'] if p['name']==selected['name']);assert body['surface']['visible'];assert view['target_mpc']==body['world_position_mpc']
        checks.append({'query':query,'capture':str(image.relative_to(DATA)),'verified_planet_and_moon_positions':len(system['planets'])+len(system['moons'])})
    report={'ok':True,'checks':checks,'max_independent_projection_error_logical_pixels':max_error,'scope':'Native Metal captures; physical dwarf ellipsoids, local map loading, unresolved surfaces, source Horizons coordinates, independent projection, complete included Saturn/Pluto moon-system framing.'};(out/'dwarf-report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
if __name__=='__main__':main()

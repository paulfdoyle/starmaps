#!/usr/bin/env python3
"""Capture native moon systems and verify physical coordinates plus label geometry."""
import json
import subprocess
from pathlib import Path
from verify_native import project
ROOT=Path(__file__).resolve().parents[2]
DATA=ROOT/'datasets/galaxy_atlas'
def overlap(a,b):
    return a[0]<b[0]+b[2] and a[0]+a[2]>b[0] and a[1]<b[1]+b[3] and a[1]+a[3]>b[1]
def main():
    out=DATA/'native-verification'
    reference=json.loads((DATA/'solar-system.json').read_text())
    planets=reference['star']['planetary_system']
    scale=149597870700/3.0856775814913673e22
    max_error=0.;checks=[]
    queries = [('Planet:Sun:Moon/'+n,'irregular-'+n.lower())for n in ['Hyperion','Styx','Nix','Kerberos','Hydra']]
    for query,name in queries:
        image=out/(name+'.png')
        subprocess.run([str(ROOT/'target/release/starmaps-app'),'--catalogue','galaxies','--galaxies-catalogue','illustrated','--galaxies-dir',str(DATA),'--inspect-id',query,'--smoke-screenshot',str(image)],cwd=ROOT,check=True,timeout=120)
        capture=json.loads(image.with_suffix('.json').read_text())
        view=capture['extragalactic']
        system=view['planetary_system'];assert system['simulation_days']==reference['epoch_days'];assert len(system['planets'])==13
        for actual in system['planets']+system['moons']:
            parent=planets[actual['index']];mi=actual.get('moon_index');source=parent if mi is None else parent['moons'][mi]
            world=[x*scale for x in source['states'][0][1:4]]
            if mi is not None:world=[v+parent['states'][0][i+1]*scale for i,v in enumerate(world)]
            assert max(abs(a-b)for a,b in zip(world,actual['world_position_mpc']))<1e-24
            if actual['logical_xy']:
                error=max(abs(a-b)for a,b in zip(project(world,view,'map'),actual['logical_xy']));max_error=max(max_error,error);assert error<.002
        if 'Moons/' in query:
            count=17 if query.endswith('Saturn')else 5
            assert view['moon_system_active'] and len(system['moons'])==count
            assert all(m['label_visible']for m in system['moons'])
            labelled=[m for m in system['planets']+system['moons']if m.get('label_visible')]
            x,y,w,h=view['plot_rect']
            for i,m in enumerate(labelled):
                b=m['label_rect'];assert x<=b[0] and y<=b[1] and b[0]+b[2]<=x+w and b[1]+b[3]<=y+h;assert b[2]>=52 and b[3]>=24
                assert all(not overlap(b,n['label_rect'])for n in labelled[i+1:])
            checks.append(dict(query=query,capture=str(image.relative_to(DATA)),visible_moon_labels=count,label_rectangles={m['name']:m['label_rect']for m in labelled}))
        else:
            selected=view['selected_planet'];actual=next(m for m in system['moons']if m['name']==selected['name'])
            assert actual['surface']['visible'] and not actual['surface']['textured'];assert actual['surface']['shape_axes_km']==selected['shape_axes_km'];assert view['target_mpc']==actual['world_position_mpc'];assert selected['observation'] and not selected['tidal_lock']
            assert not system['host_surface'].get('visible',False)
            surface=actual['surface'];assert surface['irregular_model_loaded'];assert surface['model_vertices']>1000 and surface['model_triangles']>2000;assert surface['model_kind']==('archived_cassini_shape'if selected['name']=='Hyperion'else 'image_informed_approximation')
            # Geometry flags alone cannot detect an accidentally transparent material.
            from PIL import Image
            im=Image.open(image).convert('RGB');ratio=capture['pixels_per_point']
            cx,cy=[v*ratio for v in actual['logical_xy']];radius=actual['surface']['radius_logical_pixels']*ratio*.35
            x,y,_,_=view['plot_rect'];background=im.getpixel((int((x+10)*ratio),int((y+10)*ratio)))
            samples=[im.getpixel((px,py)) for py in range(int(cy-radius),int(cy+radius)) for px in range(int(cx-radius),int(cx+radius)) if (px-cx)**2+(py-cy)**2<radius**2]
            coverage=sum(sum(abs(a-b)for a,b in zip(pixel,background))>8 for pixel in samples)/len(samples)
            assert coverage>.75, f'{selected["name"]} irregular body must remain opaque and visible: {coverage}'
            checks.append(dict(query=query,capture=str(image.relative_to(DATA)),physical_axes_km=selected['shape_axes_km'],real_panel_image=selected['observation']['source_page'],visible_inner_disc_fraction=coverage,model_kind=surface["model_kind"],vertices=surface["model_vertices"],triangles=surface["model_triangles"]))
    report=dict(ok=True,checks=checks,max_independent_projection_error_logical_pixels=max_error)
    (out/'irregular-report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))
if __name__=='__main__':main()

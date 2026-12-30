#!/usr/bin/env python3
"""Capture real measured-moon surfaces, physical positions, images and labels."""
import json
import argparse
import subprocess
from pathlib import Path
import numpy as np
from PIL import Image
from verify_native import project
ROOT=Path(__file__).resolve().parents[2];DATA=ROOT/'datasets/galaxy_atlas'
def main(recapture=None):
    out=DATA/'native-verification';reference=json.loads((DATA/'solar-system.json').read_text());parents=reference['star']['planetary_system'];scale=149597870700/3.0856775814913673e22;checks=[]
    queries=[('Moon/'+n,n.lower())for n in ['Phobos','Deimos','Pan','Atlas','Janus','Epimetheus','Prometheus','Pandora','Helene','Telesto','Calypso']]+[('Moons/Saturn','saturn-system')]
    for query,name in queries:
        file=out/('measured-'+name+'.png')
        if recapture is None or name in recapture:
            file.unlink(missing_ok=True);file.with_suffix('.json').unlink(missing_ok=True)
            subprocess.run([str(ROOT/'target/release/starmaps-app'),'--catalogue','galaxies','--galaxies-catalogue','illustrated','--galaxies-dir',str(DATA),'--inspect-id','Planet:Sun:'+query,'--smoke-screenshot',str(file)],cwd=ROOT,check=True,timeout=120)
        capture=json.loads(file.with_suffix('.json').read_text());v=capture['extragalactic'];system=v['planetary_system']
        assert system['simulation_days']==reference['epoch_days'];assert len(system['planets'])==13
        if query.startswith('Moons/'):
            assert len(system['moons'])==17 and all(m['label_visible']for m in system['moons']);checks.append(dict(system='Saturn',visible_moon_labels=17,capture=str(file.relative_to(DATA))));continue
        selected=v['selected_planet'];assert selected['name'].lower()==name;actual=next(m for m in system['moons']if m['name']==selected['name']);s=actual['surface'];assert s['visible']and s['irregular_model_loaded'];assert s['model_kind'].startswith('archived_');assert s['model_vertices']>13000;assert selected['observation'];assert selected['tidal_lock']
        p=parents[actual['index']];b=p['moons'][actual['moon_index']];world=[(a+c)*scale for a,c in zip(p['states'][0][1:4],b['states'][0][1:4])];assert max(abs(a-c)for a,c in zip(world,actual['world_position_mpc']))<1e-24
        assert max(abs(a-c)for a,c in zip(project(world,v,'map'),actual['logical_xy']))<.002
        for other in system['planets']:
            if other['index']==actual['index'] and other['logical_xy']:
                separation=np.linalg.norm(np.array(other['logical_xy'])-actual['logical_xy']);assert separation>other['surface'].get('radius_logical_pixels',0)+s['bounding_radius_logical_pixels'],f'{name} hidden behind parent'
        image=np.array(Image.open(file).convert('RGB'));ratio=capture['pixels_per_point'];x,y=np.array(actual['logical_xy'])*ratio;r=s['radius_logical_pixels']*ratio*.3;yy,xx=np.mgrid[:image.shape[0],:image.shape[1]];pixels=image[((xx-x)**2+(yy-y)**2<r*r)&(abs(yy-y)>4)].astype(float);coverage=float((pixels.max(1)>20).mean());assert coverage>.85,(name,coverage);assert pixels.std()>2
        checks.append(dict(moon=selected['name'],vertices=s['model_vertices'],triangles=s['model_triangles'],kind=s['model_kind'],visible_inner_surface_fraction=coverage,capture=str(file.relative_to(DATA))))
    result=dict(ok=True,checks=checks);(out/'measured-moons-report.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--recapture',nargs='+',help='Recapture named lower-case moons, then recheck every saved capture');main(parser.parse_args().recapture)

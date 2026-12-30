#!/usr/bin/env python3
"""Capture the real GPU explorer; reject missing/stale or empty renders."""
import json,subprocess,hashlib
from pathlib import Path
import numpy as np
from PIL import Image
ROOT=Path(__file__).resolve().parents[2];DATA=ROOT/'datasets/galaxy_atlas';OUT=DATA/'native-verification'
def main():
    checks=[]
    for query,name,model in [('Spacecraft:VOYAGER 1','voyager','voyager'),('Spacecraft:ISS (ZARYA)','iss','iss'),('LandingSite:Apollo 11','apollo11','apollo'),('LandingSite:Perseverance','perseverance','perseverance'),('LandingSite:','moon-sites',None),('ScienceFiction','fiction',None)]:
        file=OUT/('explorer-'+name+'.png');file.unlink(missing_ok=True);file.with_suffix('.json').unlink(missing_ok=True)
        subprocess.run([str(ROOT/'target/release/starmaps-app'),'--catalogue','galaxies','--galaxies-catalogue','illustrated','--galaxies-dir',str(DATA),'--inspect-id',query,'--smoke-screenshot',str(file)],cwd=ROOT,check=True,timeout=120)
        capture=json.loads(file.with_suffix('.json').read_text());v=capture['extragalactic']['explorer'];assert v['active']and not v['transitioning'];assert v['records']>20
        if model:assert v['model']==model and v['model_faces']>100
        pixels=np.array(Image.open(file).convert('RGB'));ratio=capture['pixels_per_point'];x,y,w,h=[int(z*ratio)for z in v['plot_rect']];patch=pixels[y+h//4:y+3*h//4,x+w//4:x+3*w//4];lit=float((patch.max(2)>35).mean())
        if model:assert lit>.005,(name,lit)
        if name=='moon-sites':assert v['globe_triangles']>1000 and v['drawn_points']>5 and lit>.4
        checks.append(dict(query=query,model=v['model'],triangles=v['model_faces'],drawn_points=v['drawn_points'],central_visible_fraction=lit,capture=str(file.relative_to(DATA))))
    result=dict(ok=True,release_sha256=hashlib.sha256((ROOT/'target/release/starmaps-app').read_bytes()).hexdigest(),checks=checks);(OUT/'explorer-report.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
if __name__=='__main__':main()

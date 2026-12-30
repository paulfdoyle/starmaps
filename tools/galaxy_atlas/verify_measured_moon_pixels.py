#!/usr/bin/env python3
"""Check real browser pixels, including rotated surfaces (not geometry flags)."""
import argparse
import json
from pathlib import Path
import numpy as np
from PIL import Image
ROOT=Path(__file__).resolve().parents[2]/'datasets/galaxy_atlas/verification'
def main(prefix="measured",expected=22):
    report=json.loads((ROOT/(prefix+'-browser-report.json')).read_text());assert report['ok']
    checks=[]
    for c in report['checks']:
        if not isinstance(c,dict):continue
        x,y=c['centre'];r=c['radius']*.3
        for suffix in ['', '-rotated']:
            a=np.array(Image.open(ROOT/f"{prefix}-{c['moon'].lower()}{suffix}.png").convert('RGB'))
            yy,xx=np.mgrid[:a.shape[0],:a.shape[1]]
            selected=((xx-x)**2+(yy-y)**2<r*r)&(abs(yy-y)>3)
            samples=a[selected].astype(float);coverage=float((samples.max(1)>32).mean())
            assert coverage>.85,f"{c['moon']}{suffix}: mesh appears black or transparent ({coverage})"
            # Unseen/night-side colour is deliberately low-contrast. Require
            # photographic detail on the initial view and solid pixels in both.
            if not suffix:assert samples.std()>2,f"{c['moon']}: initial photographic detail absent"
            checks.append(dict(moon=c['moon'],rotated=bool(suffix),visible_inner_surface_fraction=coverage,brightness_std=float(samples.std())))
    assert len(checks)==expected
    result=dict(ok=True,checks=checks);(ROOT/(prefix+'-pixel-report.json')).write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--prefix',default='measured');p.add_argument('--expected',type=int,default=22);a=p.parse_args();main(a.prefix,a.expected)

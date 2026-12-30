#!/usr/bin/env python3
"""Capture the real native GPU sky and all-source diagnostic views."""
import argparse
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[1]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--binary',type=Path,default=ROOT/'target/release/starmaps-app')
    p.add_argument('--output',type=Path,default=ROOT/'datasets/gaia-light-diagnostics/verification')
    p.add_argument('--diagnostics-only',action='store_true')
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True)
    def capture(name,args):
        path=a.output/(name+'.png')
        with path.with_suffix('.log').open('w')as log:
            subprocess.run([str(a.binary),*args,'--smoke-screenshot',str(path)],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=120)
        d=json.loads(path.with_suffix('.json').read_text())
        assert d['status']=='captured_native_rust_gpu_viewer'
        print(name,d['scene_records'],d['on_screen_glyphs'],flush=True)
        return d
    sky=['--view','sky','--sky-utc','2026-12-26T21:00:00Z','--sky-azimuth','300','--sky-altitude','60','--constellations','all']
    if not a.diagnostics_only:
        on=capture('sky-on',sky)
        off=capture('sky-off',[*sky,'--no-milky-way'])
        for k in ['scene_records','eligible','on_screen_glyphs','glyph_checks','camera_rows','plot_rect']:
            assert on[k]==off[k],k
        assert on['scene_records']==8390
        selected=capture('selectable-bright-star',[*sky,'--catalogue','hipparcos-1997','--inspect-id','102098'])
        assert selected['selected_id']=='102098' and selected['gaia_faint_sky']['ready']
        south=capture('southern-milky-way',['--view','sky','--sky-utc','2026-07-01T12:00:00Z','--sky-latitude','-33.8688','--sky-longitude','151.2093','--sky-azimuth','0','--sky-altitude','70','--constellations','none'])
        assert south['gaia_faint_sky']['ready']
    for method,axis in [('hybrid','face'),('hybrid','edge'),('native','face'),('best_near','face'),('best_broad','face'),('supported','face')]:
        d=capture('diagnostic-'+method+'-'+axis,['--gaia-diagnostics','--diagnostic-method',method,'--diagnostic-axis',axis])
        diag=d['gaia_distance_diagnostics']
        assert diag['ready']and diag['method']==method and diag['axis']==axis
        assert diag['native_source_rows']==2000033276
    print('Native GPU distance-diagnostic captures passed.' if a.diagnostics_only else
          'Native GPU sky, bright-star selection and distance-diagnostic captures passed.',flush=True)


if __name__=='__main__':main()

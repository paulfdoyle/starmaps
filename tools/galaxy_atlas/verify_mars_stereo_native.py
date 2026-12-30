#!/usr/bin/env python3
"""Capture the actual native GPU surface and compare contact to the browser."""
import hashlib,json
from pathlib import Path
import numpy as np
from verify_fiction_mars_native import capture,ROOT,OUT

def main():
 OUT.mkdir(parents=True,exist_ok=True)
 a=capture('mars-stereo-site',['--mars-demo'])['mars_drive']
 b=capture('mars-drive-route100',['--mars-distance','100'])['mars_drive']
 assert a['site']=='mastcam_stereo' and a['mode']=='free'
 assert a['terrain_triangles']==500000 and a['model_triangles']==199309
 assert a['texture_size']==[8192,8192] and a['height_exaggeration']==1
 assert a['wheel_contact_count']==6 and a['contact_residual_m']<.015
 assert a['height_sha256']==hashlib.sha256((ROOT/'datasets/mars_demo/stereo/height.f32').read_bytes()).hexdigest()
 assert a['east_m']==8 and a['north_m']==5
 browser=json.loads((ROOT/'datasets/galaxy_atlas/verification/mars-stereo-browser-report.json').read_text());assert browser['ok']
 initial=browser['checks'][0]['initial']
 np.testing.assert_allclose(a['wheel_centres_m'],initial['wheel_centres_m'],atol=1e-7)
 np.testing.assert_allclose(a['contact_points_m'],initial['contact_points_m'],atol=1e-7)
 assert b['site']=='orbital' and b['real_orthophoto']
 assert b['terrain_triangles']==1179648 and b['texture_size']==[3072,3072]
 assert abs(b['distance_m']-100)<.001
 result=dict(ok=True,local=a,regional=b,source_contact_agreement_tolerance_m=1e-7,release_sha256=hashlib.sha256((ROOT/'target/release/starmaps-app').read_bytes()).hexdigest())
 (OUT/'mars-stereo-native-report.json').write_text(json.dumps(result,indent=2)+'\n')
 print(json.dumps(dict(ok=True,local_triangles=a['terrain_triangles'],rover_triangles=a['model_triangles'],contact_residual_m=a['contact_residual_m'],regional_route_m=b['distance_m'],native_browser_contact_agreement_m=1e-7),indent=2))
if __name__=='__main__':main()

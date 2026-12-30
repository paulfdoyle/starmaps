#!/usr/bin/env python3
"""Compare native Rust runtime IO, colours and both projections with Python/Astropy."""
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
import numpy as np
from starmaps.catalog import load_catalog
from starmaps.catalogue_sources import load_collection
from starmaps.hipparcos_download import file_sha256
from starmaps.orion_review import analytic_projection,unit_vectors
from starmaps.viewer_catalogues import load_imported_catalogue


def main():
    output=ROOT/'data/processed/rust_viewer_verification'
    output.mkdir(parents=True,exist_ok=True)
    binary=ROOT/'target/release/starmaps-app'
    if not binary.exists():raise RuntimeError('Build with cargo build --release --locked -p starmaps-app')
    sources=load_collection()['sources']
    protected=[ROOT/'data/processed/catalogue_sources.json',Path(sources['legacy']['path']),ROOT/'data/raw/heasarc_bsc5p.tdat.gz']
    before={str(p.relative_to(ROOT)):file_sha256(p) for p in protected}
    results=[]
    for name in ('legacy','hipparcos-1997','gaia-dr4'):
        path=output/(name+'.json')
        started=time.perf_counter()
        subprocess.run([str(binary),'--catalogue',name,'--no-vbs','--audit',str(path)],check=True,cwd=ROOT)
        seconds=time.perf_counter()-started
        rust=json.loads(path.read_text())
        if name=='legacy':
            df=load_catalog(sources[name]['path'])
            ids=np.array([str(int(v)) for v in df.hip]);magnitude=df.mag.to_numpy(float)
            direction=unit_vectors(df.ra_decdeg.to_numpy(float),df.dec_decdeg.to_numpy(float))
            distance=df.dist.to_numpy(float);position=direction*distance[:,None]
            kind=df.C.to_numpy(int);palette=np.where((kind>=0)&(kind<7),kind,2)
        else:
            c=load_imported_catalogue(name);a=c.arrays
            ids=np.array([str(int(v)) for v in a['id']]);magnitude=a['mag']
            direction=a['direction'];position=a['position'];distance=a['distance'];palette=a['palette']
        ra=np.degrees(np.arctan2(direction[:,1],direction[:,0]))%360
        dec=np.degrees(np.arctan2(direction[:,2],np.hypot(direction[:,0],direction[:,1])))
        expected,depth=analytic_projection(ra,dec,84,-2,1000/(2*np.tan(np.radians(30))),(500,350))
        bright=np.isfinite(magnitude)&(magnitude<=6.5)
        forward=bright&(depth>.01)
        by_id={v:i for i,v in enumerate(ids)}
        assert rust['bright_sky']==int(bright.sum())
        assert rust['colour_histogram']==np.bincount(palette[bright],minlength=7).tolist()
        points=rust['orion_camera_forward_points']
        assert {p['id'] for p in points}==set(ids[forward])
        maximum=0.0
        for p in points:
            i=by_id[p['id']]
            np.testing.assert_allclose(p['direction'],direction[i],rtol=0,atol=2e-15)
            assert abs(p['magnitude']-float(magnitude[i]))<1e-12
            assert p['palette']==int(palette[i])
            maximum=max(maximum,float(np.linalg.norm(np.array(p['xy'])-expected[i])))
            if not np.isfinite(distance[i]):assert p['position'] is None
        assert maximum<1e-6,maximum
        assert rust['external_100pc_eligible']==int(np.count_nonzero(np.isfinite(distance)&(distance<=100)))
        ra0,dec0=np.radians([84.,-2.])
        forward_axis=unit_vectors([84],[-2])[0]
        right=np.array([np.sin(ra0),-np.cos(ra0),0])
        down=np.array([np.sin(dec0)*np.cos(ra0),np.sin(dec0)*np.sin(ra0),-np.cos(dec0)])
        external_error=0.0
        for p in rust['external_sample']:
            i=by_id[p['id']];assert np.isfinite(distance[i]) and distance[i]<=100
            np.testing.assert_allclose(p['position'],position[i],rtol=0,atol=1e-12)
            xyz=position[i];scale=700*.44/100;factor=300/(300+xyz@forward_axis)
            xy=np.array([500+xyz@right*scale*factor,350+xyz@down*scale*factor])
            external_error=max(external_error,float(np.linalg.norm(np.array(p['xy'])-xy)))
        assert external_error<1e-9
        results.append({'catalogue':name,'bright_sky':rust['bright_sky'],'external_eligible':rust['external_eligible'],
            'external_100pc':rust['external_100pc_eligible'],'colours':rust['colour_histogram'],
            'sky_points_compared':len(points),'max_sky_error_px':maximum,'max_external_error_px':external_error,
            'rust_load_and_audit_seconds':seconds})
    after={str(p.relative_to(ROOT)):file_sha256(p) for p in protected}
    assert before==after
    report={'status':'verified_native_rust_runtime_against_python_and_astropy','results':results,'unchanged_inputs':before,
        'limits':'Local load/audit timings include IO and JSON output, not a rendering benchmark. RGB is illustrative.'}
    (output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(results,indent=2))


if __name__=='__main__':main()

#!/usr/bin/env python3
"""Read back full-evidence exports and report measured spoke diagnostics."""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

from gaia_diagnostic_io import digest, now, save
from starmaps.gaia_spokes import GROUPS, LABELS, CLOUDS, SKY_HEIGHT, LONGITUDE_BINS

ROOT=Path(__file__).resolve().parents[1]
DEFAULT=ROOT/'datasets/gaia-light-diagnostics/full-distance-evidence'


def sky_peaks(sky):
    values=sky.astype(float)
    wide=sum(np.roll(values,i,axis=1) for i in range(-15,16))/31
    padded=np.pad(wide,((4,4),(0,0)),mode='edge')
    smooth=sum(padded[i:i+SKY_HEIGHT] for i in range(9))/9
    contrast=np.divide(values,smooth,out=np.zeros_like(values),where=smooth>0)
    result=[]
    for flat in np.argsort(contrast.ravel())[::-1]:
        iy,ix=np.unravel_index(flat,contrast.shape)
        if values[iy,ix]<100:
            continue
        l=(ix+.5)*360/LONGITUDE_BINS
        b=float(np.rad2deg(np.arcsin(2*(iy+.5)/SKY_HEIGHT-1)))
        lr,br=np.deg2rad([l,b])
        unit=np.array([np.cos(br)*np.cos(lr),np.cos(br)*np.sin(lr),np.sin(br)])
        if any(np.dot(unit,p['_unit'])>np.cos(np.deg2rad(5)) for p in result):
            continue
        result.append({'longitude_deg':float(l),'latitude_deg':b,'source_count_in_bin':int(values[iy,ix]),
                       'contrast_to_local_smoothed_sky':float(contrast[iy,ix]),'_unit':unit})
        if len(result)==12:
            break
    for p in result:
        del p['_unit']
    return result


def main(output):
    report=json.loads((output/'manifest.json').read_text())
    proof=json.loads((output/'verification.json').read_text())
    images=json.loads((output/'images.json').read_text())
    assert report['status']=='complete' and not report['test_subset']
    assert proof['status']=='passed' and proof['disjoint_evidence_partitions_reproduce_parent_model_image_exactly']
    assert report['totals']['source_rows']==2000033276
    assert digest(output/'point-colour-counts.npy')==proof['point_buffer_sha256']
    assert digest(output/'angular-counts.npz')==proof['angular_buffer_sha256']
    assert report['max_direction_error_arcsec']<.25
    points=np.load(output/'point-colour-counts.npy',mmap_mode='r')
    arrays=np.load(output/'angular-counts.npz')
    assert np.array_equal(arrays['sky'][0],arrays['sky'][4])
    assert np.array_equal(arrays['sky'][5]+arrays['sky'][6],arrays['sky'][1])
    assert np.all(arrays['sky'][7]<=arrays['sky'][1])
    cone_totals=arrays['cone_distance'].sum(axis=-1,dtype=np.uint64)
    removed=report['groups'][GROUPS[1]]['rows']-report['groups'][GROUPS[7]]['rows']
    assert int(cone_totals[1].sum())==removed
    for i,name in enumerate(GROUPS):
        m=report['groups'][name]
        assert int(arrays['sky'][i].sum(dtype=np.uint64))==m['rows']
        assert int(arrays['polar'][i].sum(dtype=np.uint64))+m['polar_outside']==m['rows']
        for view,j in [('face',0),('edge',1)]:
            assert int(points[i,j].sum(dtype=np.uint64))==m[view+'_inside']
            assert m[view+'_inside']+m[view+'_outside']==m['rows']
            if i==7:
                assert np.all(points[7,j]<=points[1,j])
    for name,checksum in images['images_sha256'].items():
        assert digest(output/name)==checksum
        with Image.open(output/name) as image:
            image.verify()
    findings={'verified_utc':now(),'source_rows':report['totals']['source_rows'],
              'max_direction_error_arcsec':report['max_direction_error_arcsec'],
              'other_parallax_sources_in_cloud_direction_cones':removed,
              'other_parallax_cloud_cone_fraction':removed/report['groups'][GROUPS[1]]['rows'],
              'direction_cones_are_not_membership_assignments':True,
              'groups':{}}
    for g,name in enumerate(GROUPS):
        cones=[]
        for c,(cloud_name,l,b,radius) in enumerate(CLOUDS):
            values=arrays['cone_distance'][g,c]
            n=int(values.sum())
            cones.append({'direction':cloud_name,'sources':n,
                'within_5_kpc':int(values[:2].sum()),'within_20_kpc':int(values[:4].sum()),
                'at_40_to_70_kpc':int(values[5]),
                'fraction_within_20_kpc':float(values[:4].sum()/n) if n else None})
        findings['groups'][name]={'sources':report['groups'][name]['rows'],
            'cone_counts':cones,'observed_sky_overdensity_peaks':sky_peaks(arrays['sky'][g])}
    for view,name in [(0,'face'),(1,'edge')]:
        a=np.log1p(points[0,view].sum(axis=0,dtype=np.uint64)).ravel()
        b=np.log1p(points[4,view].sum(axis=0,dtype=np.uint64)).ravel()
        findings['strong_inverse_vs_posterior_log_pixel_correlation_'+name]=float(np.corrcoef(a,b)[0,1])
    save(output/'findings.json',findings)
    readback={'status':'passed','checked_utc':now(),'source_rows':report['totals']['source_rows'],
              'images_rehashed_and_png_verified':len(images['images_sha256']),
              'point_buffer_rehashed':True,'angular_buffer_rehashed':True,
              'main_partition_count':sum(report['groups'][GROUPS[g]]['rows'] for g in [0,1,2]),
              'cloud_cone_count_and_mask_conservation':True,
              'manifest_sha256':digest(output/'manifest.json'),'findings_sha256':digest(output/'findings.json')}
    save(output/'readback-verification.json',readback)
    lines=['# Measured findings from the complete evidence split','',
           f"All **{report['totals']['source_rows']:,}** retained rows were scanned, without source sampling.",
           '',f"The equatorial-to-Galactic conversion differs from native Galactic directions by at most **{report['max_direction_error_arcsec']:.6f} arcsec**. "
           'Adding the native, other-parallax and strong-parallax posterior partitions reproduces every palette pixel of the preceding full stellar model exactly.',
           '', '| Distance evidence | Sources |','| --- | ---: |']
    for g in [0,2,1,3]:
        lines.append(f"| {LABELS[g]} | {report['groups'][GROUPS[g]]['rows']:,} |")
    lines+=['',f"The LMC/SMC **direction cones** contain **{removed:,}** other-parallax sources "
             f"(**{100*findings['other_parallax_cloud_cone_fraction']:.4f}%** of that group). "
             'The masked image removes exactly those sources. These cones also contain foreground Milky Way stars and clusters; they do not prove cloud membership.',
             '', '| Distance group and direction | Sources in cone | Assigned within 20 kpc |','| --- | ---: | ---: |']
    for g in [0,2,1]:
        for c in findings['groups'][GROUPS[g]]['cone_counts']:
            lines.append(f"| {GROUPS[g]} · {c['direction']} | {c['sources']:,} | {100*c['fraction_within_20_kpc']:.4f}% |")
    lines+=['', '![Inverse parallax versus Galaxy model](parallax-vs-galaxy-model-face.png)',
            '', '![Direction-cone removal control](other-parallax-cloud-cones-face.png)',
            '', 'The observed-sky panels test whether angular features exist before distance placement. '
            'The same-source inverse-parallax/posterior control tests whether the new prior is required for the high-quality morphology. '
            'Different evidence samples have different selection functions, so differences between their shapes alone do not measure prior error.',
            '', '[Complete method, images and counts](results.md) · [Literature check](literature.md) · [Readback verification](readback-verification.json)']
    (output/'findings.md').write_text('\n'.join(lines)+'\n')
    print(json.dumps(readback,indent=2),flush=True)
    print(json.dumps(findings,indent=2),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=DEFAULT)
    main(parser.parse_args().output.resolve())

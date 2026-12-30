#!/usr/bin/env python3
"""Publish unchanged verified all-population integer maps for the Rust viewer."""
import argparse
import json
from pathlib import Path
import shutil
import sys

import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from starmaps.hipparcos_download import file_sha256
from starmaps.gaia_async import durable_json

SOURCE=ROOT/'data/processed/galaxy_preview_verification/full-unthinned-20261225T172657Z'
OUTPUT=ROOT/'datasets/catalogue-maps/gaia-full-v1'


def raster(source_xy):
    """The verified NumPy histograms are [x,y]; texture rows are [y,x]."""
    assert source_xy.ndim==2 and source_xy.dtype.kind in 'iu' and np.all(source_xy>=0)
    return np.ascontiguousarray(source_xy.T,dtype='<u8')


def publish(source=SOURCE,output=OUTPUT):
    output.mkdir(parents=True,exist_ok=True)
    assert shutil.disk_usage(output).free>=20*2**30
    verification=json.loads((source/'verification.json').read_text())
    assert verification['status']=='verified' and verification['every_source_counted_once_in_each_full_frame']
    for name in ['count-maps.npz','report.json']:
        assert file_sha256(source/name)==verification['artifacts_sha256'][name]
    report=json.loads((source/'report.json').read_text());parent=report['counts']['valid_3d_rows']
    assert report['status']=='complete' and parent==verification['eligible_sources']
    frames=[]
    with np.load(source/'count-maps.npz',allow_pickle=False) as arrays:
        for key,view in report['views'].items():
            original=arrays[key]
            assert original.shape==tuple(view['shape'])
            data=raster(original)
            assert int(data.sum())==view['records_in_frame']
            assert view['records_in_frame']+view['records_outside_frame']==parent
            if key.startswith('full_'):assert view['records_outside_frame']==0
            dest=output/(key+'.u64')
            temp=dest.with_suffix('.part');data.astype('<u8').tofile(temp)
            assert np.array_equal(data,np.fromfile(temp,dtype='<u8').reshape(data.shape))
            temp.replace(dest)
            frames.append({'id':key,'file':dest.name,'sha256':file_sha256(dest),'bytes':dest.stat().st_size,
                'width':data.shape[1],'height':data.shape[0],'bounds_kpc':view['extent_kpc'],
                'pixel_width_pc':view['pixel_width_pc'],'axis':view['axis'],
                'records_in_frame':view['records_in_frame'],'records_outside_frame':view['records_outside_frame'],
                'maximum_pixel_count':int(data.max())})
    for name in ['verification.json','report.json']:
        shutil.copyfile(source/name,output/('source-'+name))
    manifest={'format':'starmaps.full-catalogue-maps.v1','catalogue_id':'gaia-dr4',
        'parent_rows':parent,'native_source_rows':report['counts']['source_rows'],'counts':report['counts'],
        'completed_utc':report['completed_utc'],'frames':frames,'encoding':'uint64 little endian; row-major y increases upward',
        'units':'kpc','sun_kpc':[-8.2,0.,0.],'gc_kpc':[0.,0.,0.],
        'smoothing':False,'thinning':False,'weights':False,
        'measurement':'Actual counts of eligible native GSP-Phot model positions, not stellar flux or corrected Galactic density.',
        'selection':'Stellar probability >=0.9; positive finite native model median and ordered distance interval; valid direction and epoch. No spatial thinning, radius or height cut.',
        'source_map_sha256':verification['artifacts_sha256']['count-maps.npz'],
        'source_report_sha256':verification['artifacts_sha256']['report.json'],
        'source_verification_sha256':file_sha256(source/'verification.json'),
        'limits':'Survey selection, extinction, classification and distance-model biases remain. Missing distances have no invented 3D position. Counts do not confirm named spiral arms.'}
    durable_json(output/'manifest.json',manifest)
    print(json.dumps({'publication':str(output),'parent_rows':parent,'frames':len(frames),
                      'bytes':sum(f['bytes'] for f in frames)},indent=2))
    return manifest


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',type=Path,default=SOURCE);p.add_argument('--output',type=Path,default=OUTPUT)
    a=p.parse_args();publish(a.source,a.output)

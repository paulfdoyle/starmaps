"""Run: .venv/bin/python -m unittest tools.galaxy_atlas.test_mars_pds_stereo."""
import json
from pathlib import Path
import struct
import gzip
import os
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from . import mars_pds_stereo as pds
from . import mars_stereo_assets as cache

ROOT=pds.ROOT/'datasets/mars_demo'


class PdsStereoTests(unittest.TestCase):
    def test_cache_retains_a_recent_patch_for_each_mission(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            entries=[('curiosity-old','curiosity'),('curiosity-new','curiosity'),('spirit','spirit'),('opportunity','opportunity'),('Sol0116','perseverance')]
            for i,(name,mission) in enumerate(entries):
                folder=root/name;folder.mkdir()
                manifest=folder/'manifest.json';manifest.write_text(json.dumps({'mission':mission}))
                (folder/'mesh').write_bytes(b'x'*100)
                os.utime(manifest,(100+i,100+i))
            total=sum(p.stat().st_size for p in root.rglob('*') if p.is_file())
            budget=total-sum(p.stat().st_size for p in (root/'curiosity-old').iterdir())
            self.assertLessEqual(cache.trim(root,set(),budget),budget)
            self.assertFalse((root/'curiosity-old').exists())
            self.assertTrue(all((root/name).exists() for name,_ in entries[1:]))

    def test_big_endian_bsq_and_record_pointer(self):
        label='''PDS_VERSION_ID = PDS3
RECORD_BYTES = 1024
^IMAGE = ("test.img", 2)
OBJECT = IMAGE
LINES = 2
LINE_SAMPLES = 2
BANDS = 3
SAMPLE_BITS = 32
SAMPLE_TYPE = IEEE_REAL
BAND_STORAGE_TYPE = BAND_SEQUENTIAL
END_OBJECT = IMAGE
END
'''
        data=np.arange(12,dtype='>f4').reshape(3,2,2)
        _,image=pds.read_image(label.encode().ljust(1024,b' ')+data.tobytes())
        np.testing.assert_array_equal(image,data)

    def test_metric_site_frame_translation_and_axis_order(self):
        label='''GROUP = DERIVED_IMAGE_PARMS
REFERENCE_COORD_SYSTEM_NAME = SITE_FRAME
END_GROUP = DERIVED_IMAGE_PARMS
GROUP = ROVER_COORDINATE_SYSTEM
REFERENCE_COORD_SYSTEM_NAME = SITE_FRAME
ORIGIN_OFFSET_VECTOR = (100, 200, 30)
END_GROUP = ROVER_COORDINATE_SYSTEM
END
'''
        xyz=np.array([[[101]],[[202]],[[31.5]]])
        np.testing.assert_array_equal(pds.xyz_enu(label,xyz),[[[2,1,-4.5]]])
        with self.assertRaises(ValueError):
            pds.xyz_enu(label.replace('SITE_FRAME','ROVER_FRAME'),xyz)

    def test_unknown_remote_sources_are_rejected_before_fetching(self):
        with patch.object(pds.requests,'get') as get:
            for url in ['https://example.com/terrain.img',pds.BASE+'../other.img']:
                with self.assertRaises(ValueError):pds.download({'url':url})
            get.assert_not_called()

    def test_all_three_missions_have_source_matched_catalogue_entries(self):
        sites=json.loads((ROOT/'stereo_corridor/archive-index.json').read_text())['sites']
        missions={m['id']:m for m in json.loads((ROOT/'journeys/journeys.json').read_text())['missions']}
        self.assertEqual({s['mission'] for s in sites},{'curiosity','spirit','opportunity'})
        for s in sites:
            self.assertTrue(s['id'].startswith(s['mission']+'-sol'))
            self.assertEqual(s['provider'],'pds_navcam_xyz')
            self.assertLessEqual(len(s['frames']),24)
            self.assertGreater(len(s['frames']),0)
            m=missions[s['mission']]
            if s['mission']=='curiosity':
                w=next(w for w in m['waypoints'] if [w['site'],w['drive']]==s['rmc_values'])
                self.assertEqual(w['coordinates'][:2],s['lon_lat'])
            else:
                segment=m['segments'][s['route']['segment']]
                self.assertEqual([segment['site'],segment['drive']],s['rmc_values'])
                self.assertEqual(segment['coordinates'][-1][:2],s['lon_lat'])

    def test_cached_ground_is_sparse_real_geometry_with_a_correct_mission(self):
        checked=0
        for path in (ROOT/'stereo_corridor/sites').glob('*-sol*/manifest.json'):
            m=cache.cached(path.parent)
            self.assertIsNotNone(m);checked+=1
            self.assertIn(m['mission'],['curiosity','spirit','opportunity'])
            self.assertGreater(m['provenance']['collision_surface_m2'],20)
            self.assertLess(m['provenance']['collision_coverage_fraction'],.8)
            for f in m['provenance']['frames']:
                for a in f.values():
                    self.assertTrue(a['url'].startswith(pds.BASE))
                    self.assertEqual(len(a['sha256']),64)
                    self.assertLess(a['size'],18_000_000)
            raw=(path.parent/m['mesh']['path']).read_bytes();raw=gzip.decompress(raw) if m['mesh'].get('encoding')=='gzip' else raw;nv,nf=struct.unpack_from('<II',raw,8)
            v=np.frombuffer(raw,'<f4',count=nv*12,offset=16).reshape(-1,12)
            faces=np.frombuffer(raw,'<u4',offset=16+nv*48).reshape(-1,3)
            t=v[faces,:3];n=np.cross(t[:,1]-t[:,0],t[:,2]-t[:,0])
            self.assertTrue((n[:,2]>0).all());self.assertTrue((t[:,:,2]<-1).all())
            self.assertLessEqual(np.linalg.norm(t-np.roll(t,1,axis=1),axis=2).max(),.60001)
        self.assertGreaterEqual(checked,1)  # Other entries may be evicted from the bounded cache.


if __name__=='__main__':unittest.main()

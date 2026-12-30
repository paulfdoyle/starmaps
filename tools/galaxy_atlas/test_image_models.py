"""Image registration, original preservation and generated-asset integrity checks."""
import copy
import gzip
import json
import math
from pathlib import Path
import struct
import tempfile
import unittest
from unittest import mock

import numpy as np
from PIL import Image

from catalogue import ROOT, sha256
from image_models import MAGIC, bake, basis, decode_grid, verify_model
from quality_images import request, quality


class ImageModelTests(unittest.TestCase):
    def setUp(self):
        folder=ROOT/'datasets/galaxy_atlas-test-fixtures';folder.mkdir(exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=folder);self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);(self.root/'images').mkdir()
        y,x=np.mgrid[-1:1:256j,-1:1:256j]
        signal=np.exp(-((x/.6)**2+(y/.3)**2)*2)
        rgb=np.stack([12+220*signal,14+160*signal,17+120*signal],axis=2).astype('uint8')
        self.source=self.root/'images/source.jpg';Image.fromarray(rgb).save(self.source,quality=95)
        self.photo=dict(id='fixture-observation',path='images/source.jpg',sha256=sha256(self.source),
                        source_page='https://example.test/observation',credit='Fixture attribution',
                        license_url='https://example.test/terms',license_label='Fixture terms')
        self.g=dict(pgc=123,ra_deg=89.,dec_deg=-37.,distance_mpc=10.,physical_diameter_kpc=30.,
                    fov_deg=.2,morphology='Spiral',image_url='https://example.test/cutout',
                    native_json=json.dumps(dict(PA=47.,INCL=61.,R1=5.,R2=2.5)),details=dict(observations=[self.photo]))

    def test_registered_source_plane_survives_deprojection_and_mesh_quantization(self):
        original=self.source.read_bytes()
        model=bake(self.g,self.photo,self.root)
        self.assertEqual(self.source.read_bytes(),original)
        self.assertEqual(model['source_image_sha256'],sha256(self.source))
        self.assertEqual(model['texture']['rgb_path'],self.photo['path'])
        self.assertEqual(model['license_label'],'Fixture terms')
        line,east,north=basis(self.g['ra_deg'],self.g['dec_deg'])
        radius=self.g['physical_diameter_kpc']/2000
        fov=2*math.tan(math.radians(self.g['fov_deg'])/2)
        for level in ('preview','detail'):
            segments,values=decode_grid(self.root/model[level]['path'])
            v,u=np.meshgrid(np.linspace(0,1,segments+1),np.linspace(0,1,segments+1),indexing='ij')
            # Independently recover the observed UV from orthographic Earth-view
            # world axes. The inferred line-of-sight depth must not move image UV.
            recovered_u=.5-(values[:,:3]@east)*radius/self.g['distance_mpc']/fov
            recovered_v=.5-(values[:,:3]@north)*radius/self.g['distance_mpc']/fov
            self.assertLess(float(np.max(np.abs(recovered_u-u.ravel()))*256),.03)
            self.assertLess(float(np.max(np.abs(recovered_v-v.ravel()))*256),.03)
            self.assertGreater(float(np.ptp(values[:,:3]@line)),.5)
            self.assertGreater(float(values[:,3].max()),.02)
        self.assertEqual(model['detail']['vertices']*3,28227)
        self.assertTrue(verify_model(self.g,model,self.root))
        # A second bake must reuse immutable, checksummed assets.
        self.assertEqual(bake(self.g,self.photo,self.root),model)

    def test_tampered_mask_source_and_unattributed_source_are_rejected(self):
        model=bake(self.g,self.photo,self.root)
        bad=copy.deepcopy(model);bad['texture']['path']='models/../../Cargo.toml'
        with self.assertRaises(ValueError):verify_model(self.g,bad,self.root)
        bad=copy.deepcopy(self.g);bad['details']['observations']=[]
        with self.assertRaisesRegex(ValueError,'attributed'):verify_model(bad,model,self.root)
        mask=self.root/model['texture']['path'];mask.write_bytes(mask.read_bytes()+b'tampered')
        with self.assertRaisesRegex(ValueError,'checksum'):verify_model(self.g,model,self.root)
        self.source.write_bytes(self.source.read_bytes()+b'tampered')
        with self.assertRaisesRegex(ValueError,'checksum'):bake(self.g,self.photo,self.root)

    def test_changed_catalogue_inputs_create_new_assets_and_preserve_previous_model(self):
        previous=bake(self.g,self.photo,self.root)
        changed=copy.deepcopy(self.g)
        changed['native_json']=json.dumps(dict(PA=80.,INCL=30.,R1=5.,R2=2.5))
        replacement=bake(changed,self.photo,self.root)
        self.assertNotEqual(previous['input_fingerprint'],replacement['input_fingerprint'])
        self.assertNotEqual(previous['detail']['path'],replacement['detail']['path'])
        self.assertTrue(verify_model(self.g,previous,self.root))
        self.assertTrue(verify_model(changed,replacement,self.root))

    def test_failed_staging_validation_preserves_live_database_and_manifest(self):
        from upgrade_atlas import publish
        database=self.root/'galaxies.sqlite3';manifest=self.root/'manifest.json'
        database.write_bytes(b'previous verified database');manifest.write_bytes(b'previous verified manifest')
        with mock.patch('quality_images.resolve_reviewed'),mock.patch('upgrade_atlas.prepare',return_value={'galaxies':[]}),mock.patch('atlas.verify',return_value={'ok':False,'errors':['corrupt asset']}):
            with self.assertRaisesRegex(ValueError,'failed verification'):publish(self.root)
        self.assertEqual(database.read_bytes(),b'previous verified database')
        self.assertEqual(manifest.read_bytes(),b'previous verified manifest')

    def test_malformed_and_oversized_decompressed_grids_fail(self):
        path=self.root/'bad.gmesh'
        for raw in (b'bad',MAGIC+struct.pack('<IIf',129,130**2,1.),MAGIC+struct.pack('<IIf',4,25,float('nan'))+bytes(200),bytes(200000)):
            path.write_bytes(gzip.compress(raw))
            with self.assertRaises(ValueError):decode_grid(path)

    def test_high_resolution_requests_preserve_coordinates_field_and_explicit_bands(self):
        self.assertIn('width=1024',request(self.g,'dss2'))
        self.assertIn('ra=89.0',request(self.g,'dss2'))
        self.assertIn('layer=ls-dr10-grz',request(self.g,'ls-dr10-grz'))
        self.assertIn('bands=grz',request(self.g,'ls-dr10-grz'))
        self.assertIn('size=1024',request(self.g,'ls-dr10-grz'))

    def test_reviewed_exception_applies_to_only_the_exact_ic1613_jpeg(self):
        from quality_images import REVIEWED_QA
        from unittest.mock import patch
        digest,record=next(iter(REVIEWED_QA.items()))
        path=ROOT/'datasets/galaxy_atlas'/record['path']
        if not path.exists():self.skipTest('Reviewed image not cached')
        self.assertEqual(sha256(path),digest)
        self.assertEqual(quality(path)['review']['pgc'],3844)
        with patch('quality_images.REVIEWED_QA',{}):
            with self.assertRaisesRegex(ValueError,'coverage'):quality(path)

    def test_blank_or_missing_footprints_fail_even_when_dss_allows_dark_sky(self):
        for colour in ((0,0,0),(32,32,32)):
            path=self.root/'blank.jpg';Image.new('RGB',(1024,1024),colour).save(path)
            for dss in (True,False):
                with self.assertRaises(ValueError):quality(path,dss)


if __name__=='__main__':unittest.main()

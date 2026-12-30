"""Real-observation fidelity, catalogue completeness and checkpoint recovery."""
import importlib.util
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch, Mock
from urllib.parse import parse_qs, urlsplit

from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
WORK=ROOT/'datasets/galaxy-images'
spec=importlib.util.spec_from_file_location('galaxy_image_downloader',ROOT/'scripts/download_galaxy_images.py')
images=importlib.util.module_from_spec(spec);spec.loader.exec_module(images)


class GalaxyImageTests(unittest.TestCase):
    def setUp(self):
        self.store=images.STORE
        self.proof=json.loads((self.store/'verified/2/2429.json').read_text())
        self.row=self.proof['native_row']
        self.jpeg=(self.store/self.proof['image_path']).read_bytes()

    def test_native_semimajor_units_and_coordinate_centred_requests(self):
        for source in ['legacy','dss2']:
            url,fov=images.request(self.row,source);params=parse_qs(urlsplit(url).query)
            self.assertEqual(float(params['ra'][0]),float(self.row['RA']))
            self.assertEqual(float(params['dec'][0]),float(self.row['DEC']))
            self.assertEqual(fov,2*float(self.row['R1'])*1.4/60)
        unknown={**self.row,'R1':''}
        with self.assertRaisesRegex(ValueError,'supplied angular size'):
            images.request(unknown,'legacy')

    def test_valid_real_observation_and_blank_missing_coverage_are_distinguished(self):
        qa=images.inspect_image(self.jpeg)
        self.assertEqual(qa['width'],512)
        self.assertGreaterEqual(qa['alpha_noise'],1)
        blank=io.BytesIO();Image.new('RGB',(512,512)).save(blank,format='JPEG')
        with self.assertRaisesRegex(ValueError,'footprint'):
            images.inspect_image(blank.getvalue())
        with self.assertRaises(OSError):images.inspect_image(b'HTTP error, not science data')

    def test_sealing_and_resume_preserve_actual_bytes_measurements_and_metadata(self):
        with tempfile.TemporaryDirectory(dir=WORK,prefix='test-images-') as name:
            store=Path(name)
            with patch.object(images,'STORE',store),patch.object(images,'ready'):
                images.seal(self.row,self.jpeg,self.proof['provider'],self.proof['url'],self.proof['fov_deg'],self.proof['qa'])
                sealed=json.loads(images.receipt_path(2429).read_text())
                self.assertEqual(sealed['native_row'],self.row)
                self.assertEqual(sealed['ra_deg'],float(self.row['RA']))
                self.assertEqual(sealed['dec_deg'],float(self.row['DEC']))
                self.assertEqual(sealed['distance_mpc'],float(self.row['D']))
                self.assertEqual(sealed['lower_mpc'],float(self.row['D_LO68']))
                self.assertEqual(sealed['distance_method'],self.row['DMETHOD'])
                self.assertEqual((store/sealed['image_path']).read_bytes(),self.jpeg)
                # Recovery after proof publication but before queue commit does not fetch again.
                session=Mock();self.assertEqual(images.acquire(None,self.row,session),len(self.jpeg))
                session.get.assert_not_called()
                (store/sealed['image_path']).write_bytes(b'changed sealed source')
                with self.assertRaisesRegex(RuntimeError,'sealed observation changed'):
                    images.acquire(None,self.row,session)
                session.get.assert_not_called()

    def test_failed_image_checks_never_replace_a_valid_sealed_receipt(self):
        with tempfile.TemporaryDirectory(dir=WORK,prefix='test-images-') as name:
            with patch.object(images,'STORE',Path(name)),patch.object(images,'ready'):
                images.seal(self.row,self.jpeg,self.proof['provider'],self.proof['url'],self.proof['fov_deg'],self.proof['qa'])
                previous=images.receipt_path(2429).read_bytes()
                with self.assertRaises(OSError):
                    images.seal(self.row,b'not an observed JPEG',self.proof['provider'],self.proof['url'],self.proof['fov_deg'],self.proof['qa'])
                self.assertEqual(images.receipt_path(2429).read_bytes(),previous)

    def test_full_native_catalogue_is_queued_once_with_missing_sizes_retained(self):
        with sqlite3.connect(f'file:{WORK / "queue.sqlite3"}?mode=ro',uri=True) as db:
            rows,identities=db.execute('SELECT count(*),count(DISTINCT pgc) FROM jobs').fetchone()
            self.assertEqual((rows,identities),(204733,204733))
            self.assertEqual(db.execute("SELECT count(*) FROM jobs WHERE state='existing_model'").fetchone()[0],503)
            self.assertEqual(db.execute("SELECT count(*) FROM jobs WHERE state='unknown_angular_size'").fetchone()[0],4837)
            row=json.loads(db.execute('SELECT native FROM jobs WHERE pgc=2429').fetchone()[0])
            self.assertEqual(row,self.row)


if __name__=='__main__':unittest.main()

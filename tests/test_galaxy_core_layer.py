"""Tiny verified Gaia core caches exercise combined native loading and rejections."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import pyarrow as pa
import pyarrow.ipc as ipc
from starmaps import gaia_structure as s
from starmaps.gaia_normalized import normalize_gaia
from starmaps.gaia_import_verification import verify_gaia
from starmaps.catalogue_sources import register_catalogue
from starmaps.hipparcos_download import file_sha256
from test_gaia_normalized import fixture as gaia_fixture
from test_structure_import import HoldsTap

ROOT=Path(__file__).resolve().parents[1]
CORE_ID=9007199254740995


def make_core_collection(root):
    root.mkdir(parents=True,exist_ok=True)
    normalized,_=normalize_gaia(*gaia_fixture(root),output_dir=root/'normalized')
    imported=root/'imported'
    subprocess.run([str(ROOT/'target/debug/starmaps-catalog'),'import','--input',str(normalized),'--output',str(imported)],check=True,capture_output=True)
    proof=root/'python-verification.json';proof.write_text(json.dumps(verify_gaia(normalized,imported)))
    collection=root/'collection.json'
    register_catalogue('gaia-dr4',normalized,imported,proof,collection)
    return collection


def make_model(root,quota):
    parts=[dict(id=f'cell-{i:02d}-shell-{5+i:02d}',cell=i,healpix_nested_level=2,
        source_id_lo=i*2**55,source_id_hi=(i+1)*2**55,
        distance_lo_pc=10000 if i==0 else 16000,distance_hi_pc=16000 if i==0 else 25000) for i in range(2)]
    work=root/'work'
    with patch.object(s,'strata',lambda:iter(parts)):
        s.acquire(quota,work=work,output=root/'raw',reserve=0,client=HoldsTap(False),progress=lambda *a,**k:None)
    path=work/'state.json';state=json.loads(path.read_text());state['strata_count']=1728;path.write_text(json.dumps(state));return work


@unittest.skipUnless(shutil.which('cargo'),'Rust toolchain required')
class GalaxyCoreLayerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run(['cargo','build','--offline','--locked','-q','-p','starmaps-catalog','-p','starmaps-app'],cwd=ROOT,check=True)

    def run_audit(self,root,collection,work,extra=(),success=True):
        path=root/'view.jsonaudit'
        r=subprocess.run([str(ROOT/'target/debug/starmaps-app'),'--catalogue','galaxy-preview','--collection',str(collection),
            '--structure-work-dir',str(work),'--include-nearby-core','--radius','30000','--audit',str(path),*extra],cwd=ROOT,capture_output=True,text=True)
        if success:self.assertEqual(r.returncode,0,r.stderr);return json.loads(path.read_text())
        self.assertNotEqual(r.returncode,0);return r.stderr

    def test_exact_membership_dedup_uncertainty_labels_and_layer_budget(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);collection=make_core_collection(root/'core');work=make_model(root/'model',3)
            before={str(p.relative_to(root)):file_sha256(p) for p in root.rglob('*') if p.is_file()}
            v=self.run_audit(root,collection,work)
            self.assertEqual(v['galaxy_layers']['nearby_core']['rows'],1)
            self.assertEqual(v['galaxy_layers']['overlapping_gaia_ids'],1)
            self.assertEqual(v['galaxy_layers']['unique_rows'],6)
            self.assertEqual(v['requested_scene']['rows'],6)
            self.assertEqual(len(set(v['requested_scene']['ids'])),6)
            self.assertEqual(v['requested_scene']['layers'],{'nearby_core':1,'model_distance':5})
            self.assertNotIn('9007199254740997',v['requested_scene']['ids']) # Held Gaia-only record stays out.
            record=v['nearby_core']['examples'][0]
            self.assertEqual(record['source_id'],CORE_ID)
            p=record['parallax_mas']-record['tentative_bias_mas']
            self.assertAlmostEqual(record['distance_pc'],1000/p,places=12)
            self.assertAlmostEqual(record['formal_sigma_pc'],1000*record['parallax_error_mas']/p**2,places=12)
            tiny=self.run_audit(root,collection,work,['--max-stars','2'])
            self.assertEqual(tiny['requested_scene']['layers'],{'nearby_core':1,'model_distance':1})
            local=self.run_audit(root,collection,work,['--radius','100'])
            self.assertEqual(local['requested_scene']['ids'],v['requested_scene']['ids'])
            model=self.run_audit(root,collection,work,['--no-nearby-core'])
            self.assertIsNone(model['galaxy_layers']);self.assertEqual(model['galaxy']['rows'],6)
            self.assertEqual(before,{str(p.relative_to(root)):file_sha256(p) for p in root.rglob('*') if p.is_file() and p.suffix!='.jsonaudit'})

    def rewrite_cache(self,collection,change):
        registry=json.loads(collection.read_text());source=registry['sources']['gaia-dr4'];path=Path(source['cache'])/'stars.arrow'
        with ipc.open_file(path) as reader:table=reader.read_all()
        table=change(table)
        with ipc.new_file(path,table.schema) as writer:writer.write_table(table,max_chunksize=8192)
        source['cache_sha256']=file_sha256(path)
        proof=Path(source['verification']);v=json.loads(proof.read_text());v['rust_cache_sha256']=source['cache_sha256'];proof.write_text(json.dumps(v));source['verification_sha256']=file_sha256(proof)
        collection.write_text(json.dumps(registry))

    def test_wrong_uncertainty_unit_rejected_even_with_rewritten_checksums(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);collection=make_core_collection(root/'core');work=make_model(root/'model',2)
            def wrong(t):
                i=t.schema.get_field_index('linearized_error_pc');f=t.schema.field(i)
                return t.set_column(i,f.with_metadata({**f.metadata,b'unit':b'kpc'}),t.column(i))
            self.rewrite_cache(collection,wrong)
            self.assertIn('Wrong core unit',self.run_audit(root,collection,work,success=False))

    def test_incomplete_core_cannot_silently_replace_full_membership(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);collection=make_core_collection(root/'core');work=make_model(root/'model',2)
            def missing(t):
                for name in ['external_eligible','external_core_eligible']:
                    i=t.schema.get_field_index(name);t=t.set_column(i,t.schema.field(i),pa.array([False]*len(t)))
                return t
            self.rewrite_cache(collection,missing)
            self.assertIn('Incomplete core membership',self.run_audit(root,collection,work,success=False))


if __name__=='__main__':unittest.main()

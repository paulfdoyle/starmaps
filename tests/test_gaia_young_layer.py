"""Synthetic rows only: lossless profile-union publication and integrity gates."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

import pyarrow as pa
import pyarrow.parquet as pq

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from publish_gaia_young_layer import publish
from starmaps.hipparcos_download import file_sha256


class YoungLayerPublicationTests(unittest.TestCase):
    def fixture(self,root,duplicate=False):
        work=root/'native';sample=work/'sample-v1';sample.mkdir(parents=True)
        ids=[2**60+17,2**60+17 if duplicate else 2**60+31,2**60+43]
        schema=pa.schema([pa.field('source_id',pa.int64()),
            pa.field('distance',pa.float32(),metadata={'unit':'pc','description':'Synthetic test measurement'}),
            pa.field('uncertainty',pa.float32(),metadata={'unit':'pc'}),
            pa.field('first_profile',pa.bool_()),pa.field('second_profile',pa.bool_())])
        table=pa.Table.from_arrays([pa.array(ids),pa.array([100.,200.,None]),pa.array([None,3.,None]),
                                   pa.array([True,False,False]),pa.array([True,True,False])],schema=schema)
        path=sample/'test.parquet';pq.write_table(table,path)
        selection=sample/'selection.json';selection.write_text('{}\n')
        manifest={'status':'verified','rows':3,'profiles':{'first_profile':1,'second_profile':2},
                  'selection_sha256':file_sha256(selection),'sky_only_or_missing_model_distance_rows':1,
                  'files':[{'path':str(path),'rows':3,'sha256':file_sha256(path)}]}
        source=sample/'manifest.json';source.write_text(json.dumps(manifest))
        proof={'status':'verified_native_values_exact_membership_units_coordinates_and_subset_counts',
               'sample_manifest_sha256':file_sha256(source),'all_hot_base_enrichment_native_values_match':True,
               'parent_missing':0,'parent_extra':0,'profiles':manifest['profiles'],'full_ap_hot_rows':3}
        verify=root/'proof.json';verify.write_text(json.dumps(proof))
        return work,path,verify,table

    def test_complete_union_draws_duplicate_membership_once_and_preserves_native_nulls(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'datasets') as directory:
            root=Path(directory);work,path,proof,original=self.fixture(root)
            with contextlib.redirect_stdout(io.StringIO()):
                result=publish(work,root/'layer',proof)
            actual=pq.read_table(root/'layer/stars.parquet')
            self.assertEqual(result['rows'],2)
            self.assertEqual(actual['source_id'].to_pylist(),[2**60+17,2**60+31])
            self.assertTrue(actual.replace_schema_metadata(original.schema.metadata).equals(original.slice(0,2),check_metadata=True))
            self.assertEqual(pq.read_table(path)['source_id'].to_pylist(),original['source_id'].to_pylist())
            self.assertEqual(result['parent_sky_only_rows'],1)
            self.assertEqual(file_sha256(result['native_verification']),result['native_verification_sha256'])

    def test_changed_native_file_and_duplicate_identity_are_rejected(self):
        for fault in ['changed','duplicate']:
            with self.subTest(fault=fault),tempfile.TemporaryDirectory(dir=ROOT/'datasets') as directory:
                root=Path(directory);work,path,proof,_=self.fixture(root,duplicate=fault=='duplicate')
                if fault=='changed':
                    with path.open('ab') as stream:stream.write(b'changed-test-input')
                with self.assertRaises(AssertionError),contextlib.redirect_stdout(io.StringIO()):
                    publish(work,root/'layer',proof)


if __name__=='__main__':unittest.main()

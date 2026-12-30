"""Scientific-fidelity and completeness checks; fixtures stay under datasets/."""
import copy
from decimal import Decimal
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from astropy.table import MaskedColumn

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))


def script(name):
    spec=importlib.util.spec_from_file_location(name,ROOT/'scripts'/f'{name}.py')
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m


sga=script('download_sga');jpl=script('download_jpl_sbdb')


class FidelityTests(unittest.TestCase):
    def test_local_query_preserves_values_and_combines_filters_with_bounded_paging(self):
        query=script('query_small_bodies')
        import duckdb
        with tempfile.TemporaryDirectory(dir=ROOT/'datasets') as directory:
            root=Path(directory);work=root/'datasets/jpl-sbdb';work.mkdir(parents=True)
            path=root/'fixture.duckdb'
            with duckdb.connect(str(path)) as db:
                db.execute('CREATE TABLE native_measurements(spkid VARCHAR,pdes VARCHAR,full_name VARCHAR,class VARCHAR,neo VARCHAR,a VARCHAR)')
                db.executemany('INSERT INTO native_measurements VALUES(?,?,?,?,?,?)',[
                    ('1','fixture1','Fixture one','MBA','N','2.1234567890123456789'),
                    ('2','fixture2','Fixture two','APO','Y',None)])
            (work/'manifest.json').write_text(json.dumps({'status':'verified_complete','identity_census_exact':True,'database':str(path),'catalogue_id':'test-fixture','verified_utc':'test'}))
            (work/'plan.json').write_text(json.dumps({'field_metadata':{'a':{'units':'au'}}}))
            query.ROOT=root
            row=query.select(search='Fixture one')['rows'][0]
            self.assertEqual(row['a'],'2.1234567890123456789')
            self.assertIsNone(query.select(orbit_class='APO',neo=True)['rows'][0]['a'])
            self.assertEqual(query.select(orbit_class='MBA',neo=True)['total_matching'],0)
            self.assertEqual(query.select(limit=1,offset=1)['rows'][0]['spkid'],'2')
            with self.assertRaises(ValueError):query.select(limit=101)
    def test_native_fits_vectors_keep_width_masks_and_nan_distinctions(self):
        c=MaskedColumn(np.array([[1,np.nan,3],[4,5,6]],dtype='>f4'),mask=[[False,False,True],[False,False,False]])
        a=sga.native_array(c)
        self.assertEqual(a.type,pa.list_(pa.field('element',pa.float32()),3))
        self.assertEqual(a.values.null_count,1)
        self.assertTrue(np.isnan(a.values[1].as_py()))
        table=pa.table({'measurement':a})
        with tempfile.TemporaryDirectory(dir=ROOT/'datasets') as directory:
            path=Path(directory)/'roundtrip.parquet';pq.write_table(table,path)
            restored=pq.read_table(path)
            self.assertTrue(sga.exact_table(table,restored))
            changed=restored.set_column(0,'measurement',pa.array([[1,None,None],[4,5,6]],type=a.type))
            self.assertFalse(sga.exact_table(table,changed))

    def test_jpl_preserves_decimal_strings_numbers_nulls_and_native_units(self):
        p={'fields':['spkid','a','sigma_a','epoch'],'catalogue_id':'jpl-test',
            'field_metadata':{'spkid':{'units':None},'a':{'units':'au'},'sigma_a':{'units':'au'},'epoch':{'units':'TDB'}}}
        response={'data':[[2000001,'2.1234567890123456789',None,'2460000.5']]}
        table=jpl.table_for(response,p)
        cells=table.to_pylist()[0]
        self.assertEqual(cells['a'],'"2.1234567890123456789"')
        self.assertEqual(json.loads(cells['spkid']),2000001)
        self.assertIsNone(cells['sigma_a'])
        self.assertEqual(json.loads(table.schema.field('a').metadata[b'native_field_json'])['units'],'au')
        self.assertIn(b'JD TDB',table.schema.metadata[b'epoch_policy'])
        numeric={'data':[[2000001,Decimal('2.1234567890123456789'),None,'2460000.5']]}
        cell=jpl.table_for(numeric,p).to_pylist()[0]['a']
        self.assertEqual(cell,'2.1234567890123456789')
        self.assertEqual(json.loads(cell,parse_float=Decimal),Decimal('2.1234567890123456789'))

    def test_jpl_completeness_rejects_repeated_out_of_order_or_truncated_rows(self):
        fields=['spkid','orbit_id']
        response={'signature':jpl.SIGNATURE,'fields':fields,'data':[[100,'A'],[101,'B']]}
        self.assertEqual(jpl.validate_page(response,fields,99,150),[100,101])
        for rows in [[[100,'A'],[100,'A']],[[101,'B'],[100,'A']],[[151,'A']],[[100]]]:
            bad=copy.deepcopy(response);bad['data']=rows
            with self.assertRaises(ValueError):jpl.validate_page(bad,fields,99,150)
        bad=copy.deepcopy(response);bad['signature']['version']='changed'
        with self.assertRaises(ValueError):jpl.validate_page(bad,fields,99,150)
        self.assertEqual(jpl.validate_page({'signature':jpl.SIGNATURE,'count':0},fields,150,150),[])

    def test_resume_reuses_only_an_unchanged_verified_source_product_pair(self):
        plan={'fields':['spkid','class'],'catalogue_id':'test','field_metadata':{'spkid':{},'class':{}}}
        with tempfile.TemporaryDirectory(dir=ROOT/'datasets') as directory:
            target=Path(directory)/'data.parquet';raw=Path(directory)/'source.json'
            payload={'data':[[1,'MBA'],[2,'TNO']]};raw.write_text(json.dumps(payload))
            pq.write_table(jpl.table_for(payload,plan),target)
            from starmaps.hipparcos_download import file_sha256
            proof={'rows':2,'first_spkid':1,'last_spkid':2,'sha256':file_sha256(target),
                'native_sha256':file_sha256(raw),'all_values_verified':True}
            target.with_name(target.name+'.json').write_text(json.dumps(proof))
            self.assertTrue(jpl.sealed_product(target,raw,[1,2],plan))
            raw.write_text('{"data":[]}')
            with self.assertRaisesRegex(ValueError,'Changed sealed'):jpl.sealed_product(target,raw,[1,2],plan)

    def test_final_census_missing_or_extra_ids_cannot_be_sealed(self):
        plan={'fields':['spkid','class'],'catalogue_id':'test','field_metadata':{'spkid':{},'class':{}}}
        with tempfile.TemporaryDirectory(dir=ROOT/'datasets') as directory:
            store=Path(directory);target=store/'part.parquet'
            pq.write_table(jpl.table_for({'data':[[1,'MBA'],[2,'TNO']]},plan),target)
            previous=jpl.STORE
            try:
                jpl.STORE=store
                self.assertEqual(jpl.registry(plan,[target],[1,2])[0],2)
                for census in [[1],[1,2,3]]:
                    with self.assertRaisesRegex(ValueError,'census mismatch'):jpl.registry(plan,[target],census)
            finally:jpl.STORE=previous


if __name__=='__main__':unittest.main()

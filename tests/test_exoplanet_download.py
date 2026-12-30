"""Bounded NASA completeness and native-parameter roundtrip gates."""
import json
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET
from astropy.table import Table,MaskedColumn
from astropy.io.votable import from_table,writeto
import pyarrow.parquet as pq
from starmaps.exoplanet_download import acquire
from starmaps.hipparcos_download import file_sha256


class NasaFixture:
    def __init__(self,changed=False):self.counts=0;self.changed=changed
    def sync(self,query,path,**kwargs):
        if 'TAP_SCHEMA' in query:
            table=Table({'column_name':['pl_name','hostname','gaia_dr4_id','hip_name','st_spectype','mass']})
        elif 'COUNT' in query:
            self.counts+=1;table=Table({'n':[3 if self.changed and self.counts==2 else 2]})
        else:
            table=Table({'pl_name':['fixture b','fixture c'],'hostname':['fixture','fixture'],
                'gaia_dr4_id':['Gaia DR4 9007199254740993']*2,'hip_name':['HIP 1']*2,'st_spectype':['G','G']})
            table['mass']=MaskedColumn([1.,0.],mask=[False,True],unit='kg')
        writeto(from_table(table),str(path))
        tree=ET.parse(path);resource=next(e for e in tree.getroot() if e.tag.endswith('RESOURCE'))
        resource.insert(0,ET.Element('INFO',name='QUERY_STATUS',value='OK'));tree.write(path,encoding='utf-8',xml_declaration=True)
        return {'sha256':file_sha256(path),'bytes':Path(path).stat().st_size}


class ExoplanetTests(unittest.TestCase):
    def test_counts_nulls_native_units_and_large_host_ids(self):
        with tempfile.TemporaryDirectory() as d:
            r=acquire(d,client=NasaFixture());self.assertEqual(r['rows'],2)
            t=pq.read_table(Path(d)/r['file'])
            self.assertEqual(t['mass'].to_pylist(),[1.,None])
            self.assertEqual(t.schema.field('mass').metadata[b'unit'],b'kg')
            self.assertEqual(t['gaia_dr4_id'][0].as_py(),'Gaia DR4 9007199254740993')
            self.assertEqual(r['count_before'],r['count_after'])

    def test_changing_parent_count_does_not_publish_verified_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError,'counts changed'):
                acquire(d,client=NasaFixture(changed=True))
            self.assertFalse((Path(d)/'manifest.json').exists())

"""Lossless native projection and completeness gates, including large IDs."""
import tempfile
from pathlib import Path
import unittest
import pyarrow as pa
import pyarrow.parquet as pq
from starmaps.gaia_archive import AP_FIELDS,project,centre_first
from starmaps.gaia_bulk import VOP


class ArchiveProjectionTests(unittest.TestCase):
    def test_centre_order_preserves_exact_assignment_and_prioritises_core(self):
        from astropy.coordinates import SkyCoord
        from astropy_healpix import HEALPix
        from astropy import units as u
        import numpy as np
        hp=HEALPix(nside=4,order='nested')
        entries=[]
        for label,l,size in [('opposite',180,1),('core',0,1000000000)]:
            target=SkyCoord(l=l*u.deg,b=0*u.deg,frame='galactic').icrs
            pixel=int(hp.lonlat_to_healpix(target.ra,target.dec))
            region=format(pixel//16,'X')+np.base_repr(pixel%16,base=4).zfill(2)
            entries.append(dict(region=region,bytes=size,product='source',path=label,url=label))
        ordered=centre_first(entries)
        self.assertEqual(ordered[0]['path'],'core')
        self.assertEqual({e['url'] for e in ordered},{e['url'] for e in entries})
    def fixture(self,path,duplicate=False):
        definitions=[];fields=[];arrays=[]
        for n in AP_FIELDS:
            string=n.startswith('spectraltype')
            integer=n in ['source_id','flags_espels_spectraltype']
            typ=pa.string() if string else pa.int64() if integer else pa.float64()
            values=['K',None] if string else [9007199254740993,9007199254740993 if duplicate else 9007199254740994] if n=='source_id' else [10,None]
            unit='pc' if n.startswith('distance_') else None
            definitions.append(f'<FIELD name="{n}" datatype="{"char" if string else "long" if integer else "double"}"'+(' arraysize="*"' if string else '')+(f' unit="{unit}"' if unit else '')+'/>')
            fields.append(pa.field(n,typ,nullable=n!='source_id'));arrays.append(pa.array(values,type=typ))
        xml=('<VOTABLE><RESOURCE><PARAM name="RELEASE" value="Gaia DR4"/><TABLE>'+''.join(definitions)+'</TABLE></RESOURCE></VOTABLE>').encode()
        table=pa.Table.from_arrays(arrays,schema=pa.schema(fields,metadata={VOP:xml}))
        pq.write_table(table,path);return table

    def test_all_rows_values_units_nulls_and_nullability_retained(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);original=self.fixture(root/'raw.parquet')
            result=project(root/'raw.parquet',root/'out/projected.parquet',{'product':'ap','region':'000','url':'test','bytes':1000},{},lambda _:None)
            actual=pq.read_table(root/'out/projected.parquet')
            self.assertTrue(original.equals(actual,check_metadata=False))
            self.assertEqual(result['rows'],2);self.assertEqual(result['id_min'],9007199254740993)
            self.assertEqual(actual.schema.field('distance_gspphot').metadata[b'unit'],b'pc')
            self.assertFalse(actual.schema.field('source_id').nullable)
            self.assertNotIn(VOP,actual.schema.metadata) # Projected schema must not impersonate full native VOParquet.

    def test_duplicate_native_ids_do_not_publish(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self.fixture(root/'raw.parquet',duplicate=True)
            with self.assertRaisesRegex(ValueError,'Duplicate'):
                project(root/'raw.parquet',root/'out/projected.parquet',{'product':'ap','region':'000','url':'test','bytes':1000},{},lambda _:None)
            self.assertFalse((root/'out/projected.json').exists())

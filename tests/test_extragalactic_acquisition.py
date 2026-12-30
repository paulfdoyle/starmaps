"""Native types/units, unknowns, Messier ambiguity and complete source ingestion."""
from pathlib import Path
import csv
import json
import tempfile
import unittest
import sys

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from astropy.io import fits

from starmaps.extragalactic_acquisition import parse_tdat, convert_csv, convert_ned

ROOT=Path(__file__).resolve().parents[1]
WORK=ROOT/'datasets/extragalactic-acquisition'
sys.path.insert(0,str(ROOT/'scripts'))
from download_extragalactic import ned_identities
from starmaps.galactic_acquisition import literal


class ExtragalacticAcquisitionTests(unittest.TestCase):
    def test_ned_unknown_names_are_held_and_repeated_native_measurements_are_separate(self):
        with tempfile.TemporaryDirectory(dir=WORK,prefix='test-') as directory:
            path=Path(directory)/'native.parquet'
            table=pa.table({'objname':['None','None','AT 2024aigg','AT 2024aigg','Named galaxy'],
                'ra':[240.,38.,53.,53.,15.],'dec':[54.,-1.,-27.,-27.,20.],
                'z':[.066,.048,.069,.070,.01]})
            pq.write_table(table,path)
            with duckdb.connect() as db:
                db.execute('CREATE VIEW native_ned_lvs AS SELECT * FROM read_parquet('+literal(path)+')')
                query=ned_identities(db,path)
                self.assertEqual(set(r[0] for r in db.execute(query).fetchall()),{'AT 2024aigg','Named galaxy'})
                self.assertEqual(db.execute('SELECT native_file_row_locator FROM ned_unresolved_identity_measurements ORDER BY ALL').fetchall(),[(0,),(1,)])
                self.assertEqual(db.execute('SELECT * FROM ned_repeated_identifiers').fetchone(),('AT 2024aigg',2,2))
                self.assertEqual(db.execute('SELECT count(*) FROM native_ned_lvs').fetchone()[0],5)
            conflict=table.set_column(1,'ra',pa.array([240.,38.,53.,54.,15.]))
            pq.write_table(conflict,path)
            with duckdb.connect() as db:
                db.execute('CREATE VIEW native_ned_lvs AS SELECT * FROM read_parquet('+literal(path)+')')
                with self.assertRaisesRegex(ValueError,'conflicting native directions'):
                    ned_identities(db,path)

    def test_native_messier_membership_types_unknown_errors_and_repeated_metadata(self):
        native=(WORK/'sources/heasarc_messier.tdat.gz').read_bytes()
        table=parse_tdat(native,'heasarc_messier',109)
        numbers={int(s.replace('M','').strip()) for s in table['name'].to_pylist()}
        self.assertEqual(numbers,set(range(1,111))-{102})
        self.assertEqual(str(table['vmag'].type),'float')
        self.assertEqual(str(table['ra'].type),'double')
        self.assertEqual(str(table['class'].type),'int16')
        self.assertNotIn('distance',table.column_names)
        self.assertNotIn('distance_error',table.column_names)
        self.assertIn(b'1781cote',table.schema.metadata[b'native_TDAT_header'])
        self.assertIn(b'1985skca',table.schema.metadata[b'native_TDAT_header'])
        self.assertTrue(any(t!='S' for t in table['object_type'].to_pylist()))
        with self.assertRaisesRegex(ValueError,'inventory'):
            parse_tdat(native,'heasarc_messier',110)
        with self.assertRaisesRegex(ValueError,'Wrong native'):
            parse_tdat(native,'wrong_catalogue',109)

    def test_csv_lexical_ids_empty_tokens_sentinels_and_all_rows_remain_exact(self):
        with tempfile.TemporaryDirectory(dir=WORK,prefix='test-') as directory:
            source=Path(directory)/'source.csv';target=Path(directory)/'source.parquet'
            values=[['9007199254740993','','-','01.000'],['0000004','NULL','?','-0.00']]
            with source.open('w',newline='') as stream:
                writer=csv.writer(stream,delimiter=';');writer.writerow(['ID','a','b','c']);writer.writerows(values)
            job={'columns':['ID','a','b','c'],'rows':2,'delimiter':';'}
            self.assertEqual(convert_csv(source,target,job,lambda:None),2)
            table=pq.read_table(target)
            self.assertEqual(table['ID'].to_pylist(),['9007199254740993','0000004'])
            self.assertEqual(table['a'].to_pylist(),['','NULL'])
            self.assertEqual(table['a'].null_count,0)
            self.assertEqual(table['c'].to_pylist(),['01.000','-0.00'])
            with self.assertRaisesRegex(ValueError,'record inventory'):
                convert_csv(source,Path(directory)/'bad.parquet',{**job,'rows':3},lambda:None)

    def test_fits_units_widths_nulls_quality_and_undefined_logicals(self):
        with tempfile.TemporaryDirectory(dir=WORK,prefix='test-') as directory:
            path=Path(directory)/'native.fits';target=Path(directory)/'native.parquet'
            columns=[fits.Column(name='objname',format='8A',array=['Galaxy A','Galaxy B']),
                fits.Column(name='ra',format='D',unit='deg',array=[1.234567890123,240.]),
                fits.Column(name='dec',format='D',unit='deg',array=[-1.,45.]),
                fits.Column(name='DistMpc',format='E',unit='Mpc',array=np.array([100.,np.nan],dtype='f4')),
                fits.Column(name='z_qual',format='L',array=[False,True])]
            primary=fits.PrimaryHDU();primary.header['VERSION']='test-release'
            fits.HDUList([primary,fits.BinTableHDU.from_columns(columns)]).writeto(path)
            with fits.open(path) as hdus:
                job={'version':'test-release','rows':2,'fields':5,
                     'native_table_header':hdus[1].header.tostring(sep='\n',padding=False)}
                logical_offset=hdus[1]._data_offset+hdus[1].data.dtype.fields['z_qual'][1]
            self.assertEqual(convert_ned(path,target,job,lambda:None),2)
            table=pq.read_table(target)
            self.assertEqual(str(table['DistMpc'].type),'float')
            self.assertEqual(table['DistMpc'][0].as_py(),100.)
            self.assertTrue(np.isnan(table['DistMpc'][1].as_py()))
            self.assertEqual(table['DistMpc'].null_count,0)  # Native NaN stays NaN, no invented mask.
            self.assertEqual(table['z_qual'].to_pylist(),[False,True])
            self.assertEqual(json.loads(table.schema.field('DistMpc').metadata[b'native_unit_json']),'Mpc')
            self.assertEqual(table['ra'][0].as_py(),1.234567890123)
            self.assertNotIn('x_Mpc',table.column_names)
            with path.open('r+b') as stream:
                stream.seek(logical_offset);stream.write(b'\0')
            with self.assertRaisesRegex(ValueError,'undefined native FITS logical'):
                convert_ned(path,Path(directory)/'undefined.parquet',job,lambda:None)


if __name__=='__main__':
    unittest.main()

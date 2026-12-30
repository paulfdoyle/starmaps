"""Bounded native dump parser: no floating-ID casts or invented coordinates."""
import gzip
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from download_bailer_jones import FIELDS,reader,schema,transfer_offset
import download_bailer_jones as bj
from starmaps.starhorse_download import native_equal


class BailerJonesTests(unittest.TestCase):
    def native(self):
        text=','.join(FIELDS)+'\n'
        text+=f'{2**60+17},1000.00001,800.5,1200.75,1100.1,900.0,1300.0,"00033"\n'
        text+=f'{2**60+31},2000,1500,3000,,,,"99"\n'
        return text.encode()

    def test_exact_native_ids_both_posteriors_and_string_flags(self):
        table=reader(io.BytesIO(self.native())).read_all()
        self.assertEqual(table['source_id'].to_pylist(),[2**60+17,2**60+31])
        self.assertEqual(table['flag'].to_pylist(),['00033','99'])
        self.assertEqual(table['r_med_photogeo'].to_pylist(),[1100.1,None])
        self.assertEqual(table['r_med_geo'][0].as_py(),1000.00001)

    def test_both_methods_pc_units_and_unknown_angular_positions(self):
        s=schema()
        self.assertEqual(s.field('r_hi_geo').metadata[b'unit'],b'pc')
        self.assertEqual(s.field('r_lo_photogeo').metadata[b'unit'],b'pc')
        self.assertNotIn('ra',s.names);self.assertNotIn('x',s.names)
        self.assertIn(b'no DR4',s.field('source_id').metadata[b'description'])

    def test_wrong_header_or_rounded_identifier_is_rejected(self):
        for data in [self.native().replace(b'source_id',b'wrong',1),self.native().replace(str(2**60+17).encode(),b'1.152921504606847e18',1)]:
            with self.assertRaises((ValueError,pa.ArrowInvalid)):reader(io.BytesIO(data)).read_all()

    def test_gzip_crc_corruption_cannot_pass_a_complete_stream(self):
        packed=bytearray(gzip.compress(self.native()));packed[-8]^=0xff
        with self.assertRaises((gzip.BadGzipFile,pa.ArrowInvalid,OSError)):
            reader(gzip.GzipFile(fileobj=io.BytesIO(packed))).read_all()

    def test_parquet_preserves_all_native_values_nulls_and_units(self):
        table=reader(io.BytesIO(self.native())).read_all().cast(schema());output=pa.BufferOutputStream()
        pq.write_table(table,output,compression='zstd');actual=pq.read_table(pa.BufferReader(output.getvalue()))
        self.assertTrue(native_equal(table,actual))

    def test_exact_resume_and_ignored_range_restart(self):
        plan={'etag':'"native-version"','bytes':1000}
        response=SimpleNamespace(status_code=206,headers={
            'ETag':plan['etag'],'Content-Length':'600','Content-Range':'bytes 400-999/1000'})
        self.assertEqual(transfer_offset(response,400,plan),400)
        response=SimpleNamespace(status_code=200,headers={'ETag':plan['etag'],'Content-Length':'1000'})
        self.assertEqual(transfer_offset(response,400,plan),0)

    def test_changed_version_wrong_range_and_truncation_are_rejected(self):
        plan={'etag':'"native-version"','bytes':1000}
        original={'ETag':plan['etag'],'Content-Length':'600','Content-Range':'bytes 400-999/1000'}
        for change in [{'ETag':'"changed"'},{'Content-Range':'bytes 0-599/1000'},
                       {'Content-Length':'599'},{'Content-Encoding':'gzip'}]:
            with self.assertRaises(ValueError):
                transfer_offset(SimpleNamespace(status_code=206,headers={**original,**change}),400,plan)

    def test_complete_native_import_seals_only_after_global_identity_check(self):
        for duplicate in [False, True]:
            with self.subTest(duplicate=duplicate), tempfile.TemporaryDirectory() as directory:
                root=Path(directory);work=root/'control';store=root/'external'
                work.mkdir();store.mkdir()
                data=self.native()
                if duplicate:data=data.replace(str(2**60+31).encode(),str(2**60+17).encode())
                packed=gzip.compress(data);(store/'gedr3dist.dump.gz').write_bytes(packed)
                plan={'store':str(store),'bytes':len(packed),'etag':'"fixture"',
                      'expected_rows':2,'documented_photogeometric_rows':1}
                (work/'plan.json').write_text(json.dumps(plan))
                with patch.multiple(bj,WORK=work,ROOT=root,ROWS=2,PROTECTED={}), patch.object(bj,'guard'):
                    if duplicate:
                        with self.assertRaisesRegex(ValueError,'Duplicate native'):bj.run()
                        self.assertFalse((work/'manifest.json').exists())
                        self.assertFalse((work/'catalogues.duckdb').exists())
                    else:
                        bj.run()
                        manifest=json.loads((work/'manifest.json').read_text())
                        self.assertEqual(manifest['unique_native_ids'],2)
                        self.assertEqual(manifest['held_photogeometric_estimates'],1)
                        self.assertTrue(manifest['gzip_crc_checked'])
                        with bj.duckdb.connect(str(work/'catalogues.duckdb'),read_only=True) as db:
                            self.assertEqual(db.execute('SELECT count(*) FROM distance_estimates').fetchone()[0],4)
                            self.assertEqual(db.execute('SELECT max(source_id) FROM catalogue_objects').fetchone()[0],2**60+31)


if __name__=='__main__':unittest.main()

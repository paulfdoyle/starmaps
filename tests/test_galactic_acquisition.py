"""Synthetic transport faults, scientific coverage and database identity checks."""
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from astropy.table import Table
from astropy import units as u

from starmaps import galactic_acquisition as g


class GalacticAcquisitionTests(unittest.TestCase):
    def temp(self):
        return tempfile.TemporaryDirectory(dir=g.ROOT/'datasets')

    def test_external_mount_is_checked_before_any_space_or_directory_operation(self):
        with patch.object(g.os.path,'ismount',return_value=False),patch.object(g.shutil,'disk_usage') as disk:
            with self.assertRaisesRegex(OSError,'External disk absent'):
                g.guard(g.VOLUME/'starmaps/test-do-not-create')
            disk.assert_not_called()

    def test_pending_bytes_preserve_twenty_gib_working_reserve(self):
        with patch.object(g.shutil,'disk_usage',return_value=SimpleNamespace(free=g.RESERVE+1024)):
            g.guard(g.ROOT,1024)
            with self.assertRaises(OSError):g.guard(g.ROOT,1025)

    def test_http_ranges_are_exact_and_ignored_range_is_restarted(self):
        self.assertTrue(g.validate_range(206,'bytes 5-9/10',5,10))
        self.assertFalse(g.validate_range(200,None,5,10))
        for value in ['bytes 0-9/10','bytes 5-8/10','bytes 5-9/11',None]:
            with self.assertRaises(ValueError):g.validate_range(206,value,5,10)

    def test_s3_checksum_detects_tampering_and_verifies_multipart_bytes(self):
        with self.temp() as directory:
            path=Path(directory)/'data';data=b'x'*(16*2**20)+b'last';path.write_bytes(data)
            digest=hashlib.md5(data,usedforsecurity=False).hexdigest()
            self.assertEqual(g.checksum(path,'"'+digest+'"'),'S3 single-part MD5')
            chunks=[data[:16*2**20],data[16*2**20:]]
            tag=hashlib.md5(b''.join(hashlib.md5(x,usedforsecurity=False).digest() for x in chunks),usedforsecurity=False).hexdigest()+'-2'
            self.assertIn('multipart',g.checksum(path,tag))
            path.write_bytes(data[:-1]+b'!')
            with self.assertRaises(ValueError):g.checksum(path,tag)

    def test_download_restarts_if_server_ignores_range_and_never_appends_full_body(self):
        class Response:
            def __init__(self,data,tag):self.data=data;self.headers={'ETag':tag,'Content-Length':str(len(data))};self.status_code=200
            def __enter__(self):return self
            def __exit__(self,*args):return False
            def raise_for_status(self):pass
            def iter_content(self,*args):yield self.data
        data=b'complete scientific bytes';tag='"'+hashlib.md5(data,usedforsecurity=False).hexdigest()+'"'
        with self.temp() as directory:
            path=Path(directory)/'source';path.with_name('source.part').write_bytes(data[:3])
            job={'url':'https://example.invalid/synthetic','bytes':len(data),'etag':tag}
            session=SimpleNamespace(get=lambda *args,**kwargs:Response(data,tag))
            with patch.object(g,'guard'):
                g.download(job,path,lambda size:None,lambda:False,session)
            self.assertEqual(path.read_bytes(),data)
            self.assertEqual(json.loads(path.with_name('source.http.json').read_text())['sha256'],hashlib.sha256(data).hexdigest())

    def test_wrong_version_or_truncated_body_never_promotes_raw_file(self):
        class Response:
            status_code=200
            def __init__(self,tag):self.headers={'ETag':tag,'Content-Length':'10'}
            def __enter__(self):return self
            def __exit__(self,*args):return False
            def raise_for_status(self):pass
            def iter_content(self,*args):yield b'bad'
        for tag in ['changed','pinned']:
            with self.subTest(tag=tag),self.temp() as directory:
                path=Path(directory)/'source';job={'url':'https://example.invalid/data','etag':'pinned','bytes':10}
                session=SimpleNamespace(get=lambda *args,**kwargs:Response(tag))
                with patch.object(g,'guard'),self.assertRaises((ValueError,OSError)):g.download(job,path,lambda n:None,lambda:False,session)
                self.assertFalse(path.exists())

    def test_partial_download_resumes_across_bounded_ranges_with_exact_complete_bytes(self):
        data=b'prefix'+b'v'*(16*2**20)+b'final'
        tag='"'+hashlib.md5(data,usedforsecurity=False).hexdigest()+'"'
        calls=[]
        class Response:
            status_code=206
            def __init__(self,start,end):
                self.data=data[start:end+1]
                self.headers={'ETag':tag,'Content-Length':str(len(self.data)),
                              'Content-Range':f'bytes {start}-{end}/{len(data)}'}
            def __enter__(self):return self
            def __exit__(self,*args):return False
            def raise_for_status(self):pass
            def iter_content(self,*args):
                for start in range(0,len(self.data),2**20):yield self.data[start:start+2**20]
        def get(url,headers,**kwargs):
            calls.append(headers)
            start,end=map(int,headers['Range'][6:].split('-'));return Response(start,end)
        with self.temp() as directory:
            path=Path(directory)/'source';path.with_name('source.part').write_bytes(data[:6]);received=[]
            with patch.object(g,'guard'):
                g.download({'url':'https://example.invalid/synthetic','bytes':len(data),'etag':tag},
                           path,received.append,lambda:False,SimpleNamespace(get=get))
            self.assertEqual(path.read_bytes(),data)
            self.assertEqual(len(calls),2)
            self.assertEqual(sum(received),len(data)-6)
            self.assertTrue(all(c['If-Match']==tag for c in calls))

    def test_fits_roundtrip_keeps_native_columns_units_nulls_and_large_identifiers(self):
        with self.temp() as directory:
            root=Path(directory);path=root/'native.fits';target=root/'native.parquet'
            original=Table({'target':['test-a','test-b'],'DR3_source_id':np.array([2**60+17,2**60+31],dtype=np.int64),
                            'dist16':[1.,2.],'dist50':[1.2,np.nan],'dist84':[1.5,2.4]})
            original['dist50'].unit=u.kpc;original.write(path)
            with patch.object(g,'guard'):
                count,identity=g.convert_fits(path,target,{'catalogue_id':'synthetic','doi':'test','url':'test','etag':'test'})
            actual=pq.read_table(target)
            self.assertEqual((count,identity),(2,'target'))
            self.assertEqual(actual['DR3_source_id'].to_pylist(),[2**60+17,2**60+31])
            self.assertTrue(np.isnan(actual['dist50'].to_numpy()[1]))
            self.assertEqual(actual.schema.field('dist50').metadata[b'native_unit_json'],b'"kpc"')
            self.assertEqual(actual.schema.field('dist16').metadata[b'native_unit_json'],b'null')
            self.assertIn(b'native_fits_header',actual.schema.metadata)

    def test_coverage_counts_measured_positions_and_keeps_unknown_rows_in_storage(self):
        with self.temp() as directory:
            path=Path(directory)/'sky.parquet'
            table=pa.table({'GLON':[0.,180.,90.,45.],'GLAT':[0.,0.,30.,0.],
                            'dist16':[.09,19.,1.,None],'dist50':[.1,20.,2.,None],'dist84':[.11,21.,3.,None]})
            pq.write_table(table,path);before=path.read_bytes();c=g.coverage(path,'spectro2023')
            self.assertEqual(c['position_rows'],3);self.assertEqual(c['held_position_rows'],1)
            self.assertEqual(int(np.array(c['grid_192_by_9']).sum()),3)
            self.assertEqual(sum(c['GC_radius_bands']),3)
            self.assertEqual(c['ordered_native_interval_rows'],3)
            self.assertEqual(path.read_bytes(),before)

    def test_bad_native_galactic_xyz_is_not_silently_rendered(self):
        with self.temp() as directory:
            path=Path(directory)/'bad.parquet'
            pq.write_table(pa.table({'glon':[0.],'glat':[0.],'dist16':[1.],'dist50':[2.],'dist84':[3.],
                                    'xgal':[999.],'ygal':[0.],'zgal':[0.]}),path)
            with self.assertRaisesRegex(ValueError,'Galactic coordinates'):g.coverage(path,'starhorse2021')

    def test_database_separates_unique_catalogue_objects_from_repeated_measurements(self):
        with self.temp() as directory:
            root=Path(directory);proofs=[]
            for cat in ['synthetic-a','synthetic-b']:
                path=root/(cat+'.parquet');pq.write_table(pa.table({'id':[str(2**60+17)]*2,'dist16':[1.,1.1],'dist50':[2.,2.1],'dist84':[3.,3.1]}),path)
                proofs.append({'catalogue_id':cat,'key':cat,'path':str(path),'rows':2,'sha256':g.file_sha256(path),
                               'status':'verified','identity_column':'id'})
            with patch.object(g,'guard'):g.publish_database(root,proofs)
            with duckdb.connect(str(root/'catalogues.duckdb'),read_only=True) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM catalogue_objects').fetchone()[0],2)
                self.assertEqual(db.execute('SELECT count(*) FROM distance_measurements').fetchone()[0],4)
                self.assertEqual(db.execute('SELECT count(DISTINCT source_id) FROM catalogue_objects').fetchone()[0],1)
                self.assertEqual(db.execute('SELECT count(*) FROM products').fetchone()[0],2)


if __name__=='__main__':unittest.main()

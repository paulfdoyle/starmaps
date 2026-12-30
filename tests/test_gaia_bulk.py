"""Bulk transfer recovery, completeness, native metadata and immutable publication."""
import copy
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import numpy as np
import pyarrow.parquet as pq
from astropy.io.votable import from_table, writeto
from astropy.io.votable.tree import Param
from astropy.table import Table

from starmaps import gaia_bulk as b, gaia_structure as g
from starmaps.gaia_bulk_transport import BulkStore, CDN, md5_file, region_bounds
from starmaps.hipparcos_download import file_sha256
from test_gaia_structure import FakeSpatialTap


def parquet(table, path):
    vot=from_table(table[:0]);vot.resources[0].params.append(Param(vot,name='RELEASE',datatype='char',arraysize='*',value='Gaia DR4'))
    stream=io.BytesIO();writeto(vot,stream)
    arrow=b.native_arrow(table,{}).replace_schema_metadata({b.VOP:stream.getvalue()})
    pq.write_table(arrow,path);return arrow


class LocalStore:
    def __init__(self, root):
        self.root=root/'bulk';self.work=root/'work';self.root.mkdir();self.work.mkdir()
        self.metrics={'wire_bytes':0,'requests':0};self.calls=0
    def guard(self,pending=0):return {'reserve_bytes':0,'retained_bytes':0,'free_bytes':2**40}
    def phase(self,phase):pass
    def tick(self,**kwargs):pass
    def begin_cell(self,cell,entries):pass
    def consumed(self,path):pass
    def download(self,entry):
        self.calls+=1;self.metrics['wire_bytes']+=entry['bytes'];self.metrics['requests']+=1
        path=self.root/entry['product'];return path,{'entry':entry,'filename':path.name,'sha256':file_sha256(path),'md5':md5_file(path)}


def science_fixture(root, fault=None):
    store=LocalStore(root);tap=FakeSpatialTap();main=tap.table
    distance={int(r['source_id']):float(r['distance_gspphot']) for r in main}
    ap=Table({'source_id':np.array(list(distance),dtype=np.int64),
        'distance_gspphot':list(distance.values()),'distance_gspphot_lower':[d*.8 for d in distance.values()],
        'distance_gspphot_upper':[d*1.2 for d in distance.values()], 'libname_gspphot':['MARCS']*6,
        'logposterior_gspphot':[-10.]*6,'logpost_spread_gspphot':[1.]*6,'mcmcaccept_gspphot':[.5]*6})
    for name in g.AP_FIELDS[1:4]:ap[name].unit='pc'
    if fault=='unit':ap['distance_gspphot_lower'].unit='kpc'
    if fault=='missing_ap':ap=ap[1:]
    if fault=='duplicate':main['source_id'][1]=main['source_id'][0]
    parquet(main,store.root/'source');parquet(ap,store.root/'ap')
    manifests={}
    (store.root/'manifests').mkdir()
    for product in ('source','ap'):
        path=store.root/product
        folder='GaiaSource' if product=='source' else 'Astrophysical_parameters/ApXp'
        relative='./data/region=000/sector_001/file.parquet'
        manifests[product]=[{'product':product,'path':'./data/region=000/sector_001/file.parquet','region':'000',
            'url':CDN+folder+'/'+relative.removeprefix('./'),'bytes':path.stat().st_size,'md5':md5_file(path)}]
        (store.root/'manifests'/(product+'-_data_file_sizes.txt')).write_text(relative+'\t'+str(path.stat().st_size)+'\n')
        (store.root/'manifests'/(product+'-_MD5SUM.txt')).write_text(md5_file(path)+'  '+relative+'\n')
    return store,manifests


class BulkScienceTests(unittest.TestCase):
    def test_complete_cell_counts_prefixes_units_uncertainties_and_resume(self):
        with tempfile.TemporaryDirectory() as d:
            store,manifests=science_fixture(Path(d));info=b.sample_cell(store,manifests,0,quota=2,progress=lambda *a,**k:None)
            self.assertEqual(info['population_by_shell'],[0]*5+[3,3,0,0]);self.assertEqual(store.calls,2)
            again=b.sample_cell(store,manifests,0,quota=2);self.assertEqual(again,info);self.assertEqual(store.calls,2)
            source=pq.ParquetFile(store.root/'cells/000/source.parquet').read();ap=pq.ParquetFile(store.root/'cells/000/ap.parquet').read()
            table,metadata=b.native_table(source,g.FIELDS);intervals,_=b.native_table(ap,g.AP_FIELDS)
            self.assertEqual(list(table['random_index']),[0,1,3,4]);self.assertGreater(int(table['source_id'][0]),2**53)
            self.assertTrue(table['parallax'].mask[0]);self.assertEqual(float(table['parallax'][1]),-1.)
            self.assertEqual(str(intervals['distance_gspphot_lower'].unit),'pc');g.validate_ap(intervals,table)
            path=store.root/'cells/000/source.parquet';path.write_bytes(path.read_bytes()+b'changed')
            with self.assertRaisesRegex(ValueError,'Changed bulk cell'):b.sample_cell(store,manifests,0,quota=2)

    def test_bad_units_missing_ap_and_duplicate_native_ids_stop(self):
        for fault,error in [('unit','Wrong native AP'),('missing_ap','Incomplete bulk uncertainty'),('duplicate','Duplicate, unordered')]:
            with self.subTest(fault=fault),tempfile.TemporaryDirectory() as d:
                store,manifests=science_fixture(Path(d),fault)
                with self.assertRaisesRegex(ValueError,error):b.sample_cell(store,manifests,0,quota=2,progress=lambda *a,**k:None)
                self.assertFalse((store.work/'state.json').exists())

    def test_publication_keeps_old_versions_and_prioritises_unvisited_pairs(self):
        with tempfile.TemporaryDirectory() as d:
            store,manifests=science_fixture(Path(d));info=b.sample_cell(store,manifests,0,quota=2,progress=lambda *a,**k:None)
            state={'partitions':[],'partition_history':[],'quota_per_stratum':2,'coverage_quota':1,'strata_count':1728}
            b.commit_cell(store,state,info,target=1);self.assertEqual(state['completed_rows'],2);self.assertEqual(len(state['partitions']),9)
            old=copy.deepcopy(state['partitions']);hashes={f:v['sha256'] for p in old for f,v in p['files'].items()}
            b.commit_cell(store,state,info,target=2,missing_only=True);self.assertEqual(state['completed_rows'],2)
            result=b.commit_cell(store,state,info,target=2);self.assertEqual(state['completed_rows'],4)
            self.assertEqual(result['tap_comparison']['records'],2);self.assertEqual(result['tap_comparison']['uncertainty_records'],2)
            self.assertTrue(all(file_sha256(store.work/f)==sha for f,sha in hashes.items()))
            _,ids=g.verify_committed(store.work,state);self.assertEqual(len(ids),4)
            self.assertTrue(all(p['data_prefix']==p['id']+f'-q{p["sample_quota"]:04d}' for p in state['partitions']))
            # A real measurement discrepancy, unlike missing-string encoding,
            # must never be treated as a successful provider comparison.
            source=pq.ParquetFile(store.root/'cells/000/source.parquet').read();rows=source.to_pydict();rows['ra'][0]+=1
            altered=b.pa.Table.from_pydict(rows,schema=source.schema)
            with self.assertRaisesRegex(ValueError,'native value disagreement'):b.compare_existing(store.work,state,info,altered)

    def test_region_encoding_covers_level_two_cells_without_losing_sky_faces(self):
        spans=sorted(region_bounds(b.cell_name(c)) for c in range(192))
        self.assertEqual(spans[0][0],0);self.assertEqual(spans[-1][1],12*2**59)
        self.assertTrue(all(a[1]==z[0] for a,z in zip(spans,spans[1:])))
        for bad in ['../000','C00','034','00']:
            with self.assertRaises(ValueError):region_bounds(bad)

    def test_uncommitted_tap_output_is_archived_without_changing_committed_versions(self):
        with tempfile.TemporaryDirectory() as d:
            store,manifests=science_fixture(Path(d));info=b.sample_cell(store,manifests,0,quota=2,progress=lambda *a,**k:None)
            name='cell-00-shell-05-q0001-measurements.parquet'
            table=pq.ParquetFile(store.root/'cells/000/source.parquet').read().slice(0,1)
            pq.write_table(table,store.work/name);old_hash=file_sha256(store.work/name)
            state={'partitions':[],'partition_history':[],'quota_per_stratum':2,'coverage_quota':1,'strata_count':1728}
            b.commit_cell(store,state,info,target=1)
            archived=list(store.work.glob('bulk-retained-uncommitted-*-'+name));self.assertEqual(len(archived),1)
            self.assertEqual(file_sha256(archived[0]),old_hash);self.assertNotEqual(file_sha256(store.work/name),old_hash)
            g.verify_committed(store.work,state)


class Response(io.BytesIO):
    def __init__(self,data,url,status=200,headers=None):
        super().__init__(data);self.url=url;self.status=status;self.headers=headers or {'Content-Length':str(len(data))}
    def geturl(self):return self.url


class BulkTransportTests(unittest.TestCase):
    def setUp(self):
        # Transport fixtures must not depend on the host still having the old
        # 100 GiB default reserve free. Individual floor tests override this.
        disk = patch('starmaps.gaia_bulk_transport.shutil.disk_usage',
                     return_value=SimpleNamespace(free=2**40))
        disk.start()
        self.addCleanup(disk.stop)

    def test_single_hot_product_uses_its_own_complete_sky_inventory(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]/'datasets') as d:
            root = Path(d)
            store = BulkStore(root/'bulk', work=root/'work', output=root/'out',
                              products={'hot':'Astrophysical_parameters/ApHot'})
            def metadata(product, name):
                self.assertEqual(product, 'hot')
                path = root/name
                entries = [f'./data/region={b.cell_name(c)}/file.parquet' for c in range(192)]
                path.write_text('\n'.join(f'{p} 10' if 'sizes' in name else '0'*32+'  '+p for p in entries))
                return path
            with patch.object(store, 'metadata', side_effect=metadata):
                result = store.manifests()
            self.assertEqual(len(result['hot']), 192)
            self.assertTrue(result['hot'][0]['url'].startswith(CDN+'Astrophysical_parameters/ApHot/'))

    def test_transfer_reserves_once_and_checks_live_free_space_for_every_block(self):
        from starmaps import gaia_bulk_transport as transport
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);payload=b'x'*(12*1024**2);url=CDN+'file.parquet'
            with patch.object(transport,'disk_guard',wraps=transport.disk_guard) as full:
                store=BulkStore(root/'bulk',work=root/'work',output=root/'out',transfer_limit=None,
                    opener=lambda request,timeout:Response(payload,url))
                scans=full.call_count
                entry={'url':url,'bytes':len(payload),'md5':hashlib.md5(payload,usedforsecurity=False).hexdigest()}
                with patch.object(transport.shutil,'disk_usage',wraps=transport.shutil.disk_usage) as live:
                    path,_=store.download(entry)
                self.assertEqual(full.call_count-scans,1, 'Full directory scan belongs at request reservation, not every block')
                self.assertGreaterEqual(live.call_count,6, 'Free space must still be checked for each of three blocks')
                self.assertEqual(path.stat().st_size,len(payload))
                self.assertIsNone(store._transfer_remaining)

    def test_transfer_accounting_conservatively_enforces_cap_and_disk_floor(self):
        from starmaps import gaia_bulk_transport as transport
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);store=BulkStore(root/'bulk',work=root/'work',output=root/'out',transfer_limit=None)
            store._transfer_remaining=20;store._retained_upper=100
            store.max_bytes=2*1024**2+108;store.reserve=10*1024**3
            with patch.object(transport.shutil,'disk_usage',return_value=SimpleNamespace(free=20*1024**3)):
                store._record(4);self.assertEqual(store._retained_upper,104)
                store._record(4);self.assertEqual(store._retained_upper,108)
                with self.assertRaisesRegex(OSError,'byte cap'):store._record(1)
            store.max_bytes=2**40
            with patch.object(transport.shutil,'disk_usage',return_value=SimpleNamespace(free=store.reserve+2*1024**2+3)):
                with self.assertRaisesRegex(OSError,'free-space reserve'):store._record(4)
            self.assertEqual(store._retained_upper,108)
            with self.assertRaisesRegex(ValueError,'Oversized bulk'):store._record(100)
            store._transfer_remaining=None
            snapshot=store.guard();self.assertEqual(store._retained_upper,snapshot['retained_bytes'])

    def test_unlimited_transfer_keeps_existing_counter_and_tracks_remaining_plan(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);url=CDN+'file.parquet';payload=b'data'
            store=BulkStore(root/'bulk',work=root/'work',output=root/'out',transfer_limit=None,
                opener=lambda request,timeout:Response(payload,url))
            entry={'product':'source','url':url,'bytes':4,'md5':hashlib.md5(payload,usedforsecurity=False).hexdigest()}
            store.begin_plan([entry]);self.assertEqual(store.metrics['plan_transfer_remaining_bytes'],4)
            store.download(entry);self.assertEqual(store.metrics['wire_bytes'],4)
            self.assertIsNone(store.metrics['transfer_limit_bytes']);self.assertEqual(store.metrics['plan_transfer_remaining_bytes'],0)
            again=BulkStore(root/'bulk',work=root/'work',output=root/'out',transfer_limit=None)
            self.assertEqual(again.metrics['wire_bytes'],4);self.assertIsNone(again.metrics['transfer_limit_bytes'])

    def test_telemetry_is_throttled_averages_idle_time_and_resets_rate_on_resume(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);clock=[0.]
            store=BulkStore(root/'bulk',work=root/'work',output=root/'out',transfer_limit=4096,
                monotonic=lambda:clock[0],wall_time=lambda:10000+clock[0])
            store._record(400);clock[0]=.5;store.tick()
            self.assertEqual(json.loads(store.cap_path.read_text())['wire_bytes'],0)
            clock[0]=1;store.tick();self.assertIsNone(json.loads(store.cap_path.read_text())['recent_bytes_per_second'])
            clock[0]=2;store.tick();saved=json.loads(store.cap_path.read_text())
            self.assertEqual(saved['wire_bytes'],400);self.assertEqual(saved['recent_bytes_per_second'],200)
            clock[0]=40;store.phase('processing');self.assertEqual(json.loads(store.cap_path.read_text())['recent_bytes_per_second'],0)
            again=BulkStore(root/'bulk',work=root/'work',output=root/'out',transfer_limit=4096,
                monotonic=lambda:clock[0],wall_time=lambda:10000+clock[0])
            self.assertEqual(again.metrics['wire_bytes'],400);self.assertIsNone(again.metrics['recent_bytes_per_second'])
            self.assertEqual(again.metrics['transfer_limit_bytes'],4096)

    def test_cell_remaining_bytes_exclude_processed_cached_and_partial_content(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);store=BulkStore(root/'bulk',work=root/'work',output=root/'out')
            (store.root/'spool').mkdir();(store.root/'cache').mkdir()
            entries=[{'url':CDN+str(n),'bytes':size} for n,size in enumerate([100,200,300])]
            tokens=[hashlib.sha256(e['url'].encode()).hexdigest()[:24] for e in entries]
            (store.root/'spool'/(tokens[0]+'.json')).write_text('{}')
            (store.root/'cache'/(tokens[1]+'.parquet')).write_bytes(b'x'*200)
            (store.root/'cache'/(tokens[2]+'.parquet.part')).write_bytes(b'x'*75)
            store.begin_cell(17,entries);saved=json.loads(store.cap_path.read_text())
            self.assertEqual(saved['cell'],17);self.assertEqual(saved['cell_transfer_total_bytes'],600)
            self.assertEqual(saved['cell_transfer_remaining_bytes'],225)

    def test_interrupted_transfer_resumes_exact_bytes_and_does_not_redownload_verified_file(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);data=b'a'*(4*1024**2)+b'last';url=CDN+'GaiaSource/data/region=000/file.parquet';requests=[]
            class Interrupted(Response):
                def read(self,n=-1):
                    if self.tell():raise ConnectionError('injected lost connection')
                    return super().read(n)
            def open_request(request,timeout):
                requests.append(request);offset=request.get_header('Range')
                if len(requests)==1:return Interrupted(data,url)
                self.assertEqual(offset,'bytes=4194304-')
                return Response(data[4194304:],url,206,{'Content-Length':'4','Content-Range':f'bytes 4194304-{len(data)-1}/{len(data)}'})
            store=BulkStore(root/'bulk',work=root/'work',output=root/'out',opener=open_request,sleep=lambda _:None)
            entry={'product':'source','path':'file.parquet','region':'000','url':url,'bytes':len(data),'md5':hashlib.md5(data,usedforsecurity=False).hexdigest()}
            path,receipt=store.download(entry);self.assertEqual(path.read_bytes(),data);self.assertEqual(len(requests),2)
            store.download(entry);self.assertEqual(len(requests),2)
            self.assertEqual(receipt['sha256'],file_sha256(path))

    def test_complete_partial_is_verified_without_an_unsatisfiable_range(self):
        for corrupt in (False, True):
            with self.subTest(corrupt=corrupt), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                data = b'complete scientific file'
                url = CDN+'file.parquet'
                def opener(request, timeout):
                    self.fail('A complete partial must not make an HTTP request')
                store = BulkStore(root/'bulk', work=root/'work', output=root/'out', opener=opener)
                token = hashlib.sha256(url.encode()).hexdigest()[:24]
                cache = store.root/'cache'
                cache.mkdir(exist_ok=True)
                partial = cache/(token+'.parquet.part')
                partial.write_bytes(b'x'*len(data) if corrupt else data)
                entry = {'url':url, 'bytes':len(data), 'md5':hashlib.md5(data, usedforsecurity=False).hexdigest()}
                if corrupt:
                    with self.assertRaisesRegex(ValueError, 'checksum'):
                        store.download(entry)
                    self.assertTrue(partial.exists())
                    self.assertFalse((cache/(token+'.parquet')).exists())
                else:
                    path, receipt = store.download(entry)
                    self.assertEqual(path.read_bytes(), data)
                    self.assertEqual(receipt['sha256'], file_sha256(path))
                    self.assertEqual(store.metrics['requests'], 0)
                    self.assertFalse(partial.exists())

    def test_corrupt_content_transfer_cap_and_disk_floor_block_promotion(self):
        for fault in ('checksum','cap','disk'):
            with self.subTest(fault=fault),tempfile.TemporaryDirectory() as d:
                root=Path(d);url=CDN+'file.parquet';calls=[]
                def opener(request,timeout):calls.append(request);return Response(b'bad',url)
                store=BulkStore(root/'bulk',work=root/'work',output=root/'out',opener=opener,transfer_limit=2 if fault=='cap' else 1024)
                entry={'url':url,'bytes':3,'md5':'0'*32}
                if fault=='disk':
                    with patch.object(store,'guard',side_effect=OSError('reserve reached')):
                        with self.assertRaisesRegex(OSError,'reserve'):store.download(entry)
                else:
                    with self.assertRaisesRegex(ValueError,'checksum|transfer limit'):store.download(entry)
                self.assertFalse(list((root/'bulk/cache').glob('*.parquet')))
                if fault!='checksum':self.assertEqual(len(calls),0)

    def test_manifest_pairing_and_sky_partition_completeness(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);store=BulkStore(root/'bulk',work=root/'work',output=root/'out')
            def metadata(product,name):
                path=root/(product+name)
                cells=range(192) if product=='source' else range(191)
                entries=[f'./data/region={b.cell_name(c)}/file.parquet' for c in cells]
                path.write_text('\n'.join(f'{p} 10' if 'sizes' in name else '0'*32+'  '+p for p in entries));return path
            with patch.object(store,'metadata',side_effect=metadata):
                with self.assertRaisesRegex(ValueError,'region inventories differ'):store.manifests()


if __name__=='__main__':unittest.main()

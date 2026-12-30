"""Rust import of a verified partial acquisition, including holds and corrupt inputs."""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pyarrow.parquet as pq
import pyarrow.ipc as ipc
from astropy.table import MaskedColumn
from starmaps import gaia_structure as s
from starmaps.gaia_download import read_result
from starmaps.hipparcos_download import file_sha256
from test_gaia_structure import FakeSpatialTap
from test_gaia_download import write_votable

ROOT=Path(__file__).resolve().parents[1]


class HoldsTap(FakeSpatialTap):
    def __init__(self,holds=True):
        super().__init__()
        self.holds=holds
        self.table['source_id'][3:]=np.asarray(self.table['source_id'][3:])+2**55
        self.table['phot_g_mean_mag'][3:]=18.

    def sync(self,q,path,**kwargs):
        info=super().sync(q,path,**kwargs)
        if self.holds and 'FROM gaiadr4.ap_xp' in q:
            table,_=read_result(path)
            table['distance_gspphot_lower']=MaskedColumn(table['distance_gspphot_lower'],mask=[True]+[False]*(len(table)-1),unit='pc')
            write_votable(table,path)
            info['sha256']=file_sha256(path);info['bytes']=Path(path).stat().st_size
        return info


def fixture(work,output,holds=True):
    parts=[dict(id=f'cell-{i:02d}-shell-{5+i:02d}',cell=i,healpix_nested_level=2,
        source_id_lo=i*2**55,source_id_hi=(i+1)*2**55,
        distance_lo_pc=10000 if i==0 else 16000,distance_hi_pc=16000 if i==0 else 25000) for i in range(2)]
    with patch.object(s,'strata',lambda:iter(parts)):
        s.acquire(2,work=work,output=output,reserve=0,client=HoldsTap(holds),progress=lambda *a,**k:None)
    path=work/'state.json';state=json.loads(path.read_text())
    state.update(phase='downloading',strata_count=1728,maximum_rows=3456)
    path.write_text(json.dumps(state));return state


@unittest.skipUnless(shutil.which('cargo'),'Rust toolchain required')
class StructureImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run(['cargo','build','--offline','--locked','-q','-p','starmaps-catalog','-p','starmaps-app'],cwd=ROOT,check=True)
        cls.binary=ROOT/'target/debug/starmaps-catalog'

    def run_import(self,work,out,success=True):
        result=subprocess.run([str(self.binary),'import-structure','--input',str(work),'--output',str(out)],cwd=ROOT,capture_output=True,text=True)
        if success:
            self.assertEqual(result.returncode,0,result.stderr);return Path(json.loads(result.stdout)['cache'])
        self.assertNotEqual(result.returncode,0);return result.stderr

    def test_bulk_complete_cell_proofs_import_and_reject_wrong_counts_files_and_prefixes(self):
        from test_gaia_bulk import science_fixture
        from starmaps import gaia_bulk as bulk
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);store,manifests=science_fixture(root)
            state=fixture(store.work,root/'raw',holds=False)
            info=bulk.sample_cell(store,manifests,0,quota=2,progress=lambda *a,**k:None)
            bulk.commit_cell(store,state,info,target=2)
            cache=self.run_import(store.work,root/'cache')
            with ipc.open_file(cache/'stars.arrow') as reader:self.assertEqual(reader.read_all().num_rows,6)
            original=copy.deepcopy(state)
            receipt_name=next(f for p in state['partitions'] for f in p['files'] if f.startswith('bulk-cell-') and f.endswith('.json'))
            path=store.work/receipt_name;receipt=path.read_bytes()
            for fault in ('cell','files','counts'):
                current=copy.deepcopy(original);proof=json.loads(receipt)
                if fault=='cell':proof['cell']=1
                elif fault=='files':proof['native_files']['source']=[]
                else:proof['population_by_shell'][5]+=1
                path.write_text(json.dumps(proof))
                for p in current['partitions']:
                    if receipt_name in p['files']:p['files'][receipt_name]={'bytes':path.stat().st_size,'sha256':file_sha256(path)}
                (store.work/'state.json').write_text(json.dumps(current))
                self.assertIn('ulk',self.run_import(store.work,root/'bad',False))
            path.write_bytes(receipt)
            current=copy.deepcopy(original)
            name=receipt_name.removesuffix('.json')+'-candidates.parquet';candidate=store.work/name
            table=pq.read_table(candidate);rows=table.to_pydict();rows['random_index']=[r+1 for r in rows['random_index']]
            import pyarrow as pa
            pq.write_table(pa.Table.from_pydict(rows,schema=table.schema),candidate)
            for p in current['partitions']:
                if name in p['files']:p['files'][name]={'bytes':candidate.stat().st_size,'sha256':file_sha256(candidate)}
            (store.work/'state.json').write_text(json.dumps(current))
            self.assertIn('bulk random-rank prefix',self.run_import(store.work,root/'bad-prefix',False))

    def test_larger_target_preserves_unprefixed_legacy_versions_without_relaxing_counts(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);work=root/'work';state=fixture(work,root/'raw',holds=False)
            original=copy.deepcopy(state['partitions'])
            state.update(quota_per_stratum=4096,legacy_quota_per_stratum=2,coverage_quota=256,pass_quotas=[256,1024,4096])
            (work/'state.json').write_text(json.dumps(state))
            cache=self.run_import(work,root/'cache');manifest=json.loads((cache/'manifest.json').read_text())
            self.assertEqual(manifest['summary']['rows'],4)
            self.assertEqual(manifest['completed_partitions'],original)
            state.pop('legacy_quota_per_stratum');(work/'state.json').write_text(json.dumps(state))
            self.assertIn('Incomplete',self.run_import(work,root/'bad',False))

    def test_progressive_mixed_quotas_native_lineage_and_refresh(self):
        parts=[dict(id=f'cell-{i:02d}-shell-{5+i:02d}',cell=i,healpix_nested_level=2,
            source_id_lo=i*2**55,source_id_hi=(i+1)*2**55,
            distance_lo_pc=10000 if i==0 else 16000,distance_hi_pc=16000 if i==0 else 25000) for i in range(2)]
        with tempfile.TemporaryDirectory() as d, patch.object(s,'strata',lambda:iter(parts)):
            root=Path(d); work=root/'work'
            s.acquire(2,coverage_quota=1,work=work,output=root/'raw',reserve=0,
                      client=HoldsTap(False),progress=lambda *a,**k:None)
            path=work/'state.json';full=json.loads(path.read_text())
            full.update(strata_count=1728,maximum_rows=3456)
            mixed=copy.deepcopy(full)
            mixed['partitions'][1]=next(p for p in mixed['partition_history'] if p['id']==mixed['partitions'][1]['id'])
            mixed.update(completed_rows=3,completed_strata=2)
            path.write_text(json.dumps(mixed))
            first=self.run_import(work,root/'cache');manifest=json.loads((first/'manifest.json').read_text())
            self.assertEqual(manifest['sampling_progress'],dict(coverage_quota=1,final_quota=2,
                coverage_complete_strata=2,detail_complete_strata=1))
            with ipc.open_file(first/'stars.arrow') as reader:table=reader.read_all()
            self.assertEqual(table['population_weight'].to_pylist(),[1.5,1.5,3.])
            self.assertEqual(table['sample_rows'].to_pylist(),[2,2,1])
            for p in mixed['partitions']:
                for name, info in p['files'].items():
                    self.assertEqual(file_sha256(first/'native'/name),info['sha256'])
            wrong=copy.deepcopy(mixed);wrong['partitions'][0]['sample_quota']=1
            path.write_text(json.dumps(wrong))
            self.assertIn('prefix',self.run_import(work,root/'wrong-quota',False))
            path.write_text(json.dumps(full))
            second=self.run_import(work,root/'cache')
            self.assertNotEqual(first,second)
            self.assertEqual(json.loads((first/'manifest.json').read_text()),manifest)
            self.assertEqual(json.loads((second/'manifest.json').read_text())['sampling_progress']['detail_complete_strata'],2)

    def test_live_preview_matches_saved_snapshot_without_creating_disk_copies(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); work=root/'work';state=fixture(work,root/'raw')
            cache=self.run_import(work,root/'cache')
            def inventory():
                return {str(p.relative_to(root)):file_sha256(p) for p in root.rglob('*') if p.is_file() and p.suffix!='.jsonaudit'}
            before=inventory()
            binary=ROOT/'target/debug/starmaps-app';live=root/'live.jsonaudit';saved=root/'saved.jsonaudit'
            common=[str(binary),'--catalogue','galaxy-preview','--no-nearby-core','--structure-work-dir',str(work),'--radius','30000']
            subprocess.run([*common,'--audit',str(live)],check=True,cwd=ROOT,capture_output=True)
            subprocess.run([*common,'--galaxy-cache',str(cache),'--audit',str(saved)],check=True,cwd=ROOT,capture_output=True)
            a,b=json.loads(live.read_text()),json.loads(saved.read_text())
            self.assertIsNone(a['cache'])
            for name in ['galaxy','sampling_progress','colour_histogram','model_points','requested_scene']:
                self.assertEqual(a[name],b[name])
            self.assertEqual(a['download_progress']['rows'],4)
            self.assertEqual(len(a['download_progress']['strata']),2)
            self.assertEqual(inventory(),before)
            # Uncommitted files never trigger progress or contribute stars.
            (work/'incomplete.parquet.part').write_bytes(b'partial')
            subprocess.run([*common,'--audit',str(live)],check=True,cwd=ROOT,capture_output=True)
            self.assertEqual(json.loads(live.read_text())['download_progress']['fingerprint'],a['download_progress']['fingerprint'])
            p=state['partitions'][0];native=work/(p['id']+'-ap.parquet');native.write_bytes(b'corrupt')
            bad=subprocess.run([*common,'--audit',str(live)],cwd=ROOT,capture_output=True,text=True)
            self.assertNotEqual(bad.returncode,0)
            self.assertIn('checksum',bad.stderr)

    def test_partial_snapshot_preserves_intervals_weights_and_holds(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);work=root/'work';state=fixture(work,root/'raw')
            initial=copy.deepcopy(state);initial['partitions']=initial['partitions'][:1]
            initial.update(completed_rows=2,completed_strata=1)
            (work/'state.json').write_text(json.dumps(initial))
            earlier=self.run_import(work,root/'cache');earlier_hash=file_sha256(earlier/'manifest.json')
            (work/'state.json').write_text(json.dumps(state))
            first=self.run_import(work,root/'cache')
            self.assertNotEqual(first,earlier)
            self.assertEqual(file_sha256(earlier/'manifest.json'),earlier_hash)
            with ipc.open_file(first/'stars.arrow') as reader:table=reader.read_all()
            self.assertEqual(table['source_id'].to_pylist(),[9007199254740993,9007199254740994,45035996273704964,45035996273704965])
            self.assertEqual(table['population_weight'].to_pylist(),[1.5]*4)
            self.assertEqual(table['renderable'].to_pylist(),[False,True,False,True])
            self.assertEqual(table['lower_pc'].to_pylist(),[None,9600.,None,16000.])
            self.assertEqual(table['position_x_pc'].to_pylist()[0],None)
            for part in state['partitions']:
                for name,info in part['files'].items():self.assertEqual(file_sha256(first/'native'/name),info['sha256'])
            self.assertEqual(self.run_import(work,root/'cache'),first)
            # A newly downloaded, uncommitted file must not change the pinned snapshot.
            (work/'incomplete.parquet.part').write_bytes(b'partial')
            self.assertEqual(self.run_import(work,root/'cache'),first)

    def test_wrong_population_weights_and_duplicate_strata_are_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);work=root/'work';state=fixture(work,root/'raw');path=work/'state.json'
            wrong=copy.deepcopy(state);wrong['partitions'][0]['population_weight']=999.;path.write_text(json.dumps(wrong))
            self.assertIn('weight',self.run_import(work,root/'bad-weight',False))
            wrong=copy.deepcopy(state);p=wrong['partitions'][0]
            p.update(population_rows=4,population_weight=2.,inclusion_probability=.5)
            path.write_text(json.dumps(wrong))
            self.assertIn('Population count',self.run_import(work,root/'bad-count',False))
            wrong=copy.deepcopy(state);wrong['partitions'].append(wrong['partitions'][0]);path.write_text(json.dumps(wrong))
            self.assertIn('Duplicate',self.run_import(work,root/'duplicate',False))

    def test_corrupt_native_data_and_wrong_unit_scale_are_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);work=root/'work';state=fixture(work,root/'raw');part=state['partitions'][0]
            name=part['id']+'-ap.parquet';path=work/name
            native=pq.read_table(path);field=native.schema.field('distance_gspphot_lower')
            schema=native.schema.set(native.schema.get_field_index(field.name),field.with_metadata({**field.metadata,b'unit':b'kpc'}))
            pq.write_table(native.cast(schema),path,compression='zstd')
            part['files'][name]={'bytes':path.stat().st_size,'sha256':file_sha256(path)}
            (work/'state.json').write_text(json.dumps(state))
            self.assertIn('unit',self.run_import(work,root/'units',False))
            path.write_bytes(b'broken')
            self.assertIn('checksum',self.run_import(work,root/'corrupt',False))

    def test_preview_budget_preserves_faint_strata_and_zoom_keeps_membership(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);work=root/'work';fixture(work,root/'raw',holds=False)
            cache=self.run_import(work,root/'cache');audit=root/'audit.json'
            with ipc.open_file(cache/'stars.arrow') as reader:
                strata={str(r['source_id']):r['stratum'] for r in reader.read_all().to_pylist()}
            def scene(radius):
                subprocess.run([str(ROOT/'target/debug/starmaps-app'),'--catalogue','galaxy-preview','--no-nearby-core','--galaxy-cache',str(cache),
                    '--max-stars','2','--radius',str(radius),'--audit',str(audit)],check=True,cwd=ROOT,capture_output=True)
                return json.loads(audit.read_text())['requested_scene']
            both=scene(30000)
            self.assertEqual((both['eligible'],both['rows']),(4,2))
            self.assertEqual(len({strata[i] for i in both['ids']}),2)
            near=scene(15000)
            self.assertEqual((near['eligible'],near['rows']),(4,2))
            self.assertEqual(near['ids'],both['ids'])
            self.assertEqual(len({strata[i] for i in near['ids']}),2)


if __name__=='__main__':unittest.main()

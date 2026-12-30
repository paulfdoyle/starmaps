"""Spatial coverage, sampling weights and published-distance provenance."""
import json
from pathlib import Path
import re
import tempfile
import unittest
import io
from datetime import datetime, timedelta, timezone
from contextlib import redirect_stdout
from unittest.mock import patch

import numpy as np
import pyarrow.parquet as pq
from astropy.table import Table, MaskedColumn
from astropy.io.votable import from_table, writeto
from astropy.io.votable.tree import Info

from starmaps import gaia_structure as s
from starmaps.hipparcos_download import file_sha256
from test_gaia_galaxy import fixture
from scripts import download_gaia_structure as cli
from scripts.verify_gaia_structure_progress import galactic_direction_error_deg


class FakeSpatialTap:
    def __init__(self):
        self.table = fixture()
        self.table['distance_gspphot'] = MaskedColumn([12000.]*3+[20000.]*3, unit='pc')
        self.requests = 0
        self.queries = []

    def sync(self, q, path, **kwargs):
        self.requests += 1
        self.queries.append(q)
        if 'TOP 0' in q:
            table = self.table[:0]
        elif 'FROM gaiadr4.ap_xp' in q:
            ids = list(map(int, q.split('IN (')[1].split(')')[0].split(',')))
            distance = {int(r['source_id']): float(r['distance_gspphot']) for r in self.table}
            table = Table({'source_id': np.array(ids, dtype=np.int64),
                'distance_gspphot': [distance[i] for i in ids],
                'distance_gspphot_lower': [distance[i]*.8 for i in ids],
                'distance_gspphot_upper': [distance[i]*1.2 for i in ids],
                'libname_gspphot': ['MARCS']*len(ids), 'logposterior_gspphot': [-10.]*len(ids),
                'logpost_spread_gspphot': [1.]*len(ids), 'mcmcaccept_gspphot': [.5]*len(ids)})
            for name in s.AP_FIELDS[1:4]: table[name].unit = 'pc'
        elif 'source_id IN (' in q:
            ids = list(map(int, q.split('IN (')[1].split(')')[0].split(',')))
            table = self.table[np.isin(self.table['source_id'],ids)]
        else:
            lo, hi = map(int, re.findall(r'(?<!winning_)source_id (?:>=|<) (\d+)', q))
            table = self.table[(self.table['source_id'] >= lo) & (self.table['source_id'] < hi)]
            rank = re.search(r'random_index <= (\d+)', q)
            if rank: table = table[table['random_index'] <= int(rank[1])]
            ceiling = re.search(r'random_index < (\d+)', q)
            if ceiling: table = table[table['random_index'] < int(ceiling[1])]
            if 'COUNT(*)' in q:
                table = Table({'n': [len(table)]})
            else:
                top = int(re.search(r'TOP (\d+)', q)[1]); table = table[:top]
                if 'source_id, random_index FROM' in q:
                    table = table[['source_id','random_index']]
        vot = from_table(table); vot.resources[0].infos.append(Info(name='QUERY_STATUS', value='OK'))
        writeto(vot, str(path))
        return {'sha256': file_sha256(path), 'bytes': Path(path).stat().st_size}


class StructureTests(unittest.TestCase):
    def test_unvisited_pairs_precede_even_cheap_enrichment_after_directions_are_covered(self):
        parts=list(s.strata())
        complete={p['id']:{**p,'sample_rows':8,'population_rows':1000}
                  for p in parts if p['distance_lo_pc']==10000 or p['cell']==0}
        upgrade=next(p for p in parts if p['cell']==1 and p['distance_lo_pc']==10000)
        with tempfile.TemporaryDirectory() as d:
            work=Path(d);prefix=upgrade['id']+'-q0256'
            for suffix in ['count-before','measurements','rank-count','ap','count-after','ranks-limit-1000000']:
                for ending in ['.vot','.source.json']:(work/(prefix+'-'+suffix+ending)).write_text('queue hint only')
            self.assertEqual(s.remaining_request_estimate(work,upgrade,256),0)
            queue=s.priority_queue(parts,complete,{},work,256)
            self.assertNotIn(queue[0]['id'],complete)
            first_upgrade=next(i for i,p in enumerate(queue) if p['id'] in complete)
            self.assertTrue(all(p['id'] not in complete for p in queue[:first_upgrade]))

    def test_rank_span_hint_is_only_available_from_several_verified_prefixes(self):
        part={'sample_rows':8,'max_random_index':9999999,'population_rows':999}
        self.assertIsNone(s.estimated_rank_span([part]*2))
        self.assertEqual(s.estimated_rank_span([part]*3),1250000000)
        self.assertIsNone(s.estimated_rank_span([dict(part,sample_rows=0)]*3))

    def test_rank_hint_reduces_queries_without_changing_prefix_and_reuses_saved_bounds(self):
        part=self.small_parts()[0];results=[];rank_queries=[]
        with tempfile.TemporaryDirectory() as d:
            for name,hint in [('fixed',None),('hinted',100_000_000)]:
                work=Path(d)/name;work.mkdir();client=FakeSpatialTap()
                client.table['random_index']=np.array([10,20,30,40,50,60],dtype=np.int64)*1_000_000
                result,_=s.acquire_part(client,work,part,2,None,set(),True,rank_span_hint=hint)
                table=pq.read_table(work/(result['data_prefix']+'-measurements.parquet'))
                results.append(table.select(['source_id','random_index']).to_pydict())
                rank_queries.append(sum('source_id, random_index FROM' in q for q in client.queries))
                before=client.requests
                resumed,_=s.acquire_part(client,work,part,2,None,set(),True,rank_span_hint=9_000_000_000)
                self.assertEqual(client.requests,before)
                self.assertEqual(result['files'],resumed['files'])
            self.assertEqual(results[0],results[1])
            self.assertEqual(rank_queries,[3,1])

    def test_retry_after_pauses_service_instead_of_trying_other_cells(self):
        from starmaps.tap_client import TapHTTPError
        class BusyTap(FakeSpatialTap):
            def sync(self,q,path,**kwargs):
                if 'COUNT(*)' in q:
                    raise TapHTTPError(503,details={'status':503,'retry_after_seconds':120,'body_excerpt':'maintenance'})
                return super().sync(q,path,**kwargs)
        with tempfile.TemporaryDirectory() as d,patch.object(s,'strata',lambda:iter(self.small_parts())):
            work=Path(d)/'work'
            with self.assertRaises(TapHTTPError) as caught:
                s.acquire(2,coverage_quota=1,work=work,output=Path(d)/'out',reserve=0,client=BusyTap(),progress=lambda *a,**k:None)
            self.assertEqual(caught.exception.retry_after_seconds,120)
            state=json.loads((work/'state.json').read_text())
            self.assertEqual(len(state['deferred_strata']),1)
            self.assertEqual(state['completed_rows'],0)

    def test_priority_queue_fills_holes_and_recovers_partial_deferred_work(self):
        parts=list(s.strata())
        with tempfile.TemporaryDirectory() as d:
            work=Path(d)
            # Every band is known in cell 112; choose a different, empty cell.
            complete={p['id']:{**p,'sample_rows':8,'population_rows':100}
                      for p in parts if p['cell']==112}
            queue=s.priority_queue(parts,complete,{},work,8)
            self.assertNotEqual(queue[0]['cell'],112)
            chosen=queue[-1]
            prefix=chosen['id']+'-q0008'
            for suffix in ['count-before','measurements','rank-count','ap','count-after','ranks-limit-1000000']:
                for ending in ['.vot','.source.json']:(work/(prefix+'-'+suffix+ending)).write_text('hint only')
            failures={'q8:'+chosen['id']:{'attempts':1}}
            self.assertEqual(s.priority_queue(parts,complete,failures,work,8)[0]['id'],chosen['id'])
            failures['q8:'+chosen['id']]['next_retry_utc']=(datetime.now(timezone.utc)+timedelta(seconds=90)).isoformat()
            self.assertNotIn(chosen['id'],[p['id'] for p in s.priority_queue(parts,complete,failures,work,8)])
            past=datetime.now(timezone.utc)+timedelta(seconds=100)
            self.assertEqual(s.priority_queue(parts,complete,failures,work,8,now=past)[0]['id'],chosen['id'])

    def test_empty_cell_is_retried_in_a_different_band_and_missing_bands_are_first(self):
        parts=list(s.strata())
        with tempfile.TemporaryDirectory() as d:
            first=next(p for p in parts if p['cell']==112 and p['distance_lo_pc']==10000)
            empty={first['id']:{**first,'sample_rows':0,'population_rows':0}}
            queue=s.priority_queue(parts,empty,{},Path(d),8)
            self.assertNotEqual(queue[0]['distance_lo_pc'],10000)
            # Once other cells have stars, an empty cell still needs a visible sample.
            complete={p['id']:{**p,'sample_rows':8,'population_rows':100}
                      for p in parts if p['cell']!=112}
            complete.update(empty)
            self.assertEqual(s.priority_queue(parts,complete,{},Path(d),8)[0]['cell'],112)

    def test_partial_stratum_resumes_only_failed_request_without_refetching_measurements(self):
        parts=self.small_parts()
        class FailAfterTap(FakeSpatialTap):
            failed=False
            def sync(self,q,path,**kwargs):
                if not self.failed and '-count-after.vot' in str(path):
                    self.failed=True
                    raise OSError('TAP HTTP 503')
                return super().sync(q,path,**kwargs)
        with tempfile.TemporaryDirectory() as d,patch.object(s,'strata',lambda:iter(parts)):
            work=Path(d)/'work';client=FailAfterTap();args=dict(work=work,output=Path(d)/'out',reserve=0,client=client,progress=lambda *a,**k:None)
            with self.assertRaisesRegex(OSError,'deferred strata'):s.acquire(2,coverage_quota=1,**args)
            path=work/'state.json';state=json.loads(path.read_text())
            for f in state['deferred_strata'].values():f['next_retry_utc']='2000-01-01T00:00:00+00:00'
            path.write_text(json.dumps(state));client.queries.clear()
            # Stop after the coverage pass; every remaining main/AP request is for detail.
            def stop_at_detail(*args,**kwargs):
                if args and 'Gaia coverage q2:' in args[0]:raise InterruptedError('coverage checkpoint checked')
            args['progress']=stop_at_detail
            with self.assertRaisesRegex(InterruptedError,'coverage checkpoint'):s.acquire(2,coverage_quota=1,**args)
            self.assertEqual(len(client.queries),1)
            self.assertIn('COUNT(*)',client.queries[0])
            state=json.loads(path.read_text());self.assertEqual(state['coverage_complete_strata'],2)
            self.assertEqual(state['deferred_strata'],{})

    def test_runner_honours_service_retry_after(self):
        error=OSError('TAP HTTP 429');error.retry_after_seconds=123
        with tempfile.TemporaryDirectory() as d:
            args=['download_gaia_structure.py','--work-dir',d,'--attempts','2']
            with patch.object(cli.sys,'argv',args),patch.object(cli,'acquire',side_effect=[error,Path(d)/'ok']),patch.object(cli.time,'sleep') as sleep,redirect_stdout(io.StringIO()):
                cli.main()
            sleep.assert_called_once_with(123)

    def test_runner_resets_failure_budget_only_after_verified_progress(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);args=['download_gaia_structure.py','--work-dir',d,'--attempts','2']
            def progress_then_fail(*a,**k):
                (root/'state.json').write_text(json.dumps({'completed_rows':8,'completed_strata':1}))
                raise OSError('TAP HTTP 503')
            with patch.object(cli.sys,'argv',args),patch.object(cli,'acquire',side_effect=[OSError('TAP HTTP 503'),progress_then_fail,root/'ok']) as acquire:
                # Mock side_effect callables are returned, not executed; use an explicit dispatch.
                calls=iter([False,True,None])
                def dispatch(*a,**k):
                    value=next(calls)
                    if value is True:return progress_then_fail()
                    if value is False:raise OSError('TAP HTTP 503')
                    return root/'ok'
                acquire.side_effect=dispatch
                with patch.object(cli.time,'sleep') as sleep,redirect_stdout(io.StringIO()):cli.main()
                self.assertEqual(acquire.call_count,3)
                self.assertEqual([x.args[0] for x in sleep.call_args_list],[30,30])

    def test_sky_audit_compares_directions_across_longitude_singularity(self):
        from astropy.coordinates import SkyCoord
        from astropy import units as u
        source = SkyCoord(l=[123,123]*u.deg,b=[89.999,0]*u.deg,frame='galactic').icrs
        errors = galactic_direction_error_deg(source.ra.deg,source.dec.deg,np.array([123.001,123.001]),np.array([89.999,0.]))
        self.assertLess(errors[0],1e-5)
        self.assertAlmostEqual(errors[1],.001,places=10)

    def small_parts(self):
        base = 9007199254740993
        return [dict(id=f'cell-{i}', cell=i, healpix_nested_level=1,
                source_id_lo=base+3*i, source_id_hi=base+3*(i+1),
                distance_lo_pc=10000 if i==0 else 16000, distance_hi_pc=16000 if i==0 else 25000)
                for i in range(2)]

    def test_coverage_queue_visits_all_cells_and_bands_before_detail(self):
        parts = s.coverage_order(list(s.strata()))
        self.assertEqual(len({p['id'] for p in parts}), 1728)
        self.assertEqual({p['cell'] for p in parts[:192]}, set(range(192)))
        self.assertEqual({p['distance_lo_pc'] for p in parts[:192]}, set(s.SHELLS_PC[:-1]))
        self.assertEqual({p['cell']//16 for p in parts[:12]}, set(range(12)))
        self.assertEqual(s.pass_quotas(256, 8), [8, 32, 128, 256])
        with self.assertRaises(ValueError): s.pass_quotas(256, 0)
        with self.assertRaises(ValueError): s.pass_quotas(4, 8)

    def test_progressive_passes_fetch_only_new_ids_and_keep_immutable_evidence(self):
        with tempfile.TemporaryDirectory() as d, patch.object(s, 'strata', lambda: iter(self.small_parts())):
            work, output = Path(d)/'work', Path(d)/'out'; client = FakeSpatialTap()
            args = dict(coverage_quota=1,work=work,output=output,reserve=0,client=client,progress=lambda *a,**k:None)
            result = s.acquire(4, **args)
            state = json.loads((work/'state.json').read_text())
            self.assertEqual((state['coverage_complete_strata'],state['detail_complete_strata']), (2,2))
            measurements = [q for q in client.queries if 'FROM gaiadr4.gaia_source WHERE source_id IN (' in q]
            ids = [list(map(int,q.split('IN (')[1].split(')')[0].split(','))) for q in measurements]
            self.assertEqual(list(map(len, ids)), [1,1,2,2])
            self.assertEqual(len(set(sum(ids, []))), 6)
            self.assertEqual(len(state['partition_history']), 2)
            for old, part in zip(state['partition_history'],state['partitions']):
                self.assertEqual(old['sample_rows'], 1)
                for name, info in old['files'].items():
                    self.assertEqual(file_sha256(work/name), info['sha256'])
                    self.assertEqual(file_sha256(result/name), info['sha256'])
                native = pq.read_table(work/(s.data_prefix(part)+'-measurements.parquet'))
                ap = pq.read_table(work/(s.data_prefix(part)+'-ap.parquet'))
                self.assertEqual(native.num_rows, 3)
                self.assertEqual(ap.num_rows, 3)
                for suffix, combined in [('-measurements',native),('-ap',ap)]:
                    prior = pq.read_table(work/(s.data_prefix(old)+suffix+'.parquet'))
                    self.assertTrue(prior.equals(combined.slice(0,1),check_metadata=False))
                self.assertEqual(part['population_weight'], 1.)
                lineage = json.loads(native.schema.metadata[b'acquisition_json'])
                self.assertEqual(lineage['previous_rows'], 1)
                self.assertEqual(lineage['previous_sha256'], old['files'][lineage['previous_native_file']]['sha256'])
            before = client.requests
            self.assertEqual(s.acquire(4, **args), result)
            self.assertEqual(client.requests,before)

    def test_existing_dense_stratum_is_preserved_and_counts_toward_all_passes(self):
        with tempfile.TemporaryDirectory() as d, patch.object(s, 'strata', lambda: iter(self.small_parts())):
            work, output = Path(d)/'work', Path(d)/'out'; client = FakeSpatialTap()
            args = dict(work=work,output=output,reserve=0,client=client,progress=lambda *a,**k:None)
            s.acquire(2, **args)
            path = work/'state.json'; state = json.loads(path.read_text())
            old = state['partitions'][0]
            state.update(partitions=[old],completed_rows=2,completed_strata=1)
            # Simulate the original downloader's checkpoint before migration.
            state.pop('scheduler_version');path.write_text(json.dumps(state))
            client.queries.clear()
            s.acquire(2, coverage_quota=1, **args)
            state = json.loads(path.read_text())
            self.assertEqual(state['partitions'][0],old)
            self.assertTrue((work/'state-before-coverage-v2.json').exists())
            self.assertFalse(any(f'source_id >= {old["source_id_lo"]} ' in q for q in client.queries))

    def test_isolated_service_failure_defers_stratum_but_never_advances_detail(self):
        parts = self.small_parts()
        class FlakyTap(FakeSpatialTap):
            def sync(self,q,path,**kwargs):
                if f'source_id >= {parts[0]["source_id_lo"]} ' in q:
                    raise OSError('TAP HTTP 503')
                return super().sync(q,path,**kwargs)
        with tempfile.TemporaryDirectory() as d, patch.object(s, 'strata', lambda: iter(parts)):
            work = Path(d)/'work'; client = FlakyTap()
            with self.assertRaisesRegex(OSError,'deferred strata'):
                s.acquire(4,coverage_quota=1,work=work,output=Path(d)/'out',reserve=0,client=client,progress=lambda *a,**k:None)
            state = json.loads((work/'state.json').read_text())
            self.assertEqual(state['active_pass_quota'],1)
            self.assertEqual([p['id'] for p in state['partitions']],[parts[1]['id']])
            self.assertEqual(state['partitions'][0]['sample_rows'],1)
            self.assertFalse(any('TOP 4 source_id' in q for q in client.queries))

    def test_rejected_upgrade_keeps_previous_coverage_version_usable(self):
        parts = self.small_parts()
        class BadUpgradeTap(FakeSpatialTap):
            def sync(self,q,path,**kwargs):
                info = super().sync(q,path,**kwargs)
                if '-q0004-ap.vot' in str(path):
                    from starmaps.gaia_download import read_result
                    table,_ = read_result(path)
                    table['distance_gspphot_lower'].unit = 'kpc'
                    vot = from_table(table);vot.resources[0].infos.append(Info(name='QUERY_STATUS',value='OK'))
                    writeto(vot,str(path))
                    info.update(sha256=file_sha256(path),bytes=Path(path).stat().st_size)
                return info
        with tempfile.TemporaryDirectory() as d, patch.object(s,'strata',lambda:iter(parts)):
            work = Path(d)/'work'
            with self.assertRaisesRegex(ValueError,'uncertainty unit'):
                s.acquire(4,coverage_quota=1,work=work,output=Path(d)/'out',reserve=0,
                          client=BadUpgradeTap(),progress=lambda *a,**k:None)
            state = json.loads((work/'state.json').read_text())
            self.assertEqual(state['coverage_complete_strata'],2)
            self.assertEqual(state['detail_complete_strata'],0)
            self.assertEqual([p['sample_quota'] for p in state['partitions']],[1,1])
            self.assertNotIn('partition_history',state)
            completed, ids = s.verify_committed(work,state)
            self.assertEqual(len(completed),2)
            self.assertEqual(len(ids),2)

    def test_runner_retries_transient_service_failure_with_backoff(self):
        with tempfile.TemporaryDirectory() as d:
            args = ['download_gaia_structure.py','--work-dir',d,'--attempts','2']
            with patch.object(cli.sys,'argv',args), patch.object(cli,'acquire',side_effect=[OSError('TAP HTTP 503'),Path(d)/'snapshot']) as acquire, patch.object(cli.time,'sleep') as sleep, redirect_stdout(io.StringIO()):
                cli.main()
            self.assertEqual(acquire.call_count,2)
            sleep.assert_called_once_with(30)

    def test_runner_does_not_retry_validation_or_disk_budget_failure(self):
        for error in (ValueError('Incomplete ranked membership'),OSError('free-space reserve reached')):
            with tempfile.TemporaryDirectory() as d:
                args = ['download_gaia_structure.py','--work-dir',d,'--attempts','2']
                with patch.object(cli.sys,'argv',args), patch.object(cli,'acquire',side_effect=error) as acquire, patch.object(cli.time,'sleep') as sleep:
                    with self.assertRaises(type(error)):
                        cli.main()
                self.assertEqual(acquire.call_count,1)
                sleep.assert_not_called()
                self.assertEqual(json.loads((Path(d)/'last-error.json').read_text())['status'],'stopped_with_verified_checkpoint_preserved')

    def test_plan_covers_all_sky_cells_and_distance_shells_without_gaps(self):
        parts = list(s.strata())
        self.assertEqual(len(parts), 1728)
        self.assertEqual(len({(p['cell'],p['distance_lo_pc']) for p in parts}), 1728)
        self.assertEqual({p['cell'] for p in parts}, set(range(192)))
        self.assertEqual(s.SHELLS_PC[0], 0)
        self.assertEqual(s.SHELLS_PC[-1], 100001)
        self.assertEqual(192*s.CELL_WIDTH, 12*2**59)
        ordered = sorted(parts[:192], key=lambda p:p['cell'])
        self.assertTrue(all(ordered[i]['source_id_hi'] == ordered[i+1]['source_id_lo'] for i in range(191)))

    def test_wrong_distance_shell_and_units_are_rejected(self):
        table = fixture()[:1]; table['distance_gspphot'][0] = 12000.
        part = dict(source_id_lo=0,source_id_hi=2**63,distance_lo_pc=10000,distance_hi_pc=16000)
        s.validate_selected(table, part, 1)
        table['distance_gspphot'][0] = 8000.
        with self.assertRaisesRegex(ValueError, 'distance shell'):
            s.validate_selected(table, part, 1)

    def test_full_mock_stratified_acquisition_weights_uncertainties_and_resume(self):
        base = 9007199254740993
        parts = [dict(id=f'cell-{i}', cell=i, healpix_nested_level=1,
                source_id_lo=base+3*i, source_id_hi=base+3*(i+1),
                distance_lo_pc=10000 if i==0 else 16000, distance_hi_pc=16000 if i==0 else 25000)
                 for i in range(2)]
        with tempfile.TemporaryDirectory() as d, patch.object(s, 'strata', lambda: iter(parts)), patch.object(s, 'RANK_INITIAL_CEILING', 2):
            work, output = Path(d)/'work', Path(d)/'out'; client = FakeSpatialTap()
            args = dict(work=work, output=output, reserve=0, client=client, progress=lambda *a,**k:None)
            result = s.acquire(2, **args)
            manifest = json.loads((result/'manifest.json').read_text())
            self.assertEqual(manifest['completed_rows'],4)
            self.assertEqual(manifest['phase'],'verified_native_stratified_sample_only')
            for p in manifest['partitions']:
                self.assertEqual((p['population_rows'],p['sample_rows'],p['population_weight']),(3,2,1.5))
                self.assertAlmostEqual(p['inclusion_probability'],2/3)
                ap_table = pq.read_table(result/(p['id']+'-ap.parquet'))
                self.assertEqual(ap_table.schema.metadata[b'source_table'], b'gaiadr4.ap_xp')
            before = client.requests
            self.assertEqual(s.acquire(2, **args), result)
            self.assertEqual(client.requests,before)


if __name__ == '__main__': unittest.main()

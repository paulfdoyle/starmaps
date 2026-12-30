#!/usr/bin/env python3
"""Benchmark and acquire complete Gaia sky cells from native bulk Parquet files."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import sys
import time
from datetime import datetime,timezone

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from starmaps import gaia_structure as g
from starmaps import gaia_bulk as bulk
from starmaps.gaia_bulk_schedule import POLICY, cell_schedule, proof_repair_cells
from starmaps.gaia_bulk_transport import BulkStore,transient
from starmaps.gaia_async import durable_json
from starmaps.catalog_download import utc_now
from starmaps.gaia_galaxy import GIB
ACTIVE_ROOT=g.WORK/'bulk-v1'
ACTIVE_STORE=None


def main():
    global ACTIVE_ROOT,ACTIVE_STORE
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=('plan','benchmark','run','status'))
    parser.add_argument('--root',type=Path,default=g.WORK/'bulk-v1')
    parser.add_argument('--transfer-limit-gib',type=float,help='Optional cumulative network allowance; run has no transfer cap by default, benchmark defaults to 8 GiB')
    parser.add_argument('--cache-limit-gib',type=float,default=8)
    parser.add_argument('--cells',type=int,nargs='+')
    args=parser.parse_args();ACTIVE_ROOT=args.root;args.root.mkdir(parents=True,exist_ok=True)
    if args.mode=='status':
        state=json.loads((g.WORK/'state.json').read_text())
        details={name:json.loads((args.root/(name+'.json')).read_text()) if (args.root/(name+'.json')).exists() else None
            for name in ('benchmark','run','transfer','priority','last-error')}
        with (g.WORK/'.runner.lock').open('a') as lock:
            try:fcntl.flock(lock,fcntl.LOCK_SH|fcntl.LOCK_NB);running=False
            except BlockingIOError:running=True
        print(json.dumps({'running':running,'route':state.get('query_mode'),'verified_stars':state['completed_rows'],
            'verified_pairs':state['completed_strata'],'planned_pairs':state['strata_count'],
            'pairs_at_coverage_target':state['coverage_complete_strata'],'last_verified_utc':state.get('last_verified_utc'),
            'active_request':state.get('active_request'),'bulk':details},indent=2));return
    cap=args.transfer_limit_gib if args.transfer_limit_gib is not None else (8 if args.mode=='benchmark' else None)
    if (cap is not None and cap<=0) or args.cache_limit_gib<=0:parser.error('Byte limits must be positive')
    # Share the lock with the previous TAP runner. Never race catalogue commits.
    with (g.WORK/'.runner.lock').open('a') as runner:
        fcntl.flock(runner,fcntl.LOCK_EX|fcntl.LOCK_NB)
        store=BulkStore(args.root,transfer_limit=int(cap*GIB) if cap is not None else None,cache_limit=int(args.cache_limit_gib*GIB))
        ACTIVE_STORE=store
        manifests=store.manifests();pilot=bulk.pilot_cells(manifests)
        cells=list(dict.fromkeys(args.cells or (list(range(192)) if args.mode=='run' else pilot)))
        if any(c<0 or c>=192 for c in cells):parser.error('Cells must be 0..191')
        store.begin_plan([e for cell in cells for entries in bulk.cell_plan(manifests,cell).values() for e in entries])
        planned=sum(e['bytes'] for cell in cells for entries in bulk.cell_plan(manifests,cell).values() for e in entries)
        plan={'format':'starmaps.gaia-bulk-plan','created_utc':utc_now(),'cells':cells,'base_faces':len({c//16 for c in cells}),
            'native_bytes':planned,'native_gib':planned/GIB,'transfer_limit_gib':cap,'cache_limit_gib':args.cache_limit_gib,
            'source':'Gaia DR4 official CDN; full main-source and AP files per complete level-2 cell',
            'selection':'Same positive GSP-Phot distance, star probability >=0.9 and first random_index prefix as TAP',
            'quota_retained_for_later_passes':4096,'coverage_quota':256,'disk':store.guard()}
        durable_json(args.root/'plan.json',plan);print(json.dumps(plan,indent=2),flush=True)
        if args.mode=='plan':return
        if args.mode=='benchmark':
            g.require(cap is not None and planned<=int(cap*GIB)-2*1024**2,'Pilot exceeds transfer bound')
            previous_result=json.loads((args.root/'benchmark.json').read_text()) if (args.root/'benchmark.json').exists() else None
            if previous_result and not (args.root/'benchmark-original.json').exists():durable_json(args.root/'benchmark-original.json',previous_result)
            started=time.monotonic();infos=[];checks=[]
            for cell in cells:
                info=bulk.sample_cell(store,manifests,cell)
                state=json.loads((g.WORK/'state.json').read_text())
                source=bulk.pq.ParquetFile(args.root/'cells'/f'{cell:03d}'/info['source']['filename']).read()
                ap=bulk.pq.ParquetFile(args.root/'cells'/f'{cell:03d}'/info['ap']['filename']).read()
                compared_at=time.monotonic();compared=bulk.compare_existing(g.WORK,state,info,source,ap)
                infos.append(info);checks.append({'cell':cell,'tap_records_compared':compared['records'],
                    'comparison':compared,'comparison_seconds':time.monotonic()-compared_at})
                print(f'Verified pilot cell {cell}: all nine ranges accounted; {compared} existing TAP comparisons',flush=True)
                durable_json(args.root/'benchmark-progress.json',{'cells_verified':checks,'elapsed_seconds':time.monotonic()-started,'metrics':store.metrics})
            # Use original per-cell cold acquisition/verification timings, even
            # on resume, so cached runs cannot falsely claim a speedup.
            seconds=sum(i['seconds'] for i in infos)+sum(c['comparison_seconds'] for c in checks)
            finish=(previous_result.get('experiment_finished_utc',previous_result['created_utc'])
                if previous_result and previous_result['cells']==cells else utc_now())
            wall=(datetime.fromisoformat(finish)-datetime.fromisoformat(store.metrics['created_utc'])).total_seconds()+sum(c['comparison_seconds'] for c in checks)
            coverage_rows=sum(sum(min(256,n) for n in i['population_by_shell']) for i in infos)
            baseline_path=ROOT/'data/processed/gaia_structure_verification/efficiency-review/report.json'
            baseline=json.loads(baseline_path.read_text())['equivalent_stars_per_hour']
            rate=coverage_rows*3600/max(seconds,wall)
            result={'format':'starmaps.gaia-bulk-benchmark','created_utc':utc_now(),'cells':cells,'base_faces':len({c//16 for c in cells}),
                'experiment_started_utc':store.metrics['created_utc'],'experiment_finished_utc':finish,
                'coverage_rows_at_256':coverage_rows,'accounted_cell_range_pairs':len(cells)*9,'cold_acquire_verify_seconds':seconds,
                'wall_seconds_including_validation_pause':wall,'speedup_denominator_seconds':max(seconds,wall),
                'coverage_rows_per_hour':rate,'tap_baseline_rows_per_hour':baseline,'speedup':rate/baseline,
                'verified_faster':rate>baseline*1.25 and all(c['tap_records_compared']>0 for c in checks),
                'independent_tap_checks':checks,'wire_bytes':sum(i['wire_bytes'] for i in infos),
                'source_rows_scanned':sum(i['source_rows_scanned'] for i in infos),'ap_rows_scanned':sum(i['ap_rows_scanned'] for i in infos),
                'distance_ranges_accounted':9,'disk':store.guard(),'limits':'Cold completed-cell sampling and formal intervals verified; no claim of volume-complete Galaxy or certified physical distances.'}
            durable_json(args.root/'benchmark.json',result);print(json.dumps(result,indent=2),flush=True);return
        result=json.loads((args.root/'benchmark.json').read_text())
        g.require(result['verified_faster'],'Bulk route is not verified faster; retain current acquisition')
        with g.locked(g.WORK):
            state=json.loads((g.WORK/'state.json').read_text());g.verify_committed(g.WORK,state)
            if not (args.root/'state-before-switch.json').exists():durable_json(args.root/'state-before-switch.json',state)
            # Persist the original failed UWS pointer as evidence; CDN file
            # transfers create no replacement TAP jobs.
            pointer=g.WORK/'.uws-active.json'
            if pointer.exists():
                durable_json(args.root/'retained-tap-pointer.json',json.loads(pointer.read_text()))
                pointer.unlink()  # No replacement UWS job; old journal/status remain intact.
            state.update(query_mode='bulk-parquet',phase='downloading',active_pass_quota=state['coverage_quota'],
                queue_policy=POLICY,bulk_scheduler_version=2)
            # Add explicit independently readable candidate proofs to early
            # bulk checkpoints; original versions and native bytes stay intact.
            for cell in proof_repair_cells(state):
                info=bulk.sample_cell(store,manifests,cell)
                bulk.commit_cell(store,state,info,state['coverage_quota'],missing_only=True)
            for target in state['pass_quotas']:
                while True:
                    queue=cell_schedule(store,manifests,state,target,cells=args.cells)
                    durable_json(args.root/'priority.json',{'format':'starmaps.gaia-bulk-priority','version':2,
                        'updated_utc':utc_now(),'policy':POLICY,'target':target,
                        'missing_pairs':1728-len(state['partitions']),
                        'coverage_complete_strata':state['coverage_complete_strata'],'queue':queue})
                    if not queue:break
                    choice=queue[0];cell=choice['cell']
                    state.update(active_pass_quota=target,active_request={'id':f'bulk-cell-{cell:03d}','cell':cell,
                        'target':target,'started_utc':utc_now(),'route':'bulk-parquet','priority':choice})
                    durable_json(g.WORK/'state.json',state)
                    durable_json(args.root/'run.json',{'phase':'downloading','cell':cell,'target':target,
                        'updated_utc':utc_now(),'transfer_limit_gib':cap,'priority':choice,'metrics':store.metrics})
                    print(f'Coverage priority cell {cell}: {choice["stage"]}; {choice["gain_pairs"]} pairs; '
                          f'{choice["remaining_transfer_bytes"]/GIB:.3f} GiB remaining',flush=True)
                    info=bulk.sample_cell(store,manifests,cell)
                    missing_only=target==state['coverage_quota'] and choice['stage'] in ('missing_sky_cell','missing_pairs')
                    commit=bulk.commit_cell(store,state,info,target,missing_only=missing_only)
                    print(f'Verified bulk cell {cell} at {target}: {commit}; {state["completed_rows"]:,} stars / {state["completed_strata"]} pairs',flush=True)
                    error_path=args.root/'last-error.json'
                    if error_path.exists():durable_json(error_path,{'time_utc':utc_now(),'status':'resolved_with_verified_progress','verified_rows':state['completed_rows']})
            state.update(phase='verified_bulk_sample_complete');state.pop('active_request',None);durable_json(g.WORK/'state.json',state)
            store.phase('complete')
            durable_json(args.root/'run.json',{'phase':'complete','updated_utc':utc_now(),'metrics':store.metrics})


if __name__=='__main__':
    while True:
        try:main();break
        except Exception as error:
            retry=transient(error)
            paused=any(message in str(error) for message in ('Bulk transfer limit reached','Bulk cache limit reached','free-space reserve reached','workspace/candidate byte cap reached'))
            if ACTIVE_STORE:ACTIVE_STORE.phase('waiting_network' if retry else ('paused_limits' if paused else 'failed'))
            durable_json(ACTIVE_ROOT/'last-error.json',{'time_utc':utc_now(),'error':str(error),
                'status':'waiting_to_resume_network' if retry else ('paused_limits' if paused else 'stopped_checkpoint_preserved'),'retry_seconds':300 if retry else 0})
            if paused:
                durable_json(ACTIVE_ROOT/'run.json',{'phase':'paused_limits','reason':str(error),'updated_utc':utc_now()});break
            print(f'Bulk acquisition {"waiting to resume" if retry else "stopped"}; verified checkpoints retained: {type(error).__name__}: {error}',file=sys.stderr,flush=True)
            if not retry:raise
            time.sleep(300)

#!/usr/bin/env python3
"""Read-only verified coverage inventory and next-query priorities; no TAP calls."""
import argparse
from collections import Counter
from datetime import datetime,timezone
import json
from pathlib import Path
import shutil
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from starmaps import gaia_structure as g
from starmaps.gaia_async import ResumableAsyncTapClient
from starmaps.hipparcos_download import file_sha256


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work',type=Path,default=g.WORK)
    parser.add_argument('--before',type=Path)
    parser.add_argument('--output',type=Path,default=ROOT/'data/processed/gaia_structure_verification/coverage-priority/report.json')
    args=parser.parse_args();state=json.loads((args.work/'state.json').read_text())
    completed,ids=g.verify_committed(args.work,state)
    parts=list(completed.values());sampled=[p for p in parts if p['sample_rows']]
    cells={p['cell'] for p in sampled};target=state.get('coverage_quota',state['quota_per_stratum'])
    queue=g.priority_queue(list(g.strata()),completed,state.get('deferred_strata',{}),args.work,target)
    inventory=g.request_inventory(args.work);bands=[]
    for lo,hi in zip(g.SHELLS_PC,g.SHELLS_PC[1:]):
        entries=[p for p in parts if p['distance_lo_pc']==lo]
        bands.append({'lo_pc':lo,'hi_pc':hi,'pairs_accounted':len(entries),'pairs_missing':192-len(entries),
                      'cells_with_stars':sum(p['sample_rows']>0 for p in entries),
                      'at_coverage_target':sum(p['sample_rows']>=min(target,p['population_rows']) for p in entries),
                      'verified_rows':sum(p['sample_rows'] for p in entries)})
    preserved=None
    if args.before:
        before=json.loads(args.before.read_text());old=before['state']['partitions'];versions=parts+state.get('partition_history',[])
        assert all(p in versions for p in old),'An old committed version changed'
        for p in old:
            for name,info in p['files'].items():assert file_sha256(args.work/name)==info['sha256']
        assert all(file_sha256(Path(name))==sha for name,sha in before['protected_hashes'].items())
        preserved={'old_partition_versions_and_hashes':len(old),'catalogue_hashes_unchanged':True,
                   'verified_rows_before':before['state']['completed_rows'],'new_verified_rows':len(ids)-before['state']['completed_rows']}
    result={'checked_utc':datetime.now(timezone.utc).isoformat(),'status':'verified_committed_coverage_and_priority_inventory',
        'verified_stars':len(ids),'pairs_accounted':len(parts),'planned_pairs':1728,'unknown_pairs':1728-len(parts),
        'sky_cells_with_stars':len(cells),'missing_sky_cells':sorted(set(range(192))-cells),
        'distance_ranges_with_stars':len({p['distance_lo_pc'] for p in sampled}),'by_distance_range':bands,
        'coverage_target':target,'pairs_at_target':state['coverage_complete_strata'],
        'scheduler_version':state.get('scheduler_version'),'queue_policy':state.get('queue_policy'),
        'estimated_rank_span_hint':g.estimated_rank_span(parts),'active_request':state.get('active_request'),
        'active_job':ResumableAsyncTapClient.active(args.work),
        'next_priority_pairs':[{'id':p['id'],'new_sky_cell':p['cell'] not in cells,'unvisited_pair':p['id'] not in completed,
            'lo_pc':p['distance_lo_pc'],'hi_pc':p['distance_hi_pc'],
            'minimum_remaining_queries_hint':g.remaining_request_estimate(args.work,p,target,inventory=inventory)} for p in queue[:20]],
        'preservation':preserved,'last_verified_utc':state.get('last_verified_utc'),
        'free_gib':shutil.disk_usage(args.work).free/2**30,
        'writer_reserve_gib':state['disk']['reserve_bytes']/2**30,
        'selection':'Unchanged first-k native random_index, counts, units, AP intervals and N/k weights; zero empty populations accounted explicitly',
        'coverage_limit':'Marginal sky/range coverage is distinct from joint cell/range coverage; a missing pair is unknown, not empty'}
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:result[k] for k in ['verified_stars','pairs_accounted','unknown_pairs','sky_cells_with_stars','missing_sky_cells','by_distance_range','next_priority_pairs','free_gib']},indent=2))


if __name__=='__main__':main()

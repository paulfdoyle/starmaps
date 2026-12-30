#!/usr/bin/env python3
"""Read-only queue/deferral review, with before/after preservation and request metrics."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from starmaps.gaia_structure import (WORK, strata, priority_queue, request_inventory,
                                    remaining_request_estimate)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--work-dir',type=Path,default=WORK)
    p.add_argument('--before',type=Path,default=ROOT/'data/processed/gaia_structure_verification/deferred-review/before-state.json')
    p.add_argument('--output',type=Path,default=ROOT/'data/processed/gaia_structure_verification/deferred-review/report.json')
    args=p.parse_args();state=json.loads((args.work_dir/'state.json').read_text());before=json.loads(args.before.read_text())
    current={x['id']:x for x in state['partitions']};original={x['id']:x for x in before['partitions']}
    assert all(current[k]==v for k,v in original.items()),'Previously verified sample changed'
    old_failures=before['deferred_strata'];failures=state['deferred_strata'];target=state.get('active_pass_quota',8)
    queue=priority_queue(list(strata()),current,failures,args.work_dir,target)
    names=request_inventory(args.work_dir);missing=set(range(192))-{x['cell'] for x in current.values() if x['sample_rows']}
    by_band=Counter(p['distance_lo_pc'] for p in current.values())
    recovered=sorted(key for key in old_failures if key not in failures and key.split(':',1)[1] in current)
    request_errors=[{'key':k,**v} for k,v in failures.items() if v.get('request')]
    result={'checked_utc':datetime.now(timezone.utc).isoformat(),'status':'verified_previous_partitions_preserved',
        'historical_deferrals':{'count':len(old_failures),'errors':dict(Counter(v['error'] for v in old_failures.values())),
            'limitation':'Historical failures retained status only; exact HTTP 503 body/cause is unavailable.'},
        'current':{'sample_rows':state['completed_rows'],'pairs':len(current),'sky_cells':len({p['cell'] for p in current.values()}),
            'cells_without_sampled_stars':len(missing),'distance_bands':len(by_band),'deferred':len(failures)},
        'recovered_previously_deferred_pairs':recovered,'new_cells':sorted({x['cell'] for x in current.values()}-{x['cell'] for x in original.values()}),
        'checkpointed_request_metrics':state.get('request_metrics',{}),
        'metrics_limit':'Requests interrupted before a checkpoint write are not included.','active_request':state.get('active_request'),
        'next_priority_pairs':[{'id':x['id'],'cell_has_no_sampled_stars':x['cell'] in missing,
            'minimum_remaining_requests_hint':remaining_request_estimate(args.work_dir,x,target,inventory=names)} for x in queue[:12]],
        'new_failure_diagnostics':request_errors,'disk':state['disk'],
        'selection_unchanged':'Same first-k native random_index membership, stable population counts, AP association, native units/masks, intervals and actual N/k weights; all validation remains required.'}
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()

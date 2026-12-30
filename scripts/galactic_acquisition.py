#!/usr/bin/env python3
"""Plan, run and inspect unattended scientific Galactic catalogue acquisition."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from starmaps.galactic_acquisition import WORK,STORE,Runner,make_plan


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['plan','run','status','stop','start','supervise'])
    p.add_argument('--work',type=Path,default=WORK)
    p.add_argument('--store',type=Path,default=STORE)
    p.add_argument('--workers',type=int,default=3)
    a=p.parse_args()
    if not 1<=a.workers<=3:p.error('Use 1..3 concurrent transfers')
    if a.action=='start':
        if (a.work/'STOP').exists():p.error('Stopped by request; review STOP before restarting')
        with (a.work/'.supervisor.lock').open('a+') as stream:
            try:fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:raise SystemExit('Download supervisor is already running')
        env=dict(os.environ,OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',PYTHONUNBUFFERED='1')
        with (a.work/'runner.log').open('a') as log,(a.work/'runner-errors.log').open('a') as errors:
            child=subprocess.Popen([sys.executable,'-u',str(Path(__file__).resolve()),'supervise','--work',str(a.work),
                                    '--workers',str(a.workers)],cwd=ROOT,env=env,stdin=subprocess.DEVNULL,
                                    stdout=log,stderr=errors,start_new_session=True)
        print(json.dumps({'supervisor_pid':child.pid,'log':str(a.work/'runner.log')}))
    elif a.action=='supervise':
        with (a.work/'.supervisor.lock').open('a+') as stream:
            fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
            (a.work/'supervisor.json').write_text(json.dumps({'pid':os.getpid()})+'\n')
            while not (a.work/'STOP').exists():
                result=subprocess.run([sys.executable,'-u',str(Path(__file__).resolve()),'run','--work',str(a.work),
                                       '--workers',str(a.workers)],cwd=ROOT)
                if result.returncode==0:break
                print('Downloader exited; retained checkpoints; automatic retry in 60 seconds.',flush=True)
                time.sleep(60)
    elif a.action=='plan':
        if (a.work/'plan.json').exists():p.error('Pinned plan already exists; use a different work directory for a new publication')
        r=make_plan(a.work,a.store)
        print(json.dumps({k:v for k,v in r.items() if k not in ['jobs','source_fields']},indent=2))
    elif a.action=='status':
        r=json.loads((a.work/'status.json').read_text())
        with (a.work/'.runner.lock').open('a+') as stream:
            try:
                fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB);r['runner_running']=False
                fcntl.flock(stream,fcntl.LOCK_UN)
            except BlockingIOError:r['runner_running']=True
        # The full coverage matrix is retained in status.json; keep CLI output compact.
        r.pop('coverage_measurement_counts_not_independent_star_counts',None)
        print(json.dumps(r,indent=2))
    elif a.action=='stop':
        (a.work/'STOP').write_text('User requested stop; retain checkpoints.\n')
        print('Stop requested; in-flight chunks will stop and partial files remain resumable.')
    else:
        if (a.work/'STOP').exists():p.error('Stopped by request; remove the STOP marker explicitly to resume')
        print(json.dumps(Runner(a.work).run(a.workers),indent=2))

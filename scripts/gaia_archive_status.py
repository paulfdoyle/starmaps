#!/usr/bin/env python3
"""Read local verified Gaia counters and worker locks; no network or AI calls."""
import argparse
import fcntl
import json
from pathlib import Path
import shutil

ROOT=Path(__file__).resolve().parents[1]
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,default=ROOT/'data/raw/candidates/gaia-archive-v1')
    a=p.parse_args();workers=[]
    for i in [0,1]:
        folder=a.root/f'worker-{i}';path=folder/'progress.json'
        value=json.loads(path.read_text()) if path.exists() else {'worker':i,'phase':'not_started'}
        value.pop('proofs',None);value['runner_running']=False
        if (folder/'.lock').exists():
            with (folder/'.lock').open('r') as lock:
                try:fcntl.flock(lock,fcntl.LOCK_SH|fcntl.LOCK_NB)
                except BlockingIOError:value['runner_running']=True
        if (folder/'worker.pid').exists():value['last_lock_owner_pid']=int((folder/'worker.pid').read_text())
        workers.append(value)
    print(json.dumps({'workers':workers,'physical_free_gib':shutil.disk_usage(a.root if a.root.exists() else ROOT).free/1024**3},indent=2))

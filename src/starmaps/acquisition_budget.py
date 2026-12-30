"""Persisted concurrent download allocations and a shared free-space floor."""
import json
from pathlib import Path
import shutil

from starmaps.catalog_download import ROOT
from starmaps.gaia_download import save_json

GIB = 1024**3
ALLOCATION = ROOT/'data/processed/planning/parallel_catalogue_budget.json'
GAIA_WORK = ROOT/'data/raw/in-progress/gaia-structure-v2'
GAIA_OUTPUT = ROOT/'data/raw/candidates/gaia-structure-dr4'
STARHORSE_WORK = ROOT/'data/raw/in-progress/starhorse-apogee-dr17-v1'
STARHORSE_OUTPUT = ROOT/'data/raw/candidates/starhorse-apogee-dr17'


def default_policy():
    return {'format': 'starmaps.parallel-acquisition-budget', 'version': 1,
             'combined_cap_bytes': 8*GIB, 'reserve_bytes': 100*GIB,
             'gaia': {'work': str(GAIA_WORK), 'output': str(GAIA_OUTPUT),
                      'cap_bytes': 7*GIB, 'reserve_bytes': 101*GIB},
             'starhorse': {'work': str(STARHORSE_WORK), 'output': str(STARHORSE_OUTPUT),
                          'cap_bytes': GIB, 'reserve_bytes': 100*GIB},
             'preview_cap_bytes': 2*GIB,
             'policy': 'Fixed allocations include raw, typed, retained checkpoints and publication copies; no automatic deletion'}


def policy():
    value = json.loads(ALLOCATION.read_text()) if ALLOCATION.exists() else default_policy()
    if (value.get('format') != 'starmaps.parallel-acquisition-budget' or value.get('version') not in (1,2)
            or value['gaia']['cap_bytes']+value['starhorse']['cap_bytes'] != value['combined_cap_bytes']
            or min(value['gaia']['cap_bytes'],value['starhorse']['cap_bytes'],value['preview_cap_bytes']) <= 0
            or value['reserve_bytes'] < 0
            or min(value['gaia']['reserve_bytes'],value['starhorse']['reserve_bytes']) < value['reserve_bytes']):
        raise ValueError('Invalid parallel acquisition budget')
    return value


def activate():
    ALLOCATION.parent.mkdir(parents=True, exist_ok=True)
    if ALLOCATION.exists():
        return policy()
    value = default_policy()
    save_json(ALLOCATION, value)
    return value


def gaia_limits(work, output, max_bytes, reserve):
    if (ALLOCATION.exists() and Path(work).resolve() == GAIA_WORK.resolve()
            and Path(output).resolve() == GAIA_OUTPUT.resolve()):
        limits = policy()['gaia']
        return (limits['cap_bytes'] if max_bytes is None else min(max_bytes,limits['cap_bytes']),
                limits['reserve_bytes'] if reserve is None else max(reserve,limits['reserve_bytes']))
    return 8*GIB if max_bytes is None else max_bytes, 100*GIB if reserve is None else reserve


def gaia_quotas(work, quota, coverage_quota):
    standard=Path(work).resolve() == GAIA_WORK.resolve()
    config = policy() if standard else {}
    final=quota if quota is not None else config.get('gaia_final_quota',256)
    return final, coverage_quota if coverage_quota is not None else (min(final,config.get('gaia_coverage_quota',8)) if standard else None)


def expand(reserve_gib=10, *, final_quota=4096, coverage_quota=256):
    """Apply an explicitly authorized expansion; leave room for pending copies."""
    if reserve_gib < 10 or not 1 <= coverage_quota <= final_quota <= 4096:
        raise ValueError('Reserve must be at least 10 GiB and quotas must be 1..4096')
    previous=policy(); reserve=int(reserve_gib*GIB); preview=previous['preview_cap_bytes']
    roots=(GAIA_WORK,GAIA_OUTPUT,STARHORSE_WORK,STARHORSE_OUTPUT)
    retained=sum(p.stat().st_size for root in roots if root.exists() for p in root.rglob('*') if p.is_file())
    free=min(shutil.disk_usage(root if root.exists() else ROOT).free for root in roots)
    cap=((retained+free-reserve-preview-2*GIB)//GIB)*GIB
    star=previous['starhorse']['cap_bytes']
    if cap <= star or len(range(1728))*final_quota*8192+256*1024**2 > cap-star:
        raise OSError('Expanded plan does not fit available space with the requested reserve')
    value={**previous,'version':2,'combined_cap_bytes':cap,'reserve_bytes':reserve,
        'gaia':{**previous['gaia'],'cap_bytes':cap-star,'reserve_bytes':reserve+star+preview},
        'starhorse':{**previous['starhorse'],'reserve_bytes':reserve+preview},
        'gaia_final_quota':final_quota,'gaia_coverage_quota':coverage_quota,
        'viewer_sample_per_stratum':coverage_quota,
        'authorized_free_floor_gib':reserve_gib,'planning_free_bytes':free,
        'policy':'Expanded by user instruction; fixed concurrent allocations, 2 GiB planning cushion, reserve includes other writers pending allocations; no deletion'}
    ALLOCATION.parent.mkdir(parents=True,exist_ok=True)
    backup=ALLOCATION.with_name('parallel_catalogue_budget.before-expansion.json')
    if ALLOCATION.exists() and not backup.exists(): shutil.copy2(ALLOCATION,backup)
    save_json(ALLOCATION,value)
    return value


def require_gaia_allocation():
    """An already running worker must pick up the allocation before parallel I/O."""
    path = GAIA_WORK/'state.json'
    if path.exists():
        disk = json.loads(path.read_text())['disk']
        limits=policy()['gaia']
        if disk['max_workspace_and_candidate_bytes'] > limits['cap_bytes'] or disk['reserve_bytes'] < limits['reserve_bytes']:
            raise OSError('Restart the Gaia structure worker to apply the shared allocation before StarHorse acquisition')

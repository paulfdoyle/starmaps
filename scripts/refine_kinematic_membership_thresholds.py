#!/usr/bin/env python3
"""Try stricter scores for failed hosts while keeping every purity rule fixed."""
import json
import time
import shutil
from concurrent.futures import ProcessPoolExecutor,as_completed
from build_kinematic_memberships import OUT,fit_host
from gaia_diagnostic_io import digest,save,now

GRID=[.95,.98,.99,.995,.999,.9995,.9999,.99995,.99999]


def main():
    while not (OUT/'training-manifest.json').exists():print('Waiting for primary host validation',flush=True);time.sleep(20)
    manifest=json.loads((OUT/'training-manifest.json').read_text())
    hosts={h['group_id']:h for h in json.loads((OUT/'host-definitions.json').read_text())['hosts']}
    candidates=[r for r in manifest['results'] if r['status']=='rejected'
       and r.get('maximum_member_recall',0)>=.5 and r.get('minimum_control_false_positive_fraction',1)<=.05]
    previous={r['group_id']:r for r in candidates};backup=OUT/'models-pre-strict';backup.mkdir(exist_ok=True)
    for r in candidates:
        path=OUT/'models'/f"host-{r['group_id']:05d}.json"
        if path.exists():shutil.move(str(path),str(backup/path.name))
    results=[]
    with ProcessPoolExecutor(max_workers=4) as pool:
        jobs={pool.submit(fit_host,{**hosts[r['group_id']],'score_threshold_grid':GRID}):r for r in candidates}
        for future in as_completed(jobs):
            old=jobs[future]
            try:new=future.result()
            except Exception as error:
                path=OUT/'models'/f"host-{old['group_id']:05d}.json"
                shutil.copyfile(backup/path.name,path);new={**old,'strict_refinement_error':str(error)}
            results.append({'group_id':old['group_id'],'previous':old,'revised':new,'score_threshold_grid':GRID})
            print(len(results),'/',len(candidates),new['name'],new['status'],new.get('threshold',''),flush=True)
    replacements={r['group_id']:r['revised'] for r in results}
    manifest['results']=[replacements.get(r['group_id'],r) for r in manifest['results']]
    manifest['accepted_models']=sum(r['status']=='accepted' for r in manifest['results'])
    save(OUT/'strict-threshold-refinement.json',{'completed_utc':now(),'source_sha256':digest(__file__),
        'score_grid':GRID,'all_original_recall_and_purity_requirements_unchanged':True,'results':results})
    manifest['strict_refinement_sha256']=digest(OUT/'strict-threshold-refinement.json');manifest['updated_utc']=now()
    save(OUT/'training-manifest.json',manifest)
    print('Final validated models',manifest['accepted_models'],flush=True)


if __name__=='__main__':main()

#!/usr/bin/env python3
"""Merge the finite-score export remainder and safely retain unaffected work."""
import json
from pathlib import Path
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from gaia_diagnostic_io import digest,save,now
import extract_gaia_cloud_coordinates
import build_gaia_membership_overrides

ROOT=Path(__file__).resolve().parents[1]
INPUT=ROOT/'datasets/gaia-light-diagnostics/membership-inputs'
OUTPUT=ROOT/'datasets/gaia-light-diagnostics/full-membership-comparison'


def main():
    base=pq.read_table(INPUT/'cloud-data.parquet');extra=pq.read_table(INPUT/'cloud-clean-supplement.parquet')
    existing=np.sort(base['source_id'].to_numpy());ids=extra['source_id'].to_numpy()
    new=~np.isin(ids,existing)
    if new.any():
        result=pa.concat_tables([base,extra.filter(pa.array(new))],promote_options='default')
        temporary=INPUT/'cloud-data.union.parquet';pq.write_table(result,temporary,compression='zstd');temporary.replace(INPUT/'cloud-data.parquet')
        save(INPUT/'cloud-data.receipt.json',{'rows':len(result),'sha256':digest(INPUT/'cloud-data.parquet'),
            'format':'local_exact_id_union_of_preserved_native_queries','primary_query_rows':len(base),
            'additional_finite_score_rows':int(new.sum()),'supplement_receipt':'cloud-clean-supplement-receipt.json','completed_utc':now()})
    print('Added native finite-score records',int(new.sum()),flush=True)
    del base,extra
    extract_gaia_cloud_coordinates.main()
    build_gaia_membership_overrides.main()
    # A sealed prefix can be kept only if the distance alternative for every
    # source in it is byte-for-byte unchanged. No completed star is reinterpreted.
    source=json.loads((OUTPUT/'inputs.json').read_text())
    checkpoint_path=sorted(OUTPUT.glob('checkpoint-*.json'),reverse=True)[0]
    checkpoint=json.loads(checkpoint_path.read_text())
    assert digest(OUTPUT/checkpoint['point_file'])==checkpoint['sha256']
    old=pq.read_table(INPUT/'selection-audit/clean-before-supplement-overrides.parquet')
    current=pq.read_table(INPUT/'candidate-overrides.parquet')
    old_ids=old['source_id'].to_numpy();current_ids=current['source_id'].to_numpy()
    maximum=source['source_files'][checkpoint['files']-1]['id_max']
    nold=np.searchsorted(old_ids,maximum,side='right');nnew=np.searchsorted(current_ids,maximum,side='right')
    assert nold==nnew
    for field in old.column_names:
        np.testing.assert_array_equal(old[field].to_numpy()[:nold],current[field].to_numpy()[:nnew])
    previous_fingerprint=checkpoint['fingerprint'].copy()
    assert previous_fingerprint['groups_sha256']==digest(INPUT/'override-groups.json')
    updated=previous_fingerprint.copy();updated['overrides_sha256']=digest(INPUT/'candidate-overrides.parquet')
    with np.load(OUTPUT/checkpoint['aux_file']) as arrays:
        aux={k:arrays[k].copy() for k in arrays.files}
    seen_ids=old_ids[aux['seen']]
    assert np.all(seen_ids<=maximum)
    position=np.searchsorted(current_ids,seen_ids);np.testing.assert_array_equal(current_ids[position],seen_ids)
    seen=np.zeros(len(current_ids),dtype=np.bool_);seen[position]=True;aux['seen']=seen
    temporary=OUTPUT/'checkpoint-aux.next.npz';np.savez(temporary,**aux);temporary.replace(OUTPUT/checkpoint['aux_file'])
    checkpoint['aux_sha256']=digest(OUTPUT/checkpoint['aux_file']);checkpoint['fingerprint']=updated
    source['fingerprint']=updated
    save(OUTPUT/'membership-supplement-transfer.json',{'completed_utc':now(),'source_files_already_projected':checkpoint['files'],
        'source_rows_already_projected':checkpoint['totals']['source_rows'],'completed_prefix_maximum_source_id':int(maximum),
        'membership_candidates_in_completed_prefix':int(nold),'every_completed_prefix_override_column_identical':True,
        'unchanged_point_buffer_sha256':checkpoint['sha256'],'old_fingerprint':previous_fingerprint,'new_fingerprint':updated,
        'additional_export_records':int(new.sum())})
    save(checkpoint_path,checkpoint);save(OUTPUT/'inputs.json',source)
    print('Retained exact projection checkpoint',checkpoint['files'],'files',flush=True)


if __name__=='__main__':main()

#!/usr/bin/env python3
"""Read back exact beam IDs against native rows and both saved distance layers."""
import json
from pathlib import Path
import hashlib

import duckdb
import numpy as np
import pyarrow.parquet as pq
from PIL import Image

from gaia_diagnostic_io import digest, now, save
from audit_residual_cloud_beams import ROOT, PARENT, MEMBER, OUT, FIELDS


def main():
    extraction=json.loads((OUT/'extraction.json').read_text())
    assert digest(OUT/'extraction-generator.py')==extraction['fingerprint']['script_sha256']
    native={x['file']:x for x in json.loads((PARENT/'inputs.json').read_text())['files']}
    distances={x['source_file']:x for x in json.loads((PARENT/'manifest.json').read_text())['distance_files']}
    patches={x['source_file']:x for x in json.loads((MEMBER/'manifest.json').read_text())['change_files']}
    rows=0
    for index,item in enumerate(extraction['files']):
        path=OUT/item['file'];assert digest(path)==item['sha256']
        t=pq.read_table(path);ids=t['source_id'].to_numpy()
        assert ids.dtype==np.int64 and np.all(ids[1:]>ids[:-1])
        original=pq.read_table(native[item['native_file']]['path'],columns=FIELDS,use_threads=False)
        source_ids=original['source_id'].to_numpy();position=np.searchsorted(source_ids,ids)
        np.testing.assert_array_equal(source_ids[position],ids)
        selected=original.take(position)
        for field in FIELDS:
            np.testing.assert_equal(selected[field].to_numpy(),t[field].to_numpy())
        receipt=distances[item['native_file']]
        payload=(PARENT/receipt['distance_file']).read_bytes()
        assert hashlib.sha256(payload).hexdigest()==item['baseline_distance_sha256']
        previous=np.frombuffer(payload,dtype='<f8')[position]
        np.testing.assert_array_equal(previous,t['baseline_distance_kpc'].to_numpy())
        revised=previous.copy();entry=patches.get(item['native_file'])
        if entry:
            assert digest(MEMBER/entry['file'])==item['membership_patch_sha256']
            patch=pq.read_table(MEMBER/entry['file']);pi=patch['source_id'].to_numpy()
            where=np.searchsorted(pi,ids);found=where<len(pi);found[found]&=pi[where[found]]==ids[found]
            revised[found]=patch['applied_distance_kpc'].to_numpy()[where[found]]
        np.testing.assert_array_equal(revised,t['corrected_distance_kpc'].to_numpy())
        rows+=len(ids)
        if index%15==0:print('Verified native fields and distance replay',index+1,'/',len(extraction['files']),flush=True)
    assert rows==extraction['totals']['selected_rows']
    db=duckdb.connect();db.execute('SET threads=4');db.read_parquet(str(OUT/'sources/*.parquet')).create_view('s')
    sql='''SELECT cloud,zone,distance_origin,count(*) FROM s
        WHERE corrected_distance_kpc>=2
        AND corrected_distance_kpc<CASE cloud WHEN 0 THEN 39.68 ELSE 50.24 END
        GROUP BY cloud,zone,distance_origin'''
    independent=np.zeros((2,3,7),dtype=np.int64)
    for c,z,o,n in db.execute(sql).fetchall():independent[c,z,o]=n
    counts=np.load(OUT/'counts.npz')
    np.testing.assert_array_equal(independent,counts['origins'][0,:,:,2])
    assert db.execute('SELECT count(DISTINCT source_id) FROM s').fetchone()[0]==rows
    # Independent SQL reconstructs the recorded branch decisions from native
    # fields, rather than calling the extraction's Python classifier.
    mismatch=db.execute('''SELECT count(*) FROM s WHERE baseline_origin != CASE
       WHEN isfinite(parallax) AND isfinite(parallax_error) AND parallax_error>0
        AND parallax/parallax_error>=10 AND explicit_clear_astrometry
        AND isfinite(ruwe) AND ruwe>0 AND ruwe<=1.4 THEN 1
       WHEN isfinite(distance_gspphot) AND distance_gspphot>0 THEN 0
       WHEN isfinite(parallax) AND isfinite(parallax_error) AND parallax_error>0 THEN 2
       ELSE 6 END''').fetchone()[0]
    assert mismatch==0
    for image,checksum in json.loads((OUT/'images.json').read_text())['images'].items():
        assert digest(OUT/image)==checksum
        with Image.open(OUT/image) as im:im.verify()
    proof={'status':'passed','verified_utc':now(),'source_rows':rows,
        'all_source_ids_unique_and_exact_native_int64':True,
        'all_retained_native_fields_equal_original_rows':True,
        'all_previous_distances_replayed_from_hashed_baseline':True,
        'all_corrected_distances_replayed_from_hashed_membership_patches':True,
        'independent_SQL_inner_beam_counts_equal_saved_numpy_counts':True,
        'independent_SQL_baseline_distance_branches_equal_recorded_provenance':True,
        'images_rehashed_and_png_verified':True,
        'extraction_sha256':digest(OUT/'extraction.json'),'counts_sha256':digest(OUT/'counts.npz'),
        'findings_sha256':digest(OUT/'findings.json')}
    save(OUT/'readback-verification.json',proof);print(json.dumps(proof,indent=2),flush=True)


if __name__=='__main__':main()

#!/usr/bin/env python3
"""Independently rebuild the full-render change from saved sparse member rows."""
import json
from pathlib import Path
from collections import Counter

import numpy as np
import pyarrow.parquet as pq
from PIL import Image

from gaia_diagnostic_io import digest,now,save
from render_full_gaia_galaxy_prior import directions,ROOT
from starmaps.membership_render import sparse_delta

OUT=ROOT/'datasets/gaia-light-diagnostics/full-membership-comparison'
INPUT=ROOT/'datasets/gaia-light-diagnostics/membership-inputs'


def main():
    report=json.loads((OUT/'manifest.json').read_text());first=json.loads((OUT/'verification.json').read_text())
    assert report['status']=='complete' and not report['test_subset'] and report['counts']['source_rows']==2000033276
    assert first['status']=='passed' and first['baseline_all_source_and_stellar_images_reproduce_parent_exactly']
    assert digest(OUT/'point-colour-counts.npy')==first['point_buffer_sha256']
    overrides=pq.read_table(INPUT/'candidate-overrides.parquet')
    o={n:overrides[n].to_numpy() for n in overrides.column_names};del overrides
    shape=(2,2,2,7,1536,2048)
    path=OUT/'sparse-delta-readback.work.npy'
    delta=np.lib.format.open_memmap(path,mode='w+',dtype=np.int32,shape=shape)
    counts=Counter();seen=np.zeros(len(o['source_id']),dtype=np.bool_)
    maxgroup=max(g['group_id'] for g in report['group_statistics'])
    # applied rows with finite old distances, then old/new radius moments
    moments=np.zeros((maxgroup+1,5),dtype=float)
    for index,entry in enumerate(report['change_files']):
        file=OUT/entry['file'];assert digest(file)==entry['sha256']
        t=pq.read_table(file);a={n:t[n].to_numpy() for n in t.column_names}
        ids=a['source_id'];assert ids.dtype==np.int64 and np.all(ids[1:]>ids[:-1])
        rows=np.searchsorted(o['source_id'],ids)
        np.testing.assert_array_equal(o['source_id'][rows],ids)
        assert not seen[rows].any();seen[rows]=True
        for field in ['group_id','method']:
            np.testing.assert_array_equal(a[field],o[field][rows])
        np.testing.assert_array_equal(a['membership_distance_kpc'],o['distance_kpc'][rows])
        apply=a['applied'];old=a['previous_distance_kpc'];new=a['applied_distance_kpc']
        np.testing.assert_array_equal(new[apply],a['membership_distance_kpc'][apply])
        np.testing.assert_array_equal(new[~apply],old[~apply])
        assert np.all(np.isfinite(new[apply])&(new[apply]>0))
        sparse_delta(delta,directions(a['ra'],a['dec']),old,new,a['stellar_selection'],a['colour_bin'],apply)
        counts.update(matched=len(ids),applied=int(apply.sum()),parallax_veto=int((~apply).sum()),
                      newly_placed=int((apply&~np.isfinite(old)).sum()))
        finite=apply&np.isfinite(old)
        group=a['group_id'][finite];before=old[finite];after=new[finite]
        for col,weights in enumerate([np.ones(len(group)),before,before*before,after,after*after]):
            moments[:,col]+=np.bincount(group,weights=weights,minlength=maxgroup+1)
        if index%100==0:print('Verified sparse change files',index+1,'/',len(report['change_files']),flush=True)
    assert counts['matched']==report['counts']['membership_matched']
    assert counts['applied']==report['counts']['membership_applied']
    assert counts['parallax_veto']==report['counts']['parallax_veto']
    assert counts['newly_placed']==report['counts']['newly_placed']
    assert int((~seen).sum())==report['unmatched_membership_rows']
    points=np.load(OUT/'point-colour-counts.npy',mmap_mode='r')
    for population in range(2):
        for camera in range(2):
            for view in range(2):
                for colour in range(7):
                    expected=points[population*2,camera,view,colour].astype(np.int64)+delta[population,camera,view,colour]
                    assert np.all(expected>=0)
                    assert np.array_equal(expected,points[population*2+1,camera,view,colour]), 'Sparse membership change does not reproduce full render'
    delta.flush();del delta;path.unlink()
    images=json.loads((OUT/'images.json').read_text())
    for name,checksum in images['images_sha256'].items():
        assert digest(OUT/name)==checksum
        with Image.open(OUT/name) as image:image.verify()
    statistics=[]
    for group in report['group_statistics']:
        row=moments[group['group_id']];n=row[0]
        statistics.append({**group,'finite_previous_placed_members_compared':int(n),
             'previous_distance_std_kpc':float(np.sqrt(max(0,row[2]/n-(row[1]/n)**2))) if n else None,
             'membership_distance_std_kpc':float(np.sqrt(max(0,row[4]/n-(row[3]/n)**2))) if n else None})
    save(OUT/'group-distance-statistics.json',{'groups':statistics,'note':'Dispersion of assigned radii, not measured distance accuracy; host uncertainty is shared.'})
    proof={'status':'passed','verified_utc':now(),'source_rows':2000033276,'candidate_membership_ids':len(seen),
        'matched_membership_ids':int(seen.sum()),'unmatched_membership_ids':int((~seen).sum()),
        'all_sparse_rows_matched_to_exact_dr4_override_ids':True,
        'every_full_image_pixel_equals_baseline_plus_independently_rebuilt_sparse_member_change':True,
        'images_rehashed_and_png_verified':len(images['images_sha256']),
        'point_buffer_rehashed':True,'sparse_counts':dict(counts),'manifest_sha256':digest(OUT/'manifest.json')}
    save(OUT/'readback-verification.json',proof)
    save(OUT/'membership-distance-layer.json',{'format':'starmaps.membership-distance-layer.v1',
        'release':'Gaia DR4','id_column':'source_id','id_type':'exact int64','units':'kpc',
        'base_manifest':str(ROOT/'datasets/gaia-light-diagnostics/full-galaxy-prior-render/manifest.json'),
        'base_manifest_sha256':report['fingerprint']['parent_manifest_sha256'],
        'alternative_column':'applied_distance_kpc','apply_only_when_column_true':'applied',
        'group_metadata':str(INPUT/'override-groups.json'),'group_metadata_sha256':digest(INPUT/'override-groups.json'),
        'patches':report['change_files'],'native_directions_and_photometry_unchanged':True,
        'source_rows':2000033276,'accepted_membership_distances':counts['applied'],
        'status':'Verified diagnostic model alternative; native catalogue measurements remain unchanged.'})
    write_results(report,proof,statistics)
    print(json.dumps(proof,indent=2),flush=True)


def write_results(report,proof,groups):
    counts=report['counts']
    body='# Full Gaia comparison with Cloud and cluster member distances\n\n'
    body+=f"**All {counts['source_rows']:,} downloaded main-source rows were processed, without sampling.**\n\n"
    body+='![Current model and membership-aware distances, 60-kpc field](current-vs-membership-all-galaxy-face.png)\n\n'
    body+='![Wider field keeps relocated Cloud stars visible](current-vs-membership-all-local-group-face.png)\n\n'
    body+=(f"There were **{counts['membership_matched']:,}** exact DR4 membership candidates in the downloaded data, "
           f"**{counts['membership_applied']:,}** accepted distance replacements, and **{counts['parallax_veto']:,}** "
           f"formal high-quality-parallax contradictions left unchanged. Membership distances also place "
           f"**{counts['newly_placed']:,}** previously unplaced sources. "
           f"There are **{report['unmatched_membership_rows']:,}** candidate member IDs absent from this main-source footprint.\n\n")
    body+='| Population | Placed sources | Within 5 kpc of Sol |\n| --- | ---: | ---: |\n'
    labels={'current_all':'Current model, all classifications','membership_all':'Membership distances, all classifications',
            'current_stars':'Current stellar selection','membership_stars':'Same stellar selection with membership distances'}
    for key,label in labels.items():
        metric=report['metrics'][key]
        body+=f"| {label} | {metric['rows']:,} | {100*metric['within_5_kpc']/metric['rows']:.4f}% |\n"
    before=report['metrics']['current_all'];after=report['metrics']['membership_all']
    shift=100*(before['within_5_kpc']/before['rows']-after['within_5_kpc']/after['rows'])
    body+=(f"\nThe fraction within 5 kpc falls by **{shift:.4f} percentage points**, with "
           f"**{before['within_5_kpc']-after['within_5_kpc']:,} fewer sources** inside that radius. "
           "The wider image now shows distinct concentrations at the adopted Cloud distances. "
           "The overall Sol-centred fan and many radial streaks remain in the matched-exposure images: "
           "membership corrections alone do not resolve the global morphology. This concentration statistic "
           "describes the placed catalogue, not the intrinsic fraction of Milky Way stars near the Sun.\n")
    body+='\n| Membership type | Matched candidates | Applied | Parallax veto | Newly placed |\n| --- | ---: | ---: | ---: | ---: |\n'
    for kind in ['cloud','globular','open']:
        selected=[g for g in groups if g['kind']==kind]
        body+=f"| {kind} | "+' | '.join(f"{sum(g[k] for g in selected):,}" for k in ['matched','applied','parallax_veto','newly_placed'])+' |\n'
    body+=('\nThe Cloud and cluster lists supply actual published member identities, not cone-based assignments. '
       'Cloud scores follow the published clean selection: finite S>0.01 within the corresponding classifier footprint '
       '(0.05-degree tolerance for rounded centres), with unavailable scores rejected. '
       'The cluster E/DR3 identities use the official DR4 neighbourhood table, requiring unambiguous probable matches '
       'at both endpoints, including non-member DR3 counterparts. Multi-host and Cloud/cluster conflicts are withheld.\n\n')
    body+=('Cloud members use dedicated DR4 Cloud GSP-Phot medians where finite, ordered and within broad host support '
       '(0.5–1.5 times the host-centre distance). Other accepted Cloud members use host-centred draws at 49.6/62.8 kpc '
       'with **assumed physical LOS depth sigmas of 2/6 kpc**. These depth widths are diagnostic assumptions, not measured '
       'individual distances or errors on the host mean. Native refit intervals remain in the input catalogue.\n\n')
    body+=('Globular mean distances and physical sizes come from the Baumgardt database; membership probabilities '
       'come from Vasiliev & Baumgardt EDR3. Confirmed open clusters use the existing Hunt & Reffert catalogue, with '
       'probability ≥0.9, tidal-radius membership and explicit cluster distance-quality cuts. Physical cluster depths '
       'use a conditional truncated Plummer model, while cluster mean-distance uncertainty remains a shared group '
       'uncertainty. Outer members beyond that physical model retain the published group point distance with depth '
       'explicitly unresolved. These positions are model-dependent membership placements.\n\n')
    body+=('A formal high-quality parallax at S/N≥10, explicit clear flag and 0<RUWE≤1.4 vetoes an override when it '
       'differs from the host parallax by more than five combined formal-error/group-support sigmas. No parallax '
       'zero-point calibration was invented. Every unmatched, rejected or non-member source retains its previous '
       'distance or explicit missing value. Stellar classification cuts and native directions/colours are unchanged.\n\n')
    body+=('The 60-kpc panels reproduce the preceding full model exactly on the left. The 160-kpc panels include '
       'the Clouds at their relocated distances, so removing nearby beams cannot silently discard those stars. '
       'Outside-camera sources are counted. There are no generated stars, completeness weights or spatial smoothing.\n\n')
    body+=('[Edge-on, 160 kpc](current-vs-membership-all-local-group-edge.png) · '
       '[Stellar-only comparison](current-vs-membership-stellar-galaxy-face.png) · '
       '[Per-group distance statistics](group-distance-statistics.json) · [Manifest](manifest.json) · '
       '[Independent full-image sparse-change verification](readback-verification.json).\n')
    (OUT/'results.md').write_text(body)


if __name__=='__main__':main()

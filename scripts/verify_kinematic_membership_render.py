#!/usr/bin/env python3
"""Verify inferred-member safeguards, replay full image deltas, publish results."""
import json
import time
import shutil
from collections import Counter
import numpy as np
import pyarrow.parquet as pq
import pyarrow as pa
from PIL import Image

from gaia_diagnostic_io import digest,save,now
from render_full_kinematic_memberships import ROOT,WORK,OUT,BASE,PUB,directions
from build_kinematic_memberships import score,array_dict
from starmaps.membership_render import sparse_delta
from starmaps.kinematic_membership import coordinates

PUBLIC=ROOT/'datasets/gaia-light-diagnostics/full-kinematic-membership-comparison'


def remaining_beams(overrides):
    root=ROOT/'datasets/gaia-light-diagnostics/residual-cloud-beams'
    m=json.loads((root/'extraction.json').read_text());ids=overrides['source_id'].to_numpy();dist=overrides['distance_kpc'].to_numpy()
    counts=np.zeros((2,2,2),dtype=np.int64) # cloud; before/after; all/other-parallax
    for item in m['files']:
        t=pq.read_table(root/item['file'],columns=['source_id','cloud','zone','corrected_distance_kpc','distance_origin'])
        a={n:t[n].to_numpy() for n in t.column_names};old=a['corrected_distance_kpc'];new=old.copy()
        pos=np.searchsorted(ids,a['source_id']);found=pos<len(ids);found[found]&=ids[pos[found]]==a['source_id'][found]
        new[found]=dist[pos[found]]
        for c in range(2):
            region=(a['cloud']==c)&(a['zone']<2)
            for j,r in enumerate([old,new]):
                beam=region&np.isfinite(r)&(r>=2)&(r<.8*[49.6,62.8][c])
                counts[c,j,0]+=int(beam.sum())
                counts[c,j,1]+=int((beam&(a['distance_origin']==2)&(~found if j else True)).sum())
    return {'definition':'Complete 8/5 degree cones; assigned distance 2–0.8 times host distance. Counts include genuine foreground.',
        'clouds':[{'name':name,'inner_beam_before':int(counts[c,0,0]),'inner_beam_after':int(counts[c,1,0]),
                  'uncorrected_other_parallax_beam_before':int(counts[c,0,1]),'uncorrected_other_parallax_beam_after':int(counts[c,1,1])}
                  for c,name in enumerate(['LMC','SMC'])]}


def main():
    while not (OUT/'images.json').exists():print('Waiting for completed full-catalogue images',flush=True);time.sleep(20)
    report=json.loads((OUT/'manifest.json').read_text());inference=json.loads((WORK/'inference-manifest.json').read_text())
    assert report['status']=='complete' and report['counts']['source_rows']==2000033276 and not report['source_sampling']
    assert report['baseline_both_cameras_both_views_both_populations_reproduce_published_membership_render_exactly']
    assert digest(OUT/'point-colour-counts.npy')==report['point_buffer_sha256']
    overrides=pq.read_table(WORK/'new-member-overrides.parquet');o=array_dict(overrides)
    assert digest(WORK/'new-member-overrides.parquet')==inference['override_sha256']
    assert len(overrides)==inference['counts']['new_members']==report['counts']['new_members']
    enriched={r['native_file']:r for r in json.loads((WORK/'enriched-manifest.json').read_text())['files']}
    models={g['host']['group_id']:json.loads((WORK/'models'/f"host-{g['host']['group_id']:05d}.json").read_text()) for g in inference['groups']}
    seen=np.zeros(len(overrides),dtype=bool)
    delta=np.lib.format.open_memmap(OUT/'delta-verification.work.npy',mode='w+',dtype=np.int32,shape=(2,2,2,7,1536,2048))
    checked=Counter()
    for index,item in enumerate(report['change_files']):
        assert digest(OUT/item['file'])==item['sha256'];t=pq.read_table(OUT/item['file']);a=array_dict(t)
        ids=a['source_id'];position=np.searchsorted(o['source_id'],ids)
        np.testing.assert_array_equal(o['source_id'][position],ids);assert not seen[position].any();seen[position]=True
        np.testing.assert_array_equal(a['applied_distance_kpc'],o['distance_kpc'][position])
        np.testing.assert_array_equal(a['group_id'],o['group_id'][position])
        record=enriched[item['native_file']];assert digest(WORK/record['file'])==record['sha256']
        native=pq.read_table(WORK/record['file']);ni=native['source_id'].to_numpy();where=np.searchsorted(ni,ids)
        np.testing.assert_array_equal(ni[where],ids);original=array_dict(native.take(pa.array(where)))
        assert np.all(original['published_group_id']==0)
        np.testing.assert_array_equal(original['ra'],a['ra']);np.testing.assert_array_equal(original['dec'],a['dec'])
        for gid in np.unique(a['group_id']):
            group=a['group_id']==gid;local={k:v[group] for k,v in original.items()};model=models[int(gid)];host=model['host'];v=model['validation']
            assert v['status']=='accepted' and v['heldout_member_recall']>=.5 and v['estimated_false_discovery_upper95']<=.05
            p,bf,allowed,selected,r=score(local,model)
            assert allowed.all() and selected.all() and np.all(r<=host['radius_deg'])
            np.testing.assert_allclose(p,o['conditional_host_score'][position[group]],rtol=1e-12,atol=1e-12)
            assert np.all(a['model_score'][group]>=model['threshold'])
            if host['kind']=='cloud':
                key='published_lmc_score' if gid==1 else 'published_smc_score';assert not np.isfinite(local[key]).any()
            else:
                centre=np.cos(np.deg2rad(r));rnew=a['applied_distance_kpc'][group];d=host['distance_kpc']
                radius=np.sqrt(np.maximum(0,rnew*rnew+d*d-2*rnew*d*centre))
                assert np.all(radius<=host['tidal_radius_pc']/1000+1e-6)
            # Independently express the precise-foreground veto in native units.
            clear=np.array([v is False or isinstance(v,(bool,np.bool_)) and not v for v in local['unreliable_astrometry']])
            strong=clear&(local['ruwe']>0)&(local['ruwe']<=1.4)&(local['parallax']/local['parallax_error']>=10)
            sigma=np.sqrt(local['parallax_error'].astype(float)**2+(host['support_kpc']/host['distance_kpc']**2)**2)
            assert not np.any(strong&(np.abs(local['parallax']-1/host['distance_kpc'])>5*sigma))
        sparse_delta(delta,directions(a['ra'],a['dec']),a['previous_distance_kpc'],a['applied_distance_kpc'],
                     a['stellar_selection'],a['colour_bin'],np.ones(len(t),dtype=bool))
        checked.update(assigned_sources=len(t))
        if index%20==0:print('Verified inferred-source policies and image changes',index+1,'/',len(report['change_files']),flush=True)
    assert seen.all()
    maps=np.load(OUT/'point-colour-counts.npy',mmap_mode='r')
    for pop in range(2):
        for cam in range(2):
            for view in range(2):
                for colour in range(7):
                    expected=maps[pop*2,cam,view,colour].astype(np.int64)+delta[pop,cam,view,colour]
                    assert (expected>=0).all() and np.array_equal(expected,maps[pop*2+1,cam,view,colour])
    delta.flush();del delta;(OUT/'delta-verification.work.npy').unlink()
    images=json.loads((OUT/'images.json').read_text())['images_sha256']
    for name,checksum in images.items():
        assert digest(OUT/name)==checksum
        with Image.open(OUT/name) as image:image.verify()
    beam=remaining_beams(overrides);save(OUT/'remaining-beam-counts.json',beam)
    proof={'status':'passed','verified_utc':now(),'source_rows':2000033276,'inferred_members_verified':len(overrides),
        'all_new_ids_unique_and_matched_to_exact_native_covariance_records':True,
        'all_selected_sources_replayed_through_their_validated_kinematic_models':True,
        'all_published_associations_and_vetoes_protected':True,
        'no_new_Cloud_assignments_of_sources_with_existing_Cloud_classifier_scores':True,
        'no_precise_contradictory_parallax_foreground_sources_assigned':True,
        'new_cluster_depths_within_physical_tidal_support':True,
        'all_image_pixels_equal_current_full_catalogue_plus_independently_rebuilt_new_member_changes':True,
        'images_verified':len(images),'manifest_sha256':digest(OUT/'manifest.json'),
        'inference_manifest_sha256':digest(WORK/'inference-manifest.json')}
    save(OUT/'readback-verification.json',proof)
    publish(report,inference,beam,proof,images)
    print(json.dumps({'verification':proof,'remaining_beams':beam},indent=2),flush=True)


def publish(report,inference,beam,proof,images):
    PUBLIC.mkdir(exist_ok=True)
    for name in images:shutil.copyfile(OUT/name,PUBLIC/name)
    for name in ['manifest.json','readback-verification.json','remaining-beam-counts.json','images.json']:
        shutil.copyfile(OUT/name,PUBLIC/name)
    shutil.copyfile(WORK/'inference-manifest.json',PUBLIC/'inference-manifest.json')
    training=json.loads((WORK/'training-manifest.json').read_text())
    save(PUBLIC/'distance-layer.json',{'format':'starmaps.kinematic-membership-alternative.v1','status':'verified diagnostic inference',
        'base_published_membership_manifest':str(PUB/'manifest.json'),'overrides':str(WORK/'new-member-overrides.parquet'),
        'override_sha256':inference['override_sha256'],'units':'kpc','id_type':'exact int64 Gaia DR4 source_id',
        'native_catalogue_measurements_unchanged':True})
    body='# Full Gaia comparison with extended astrometric memberships\n\n'
    body+='**All 2,000,033,276 retained main-source rows were rendered, without source sampling.** Left: current published memberships; right: the additional inferred-membership layer.\n\n'
    body+=('The complete previously verified catalogue buffers supply every unchanged source contribution. '
           'Every changed source is directly projected at its old and new distance, with exact removal/addition of its point contribution. '
           'The independent readback reconstructs those changes with a separate kernel and checks every output pixel. '
           'This reuses the full catalogue; it is not an individual-star sample.\n\n')
    body+='![Current versus extended memberships, 60 kpc](current-vs-extended-all-galaxy-face.png)\n\n'
    body+='![Wider edge-on comparison, 160 kpc](current-vs-extended-all-wide-edge.png)\n\n'
    body+=f"There are **{inference['counts']['new_members']:,} new model-inferred members**, including **{inference['counts']['new_members_fainter_than_g20_5']:,} fainter than G=20.5** and **{inference['counts']['new_members_missing_bp_or_rp']:,} with missing BP/RP** (overlapping counts).\n\n"
    body+='| Decision inside validated host supports | Sources |\n| --- | ---: |\n'
    for k,label in [('new_members','New inferred members'),('published_protected','Published associations protected'),
                    ('unresolved_host_support','Unresolved host support; current distance retained'),
                    ('foreground_or_no_host_evidence','Foreground / no host support; current distance retained'),
                    ('unusable_astrometry','Unusable astrometry; current distance retained')]:
        body+=f"| {label} | {inference['counts'][k]:,} |\n"
    body+='\nOutside these validated host supports, the existing catalogue placements are retained.\n\n'
    body+='| Placed population | Sources | Within 5 kpc of Sol |\n| --- | ---: | ---: |\n'
    for k,label in [('current_all','Current published memberships, all classifications'),('extended_all','With inferred memberships, all classifications'),('current_stars','Current fixed stellar selection'),('extended_stars','Same stellar selection with inferred memberships')]:
        m=report['metrics'][k];body+=f"| {label} | {m['rows']:,} | {100*m['within_5_kpc']/m['rows']:.4f}% |\n"
    body+='\n| Cloud direction | Other-parallax inner beam before | Remaining uncorrected other-parallax inner beam |\n| --- | ---: | ---: |\n'
    for g in beam['clouds']:body+=f"| {g['name']} | {g['uncorrected_other_parallax_beam_before']:,} | {g['uncorrected_other_parallax_beam_after']:,} |\n"
    body+='\nThe beam intervals are assigned distance 2–0.8 times the host distance in the complete 8°/5° direction cones; they include genuine foreground populations.\n\n'
    body+='| Host kind | New inferred members |\n| --- | ---: |\n'
    for kind in ['cloud','globular','open']:
        body+=f"| {kind} | {sum(g['new_members'] for g in inference['groups'] if g['host']['kind']==kind):,} |\n"
    body+=(f"\nOf 168 candidate host models (two Clouds and 166 clusters), **{training['accepted_models']} passed the held-out checks**. "
      'Other clusters retain their published memberships. Training uses deterministic bounded samples; inference evaluates every spatial candidate and the renderer reads the full two-billion-row catalogue.\n\n'
      'Membership uses proper motions, parallax and their full recovered Gaia covariance, with a fitted host-motion surface and an error-deconvolved, magnitude-conditioned local foreground mixture. BP/RP is not an inference requirement. '
      'The original distance estimates are not classifier inputs. New assignments require a validated score threshold (at least 0.95), a kinematic Bayes factor at least 3, and a conservative competing-host check. '
      'Published members and vetoes, existing Cloud classifier scores, explicit non-stellar classifications and strong contradictory parallaxes are protected. Ambiguous or unusable astrometry retains its previous distance.\n\n'
      'Model checks hold out known members and independent foreground astrometry injected at host-region positions. The member-score recall must reach 50%; the control false-positive fraction must not exceed 1%, and its upper-bound estimate of false discoveries must not exceed 5%. '
      'Cluster controls are beyond the adopted tidal boundary; stricter score cutoffs are tried without relaxing the purity rules. '
      'Noise-degraded known members provide a faint-error stress test; this is not faint-source ground truth or proof of individual membership. '
      'The measurement likelihood includes explicit diagnostic systematic floors of 0.02 mas in parallax and 0.03 mas/yr in proper motion, RUWE-based inflation, and another factor of two for astrometry not explicitly clear. '
      'These choices are model assumptions rather than newly calibrated Gaia errors.\n\n'
      'New Cloud distances are host-centred draws at 49.6/62.8 kpc with assumed physical LOS sigma 2/6 kpc. New cluster depths use the published host distance and truncated Plummer physical model. '
      'These are inferred placements, not newly measured distances. Source identities, directions, classification cuts and native colours remain unchanged. Exposure is identical between comparison panels.\n\n'
      '[Original → published → inferred comparison](original-published-extended-wide-edge.png) · '
      '[Stellar-only comparison](current-vs-extended-stellar-galaxy-face.png) · '
      '[Verification](readback-verification.json) · [Inference counts and per-host validation](inference-manifest.json) · [Sparse distance layer](distance-layer.json).\n')
    body+='\n[Methods and uncertainty assumptions](../../../docs/gaia_kinematic_membership_extension.md) · [Competing-score checks and saved model parameters](competing-score-verification.json).\n'
    (PUBLIC/'results.md').write_text(body)


if __name__=='__main__':main()

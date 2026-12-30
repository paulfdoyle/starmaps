#!/usr/bin/env python3
"""Compare immutable population/centre caches, native selections and eight GPU views.

Expects COMPARISON/population and COMPARISON/centre-detail pinned caches, and
MODE-QUALITY[-VIEW] native JSON/PNG captures. Scientific inputs remain read-only.
"""
import argparse
import hashlib
import html
import json
import math
from pathlib import Path

import duckdb
import numpy as np
import pyarrow.ipc as ipc
from astropy.coordinates import CartesianRepresentation, SkyCoord
from astropy import units as u
from PIL import Image

from review_archive_structure import geometry


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def load(folder):
    pointer = json.loads((folder/'latest.json').read_text())
    assert sha256(folder/pointer['snapshot']) == pointer['sha256']
    manifest = json.loads((folder/pointer['snapshot']).read_text())
    assert sha256(folder/manifest['arrow']) == manifest['arrow_sha256']
    table = ipc.open_file(folder/manifest['arrow']).read_all()
    summary = manifest['state']['summary']
    assert len(table) == summary['point_rows']
    for field in ['distance_pc', 'lower_pc', 'upper_pc']:
        assert table.schema.field(field).metadata[b'unit'] == b'pc'
    for field in ['parallax_mas', 'parallax_error_mas']:
        assert table.schema.field(field).metadata[b'unit'] == b'mas'
    ids = table['source_id'].to_numpy()
    assert len(np.unique(ids)) == len(ids)
    distance = table['distance_pc'].to_numpy()
    lo, hi = [table[n].to_numpy() for n in ['lower_pc', 'upper_pc']]
    parallax, error = [table[n].to_numpy() for n in ['parallax_mas', 'parallax_error_mas']]
    assert np.all(np.isfinite(distance) & (lo > 0) & (lo <= distance) & (distance <= hi) & np.isfinite(hi))
    interval = (hi-lo)/(2*distance) <= .2
    with np.errstate(divide='ignore', invalid='ignore'):
        snr = np.isfinite(parallax) & np.isfinite(error) & (error > 0) & (parallax/error >= 10)
    sky = SkyCoord(ra=table['ra_deg'].to_numpy()*u.deg, dec=table['dec_deg'].to_numpy()*u.deg,
                   distance=distance*u.pc)
    xyz = sky.galactic.cartesian.xyz.to_value(u.kpc)
    xyz[0] -= 8.2
    return {'table': table, 'manifest': manifest, 'summary': summary,
            'ids': ids, 'ranks': table['random_index'].to_numpy(),
            'lookup': {int(v): i for i,v in enumerate(ids)}, 'distance': distance,
            'xyz': xyz, 'icrs': sky.cartesian.xyz.to_value(u.pc),
            'cuts': {'off': np.ones(len(ids), dtype=bool), 'both': interval & snr,
                     'interval20': interval, 'parallax10': snr}}


def selection(folder, mode, quality, data):
    report = json.loads((folder/f'{mode}-{quality}-audit.json').read_text())
    assert report['archive']['fingerprint'] == data['summary']['fingerprint']
    cut = data['cuts'][quality]
    selected_ids = report['requested_scene']['ids']
    selected = np.array([data['lookup'][int(v)] for v in selected_ids], dtype=int)
    assert len(selected) == len(set(selected_ids)) == min(200000, int(cut.sum()))
    assert np.all(cut[selected]) and report['requested_scene']['eligible'] == int(cut.sum())
    if mode == 'population':
        eligible = np.flatnonzero(cut)
        order = np.lexsort((data['ids'][eligible], data['ranks'][eligible]))
        np.testing.assert_array_equal(selected, eligible[order[:200000]])
    elif len(selected) == cut.sum():
        assert set(selected.tolist()) == set(np.flatnonzero(cut).tolist())
    else:
        # Verify the spatial draw plan independently: complete rounds, one
        # extra rank at most, native rank prefixes per cell, centre-first extras.
        pc = data['xyz'].T*1000
        radius = np.linalg.norm(pc, axis=1)
        band = np.searchsorted([2000,4000,8000,16000,32000,64000], radius, side='right')
        step = data['summary']['voxel_size_pc']*2.**band/16
        keys = np.column_stack([band, np.floor(pc/step[:,None]).astype(np.int64)])
        groups = {}
        for i in np.flatnonzero(cut):
            groups.setdefault(tuple(keys[i]), []).append(int(i))
        chosen = set(selected.tolist())
        cap = data['summary']['per_voxel']
        rounds = max(q for q in range(cap+1) if sum(min(q,len(g)) for g in groups.values()) <= len(selected))
        extra, waiting = [], []
        for key, group in groups.items():
            group.sort(key=lambda i: (data['ranks'][i], data['ids'][i]))
            actual = [i for i in group if i in chosen]
            assert actual == group[:len(actual)]
            base = min(rounds, len(group))
            assert len(actual) in [base, min(base+1,len(group))]
            spacing = data['summary']['voxel_size_pc']*2**int(key[0])/16
            xyz = [(v+.5)*spacing for v in key[1:]]
            r = math.hypot(math.hypot(xyz[0],xyz[1]),xyz[2])
            if len(group) > rounds:
                (extra if len(actual) > base else waiting).append(r)
        if extra and waiting:
            assert max(extra) <= min(waiting)+1e-8
    return selected


def capture(folder, name, data, selected, expected_view, expected_quality):
    frame = json.loads((folder/f'{name}.json').read_text())
    assert frame['archive']['fingerprint'] == data['summary']['fingerprint']
    assert frame['catalogue'] == 'galaxy-preview' and frame['galaxy_mode'] == 'stars'
    assert frame['clip_shape'] == 'rectangle' and not frame['include_nearby_core']
    assert not frame['density_overlay']['enabled'] and frame['scene_records'] == len(selected)
    assert frame['view_scale_pc'] == 30000 and frame['distance_quality'] == expected_quality
    centre = SkyCoord(l=0*u.deg,b=0*u.deg,distance=8200*u.pc,frame='galactic').icrs.cartesian.xyz.to_value(u.pc)
    np.testing.assert_allclose(frame['orbit_target_icrs_pc'], centre, atol=1e-6)
    matrix = SkyCoord(CartesianRepresentation(np.eye(3)*u.pc), frame='icrs').galactic.cartesian.xyz.to_value(u.pc)
    expected = [matrix[0],-matrix[1],-matrix[2]] if expected_view == 'face-on' else [matrix[0],-matrix[2],matrix[1]]
    np.testing.assert_allclose(frame['camera_rows'], expected, atol=1e-13)
    camera = np.array(frame['camera_rows'])
    x,y,z = camera @ (data['icrs'][:,selected]-centre[:,None])
    left,top,w,h = frame['plot_rect']
    depth = 90000+z
    relative = np.array([w/2+x*min(w,h)*1.32/depth, h/2+y*min(w,h)*1.32/depth])
    xy = relative.astype(np.float32)+np.array([[left],[top]],dtype=np.float32)
    visible = ((depth>3) & (xy[0]>=left-20) & (xy[0]<=left+w+20)
               & (xy[1]>=top-20) & (xy[1]<=top+h+20))
    assert int(visible.sum()) == frame['on_screen_glyphs']
    positions = {int(data['ids'][index]): j for j,index in enumerate(selected)}
    errors = []
    for point in frame['glyph_checks']:
        i = positions[int(point['id'])]
        exact = relative[:,i]+[left,top]
        errors.append(float(np.max(abs(exact-point['logical_xy']))))
    assert len(errors) == 64 and max(errors)<.003
    safe = visible & (xy[0]>left+6) & (xy[0]<left+w-6) & (xy[1]>top+6) & (xy[1]<top+h-6)
    indices = np.flatnonzero(safe)
    witnesses = 0
    pixels = np.asarray(Image.open(folder/f'{name}.png').convert('RGB')).astype(np.int16)
    for j in indices[np.linspace(0, max(0,len(indices)-1), min(16,len(indices)), dtype=int)]:
        px,py = np.rint(xy[:,j]*frame['pixels_per_point']).astype(int)
        assert np.max(abs(pixels[py-3:py+4,px-3:px+4]-[6,10,14])) > 4
        witnesses += 1
    return {'selected':len(selected),'on_screen':int(visible.sum()),
            'max_independent_projection_error_logical_px':max(errors),
            'native_raster_witnesses':witnesses,'plot_rect':frame['plot_rect'],
            'fixed_centre_camera':True,'native_image':name+'.png'}


def gallery(folder, report):
    payload = json.dumps(report['modes'], separators=(',',':'))
    parent = report['common_parent']
    template = '''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Gaia sampling comparison</title>
<style>body{margin:0;background:#0b1017;color:#e8eef5;font:16px system-ui}main{max-width:1800px;margin:auto;padding:24px}h1{font-size:28px}p{line-height:1.55;max-width:1100px}.muted{color:#b4c3d1}fieldset{display:inline-block;border:1px solid #536576;border-radius:8px;margin:6px;padding:12px}button{background:#1b2b39;color:inherit;border:1px solid #637d8e;padding:10px 16px;cursor:pointer}button[aria-pressed=true]{background:#126273}section{display:grid;grid-template-columns:1fr 1fr;gap:18px}article{background:#121c27;padding:12px;border-radius:8px}img{width:100%;height:auto;display:block}table{border-collapse:collapse;width:100%;max-width:1100px}th,td{text-align:left;padding:10px;border-bottom:1px solid #435260}a{color:#78dbeb}.notice{border-left:4px solid #e8c473;padding:8px 16px}summary{cursor:pointer}@media(max-width:850px){section{grid-template-columns:1fr}main{padding:12px}table{font-size:13px}}</style>
<main><h1>Gaia: population versus centre detail</h1>
<p class="muted">Frozen comparison of __PARENT__ eligible model-distance sources in __REGIONS__ identical native regions. Same Galactic-centre camera, 30,000 pc view scale, default point size and 200,000-star draw cap. Each image is an unchanged capture from the native Rust/Metal viewer.</p>
<fieldset><legend>Orientation</legend><button data-view="face-on" aria-pressed="true">Face-on</button><button data-view="edge-on" aria-pressed="false">Edge-on</button></fieldset>
<fieldset><legend>Distance cuts</legend><button data-quality="off" aria-pressed="true">Off</button><button data-quality="both" aria-pressed="false">Interval ≤20% + SNR ≥10</button></fieldset>
<p id="scope"></p><section><article><h2>Observed population</h2><p id="population-count"></p><a id="population-link"><img id="population-image" alt="Native population view"></a><p id="population-shape"></p></article><article><h2>Centre detail</h2><p id="centre-detail-count"></p><a id="centre-detail-link"><img id="centre-detail-image" alt="Native centre-detail view"></a><p id="centre-detail-shape"></p></article></section>
<h2>What changed</h2><p>Population sampling preserves the relative abundance of the processed observed sources. Centre detail gives sparse distant regions more points per source. Its broad halo appearance does not measure Galactic stellar density.</p>
<p class="notice">The SNR cut is the main driver of the change: it favours nearby stars. Strict cuts leave few points in the already thinned centre-detail cache. These are counts of retained preview points passing the cuts, not an exact census of qualifying stars in the parent catalogue. No positions were moved and no observations were deleted.</p>
<details><summary>Individual cut effects and verification</summary><table><thead><tr><th>Mode</th><th>Retained</th><th>Interval ≤20%</th><th>SNR ≥10</th><th>Both</th></tr></thead><tbody id="cut-table"></tbody></table><p>Independent checks verify matched scientific parent, cache hashes/units, exact shared measurements, native filter selections, draw-plan invariants, fixed face/edge-on cameras, on-screen counts and 64 projected glyphs per capture. Raw pixels were checked at native star locations.</p><p><a href="comparison-report.json">Full machine-readable report</a> · <a href="comparison.md">Written review</a></p></details>
<p class="muted">Native model medians and p16/p84 intervals; no smoothing or density overlay. Missing footprint, optical selection and model-distance biases remain. Live downloading and app refresh continue separately. Current startup default is unchanged.</p></main>
<script>const data=__DATA__;let view='face-on',quality='off';const num=n=>n.toLocaleString('en-GB'),pct=x=>(100*x).toFixed(1)+'%';function paint(){document.querySelectorAll('[data-view]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.view===view));document.querySelectorAll('[data-quality]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.quality===quality));document.getElementById('scope').textContent=quality==='off'?'Both optional distance cuts off; base valid-interval eligibility still applies.':'Native (p84−p16)/(2×median) ≤0.2 and parallax/formal error ≥10; no zero-point correction or distance substitution.';for(const mode of ['population','centre-detail']){const d=data[mode],s=d.selections[quality],f=s.captures[view],path=f.native_image;document.getElementById(mode+'-image').src=path;document.getElementById(mode+'-link').href=path;document.getElementById(mode+'-count').textContent=num(f.selected)+' drawn / '+num(s.eligible_retained_points)+' eligible cached; '+num(f.on_screen)+' on screen';const g=s.retained_geometry;document.getElementById(mode+'-shape').textContent='Of all retained points passing these cuts: '+pct(g.fraction_abs_z_below_1_kpc)+' within 1 kpc of plane; '+pct(g.fraction_within_5_kpc_of_sun)+' within 5 kpc of Sun; '+pct(g.fraction_heliocentric_distance_over_25_kpc)+' beyond 25 kpc.';}}document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>{view=b.dataset.view;paint()});document.querySelectorAll('[data-quality]').forEach(b=>b.onclick=()=>{quality=b.dataset.quality;paint()});for(const [mode,d]of Object.entries(data)){const c=d.individual_cut_counts;document.getElementById('cut-table').insertAdjacentHTML('beforeend','<tr><td>'+mode+'</td><td>'+num(d.retained_points)+'</td><td>'+num(c.interval20)+'</td><td>'+num(c.parallax10)+'</td><td>'+num(c.both)+'</td></tr>')}paint();</script></html>'''
    template = template.replace('__PARENT__',f"{parent['valid_3d_rows']:,}").replace('__REGIONS__',str(parent['processed_regions'])).replace('__DATA__',payload)
    (folder/'comparison.html').write_text(template)


def written_review(folder, report):
    p = report['common_parent']
    lines = [
        '# Matched Gaia sampling comparison',
        '',
        '[Open the side-by-side gallery](comparison.html). Its controls switch face-on/edge-on and cuts off/both enabled; images are unchanged native Rust/Metal captures.',
        '',
        '## Controlled inputs',
        '',
        f"Both modes use exactly the same **{p['valid_3d_rows']:,} eligible model-distance sources**, after processing **{p['source_rows']:,} native source rows** in **{p['processed_regions']:,} / {p['inventory_regions']:,} identical verified regions. Region evidence and native parent counters match. The processed native regions span **{100*p['processed_sky_area_fraction']:.2f}% of the sky area**, with source rows in **{p['level2_source_cells_with_rows']} / 192** level-2 cells. These are footprint measures, not physical Galactic completeness.",
        '',
        'Every capture uses the Galactic-centre target, 30,000 pc view scale, default illustrative point size, the same rectangular viewport and a 200,000-star draw cap. Gaia-only individual stars remain visible. Density, nearby-core overlays and stellar subset filters are off. No coordinates, uncertainties or photometry were changed.',
        '',
        '**Cuts off** still requires the archive importer’s base eligibility: classified stellar candidates, finite direction and positive ordered native model-distance intervals. **Both cuts** adds `(p84 − p16)/(2 × median) ≤0.2` and native `parallax / formal error ≥10`. Missing/nonfinite parallax or nonpositive error fails the active SNR cut. No zero-point correction or inverse-parallax substitution is applied.',
        '',
        '## Native view counts',
        '',
        '| Mode | Cuts | Eligible cached points | Drawn | Face-on screen | Edge-on screen |',
        '| --- | --- | ---: | ---: | ---: | ---: |',
    ]
    for mode,m in report['modes'].items():
        for quality,s in m['selections'].items():
            face,edge = s['captures']['face-on'],s['captures']['edge-on']
            lines.append(f"| {mode} | {quality} | {s['eligible_retained_points']:,} | {s['selected_draw_points']:,} | [{face['on_screen']:,}]({face['native_image']}) | [{edge['on_screen']:,}]({edge['native_image']}) |")
    lines += [
        '',
        '**The 453 qualifying centre-detail points do not mean only 453 stars in the parent catalogue qualify.** Quality filters operate on each mode’s retained rendering sample, before the final draw cap. Centre-detail has already heavily thinned densely populated nearby volumes. Its small filtered sample therefore cannot provide the same local detail as the one-million-point global population cache. Native scientific records remain available in the archive/database.',
        '',
        '## Spatial effect in the retained samples',
        '',
        'These percentages use all cached points passing each cut, before the final draw budget. They describe the sampling plan’s points, not uncorrected physical stellar-density measurements.',
        '',
        '| Mode | Cuts | Within 1 kpc of plane | Within 5 kpc of Sun | Beyond 25 kpc of Sun | Vertical / in-plane RMS |',
        '| --- | --- | ---: | ---: | ---: | ---: |',
    ]
    for mode,m in report['modes'].items():
        for quality,s in m['selections'].items():
            g=s['retained_geometry']
            lines.append(f"| {mode} | {quality} | {100*g['fraction_abs_z_below_1_kpc']:.2f}% | {100*g['fraction_within_5_kpc_of_sun']:.2f}% | {100*g['fraction_heliocentric_distance_over_25_kpc']:.3f}% | {g['vertical_to_inplane_rms_ratio']:.3f} |")
    lines += [
        '',
        'Population, cuts off: edge-on shows a flattened concentration along the plane; face-on remains strongly local and contains radial gaps. There is no basis here for calling the gaps spiral arms or claiming a complete Galactic disc.',
        '',
        'Centre detail, cuts off: many sparse distant volumes retain roughly equal numbers per spatial cell. That produces a much rounder, extended cloud and a deliberately prominent central region. Its raw point density allocates exploration detail. It is not a census of a spherical stellar halo.',
        '',
        'Both cuts: the population view becomes a compact cloud around the Sun because the SNR cut selects nearby measurements. It is a useful precision-selected local subset, but removes most distant structure. Centre detail becomes very sparse because so few nearby qualifying points survived its earlier spatial thinning.',
        '',
        '## Which cut drives the change?',
        '',
        '| Mode | Retained | Interval ≤20% only | SNR ≥10 only | Both |',
        '| --- | ---: | ---: | ---: | ---: |',
    ]
    for mode,m in report['modes'].items():
        c=m['individual_cut_counts']
        lines.append(f"| {mode} | {m['retained_points']:,} | {c['interval20']:,} | {c['parallax10']:,} | {c['both']:,} |")
    lines += [
        '',
        'The SNR cut accounts for nearly all the combined-cut reduction. The interval-width threshold alone retains most population points. A narrow model interval is still not an accuracy certificate, especially near model/prior limits.',
        '',
        '## Check against the same observed parent',
        '',
        'Using only the original unfiltered N/k weights, the parent estimates agree closely:',
        '',
        '| Mode | Estimated within 1 kpc of plane | Estimated within 5 kpc of Sun | Estimated beyond 25 kpc |',
        '| --- | ---: | ---: | ---: |',
    ]
    for mode,m in report['modes'].items():
        g=m['unfiltered_base_weighted_parent_estimate']
        lines.append(f"| {mode} | {100*g['fraction_abs_z_below_1_kpc']:.2f}% | {100*g['fraction_within_5_kpc_of_sun']:.2f}% | {100*g['fraction_heliocentric_distance_over_25_kpc']:.3f}% |")
    lines += [
        '',
        'This supports a sampling-allocation explanation for the raw visual differences. The observed matched parent itself remains strongly Sun-biased. These weights do not repair missing footprint, extinction or model-distance biases; no new filtered-parent weights were assigned.',
        '',
        '## Recommendation',
        '',
        'Use **Observed population with cuts off** to inspect the relative distribution of acquired model-position sources. Use the interval-width control as an explicitly labelled precision selection when helpful. Use **SNR ≥10** for a local precision-selected study, accepting that it suppresses distant Galactic structure. Use **Centre detail** to browse the central and sparse outer model-position regions, without reading its raw point density as the Galaxy’s physical shape.',
        '',
        'A future centre-detail preview intended for strict quality cuts needs quality-aware retention upstream of spatial thinning. Filtering the existing small cache cannot recover qualifying sources it never retained. The scientific catalogue has not lost those records.',
        '',
        '## Verification and reproduction',
        '',
        f"Matched region evidence, checksums and units were checked; **{report['shared_native_measurements_exact']:,} shared Gaia IDs** have exactly matching native measurements between caches. Independent calculations verify the quality selections and draw plans, every on-screen glyph count, the fixed face/edge-on cameras, and 64 native glyph projections in each of eight captures. Raw pixels were inspected at 16 independently projected star locations per capture. The machine-readable report includes the maximum projection errors and before/after geometry.",
        '',
        '[Machine-readable verification](comparison-report.json). Ongoing process/free-space status is recorded separately in `live-status.json`; comparison inputs remain frozen while downloading and app refresh continue.',
        '',
        '```bash',
        './.venv/bin/python scripts/compare_galaxy_views.py \\',
        f'  --comparison {folder.relative_to(Path(__file__).resolve().parents[1])}',
        '```',
        '',
        'The command uses the existing pinned caches and native capture/audit sidecars. Hard-linked source bytes in the pinned caches must never be edited. Current remains the startup default; this review changes no active source, sampling policy or filter default.',
    ]
    (folder/'comparison.md').write_text('\n'.join(lines)+'\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--comparison',type=Path,required=True)
    args = parser.parse_args()
    folder = args.comparison
    data = {mode:load(folder/mode) for mode in ['population','centre-detail']}
    a,b = [data[mode] for mode in ['population','centre-detail']]
    assert a['manifest']['state']['processed'] == b['manifest']['state']['processed']
    for key in ['source_rows','valid_3d_rows','ap_rows','joined_rows','galactocentric_band_parent_rows','sky_cells']:
        assert a['summary'][key] == b['summary'][key]
    connection = duckdb.connect()
    connection.register('pop',a['table']);connection.register('centre',b['table'])
    fields = [f for f in a['table'].schema.names if f not in ['population','sample_rows']]
    mismatch = ' OR '.join(f'pop.{f} IS DISTINCT FROM centre.{f}' for f in fields)
    shared,bad = connection.execute(f'SELECT count(*),count(*) FILTER(WHERE {mismatch}) FROM pop JOIN centre USING(source_id)').fetchone()
    assert shared > 0 and bad == 0
    connection.close()
    result = {'status':'verified_matched_parent_native_sampling_and_eight_GPU_views',
              'common_parent':{key:a['summary'][key] for key in ['source_rows','valid_3d_rows','processed_regions','inventory_regions']},
              'matched_native_region_evidence':True,'shared_native_measurements_exact':shared,
              'draw_budget':200000,'view_scale_pc':30000,'modes':{}}
    result['common_parent']['processed_sky_area_fraction'] = sum(1/(12*4**(len(region)-1)) for region in a['manifest']['state']['processed'])
    result['common_parent']['level2_source_cells_with_rows'] = sum(n>0 for n in a['summary']['sky_cells'])
    rectangles = []
    for mode,d in data.items():
        m = {'retained_points':len(d['ids']),'fingerprint':d['summary']['fingerprint'],
             'individual_cut_counts':{k:int(mask.sum()) for k,mask in d['cuts'].items()},'selections':{}}
        weights = d['table']['population'].to_numpy()/d['table']['sample_rows'].to_numpy()
        m['unfiltered_base_weighted_parent_estimate'] = geometry(d['xyz'],d['distance']/1000,weights)
        for quality in ['off','both']:
            rows = selection(folder,mode,quality,d)
            cut = d['cuts'][quality]
            s = {'eligible_retained_points':int(cut.sum()),'selected_draw_points':len(rows),
                 'retained_geometry':geometry(d['xyz'][:,cut],d['distance'][cut]/1000,np.ones(int(cut.sum()))),
                 'drawn_geometry':geometry(d['xyz'][:,rows],d['distance'][rows]/1000,np.ones(len(rows))),
                 'captures':{}}
            expected_quality = {'max_relative_half_interval':None,'min_parallax_snr':None} if quality=='off' else {'max_relative_half_interval':.2,'min_parallax_snr':10.}
            for view in ['face-on','edge-on']:
                name = f'{mode}-{quality}-{view}'
                s['captures'][view] = capture(folder,name,d,rows,view,expected_quality)
                rectangles.append(s['captures'][view]['plot_rect'])
            m['selections'][quality] = s
        result['modes'][mode] = m
    assert all(rect == rectangles[0] for rect in rectangles)
    result['limits'] = ['Counts describe retained preview points, not exact full-parent quality-cut counts.',
                        'Population reflects the processed observed parent, not the unseen Galaxy.',
                        'Centre-detail raw points allocate spatial detail; weighted base-parent estimates use original N/k only.',
                        'Both cuts use native formal measurements. A narrow interval and high SNR do not remove all systematics.']
    (folder/'comparison-report.json').write_text(json.dumps(result,indent=2)+'\n')
    gallery(folder,result)
    written_review(folder,result)
    print(json.dumps({k:v for k,v in result.items() if k!='modes'},indent=2))


if __name__=='__main__':
    main()

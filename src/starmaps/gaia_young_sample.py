"""Auditable hot young-star tracer candidates; native measurements stay separate."""
from collections import OrderedDict
import json
from pathlib import Path
import hashlib
import fcntl

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import duckdb
from astropy.coordinates import SkyCoord
from astropy import units as u

from starmaps.catalog_download import utc_now
from starmaps.gaia_async import durable_json
from starmaps.gaia_young import WORK, guard, exact_left_join, quote
from starmaps.hipparcos_download import file_sha256

# These cuts are a declared project selection, informed by the published Gaia
# OB selection and DR4 quality guidance. They are not an ESA golden sample or
# a measurement of every star's age. They are frozen before inspecting the map.
SELECTION = {
    'version': 1, 'temperature_min_k': 10000., 'temperature_max_k': 50000.,
    'temperature_relative_uncertainty_max': .2, 'gsp_temperature_confirmation_k': 8000.,
    'gravity_min_log_cgs': 2.5, 'gravity_max_log_cgs': 4.75,
    'native_ruwe_max': 1.4, 'native_astrometric_gof_max': 3., 'visibility_periods_min': 9,
    'corrected_parallax_snr_min': 5., 'distance_half_interval_fraction_max': .2,
    'distance_consistency_sigma_max': 3., 'heliocentric_distance_max_pc': 5000.,
    'galactic_height_max_pc': 300., 'gsp_logposterior_spread_max': 20.,
    'younger_temperature_lower_proxy_k': 15000., 'model_age_upper_max_gyr': .2,
    'luminosity_filter': 'G + 5*log10(parallax_minus_tentative_bias_mas) - 10 < 2 + 1.8*(BP-RP)',
    'distance_method': 'native GSP-Phot; bias-corrected inverse-parallax comparison only',
    'quality_warning': 'Formal errors exclude some systematics; GSP-Phot intervals are underestimated. Native ages are model estimates, not verified individual youth.'}


def numeric(table, name):
    return table[name].to_numpy(zero_copy_only=False).astype(np.float64)


def strings(table, name):
    return np.asarray(table[name].to_pylist(), dtype=object)


def known_false(table, name):
    return np.asarray([v is False for v in table[name].to_pylist()], dtype=bool)


def ordered(value, lower, upper):
    return np.isfinite(value) & np.isfinite(lower) & np.isfinite(upper) & (lower <= value) & (value <= upper)


def select(table, rotation):
    """Return all cuts and derived quantities without altering native columns."""
    n = len(table)
    d, lo, hi = [numeric(table, 'a_'+s) for s in ['distance_gspphot', 'distance_gspphot_lower', 'distance_gspphot_upper']]
    ra, dec = [numeric(table, 's_'+s) for s in ['ra', 'dec']]
    t, dt, g = [numeric(table, s) for s in ['teff_esphs','teff_esphs_uncertainty','logg_esphs']]
    par, err, bias = [numeric(table, s) for s in ['s_parallax','s_parallax_error','q_tentative_parallax_bias']]
    corrected = par-bias
    snr = np.divide(corrected, err, out=np.full(n, np.nan), where=np.isfinite(err) & (err > 0))
    rel = np.divide(hi-lo, 2*d, out=np.full(n, np.nan), where=d > 0)
    ra_rad, dec_rad = np.deg2rad(ra), np.deg2rad(dec)
    unit = np.array([np.cos(dec_rad)*np.cos(ra_rad), np.cos(dec_rad)*np.sin(ra_rad), np.sin(dec_rad)])
    xyz = (rotation @ unit)*d
    xyz[0] -= 8200.
    gmag, bp, rp = [numeric(table, 's_'+s) for s in ['phot_g_mean_mag','phot_bp_mean_mag','phot_rp_mean_mag']]
    absolute_proxy = np.full(n, np.nan)
    valid_par = np.isfinite(corrected) & (corrected > 0)
    absolute_proxy[valid_par] = gmag[valid_par]+5*np.log10(corrected[valid_par])-10
    expected_par = np.divide(1000., d, out=np.full(n, np.nan), where=d > 0)
    discrepancy = np.divide(np.abs(corrected-expected_par), err, out=np.full(n, np.nan), where=err > 0)
    q_ag, q_aglo, q_aghi = [numeric(table, 'q_ag_gspphot'+s) for s in ['', '_lower', '_upper']]
    ag, agerr = [numeric(table, s) for s in ['ag_esphs','ag_esphs_uncertainty']]
    spread, accept = [numeric(table, 'q_'+s) for s in ['logpost_spread_gspphot','mcmcaccept_gspphot']]
    ruwe = numeric(table, 's_ruwe')
    c = SELECTION
    cuts = OrderedDict([
        ('best_hot_parameters', strings(table,'flags_esphs') == '0'),
        ('hot_temperature', np.isfinite(t) & (t > c['temperature_min_k']) & (t < c['temperature_max_k'])),
        ('temperature_precision', np.isfinite(dt) & (dt > 0) & (dt <= t*c['temperature_relative_uncertainty_max'])),
        ('gsp_temperature_confirmation', numeric(table,'a_teff_gspphot') > c['gsp_temperature_confirmation_k']),
        ('stellar_gravity', np.isfinite(g) & (g >= c['gravity_min_log_cgs']) & (g <= c['gravity_max_log_cgs'])),
        ('stellar_classification', numeric(table,'s_classprob_dsc_combmod_star') >= .9),
        ('native_spectral_class', np.isin(strings(table,'a_spectraltype_espels'), ['O','B','A'])),
        ('native_spectral_quality', np.isin(strings(table,'a_flags_espels_spectraltype'), ['1','2','3','4','7'])),
        ('direction_epoch', np.isfinite(ra) & (ra >= 0) & (ra < 360) & np.isfinite(dec) & (dec >= -90) & (dec <= 90) & (numeric(table,'s_ref_epoch') == 2017.5)),
        ('reliable_photometry', known_false(table,'s_unreliable_g_photometry')),
        ('reliable_astrometry', known_false(table,'s_unreliable_astrometry') & np.isfinite(ruwe) & (ruwe <= c['native_ruwe_max'])),
        ('astrometric_goodness_of_fit', np.isfinite(numeric(table,'sq_astrometric_gof_al')) & (numeric(table,'sq_astrometric_gof_al') <= c['native_astrometric_gof_max'])),
        ('visibility_periods', numeric(table,'q_visibility_periods_used') >= c['visibility_periods_min']),
        ('parallax_precision', np.isfinite(snr) & (snr >= c['corrected_parallax_snr_min'])),
        ('luminous_hot_star', np.isfinite(absolute_proxy) & np.isfinite(bp) & np.isfinite(rp) & (absolute_proxy < 2+1.8*(bp-rp))),
        ('ordered_model_distance', ordered(d,lo,hi) & (lo > 0) & (d > 0)),
        ('model_distance_precision', np.isfinite(rel) & (rel <= c['distance_half_interval_fraction_max'])),
        ('parallax_distance_consistency', np.isfinite(discrepancy) & (discrepancy <= c['distance_consistency_sigma_max'])),
        ('nearby_volume', np.isfinite(d) & (d <= c['heliocentric_distance_max_pc'])),
        ('disc_height', np.isfinite(xyz[2]) & (np.abs(xyz[2]) < c['galactic_height_max_pc'])),
        ('extinction_measurements', ordered(q_ag,q_aglo,q_aghi) & (q_ag >= -.1) & np.isfinite(ag) & (ag >= -.1) & np.isfinite(agerr) & (agerr >= 0)),
        ('gsp_fit_diagnostics', np.isfinite(spread) & (spread >= 0) & (spread <= c['gsp_logposterior_spread_max']) & np.isfinite(accept) & (accept > 0) & (accept < 1)),
        ('gsp_hot_library', np.isin(strings(table,'q_libname_gspphot'), ['A','OB']))])
    selected = np.logical_and.reduce(list(cuts.values()))
    other_quality = np.logical_and.reduce([v for k,v in cuts.items() if k != 'best_hot_parameters'])
    age, agelo, agehi = [numeric(table, 'q_age_gspphot'+s) for s in ['', '_lower', '_upper']]
    profiles = {'nearby_ob_candidates': selected,
                'younger_hot_candidates': selected & (t-dt > c['younger_temperature_lower_proxy_k']) & (numeric(table,'a_teff_gspphot') > 10000),
                'parallax_snr10': selected & (snr >= 10),
                'model_age_upper_200myr': selected & ordered(age,agelo,agehi) & (agelo >= 0) & (agehi <= c['model_age_upper_max_gyr']),
                'next_best_parameters': other_quality & (strings(table,'flags_esphs') == '1')}
    reasons = np.zeros(n, dtype=np.uint32)
    for bit, passed in enumerate(cuts.values()):
        reasons |= (~passed).astype(np.uint32) << bit
    alternative = np.divide(1000., corrected, out=np.full(n,np.nan), where=valid_par & (snr >= 5))
    derived = {'galactic_x_pc': xyz[0], 'galactic_y_pc': xyz[1], 'galactic_z_pc': xyz[2],
               'parallax_minus_tentative_bias_mas': corrected, 'corrected_parallax_snr': snr,
               'native_model_relative_half_interval': rel, 'parallax_model_discrepancy_sigma': discrepancy,
               'inverse_corrected_parallax_high_snr_pc': alternative, 'selection_failure_mask': reasons}
    for name in ['galactic_x_pc','galactic_y_pc','galactic_z_pc']:
        derived[name] = np.where(np.isfinite(d) & (d > 0) & cuts['direction_epoch'], derived[name], np.nan)
    return cuts, profiles, derived


def local_quality(root, base):
    """Recover DR4 goodness-of-fit already present in the immutable local store."""
    inputs = json.loads((root/'base/inputs.json').read_text())
    folder = root/'source-quality'
    folder.mkdir(exist_ok=True)
    fields = ['source_id', 'astrometric_gof_al', 'astrometric_sigma5d_max',
              'astrometric_params', 'astrometry_origin', 'g_photometry_origin',
              'winning_source_id_astro', 'winning_source_id_phot']
    done = []
    for number, item in enumerate(base['files'], 1):
        if not item['rows']:
            continue
        out = folder/Path(item['path']).name
        proof_path = out.with_suffix('.json')
        if proof_path.exists():
            proof = json.loads(proof_path.read_text())
            assert file_sha256(out) == proof['sha256']
            done.append(proof)
            continue
        guard(root, 32*1024**2)
        parent = pq.read_table(item['path'], columns=['source_id'])
        wanted = parent['source_id'].to_numpy()
        pieces = []
        evidence = inputs['archive'][item['region']]['source']
        for info in sorted(evidence, key=lambda p:p['id_min']):
            if info['id_max'] < wanted[0] or info['id_min'] > wanted[-1]:
                continue
            pf = pq.ParquetFile(info['path'])
            assert pf.metadata.num_rows == info['rows']
            for batch in pf.iter_batches(columns=fields, batch_size=65536, use_threads=False):
                ids = batch['source_id'].to_numpy()
                index = np.searchsorted(wanted, ids)
                keep = index < len(wanted)
                keep[keep] &= wanted[index[keep]] == ids[keep]
                if keep.any():
                    pieces.append(pa.Table.from_batches([batch]).filter(pa.array(keep)))
        schema = pq.read_schema(evidence[0]['path'])
        other = pa.concat_tables(pieces) if pieces else pa.Table.from_batches([], schema=pa.schema([schema.field(n) for n in fields]))
        result, matched = exact_left_join(parent, other, 'sq_')
        temp = out.with_suffix('.parquet.part')
        pq.write_table(result, temp, compression='zstd')
        assert result.equals(pq.read_table(temp), check_metadata=True)
        temp.replace(out)
        proof = {'region': item['region'], 'rows': len(result), 'matched': matched,
                 'path': str(out), 'sha256': file_sha256(out)}
        durable_json(proof_path, proof)
        done.append(proof)
        if number % 100 == 0:
            print(json.dumps({'phase':'local_quality','regions':number,'total':len(base['files'])}), flush=True)
    return done


def build_sample(root=WORK):
    root = Path(root).resolve()
    base_path, enrich_path = root/'base/manifest.json', root/'enrichment/manifest.json'
    base, enrich = [json.loads(p.read_text()) for p in [base_path, enrich_path]]
    assert base['status'] == enrich['status'] == 'verified'
    assert base['rows'] == enrich['parent_rows']
    output = root/'sample-v1'
    output.mkdir(exist_ok=True)
    with (root/'.sample.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        guard(root)
        if (output/'manifest.json').exists():
            old=json.loads((output/'manifest.json').read_text())
            assert old['status']=='verified'
            assert old['base_manifest_sha256']==file_sha256(base_path)
            assert old['enrichment_manifest_sha256']==file_sha256(enrich_path)
            assert old['selection_sha256']==file_sha256(output/'selection.json')
            assert json.loads((output/'selection.json').read_text())==SELECTION
            for item in old['files']:
                assert file_sha256(item['path'])==item['sha256']
            if not (root/'young-stars.duckdb').exists():
                publish_database(root,old)
            return old
        selection_path = output/'selection.json'
        if selection_path.exists():
            assert json.loads(selection_path.read_text()) == SELECTION
        else:
            durable_json(selection_path, SELECTION)
        local = {p['region']: p for p in local_quality(root, base)}
        parts = []
        for p in enrich['partitions']:
            assert file_sha256(p['path']) == p['sha256']
            parts.append(pq.read_table(p['path']))
        quality = pa.concat_tables(parts)
        import pyarrow.compute as pc
        quality = quality.take(pc.sort_indices(quality, sort_keys=[('source_id','ascending')])).combine_chunks()
        ids = quality['source_id'].to_numpy()
        assert len(ids) == base['rows'] and np.all(ids[1:] > ids[:-1])
        rotation = SkyCoord(x=[1,0,0]*u.pc, y=[0,1,0]*u.pc, z=[0,0,1]*u.pc,
                            representation_type='cartesian', frame='icrs').galactic.cartesian.xyz.to_value(u.pc)
        done = []
        counts = {}
        failed = {}
        waterfall = {}
        max_geometry_error = 0.
        sky_only = 0
        for item in base['files']:
            if not item['rows']:
                continue
            assert file_sha256(item['path']) == item['sha256']
            parent = pq.read_table(item['path'])
            # Every field in the enrichment is retained; fields from distinct
            # products stay visibly separate and keep original unit metadata.
            result, matches = exact_left_join(parent, quality, 'q_')
            assert matches == len(parent)
            sq = pq.read_table(local[item['region']]['path'])
            assert np.array_equal(parent['source_id'].to_numpy(), sq['source_id'].to_numpy())
            for f in sq.schema:
                if f.name != 'source_id':
                    result = result.append_column(f, sq[f.name])
            cuts, profiles, derived = select(result, rotation)
            remaining = np.ones(len(result), dtype=bool)
            for name, passed in cuts.items():
                failed[name] = failed.get(name,0)+int((~passed).sum())
                remaining &= passed
                waterfall[name] = waterfall.get(name,0)+int(remaining.sum())
            for name, selected in profiles.items():
                counts[name] = counts.get(name,0)+int(selected.sum())
                result = result.append_column(pa.field(name,pa.bool_(),metadata={'meaning':'Explicit candidate membership; see selection.json'}), pa.array(selected))
            for name, values in derived.items():
                unit = 'pc' if name.endswith('_pc') else 'mas' if name.endswith('_mas') else '1'
                if np.issubdtype(values.dtype, np.floating):
                    col = pa.array(values, mask=~np.isfinite(values), type=pa.float64())
                else:
                    col = pa.array(values)
                result = result.append_column(pa.field(name,col.type,metadata={'unit':unit,'meaning':'Derived diagnostic; native measurements unchanged'}), col)
            valid = np.isfinite(derived['galactic_x_pc'])
            sky_only += int((~valid).sum())
            chosen = np.flatnonzero(valid)[::max(1,int(valid.sum())//4)]
            if len(chosen):
                ref = SkyCoord(ra=numeric(result,'s_ra')[chosen]*u.deg,
                               dec=numeric(result,'s_dec')[chosen]*u.deg,
                               distance=numeric(result,'a_distance_gspphot')[chosen]*u.pc).galactic.cartesian.xyz.to_value(u.pc)
                ref[0] -= 8200.
                actual = np.array([derived['galactic_'+axis+'_pc'][chosen] for axis in ['x','y','z']])
                error = float(np.max(np.abs(actual-ref)))
                assert error < 1e-6
                max_geometry_error = max(max_geometry_error,error)
            target = output/Path(item['path']).name
            pending = target.with_suffix('.parquet.part')
            guard(root,result.nbytes*2+8*1024**2)
            pq.write_table(result,pending,compression='zstd')
            assert result.equals(pq.read_table(pending), check_metadata=True)
            pending.replace(target)
            done.append({'path':str(target),'region':item['region'],'rows':len(result),'sha256':file_sha256(target)})
            if len(done)%100 == 0:
                progress={'phase':'building_sample','regions':len(done),'parent_rows':sum(p['rows'] for p in done),
                          'profiles':counts,'updated_utc':utc_now()}
                durable_json(output/'progress.json',progress)
                print(json.dumps(progress),flush=True)
        manifest = {'format':'starmaps.gaia-young-sample.v1','status':'verified','created_utc':utc_now(),
                    'rows':sum(p['rows'] for p in done),'profiles':counts,'files':done,
                    'individual_cut_failures_nonexclusive':failed,'cumulative_selection_rows':waterfall,
                    'selection_failure_bits':list(cuts),'sky_only_or_missing_model_distance_rows':sky_only,
                    'max_independent_coordinate_error_pc':max_geometry_error,
                    'base_manifest_sha256':file_sha256(base_path),'enrichment_manifest_sha256':file_sha256(enrich_path),
                    'source_quality_files':list(local.values()),
                    'archive_inputs_sha256':file_sha256(root/'base/inputs.json'),
                    'selection_sha256':file_sha256(selection_path),
                    'label':'Verified native measurements and reproducible young-star tracer candidates; individual youth and spiral-arm assignments are not confirmed.'}
        assert manifest['rows'] == base['rows']
        durable_json(output/'manifest.json',manifest)
        publish_database(root,manifest)
        print(json.dumps({k:v for k,v in manifest.items() if k != 'files'},indent=2),flush=True)
        return manifest


def publish_database(root, manifest):
    path = root/'young-stars.pending.duckdb'
    if path.exists():
        path.unlink()  # Owned unpublished scratch DB; native inputs stay immutable.
    c = duckdb.connect(str(path))
    c.execute("SET memory_limit='2GB'")
    c.execute("SET max_temp_directory_size='2GB'")
    hot = json.loads((root/'hot/manifest.json').read_text())
    hot_paths = '['+','.join(quote(p['path']) for p in hot['files'])+']'
    c.execute('CREATE VIEW ap_hot_native AS SELECT * FROM read_parquet('+hot_paths+')')
    paths = '['+','.join(quote(p['path']) for p in manifest['files'])+']'
    c.execute('CREATE VIEW hot_parent_measurements AS SELECT * FROM read_parquet('+paths+')')
    for name in manifest['profiles']:
        c.execute('CREATE VIEW '+name+' AS SELECT * FROM hot_parent_measurements WHERE '+name)
    c.execute("CREATE VIEW catalogue_objects AS SELECT 'gaia-dr4' AS catalogue_id,source_id FROM ap_hot_native")
    c.execute('CREATE TABLE native_fields(product VARCHAR,field_name VARCHAR,native_unit VARCHAR,definition_json VARCHAR)')
    for field in hot['files'][0]['fields']:
        c.execute('INSERT INTO native_fields VALUES (?,?,?,?)',
                  ['gaiadr4.ap_hot',field['name'],field['unit'],json.dumps(field)])
    c.execute('CREATE TABLE provenance(key VARCHAR PRIMARY KEY,value VARCHAR)')
    c.execute('INSERT INTO provenance VALUES (?,?)',['sample_manifest',json.dumps(manifest)])
    c.execute('INSERT INTO provenance VALUES (?,?)',['selection',json.dumps(SELECTION)])
    n, unique = c.execute('SELECT count(*),count(DISTINCT source_id) FROM hot_parent_measurements').fetchone()
    assert n == unique == manifest['rows']
    n, unique = c.execute('SELECT count(*),count(DISTINCT source_id) FROM catalogue_objects').fetchone()
    assert n == unique == hot['rows']
    for name, count in manifest['profiles'].items():
        assert c.execute('SELECT count(*) FROM '+name).fetchone()[0] == count
    c.close()
    path.replace(root/'young-stars.duckdb')

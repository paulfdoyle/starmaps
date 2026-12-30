"""Reproducible, read-only Orion comparison; positional associations are candidates."""

import json
from html.parser import HTMLParser
from pathlib import Path
import warnings
import xml.etree.ElementTree as ET

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.ipc as ipc
import pyarrow.parquet as pq
from astropy import units as u
from astropy.coordinates import SkyCoord
from astropy.table import Table
from astropy.time import Time
from erfa import ErfaWarning

from starmaps.catalog import load_catalog
from starmaps.catalog_download import ROOT
from starmaps.catalogue_sources import DEFAULT_COLLECTION, select_catalogue
from starmaps.hipparcos_download import file_sha256
from starmaps.reference_catalog import DEFAULT_BSC_REFERENCE
from starmaps.viewer_catalogues import SIndex, load_imported_catalogue

OUTLINE = {27989: 'Betelgeuse', 24436: 'Rigel', 25336: 'Bellatrix', 27366: 'Saiph',
           26727: 'Alnitak', 26311: 'Alnilam', 25930: 'Mintaka'}
TARGETS = {**OUTLINE, 26207: 'Meissa', 26241: 'Hatysa', 22449: 'Tabit',
           25281: 'Eta Orionis', 26549: 'Sigma Orionis'}
REFERENCE_DIR = ROOT/'data/raw/reviews/orion'
REVIEW_DIR = ROOT/'data/processed/orion_comparison'
GAIA_COLUMNS = ['source_numeric_id', 'ra', 'dec', 'ref_epoch', 'parallax', 'parallax_error',
                'pmra', 'pmdec', 'phot_g_mean_mag', 'phot_bp_mean_mag', 'phot_rp_mean_mag',
                'unreliable_astrometry', 'unreliable_g_photometry', 'astrometry_origin',
                'g_photometry_origin', 'winning_source_id_astro', 'winning_source_id_phot',
                'external_eligible', 'review_disposition']


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unit_vectors(ra, dec):
    ra, dec = np.radians(ra), np.radians(dec)
    return np.column_stack((np.cos(dec)*np.cos(ra), np.cos(dec)*np.sin(ra), np.sin(dec)))


def angular_arcsec(a, b):
    return np.degrees(np.arctan2(np.linalg.norm(np.cross(a, b), axis=-1), np.sum(a*b, axis=-1)))*3600


def nearest_candidates(ra, dec, catalogue_ra, catalogue_dec, count=2):
    """No brightness or distance criterion, and no assertion of physical identity."""
    points = unit_vectors(catalogue_ra, catalogue_dec)
    result = []
    for point in unit_vectors(np.atleast_1d(ra), np.atleast_1d(dec)):
        order = np.argsort(points @ point)[-count:][::-1]
        result.append((order, angular_arcsec(points[order], point)))
    return result


def propagate_hipparcos(astrometry, year, scale):
    """Diagnostic angular propagation only; no distances or radial velocities assumed."""
    c = SkyCoord(ra=np.asarray(astrometry['ra_deg'])*u.deg,
                 dec=np.asarray(astrometry['dec_deg'])*u.deg,
                 pm_ra_cosdec=np.asarray(astrometry['pm_ra_cosdec_mas_per_year'])*u.mas/u.yr,
                 pm_dec=np.asarray(astrometry['pm_dec_mas_per_year'])*u.mas/u.yr,
                 obstime=Time(1991.25, format='jyear', scale='tt'))
    with warnings.catch_warnings():
        # ERFA warns that it supplies an artificial distance for angular-only
        # propagation. Do not retain that distance or claim a full space motion.
        warnings.filterwarnings('ignore', message='ERFA function "pmsafe".*', category=ErfaWarning)
        propagated = c.apply_space_motion(new_obstime=Time(year, format='jyear', scale=scale))
    return propagated.ra.deg, propagated.dec.deg


def analytic_projection(ra, dec, center_ra, center_dec, focal, center):
    """Independent equatorial gnomonic formula: east left, north up."""
    ra, dec, ra0, dec0 = map(np.radians, (ra, dec, center_ra, center_dec))
    depth = np.sin(dec0)*np.sin(dec) + np.cos(dec0)*np.cos(dec)*np.cos(ra-ra0)
    x = center[0] - focal*np.cos(dec)*np.sin(ra-ra0)/depth
    y = center[1] - focal*(np.cos(dec0)*np.sin(dec)-np.sin(dec0)*np.cos(dec)*np.cos(ra-ra0))/depth
    return np.column_stack((x, y)), depth


class LookupParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self.cells, self.parts = [], None, None

    def handle_starttag(self, tag, attrs):
        if tag == 'tr': self.cells = []
        if tag in ('td', 'th') and self.cells is not None: self.parts = []

    def handle_data(self, data):
        if self.parts is not None: self.parts.append(data)

    def handle_endtag(self, tag):
        if tag in ('td', 'th') and self.parts is not None:
            self.cells.append(' '.join(''.join(self.parts).split()))
            self.parts = None
        if tag == 'tr' and self.cells is not None:
            self.rows.append(self.cells)
            self.cells = None


def read_reference(name, root=REFERENCE_DIR):
    path = root/name
    metadata = json.loads(path.with_suffix('.source.json').read_text())
    http = metadata.get('http', metadata)
    if file_sha256(path) != http['sha256']:
        raise ValueError(f'Changed Orion reference: {path.name}')
    if path.suffix == '.vot':
        statuses = [e.get('value') for e in ET.parse(path).iter()
                    if e.tag.rsplit('}', 1)[-1] == 'INFO' and e.get('name') == 'QUERY_STATUS']
        if not statuses or any(value != 'OK' for value in statuses):
            raise ValueError(f'Incomplete Orion TAP reference: {statuses}')
        table = Table.read(path, format='votable')
        for column in list(table.colnames):
            if column != column.lower(): table.rename_column(column, column.lower())
        return table
    return path.read_text()


def gaia_region(source):
    batches = []
    with pa.memory_map(str(Path(source['cache'])/'stars.arrow'), 'r') as stream:
        reader = ipc.open_file(stream)
        for index in range(reader.num_record_batches):
            batch = reader.get_batch(index)
            ra = batch.column(batch.schema.get_field_index('ra')).to_numpy()
            dec = batch.column(batch.schema.get_field_index('dec')).to_numpy()
            mask = (ra >= 65) & (ra <= 100) & (dec >= -17) & (dec <= 25)
            if mask.any(): batches.append(batch.select(GAIA_COLUMNS).filter(pa.array(mask)))
    return pa.Table.from_batches(batches)


def clean(value):
    if isinstance(value, dict): return {str(k): clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)): return [clean(v) for v in value]
    if isinstance(value, np.ndarray): return clean(value.tolist())
    if isinstance(value, np.generic): return clean(value.item())
    if isinstance(value, float) and not np.isfinite(value): return None
    return value


def review(collection=DEFAULT_COLLECTION, references=REFERENCE_DIR):
    sources = {name: select_catalogue(name, collection) for name in ('legacy', 'hipparcos-1997', 'gaia-dr4')}
    old = load_catalog(sources['legacy']['path'])
    old_orion = old[(old.name_constellation == 'Ori') & (old.mag <= 6.5)].copy()
    normalized = Path(sources['hipparcos-1997']['normalized'])
    manifest = json.loads((normalized/'manifest.json').read_text())
    for kind in ('astrometry', 'photometry', 'source_measurements'):
        require(file_sha256(normalized/(kind+'.parquet')) == manifest['tables'][kind]['sha256'],
                f'Changed normalized Hipparcos {kind}')
    astro = pq.read_table(normalized/'astrometry.parquet').to_pandas()
    astro['hip'] = astro.source_key.str.rsplit('/').str[-1].astype(int)
    astro = astro.set_index('hip')
    photometry = pq.read_table(normalized/'photometry.parquet').to_pandas()
    photometry = photometry[photometry.band == 'JohnsonV'].copy()
    photometry['hip'] = photometry.source_key.str.rsplit('/').str[-1].astype(int)
    photometry = photometry.set_index('hip')
    native = pq.read_table(normalized/'source_measurements.parquet', filters=[('HIP', 'in', list(TARGETS))]).to_pylist()
    native = {int(row['HIP']): row for row in native}
    original_path = Path(manifest['source_snapshot'])/'hip_main.dat'
    raw_checks = []
    for line in original_path.read_text().splitlines():
        parts = line.split('|')
        hip_id = int(parts[1])
        if hip_id in TARGETS:
            row = native[hip_id]
            for index, field in ((5, 'Vmag'), (8, 'RAdeg'), (9, 'DEdeg'), (11, 'Plx'),
                                 (12, 'pmRA'), (13, 'pmDE'), (16, 'e_Plx')):
                require(float(parts[index]) == row[field], f'Native Hipparcos mismatch: {hip_id} {field}')
            raw_checks.append(hip_id)
    require(set(raw_checks) == set(TARGETS), 'Incomplete native Hipparcos targets')
    gaia = gaia_region(sources['gaia-dr4'])
    g_ra, g_dec = (gaia[name].to_numpy() for name in ('ra', 'dec'))
    g_ids = gaia['source_numeric_id'].to_numpy()
    g_by_id = {int(value): i for i, value in enumerate(g_ids)}
    cone = read_reference('anchor-cones.vot', references)
    checked_units = {}
    for field in ('ref_epoch', 'ra', 'dec', 'parallax', 'parallax_error', 'pmra', 'pmdec',
                  'phot_g_mean_mag', 'phot_bp_mean_mag', 'phot_rp_mean_mag'):
        cache_unit = u.Unit(gaia.schema.field(field).metadata[b'unit'].decode())
        require(cone[field].unit.to(cache_unit) == 1, f'Gaia unit scale mismatch: {field}')
        checked_units[field] = str(cache_unit)
    live_checks = 0
    for row in cone:
        source_id = int(row['source_id'])
        if source_id not in g_by_id:
            # Queries are deliberately unfiltered; most very faint neighbours
            # do not satisfy either of the acquired samples.
            require(np.ma.is_masked(row['phot_g_mean_mag']) or row['phot_g_mean_mag'] > 12,
                    f'Bright live Gaia record absent from acquired sample: {source_id}')
            continue
        stored = gaia.slice(g_by_id[source_id], 1).to_pylist()[0]
        for field in cone.colnames:
            if field == 'source_id': continue
            require(stored[field] == (None if np.ma.is_masked(row[field]) else row[field]),
                    f'Live Gaia field mismatch: {source_id} {field}')
        live_checks += 1
    special = read_reference('bright-source-astrometry.vot', references)
    regular_matches = read_reference('bright-matches-astrometry.vot', references)
    consolidated_matches = read_reference('bright-matches-main.vot', references)
    linked_ids = {int(value) for value in special['matched_source_id']
                  if not np.ma.is_masked(value) and int(value) > 0}
    require(set(int(value) for value in regular_matches['source_id']) == linked_ids,
            'Incomplete linked regular astrometry evidence')
    require(len(consolidated_matches) == 0, 'Linked bright-source ID now present in consolidated main table')
    require(all(int(value) == 3 for value in regular_matches['astrometric_params']),
            'Linked regular solution needs further review')
    parser = LookupParser()
    parser.feed(read_reference('bright-source-lookup.html', references))
    lookup = {int(row[1]): {'source_id': int(row[5]), 'estimated_g': float(row[4]), 'solution': row[6]}
              for row in parser.rows if len(row) == 7 and row[1].isdigit() and int(row[1]) in TARGETS}
    target_rows = []
    for hip_id, name in TARGETS.items():
        o = old[old.hip == hip_id].iloc[0]
        h = astro.loc[[hip_id]]
        ra2000, dec2000 = propagate_hipparcos(h, 2000, 'tt')
        ra2017, dec2017 = propagate_hipparcos(h, 2017.5, 'tcb')
        (indices, separation), = nearest_candidates(ra2017, dec2017, g_ra, g_dec)
        candidate = gaia.slice(int(indices[0]), 1).to_pylist()[0]
        is_match = float(separation[0]) <= 2
        p = photometry.loc[hip_id]
        h = h.iloc[0]
        n = native[hip_id]
        h_snr = n['Plx']/n['e_Plx']
        v1 = unit_vectors([o.ra_decdeg], [o.dec_decdeg])[0]
        hip_vector = unit_vectors([h.ra_deg], [h.dec_deg])[0]
        corrected = unit_vectors(ra2000, dec2000)[0]
        item = {'hip': hip_id, 'name': name, 'outline': hip_id in OUTLINE,
                'current': {'v_mag': o.mag, 'ra_deg': o.ra_decdeg, 'dec_deg': o.dec_decdeg,
                            'distance_pc': o.dist, 'spectral_class': int(o.C)},
                'hipparcos': {'v_mag': p.magnitude, 'scope': p.scope, 'component_label': p.component_label,
                              'variability_flag': n['VarFlag'], 'hp_min': n['HPmin'], 'hp_max': n['Hpmax'],
                              'ra_deg': h.ra_deg, 'dec_deg': h.dec_deg, 'parallax_mas': n['Plx'],
                              'parallax_error_mas': n['e_Plx'], 'snr': h_snr,
                              'approved_distance_pc': 1000/n['Plx'] if h_snr >= 10 else None},
                'position': {'current_to_native_hip_arcsec': angular_arcsec(v1, hip_vector),
                             'current_to_hip_at_j2000_arcsec': angular_arcsec(v1, corrected),
                             'current_to_native_gaia_arcsec': angular_arcsec(v1, unit_vectors([candidate['ra']], [candidate['dec']])[0]) if is_match else None,
                             'hip_to_2017_expected_motion_arcsec': angular_arcsec(hip_vector, unit_vectors(ra2017, dec2017)[0])},
                'gaia_candidate': {'associated_within_2_arcsec': is_match,
                                   'hip_propagated_separation_arcsec': float(separation[0]),
                                   'second_candidate_separation_arcsec': float(separation[1]),
                                   'record': candidate,
                                   'second_record': gaia.slice(int(indices[1]), 1).to_pylist()[0]}}
        if hip_id in lookup:
            info = lookup[hip_id]
            require(not np.any(g_ids == info['source_id']), 'Unexpected VBS source in acquired main sample')
            r = special[special['source_id'] == info['source_id']]
            require(len(r) == 1 and int(r['astrometric_params'][0]) == 3, 'Unexpected bright-source solution')
            require(np.ma.is_masked(r['parallax'][0]), 'Unexpected bright-source parallax')
            item['separate_gaia_bright_product'] = {**info, 'astrometric_params': 3,
                'ra_deg': float(r['ra'][0]), 'dec_deg': float(r['dec'][0]),
                'matched_source_id': None if np.ma.is_masked(r['matched_source_id'][0]) else int(r['matched_source_id'][0]),
                'photometry': 'G estimated from Hipparcos colour relations; not measured Gaia G'}
            require(not is_match, 'Ambiguous regular/very-bright match requires review')
        target_rows.append(item)
    # Full boundary membership counts are native-band counts, not crossmatches.
    counts = {'legacy': len(old_orion)}
    hip_orion_rows = None
    for name in ('hipparcos-1997', 'gaia-dr4'):
        rows = load_imported_catalogue(name, collection).scene('sky', 100, 20000).rows
        counts[name] = int(np.count_nonzero(rows[:, SIndex.CONSTELLATION] == 'Ori'))
        if name == 'hipparcos-1997':
            hip_orion_rows = rows[rows[:, SIndex.CONSTELLATION] == 'Ori']
    old_ids = set(old_orion.hip.astype(int))
    hip_ids = set(int(value) for value in hip_orion_rows[:, SIndex.HIP])
    shared = old_ids & hip_ids
    require(all(abs(float(old_orion[old_orion.hip == hip_id].mag.iloc[0]) -
                          float(photometry.loc[hip_id].magnitude)) < 1e-12 for hip_id in shared),
            'Unexpected Orion V difference requires review')
    membership = {'shared_exact_hip_ids': sorted(shared),
                  'current_only_internal_ids': sorted(old_ids - hip_ids),
                  'hipparcos_only': [{'hip': int(row[SIndex.HIP]), 'v_mag': float(row[SIndex.MAGNITUDE])}
                                     for row in hip_orion_rows if int(row[SIndex.HIP]) not in old_ids],
                  'shared_v_magnitudes_agree': True}
    associations = []
    for _, o in old_orion.iterrows():
        hip_id = int(o.hip)
        exact_hip = hip_id in astro.index
        if exact_hip:
            h = astro.loc[[hip_id]]
            ra, dec = propagate_hipparcos(h, 2017.5, 'tcb')
        else:
            ra, dec = np.array([o.ra_decdeg]), np.array([o.dec_decdeg])
        (indices, sep), = nearest_candidates(ra, dec, g_ra, g_dec)
        candidate = gaia.slice(int(indices[0]), 1).to_pylist()[0]
        associations.append({'hr': int(o.hr), 'hip_or_internal_id': hip_id, 'name': o.proper,
                             'current_v': o.mag, 'hip_v': float(photometry.loc[hip_id].magnitude) if exact_hip else None,
                             'hip_match': 'exact HIP ID' if exact_hip else 'no HIP ID; unpropagated position',
                             'gaia_candidate_id': candidate['source_numeric_id'], 'separation_arcsec': float(sep[0]),
                             'second_separation_arcsec': float(sep[1]), 'gaia_g': candidate['phot_g_mean_mag'],
                             'association': 'candidate within 2 arcsec' if sep[0] <= 2 else 'no association',
                             'gaia_sky_visible': bool(sep[0] <= 2 and candidate['phot_g_mean_mag'] <= 6.5)})
    paths = [Path(sources['legacy']['path']), DEFAULT_BSC_REFERENCE, Path(collection), original_path,
             normalized/'astrometry.parquet', normalized/'photometry.parquet', normalized/'source_measurements.parquet']
    paths += [p for p in references.iterdir() if p.is_file()]
    inputs = {str(p.relative_to(ROOT)): file_sha256(p) for p in paths}
    return clean({'status': 'verified_orion_measurement_comparison', 'center_icrs_deg': [84., -2.],
                  'native_boundary_bright_counts': counts, 'hipparcos_current_membership': membership,
                  'named_targets': target_rows,
                  'current_orion_positional_candidates': associations,
                  'checks': {'original_hipparcos_rows_compared': len(raw_checks), 'live_gaia_rows_compared': live_checks,
                             'live_gaia_fields_compared': len(cone.colnames)-1,
                             'live_gaia_units_compared': checked_units,
                             'linked_regular_astrometry_rows_checked': len(regular_matches),
                             'linked_consolidated_main_rows': len(consolidated_matches),
                             'separate_bright_positions_confirmed': len(special)},
                  'catalogue_cache_hashes': {k: v.get('cache_sha256') for k, v in sources.items() if k != 'legacy'},
                  'inputs_sha256': inputs,
                  'limits': ['Positional candidates are not a physical crossmatch; binaries and components need review.',
                             'Proper-motion propagation is diagnostic, angular only; the app retains native epochs.',
                             'Native V and G are not interchangeable; lookup-table G estimates are not Gaia measurements.',
                             'Internal checks and agreement do not certify every catalogue measurement as true.']})

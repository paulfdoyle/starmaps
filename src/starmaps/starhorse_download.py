"""Bounded, release-pinned StarHorse/APOGEE sample with complete index evidence.

VizieR ASU success has a `matches` count and can omit QUERY_STATUS. This parser
is separate from TAP: it rejects every warning/overflow/error, requires source
identity, one embedded table and an exact matches count, then checks membership.
"""
from collections import Counter, defaultdict
from contextlib import contextmanager
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import tempfile
from urllib.parse import urlencode
import xml.etree.ElementTree as ET

from astropy import units as u
from astropy.io.votable import parse as parse_votable
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from starmaps import acquisition_budget as allocation
from starmaps.catalog_download import utc_now
from starmaps.gaia_download import save_json
from starmaps.gaia_galaxy import disk_guard, require
from starmaps.hipparcos_download import file_sha256
from starmaps.normalized_catalog import native_values
from starmaps.tap_client import TapClient, local_name

GIB, MIB = 1024**3, 1024**2
BASE = 'https://vizier.cfa.harvard.edu'
CATALOGUE = 'J/A+A/673/A155/apogee17'
IVOID = 'ivo://cds.vizier/j/a+a/673/a155'
RELEASE = 'StarHorse 2023 corrected / APOGEE DR17 / VizieR corrected 19-Jul-2023'
DOCUMENTATION = 'https://cdsarc.cds.unistra.fr/viz-bin/ReadMe/J/A%2BA/673/A155?format=html&tex=true'
EXPECTED_ROWS = 562424
WORK, OUTPUT = allocation.STARHORSE_WORK, allocation.STARHORSE_OUTPUT
INDEX_FIELDS = ('recno', 'APOGEE', 'GaiaEDR3', 'GLON', 'GLAT', 'Dist50')
FIELDS = ('recno', 'APOGEE', 'ASPCAP', 'GaiaEDR3', 'GLON', 'GLAT',
          'Mass16', 'Mass50', 'Mass84', 'Teff16', 'Teff50', 'Teff84',
          'logg16', 'logg50', 'logg84', 'Met16', 'Met50', 'Met84',
          'Dist05', 'Dist16', 'Dist50', 'Dist84', 'Dist95',
          'AV05', 'AV16', 'AV50', 'AV84', 'AV95',
          'Age05', 'Age16', 'Age50', 'Age84', 'Age95',
          'InputFlag', 'OutputFlag', 'AgeFlag', 'AgeInOut')
STRINGS = {'APOGEE', 'ASPCAP', 'InputFlag', 'OutputFlag', 'AgeFlag', 'AgeInOut'}
SHELL_EDGES_KPC = (0., .3, 1., 3., 6., 10., 16., 25., 50.)  # Last shell is open.
LONGITUDE_BINS, SIN_LATITUDE_BINS = 24, 8
SKY_CELLS = LONGITUDE_BINS*SIN_LATITUDE_BINS
MAX_STRATA = (SKY_CELLS+1)*(len(SHELL_EDGES_KPC)+1)  # Include held directions/distances.
INDEX_MAX_BYTES, BATCH_MAX_BYTES, BATCH_ROWS = 128*MIB, 2*MIB, 256


@contextmanager
def locked(work):
    with (work/'.lock').open('w') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def budget(work, output, pending=0, *, max_bytes=GIB, reserve=100*GIB, coordinate_gaia=True):
    require(0 < max_bytes <= GIB and reserve >= 0, 'StarHorse allocation must be at most 1 GiB')
    result = disk_guard(work, output, pending, max_bytes=max_bytes, reserve=reserve)
    if coordinate_gaia:
        allocation.require_gaia_allocation()
        gaia_used = sum(p.stat().st_size for root in (allocation.GAIA_WORK, allocation.GAIA_OUTPUT)
                        if root.exists() for p in root.rglob('*') if p.is_file())
        combined=allocation.policy()['combined_cap_bytes']
        require(gaia_used+result['retained_bytes']+pending <= combined,
                'Combined Gaia/StarHorse byte cap reached')
        result['gaia_retained_bytes'] = gaia_used
        result['combined_cap_bytes'] = combined
    return result


def plan(quota=8, *, work=WORK, output=OUTPUT, max_bytes=GIB, reserve=100*GIB):
    require(type(quota) is int and 1 <= quota <= 32, 'Quota must be an integer from 1 to 32')
    require(max_bytes > 0 and max_bytes <= GIB and reserve >= 0, 'Invalid StarHorse disk allocation')
    work, output = Path(work), Path(output)
    work.mkdir(parents=True, exist_ok=True); output.mkdir(parents=True, exist_ok=True)
    maximum = MAX_STRATA*quota
    # Two full thin-index responses, batch raw caps, typed data, metadata and
    # immutable publication copies. Actual writes are independently guarded.
    estimate = 2*(2*INDEX_MAX_BYTES+math.ceil(maximum/BATCH_ROWS)*BATCH_MAX_BYTES+maximum*512+4*MIB)
    require(estimate <= max_bytes, 'Conservative StarHorse plan exceeds its allocated byte cap; reduce quota')
    retained = disk_guard(work, output, max_bytes=max_bytes, reserve=reserve)['retained_bytes']
    remaining = max(0, estimate-retained)
    disk = disk_guard(work, output, remaining, max_bytes=max_bytes, reserve=reserve)
    shared = allocation.policy()
    return {'format': 'starmaps.starhorse-apogee-work', 'version': 1, 'release': RELEASE,
        'catalogue': CATALOGUE, 'base_url': BASE, 'expected_parent_rows': EXPECTED_ROWS,
        'documentation': DOCUMENTATION, 'bibliography': '2023A&A...673A.155Q; 2023A&A...676C...6Q',
        'data_doi': '10.17876/data/2023_1', 'mirror_doi': '10.26093/cds/vizier.36730155',
        'quota_per_stratum': quota, 'maximum_sample_rows': maximum, 'batch_rows': BATCH_ROWS,
        'fields': list(FIELDS), 'index_fields': list(INDEX_FIELDS),
        'grid': {'frame': 'Galactic', 'longitude_bins': LONGITUDE_BINS, 'sin_latitude_bins': SIN_LATITUDE_BINS,
                 'sky_cells': SKY_CELLS, 'distance_shell_lower_edges_kpc': list(SHELL_EDGES_KPC),
                 'last_shell': '50 kpc and above', 'held_direction_cell': -1, 'held_distance_shell': 9},
        'sampling': 'Smallest SHA256(release|APOGEE|native GaiaEDR3|recno) per populated cell/distance shell; fixed pseudorandom record sample',
        'selection_scope': 'Entire published APOGEE DR17 StarHorse footprint; no magnitude, parallax, output-flag or distance-quality cut',
        'identity': 'recno is a VizieR row locator only; retain APOGEE, ASPCAP and exact native GaiaEDR3 identifiers; no DR4 ID conversion',
        'distance_method': 'StarHorse Bayesian spectro-photo-astrometric posterior; native kpc; 5/16/50/84/95 percentiles',
        'coordinate_epoch': 'Not specified by this export; Galactic directions retained without epoch propagation',
        'native_unit_notes': {'Met16/50/84': 'VOTable has no unit; published ReadMe uses logarithmic [-]; retained without assigning a new numeric unit',
                              'logg16/50/84': 'Source logarithmic cm s^-2 units retained'},
        'phase': 'planned', 'partitions': [], 'disk': disk, 'estimated_maximum_retained_bytes': estimate,
        'estimated_additional_bytes': remaining,
        'parallel_allocation': {'gaia_cap_gib': shared['gaia']['cap_bytes']/GIB,
                                'starhorse_cap_gib': shared['starhorse']['cap_bytes']/GIB,
                                'combined_cap_gib': shared['combined_cap_bytes']/GIB,
                                'gaia_reserve_gib': shared['gaia']['reserve_bytes']/GIB,
                                'minimum_free_gib': shared['reserve_bytes']/GIB,
                                'preview_cap_gib': shared['preview_cap_bytes']/GIB}}


def read_asu(path, *, catalogue=None, ivoid=None):
    """Read one complete ASU table, checking its explicit catalogue identity."""
    catalogue = CATALOGUE if catalogue is None else catalogue
    ivoid = IVOID if ivoid is None else ivoid
    infos, tables, coordinates = [], [], []
    try:
        for event, element in ET.iterparse(path, events=('start', 'end')):
            name = local_name(element.tag)
            if event == 'start':
                if name == 'INFO': infos.append(dict(element.attrib))
                if name == 'TABLE': tables.append(dict(element.attrib))
                if name == 'COOSYS': coordinates.append(dict(element.attrib))
                if name == 'STREAM' and any(local_name(k) == 'href' for k in element.attrib):
                    raise ValueError('External ASU streams are not accepted')
            elif name in ('TR', 'STREAM'):
                element.clear()
    except ET.ParseError as error:
        raise ValueError('Malformed or truncated ASU VOTable') from error
    require(len(tables) == 1 and tables[0].get('name') == catalogue, 'Wrong ASU catalogue/table identity')
    require(any(i.get('name') == 'ivoid' and i.get('value') == ivoid for i in infos), 'Wrong ASU catalogue IVOID')
    require(any(i.get('name') == 'service_protocol' and i.get('value') == 'ASU' for i in infos), 'Missing ASU protocol declaration')
    require(not any(i.get('name', '').lower() in ('warning', 'error') or
            (i.get('name', '').upper() == 'QUERY_STATUS' and i.get('value', '').upper() != 'OK') for i in infos),
            'ASU warning/error/overflow; result is incomplete')
    counts = [i['value'] for i in infos if i.get('name') == 'matches']
    require(len(counts) == 1 and counts[0].isdigit(), 'Missing or ambiguous ASU matches count')
    votable = parse_votable(path)
    native = votable.get_first_table()
    table = native.to_table(use_names_over_ids=True)
    require(len(table) == int(counts[0]), 'ASU matches count differs from returned rows')
    fields = []
    for field in native.fields:
        if field.datatype in ('char', 'unicodeChar') and table[field.name].dtype.kind == 'O':
            table.replace_column(field.name, table[field.name].astype(str))
        item = {'name': field.name, 'id': field.ID, 'datatype': field.datatype, 'arraysize': field.arraysize,
                'unit': str(field.unit) if field.unit else None, 'ucd': field.ucd,
                'utype': field.utype, 'description': field.description}
        table[field.name].meta['votable_field'] = item
        fields.append(item)
    table.meta['asu_source'] = {'infos': infos, 'coordinates': coordinates, 'table': tables[0]}
    return table, fields


def validate_schema(table, fields=FIELDS):
    require(table.colnames == list(fields), 'Changed StarHorse columns/order')
    for name in fields:
        col = table[name]
        kind = 'iu' if name in ('recno', 'GaiaEDR3') else 'US' if name in STRINGS else 'f'
        require(col.dtype.kind in kind, 'Wrong native StarHorse type: '+name)
        unit = ('deg' if name in ('GLON', 'GLAT') else 'kpc' if name.startswith('Dist') else
                'solMass' if name.startswith('Mass') else 'K' if name.startswith('Teff') else
                'mag' if name.startswith('AV') else 'Gyr' if name.startswith('Age') and name not in STRINGS else None)
        if name.startswith('logg'):
            require(str(col.unit) == 'log(cm.s**-2)', 'Wrong logarithmic gravity unit')
        elif unit:
            require(col.unit is not None and col.unit.to(u.Unit(unit)) == 1, 'Wrong native unit scale: '+name)
        else:
            require(col.unit is None or col.unit == u.dimensionless_unscaled, 'Unexpected StarHorse unit: '+name)
    require(table['GaiaEDR3'].dtype.itemsize == 8, 'GaiaEDR3 IDs must remain exact 64-bit integers')
    require(not np.ma.getmaskarray(table['recno']).any() and np.all(table['recno'] > 0), 'Invalid native row locator')
    ids = list(map(int, table['recno']))
    require(len(ids) == len(set(ids)), 'Duplicate StarHorse row locator')
    require(not np.ma.getmaskarray(table['APOGEE']).any() and all(str(v).strip() for v in table['APOGEE']), 'Missing APOGEE identity')


def export(client, work, name, fields, limit, guard, *, recnos=None, max_bytes=INDEX_MAX_BYTES):
    params = {'-source': CATALOGUE, '-out': ','.join(fields), '-out.max': str(limit)}
    if recnos is not None:
        params['recno'] = ','.join(map(str, recnos))
    url = BASE+'/viz-bin/votable?'+urlencode(params)
    path, meta = work/(name+'.vot'), work/(name+'.source.json')
    if path.exists() and not meta.exists():
        # A GET can be repeated safely, but retain the unreceipted original.
        orphan = path.with_suffix('.unreceipted.vot')
        require(not orphan.exists(), 'Repeated unreceipted ASU result; inspect checkpoint')
        os.replace(path, orphan)
    if not path.exists():
        guard(max_bytes+MIB)
        info = client.download(url, path, max_bytes=max_bytes)
        save_json(meta, {'params': params, 'http': info})
    receipt = json.loads(meta.read_text())
    require(receipt['params'] == params and file_sha256(path) == receipt['http']['sha256']
            and path.stat().st_size == receipt['http']['bytes'], 'Changed StarHorse export/checkpoint: '+name)
    table, metadata = read_asu(path)
    validate_schema(table, fields)
    return table, metadata, receipt


def native_arrow(table, metadata, receipt):
    arrays = [native_values(table, name) for name in table.colnames]
    fields = [pa.field(name, array.type, metadata={
        'unit': str(table[name].unit) if table[name].unit is not None else '1',
        'native_unit_json': json.dumps(str(table[name].unit) if table[name].unit is not None else None),
        'description': table[name].description or '',
        'source_metadata_json': json.dumps(table[name].meta, sort_keys=True)})
        for name, array in zip(table.colnames, arrays)]
    return pa.Table.from_arrays(arrays, schema=pa.schema(fields, metadata={
        'format': 'starmaps.starhorse-native', 'version': '1', 'source_table': CATALOGUE,
        'release': RELEASE, 'frame': 'Galactic', 'reference_epoch': 'unspecified by source export',
        'gaia_id_release': 'EDR3, as labelled by native catalogue; not DR4',
        'source_metadata_json': json.dumps(table.meta, sort_keys=True),
        'acquisition_json': json.dumps({'field_metadata': metadata, **receipt}, sort_keys=True)}))


def native_equal(left, right):
    """Arrow equality plus native NaNs, with null masks kept distinct from NaNs."""
    if not left.schema.equals(right.schema, check_metadata=True) or left.num_rows != right.num_rows:
        return False
    for a, b in zip(left.columns, right.columns):
        if a.equals(b):
            continue
        if not pa.types.is_floating(a.type) or not a.is_null().equals(b.is_null()):
            return False
        if not np.array_equal(a.to_numpy(), b.to_numpy(), equal_nan=True):
            return False
    return True


def scalar(column, index):
    value = column[index]
    if np.ma.is_masked(value):
        return None
    value = value.item() if hasattr(value, 'item') else value
    # Selection metadata uses null for an unusable selector; raw native values
    # remain unchanged in the original response and the measurement Parquet.
    return None if isinstance(value, float) and not math.isfinite(value) else value


def choose_sample(index, quota):
    validate_schema(index, INDEX_FIELDS)
    groups = defaultdict(list)
    for i in range(len(index)):
        l, b, d = (scalar(index[n], i) for n in ('GLON', 'GLAT', 'Dist50'))
        cell = -1
        if l is not None and b is not None and np.isfinite(l) and np.isfinite(b) and 0 <= l <= 360 and abs(b) <= 90:
            lat = min(SIN_LATITUDE_BINS-1, int((math.sin(math.radians(b))+1)*SIN_LATITUDE_BINS/2))
            cell = lat*LONGITUDE_BINS+int((l % 360)/360*LONGITUDE_BINS)
        shell = len(SHELL_EDGES_KPC)
        if d is not None and np.isfinite(d) and d > 0:
            shell = int(np.searchsorted(SHELL_EDGES_KPC, d, side='right')-1)
        record = {n: scalar(index[n], i) for n in INDEX_FIELDS}
        rank = hashlib.sha256(f'{RELEASE}|{record["APOGEE"]}|{record["GaiaEDR3"]}|{record["recno"]}'.encode()).hexdigest()
        groups[(cell, shell)].append((rank, record))
    selected, strata = [], []
    for (cell, shell), values in sorted(groups.items()):
        population = len(values); picked = sorted(values, key=lambda x: (x[0], x[1]['recno']))[:quota]
        entry = {'cell': cell, 'shell': shell, 'population_rows': population,
                 'sample_rows': len(picked), 'inclusion_probability': len(picked)/population,
                 'population_weight': population/len(picked)}
        strata.append(entry)
        for rank, record in picked:
            selected.append({**record, **{k: entry[k] for k in ('cell', 'shell', 'inclusion_probability', 'population_weight')},
                             'selection_sha256': rank})
    selected.sort(key=lambda r: r['recno'])
    return {'records': selected, 'populated_strata': strata,
            'sky_cells_with_parent_rows': len({k[0] for k in groups if k[0] >= 0}),
            'distance_shells_with_parent_rows': len({k[1] for k in groups if k[1] < len(SHELL_EDGES_KPC)}),
            'accounted_strata': MAX_STRATA, 'empty_strata': MAX_STRATA-len(groups),
            'held_direction_parent_rows': sum(len(v) for k,v in groups.items() if k[0] < 0),
            'held_distance_parent_rows': sum(len(v) for k,v in groups.items() if k[1] == len(SHELL_EDGES_KPC))}


def validate_membership(table, expected):
    by_id = {int(r['recno']): r for r in table}
    require(set(by_id) == {r['recno'] for r in expected} and len(table) == len(expected), 'Incomplete/extra selected StarHorse membership')
    for record in expected:
        row = by_id[record['recno']]
        for name in INDEX_FIELDS:
            actual = None if np.ma.is_masked(row[name]) else row[name]
            if isinstance(actual, (float, np.floating)) and not np.isfinite(actual):
                actual = None
            require((actual is None and record[name] is None) or actual == record[name],
                    'StarHorse full record differs from index: '+name)


def interval_report(table):
    distances = np.ma.column_stack([table['Dist'+q] for q in ('05', '16', '50', '84', '95')])
    values = np.asarray(distances)
    valid = ~np.ma.getmaskarray(distances).any(axis=1) & np.isfinite(values).all(axis=1)
    valid &= (values[:, 0] > 0) & (np.diff(values, axis=1) >= 0).all(axis=1)
    return {'rows': len(table), 'ordered_positive_finite_five_distance_percentiles': int(np.count_nonzero(valid)),
            'held_distance_interval_rows': int(np.count_nonzero(~valid)),
            'missing_or_nonpositive_gaia_edr3_id': int(sum(np.ma.is_masked(v) or v <= 0 for v in table['GaiaEDR3'])),
            'native_output_flags': dict(Counter('' if np.ma.is_masked(v) else str(v) for v in table['OutputFlag']))}


def acquire(quota=8, *, work=WORK, output=OUTPUT, max_bytes=GIB, reserve=None,
            client=None, coordinate_gaia=True, progress=print):
    work, output = Path(work), Path(output)
    reserve=allocation.policy()['starhorse']['reserve_bytes'] if reserve is None else reserve
    proposed = plan(quota, work=work, output=output, max_bytes=max_bytes, reserve=reserve)
    if coordinate_gaia:
        allocation.activate()
        allocation.require_gaia_allocation()
    guard = lambda pending=0: budget(work, output, pending, max_bytes=max_bytes, reserve=reserve, coordinate_gaia=coordinate_gaia)
    client = client or TapClient(BASE, timeout=90, retries=0)
    with locked(work):
        path = work/'state.json'
        state = json.loads(path.read_text()) if path.exists() else proposed
        def save_state():
            guard(2*MIB)
            save_json(path, state)
        for key in ('format', 'version', 'catalogue', 'base_url', 'expected_parent_rows', 'fields', 'grid', 'quota_per_stratum'):
            require(state[key] == proposed[key], 'Incompatible StarHorse checkpoint: '+key)
        state.update(phase='downloading_index', started_utc=state.get('started_utc', utc_now()))
        save_state()
        progress('StarHorse: complete thin index before sampling', flush=True)
        index, _, _ = export(client, work, 'index-before', INDEX_FIELDS, EXPECTED_ROWS+1, guard)
        require(len(index) == EXPECTED_ROWS, 'Incomplete StarHorse parent catalogue index')
        selection = choose_sample(index, quota)
        selection_path = work/'selection.json'
        if selection_path.exists():
            require(json.loads(selection_path.read_text()) == selection, 'Changed deterministic sample selection')
        else:
            guard(16*MIB); save_json(selection_path, selection)
        records = selection['records']; expected = {r['recno']: r for r in records}
        progress(f'StarHorse: {len(records):,} selected from {len(index):,}; '
                 f'{selection["sky_cells_with_parent_rows"]}/{SKY_CELLS} sky cells; '
                 f'{len(selection["populated_strata"])} populated cell/range pairs', flush=True)
        state.update(phase='downloading_native_sample', selected_rows=len(records), coverage={k:v for k,v in selection.items() if k != 'records'})
        save_state()
        all_seen = set(); reports = []
        for number, lo in enumerate(range(0, len(records), BATCH_ROWS)):
            batch = records[lo:lo+BATCH_ROWS]; name = f'native-{number:04d}'
            state['active_batch'] = {'name': name, 'expected_rows': len(batch)}; save_state()
            table, metadata, receipt = export(client, work, name, FIELDS, len(batch)+1, guard,
                recnos=[r['recno'] for r in batch], max_bytes=BATCH_MAX_BYTES)
            validate_membership(table, batch)
            ids = set(map(int, table['recno']))
            require(not all_seen.intersection(ids), 'Duplicate source across StarHorse batches'); all_seen.update(ids)
            native = native_arrow(table, metadata, receipt)
            typed = work/(name+'.parquet')
            if typed.exists():
                require(native_equal(native, pq.read_table(typed)), 'Changed native StarHorse Parquet')
            else:
                guard(8*MIB)
                temp = typed.with_suffix('.parquet.part'); pq.write_table(native, temp, compression='zstd')
                require(native_equal(native, pq.read_table(temp)), 'StarHorse value/mask/unit/metadata round trip failed')
                os.replace(temp, typed)
            report = {'name': name, **interval_report(table)}; reports.append(report)
            state.update(partitions=reports, completed_rows=len(all_seen), last_verified_utc=utc_now(), disk=guard())
            state.pop('active_batch', None); save_state()
            progress(f'Verified StarHorse batch {number+1}: {len(all_seen):,}/{len(records):,}', flush=True)
        require(all_seen == set(expected), 'Incomplete union of StarHorse sample batches')
        progress('StarHorse: rechecking complete thin index and population', flush=True)
        after, _, _ = export(client, work, 'index-after', INDEX_FIELDS, EXPECTED_ROWS+1, guard)
        require(len(after) == EXPECTED_ROWS, 'Incomplete StarHorse final population index')
        left, right = index.copy(), after.copy(); left.sort('recno'); right.sort('recno')
        for name in INDEX_FIELDS:
            np.testing.assert_equal(np.ma.getmaskarray(left[name]), np.ma.getmaskarray(right[name]))
            np.testing.assert_equal(np.asarray(left[name]), np.asarray(right[name]))
        state.update(phase='verified_sample_ready_for_publication', completed_rows=len(all_seen),
                     verification={'parent_rows': EXPECTED_ROWS, 'index_before_after_identical': True,
                         'deterministic_sample_membership_complete': True, 'native_roundtrip': True,
                         'ordered_five_distance_percentiles': sum(r['ordered_positive_finite_five_distance_percentiles'] for r in reports),
                         'held_interval_rows': sum(r['held_distance_interval_rows'] for r in reports)}, disk=guard())
        save_state()
        files = ['index-before.vot', 'index-before.source.json', 'index-after.vot', 'index-after.source.json', 'selection.json']
        files += [r['name']+ext for r in reports for ext in ('.vot', '.source.json', '.parquet')]
        inventory = {f: {'bytes': (work/f).stat().st_size, 'sha256': file_sha256(work/f)} for f in files}
        key = hashlib.sha256(json.dumps(inventory, sort_keys=True).encode()).hexdigest()[:16]
        destination = output/('starhorse-apogee-dr17-q'+str(quota)+'-v1-'+key)
        if not destination.exists():
            guard(sum(info['bytes'] for info in inventory.values())+4*MIB)
            with tempfile.TemporaryDirectory(dir=output, prefix='.staging-') as d:
                stage = Path(d)
                for f, info in inventory.items():
                    shutil.copy2(work/f, stage/f)
                    require(file_sha256(stage/f) == info['sha256'], 'StarHorse publication copy changed')
                save_json(stage/'manifest.json', {**state, 'format': 'starmaps.starhorse-apogee-snapshot',
                    'phase': 'verified_bounded_sample', 'files': inventory, 'created_utc': utc_now(),
                    'app_activation': 'Candidate only; no normalization, DR4 crossmatch or viewer activation'})
                os.rename(stage, destination)
        else:
            for f, info in inventory.items():
                require(file_sha256(destination/f) == info['sha256'], 'Changed published StarHorse snapshot')
        state.update(phase='verified_published', snapshot=str(destination), disk=guard()); save_state()
        return destination


def verify(snapshot):
    snapshot = Path(snapshot)
    manifest = json.loads((snapshot/'manifest.json').read_text())
    require(manifest['format'] == 'starmaps.starhorse-apogee-snapshot' and manifest['phase'] == 'verified_bounded_sample',
            'Not a verified StarHorse snapshot')
    require(manifest['version'] == 1 and manifest['catalogue'] == CATALOGUE and manifest['release'] == RELEASE
            and manifest['base_url'] == BASE and manifest['fields'] == list(FIELDS)
            and manifest['index_fields'] == list(INDEX_FIELDS), 'Changed StarHorse source/schema metadata')
    for name, info in manifest['files'].items():
        require(Path(name).name == name and (snapshot/name).stat().st_size == info['bytes']
                and file_sha256(snapshot/name) == info['sha256'], 'Changed StarHorse snapshot file: '+name)
    before, _ = read_asu(snapshot/'index-before.vot'); after, _ = read_asu(snapshot/'index-after.vot')
    require(len(before) == len(after) == manifest['expected_parent_rows'] == EXPECTED_ROWS, 'Incomplete parent snapshot')
    for t in (before, after): t.sort('recno'); validate_schema(t, INDEX_FIELDS)
    for name in INDEX_FIELDS:
        np.testing.assert_equal(np.ma.getmaskarray(before[name]), np.ma.getmaskarray(after[name]))
        np.testing.assert_equal(np.asarray(before[name]), np.asarray(after[name]))
    selection = choose_sample(before, manifest['quota_per_stratum'])
    require(selection == json.loads((snapshot/'selection.json').read_text()), 'Incorrect StarHorse sample selection')
    expected = {r['recno']: r for r in selection['records']}; seen = set(); reports = []
    for part in manifest['partitions']:
        name = part['name']; table, fields = read_asu(snapshot/(name+'.vot')); validate_schema(table)
        ids = list(map(int, table['recno']))
        require(set(ids) <= expected.keys() and not seen.intersection(ids), 'Extra/duplicate sampled membership')
        validate_membership(table, [expected[i] for i in ids])
        receipt = json.loads((snapshot/(name+'.source.json')).read_text())
        require(receipt['http']['sha256'] == file_sha256(snapshot/(name+'.vot')), 'Invalid native source receipt')
        require(native_equal(native_arrow(table, fields, receipt), pq.read_table(snapshot/(name+'.parquet'))),
                'StarHorse native values/masks/units/metadata changed')
        reports.append(interval_report(table)); seen.update(ids)
    require(seen == expected.keys() and len(seen) == manifest['completed_rows'], 'Incomplete selected snapshot membership')
    return {'status': 'verified_complete_declared_bounded_sample', 'snapshot': str(snapshot.resolve()),
            'release': RELEASE, 'parent_rows': len(before), 'sample_rows': len(seen),
            'sky_cells': selection['sky_cells_with_parent_rows'], 'planned_sky_cells': SKY_CELLS,
            'distance_shells': selection['distance_shells_with_parent_rows'],
            'populated_pairs': len(selection['populated_strata']),
            'five_ordered_finite_positive_distance_percentiles': sum(r['ordered_positive_finite_five_distance_percentiles'] for r in reports),
            'held_interval_rows': sum(r['held_distance_interval_rows'] for r in reports),
            'missing_or_nonpositive_gaia_edr3_id': int(sum(r['missing_or_nonpositive_gaia_edr3_id'] for r in reports)),
            'units_and_native_metadata_roundtrip': True, 'index_before_after_identical': True,
            'limits': 'Complete quota selection across this published survey footprint; not a Galactic census, DR4 crossmatch or precision-distance approval'}

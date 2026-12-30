"""Explicit selection of independent catalogue versions, without changing app defaults."""

import json
from pathlib import Path
import os
import tempfile

from starmaps.catalog_download import ROOT, DEFAULT_CURRENT_CATALOG
from starmaps.hipparcos_download import file_sha256

DEFAULT_COLLECTION = ROOT/'data/processed/catalogue_sources.json'


def load_collection(path=DEFAULT_COLLECTION):
    path = Path(path)
    if path.exists():
        value = json.loads(path.read_text())
        if value.get('format') != 'starmaps.catalogue-collection' or value.get('version') != 1:
            raise ValueError('Unsupported catalogue collection')
        return value
    return {'format':'starmaps.catalogue-collection','version':1,'active_app_default':'legacy',
        'sources':{'legacy':{'id':'legacy','kind':'legacy-json','catalogue':'Existing merged catalogue',
            'path':str(DEFAULT_CURRENT_CATALOG),'sha256':file_sha256(DEFAULT_CURRENT_CATALOG),
            'selection':'Existing app catalogue; source-specific legacy metadata retained',
            'epoch_note':'Legacy per-record conventions; not silently converted to Gaia epoch'}}}


def select_catalogue(name, collection=DEFAULT_COLLECTION):
    """Per-call selection. No global setting, dataset concatenation or activation."""
    value = load_collection(collection)
    if name not in value['sources']:
        raise ValueError('Unknown catalogue: '+name)
    source = value['sources'][name]
    if source['kind'] == 'legacy-json':
        if file_sha256(source['path']) != source['sha256']:
            raise ValueError('Legacy catalogue checksum changed')
    else:
        if (file_sha256(Path(source['normalized'])/'manifest.json') != source['normalized_manifest_sha256']
                or file_sha256(Path(source['cache'])/'stars.arrow') != source['cache_sha256']
                or file_sha256(source['verification']) != source['verification_sha256']):
            raise ValueError('Selected catalogue integrity check failed')
    return source


def iter_star_batches(name, collection=DEFAULT_COLLECTION):
    """Switch between verified imported caches using one streaming consumer API."""
    import pyarrow.ipc as ipc
    source = select_catalogue(name, collection)
    if source['kind'] != 'arrow-cache':
        raise ValueError('Legacy JSON uses the existing app loader; choose an imported cache')
    with ipc.open_file(Path(source['cache'])/'stars.arrow') as reader:
        for i in range(reader.num_record_batches):
            yield reader.get_batch(i)


def register_catalogue(name, normalized, cache, verification, collection=DEFAULT_COLLECTION):
    normalized, cache, verification = map(lambda p:Path(p).resolve(),(normalized,cache,verification))
    manifest = json.loads((normalized/'manifest.json').read_text())
    report = json.loads(verification.read_text())
    rust = json.loads((cache/'verification.json').read_text())
    checksum = file_sha256(normalized/'manifest.json')
    cache_checksum = file_sha256(cache/'stars.arrow')
    if (manifest.get('status') != 'verified_normalized_candidate_only'
            or report.get('status') != 'verified_cross_language_candidate_only'
            or report['source_manifest_sha256'] != checksum or rust['source_manifest_sha256'] != checksum
            or report['rust_cache_sha256'] != cache_checksum or rust['cache_sha256'] != cache_checksum
            or report['rows_compared'] != manifest['rows']):
        raise ValueError('Only fully verified normalized/imported catalogue pairs can be registered')
    gaia = manifest['schema_version'] == 2 and manifest['catalogue'] == 'Gaia'
    hip = manifest['schema_version'] == 1 and manifest['catalogue'] == 'I/239'
    if not (gaia or hip):
        raise ValueError('Unsupported catalogue adapter')
    value = load_collection(collection)
    if name in value['sources']:
        raise FileExistsError('Catalogue ID already registered; use a new version ID')
    source = {'id':name,'kind':'arrow-cache','catalogue':manifest['catalogue'],'release':manifest['release'],
        'normalized':str(normalized),'cache':str(cache),'verification':str(verification),
        'normalized_manifest_sha256':checksum,'cache_sha256':cache_checksum,'verification_sha256':file_sha256(verification),
        'rows':manifest['rows'],'sky_eligible_rows':report['sky_eligible_rows'],'external_eligible_rows':report['external_eligible_rows'],
        'frame':'ICRS','reference_epoch_jyear':manifest['reference_epoch_jyear'],'epoch_scale':'TCB' if gaia else 'TT',
        'bands':['GaiaG','GaiaBP','GaiaRP'] if gaia else ['JohnsonV','HipparcosHp','TychoBT','TychoVT'],
        'default_band':'GaiaG' if gaia else 'JohnsonV',
        'cache_magnitude_columns':{'GaiaG':'phot_g_mean_mag','GaiaBP':'phot_bp_mean_mag','GaiaRP':'phot_rp_mean_mag'} if gaia else {'JohnsonV':'v_mag'},
        'cache_absolute_magnitude_columns':{'GaiaG':'absolute_g_mag'} if gaia else {'JohnsonV':'absolute_v_mag'},
        'distance_policy':manifest['distance_policy'],
        'selection':manifest.get('sample_rows','Complete Hipparcos ESA1997 main table'),
        'comparison_notes':'Different bands, epochs, selection depths and distance policies; source rows are not crossmatched physical stars'}
    value['sources'][name] = source
    target=Path(collection);target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w',dir=target.parent,prefix='.catalogues-',delete=False) as stream:
        temporary=Path(stream.name);json.dump(value,stream,indent=2);stream.write('\n')
    os.replace(temporary,target)
    return source

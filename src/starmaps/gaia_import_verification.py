"""Streaming, full-data cross-language comparison against Astropy and raw values."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.ipc as ipc
import pyarrow.parquet as pq
import astropy.units as u
from astropy.coordinates import SkyCoord, Distance

from starmaps.catalog_download import ROOT
from starmaps.gaia_quality import arrow_columns, quality_checks
from starmaps.gaia_normalized import EXTRA, check_files
from starmaps.hipparcos_download import file_sha256


def verify_gaia(normalized, imported):
    normalized, imported = Path(normalized), Path(imported)
    manifest_path = normalized/'manifest.json'
    manifest = json.loads(manifest_path.read_text())
    rust = json.loads((imported/'verification.json').read_text())
    if rust['source_manifest_sha256'] != file_sha256(manifest_path):
        raise ValueError('Rust cache references another normalized manifest')
    if rust['cache_sha256'] != file_sha256(imported/'stars.arrow'):
        raise ValueError('Rust cache checksum mismatch')
    check_files(normalized, manifest['files'])
    review = json.loads((normalized/'review_report.json').read_text())
    for name, checksum in review['runtime_files'].items():
        if file_sha256(ROOT/name) != checksum:
            raise ValueError('Active app input changed: '+name)
    rows = sky_total = core_total = 0
    native_columns = pq.ParquetFile(normalized/'records.parquet').schema_arrow
    max_direction = max_position = 0.
    core_hash = hashlib.sha256()
    with ipc.open_file(imported/'stars.arrow') as cache:
        metadata = cache.schema.metadata
        if (metadata.get(b'frame'),metadata.get(b'reference_epoch_jyear'),metadata.get(b'epoch_scale')) != (b'ICRS',b'2017.5',b'TCB'):
            raise ValueError('Rust cache frame/epoch mismatch')
        for field in native_columns:
            restored = cache.schema.field(field.name)
            if field.type != restored.type or field.nullable != restored.nullable or dict(field.metadata or {}) != dict(restored.metadata or {}):
                raise ValueError('Rust changed native field type, nullability or metadata: '+field.name)
        for index, batch in enumerate(pq.ParquetFile(normalized/'records.parquet').iter_batches(batch_size=8192)):
            actual = cache.get_batch(index)
            if actual.num_rows != batch.num_rows:
                raise ValueError('Rust cache batch row coverage mismatch')
            for name in native_columns.names:
                if not actual.column(actual.schema.get_field_index(name)).equals(batch.column(batch.schema.get_field_index(name))):
                    raise ValueError('Rust altered an input value or mask: '+name)
            table = pa.Table.from_batches([batch])
            c = arrow_columns(table)
            d = {name:np.asarray(table[name].to_numpy(),dtype=float) for name in EXTRA}
            core = np.logical_and.reduce(list(quality_checks(c,d).values())) & table['in_nearby_sample'].to_numpy()
            if not np.array_equal(core,table['external_core_eligible'].to_numpy()):
                raise ValueError('Independent policy recomputation differs from normalized core')
            known = np.isfinite(c['ra']) & np.isfinite(c['dec']) & (c['ra']>=0) & (c['ra']<360) & (abs(c['dec'])<=90)
            directions = np.full((len(batch),3),np.nan)
            directions[known] = SkyCoord(ra=c['ra'][known]*u.deg,dec=c['dec'][known]*u.deg,frame='icrs').cartesian.xyz.value.T
            xyz = np.column_stack([actual.column(actual.schema.get_field_index('direction_'+axis)).to_numpy(zero_copy_only=False) for axis in 'xyz'])
            np.testing.assert_allclose(xyz,directions,rtol=0,atol=2e-14,equal_nan=True)
            max_direction=max(max_direction,float(np.nanmax(abs(xyz-directions))))
            distances = np.full(len(batch),np.nan)
            corrected = c['parallax'][core] - d['tentative_parallax_bias'][core]
            if core.any():
                distances[core] = Distance(parallax=corrected*u.mas).pc
            expected_positions = directions*distances[:,None]
            positions = np.column_stack([actual.column(actual.schema.get_field_index('position_'+axis+'_pc')).to_numpy(zero_copy_only=False) for axis in 'xyz'])
            np.testing.assert_allclose(positions,expected_positions,rtol=2e-13,atol=2e-10,equal_nan=True)
            if core.any():
                max_position=max(max_position,float(np.nanmax(abs(positions-expected_positions))))
            np.testing.assert_allclose(table['distance_pc'].to_numpy(),distances,rtol=2e-14,atol=1e-12,equal_nan=True)
            sigma=np.full(len(batch),np.nan)
            sigma[core]=1000*c['parallax_error'][core].astype(np.float64)/corrected**2
            np.testing.assert_allclose(table['linearized_error_pc'].to_numpy(),sigma,rtol=2e-14,atol=1e-12,equal_nan=True)
            photometry_clear=np.array([v is False for v in table['unreliable_g_photometry'].to_pylist()])
            absolute=np.full(len(batch),np.nan)
            good=core & np.isfinite(c['phot_g_mean_mag']) & photometry_clear
            if good.any():
                absolute[good]=c['phot_g_mean_mag'][good] - Distance(distances[good],unit=u.pc).distmod.value
            np.testing.assert_allclose(actual.column(actual.schema.get_field_index('absolute_g_mag')).to_numpy(zero_copy_only=False),absolute,rtol=2e-13,atol=2e-12,equal_nan=True)
            sky=known & np.isfinite(c['phot_g_mean_mag'])
            if actual.column(actual.schema.get_field_index('sky_eligible')).to_pylist()!=sky.tolist() or actual.column(actual.schema.get_field_index('external_eligible')).to_pylist()!=core.tolist():
                raise ValueError('Rust view eligibility mismatch')
            for sid in c['source_id'][core]:core_hash.update(f'{int(sid)}\n'.encode())
            rows+=len(batch);sky_total+=int(sky.sum());core_total+=int(core.sum())
            if index%64==0:print(f'Verified {rows:,} Rust Gaia records against normalized values and Astropy',flush=True)
        if index+1!=cache.num_record_batches:
            raise ValueError('Unexpected trailing Rust cache batches')
    if rows!=manifest['rows'] or core_total!=manifest['reviewed_core_rows'] or core_hash.hexdigest()!=manifest['core_membership_sha256']:
        raise ValueError('Full source/core membership mismatch')
    return {'status':'verified_cross_language_candidate_only','rows_compared':rows,'sky_eligible_rows':sky_total,
        'external_eligible_rows':core_total,'catalogue':'Gaia','release':'DR4','frame':'ICRS','reference_epoch_jyear':2017.5,'epoch_scale':'TCB',
        'native_values_types_masks_units_and_metadata':'all normalized columns compared for every record',
        'max_direction_component_error':max_direction,'max_position_component_error_pc':max_position,
        'core_membership_sha256':core_hash.hexdigest(),'source_manifest_sha256':file_sha256(manifest_path),
        'rust_cache_sha256':rust['cache_sha256'],'runtime_catalog_changed':False,
        'current_catalogue_sha256':file_sha256(ROOT/'data/processed/updated_merged_star_exo_data.json'),
        'limitations':['Static native epoch; no propagation or renderer activation.','Native Gaia bands; no V conversion.',
                       'Tentative-bias-corrected inverse parallax; formal errors omit calibration/model uncertainty.']}

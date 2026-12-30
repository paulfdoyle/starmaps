"""One-pass Gaia bulk sampling, retaining native values and distance intervals."""
import hashlib
import json
import os
from pathlib import Path
import time
import xml.etree.ElementTree as ET

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
from astropy.table import Table, MaskedColumn
from astropy import units as u

from starmaps import gaia_structure as g
from starmaps.gaia_async import durable_json
from starmaps.gaia_bulk_transport import region_bounds
from starmaps.gaia_galaxy import require, native_arrow, FIELDS
from starmaps.hipparcos_download import file_sha256
from starmaps.catalog_download import utc_now

VOP = b'IVOA.VOTable-Parquet.content'


def native_table(arrow, fields):
    """Use VOParquet units/metadata; never infer or rescale astronomical units."""
    xml = (arrow.schema.metadata or {}).get(VOP)
    require(xml is not None, 'Missing native VOParquet scientific metadata')
    root = ET.fromstring(xml)
    local = lambda e: e.tag.rsplit('}',1)[-1]
    require(any(local(e) == 'PARAM' and e.get('name') == 'RELEASE' and e.get('value') == 'Gaia DR4'
                for e in root.iter()), 'Unexpected bulk release')
    definitions = {e.get('name'):e for e in root.iter() if local(e) == 'FIELD'}
    table, metadata = Table(masked=True), []
    for name in fields:
        require(name in definitions and name in arrow.column_names, 'Missing native bulk field: '+name)
        field = definitions[name]; column = arrow[name].combine_chunks(); mask = column.is_null().to_numpy(zero_copy_only=False)
        if pa.types.is_string(column.type) or pa.types.is_large_string(column.type):
            values = np.asarray(['' if value is None else value for value in column.to_pylist()], dtype=str)
        else:
            fill = False if pa.types.is_boolean(column.type) else 0
            values = pc.fill_null(column, pa.scalar(fill, type=column.type)).to_numpy(zero_copy_only=False)
        description = next((' '.join(''.join(e.itertext()).split()) for e in field if local(e) == 'DESCRIPTION'), '')
        item = {'name':name, 'id':field.get('ID', name), 'datatype':field.get('datatype'),
            'arraysize':field.get('arraysize'), 'unit':field.get('unit'), 'ucd':field.get('ucd'),
            'utype':field.get('utype'), 'description':description}
        table[name] = MaskedColumn(values, mask=mask, unit=field.get('unit'), description=description)
        table[name].meta['votable_field'] = item; metadata.append(item)
    table.meta['vo_parquet_schema_sha256'] = hashlib.sha256(xml).hexdigest()
    return table, metadata


def top(table, limit):
    if not table.num_rows: return table
    return table.take(pc.sort_indices(table, sort_keys=[('random_index','ascending'),('source_id','ascending')])[:limit])


def write_arrow(path, table):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        require(table.equals(pq.ParquetFile(path).read(), check_metadata=True), 'Changed bulk processed checkpoint')
    else:
        temp = path.with_suffix('.parquet.part'); pq.write_table(table, temp, compression='zstd')
        require(table.equals(pq.ParquetFile(temp).read(), check_metadata=True), 'Bulk Parquet roundtrip mismatch')
        os.replace(temp, path)
    return {'filename':path.name, 'bytes':path.stat().st_size, 'sha256':file_sha256(path)}


def checked_spool(path, expected):
    if not path.exists(): return None
    info = json.loads(path.read_text())
    require(all(info.get(k) == v for k,v in expected.items()), 'Changed bulk processing plan')
    data = path.parent/info['file']['filename']
    require(data.stat().st_size == info['file']['bytes'] and file_sha256(data) == info['file']['sha256'], 'Changed bulk spool')
    return pq.ParquetFile(data).read(), info


def process_file(store, entry, cell, quota, candidate_ids=None):
    token = hashlib.sha256(entry['url'].encode()).hexdigest()[:24]
    folder = store.root/'spool'; folder.mkdir(exist_ok=True)
    summary = folder/(token+'.json')
    expected = {'entry':entry, 'quota':quota, 'candidate_ids_sha256':
        hashlib.sha256(np.asarray(sorted(candidate_ids),dtype=np.int64).tobytes()).hexdigest() if candidate_ids is not None else None}
    old = checked_spool(summary, expected)
    if old: return old
    path, receipt = store.download(entry)
    store.phase('processing')
    source = pq.ParquetFile(path)
    xml=source.schema_arrow.metadata.get(VOP) if source.schema_arrow.metadata else None
    require(xml is not None,'Missing native VOParquet scientific metadata')
    schemas=store.root/'schemas';schemas.mkdir(exist_ok=True)
    schema_path=schemas/(hashlib.sha256(xml).hexdigest()+'.xml')
    if not schema_path.exists():schema_path.write_bytes(xml)
    fields = list(FIELDS) if entry['product'] == 'source' else list(g.AP_FIELDS)
    require(set(fields) <= set(source.schema_arrow.names), 'Bulk native schema lacks required measurements')
    schema = pa.schema([source.schema_arrow.field(n) for n in fields], metadata=source.schema_arrow.metadata)
    empty = pa.Table.from_batches([], schema=schema)
    sample, _ = native_table(empty, fields)
    if entry['product'] == 'source': g.validate(sample)
    else:
        for n in g.AP_FIELDS[1:4]: require(sample[n].unit is not None and sample[n].unit.to(u.pc) == 1, 'Wrong native AP distance unit')
    counts = np.zeros(9, dtype=np.int64); samples = [empty]*9; ap_parts = []
    lo, hi = region_bounds(entry['region']); previous = None; rows = 0; minimum = maximum = None
    for batch in source.iter_batches(batch_size=65536, columns=fields):
        store.tick()
        table = pa.Table.from_batches([batch]); ids = table['source_id'].to_numpy(zero_copy_only=False)
        require(not table['source_id'].null_count and np.all(ids >= lo) and np.all(ids < hi)
            and np.all(np.diff(ids) > 0) and (previous is None or ids[0] > previous), 'Duplicate, unordered or misplaced native bulk IDs')
        previous = int(ids[-1]); minimum = int(ids[0]) if minimum is None else minimum; maximum = previous; rows += len(ids)
        if candidate_ids is not None:
            keep = pc.is_in(table['source_id'], value_set=pa.array(sorted(candidate_ids),type=pa.int64()))
            part = table.filter(keep)
            if part.num_rows: ap_parts.append(part)
            continue
        distance = table['distance_gspphot'].to_numpy(zero_copy_only=False)
        probability = table['classprob_dsc_combmod_star'].to_numpy(zero_copy_only=False)
        shells = np.searchsorted(g.SHELLS_PC, distance, side='right')-1
        valid = np.isfinite(distance)&(distance>0)&(shells>=0)&(shells<9)&np.isfinite(probability)&(probability>=.9)
        for shell in range(9):
            mask = valid&(shells==shell); counts[shell] += int(mask.sum())
            if mask.any(): samples[shell] = top(pa.concat_tables([samples[shell],table.filter(pa.array(mask))]),quota)
    require(rows == source.metadata.num_rows and rows > 0, 'Incomplete native Parquet row groups')
    selected = pa.concat_tables(ap_parts) if candidate_ids is not None and ap_parts else (
        pa.concat_tables(samples) if candidate_ids is None else empty)
    store.guard(max(16*g.MIB, selected.nbytes*3))
    info = {**expected, 'native_rows':rows, 'id_min':minimum, 'id_max':maximum,
        'population_by_shell':counts.tolist(), 'native_file':receipt, 'verified_utc':utc_now(),
        'vo_parquet_metadata_sha256':hashlib.sha256(source.schema_arrow.metadata[VOP]).hexdigest(),
        'file':write_arrow(folder/(token+'.parquet'),selected)}
    durable_json(summary, info); store.consumed(path)
    return selected, info


def cell_name(cell):
    return format(cell//16,'X')+np.base_repr(cell%16,base=4).zfill(2)


def cell_plan(manifests, cell):
    prefix = cell_name(cell)
    return {product:sorted((e for e in entries if e['region'].startswith(prefix)),key=lambda e:e['path'])
            for product,entries in manifests.items()}


def pilot_cells(manifests):
    costs = {cell:sum(e['bytes'] for entries in cell_plan(manifests,cell).values() for e in entries) for cell in range(192)}
    return [min(range(face*16,(face+1)*16),key=costs.get) for face in range(12)]


def disjoint_files(infos):
    spans = sorted((i['id_min'],i['id_max']) for i in infos)
    require(all(a[1] < b[0] for a,b in zip(spans,spans[1:])), 'Overlapping bulk file identity ranges')


def sample_cell(store, manifests, cell, quota=4096, progress=print):
    output = store.root/'cells'/f'{cell:03d}'; output.mkdir(parents=True,exist_ok=True)
    summary = output/'summary.json'; plan = cell_plan(manifests,cell)
    require(plan['source'] and plan['ap'], 'Missing bulk cell inventory')
    expected = {'cell':cell,'quota':quota,'plan':plan}
    store.begin_cell(cell,[e for entries in plan.values() for e in entries])
    if summary.exists():
        info=json.loads(summary.read_text());require(all(info[k]==v for k,v in expected.items()),'Changed bulk cell plan')
        for key in ('source','ap'):
            f=info[key];require(file_sha256(output/f['filename'])==f['sha256'],'Changed bulk cell candidate data')
        return info
    began=time.monotonic(); before=dict(store.metrics); parts=[]; source_info=[]; populations=np.zeros(9,dtype=np.int64)
    for entry in plan['source']:
        progress(f'Bulk cell {cell} source: {entry["region"]} / {Path(entry["path"]).name}',flush=True)
        table,info=process_file(store,entry,cell,quota);parts.append(table);source_info.append(info)
        populations+=info['population_by_shell']
    disjoint_files(source_info)
    combined=pa.concat_tables(parts); distance=combined['distance_gspphot'].to_numpy(zero_copy_only=False)
    shells=np.searchsorted(g.SHELLS_PC,distance,side='right')-1
    source=pa.concat_tables([top(combined.filter(pa.array(shells==shell)),quota) for shell in range(9)])
    ids=set(source['source_id'].to_pylist());ap_parts=[];ap_info=[]
    require(len(ids)==source.num_rows,'Duplicate selected bulk identity')
    for entry in plan['ap']:
        progress(f'Bulk cell {cell} AP: {entry["region"]} / {Path(entry["path"]).name}',flush=True)
        table,info=process_file(store,entry,cell,quota,ids);ap_parts.append(table);ap_info.append(info)
    disjoint_files(ap_info);ap=pa.concat_tables(ap_parts)
    require(len(set(ap['source_id'].to_pylist()))==ap.num_rows and set(ap['source_id'].to_pylist())==ids,'Incomplete bulk uncertainty join')
    main_table,_=native_table(source,FIELDS);ap_table,_=native_table(ap,g.AP_FIELDS);g.validate_ap(ap_table,main_table)
    for shell in range(9):
        part=next(p for p in g.strata() if p['cell']==cell and p['distance_lo_pc']==g.SHELLS_PC[shell])
        selected=main_table[(main_table['distance_gspphot']>=g.SHELLS_PC[shell])&(main_table['distance_gspphot']<g.SHELLS_PC[shell+1])]
        selected.sort('random_index');g.validate_selected(selected,part,min(quota,int(populations[shell])))
    store.guard(max(32*g.MIB,(source.nbytes+ap.nbytes)*3))
    info={**expected,'population_by_shell':populations.tolist(),'source':write_arrow(output/'source.parquet',source),
        'ap':write_arrow(output/'ap.parquet',ap),'native_files':{'source':source_info,'ap':ap_info},
        'source_rows_scanned':sum(i['native_rows'] for i in source_info),'ap_rows_scanned':sum(i['native_rows'] for i in ap_info),
        'seconds':time.monotonic()-began,'wire_bytes':store.metrics['wire_bytes']-before['wire_bytes'],
        'requests':store.metrics['requests']-before['requests'],'verified_utc':utc_now()}
    durable_json(summary,info);return info


def compare_existing(work, state, cell_info, source, ap=None):
    """Independent TAP prefixes/counts must agree before bulk can replace them."""
    checked=0;missing_strings=0;intervals_checked=0;by_id={int(r['source_id']):r for r in source.to_pylist()}
    ap_by_id={int(r['source_id']):r for r in ap.to_pylist()} if ap is not None else None
    def equal(field,value,other):
        nonlocal missing_strings
        if (value is None and other=='') or (value=='' and other is None):
            missing_strings+=1;return True  # Preserve both original encodings; do not rewrite either.
        return (value is None and other is None) or (value is not None and other is not None and
            (bool(np.isclose(value,other,rtol=2e-7,atol=1e-12)) if isinstance(value,float) else value==other))
    for old in state['partitions']:
        if old['cell']!=cell_info['cell']:continue
        shell=g.SHELLS_PC.index(old['distance_lo_pc'])
        require(old['population_rows']==cell_info['population_by_shell'][shell], 'Bulk/TAP population count disagreement')
        if not old['sample_rows']:continue
        previous=pq.read_table(work/(g.data_prefix(old)+'-measurements.parquet'))
        expected=sorted((r for r in by_id.values() if old['distance_lo_pc']<=r['distance_gspphot']<old['distance_hi_pc']),key=lambda r:r['random_index'])[:old['sample_rows']]
        require(previous['source_id'].to_pylist()==[r['source_id'] for r in expected], 'Bulk/TAP random prefix disagreement')
        for record in previous.to_pylist():
            native=by_id[record['source_id']]
            for field,value in record.items():
                other=native[field]
                require(equal(field,value,other),'Bulk/TAP native value disagreement: '+field)
            checked+=1
        if ap_by_id is not None:
            for record in pq.read_table(work/(g.data_prefix(old)+'-ap.parquet')).to_pylist():
                require(record['source_id'] in ap_by_id,'Missing old AP source in bulk sample')
                for field,value in record.items():require(equal(field,value,ap_by_id[record['source_id']][field]),'Bulk/TAP uncertainty disagreement: '+field)
                intervals_checked+=1
    return {'records':checked,'uncertainty_records':intervals_checked,'tap_empty_string_parquet_null_equivalences':missing_strings}


def commit_cell(store, state, info, target=256, missing_only=False):
    """Atomically publish all nine *complete-cell* samples, retaining old versions."""
    store.phase('publishing')
    work=store.work;folder=store.root/'cells'/f'{info["cell"]:03d}'
    source=pq.ParquetFile(folder/info['source']['filename']).read();ap=pq.ParquetFile(folder/info['ap']['filename']).read()
    checked=compare_existing(work,state,info,source,ap)
    main,main_meta=native_table(source,FIELDS);uncertainties,ap_meta=native_table(ap,g.AP_FIELDS)
    key=hashlib.sha256(json.dumps(info,sort_keys=True).encode()).hexdigest()[:16]
    receipt_name=f'bulk-cell-{info["cell"]:03d}-{key}.json';receipt_path=work/receipt_name
    if not receipt_path.exists():durable_json(receipt_path,info)
    evidence={receipt_name}
    # The Rust importer independently checks each published prefix against the
    # full retained top-k candidates, using explicit bulk evidence rather than
    # pretending that local counts were TAP query responses.
    candidate_name=receipt_name.removesuffix('.json')+'-candidates.parquet'
    candidate=native_arrow(main,{'operation':'complete_cell_bulk_candidates','receipt':receipt_name,
        'field_metadata':main_meta},source_table='gaiadr4.gaia_source')
    store.guard(max(16*g.MIB,candidate.nbytes*3));write_arrow(work/candidate_name,candidate);evidence.add(candidate_name)
    for product in ('source','ap'):
        schema=source.schema if product=='source' else ap.schema;xml=schema.metadata[VOP]
        for original in info['native_files'][product]:
            expected=original['vo_parquet_metadata_sha256']
            if hashlib.sha256(xml).hexdigest()==expected:original_xml=xml
            else:
                path=store.root/'schemas'/(expected+'.xml')
                require(path.exists(),'Missing original per-file VOParquet metadata');original_xml=path.read_bytes()
            require(hashlib.sha256(original_xml).hexdigest()==expected,'Changed original VOParquet metadata')
            name='bulk-'+product+'-schema-'+expected[:16]+'.xml'
            if not (work/name).exists():(work/name).write_bytes(original_xml)
            evidence.add(name)
    for path in (store.root/'manifests').glob('*'):
        name='bulk-manifest-'+file_sha256(path)[:16]+'-'+path.name
        if not (work/name).exists():shutil_copy(path,work/name)
        evidence.add(name)
    replacements=[]
    for shell in range(9):
        part=next(p for p in g.strata() if p['cell']==info['cell'] and p['distance_lo_pc']==g.SHELLS_PC[shell])
        old=next((p for p in state['partitions'] if p['id']==part['id']),None)
        if old and missing_only:
            if old.get('acquisition_route')=='official_bulk_parquet_complete_cell' and candidate_name not in old['files']:
                # Add independently readable proof without changing old bytes.
                state.setdefault('partition_history',[]).append(old)
                upgraded={**old,'files':{**old['files'],candidate_name:{'bytes':(work/candidate_name).stat().st_size,'sha256':file_sha256(work/candidate_name)}}}
                state['partitions'][state['partitions'].index(old)]=upgraded
            continue
        population=info['population_by_shell'][shell];n=min(target,population)
        if old and old['sample_rows']>=n:continue
        selected=main[(main['distance_gspphot']>=part['distance_lo_pc'])&(main['distance_gspphot']<part['distance_hi_pc'])]
        selected.sort('random_index');selected=selected[:n];g.validate_selected(selected,part,n)
        wanted=set(map(int,selected['source_id']));intervals=uncertainties[np.isin(uncertainties['source_id'],list(wanted))]
        g.validate_ap(intervals,selected)
        prefix=part['id']+f'-q{target:04d}';files=set(evidence)
        if old:files.update(old['files'])
        for suffix,table,metadata,source_table in [('-measurements',selected,main_meta,'gaiadr4.gaia_source'),('-ap',intervals,ap_meta,'gaiadr4.ap_xp')]:
            native=native_arrow(table,{'operation':'complete_cell_bulk_random_prefix','receipt':receipt_name,
                'population_rows':population,'field_metadata':metadata,'source':'Gaia DR4 official VOParquet'},source_table=source_table)
            name=prefix+suffix+'.parquet'
            files.update(p.name for p in work.glob('bulk-retained-uncommitted-*-'+name))
            store.guard(max(4*g.MIB,native.nbytes*3))
            if (work/name).exists() and not native.equals(pq.ParquetFile(work/name).read(),check_metadata=True):
                protected={f for p in state['partitions']+state.get('partition_history',[]) for f in p['files']}
                require(name not in protected,'Cannot replace a committed native catalogue file')
                # The failed TAP count-after may have left uncommitted typed
                # output. Archive it byte-for-byte, never overwrite evidence.
                archived='bulk-retained-uncommitted-'+file_sha256(work/name)[:16]+'-'+name
                if not (work/archived).exists():shutil_copy(work/name,work/archived)
                require(file_sha256(work/archived)==file_sha256(work/name),'Changed uncommitted archive')
                files.add(archived);(work/name).unlink()
            write_arrow(work/name,native);files.add(name)
        replacements.append((old,{**part,'population_rows':population,'sample_rows':n,
            'inclusion_probability':n/population if population else None,'population_weight':population/n if n else None,
            'max_random_index':int(selected['random_index'][-1]) if n else None,'sample_quota':target,'data_prefix':prefix,
            'acquisition_route':'official_bulk_parquet_complete_cell','files':{f:{'bytes':(work/f).stat().st_size,'sha256':file_sha256(work/f)} for f in sorted(files)}}))
    for old,new in replacements:
        if old:state.setdefault('partition_history',[]).append(old);state['partitions'][state['partitions'].index(old)]=new
        else:state['partitions'].append(new)
    state.update(g.sampling_progress(state),last_verified_utc=utc_now(),disk=store.guard(),phase='downloading',query_mode='bulk-parquet')
    state.pop('active_request',None);durable_json(work/'state.json',state)
    return {'pairs_committed':len(replacements),'tap_comparison':checked}


def shutil_copy(source, destination):
    import shutil
    shutil.copy2(source,destination)

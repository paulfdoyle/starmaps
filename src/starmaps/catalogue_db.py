"""Release-aware identities and queryable selections over verified native products.

Native wide tables remain immutable Parquet products, with their original units,
nulls and provenance. The database indexes identities, membership and explicitly
named distance methods rather than merging unlike measurements into one value.
"""
import json
import os
from pathlib import Path
import re
import shutil

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from starmaps.catalog_download import ROOT, utc_now
from starmaps.gaia_async import durable_json
from starmaps.gaia_structure import data_prefix
from starmaps.hipparcos_download import file_sha256


def sql(value):
    return "'"+str(value).replace("'","''")+"'"


def schema(connection):
    connection.execute('''
      CREATE TABLE catalogues(catalogue_id VARCHAR PRIMARY KEY, title VARCHAR, release VARCHAR);
      CREATE TABLE products(product_id VARCHAR PRIMARY KEY, catalogue_id VARCHAR, path VARCHAR,
        sha256 VARCHAR, rows BIGINT, native_schema_json VARCHAR);
      CREATE TABLE source_objects(catalogue_id VARCHAR,source_id VARCHAR,ra_deg DOUBLE,dec_deg DOUBLE,
        reference_epoch_jyear DOUBLE,preferred_product VARCHAR,
        PRIMARY KEY(catalogue_id,source_id));
      CREATE TABLE memberships(catalogue_id VARCHAR,source_id VARCHAR,selection_id VARCHAR,
        PRIMARY KEY(catalogue_id,source_id,selection_id));
      CREATE TABLE distance_estimates(catalogue_id VARCHAR,source_id VARCHAR,method VARCHAR,
        distance_pc DOUBLE,lower_pc DOUBLE,upper_pc DOUBLE,linearized_error_pc DOUBLE,product_id VARCHAR,
        PRIMARY KEY(catalogue_id,source_id,method));
      CREATE TABLE classifications(catalogue_id VARCHAR,source_id VARCHAR,method VARCHAR,
        native_type VARCHAR,spectral_group VARCHAR,quality_flag VARCHAR,product_id VARCHAR,
        PRIMARY KEY(catalogue_id,source_id,method));
      CREATE TABLE host_links(catalogue_id VARCHAR,source_id VARCHAR,planet_name VARCHAR,
        evidence VARCHAR,PRIMARY KEY(catalogue_id,source_id,planet_name));
      CREATE TABLE build_metadata(key VARCHAR PRIMARY KEY,value VARCHAR);
      CREATE VIEW objects AS SELECT o.*,c.native_type AS native_spectral_type,c.spectral_group,
        c.method AS spectral_type_source,c.quality_flag AS spectral_type_quality,
        coalesce(h.linked_planet_count,0)::BIGINT AS linked_planet_count
        FROM source_objects o LEFT JOIN
        (SELECT * FROM classifications QUALIFY row_number() OVER
          (PARTITION BY catalogue_id,source_id ORDER BY method)=1) c
        USING(catalogue_id,source_id) LEFT JOIN
        (SELECT catalogue_id,source_id,count(*) AS linked_planet_count FROM host_links GROUP BY ALL) h
        USING(catalogue_id,source_id);
    ''')


def add_objects(c, relation, catalogue, product, epoch):
    """The staging relation must have unique source_id, ra_deg and dec_deg."""
    n,unique=c.execute(f'SELECT count(*),count(DISTINCT source_id) FROM {relation}').fetchone()
    if n!=unique:
        raise ValueError('Duplicate source identity inside product '+product)
    conflicts=c.execute(f'''SELECT count(*) FROM {relation} n JOIN source_objects o
        ON o.catalogue_id=? AND o.source_id=CAST(n.source_id AS VARCHAR)
        WHERE n.ra_deg IS DISTINCT FROM o.ra_deg OR n.dec_deg IS DISTINCT FROM o.dec_deg''',[catalogue]).fetchone()[0]
    if conflicts:
        raise ValueError(f'{conflicts} conflicting native positions in {catalogue}; keep products separate for review')
    c.execute(f'''INSERT INTO source_objects SELECT ?,CAST(source_id AS VARCHAR),ra_deg,dec_deg,?,?
        FROM {relation} ON CONFLICT DO NOTHING''',[catalogue,epoch,product])
    return n


def checked(path, expected=None):
    path=Path(path).resolve();digest=file_sha256(path)
    if expected and digest!=expected:
        raise ValueError('Changed verified input '+str(path))
    return path,digest


def product(c, key, catalogue, path, expected=None):
    path,digest=checked(path,expected)
    schema_=pq.read_schema(path)
    c.execute('INSERT INTO products VALUES (?,?,?,?,?,?)',[key,catalogue,str(path),digest,
        pq.ParquetFile(path).metadata.num_rows,json.dumps({
            'schema':str(schema_), 'metadata':{k.decode():v.decode() for k,v in (schema_.metadata or {}).items()}})])
    return path


def collection_product(c, key, catalogue, members):
    """A logical measurement collection points to explicit immutable products."""
    import hashlib
    rows=[]
    for member in sorted(members):
        value=c.execute('SELECT product_id,sha256,rows FROM products WHERE product_id=?',[member]).fetchone()
        if value is None:raise ValueError('Missing collection member '+member)
        rows.append(value)
    metadata=json.dumps({'kind':'logical-product-collection','members':rows},sort_keys=True)
    c.execute('INSERT OR REPLACE INTO products VALUES (?,?,?,?,?,?)',[
        key,catalogue,None,hashlib.sha256(metadata.encode()).hexdigest(),sum(r[2] for r in rows),metadata])


def exact_host_id(value, kind):
    """Parse only the archive's explicit release-specific identifier column."""
    if value is None:return None
    pattern=r'(?:Gaia DR4\s+)?([1-9][0-9]*)' if kind=='gaia-dr4' else r'(?:HIP\s*)?([1-9][0-9]*)'
    match=re.fullmatch(pattern,str(value).strip())
    return str(int(match[1])) if match else None


def refresh_archive(database, archive):
    """Publish a DB snapshot over sealed archive files, without duplicating them.

    Entire native file ID ranges are disjoint within each product. This proof,
    plus the per-file strict ID check, proves uniqueness without a billion-row
    primary-key copy. The initial named catalogues remain indexed locally.
    """
    database=Path(database).resolve();archive=Path(archive).resolve()
    proof_groups={'source':[],'ap':[]}
    for path in sorted(archive.glob('worker-*/retained/*.json')):
        info=json.loads(path.read_text())
        if info.get('status')!='verified' or not info.get('all_native_rows_retained'):continue
        file=path.parent/info['file'];checked(file,info['sha256'])
        if pq.ParquetFile(file).metadata.num_rows!=info['rows']:raise ValueError('Changed archive row count')
        proof_groups[info['entry']['product']].append((file,info))
    for group in proof_groups.values():
        ordered=sorted((i['id_min'],i['id_max']) for _,i in group)
        if any(a[1]>=b[0] for a,b in zip(ordered,ordered[1:])):raise ValueError('Overlapping archive identity ranges')
    staging=database.with_suffix('.refreshing.duckdb')
    if staging.exists():raise FileExistsError(staging)
    if shutil.disk_usage(database.parent).free<32*1024**3+database.stat().st_size:raise OSError('DB refresh would breach working reserve')
    shutil.copy2(database,staging);c=duckdb.connect(str(staging));c.execute("SET memory_limit='2GB'");c.execute("SET max_temp_directory_size='8GB'");c.execute('SET threads=4')
    # Hipparcos r_SpType is a reference/source code, not a quality grade.
    # It remains in the immutable native measurement product.
    c.execute("UPDATE classifications SET quality_flag=NULL WHERE catalogue_id='hipparcos-1997'")
    for kind,group in proof_groups.items():
        for path,info in group:
            key='archive-'+info['file']
            if not c.execute('SELECT count(*) FROM products WHERE product_id=?',[key]).fetchone()[0]:
                product(c,key,'gaia-dr4',path,info['sha256'])
        if group:
            paths='['+','.join(sql(p) for p,_ in group)+']'
            c.execute(f'CREATE OR REPLACE VIEW gaia_archive_{kind} AS SELECT * FROM read_parquet({paths},union_by_name=true)')
            collection_product(c,'gaia-archive-'+kind,'gaia-dr4',['archive-'+i['file'] for _,i in group])
    # Migrate provenance for the initial indexed sample without rewriting any
    # native measurement. Logical groups have no invented filesystem path.
    for key,suffix in [('gaia-model-partitions','-measurements.parquet'),('gaia-model-ap-partitions','-ap.parquet')]:
        members=[r[0] for r in c.execute("SELECT product_id FROM products WHERE starts_with(product_id,'cell-') AND ends_with(product_id,?)",[suffix]).fetchall()]
        if members:collection_product(c,key,'gaia-dr4',members)
    if (c.execute("SELECT count(*) FROM source_objects WHERE catalogue_id='legacy'").fetchone()[0]
            and not c.execute("SELECT count(*) FROM products WHERE product_id='current-json'").fetchone()[0]):
        info=json.loads(c.execute("SELECT value FROM build_metadata WHERE key='current_source'").fetchone()[0])
        c.execute('INSERT INTO products VALUES (?,?,?,?,?,?)',['current-json','legacy',info['path'],info['sha256'],
            c.execute("SELECT count(*) FROM source_objects WHERE catalogue_id='legacy'").fetchone()[0],json.dumps({'kind':'existing-legacy-json','note':info['warning']})])
    if proof_groups['source']:
        c.execute('CREATE OR REPLACE TEMP VIEW archive_stage AS SELECT source_id,ra ra_deg,dec dec_deg FROM gaia_archive_source')
        conflicts=c.execute("SELECT count(*) FROM archive_stage n JOIN source_objects o ON o.catalogue_id='gaia-dr4' AND o.source_id=CAST(n.source_id AS VARCHAR) WHERE n.ra_deg IS DISTINCT FROM o.ra_deg OR n.dec_deg IS DISTINCT FROM o.dec_deg").fetchone()[0]
        if conflicts:raise ValueError('Archive positions conflict with indexed Gaia measurements')
        c.execute('''CREATE OR REPLACE VIEW catalogue_objects AS
            SELECT * FROM source_objects UNION ALL
            SELECT 'gaia-dr4',CAST(n.source_id AS VARCHAR),n.ra,n.dec,n.ref_epoch,'gaia-archive-source'
            FROM gaia_archive_source n ANTI JOIN source_objects o
              ON o.catalogue_id='gaia-dr4' AND o.source_id=CAST(n.source_id AS VARCHAR)''')
    else:c.execute('CREATE OR REPLACE VIEW catalogue_objects AS SELECT * FROM source_objects')
    if proof_groups['ap']:
        c.execute('''CREATE OR REPLACE VIEW native_classifications AS SELECT * FROM classifications UNION ALL
          SELECT 'gaia-dr4',CAST(source_id AS VARCHAR),'Gaia DR4 ap_xp ESP-ELS',spectraltype_espels,
            CASE WHEN spectraltype_espels IN ('O','B','A','F','G','K','M','UCD','AGBC','WD') THEN spectraltype_espels ELSE 'OTHER' END,
            CAST(flags_espels_spectraltype AS VARCHAR),'gaia-archive-ap'
          FROM gaia_archive_ap WHERE spectraltype_espels IS NOT NULL AND trim(spectraltype_espels)!='' ''')
    else:c.execute('CREATE OR REPLACE VIEW native_classifications AS SELECT * FROM classifications')
    # Native AP file ranges already prove one ESP-ELS row per Gaia identity.
    # Avoid a global window-sort over hundreds of millions of AP labels.
    c.execute('''CREATE OR REPLACE VIEW preferred_classifications AS
        SELECT * FROM native_classifications WHERE method='Gaia DR4 ap_xp ESP-ELS'
        UNION ALL SELECT b.* FROM
          (SELECT * FROM classifications QUALIFY row_number() OVER
             (PARTITION BY catalogue_id,source_id ORDER BY method)=1) b
        ANTI JOIN (SELECT catalogue_id,source_id FROM native_classifications
                   WHERE method='Gaia DR4 ap_xp ESP-ELS') n USING(catalogue_id,source_id)''')
    has_hosts=c.execute("SELECT count(*) FROM information_schema.tables WHERE table_name='archive_host_identifiers'").fetchone()[0]
    c.execute('CREATE OR REPLACE VIEW native_host_links AS SELECT * FROM '+('archive_host_identifiers' if has_hosts else 'host_links'))
    c.execute('''CREATE OR REPLACE VIEW objects AS SELECT o.*,c.native_type native_spectral_type,
        c.spectral_group,c.method spectral_type_source,c.quality_flag spectral_type_quality,
        coalesce(h.linked_planet_count,0)::BIGINT linked_planet_count
        FROM catalogue_objects o LEFT JOIN preferred_classifications c USING(catalogue_id,source_id)
        LEFT JOIN (SELECT catalogue_id,source_id,count(DISTINCT planet_name) linked_planet_count
                   FROM native_host_links GROUP BY ALL) h USING(catalogue_id,source_id)''')
    # Export only annotations for the existing viewer's indexed sources. Full
    # archive criteria remain queryable in SQL; the UI index cannot grow to 2B.
    import time
    annotations=database.parent/f'properties-{time.time_ns()}.parquet'
    c.execute(f'''COPY (SELECT o.catalogue_id,o.source_id,c.native_type,c.spectral_group,c.method spectral_type_source,
        c.quality_flag,coalesce(h.n,0)::BIGINT linked_planet_count FROM source_objects o
        LEFT JOIN preferred_classifications c USING(catalogue_id,source_id)
        LEFT JOIN (SELECT catalogue_id,source_id,count(DISTINCT planet_name) n FROM native_host_links GROUP BY ALL) h USING(catalogue_id,source_id)
        WHERE c.native_type IS NOT NULL OR h.n>0) TO {sql(annotations)} (FORMAT PARQUET,COMPRESSION ZSTD)''')
    counts=dict(c.execute('SELECT catalogue_id,count(*) FROM catalogue_objects GROUP BY catalogue_id').fetchall())
    report={'format':'starmaps.catalogue-archive-index.v1','status':'verified','created_utc':utc_now(),
        'catalogue_counts':counts,'full_native_rows_by_product':{k:sum(i['rows'] for _,i in g) for k,g in proof_groups.items()},
        'verified_files_by_product':{k:len(g) for k,g in proof_groups.items()},
        'annotation_rows':pq.ParquetFile(annotations).metadata.num_rows,
        'note':'Source and AP row counts overlap and must not be added as stars. Objects deduplicate by catalogue release/native ID. Archive views use only sealed verified files, never globs or partials.'}
    c.execute('INSERT OR REPLACE INTO build_metadata VALUES (?,?)',['archive-index',json.dumps(report)])
    c.execute('CHECKPOINT');c.close();os.replace(staging,database)
    report['sha256']=file_sha256(database);report['bytes']=database.stat().st_size
    previous_path=database.with_suffix('.json')
    if previous_path.exists():
        previous=json.loads(previous_path.read_text())
        previous.update(sha256=report['sha256'],bytes=report['bytes'],catalogue_counts=counts,archive_index_utc=report['created_utc'])
        durable_json(previous_path,previous)
    durable_json(database.with_suffix('.archive.json'),report)
    durable_json(database.parent/'properties.json',{'status':'verified','file':annotations.name,
        'sha256':file_sha256(annotations),'rows':report['annotation_rows'],'source':str(database),'created_utc':report['created_utc'],
        'scope':'Published types/quality flags and exact NASA release-specific host IDs for indexed viewer sources; absent annotation means unknown.'})
    # Keep one previous sealed annotation file for readers already opening it.
    old=sorted(database.parent.glob('properties-*.parquet'),key=lambda p:p.stat().st_mtime,reverse=True)
    for path in old[2:]:path.unlink()
    return report


def build(destination, *, collection=None, work=None, exoplanets=None):
    destination=Path(destination).resolve();destination.parent.mkdir(parents=True,exist_ok=True)
    if shutil.disk_usage(destination.parent).free < 10*1024**3+24*1024**3:
        raise OSError('Database build requires 24 GiB working allowance above the 10 GiB floor')
    staging=destination.with_suffix('.building.duckdb')
    if staging.exists():raise FileExistsError('Inspect/remove unfinished database before retry: '+str(staging))
    registry=json.loads(Path(collection or ROOT/'data/processed/catalogue_sources.json').read_text())
    c=duckdb.connect(str(staging));c.execute("SET memory_limit='2GB'");c.execute("SET max_temp_directory_size='8GB'");c.execute('SET threads=4')
    schema(c)
    c.executemany('INSERT INTO catalogues VALUES (?,?,?)',[
        ('legacy','Current catalogue','local existing snapshot'),
        ('hipparcos-1997','Hipparcos','ESA1997'),('gaia-dr4','Gaia','DR4')])
    current=Path(registry['sources']['legacy']['path'])
    checked(current,registry['sources']['legacy']['sha256'])
    from starmaps.catalog import load_catalog
    frame=load_catalog(current)
    # Native local HIP labels are local identities, not an asserted crossmatch.
    a=pa.table({'source_id':[str(int(v)) for v in frame.hip],
        'ra_deg':frame.ra_decdeg.to_numpy(float),'dec_deg':frame.dec_decdeg.to_numpy(float)})
    c.register('current_staging',a);add_objects(c,'current_staging','legacy','current-json',None)
    c.execute("INSERT INTO memberships SELECT catalogue_id,source_id,'current' FROM source_objects")
    c.execute('INSERT INTO build_metadata VALUES (?,?)',['current_source',json.dumps({'path':str(current),'sha256':file_sha256(current),'warning':'Legacy prose/colour index is not native spectral classification; no inferred types or host links imported.'})])
    c.execute('INSERT INTO products VALUES (?,?,?,?,?,?)',['current-json','legacy',str(current),file_sha256(current),len(frame),json.dumps({'kind':'existing-legacy-json','note':'Per-field legacy conventions; unverified prose is not a scientific classification.'})])

    hip=Path(registry['sources']['hipparcos-1997']['normalized'])
    hm=json.loads((hip/'manifest.json').read_text())
    for key in ['source_measurements','astrometry','distances']:
        product(c,'hipparcos-'+key,'hipparcos-1997',hip/hm['tables'][key]['file'],hm['tables'][key]['sha256'])
    c.execute(f'''CREATE TEMP VIEW hip_stage AS SELECT CAST(HIP AS VARCHAR) source_id,
        RAdeg ra_deg,DEdeg dec_deg FROM read_parquet({sql(hip/'source_measurements.parquet')})''')
    add_objects(c,'hip_stage','hipparcos-1997','hipparcos-source_measurements',1991.25)
    c.execute("INSERT INTO memberships SELECT catalogue_id,source_id,'hipparcos-complete' FROM source_objects WHERE catalogue_id='hipparcos-1997'")
    c.execute(f'''INSERT INTO classifications SELECT 'hipparcos-1997',CAST(HIP AS VARCHAR),
        'Hipparcos native SpType',SpType,
        CASE WHEN regexp_matches(trim(SpType),'^[OBAFGKM]') THEN substr(trim(SpType),1,1) ELSE 'OTHER' END,
        NULL,'hipparcos-source_measurements' FROM read_parquet({sql(hip/'source_measurements.parquet')})
        WHERE SpType IS NOT NULL AND trim(SpType)!='' ''')
    c.execute(f'''INSERT INTO distance_estimates SELECT 'hipparcos-1997',split_part(source_key,'/',4),
        'inverse_parallax_snr10_v1',distance_pc,NULL,NULL,linearized_error_pc,'hipparcos-distances'
        FROM read_parquet({sql(hip/'distances.parquet')}) WHERE distance_pc IS NOT NULL''')

    gaia=Path(registry['sources']['gaia-dr4']['normalized']);gm=json.loads((gaia/'manifest.json').read_text())
    gp=product(c,'gaia-reviewed','gaia-dr4',gaia/'records.parquet',gm['files']['records.parquet']['sha256'])
    c.execute(f'CREATE VIEW gaia_reviewed_measurements AS SELECT * FROM read_parquet({sql(gp)})')
    c.execute('CREATE TEMP VIEW gaia_stage AS SELECT source_id,ra ra_deg,dec dec_deg FROM gaia_reviewed_measurements')
    add_objects(c,'gaia_stage','gaia-dr4','gaia-reviewed',2017.5)
    for flag,selection in [('in_sky_sample','gaia-bright-G12'),('in_nearby_sample','gaia-nearby-snr10'),('external_core_eligible','gaia-reviewed-3d-core')]:
        c.execute(f"INSERT INTO memberships SELECT 'gaia-dr4',CAST(source_id AS VARCHAR),? FROM gaia_reviewed_measurements WHERE {flag}",[selection])
    c.execute("INSERT INTO distance_estimates SELECT 'gaia-dr4',CAST(source_id AS VARCHAR),'reviewed-inverse-parallax-core',distance_pc,NULL,NULL,review_linearized_error_pc,'gaia-reviewed' FROM gaia_reviewed_measurements WHERE external_core_eligible")

    state_hash=None
    if work:
        work=Path(work).resolve();raw=(work/'state.json').read_bytes()
        import hashlib
        state_hash=hashlib.sha256(raw).hexdigest();state=json.loads(raw);source_paths=[];ap_paths=[];strata=[]
        for p in state['partitions']:
            if not p.get('sample_rows'):continue
            prefix=data_prefix(p)
            for suffix,paths in [('-measurements.parquet',source_paths),('-ap.parquet',ap_paths)]:
                path=work/(prefix+suffix);expected=p['files'][path.name]['sha256']
                product(c,prefix+suffix,'gaia-dr4',path,expected);paths.append(str(path))
            strata.append({'selection_id':p['id'],'sample_rows':p['sample_rows'],'population_rows':p['population_rows'],
                           'inclusion_probability':p['inclusion_probability'],'population_weight':p['population_weight']})
        c.register('strata_staging',pa.Table.from_pylist(strata));c.execute('CREATE TABLE gaia_strata AS SELECT * FROM strata_staging')
        source_list='['+','.join(map(sql,source_paths))+']';ap_list='['+','.join(map(sql,ap_paths))+']'
        c.execute(f'CREATE VIEW gaia_model_measurements AS SELECT * FROM read_parquet({source_list},union_by_name=true,filename=true)')
        c.execute(f'CREATE VIEW gaia_model_parameters AS SELECT * FROM read_parquet({ap_list},union_by_name=true)')
        c.execute('CREATE TEMP VIEW model_stage AS SELECT source_id,ra ra_deg,dec dec_deg FROM gaia_model_measurements')
        add_objects(c,'model_stage','gaia-dr4','gaia-model-partitions',2017.5)
        c.execute("INSERT INTO memberships SELECT 'gaia-dr4',CAST(source_id AS VARCHAR),'gaia-model-sample' FROM gaia_model_measurements")
        c.execute("INSERT INTO distance_estimates SELECT 'gaia-dr4',CAST(source_id AS VARCHAR),'Gaia GSP-Phot model p16/p50/p84',distance_gspphot,distance_gspphot_lower,distance_gspphot_upper,NULL,'gaia-model-ap-partitions' FROM gaia_model_parameters")
        collection_product(c,'gaia-model-partitions','gaia-dr4',[Path(p).name for p in source_paths])
        collection_product(c,'gaia-model-ap-partitions','gaia-dr4',[Path(p).name for p in ap_paths])
        c.execute('INSERT INTO build_metadata VALUES (?,?)',['gaia_state',json.dumps({'sha256':state_hash,'rows':sum(p['sample_rows'] for p in state['partitions']),'sampling':state['sampling'],'distance_method':state['distance_method']})])

    if exoplanets:
        ep=Path(exoplanets).resolve();em=json.loads((ep/'manifest.json').read_text())
        if em['status']!='verified':raise ValueError('NASA snapshot is not verified')
        path=product(c,'nasa-pscomppars','nasa-exoplanets',ep/em['file'],em['sha256'])
        c.execute(f'CREATE VIEW planet_measurements AS SELECT * FROM read_parquet({sql(path)})')
        native=pq.read_table(path,columns=['pl_name','gaia_dr4_id','hip_name'])
        links=[]
        for row in native.to_pylist():
            for cat,col in [('gaia-dr4','gaia_dr4_id'),('hipparcos-1997','hip_name')]:
                identity=exact_host_id(row[col],cat)
                if identity:links.append({'catalogue_id':cat,'source_id':identity,'planet_name':row['pl_name'],'evidence':'NASA pscomppars.'+col})
        if links:
            c.register('host_staging',pa.Table.from_pylist(links))
            c.execute('CREATE TABLE archive_host_identifiers AS SELECT * FROM host_staging')
            c.execute('INSERT INTO host_links SELECT h.* FROM host_staging h JOIN source_objects o USING(catalogue_id,source_id)')

    # No classification or lack of a planet link is interpreted as absence.
    checks={k:c.execute(q).fetchone()[0] for k,q in {
        'duplicate_identities':"SELECT count(*) FROM (SELECT catalogue_id,source_id,count(*) n FROM objects GROUP BY ALL HAVING n>1)",
        'orphan_memberships':"SELECT count(*) FROM memberships m ANTI JOIN source_objects o USING(catalogue_id,source_id)",
        'orphan_host_links':"SELECT count(*) FROM host_links h ANTI JOIN source_objects o USING(catalogue_id,source_id)"}.items()}
    if any(checks.values()):raise ValueError('Database integrity failed '+str(checks))
    counts=c.execute('SELECT catalogue_id,count(*) FROM source_objects GROUP BY catalogue_id ORDER BY catalogue_id').fetchall()
    selections=c.execute('SELECT selection_id,count(*) FROM memberships GROUP BY selection_id ORDER BY selection_id').fetchall()
    report={'format':'starmaps.catalogue-database.v1','status':'verified','created_utc':utc_now(),
        'database':str(destination),'catalogue_counts':dict(counts),'selection_counts':dict(selections),
        'integrity':checks,'gaia_state_sha256':state_hash,'current_default':registry['active_app_default'],
        'host_links':c.execute('SELECT count(*) FROM host_links').fetchone()[0],
        'limits':'Catalogue entries are release-specific observed sources, not a resolved census of physical stars. Native measurement products and methods remain separate. Missing types/host links are unknown.'}
    c.execute('INSERT INTO build_metadata VALUES (?,?)',['verification',json.dumps(report)])
    c.execute('CHECKPOINT');c.close()
    report['sha256']=file_sha256(staging);report['bytes']=staging.stat().st_size
    os.replace(staging,destination);durable_json(destination.with_suffix('.json'),report)
    return report

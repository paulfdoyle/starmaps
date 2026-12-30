#!/usr/bin/env python3
"""Independent exact-parent, native-value, unit, position and subset verification."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys

import duckdb
import numpy as np
import pyarrow.parquet as pq
from astropy.coordinates import SkyCoord
from astropy import units as u

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from starmaps.gaia_young import WORK, HOT_ROWS, quote
from starmaps.hipparcos_download import file_sha256


def files_sql(files):
    return '['+','.join(quote(p['path']) for p in files if p.get('rows',1))+']'


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work',type=Path,default=WORK)
    parser.add_argument('--output',type=Path,default=ROOT/'data/processed/gaia-young-verification')
    args=parser.parse_args();root=args.work.resolve();args.output.mkdir(parents=True,exist_ok=True)
    manifest_path=root/'sample-v1/manifest.json'
    manifest=json.loads(manifest_path.read_text())
    hot=json.loads((root/'hot/manifest.json').read_text())
    base=json.loads((root/'base/manifest.json').read_text())
    enrich=json.loads((root/'enrichment/manifest.json').read_text())
    assert hot['rows']==HOT_ROWS and manifest['rows']==base['rows']==enrich['parent_rows']
    assert file_sha256(root/'base/manifest.json')==manifest['base_manifest_sha256']
    assert file_sha256(root/'enrichment/manifest.json')==manifest['enrichment_manifest_sha256']
    assert file_sha256(root/'sample-v1/selection.json')==manifest['selection_sha256']
    rehashed=0
    for collection in [hot['files'],base['files'],enrich['partitions'],manifest['source_quality_files'],manifest['files']]:
        for item in collection:
            if not item['rows']:continue
            assert file_sha256(item['path'])==item['sha256']
            assert pq.ParquetFile(item['path']).metadata.num_rows==item['rows']
            rehashed+=1
    c=duckdb.connect();c.execute("SET memory_limit='2GB'");c.execute("SET max_temp_directory_size='2GB'");c.execute('SET threads=2')
    for name,collection in [('hot',hot['files']),('parents',manifest['files']),('base',base['files']),('enriched',enrich['partitions']),('sq',manifest['source_quality_files'])]:
        c.execute('CREATE VIEW '+name+' AS SELECT * FROM read_parquet('+files_sql(collection)+')')
    hrows,hunique=c.execute('SELECT count(*),count(DISTINCT source_id) FROM hot').fetchone()
    assert hrows==hunique==HOT_ROWS
    rows,unique=c.execute('SELECT count(*),count(DISTINCT source_id) FROM parents').fetchone()
    assert rows==unique==manifest['rows']
    # Independent parent membership, including records rejected from every map.
    missing,extra=c.execute("SELECT (SELECT count(*) FROM (SELECT source_id FROM hot WHERE flags_esphs IN ('0','1') AND teff_esphs>10000 EXCEPT SELECT source_id FROM parents)),(SELECT count(*) FROM (SELECT source_id FROM parents EXCEPT SELECT source_id FROM hot WHERE flags_esphs IN ('0','1') AND teff_esphs>10000))").fetchone()
    assert missing==extra==0
    hot_fields=pq.read_schema(hot['files'][0]['path']).names
    different=' OR '.join(f'p.{n} IS DISTINCT FROM h.{n}' for n in hot_fields)
    assert c.execute('SELECT count(*) FROM parents p JOIN hot h USING(source_id) WHERE '+different).fetchone()[0]==0
    # Check every retained native base/enrichment value, not just selected IDs.
    for relation,prefix in [('base',''),('enriched','q_'),('sq','')]:
        names=[r[0] for r in c.execute('DESCRIBE '+relation).fetchall() if r[0]!='source_id']
        different=' OR '.join(f'p.{prefix+n} IS DISTINCT FROM b.{n}' for n in names)
        assert c.execute(f'SELECT count(*) FROM parents p JOIN {relation} b USING(source_id) WHERE '+different).fetchone()[0]==0
    schema=pq.read_schema(manifest['files'][0]['path'])
    for name,unit in [('teff_esphs','K'),('s_ra','deg'),('s_parallax','mas'),
                      ('a_distance_gspphot','pc'),('a_distance_gspphot_lower','pc'),
                      ('a_distance_gspphot_upper','pc'),('ag_esphs','mag'),
                      ('q_ag_gspphot','mag'),('q_age_gspphot','Gyr')]:
        assert schema.field(name).metadata[b'unit'].decode()==unit
    stats={}
    for profile,expected in manifest['profiles'].items():
        n=c.execute('SELECT count(*) FROM parents WHERE '+profile).fetchone()[0]
        assert n==expected
        stats[profile]=n
    assert c.execute('SELECT count(*) FROM parents WHERE nearby_ob_candidates IS DISTINCT FROM (selection_failure_mask=0)').fetchone()[0]==0
    assert c.execute('SELECT count(*) FROM parents WHERE nearby_ob_candidates AND (galactic_x_pc IS NULL OR a_distance_gspphot IS NULL OR a_distance_gspphot<=0 OR a_distance_gspphot>5000 OR abs(galactic_z_pc)>=300 OR flags_esphs<>\'0\' OR s_unreliable_astrometry IS DISTINCT FROM false OR sq_astrometric_gof_al>3 OR corrected_parallax_snr<5)').fetchone()[0]==0
    # Numerical invariants apply to the entire selected sample.
    radial_error=c.execute('SELECT max(abs(sqrt(pow(galactic_x_pc+8200,2)+pow(galactic_y_pc,2)+pow(galactic_z_pc,2))-a_distance_gspphot)) FROM parents WHERE nearby_ob_candidates').fetchone()[0]
    assert radial_error is not None and radial_error<1e-6
    chosen=c.execute('SELECT * FROM parents WHERE nearby_ob_candidates ORDER BY source_id LIMIT 512').to_arrow_table()
    ref=SkyCoord(ra=chosen['s_ra'].to_numpy()*u.deg,dec=chosen['s_dec'].to_numpy()*u.deg,
                 distance=chosen['a_distance_gspphot'].to_numpy()*u.pc).galactic.cartesian.xyz.to_value(u.pc);ref[0]-=8200
    actual=np.array([chosen['galactic_'+a+'_pc'].to_numpy() for a in ['x','y','z']])
    coordinate_error=float(np.max(np.abs(actual-ref)));assert coordinate_error<1e-6
    summaries={}
    for profile in stats:
        summaries[profile]=c.execute('SELECT median(a_distance_gspphot),median(native_model_relative_half_interval),median(corrected_parallax_snr),median(parallax_model_discrepancy_sigma) FROM parents WHERE '+profile).fetchone()
    report={'status':'verified_native_values_exact_membership_units_coordinates_and_subset_counts',
            'sample_manifest_sha256':file_sha256(manifest_path),'full_ap_hot_rows':HOT_ROWS,
            'parent_rows':rows,'parent_missing':missing,'parent_extra':extra,'duplicate_parent_ids':rows-unique,
            'all_hot_base_enrichment_native_values_match':True,'rehashed_files':rehashed,
            'profiles':stats,'profile_medians_distance_pc_relative_half_interval_corrected_snr_disagreement_sigma':summaries,
            'max_selected_radial_norm_error_pc':radial_error,'max_independent_coordinate_error_pc':coordinate_error,
            'sky_only_or_missing_model_distance_rows':manifest['sky_only_or_missing_model_distance_rows'],
            'disk_free_gib':shutil.disk_usage(root).free/1024**3,
            'interpretation':'Verified candidate selection, not confirmed individual youth, volume completeness or spiral-arm membership. GSP-Phot distances/ages are model estimates with systematic uncertainties.',
            'native_inputs_modified':False,'current_default_changed':False}
    (args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    plot(c,args.output,stats)
    c.close();print(json.dumps(report,indent=2))


def plot(c,output,counts):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(2,2,figsize=(12,11),constrained_layout=True)
    for ax,profile,title,alt in [
        (axes[0,0],'nearby_ob_candidates','Nearby OB candidates · native GSP-Phot positions',False),
        (axes[0,1],'nearby_ob_candidates','Same sources · corrected-parallax comparison',True),
        (axes[1,0],'younger_hot_candidates','Conservative hotter subset · Teff − uncertainty >15000 K',False),
        (axes[1,1],'model_age_upper_200myr','Native model-age upper bound ≤200 Myr',False)]:
        table=c.execute('SELECT galactic_x_pc,galactic_y_pc,a_distance_gspphot,a_distance_gspphot_lower,a_distance_gspphot_upper,inverse_corrected_parallax_high_snr_pc FROM parents WHERE '+profile+' ORDER BY source_id').fetchnumpy()
        x,y=table['galactic_x_pc']/1000,table['galactic_y_pc']/1000
        if alt:
            ratio=table['inverse_corrected_parallax_high_snr_pc']/table['a_distance_gspphot']
            x=(x+8.2)*ratio-8.2;y=y*ratio
        ax.set_facecolor('#060a0e')
        ax.scatter(x,y,s=.35,c='#77caff',alpha=.7,rasterized=True,linewidths=0)
        if ax is axes[0,0] and len(x):
            from matplotlib.collections import LineCollection
            sample=np.linspace(0,len(x)-1,min(128,len(x)),dtype=int)
            lo=table['a_distance_gspphot_lower'][sample]/table['a_distance_gspphot'][sample]
            hi=table['a_distance_gspphot_upper'][sample]/table['a_distance_gspphot'][sample]
            segments=np.stack([np.column_stack([(x[sample]+8.2)*lo-8.2,y[sample]*lo]),
                               np.column_stack([(x[sample]+8.2)*hi-8.2,y[sample]*hi])],axis=1)
            ax.add_collection(LineCollection(segments,colors='#b0bec5',linewidths=.35,alpha=.3,
                                             label='Formal distance intervals (128 shown)'))
        ax.scatter([-8.2],[0],marker='*',s=110,c='#ffe064',edgecolors='black',linewidths=.6,label='Sun')
        ax.set(xlim=(-14.2,-2.2),ylim=(-6,6),aspect='equal',xlabel='Galactic x (kpc)',ylabel='Galactic y (kpc)')
        in_frame=int(((x>=-14.2)&(x<=-2.2)&(y>=-6)&(y<=6)).sum())
        ax.set_title(title+'\n'+f'{counts[profile]:,} sources; {in_frame:,} in frame',fontsize=10)
        ax.annotate('Galactic centre →\n(0,0), outside frame',xy=(-2.3,0),ha='right',va='center',color='#b0bec5',fontsize=8)
        ax.grid(alpha=.12);ax.legend(loc='upper left',fontsize=8)
    fig.suptitle('Verified Gaia DR4 young-star tracer candidates · individual stars\n'
                 'No synthetic stars, fitted arms or density smoothing',fontsize=14)
    fig.supxlabel('Explicit nearby selection: native distance ≤5 kpc; |z|<300 pc. '
                  'Candidates and native ages are uncertain; these panels do not confirm spiral-arm assignments.\n'
                  'Alternative distances use the same Gaia data and are a sensitivity check, not independent validation.',fontsize=9)
    fig.savefig(output/'nearby-young-stars.png',dpi=180);plt.close(fig)


if __name__=='__main__':main()

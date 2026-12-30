#!/usr/bin/env python3
"""Read exact native Cloud-domain coordinates after a generous ID-pixel prefilter."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from astropy_healpix import HEALPix

from gaia_diagnostic_io import digest,save,now
from starmaps.membership_distance import unit_vectors,CLOUD_FOOTPRINTS

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'datasets/gaia-light-diagnostics/membership-inputs'


def main():
    table=pq.read_table(OUT/'cloud-data.parquet',columns=['source_id']);ids=table['source_id'].to_numpy()
    lon,lat=HEALPix(nside=4096,order='nested').healpix_to_lonlat(ids>>35)
    vectors=unit_vectors(lon.deg,lat.deg);candidate=np.zeros(len(ids),dtype=np.bool_)
    for ra,dec,radius in CLOUD_FOOTPRINTS:
        centre=unit_vectors(np.array([ra]),np.array([dec]))[:,0]
        candidate |=vectors.T@centre>=np.cos(np.deg2rad(radius+.05))
    selected=np.sort(ids[candidate]);del table,ids,vectors,lon,lat
    source=json.loads((ROOT/'datasets/gaia-light-diagnostics/full-galaxy-prior-render/inputs.json').read_text())
    jobs=[]
    for proof in source['files']:
        lo=np.searchsorted(selected,proof['id_min']);hi=np.searchsorted(selected,proof['id_max'],side='right')
        if hi>lo:jobs.append((proof,selected[lo:hi]))
    def one(job):
        proof,targets=job;path=Path(proof['path']);stat=path.stat()
        assert stat.st_size==proof['verified_stat']['bytes']
        if stat.st_mtime_ns!=proof['verified_stat']['modified_ns']:assert digest(path)==proof['sha256']
        t=pq.read_table(path,columns=['source_id','ra','dec'],use_threads=False)
        native=t['source_id'].to_numpy();position=np.searchsorted(native,targets);valid=position<len(native)
        valid[valid]&=native[position[valid]]==targets[valid]
        return t.take(pa.array(position[valid]))
    tables=[]
    # Bounded batches avoid retaining a future for every large source file.
    with ThreadPoolExecutor(max_workers=8) as pool:
        for start in range(0,len(jobs),8):
            tables.extend(pool.map(one,jobs[start:start+8]))
            print('Cloud-coordinate native files',min(start+8,len(jobs)),'/',len(jobs),flush=True)
    result=pa.concat_tables(tables).sort_by('source_id')
    pq.write_table(result,OUT/'cloud-native-coordinates.parquet',compression='zstd')
    save(OUT/'cloud-native-coordinates.json',{'rows':len(result),'coarse_candidates':len(selected),
         'source_files':len(jobs),'completed_utc':now(),'sha256':digest(OUT/'cloud-native-coordinates.parquet'),
         'id_pixel_prefilter_margin_degrees':.05,'final_eligibility_uses_exact_native_coordinates':True})
    print('Exact native Cloud-domain coordinates',len(result),flush=True)


if __name__=='__main__':main()

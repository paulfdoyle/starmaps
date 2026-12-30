#!/usr/bin/env python3
"""Bounded identical-record/field comparison of original TAP and official bulk."""
import argparse,json,pathlib,sys,time,traceback
import numpy as np
import pyarrow.parquet as pq
root=pathlib.Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'src'))
from starmaps import gaia_bulk as bulk,gaia_galaxy as gg,gaia_download as gd
from starmaps.gaia_bulk_transport import BulkStore
from starmaps.tap_client import TapClient
from starmaps.hipparcos_download import file_sha256
parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=pathlib.Path,required=True)
args=parser.parse_args();out=args.output.resolve();out.mkdir(parents=True,exist_ok=False)
old=root/'data/raw/in-progress/gaia-structure-v2/bulk-v1';infos=[]
for p in (old/'cells').glob('*/summary.json'):
 info=json.loads(p.read_text());infos.extend(info['native_files']['source'])
chosen=[]
for face in [0,4,8]:
 candidates=[i for i in infos if int(i['native_file']['entry']['region'][0],16)==face and 8*2**20<=i['native_file']['entry']['bytes']<=32*2**20]
 if not candidates:candidates=[i for i in infos if int(i['native_file']['entry']['region'][0],16)==face]
 chosen.append(min(candidates,key=lambda i:i['native_file']['entry']['bytes']))
store=BulkStore(out/'bulk',work=out/'work',output=out/'native',transfer_limit=512*2**20,cache_limit=256*2**20)
client=TapClient(gd.TAP_URL,timeout=60,retries=0);results=[]
for number,known in enumerate(chosen):
 entry=known['native_file']['entry'];result={'region':entry['region'],'expected_rows':known['native_rows'],'bulk_input_bytes':entry['bytes'],'scope':'same complete source-ID interval; same 37 native fields; no magnitude/distance cuts or ORDER BY'}
 try:
  began=time.monotonic();path,receipt=store.download(entry);table,_=bulk.native_table(pq.ParquetFile(path).read(columns=list(gg.FIELDS)),gg.FIELDS);gg.validate(table)
  assert len(table)==known['native_rows'];ids=np.asarray(table['source_id']);assert len(set(map(int,ids)))==len(ids)
  result['bulk_seconds']=time.monotonic()-began
  query=f'SELECT {", ".join(gg.FIELDS)} FROM gaiadr4.gaia_source WHERE source_id >= {known["id_min"]} AND source_id <= {known["id_max"]}'
  vot=out/f'tap-{number}.vot';began=time.monotonic();http=client.sync(query,vot,maxrec=known['native_rows']+1,max_bytes=512*2**20);tap,fields=gd.read_result(vot);gg.validate(tap)
  assert len(tap)==len(table);tap.sort('source_id');table.sort('source_id');assert np.array_equal(tap['source_id'],table['source_id'])
  equivalents=0
  for name in gg.FIELDS:
   x,y=table[name],tap[name];mx,my=np.ma.getmaskarray(x),np.ma.getmaskarray(y)
   if x.dtype.kind in 'US':
    ax=np.asarray(x).astype(str);ay=np.asarray(y).astype(str);emptyx=mx|(ax=='');emptyy=my|(ay=='');assert np.array_equal(emptyx,emptyy),name;assert np.array_equal(ax[~emptyx],ay[~emptyy]),name;equivalents+=int(np.sum(mx!=my))
   else:
    assert np.array_equal(mx,my),name;assert np.array_equal(np.asarray(x)[~mx],np.asarray(y)[~my]),name
  result.update(verified=True,tap_seconds=time.monotonic()-began,tap_bytes=http['bytes'],query=query,tap_receipt=http,missing_string_encoding_equivalences=equivalents)
  result['tap_speedup']=result['bulk_seconds']/result['tap_seconds']
 except Exception as error:
  result.update(verified=False,error=f'{type(error).__name__}: {error}');print(traceback.format_exc(),flush=True)
 results.append(result);(out/'trials.json').write_text(json.dumps(results,indent=2)+'\n');print(json.dumps(result),flush=True)
valid=all(r['verified'] for r in results)
answer={'scope':'cold bounded main-source full-file projection versus original TAP range downloader; 37 fields and exact same ID sets; three separated sky faces; excludes AP enrichment and scale extrapolation','trials':results,'all_verified':valid,'switch_gate_speedup':1.25,'adopt_original_route':valid and sum(r['bulk_seconds'] for r in results)>1.25*sum(r['tap_seconds'] for r in results)}
(out/'report.json').write_text(json.dumps(answer,indent=2)+'\n')

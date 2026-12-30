"""Bounded, checksummed, resumable downloads from Gaia's official bulk CDN."""
import hashlib
from http.client import IncompleteRead
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import time
from collections import deque
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from starmaps.catalog_download import utc_now
from starmaps.gaia_async import durable_json
from starmaps.gaia_galaxy import MIB, GIB, require, disk_guard
from starmaps.hipparcos_download import file_sha256
from starmaps.acquisition_budget import GAIA_WORK, GAIA_OUTPUT, gaia_limits

CDN = 'https://cdn.gea.esac.esa.int/Gaia/gdr4/'
PRODUCTS = {'source': 'GaiaSource', 'ap': 'Astrophysical_parameters/ApXp'}


def transient(error):
    if isinstance(error,HTTPError): return error.code in (429,500,502,503,504)
    return isinstance(error,(URLError,TimeoutError,ConnectionError,IncompleteRead,EOFError))


def md5_file(path):
    digest = hashlib.md5(usedforsecurity=False)
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(8*MIB), b''): digest.update(block)
    return digest.hexdigest()


def region_bounds(region):
    require(bool(re.fullmatch(r'[0-9AB][0-3]{2,6}', region)), 'Invalid Gaia bulk region')
    level = len(region)-1
    index = int(region[0], 16)*4**level+int(region[1:], 4)
    width = 2**(59-2*level)
    return index*width, (index+1)*width


class BulkStore:
    def __init__(self, root, *, transfer_limit=8*GIB, cache_limit=8*GIB,
                 work=GAIA_WORK, output=GAIA_OUTPUT, opener=urlopen, sleep=time.sleep,
                 monotonic=time.monotonic, wall_time=time.time, max_bytes=None, reserve=None,
                 products=None):
        self.root, self.work, self.output = Path(root), Path(work), Path(output)
        for path in (self.root, self.work, self.output): path.mkdir(parents=True, exist_ok=True)
        self.transfer_limit, self.cache_limit = transfer_limit, cache_limit
        self.products = dict(PRODUCTS if products is None else products)
        require(bool(self.products) and all(re.fullmatch(r'[A-Za-z0-9_/]+', p)
                and '..' not in p for p in self.products.values()), 'Invalid bulk product paths')
        self.opener, self.sleep = opener, sleep
        self.max_bytes, self.reserve = gaia_limits(self.work, self.output, max_bytes, reserve)
        self.cap_path = self.root/'transfer.json'
        self.metrics = json.loads(self.cap_path.read_text()) if self.cap_path.exists() else {'wire_bytes':0, 'requests':0, 'created_utc':utc_now()}
        self.monotonic, self.wall_time = monotonic, wall_time
        self.started = monotonic()
        self._last_save = self.started
        self._samples = deque([(self.started,self.metrics['wire_bytes'])])
        self._cell = None
        self._cell_pending = {}
        self._cell_total = None
        self._plan_pending = None
        self._plan_total = None
        self._phase = 'starting'
        self._transfer_remaining = None
        self._retained_upper = None
        self.guard()
        self.tick(force=True)

    def tick(self, *, force=False):
        """Publish local telemetry at most once a second; no network polling."""
        now=self.monotonic()
        if not force and now-self._last_save<1: return
        self._samples.append((now,self.metrics['wire_bytes']))
        while len(self._samples)>2 and self._samples[1][0]<now-30:self._samples.popleft()
        elapsed=now-self._samples[0][0]
        rate=(self.metrics['wire_bytes']-self._samples[0][1])/elapsed if elapsed>=2 else None
        self.metrics.update(telemetry_version=1,updated_utc=utc_now(),updated_unix_seconds=self.wall_time(),
            transfer_limit_bytes=self.transfer_limit,recent_bytes_per_second=rate,phase=self._phase,
            cell=self._cell,cell_transfer_total_bytes=self._cell_total,
            cell_transfer_remaining_bytes=sum(self._cell_pending.values()) if self._cell is not None else None,
            plan_transfer_total_bytes=self._plan_total,
            plan_transfer_remaining_bytes=sum(self._plan_pending.values()) if self._plan_pending is not None else None)
        durable_json(self.cap_path,self.metrics);self._last_save=now

    def phase(self, phase):
        self._phase=phase;self.tick(force=True)

    def begin_cell(self, cell, entries):
        self._cell=cell;self._cell_total=sum(e['bytes'] for e in entries);self._cell_pending={}
        for entry in entries:
            self._cell_pending[entry['url']]=self._remaining(entry)
        self.phase('processing' if not any(self._cell_pending.values()) else 'preparing_cell')

    def _remaining(self, entry):
        token=hashlib.sha256(entry['url'].encode()).hexdigest()[:24]
        processed=self.root/'spool'/(token+'.json')
        cached=self.root/'cache'/(token+'.parquet');partial=cached.with_suffix('.parquet.part')
        if processed.exists() or (cached.exists() and cached.stat().st_size==entry['bytes']):return 0
        return max(0,entry['bytes']-(partial.stat().st_size if partial.exists() else 0))

    def remaining_bytes(self, entry):
        """Local scheduling estimate only; download/processing still verify data."""
        return self._remaining(entry)

    def begin_plan(self, entries):
        self._plan_total=sum(e['bytes'] for e in entries)
        self._plan_pending={e['url']:self._remaining(e) for e in entries}
        self.tick(force=True)

    def _pending(self, url, remaining):
        if url in self._cell_pending:self._cell_pending[url]=remaining
        if self._plan_pending is not None and url in self._plan_pending:self._plan_pending[url]=remaining

    def guard(self, pending=0, *, transfer_write=False):
        if not transfer_write:
            result = disk_guard(self.work, self.output, pending, max_bytes=self.max_bytes, reserve=self.reserve)
            self._retained_upper = result['retained_bytes']
            return result
        # A complete request is reserved by a full scan before it starts. Only
        # this locked writer may grow the workspace during that request. Count
        # every received byte conservatively; deletions never create extra room
        # until the next scan. Keep 2 MiB for atomic telemetry/receipt overhead.
        require(self._retained_upper is not None and self._transfer_remaining is not None,
                'Missing full-file transfer reservation')
        upper = self._retained_upper + pending
        if upper + 2*MIB > self.max_bytes:
            raise OSError('Gaia galaxy workspace/candidate byte cap reached; checkpoint preserved')
        free = min(shutil.disk_usage(self.work).free, shutil.disk_usage(self.output).free)
        if free - pending - 2*MIB < self.reserve:
            raise OSError('Gaia galaxy free-space reserve reached; checkpoint preserved')
        self._retained_upper = upper
        return {'retained_bytes':upper, 'free_bytes':free, 'reserve_bytes':self.reserve,
                'max_workspace_and_candidate_bytes':self.max_bytes}

    def _open(self, url, headers=None):
        require(url.startswith(CDN), 'Bulk URL must remain under the Gaia DR4 CDN')
        self.metrics['requests'] += 1
        self.tick(force=True)
        response = self.opener(Request(url, headers={'User-Agent':'starmaps-gaia-bulk/1.0', 'Accept-Encoding':'identity', **(headers or {})}), timeout=60)
        require(response.geturl().startswith(CDN), 'Bulk redirect left the Gaia CDN')
        return response

    def _record(self, count):
        require(self.transfer_limit is None or self.metrics['wire_bytes']+count <= self.transfer_limit, 'Bulk transfer limit reached; resume checkpoint retained')
        self.metrics['wire_bytes'] += count
        if self._transfer_remaining is None:
            self.guard(count)
        else:
            require(count <= self._transfer_remaining, 'Oversized bulk response')
            self.guard(count, transfer_write=True)
            self._transfer_remaining -= count

    def metadata(self, product, filename):
        path = self.root/'manifests'/(product+'-'+filename)
        path.parent.mkdir(parents=True, exist_ok=True)
        receipt = path.with_suffix(path.suffix+'.http.json')
        if path.exists():
            require(receipt.exists() and file_sha256(path) == json.loads(receipt.read_text())['sha256'], 'Changed bulk manifest')
            return path
        url = CDN+self.products[product]+'/'+filename
        self.guard(16*MIB)
        with self._open(url) as response:
            data = response.read(8*MIB+1)
            require(len(data) <= 8*MIB, 'Oversized bulk manifest')
            self._record(len(data))
            path.write_bytes(data)
            durable_json(receipt, {'url':url, 'retrieved_utc':utc_now(), 'bytes':len(data), 'sha256':file_sha256(path),
                'etag':response.headers.get('ETag'), 'last_modified':response.headers.get('Last-Modified')})
        self.tick(force=True)
        return path

    def manifests(self):
        result = {}
        for product in self.products:
            sizes_path = self.metadata(product, '_data_file_sizes.txt')
            sums_path = self.metadata(product, '_MD5SUM.txt')
            sizes, sums = {}, {}
            for line in sizes_path.read_text().splitlines():
                path, size = line.split(); require(path not in sizes, 'Duplicate bulk size entry'); sizes[path] = int(size)
            for line in sums_path.read_text().splitlines():
                checksum, path = line.split(); require(path not in sums, 'Duplicate bulk checksum entry'); sums[path] = checksum
            require(sizes.keys() == sums.keys(), 'Bulk checksum/size inventories differ')
            entries = []
            for path, size in sizes.items():
                require(path.startswith('./data/') and '..' not in PurePosixPath(path).parts and size > 0
                    and bool(re.fullmatch('[a-f0-9]{32}', sums[path])), 'Invalid bulk manifest entry')
                region = re.search(r'/region=([0-9AB][0-3]+)/', path)
                require(region is not None, 'Missing bulk sky region'); region_bounds(region[1])
                entries.append({'product':product, 'path':path, 'region':region[1], 'bytes':size, 'md5':sums[path],
                    'url':CDN+self.products[product]+'/'+path.removeprefix('./')})
            result[product] = entries
        # A complete, disjoint cover proves that selecting by three-character
        # prefix includes every region in each level-2 sky cell.
        if 'source' in result and 'ap' in result:
            require({e['region'] for e in result['source']} == {e['region'] for e in result['ap']},
                    'Source/AP region inventories differ')
        for entries in result.values():
            spans = sorted(region_bounds(region) for region in {e['region'] for e in entries})
            require(spans and spans[0][0] == 0 and spans[-1][1] == 12*2**59
                and all(a[1] == b[0] for a,b in zip(spans, spans[1:])), 'Bulk regions have gaps or overlaps')
        return result

    def evict(self, required=0):
        cache = self.root/'cache'; cache.mkdir(exist_ok=True)
        used = sum(p.stat().st_size for p in cache.glob('*.parquet*') if p.is_file())
        if used+required <= self.cache_limit: return
        for receipt_path in sorted(cache.glob('*.json'), key=lambda p:p.stat().st_mtime):
            receipt = json.loads(receipt_path.read_text())
            if not receipt.get('consumed'): continue
            path = cache/receipt['filename']
            if path.exists():
                used -= path.stat().st_size; path.unlink()
            if used+required <= self.cache_limit: return
        require(used+required <= self.cache_limit, 'Bulk cache limit reached; unfinished files retained')

    def download(self, entry):
        token = hashlib.sha256(entry['url'].encode()).hexdigest()[:24]
        cache = self.root/'cache'; cache.mkdir(exist_ok=True)
        path = cache/(token+'.parquet'); partial = path.with_suffix('.parquet.part'); receipt_path = path.with_suffix('.json')
        if path.exists() and receipt_path.exists():
            receipt = json.loads(receipt_path.read_text())
            require(receipt['entry'] == entry and path.stat().st_size == entry['bytes']
                and file_sha256(path) == receipt['sha256'], 'Changed verified bulk file')
            return path, receipt
        if path.exists():
            require(path.stat().st_size == entry['bytes'] and md5_file(path) == entry['md5'], 'Unreceipted bulk file differs')
        else:
            self.evict(entry['bytes']-(partial.stat().st_size if partial.exists() else 0))
            for attempt in range(6):
                offset = partial.stat().st_size if partial.exists() else 0
                require(offset <= entry['bytes'], 'Oversized partial bulk file')
                # A connection can fail after writing its final block but before
                # promotion. Do not request bytes=N- for an N-byte file (416).
                # The official checksum below still gates promotion.
                if offset == entry['bytes']:
                    break
                self.guard(entry['bytes']-offset+2*MIB)
                require(self.transfer_limit is None or self.metrics['wire_bytes']+entry['bytes']-offset <= self.transfer_limit, 'Bulk transfer limit reached; checkpoint retained')
                try:
                    self._transfer_remaining = entry['bytes']-offset
                    self._pending(entry['url'],entry['bytes']-offset)
                    self.phase('downloading')
                    with self._open(entry['url'], {'Range':f'bytes={offset}-'} if offset else {}) as response:
                        if offset:
                            require(response.status == 206 and response.headers.get('Content-Range') ==
                                f'bytes {offset}-{entry["bytes"]-1}/{entry["bytes"]}', 'Server did not honor exact resume range')
                        else: require(response.status == 200, 'Unexpected bulk download response')
                        require(int(response.headers['Content-Length']) == entry['bytes']-offset, 'Bulk response length changed')
                        with partial.open('ab') as stream:
                            while block := response.read(4*MIB):
                                self._record(len(block)); stream.write(block)
                                require(stream.tell() <= entry['bytes'], 'Oversized bulk response')
                                self._pending(entry['url'],entry['bytes']-stream.tell())
                                self.tick()
                            stream.flush(); os.fsync(stream.fileno())
                    require(partial.stat().st_size == entry['bytes'], 'Incomplete bulk response')
                    break
                except (URLError, TimeoutError, ConnectionError, EOFError, IncompleteRead) as error:
                    self.phase('waiting_network')
                    if isinstance(error, HTTPError) and error.code not in (429,500,502,503,504): raise
                    if attempt == 5: raise
                    self.sleep(min(5*2**attempt,120))
                finally:
                    self._transfer_remaining = None
                    self.tick(force=True)
            self.phase('verifying_file')
            require(md5_file(partial) == entry['md5'], 'Official bulk file checksum mismatch')
            os.replace(partial, path)
        receipt = {'entry':entry, 'filename':path.name, 'bytes':path.stat().st_size,
            'sha256':file_sha256(path), 'md5':entry['md5'], 'verified_utc':utc_now(), 'consumed':False}
        durable_json(receipt_path, receipt)
        self._pending(entry['url'],0)
        self.phase('processing')
        return path, receipt

    def consumed(self, path):
        receipt_path = Path(path).with_suffix('.json'); receipt = json.loads(receipt_path.read_text())
        receipt['consumed'] = True; durable_json(receipt_path, receipt)

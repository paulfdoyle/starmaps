"""One-at-a-time, checksum-pinned acquisition of actual rover stereo patches."""
import concurrent.futures
import hashlib
import gzip
import json
from pathlib import Path
import shutil
import threading
import time

import requests
try:
    from .build_mars_stereo_site import build, REV
except ImportError:
    from build_mars_stereo_site import build, REV

MAX_CACHE_BYTES = 512_000_000
VERSION = 1
POOL = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix='mars-stereo')
LOCK = threading.Lock()
JOB = None
FAILURES = {}
SELECTED = None
ASSET_KEYS = ('height', 'coverage', 'mesh', 'render_mesh', 'surface', 'texture', 'sky')


def compact(folder, manifest):
    """Keep derived meshes compressed; raw remote inputs are reproducible pins."""
    for key in ('mesh', 'render_mesh'):
        asset = manifest[key]
        if asset.get('encoding') == 'gzip':
            continue
        raw = (folder / asset['path']).read_bytes()
        name = asset['path'] + '.gz'
        encoded = gzip.compress(raw, compresslevel=5, mtime=0)
        (folder / name).write_bytes(encoded)
        manifest[key] = dict(path=name, sha256=hashlib.sha256(encoded).hexdigest(),
                             encoding='gzip', decoded_size=len(raw),
                             decoded_sha256=hashlib.sha256(raw).hexdigest())
    keep = {manifest[k]['path'] for k in ASSET_KEYS}
    for name in ('terrain.mesh', 'terrain-render.mesh', 'sky.jpg'):
        if name not in keep:
            (folder / name).unlink(missing_ok=True)
    # Source URLs, source hashes and complete station metadata live in the
    # manifest/index. Retaining a second GLB/photo set wastes the terrain cache.
    shutil.rmtree(folder / 'sources', ignore_errors=True)


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1_048_576), b''):
            h.update(chunk)
    return h.hexdigest()


def cached(folder, entry=None):
    path = folder / 'manifest.json'
    try:
        m = json.loads(path.read_text())
        allowed=(REV,'pds-navcam-xyz-v1','pds-navcam-fused-v2')
        if entry is not None:allowed=('pds-navcam-fused-v2',) if entry.get('provider')=='pds_navcam_xyz' else (REV,)
        if m.get('corridor_processing_version') != VERSION or m['provenance']['revision'] not in allowed:
            return None
        if any(not (folder / m[k]['path']).is_file() or sha(folder / m[k]['path']) != m[k]['sha256'] for k in ASSET_KEYS):
            return None
        path.touch()
        return m
    except (OSError, ValueError, KeyError):
        return None


def trim(root, keep, budget=MAX_CACHE_BYTES):
    root.mkdir(parents=True, exist_ok=True)
    folders = sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: (p/'manifest.json').stat().st_mtime if (p/'manifest.json').exists() else p.stat().st_mtime)
    keep = set(keep)
    # Exploring one rover should not flush every ready example of another.
    # Retain its most recently used patch within the existing shared budget.
    missions = set()
    for folder in reversed(folders):
        try:
            manifest = json.loads((folder / 'manifest.json').read_text())
            mission = manifest.get('mission', 'perseverance' if folder.name.startswith('Sol') else None)
            if mission and mission not in missions:
                missions.add(mission)
                keep.add(folder.name)
        except (OSError, ValueError):
            pass
    sizes = {p: sum(f.stat().st_size for f in p.rglob('*') if f.is_file()) for p in folders}
    total = sum(sizes.values())
    for folder in folders:
        if total <= budget:
            break
        if folder.name in keep:
            continue
        shutil.rmtree(folder)
        total -= sizes[folder]
    return total


def prepare(root, entry):
    folder = root / 'sites' / entry['id']
    try:
        trim(root / 'sites', {entry['id'], SELECTED}, MAX_CACHE_BYTES - 200_000_000)
        folder.mkdir(parents=True, exist_ok=True)
        raw = folder / 'sources'
        raw.mkdir(exist_ok=True)

        if entry.get('provider') == 'pds_navcam_xyz':
            try:
                from .mars_pds_stereo import build as build_pds
            except ImportError:
                from mars_pds_stereo import build as build_pds
            manifest = build_pds(folder, entry)
            manifest['corridor_processing_version'] = VERSION
            manifest['station_association'] = {k: entry[k] for k in ('id', 'rmc', 'route', 'waypoint_sol', 'connection')}
            compact(folder, manifest)
            temp = folder / 'manifest.tmp'
            temp.write_text(json.dumps(manifest, indent=2) + '\n')
            temp.replace(folder / 'manifest.json')
            for obsolete in ('terrain.mesh','terrain-render.mesh','sky.jpg'):
                if obsolete not in {manifest[k]['path'] for k in ASSET_KEYS}:(folder/obsolete).unlink(missing_ok=True)
            trim(root / 'sites', {entry['id'], SELECTED})
            return

        def acquire(name, section='record'):
            asset = entry['assets'].get(name)
            expected_path = f"{entry['id']}/{section}/{name}"
            if not asset or asset['path'] != expected_path or asset['size'] > 70_000_000:
                raise ValueError('Unregistered or oversized stereo source')
            path = raw / name
            if path.exists() and path.stat().st_size == asset['size'] and sha(path) == asset['sha256']:
                return path
            url = f'https://huggingface.co/datasets/ctate7163/rpp-rpv/resolve/{REV}/' + asset['path']
            temp = path.with_suffix(path.suffix + '.part')
            try:
                h = hashlib.sha256()
                size = 0
                with requests.get(url, timeout=(15, 60), stream=True) as response:
                    response.raise_for_status()
                    with temp.open('wb') as f:
                        for chunk in response.iter_content(262144):
                            size += len(chunk)
                            if size > asset['size']:
                                raise ValueError('Stereo source exceeded pinned size')
                            f.write(chunk)
                            h.update(chunk)
                if size != asset['size'] or h.hexdigest() != asset['sha256']:
                    raise ValueError('Stereo source checksum mismatch')
                temp.replace(path)
            finally:
                temp.unlink(missing_ok=True)
            return path

        manifest = build(folder, entry['id'], entry['lon_lat'], acquire, include_reference=False)
        manifest['corridor_processing_version'] = VERSION
        manifest['station_association'] = {k: entry[k] for k in ('id', 'rmc', 'route', 'waypoint_sol', 'connection')}
        compact(folder, manifest)
        # Publish last, so no client can read a partially built site.
        temp = folder / 'manifest.tmp'
        temp.write_text(json.dumps(manifest, indent=2) + '\n')
        temp.replace(folder / 'manifest.json')
        trim(root / 'sites', {entry['id'], SELECTED})
    except Exception as exc:
        (folder / 'manifest.json').unlink(missing_ok=True)
        FAILURES[entry['id']] = str(exc)
        raise


def request_site(root, site_id, retry=False, selected=True):
    """Return immediately; clients poll 202 while one bounded build runs."""
    global JOB, SELECTED
    root = Path(root)
    index = json.loads((root / 'index.json').read_text())
    archive_path = root / 'archive-index.json'
    archive = json.loads(archive_path.read_text())['sites'] if archive_path.exists() else []
    entry = next((s for s in index['sites'] + archive if s['id'] == site_id), None)
    if entry is None:
        raise KeyError('Unknown registered stereo station')
    if selected:
        SELECTED = site_id  # A background successor must not evict a loading selection.
    if site_id == 'Sol0011_S003D0000_Z34':
        return dict(available=True, id=site_id, base_url='/mars-demo/stereo/', cached=True)
    folder = root / 'sites' / site_id
    if cached(folder, entry):
        return dict(available=True, id=site_id, base_url=f'/mars-demo/stereo_corridor/sites/{site_id}/', cached=True)
    with LOCK:
        if JOB and not JOB[1].done():
            return dict(available=False, loading=True, id=site_id, active_id=JOB[0])
        if retry:
            FAILURES.pop(site_id, None)
        if site_id in FAILURES:
            return dict(available=False, loading=False, id=site_id, error=FAILURES[site_id])
        JOB = (site_id, POOL.submit(prepare, root, entry))
    return dict(available=False, loading=True, id=site_id, active_id=site_id)

#!/usr/bin/env python3
"""Acquire a bounded Jezero terrain patch via COG range reads, never a global DEM."""
import hashlib
import json
import math
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image
from rasterio.enums import Resampling
from rasterio.windows import from_bounds
import requests

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'datasets/mars_demo'
SOURCES = OUT / 'sources'
ITEM = 'DTEEC_045994_1985_046060_1985_U01'
API = 'https://stac.astrogeology.usgs.gov/api'
RADIUS = 3396190.0
ORIGIN = [77.45088573, 18.44462715]  # First published M20 drive position, lon / lat.
EXTENT = 768.0
GRID = 513


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def cached(url, path, params=None):
    if not path.exists():
        response = requests.get(url, params=params, timeout=45)
        response.raise_for_status()
        if len(response.content) > 25_000_000:
            raise ValueError('Metadata exceeded bounded source limit')
        path.write_bytes(response.content)
    return json.loads(path.read_text())


def build():
    SOURCES.mkdir(parents=True, exist_ok=True)
    collection = 'mro_hirise_socet_dtms'
    item_url = f'{API}/collections/{collection}/items/{ITEM}'
    item = cached(item_url, SOURCES / (ITEM + '.json'))
    assert item['id'] == ITEM
    latitude = math.radians(ORIGIN[1])
    cosine = math.cos(latitude)
    centre = [RADIUS * math.radians(v) for v in ORIGIN]
    bounds = [centre[0] - EXTENT / 2 / cosine, centre[1] - EXTENT / 2,
              centre[0] + EXTENT / 2 / cosine, centre[1] + EXTENT / 2]
    assets = {}
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR',
                      CPL_VSIL_CURL_ALLOWED_EXTENSIONS='.tif', GDAL_HTTP_TIMEOUT='45'):
        for key, size in [('dtm', GRID), ('ortho_2', 2048), ('fom', 257)]:
            target = SOURCES / f'{key}-crop.tif'
            url = item['assets'][key]['href']
            if not target.exists():
                print('Reading bounded COG window', key, flush=True)
                with rasterio.open(url) as source:
                    window = from_bounds(*bounds, transform=source.transform)
                    method = Resampling.nearest if key == 'fom' else Resampling.bilinear
                    data = source.read(window=window, out_shape=(source.count, size, size), resampling=method, masked=True) if key == 'fom' else source.read(1, window=window, out_shape=(size, size), resampling=method, masked=True)
                    if data.mask.any():
                        raise ValueError(f'{key}: patch intersects nodata; choose a measured patch')
                    transform = rasterio.transform.from_bounds(*bounds, size, size)
                    profile = dict(driver='GTiff', width=size, height=size, count=data.shape[0] if data.ndim == 3 else 1,
                                   dtype=data.dtype, crs=source.crs, transform=transform,
                                   compress='deflate')
                    with rasterio.open(target, 'w', **profile) as output:
                        if data.ndim == 3:
                            output.write(data.filled(0))
                            output.scales = source.scales
                            output.offsets = source.offsets
                            output.colorinterp = source.colorinterp
                        else:
                            output.write(data.filled(0), 1)
                            output.scales = [source.scales[0]]
                            output.offsets = [source.offsets[0]]
                        output.update_tags(**source.tags())
            with rasterio.open(target) as source:
                data = source.read(1).astype(float)
                physical = data * source.scales[0] + source.offsets[0]
                assets[key] = dict(url=url, crop_path='sources/' + target.name,
                                   crop_sha256=digest(target.read_bytes()),
                                   crop_bytes=target.stat().st_size, shape=list(data.shape),
                                   scale=source.scales[0], offset=source.offsets[0],
                                   crs_wkt=source.crs.to_wkt(), projected_bounds_m=list(bounds))
                if key == 'dtm':
                    height = physical
                elif key == 'ortho_2':
                    image = physical
                else:
                    assets[key]['bands'] = source.count
                    assets[key]['colour_interpretation'] = [v.name for v in source.colorinterp]
                    assets[key]['note'] = 'Published FOM visualization retained as RGB, not decoded as numeric quality flags. No per-cell accuracy is inferred.'
    if not np.isfinite(height).all() or height.min() < -10000 or height.max() > 20000:
        raise ValueError('Invalid source terrain elevations')
    # Store cell-centre samples. The actual navigable extent is defined by those
    # centres, not the outer crop edges; texture UVs account for the half pixel.
    raw_height = np.asarray(height, dtype='<f4').tobytes()
    (OUT / 'height.f32').write_bytes(raw_height)
    low, high = np.percentile(image, [.5, 99.5])
    grey = np.uint8(np.clip((image - low) / (high - low), 0, 1) * 255)
    texture_path = OUT / 'ortho.jpg'
    Image.fromarray(grey).save(texture_path, quality=93)
    route_url = 'https://mars.nasa.gov/mmgis-maps/M20/Layers/json/M20_traverse.json'
    route_source = ROOT / 'datasets/galaxy_atlas/spacecraft_sources/M20-traverse.json'
    route = json.loads(route_source.read_text())
    points = []
    started = False
    ended = False
    for feature in sorted(route['features'], key=lambda f: f['properties'].get('SCLK_END', 0)):
        if ended:
            break
        sol = feature['properties'].get('sol')
        for coordinate in feature['geometry']['coordinates']:
            longitude, lat = coordinate[:2]
            east = RADIUS * math.radians(longitude - ORIGIN[0]) * cosine
            north = RADIUS * math.radians(lat - ORIGIN[1])
            if abs(east) > EXTENT / 2 - 3 or abs(north) > EXTENT / 2 - 3:
                if started:
                    ended = True
                    break
                continue
            if not points or math.hypot(east - points[-1]['east_m'], north - points[-1]['north_m']) >= 1:
                if points and math.hypot(east - points[-1]['east_m'], north - points[-1]['north_m']) > 50:
                    ended = True  # Never animate a jump across missing drive segments.
                    break
                points.append(dict(east_m=east, north_m=north, sol=sol))
                started = True
    length = sum(math.hypot(b['east_m'] - a['east_m'], b['north_m'] - a['north_m'])
                 for a, b in zip(points, points[1:]))
    assert len(points) > 20 and length > 50
    metadata = dict(
        format='starmaps.mars-driving.v1', title='Jezero · Perseverance first drives',
        body='Mars', origin_lon_lat_deg=ORIGIN, local_frame='East, north, aeroid height; metres',
        source_sphere_radius_m=RADIUS, extent_m=[EXTENT, EXTENT], grid_shape=[GRID, GRID],
        sample_spacing_m=EXTENT / GRID, sample_centres=True,
        height=dict(path='height.f32', sha256=digest(raw_height), dtype='float32-little-endian',
                    minimum_m=float(height.min()), maximum_m=float(height.max()),
                    vertical_datum='Mars aeroid; source DTM scale and offset applied',
                    source_nominal_spacing_m=item['properties']['gsd']),
        texture=dict(path='ortho.jpg', sha256=digest(texture_path.read_bytes()),
                     kind='Monochrome HiRISE red-band orthophoto; percentile contrast stretch',
                     display_range=[float(low), float(high)], natural_colour=False),
        source_item=ITEM, source_url=item_url, source_item_sha256=digest((SOURCES / (ITEM + '.json')).read_bytes()),
        credit='NASA/JPL/University of Arizona; USGS Astrogeology Planetary ARD',
        licence='CC0-1.0 (STAC item)', source_assets=assets,
        route=dict(source_url=route_url, source_sha256=digest(route_source.read_bytes()),
                   length_m=length, points=points,
                   note='Published drive positions thinned at 1 m. Continuous speed, suspension and steering are illustrative; source sol labels retained.'),
        limits=['Feasibility demo, not a validated rover mobility simulator.',
                'Heights and ortho are real source products. No synthetic rocks or terrain are added.',
                'DTM editing, interpolation and stereo artifacts may be present; the FOM visualization is retained without interpreting its colours as numeric quality flags.',
                'Ground interaction interpolates a sampled DTM; wheel-scale rocks, traction and loose soil are unresolved.',
                'Drive playback is accelerated, not real-time mission telemetry.',
                'The finite patch ends at the measured crop boundary; driving outside it is blocked.'])
    (OUT / 'manifest.json').write_text(json.dumps(metadata, indent=2) + '\n')
    print(json.dumps({k: metadata[k] for k in ['source_item', 'grid_shape', 'height']}, indent=2), flush=True)
    print('Route', len(points), 'points;', round(length, 1), 'm; crop bytes', sum(v['crop_bytes'] for v in assets.values()), flush=True)


if __name__ == '__main__':
    build()

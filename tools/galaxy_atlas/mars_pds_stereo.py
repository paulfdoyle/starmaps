"""Bounded reader for the original MSL/MER Navcam XYZ and linearized images.

PDS XYZ pixels are metric measurements, not inferred depth from a photograph.
Only adjacent valid pixels are triangulated; sky, rover masks and holes stay open.
"""
import hashlib
import json
import re
import struct
from pathlib import Path
import io

import numpy as np
import requests
from PIL import Image
from rasterio.features import rasterize
from rasterio.transform import from_origin

REVISION = 'pds-navcam-fused-v2'
BASE = 'https://pds-imaging.jpl.nasa.gov/w10n/'
ROOT = Path(__file__).resolve().parents[2]


def header(raw):
    text = raw[:100000].decode('ascii', errors='replace')
    end = re.search(r'^END\s*\r?$', text, re.M)
    if not end:
        raise ValueError('Missing PDS3 image label')
    return text[:end.end()]


def field(text, key):
    found = re.search(r'^\s*' + re.escape(key) + r'\s*=\s*(\([^)]*\)|"[^"]*"|[^\r\n]+)', text, re.M)
    if not found:
        raise ValueError('Missing PDS field: ' + key)
    return found[1].strip().strip('"')


def numbers(text, key):
    return [float(v) for v in re.findall(r'[-+]?\d+(?:\.\d*)?(?:[eE][-+]?\d+)?', field(text, key))]


def group(text, kind, name):
    found = re.search(r'^' + kind + r'\s*=\s*' + name + r'\s*$(.*?)^END_' + kind + r'\s*=', text, re.M | re.S)
    if not found:
        raise ValueError('Missing PDS group: ' + name)
    return found[1]


def read_image(raw):
    label = header(raw)
    image = group(label, 'OBJECT', 'IMAGE')
    rows, cols, bands, bits = (int(field(image, k)) for k in ('LINES', 'LINE_SAMPLES', 'BANDS', 'SAMPLE_BITS'))
    if rows > 2048 or cols > 2048 or bands > 3 or field(image, 'BAND_STORAGE_TYPE') != 'BAND_SEQUENTIAL':
        raise ValueError('Unsupported PDS image layout')
    kind = field(image, 'SAMPLE_TYPE')
    dtype = {'IEEE_REAL': '>f4', 'PC_REAL': '<f4', 'MSB_INTEGER': '>i2', 'LSB_INTEGER': '<i2', 'UNSIGNED_INTEGER': '>u2', 'MSB_UNSIGNED_INTEGER': '>u2'}.get(kind)
    if bits == 8:
        dtype = 'u1'
    if not dtype or np.dtype(dtype).itemsize * 8 != bits:
        raise ValueError('Unsupported PDS sample type')
    pointer = field(label, '^IMAGE')
    record = int(re.findall(r'(?:^|,)\s*(\d+)\s*\)?$', pointer)[0])
    offset = (record - 1) * int(field(label, 'RECORD_BYTES'))
    data = np.frombuffer(raw, dtype=dtype, count=rows*cols*bands, offset=offset).reshape(bands, rows, cols)
    return label, data


def download(asset):
    url = asset['url']
    if not url.startswith(BASE) or '..' in url or asset.get('size', 0) > 18_000_000:
        raise ValueError('Unregistered PDS source')
    parts, total = [], 0
    with requests.get(url, stream=True, timeout=(15, 90)) as response:
        response.raise_for_status()
        for chunk in response.iter_content(262144):
            total += len(chunk)
            if total > 18_000_000:
                raise ValueError('PDS source exceeds bounded budget')
            parts.append(chunk)
    raw = b''.join(parts)
    digest = hashlib.sha256(raw).hexdigest()
    if asset.get('sha256') and (digest != asset['sha256'] or total != asset['size']):
        raise ValueError('PDS source checksum mismatch')
    asset.update(size=total, sha256=digest)
    return raw


def xyz_enu(label, xyz):
    derived = group(label, 'GROUP', 'DERIVED_IMAGE_PARMS')
    if field(derived, 'REFERENCE_COORD_SYSTEM_NAME') != 'SITE_FRAME':
        raise ValueError('Only documented north/east/down SITE_FRAME XYZ is supported')
    rover = group(label, 'GROUP', 'ROVER_COORDINATE_SYSTEM')
    if field(rover, 'REFERENCE_COORD_SYSTEM_NAME') != 'SITE_FRAME':
        raise ValueError('Unknown rover origin reference')
    origin = np.array(numbers(rover, 'ORIGIN_OFFSET_VECTOR'))
    # SITE_FRAME is north/east/down. Remove the labelled rover translation;
    # retain north, level and scale. -3 is a vertical origin shift only, ensuring
    # the existing mast-relative upper-ground collider can use the same bounds.
    local = xyz.transpose(1, 2, 0).astype(np.float64) - origin
    return local[:, :, [1, 0, 2]] * [1, 1, -1] - [0, 0, 3]


def build(folder, entry):
    try:
        from .mars_pds_fusion import build as fused_build
    except ImportError:
        from mars_pds_fusion import build as fused_build
    return fused_build(folder, entry)

#!/usr/bin/env python3
"""Preserve the official NASA rover's full geometry, UVs and base-colour materials."""
import hashlib
import json
from pathlib import Path
import struct
import numpy as np
from PIL import Image
import trimesh
import requests

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'datasets/mars_demo'
SOURCE_URL = 'https://assets.science.nasa.gov/content/dam/science/psd/mars/resources/gltf_files/25042_Perseverance.glb'
PAGE = 'https://science.nasa.gov/resource/mars-perseverance-rover-3d-model/'


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def build():
    source = OUT / 'sources/perseverance-nasa.glb'
    if not source.exists():
        source.parent.mkdir(parents=True,exist_ok=True)
        response=requests.get(SOURCE_URL,timeout=60)
        response.raise_for_status()
        if len(response.content)>25_000_000 or response.content[:4]!=b'glTF':
            raise ValueError('NASA rover asset exceeds bounds or is not glTF')
        source.write_bytes(response.content)
    scene = trimesh.load(source, force='scene', process=False)
    images = {}
    for mesh in scene.geometry.values():
        image = getattr(mesh.visual.material, 'baseColorTexture', None)
        if image is not None:
            images.setdefault(id(image), (len(images), image))
    assert len(images) <= 15
    atlas = Image.new('RGBA', (4096, 4096), (255, 255, 255, 255))
    for index, image in images.values():
        x, y = index % 4 * 1024, index // 4 * 1024
        tile = image.convert('RGBA').resize((1016, 1016), Image.Resampling.LANCZOS)
        atlas.paste(tile, (x + 4, y + 4))
        # Four-pixel gutters prevent adjacent material bleed in mip levels.
        atlas.paste(tile.crop((0, 0, 1, 1016)).resize((4, 1016)), (x, y + 4))
        atlas.paste(tile.crop((1015, 0, 1016, 1016)).resize((4, 1016)), (x + 1020, y + 4))
        atlas.paste(atlas.crop((x, y + 4, x + 1024, y + 5)).resize((1024, 4)), (x, y))
        atlas.paste(atlas.crop((x, y + 1019, x + 1024, y + 1020)).resize((1024, 4)), (x, y + 1020))
    atlas.save(OUT / 'rover-albedo.png', optimize=True)
    vertices, triangles, start = [], [], 0
    for node in scene.graph.nodes_geometry:
        transform, key = scene.graph[node]
        mesh = scene.geometry[key]
        p = trimesh.transform_points(mesh.vertices, transform)
        n = np.asarray(mesh.vertex_normals) @ np.linalg.inv(transform[:3, :3])
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-20)
        material = mesh.visual.material
        factor = getattr(material, 'baseColorFactor', None)
        factor = np.ones(4) if factor is None else np.asarray(factor) / 255
        image = getattr(material, 'baseColorTexture', None)
        uv = np.full((len(p), 2), 4094.5 / 4096)
        if image is not None:
            i = images[id(image)][0]
            source_uv = np.asarray(mesh.visual.uv)
            wrapped = np.where((source_uv >= 0) & (source_uv <= 1), source_uv, source_uv % 1)
            uv = np.c_[(i % 4 * 1024 + 4 + wrapped[:, 0] * 1016) / 4096,
                       (i // 4 * 1024 + 4 + (1 - wrapped[:, 1]) * 1016) / 4096]
        vertices.append(np.c_[p, n, uv, np.tile(factor, (len(p), 1))].astype('<f4'))
        f = np.asarray(mesh.faces, dtype='<u4')
        if np.linalg.det(transform[:3, :3]) < 0:
            f = f[:, [0, 2, 1]]
        triangles.append(f + start)
        start += len(p)
    v, f = np.concatenate(vertices), np.concatenate(triangles)
    assert len(v) < 300000 and len(f) < 250000 and np.isfinite(v).all()
    binary = b'MARSMSH1' + struct.pack('<II', len(v), len(f)) + v.tobytes() + f.astype('<u4').tobytes()
    target = OUT / 'rover.mesh'
    target.write_bytes(binary)
    meta = dict(format='starmaps.mars-rover.v1', path=target.name, sha256=digest(target),
                bytes=len(binary), vertices=len(v), triangles=len(f), stride_floats=12,
                albedo=dict(path='rover-albedo.png', sha256=digest(OUT / 'rover-albedo.png'), size=[4096, 4096]),
                source_forward_axis='+Z',source_up_axis='+Y',source_url=SOURCE_URL, source_page=PAGE, source_sha256=digest(source),
                credit='NASA/JPL-Caltech', full_source_geometry=True, texture_materials=len(images),
                bounds_m=[v[:, :3].min(0).tolist(), v[:, :3].max(0).tolist()],
                note='Official NASA visualization geometry, source transforms, UVs, normals and base-colour textures. Source artist scale retained; not a calibrated mechanical/suspension model.')
    (OUT / 'rover.json').write_text(json.dumps(meta, indent=2) + '\n')
    print(json.dumps(meta, indent=2))


if __name__ == '__main__':
    build()

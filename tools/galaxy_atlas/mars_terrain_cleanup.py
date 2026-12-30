"""Remove unsupported reconstruction geometry; refine retained triangle planes/UVs.

No terrain is filled or moved. Subdivision only adds barycentric samples on the
retained source faces, giving the simulated rut field enough visible vertices.
"""
import numpy as np


def ground_faces(vertices, faces):
    t = np.asarray(vertices, dtype=np.float64)[faces, :3]
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    edge = np.linalg.norm(t - np.roll(t, 1, axis=1), axis=2).max(1)
    return ((n[:, 2] > np.linalg.norm(n, axis=1) * .02)
            & (n[:, 2] > 1e-12) & (edge <= .6)
            & (t[:, :, 2].max(1) < -1.))


def refine(vertices, faces, max_edge=.12):
    """Conforming edge splits, including both neighbours of every split edge.

    UV seams keep distinct vertices, but identical edge positions are split at
    identical coordinates. Every child retains its source winding and UV plane.
    """
    v = np.asarray(vertices, dtype=np.float32).copy()
    f = np.asarray(faces, dtype=np.int64).copy()
    for _ in range(8):
        edges = np.stack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]], axis=1)
        split = np.linalg.norm(v[edges[:, :, 0], :3] - v[edges[:, :, 1], :3], axis=2) > max_edge
        if not split.any():
            return v, f.astype('<u4')
        keys, inverse = np.unique(np.sort(edges[split], axis=1), axis=0, return_inverse=True)
        mid = np.full(split.shape, -1, dtype=np.int64)
        mid[split] = len(v) + inverse
        extra = (v[keys[:, 0]].astype(np.float64) + v[keys[:, 1]]) * .5
        extra[:, 3:6] /= np.maximum(np.linalg.norm(extra[:, 3:6], axis=1)[:, None], 1e-12)
        v = np.r_[v, extra.astype(np.float32)]
        pattern = split @ np.array([1, 2, 4])
        out = [f[pattern == 0]]
        for bits in range(1, 8):
            rows = pattern == bits
            a, b, c = f[rows].T
            ab, bc, ca = mid[rows].T
            triangles = {
                1: [(a, ab, c), (ab, b, c)],
                2: [(b, bc, a), (bc, c, a)],
                4: [(c, ca, b), (ca, a, b)],
                3: [(b, bc, ab), (a, ab, c), (ab, bc, c)],
                5: [(a, ab, ca), (b, c, ab), (c, ca, ab)],
                6: [(c, ca, bc), (b, bc, a), (bc, ca, a)],
                7: [(a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca)],
            }[bits]
            out.extend(np.column_stack(t) for t in triangles)
        f = np.concatenate(out)
        if len(v) >= 2_000_000 or len(f) >= 3_000_000:
            raise ValueError('Refined terrain exceeds its bounded geometry budget')
    raise ValueError('Terrain edge refinement did not converge')

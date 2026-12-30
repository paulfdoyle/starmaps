"""Distance-evidence partitions and count-conserving Gaia spoke diagnostics."""
import math

import numpy as np
from numba import njit, prange


GROUPS = ['parallax_snr10', 'galaxy_other_parallax', 'native_gspphot',
          'parallax_snr20', 'galaxy_strong_parallax', 'galaxy_other_clear_quality',
          'galaxy_other_flagged_or_unknown', 'galaxy_other_outside_cloud_cones']
LABELS = ['High-quality parallax · S/N ≥10 · distance = 1/parallax',
          'Other parallaxes · Galaxy-prior posterior draws',
          'Preferred native GSP-Phot · catalogue model distances',
          'Stricter parallax control · S/N ≥20 · distance = 1/parallax',
          'Same high-quality sources · Galaxy-prior posterior draws',
          'Other parallaxes · explicit clear flag and RUWE ≤1.4',
          'Other parallaxes · flagged, unknown quality, or RUWE >1.4',
          'Other parallaxes · outside the LMC/SMC direction cones']
# These are sky regions, not membership selections.
CLOUDS = [('LMC direction', 280.4652, -32.8884, 8.),
          ('SMC direction', 302.8084, -44.3277, 5.)]
CONE_DISTANCE_EDGES = np.array([0., 2., 5., 10., 20., 40., 70., 100.,
                                200., 500., 1000., np.inf])
SKY_HEIGHT, LONGITUDE_BINS, RADIAL_BINS = 180, 720, 240
RADIAL_MAX_KPC = 60.
NUM_GROUPS, NUM_CLOUDS = 8, 2
EXTENT = (-30., 30., -22.5, 22.5)


def evidence_partition(parallax, error, native, star_probability, clear_flag, ruwe):
    """0: strong, 1: other inferred, 2: preferred native, 255: excluded.

    Native model distances are deliberately not labelled reliable measurements.
    This exactly reproduces the previous hybrid's disjoint stellar membership.
    """
    stars = np.isfinite(star_probability)&(star_probability>=.9)
    usable = np.isfinite(parallax)&np.isfinite(error)&(error>0)
    snr = np.divide(parallax, error, out=np.full(len(parallax), -np.inf), where=usable)
    quality = clear_flag&np.isfinite(ruwe)&(ruwe>0)&(ruwe<=1.4)
    strong = usable&(snr>=10)&quality
    native_valid = np.isfinite(native)&(native>0)
    preferred = native_valid&~strong
    other = usable&~strong&~preferred
    base = np.full(len(parallax), 255, dtype=np.uint8)
    base[stars&strong] = 0
    base[stars&other] = 1
    base[stars&preferred] = 2
    return base, stars, snr, quality


def cloud_cones(directions):
    flags = np.zeros(directions.shape[1], dtype=np.uint8)
    for i, (_, longitude, latitude, radius) in enumerate(CLOUDS):
        l, b = np.deg2rad([longitude, latitude])
        centre = np.array([np.cos(b)*np.cos(l), np.cos(b)*np.sin(l), np.sin(b)])
        flags[directions.T@centre>=np.cos(np.deg2rad(radius))] |= 1<<i
    return flags


@njit(cache=True)
def selected(group, base, snr, quality, cloud):
    if group==0 or group==4:
        return base==0
    if group==1:
        return base==1
    if group==2:
        return base==2
    if group==3:
        return base==0 and snr>=20
    if group==5:
        return base==1 and quality
    if group==6:
        return base==1 and not quality
    return base==1 and cloud==0


@njit(cache=True, parallel=True)
def accumulate(points, sky, polar, cone_distance, dirs, parallax, revised,
               base, stars, snr, quality, cloud, colours):
    """Each channel has one writer. Every selected point is counted exactly."""
    height, width = points.shape[-2:]
    # rows, within2, within5, shell9.5-10.5, face in/out, edge in/out, polar out
    counts = np.zeros((NUM_GROUPS, 9), dtype=np.int64)
    for group in prange(NUM_GROUPS+1):
        for i in range(len(base)):
            if group==NUM_GROUPS:
                if not stars[i]:
                    continue
            elif not selected(group, base[i], snr[i], quality[i], cloud[i]):
                continue
            longitude = math.atan2(dirs[1, i], dirs[0, i])%(2*math.pi)
            il = min(LONGITUDE_BINS-1, int(longitude*LONGITUDE_BINS/(2*math.pi)))
            ib = max(0, min(SKY_HEIGHT-1, int((dirs[2, i]+1)*SKY_HEIGHT/2)))
            sky[group, ib, il] += 1
            if group==NUM_GROUPS:
                continue
            distance = 1/parallax[i] if group==0 or group==3 else revised[i]
            counts[group, 0] += 1
            if distance<2:
                counts[group, 1] += 1
            if distance<5:
                counts[group, 2] += 1
            if 9.5<=distance<10.5:
                counts[group, 3] += 1
            projected = distance*math.sqrt(dirs[0, i]**2+dirs[1, i]**2)
            if projected<RADIAL_MAX_KPC:
                ir = min(RADIAL_BINS-1, int(projected*RADIAL_BINS/RADIAL_MAX_KPC))
                polar[group, ir, il] += 1
            else:
                counts[group, 8] += 1
            if cloud[i]:
                bin_index = 0
                while distance>=CONE_DISTANCE_EDGES[bin_index+1]:
                    bin_index += 1
                for cone in range(NUM_CLOUDS):
                    if cloud[i]&(1<<cone):
                        cone_distance[group, cone, bin_index] += 1
            x = dirs[0, i]*distance-8.2
            for view in range(2):
                y = dirs[1+view, i]*distance
                if EXTENT[0]<=x<EXTENT[1] and EXTENT[2]<=y<EXTENT[3]:
                    ix = int((x-EXTENT[0])*width/(EXTENT[1]-EXTENT[0]))
                    iy = int((y-EXTENT[2])*height/(EXTENT[3]-EXTENT[2]))
                    points[group, view, colours[i], iy, ix] += 1
                    counts[group, 4+2*view] += 1
                else:
                    counts[group, 5+2*view] += 1
    return counts

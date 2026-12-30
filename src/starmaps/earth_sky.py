"""Offline Earth-observer astrometry and Solar System positions for the native sky.

Astropy/ERFA supply precession/nutation, aberration, Earth orientation, and
topocentric light-time-corrected body positions. Native catalogues are read-only.
"""
import json
import math
from datetime import datetime, timezone

import astropy
import astropy.units as u
import erfa
import numpy as np
from astropy.coordinates import AltAz, EarthLocation, SkyCoord, get_body
from astropy.coordinates.erfa_astrom import erfa_astrom
from astropy.time import Time
from astropy.utils import iers


BODIES = [("sun", [255, 220, 100]), ("moon", [215, 223, 233]),
          ("mercury", [190, 185, 175]), ("venus", [255, 237, 199]),
          ("mars", [236, 136, 99]), ("jupiter", [224, 199, 166]),
          ("saturn", [232, 214, 159]), ("uranus", [156, 222, 222]),
          ("neptune", [112, 149, 239])]


def unit_enu(az, alt):
    return np.array([np.cos(alt)*np.sin(az), np.cos(alt)*np.cos(az), np.sin(alt)])


def build(latitude, longitude, height_m=0, utc="now", name="Observer", references=False):
    if not all(math.isfinite(x) for x in (latitude, longitude, height_m)):
        raise ValueError("Observer coordinates must be finite")
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180 or not -500 <= height_m <= 10000:
        raise ValueError("Use latitude -90…90, longitude -180…180, height -500…10000 metres")
    iers.conf.auto_download = False
    iers.conf.auto_max_age = None
    time = Time(datetime.now(timezone.utc)) if utc == "now" else Time(utc, scale="utc")
    if not 1900 <= time.utc.datetime.year <= 2100:
        raise ValueError("The built-in sky ephemeris supports dates from 1900 to 2100")
    location = EarthLocation.from_geodetic(longitude*u.deg, latitude*u.deg, height_m*u.m)
    horizontal = AltAz(obstime=time, location=location, pressure=0*u.hPa)
    astrom = erfa_astrom.get().apco(horizontal)
    # apco includes observer velocity in the aberration vector, leaving the
    # pressure-zero CIRS -> observed horizon operation a pure rotation.
    assert astrom["diurab"] == 0 and astrom["refa"] == 0 and astrom["refb"] == 0
    ra, dec = np.array([0, np.pi/2, 0]), np.array([0, 0, np.pi/2])
    az, zd, _, _, _ = erfa.atioq(ra, dec, astrom)
    matrix = unit_enu(az, np.pi/2-zd)
    objects = []
    for body, rgb in BODIES:
        position = get_body(body, time, location=location, ephemeris="builtin")
        observed = position.transform_to(horizontal)
        enu = unit_enu(observed.az.rad, observed.alt.rad)
        objects.append(dict(id=body, name=body.title(), rgb=rgb,
            cirs_direction=(matrix.T @ enu).tolist(), altitude_deg=float(observed.alt.deg),
            azimuth_deg=float(observed.az.deg), distance_au=float(position.distance.to_value(u.au))))
    result = dict(format="starmaps.earth-sky.v1", utc=time.utc.isot+"Z", unix_seconds=float(time.unix),
        observer=dict(name=name, latitude_deg=latitude, longitude_deg=longitude, height_m=height_m),
        cirs_to_enu=matrix.tolist(), bpn=astrom["bpn"].tolist(),
        velocity_c=astrom["v"].tolist(), lorentz_bm1=float(astrom["bm1"]),
        sun_to_observer=astrom["eh"].tolist(), sun_distance_au=float(astrom["em"]),
        observer_barycentric_au=astrom["eb"].tolist(), bodies=objects,
        astropy_version=astropy.__version__, ephemeris="Astropy/ERFA builtin; no ephemeris downloads",
        frame_policy="Topocentric geometric horizon; refraction off. Native stellar epochs retained; no proper-motion propagation.",
        source="https://docs.astropy.org/en/stable/coordinates/solarsystem.html")
    if references:
        samples = []
        later = AltAz(obstime=time+60*u.s, location=location, pressure=0*u.hPa)
        for ra in range(0, 360, 30):
            for dec in (-75, -30, 0, 30, 75):
                star = SkyCoord(ra=ra*u.deg, dec=dec*u.deg)
                expected = star.transform_to(horizontal)
                expected_later = star.transform_to(later)
                samples.append(dict(ra_deg=ra, dec_deg=dec,
                    enu=unit_enu(expected.az.rad, expected.alt.rad).tolist(),
                    enu_after_60s=unit_enu(expected_later.az.rad, expected_later.alt.rad).tolist()))
        result["reference_stars"] = samples
    return result


def dumps(value):
    return json.dumps(value, allow_nan=False, separators=(",", ":"))

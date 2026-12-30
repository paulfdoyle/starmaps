#!/usr/bin/env python3
"""Cache Hyperion and all four smaller Pluto moons without altering existing bodies.

Uses published dimensions, exact parent-centred Horizons targets, and real
spacecraft photographs in the panel. No photograph is invented as a global map.
"""
import argparse
import json
from acquire_solar_detail import ROOT, CACHE, ASSETS, DAY, horizons, vectors, texture
from build_solar_system import build
PHYSICAL = 'https://ssd.jpl.nasa.gov/sats/phys_par/'
SHAPES = 'https://iopscience.iop.org/article/10.3847/PSJ/acde77'
ROWS = [
    ('Saturn', 'Hyperion', 607, 699, 135., 4., [180.1, 133., 102.7], 'https://assets.science.nasa.gov/dynamicimage/assets/science/psd/solar/2023/07/PIA07740.jpg?w=1280&fit=clip'),
    ('Pluto', 'Styx', 905, 999, 5.2, 1., [8., 4.5, 4.], 'https://assets.science.nasa.gov/dynamicimage/assets/science/psd/solar/2023/07/styx-moon.jpg?w=1200&fit=clip'),
    ('Pluto', 'Nix', 902, 999, 18., 1., [24.2, 16.9, 15.7], 'https://assets.science.nasa.gov/dynamicimage/assets/science/psd/solar/2023/07/nix1.jpg?w=1042&fit=clip'),
    ('Pluto', 'Kerberos', 904, 999, 6., 1., [9.5, 5., 4.5], 'https://assets.science.nasa.gov/dynamicimage/assets/science/psd/solar/2023/07/nh-kerberos_deconvolved_8x_subsampled_01.png?w=1401&fit=clip'),
    ('Pluto', 'Hydra', 903, 999, 18.5, 1., [26., 18.25, 14.65], 'https://assets.science.nasa.gov/dynamicimage/assets/science/psd/solar/2023/07/nh-nix-hydra-1280x900-1.jpg?w=1280&fit=clip'),
]

def acquire(refresh=False):
    CACHE.mkdir(exist_ok=True)
    ASSETS.mkdir(exist_ok=True)
    additions = {}
    center_rows, center_source, _ = horizons(9, 999, 'VECTORS', refresh, '1 h')
    pluto_barycentre = vectors(center_rows)
    for parent, name, target, center, radius, error, axes, image in ROWS:
        print(name, flush=True)
        rows, orbit_source, _ = horizons(target, 9 if parent == 'Pluto' else center, 'ELEMENTS', refresh)
        r = rows[0]
        e, inc, node, w, n, mean, a, period = map(float, [r[2], r[4], r[5], r[6], r[8], r[9], r[11], r[13]])
        states, source, _ = horizons(target, center, 'VECTORS', refresh, '1 h')
        def q(value, column, physical=False):
            return dict(value=value, error_plus=None, error_minus=None,
                        reference='JPL satellite physical parameters' if physical else 'JPL Horizons osculating elements',
                        reference_url=PHYSICAL if physical else orbit_source['url'], source_column=column, origin='published')
        measured_radius = q(radius / 6378.1, 'published_mean_radius_km / 6378.1', True)
        measured_radius.update(error_plus=error / 6378.1, error_minus=-error / 6378.1)
        page = 'https://science.nasa.gov/saturn/moons/hyperion/' if parent == 'Saturn' else 'https://science.nasa.gov/dwarf-planets/pluto/moons/' + name.lower() + '/'
        credit = 'NASA/JPL-Caltech/Space Science Institute · Cassini' if parent == 'Saturn' else 'NASA/Johns Hopkins APL/SwRI · New Horizons'
        observation = texture(name + '-observation', image, credit, page, refresh)
        observation['note'] = 'Real spacecraft photograph, not a global surface map. Image enhancement and limited resolution are retained.'
        if name == 'Hyperion':
            observation['note'] += ' Cassini PIA07740 is an enhanced-colour view.'
        if name == 'Hydra':
            observation['note'] += ' The source comparison shows Nix on the left and Hydra on the right.'
        shape_reference = 'https://www.hou.usra.edu/meetings/lpsc2014/pdf/1055.pdf' if parent == 'Saturn' else SHAPES
        note = 'Physical ellipsoid from published approximate dimensions; the spacecraft image remains in the panel. Surface detail and the actual tumbling attitude are not reconstructed. This moon is not modelled as tidally locked.'
        body = dict(name=name, host_name=parent, body_class='moon', discovery_method=None,
                    discovery_year=None, controversial=False, mass_kind=None, mass_earth=None,
                    radius_earth=measured_radius, semi_major_au=q(a, 'parent_relative_a_au'),
                    period_days=q(period, 'osculating_period_days'), eccentricity=q(e, 'osculating_e'),
                    inclination_deg=q(inc, 'J2000_ecliptic_inclination_deg'),
                    solar_orbit=dict(elements=[a,e,inc,mean+w+node,w+node,node], rates=[0,0,0,n*36525,0,0], epoch_days=DAY),
                    states=vectors(states), state_source=source, shape_axes_km=axes,
                    shape_reference=shape_reference, display_rgb=[183,165,146] if parent=='Saturn' else [188,186,180],
                    tidal_lock=False, moons=[], observation=observation, surface_note=note)
        if parent == 'Pluto':
            body.update(orbit_center_states=pluto_barycentre, orbit_center_source=center_source,
                        orbit_center_name='Pluto–Charon barycentre', orbit_source=orbit_source)
            body['semi_major_au']['source_column']='Pluto_Charon_barycentre_relative_a_au'
            body['surface_note'] += ' Orbit elements use the Pluto–Charon barycentre; position vectors remain relative to Pluto.'
        additions.setdefault(parent, []).append(body)
    product = dict(format='starmaps.moon-additions.v1', epoch_days=DAY, additions=additions)
    (ROOT / 'moon-additions.json').write_text(json.dumps(product, separators=(',',':')) + '\n')
    (ROOT / 'solar-system.json').write_text(json.dumps(build(), separators=(',',':')) + '\n')
    print('Saved five additional moons.', flush=True)

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--refresh', action='store_true')
    acquire(parser.parse_args().refresh)

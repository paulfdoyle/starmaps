#!/usr/bin/env python3
"""Build the bounded Solar System reference from JPL's published tables.

Elements/rates: https://ssd.jpl.nasa.gov/planets/approx_pos.html Table 1.
Mean radii/periods: https://ssd.jpl.nasa.gov/planets/phys_par.html.
No network or Gaia catalogue writes. Run from any directory.
"""
import json
from pathlib import Path
ORBIT = 'https://ssd.jpl.nasa.gov/planets/approx_pos.html'
PHYSICAL = 'https://ssd.jpl.nasa.gov/planets/phys_par.html'
# a, e, I, mean longitude, longitude of perihelion, ascending node; rates/Cy.
ROWS = [
    ('Mercury',2439.4,.2408467,[.38709927,.20563593,7.00497902,252.25032350,77.45779628,48.33076593],[.00000037,.00001906,-.00594749,149472.67411175,.16047689,-.12534081],[164,157,145]),
    ('Venus',6051.8,.61519726,[.72333566,.00677672,3.39467605,181.97909950,131.60246718,76.67984255],[.00000390,-.00004107,-.00078890,58517.81538729,.00268329,-.27769418],[225,204,153]),
    ('Earth',6371.0084,1.0000174,[1.00000261,.01671123,-.00001531,100.46457166,102.93768193,0],[.00000562,-.00004392,-.01294668,35999.37244981,.32327364,0],[76,133,190]),
    ('Mars',3389.50,1.8808476,[1.52371034,.09339410,1.84969142,-4.55343205,-23.94362959,49.55953891],[.00001847,.00007882,-.00813131,19140.30268499,.44441088,-.29257343],[191,102,69]),
    ('Jupiter',69911,11.862615,[5.20288700,.04838624,1.30439695,34.39644051,14.72847983,100.47390909],[-.00011607,-.00013253,-.00183714,3034.74612775,.21252668,.20469106],[205,179,149]),
    ('Saturn',58232,29.447498,[9.53667594,.05386179,2.48599187,49.95424423,92.59887831,113.66242448],[-.00125060,-.00050991,.00193609,1222.49362201,-.41897216,-.28867794],[218,199,151]),
    ('Uranus',25362,84.016846,[19.18916464,.04725744,.77263783,313.23810451,170.95427630,74.01692503],[-.00196176,-.00004397,-.00242939,428.48202785,.40805281,.04240589],[153,209,215]),
    ('Neptune',24622,164.79132,[30.06992276,.00859048,1.77004347,-55.12002969,44.96476227,131.78422574],[.00026291,.00005105,.00035372,218.45945325,-.32241464,-.00508664],[72,113,193]),
]
def quantity(value, column, physical=False):
    return dict(value=value,error_plus=None,error_minus=None,reference='JPL Solar System Dynamics · '+('planetary physical parameters' if physical else 'J2000 Keplerian elements, Table 1'),reference_url=PHYSICAL if physical else ORBIT,source_column=column,origin='published')
def build():
    planets=[]
    for name,radius,years,elements,rates,rgb in ROWS:
        planets.append(dict(name=name,host_name='Sun',discovery_method=None,discovery_year=None,controversial=False,mass_kind=None,radius_earth=quantity(radius/6378.1,'mean_radius_km / 6378.1',True),semi_major_au=quantity(elements[0],'a_au_J2000'),period_days=quantity(years*365.25,'sidereal_period_years * 365.25',True),eccentricity=quantity(elements[1],'e_J2000'),inclination_deg=quantity(elements[2],'I_ecliptic_J2000_deg'),mass_earth=None,solar_orbit=dict(elements=elements,rates=rates),display_rgb=rgb))
    estimate=lambda value,column:dict(value=value,error_plus=None,error_minus=None,reference='IAU 2015 nominal solar constants',reference_url='https://www.iau.org/static/resolutions/IAU2015_English.pdf',source_column=column,source_planet='Sun')
    result = dict(format='starmaps.solar-system.v1',epoch='J2000.0 · JD 2451545.0 TDB · 2000-01-01 12:00',valid_years=[1800,2050],notes=['JPL Table 1 approximate heliocentric Keplerian positions, rotated from J2000 ecliptic to equatorial axes. Not a high precision ephemeris.','Earth follows the Earth–Moon barycentre approximation in JPL Table 1.','Bodies use published volume-equivalent mean radii; spherical appearance and colours are illustrative. No moons or rings modelled.'],star=dict(source_id='Sun',position_pc=[0,0,0],distance_pc=0,g_mag=None,rgb=[255,241,226],colour_source='Illustrative solar white; IAU nominal effective temperature 5772 K',stellar_parameters=dict(radius_solar=estimate(1,'nominal_solar_radius'),temperature_k=estimate(5772,'nominal_solar_effective_temperature'),spectral_types=['G2 V'],source='IAU nominal solar constants'),names=['Sun'],planets=[p['name'] for p in planets],planetary_system=planets,name_source='Solar System reference · JPL Solar System Dynamics',ra_deg=0,dec_deg=0,bp_mag=None,rp_mag=None,parallax_mas=None,parallax_error_mas=None,formal_sigma_pc=None,review_sigma_pc=None))
    details_path=Path(__file__).resolve().parents[2]/'datasets/galaxy_atlas/solar-details.json'
    if details_path.exists():
        detail=json.loads(details_path.read_text())
        for planet in result['star']['planetary_system']:
            planet.update(detail['planet_patches'].get(planet['name'],{}))
        result.update({k:v for k,v in detail.items() if k not in ('format','planet_patches')})
        result['notes']=['Published physical ellipsoids and spacecraft-derived maps. Dated JPL Horizons state vectors; cubic Hermite interpolation inside the cached interval.','Surface registration and spin are approximate; Titan map is near-infrared; map gaps are preserved.','Belt points are illustrative population samples, not individual objects.']
    dwarfs=Path(__file__).resolve().parents[2]/'datasets/galaxy_atlas/dwarf-planets.json'
    if dwarfs.exists():
        result['star']['planetary_system'].extend(json.loads(dwarfs.read_text())['dwarf_planets'])
        result['star']['planets']=[p['name'] for p in result['star']['planetary_system']]
    additions=Path(__file__).resolve().parents[2]/'datasets/galaxy_atlas/moon-additions.json'
    if additions.exists():
        extra=json.loads(additions.read_text())['additions']
        for planet in result['star']['planetary_system']:
            existing={m['name'] for m in planet.get('moons',[])}
            planet.setdefault('moons',[]).extend(m for m in extra.get(planet['name'],[]) if m['name'] not in existing)
    irregular=Path(__file__).resolve().parents[2]/'datasets/galaxy_atlas/irregular-moon-additions.json'
    if irregular.exists():
        extra=json.loads(irregular.read_text())
        result['unavailable_moons']=extra.get('unavailable_moons',[])
        for planet in result['star']['planetary_system']:
            existing={m['name'] for m in planet.get('moons',[])}
            planet.setdefault('moons',[]).extend(m for m in extra['additions'].get(planet['name'],[]) if m['name'] not in existing)
            for moon in planet['moons']:
                moon.update(extra['appearance_patches'].get(moon['name'],{}))
    surfaces=Path(__file__).resolve().parents[2]/'datasets/galaxy_atlas/surface-models.json'
    if surfaces.exists():
        patches=json.loads(surfaces.read_text())['patches']
        for planet in result['star']['planetary_system']:
            for body in [planet]+planet.get('moons',[]):
                body.update(patches.get(body['name'],{}))
    return result
if __name__=='__main__':
    path=Path(__file__).resolve().parents[2]/'datasets/galaxy_atlas/solar-system.json';path.write_text(json.dumps(build(),separators=(',',':'))+'\n');print(path)

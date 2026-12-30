#!/usr/bin/env python3
"""Read exact release-specific host/name links from the verified local database."""
import hashlib
import json
from pathlib import Path
import duckdb
from catalogue import ROOT, DEFAULT_DATA
from stellar_appearance import estimate, choose, blackbody_rgb
from planet_catalogue import load_planets


def main():
    descriptor = ROOT / 'data/processed/star-database/catalogues.json'
    metadata = json.loads(descriptor.read_text())
    if metadata.get('status') != 'verified':
        raise ValueError('The local database is not verified')
    with duckdb.connect(metadata['database'], read_only=True) as db:
        planetary_systems = load_planets(db)
        rows = db.execute("""
            SELECT DISTINCT h.source_id, p.hostname, p.hd_name, p.hip_name,
                            p.pl_name, h.evidence,
                            p.st_rad, p.st_raderr1, p.st_raderr2, p.st_radlim, p.st_rad_reflink,
                            p.st_teff, p.st_tefferr1, p.st_tefferr2, p.st_tefflim, p.st_teff_reflink, p.st_spectype
            FROM archive_host_identifiers h
            JOIN planet_measurements p ON h.planet_name=p.pl_name
            WHERE h.catalogue_id='gaia-dr4' AND p.hostname IS NOT NULL
              AND h.evidence='NASA pscomppars.gaia_dr4_id'
        """).fetchall()
    stars = {}
    for source_id, host, hd, hip, planet, evidence, *physical in rows:
        if not source_id.isdecimal():
            raise ValueError('Non-exact Gaia source identifier')
        row = stars.setdefault(source_id, {'names': set(), 'preferred': set(), 'planets': set(), 'radii': [], 'temperatures': [], 'spectral_types': set()})
        row['preferred'].add(host)
        row['names'].update(x for x in (host, hd, hip) if x)
        row['radii'].append(estimate(*physical[:5], 'st_rad', planet))
        row['temperatures'].append(estimate(*physical[5:10], 'st_teff', planet))
        if physical[10]: row['spectral_types'].add(physical[10])
        if planet:
            row['planets'].add(planet)
    for source_id, row in stars.items():
        row["planetary_system"] = planetary_systems.get(source_id, [])
        preferred = sorted(row.pop('preferred'))
        row['names'] = preferred + sorted(row['names'] - set(preferred))
        row['planets'] = sorted(row['planets'])
        radius, temperature = choose(row.pop('radii')), choose(row.pop('temperatures'))
        if len(preferred) != 1:
            radius, temperature = None, None
            row["planetary_system"] = []
        row['stellar_parameters'] = {'radius_solar': radius, 'temperature_k': temperature, 'spectral_types': sorted(row.pop('spectral_types')), 'source': 'NASA Exoplanet Archive PSCompPars; exact Gaia host-ID link'}
        if temperature and 1500 <= temperature['value'] <= 100000:
            row['appearance_rgb'] = blackbody_rgb(temperature['value'])
    result = {'format': 'starmaps.gaia-name-links.v1', 'catalogue_id': 'gaia-dr4',
              'source': 'NASA Exoplanet Archive: explicit pscomppars.gaia_dr4_id host links',
              'database_manifest_sha256': hashlib.sha256(descriptor.read_bytes()).hexdigest(),
              'database_created_utc': metadata.get('created_utc'), 'stars': stars}
    target = DEFAULT_DATA / 'nearby-gaia-names.json'
    target.write_text(json.dumps(result, indent=2) + '\n')
    print(f'Exported exact Gaia host/name links for {len(stars)} sources; no positional matching.')


if __name__ == '__main__':
    main()

"""Keep exact archive planet values and their measured/calculated provenance."""
import math
from urllib.parse import urljoin
from stellar_appearance import Reference

FIELDS={'radius_earth':'pl_rade','semi_major_au':'pl_orbsmax','period_days':'pl_orbper',
        'eccentricity':'pl_orbeccen','inclination_deg':'pl_orbincl','mass_earth':'pl_bmasse'}


def quantity(row, column):
    value=row[column]
    if value is None or not math.isfinite(value) or row[column+'lim'] != 0:
        return None
    if column=='pl_orbeccen':
        if not 0 <= value < 1: return None
    elif column=='pl_orbincl':
        if not 0 <= value <= 180: return None
    elif value <= 0: return None
    text=row.get(column+'_reflink') or ''
    ref=Reference();ref.feed(text)
    if not ref.url and 'href=/docs/pscp_calc.html' in text:
        ref.url=urljoin('https://exoplanetarchive.ipac.caltech.edu','/docs/pscp_calc.html')
    return dict(value=value,error_plus=row[column+'err1'],error_minus=row[column+'err2'],
                reference=ref.label.strip() or 'NASA Exoplanet Archive PSCompPars',
                reference_url=ref.url,source_column=column,
                origin='archive_calculated' if 'CALCULATED_VALUE' in text.upper() or 'CALCULATED VALUE' in ref.label.upper() else 'published')


def load_planets(db):
    cols=['pl_name','hostname','discoverymethod','disc_year','pl_controv_flag','pl_bmassprov']
    for col in FIELDS.values(): cols.extend([col,col+'err1',col+'err2',col+'lim',col+'_reflink'])
    query="SELECT h.source_id,"+','.join('p.'+c for c in cols)+" FROM archive_host_identifiers h JOIN planet_measurements p ON h.planet_name=p.pl_name WHERE h.catalogue_id='gaia-dr4' AND h.evidence='NASA pscomppars.gaia_dr4_id'"
    systems={}
    for record in db.execute(query).fetchall():
        source_id=record[0];row=dict(zip(cols,record[1:]));name=row['pl_name']
        planet=dict(name=name,host_name=row['hostname'],discovery_method=row['discoverymethod'],
                    discovery_year=row['disc_year'],controversial=bool(row['pl_controv_flag']),
                    mass_kind=row['pl_bmassprov'],**{key:quantity(row,col) for key,col in FIELDS.items()})
        systems.setdefault(source_id,{})[name]=planet
    return {key:sorted(planets.values(),key=lambda p:(p['semi_major_au']['value'] if p['semi_major_au'] else math.inf,p['name'])) for key,planets in systems.items()}

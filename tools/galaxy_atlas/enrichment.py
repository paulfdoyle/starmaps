"""PGC cross-matched morphology, provenance and observed-image alternatives."""
import gzip
import json
import math
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from catalogue import DEFAULT_DATA, download, export_database, morphology, now, number, read_payload, sha256, storage_guard
from image_sources import REFERENCE_IMAGES, ADDITIONAL_IMAGES, acquire_observation

RC3_URL = "https://heasarc.gsfc.nasa.gov/FTP/heasarc/dbase/tdat_files/heasarc_rc3.tdat.gz"
RC3_SHA256 = "02a1f1f76e138bbbd9388d9e618b5ac50479dc4a29bcc2a6a1c80fcac1b96933"
RC3_PAGE = "https://heasarc.gsfc.nasa.gov/W3Browse/all/rc3.html"
HECATE_PAGE = "https://hecate.ia.forth.gr/catalog.php"
STAGES = {"0":"0/a", "1":"a", "2":"ab", "3":"b", "4":"bc", "5":"c", "6":"cd", "7":"d", "8":"dm", "9":"m"}
TYPE_TEXT = {
    "Spiral": "A stellar disc with a central concentration and spiral structure. The photograph constrains projected light and dust; model depth and unseen sides remain illustrative.",
    "Elliptical": "A smooth, centrally concentrated stellar system. Its intrinsic three-dimensional shape cannot be uniquely recovered from a photograph.",
    "Lenticular": "A disc and a prominent central bulge, without the pronounced arms of a spiral. Bars and rings may also be present.",
    "Irregular": "An asymmetric, often clumpy stellar system. Magellanic systems can retain a bar and disrupted spiral structure.",
    "Unknown": "The available catalogue classification is insufficient to identify a detailed structure. The observed image is retained; intrinsic depth remains unconstrained.",
}
SPECIAL = {
    2557: (['M31','M 31','Messier 31','Andromeda','NGC 224'], "Andromeda is a large Local Group spiral. The wide-field DSS2 image includes its surroundings; the Hubble PHAT image resolves stars in only part of its disc."),
    17223: (['LMC','Large Magellanic Cloud','Large Magellanic','ESO 56-115'], "The Large Magellanic Cloud is a nearby dwarf companion of the Milky Way with a prominent stellar bar. ESO describes it as irregular; RC3 retains a barred Magellanic classification. The VISTA image is near infrared, not visible-light colour."),
    3085: (['SMC','Small Magellanic Cloud','Small Magellanic','NGC 292'], "The Small Magellanic Cloud is a nearby dwarf companion of the Milky Way with an irregular, disturbed structure. RC3's historical barred Magellanic classification is retained alongside ESO's irregular description. The VISTA field also includes foreground 47 Tucanae."),
}


def parse_rc3(path):
    text = gzip.open(path, 'rt', encoding='utf-8').read()
    fields = re.search(r'^line\[1\] = (.+)', text, re.M)[1].split()
    rows = {}
    for line in text.split('<DATA>',1)[1].split('</DATA>',1)[0].splitlines():
        values = line.split('|')
        if len(values) != len(fields)+1 or values[-1] != '':
            continue
        row = dict(zip(fields, values))
        match = re.fullmatch(r'PGC (\d+)', row['pgc_name'].strip())
        if match:
            pgc = int(match[1])
            if pgc in rows:
                raise ValueError(f'Ambiguous RC3 PGC {pgc}')
            rows[pgc] = row
    return rows


def decode_type(code, fallback_t=None):
    """Decode only documented RC3 slots. Never infer a bar from numeric T."""
    c = (code or '').ljust(7,'.')
    family, bar_code = c[1], c[2]
    broad = {'E':'Elliptical','L':'Lenticular','I':'Irregular'}.get(family)
    if family == 'S':
        broad = 'Irregular' if c[4] == '9' else 'Spiral'
    broad = broad or morphology(fallback_t)
    bar = {'A':'Unbarred','B':'Strong bar','X':'Intermediate bar'}.get(bar_code, 'Unknown') if family in 'SLI' else ('Not applicable' if broad=='Elliptical' else 'Unknown')
    prefix = {'A':'SA','B':'SB','X':'SAB'}.get(bar_code,'S')
    variety = {'S':'(s)','R':'(r)','T':'(rs)'}.get(c[3],'')
    if family == 'E':
        display = 'E'+(c[3] if c[3].isdigit() else '')
    elif family == 'L':
        display = prefix+'0'+variety
    elif family == 'S':
        display = prefix+variety+STAGES.get(c[4],'?')
    elif family == 'I':
        display = {'A':'IAm','B':'IBm','X':'IABm'}.get(bar_code,'Im')
    else:
        display = 'Peculiar / uncertain' if family=='P' else broad
    ring = {'R':'Outer ring','P':'Outer pseudoring','L':'Outer lens'}.get(c[0], 'Not recorded')
    if ring != 'Not recorded':
        display = {'R':'(R)','P':"(R′)",'L':'(L)'}[c[0]]+display
    if 'P' in c[5:]:
        display += ' pec'
    return dict(code=code, display=display, broad=broad, bar=bar, ring=ring,
                uncertain='?' in c or ':' in c, flags=c[5:])


def separation_arcsec(a, b):
    ra1, de1, ra2, de2 = map(math.radians, [a['ra_deg'],a['dec_deg'],float(b['ra']),float(b['dec'])])
    return math.degrees(math.acos(max(-1,min(1,math.sin(de1)*math.sin(de2)+math.cos(de1)*math.cos(de2)*math.cos(ra1-ra2)))))*3600


def detail_for(g, rc3, observations):
    native = json.loads(g['native_json'])
    t = number(native.get('T'))
    separation = separation_arcsec(g, rc3) if rc3 else None
    threshold = max(60., min(300., g['semi_major_arcmin']*30))
    matched = rc3 is not None and separation <= threshold
    classification = decode_type(rc3['morph_type'] if matched else '', t)
    classification.update(source='RC3 via HEASARC' if matched else 'HECATE numeric T only',
                          source_url=RC3_PAGE if matched else HECATE_PAGE,
                          hecate_t=t, hecate_broad=morphology(t),
                          rc3_t=number(rc3['hubble_stage']) if matched else None,
                          match_arcsec=separation, native_rc3=rc3 if matched else None)
    aliases = [g['name'],g['display_name'],f"PGC {g['pgc']}"]
    if matched:
        aliases.extend(rc3.get(k,'') for k in ('name','alt_name_1','alt_name_2'))
    description = TYPE_TEXT.get(classification['broad'], TYPE_TEXT['Unknown'])
    if g['pgc'] in SPECIAL:
        more, description = SPECIAL[g['pgc']]
        aliases.extend(more)
    if g['pgc'] in (3085,17223):
        classification['broad'] = 'Irregular'
        classification['interpretation'] = 'ESO irregular dwarf description; RC3 historical barred Magellanic type retained, not a measured bar geometry.'
    return dict(aliases=sorted({x for x in aliases if x}), description=description,
                classification=classification, observations=observations,
                orientation=dict(inclination_deg=number(native.get('INCL')),position_angle_deg=number(native.get('PA')),
                                 source='HECATE v1.1 INCL / PA',source_url=HECATE_PAGE,
                                 limitations='Inclination/PA constrain an illustrative orientation. Near side, winding direction, intrinsic thickness and bar angle are not measured here.'),
                model=dict(version=1,kind=classification['broad'],
                           assumptions='Static illustrative 3D light distribution, not an N-body simulation or a reconstruction of individual stars. Arms, pitch, thickness, clumps, dust and bar angle are model assumptions.'),
                references=[dict(title='HECATE native measurements',url=HECATE_PAGE),
                            dict(title='RC3 morphology definitions',url=RC3_PAGE),
                            *([dict(title='ESO observational context',url=REFERENCE_IMAGES[g['pgc']]['source_page'])] if g['pgc'] in REFERENCE_IMAGES else [])])


def enrich(data=DEFAULT_DATA):
    data = Path(data).resolve()
    path = data/'raw/heasarc_rc3.tdat.gz'
    if not path.exists():
        storage_guard(data,4*1024**2)
        download(RC3_URL,path,4*1024**2)
    if sha256(path) != RC3_SHA256:
        raise ValueError('RC3 source checksum changed; review before enriching')
    rc3 = parse_rc3(path)
    payload = read_payload(data/'galaxies.sqlite3')
    observations = {}
    for pgc, spec in REFERENCE_IMAGES.items():
        if any(g['pgc']==pgc for g in payload['galaxies']):
            observations[pgc] = [acquire_observation(s,data) for s in [spec,*ADDITIONAL_IMAGES.get(pgc,[])]]
    temporary = data/'galaxies.enriching.sqlite3'
    temporary.unlink(missing_ok=True)
    details = {}
    with closing(sqlite3.connect(data/'galaxies.sqlite3')) as source, closing(sqlite3.connect(temporary)) as db, db:
        source.backup(db)
        db.execute('CREATE TABLE IF NOT EXISTS galaxy_details (pgc INTEGER PRIMARY KEY REFERENCES galaxies(pgc), details_json TEXT NOT NULL)')
        for g in payload['galaxies']:
            detail = detail_for(g,rc3.get(g['pgc']),observations.get(g['pgc'],[]))
            previous=g.get('details',{})
            variants={p['id']:p for p in previous.get('observations',[])}
            variants.update({p['id']:p for p in detail['observations']})
            detail['observations']=list(variants.values())
            for key in ('image_model','image_quality','model'):
                if key in previous:detail[key]=previous[key]
            details[g['pgc']] = detail
            db.execute('INSERT OR REPLACE INTO galaxy_details VALUES (?,?)',(g['pgc'],json.dumps(detail,ensure_ascii=False)))
            db.execute('UPDATE galaxies SET morphology=? WHERE pgc=?',(detail['classification']['broad'],g['pgc']))
        enrichment = dict(version=1,created_at=now(),source_url=RC3_URL,source_sha256=RC3_SHA256,
                          description_url=RC3_PAGE, crossmatch='Exact numeric PGC identity plus angular consistency; no name-only or ambiguous component matches.',
                          rc3_matches=sum(d['classification']['source'].startswith('RC3') for d in details.values()),
                          observed_images=sum(len(d['observations']) for d in details.values()),
                          local_group_required=[2557,3085,17223],
                          image_sources=['Legacy Surveys DR10','ESO VISTA/VMC','ESA/Hubble DSS2 and PHAT','CDS DSS2 colour'],
                          model_limitations='Illustrative static morphology models; catalogued positions/distances and approximate orientations are retained. No inferred individual stars or dynamical evolution are claimed.')
        for key,value in [('created_at',now()),('enrichment',enrichment),
                          ('image_credit','Per-image full credits retained: Legacy Surveys / D. Lang; Digitized Sky Survey - STScI/NASA, Colored & Healpixed by CDS; ESO/VMC Survey; ESO/VISTA VMC; NASA/ESA contributors.'),
                          ('image_policies',['https://www.legacysurvey.org/acknowledgment/','https://www.eso.org/public/copyright/','https://esahubble.org/copyright/','https://archive.stsci.edu/dss/faq.html']),
                          ('image_limitations','Observed optical and near-infrared composites with per-image bands, coverage, processing and credits. Outreach pointings/footprints can differ from galaxy centres. Photos are not reconstructed 3D surfaces; procedural models are separate illustrative assumptions.')]:
            db.execute('INSERT OR REPLACE INTO metadata VALUES (?,?)',(key,json.dumps(value)))
        assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    temporary.replace(data/'galaxies.sqlite3')
    result = export_database(data)
    report = dict(count=len(result['galaxies']),**enrichment,
                  required_present={str(pgc): any(g['pgc']==pgc for g in result['galaxies']) for pgc in (2557,3085,17223)},
                  bar_counts={key:sum(d['classification']['bar']==key for d in details.values()) for key in ('Strong bar','Intermediate bar','Unbarred','Unknown','Not applicable')})
    (data/'review.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))
    return result

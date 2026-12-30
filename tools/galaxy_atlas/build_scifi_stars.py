#!/usr/bin/env python3
"""Source-linked work/universe tags, separate from measured stellar properties.

This is an expandable index, not a claim to enumerate every work of fiction.
No book text is downloaded; associations are concise bibliographic facts.
"""
import json,math,sqlite3
from bobiverse_references import BOOKS, EXTRA_STARS, ASSOCIATIONS, UNPLACED_SETTINGS, PUBLISHER
from pathlib import Path
import numpy as np
from astropy.coordinates import SkyCoord
from astropy import units as u
from astropy.time import Time
ROOT=Path(__file__).resolve().parents[2]/'datasets/galaxy_atlas'
PHM='https://science.nasa.gov/the-science-behind-project-hail-mary/'
PHMBOOK='https://en.wikipedia.org/wiki/Project_Hail_Mary'
BOB1='https://www.reddit.com/r/bobiverse/comments/j779xf/'
BOB2='https://www.reddit.com/r/bobiverse/comments/j779xf/'
BOB3='https://www.reddit.com/r/bobiverse/comments/j779xf/'
BOBSYSTEMS='https://www.reddit.com/r/bobiverse/comments/j4f57b/'
WORKS=[
 ('phm-book','Project Hail Mary (2021 novel)','phm','novel',PHMBOOK),('phm-film','Project Hail Mary (2026 film)','phm','film',PHM),
 ('bob-1','We Are Legion (We Are Bob)','bobiverse','novel',BOB1),('bob-2','For We Are Many','bobiverse','novel',BOB2),('bob-3','All These Worlds','bobiverse','novel',BOB3),
 ('bob-4',"Heaven’s River",'bobiverse','novel','https://progressiontime.com/primers/bobiverse/book-04/'),('bob-5','Not Till We Are Lost','bobiverse','novel','https://dennisetaylor.org/books/'),
 ('trek-tng-bobw','The Best of Both Worlds (TNG, 1990)','star-trek','television','https://memory-alpha.fandom.com/wiki/Battle_of_Wolf_359'),
 ('trek-universe','Star Trek universe (work not yet indexed)','star-trek','franchise','https://science.nasa.gov/the-science-behind-project-hail-mary/'),
 ('contact-book','Contact (1985 novel)','contact','novel','https://en.wikipedia.org/wiki/Contact_(novel)'),('contact-film','Contact (1997 film)','contact','film','https://en.wikipedia.org/wiki/Contact_(1997_American_film)'),
 ('forbidden-planet','Forbidden Planet (1956)','forbidden-planet','film','https://en.wikipedia.org/wiki/Forbidden_Planet'),
 ('avatar-film','Avatar (2009)','avatar','film','https://www.avatar.com/pandorapedia/alpha-centauri'),
 ('three-body','The Three-Body Problem (2006; English 2014)','three-body','novel','https://en.wikipedia.org/wiki/The_Three-Body_Problem_(novel)'),
 ('dune','Dune (1965 novel)','dune','novel','https://dune.fandom.com/wiki/Canopus'),
 ('hitchhiker','The Hitchhiker’s Guide to the Galaxy (1979 novel)','hitchhiker','novel','https://en.wikipedia.org/wiki/Ford_Prefect_(character)'),
]
UNIVERSES=[('phm','Project Hail Mary'),('bobiverse','Bobiverse'),('star-trek','Star Trek'),('contact','Contact'),('forbidden-planet','Forbidden Planet'),('avatar','Avatar'),('three-body','Remembrance of Earth’s Past'),('dune','Dune'),('hitchhiker','The Hitchhiker’s Guide to the Galaxy')]
# Canonical HIP identifiers resolve to the user's already verified local
# Hipparcos catalogue. Aliases never create a second instance of a system.
STARS=[
 ('Sun',0,['Sol'],['phm-book','phm-film','bob-1','bob-2','bob-3'],[]),
 ('Tau Ceti',8102,['Tau Cet'],['phm-book','phm-film'],[]),
 ('40 Eridani A',19849,['Keid','Omicron2 Eridani A','Omicron² Eridani','40 Eri','Vulcan host star'],['phm-book','phm-film','bob-1','bob-2','bob-3','trek-universe'],[]),
 ('Epsilon Eridani',16537,['Ran','Eps Eri'],['bob-1','bob-2','bob-3'],[]),
 ('Delta Eridani',17378,['Rana','Del Eri'],['bob-1','bob-2','bob-3','bob-4'],[]),
 ('Beta Hydri',2021,['Bet Hyi'],['bob-1','bob-2'],[]),
 ('Alpha Centauri A',71683,['Rigil Kentaurus','Alpha Centauri','Alp Cen A','Trisolaris system association'],['bob-1','bob-2','avatar-film','three-body'],[]),
 ('Alpha Centauri B',71681,['Toliman','Alp Cen B'],['bob-1','bob-2'],[]),
 ('82 Eridani',15510,['e Eridani','HD 20794'],['bob-1','bob-2','bob-3'],[]),
 ('Epsilon Indi',108870,['Eps Ind'],['bob-1','bob-2','bob-3'],[]),
 ('Delta Pavonis',99240,['Del Pav'],['bob-2','bob-3'],[]),
 ('Gamma Pavonis',105858,['Gam Pav'],['bob-2','bob-3'],[]),
 ('Eta Cassiopeiae',3821,['Achird','Eta Cas'],[],['bobiverse']),
 ('Kappa Ceti',15457,['Kap Cet'],['bob-1'],[]),
 ('Gamma Leporis',27072,['Gam Lep'],['bob-1'],[]),
 ('Vega',91262,['Alpha Lyrae'],['contact-book','contact-film'],[]),
 ('Altair',97649,['Alpha Aquilae'],['forbidden-planet'],[]),
 ('Canopus',30438,['Alpha Carinae','Arrakis fictional host'],['dune'],[]),
 ('Betelgeuse',27989,['Alpha Orionis'],['hitchhiker'],[]),
 ('HIP 14101',14101,['Odin fictional planet'],['bob-3'],[]),
 ('HIP 84051',84051,['Pav colony fictional setting'],['bob-3'],[]),
 ('Eta Leporis',28103,['Eta Lep','Heaven’s River fictional setting'],['bob-4'],[]),
 ('Gliese 877',113229,['GJ 877'],['bob-3'],[]),
 ('Wolf 359',None,['CN Leonis'],['trek-tng-bobw'],[]),
]
# Replace earlier broad Bobiverse tags with explicit per-work evidence.
WORKS=[w for w in WORKS if not w[0].startswith('bob-')]
WORKS[2:2]=[(identifier,title,'bobiverse','novel',source)for identifier,title,year,source in BOOKS]
STARS=[(name,hip,aliases,[w for w in works if not w.startswith('bob-')],[u for u in universes if u!='bobiverse'])for name,hip,aliases,works,universes in STARS]
STARS.extend((name,hip,aliases,[],[])for name,hip,aliases in EXTRA_STARS)
STARS=[(name,hip,aliases,works+[book for (star,book)in ASSOCIATIONS if star==name],universes)for name,hip,aliases,works,universes in STARS]

def build():
    p=next((ROOT.parents[1]/'data/raw/candidates/hipparcos').glob('*/hip_main.dat'))
    wanted={r[1]for r in STARS if r[1]};rows={}
    for line in p.open():
        c=line.split('|')
        if len(c)>15:
            try:
                hip=int(c[1])
                if hip in wanted:rows[hip]=c
            except ValueError:pass
    works={r[0]:dict(id=r[0],title=r[1],universe_id=r[2],medium=r[3],source_url=r[4],coverage='Initial sourced entries; not an exhaustive concordance')for r in WORKS}
    records=[];nearby=json.loads((ROOT/'nearby-gaia.json').read_text())['stars'];nearbypos=np.array([r['position_pc']for r in nearby])
    for name,hip,aliases,work_ids,universes in STARS:
        star_id='Sun'if hip==0 else('hip:'+str(hip)if hip else 'unresolved:'+name.lower().replace(' ','-'))
        record=dict(id=star_id,name=name,kind='star',group='Real stars',aliases=aliases,work_ids=work_ids,universe_ids=sorted(set(universes+[works[w]['universe_id']for w in work_ids])),position_pc=None,source_url=works[work_ids[0]]['source_url']if work_ids else BOBSYSTEMS,status='Association indexed; astronomy and fiction remain separate',position_note='',associations=[dict(work_id=w,universe_id=works[w]['universe_id'],source_url=(('https://ballagi.net/books/dennis-e-taylor/bobiverse/04-dennis-e-taylor-heavens-river/'if name=='Eta Leporis'else works[w]['source_url'])if w=='bob-4'else BOB1 if w.startswith('bob-')else works[w]['source_url']),confidence='secondary_source',locator='Work-level association; edition/page reference not asserted')for w in work_ids],identifiers=dict(hipparcos=hip),note='Fictional planetary names are aliases for browsing; this does not assert those planets exist.')
        for association in record['associations']:
            evidence=ASSOCIATIONS.get((name,association['work_id']))
            if evidence:association.update(evidence)
        if hip==0:record['position_pc']=[0,0,0];record['position_note']='Solar System reference origin'
        elif hip in rows:
            row=rows[hip]
            try:
                ra,dec,plx,pmra,pmdec=map(float,[row[8],row[9],row[11],row[12],row[13]]);distance=1000/plx
                if plx<=0:raise ValueError('Nonpositive parallax')
                star=SkyCoord(ra=ra*u.deg,dec=dec*u.deg,distance=distance*u.pc,pm_ra_cosdec=pmra*u.mas/u.yr,pm_dec=pmdec*u.mas/u.yr,obstime=Time(1991.25,format='jyear')).apply_space_motion(Time(2016.,format='jyear'))
                pos=star.cartesian.xyz.to_value(u.pc);record.update(position_pc=pos.tolist(),distance_pc=distance,position_note='Existing Hipparcos I/239 astrometry propagated from J1991.25 to J2016.0; inverse published parallax. No science-fiction distance is used.',astrometry_source='https://cdsarc.cds.unistra.fr/viz-bin/cat/I/239',astrometry_local_file=str(p.relative_to(ROOT.parents[1])))
                j=int(np.argmin(np.linalg.norm(nearbypos-pos,axis=1)));angle=math.degrees(math.acos(np.clip(np.dot(nearbypos[j],pos)/(np.linalg.norm(nearbypos[j])*np.linalg.norm(pos)),-1,1)))*3600
                if angle<60 and abs(np.linalg.norm(nearbypos[j])/distance-1)<.05:record['identifiers']['gaia_source_id']=nearby[j]['source_id'];record['gaia_match_note']='Position and distance cross-match; retained separately for review, not a modified Gaia record'
            except Exception as e:record['position_note']='Physical astrometry unresolved: '+str(e)
        else:record['position_note']='Real-star identification / catalogue cross-match pending. Not placed on the map.'
        if name=='Alpha Centauri A':record['note']+=' System-level references are plotted at component A for navigation; a fictional triple-star setting does not imply a measured host component.'
        records.append(record)
    for name,universe in [('Trantor','foundation'),('Terminus','foundation')]:
        records.append(dict(id='fictional:'+name.lower(),name=name,kind='fictional',group='Fictional / unresolved',aliases=[],work_ids=[],universe_ids=[universe],position_pc=None,source_url='https://en.wikipedia.org/wiki/Foundation_series',position_note='Fictional location; no real celestial coordinates are assigned.',note='Retained as an unplaced fictional entry, never merged into the astronomical catalogue.'))
    for name,ids,sources in UNPLACED_SETTINGS:
        records.append(dict(id='fictional:bobiverse:'+name.lower().split(' (')[0].replace(' ','-'),name=name,kind='fictional',group='Fictional / unresolved',aliases=[],work_ids=ids,universe_ids=['bobiverse'],position_pc=None,source_url=sources[0],position_note='Fictional setting with no verified astronomical coordinates. Retained unplaced.',note='Never assigned an invented physical distance or merged into a real astronomical system.',associations=[dict(work_id=w,universe_id='bobiverse',source_url=url,confidence='secondary_summary'if url!=PUBLISHER else'publisher',locator='Named setting; host identification or physical placement unresolved',association_type='fictional_setting')for w,url in zip(ids,sources)]))
    for index,(identifier,title,year,source)in enumerate(BOOKS,1):
        works[identifier].update(series_order=index,release_year=year,bibliography_source=PUBLISHER,coverage_status='partial_sourced_concordance',coverage='Sourced initial concordance; includes direct star references and labelled setting-host associations. Not an exhaustive edition concordance.',indexed_records=sum(identifier in r['work_ids']for r in records),placed_records=sum(identifier in r['work_ids']and r.get('position_pc')is not None for r in records))
    d=dict(format='starmaps.scifi-stars.v1',coordinate_units='pc',astrometry_epoch='J2016.0',epoch_utc='',coverage_note='Expandable, incomplete bibliography of star references. Filter by one book/film, a universe, or the union/intersection of selected works. Zero verified entries for a work means indexing is incomplete, not that the work contains no stars. Real-star astrometry, catalogue matches, fictional settings and association evidence are separate. No novel text is downloaded.',universes=[dict(id=i,title=t)for i,t in UNIVERSES]+[dict(id='foundation',title='Foundation (fictional entries only)')],works=list(works.values()),records=records)
    database=ROOT/'scifi-stars.sqlite3'
    with sqlite3.connect(database)as db:
        db.executescript('DROP TABLE IF EXISTS appearances; DROP TABLE IF EXISTS star_universes; DROP TABLE IF EXISTS stars; DROP TABLE IF EXISTS works; DROP TABLE IF EXISTS universes; CREATE TABLE universes(id TEXT PRIMARY KEY,title TEXT); CREATE TABLE works(id TEXT PRIMARY KEY,title TEXT,universe_id TEXT REFERENCES universes(id),medium TEXT,source_url TEXT,coverage TEXT); CREATE TABLE stars(id TEXT PRIMARY KEY,name TEXT,kind TEXT,position_pc_json TEXT,metadata_json TEXT); CREATE TABLE appearances(star_id TEXT REFERENCES stars(id),work_id TEXT REFERENCES works(id),source_url TEXT,confidence TEXT,locator TEXT,PRIMARY KEY(star_id,work_id)); CREATE TABLE star_universes(star_id TEXT REFERENCES stars(id),universe_id TEXT REFERENCES universes(id),PRIMARY KEY(star_id,universe_id));')
        db.executemany('INSERT INTO universes VALUES(:id,:title)',d['universes'])
        db.execute('CREATE TABLE IF NOT EXISTS work_metadata(id TEXT PRIMARY KEY,metadata_json TEXT)');db.execute('DELETE FROM work_metadata');db.executemany('INSERT INTO work_metadata VALUES(?,?)',[(w['id'],json.dumps(w))for w in d['works']])
        db.executemany('INSERT INTO works VALUES(:id,:title,:universe_id,:medium,:source_url,:coverage)',d['works'])
        for r in records:
            db.execute('INSERT INTO stars VALUES(?,?,?,?,?)',(r['id'],r['name'],r['kind'],json.dumps(r['position_pc']),json.dumps(r)))
            db.executemany('INSERT INTO star_universes VALUES(?,?)',[(r['id'],u)for u in r['universe_ids']])
            for a in r.get('associations',[]):db.execute('INSERT INTO appearances VALUES(?,?,?,?,?)',(r['id'],a['work_id'],a['source_url'],a['confidence'],a['locator']))
    (ROOT/'scifi-stars.json').write_text(json.dumps(d,indent=2)+'\n');print('Saved',len(records),'canonical entries;',len(works),'works; all occurrences deduplicated by real-star ID')
if __name__=='__main__':build()

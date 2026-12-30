#!/usr/bin/env python3
"""Checkpointed real survey cutouts for the full native HECATE catalogue.

No generated shapes, depths, distances or catalogue matches. Rendering requests
can promote a native PGC; otherwise larger native angular sizes go first.
"""
import argparse
import csv
from datetime import datetime, timezone
import fcntl
import hashlib
import io
import json
import math
import os
from pathlib import Path
import sqlite3
import sys
import time
from urllib.parse import urlencode, urlsplit, parse_qs

import numpy as np
from PIL import Image
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from starmaps.galactic_acquisition import guard
from starmaps.gaia_async import durable_json
from starmaps.hipparcos_download import file_sha256

CONTROL = ROOT / "datasets/galaxy-images"
STORE = Path("/Volumes/STARMAP/starmaps-data/catalogues/galaxy-images/v1")
NATIVE = ROOT / "datasets/galaxy_atlas/raw/HECATE_v1.1.csv"
NATIVE_SHA = "5fdac28e04939c815ce3ddca2307ab26546255dd7526ec34a902908e9556fa7f"
MAX_IMAGE = 4 * 2**20
SOURCES = {
    "legacy": {"credit": "Legacy Surveys / D. Lang (Perimeter Institute)",
               "policy_url": "https://www.legacysurvey.org/acknowledgment/",
               "license_url": "https://creativecommons.org/licenses/by/4.0/",
               "band": "Legacy Surveys DR10 grz colour composite"},
    "dss2": {"credit": "Digitized Sky Survey - STScI/NASA, Colored & Healpixed by CDS",
             "policy_url": "https://archive.stsci.edu/dss/faq.html",
             "license_url": "https://archive.stsci.edu/dss/faq.html",
             "band": "CDS DSS2 optical colour composite"},
}


def now():
    return datetime.now(timezone.utc).isoformat()


def number(value):
    try:
        value = float(value)
        return value if math.isfinite(value) else None
    except (ValueError, TypeError):
        return None


def ready(pending=MAX_IMAGE):
    if (CONTROL / "STOP").exists():
        raise InterruptedError("Explicit galaxy image STOP")
    guard(CONTROL, 2**20)
    guard(STORE, pending)


def receipt_path(pgc):
    return STORE / "verified" / str(int(pgc) // 1024) / f"{int(pgc)}.json"


def initialize():
    ready()
    STORE.mkdir(parents=True, exist_ok=True)
    path = CONTROL / "queue.sqlite3"
    db = sqlite3.connect(path)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("CREATE TABLE IF NOT EXISTS jobs(pgc INTEGER PRIMARY KEY, native TEXT NOT NULL, r1 REAL, state TEXT NOT NULL, attempts INTEGER DEFAULT 0, retry_after REAL DEFAULT 0, error TEXT DEFAULT '', bytes INTEGER DEFAULT 0)")
    db.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    previous = db.execute("SELECT value FROM meta WHERE key='native_sha'").fetchone()
    if previous:
        if previous[0] != NATIVE_SHA:
            raise ValueError("Pinned image catalogue changed")
        return db
    if file_sha256(NATIVE) != NATIVE_SHA:
        raise ValueError("Native HECATE checksum changed")
    original = json.loads((ROOT / "datasets/galaxy_atlas/galaxies.json").read_text())
    existing = {int(g["pgc"]) for g in original["galaxies"]}
    rows = list(csv.DictReader(NATIVE.open(newline="", encoding="utf-8-sig")))
    if len(rows) != 204733 or len({r["PGC"] for r in rows}) != len(rows):
        raise ValueError("Native HECATE completeness/identity mismatch")
    for row in rows:
        pgc, r1 = int(row["PGC"]), number(row["R1"])
        state = "existing_model" if pgc in existing else "queued" if r1 and r1 > 0 else "unknown_angular_size"
        db.execute("INSERT INTO jobs(pgc,native,r1,state) VALUES(?,?,?,?)",
                   (pgc, json.dumps(row, separators=(",", ":")), r1, state))
    db.execute("INSERT INTO meta VALUES('native_sha',?)", (NATIVE_SHA,))
    db.execute("INSERT INTO meta VALUES('session_wire_bytes','0')")
    db.commit()
    plan = {"format": "starmaps.galaxy-imaging-plan.v1", "native_sha256": NATIVE_SHA,
            "native_rows": len(rows), "existing_models": len(existing), "store": str(STORE),
            "selection": "Every native HECATE entry retained. New images require supplied positive R1; larger angular sizes first, visible requests promoted. Unknown distances remain sky-only.",
            "representation": "Actual registered 2D observation planes. No invented depth, unseen structure, image synthesis or altered catalogue coordinates.",
            "providers": SOURCES, "minimum_request_interval_seconds": 2,
            "per_response_cap_bytes": MAX_IMAGE, "writer_reserve_gib": 20,
            "physical_free_floor_gib": 10}
    durable_json(CONTROL / "plan.json", plan)
    return db


def request(row, source):
    r1 = number(row["R1"])
    if not r1 or r1 <= 0:
        raise ValueError("No supplied angular size; retain catalogue marker")
    # Native R1 is a SEMI-major axis in arcmin. Framing is not a new size measurement.
    fov = max(.01, 2 * r1 * 1.4 / 60)
    if source == "legacy":
        params = dict(ra=row["RA"], dec=row["DEC"], layer="ls-dr10", size=512,
                      pixscale=f"{fov * 3600 / 512:.10f}")
        url = "https://www.legacysurvey.org/viewer/jpeg-cutout?" + urlencode(params)
    else:
        params = dict(hips="CDS/P/DSS2/color", ra=row["RA"], dec=row["DEC"],
                      width=512, height=512, fov=fov, projection="TAN", coordsys="icrs", rotation_angle=0, format="jpg")
        url = "https://alasky.cds.unistra.fr/hips-image-services/hips2fits?" + urlencode(params)
    return url, fov


def inspect_image(data):
    with Image.open(io.BytesIO(data)) as image:
        image.load()
        if image.format != "JPEG" or image.size not in [(512, 512),(1024,1024)]:
            raise ValueError("Survey image format/dimensions changed")
        rgb = np.asarray(image.convert("RGB"))
    maximum = rgb.max(axis=2).astype(float)
    border = np.concatenate([maximum[:20].ravel(), maximum[-20:].ravel(),
                             maximum[:, :20].ravel(), maximum[:, -20:].ravel()])
    background = float(np.median(border))
    noise = float(max(1., np.median(np.abs(border - background)) * 1.4826))
    black = float((maximum < 3).mean())
    grey = (rgb.max(axis=2) == rgb.min(axis=2)) & (rgb[:, :, 0] >= 8) & (rgb[:, :, 0] <= 64)
    fill = float(np.bincount(rgb[:, :, 0][grey], minlength=256).max() / rgb.shape[0]**2)
    size=len(maximum)
    centre = maximum[size*3//8:size*5//8, size*3//8:size*5//8]
    if black > .9 or fill > .03 or maximum.std() < 3 or centre.max() < background + 4 * noise:
        raise ValueError("Missing/partial footprint or no usable central image signal")
    return {"width": size, "height": size, "black_fraction": black,
            "uniform_grey_fraction": fill, "alpha_background": background,
            "alpha_noise": noise,
            "caveat": "Automatic coverage/signal checks are not expert object identification. Foreground stars/companions may remain."}


class Cooldown(OSError):
    pass


def seal(row,data,source,url,fov,qa,attribution=None):
    """Publish unchanged observation bytes, then one atomic completeness receipt."""
    ready()
    pgc=int(row['PGC'])
    digest=hashlib.sha256(data).hexdigest()
    image=STORE/'images'/str(pgc//1024)/f'{pgc}-{digest}.jpg'
    image.parent.mkdir(parents=True,exist_ok=True)
    temporary=image.with_suffix('.jpg.part');temporary.write_bytes(data)
    if file_sha256(temporary)!=digest:raise ValueError('Image disk read-back checksum mismatch')
    inspect_image(temporary.read_bytes());temporary.replace(image)
    receipt={"format":"starmaps.galaxy-observation.v1","pgc":pgc,"catalogue_id":"hecate-v1.1",
        "name":row['OBJNAME'],"ra_deg":float(row['RA']),"dec_deg":float(row['DEC']),
        "distance_mpc":number(row['D']),"distance_error_mpc":number(row['E_D']),
        "lower_mpc":number(row['D_LO68']),"upper_mpc":number(row['D_HI68']),
        "distance_method":row['DMETHOD'],"r1_arcmin":number(row['R1']),"fov_deg":fov,
        "projection":"TAN","north_up_east_left":True,"image_path":str(image.relative_to(STORE)),
        "image_sha256":digest,"bytes":len(data),"provider":source,"url":url,
        **SOURCES[source],**(attribution or {}),"qa":qa,"native_row":row,
        "native_catalogue_path":str(NATIVE),"native_catalogue_sha256":NATIVE_SHA,"retrieved_utc":now(),
        "processing":"Original server JPEG unchanged. Display alpha suppresses estimated sky background and uses a native D25 aperture; RGB unchanged. Registered flat observation plane; no generated depth or unobserved far side."}
    proof=receipt_path(pgc);proof.parent.mkdir(parents=True,exist_ok=True);durable_json(proof,receipt)
    return len(data)


def seed_existing(db):
    """Reuse attributed original survey observations; no new requests or guessed WCS."""
    atlas=ROOT/'datasets/galaxy_atlas'
    rows=json.loads((atlas/'galaxies.json').read_text())['galaxies'];count=0
    for galaxy in rows:
        ready();pgc=int(galaxy['pgc'])
        photo=next((p for p in galaxy['details']['observations'] if p['url']==galaxy['image_url'] and p['width'] in [512,1024] and p['width']==p['height']),None)
        if not photo:continue
        source='legacy' if photo['url'].startswith('https://www.legacysurvey.org/viewer/jpeg-cutout?') else 'dss2' if photo['url'].startswith('https://alasky.cds.unistra.fr/hips-image-services/hips2fits?') else None
        if not source:continue # Outreach images need their own measured registration.
        row=json.loads(db.execute('SELECT native FROM jobs WHERE pgc=?',(pgc,)).fetchone()[0])
        q=parse_qs(urlsplit(photo['url']).query)
        if float(q['ra'][0])!=float(row['RA']) or float(q['dec'][0])!=float(row['DEC']):continue
        original=(atlas/photo['path']).resolve()
        if not original.is_relative_to((atlas/'images').resolve()) or file_sha256(original)!=photo['sha256']:raise ValueError('Existing observation proof changed')
        data=original.read_bytes()
        try:qa=inspect_image(data)
        except ValueError:continue # Preserve old assets, never fill failed coverage.
        fov=float(q['fov'][0]) if source=='dss2' else float(q['pixscale'][0])*photo['width']/3600
        attribution={k:photo[k] for k in ['credit','policy_url','license_url','band']}
        attribution.update(reused_existing_observation=True,original_observation_sha256=photo['sha256'],original_observation_path=str(original))
        seal(row,data,source,photo['url'],fov,qa,attribution);count+=1
    db.execute("INSERT OR REPLACE INTO meta VALUES('reused_observations',?)",(str(count),));db.commit();publish(db,'ready')
    return count


def acquire(db, row, session):
    pgc = int(row["PGC"])
    existing=receipt_path(pgc)
    if existing.exists():
        proof=json.loads(existing.read_text());path=(STORE/proof['image_path']).resolve()
        if proof['native_row']!=row or not path.is_relative_to((STORE/'images').resolve()) or file_sha256(path)!=proof['image_sha256']:
            raise RuntimeError('Previously sealed observation changed; scientific review required')
        return proof['bytes']
    errors = []
    for source in SOURCES:
        ready()
        url, fov = request(row, source)
        time.sleep(2)
        started = time.monotonic()
        with session.get(url, timeout=(15, 75), stream=True) as response:
            if response.status_code in (429, 503):
                # Provider backoff is a transport event, never a successful image.
                from email.utils import parsedate_to_datetime
                token = response.headers.get("Retry-After", "60")
                try:
                    delay = max(60., float(token))
                except ValueError:
                    try:
                        delay = max(60., parsedate_to_datetime(token).timestamp() - time.time())
                    except (ValueError, TypeError):
                        delay = 60.
                durable_json(CONTROL / "cooldown.json", {"provider": source,
                    "until_unix": time.time() + delay, "http_status": response.status_code})
                raise Cooldown(f"Provider HTTP {response.status_code}; respect Retry-After")
            response.raise_for_status()
            if int(response.headers.get("Content-Length", 0)) > MAX_IMAGE:
                raise ValueError("Survey response exceeds image cap")
            data = bytearray()
            for block in response.iter_content(64 * 1024):
                ready()
                data.extend(block)
                if len(data) > MAX_IMAGE:
                    raise ValueError("Survey response exceeds image cap")
            total = int(db.execute("SELECT value FROM meta WHERE key='session_wire_bytes'").fetchone()[0])
            db.execute("UPDATE meta SET value=? WHERE key='session_wire_bytes'", (str(total + len(data)),))
            db.commit()
            try:
                qa = inspect_image(bytes(data))
            except ValueError as error:
                errors.append(f"{source}: {error}")
                continue
            return seal(row,bytes(data),source,url,fov,qa)
    raise ValueError("; ".join(errors))


def publish(db, phase="running", active=None, error=""):
    counts = dict(db.execute("SELECT state,count(*) FROM jobs GROUP BY state").fetchall())
    reused=db.execute("SELECT value FROM meta WHERE key='reused_pgcs'").fetchone()
    if reused is None:
        ids=[p for(p,)in db.execute("SELECT pgc FROM jobs WHERE state='existing_model'") if receipt_path(p).exists()]
        db.execute("INSERT OR REPLACE INTO meta VALUES('reused_pgcs',?)",(json.dumps(ids),));db.commit()
    else:ids=json.loads(reused[0])
    available=ids+[p for(p,)in db.execute("SELECT pgc FROM jobs WHERE state='verified'")]
    result = {"format": "starmaps.galaxy-imaging.v1", "phase": phase, "pid": os.getpid(),
              "updated_utc": now(), "store": str(STORE), "native_rows": 204733,
              "counts": counts, "new_verified_images":counts.get('verified',0),
              "reused_observations":int((db.execute("SELECT value FROM meta WHERE key='reused_observations'").fetchone() or [0])[0]),
              "verified_images": counts.get("verified", 0)+int((db.execute("SELECT value FROM meta WHERE key='reused_observations'").fetchone() or [0])[0]),
              "session_wire_bytes": int(db.execute("SELECT value FROM meta WHERE key='session_wire_bytes'").fetchone()[0]),
              "active_pgc": active, "error": error, "current_default": "legacy",
              "representation": "Registered observed image planes; unknown detail remains unknown"}
    result['available_pgcs']=available
    durable_json(CONTROL / "index.json", result)
    durable_json(CONTROL / "status.json", result)


def next_job(db):
    requests_dir = CONTROL / "requests"
    requests_dir.mkdir(exist_ok=True)
    for path in sorted(requests_dir.glob("*.json"), key=lambda p: p.stat().st_mtime):
        try:
            pgc = int(path.stem)
            job = db.execute("SELECT pgc,native,attempts FROM jobs WHERE pgc=? AND state IN ('queued','retry') AND retry_after<=?", (pgc, time.time())).fetchone()
        except ValueError:
            job = None
        path.unlink(missing_ok=True)
        if job:
            return job
    return db.execute("SELECT pgc,native,attempts FROM jobs WHERE state IN ('queued','retry') AND retry_after<=? ORDER BY r1 DESC,pgc LIMIT 1", (time.time(),)).fetchone()


def run(limit=0, watch=False):
    CONTROL.mkdir(parents=True, exist_ok=True)
    with (CONTROL / ".runner.lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        db = initialize()
        session = requests.Session()
        session.headers["User-Agent"] = "Starmaps-ObservedGalaxies/1.0 (serial cached scientific cutouts)"
        completed = 0
        while not limit or completed < limit:
            try:
                ready()
                cooldown = CONTROL / "cooldown.json"
                if cooldown.exists() and json.loads(cooldown.read_text())["until_unix"] > time.time():
                    publish(db, "provider_backoff")
                    if not watch:
                        break
                    time.sleep(10)
                    continue
                job = next_job(db)
                if not job:
                    publish(db, "waiting_for_retry" if db.execute("SELECT count(*) FROM jobs WHERE state='retry'").fetchone()[0] else "complete")
                    if not watch:
                        break
                    time.sleep(10)
                    continue
                pgc, native, attempts = job
                publish(db, active=pgc)
                try:
                    size = acquire(db, json.loads(native), session)
                    db.execute("UPDATE jobs SET state='verified',bytes=?,error='' WHERE pgc=?", (size, pgc))
                except Cooldown as error:
                    db.execute("UPDATE jobs SET state='retry',attempts=attempts+1,retry_after=?,error=? WHERE pgc=?", (time.time() + 60, str(error), pgc))
                except (requests.RequestException, OSError) as error:
                    db.execute("UPDATE jobs SET state='retry',attempts=attempts+1,retry_after=?,error=? WHERE pgc=?", (time.time() + min(3600, 60 * 2**min(attempts, 6)), str(error), pgc))
                except ValueError as error:
                    db.execute("UPDATE jobs SET state='no_usable_image',attempts=attempts+1,error=? WHERE pgc=?", (str(error), pgc))
                db.commit()
                completed += 1
                publish(db)
            except InterruptedError:
                publish(db, "stopped")
                break
            except OSError as error:
                publish(db, "paused_for_storage", error=str(error))
                if not watch:
                    break
                time.sleep(10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',nargs='?',choices=['run'],help='Continuous supervisor entry point')
    parser.add_argument("--limit", type=int, default=0, help="Bound the number of attempted native entries")
    parser.add_argument("--watch", action="store_true", help="Continue serial acquisition and respectful retries unattended")
    parser.add_argument("--reuse-existing",action='store_true',help='Reuse original registered survey observations already held for prepared models')
    args = parser.parse_args()
    if args.reuse_existing:
        CONTROL.mkdir(parents=True,exist_ok=True)
        with (CONTROL/'.runner.lock').open('a+') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);print(seed_existing(initialize()))
    else:
        try:run(args.limit, args.watch or args.action=='run')
        except RuntimeError as error:
            durable_json(CONTROL/'scientific-review-blocker.json',{'error':str(error),'updated_utc':now()})
            raise

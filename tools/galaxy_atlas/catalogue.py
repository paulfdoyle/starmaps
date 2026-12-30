"""Bounded acquisition and SQLite export for the standalone extragalactic atlas."""

from __future__ import annotations

import csv
import hashlib
import json
import math
import shutil
import sqlite3
import time
import threading
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from email.utils import parsedate_to_datetime

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA = ROOT / "datasets" / "galaxy_atlas"
LOCAL_GROUP_PGC = {2557, 3085, 17223}
CATALOGUE_URL = "https://hecate.ia.forth.gr/assets/files/HECATE_v1.1.csv"
CATALOGUE_SHA256 = "5fdac28e04939c815ce3ddca2307ab26546255dd7526ec34a902908e9556fa7f"
IMAGE_BASE = "https://www.legacysurvey.org/viewer/jpeg-cutout"
IMAGE_CREDIT = "Legacy Surveys / D. Lang (Perimeter Institute)"
IMAGE_POLICY = "https://www.legacysurvey.org/acknowledgment/"
LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/"
METHODS = {
    "N": "NED-D redshift-independent measurements",
    "C": "NED-D distance; regression-derived uncertainty",
    "Cv": "NED-D distance; Virgo-regression uncertainty",
    "Z": "Velocity-based kernel-regression distance",
    "Zv": "Virgo-member velocity-regression distance",
}
MAX_STORAGE = 768 * 1024**2
FREE_FLOOR = 20 * 1024**3
_REQUEST_LOCK = threading.Lock()
_NEXT_REQUEST = 0.0


class SurveyBackoff(RuntimeError):
    pass


def wait_request_slot():
    global _NEXT_REQUEST
    while True:
        with _REQUEST_LOCK:
            delay = _NEXT_REQUEST - time.monotonic()
            if delay <= 0:
                _NEXT_REQUEST = time.monotonic() + 2.0
                return
        time.sleep(min(delay, 1.0))


def survey_backoff(error, data):
    global _NEXT_REQUEST
    value = error.headers.get("Retry-After", "60")
    try:
        seconds = max(1.0, float(value))
    except ValueError:
        try:
            seconds = max(1.0, parsedate_to_datetime(value).timestamp() - time.time())
        except (ValueError, TypeError):
            seconds = 60.0
    with _REQUEST_LOCK:
        _NEXT_REQUEST = max(_NEXT_REQUEST, time.monotonic() + seconds)
        (Path(data) / "survey-cooldown.json").write_text(json.dumps({"http_status": error.code, "retry_until_unix": time.time() + seconds, "retry_after_seconds": seconds}) + "\n")
    print(f"Survey requested HTTP {error.code} cooldown: waiting at least {seconds:.0f}s before another image request", flush=True)
    return seconds
ALIASES = {
    "NGC0224": "Andromeda · M31", "NGC0598": "Triangulum · M33",
    "NGC0292": "Small Magellanic Cloud · SMC", "ESO056-115": "Large Magellanic Cloud · LMC",
    "NGC0253": "Sculptor Galaxy", "NGC3031": "Bode's Galaxy · M81",
    "NGC3034": "Cigar Galaxy · M82", "NGC4258": "M106",
    "NGC4565": "Needle Galaxy", "NGC4594": "Sombrero · M104",
    "NGC4631": "Whale Galaxy", "NGC4736": "M94",
    "NGC4826": "Black Eye · M64", "NGC5055": "Sunflower · M63",
    "NGC5128": "Centaurus A", "NGC5194": "Whirlpool · M51",
    "NGC5236": "Southern Pinwheel · M83", "NGC5457": "Pinwheel · M101",
    "NGC4486": "Virgo A · M87", "NGC0628": "Phantom Galaxy · M74",
    "NGC0660": "Polar-ring Galaxy", "NGC0891": "Silver Sliver",
    "NGC1300": "Barred Spiral NGC 1300", "NGC1316": "Fornax A",
    "NGC2403": "NGC 2403", "NGC2903": "NGC 2903",
    "NGC3521": "Bubble Galaxy", "NGC3627": "M66",
    "NGC3628": "Hamburger Galaxy", "NGC4321": "M100",
    "NGC4501": "M88", "NGC4569": "M90", "NGC6946": "Fireworks Galaxy",
}


def now():
    return datetime.now(timezone.utc).isoformat()


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def number(value):
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (ValueError, TypeError):
        return None


def xyz(ra_deg, dec_deg, distance_mpc):
    """Observer-centred equatorial Cartesian coordinates, in Mpc (J2000)."""
    if not all(math.isfinite(x) for x in (ra_deg, dec_deg, distance_mpc)):
        raise ValueError("Coordinates must be finite")
    if not 0 <= ra_deg < 360 or not -90 <= dec_deg <= 90 or distance_mpc <= 0:
        raise ValueError("Invalid sky coordinates or distance")
    ra, dec = math.radians(ra_deg), math.radians(dec_deg)
    return (
        distance_mpc * math.cos(dec) * math.cos(ra),
        distance_mpc * math.cos(dec) * math.sin(ra),
        distance_mpc * math.sin(dec),
    )


def morphology(t):
    if t is None:
        return "Unknown"
    if t < -3:
        return "Elliptical"
    if t < 0:
        return "Lenticular"
    if t < 9:
        return "Spiral"
    return "Irregular"


def candidates(path):
    """Illustrative large-apparent-size sample, not a population survey."""
    selected = []
    with Path(path).open(newline="", encoding="utf-8-sig") as stream:
        for row in csv.DictReader(stream):
            d, r1, bt = (number(row.get(k)) for k in ("D", "R1", "BT"))
            ra, dec = number(row.get("RA")), number(row.get("DEC"))
            priority = int(row["PGC"]) in LOCAL_GROUP_PGC
            if (None in (d, r1, bt, ra, dec) or not (0.01 if priority else 0.1) <= d <= 80 or r1 < 0.5
                    or bt > 13 or row.get("DMETHOD") not in {"N", "C", "Cv"}
                    or (not priority and not row.get("OBJNAME", "").startswith(("NGC", "IC")))):
                continue
            xyz(ra, dec, d)
            selected.append(row)
    return sorted(selected, key=lambda r: (-float(r["R1"]), int(r["PGC"])))[:2000]


def storage_guard(data, anticipated=0):
    data = Path(data)
    size = sum(p.stat().st_size for p in data.rglob("*") if p.is_file())
    if size + anticipated > MAX_STORAGE:
        raise RuntimeError("Galaxy atlas reached its 768 MiB storage cap")
    if shutil.disk_usage(data).free - anticipated < FREE_FLOOR:
        raise RuntimeError("Galaxy atlas preserves at least 20 GiB free disk space")


def download(url, path, limit, timeout=35):
    """Atomic bounded download; callers record the final URL and hash."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": "Starmaps-GalaxyAtlas/0.2 (bounded local galaxy collection)"})
    try:
        wait_request_slot()
        with urllib.request.urlopen(request, timeout=timeout) as response, temporary.open("wb") as stream:
            length = response.headers.get("Content-Length")
            if length and int(length) > limit:
                raise ValueError("Remote response exceeds download cap")
            count = 0
            while chunk := response.read(256 * 1024):
                count += len(chunk)
                if count > limit:
                    raise ValueError("Remote response exceeds download cap")
                stream.write(chunk)
        temporary.replace(path)
    except urllib.error.HTTPError as error:
        if error.code in (429, 503):
            seconds = survey_backoff(error, path.parent.parent)
            raise SurveyBackoff(f"HTTP {error.code}; retry after {seconds:.0f}s") from error
        raise
    finally:
        temporary.unlink(missing_ok=True)


def image_request(row):
    from image_sources import reference_request
    reference = reference_request(row)
    if reference:
        return reference
    # R1 is a SEMI-major axis in arcminutes. Include a 40% framing margin.
    fov_deg = max(0.035, 2 * float(row["R1"]) * 1.4 / 60)
    size = 512
    params = {
        "ra": row["RA"], "dec": row["DEC"], "layer": "ls-dr10",
        "pixscale": f"{fov_deg * 3600 / size:.8f}", "size": size,
    }
    return IMAGE_BASE + "?" + urllib.parse.urlencode(params), fov_deg


def inspect_image(path, allow_dark_sky=False, check_fill=True):
    from PIL import Image, ImageStat

    with Image.open(path) as image:
        if image.format != "JPEG" or image.size != (512, 512):
            raise ValueError("Unexpected survey image format or dimensions")
        image.load()
        rgb = image.convert("RGB")
        thumbnail = rgb.resize((64, 64)).tobytes()
        pixels = list(zip(thumbnail[::3], thumbnail[1::3], thumbnail[2::3]))
        black_fraction = sum(max(p) < 3 for p in pixels) / len(pixels)
        std = max(ImageStat.Stat(rgb).stddev)
        # Legacy missing-data tiles can be grey rather than black. A large exact
        # repeated low-grey value is a conservative rejection of these flat fills.
        colors = rgb.getcolors(maxcolors=512 * 512)
        uniform_grey = max((n for n, c in colors if 8 <= c[0] <= 64 and c[0] == c[1] == c[2]), default=0) / (512 * 512)
        if black_fraction > (0.95 if allow_dark_sky else 0.35) or std < 3 or (check_fill and uniform_grey > 0.03):
            raise ValueError(f"Missing/partial survey footprint or blank image (black {black_fraction:.1%}, uniform grey {uniform_grey:.1%}, pixel stddev {std:.1f})")
        return {"black_fraction": black_fraction, "max_uniform_grey_fraction": uniform_grey, "pixel_stddev": std, "width": 512, "height": 512}


def acquire_image(row, data):
    if int(row["PGC"]) in LOCAL_GROUP_PGC:
        from image_sources import acquire_reference
        return acquire_reference(row, data)
    path = Path(data) / "images" / f"pgc-{row['PGC']}.jpg"
    url, fov = image_request(row)
    meta = path.with_suffix(".json")
    if path.exists() and meta.exists():
        saved = json.loads(meta.read_text())
        if saved.get("url") == url and saved.get("sha256") == sha256(path):
            try:
                result = {**saved, "qa": inspect_image(path)}
            except ValueError:
                # Keep original cached observations for provenance and any viewer
                # still using the previously published DB while a rebuild runs.
                raise
            meta.write_text(json.dumps(result, indent=2) + "\n")
            return result
    error = ""
    for attempt in range(4):
        try:
            download(url, path, 4 * 1024**2)
            qa = inspect_image(path)
            result = {
                "url": url, "path": str(path.relative_to(data)), "sha256": sha256(path),
                "retrieved_at": now(), "fov_deg": fov, "layer": "ls-dr10", "qa": qa,
                "credit": IMAGE_CREDIT, "license_url": LICENSE_URL, "policy_url": IMAGE_POLICY,
                "processing": "Original server-rendered survey JPEG; scene applies a radial edge fade only. Inspector shows original.",
            }
            meta.write_text(json.dumps(result, indent=2) + "\n")
            return result
        except SurveyBackoff:
            if attempt == 3:
                raise RuntimeError("Survey still rate limited after respectful retries; acquisition stopped with verified cache preserved")
            continue
        except (OSError, ValueError) as exc:
            error = str(exc)
            path.unlink(missing_ok=True)
            if "footprint" in error:
                break
            if attempt == 0:
                time.sleep(2)
            else:
                break
    raise ValueError(error)


SCHEMA = """
CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE galaxies (
 pgc INTEGER PRIMARY KEY, name TEXT NOT NULL, display_name TEXT NOT NULL,
 ra_deg REAL NOT NULL CHECK(ra_deg >= 0 AND ra_deg < 360),
 dec_deg REAL NOT NULL CHECK(dec_deg BETWEEN -90 AND 90),
 distance_mpc REAL NOT NULL CHECK(distance_mpc > 0), distance_error_mpc REAL,
 distance_lo68_mpc REAL, distance_hi68_mpc REAL, distance_method TEXT NOT NULL,
 distance_measurements INTEGER, semi_major_arcmin REAL, semi_minor_arcmin REAL,
 position_angle_deg REAL, hubble_t REAL, morphology TEXT, b_mag REAL,
 x_mpc REAL NOT NULL, y_mpc REAL NOT NULL, z_mpc REAL NOT NULL,
 physical_diameter_kpc REAL, source_id TEXT NOT NULL, native_json TEXT NOT NULL);
CREATE TABLE images (
 pgc INTEGER PRIMARY KEY REFERENCES galaxies(pgc), path TEXT NOT NULL, source_url TEXT NOT NULL,
 sha256 TEXT NOT NULL, retrieved_at TEXT NOT NULL, survey TEXT NOT NULL, fov_deg REAL NOT NULL,
 credit TEXT NOT NULL, license_url TEXT NOT NULL, policy_url TEXT NOT NULL,
 processing TEXT NOT NULL, qa_json TEXT NOT NULL);
CREATE INDEX galaxy_distance ON galaxies(distance_mpc);
CREATE INDEX galaxy_type ON galaxies(morphology);
CREATE VIEW render_galaxies AS SELECT g.*, i.path AS image_path, i.source_url AS image_url,
 i.sha256 AS image_sha256, i.survey, i.fov_deg, i.credit, i.license_url, i.policy_url
 FROM galaxies g JOIN images i USING(pgc);
"""


def normalized(row):
    ra, dec, d = (float(row[k]) for k in ("RA", "DEC", "D"))
    x, y, z = xyz(ra, dec, d)
    r1 = number(row.get("R1"))
    t = number(row.get("T"))
    return (
        int(row["PGC"]), row["OBJNAME"], ALIASES.get(row["OBJNAME"], row["OBJNAME"]), ra, dec, d,
        number(row.get("E_D")), number(row.get("D_LO68")), number(row.get("D_HI68")),
        row["DMETHOD"], int(number(row.get("NDIST")) or 0), r1, number(row.get("R2")),
        number(row.get("PA")), t, morphology(t), number(row.get("BT")), x, y, z,
        2 * d * 1000 * math.tan(math.radians(r1 / 60)) if r1 else None,
        "HECATE-v1.1", json.dumps(row, ensure_ascii=False),
    )


def build(data=DEFAULT_DATA, count=503, workers=2, retry_rejected=False):
    if not 1 <= count <= 1000:
        raise ValueError("This collection is limited to 1–1000 galaxies")
    if not 1 <= workers <= 2:
        raise ValueError("Image requests must be limited to 1–2 workers")
    data = Path(data).resolve()
    data.mkdir(parents=True, exist_ok=True)
    raw = data / "raw" / "HECATE_v1.1.csv"
    if not raw.exists():
        storage_guard(data, 100 * 1024**2)
        download(CATALOGUE_URL, raw, 160 * 1024**2)
    digest = sha256(raw)
    if digest != CATALOGUE_SHA256:
        raise ValueError("HECATE catalogue checksum changed; review the new release before importing")
    storage_guard(data)
    try:
        cooldown = json.loads((data / "survey-cooldown.json").read_text())
        delay = max(0.0, cooldown["retry_until_unix"] - time.time())
        global _NEXT_REQUEST
        with _REQUEST_LOCK:
            _NEXT_REQUEST = max(_NEXT_REQUEST, time.monotonic() + delay)
    except (OSError, ValueError, KeyError):
        pass
    rows = candidates(raw)
    known_rejections = {}
    if not retry_rejected:
        try:
            previous = json.loads((data / "acquisition-progress.json").read_text())
            known_rejections = {str(r["pgc"]): r for r in previous.get("rejected", [])
                                if r.get("url") and r.get("reason", "").startswith("Missing/partial survey footprint")}
        except (OSError, ValueError, KeyError):
            pass
    accepted, rejected = [], []
    try:
        published_checkpoint = int(json.loads((data / "manifest.json").read_text())["count"]) // 100
    except (OSError, ValueError, KeyError):
        published_checkpoint = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        offset = 0
        while len(accepted) < count and offset < len(rows):
            storage_guard(data, workers * 4 * 1024**2)
            batch = []
            while offset < len(rows) and len(batch) < min(workers, count - len(accepted)):
                row = rows[offset]
                offset += 1
                previous = known_rejections.get(str(row["PGC"]))
                if previous and previous["url"] == image_request(row)[0]:
                    rejected.append(previous)
                    continue
                batch.append(row)
            futures = [(row, pool.submit(acquire_image, row, data)) for row in batch]
            for row, future in futures:
                try:
                    image = future.result()
                    accepted.append((row, image))
                    print(f"[{len(accepted):03d}/{count}] {row['OBJNAME']} · {float(row['D']):.2f} Mpc · real image verified", flush=True)
                except (OSError, ValueError) as exc:
                    rejected.append({"pgc": row["PGC"], "name": row["OBJNAME"], "url": image_request(row)[0], "reason": str(exc)})
                    print(f"Skipped {row['OBJNAME']}: {exc}", flush=True)
            progress_path = data / "acquisition-progress.json"
            progress_path.with_suffix(".json.part").write_text(json.dumps({
                "updated_at": now(), "accepted": len(accepted), "target": count,
                "attempted": offset, "rejected": rejected, "workers": workers,
            }, indent=2) + "\n")
            progress_path.with_suffix(".json.part").replace(progress_path)
            if len(accepted) < count and len(accepted) // 100 > published_checkpoint:
                publish(data, accepted, rejected, count, workers, digest)
                published_checkpoint = len(accepted) // 100
    if len(accepted) != count:
        raise RuntimeError(f"Only {len(accepted)} image-verified galaxies available; database not published")
    return publish(data, accepted, rejected, count, workers, digest)


def publish(data, accepted, rejected, count, workers, digest):
    meta = {
        "schema_version": 1, "created_at": now(), "count": len(accepted), "requested_count": count, "acquisition_complete": len(accepted) == count,
        "catalogue": {"name": "HECATE", "version": "1.1", "url": CATALOGUE_URL,
                      "sha256": digest, "rows": 204733, "paper": "https://arxiv.org/abs/2106.12101"},
        "selection": f"Largest R1 first, PGC tie-break; NGC/IC, 0.1–80 Mpc, B <= 13, R1 >= 0.5 arcmin, methods N/C/Cv, plus explicit Local Group priorities M31/LMC/SMC down to 0.01 Mpc. First {len(accepted)} passing image checks; priorities use reviewed ESO/ESA-Hubble images where Legacy coverage fails. Not complete or statistically representative.",
        "coordinates": "Observer/Sun-centred equatorial J2000 (approximated ICRS); x=D cos(dec) cos(ra), y=D cos(dec) sin(ra), z=D sin(dec); Mpc.",
        "distance_methods": METHODS,
        "image_credit": IMAGE_CREDIT, "image_policy": IMAGE_POLICY, "image_license": LICENSE_URL,
        "image_limitations": "Observed projected optical colour composites, not 3D galaxy reconstructions or calibrated true-colour photometry. Footprint/blank checks are automatic, not expert identification. Each crop may contain foreground stars or companions.",
        "rejected": rejected, "storage_cap_mib": MAX_STORAGE // 1024**2, "free_space_floor_gib": 20, "image_workers": workers,
    }
    temporary = data / "galaxies.building.sqlite3"
    temporary.unlink(missing_ok=True)
    with closing(sqlite3.connect(temporary)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript(SCHEMA)
        for key, value in meta.items():
            db.execute("INSERT INTO metadata VALUES (?,?)", (key, json.dumps(value, ensure_ascii=False)))
        for row, image in accepted:
            values = normalized(row)
            db.execute("INSERT INTO galaxies VALUES (" + ",".join("?" for _ in values) + ")", values)
            db.execute("INSERT INTO images VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (
                int(row["PGC"]), image["path"], image["url"], image["sha256"], image["retrieved_at"],
                image["layer"], image["fov_deg"], image["credit"], image["license_url"],
                image["policy_url"], image["processing"], json.dumps(image["qa"]),
            ))
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    temporary.replace(data / "galaxies.sqlite3")
    # The DB is authoritative; a simple export makes later Rust integration straightforward.
    return export_database(data)


def export_database(data):
    data = Path(data)
    export = read_payload(data / "galaxies.sqlite3")
    meta = export["metadata"]
    export_path = data / "galaxies.json"
    export_path.with_suffix(".json.part").write_text(json.dumps(export, indent=2, ensure_ascii=False) + "\n")
    export_path.with_suffix(".json.part").replace(export_path)
    with (data / "galaxies.csv").open("w", newline="") as stream:
        records = [{k: json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else v for k, v in g.items() if k != "native_json"} for g in export["galaxies"]]
        writer = csv.DictWriter(stream, fieldnames=records[0].keys())
        writer.writeheader()
        writer.writerows(records)
    manifest_path = data / "manifest.json"
    manifest_path.with_suffix(".json.part").write_text(json.dumps({**meta, "database_sha256": sha256(data / "galaxies.sqlite3"), "json_sha256": sha256(export_path)}, indent=2) + "\n")
    manifest_path.with_suffix(".json.part").replace(manifest_path)
    print(f"Published {len(export['galaxies'])} galaxies to {data / 'galaxies.sqlite3'}", flush=True)
    return export


def read_payload(path):
    path = Path(path).resolve()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        meta = {r["key"]: json.loads(r["value"]) for r in db.execute("SELECT key,value FROM metadata")}
        galaxies = [dict(r) for r in db.execute("SELECT * FROM render_galaxies ORDER BY semi_major_arcmin DESC, pgc")]
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='galaxy_details'").fetchone():
            details = {r["pgc"]: json.loads(r["details_json"]) for r in db.execute("SELECT pgc,details_json FROM galaxy_details")}
            for galaxy in galaxies:
                galaxy["details"] = details.get(galaxy["pgc"], {})
    return {"metadata": meta, "galaxies": galaxies}

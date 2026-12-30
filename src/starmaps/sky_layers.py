"""Publish small typed display products without editing the native catalogues."""
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile
import uuid
import fcntl
import gzip
import shutil

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from starmaps.sky_registry import ROOT, DEFAULT, connect, literal, publish_registry

PATTERNS = ROOT / "archive/python_scripts/constellationship.fab"
HIP = ROOT / "data/processed/candidates/hipparcos-normalized/hipparcos-v1-d3aab4e76e6c/source_measurements.parquet"
PLANETS = ROOT / "data/raw/candidates/nasa-exoplanets/pscomppars-v1/planets.parquet"
HECATE = ROOT / "datasets/galaxy_atlas/raw/HECATE_v1.1.csv"


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, allow_nan=False,
                                    separators=(",", ":")) + "\n")


def number(value):
    try:
        v = float(value)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def positive(value):
    v = number(value)
    return v if v is not None and v > 0 else None


def direction(ra, dec):
    r, d = math.radians(ra), math.radians(dec)
    return [math.cos(d) * math.cos(r), math.cos(d) * math.sin(r), math.sin(d)]


def sexagesimal(text, hours=False):
    a, b, c = map(float, text.split())
    sign = -1 if text.strip().startswith("-") else 1
    return sign * (abs(a) + b / 60 + c / 3600) * (15 if hours else 1)


def object_row(catalogue, ident, name, kind, ra, dec, distance=None, **extra):
    assert 0 <= ra < 360 and -90 <= dec <= 90
    return dict(catalogue_id=catalogue, source_id=str(ident), name=name, kind=kind,
                ra_deg=ra, dec_deg=dec, distance_pc=positive(distance), **extra)


def patterns(output):
    """Normalize the supplied graph; no alternative star or distance is invented."""
    graphs = {}
    for line in PATTERNS.read_text().splitlines():
        fields = line.split()
        if not fields:
            continue
        name, count, *ids = fields
        assert len(ids) == int(count) * 2
        graphs[name] = sorted({tuple(sorted((int(a), int(b))))
                              for a, b in zip(ids[::2], ids[1::2]) if a != b})
    dipper = [(54061, 53910), (53910, 58001), (58001, 59774), (59774, 54061),
              (59774, 62956), (62956, 65378), (65378, 67301)]
    assert {tuple(sorted(e)) for e in dipper} <= set(graphs["UMa"])
    definitions = [("ori", "Orion", ["Ori", "The Hunter"], graphs["Ori"]),
                   ("uma", "Ursa Major", ["UMa", "Great Bear"], graphs["UMa"]),
                   ("big-dipper", "Big Dipper", ["Plough", "Ursa Major asterism"], dipper),
                   ("umi", "Ursa Minor / Little Dipper", ["UMi", "Little Bear", "Little Dipper"], graphs["UMi"])]
    import astropy
    name_file = Path(astropy.__file__).parent / "coordinates/data/constellation_names.dat"
    full_names = dict(line.split(None, 1) for line in name_file.read_text().splitlines() if line and not line.startswith("#"))
    for abbreviation, edges in sorted(graphs.items(), key=lambda item: full_names[item[0]]):
        if abbreviation not in {"Ori", "UMa", "UMi"}:
            definitions.append((abbreviation.lower(), full_names[abbreviation], [abbreviation], edges))
    assert len(graphs) == 88 and len(definitions) == 89
    ids = {i for _, _, _, edges in definitions for edge in edges for i in edge}
    hip = {int(r["HIP"]): r for r in pq.read_table(HIP,
        columns=["HIP", "RAdeg", "DEdeg", "RAhms", "DEdms", "Vmag", "Plx", "e_Plx", "B-V", "SpType"]).to_pylist() if int(r["HIP"]) in ids}
    with connect(("stars",), registry=output / "registry.json") as c:
        accepted = {int(i): (d, lo, hi, method) for i, d, lo, hi, method in c.execute(
            "SELECT source_id,distance_pc,lower_pc,upper_pc,method FROM stars.distance_estimates "
            "WHERE catalogue_id='hipparcos-1997' AND TRY_CAST(source_id AS BIGINT) IN (" +
            ",".join(map(str, sorted(ids))) + ") AND method='inverse_parallax_snr10_v1'").fetchall()}
    names = {27989: "Betelgeuse", 24436: "Rigel", 25336: "Bellatrix", 27366: "Saiph",
             26727: "Alnitak", 26311: "Alnilam", 25930: "Mintaka", 54061: "Dubhe",
             53910: "Merak", 58001: "Phecda", 59774: "Megrez", 62956: "Alioth",
             65378: "Mizar", 67301: "Alkaid", 11767: "Polaris", 72607: "Kochab",
             75097: "Pherkad"}
    vertices = {}
    for ident, native in hip.items():
        ra, dec = number(native["RAdeg"]), number(native["DEdeg"])
        fallback = ra is None or dec is None
        if fallback:
            ra, dec = sexagesimal(native["RAhms"], True), sexagesimal(native["DEdms"])
        distance, lo, hi, method = accepted.get(ident, (None, None, None, "no_accepted_distance"))
        parallax, error = positive(native["Plx"]), positive(native["e_Plx"])
        # A separate, explicitly uncertain display estimate; never promote it
        # into the reviewed distance field or the original star database.
        exploratory = distance is None and parallax and error and parallax / error >= 2
        estimate = 1000 / parallax if exploratory else None
        estimate_lo = 1000 / (parallax + error) if exploratory else None
        estimate_hi = 1000 / (parallax - error) if exploratory else None
        from starmaps.star_colours import PALETTE, BV_BOUNDARIES, colour_bin, spectral_class
        spectral = spectral_class(native["SpType"])
        colour = spectral if spectral >= 0 else colour_bin(number(native["B-V"]), BV_BOUNDARIES)[0]
        vertices[ident] = object_row("hipparcos-1997", ident, names.get(ident, f"HIP {ident}"),
            "pattern-star", ra, dec, distance, lower_pc=lo, upper_pc=hi, distance_method=method,
            aliases=[f"HIP {ident}"] + (["Alpha Orionis"] if ident == 27989 else []), magnitude=number(native["Vmag"]),
            pattern_estimate_pc=estimate, pattern_estimate_lower_pc=estimate_lo, pattern_estimate_upper_pc=estimate_hi,
            rgb=PALETTE[colour], colour_source="Native Hipparcos spectral / B-V palette; same bins as catalogue stars",
            measurements=dict(native_parallax_mas=parallax, native_parallax_error_mas=error,
                parallax_snr=parallax / error if parallax and error else None,
                pattern_estimate_method="1000 / native Hipparcos parallax; exploratory SNR >= 2",
                interval_meaning="Transformed native parallax +/- formal error; not a distance posterior",
                pattern_estimate_is_reviewed=False),
            coordinate_source="native RAhms/DEdms fallback" if fallback else "native RAdeg/DEdeg",
            frame="ICRS", epoch="J1991.25 TT", native_path=str(HIP))
    result = []
    for ident, name, aliases, edges in definitions:
        members = sorted({i for e in edges for i in e})
        vectors = [direction(vertices[i]["ra_deg"], vertices[i]["dec_deg"]) for i in members]
        centre = [sum(v[k] for v in vectors) for k in range(3)]
        norm = math.sqrt(sum(x*x for x in centre))
        centre = [x/norm for x in centre]
        angle = max(math.degrees(math.acos(max(-1, min(1, sum(a*b for a, b in zip(v, centre)))))) for v in vectors)
        result.append(dict(id=ident, name=name, aliases=aliases,
            edges=[[str(a), str(b)] for a, b in edges], vertices=[vertices[i] for i in members],
            centre_ra_deg=math.degrees(math.atan2(centre[1], centre[0])) % 360,
            centre_dec_deg=math.degrees(math.asin(centre[2])), fov_deg=max(20, min(120, angle*2.7))))
    payload = dict(format="starmaps.patterns.v1", patterns=result, native_path=str(PATTERNS),
        source="Existing constellationship.fab; historical Stellarium modern_st figures",
        attribution="Preserve original figure provenance; see docs/sky_layers.md",
        policy="Reviewed positions remain separate. Optional uncertain pattern estimates use native Hipparcos inverse parallax at SNR >= 2; no assigned distance for weaker/missing measurements.")
    write_json(output / "patterns.json", payload)
    return payload


def exoplanets(output):
    fields = ["pl_name", "hostname", "ra", "dec", "sy_dist", "sy_disterr1", "sy_disterr2",
              "hip_name", "gaia_dr4_id", "gaia_dr3_id", "gaia_dr2_id", "hd_name", "tic_id",
              "discoverymethod", "disc_year", "disc_facility", "pl_controv_flag",
              "pl_orbper", "pl_orbsmax", "pl_rade", "pl_bmasse", "pl_orbeccen", "pl_eqt",
              "pl_orbpererr1", "pl_orbpererr2", "pl_radeerr1", "pl_radeerr2",
              "pl_bmasseerr1", "pl_bmasseerr2", "pl_bmassprov", "pl_refname", "sy_refname"]
    available = set(pq.read_schema(PLANETS).names)
    rows = pq.read_table(PLANETS, columns=[f for f in fields if f in available]).to_pylist()
    objects = []
    for r in rows:
        distance = positive(r["sy_dist"])
        lo = distance + r["sy_disterr2"] if distance and number(r.get("sy_disterr2")) is not None else None
        hi = distance + r["sy_disterr1"] if distance and number(r.get("sy_disterr1")) is not None else None
        aliases = [r[k] for k in ["hostname", "hip_name", "gaia_dr4_id", "gaia_dr3_id", "gaia_dr2_id", "hd_name", "tic_id"] if r.get(k)]
        objects.append(object_row("nasa-pscomppars-v1", r["pl_name"], r["pl_name"], "exoplanet",
            r["ra"], r["dec"], distance, aliases=aliases, lower_pc=positive(lo), upper_pc=positive(hi),
            distance_method="NASA sy_dist · host-system distance", frame="ICRS", epoch="native NASA snapshot; no propagation",
            native_path=str(PLANETS), measurements=r,
            summary=[f"Confirmed archive planet · host: {r['hostname']}",
                     f"Discovery: {r.get('discoverymethod')} · {r.get('disc_year')} · {r.get('disc_facility')}",
                     f"Period: {r.get('pl_orbper')} days · semi-major axis: {r.get('pl_orbsmax')} AU",
                     f"Radius: {r.get('pl_rade')} Earth radii · best mass: {r.get('pl_bmasse')} Earth masses",
                     "Native uncertainties and references retained; composite parameters may use different publications."]))
    assert len({o["source_id"] for o in objects}) == len(rows)
    write_json(output / "planets.json", dict(format="starmaps.objects.v1", objects=objects,
        native_rows=len(rows), hosts=len({r["hostname"] for r in rows}), native_columns=len(available),
        confirmation_state="confirmed archive snapshot; native controversy flags retained"))
    return objects


def galaxies(output):
    prepared = json.loads((ROOT / "datasets/galaxy_atlas/galaxies.json").read_text())
    if isinstance(prepared, dict):
        prepared = prepared.get("galaxies", prepared.get("rows", []))
    names = {str(r["pgc"]): r for r in prepared}
    objects = []
    with HECATE.open(newline="") as stream:
        for r in csv.DictReader(stream):
            pgc = str(int(r["PGC"]))
            detail = names.get(pgc, {})
            aliases = [f"PGC {pgc}", r["OBJNAME"], r["ID_NED"], r["ID_NEDD"], r["ID_2MASS"]]
            aliases += detail.get("details", {}).get("aliases", [])
            aliases += [detail.get("display_name", ""), detail.get("name", "")]
            aliases = sorted({a for a in aliases if a and a != "-"})
            distance = positive(r["D"])
            objects.append(object_row("hecate-v1.1", pgc, detail.get("display_name") or r["OBJNAME"] or f"PGC {pgc}",
                "galaxy", float(r["RA"]), float(r["DEC"]), distance * 1e6 if distance else None,
                aliases=aliases, lower_pc=(positive(r["D_LO68"]) or 0) * 1e6 or None,
                upper_pc=(positive(r["D_HI68"]) or 0) * 1e6 or None, distance_method="HECATE " + r["DMETHOD"],
                frame="equatorial J2000 treated as ICRS for plotting", epoch="native HECATE snapshot; no propagation",
                native_path=str(HECATE),
                measurements={k: r[k] for k in ["PGC", "OBJNAME", "ID_NED", "D", "E_D", "D_LO68", "D_HI68", "D_LO95", "D_HI95", "DMETHOD", "NDIST", "R1", "R2", "PA", "T", "E_T", "BT", "V", "AGN_HEC"]},
                summary=[f"PGC {pgc} · native Hubble T: {r['T'] or 'unknown'} · B: {r['BT'] or 'unknown'} mag",
                         f"Native angular semi-axes: {r['R1'] or 'unknown'} × {r['R2'] or 'unknown'} arcmin · PA: {r['PA'] or 'unknown'}°",
                         "Detailed photographed model available" if detail else "Catalogue point; no prepared photographic model",
                         "Native distance methods and errors are retained; positive distance alone does not certify accuracy."]))
    assert len(objects) == len({o["source_id"] for o in objects})
    write_json(output / "galaxies.json", dict(format="starmaps.objects.v1", native_rows=len(objects),
        objects=objects, detailed_models=len(names), distance_unit="pc (native Mpc × 1,000,000)"))
    return objects


def galactic_angles(longitude, latitude):
    # Same ICRS/Galactic rotation as starmaps-core; no Galactocentric offset.
    matrix = [[-.054875657712591654, -.8734370519556157, -.48383507361671546],
              [.49410943719272676, -.44482972122329517, .7469821839866674],
              [-.8676661375596576, -.19807633727300053, .4559838136873017]]
    v = direction(longitude, latitude)
    equatorial = [sum(matrix[j][i] * v[j] for j in range(3)) for i in range(3)]
    return (math.degrees(math.atan2(equatorial[1], equatorial[0])) % 360,
            math.degrees(math.asin(max(-1, min(1, equatorial[2])))))


def records(database, query):
    c = duckdb.connect(str(ROOT / database), read_only=True)
    try:
        cursor = c.execute(query)
        names = [v[0] for v in cursor.description]
        return [dict(zip(names, row)) for row in cursor.fetchall()]
    finally:
        c.close()


def structure_tracers(output):
    objects = []
    path = ROOT / "datasets/cepheid-tracers/processed/v1/tracers.json"
    for r in json.loads(path.read_text())["rows"]:
        ra, dec = galactic_angles(r["glon_deg"], r["glat_deg"])
        q = number(r.get("quality_q"))
        objects.append(object_row("skowron2025-cepheids", r["id"], r["name"], "cepheid", ra, dec,
            r["distance_pc"], native_path=str(path), population="cepheid",
            quality_eligible=q is not None and q < 5 and r.get("age_myr", 1e9) <= 200 and r["distance_pc"] <= 50000,
            aliases=[f"Gaia DR3 {r['gaia_dr3_source_id']}"] if r.get("gaia_dr3_source_id") else [],
            distance_method="Published Cepheid distance; reported errors retained, not posterior endpoints",
            measurements=r, summary=[f"Cepheid · q={q} · native age estimate {r.get('age_myr')} Myr",
                                     "Exploratory profile: known q < 5, age ≤ 200 Myr, distance ≤ 50 kpc; model ages are uncertain."]))
    source = "datasets/hunt-reffert2024/catalogues.duckdb"
    for r in records(source, 'SELECT ID,Name,AllNames,Type,RA_ICRS,DE_ICRS,dist16,dist50,dist84,logAge50,"CMDCl50",N FROM native_clusters'):
        age, quality = number(r["logAge50"]), number(r["CMDCl50"])
        objects.append(object_row("hunt-reffert2024-clusters", r["ID"], r["Name"], "cluster",
            r["RA_ICRS"], r["DE_ICRS"], r["dist50"], lower_pc=positive(r["dist16"]), upper_pc=positive(r["dist84"]),
            population="cluster", quality_eligible=age is not None and age <= 8.3 and quality is not None and quality >= .5,
            aliases=[a.strip() for a in r["AllNames"].split(",") if a.strip()], native_path=str(ROOT / source),
            distance_method="Native cluster dist50 / dist16 / dist84 (pc)", measurements=r,
            summary=[f"Cluster/group · native type {r['Type']} · {r['N']} members · log age {age}",
                     "Exploratory young profile: log age ≤ 8.3 and native CMDCl50 ≥ 0.5.",
                     "This is a cluster position; its distance is not assigned to individual member stars."]))
    path = ROOT / "datasets/maser-tracers/processed/v1/tracers.json"
    for r in json.loads(path.read_text())["entries"]:
        population = "maser-" + r["catalogue"]
        snr = number(r.get("parallax_snr"))
        # Keep each publication independent; their samples overlap.
        objects.append(object_row(r["catalogue"], r["id"], r["name"], "maser", r["ra_deg"], r["dec_deg"],
            r.get("distance_pc"), lower_pc=positive(r.get("lower_pc")), upper_pc=positive(r.get("upper_pc")),
            population=population, quality_eligible=snr is not None and snr >= 5 and r["catalogue"] == "reid2019",
            aliases=[r["alias"]] if r.get("alias") else [], native_path=str(path), measurements=r,
            distance_method="1000 / native parallax; transformed error endpoints, not Bayesian posterior",
            summary=[f"{r['catalogue']} radio-region measurement · native arm {r.get('native_arm')}",
                     "Published arm assignment only; overlapping publications are not counted as independent stars."]))
    # This bounded, already-held sample has all native uncertainties and IDs.
    # The full 392-product registry remains available through sky_registry.
    sample = next((ROOT / "data/raw/candidates/starhorse-apogee-dr17").glob("*/manifest.json")).parent
    for path in sorted(sample.glob("native-*.parquet")):
        for r in pq.read_table(path).to_pylist():
            ra, dec = galactic_angles(r["GLON"], r["GLAT"])
            d, lo, hi = [positive(r[k]) for k in ("Dist50", "Dist16", "Dist84")]
            objects.append(object_row("starhorse-apogee-q8-edr3", r["APOGEE"], r["APOGEE"], "starhorse", ra, dec,
                d * 1000 if d else None, lower_pc=lo * 1000 if lo else None, upper_pc=hi * 1000 if hi else None,
                population="starhorse", quality_eligible=True, native_path=str(path), measurements=r,
                aliases=[f"Gaia EDR3 {r['GaiaEDR3']}"] if r.get("GaiaEDR3", 0) > 0 else [],
                distance_method="StarHorse Dist50; native kpc converted to pc; Dist16/84 retained",
                summary=["Bounded q8 angular/distance sample; point density is display allocation, not stellar density.",
                         "EDR3 identities retained. No inferred DR4 association or overwrite of Gaia distances.",
                         f"Native InputFlag={r.get('InputFlag')} · OutputFlag={r.get('OutputFlag')} · AgeFlag={r.get('AgeFlag')}"]))
    source = "datasets/vvv-rrab/catalogues.duckdb"
    for r in records(source, 'SELECT ID,RAJ2000,DEJ2000,Dist,e_Dist,Flag,Per,"[Fe/H]" FROM native_table3'):
        d = positive(r["Dist"])
        objects.append(object_row("vvv-rrab-zoccali2024", r["ID"], r["ID"], "rrab", r["RAJ2000"], r["DEJ2000"],
            d * 1000 if d else None, population="rrab", quality_eligible=d is not None, measurements=r,
            native_path=str(ROOT / source), distance_method="Native RRab period-luminosity-metallicity estimate · kpc × 1000",
            summary=["Older bulge/halo tracer; keep separate from young spiral tracers.",
                     "Native distance error and origin flag retained; no inferred Gaia release association."]))
    write_json(output / "tracers.json", dict(format="starmaps.objects.v1", objects=objects,
        policy="Independent populations and native distance methods; quality profiles are exploratory, not completeness masks"))
    write_json(output / "structure-comparison.json", dict(
        format="starmaps.structure-comparison.v1", populations={p:sum(o["population"] == p for o in objects) for p in sorted({o["population"] for o in objects})},
        distance_comparison="scripts/compare_stellar_distances.py; exact EDR3 ID only; alternatives never averaged",
        release_associations="NASA explicit co-reported DR3/DR4 host identifiers retained as host evidence only; no authoritative DR3/DR4 stellar best-neighbour product is held",
        selection="Toggle populations and exploratory profiles independently; no synthetic fill, fitted arms or density correction",
        young_layer="Existing Gaia ap_hot layer and full-catalogue coverage/uncertainty maps remain available"))
    return objects


def existing_expansion(output):
    """Explicit bounded pilots over completed native files, never new downloads."""
    objects = []
    inventory = []
    for folder in ("ps1-rrlyrae", "gaia-red-clump"):
        path = ROOT / "datasets" / folder / "manifest.json"
        if not path.is_file():
            inventory.append(dict(catalogue=folder, status="not_held"))
            continue
        manifest = json.loads(path.read_text())
        products = manifest["products"]
        if folder == "ps1-rrlyrae":
            native = next(p for p in products if p["table"] == "table5")
            c = duckdb.connect()
            try:
                # md5 ordering is reproducible and is explicitly a display allocation.
                rows = c.execute("SELECT recno,RAJ2000,DEJ2000,S3ab,S3c,DM,Per FROM read_parquet(" +
                    literal(native["path"]) + ") WHERE S3ab>=0.8 ORDER BY md5(CAST(recno AS VARCHAR)) LIMIT 10000").fetchall()
            finally:
                c.close()
            for ident, ra, dec, ab, overtone, dm, period in rows:
                d = 10 ** ((dm + 5) / 5) if number(dm) is not None else None
                objects.append(object_row("ps1-rrlyrae-sesar2017-cds", ident, f"PS1 RR Lyrae candidate · row {ident}",
                    "rrlyrae-candidate", ra, dec, d, population="ps1-rrlyrae-pilot", quality_eligible=True,
                    native_path=native["path"], distance_method="10^((native DM + 5)/5) pc; individual error unavailable",
                    measurements=dict(recno=ident, S3ab=ab, S3c=overtone, DM=dm, period_days=period),
                    summary=["Candidate classification, not a confirmed new star or planet.",
                             "Bounded pilot: native RRab score ≥ 0.8; first 10,000 by MD5(native row).",
                             "Selection/footprint dependent; point density is not a Galactic density estimate."]))
            policy = "10,000 deterministic native-row-hash candidates with S3ab >= 0.8; native DM distances, unknown individual errors"
            native_rows = native["rows"]
        else:
            # A small systematic native-row pilot; the entire catalogue stays queryable.
            paths = [p["path"] for p in products]
            c = duckdb.connect()
            try:
                rows = c.execute("SELECT recno,CAST(GaiaDR3 AS VARCHAR),RA_ICRS,DE_ICRS,distw1,e_distw1,ALLWISE "
                    "FROM read_parquet([" + ",".join(literal(p) for p in paths) +
                    "]) WHERE recno%1000=0 ORDER BY recno").fetchall()
            finally:
                c.close()
            for ident, gaia, ra, dec, distance, error, allwise in rows:
                d, e = positive(distance), positive(error)
                objects.append(object_row("khanna2025-gaia-dr3-rc", gaia, f"Red clump · Gaia DR3 {gaia}",
                    "red-clump", ra, dec, d * 1000 if d else None, population="red-clump-pilot",
                    quality_eligible=d is not None and e is not None,
                    aliases=[f"Gaia DR3 {gaia}", str(allwise)] if allwise else [f"Gaia DR3 {gaia}"],
                    native_path=str(path), distance_method="Native AllWISE W1 red-clump photometric distance · kpc × 1000",
                    measurements=dict(recno=ident, GaiaDR3=gaia, distw1_kpc=distance, native_minimum_error_kpc=error, ALLWISE=allwise),
                    summary=["Systematic pilot: every 1,000th native row of the complete held catalogue.",
                             "Reported uncertainty is a minimum uncertainty, not a posterior interval.",
                             "No DR4 association inferred; this pilot is not a density or completeness map."]))
            policy = "Every 1,000th native row; full catalogue remains federated; positive native median/minimum error profile"
            native_rows = sum(p["rows"] for p in products)
        inventory.append(dict(catalogue=folder, status="held_and_pilot_published", native_rows=native_rows,
            rendered_product_rows=len(rows), policy=policy, manifest=str(path), manifest_sha256=sha256(path)))
    write_json(output / "expansion-inventory.json", dict(format="starmaps.expansion-inventory.v1", providers=inventory,
        deferred=[dict(catalogue=c, reason="Not in the held inputs; no acquisition under the use-existing-data instruction")
                  for c in ["GLADE+", "DECaPS2 stellar inference", "Gaia/TESS/Kepler exoplanet candidates", "OpenNGC/addendum"]],
        measurement_policy="Pilot entries overlap existing stellar identities. Native rows, usable distances and runtime glyphs are not added as unique new stars."))
    return objects


def object_database(stage, objects, logical_path=DEFAULT):
    """Index small typed products; retain the full native NASA/HECATE schemas as views."""
    db = duckdb.connect(str(stage / "catalogues.duckdb"))
    try:
        # Arrow avoids inferring mixed null/string/integer identifiers from JSON.
        fields = ["catalogue_id", "source_id", "name", "kind", "ra_deg", "dec_deg", "distance_pc",
                  "lower_pc", "upper_pc", "distance_method", "aliases", "native_path", "frame", "epoch",
                  "population", "quality_eligible"]
        table = pa.Table.from_pylist([{k: o.get(k) for k in fields} for o in objects])
        db.register("published_objects", table)
        db.execute("CREATE TABLE sky_objects AS SELECT * FROM published_objects")
        db.execute("CREATE UNIQUE INDEX object_identity ON sky_objects(catalogue_id,source_id)")
        db.execute("CREATE VIEW planet_measurements AS SELECT * FROM read_parquet(" + literal(PLANETS) + ")")
        db.execute("CREATE VIEW galaxy_measurements AS SELECT * FROM read_csv(" + literal(HECATE) + ",header=true,all_varchar=true)")
        db.execute("CREATE TABLE catalogues(catalogue_id VARCHAR PRIMARY KEY,kind VARCHAR,release VARCHAR,native_path VARCHAR,sha256 VARCHAR)")
        db.executemany("INSERT INTO catalogues VALUES (?,?,?,?,?)", [
            ("nasa-pscomppars-v1", "exoplanet", "PSCompPars local confirmed snapshot", str(PLANETS), sha256(PLANETS)),
            ("hecate-v1.1", "galaxy", "HECATE v1.1", str(HECATE), sha256(HECATE)),
            ("hipparcos-1997", "pattern-star", "ESA 1997", str(HIP), sha256(HIP))])
        for catalogue in sorted({o["catalogue_id"] for o in objects} - {"nasa-pscomppars-v1", "hecate-v1.1"}):
            member = next(o for o in objects if o["catalogue_id"] == catalogue)
            db.execute("INSERT INTO catalogues VALUES (?,?,?,?,?)", [catalogue, member["kind"], catalogue,
                member["native_path"], None])
        registry = json.loads((stage / "registry.json").read_text())
        for provider in registry["sources"]:
            if provider["alias"] == "layers":
                provider["path"] = str(logical_path / "catalogues.duckdb")
        db.register("registry_providers", pa.Table.from_pylist(registry["sources"]))
        db.execute("CREATE TABLE providers AS SELECT alias,kind,release,identity,primary_view,path FROM registry_providers")
        db.execute("""CREATE TABLE planet_host_links AS
          SELECT 'gaia-dr4' catalogue_id,regexp_extract(gaia_dr4_id,'([0-9]+)$',1) source_id,
                 pl_name planet_name,'NASA explicit gaia_dr4_id' evidence FROM planet_measurements
          WHERE regexp_matches(gaia_dr4_id,'^Gaia DR4 [0-9]+$')
          UNION ALL SELECT 'hipparcos-1997',CAST(CAST(regexp_extract(hip_name,'([0-9]+)$',1) AS BIGINT) AS VARCHAR),
                 pl_name,'NASA explicit hip_name' FROM planet_measurements WHERE regexp_matches(hip_name,'^HIP [0-9]+$')""")
        db.execute("""CREATE TABLE planet_release_links AS SELECT DISTINCT
            regexp_extract(gaia_dr3_id,'([0-9]+)$',1) gaia_dr3_source_id,
            regexp_extract(gaia_dr4_id,'([0-9]+)$',1) gaia_dr4_source_id,hostname,
            'NASA co-reported host IDs; host association, not Gaia best-neighbour evidence' evidence
            FROM planet_measurements WHERE regexp_matches(gaia_dr3_id,'^Gaia DR3 [0-9]+$')
            AND regexp_matches(gaia_dr4_id,'^Gaia DR4 [0-9]+$')""")
        alternatives = []
        for o in objects:
            if o["kind"] == "starhorse":
                native = o["measurements"]
                alternatives.append(dict(release="gaia-edr3", source_id=str(native["GaiaEDR3"]),
                    native_object_id=o["source_id"], method="StarHorse APOGEE q8 Dist50",
                    distance_pc=o["distance_pc"], lower_pc=o["lower_pc"], upper_pc=o["upper_pc"],
                    native_path=o["native_path"], input_flag=str(native["InputFlag"]), output_flag=str(native["OutputFlag"])))
        if alternatives:
            db.register("alternatives", pa.Table.from_pylist(alternatives))
            db.execute("CREATE TABLE stellar_distance_alternatives AS SELECT * FROM alternatives")
        db.execute("CREATE VIEW object_counts AS SELECT kind,count(*) published_entries,count(distance_pc) positioned_3d_entries FROM sky_objects GROUP BY kind")
        db.execute("CREATE VIEW distance_measurements AS SELECT catalogue_id,source_id,distance_method,distance_pc,lower_pc,upper_pc FROM sky_objects")
        graph = json.loads((stage / "patterns.json").read_text())
        unique_vertices = {(v["catalogue_id"], v["source_id"]): v for p in graph["patterns"] for v in p["vertices"]}
        db.register("vertices", pa.Table.from_pylist(list(unique_vertices.values())))
        db.execute("CREATE TABLE pattern_vertices AS SELECT * FROM vertices")
        edges = [dict(pattern_id=p["id"], a=a, b=b) for p in graph["patterns"] for a, b in p["edges"]]
        db.register("edges", pa.Table.from_pylist(edges))
        db.execute("CREATE TABLE pattern_edges AS SELECT * FROM edges")
    finally:
        db.close()


def _publish(output=DEFAULT, through=5):
    """Build in a sibling staging directory and publish only a complete generation."""
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    protected = [PATTERNS, HIP, PLANETS, HECATE, ROOT / "datasets/galaxy_atlas/galaxies.json"]
    before = {str(p): sha256(p) for p in protected}
    with tempfile.TemporaryDirectory(prefix="sky-layers-", dir=output.parent) as tmp:
        stage = Path(tmp)
        publish_registry(stage)
        if through >= 2:
            patterns(stage)
        objects = []
        if through >= 3:
            objects = exoplanets(stage) + galaxies(stage)
        if through >= 4:
            objects += structure_tracers(stage)
        if through >= 5:
            extra = existing_expansion(stage)
            objects += extra
            data = json.loads((stage / "tracers.json").read_text())
            data["objects"] += extra
            write_json(stage / "tracers.json", data)
        if through >= 3:
            object_database(stage, objects, output)
        for name in ("planets.json", "galaxies.json", "tracers.json"):
            path = stage / name
            if path.exists():
                with path.open("rb") as source, path.with_suffix(".json.gz").open("wb") as target:
                    with gzip.GzipFile(filename="", fileobj=target, mode="wb", mtime=0) as compressed:
                        shutil.copyfileobj(source, compressed)
                path.unlink()
        if before != {str(p): sha256(p) for p in protected}:
            raise RuntimeError("A source catalogue changed while publishing")
        manifest = dict(format="starmaps.sky-layers.v1", completed_stage=through,
                        original_catalogues_sha256=before,
                        files={p.name: sha256(p) for p in stage.iterdir()
                               if (p.name.endswith(".json") or p.name.endswith(".json.gz")) and p.name != "registry.json"})
        write_json(stage / "manifest.json", manifest)
        publish_registry(stage, logical_path=output)
        generations = output.parent / "generations"
        generations.mkdir(exist_ok=True)
        generation = generations / uuid.uuid4().hex
        os.replace(stage, generation)
        link = output.parent / ("." + output.name + "-next")
        if link.is_symlink():
            link.unlink()
        link.symlink_to(generation.relative_to(output.parent), target_is_directory=True)
        if output.exists() and not output.is_symlink():
            # Migration of our earlier derived directory, never a native input.
            os.replace(output, generations / ("initial-" + uuid.uuid4().hex))
        os.replace(link, output)
    return manifest


def publish(output=DEFAULT, through=5):
    output = Path(output).absolute()
    output.parent.mkdir(parents=True, exist_ok=True)
    with (output.parent / ".publication.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return _publish(output, through)

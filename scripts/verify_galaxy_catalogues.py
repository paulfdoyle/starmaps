#!/usr/bin/env python3
"""Independent native SQL inventories, complete numeric comparison and GPU checks."""
import json
import math
from pathlib import Path
import time

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.ipc as ipc
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "datasets/extragalactic-render"
CAPTURES = ROOT / "assets/images/generated/galaxy-catalogues"


def literal(value):
    return "'" + str(value).replace("'", "''") + "'"


def verify_source(db, source):
    parts = source["parts"]
    tables = [ipc.open_file(p["path"]).read_all() for p in parts]
    rendered = pa.concat_tables(tables)
    db.register("rendered", rendered)
    paths = "[" + ",".join(literal(p["source_parquet"]) for p in parts) + "]"
    db.execute("CREATE OR REPLACE VIEW native AS SELECT * FROM read_parquet(" + paths + ", file_row_number=true)")
    kind = source["source"]
    if kind == "ned":
        names = ["ra", "dec", "DistMpc", "DistMpc_unc", None, None, "z", "z_unc", "m_W1"]
        identifier, locator = "objname", "file_row_number"
        galaxy = "n.objtype IN ('G','G_Lens')"
        identity = "n.objname IS NOT NULL AND n.objname NOT IN ('','None')"
        distance = "isfinite(n.DistMpc) AND n.DistMpc>0"
        source_quality = "n.DistMpc_method='zIndependent' OR NOT n.z_qual"
        native_type = "n.objtype"
        native_method = "n.DistMpc_method"
    elif kind == "hecate":
        names = ["RA", "DEC", "D", "E_D", "D_LO68", "D_HI68", None, None, "BT"]
        identifier, locator = "PGC", "file_row_number"
        galaxy, identity = "TRUE", "n.PGC IS NOT NULL AND n.PGC<>''"
        distance = "isfinite(try_cast(n.D AS DOUBLE)) AND try_cast(n.D AS DOUBLE)>0"
        source_quality, native_type, native_method = "TRUE", "'G'", "n.DMETHOD"
    else:
        names = ["RAJ2000", "DEJ2000", "dL", "e_dL", None, None, "zhelio", "e_zhelio", "Bmag"]
        identifier, locator = '"GLADE+"', "recno-1"
        galaxy, identity = "n.Type='G'", 'n."GLADE+" IS NOT NULL'
        distance = "isfinite(n.dL) AND n.dL>0 AND n.f_dL>0"
        source_quality, native_type, native_method = "TRUE", "n.Type", "cast(n.f_dL AS VARCHAR)"

    columns = ["ra_deg", "dec_deg", "distance_mpc", "error_mpc", "lower_mpc",
               "upper_mpc", "redshift", "redshift_error", "magnitude"]
    original = [f'try_cast(n."{name}" AS DOUBLE)' if name else "NULL::DOUBLE" for name in names]
    differences = [f"r.{target} IS DISTINCT FROM {value}" for target, value in zip(columns, original)]
    differences += [f"r.native_id IS DISTINCT FROM cast(n.{identifier} AS VARCHAR)",
                    f"r.native_type IS DISTINCT FROM {native_type}",
                    f"r.native_method IS DISTINCT FROM {native_method}"]
    count = db.execute("SELECT count(*) FROM rendered r JOIN native n ON r.source_row=n." + locator).fetchall()[0][0]
    mismatches = db.execute("SELECT count(*) FROM rendered r JOIN native n ON r.source_row=n." + locator +
                            " WHERE " + " OR ".join(differences)).fetchall()[0][0]
    rows = db.execute("SELECT count(*) FROM native").fetchall()[0][0]
    assert rows == count == len(rendered) == source["records"], (kind, rows, count, len(rendered))
    assert mismatches == 0, (kind, mismatches)
    assert db.execute("SELECT count(DISTINCT source_row) FROM rendered").fetchall()[0][0] == rows
    ra, dec, d, e = original[:4]
    sky = f"isfinite({ra}) AND {ra}>=0 AND {ra}<360 AND isfinite({dec}) AND abs({dec})<=90"
    good = f"({galaxy}) AND ({identity}) AND ({sky}) AND ({distance})"
    query = f"""SELECT count(*) FILTER(WHERE {galaxy}) galaxies,
        count(*) FILTER(WHERE ({galaxy}) AND ({sky})) sky_centres,
        count(*) FILTER(WHERE {good}) distance_centres,
        count(*) FILTER(WHERE ({good}) AND ({source_quality})) source_quality_centres,
        count(*) FILTER(WHERE ({good}) AND isfinite({e}) AND {e}>0 AND {e}/{d}<=0.3) error30_centres
        FROM native n"""
    cursor = db.execute(query)
    result = dict(zip([c[0] for c in cursor.description], cursor.fetchall()[0]))
    result.update(native_rows=rows, render_rows=len(rendered), native_value_mismatches=mismatches,
                  parts=[p["sha256"] for p in parts])
    assert result["galaxies"] == source["galaxy_records"]
    actual = db.execute("SELECT count(*) FROM rendered WHERE kind=0 AND (flags&3)=3 AND (flags&8)=0").fetchall()[0][0]
    assert actual == result["distance_centres"]
    result["distance_map_held"] = result["galaxies"] - result["distance_centres"]
    result["native_distance_quantiles_mpc"] = db.execute(f"SELECT quantile_cont({d},[.5,.9,.99,1.]) FROM native n WHERE {good}").fetchall()[0][0]
    return result


def verify_captures(inventories):
    reports = []
    for path in sorted(CAPTURES.glob("*.json")):
        capture = json.loads(path.read_text())
        audit = capture.get("extragalactic", {})
        if audit.get("representation") != "native_catalogue_centres_gpu":
            continue
        name = audit["catalogue"]
        current = inventories[name]
        if [p["sha256"] for p in audit["source"]["parts"]] != current["parts"]:
            continue  # Older screenshots remain provenance-labelled, but do not validate this generation.
        key = "sky_centres" if audit["sky"] else {0: "distance_centres", 1: "source_quality_centres", 3: "error30_centres"}.get(audit["quality_filter"])
        if audit["kind_filter"] == 0 and not audit["query"] and key:
            assert audit["submitted_native_records"] == current[key], path
        assert audit["source_records_loaded"] == current["native_rows"]
        assert audit["draw_budget"] is None and audit["no_spatial_thinning"]
        assert audit["synthetic_galaxies"] == 0 and not audit["positions_are_comoving"]
        assert audit["clip_shape"] == "rectangle"
        rect = np.array(audit["plot_rect"])
        w, h = rect[2:]
        camera = np.array(audit["camera_rows"])
        target = np.array(audit["target_mpc"])
        pixels = np.array(Image.open(path.with_suffix(".png")).convert("RGB"))
        positions, coloured = 0, 0
        for check in audit["glyph_checks"]:
            world = np.array(check["world"])
            q = camera @ (world if audit["sky"] else world - target)
            if audit["sky"]:
                assert abs(np.linalg.norm(world) - 1) < 1e-12
                factor = max(w, h) / (2 * math.tan(math.radians(audit["fov_deg"]) / 2)) / q[2]
            else:
                assert abs(np.linalg.norm(world) - check["native_distance_mpc"]) < 1e-7
                factor = min(w, h) * 1.32 / (3 * audit["view_scale_mpc"] + q[2])
            xy = np.array([w / 2, h / 2]) + q[:2] * factor
            np.testing.assert_allclose(xy, check["local_xy"], atol=1e-8, rtol=0)
            positions += 1
            if check["inside_rectangle"]:
                x, y = np.round((xy + rect[:2]) * capture["pixels_per_point"]).astype(int)
                tile = pixels[max(0, y - 3):y + 4, max(0, x - 3):x + 4]
                if tile.size and tile.max() > 35:
                    coloured += 1
        inside = sum(c["inside_rectangle"] for c in audit["glyph_checks"])
        assert coloured >= max(0, inside - 2), (path, coloured, inside)
        reports.append({"capture": str(path.relative_to(ROOT)), "source": name,
                        "loaded": audit["source_records_loaded"], "submitted": audit["submitted_native_records"],
                        "reference_projections_checked": positions, "inside_reference_glyphs": inside,
                        "coloured_pixel_neighbourhoods": coloured, "selected": audit["selected"]})
    return reports


def main():
    index = json.loads((WORK / "index.json").read_text())
    with duckdb.connect() as db:
        inventories = {s["source"]: verify_source(db, s) for s in index["collections"]}
    report = {"status": "verified", "verified_unix": time.time(), "index_fingerprint": index["fingerprint"],
              "native_inventories": inventories, "captures": verify_captures(inventories),
              "scope": "All cached native numeric measurements compared exactly, identities/types/methods and row completeness checked. Projection checks use an audit subset; GPU receives all eligible rows. Native radial coordinates are not comoving positions."}
    (WORK / "verification.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({s: {k: v for k, v in r.items() if k != "parts"} for s, r in inventories.items()}, indent=2))


if __name__ == "__main__":
    main()

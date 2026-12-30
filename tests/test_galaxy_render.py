"""Render-cache completeness and fidelity using bounded, real catalogue fixtures."""
import importlib.util
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "datasets/extragalactic-render"
FIXTURES = WORK / "test-fixtures"
spec = importlib.util.spec_from_file_location("galaxy_publisher", ROOT / "scripts/publish_galaxy_catalogues.py")
publisher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publisher)


class GalaxyRenderTests(unittest.TestCase):
    def native(self, source):
        return pq.read_table(FIXTURES / f"{source}.parquet")

    def normalized(self, source):
        native = self.native(source)
        batches = [publisher.normalize(native.slice(i, 1).to_batches()[0], source,
                                       int(native["_fixture_source_row"][i].as_py()))
                   for i in range(len(native))]
        return native, pa.Table.from_batches(batches)

    def assert_native_number(self, original, actual):
        if original in (None, "", "-", "?"):
            self.assertIsNone(actual)
        elif math.isnan(float(original)):
            self.assertTrue(math.isnan(actual))
        else:
            self.assertEqual(float(original), actual)

    def test_all_native_numeric_measurements_ids_units_and_unknowns_survive(self):
        mappings = {
            "ned": ("objname", ["ra", "dec", "DistMpc", "DistMpc_unc", None, None, "z", "z_unc", "m_W1"]),
            "hecate": ("PGC", ["RA", "DEC", "D", "E_D", "D_LO68", "D_HI68", None, None, "BT"]),
            "glade": ("GLADE+", ["RAJ2000", "DEJ2000", "dL", "e_dL", None, None, "zhelio", "e_zhelio", "Bmag"]),
        }
        targets = ["ra_deg", "dec_deg", "distance_mpc", "error_mpc", "lower_mpc",
                   "upper_mpc", "redshift", "redshift_error", "magnitude"]
        for source, (identifier, columns) in mappings.items():
            native, normalized = self.normalized(source)
            self.assertEqual(len(native), len(normalized))
            self.assertEqual([str(v) for v in native[identifier].to_pylist()],
                             normalized["native_id"].to_pylist())
            for target, original in zip(targets, columns):
                self.assertEqual(normalized[target].type, pa.float64())
                self.assertIn(b"display_unit", normalized.schema.field(target).metadata)
                values = native[original].to_pylist() if original else [None] * len(native)
                for value, actual in zip(values, normalized[target].to_pylist()):
                    self.assert_native_number(value, actual)
            for target in ["distance_mpc", "error_mpc", "lower_mpc", "upper_mpc"]:
                self.assertEqual(normalized.schema.field(target).metadata[b"display_unit"], b"Mpc")
            if source == "glade":
                self.assertEqual(normalized["source_row"].to_pylist(),
                                 [i - 1 for i in native["recno"].to_pylist()])
            else:
                self.assertEqual(normalized["source_row"].to_pylist(),
                                 native["_fixture_source_row"].to_pylist())

    def test_all_types_and_bad_or_missing_distances_are_retained_without_thinning(self):
        for source in ["ned", "hecate", "glade"]:
            native, normalized = self.normalized(source)
            self.assertEqual(len(native), len(normalized))
            flags = normalized["flags"].to_pylist()
            distances = normalized["distance_mpc"].to_pylist()
            for i, (flag, distance) in enumerate(zip(flags, distances)):
                good = distance is not None and math.isfinite(distance) and distance > 0
                if source == "glade":
                    good = good and native["f_dL"][i].as_py() not in (None, 0)
                self.assertEqual(bool(flag & publisher.DIST), good)
                # The actual fixtures have supplied sky directions even when distance is unknown.
                self.assertTrue(flag & publisher.SKY)
            self.assertTrue(any(not (flag & publisher.DIST) for flag in flags))
        _, ned = self.normalized("ned")
        self.assertEqual(set(ned["kind"].to_pylist()), {0, 1, 2, 3, 4})
        self.assertTrue(any(f & publisher.UNRESOLVED for f in ned["flags"].to_pylist()))

    def test_source_flags_and_methods_remain_separate_from_distance_validity(self):
        native, normalized = self.normalized("ned")
        for raw, row in zip(native.to_pylist(), normalized.to_pylist()):
            self.assertEqual(bool(row["flags"] & publisher.UNRELIABLE), bool(raw["z_qual"]))
            self.assertEqual(row["native_method"], raw["DistMpc_method"])
            self.assertEqual(row["native_type"], raw["objtype"])
            if raw["DistMpc_method"] == "zIndependent":
                self.assertEqual(row["method"], 1)
        raw, hecate = self.normalized("hecate")
        self.assertEqual(hecate["native_method"].to_pylist(), raw["DMETHOD"].to_pylist())
        self.assertEqual(set(hecate["method"].to_pylist()), {0})
        self.assertTrue(all(f & publisher.QUALITY_UNKNOWN for f in hecate["flags"].to_pylist()))
        raw, glade = self.normalized("glade")
        self.assertEqual(glade["method"].to_pylist(),
                         [{1: 3, 2: 1, 3: 2}.get(v, 0) for v in raw["f_dL"].to_pylist()])

    def test_unknown_numeric_tokens_fail_instead_of_becoming_invented_values(self):
        with self.assertRaisesRegex(ValueError, "Unreviewed numeric"):
            publisher.number(pa.array(["unreviewed token"]))

    def test_incremental_publication_reuses_sealed_parts_and_keeps_previous_index_on_failure(self):
        with tempfile.TemporaryDirectory(dir=WORK, prefix="test-render-") as temporary:
            control = Path(temporary)
            store = control / "store"
            sources = []
            for name in ["ned", "hecate", "glade"]:
                path = FIXTURES / f"{name}.parquet"
                proof = {"path": str(path), "sha256": publisher.file_sha256(path),
                         "rows": pq.read_metadata(path).num_rows, "parquet_bytes": path.stat().st_size}
                sources.append((name, path, proof))
            with patch.object(publisher, "CONTROL", control), patch.object(publisher, "STORE", store), \
                    patch.object(publisher, "ready"), patch.object(publisher, "inputs", return_value=sources[:2]):
                publisher.publish()
                previous = json.loads((control / "index.json").read_text())
                old_part = Path(previous["collections"][0]["parts"][0]["path"])
                old_time = old_part.stat().st_mtime_ns
                publisher.publish()
                self.assertEqual(previous, json.loads((control / "index.json").read_text()))
                self.assertEqual(old_time, old_part.stat().st_mtime_ns)
            with patch.object(publisher, "CONTROL", control), patch.object(publisher, "STORE", store), \
                    patch.object(publisher, "ready"), patch.object(publisher, "inputs", return_value=sources):
                publisher.publish()
                complete = (control / "index.json").read_bytes()
                index = json.loads(complete)
                self.assertNotEqual(index["fingerprint"], previous["fingerprint"])
                self.assertEqual(len(index["collections"]), 3)
                self.assertEqual(old_time, old_part.stat().st_mtime_ns)
                for entry, (_, path, _) in zip(index["collections"], sources):
                    self.assertEqual(entry["records"], pq.read_metadata(path).num_rows)
                # A changed sealed input must never replace a previously verified public index.
                sources[2][2]["parquet_bytes"] += 1
                with self.assertRaisesRegex(ValueError, "size changed"):
                    publisher.publish()
                self.assertEqual(complete, (control / "index.json").read_bytes())


if __name__ == "__main__":
    unittest.main()

"""Read verified catalogues into bounded, source-labelled viewer scenes.

The immutable Arrow caches remain complete. Only approved 3D rows and the
native-band bright sky are retained in memory; the sprite budget applies after
the external radius cut and never truncates the bright sky.
"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
import json
from threading import Event

import numpy as np
from astropy import units as u
from astropy.coordinates import SkyCoord

from starmaps.catalogue_sources import DEFAULT_COLLECTION, load_collection, select_catalogue
from starmaps.hipparcos_download import file_sha256
from starmaps.star_colours import colour_bin, spectral_class, BV_BOUNDARIES


CATALOGUE_CHOICES = (("legacy", "Bright star catalogue"), ("hipparcos-1997", "Hipparcos"), ("gaia-dr4", "Gaia"))
SKY_MAG_LIMIT = 6.5


class SIndex:
    HIP = 0  # Historical name: exact source numeric ID, never a float.
    MAGNITUDE = 1
    RA_DEGREES = 2
    DEC_DEGREES = 3
    PARALLAX_MAS = 4
    RA_MAS_PER_YEAR = 5
    DEC_MAS_PER_YEAR = 6
    DISTANCE_PARSECS = 7
    ABS_MAG = 8
    COLOR_K_R = 9
    COLOR_K_G = 10
    COLOR_K_B = 11
    Dx = 12
    Dy = 13
    Dz = 14
    GLON = 15
    GLAT = 16
    STAR_TYPE = 17
    NUM_EXOs = 18
    NAME = 19
    DESCRIPTION = 20
    CONSTELLATION = 21
    LUM = 22
    RAHRS = 23
    EPOC = 24
    SKY_X = 25
    SKY_Y = 26
    SKY_Z = 27
    HR = 28
    MAGNITUDE_SOURCE = 29
    SOURCE_REFERENCE = 30
    EPOCH_NOTE = 31
    COLOUR_PALETTE = 32
    COLOUR_SOURCE = 33
    SPECTRAL_NOTE = 34


def icrs_to_galactic():
    """Columns are the Galactic directions of the three ICRS basis vectors."""
    return SkyCoord(ra=[0, 90, 0] * u.deg, dec=[0, 0, 90] * u.deg,
                    frame="icrs").galactic.cartesian.xyz.value


@dataclass
class CatalogueScene:
    rows: np.ndarray
    eligible: int
    band: str
    epoch: str
    label: str

    @property
    def capped(self):
        return len(self.rows) < self.eligible


class ImportedCatalogue:
    def __init__(self, source, arrays):
        self.source = source
        self.arrays = arrays
        self.band = "G" if source["default_band"] == "GaiaG" else "V"
        self.epoch = f'J{source["reference_epoch_jyear"]:g} {source["epoch_scale"]}'
        self.label = "Gaia DR4" if source["catalogue"] == "Gaia" else "Hipparcos 1997"
        self.rotation = icrs_to_galactic()
        self._sky_scene = None

    def scene(self, view, radius, max_stars):
        a = self.arrays
        if view == "sky" and self._sky_scene is not None:
            return self._sky_scene
        if view == "sky":
            indices = np.flatnonzero(a["sky"] & np.isfinite(a["mag"]) & (a["mag"] <= SKY_MAG_LIMIT))
        else:
            indices = np.flatnonzero(a["external"] & (a["distance"] <= radius))
        eligible = len(indices)
        if view != "sky" and eligible > max_stars:
            # Radius first, then native apparent magnitude and exact ID for ties.
            order = np.lexsort((a["id"][indices], np.nan_to_num(a["mag"][indices], nan=np.inf)))
            indices = indices[order[:max_stars]]
        rows = np.full((len(indices), SIndex.SPECTRAL_NOTE + 1), np.nan, dtype=object)
        direction = a["direction"][indices]
        world_direction = direction @ self.rotation.T
        world_position = a["position"][indices] @ self.rotation.T
        ra = np.degrees(np.arctan2(direction[:, 1], direction[:, 0])) % 360
        dec = np.degrees(np.arctan2(direction[:, 2], np.hypot(direction[:, 0], direction[:, 1])))
        constellations = SkyCoord(ra=ra * u.deg, dec=dec * u.deg, frame="icrs").get_constellation(short_name=True)
        prefix = "Gaia DR4" if self.band == "G" else "HIP"
        references = [f"{prefix} {int(value)}" for value in a["id"][indices]]
        rows[:, SIndex.HIP] = [int(value) for value in a["id"][indices]]
        rows[:, SIndex.MAGNITUDE] = a["mag"][indices]
        rows[:, SIndex.RA_DEGREES] = ra
        rows[:, SIndex.DEC_DEGREES] = dec
        for column, key in ((SIndex.PARALLAX_MAS, "parallax"), (SIndex.RA_MAS_PER_YEAR, "pmra"),
                            (SIndex.DEC_MAS_PER_YEAR, "pmdec"), (SIndex.DISTANCE_PARSECS, "distance"),
                            (SIndex.ABS_MAG, "absolute")):
            rows[:, column] = a[key][indices]
        rows[:, SIndex.Dx:SIndex.Dz + 1] = world_position
        rows[:, SIndex.SKY_X:SIndex.SKY_Z + 1] = world_direction
        rows[:, SIndex.GLON] = np.degrees(np.arctan2(world_direction[:, 1], world_direction[:, 0])) % 360
        rows[:, SIndex.GLAT] = np.degrees(np.arcsin(np.clip(world_direction[:, 2], -1, 1)))
        rows[:, SIndex.STAR_TYPE] = a['spectral_class'][indices]
        rows[:, SIndex.COLOUR_PALETTE] = a['palette'][indices]
        rows[:, SIndex.COLOUR_SOURCE] = a['colour_source'][indices]
        rows[:, SIndex.SPECTRAL_NOTE] = a['spectral_note'][indices]
        # Planet counts and spectra remain missing; no crossmatch exists here.
        rows[:, SIndex.NAME] = references
        rows[:, SIndex.DESCRIPTION] = ""
        rows[:, SIndex.CONSTELLATION] = constellations
        rows[:, SIndex.RAHRS] = ra / 15
        rows[:, SIndex.EPOC] = self.source["reference_epoch_jyear"]
        rows[:, SIndex.MAGNITUDE_SOURCE] = f'{self.label} native {self.band}'
        rows[:, SIndex.SOURCE_REFERENCE] = references
        rows[:, SIndex.EPOCH_NOTE] = self.epoch
        scene = CatalogueScene(rows, eligible, self.band, self.epoch, self.label)
        if view == "sky":
            self._sky_scene = scene
        return scene


def load_imported_catalogue(name, collection=DEFAULT_COLLECTION, cancelled=None):
    """Verify once, memory-map the cache, and copy only useful numeric columns."""
    try:
        import pyarrow as pa
        import pyarrow.ipc as ipc
    except ImportError as exc:
        raise RuntimeError("Install requirements-catalog.txt to view imported catalogues") from exc
    source = select_catalogue(name, collection)
    if source["kind"] != "arrow-cache" or source["frame"] != "ICRS":
        raise ValueError("Viewer requires an ICRS Arrow cache")
    band = source["default_band"]
    fields = {"id": "source_numeric_id", "mag": source["cache_magnitude_columns"][band],
              "absolute": source["cache_absolute_magnitude_columns"][band], "distance": "distance_pc",
              "sky": "sky_eligible", "external": "external_eligible",
              "parallax": "parallax", "pmra": "pmra", "pmdec": "pmdec",
              "bp": "phot_bp_mean_mag", "rp": "phot_rp_mean_mag"}
    chunks = {key: [] for key in (*fields, "direction", "position")}
    counts = dict(rows=0, sky_eligible_rows=0, external_eligible_rows=0)
    with pa.memory_map(str(Path(source["cache"]) / "stars.arrow"), "r") as stream:
        reader = ipc.open_file(stream)
        meta = reader.schema.metadata or {}
        if (meta.get(b"frame") != b"ICRS" or
                float(meta[b"reference_epoch_jyear"]) != source["reference_epoch_jyear"] or
                meta.get(b"distance_policy", b"").decode() != source["distance_policy"]):
            raise ValueError("Cache coordinate metadata disagrees with catalogue registration")
        for field, unit in ((fields["mag"], "mag"), ("distance_pc", "pc"),
                            ("direction_x", "1"), ("position_x_pc", "pc")):
            if (reader.schema.field(field).metadata or {}).get(b"unit", b"").decode() != unit:
                raise ValueError(f"Unexpected cache unit for {field}")
        for batch_index in range(reader.num_record_batches):
            if cancelled is not None and cancelled.is_set():
                raise RuntimeError("Catalogue load cancelled")
            batch = reader.get_batch(batch_index)

            def column(field, default=np.nan):
                if field not in batch.schema.names:
                    return np.full(batch.num_rows, default)
                return batch.column(batch.schema.get_field_index(field)).to_numpy(zero_copy_only=False)

            values = {key: column(field) for key, field in fields.items()}
            direction = np.column_stack([column(f"direction_{axis}") for axis in "xyz"])
            position = np.column_stack([column(f"position_{axis}_pc") for axis in "xyz"])
            sky, external = values["sky"], values["external"]
            if (not np.all(np.isfinite(direction[sky])) or
                    not np.allclose(np.linalg.norm(direction[sky], axis=1), 1, atol=1e-10, rtol=0) or
                    np.any(external & ~sky) or not np.all(np.isfinite(position[external])) or
                    not np.all(np.isfinite(values["distance"][external]) & (values["distance"][external] > 0))):
                raise ValueError("Invalid eligible directions or positions in cache")
            counts["rows"] += batch.num_rows
            counts["sky_eligible_rows"] += int(np.count_nonzero(sky))
            counts["external_eligible_rows"] += int(np.count_nonzero(external))
            keep = external | (sky & np.isfinite(values["mag"]) & (values["mag"] <= SKY_MAG_LIMIT))
            # Denied distances remain absent even if a future cache carries a raw estimate.
            position[~external] = np.nan
            values["distance"] = np.where(external, values["distance"], np.nan)
            values["absolute"] = np.where(external, values["absolute"], np.nan)
            for key, value in {**values, "direction": direction, "position": position}.items():
                chunks[key].append(value[keep].copy())
    if any(counts[key] != source[key] for key in counts):
        raise ValueError(f"Incomplete cache: {counts}")
    arrays = {key: np.concatenate(parts) for key, parts in chunks.items()}
    count = len(arrays['id'])
    arrays.update(spectral_class=np.full(count, -1), palette=np.full(count, 2),
                  colour_source=np.full(count, 'Colour unavailable; neutral fallback', dtype=object),
                  spectral_note=np.full(count, '', dtype=object))
    if band == 'GaiaG':
        for i, value in enumerate(arrays['bp'].astype(float) - arrays['rp'].astype(float)):
            palette, valid = colour_bin(value)
            if valid:
                arrays['palette'][i] = palette
                arrays['colour_source'][i] = f'Gaia BP-RP {value:.3f}: illustrative colour'
    else:
        # Older immutable caches lack spectra; join the verified native table by
        # exact HIP ID, never by position or by copying the legacy classification.
        manifest = json.loads((Path(source['normalized'])/'manifest.json').read_text())
        native_info = manifest.get('tables', {}).get('source_measurements')
        if native_info:
            import pyarrow.parquet as pq
            native_path = Path(source['normalized'])/native_info['file']
            if file_sha256(native_path) != native_info['sha256']:
                raise ValueError('Hipparcos native colour metadata checksum changed')
            table = pq.read_table(native_path, columns=['HIP', 'SpType', 'B-V'])
            lookup = {int(row['HIP']): row for row in table.to_pylist()}
            for i, source_id in enumerate(arrays['id']):
                row = lookup[int(source_id)]
                kind = spectral_class(row['SpType'])
                if kind >= 0:
                    arrays['palette'][i] = arrays['spectral_class'][i] = kind
                    arrays['spectral_note'][i] = row['SpType']
                    arrays['colour_source'][i] = f'Hipparcos SpType: {row["SpType"]}'
                else:
                    palette, valid = colour_bin(row['B-V'], BV_BOUNDARIES)
                    if valid:
                        arrays['palette'][i] = palette
                        arrays['colour_source'][i] = f'Hipparcos B-V {row["B-V"]:.3f}: illustrative colour'
    return ImportedCatalogue(source, arrays)


class ViewerCatalogues:
    """Load in a worker; publish success atomically and retain the current scene on failure."""
    def __init__(self, legacy_rows, collection=DEFAULT_COLLECTION, max_stars=20000):
        if max_stars < 1:
            raise ValueError("max_stars must be positive")
        self.collection = collection
        self.max_stars = max_stars
        self.available = load_collection(collection)["sources"]
        self.loaded = {"legacy": legacy_rows}
        self.active = "legacy"
        self.pending = None
        self.error = ""
        self.cancelled = Event()
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="catalogue")

    def request(self, name):
        if self.pending is not None or name == self.active:
            return
        self.error = ""
        if name not in self.available:
            self.error = f"{name}: not registered"
        elif name in self.loaded:
            self.active = name
        else:
            self.pending = (name, self.executor.submit(load_imported_catalogue, name, self.collection, self.cancelled))

    def poll(self):
        if self.pending is None or not self.pending[1].done():
            return
        name, future = self.pending
        self.pending = None
        try:
            self.loaded[name] = future.result()
            self.active = name
        except Exception as exc:
            self.error = f"{name}: {exc}"

    def scene_key(self, view, radius):
        return (self.active,) if self.active == "legacy" else (self.active, view, radius if view != "sky" else None)

    def scene(self, view, radius):
        if self.active == "legacy":
            rows = self.loaded["legacy"]
            return CatalogueScene(rows, len(rows), "V", "J2000 assumed", "Bright star catalogue")
        return self.loaded[self.active].scene(view, radius, self.max_stars)

    def close(self):
        self.cancelled.set()
        self.executor.shutdown(wait=False, cancel_futures=True)

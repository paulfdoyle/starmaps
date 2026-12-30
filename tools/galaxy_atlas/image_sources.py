"""Small, reviewed image registry. No scraped/APOD images or bulk image downloads.

Public outreach renditions have their own pointings, bands and footprints. They
are observations for the inspector, not measurements of a galaxy's 3D surface.
"""
from pathlib import Path
import json

CC_BY = "https://creativecommons.org/licenses/by/4.0/"
ESO_POLICY = "https://www.eso.org/public/copyright/"
HUBBLE_POLICY = "https://esahubble.org/copyright/"

REFERENCE_IMAGES = {
    2557: dict(id="heic1502b", title="Andromeda wide field · DSS2", band="Optical B/R composite",
               url="https://cdn.esahubble.org/archives/images/screen/heic1502b.jpg",
               source_page="https://esahubble.org/images/heic1502b/",
               credit="NASA, ESA, Digitized Sky Survey 2 (Acknowledgement: Davide De Martin)",
               policy_url=HUBBLE_POLICY, fov_width_deg=362/60, fov_height_deg=234.12/60,
               coverage="Wide field around M31; image pointing differs slightly from the catalogue centre."),
    17223: dict(id="eso1914a", title="Large Magellanic Cloud · VISTA", band="Near infrared Y/J/Ks composite",
                url="https://cdn.eso.org/images/screen/eso1914a.jpg",
                source_page="https://www.eso.org/public/images/eso1914a/",
                credit="ESO/VMC Survey", policy_url=ESO_POLICY,
                fov_width_deg=461.90/60, fov_height_deg=515.88/60,
                coverage="VISTA survey field; not the entire extended halo of the LMC."),
    3085: dict(id="eso1714a", title="Small Magellanic Cloud · VISTA", band="Near infrared composite",
               url="https://cdn.eso.org/images/screen/eso1714a.jpg",
               source_page="https://www.eso.org/public/images/eso1714a/",
               credit="ESO/VISTA VMC", policy_url=ESO_POLICY,
               fov_width_deg=354.37/60, fov_height_deg=313.48/60,
               coverage="VISTA survey field, including foreground cluster 47 Tucanae; not an isolated galaxy layer."),
}

ADDITIONAL_IMAGES = {
    2557: [dict(id="heic1502a", title="Andromeda resolved stars · Hubble PHAT", band="Optical / near infrared HST composite",
                url="https://cdn.esahubble.org/archives/images/screen/heic1502a.jpg",
                source_page="https://esahubble.org/images/heic1502a/",
                credit="NASA, ESA, J. Dalcanton (University of Washington, USA), B. F. Williams (University of Washington, USA), L. C. Johnson (University of Washington, USA), the PHAT team, and R. Gendler.",
                policy_url=HUBBLE_POLICY, fov_width_deg=None, fov_height_deg=None,
                coverage="Partial disc mosaic: about 40,000 light-years across; not the whole galaxy.")],
    17223: [dict(id="eso1021d", title="LMC annotated optical overview", band="Optical composite · annotated",
                 url="https://cdn.eso.org/images/screen/eso1021d.jpg",
                 source_page="https://www.eso.org/public/images/eso1021d/",
                 credit="Robert Gendler/ESO", policy_url=ESO_POLICY,
                 fov_width_deg=10., fov_height_deg=None,
                 coverage="Annotated overview: labels and field outlines are part of the published image.")],
}


def acquire_observation(spec, data):
    from catalogue import download, now, sha256, storage_guard
    from PIL import Image

    data = Path(data)
    path = data / "images" / f"observation-{spec['id']}.jpg"
    sidecar = path.with_suffix(".json")
    if path.exists() and sidecar.exists():
        saved = json.loads(sidecar.read_text())
        if saved.get("url") == spec["url"] and saved.get("sha256") == sha256(path):
            saved = {**saved, **spec}
            sidecar.write_text(json.dumps(saved,indent=2)+"\n")
            return saved
    storage_guard(data, 4*1024**2)
    download(spec["url"], path, 4*1024**2)
    with Image.open(path) as image:
        image.load()
        if image.format != "JPEG" or not (128 <= min(image.size) and max(image.size) <= 2048):
            raise ValueError("Unexpected outreach image format or dimensions")
        width, height = image.size
    result = {**spec, "path": str(path.relative_to(data)), "sha256": sha256(path),
              "retrieved_at": now(), "license_url": CC_BY, "width": width, "height": height,
              "processing": "Original publisher screensize JPEG; no recolouring or AI changes."}
    sidecar.write_text(json.dumps(result, indent=2)+"\n")
    return result


def reference_request(row):
    spec = REFERENCE_IMAGES.get(int(row["PGC"]))
    if not spec:
        return None
    # This describes the square display crop, not the physical galaxy diameter.
    fields = [spec[k] for k in ("fov_width_deg", "fov_height_deg") if spec[k]]
    # Outreach pointing/orientation differs from catalogue geometry; these
    # photos are never used as calibrated textures for a reconstructed disc.
    return spec["url"], min(fields) if fields else 2*float(row["R1"])*1.4/60


def acquire_reference(row, data):
    from catalogue import inspect_image, now, sha256
    from PIL import Image, ImageOps

    spec = REFERENCE_IMAGES[int(row["PGC"])]
    original = acquire_observation(spec, data)
    path = Path(data) / "images" / f"pgc-{row['PGC']}.jpg"
    sidecar = path.with_suffix(".json")
    if path.exists() and sidecar.exists():
        saved = json.loads(sidecar.read_text())
        if saved.get("url") == spec["url"] and saved.get("original_sha256") == original["sha256"] and saved.get("sha256") == sha256(path):
            return {**saved, "qa": inspect_image(path)}
    with Image.open(Path(data)/original["path"]) as image:
        ImageOps.fit(image.convert("RGB"), (512,512), method=Image.Resampling.LANCZOS).save(path,quality=94)
    result = {"url": spec["url"], "path": str(path.relative_to(data)), "sha256": sha256(path),
              "retrieved_at": now(), "fov_deg": reference_request(row)[1], "layer": spec["id"],
              "credit": spec["credit"], "license_url": CC_BY, "policy_url": spec["policy_url"],
              "processing": "512px centre-square display crop. Full original publisher image retained for inspector.",
              "original_sha256": original["sha256"], "qa": inspect_image(path)}
    sidecar.write_text(json.dumps(result,indent=2)+"\n")
    return result

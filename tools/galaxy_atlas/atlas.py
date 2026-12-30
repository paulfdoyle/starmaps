#!/usr/bin/env python3
"""Standalone galaxy atlas: build a bounded sample, verify it, or serve offline."""

from __future__ import annotations

import argparse
import json
import mimetypes
import sqlite3
import sys
import urllib.parse
import webbrowser
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from catalogue import DEFAULT_DATA, build, inspect_image, read_payload, sha256

WEB = Path(__file__).resolve().parent / "web"


def verify(data):
    data = Path(data).resolve()
    payload = read_payload(data / "galaxies.sqlite3")
    manifest = json.loads((data / "manifest.json").read_text())
    errors = []
    if sha256(data / "galaxies.sqlite3") != manifest["database_sha256"]:
        errors.append("Database hash differs from manifest")
    if manifest.get("json_sha256") and sha256(data / "galaxies.json") != manifest["json_sha256"]:
        errors.append("JSON export hash differs from manifest")
    galaxies = payload["galaxies"]
    verified_images = 0
    verified_observations = 0
    verified_models = 0
    if len(galaxies) != payload["metadata"]["count"] or len({g["pgc"] for g in galaxies}) != len(galaxies):
        errors.append("Galaxy count or identity mismatch")
    for galaxy in galaxies:
        path = (data / galaxy["image_path"]).resolve()
        if not path.is_relative_to((data / "images").resolve()):
            errors.append(f"Invalid image path for PGC {galaxy['pgc']}")
            continue
        try:
            hash_matches = sha256(path) == galaxy["image_sha256"]
            if not hash_matches:
                errors.append(f"Image checksum mismatch: {path.name}")
            inspect_image(path, allow_dark_sky=galaxy.get("survey") in ("dss2","esa-hubble"), check_fill=not bool(galaxy.get("details",{}).get("image_quality",{}).get("preferred")))
            if hash_matches:
                verified_images += 1
        except (OSError, ValueError) as exc:
            errors.append(f"PGC {galaxy['pgc']}: {exc}")
        radius = sum(galaxy[k] ** 2 for k in ("x_mpc", "y_mpc", "z_mpc")) ** 0.5
        if abs(radius - galaxy["distance_mpc"]) > 1e-8:
            errors.append(f"Coordinate/distance mismatch: {galaxy['pgc']}")
        for photo in galaxy.get('details', {}).get('observations', []):
            path = (data/photo['path']).resolve()
            try:
                if not path.is_relative_to((data/'images').resolve()) or sha256(path)!=photo['sha256']:
                    raise ValueError('Observation path or checksum mismatch')
                from PIL import Image
                with Image.open(path) as image:
                    image.load()
                    if image.format!='JPEG' or image.size!=(photo['width'],photo['height']) or max(image.size)>2048:
                        raise ValueError('Observation format or dimensions mismatch')
                if not photo.get('credit') or not photo.get('policy_url') or not photo.get('band'):
                    raise ValueError('Observation attribution/band missing')
                if photo.get('layer') in ('dss2','ls-dr10-grz') and photo['width']==1024:
                    from quality_images import quality
                    quality(path,dss=photo['layer']=='dss2')
                verified_observations += 1
            except (OSError,ValueError) as exc:
                errors.append(f"Observation {photo.get('id')}: {exc}")
        model=galaxy.get('details',{}).get('image_model')
        if model:
            try:
                from image_models import verify_model
                verify_model(galaxy,model,data)
                verified_models+=1
            except (OSError,ValueError,KeyError) as exc:
                errors.append(f"Model {galaxy['pgc']}: {exc}")
    if payload['metadata'].get('image_upgrade',{}).get('complete') and verified_models!=len(galaxies):
        errors.append('Completed image upgrade must have one verified model per galaxy')
    required = {str(pgc): any(g['pgc']==pgc for g in galaxies) for pgc in (2557,3085,17223)}
    if payload['metadata'].get('enrichment') and len(galaxies)>=3 and not all(required.values()):
        errors.append('Required Local Group galaxy missing')
    result = {"ok": not errors, "count": len(galaxies), "images_verified": verified_images,"image_models_verified":verified_models, "observations_verified":verified_observations,"required_local_group_present":required,"errors": errors,
              "distance_range_mpc": [min((g["distance_mpc"] for g in galaxies), default=None), max((g["distance_mpc"] for g in galaxies), default=None)],
              "morphologies": dict(Counter(g["morphology"] for g in galaxies)),
              "distance_methods": dict(Counter(g["distance_method"] for g in galaxies))}
    (data / "verification.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def handler_for(data):
    data = Path(data).resolve()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urllib.parse.urlsplit(self.path)
            route = urllib.parse.unquote(parsed.path)
            if route == '/api/mars-app':
                self.respond(json.dumps(dict(protocol='starmaps.mars-app.v1', repository=str(WEB.parents[2]), quality='sharp-map-gaps-v1')).encode(), 'application/json')
                return
            if route.startswith('/api/mars-stereo/'):
                try:
                    from mars_stereo_assets import request_site
                    query = urllib.parse.parse_qs(parsed.query)
                    payload = request_site(data.parent / 'mars_demo/stereo_corridor', route[len('/api/mars-stereo/'):], retry=query.get('retry') == ['1'], selected=query.get('selected') != ['0'])
                    self.respond(json.dumps(payload).encode(), 'application/json', status=202 if payload.get('loading') else 200)
                except KeyError:
                    self.send_error(404, 'Unknown registered rover stereo station')
                except Exception as exc:
                    self.respond(json.dumps(dict(available=False, error=str(exc))).encode(), 'application/json', status=503)
                return
            if route.startswith("/api/mars-detail/"):
                patch_id = route[len("/api/mars-detail/"):]
                try:
                    from mars_surface_assets import acquire_patch, SurfaceBusy
                    payload = acquire_patch(data.parent / "mars_demo/journeys/surface", patch_id)
                    self.respond(json.dumps(payload).encode(), "application/json")
                except KeyError:
                    self.send_error(404, "Unknown registered Mars detail window")
                except Exception as exc:
                    self.send_response(202 if type(exc).__name__ == "SurfaceBusy" else 200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Retry-After", "2")
                    self.end_headers()
                    self.wfile.write(json.dumps({"error": str(exc), "available": False, "busy": type(exc).__name__ == "SurfaceBusy"}).encode())
                return
            if route == "/api/atlas":
                try:
                    body = json.dumps(read_payload(data / "galaxies.sqlite3"), ensure_ascii=False).encode()
                except (OSError, sqlite3.Error) as exc:
                    self.send_error(503, f"Build the galaxy atlas first: {exc}")
                    return
                self.respond(body, "application/json; charset=utf-8")
                return
            if route in {"/nearby-gaia.json", "/nearby-gaia-manifest.json", "/solar-system.json", "/space-exploration.json", "/spacecraft-models.json", "/scifi-stars.json"}:
                base, relative = data, route[1:]
            elif route.startswith("/mars-demo/"):
                base, relative = data.parent / "mars_demo", route[len("/mars-demo/"):]
                import re
                surface_asset = relative in {"journeys/surface/index.json", "stereo_corridor/index.json", "stereo_corridor/archive-index.json"} or bool(re.fullmatch(r"stereo_corridor/sites/(?:Sol[0-9]{4}(?:_S[0-9]{3}D[0-9]{4})?(?:_Z[0-9]+)?|(?:curiosity|spirit|opportunity)-sol[0-9]{4,5}-s[0-9]{1,4}d[0-9]{1,5})/(?:manifest\.json|height\.f32|coverage\.u8|terrain\.mesh(?:\.gz)?|terrain-render\.mesh(?:\.gz)?|surface\.jpg|ortho\.jpg|sky\.jpg|context\.webp)", relative)) or bool(re.fullmatch(r"journeys/surface/panoramas/[a-z0-9-]+\.jpg", relative)) or bool(re.fullmatch(r"journeys/surface/terrain/(?:perseverance|curiosity|spirit|opportunity)-[0-9]+-[0-9]+/(?:height\.f32|coverage\.u8|ortho\.jpg)", relative))
                if not surface_asset and relative not in {"manifest.json", "height.f32", "ortho.jpg", "ortho-mono.jpg", "rover.json", "rover.mesh", "rover-albedo.png", "rover-rig.json", "rover-rig.mesh", *{"journeys/" + name for name in ("journeys.json", "sky.json", "sky.bin", "stars.json")}, *{"journeys/" + mission + "/" + name for mission in ("perseverance", "curiosity", "spirit", "opportunity") for name in ("height.f32", "orbital.jpg")}, *{"stereo/" + name for name in ("manifest.json", "height.f32", "coverage.u8", "terrain.mesh", "terrain-render.mesh", "surface.jpg", "ortho.jpg", "sky.jpg", "natural-reference.jpg")}}:
                    self.send_error(404)
                    return
            elif route.startswith("/spacecraft-models/"):
                base, relative = data / "spacecraft_models", route[len("/spacecraft-models/"):]
                if Path(relative).suffix != '.smesh':
                    self.send_error(404)
                    return
            elif route.startswith("/spacecraft-images/"):
                base, relative = data / "spacecraft_images", route[len("/spacecraft-images/"):]
                if Path(relative).suffix not in {'.jpg', '.png'}:
                    self.send_error(404)
                    return
            elif route.startswith("/solar-models/"):
                base, relative = data / "solar_models", route[len("/solar-models/"):]
                if Path(relative).suffix != '.smesh':
                    self.send_error(404)
                    return
            elif route.startswith("/solar-assets/"):
                base, relative = data / "solar_assets", route[len("/solar-assets/"):]
                if Path(relative).suffix not in {'.jpg','.png'}:
                    self.send_error(404)
                    return
            elif route.startswith("/images/"):
                base, relative = data / "images", route[len("/images/"):]
                if not relative.endswith(".jpg"):
                    self.send_error(404)
                    return
            elif route.startswith("/models/"):
                base, relative = data / "models", route[len("/models/"):]
                if Path(relative).suffix not in {'.png','.gmesh'}:
                    self.send_error(404)
                    return
            elif route.startswith("/download/"):
                base, relative = data, route[len("/download/"):]
                if relative not in {"galaxies.sqlite3", "galaxies.csv", "galaxies.json", "manifest.json", "verification.json"}:
                    self.send_error(404)
                    return
            else:
                base, relative = WEB, route.lstrip("/") or "index.html"
            target = (base / relative).resolve()
            if not target.is_relative_to(base.resolve()) or not target.is_file():
                self.send_error(404)
                return
            mime = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            self.respond(target.read_bytes(), mime)

        def respond(self, body, mime, status=200):
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'")
            self.end_headers()
            self.wfile.write(body)

    return Handler


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("build", "enrich", "upgrade", "serve", "verify"), nargs="?", default="serve")
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--count", type=int, default=503)
    parser.add_argument("--workers", type=int, default=2, help="Image download concurrency, 1–2; respects survey cooldowns")
    parser.add_argument("--retry-rejected", action="store_true", help="Recheck unchanged requests previously rejected for image coverage")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--owner-pid", type=int, help="Stop a private embedded-app service when its parent app exits")
    parser.add_argument("--open", action="store_true", help="Open the local viewer in your default browser")
    args = parser.parse_args(argv)
    if args.command == "build":
        build(args.data, args.count, args.workers, args.retry_rejected)
        from enrichment import enrich
        enrich(args.data)
        result = verify(args.data)
        print(json.dumps(result, indent=2))
        return 0 if result["ok"] else 1
    if args.command == "enrich":
        from enrichment import enrich
        enrich(args.data)
        result = verify(args.data)
        print(json.dumps(result, indent=2))
        return 0 if result["ok"] else 1
    if args.command == "upgrade":
        from upgrade_atlas import acquire_all, publish
        acquire_all(args.data)
        from curated_images import acquire_all as curated
        curated(args.data)
        publish(args.data)
        result=verify(args.data)
        print(json.dumps(result,indent=2))
        return 0 if result['ok'] else 1
    if args.command == "verify":
        result = verify(args.data)
        print(json.dumps(result, indent=2))
        return 0 if result["ok"] else 1
    if not (args.data / "galaxies.sqlite3").exists():
        parser.error("Sample not built. Run: .venv/bin/python tools/galaxy_atlas/atlas.py build")
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler_for(args.data))
    if args.owner_pid:
        import os
        import threading
        import time

        def watch_owner():
            while os.getppid() == args.owner_pid:
                time.sleep(1)
            server.shutdown()

        threading.Thread(target=watch_owner, name='mars-app-owner', daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    print(f"Galaxy Atlas · {url}\nLocal data only. Ctrl+C stops the viewer.", flush=True)
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

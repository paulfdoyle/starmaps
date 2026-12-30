#!/usr/bin/env python3
"""Install the single native Starmaps app; archive retired launcher bundles."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import plistlib
import os
import signal
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
import zipfile

ROOT = Path(__file__).resolve().parents[1]
APP = Path.home() / "Applications/Starmaps.app"
SUPPORT = Path.home() / "Library/Application Support/Starmaps"
BUNDLE_ID = "local.starmaps.viewer"
LSREGISTER = Path("/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister")
LEGACY_IDS = {"Starmaps.app": BUNDLE_ID, "Starmaps Galaxies.app": "local.starmaps.galaxies",
              "Starmaps Galaxy Atlas.app": "local.starmaps.externalgalaxy.atlas"}


def bundle_id(path):
    return plistlib.loads((path / "Contents/Info.plist").read_bytes())["CFBundleIdentifier"]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def legacy_bundles():
    candidates = [ROOT / "target/release" / name for name in LEGACY_IDS]
    for folder in [Path.home() / "Applications", Path.home() / "Desktop", Path("/Applications")]:
        candidates.extend(folder / name for name in LEGACY_IDS if name != "Starmaps.app")
    existing = []
    for path in candidates:
        if not path.exists():
            continue
        if path.is_symlink() or bundle_id(path) != LEGACY_IDS[path.name]:
            raise RuntimeError(f"Refusing to remove an unrecognized launcher: {path}")
        existing.append(path)
    return existing


def running_app_pids():
    executable = str(APP / 'Contents/MacOS/Starmaps')
    result = subprocess.run(['ps', '-axo', 'pid=,command='], check=True,
                            capture_output=True, text=True)
    pids = []
    for line in result.stdout.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2 and (parts[1] == executable or parts[1].startswith(executable + ' ')):
            pids.append(int(parts[0]))
    return pids


def stop_running_app():
    # Keep the installed bundle intact until its processes have exited. Moving
    # or deleting a live signed bundle invalidates the process's on-disk identity.
    stopped = running_app_pids()
    for pid in stopped:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    deadline = time.monotonic() + 10
    while any(pid in stopped for pid in running_app_pids()):
        if time.monotonic() >= deadline:
            raise RuntimeError('Starmaps did not exit; installed application was left intact')
        time.sleep(0.1)
    return stopped


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-build", action="store_true", help="install the current release executable")
    parser.add_argument("--dry-run", action="store_true", help="show the installation plan without changing files")
    args = parser.parse_args()
    if sys.platform != "darwin":
        parser.error("This installer is for macOS")
    if not args.skip_build and not args.dry_run:
        subprocess.run(["cargo", "build", "--release", "--locked", "--offline", "-p", "starmaps-app",
                        "--bin", "starmaps-app"], cwd=ROOT, check=True)
    source = ROOT / "target/release/starmaps-app"
    if not source.is_file():
        raise RuntimeError("Build the release executable first")
    retired = legacy_bundles()
    if APP.exists() and (APP.is_symlink() or bundle_id(APP) != BUNDLE_ID):
        raise RuntimeError(f"Refusing to replace an unrecognized application: {APP}")
    if args.dry_run:
        print(json.dumps({"application": str(APP), "executable_source": str(source),
                          "retire_launchers": list(map(str, retired)),
                          "archive_folder": str(SUPPORT / "retired-launchers"),
                          "catalogue_data_changes": []}, indent=2))
        return
    APP.parent.mkdir(parents=True, exist_ok=True)
    SUPPORT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    archives = []
    # Archive every obsolete bundle before deleting any. These paths contain
    # launcher code/resources only; catalogue directories are never moved.
    for index, old in enumerate(retired):
        archive = SUPPORT / "retired-launchers" / f"{stamp}-{index}-{old.stem}.zip"
        archive.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zipped:
            for path in sorted(old.rglob("*")):
                if path.is_file():
                    zipped.write(path, old.name + "/" + path.relative_to(old).as_posix())
        with zipfile.ZipFile(archive) as zipped:
            if zipped.testzip() is not None:
                raise RuntimeError(f"Launcher backup verification failed: {archive}")
        archives.append({"removed_launcher": str(old), "archive": str(archive)})
    with tempfile.TemporaryDirectory(prefix=".starmaps-install-", dir=APP.parent) as temp:
        staging = Path(temp) / "Starmaps.app"
        executable = staging / "Contents/MacOS/Starmaps"
        executable.parent.mkdir(parents=True)
        shutil.copy2(source, executable)
        executable.chmod(0o755)
        info = {"CFBundleIdentifier": BUNDLE_ID, "CFBundleName": "Starmaps",
                "CFBundleDisplayName": "Starmaps", "CFBundleExecutable": "Starmaps",
                "CFBundlePackageType": "APPL", "CFBundleShortVersionString": "1.0",
                "CFBundleVersion": datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S"),
                "NSHighResolutionCapable": True, "LSApplicationCategoryType": "public.app-category.education",
                "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True},
                "NSRemovableVolumesUsageDescription": "Starmaps reads the astronomical catalogues and images you keep on STARMAP."}
        (staging / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
        resources = staging / "Contents/Resources"
        resources.mkdir()
        (resources / "build.json").write_text(json.dumps({"repository": str(ROOT),
            "source_executable": str(source), "source_sha256": digest(source),
            "installed_utc": stamp}, indent=2) + "\n")
        subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", str(staging)], check=True)
        subprocess.run(["/usr/bin/codesign", "--verify", "--strict", str(staging)], check=True)
        # Exercise the packaged Mach-O before retiring the working launchers.
        subprocess.run([str(executable), "--help"], stdout=subprocess.DEVNULL, check=True)
        stopped = stop_running_app()
        previous = Path(temp) / "previous"
        if APP.exists():
            APP.rename(previous)
        try:
            staging.rename(APP)
        except BaseException:
            if previous.exists():
                previous.rename(APP)
            raise
    for old in retired:
        if LSREGISTER.exists():
            subprocess.run([str(LSREGISTER), "-u", str(old)], check=False, capture_output=True)
        shutil.rmtree(old)
    if LSREGISTER.exists():
        subprocess.run([str(LSREGISTER), "-f", str(APP)], check=True, capture_output=True)
    previous_receipt = SUPPORT / "installation.json"
    history = json.loads(previous_receipt.read_text()).get("retired_launchers", []) if previous_receipt.exists() else []
    receipt = {"application": str(APP), "bundle_identifier": BUNDLE_ID,
               "source_executable": str(source), "source_sha256": digest(source),
               "installed_executable_sha256": digest(APP / "Contents/MacOS/Starmaps"),
               "retired_launchers": history + archives, "catalogue_data_changes": [], "installed_utc": stamp,
               "stopped_before_bundle_replacement": stopped}
    (SUPPORT / "installation.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()

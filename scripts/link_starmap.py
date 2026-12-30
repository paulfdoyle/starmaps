"""Find the recovery disk by UUID and restore only managed checkout links."""
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile

UUID = 'E3A9A5FF-2540-3D7A-B31D-8CE2DFCB7CAA'
REPO = Path(__file__).resolve().parents[1]


def mounted_volume():
    info = plistlib.loads(subprocess.check_output(['diskutil', 'info', '-plist', UUID]))
    mount = info.get('MountPoint')
    if info.get('VolumeUUID') != UUID or not mount or not Path(mount).is_mount():
        raise SystemExit('Connect the original STARMAP drive before launching')
    return Path(mount)


def managed_link(link, source, volume):
    if not link.is_symlink():
        return not link.exists()
    # Only replace our own previous mount prefix, never arbitrary user links.
    target = link.readlink()
    return (len(target.parts) >= 3 and target.parts[:2] == ('/', 'Volumes')
            and target.parts[3:] == source.relative_to(volume).parts)


def connect(volume):
    root = volume / 'starmaps-data'
    registry = root / 'runtime/catalogue_sources.json'
    original = root / 'data/processed/catalogue_sources.json'
    links = {REPO / 'datasets': root / 'datasets'}
    for folder in ('data/raw', 'data/processed'):
        for source in (root / folder).iterdir():
            if source.name.startswith('.') or source.name == 'updated_merged_star_exo_data.json':
                continue
            links[REPO / folder / source.name] = source
    links[REPO / 'data/processed/catalogue_sources.json'] = registry
    env = REPO / '.venv'
    if env.is_symlink() or not env.exists():
        links[env] = volume / '.rust-build/jpl-env'
    for link, source in links.items():
        if source != registry and (not source.exists() or source.stat().st_dev != volume.stat().st_dev):
            raise SystemExit(f'Missing or misplaced source {source}')
        if not managed_link(link, source, volume):
            raise SystemExit(f'Refusing to overwrite {link}')
    # Keep the original scientific registry and checksums intact.
    content = original.read_text().replace('/Users/paul/src/starmaps/', str(root) + '/')
    if not registry.exists() or registry.read_text() != content:
        with tempfile.NamedTemporaryFile('w', dir=registry.parent, delete=False) as tmp:
            tmp.write(content)
        os.replace(tmp.name, registry)
    for link, source in links.items():
        if link.is_symlink() and link.readlink() == source:
            continue
        with tempfile.TemporaryDirectory(dir=link.parent) as temp:
            new = Path(temp) / 'link'
            new.symlink_to(source)
            new.replace(link)
    return len(links)


if __name__ == '__main__':
    volume = mounted_volume()
    count = connect(volume)
    print(volume if '--print-volume' in sys.argv else f'Checked {count} external links on {volume}')

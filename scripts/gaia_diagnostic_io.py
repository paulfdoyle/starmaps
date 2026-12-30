"""Lightweight atomic I/O helpers for the full-catalogue diagnostic workers."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def save(path, value):
    pending = path.with_suffix(path.suffix+'.part')
    pending.write_text(json.dumps(value, indent=2, allow_nan=False)+'\n')
    pending.replace(path)


def guard(path):
    if shutil.disk_usage(path).free<20*1024**3:
        raise OSError('Stopped diagnostic to preserve 20 GiB working reserve')

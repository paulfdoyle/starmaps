"""Read the pinned HEASARC Bright Star Catalog export without network access."""

import gzip
from pathlib import Path
import re

import pandas as pd


DEFAULT_BSC_REFERENCE = Path(__file__).resolve().parents[2] / 'data/raw/heasarc_bsc5p.tdat.gz'


def read_heasarc_catalog(path):
    text = gzip.decompress(Path(path).read_bytes()).decode('utf-8')
    fields = re.search(r'^line\[1\] = (.+)$', text, re.MULTILINE).group(1).split()
    block = text.split('<DATA>\n', 1)[1].split('<END>', 1)[0]
    rows = [line.split('|')[:-1] for line in block.splitlines() if line.strip()]
    frame = pd.DataFrame(rows, columns=fields)
    for column in ['hr', 'ra', 'dec', 'vmag', 'parallax']:
        frame[column] = pd.to_numeric(frame[column], errors='coerce')
    if frame.hr.isna().any() or not frame.hr.is_unique:
        raise ValueError('Reference catalog must have unique, nonempty HR IDs')
    return frame

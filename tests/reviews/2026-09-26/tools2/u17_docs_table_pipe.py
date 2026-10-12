# U17: gen_doc_md (scripts/codegen.py:495-497) lays each parameter doc into a markdown table cell without escaping |, and six docs carry one (mutter x0=, quantile abs=, threshold value=, dip pmax=, dispersion side=, gain gpow=): docs/tools/mutter.md:37 has six cells in a four-column table, so the row renders broken.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated October 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
U17: gen_doc_md (scripts/codegen.py:495-497) lays each parameter
doc into a markdown table cell without escaping |, and six docs
carry one (mutter x0=, quantile abs=, threshold value=, dip pmax=,
dispersion side=, gain gpow=): docs/tools/mutter.md:37 has six cells
in a four-column table, so the row renders broken. exit 0 when no
generated table row has a stray |, 1 otherwise.
  u17_docs_table_pipe.py --root <worktree>
'''
import argparse
import sys
from pathlib import Path

DEFAULT_ROOT = str(Path(__file__).resolve().parents[4])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=DEFAULT_ROOT)
    root = Path(ap.parse_args().root)
    bad  = []
    for md in sorted((root / 'docs/tools').glob('*.md')):
        in_params = False
        for k, line in enumerate(md.read_text().splitlines(), 1):
            if line.startswith('## '):
                in_params = line.strip() == '## Parameters'
            if in_params and line.startswith('| `'):
                cells = line.count('|') - 1
                if cells != 4:
                    bad.append(f'{md.relative_to(root)}:{k} has {cells} cells: {line[:80]}')
    for b in bad:
        print(b)
    print(f'defect present in {len(bad)} rows' if bad else 'every parameter row has four cells')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())

# !/usr/bin/env python3 U17: gen_doc_md (scripts/codegen.py:495-497) lays each parameter doc into a markdown table cell without escaping |, and six docs carry one (mutter x0=, quantile abs=, threshold value=, dip pmax=, dispersion side=, gain gpow=): docs/tools/mutter.md:37 has six cells in a four-column table, so the row renders broken.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
#
# Copyright 2026 The gabbro authors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.

#!/usr/bin/env python3
## U17: gen_doc_md (scripts/codegen.py:495-497) lays each parameter
## doc into a markdown table cell without escaping |, and six docs
## carry one (mutter x0=, quantile abs=, threshold value=, dip pmax=,
## dispersion side=, gain gpow=): docs/tools/mutter.md:37 has six cells
## in a four-column table, so the row renders broken. exit 0 when no
## generated table row has a stray |, 1 otherwise.
##   u17_docs_table_pipe.py --root <worktree>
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

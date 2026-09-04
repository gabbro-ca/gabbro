#!/usr/bin/env python3
# rename_project: replace the previous name/prefix constants with the ones
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, July 2026.
# Updated September 2026.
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
'''
rename_project: replace the previous name/prefix constants with the ones
currently in meta/project.toml, across every file that was generated
from the previous constants.

usage:
    scripts/rename_project.py --from-name OLD --from-cli-prefix OLD_GB \\
                              --from-c-prefix OLD_GB_ --from-c-library OLD_LIBGB

behavior:
    for each file NOT in the allowlist (the same allowlist that
    check_hardcoded_name.py uses), replace the old constants with the
    values now in meta/project.toml. word-boundary matched. case
    preserved for the primary name (Name, NAME, name).

phase 0 status:
    this is a stub. it prints the plan and exits. the real replacement
    happens once the codegen system exists (Phase 2) and there is
    actually generated text to rewrite.
'''
import argparse
import sys
import tomllib
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent

def load_constants() -> dict:
    with open(repo_root / 'meta' / 'project.toml', 'rb') as f:
        return tomllib.load(f)['project']

def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    p.add_argument('--from-name',       required=True)
    p.add_argument('--from-cli-prefix', required=True)
    p.add_argument('--from-c-prefix',   required=True)
    p.add_argument('--from-c-library',  required=True)
    p.add_argument('--dry-run', action='store_true', default=True,
                   help='(default; only mode supported in phase 0)')
    args = p.parse_args()

    now = load_constants()
    print('current constants (from meta/project.toml):')
    for k, v in now.items():
        print(f'  {k:12s} = {v!r}')
    print()
    print('would replace, project-wide:')
    print(f'  {args.from_name!r:20s} -> {now["name"]!r}')
    print(f'  {args.from_cli_prefix!r:20s} -> {now["cli_prefix"]!r}')
    print(f'  {args.from_c_prefix!r:20s} -> {now["c_prefix"]!r}')
    print(f'  {args.from_c_library!r:20s} -> {now["c_library"]!r}')
    print()
    print('phase 0 stub: no files are edited yet. once the codegen system')
    print('lands, this script will do the substitution and update the ADR.')
    return 0

if __name__ == '__main__':
    sys.exit(main())

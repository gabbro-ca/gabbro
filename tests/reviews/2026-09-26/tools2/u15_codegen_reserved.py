# U15: scripts/codegen.py:100-101 reserves ten verbs; src/cli/main.c: 123-125 dispatches "lineage" and "orphans" as flow verbs before tool lookup (main.c:241-244).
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
'''
U15: scripts/codegen.py:100-101 reserves ten verbs; src/cli/main.c:
123-125 dispatches "lineage" and "orphans" as flow verbs before tool
lookup (main.c:241-244). a tool named lineage or orphans passes
codegen --check and `gb lineage` never reaches it. scratch tools are
added to the worktree and reverted. exit 0 when codegen refuses
both names, 1 otherwise.
  u15_codegen_reserved.py --root <worktree>
'''
import argparse
import subprocess
import sys
from pathlib import Path

from scratch_tree import scratch_tree

DEFAULT_ROOT = str(Path(__file__).resolve().parents[4])
TOML = '''name    = "{name}"
summary = "A scratch tool."
usage   = ["{{gb}}{name} in.rsf out.rsf"]
description = """
A scratch tool.
"""
[[input]]
name   = "in.rsf"
count  = "one"
format = "any"
doc    = "the data"
[[example]]
title  = "runs"
cmd    = "{{gb}}{name}"
expect = "x"
'''


def sh(args, cwd):
    p = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=DEFAULT_ROOT)
    with scratch_tree(Path(ap.parse_args().root).resolve()) as root:
        return probe(root)


def probe(root):
    verbs = (root / 'src/cli/main.c').read_text().split('flow_verbs[]')[1].split('}')[0]
    bad = []
    try:
        for name in ('lineage', 'orphans', 'status'):
            d = root / 'tools' / name
            d.mkdir(exist_ok=True)
            (d / 'tool.toml').write_text(TOML.format(name=name))
            (d / 'main.c').write_text(f'int gb_tool_{name}(int argc, char **argv) {{ (void)argc; (void)argv; return 0; }}\n')
            rc, out = sh([sys.executable, 'scripts/codegen.py', '--check'], root)
            refused = 'cannot name a tool' in out
            is_verb = f'"{name}"' in verbs
            print(f'tool named {name:<8}: launcher verb {is_verb!s:<5} codegen {"refuses" if refused else "ACCEPTS"} the name')
            if is_verb and not refused:
                bad.append(name)
            sh(['git', 'checkout', '--', '.'], root)
            sh(['git', 'clean', '-fdq', 'tools', 'src', 'docs/tools'], root)
    finally:
        sh(['git', 'checkout', '--', '.'], root)
        sh(['git', 'clean', '-fdq', 'tools', 'src', 'docs/tools'], root)
    print('defect present: ' + ', '.join(bad) if bad else 'every launcher verb is reserved')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())

# U16: scripts/codegen.py:80-92 (load_params) checks a param's name, type and doc exist and nothing about the name: a name the cli grammar can never bind (max-lag; gbcli.c:150-156 accepts only [A-Za-z_][A-Za-z0-9_]*) is written into a python wrapper that does not compile (gen_python:597-598) and into the completion; a param declared twice is accepted (gb_param_find returns the first); a default written as a toml number crashes codegen with a traceback (cstr, :259).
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
U16: scripts/codegen.py:80-92 (load_params) checks a param's name,
type and doc exist and nothing about the name: a name the cli
grammar can never bind (max-lag; gbcli.c:150-156 accepts only
[A-Za-z_][A-Za-z0-9_]*) is written into a python wrapper that does
not compile (gen_python:597-598) and into the completion; a param
declared twice is accepted (gb_param_find returns the first); a
default written as a toml number crashes codegen with a traceback
(cstr, :259). scratch edits, reverted. exit 0 when all three are
refused, 1 otherwise.
  u16_codegen_param_names.py --root <worktree>
'''
import argparse
import subprocess
import sys
from pathlib import Path

from scratch_tree import scratch_tree

DEFAULT_ROOT = str(Path(__file__).resolve().parents[4])
TOML = '''name    = "oddname"
summary = "A scratch tool."
usage   = ["{{gb}}oddname in.rsf out.rsf"]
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
cmd    = "{{gb}}oddname"
expect = "x"
{params}
'''


def sh(args, cwd):
    p = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def revert(root):
    sh(['git', 'checkout', '--', '.'], root)
    sh(['git', 'clean', '-fdq', 'tools', 'src', 'docs/tools', 'python', 'completions'], root)


def scratch(root, params):
    d = root / 'tools/oddname'
    d.mkdir(exist_ok=True)
    (d / 'tool.toml').write_text(TOML.format(params=params))
    (d / 'main.c').write_text('int gb_tool_oddname(int argc, char **argv) { (void)argc; (void)argv; return 0; }\n')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=DEFAULT_ROOT)
    with scratch_tree(Path(ap.parse_args().root).resolve()) as root:
        return probe(root)


def probe(root):
    bad = []
    try:
        scratch(root, '[[param]]\nname = "max-lag"\ntype = "int"\ndefault = "1"\ndoc = "a lag"\n')
        rc, out = sh([sys.executable, 'scripts/codegen.py'], root)
        rc2, out2 = sh([sys.executable, '-m', 'py_compile', 'python/gabbro/tools/__init__.py'], root)
        print(f'name max-lag: codegen rc={rc}; wrapper compiles: {rc2 == 0}'
              + ('' if rc2 == 0 else '; ' + out2.strip().splitlines()[-1][:60]))
        if rc == 0 and rc2 != 0:
            bad.append('max-lag')
        revert(root)

        scratch(root, '[[param]]\nname = "n1"\ntype = "int"\ndefault = "1"\ndoc = "one"\n'
                      '[[param]]\nname = "n1"\ntype = "float"\ndefault = "2"\ndoc = "two"\n')
        rc, out = sh([sys.executable, 'scripts/codegen.py', '--check'], root)
        dup = 'twice' in out or 'duplicate' in out
        print(f'n1 declared twice: codegen {"refuses" if dup else "ACCEPTS"} it')
        if not dup:
            bad.append('duplicate')
        revert(root)

        scratch(root, '[[param]]\nname = "n1"\ntype = "int"\ndefault = 5\ndoc = "one"\n')
        rc, out = sh([sys.executable, 'scripts/codegen.py', '--check'], root)
        clean = 'codegen:' in out
        print(f'default = 5 (a toml number): {"a codegen refusal" if clean else "TRACEBACK: " + out.strip().splitlines()[-1][:60]}')
        if not clean:
            bad.append('numeric default')
        revert(root)
    finally:
        revert(root)
    print('defect present: ' + ', '.join(bad) if bad else 'param names and defaults are checked')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())

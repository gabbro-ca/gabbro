# [[input]] name = "in.rsf" count = "one" format = "any" doc = "the data" [[example]] title = "runs" cmd = "{{gb}}{name}" expect = "x" {params}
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
## codegen_scratch: items 6(e), 6(g) and 6(h). adds scratch tools to a
## worktree, runs scripts/codegen.py and scripts/check_docs.py against
## them, records what each gate says, then reverts every change with
## git checkout and git clean. exits 1 when a gate is fooled.
##
##   codegen_scratch.py --root <worktree>
##
## gates probed:
##   1. a tool named status      (in RESERVED)   must be refused
##   2. a tool named lineage     (a launcher verb, not in RESERVED)
##   3. a tool named orphans     (a launcher verb, not in RESERVED)
##   4. a param named max-lag    (the cli grammar can never bind it)
##   5. a param declared twice
##   6. a numeric toml default   (default = 5, not "5")
##   7. doc = "."                 (check_docs coverage)
import argparse
import subprocess
import sys
from pathlib import Path

DEFAULT_ROOT = str(Path(__file__).resolve().parents[4])

TOML = '''# scratch tool for the review; never committed
name    = "{name}"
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
{params}
'''


def sh(args, cwd):
    p = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def add_tool(root, name, params):
    d = root / 'tools' / name
    d.mkdir(exist_ok=True)
    (d / 'tool.toml').write_text(TOML.format(name=name, params=params))
    (d / 'main.c').write_text('int gb_tool_%s(int argc, char **argv) { (void)argc; (void)argv; return 0; }\n' % name)
    return d


def revert(root):
    sh(['git', 'checkout', '--', '.'], root)
    sh(['git', 'clean', '-fdq', 'tools', 'src', 'docs/tools', 'python', 'completions'], root)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=DEFAULT_ROOT)
    root = Path(ap.parse_args().root).resolve()
    fooled = []
    try:
        ## 1 to 3: reserved names, through --check (reads only)
        for name, expect_refused in (('status', True), ('lineage', False), ('orphans', False)):
            add_tool(root, name, '')
            rc, out = sh([sys.executable, 'scripts/codegen.py', '--check'], root)
            refused = 'cannot name a tool' in out
            launcher = (root / 'src/cli/main.c').read_text()
            is_verb  = f'"{name}"' in launcher.split('flow_verbs[]')[1].split('}')[0]
            print(f'tool {name:<8} codegen {"refuses" if refused else "accepts"} the name; '
                  f'launcher dispatches it as a flow verb: {is_verb}')
            if is_verb and not refused:
                fooled.append(f'codegen accepts a tool named {name}, which gb dispatches as a verb before tool lookup')
            revert(root)

        ## 4: a hyphenated param name, through a real generate
        add_tool(root, 'oddname', '[[param]]\nname = "max-lag"\ntype = "int"\ndefault = "1"\ndoc = "a lag"\n')
        rc, out = sh([sys.executable, 'scripts/codegen.py'], root)
        rc2, out2 = sh([sys.executable, '-m', 'py_compile', 'python/gabbro/tools/__init__.py'], root)
        comp = (root / 'completions/gb.bash').read_text()
        print(f'param max-lag: codegen rc={rc}; generated wrapper compiles: {rc2 == 0}; '
              f'completion offers "max-lag=": {"max-lag=" in comp}')
        if rc == 0 and rc2 != 0:
            fooled.append('codegen accepts a param named max-lag and writes a python wrapper that does not compile: ' + out2.strip().splitlines()[-1])
        revert(root)

        ## 5: a param declared twice
        add_tool(root, 'oddname', '[[param]]\nname = "n1"\ntype = "int"\ndefault = "1"\ndoc = "one"\n'
                                  '[[param]]\nname = "n1"\ntype = "float"\ndefault = "2"\ndoc = "two"\n')
        rc, out = sh([sys.executable, 'scripts/codegen.py', '--check'], root)
        dup_refused = 'twice' in out or 'duplicate' in out
        print(f'param declared twice: codegen {"refuses" if dup_refused else "accepts"} it (rc={rc})')
        if not dup_refused:
            fooled.append('codegen accepts a param declared twice with two types; gb_param_find returns the first, the second is dead text in --help')
        revert(root)

        ## 6: a numeric default
        add_tool(root, 'oddname', '[[param]]\nname = "n1"\ntype = "int"\ndefault = 5\ndoc = "one"\n')
        rc, out = sh([sys.executable, 'scripts/codegen.py', '--check'], root)
        clean = 'codegen:' in out
        print(f'numeric toml default: codegen rc={rc}, message is a codegen refusal: {clean}'
              + ('' if clean else f'; last line: {out.strip().splitlines()[-1][:100]}'))
        if not clean:
            fooled.append('a toml default written as a number (default = 5) crashes codegen with a traceback instead of a refusal')
        revert(root)

        ## 7: doc = "." through check_docs
        add_tool(root, 'oddname', '[[param]]\nname = "n1"\ntype = "int"\ndefault = "1"\ndoc = "."\n')
        rc, out = sh([sys.executable, 'scripts/check_docs.py'], root)
        print(f'doc = ".": check_docs rc={rc}: {out.strip().splitlines()[-1][:90]}')
        if rc == 0:
            fooled.append('check_docs counts doc = "." as a documented parameter (first review, sect. 5)')
        revert(root)
    finally:
        revert(root)
        rc, out = sh(['git', 'status', '--porcelain'], root)
        print(f'worktree after revert: {"clean" if not out.strip() else out.strip()}')

    for f in fooled:
        print('FOOLED:', f)
    return 1 if fooled else 0


if __name__ == '__main__':
    sys.exit(main())

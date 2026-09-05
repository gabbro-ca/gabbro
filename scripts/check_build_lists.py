#!/usr/bin/env python3
# check_build_lists: the same sources must be named in both build files.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, August 2026.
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
check_build_lists: the same sources must be named in both build files.

The Makefile and CMakeLists.txt each hold a hand-written copy of the
source lists, and neither is generated from the other. CMake is not
installed on every development machine, so a file added to one list
and not the other is invisible locally and only fails in ci, at the
far end of a push. This makes the drift a local, named failure: it
compares the library sources, the test sources, the cli sources, and
the tool list, including the registry in src/cli/tools.c, and checks
that every named file exists and every file on disk is named.

Phase 2 replaces the tool list copies with tool.toml codegen; until
then this is the fence around editing three places by hand.
'''
import re
import sys
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent

fails = []


def fail(msg):
    fails.append(msg)
    print(f'FAIL {msg}')


def make_var(text, name):
    '''the value of a Makefile variable, with continuations joined.'''
    lines = text.splitlines()
    for i, line in enumerate(lines):
        m = re.match(rf'^{name}\s*=\s*(.*)$', line)
        if m is None:
            continue
        val = m.group(1)
        while val.rstrip().endswith('\\'):
            i  += 1
            val = val.rstrip()[:-1] + ' ' + lines[i]
        return val.split()
    fail(f'Makefile does not define {name}')
    return []


def cmake_call(text, pattern, where):
    '''the arguments of one cmake call, as tokens.'''
    m = re.search(pattern, text, re.DOTALL)
    if m is None:
        fail(f'{where}: expected call not found ({pattern})')
        return []
    return m.group(1).split()


def compare(label, ours, theirs, ours_name, theirs_name):
    if set(ours) == set(theirs):
        return
    only_a = sorted(set(ours)   - set(theirs))
    only_b = sorted(set(theirs) - set(ours))
    fail(f'{label}: {ours_name} and {theirs_name} disagree')
    if only_a:
        print(f'       only in {ours_name}:   {" ".join(only_a)}')
    if only_b:
        print(f'       only in {theirs_name}: {" ".join(only_b)}')


def main():
    mk       = (repo_root / 'Makefile').read_text()
    cm_lib   = (repo_root / 'src/libgb/CMakeLists.txt').read_text()
    cm_tests = (repo_root / 'src/libgb/tests/CMakeLists.txt').read_text()
    cm_cli   = (repo_root / 'src/cli/CMakeLists.txt').read_text()
    registry = (repo_root / 'src/cli/tools.c').read_text()
    ## the tool list is generated into fragments that both build
    ## systems include (scripts/codegen.py). the copies compared below
    ## therefore agree by construction when they are fresh; what this
    ## still catches is a stale regeneration, a hand edit to one copy,
    ## and every non-generated list around them.
    mk_frag  = (repo_root / 'src/cli/tools.mk').read_text()
    cm_frag  = (repo_root / 'src/cli/tools.cmake').read_text()

    ## the library. the makefile carries paths, cmake carries basenames
    ## relative to src/libgb/.
    mk_lib = [Path(p).name for p in make_var(mk, 'LIB_SRC')]
    cm_lib_src = cmake_call(cm_lib, r'add_library\(\$\{GB_LIB\}([^)]*)\)',
                            'src/libgb/CMakeLists.txt')
    compare('library sources', mk_lib, cm_lib_src, 'Makefile', 'cmake')

    ## the unit tests. cmake names the target, the makefile the file.
    mk_tests = [Path(p).stem for p in make_var(mk, 'TEST_SRC')]
    cm_test_names = re.findall(r'gb_add_test\((\w+)', cm_tests)
    compare('test suites', mk_tests, cm_test_names, 'Makefile', 'cmake')

    ## the tool list, in its three hand-written places (Phase 2 makes
    ## this one generated place).
    mk_tools = make_var(mk_frag, 'TOOL_NAMES')
    cm_tools = cmake_call(cm_frag, r'set\(GB_TOOL_NAMES([^)]*)\)',
                          'src/cli/tools.cmake')
    ## only the gb_tools[] array is the registry. a bare { "name" scan
    ## also matches every parameter table above it, which is exactly
    ## the mistake the inline ci check made: it had never run, and
    ## would have failed its first push on its own extraction.
    m = re.search(r'gb_tools\[\]\s*=\s*\{(.*?)\n\};', registry, re.DOTALL)
    if m is None:
        fail('src/cli/tools.c: gb_tools[] not found')
        rg_tools = []
    else:
        rg_tools = re.findall(r'\{\s*"([a-z0-9]+)"', m.group(1))
    compare('tool list', mk_tools, cm_tools, 'Makefile', 'cmake')
    compare('tool list', mk_tools, rg_tools, 'Makefile', 'src/cli/tools.c')

    ## the cli. cmake splits it across the static library and the
    ## launcher executable; the makefile holds one list.
    mk_cli = [Path(p).name for p in make_var(mk, 'CLI_SRC')
              if not p.startswith('$(')]
    mk_cli += ['main.c' for t in mk_tools]      # tools/%/main.c expansion
    cm_cli_src  = [t for t in cmake_call(
                       cm_cli, r'add_library\(gb_cli\s+STATIC([^)]*)\)',
                       'src/cli/CMakeLists.txt')
                   if not t.startswith('${')]
    cm_cli_src += cmake_call(cm_cli, r'add_executable\(gb_launcher([^)]*)\)',
                             'src/cli/CMakeLists.txt')
    cm_cli_src += ['main.c' for t in cm_tools]  # ${GB_TOOL_SRC} expansion
    if sorted(mk_cli) != sorted(cm_cli_src):
        fail('cli sources: Makefile and cmake disagree')
        print(f'       Makefile: {" ".join(sorted(mk_cli))}')
        print(f'       cmake:    {" ".join(sorted(cm_cli_src))}')

    ## every named source exists on disk.
    named = ([f'src/libgb/{f}' for f in mk_lib] +
             [f'src/libgb/tests/{t}.c' for t in mk_tests] +
             [f'tools/{t}/main.c' for t in mk_tools] +
             [f'src/cli/{f}' for f in mk_cli if f != 'main.c'] +
             ['src/cli/main.c'])
    for rel in named:
        if not (repo_root / rel).is_file():
            fail(f'{rel} is named in a build list but does not exist')

    ## and every file on disk is named, so a new file forgotten by both
    ## lists fails here rather than linking into nothing.
    for found in sorted((repo_root / 'src/libgb').glob('*.c')):
        if found.name not in mk_lib:
            fail(f'src/libgb/{found.name} exists but no build list names it')
    for found in sorted((repo_root / 'tools').glob('*/main.c')):
        tool = found.parent.name
        if tool not in mk_tools:
            fail(f'tools/{tool}/main.c exists but the tool lists omit it')

    if fails:
        print(f'\n{len(fails)} build-list problem(s).', file=sys.stderr)
        return 1
    print(f'ok: build lists agree across Makefile, cmake, and the tool '
          f'registry ({len(mk_lib)} lib, {len(mk_tests)} tests, '
          f'{len(mk_tools)} tools).')
    return 0


if __name__ == '__main__':
    sys.exit(main())

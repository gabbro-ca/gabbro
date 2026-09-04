#!/usr/bin/env python3
# probe_m8r_tools: characterize the output layout of the reference `sfin`,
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
probe_m8r_tools: characterize the output layout of the reference `sfin`,
`sfattr`, and `sfdisfil` binaries by running them as a black box and
reading the bytes they produce.

This is the evidence base for the `in` tool's default report, whose
layout PLAN.md sect. 8 measures against `sfin` across the corpus. It is
the tool-output counterpart of `probe_m8r_formatting.sh`, which did the
same job for header numerics.

**No Madagascar source, wiki, or reference manual is consulted.** Only
program output is observed, which is fact-finding rather than copying;
see CLEANROOM.md sect. 2.

usage:
    scripts/probe_m8r_tools.py <scratch-dir> [--bin <dir-of-sf-binaries>]

Everything it writes goes in the scratch directory. Nothing is
committed.
'''
import argparse
import os
import subprocess
import sys
from pathlib import Path

def runner(work: Path, bindir: str):
    env = dict(os.environ)
    if bindir:
        env['PATH'] = bindir + os.pathsep + env['PATH']
    ## a trailing separator matters: the writer concatenates rather than
    ## joins, so a missing one puts binaries beside the directory.
    env['DATAPATH'] = str(work) + os.sep

    def run(cmd, stdin_path=None, timeout=30):
        fin = open(stdin_path, 'rb') if stdin_path else subprocess.DEVNULL
        try:
            p = subprocess.run(cmd, shell=True, stdin=fin, capture_output=True,
                               timeout=timeout, env=env, cwd=work)
            return (p.stdout.decode(errors='replace') or
                    p.stderr.decode(errors='replace'))
        except subprocess.TimeoutExpired:
            ## sfin blocks when it is given neither stdin nor a file.
            return '<<TIMEOUT>>'
        finally:
            if stdin_path:
                fin.close()

    return run

def columns(line: str):
    '''starting column of each whitespace-delimited field, which is how
    the fixed layout was recovered.'''
    out, i, n = [], 0, len(line)
    while i < n:
        if line[i] != ' ':
            beg = i
            while i < n and line[i] != ' ':
                i += 1
            out.append((beg, line[beg:i]))
        else:
            i += 1
    return out

def show(title, text, with_columns=False):
    print(f'--- {title}')
    for line in text.splitlines():
        print('   ', repr(line))
        if with_columns and line.startswith('    n'):
            print('        columns:', columns(line))
    print()

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('scratch', type=Path)
    ap.add_argument('--bin', default='', help='directory holding the sf* binaries')
    args = ap.parse_args()

    work = args.scratch
    work.mkdir(parents=True, exist_ok=True)
    run = runner(work, args.bin)

    if run('sfspike n1=2 > probe_check.rsf') == '<<TIMEOUT>>' or \
            not (work / 'probe_check.rsf').exists():
        print('reference binaries not runnable; nothing to probe.', file=sys.stderr)
        return 77

    ## a header written by hand, so that no tool default can supply a
    ## label or a unit and hide how their absence is reported.
    (work / 'bare.rsf').write_text(
        'n1=4\nn2=3\nesize=4\ndata_format="native_float"\nin="bare.rsf@"\n')
    (work / 'bare.rsf@').write_bytes(b'\x00' * 48)
    (work / 'lblonly.rsf').write_text(
        'n1=4\nn2=3\nlabel1="Time"\nesize=4\n'
        'data_format="native_float"\nin="lblonly.rsf@"\n')
    (work / 'lblonly.rsf@').write_bytes(b'\x00' * 48)

    for name in ('bare.rsf', 'lblonly.rsf'):
        show(f'sfin < {name}', run('sfin', work / name), with_columns=True)

    ## how each data_format is described. note that `form=` changes the
    ## form only; the element type follows `type=`.
    run('sfspike n1=4 n2=3 d1=0.004 o1=0.5 > lab.rsf')
    for form in ('native_float', 'ascii_float', 'xdr_float'):
        run(f'sfdd form={form} < lab.rsf > dd_{form}.rsf')
        show(f'sfin after sfdd form={form}', run('sfin', work / f'dd_{form}.rsf'))

    ## values that are not all equal, so the numeric field widths show.
    run('sfmath n1=6 n2=2 output="x1*1000+x2" > big.rsf')
    run('sfmath n1=4 n2=2 output="x1+I*x2" type=complex > cpx.rsf')

    for name in ('big.rsf', 'cpx.rsf'):
        text = run('sfdisfil', work / name)
        print(f'--- sfdisfil < {name}')
        for line in text.splitlines():
            print('   ', repr(line))
            print('        columns:', columns(line))
        print()

    for name in ('big.rsf', 'cpx.rsf'):
        show(f'sfattr < {name}', run('sfattr', work / name))

    show('sfattr want=rms < big.rsf', run('sfattr want=rms', work / 'big.rsf'))
    return 0

if __name__ == '__main__':
    sys.exit(main())

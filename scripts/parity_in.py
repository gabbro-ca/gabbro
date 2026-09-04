#!/usr/bin/env python3
# parity_in: compare our `in` tool against the reference `sfin` binary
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
parity_in: compare our `in` tool against the reference `sfin` binary
across a corpus of real .rsf files. This is the Phase 1 exit criterion
in PLAN.md sect. 8.

Local-only by policy (PLAN.md sect. 5.5): the corpus is real user data,
the reference binary is not a build dependency, and neither the corpus
nor any captured output is ever committed. Running a binary and reading
its bytes is fact-finding, not copying (CLEANROOM.md sect. 2).

usage:
    scripts/parity_in.py <corpus-dir> --gbin <path> [--sfin <path>]

Reports two levels of agreement:

  text    the two outputs are byte-identical
  fields  the parsed facts agree (shape, esize, type, form, counts,
          labels, units, and axis values to the six significant
          digits the reference prints), which is what "agrees" has
          to mean given that ADR 0006 declines to chase byte identity
          in general and, as amended 2026-09-03, has gbin print every
          digit positionally where the reference prints %g

The criterion is the fields level. Byte identity is reported because
it is interesting, and was 54/54 before the amendment; it is not what
the exit condition asks.
'''
import argparse
import math
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

## where the tools put the binaries of named outputs during this run
GB_DATAPATH_DIR = tempfile.mkdtemp(prefix='gb-datapath-')
os.environ['GB_DATAPATH'] = GB_DATAPATH_DIR

axis_re = re.compile(
    r'n(?P<i>\d)=(?P<n>\S+)\s+'
    r'd(?P=i)=(?P<d>\S+)\s+'
    r'o(?P=i)=(?P<o>\S+)'
    r'(?:\s+label(?P=i)="(?P<label>[^"]*)")?'
    r'(?:\s+unit(?P=i)="(?P<unit>[^"]*)")?')

head_re  = re.compile(r'esize=(?P<esize>\d+)\s+type=(?P<type>\S+)\s+form=(?P<form>\S+)')
in_re    = re.compile(r'^\s+in="(?P<in>.*)"\s*$')
count_re = re.compile(r'^\t(?P<elements>\d+) elements(?: (?P<bytes>\d+) bytes)?')

def parse(text: str) -> dict:
    '''pull the facts out of either tool's report.'''
    out = {'axes': []}
    for line in text.splitlines():
        m = in_re.match(line)
        if m:
            out['in'] = m.group('in')
            continue
        m = head_re.search(line)
        if m and 'type' not in out:
            out.update(esize=int(m.group('esize')), type=m.group('type'),
                       form=m.group('form'))
            continue
        m = count_re.match(line)
        if m:
            out['elements'] = int(m.group('elements'))
            out['bytes']    = int(m.group('bytes')) if m.group('bytes') else None
            continue
        m = axis_re.search(line)
        if m:
            out['axes'].append({
                'n':     m.group('n'),
                'd':     value(m.group('d')),
                'o':     value(m.group('o')),
                'label': m.group('label'),
                'unit':  m.group('unit'),
            })
    return out


class value:
    '''an axis value as either tool printed it, compared as a number
    to six significant digits, the precision the reference shows;
    ours prints every digit. a token that is not a number (the "?"
    both print for an infinity) compares as text.'''
    def __init__(self, tok):
        self.tok = tok
        try:
            self.num = float(tok)
        except ValueError:
            self.num = None

    def __eq__(self, other):
        if not isinstance(other, value):
            return NotImplemented
        if self.num is None or other.num is None:
            return self.tok == other.tok
        if self.num == other.num:
            return True
        if math.isnan(self.num) and math.isnan(other.num):
            return True
        return abs(self.num - other.num) <= 1e-6 * max(abs(self.num), abs(other.num))

    def __repr__(self):
        return self.tok

def substantive(d: dict) -> str:
    '''what is missing from a parse, or '' if it is a real report.

    text that matches none of the patterns above parses to the same
    empty skeleton as any other unmatched text, so two tools that both
    emit garbage compare equal and are counted as agreeing. that is the
    empty-output bug one step out: guarding `empty == empty` does not
    guard `unparseable == unparseable`. an agreement has to have
    something in it to be one.'''
    if 'type'     not in d: return 'no esize/type/form line'
    if 'elements' not in d: return 'no element count'
    if not d['axes']:       return 'no axes'
    return ''

def run(cmd, path, timeout=60):
    '''both tools are run with the corpus directory as the working
    directory. two of the corpus files name their binary relatively,
    and from anywhere else neither tool can resolve them.'''
    with open(path, 'rb') as fin:
        p = subprocess.run(cmd, stdin=fin, capture_output=True, timeout=timeout,
                           cwd=path.parent,
                           env={**os.environ, 'GB_DATAPATH': GB_DATAPATH_DIR})
    return p.stdout.decode(errors='replace')

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('corpus', type=Path)
    ap.add_argument('--gbin', required=True, help='path to our in tool')
    ap.add_argument('--sfin', default='sfin', help='path to the reference tool')
    ap.add_argument('--show', type=int, default=3,
                    help='how many differing files to print in full')
    args = ap.parse_args()

    files = sorted(args.corpus.glob('*.rsf'))
    if not files:
        print(f'no .rsf files in {args.corpus}; nothing to compare',
              file=sys.stderr)
        return 77

    total = text_ok = field_ok = 0
    shown = 0
    for path in files:
        total += 1
        try:
            ours  = run([args.gbin], path)
            theirs = run([args.sfin], path)
        except Exception as e:
            print(f'ERR   {path.name}: {type(e).__name__}: {e}')
            continue

        ## two tools that both produced nothing are not in agreement,
        ## they have both failed. counting that as a match is how an
        ## unresolvable binary once passed this check silently.
        if not ours.strip() or not theirs.strip():
            print(f'EMPTY {path.name}: ours={len(ours)} bytes, '
                  f'theirs={len(theirs)} bytes')
            continue

        a, b = parse(ours), parse(theirs)

        ## and neither is a report that says nothing. see substantive():
        ## unparseable text on both sides compares equal and would be
        ## counted as agreement, which is the empty-output bug one step
        ## out.
        thin_a, thin_b = substantive(a), substantive(b)
        if thin_a or thin_b:
            print(f'THIN  {path.name}: ours={thin_a or "ok"}, '
                  f'theirs={thin_b or "ok"}')
            continue

        same_text = ours == theirs
        text_ok  += same_text

        same_fields = a == b
        field_ok += same_fields

        if not same_fields:
            print(f'FIELD {path.name}')
            for key in sorted(set(a) | set(b)):
                if a.get(key) != b.get(key):
                    print(f'        {key}: ours={a.get(key)!r} theirs={b.get(key)!r}')
        elif not same_text and shown < args.show:
            shown += 1
            print(f'TEXT  {path.name}: fields agree, bytes differ')
            for x, y in zip(ours.splitlines(), theirs.splitlines()):
                if x != y:
                    print(f'        ours   {x!r}')
                    print(f'        theirs {y!r}')

    print()
    print(f'total: {total}  byte-identical: {text_ok}  fields agree: {field_ok}')
    return 0 if field_ok == total else 1

if __name__ == '__main__':
    sys.exit(main())

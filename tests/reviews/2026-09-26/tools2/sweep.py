# !/usr/bin/env python3 sweep: hostile headers, broken pipes, output layouts, and parameter boundaries over the 34 tools of sub-review B2.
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
## sweep: hostile headers, broken pipes, output layouts, and parameter
## boundaries over the 34 tools of sub-review B2. prints one table per
## section; the cell alphabet is
##   .  exit 0 and the output reads back
##   r  refused cleanly: exit nonzero, no output left
##   W  refused after the output existed: exit nonzero, a file left
##   C  crashed (signal)
##   H  hung past the timeout
##   S  silent: exit 0 but no output, or one gbattr refuses
##   -  not applicable
##
##   sweep.py --build <dir> [--section hostile|pipes|layouts|params|all]
##            [--tools a,b,c] [--work <dir>]
import argparse
import tempfile
import json
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

DEFAULT_BUILD = str(Path(__file__).resolve().parents[4] / 'build-make')
DEFAULT_WORK  = str(Path(os.environ.get('GB_REVIEW_WORK') or tempfile.gettempdir()) / 'gb-review-2026-09-26')
TIMEOUT       = 10
SEP           = b'\x0c\x0c\x04'
HDR_MAX       = 1 << 20

TOOLS = ['mask', 'math', 'mutter', 'nmo', 'noise', 'offgather', 'pad',
         'pickdisp', 'pickpanel', 'psd', 'put', 'pwd', 'pwsmooth',
         'quantile', 'raytomo', 'resamp', 'reverse', 'rotate', 'scale',
         'slant', 'smooth', 'sort', 'spike', 'spray', 'stack', 'stretch',
         'taper', 'threshold', 'transp', 'velan', 'wavelet', 'wiggle',
         'window', 'winselect']

GENERATORS = {'spike', 'wavelet'}
PY_TOOLS   = {'pickdisp', 'raytomo', 'wiggle'}

## the smallest valid call of each tool on the canonical input; side
## files are made by side_files() below
BASE_ARGS = {
    'mask':      ['min=0'],
    'math':      ['result=input*2'],
    'mutter':    ['t0=0', 'slope=1'],
    'nmo':       ['v=1'],
    'noise':     ['seed=1'],
    'offgather': ['recs=recs.rsf', 'doff=100'],
    'pad':       ['end1=1'],
    'pickdisp':  ['recs=recs.rsf', 'ref=ref.rsf', 'fmin=1', 'fmax=6',
                  'vmin=500', 'vmax=2000', 'df=1'],
    'pickpanel': [],
    'psd':       [],
    'put':       ['label1=x'],
    'pwd':       ['p=0.5'],
    'pwsmooth':  ['p=0.5', 'rect=2'],
    'quantile':  ['pct=50'],
    'raytomo':   ['pairs=pairs.rsf', 'nx=2', 'ny=1', 'dx=500', 'dy=100',
                  'ox=0', 'oy=-50', 'minrays=1'],
    'resamp':    ['d1=0.5'],
    'reverse':   ['which=1'],
    'rotate':    ['rot1=1'],
    'scale':     ['dscale=2'],
    'slant':     ['p0=0', 'dp=1', 'np=2'],
    'smooth':    ['rect1=2'],
    'sort':      [],
    'spike':     ['n1=8'],
    'spray':     ['axis=2', 'n=2'],
    'stack':     ['axis=2'],
    'stretch':   [],
    'taper':     ['len1=2'],
    'threshold': ['value=0.5'],
    'transp':    ['plane=12'],
    'velan':     ['v0=0.5', 'dv=0.5', 'nv=2', 'rect=1'],
    'wavelet':   ['n1=8', 'd1=1', 'freq=0.1'],
    'wiggle':    [],
    'window':    ['f1=1', 'n1=2'],
    'winselect': ['keep=50'],
}

## the canonical input shape per tool: (n1, n2, n3, extra header keys)
SHAPES = {
    'offgather': (8, 4, 4, ''),
    'pickdisp':  (401, 2, 2, 'd1=0.01\no1=-2\n'),
    'raytomo':   (1, 1, 1, 'd1=1\no1=1\n'),
}
CANON = (8, 4, 2, '')


def header_text(n1, n2, n3, extra='', esize='4', fmt='native_float',
                d1='1', o1='0', in_val=None, history=''):
    keys = [f'n1={n1}', f'd1={d1}', f'o1={o1}', f'n2={n2}', 'd2=1', 'o2=0',
            f'n3={n3}', 'd3=1', 'o3=0']
    text = history + '\n'.join(keys) + '\n' + extra
    if esize is not None:
        text += f'esize={esize}\n'
    if fmt is not None:
        text += f'data_format="{fmt}"\n'
    if in_val is not None:
        text += f'in="{in_val}"\n'
    return text


def floats(n, start=1.0):
    return struct.pack(f'<{n}f', *[start + i for i in range(n)])


def write_split(d, name, text, binary):
    (d / f'{name}@').write_bytes(binary)
    (d / name).write_text(text.replace('__IN__', f'{name}@'))


def packed(text, binary):
    return text.replace('in="__IN__"', 'in="stdin"').encode() + b'\n' + SEP + binary


def run(args, cwd, stdin=None, env=None, timeout=TIMEOUT):
    try:
        p = subprocess.run(args, cwd=cwd, input=stdin, env=env,
                           capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124, b'', b'timeout'
    rc = p.returncode
    if rc < 0:
        rc = 128 - rc
    return rc, p.stdout, p.stderr


def first_line(b):
    s = b.decode('utf-8', 'replace').strip().splitlines()
    return s[0][:90] if s else ''


def consistent(p):
    raw = p.read_bytes()
    at  = raw.find(SEP)
    text = raw[:at] if at >= 0 else raw
    keys = {}
    for line in text.decode('utf-8', 'replace').splitlines():
        if line.startswith('#'):
            continue
        for tok in line.split():
            if '=' in tok:
                k, _, v = tok.partition('=')
                keys[k] = v.strip('"')
    n = 1
    nd = 0
    for i in range(1, 10):
        v = keys.get(f'n{i}')
        if v is None:
            continue
        try:
            vi = int(v)
        except ValueError:
            return False
        if vi < 0:
            return False
        nd = i
        n *= vi
    if nd == 0:
        return False
    fmt   = keys.get('data_format', 'native_float')
    esize = {'native_float': 4, 'native_int': 4, 'native_complex': 8,
             'native_uchar': 1, 'xdr_float': 4}.get(fmt)
    if esize is None:
        return fmt == 'ascii_float'
    if at >= 0:
        have = len(raw) - at - len(SEP)
    else:
        inv = keys.get('in')
        if inv is None:
            return False
        bp = Path(inv) if inv.startswith('/') else p.parent / inv
        if not bp.exists():
            return False
        have = bp.stat().st_size
    return have == n * esize



class Sweep:
    def __init__(self, build, work):
        self.build = Path(build)
        self.gb    = str(self.build / 'gb')
        self.work  = Path(work)
        self.rows  = []
        self.env   = dict(os.environ, PATH=f'{self.build}:{os.environ["PATH"]}')

    def fresh(self, name):
        d = self.work / name
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True)
        (d / 'dp').mkdir()
        return d

    def side_files(self, tool, d):
        env = dict(self.env, GB_DATAPATH=str(d / 'dp'))
        if tool == 'offgather':
            run([self.gb, 'spike', 'n1=2', 'n2=4', 'nsp=4', 'k1=1,1,1,1',
                 'k2=1,2,3,4', 'mag=0,100,200,300', 'pack=y', 'recs.rsf'],
                d, env=env)
        if tool == 'pickdisp':
            run([self.gb, 'spike', 'n1=2', 'n2=2', 'nsp=1', 'k1=1', 'k2=2',
                 'mag=1000', 'pack=y', 'recs.rsf'], d, env=env)
            run([self.gb, 'spike', 'n1=2', 'n2=2', 'nsp=4', 'k1=1,2,1,2',
                 'k2=1,1,2,2', 'mag=1,1000,8,1000', 'pack=y', 'ref.rsf'],
                d, env=env)
        if tool == 'raytomo':
            run([self.gb, 'spike', 'n1=6', 'n2=1', 'nsp=2', 'k1=2,5',
                 'mag=1,1000', 'pack=y', 'pairs.rsf'], d, env=env)

    def canonical(self, tool):
        n1, n2, n3, extra = SHAPES.get(tool, CANON)
        binary = floats(n1 * n2 * n3)
        if tool == 'pickdisp':
            vals = [0.0] * (n1 * n2 * n3)
            vals[300] = 1.0
            binary = struct.pack(f'<{len(vals)}f', *vals)
        if tool == 'raytomo':
            binary = struct.pack('<f', 1000.0)
        text = header_text(n1, n2, n3, extra=extra, in_val='__IN__')
        return text, binary

    def readable(self, d, tool, name='out.rsf'):
        '''the output is consistent: its header parses with at least one
        axis and the binary holds exactly n1*..*n9*esize bytes, packed
        or split. independent of any gabbro reader.'''
        if tool == 'wiggle':
            p = d / 'out.png'
            return p.exists() and p.stat().st_size > 0
        p = d / name
        if not p.exists():
            return False
        return consistent(p)

    def out_state(self, d, tool):
        p = d / ('out.png' if tool == 'wiggle' else 'out.rsf')
        return p.exists(), (p.stat().st_size if p.exists() else -1)



    def classify(self, rc, exists, readable):
        if rc == 124:
            return 'H'
        if rc >= 128:
            return 'C'
        if rc != 0:
            return 'W' if exists else 'r'
        return '.' if readable else 'S'

    def call(self, tool, d, extra_args, stdin=None, positional=None):
        args = [self.gb, tool] + BASE_ARGS[tool] + list(extra_args)
        if positional is not None:
            args.append(positional)
        out = 'out=out.png' if tool == 'wiggle' else 'out=out.rsf'
        args.append(out)
        if tool not in PY_TOOLS:
            args.append('pack=y')
        env = dict(self.env, GB_DATAPATH=str(d / 'dp'))
        rc, so, se = run(args, d, stdin=stdin, env=env)
        exists, size = self.out_state(d, tool)
        rd = self.readable(d, tool) if exists else False
        return rc, first_line(se), exists, size, rd

    ## ---- section 1: hostile headers ------------------------------------
    def hostile_cases(self, tool):
        n1, n2, n3, extra = SHAPES.get(tool, CANON)
        _, canon_bin = self.canonical(tool)
        nel = n1 * n2 * n3
        H = header_text
        big_hist = ('# ' + 'x' * 998 + '\n') * 1047
        cases = [
            ('n1=0',      H(0, n2, n3, extra, in_val='__IN__'), b''),
            ('n2=0',      H(n1, 0, n3, extra, in_val='__IN__'), b''),
            ('n1<0',      H(-n1, n2, n3, extra, in_val='__IN__'), canon_bin),
            ('d1<0',      H(n1, n2, n3, extra, d1='-1', in_val='__IN__'), canon_bin),
            ('d1=0',      H(n1, n2, n3, extra, d1='0', in_val='__IN__'), canon_bin),
            ('o1=nan',    H(n1, n2, n3, extra, o1='nan', in_val='__IN__'), canon_bin),
            ('o1=inf',    H(n1, n2, n3, extra, o1='inf', in_val='__IN__'), canon_bin),
            ('d1=inf',    H(n1, n2, n3, extra, d1='inf', in_val='__IN__'), canon_bin),
            ('es8flt',    H(n1, n2, n3, extra, esize='8', in_val='__IN__'), canon_bin),
            ('es8flt2x',  H(n1, n2, n3, extra, esize='8', in_val='__IN__'), canon_bin + canon_bin),
            ('es4cpx',    H(n1, n2, n3, extra, fmt='native_complex', in_val='__IN__'), canon_bin),
            ('esize=0',   H(n1, n2, n3, extra, esize='0', in_val='__IN__'), canon_bin),
            ('nofmt',     H(n1, n2, n3, extra, fmt=None, in_val='__IN__'), canon_bin),
            ('badfmt',    H(n1, n2, n3, extra, fmt='native_double', in_val='__IN__'), canon_bin),
            ('hdr<max',   H(n1, n2, n3, extra, in_val='__IN__', history=big_hist), canon_bin),
            ('hdr>max',   H(n1, n2, n3, extra, in_val='__IN__', history=big_hist + '# ' + 'y' * 2000 + '\n'), canon_bin),
            ('trunc',     H(n1, n2, n3, extra, in_val='__IN__'), canon_bin[:max(4, len(canon_bin) // 3)]),
            ('emptybin',  H(n1, n2, n3, extra, in_val='__IN__'), b''),
            ('emptyhdr',  '', b''),
            ('inmiss',    H(n1, n2, n3, extra, in_val='nowhere.rsf@'), canon_bin),
            ('n70000^2',  H(70000, 70000, 1, extra, in_val='__IN__'), canon_bin[:100]),
            ('5axis',     H(n1, n2, n3, extra + 'n4=2\nd4=1\no4=0\nn5=2\nd5=1\no5=0\n', in_val='__IN__'), canon_bin * 4),
            ('o2=nan',    H(n1, n2, n3, extra, in_val='__IN__').replace('o2=0', 'o2=nan'), canon_bin),
            ('d2=inf',    H(n1, n2, n3, extra, in_val='__IN__').replace('d2=1', 'd2=inf'), canon_bin),
        ]
        return cases

    def hostile(self, tools):
        cases = None
        table = {}
        for tool in tools:
            if tool in GENERATORS:
                continue
            row = {}
            for name, text, binary in self.hostile_cases(tool):
                for mode in ('file', 'pipe'):
                    d = self.fresh(f'{tool}_{name}_{mode}'.replace('=', '').replace('<', 'lt').replace('>', 'gt').replace('^', 'p'))
                    self.side_files(tool, d)
                    if mode == 'file':
                        if name == 'inmiss':
                            (d / 'h.rsf').write_text(text)
                        else:
                            write_split(d, 'h.rsf', text, binary)
                        res = self.call(tool, d, [], positional='h.rsf')
                    else:
                        if name == 'inmiss':
                            stdin = text.encode()
                        else:
                            stdin = packed(text, binary)
                        res = self.call(tool, d, [], stdin=stdin)
                    rc, err, exists, size, rd = res
                    cell = self.classify(rc, exists, rd)
                    row[(name, mode)] = cell
                    self.rows.append(dict(section='hostile', tool=tool, case=name,
                                          mode=mode, rc=rc, stderr=err, exists=exists,
                                          size=size, readable=rd, cell=cell))
            table[tool] = row
            if cases is None:
                cases = [c[0] for c in self.hostile_cases(tool)]
        self.print_table('hostile headers (file/pipe)', table, cases)

    ## ---- section 2: pipes that break -----------------------------------
    def pipes(self, tools):
        table = {}
        cases = ['head-c100', 'upstream-dies']
        for tool in tools:
            if tool in GENERATORS or tool in PY_TOOLS:
                continue
            row = {}
            d = self.fresh(f'{tool}_pipes')
            self.side_files(tool, d)
            n1, n2, n3, extra = SHAPES.get(tool, CANON)
            ## a big enough input that the tool cannot finish in one read
            text, _ = self.canonical(tool)
            big_n3 = 4000 if tool != 'offgather' else 4
            nel = n1 * n2 * big_n3
            text = header_text(n1, n2, big_n3, extra=extra, in_val='__IN__')
            binary = floats(nel)
            write_split(d, 'big.rsf', text, binary)
            env = dict(self.env, GB_DATAPATH=str(d / 'dp'))
            base = ' '.join([self.gb, tool] + BASE_ARGS[tool])
            ## downstream closes early
            cmd = f'{base} < <(cat big.rsf@ | {self.gb} put n3={big_n3} n2={n2} n1={n1} pack=y 2>/dev/null); true'
            cmd = (f'{self.gb} dd pack=y < big.rsf | {base} | head -c 100 >/dev/null; '
                   f'echo rc=${{PIPESTATUS[1]}}')
            rc, so, se = run(['bash', '-c', cmd], d, env=env, timeout=30)
            rc1 = int(so.decode().strip().split('rc=')[-1]) if b'rc=' in so else -1
            row['head-c100'] = 'ok' if rc1 != 0 else 'S'
            self.rows.append(dict(section='pipes', tool=tool, case='head-c100',
                                  mode='pipe', rc=rc1, stderr=first_line(se),
                                  exists=False, size=-1, readable=False,
                                  cell=row['head-c100']))
            ## upstream dies mid-stream: a packed stream cut at 3000 bytes
            pk = packed(text, binary)[:3000]
            (d / 'cut.bin').write_bytes(pk)
            cmd = f'cat cut.bin | {base} out=out.rsf pack=y; echo rc=$?'
            rc, so, se = run(['bash', '-c', cmd], d, env=env, timeout=30)
            rc2 = int(so.decode().strip().split('rc=')[-1]) if b'rc=' in so else -1
            exists, size = self.out_state(d, tool)
            rd = self.readable(d, tool) if exists else False
            row['upstream-dies'] = self.classify(rc2, exists, rd)
            self.rows.append(dict(section='pipes', tool=tool, case='upstream-dies',
                                  mode='pipe', rc=rc2, stderr=first_line(se),
                                  exists=exists, size=size, readable=rd,
                                  cell=row['upstream-dies']))
            table[tool] = row
        self.print_table('broken pipes', table, cases, width=14)

    ## ---- section 3: layouts --------------------------------------------
    def layouts(self, tools):
        table = {}
        cases = ['packy-file', 'packn-dp', 'packn-nodp', 'packy-stdout',
                 'packn-stdout', 'auto-nodp', 'split-readback', 'exists']
        for tool in tools:
            if tool in PY_TOOLS:
                continue
            row = {}
            d = self.fresh(f'{tool}_layout')
            self.side_files(tool, d)
            text, binary = self.canonical(tool)
            write_split(d, 'h.rsf', text, binary)
            inp = [] if tool in GENERATORS else ['h.rsf']
            base = [self.gb, tool] + BASE_ARGS[tool] + inp
            env_dp   = dict(self.env, GB_DATAPATH=str(d / 'dp'))
            env_nodp = dict(self.env)
            env_nodp.pop('GB_DATAPATH', None)

            def check(name, args, env, outname='out.rsf', stdout_to=None):
                p = d / outname
                if p.exists():
                    p.unlink()
                if stdout_to is None:
                    rc, so, se = run(args, d, env=env)
                else:
                    cmd = ' '.join(args) + f' > {stdout_to}'
                    rc, so, se = run(['bash', '-c', cmd], d, env=env)
                exists = p.exists()
                rd     = consistent(p) if exists else False
                cell = self.classify(rc, exists, rd)
                row[name] = cell
                self.rows.append(dict(section='layouts', tool=tool, case=name,
                                      mode='-', rc=rc, stderr=first_line(se),
                                      exists=exists, size=p.stat().st_size if exists else -1,
                                      readable=rd, cell=cell))
                return rc

            check('packy-file',   base + ['pack=y', 'out=out.rsf'], env_dp)
            check('packn-dp',     base + ['pack=n', 'out=out.rsf'], env_dp)
            check('packn-nodp',   base + ['pack=n', 'out=out.rsf'], env_nodp)
            check('packy-stdout', base + ['pack=y'], env_dp, stdout_to='out.rsf')
            check('packn-stdout', base + ['pack=n'], env_dp, stdout_to='out.rsf')
            check('auto-nodp',    base, env_nodp, stdout_to='out.rsf')
            ## a split output read back by the tool itself
            check('packn-dp', base + ['pack=n', 'out=split.rsf'], env_dp, outname='split.rsf')
            if tool not in GENERATORS:
                base2 = [self.gb, tool] + BASE_ARGS[tool] + ['split.rsf']
                check('split-readback', base2 + ['pack=y', 'out=out.rsf'], env_dp)
            else:
                row['split-readback'] = '-'
            ## the target already exists with content
            (d / 'out.rsf').write_text('n1=99\nin="stdin"\n')
            check('exists', base + ['pack=y', 'out=out.rsf'], env_dp)
            table[tool] = row
        self.print_table('output layouts', table, cases, width=15)

    ## ---- section 4: parameter boundaries --------------------------------
    def params(self, tools):
        values = {
            'int':    ['0', '-1', '2147483647', '9', '1e2', '1.5', '+5', ' 5', 'abc', ''],
            'float':  ['0', '-1', '1e300', '9', 'nan', 'inf', '+5', ' 5', 'abc', ''],
            'string': ['0', '-1', 'abc', '', 'nan'],
            'enum':   ['0', 'abc', '', 'NAN'],
            'bool':   ['yellow', 'nope', 'Y', '1', '0', 'abc', ''],
        }
        cols = ['default', 'dup', 'undeclared'] + [f'v{i}' for i in range(10)]
        table = {}
        for tool in tools:
            d = self.fresh(f'{tool}_params')
            self.side_files(tool, d)
            text, binary = self.canonical(tool)
            write_split(d, 'h.rsf', text, binary)
            inp = None if tool in GENERATORS else 'h.rsf'
            env = dict(self.env, GB_DATAPATH=str(d / 'dp'))
            rc, so, _ = run([self.gb, tool, '--describe'], d, env=env)
            desc = json.loads(so)
            agg = {c: '.' for c in cols}
            worst = {'.': 0, '-': 0, 'r': 1, 'S': 2, 'W': 3, 'H': 4, 'C': 5}

            def note(col, cell, pname, val, rc, err, exists):
                if worst[cell] > worst[agg[col]]:
                    agg[col] = cell
                if cell in ('W', 'C', 'H', 'S'):
                    self.rows.append(dict(section='params', tool=tool,
                                          case=f'{pname}={val!r}', mode=col,
                                          rc=rc, stderr=err, exists=exists,
                                          size=-1, readable=False, cell=cell))

            def one(col, pname, val, extra):
                for p in (d / 'out.rsf', d / 'out.png'):
                    if p.exists():
                        p.unlink()
                rc, err, exists, size, rd = self.call(tool, d, extra, positional=inp)
                cell = self.classify(rc, exists, rd)
                note(col, cell, pname, val, rc, err, exists)

            for p in desc['params']:
                pname, ptype, pdef = p['name'], p['type'], p['default']
                if pname in ('device',):
                    continue
                base_has = any(a.split('=')[0] == pname for a in BASE_ARGS[tool])
                if pdef is not None and pdef not in ('none', 'off') and ' ' not in pdef and not base_has:
                    one('default', pname, pdef, [f'{pname}={pdef}'])
                for i, v in enumerate(values.get(ptype, values['string'])):
                    if tool in PY_TOOLS and i % 2 == 1:
                        continue
                    if base_has:
                        extra = [f'{pname}={v}']    # the last binding wins
                    else:
                        extra = [f'{pname}={v}']
                    one(f'v{i}', pname, v, extra)
            one('dup', 'dup', 'x', [BASE_ARGS[tool][0]] if BASE_ARGS[tool] else ['n1=8'])
            one('undeclared', 'nosuch', '1', ['nosuchparam=1'])
            table[tool] = agg
        self.print_table('parameter boundaries (worst cell per column)', table, cols, width=10)

    def print_table(self, title, table, cases, width=8):
        print(f'\n== {title}')
        head = f'{"tool":<10}'
        for c in cases:
            if isinstance(c, tuple):
                c = c[0]
            head += f'{c[:width]:>{width + 1}}'
        print(head)
        for tool, row in table.items():
            line = f'{tool:<10}'
            for c in cases:
                if ('hostile' in title):
                    cell = row.get((c, 'file'), '-') + row.get((c, 'pipe'), '-')
                else:
                    cell = row.get(c, '-')
                line += f'{cell:>{width + 1}}'
            print(line)

    def dump(self, path):
        with open(path, 'w') as fp:
            for r in self.rows:
                fp.write(json.dumps(r) + '\n')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build',   default=DEFAULT_BUILD)
    ap.add_argument('--work',    default=DEFAULT_WORK)
    ap.add_argument('--section', default='all')
    ap.add_argument('--tools',   default=None)
    args  = ap.parse_args()
    tools = args.tools.split(',') if args.tools else TOOLS
    sw    = Sweep(Path(args.build).resolve(), Path(args.work).resolve())
    if args.section in ('hostile', 'all'):
        sw.hostile(tools)
    if args.section in ('pipes', 'all'):
        sw.pipes(tools)
    if args.section in ('layouts', 'all'):
        sw.layouts(tools)
    if args.section in ('params', 'all'):
        sw.params(tools)
    sw.dump(Path(args.work).resolve() / 'rows.jsonl')
    bad = [r for r in sw.rows if r['cell'] in ('C', 'H', 'S', 'W')]
    print(f'\n{len(sw.rows)} runs, {len(bad)} with a C, H, S or W cell; '
          f'rows in {Path(args.work) / "rows.jsonl"}')
    return 0


if __name__ == '__main__':
    sys.exit(main())

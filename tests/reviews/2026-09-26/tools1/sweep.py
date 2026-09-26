# the hostile-input sweep over the 33 core tools of sub-review B1: hostile headers as a file and through a pipe, early-closing pipes, the pack= layouts, and every declared parameter at its boundaries.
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
'''
the hostile-input sweep over the 33 core tools of sub-review B1:
hostile headers as a file and through a pipe, early-closing pipes,
the pack= layouts, and every declared parameter at its boundaries.

    python3 sweep.py --build <build dir>

prints one table per item with one character per cell and writes
the full record to <work>/sweep.json. every invocation runs under a
10 s timeout so a hang is a cell, not a stuck review.

cell legend (hostile headers, early pipes):
    o  refused cleanly: nonzero exit, stderr, no output left
    p  accepted: exit 0 and the output reads back
    z  accepted: exit 0 and the output declares zero elements
    S  silent: exit 0 but the output is missing or unreadable
    W  refused after writing: nonzero exit with an output file left
    C  crashed: killed by a signal
    H  hung: 10 s timeout
    -  not applicable
'''
import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import tomllib
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import rsfw                                                   # noqa: E402

TIMEOUT = 10
HDR_MAX = 1 << 20

TOOLS = ['add', 'agc', 'attr', 'bandpass', 'beamsteer', 'cat', 'clip',
         'convert', 'convolve', 'correlate', 'cp', 'cut', 'dd', 'deburst',
         'deco', 'detrend', 'dip', 'disfil', 'dispersion', 'dix',
         'envelope', 'eventmask', 'fft1', 'fft3', 'filter', 'gain',
         'graph', 'grey', 'headermath', 'histogram', 'in', 'inmo',
         'interleave']

## the canonical invocation of each tool on a 20 by 6 float ramp with
## d1=0.004: the parameters that make it run, and what extra inputs it
## takes. 'kind' says what the product is: rsf on stdout, a report on
## stdout, or a file named by the argument list.
CANON = {
    'add':        dict(args=[],                          kind='rsf'),
    'agc':        dict(args=['rect1=3'],                 kind='rsf'),
    'attr':       dict(args=[],                          kind='report'),
    'bandpass':   dict(args=['fhi=60'],                  kind='rsf'),
    'beamsteer':  dict(args=['recs=@recs', 'pmax=0.001', 'np=3'], kind='rsf'),
    'cat':        dict(args=['axis=2'],                  kind='rsf'),
    'clip':       dict(args=['clip=0.5'],                kind='rsf'),
    'convert':    dict(args=['from=rsf', 'to=su'],       kind='file', ext='.su'),
    'convolve':   dict(args=[], extra=['@flt'],          kind='rsf'),
    'correlate':  dict(args=['maxlag=2'], extra=['@flt'], kind='rsf'),
    'cp':         dict(args=[],                          kind='rsf'),
    'cut':        dict(args=['f1=0', 'n1=3'],            kind='rsf'),
    'dd':         dict(args=['type=int'],                kind='rsf'),
    'deburst':    dict(args=['domain=time', 'thresh=0.5'], kind='rsf'),
    'deco':       dict(args=['nf=2'],                    kind='rsf'),
    'detrend':    dict(args=['knot=0.02', 'smooth=0'],   kind='rsf'),
    'dip':        dict(args=[],                          kind='rsf'),
    'disfil':     dict(args=[],                          kind='report'),
    'dispersion': dict(args=['vmin=1', 'vmax=2', 'nv=2'], kind='rsf'),
    'dix':        dict(args=[],                          kind='rsf'),
    'envelope':   dict(args=[],                          kind='rsf'),
    'eventmask':  dict(args=['len=0', 'pct=25', 'ramp=0'], kind='rsf'),
    'fft1':       dict(args=[],                          kind='rsf'),
    'fft3':       dict(args=[],                          kind='rsf', fmt='native_complex'),
    'filter':     dict(args=['f=0,60', 'a=0,1'],         kind='rsf'),
    'gain':       dict(args=['tpow=1'],                  kind='rsf'),
    'graph':      dict(args=[],                          kind='file', ext='.png', outkey='out='),
    'grey':       dict(args=[],                          kind='file', ext='.png', outkey='out='),
    'headermath': dict(args=['expr=N+1'],                kind='rsf'),
    'histogram':  dict(args=['n1=4'],                    kind='rsf'),
    'in':         dict(args=[],                          kind='report'),
    'inmo':       dict(args=['v=1'],                     kind='rsf'),
    'interleave': dict(args=['axis=2'], extra=['@twin'], kind='rsf'),
}

SHAPE = (20, 6)


def make_data(shape, fmt):
    v = rsfw.float_ramp(shape)
    if fmt == 'native_complex':
        c = np.zeros(v.size, dtype='<c8')
        c.real = v
        c.imag = 0.1 * v
        return c.tobytes()
    return v.tobytes()


## every hostile header case: name -> (keys, binary, hist). a case is
## rendered both as a split file and as a packed stream.
def hostile_cases(fmt='native_float'):
    esz   = 8 if fmt == 'native_complex' else 4
    good  = make_data(SHAPE, fmt)
    keys  = lambda **kw: rsfw.base_keys(SHAPE, fmt, esz, **kw)          # noqa: E731
    cases = {}
    cases['base']         = (keys(), good, b'')
    cases['n1_zero']      = (rsfw.base_keys((0, 6), fmt, esz), b'', b'')
    cases['n2_zero']      = (rsfw.base_keys((20, 0), fmt, esz), b'', b'')
    cases['n1_neg']       = (rsfw.base_keys((-20, 6), fmt, esz), good, b'')
    cases['d1_neg']       = (keys(d=[-0.004, 1]), good, b'')
    cases['d1_zero']      = (keys(d=[0, 1]), good, b'')
    cases['o1_nan']       = (keys(o=['nan', 0]), good, b'')
    cases['o1_inf']       = (keys(o=['inf', 0]), good, b'')
    cases['d1_inf']       = (keys(d=['inf', 1]), good, b'')
    if fmt == 'native_float':
        cases['esize8_float'] = (rsfw.base_keys(SHAPE, 'native_float', 8), good, b'')
        cases['esize4_cplx']  = (rsfw.base_keys(SHAPE, 'native_complex', 4),
                                 make_data(SHAPE, 'native_complex'), b'')
    else:
        cases['esize4_cplx']  = (rsfw.base_keys(SHAPE, 'native_complex', 4), good, b'')
        cases['esize8_float'] = (rsfw.base_keys(SHAPE, 'native_float', 8),
                                 make_data(SHAPE, 'native_float'), b'')
    cases['esize0']       = (rsfw.base_keys(SHAPE, fmt, 0), good, b'')
    cases['no_format']    = ([k for k in keys() if k[0] != 'data_format'], good, b'')
    cases['bad_format']   = (rsfw.base_keys(SHAPE, 'native_double', esz), good, b'')
    ## the header cap: prose so the whole header (file form) or the
    ## header plus blank line and separator (packed form) lands one
    ## byte under GB_HDR_MAX, and one byte over; rendered per form
    cases['hdr_1mb_under'] = ('hdrcap', keys(), good, HDR_MAX - 1)
    cases['hdr_1mb_over']  = ('hdrcap', keys(), good, HDR_MAX + 1)
    cases['trunc_bin']    = (keys(), good[:300], b'')
    cases['empty_bin']    = (keys(), b'', b'')
    cases['empty_hdr']    = None
    cases['missing_in']   = 'missing'
    cases['overflow32']   = (rsfw.base_keys((70000, 70000), fmt, esz), good, b'')
    cases['five_axis']    = (rsfw.base_keys((20, 6, 2, 2, 2), fmt, esz),
                             make_data((20, 6, 2, 2, 2), fmt), b'')
    return cases


def render_case(work, name, case, fmt):
    '''write the split and packed forms; returns (file_path, pipe_bytes).'''
    d = work / 'cases' / fmt
    d.mkdir(parents=True, exist_ok=True)
    fpath = d / f'{name}.rsf'
    if case is None:
        fpath.write_bytes(b'')
        return str(fpath), b''
    if case == 'missing':
        keys = rsfw.base_keys(SHAPE, fmt, 8 if fmt == 'native_complex' else 4)
        fpath.write_bytes(rsfw.header_text(keys + [('in', '"nowhere.rsf@"')]))
        return str(fpath), rsfw.header_text(keys + [('in', '"nowhere.rsf@"')])
    if case[0] == 'hdrcap':
        _, keys, data, total = case
        line = b'# ' + b'h' * 77 + b'\n'

        def prose(need):
            head = line * (need // len(line))
            rest = need % len(line)
            if rest < 3:
                head = head[:-len(line)]
                rest += len(line)
            return head + b'# ' + b'h' * (rest - 3) + b'\n'

        binname  = fpath.name + '@'
        tail_f   = len(rsfw.header_text(keys + [('in', f'"{binname}"')]))
        hist_f   = prose(total - tail_f)
        rsfw.write_split(str(fpath), keys, data, hist_f)
        assert os.path.getsize(fpath) == total, (os.path.getsize(fpath), total)
        tail_p   = len(rsfw.header_text(keys + [('in', '"stdin"')])) + 1 + len(rsfw.SEP)
        hist_p   = prose(total - tail_p)
        pipe     = rsfw.packed_bytes(keys, data, hist_p)
        assert len(pipe) - len(data) == total
        return str(fpath), pipe
    keys, data, hist = case
    rsfw.write_split(str(fpath), keys, data, hist)
    return str(fpath), rsfw.packed_bytes(keys, data, hist)


class Runner:
    def __init__(self, build, work):
        self.build = Path(build)
        self.work  = Path(work)
        self.dp    = self.work / 'datapath'
        self.dp.mkdir(parents=True, exist_ok=True)
        self.env   = dict(os.environ, GB_DATAPATH=str(self.dp))
        self.env.pop('OMP_NUM_THREADS', None)

    def gb(self, tool):
        return str(self.build / f'gb{tool}')

    def run(self, argv, stdin_bytes=None, stdout_path=None, env=None, cwd=None):
        '''one invocation under the timeout; returns a dict.'''
        env = env or self.env
        out = open(stdout_path, 'wb') if stdout_path else subprocess.PIPE
        try:
            p = subprocess.run(argv, input=stdin_bytes if stdin_bytes is not None else b'',
                               stdout=out, stderr=subprocess.PIPE, env=env,
                               cwd=cwd, timeout=TIMEOUT)
            rc, err, so = p.returncode, p.stderr, (p.stdout if not stdout_path else b'')
        except subprocess.TimeoutExpired as ex:
            rc, err, so = 'H', ex.stderr or b'', b''
        finally:
            if stdout_path:
                out.close()
        first = err.decode('utf-8', 'replace').splitlines()
        return dict(rc=rc, stderr=first[0] if first else '', nerr=len(first), stdout=so)

    def readback(self, path):
        '''gbin on an output: (rc, elements or -1).'''
        r = self.run([self.gb('in'), path])
        if r['rc'] != 0:
            return r['rc'], -1, r['stderr']
        n = -1
        for line in r['stdout'].decode('utf-8', 'replace').splitlines():
            if 'elements' in line:
                n = int(line.split()[0])
        return 0, n, ''


def classify(r, product, kind, runner):
    '''one cell from an invocation result and its product path.'''
    rc = r['rc']
    if rc == 'H':
        return 'H'
    if isinstance(rc, int) and rc < 0:
        return 'C'
    if isinstance(rc, int) and rc >= 128:
        return 'C'
    exists = product is not None and os.path.exists(product)
    size   = os.path.getsize(product) if exists else -1
    if rc != 0:
        if kind == 'report':
            return 'o'
        return 'W' if exists else 'o'
    ## exit 0: the product must be there and read back
    if kind == 'report':
        return 'p' if r['stdout'].strip() else 'z'
    if not exists or size == 0:
        return 'S'
    if kind == 'file':
        return 'p'
    irc, n, _ = runner.readback(product)
    if irc != 0:
        return 'S'
    return 'z' if n == 0 else 'p'


def tool_argv(runner, tool, inputs, product, args, universal=('pack=y',)):
    '''compose argv: inputs are paths or '-'; product is where the
    result goes; args is the full parameter list; returns (argv,
    stdout_path).'''
    c    = CANON[tool]
    argv = [runner.gb(tool)] + list(args) + list(universal)
    if c['kind'] == 'rsf':
        return argv + list(inputs) + ['-o', product], None
    if c['kind'] == 'report':
        return argv + list(inputs), None
    if c.get('outkey'):
        return argv + [c['outkey'] + product] + list(inputs), None
    return argv + list(inputs) + [product], None


def subst(args, sub):
    '''replace a value written @name by the side file it names.'''
    return [a.split('=')[0] + '=' + sub['@' + a.split('=@')[1]] if '=@' in a else a
            for a in args]


def make_side(work):
    '''the side inputs every item shares: a 3-tap filter on the base
    grid, a twin of the base, and receiver coordinates for beamsteer.'''
    side = work / 'side'
    side.mkdir(exist_ok=True)
    flt  = rsfw.write_split(str(side / 'flt.rsf'), rsfw.base_keys((3,), d=[0.004]),
                            np.array([0.5, 1.0, 0.25], '<f4').tobytes())
    twin = rsfw.write_split(str(side / 'twin.rsf'), rsfw.base_keys(SHAPE),
                            make_data(SHAPE, 'native_float'))
    recs = rsfw.write_split(str(side / 'recs.rsf'), rsfw.base_keys((2, 6), d=[1, 1]),
                            (np.arange(12, dtype='<f4') * 10).tobytes())
    return {'@flt': flt, '@twin': twin, '@recs': recs}


def item1_hostile(runner, results):
    '''hostile headers, each as a file and through a pipe.'''
    work  = runner.work
    table = {}
    fixtures = {}
    for fmt in ('native_float', 'native_complex'):
        cases = hostile_cases(fmt)
        fixtures[fmt] = {n: render_case(work, n, c, fmt) for n, c in cases.items()}
    sub = make_side(work)
    case_names = list(hostile_cases('native_float').keys())

    for tool in TOOLS:
        c     = CANON[tool]
        fmt   = c.get('fmt', 'native_float')
        extra = [sub[x] for x in c.get('extra', [])]
        args  = subst(c['args'], sub)
        table[tool] = {}
        for name in case_names:
            fpath, pipe = fixtures[fmt][name]
            for mode in ('file', 'pipe'):
                outdir = work / 'out' / tool / mode
                outdir.mkdir(parents=True, exist_ok=True)
                product = str(outdir / (name + c.get('ext', '.rsf')))
                if os.path.exists(product):
                    os.remove(product)
                if mode == 'file':
                    argv, so = tool_argv(runner, tool, [fpath] + extra, product, args)
                    r = runner.run(argv, b'', so)
                else:
                    if tool == 'convert':
                        table[tool][(name, mode)] = '-'
                        continue
                    argv, so = tool_argv(runner, tool, ['-'] + extra, product, args)
                    r = runner.run(argv, pipe, so)
                cell = classify(r, product, c['kind'], runner)
                table[tool][(name, mode)] = cell
                results.append(dict(item='hostile', tool=tool, case=name, mode=mode,
                                    cell=cell, rc=r['rc'], stderr=r['stderr'],
                                    nerr=r['nerr'], product=product,
                                    left=os.path.exists(product)))
    return table, case_names


def item2_early_pipes(runner, results):
    '''a consumer that closes early, and a producer that dies early.'''
    work = runner.work
    big  = work / 'side' / 'big.rsf'
    keys = rsfw.base_keys((1000, 60))
    data = make_data((1000, 60), 'native_float')
    rsfw.write_packed(str(big), keys, data)
    bigc = work / 'side' / 'bigc.rsf'
    rsfw.write_packed(str(bigc), rsfw.base_keys((1000, 60), 'native_complex', 8),
                      make_data((1000, 60), 'native_complex'))
    side = work / 'side'
    side.mkdir(exist_ok=True)
    flt  = str(side / 'flt1000.rsf')
    rsfw.write_split(flt, rsfw.base_keys((3,), d=[0.004]),
                     np.array([0.5, 1.0, 0.25], '<f4').tobytes())
    twin = str(side / 'twin1000.rsf')
    rsfw.write_split(twin, keys, data)
    recs = str(side / 'recs.rsf')
    sub  = {'@flt': flt, '@twin': twin, '@recs': recs}
    table = {}
    for tool in TOOLS:
        c = CANON[tool]
        if c['kind'] != 'rsf':
            table[tool] = {'close': '-', 'die': '-'}
            continue
        src   = bigc if c.get('fmt') == 'native_complex' else big
        extra = [sub[x] for x in c.get('extra', [])]
        args  = subst(c['args'], sub)
        if tool == 'detrend':
            args = ['knot=1', 'smooth=0']
        if tool == 'cut':
            args = ['f1=0', 'n1=3']
        argv = [runner.gb(tool)] + args + ['pack=y', '-'] + extra
        cmd  = ' '.join(f"'{a}'" for a in argv)
        ## the consumer closes after 100 bytes
        r = subprocess.run(['bash', '-c', f'{cmd} < "{src}" | head -c 100 > /dev/null; '
                            'echo ${PIPESTATUS[0]}'],
                           capture_output=True, env=runner.env, timeout=TIMEOUT)
        rc1 = r.stdout.decode().strip()
        ## the producer dies after the header plus half the binary
        prod = str(work / 'out' / tool / 'early_die.rsf')
        Path(prod).parent.mkdir(parents=True, exist_ok=True)
        if os.path.exists(prod):
            os.remove(prod)
        cut  = 200 + 120000
        r = subprocess.run(['bash', '-c', f'head -c {cut} "{src}" | {cmd} > "{prod}"; '
                            'echo ${PIPESTATUS[1]}'],
                           capture_output=True, env=runner.env, timeout=TIMEOUT)
        rc2  = r.stdout.decode().strip()
        err2 = r.stderr.decode('utf-8', 'replace').splitlines()
        cell2 = 'o'
        if rc2 == '0':
            irc, n, _ = runner.readback(prod)
            cell2 = 'S' if (irc != 0 or n <= 0) else 'p'
        elif os.path.exists(prod) and os.path.getsize(prod) > 0:
            cell2 = 'W'
        elif int(rc2) >= 128:
            cell2 = 'C'
        cell1 = 'o' if rc1 not in ('0',) else 'S'
        if rc1 == '0':
            cell1 = 'p'
        table[tool] = {'close': cell1, 'die': cell2}
        results.append(dict(item='early', tool=tool, close_rc=rc1, die_rc=rc2,
                            die_stderr=err2[0] if err2 else '', die_cell=cell2))
    return table


def item3_layouts(runner, results):
    '''pack=y, pack=n with and without GB_DATAPATH, to a file and to
    stdout; a split input read back; an existing target; a moved header.'''
    work = runner.work / 'layout'
    work.mkdir(exist_ok=True)
    src  = str(work / 'src.rsf')
    rsfw.write_packed(src, rsfw.base_keys(SHAPE), make_data(SHAPE, 'native_float'))
    sub   = make_side(runner.work)
    noenv = dict(runner.env)
    noenv.pop('GB_DATAPATH', None)
    table = {}
    for tool in TOOLS:
        c = CANON[tool]
        if c['kind'] != 'rsf':
            continue
        if c.get('fmt') == 'native_complex':
            csrc = str(work / 'srcc.rsf')
            rsfw.write_packed(csrc, rsfw.base_keys(SHAPE, 'native_complex', 8),
                              make_data(SHAPE, 'native_complex'))
            s = csrc
        else:
            s = src
        extra = [sub[x] for x in c.get('extra', [])]
        args  = subst(c['args'], sub)
        row   = {}
        d     = work / tool
        d.mkdir(exist_ok=True)

        def go(name, universal, env, to_stdout=False, cwd=None):
            out = str(d / f'{name}.rsf')
            if os.path.exists(out):
                os.remove(out)
            argv = [runner.gb(tool)] + args + list(universal) + [s] + extra
            if to_stdout:
                r = runner.run(argv, b'', out, env=env, cwd=cwd)
            else:
                r = runner.run(argv + ['-o', out], b'', None, env=env, cwd=cwd)
            cell = classify(r, out, 'rsf', runner)
            ## a redirect creates the file before the tool runs, so an
            ## empty one after a refusal is the shell's, not the tool's
            if to_stdout and cell == 'W' and os.path.getsize(out) == 0:
                cell = 'o'
            results.append(dict(item='layout', tool=tool, case=name, cell=cell,
                                rc=r['rc'], stderr=r['stderr'], product=out))
            return cell, out

        row['pack_y_file'], _   = go('pack_y_file', ['pack=y'], runner.env)
        row['pack_n_file'], pn  = go('pack_n_file', ['pack=n'], runner.env)
        row['pack_n_nodp'], _   = go('pack_n_nodp', ['pack=n'], noenv)
        row['pack_y_stdout'], _ = go('pack_y_stdout', ['pack=y'], runner.env, True)
        row['pack_n_stdout'], _ = go('pack_n_stdout', ['pack=n'], runner.env, True)
        row['auto_nodp_file'], _ = go('auto_nodp_file', [], noenv)
        ## the split output read back as an input, by name and moved
        if row['pack_n_file'] == 'p':
            argv = [runner.gb('attr'), 'want=total', pn]
            r    = runner.run(argv)
            row['split_readback'] = 'p' if r['rc'] == 0 else 'S'
            moved = str(d / 'moved' / 'pack_n_file.rsf')
            Path(moved).parent.mkdir(exist_ok=True)
            shutil.copy(pn, moved)
            r = runner.run([runner.gb('attr'), 'want=total', moved])
            row['moved_hdr'] = 'p' if r['rc'] == 0 else 'S'
            ## overwrite an existing target
            cell, _ = go('pack_n_file', ['pack=n'], runner.env)
            row['overwrite'] = cell
        else:
            row['split_readback'] = row['moved_hdr'] = row['overwrite'] = '-'
        table[tool] = row
    return table


BOUNDARY_VALUES = {
    'int':    ['0', '-1', '2147483647', '2147483648', '1e2', '1.5', '+5', ' 5',
               'abc', ''],
    'float':  ['0', '-1', '1e308', '1e400', 'inf', 'nan', '1.5', '+5', ' 5',
               'abc', ''],
    'bool':   ['yellow', 'nope', 'Y', '1', '0', 'abc', ''],
    'string': ['abc', '', '0', '-1'],
    'enum':   ['abc', '', '0', '-1'],
}


def item4_params(runner, results, tools_root):
    '''every declared parameter at its boundaries; refusals must come
    before any output exists.'''
    work = runner.work / 'params'
    work.mkdir(exist_ok=True)
    src  = str(work / 'src.rsf')
    rsfw.write_packed(src, rsfw.base_keys(SHAPE), make_data(SHAPE, 'native_float'))
    csrc = str(work / 'srcc.rsf')
    rsfw.write_packed(csrc, rsfw.base_keys(SHAPE, 'native_complex', 8),
                      make_data(SHAPE, 'native_complex'))
    sub   = make_side(runner.work)
    table = {}
    for tool in TOOLS:
        c = CANON[tool]
        toml = tomllib.loads((tools_root / tool / 'tool.toml').read_text())
        params = toml.get('param', [])
        s      = csrc if c.get('fmt') == 'native_complex' else src
        extra  = [sub[x] for x in c.get('extra', [])]
        base   = subst(c['args'], sub)
        d = work / tool
        d.mkdir(exist_ok=True)
        row = {}

        def go(name, extra_args):
            product = str(d / (name.replace('/', '_').replace(' ', '_') + c.get('ext', '.rsf')))
            if os.path.exists(product):
                os.remove(product)
            ## a boundary value replaces the canonical value of the
            ## same parameter, so both are never given at once
            keys = {a.split('=')[0] for a in extra_args}
            args = [a for a in base if a.split('=')[0] not in keys] + extra_args
            if tool == 'convert':
                return '-'
            argv, so = tool_argv(runner, tool, [s] + extra, product, args)
            r = runner.run(argv, b'', so)
            cell = classify(r, product, c['kind'], runner)
            results.append(dict(item='param', tool=tool, case=name, cell=cell,
                                rc=r['rc'], stderr=r['stderr'], product=product,
                                left=os.path.exists(product)))
            return cell

        for p in params:
            ptype = p['type']
            for v in BOUNDARY_VALUES.get(ptype, ['abc', '']):
                row[f'{p["name"]}={v!r}'] = go(f'{p["name"]}={v}', [f'{p["name"]}={v}'])
            if p.get('default') is not None and ptype in ('int', 'float', 'bool', 'enum'):
                dv = str(p['default'])
                if ptype == 'bool':
                    dv = 'y' if dv == 'true' else 'n'
                if not any(ch.isalpha() for ch in dv) or ptype in ('enum', 'bool'):
                    row[f'{p["name"]}=default'] = go(f'{p["name"]}={dv}', [f'{p["name"]}={dv}'])
            ## twice: the last wins, or a refusal
            row[f'{p["name"]} twice'] = go(f'{p["name"]}_twice',
                                           [f'{p["name"]}=1', f'{p["name"]}=2'])
        row['undeclared'] = go('undeclared', ['nosuchparam=1'])
        table[tool] = row
    return table


def print_table(title, table, cols, colw=None):
    print(f'\n== {title}')
    w = max(len(t) for t in table) + 1
    head = ' ' * w + ' '.join(f'{c[:colw] if colw else c:>{colw or len(c)}}' for c in cols)
    print(head)
    for tool, row in table.items():
        cells = []
        for c in cols:
            v = row.get(c, '-') if not isinstance(c, tuple) else row.get(c, '-')
            cells.append(f'{v:>{colw or len(c)}}')
        print(f'{tool:<{w}}' + ' '.join(cells))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', default=str(Path(__file__).resolve().parents[4] / 'build-make'))
    ap.add_argument('--work',  default=str(HERE.parent / 'work' / 'sweep'))
    ap.add_argument('--items', default='1,2,3,4')
    a  = ap.parse_args()
    tools_root = Path(a.build).resolve().parent / 'tools'
    work = Path(a.work).resolve()
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    runner  = Runner(a.build, work)
    results = []
    items   = set(a.items.split(','))

    if '1' in items:
        table, names = item1_hostile(runner, results)
        for mode in ('file', 'pipe'):
            t = {tool: {n: row.get((n, mode), '-') for n in names} for tool, row in table.items()}
            short = [n[:6] for n in names]
            print(f'\n== item 1: hostile headers, {mode}')
            print(' ' * 12 + ' '.join(f'{s:>6}' for s in short))
            for tool, row in t.items():
                print(f'{tool:<12}' + ' '.join(f'{row[n]:>6}' for n in names))
    if '2' in items:
        table = item2_early_pipes(runner, results)
        print_table('item 2: early pipes (close = consumer closes; die = producer dies)',
                    table, ['close', 'die'])
    if '3' in items:
        table = item3_layouts(runner, results)
        cols  = ['pack_y_file', 'pack_n_file', 'pack_n_nodp', 'pack_y_stdout',
                 'pack_n_stdout', 'auto_nodp_file', 'split_readback', 'moved_hdr',
                 'overwrite']
        print_table('item 3: layouts', table, cols)
    if '4' in items:
        table = item4_params(runner, results, tools_root)
        print('\n== item 4: parameter boundaries (only cells that are not o or p)')
        for tool, row in table.items():
            odd = {k: v for k, v in row.items() if v not in ('o', 'p')}
            print(f'{tool:<12} {len(row):3d} runs  ' +
                  ' '.join(f'{k}:{v}' for k, v in odd.items()))

    (work / 'sweep.json').write_text(json.dumps(results, indent=1, default=str))
    print(f'\nrecord: {work / "sweep.json"}')


if __name__ == '__main__':
    main()

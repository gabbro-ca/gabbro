# the two RSF readers (src/libgb via gbin and gbattr, python/gabbro/io/rsf.py) against hand-built hostile headers, one case per row; a disagreement is a finding.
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
the two RSF readers (src/libgb via gbin and gbattr, python/gabbro/io/rsf.py)
against hand-built hostile headers, one case per row; a disagreement is
a finding. extends tests/io/crosscheck.py beyond review 4.9.

    crosscheck_hostile.py --build <build dir>

exit 0 when every case agrees, 1 when any case disagrees.
'''
import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(os.environ.get('GB_ROOT', str(Path(__file__).resolve().parents[4])))
sys.path.insert(0, str(ROOT / 'python'))

from gabbro.io import rsf                                     # noqa: E402

SEP  = b'\x0c\x0c\x04'
DATA = np.array([1.0, 2.0, 3.0, 4.0, 5.0, 6.0], dtype='<f4')  # 6 floats


def run(build, tool, *args, timeout=10):
    exe = Path(build) / f'gb{tool}'
    env = {'PATH': '/usr/bin:/bin', 'GB_DATAPATH': os.environ['GB_DATAPATH']}
    try:
        p = subprocess.run([str(exe), *args], capture_output=True,
                           env=env, timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124, b'', b'timeout'
    return p.returncode, p.stdout, p.stderr


def c_verdict(build, path):
    '''what gbin --json and gbattr want=mean say about path.'''
    rc, out, err = run(build, 'in', '--json', str(path))
    if rc != 0:
        return {'ok': False, 'err': f'gbin rc={rc}: {err.decode("latin-1").strip()[:90]}'}
    try:
        meta = json.loads(out.decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {'ok': False, 'err': f'gbin --json output not json: {exc!s:.60}'}
    v = {'ok': True,
         'n':     tuple(a['n'] for a in meta['axes']),
         'fmt':   meta['data_format'],
         'esize': meta['esize'],
         'd1':    meta['axes'][0].get('d', 1.0),
         'label1': meta['axes'][0].get('label')}
    rc, out, err = run(build, 'attr', 'want=mean', str(path))
    if rc != 0:
        v['ok'] = False
        v['err'] = f'gbin ok, gbattr rc={rc}: {err.decode("latin-1").strip()[:90]}'
        return v
    v['mean'] = out.decode().strip()
    return v


def py_verdict(path):
    try:
        f = rsf.open(path)
    except Exception as exc:
        return {'ok': False, 'err': f'open {type(exc).__name__}: {exc!s:.90}'}
    v = {'ok': True, 'n': f.rsf_shape, 'fmt': f.data_format,
         'esize': f.esize, 'd1': f.axes[0].d, 'label1': f.axes[0].label}
    try:
        arr = np.asarray(f.array)
        if arr.dtype.kind == 'c':
            v['mean'] = 'complex'
        else:
            v['mean'] = str(float(np.asarray(arr, dtype='f8').mean()))
    except Exception as exc:
        v['ok'] = False
        v['err'] = f'open ok, array {type(exc).__name__}: {exc!s:.90}'
    return v


def num_eq(a, b):
    try:
        a, b = float(a), float(b)
    except (TypeError, ValueError):
        return str(a) == str(b)
    if math.isnan(a) or math.isnan(b):
        return math.isnan(a) and math.isnan(b)
    return a == b or abs(a - b) <= 1e-6 * max(1.0, abs(a), abs(b))


def compare(c, p):
    '''(agree, note)'''
    if not c['ok'] and not p['ok']:
        return True, 'both refuse'
    if c['ok'] != p['ok']:
        side = 'C reads, py refuses' if c['ok'] else 'py reads, C refuses'
        return False, side
    diffs = []
    if c['n'] != p['n']:
        diffs.append(f'n C{c["n"]} py{p["n"]}')
    if c['fmt'] != p['fmt']:
        diffs.append(f'fmt C {c["fmt"]} py {p["fmt"]}')
    if c['esize'] != p['esize']:
        diffs.append(f'esize C {c["esize"]} py {p["esize"]}')
    if not num_eq(c['d1'], p['d1']):
        diffs.append(f'd1 C {c["d1"]} py {p["d1"]}')
    cl = c['label1']
    pl = p['label1'].encode('latin-1', 'replace').decode('utf-8', 'replace') \
        if p['label1'] is not None else None
    if cl != pl and cl != p['label1']:
        diffs.append(f'label1 C {cl!r} py {p["label1"]!r}')
    if p['mean'] != 'complex' and not num_eq(c['mean'], p['mean']):
        diffs.append(f'mean C {c["mean"]} py {p["mean"]}')
    return (not diffs), ('; '.join(diffs) if diffs else 'both read, same')


def base(**kw):
    '''a sane 3x2 float header as text, with overrides.'''
    keys = {'n1': '3', 'd1': '0.5', 'o1': '0', 'n2': '2', 'd2': '1',
            'o2': '0', 'esize': '4', 'data_format': '"native_float"'}
    keys.update(kw)
    return '\n'.join(f'{k}={v}' for k, v in keys.items() if v is not None)


def packed(text, data=DATA.tobytes(), tail=b'\n\n'):
    return text.encode('latin-1') if isinstance(text, str) else text, data, tail


CASES = []


def case(name, hdr, data=DATA.tobytes(), split=False, in_name=None,
         tail=b'\n\n', raw=False):
    CASES.append((name, hdr, data, split, in_name, tail))


## ---- the case list -----------------------------------------------------
case('n1 = 5 with spaces',         base(n1=None) + '\nn1 = 3')
case('n1 twice, 5 then 3',         'n1=5\n' + base())
case('N1=5 only (no n1)',          base(n1=None) + '\nN1=3')
case('n1="3" double quoted',       base(n1='"3"'))
case("n1='3' single quoted",       base(n1="'3'"))
case('n1=3.0',                     base(n1='3.0'))
case('n1=+3',                      base(n1='+3'))
case('n1=0x3',                     base(n1='0x3'))
case('n1=3e0',                     base(n1='3e0'))
case('n1=inf',                     base(n1='inf'))
case('n1=-0 (n2=2 present)',       base(n1='-0'))
case('n1=-3 (n2=2 present)',       base(n1='-3'))
case('tokens separated by tabs',   base().replace('\n', '\t'))
case('CRLF line endings',          base().replace('\n', '\r\n'))
case('label1= empty then newline', base(label1=''))
case('label1= empty then n2 on same line',
     base(n2=None, label1=None) + '\nlabel1= n2=2')
case('quoted value with \\n escape',   base(label1='"a\\nb"'))
case('embedded NUL in n1 (n1=3\\x00)', base(n1='3\x00'))
case('embedded NUL in quoted label',  base(label1='"a\x00b"'))
case('CR alone inside quoted label',  base(label1='"a\rb"'))
case('form feed inside quoted label', base(label1='"a\x0cb"'))
case('VT inside quoted label',        base(label1='"a\x0bb"'))
case('FS (0x1c) inside quoted label', base(label1='"a\x1cb"'))
case('separator inside quoted label', base(label1='"a\x0c\x0c\x04b"'))
case('key of 300 chars then n1',      'k' * 300 + '=9\n' + base())
case('esize=4 with native_double',    base(data_format='"native_double"'))
case('esize=8 with native_float',     base(esize='8'))
case('esize=1 with xdr_float',        base(esize='1', data_format='"xdr_float"'),
     data=DATA.astype('>f4').tobytes())
case('esize=2 with native_float',     base(esize='2'))
case('esize absent',                  base(esize=None))
case('esize=abc',                     base(esize='abc'))
case('esize=-4',                      base(esize='-4'))
case('data_format=NATIVE_FLOAT',      base(data_format='"NATIVE_FLOAT"'))
case('data_format unquoted',          base(data_format='native_float'))
case('data_format unknown',           base(data_format='"native_bogus"'))
case('data_format absent',            base(data_format=None))
case('ascii_float with ascii body',   base(data_format='"ascii_float"'),
     data=b'1 2 3 4 5 6\n')
case('ascii_float with short ascii body', base(data_format='"ascii_float"'),
     data=b'1 2 3 4\n')
case('xdr_int',                       base(data_format='"xdr_int"'),
     data=np.arange(1, 7, dtype='>i4').tobytes())
case('native_complex esize=8',        base(data_format='"native_complex"', esize='8'),
     data=(DATA.astype('<f4').repeat(2)).tobytes())
case('native_short',                  base(data_format='"native_short"', esize='2'),
     data=np.arange(1, 7, dtype='<i2').tobytes())
case('native_long',                   base(data_format='"native_long"', esize='8'),
     data=np.arange(1, 7, dtype='<i8').tobytes())
case('native_double esize=8',         base(data_format='"native_double"', esize='8'),
     data=np.arange(1, 7, dtype='<f8').tobytes())
case('comment-like line # n1=99',     base() + '\n# n1=99')
case('history line from another program',
     'otherprog: n1=99 f1=1 < x.rsf\n' + base())
case('utf-8 label',                   base(label1='"Ångström"'.encode('utf-8')
                                           .decode('latin-1')))
case('latin-1 label',                 base(label1='"Å"'))
case('header ends without newline (packed)', base(), tail=b'')
case('header only the separator',     '')
case('separator with no blank line',  base(), tail=b'\n')
case('duplicate separator in data',   base(), data=SEP + DATA.tobytes()[3:])
def prose(nbytes):
    '''nbytes of prose in 64-byte lines: the python regex is quadratic
    on one long word (its own finding), so the size cases use short
    lines and test only the size limit.'''
    line = '# ' + 'x' * 61 + '\n'
    out = line * (nbytes // len(line))
    return out + '# ' + 'x' * (nbytes - len(out) - 3) + '\n'


case('1 MiB header exactly (packed)',
     base() + '\n' + prose(1048576 - len(base()) - 1))
case('1 MiB + 100 header (packed)',
     base() + '\n' + prose(1048576 + 100 - len(base()) - 1))
case('2 MiB header, keys at the end (packed)',
     prose(2 * 1048576) + base())

## split files: the binary beside the header
case('split: in= quoted path with spaces', base(), split=True,
     in_name='my dir/x.rsf@')
case('split: in= twice, bad then good', base(**{'in': '"nowhere@"'}),
     split=True, in_name='x.rsf@')
case('split: in= twice, good then bad', base(), split=True,
     in_name='x.rsf@', tail=b'\nin="nowhere@"\n')
case('split: header ends without newline', base(), split=True,
     in_name='x.rsf@', tail=b'')
case('split: 1 MiB + 100 header, in= at end', base() + '\n' +
     prose(1048576 + 100), split=True, in_name='x.rsf@')
case('split: binary shorter than declared', base(), split=True,
     in_name='x.rsf@', data=DATA.tobytes()[:20])
case('split: binary longer than declared', base(), split=True,
     in_name='x.rsf@', data=DATA.tobytes() + b'\0' * 8)


def write_case(work, idx, name, hdr, data, split, in_name, tail):
    d = work / f'c{idx:02d}'
    d.mkdir()
    path = d / 'h.rsf'
    if isinstance(hdr, str):
        hdr = hdr.encode('latin-1')
    if split:
        binp = d / in_name
        binp.parent.mkdir(parents=True, exist_ok=True)
        binp.write_bytes(data)
        text = hdr + f'\nin="{in_name}"'.encode() + tail
        path.write_bytes(text)
    else:
        path.write_bytes(hdr + tail + SEP + data)
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', default=str(ROOT / 'build-make'))
    ap.add_argument('--keep', action='store_true')
    args = ap.parse_args()
    work = Path(tempfile.mkdtemp(prefix='hostile-'))
    os.environ['GB_DATAPATH'] = str(work / 'dp')

    disagree = 0
    rows = []
    for idx, (name, hdr, data, split, in_name, tail) in enumerate(CASES):
        path = write_case(work, idx, name, hdr, data, split, in_name, tail)
        c = c_verdict(args.build, path)
        p = py_verdict(path)
        ok, note = compare(c, p)
        disagree += (not ok)
        cs = (f'n={c["n"]} {c["fmt"]} es={c["esize"]} d1={c["d1"]} '
              f'l1={c["label1"]!r} mean={c.get("mean")}') if c['ok'] else c['err']
        ps = (f'n={p["n"]} {p["fmt"]} es={p["esize"]} d1={p["d1"]} '
              f'l1={p["label1"]!r} mean={p.get("mean")}') if p['ok'] else p['err']
        rows.append((name, 'agree' if ok else 'DIFFER', note, cs, ps))

    w = max(len(r[0]) for r in rows)
    for name, verdict, note, cs, ps in rows:
        print(f'{name:<{w}}  {verdict:<6}  {note}')
        print(f'{"":<{w}}    C:  {cs}')
        print(f'{"":<{w}}    py: {ps}')
    print(f'\ncrosscheck_hostile: {len(rows)} cases, {disagree} disagree')
    if not args.keep:
        import shutil
        shutil.rmtree(work, ignore_errors=True)
    else:
        print(f'kept {work}')
    return 1 if disagree else 0


if __name__ == '__main__':
    sys.exit(main())

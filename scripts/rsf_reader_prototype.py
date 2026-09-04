#!/usr/bin/env python3
# rsf_reader_prototype: throwaway reader/writer implementing the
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
# Provenance: implements RSF v1, see docs/specs/rsf-v1.md
'''
rsf_reader_prototype: throwaway reader/writer implementing the
grammar in docs/specs/rsf-v1.md, used to validate the spec against
a corpus. NOT the production reader (that comes in Phase 1 as
libgb + gabbro.io.rsf).

usage:
    scripts/rsf_reader_prototype.py roundtrip <dir> [--out DIR]
    scripts/rsf_reader_prototype.py show <file.rsf>

`roundtrip` reads every .rsf file in DIR, writes each one back to
--out (default /tmp/gabbro-roundtrip), and reports per-file whether
the binary survived byte-for-byte. header text does NOT need to
match byte-for-byte (rewriting reorders/canonicalizes tokens); we
check header semantics and binary bytes.
'''
import argparse
import re
import struct
import sys
from pathlib import Path
from dataclasses import dataclass, field

sep_bytes = b'\x0c\x0c\x04'

token_re = re.compile(
    r'''
    (?P<key>[A-Za-z_][A-Za-z0-9_]*)
    \s*=\s*
    (?P<val>
        "(?:[^"\\]|\\.)*"
      | '(?:[^'\\]|\\.)*'
      | \S+
    )
    ''', re.VERBOSE)

@dataclass
class Header:
    keys:        dict           = field(default_factory=dict)  # key -> latest value (string)
    ndim:        int            = 0
    esize:       int            = 4
    data_format: str            = 'native_float'
    in_val:      str            = ''
    axes:        list           = field(default_factory=list)  # (n, d, o, label, unit) per axis

def _unquote(v: str) -> str:
    if v and v[0] in ('"', "'") and v[-1] == v[0]:
        return v[1:-1]
    return v

def parse_header_bytes(raw: bytes):
    '''return (Header, binary_offset_or_None). does not read the binary.'''
    idx = raw.find(sep_bytes)
    if idx >= 0:
        text = raw[:idx].decode('latin-1', errors='replace')
        binary_off = idx + len(sep_bytes)
    else:
        text = raw.decode('latin-1', errors='replace')
        binary_off = None

    latest = {}
    for line in text.splitlines():
        for m in token_re.finditer(line):
            latest[m.group('key')] = _unquote(m.group('val'))

    hdr = Header(keys=latest)
    hdr.esize       = int(latest.get('esize', 4))
    hdr.data_format = latest.get('data_format', 'native_float')
    hdr.in_val      = latest.get('in', '')

    ## discover axis count from n1..n9.
    ndim = 0
    for i in range(1, 10):
        if f'n{i}' in latest and latest[f'n{i}'].isdigit():
            ndim = i
    hdr.ndim = ndim

    for i in range(1, ndim + 1):
        n     = int(latest.get(f'n{i}', 1))
        d     = float(latest.get(f'd{i}', 1))
        o     = float(latest.get(f'o{i}', 0))
        label = latest.get(f'label{i}', '')
        unit  = latest.get(f'unit{i}', '')
        hdr.axes.append((n, d, o, label, unit))

    return hdr, binary_off

def resolve_binary(rsf_path: Path, hdr: Header, raw: bytes, binary_off):
    '''return the binary bytes. supports inline (binary_off given)
    and binary (in= path, absolute or relative to rsf_path.parent).'''
    if hdr.in_val == 'stdin' or binary_off is not None:
        return raw[binary_off:] if binary_off is not None else b''
    p = Path(hdr.in_val)
    if not p.is_absolute():
        p = rsf_path.parent / p
    return p.read_bytes()

def expected_binary_size(hdr: Header):
    n = hdr.esize
    for (ni, _d, _o, _l, _u) in hdr.axes:
        n *= ni
    return n

def format_value(k: str, v: str) -> str:
    '''emit key=value with quoting on string-typed keys.'''
    string_keys = {'data_format', 'in', 'label', 'unit'}
    if any(k == sk or k.startswith(sk) for sk in string_keys):
        return f'{k}="{v}"'
    return f'{k}={v}'

def write_header(hdr: Header, in_val: str) -> str:
    '''write a canonical header. tokens come out in a fixed order:
       axis-i tuple, then esize, data_format, in.'''
    parts = []
    for i, (n, d, o, label, unit) in enumerate(hdr.axes, start=1):
        parts.append(f'n{i}={n}')
        parts.append(f'd{i}={d:g}')
        parts.append(f'o{i}={o:g}')
        if label != '':
            parts.append(f'label{i}="{label}"')
        if unit != '':
            parts.append(f'unit{i}="{unit}"')
    parts.append(f'esize={hdr.esize}')
    parts.append(f'data_format="{hdr.data_format}"')
    parts.append(f'in="{in_val}"')
    return '\n'.join(parts) + '\n'

def read_rsf(path: Path):
    '''return (header, binary_bytes).'''
    raw = path.read_bytes()
    hdr, binary_off = parse_header_bytes(raw)
    binary = resolve_binary(path, hdr, raw, binary_off)
    return hdr, binary

def write_rsf(out_dir: Path, name: str, hdr: Header, binary: bytes):
    '''write header + binary. returns (header_path, binary_path).'''
    hdr_path     = out_dir / f'{name}.rsf'
    binary_path = out_dir / f'{name}.rsf@'
    text = write_header(hdr, f'{name}.rsf@')
    hdr_path.write_text(text)
    binary_path.write_bytes(binary)
    return hdr_path, binary_path

def roundtrip_dir(src: Path, out: Path):
    out.mkdir(parents=True, exist_ok=True)
    total = ok = binary_mismatch = header_mismatch = errors = 0
    for rsf in sorted(src.glob('*.rsf')):
        total += 1
        try:
            hdr, binary = read_rsf(rsf)
            declared     = expected_binary_size(hdr)
            if declared != len(binary):
                header_mismatch += 1
                print(f'HDR   {rsf.name}: declared {declared}, actual {len(binary)}')
                continue

            out_name = rsf.stem
            hp, sp   = write_rsf(out, out_name, hdr, binary)
            hdr2, pl2 = read_rsf(hp)
            if pl2 == binary and expected_binary_size(hdr2) == declared:
                ok += 1
            else:
                binary_mismatch += 1
                print(f'PAY   {rsf.name}: round-tripped bytes differ')
        except Exception as e:
            errors += 1
            print(f'ERR   {rsf.name}: {type(e).__name__}: {e}')
    print()
    print(f'total: {total}  ok: {ok}  header_mismatch: {header_mismatch}  '
          f'binary_mismatch: {binary_mismatch}  errors: {errors}')
    return 0 if (ok == total and total > 0) else 1

def show(path: Path):
    hdr, binary = read_rsf(path)
    print(f'file:        {path}')
    print(f'in:          {hdr.in_val}')
    print(f'data_format: {hdr.data_format}')
    print(f'esize:       {hdr.esize}')
    print(f'ndim:        {hdr.ndim}')
    for i, (n, d, o, label, unit) in enumerate(hdr.axes, start=1):
        print(f'  axis {i}: n={n} d={d} o={o} label={label!r} unit={unit!r}')
    print(f'binary:     {len(binary)} bytes')
    print(f'declared:    {expected_binary_size(hdr)} bytes')
    return 0

def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    sub = ap.add_subparsers(dest='cmd', required=True)

    ap_r = sub.add_parser('roundtrip', help='round-trip a directory of .rsf files')
    ap_r.add_argument('src', type=Path)
    ap_r.add_argument('--out', type=Path, default=Path('/tmp/gabbro-roundtrip'))

    ap_s = sub.add_parser('show', help='show parsed header')
    ap_s.add_argument('file', type=Path)

    args = ap.parse_args()

    if args.cmd == 'roundtrip':
        return roundtrip_dir(args.src, args.out)
    if args.cmd == 'show':
        return show(args.file)
    return 2

if __name__ == '__main__':
    sys.exit(main())

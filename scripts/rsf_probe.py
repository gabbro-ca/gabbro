#!/usr/bin/env python3
# rsf_probe: read a corpus of .rsf files and aggregate observations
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
# Provenance: original work.
'''
rsf_probe: read a corpus of .rsf files and aggregate observations
about the header grammar and semantics, so we can write the spec
from what actually exists on disk.

usage:
    scripts/rsf_probe.py <file-or-dir> [<file-or-dir> ...]

emits a JSON report to stdout with:
  files:        list of paths scanned
  keys:         {key: {count, sample_values, quoted_count}}
  formats:      distribution of data_format values
  esizes:       distribution of esize values
  ndim:         distribution of highest observed axis index
  in_kinds:     how `in=` is used ("stdin", "binary @", "other path")
  sep_bytes:    hex of header/binary separator when found (else null)
  binary_ok:   #files whose declared shape matches binary size
  binary_bad:  same but with mismatch
  unparsed:     count of lines that are not key=value tokens
'''
import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

## per PLAN.md sect. 4.1 hypothesis: header/binary separator when the
## binary is inlined after the ASCII header in the same stream.
sep_bytes_hypothesis = b'\x0c\x0c\x04'

## a key=value token. keys are alnum + underscore. values are either a
## bare token (no whitespace), or a "..."/'...' string, possibly with
## escapes. we accept both quotes.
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

def scan_paths(inputs):
    for p in inputs:
        pp = Path(p)
        if pp.is_dir():
            yield from sorted(pp.rglob('*.rsf'))
        elif pp.is_file() and pp.suffix == '.rsf':
            yield pp

def parse_header(raw: bytes):
    '''return (ascii_header_text, binary_offset_or_None, sep_seen).'''
    idx = raw.find(sep_bytes_hypothesis)
    if idx >= 0:
        return raw[:idx].decode('latin-1', errors='replace'), idx + len(sep_bytes_hypothesis), True
    return raw.decode('latin-1', errors='replace'), None, False

def tokenize(header_text: str):
    seen_lines = 0
    parsed_lines = 0
    tokens = []
    for line in header_text.splitlines():
        seen_lines += 1
        matches = list(token_re.finditer(line))
        if matches:
            parsed_lines += 1
            for m in matches:
                key = m.group('key')
                val = m.group('val')
                quoted = val.startswith('"') or val.startswith("'")
                if quoted:
                    val = val[1:-1]
                tokens.append((key, val, quoted))
    return tokens, seen_lines, parsed_lines

def classify_in(v: str, rsf_path: Path):
    if v == 'stdin':
        return 'stdin'
    if v.endswith('@'):
        return 'binary @'
    if v.endswith('.rsf@'):
        return 'binary @'
    return 'other path'

def binary_size(rsf_path: Path, in_val: str):
    '''best effort: return size (bytes) of the referenced binary, or None.'''
    candidate = Path(in_val)
    if not candidate.is_absolute():
        candidate = rsf_path.parent / candidate
    try:
        return candidate.stat().st_size
    except OSError:
        return None

def probe(paths):
    report = {
        'files':       [],
        'keys':        {},
        'formats':     Counter(),
        'esizes':      Counter(),
        'ndim':        Counter(),
        'in_kinds':    Counter(),
        'sep_bytes':   None,
        'binary_ok':  0,
        'binary_bad': 0,
        'unparsed':    0,
        'note':        {},
    }
    key_samples = defaultdict(list)
    key_quoted  = Counter()
    key_count   = Counter()

    for p in paths:
        try:
            raw = p.read_bytes()[:65536]   ## headers are small
        except OSError as e:
            report['note'].setdefault('read_errors', []).append(f'{p}: {e}')
            continue
        report['files'].append(str(p))

        text, binary_at, sep_seen = parse_header(raw)
        if sep_seen and report['sep_bytes'] is None:
            report['sep_bytes'] = sep_bytes_hypothesis.hex()

        tokens, total_lines, parsed_lines = tokenize(text)
        report['unparsed'] += total_lines - parsed_lines

        ## latest assignment of a key wins (per m8r semantics hypothesis).
        latest = {}
        for k, v, q in tokens:
            key_count[k] += 1
            if q:
                key_quoted[k] += 1
            if len(key_samples[k]) < 5 and v not in key_samples[k]:
                key_samples[k].append(v)
            latest[k] = v

        if 'data_format' in latest:
            report['formats'][latest['data_format']] += 1
        if 'esize' in latest:
            report['esizes'][latest['esize']] += 1

        ndim = max((int(k[1:]) for k in latest
                    if re.fullmatch(r'n[1-9]', k) and latest[k].isdigit()),
                   default=0)
        report['ndim'][ndim] += 1

        if 'in' in latest:
            kind = classify_in(latest['in'], p)
            report['in_kinds'][kind] += 1
            if kind == 'binary @':
                sz = binary_size(p, latest['in'])
                if sz is not None and 'esize' in latest:
                    try:
                        want = int(latest['esize'])
                        for i in range(1, 10):
                            nk = f'n{i}'
                            if nk in latest and latest[nk].isdigit():
                                want *= int(latest[nk])
                        if sz == want:
                            report['binary_ok'] += 1
                        else:
                            report['binary_bad'] += 1
                            report['note'].setdefault('size_mismatch', []).append(
                                {'file': str(p), 'expected': want, 'actual': sz})
                    except (ValueError, KeyError):
                        pass

    report['keys'] = {
        k: {'count': key_count[k],
            'quoted_count': key_quoted[k],
            'sample_values': key_samples[k]}
        for k in sorted(key_count)
    }
    ## Counters are not JSON-serializable; convert.
    for f in ('formats', 'esizes', 'ndim', 'in_kinds'):
        report[f] = dict(report[f])
    return report

def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('paths', nargs='+', help='.rsf files or directories to scan')
    args = ap.parse_args()

    paths = list(scan_paths(args.paths))
    if not paths:
        print('no .rsf files found', file=sys.stderr)
        return 1

    report = probe(paths)
    json.dump(report, sys.stdout, indent=2, sort_keys=True)
    print()
    return 0

if __name__ == '__main__':
    sys.exit(main())

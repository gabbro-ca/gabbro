# SU from Python: the reel-less trace format, native endian.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated October 2026.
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
# Provenance: implements the SU trace format (Stockwell, 1999) on the SEG-Y rev 1 trace layout, see docs/specs/segy-v1.md
'''
SU from Python: the reel-less trace format, native endian.

An SU file is the SEG-Y trace layout with the 3,600-byte reel header
absent, native endianness, and 4-byte floats as the only sample
format (the SU files section of docs/specs/segy-v1.md; implemented
from that spec and the published format description, Stockwell
(1999), Computers & Geosciences 25(4):415-419, no SU source
consulted, per docs/design/su-license-audit.md). The trace header
machinery is gabbro.io.segy's, shared, so the two formats cannot
drift apart on the 88-row table.

    import gabbro.io.su as su

    f = su.open('gathers.su')
    f.data                 # (ntraces, ns) float32
    f.headers              # (ntraces, 88) int32, the header table rows

    su.write('out.su', f.data, headers=f.headers, little=f.little)
'''
import builtins
import sys
from pathlib import Path

import numpy as np

from . import segy
from .segy import SegyError, TRACE_HDR, TRACE_NAMES

ESIZE = 4                       # su samples are 4-byte floats, always


def host_little():
    return sys.byteorder == 'little'


def _candidate_ns(first_hdr):
    '''the ns row of the first trace header, read both ways.'''
    off = 115 - 1
    raw = first_hdr[off:off + 2]
    return {False: int.from_bytes(raw, 'big'),
            True:  int.from_bytes(raw, 'little')}


def _second_trace_agrees(path, first, size, little, ns):
    '''the second signal on a byte-order tie: read this way, does the
    second trace state the same ns as the first and a tracl that does
    not go backwards? a one-trace file has no second trace and says
    no, so the tie stays a tie.'''
    block = TRACE_HDR + ns * ESIZE
    if size < 2 * block:
        return False
    with builtins.open(path, 'rb') as fh:
        fh.seek(block)
        second = fh.read(TRACE_HDR)
    order  = 'little' if little else 'big'
    ns2    = int.from_bytes(second[114:116], order)
    tracl1 = int.from_bytes(first[0:4], order, signed=True)
    tracl2 = int.from_bytes(second[0:4], order, signed=True)
    return ns2 == ns and tracl2 >= tracl1


class SuFile:
    '''one SU file, parsed on open, samples decoded lazily. there is
    no strict= here: SU has no reel header, and every trace header
    byte has a table row, so there is nothing a read could drop.'''

    def __init__(self, path, endian=None):
        self.path = Path(path)
        size = self.path.stat().st_size
        if size < TRACE_HDR + ESIZE:
            raise SegyError(f'{path}: {size} bytes is shorter than one '
                            f'trace header and sample')
        with builtins.open(self.path, 'rb') as fh:
            first = fh.read(TRACE_HDR)

        if endian not in (None, 'big', 'little'):
            raise SegyError(f"endian= takes 'big' or 'little', "
                            f"not {endian!r}")
        cand = _candidate_ns(first)
        if endian is not None:
            self.little = endian == 'little'
            ns = cand[self.little]
            if ns <= 0 or size % (TRACE_HDR + ns * ESIZE) != 0:
                raise SegyError(
                    f'{path}: read {endian}-endian the first trace '
                    f'states ns={ns}, which does not lay the file out '
                    f'in whole trace records')
        else:
            ## which reading of ns divides the file into whole
            ## records settles the byte order; when both do (fifteen
            ## sample counts collide at every trace count, 2048 among
            ## them), the second trace decides: under the right order
            ## its ns equals the first trace's and its tracl follows.
            ## a tie that survives that is refused, never guessed
            ## (spec, SU files).
            fits = {little: ns for little, ns in cand.items()
                    if ns > 0 and size % (TRACE_HDR + ns * ESIZE) == 0}
            if not fits:
                raise SegyError(
                    f'{path}: no byte order reads a sample count that '
                    f'lays the file out in whole trace records '
                    f'(big reads ns={cand[False]}, little '
                    f'ns={cand[True]}); the file is truncated or not '
                    f'SU')
            if len(fits) > 1:
                fits = {little: ns for little, ns in fits.items()
                        if _second_trace_agrees(self.path, first, size,
                                                little, ns)}
            if len(fits) != 1:
                raise SegyError(
                    f'{path}: both byte orders lay the file out in '
                    f'whole trace records (big reads ns={cand[False]}, '
                    f'little ns={cand[True]}) and the second trace '
                    f'settles nothing; give endian=big or endian=little')
            self.little, ns = next(iter(fits.items()))
        self.ns = ns
        self.ntraces = size // (TRACE_HDR + ns * ESIZE)
        self._data = None
        self._headers = None

    def _raw(self):
        block = TRACE_HDR + self.ns * ESIZE
        return np.memmap(self.path, dtype=np.uint8, mode='r',
                         shape=(self.ntraces, block))

    @property
    def headers(self):
        if self._headers is None:
            raw = np.ascontiguousarray(self._raw()[:, :TRACE_HDR])
            self._headers = segy._decode_trace_headers(raw, self.little)
            ns_col = self._headers[:, TRACE_NAMES['ns'] - 1]
            varying = ns_col != self.ns
            if varying.any():
                t = int(np.flatnonzero(varying)[0])
                raise SegyError(
                    f'{self.path}: trace {t + 1} states '
                    f'{int(ns_col[t])} samples where the file is laid '
                    f'out for {self.ns}; varying trace lengths cannot '
                    f'fill a hypercube')
        return self._headers

    @property
    def data(self):
        if self._data is None:
            raw = np.ascontiguousarray(self._raw()[:, TRACE_HDR:])
            bo = '<' if self.little else '>'
            self._data = raw.view(f'{bo}f4').astype('=f4')
        return self._data

    def __repr__(self):
        return (f'<SuFile {self.path.name} ntraces={self.ntraces} '
                f'ns={self.ns} '
                f'{"little" if self.little else "big"}-endian>')


def open(path, endian=None):
    '''open an SU file; geometry parses now, samples decode lazily.'''
    return SuFile(path, endian=endian)


def write(path, data, headers=None, little=None, dt=0, delrt=0):
    '''write one SU file in the stated byte order (host order when
    little is None).

    data is (ntraces, ns) float; headers the (ntraces, 88) int32
    table, or None for the minimal table (trace numbers, trid, ns,
    dt, delrt).
    '''
    data = np.asarray(data)
    if data.ndim != 2:
        raise SegyError(f'data must be (ntraces, ns); got shape '
                        f'{data.shape}')
    ntraces, ns = data.shape
    if ntraces == 0 or ns == 0:
        raise SegyError('refusing to write an SU file with no traces')
    if ns > 0xffff:
        raise SegyError(f'{ns} samples does not fit the two-byte '
                        f'unsigned ns row an SU reader relies on')
    if little is None:
        little = host_little()

    if headers is None:
        headers = segy._minimal_headers(ntraces, ns, dt, delrt=delrt)
    headers = np.asarray(headers, dtype=np.int32)
    hdr = segy._encode_trace_headers(headers, ntraces)
    if little:
        hdr = _swap_headers(hdr)

    bo = '<' if little else '>'
    out = np.empty((ntraces, TRACE_HDR + ns * ESIZE), dtype=np.uint8)
    out[:, :TRACE_HDR] = hdr
    out[:, TRACE_HDR:] = data.astype(f'{bo}f4').view(np.uint8) \
                             .reshape(ntraces, ns * ESIZE)
    Path(path).write_bytes(out.tobytes())


def _swap_headers(hdr):
    '''big-endian encoded trace headers to little-endian, field by
    field, per the table's widths.'''
    out = hdr.copy()
    for name, first, width in segy.TRACE_ROWS:
        off = first - 1
        out[:, off:off + width] = hdr[:, off:off + width][:, ::-1]
    return out

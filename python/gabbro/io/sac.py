# SAC from Python: one evenly sampled time series per file, both byte orders.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: implements the SAC binary file format, see docs/specs/sac-v1.md
'''
SAC from Python: one evenly sampled time series per file, both byte
orders.

A SAC file is a 632-byte header (70 four-byte floats, 40 four-byte
integers, 192 bytes of text in 8- and 16-byte fields) followed by the
samples as four-byte floats. This module reads and writes the evenly
sampled time-series form (iftype ITIME, leven true) and nothing else,
from the published format description (docs/specs/sac-v1.md); no SAC
or ObsPy source was consulted. It exists so that gabbro can hand
Green's functions to programs that read SAC (the MTUQ bridge,
gabbro.bridge.mtuq) without a dependency on ObsPy, which
docs/design/dependency-policy.md bars.

    import gabbro.io.sac as sac

    tr = sac.read('S1.Z.Mrr.sac')
    tr.data                 # float32 samples
    tr.header['b']          # [s] time of the first sample
    sac.write('out.sac', tr.data, delta=0.025, b=-0.15,
              kstnm='S1', kcmpnm='Z.Mrr')
'''
import struct
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

NFLOAT  = 70                       # float words of the header
NINT    = 40                       # integer words of the header
NCHAR   = 192                      # bytes of the text block
HEADER  = 4 * (NFLOAT + NINT) + NCHAR
UNDEF_F = -12345.0                 # an unset float word
UNDEF_I = -12345                   # an unset integer word
UNDEF_K = '-12345'                 # an unset text field
ITIME   = 1                        # iftype: evenly sampled time series

## the float words this module names, by word index
FLOATS = {'delta': 0, 'depmin': 1, 'depmax': 2, 'scale': 3, 'b': 5,
          'e': 6, 'o': 7, 'a': 8, 'stla': 31, 'stlo': 32, 'stel': 33,
          'stdp': 34, 'evla': 35, 'evlo': 36, 'evel': 37, 'evdp': 38,
          'mag': 39, 'dist': 50, 'az': 51, 'baz': 52, 'gcarc': 53,
          'depmen': 56, 'cmpaz': 57, 'cmpinc': 58}

## the integer words, by index within the integer block
INTS = {'nzyear': 0, 'nzjday': 1, 'nzhour': 2, 'nzmin': 3, 'nzsec': 4,
        'nzmsec': 5, 'nvhdr': 6, 'npts': 9, 'iftype': 15, 'idep': 16,
        'iztype': 17, 'leven': 35, 'lpspol': 36, 'lovrok': 37,
        'lcalda': 38}

## the text fields: byte offset within the text block and width
CHARS = {'kstnm': (0, 8), 'kevnm': (8, 16), 'khole': (24, 8),
         'ko': (32, 8), 'ka': (40, 8), 'kcmpnm': (160, 8),
         'knetwk': (168, 8), 'kdatrd': (176, 8), 'kinst': (184, 8)}


class SacError(ValueError):
    '''a file that is not an evenly sampled SAC time series, or a
    header value that cannot be written.'''


@dataclass
class SacTrace:
    '''one SAC file: its samples, its named header values (unset
    ones omitted), and the byte order it was read in.'''
    data:   np.ndarray
    header: dict = field(default_factory=dict)
    little: bool = True


def _order(raw, path):
    '''the byte order whose nvhdr word reads 6 or 7.'''
    off = 4 * (NFLOAT + INTS['nvhdr'])
    for little, bo in ((True, '<'), (False, '>')):
        if struct.unpack_from(bo + 'i', raw, off)[0] in (6, 7):
            return little, bo
    raise SacError(f'{path}: no SAC header version (nvhdr 6 or 7) in '
                   f'either byte order')


def read(path):
    '''
    Read one evenly sampled SAC time series.

    Args:
        path (str or Path): the file

    Returns:
        SacTrace: the samples (float32), the named header values that
        are set, and the byte order.
    '''
    raw = Path(path).read_bytes()
    if len(raw) < HEADER:
        raise SacError(f'{path}: {len(raw)} bytes, shorter than the '
                       f'{HEADER}-byte header')
    little, bo = _order(raw, path)
    flt = struct.unpack_from(bo + '%df' % NFLOAT, raw, 0)
    its = struct.unpack_from(bo + '%di' % NINT, raw, 4 * NFLOAT)
    txt = raw[4 * (NFLOAT + NINT):HEADER]
    hdr = {}
    for k, i in FLOATS.items():
        if flt[i] != UNDEF_F:
            hdr[k] = float(flt[i])
    for k, i in INTS.items():
        if its[i] != UNDEF_I:
            hdr[k] = int(its[i])
    for k, (o, w) in CHARS.items():
        s = txt[o:o + w].decode('ascii', 'replace').rstrip(' \x00')
        if s and s != UNDEF_K:
            hdr[k] = s
    if hdr.get('iftype', ITIME) != ITIME or hdr.get('leven', 1) != 1:
        raise SacError(f'{path}: iftype {hdr.get("iftype")} leven '
                       f'{hdr.get("leven")}; only the evenly sampled '
                       f'time series is read')
    npts = hdr.get('npts', -1)
    if npts < 0 or len(raw) != HEADER + 4 * npts:
        raise SacError(f'{path}: npts {npts} does not match the file '
                       f'size {len(raw)} (header {HEADER} bytes plus 4 '
                       f'per sample)')
    data = np.frombuffer(raw, dtype=np.dtype(bo + 'f4'), count=npts,
                         offset=HEADER).astype(np.float32)
    return SacTrace(data=data, header=hdr, little=little)


def write(path, data, delta, b=0.0, little=True, **keys):
    '''
    Write one evenly sampled SAC time series (header version 6).

    Args:
        path   (str or Path): the file to write
        data   (array)      : the samples, written as float32
        delta  (float)      : [s] the sample interval
        b      (float)      : [s] the time of the first sample
        little (bool)       : little-endian (True) or big-endian
        **keys              : further header values by name (the
                              FLOATS, INTS and CHARS tables)

    Returns:
        None. e, npts, depmin, depmax and depmen are computed.
    '''
    x = np.ascontiguousarray(np.asarray(data, dtype=np.float32).ravel())
    if not np.isfinite(delta) or delta <= 0:
        raise SacError(f'delta {delta} is not a positive sample interval')
    flt = [UNDEF_F] * NFLOAT
    its = [UNDEF_I] * NINT
    txt = bytearray(b' ' * NCHAR)
    for k, (o, w) in CHARS.items():
        txt[o:o + w] = UNDEF_K.ljust(w).encode('ascii')
    vals = dict(delta=float(delta), b=float(b),
                e=float(b) + (len(x) - 1) * float(delta), nvhdr=6,
                npts=len(x), iftype=ITIME, leven=1, iztype=9)
    if len(x):
        vals.update(depmin=float(x.min()), depmax=float(x.max()),
                    depmen=float(x.mean()))
    vals.update(keys)
    for k, v in vals.items():
        if k in FLOATS:
            flt[FLOATS[k]] = float(v)
        elif k in INTS:
            its[INTS[k]] = int(v)
        elif k in CHARS:
            o, w = CHARS[k]
            s = str(v).encode('ascii')
            if len(s) > w:
                raise SacError(f'{k}={v!r} is longer than its {w}-byte '
                               f'field')
            txt[o:o + w] = s.ljust(w)
        else:
            raise SacError(f'{k} is not a header value this writer '
                           f'names')
    bo = '<' if little else '>'
    out = (struct.pack(bo + '%df' % NFLOAT, *flt)
           + struct.pack(bo + '%di' % NINT, *its) + bytes(txt)
           + x.astype(np.dtype(bo + 'f4')).tobytes())
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(out)

# SAC from Python: one evenly sampled time series per file, both byte orders.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
# Updated December 2026.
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
samples as four-byte floats; a header version 7 file ends in a footer
of 22 doubles, the header's times and positions again in double
precision. This module reads and writes the evenly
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
import math
import struct
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

NFLOAT  = 70                       # float words of the header
NINT    = 40                       # integer words of the header
NCHAR   = 192                      # bytes of the text block
HEADER  = 4 * (NFLOAT + NINT) + NCHAR
NFOOT   = 22                       # double words of a version 7 footer
FOOTER  = 8 * NFOOT
UNDEF_F = -12345.0                 # an unset float word
UNDEF_I = -12345                   # an unset integer word
UNDEF_K = '-12345'                 # an unset text field
ITIME   = 1                        # iftype: evenly sampled time series
EPS     = 2.0 ** -23               # the spacing of four-byte floats at 1

## the float words this module names, by word index
FLOATS = {'delta': 0, 'depmin': 1, 'depmax': 2, 'scale': 3, 'b': 5,
          'e': 6, 'o': 7, 'a': 8, 'stla': 31, 'stlo': 32, 'stel': 33,
          'stdp': 34, 'evla': 35, 'evlo': 36, 'evel': 37, 'evdp': 38,
          'mag': 39, 'dist': 50, 'az': 51, 'baz': 52, 'gcarc': 53,
          'depmen': 56, 'cmpaz': 57, 'cmpinc': 58}

## the footer of a header version 7 file, in file order: these header
## values again as doubles
FOOT = ('delta', 'b', 'e', 'o', 'a', 't0', 't1', 't2', 't3', 't4', 't5',
        't6', 't7', 't8', 't9', 'f', 'evlo', 'evla', 'stlo', 'stla',
        'sb', 'sdelta')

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


def _shortest(w):
    '''the shortest decimal that names the four-byte float w, as a
    python float: 0.01 for the word that holds 0.01, which float()
    widens to 0.009999999776482582. The fewest significant digits whose
    decimal packs, as write packs a float word, to the same four bytes
    (ADR 0006's rule for the RSF writer's own numbers); nine always do.
    A NaN or an infinity is returned as it is.'''
    if not math.isfinite(w):
        return w
    word = struct.pack('<f', w)
    for p in range(1, 10):
        v = float(f'{w:.{p}g}')
        try:
            if struct.pack('<f', v) == word:
                return v
        except OverflowError:
            pass
    return w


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
        are set, and the byte order. A float word of the header is
        returned as the shortest decimal that names its four-byte
        float, the rule ADR 0006 gives the RSF writer for its own
        numbers: the word that holds 0.01 reads 0.01, not
        0.009999999776482582, the float widened, so a header version
        6 file reads as the version 7 file of the same trace, and the
        value goes into an RSF axis as it comes. Written back, each
        value packs to the word it was read from. Of a header version
        7 file the values its footer holds are returned in the
        footer's double precision, as they are.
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
            hdr[k] = _shortest(flt[i])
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
    foot = len(raw) - HEADER - 4 * npts
    v7   = hdr['nvhdr'] == 7
    if npts < 0 or not (foot == 0 or (v7 and foot == FOOTER)):
        raise SacError(f'{path}: npts {npts} does not match the file '
                       f'size {len(raw)} (header {HEADER} bytes plus 4 '
                       f'per sample' + (f', and for header version 7 a '
                       f'footer of {FOOTER} bytes)' if v7 else ')'))
    data = np.frombuffer(raw, dtype=np.dtype(bo + 'f4'), count=npts,
                         offset=HEADER).astype(np.float32)
    if foot:
        dbl = struct.unpack_from(bo + '%dd' % NFOOT, raw, HEADER + 4 * npts)
        for k, v in zip(FOOT, dbl):
            if k in FLOATS and v != UNDEF_F:
                hdr[k] = float(v)
    return SacTrace(data=data, header=hdr, little=little)


def _num(conv, v):
    '''v as conv (int or float) takes it; NaN for a value it does not
    take (int of a NaN, an infinity or text), which agrees with none.'''
    try:
        return conv(v)
    except (TypeError, ValueError, OverflowError):
        return math.nan


def _show(v):
    '''repr(v) on one line, as a refusal names it: the repr of an array
    of two or more dimensions runs over lines.'''
    return ' '.join(s.strip() for s in repr(v).splitlines())


def _word(k, v, how=''):
    '''v as the header word of key k holds it: float() of it as a
    four-byte float, int() of it as a four-byte integer, its text as
    ASCII bytes; SacError naming k, and how v came when how says it,
    for a value its word cannot hold.'''
    try:
        if k in FLOATS:
            w = float(v)
            struct.pack('<f', w)
        elif k in INTS:
            w = int(v)
            struct.pack('<i', w)
        else:
            w = str(v).encode('ascii')
    except (TypeError, ValueError, OverflowError, struct.error):
        word = ('four-byte float word' if k in FLOATS else
                'four-byte integer word' if k in INTS else
                f'{CHARS[k][1]}-byte ASCII text field')
        raise SacError(f'{k}={_show(v)}{how} is not a value its {word} '
                       f'can hold') from None
    return w


def write(path, data, delta, b=0.0, little=True, **keys):
    '''
    Write one evenly sampled SAC time series, header version 6, or
    with nvhdr=7 header version 7 and its footer.

    Args:
        path   (str or Path): the file to write
        data   (array)      : the samples, written as float32
        delta  (float)      : [s] the sample interval
        b      (float)      : [s] the time of the first sample, finite
        little (bool)       : little-endian (True) or big-endian
        **keys              : further header values by name (the
                              FLOATS, INTS and CHARS tables)

    Returns:
        None. npts, e, depmin, depmax and depmen are computed from the
        samples and are what the file holds. One of them given as None
        is computed, as if it were left out, so npts=None is the length
        of the data. One given as anything else is accepted when it
        agrees with the computed value and refused when it does not:
        npts as int() takes it (5.0 and 5.9 agree with five samples),
        the floats to single precision, and a value int() or float()
        does not take, such as a NaN or an infinity for npts, agrees
        with none. nvhdr other than 6 or 7, iftype other than 1 and
        leven other than 1 are refused the same way. With no samples
        depmin, depmax and depmen are not computed, so not checked:
        they are written as given, like the keys the writer does not
        compute. A key the writer neither computes nor checks, given
        as None, is taken as not given: its word unset, b 0 and
        iztype 9. delta has no default, and None for it is refused
        like any value that is not a positive number. A value its
        word cannot hold is refused in one sentence naming the key,
        before the file is written: text float() or int() does not
        take, a NaN or an infinity for an integer word, a finite
        number beyond the range of its four-byte word, text that is
        not ASCII; e beyond its word, from b and delta that fit
        theirs, is refused naming b and delta. Text that reads as a
        number is written as that number. A NaN or an infinity for b
        is refused in one sentence naming it, before the file is
        written, since the time axis and e are computed from b. For
        any other float word the writer neither computes nor checks
        (depmin, depmax and depmen among them when there are no
        samples) a NaN or an infinity is written as SAC's unset value,
        -12345.0, which is how SAC says a value is not known, in the
        footer of header version 7 too; a finite value is written as
        given.
    '''
    x  = np.ascontiguousarray(np.asarray(data, dtype=np.float32).ravel())
    dt = _num(float, delta)
    if not (math.isfinite(dt) and dt > 0):
        raise SacError(f'delta {_show(delta)} is not a positive sample interval')
    given = b
    b     = 0.0 if b is None else _word('b', b)
    if not math.isfinite(b):
        raise SacError(f'b={_show(given)} is not a finite time of the first sample')
    ## a key given as None is left out, as if not given: a computed
    ## value is computed, any other word the writer does not check is
    ## its default or unset
    keys = {k: v for k, v in keys.items()
            if not (v is None and k not in ('nvhdr', 'iftype', 'leven')
                    and (k in FLOATS or k in INTS or k in CHARS))}
    flt = [UNDEF_F] * NFLOAT
    its = [UNDEF_I] * NINT
    txt = bytearray(b' ' * NCHAR)
    for k, (o, w) in CHARS.items():
        txt[o:o + w] = UNDEF_K.ljust(w).encode('ascii')
    ## what the samples give, and how far a given float may be from it:
    ## the rounding of b, delta and e to four bytes, and for the mean
    ## that of a sum of npts four-byte floats
    n    = len(x)
    calc = dict(npts=n, e=float(b) + (n - 1) * float(delta))
    span = dict(e=4 * (abs(float(b)) + abs(n - 1) * float(delta)))
    if n:
        calc.update(depmin=float(x.min()), depmax=float(x.max()),
                    depmen=float(x.mean()))
        amp = max(abs(calc['depmin']), abs(calc['depmax']))
        span.update(depmin=4 * amp, depmax=4 * amp, depmen=max(4, n) * amp)
    for k, c in calc.items():
        if k in keys and not (_num(int, keys[k]) == c if k == 'npts'
                              else abs(_num(float, keys[k]) - c) <= EPS * span[k]):
            raise SacError(f'{k}={keys[k]!r} is given and the samples give '
                           f'{c!r}; the writer computes {k}, so leave it out')
    for k, ok in (('nvhdr', (6, 7)), ('iftype', (ITIME,)), ('leven', (1,))):
        if k in keys and _num(int, keys[k]) not in ok:
            raise SacError(f'{k}={keys[k]!r} is given and this writer writes '
                           f'{" or ".join(str(v) for v in ok)} only, the '
                           f'evenly sampled time series')
    vals = dict(delta=float(delta), b=float(b), nvhdr=6, iftype=ITIME,
                leven=1, iztype=9)
    vals.update(keys)
    vals.update(calc)
    ## e, which the writer computes, names what it comes from when its
    ## word cannot hold it
    how = (f', which the writer computes as b + (npts - 1) delta from '
           f'b={b!r}, delta={dt!r} and npts={n},')
    for k, v in vals.items():
        if k in FLOATS:
            f = _word(k, v, how if k == 'e' else '')
            ## a NaN or an infinity the writer neither computes nor checks
            ## is unset, as SAC marks a value not known, in the footer too
            if k not in calc and not math.isfinite(f):
                f = vals[k] = UNDEF_F
            flt[FLOATS[k]] = f
        elif k in INTS:
            its[INTS[k]] = _word(k, v)
        elif k in CHARS:
            o, w = CHARS[k]
            s = _word(k, v)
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
    if int(vals['nvhdr']) == 7:
        out += struct.pack(bo + '%dd' % NFOOT,
                           *(float(vals.get(k, UNDEF_F)) for k in FOOT))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(out)

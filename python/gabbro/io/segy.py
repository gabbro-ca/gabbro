# SEG-Y from Python: the reader-writer pair behind the converter.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: implements SEG-Y rev 1 and rev 2, see docs/specs/segy-v1.md
'''
SEG-Y from Python: the reader-writer pair behind the converter.

Every byte decision here is stated in docs/specs/segy-v1.md, the
normative document, and tested in both directions by
tests/io/test_segy.py. This module speaks SEG-Y bytes and numpy
arrays only; the RSF and Zarr sides of a conversion live in
gabbro.io.convert, so no storage backend is imported here.

    import gabbro.io.segy as segy

    f = segy.open('line.sgy')
    f.data                 # (ntraces, ns), samples on the fast axis
    f.headers              # (ntraces, 88) int32, the header table rows
    f.reel                 # named binary reel header fields, a dict
    f.text()               # the 3,200-byte textual header, decoded

    segy.write('out.sgy', f.data, headers=f.headers, reel=f.reel,
               text=f.text_bytes)

The round trip above is byte-identical for every word the standard
allows; the spec's conversion-rules section says exactly which
nonconforming words are corrected instead of preserved.
'''
import builtins
import os
import struct
from pathlib import Path

import numpy as np

TEXT_LEN   = 3200
BIN_LEN    = 400
REEL_LEN   = TEXT_LEN + BIN_LEN
TRACE_HDR  = 240
ENDIAN_TAG = 16909060           # hex 01020304, reel bytes 3297-3300
ENDIAN_REV = 67305985           # hex 04030201: the file is byte-reversed
ENDIAN_PAIR = (33620995, 50594050)   # pair-swapped forms; refused
NS_CLIP    = 65535              # the most a 16-bit sample count holds

## the trace header table of the spec, one row per defined field:
## (name, first byte inside the 240-byte header, 1-based, width).
## every value is a two's complement integer except ns and dt, which
## rev 2 and SU's published header declare unsigned (UNSIGNED_ROWS),
## and every byte of the 240 has a row, so no trace header content can
## be dropped by construction. row k of a header table is TRACE_ROWS[k-1].
TRACE_ROWS = [
    ('tracl',   1, 4), ('tracr',   5, 4), ('fldr',    9, 4),
    ('tracf',  13, 4), ('ep',     17, 4), ('cdp',    21, 4),
    ('cdpt',   25, 4), ('trid',   29, 2), ('nvs',    31, 2),
    ('nhs',    33, 2), ('duse',   35, 2), ('offset', 37, 4),
    ('gelev',  41, 4), ('selev',  45, 4), ('sdepth', 49, 4),
    ('gdel',   53, 4), ('sdel',   57, 4), ('swdep',  61, 4),
    ('gwdep',  65, 4), ('scalel', 69, 2), ('scalco', 71, 2),
    ('sx',     73, 4), ('sy',     77, 4), ('gx',     81, 4),
    ('gy',     85, 4), ('counit', 89, 2), ('wevel',  91, 2),
    ('swevel', 93, 2), ('sut',    95, 2), ('gut',    97, 2),
    ('sstat',  99, 2), ('gstat', 101, 2), ('tstat', 103, 2),
    ('laga',  105, 2), ('lagb',  107, 2), ('delrt', 109, 2),
    ('muts',  111, 2), ('mute',  113, 2), ('ns',    115, 2),
    ('dt',    117, 2), ('gain',  119, 2), ('igc',   121, 2),
    ('igi',   123, 2), ('corr',  125, 2), ('sfs',   127, 2),
    ('sfe',   129, 2), ('slen',  131, 2), ('styp',  133, 2),
    ('stas',  135, 2), ('stae',  137, 2), ('tatyp', 139, 2),
    ('afilf', 141, 2), ('afils', 143, 2), ('nofilf', 145, 2),
    ('nofils', 147, 2), ('lcf',  149, 2), ('hcf',   151, 2),
    ('lcs',   153, 2), ('hcs',   155, 2), ('year',  157, 2),
    ('day',   159, 2), ('hour',  161, 2), ('minute', 163, 2),
    ('sec',   165, 2), ('timbas', 167, 2), ('trwf', 169, 2),
    ('grnors', 171, 2), ('grnofr', 173, 2), ('grnlof', 175, 2),
    ('gaps',  177, 2), ('otrav', 179, 2), ('cdpx',  181, 4),
    ('cdpy',  185, 4), ('iline', 189, 4), ('xline', 193, 4),
    ('spnum', 197, 4), ('spscal', 201, 2), ('tvunit', 203, 2),
    ('tcmant', 205, 4), ('tcexp', 209, 2), ('tcunit', 211, 2),
    ('device', 213, 2), ('tscal', 215, 2), ('stype', 217, 2),
    ('sedirv', 219, 2), ('sedirc', 221, 2), ('sediri', 223, 2),
    ('smmant', 225, 4), ('smexp', 229, 2), ('smunit', 231, 2),
    ('thn1', 233, 4), ('thn2', 237, 4),
]
TRACE_NAMES = {name: k for k, (name, _, _) in enumerate(TRACE_ROWS, start=1)}
UNSIGNED_ROWS = {'ns', 'dt'}

## the binary reel header rows of the spec: (name, first absolute
## byte, width, kind). kinds: i = two's complement, u = unsigned,
## f = ieee float, all big-endian on disk unless the file is reversed.
REEL_ROWS = [
    ('jobid',   3201, 4, 'i'), ('lino',    3205, 4, 'i'),
    ('reno',    3209, 4, 'i'), ('ntrpr',   3213, 2, 'i'),
    ('nart',    3215, 2, 'i'), ('hdt',     3217, 2, 'u'),
    ('dto',     3219, 2, 'i'), ('hns',     3221, 2, 'u'),
    ('nso',     3223, 2, 'i'), ('format',  3225, 2, 'i'),
    ('fold',    3227, 2, 'i'), ('tsort',   3229, 2, 'i'),
    ('vscode',  3231, 2, 'i'), ('hsfs',    3233, 2, 'i'),
    ('hsfe',    3235, 2, 'i'), ('hslen',   3237, 2, 'i'),
    ('hstyp',   3239, 2, 'i'), ('schn',    3241, 2, 'i'),
    ('hstas',   3243, 2, 'i'), ('hstae',   3245, 2, 'i'),
    ('htatyp',  3247, 2, 'i'), ('hcorr',   3249, 2, 'i'),
    ('bgrcv',   3251, 2, 'i'), ('rcvm',    3253, 2, 'i'),
    ('mfeet',   3255, 2, 'i'), ('polyt',   3257, 2, 'i'),
    ('vpol',    3259, 2, 'i'), ('xntrpr',  3261, 4, 'u'),
    ('xnart',   3265, 4, 'u'), ('xhns',    3269, 4, 'u'),
    ('xhdt',    3273, 8, 'f'), ('xdto',    3281, 8, 'f'),
    ('xnso',    3289, 4, 'u'), ('xfold',   3293, 4, 'u'),
    ('endian',  3297, 4, 'u'), ('rmajor',  3501, 1, 'u'),
    ('rminor',  3502, 1, 'u'), ('fixlen',  3503, 2, 'i'),
    ('ntext',   3505, 2, 'i'), ('maxtrh',  3507, 4, 'u'),
    ('htimbas', 3511, 2, 'i'), ('ntraces', 3513, 8, 'u'),
    ('traceoff', 3521, 8, 'u'), ('ntrailer', 3529, 4, 'i'),
]
REEL_NAMES = {name for name, _, _, _ in REEL_ROWS}

## reel byte ranges no revision assigns, absolute, inclusive: real
## files store vendor content there (epoch times, private
## bookkeeping), so nonzero content makes the reader carry the whole
## raw block (SegyFile.binhdr_needed) and nothing is ever dropped.
## trace headers have no such range: every byte has a row.
UNASSIGNED_REEL = [(3301, 3500), (3533, 3600)]

## format code -> (bytes per sample, decode kind). the RSF fate of
## each code is the converter's table, not this module's.
FORMATS = {
    1:  (4, 'ibm'), 2:  (4, 'i4'), 3:  (2, 'i2'), 5:  (4, 'f4'),
    6:  (8, 'f8'),  7:  (3, 'i3'), 8:  (1, 'i1'), 9:  (8, 'i8'),
    10: (4, 'u4'),  11: (2, 'u2'), 12: (8, 'u8'), 15: (3, 'u3'),
    16: (1, 'u1'),
}


class SegyError(Exception):
    pass


## ---- IBM floating point ----------------------------------------------

def ibm_to_ieee(words):
    '''IBM System/360 singles to float32, exactly.

    words is a uint32 array of the raw big-endian words. A normalized
    IBM single carries at most 24 significant bits, so the float64
    intermediate is exact, and the cast to float32 rounds nothing for
    a magnitude in float32's normal range. Below it the subnormal band
    keeps fewer bits, and above it there is no float32 at all; a word
    the cast would change is refused rather than rounded (spec,
    conversion rules).

    Returns (values float32, irregular int): irregular counts words
    the standard forbids (unnormalized fractions and dirty zeros),
    which read as their arithmetic value but cannot round-trip.
    '''
    words = np.asarray(words, dtype=np.uint32)
    sign = np.where(words >> 31 != 0, -1.0, 1.0)
    expo = ((words >> 24) & 0x7f).astype(np.int64) - 64
    frac = (words & 0xffffff).astype(np.float64) / 0x1000000
    val64 = sign * frac * np.power(16.0, expo, dtype=np.float64)

    nonzero = frac != 0
    dirty   = ~nonzero & (words != 0)
    unnorm  = nonzero & (frac < 1.0 / 16.0)
    irregular = int(np.count_nonzero(dirty | unnorm))

    big = nonzero & (np.abs(val64) >= 2.0 ** 128)
    if big.any():
        k = int(np.flatnonzero(big)[0])
        raise SegyError(
            f'IBM word {words.reshape(-1)[k]:#010x} is outside IEEE '
            f'single range and cannot convert without loss')
    val32 = val64.astype(np.float32)
    lost  = nonzero & (val32.astype(np.float64) != val64)
    if lost.any():
        k = int(np.flatnonzero(lost)[0])
        raise SegyError(
            f'IBM word {words.reshape(-1)[k]:#010x} is '
            f'{float(val64.reshape(-1)[k]):.9g}, which float32 cannot hold '
            f'exactly: its subnormal band keeps fewer than 24 bits')
    return val32, irregular


def ieee_to_ibm(values):
    '''float32 values to normalized IBM System/360 single words.

    The unique normalized form is emitted, rounding half to even when
    hex alignment needs more than 24 fraction bits; a value that came
    from a normalized IBM word never rounds, which is what makes the
    read-write round trip byte-identical. Zero of either sign becomes
    the all-zero word. NaN and infinity have no IBM form and raise.
    '''
    values = np.asarray(values, dtype=np.float32)
    if not np.isfinite(values).all():
        raise SegyError('NaN and infinity have no IBM form; '
                        'clean the data or write format=5 (IEEE)')
    v = values.astype(np.float64)
    m, p = np.frexp(np.abs(v))          # |v| = m * 2^p, m in [0.5, 1)
    expo = -((-p) // 4)                 # ceil(p / 4)
    frac = np.ldexp(m, p - 4 * expo)    # v / 16^expo, in [1/16, 1)
    f24 = np.rint(frac * 0x1000000).astype(np.int64)
    carry = f24 == 0x1000000            # rounded up across a hex digit
    f24[carry] = 0x100000
    expo = expo + carry
    zero = v == 0.0
    expo = np.where(zero, np.int64(-64), expo)
    f24 = np.where(zero, np.int64(0), f24)
    sign = (np.signbit(values) & ~zero).astype(np.uint32)
    return ((sign << 31) | ((expo + 64).astype(np.uint32) << 24)
            | f24.astype(np.uint32))


## ---- text headers ----------------------------------------------------

def _looks_ebcdic(raw):
    '''EBCDIC or ASCII, settled by which decoding is more printable.

    The card marker settles the common case: an EBCDIC textual header
    starts its cards with C (0xC3), an ASCII one with 0x43. When
    neither leads, the count of printable characters under each
    decoding decides.
    '''
    if raw[:1] == b'\xc3':
        return True
    if raw[:1] == b'C':
        return False
    printable_ascii  = sum(32 <= b < 127 for b in raw)
    printable_ebcdic = sum(32 <= ord(c) < 127 for c in raw.decode('cp037'))
    return printable_ebcdic > printable_ascii


def decode_text(raw, ebcdic):
    '''one 3,200-byte record as 40 lines of 80 columns.'''
    text = raw.decode('cp037' if ebcdic else 'latin-1')
    return '\n'.join(text[i:i + 80].rstrip() for i in range(0, len(text), 80))


def encode_text(text, ebcdic):
    '''40 lines back to one 3,200-byte record, the inverse of decode.'''
    lines = text.split('\n')
    if len(lines) > 40:
        raise SegyError(f'a textual header holds 40 lines of 80 columns; '
                        f'got {len(lines)} lines')
    for line in lines:
        if len(line) > 80:
            raise SegyError(f'a textual header line is 80 columns; '
                            f'got {len(line)}: {line[:30]}...')
    lines += [''] * (40 - len(lines))
    flat = ''.join(line.ljust(80) for line in lines)
    try:
        return flat.encode('cp037' if ebcdic else 'latin-1')
    except UnicodeEncodeError as exc:
        raise SegyError(f'textual header holds a character with no '
                        f'{"EBCDIC" if ebcdic else "latin-1"} '
                        f'encoding: {exc}') from None


def _is_endtext(raw):
    '''does this 3,200-byte record hold only an EndText stanza header?'''
    for ebcdic in (False, True):
        text = raw.decode('cp037' if ebcdic else 'latin-1')
        body = text.replace('\r', '').replace('\n', '').replace('\x00', ' ')
        body = body.strip().lower().replace(' ', '')
        if body in ('((endtext))', '((seg:endtext))'):
            return True
    return False


## ---- reading ---------------------------------------------------------

def _decode_reel(block, little):
    '''the 400-byte binary reel header as a name -> value dict.'''
    bo = '<' if little else '>'
    out = {}
    for name, first, width, kind in REEL_ROWS:
        off = first - 3201
        raw = block[off:off + width]
        if kind == 'f':
            val = float(np.frombuffer(raw, dtype=f'{bo}f8')[0])
        elif width == 1:
            val = raw[0]
        else:
            val = int.from_bytes(raw, 'little' if little else 'big',
                                 signed=(kind == 'i'))
        out[name] = val
    return out


def _row_view(raw, off, width, little, signed=True):
    '''one header-table column: a strided view into the raw trace
    headers, (ntraces, 240) uint8, decoded to int64.'''
    bo = '<' if little else '>'
    letter = 'i' if signed else 'u'
    n = raw.shape[0]
    view = np.ndarray(shape=(n,), dtype=f'{bo}{letter}{width}',
                      buffer=raw, offset=off,
                      strides=(raw.strides[0],))
    return view.astype(np.int64)


def _decode_trace_headers(raw, little):
    '''(ntraces, 240) raw bytes to the (ntraces, 88) int32 table.'''
    n = raw.shape[0]
    out = np.zeros((n, len(TRACE_ROWS)), dtype=np.int32)
    for k, (name, first, width) in enumerate(TRACE_ROWS):
        out[:, k] = _row_view(raw, first - 1, width, little,
                              signed=name not in UNSIGNED_ROWS)
    return out


def _encode_trace_headers(table, ntraces):
    '''the (ntraces, 88) int32 table back to (ntraces, 240) bytes,
    big-endian, unassigned bytes zero.'''
    table = np.asarray(table)
    if table.ndim != 2 or table.shape[1] != len(TRACE_ROWS):
        raise SegyError(f'a header table has {len(TRACE_ROWS)} rows per '
                        f'trace; got shape {table.shape}')
    if table.shape[0] != ntraces:
        raise SegyError(f'header table holds {table.shape[0]} traces, '
                        f'the data holds {ntraces}')
    raw = np.zeros((ntraces, TRACE_HDR), dtype=np.uint8)
    for k, (name, first, width) in enumerate(TRACE_ROWS):
        col = table[:, k].astype(np.int64)
        off = first - 1
        if name in UNSIGNED_ROWS:
            lo, hi = 0, (1 << (8 * width)) - 1
        else:
            lo, hi = -(1 << (8 * width - 1)), (1 << (8 * width - 1)) - 1
        bad = (col > hi) | (col < lo)
        if bad.any():
            t = int(np.flatnonzero(bad)[0])
            raise SegyError(f'trace {t + 1}: header {name} holds '
                            f'{int(col[t])}, outside its {width}-byte '
                            f'{"unsigned " if lo == 0 else ""}field')
        enc = col.astype(f'>{"u" if lo == 0 else "i"}{width}')
        raw[:, off:off + width] = enc.view(np.uint8).reshape(ntraces, width)
    return raw


def _decode_samples(raw, fmt, little):
    '''(ntraces, ns * esize) raw bytes to a (ntraces, ns) array.'''
    esize, kind = FORMATS[fmt]
    n, width = raw.shape
    ns = width // esize
    bo = '<' if little else '>'
    flat = np.ascontiguousarray(raw)
    if kind == 'ibm':
        words = flat.view(f'{bo}u4').astype(np.uint32)
        vals, irregular = ibm_to_ieee(words)
        return vals.reshape(n, ns), irregular
    if kind in ('i3', 'u3'):
        b = flat.reshape(n * ns, 3).astype(np.int64)
        if little:
            b = b[:, ::-1]
        val = (b[:, 0] << 16) | (b[:, 1] << 8) | b[:, 2]
        if kind == 'i3':
            val = np.where(val >= 1 << 23, val - (1 << 24), val)
        return val.astype(np.int32).reshape(n, ns), 0
    vals = flat.view(f'{bo}{kind}').reshape(n, ns)
    if kind in ('i2', 'i1', 'u2'):
        return vals.astype(np.int32), 0
    if kind == 'u1':
        return vals.astype(np.uint8), 0
    return vals.astype(vals.dtype.newbyteorder('=')), 0


def _encode_samples(data, fmt):
    '''a (ntraces, ns) array to big-endian sample bytes, refusing a
    value the format cannot carry (spec, refusals).'''
    esize, kind = FORMATS[fmt]
    if kind == 'ibm':
        return ieee_to_ibm(data.astype(np.float32)).astype('>u4').tobytes()
    if kind in ('f4', 'f8'):
        return data.astype(f'>{kind}').tobytes()
    vals = np.asarray(data)
    if not np.issubdtype(vals.dtype, np.integer):
        if not np.equal(np.mod(vals, 1), 0).all():
            raise SegyError(f'format {fmt} is an integer format and the '
                            f'data holds non-integers; write format=1 '
                            f'or format=5 instead')
    ## the range test runs on the values as they are, as python
    ## integers: an unsigned sample at or above 2^63 has no int64, and
    ## a cast to int64 before the test wrapped it negative.
    signed = kind[0] == 'i'
    bits = 8 * esize
    lo = -(1 << (bits - 1)) if signed else 0
    hi = (1 << (bits - 1)) - 1 if signed else (1 << bits) - 1
    if int(vals.min()) < lo or int(vals.max()) > hi:
        raise SegyError(f'a sample is outside the {lo}..{hi} of '
                        f'format {fmt}')
    if kind == 'u8':
        return vals.astype('>u8').tobytes()
    vals = vals.astype(np.int64)
    if kind in ('i3', 'u3'):
        u = np.where(vals < 0, vals + (1 << 24), vals)
        out = np.empty(vals.shape + (3,), dtype=np.uint8)
        out[..., 0] = (u >> 16) & 0xff
        out[..., 1] = (u >> 8) & 0xff
        out[..., 2] = u & 0xff
        return out.tobytes()
    return vals.astype(f'>{kind}').tobytes()


class SegyFile:
    '''one SEG-Y file, parsed on open, samples decoded lazily.

    Attributes mirror the spec: reel is the named binary header
    fields, headers the (ntraces, 88) int32 table, data the samples
    as (ntraces, ns) with samples on the fast axis. text_bytes and
    xtext_bytes hold the raw prose records; text() decodes.
    '''

    def __init__(self, path, endian=None, ns=None):
        self.path = Path(path)
        self.ns_given = ns
        ## opened before it is measured: a folder, or a file we may
        ## not read, is refused as that and not as a short file (#395)
        with builtins.open(self.path, 'rb') as fh:
            size = os.fstat(fh.fileno()).st_size
            if size < REEL_LEN:
                raise SegyError(f'{path}: {size} bytes is shorter than '
                                f'the 3,600-byte reel header')
            head = fh.read(REEL_LEN)
        self.text_bytes = head[:TEXT_LEN]
        block = head[TEXT_LEN:]
        self.binhdr = block

        self._settle_endian(block, endian)
        self.reel = _decode_reel(block, self.little)
        self._settle_revision()
        ## a rev 2 field is interpreted only when the file declares
        ## rev 2; real rev 0 files store vendor values in those bytes
        ## (spec, the reel table note). the bytes still ride the reel
        ## dict and the binhdr either way.
        self.rev2 = self.revision >= (2, 0)
        ## vendor content in the rowless ranges: carry the raw block
        ## so nothing can be dropped (spec, the three header kinds).
        self.binhdr_needed = any(
            any(block[first - 3201:last - 3200])
            for first, last in UNASSIGNED_REEL)
        self.ebcdic = _looks_ebcdic(self.text_bytes)

        fmt = self.reel['format']
        if fmt == 4:
            raise SegyError(f'{path}: data sample format code 4 '
                            f'(fixed point with gain) is obsolete '
                            f'since rev 1 and has no lossless meaning')
        if fmt not in FORMATS:
            swapped = int.from_bytes(
                block[24:26], 'big' if self.little else 'little')
            hint = (f'; read the other way it is {swapped}, so try '
                    f'endian=' + ('big' if self.little else 'little')
                    ) if swapped in FORMATS else ''
            raise SegyError(f'{path}: data sample format code {fmt} is '
                            f'not one the standard defines{hint}')
        self.format = fmt
        self.esize = FORMATS[fmt][0]

        if self.rev2 and self.reel['maxtrh'] != 0:
            raise SegyError(f'{path}: {self.reel["maxtrh"]} additional '
                            f'trace headers per trace (rev 2); not yet '
                            f'implemented')
        if self.rev2 and self.reel['ntrailer'] != 0:
            raise SegyError(f'{path}: {self.reel["ntrailer"]} data '
                            f'trailer records (rev 2); not yet '
                            f'implemented')

        self._read_xtext()
        self._settle_geometry(size)

        self.ibm_irregular = 0
        self._data = None
        self._headers = None

    ## ---- the parse, piece by piece -----------------------------------

    def _settle_endian(self, block, endian):
        if endian not in (None, 'big', 'little'):
            raise SegyError(f"endian= takes 'big' or 'little', "
                            f"not {endian!r}")
        tag = int.from_bytes(block[3297 - 3201:3301 - 3201], 'big')
        if tag in ENDIAN_PAIR or int.from_bytes(
                block[3297 - 3201:3301 - 3201], 'little') in ENDIAN_PAIR:
            raise SegyError(f'{self.path}: the byte-order constant says '
                            f'this file is pair-swapped; not supported')
        ## what settled the order rides the file, so a converter can say
        ## when the answer was a reading of the format code and not a
        ## statement in the file (spec, byte order).
        self.endian_from = 'format'
        if endian is not None:
            self.little = endian == 'little'
            self.endian_from = 'given'
            return
        if tag == ENDIAN_TAG:
            self.little = False
            self.endian_from = 'constant'
            return
        if tag == ENDIAN_REV:
            self.little = True
            self.endian_from = 'constant'
            return
        ## no constant: a format code that only reads sensibly one way
        ## settles it (spec, byte order).
        fmt_big    = int.from_bytes(block[24:26], 'big')
        fmt_little = int.from_bytes(block[24:26], 'little')
        if fmt_big in FORMATS:
            self.little = False
        elif fmt_little in FORMATS:
            self.little = True
        else:
            self.little = False
        if fmt_big in FORMATS and fmt_little in FORMATS:
            ## both plausible (a small code whose swap is also small):
            ## big-endian wins, as the standard mandates writing it.
            self.little = False

    def _settle_revision(self):
        major, minor = self.reel['rmajor'], self.reel['rminor']
        if (major == 0 and minor in (1, 2)) or (major > 2 and minor <= 2):
            ## a rev 1 writer on a little-endian machine put the pair
            ## in the wrong order; read it as it was meant. rev 1.0 is
            ## then the bytes 0, 1 and rev 2.0 the bytes 0, 2, and no
            ## revision 0.1 or 0.2 was published.
            major, minor = minor, major
        self.revision = (major, minor)

    def _read_xtext(self):
        '''the extended textual records, raw, per ntext (spec).'''
        self.xtext_bytes = []
        ntext = self.reel['ntext']
        if ntext == 0:
            return
        with builtins.open(self.path, 'rb') as fh:
            fh.seek(REEL_LEN)
            if ntext > 0:
                for _ in range(ntext):
                    rec = fh.read(TEXT_LEN)
                    if len(rec) < TEXT_LEN:
                        raise SegyError(f'{self.path}: ends inside its '
                                        f'extended textual header')
                    self.xtext_bytes.append(rec)
                return
            if ntext != -1:
                raise SegyError(f'{self.path}: ntext={ntext}; the '
                                f'standard allows a count, 0, or -1')
            while True:
                rec = fh.read(TEXT_LEN)
                if len(rec) < TEXT_LEN:
                    raise SegyError(f'{self.path}: ntext=-1 but no '
                                    f'EndText record before the file '
                                    f'ends')
                self.xtext_bytes.append(rec)
                if _is_endtext(rec):
                    return

    def _settle_geometry(self, size):
        ns = (self.reel['xhns'] if self.rev2 else 0) or self.reel['hns']
        where = 'the reel header'
        offset = REEL_LEN + TEXT_LEN * len(self.xtext_bytes)
        if self.rev2 and self.reel['traceoff']:
            if self.reel['traceoff'] < offset:
                raise SegyError(f'{self.path}: traceoff='
                                f'{self.reel["traceoff"]} points inside '
                                f'the reel header')
            offset = self.reel['traceoff']
        if ns <= 0 and size >= offset + TRACE_HDR:
            ## no reel sample count: the first trace header's ns row
            ## serves, per the varying-length reading of the standard.
            with builtins.open(self.path, 'rb') as fh:
                fh.seek(offset + 115 - 1)
                raw = fh.read(2)
            ns = int.from_bytes(raw, 'little' if self.little else 'big')
            where = 'the first trace header'
        given = self.ns_given
        if given is not None:
            ## ns= is the length a 16-bit count cannot state: a count
            ## of 65535 (clipped) or none agrees with it, any other
            ## count that differs is the file's own statement and wins
            ## no argument (spec, sample counts above 65535).
            if isinstance(given, bool) or not isinstance(given, int) \
                    or given <= 0:
                raise SegyError(f'ns= takes a positive whole number of '
                                f'samples, not {given!r}')
            if ns > 0 and ns != given and not (ns == NS_CLIP
                                               and given > NS_CLIP):
                raise SegyError(
                    f'{self.path}: {where} states {ns} samples a trace '
                    f'and ns= gives {given}; ns= is for traces longer '
                    f'than the 65535 a 16-bit count holds, so leave it '
                    f'out for this file')
            ns = given
        if ns <= 0:
            if size < offset + TRACE_HDR:
                raise SegyError(f'{self.path}: no traces and no sample '
                                f'count')
            raise SegyError(f'{self.path}: neither the reel header '
                            f'nor the first trace states a sample '
                            f'count')
        self.ns = ns
        self.offset = offset
        block = TRACE_HDR + ns * self.esize
        body = size - offset
        if body % block != 0 and given is not None:
            raise SegyError(
                f'{self.path}: {body} bytes of traces is not a whole '
                f'number of {block}-byte trace records (ns={ns} samples '
                f'of {self.esize} bytes each); the file is truncated, '
                f'or ns= is not its length')
        if body % block != 0 and ns == NS_CLIP:
            raise SegyError(
                f'{self.path}: {where} states 65535 samples a trace, '
                f'the most its 16 bits hold, and {body} bytes of traces '
                f'are not whole records of that ({block} bytes each); '
                f'a rev 0 or rev 1 writer clips a longer trace\'s count '
                f'at 65535, so unless the file is truncated give ns=, '
                f'the samples of each trace (its length over the '
                f'interval); "Sample counts above 65535" in the SEG-Y '
                f'header convention says how to find it')
        if body % block != 0:
            raise SegyError(
                f'{self.path}: {body} bytes of traces is not a whole '
                f'number of {block}-byte trace records ({ns} samples of '
                f'{self.esize} bytes each); the file is truncated, or '
                f'its traces vary in length, which RSF cannot hold')
        self.ntraces = body // block
        stated = self.reel['ntraces'] if self.rev2 else 0
        if stated and stated != self.ntraces:
            raise SegyError(f'{self.path}: the reel header states '
                            f'{stated} traces, the file holds '
                            f'{self.ntraces}')
        if self.ntraces == 0:
            raise SegyError(f'{self.path}: no traces')

    ## ---- the payload --------------------------------------------------

    def _raw(self):
        block = TRACE_HDR + self.ns * self.esize
        raw = np.memmap(self.path, dtype=np.uint8, mode='r',
                        offset=self.offset,
                        shape=(self.ntraces, block))
        return raw

    @property
    def headers(self):
        if self._headers is None:
            raw = self._raw()[:, :TRACE_HDR]
            self._headers = _decode_trace_headers(
                np.ascontiguousarray(raw), self.little)
            ns_col = self._headers[:, TRACE_NAMES['ns'] - 1]
            ## a row of 65535 is a clipped count, and agrees with any
            ## length above it (spec, sample counts above 65535)
            clip = NS_CLIP if self.ns > NS_CLIP else self.ns
            varying = (ns_col != 0) & (ns_col != self.ns) & (ns_col != clip)
            if varying.any():
                t = int(np.flatnonzero(varying)[0])
                raise SegyError(
                    f'{self.path}: trace {t + 1} states '
                    f'{int(ns_col[t])} samples where the file is laid '
                    f'out for {self.ns}; varying trace lengths cannot '
                    f'fill a hypercube')
            ## a file laid out for 65535 that is really of longer
            ## traces reads sample bytes where the next header's count
            ## is; they can read 0, which alone would pass. a count of
            ## 65535 may be clipped, so there every row must say the
            ## same: all 65535, or all 0.
            if self.ns == NS_CLIP and self.ns_given is None:
                mixed = (ns_col != ns_col[0])
                if mixed.any():
                    t = int(np.flatnonzero(mixed)[0])
                    raise SegyError(
                        f'{self.path}: trace {t + 1} states '
                        f'{int(ns_col[t])} samples and trace 1 states '
                        f'{int(ns_col[0])}, in a file laid out for 65535, '
                        f'the most a 16-bit count holds; a file of longer '
                        f'traces read as 65535 takes sample bytes for '
                        f'those headers, so give ns=, the samples of each '
                        f'trace, if its traces are longer; "Sample counts '
                        f'above 65535" in the SEG-Y header convention says '
                        f'how to find it')
        return self._headers

    @property
    def data(self):
        if self._data is None:
            raw = self._raw()[:, TRACE_HDR:]
            self._data, self.ibm_irregular = _decode_samples(
                np.ascontiguousarray(raw), self.format, self.little)
        return self._data

    def text(self):
        return decode_text(self.text_bytes, self.ebcdic)

    def xtext(self):
        return [decode_text(rec, self.ebcdic) for rec in self.xtext_bytes]

    def __repr__(self):
        return (f'<SegyFile {self.path.name} ntraces={self.ntraces} '
                f'ns={self.ns} format={self.format} '
                f'rev={self.revision[0]}.{self.revision[1]} '
                f'{"little" if self.little else "big"}-endian>')


def open(path, endian=None, ns=None):
    '''open a SEG-Y file; the headers parse now, samples decode lazily.
    ns gives the samples of each trace for a file whose 16-bit counts
    are clipped at 65535 (spec, sample counts above 65535).'''
    return SegyFile(path, endian=endian, ns=ns)


## ---- writing ---------------------------------------------------------

def _default_text(ntraces, ns, hdt, fmt):
    '''a fresh 40-card textual header when the caller supplies none.'''
    pkg = __name__.split('.')[0]
    cards = [
        f'C 1 SEG-Y written by {pkg}',
        f'C 2 TRACES: {ntraces}  SAMPLES/TRACE: {ns}',
        f'C 3 SAMPLE INTERVAL: {hdt} MICROSECONDS  FORMAT CODE: {fmt}',
        'C 4 ALL HEADER VALUES BIG-ENDIAN PER SEG-Y REV 1',
    ]
    cards += [f'C{k:2d}' for k in range(len(cards) + 1, 39)]
    cards += ['C39 SEG Y REV1', 'C40 END TEXTUAL HEADER']
    return '\n'.join(cards)


def _encode_reel(reel, fmt, ns, ntraces, nxtext, binhdr=None):
    '''the 400-byte binary reel header, big-endian: the carried raw
    block when there is one (its rowless vendor bytes survive), then
    every named field placed on its bytes, the structural fields
    derived, not copied (spec, the three header kinds).'''
    fields = dict(reel or {})
    for name in fields:
        if name not in REEL_NAMES:
            raise SegyError(f'{name} is not a binary reel header field '
                            f'the spec names')
    if binhdr is not None and len(binhdr) != BIN_LEN:
        raise SegyError(f'a carried binary reel block is exactly '
                        f'{BIN_LEN} bytes; got {len(binhdr)}')
    block = bytearray(binhdr) if binhdr is not None \
        else bytearray(BIN_LEN)
    fields['format'] = fmt
    ## the revision is written as read (a rev 0 file stays rev 0);
    ## a cube with no revision keys is a fresh write and gets rev 1.
    fields.setdefault('rmajor', 1)
    fields.setdefault('rminor', 0)
    rev2 = fields['rmajor'] >= 2
    ## the sample count: whatever the given fields already state
    ## correctly is kept byte for byte; otherwise it is derived, into
    ## hns when it fits and into the rev 2 field when it does not
    ## (which promotes the file to rev 2). under rev 0/1 the xhns
    ## bytes are vendor content and are never touched by derivation.
    stated = (fields.get('xhns') if rev2 else 0) or fields.get('hns')
    if stated != ns:
        fields['hns'] = ns if ns <= 0xffff else 0
        if ns > 0xffff:
            fields['xhns'] = ns
            if fields['rmajor'] < 2:
                fields['rmajor'], fields['rminor'] = 2, 0
        elif rev2:
            fields['xhns'] = 0
    fields['ntext'] = nxtext
    if fields['rmajor'] >= 2:
        ## every field is written big-endian, so a rev 2 file says so
        ## with the constant (rev 2.1, bytes 3297-3300) and needs no
        ## guess from its format code; a carried value is replaced,
        ## since it described the file read, not this one.
        fields['endian'] = ENDIAN_TAG
        if fields.get('ntraces'):
            fields['ntraces'] = ntraces
        if fields.get('ntraces') or fields.get('traceoff'):
            fields['traceoff'] = REEL_LEN + TEXT_LEN * nxtext
    for name, first, width, kind in REEL_ROWS:
        val = fields.get(name, 0)
        off = first - 3201
        if kind == 'f':
            ## struct, not a numpy scalar astype: a scalar carries no
            ## byte order, so .astype('>f8') is a silent no-op and
            ## wrote these two fields native-endian until a real
            ## vendor file put nonzero bytes here.
            block[off:off + 8] = struct.pack('>d', float(val))
            continue
        try:
            block[off:off + width] = int(val).to_bytes(
                width, 'big', signed=(kind == 'i'))
        except OverflowError:
            raise SegyError(f'reel field {name}={val} does not fit its '
                            f'{width}-byte field') from None
    return bytes(block)


def _minimal_headers(ntraces, ns, hdt, delrt=0, tscal=0):
    '''the minimal header table for a cube with no table: trace
    numbers, trid, ns, dt, delrt and its tscal (spec, the three
    header kinds). ns and dt are unsigned two-byte rows.'''
    table = np.zeros((ntraces, len(TRACE_ROWS)), dtype=np.int32)
    seq = np.arange(1, ntraces + 1, dtype=np.int32)
    table[:, TRACE_NAMES['tracl'] - 1] = seq
    table[:, TRACE_NAMES['tracr'] - 1] = seq
    table[:, TRACE_NAMES['trid'] - 1] = 1
    table[:, TRACE_NAMES['ns'] - 1] = ns if ns <= 0xffff else 0
    table[:, TRACE_NAMES['dt'] - 1] = hdt if 0 <= hdt <= 0xffff else 0
    table[:, TRACE_NAMES['delrt'] - 1] = delrt
    table[:, TRACE_NAMES['tscal'] - 1] = tscal
    return table


def _derived_rows(table, ns, usec):
    '''the ns and dt rows of a carried header table, derived as the
    reel's hns and hdt are (spec, the three header kinds): a row that
    states nothing (zero) or the value written is kept byte for byte,
    and a row that states another value is set to the sample count of
    the data and to the interval given, in microseconds, or to zero
    when that does not fit the row's two bytes. with no interval
    given (usec of zero) the dt rows are the only statement of one
    and are left as they are. the caller's table is not changed.'''
    table = np.asarray(table, dtype=np.int32)
    if table.ndim != 2 or table.shape[1] != len(TRACE_ROWS):
        return table
    want = {'ns': ns if ns <= 0xffff else 0}
    if usec:
        whole = float(usec).is_integer() and 0 < usec <= 0xffff
        want['dt'] = int(usec) if whole else 0
    fresh = False
    for name, val in want.items():
        k = TRACE_NAMES[name] - 1
        stale = (table[:, k] != 0) & (table[:, k] != val)
        if stale.any():
            if not fresh:
                table, fresh = table.copy(), True
            table[stale, k] = val
    return table


def write(path, data, headers=None, reel=None, text=None, xtext=None,
          fmt=None, ebcdic=True, binhdr=None):
    '''write one SEG-Y file, big-endian, rev 1 unless the reel fields
    say otherwise.

    data is (ntraces, ns), samples on the fast axis. headers is the
    (ntraces, 92) int32 table, or None for the minimal table; its ns
    and dt rows are derived from the data and the reel's interval
    where they state another value (_derived_rows). reel
    holds named binary header fields to carry (structural ones are
    derived and win); binhdr is a carried 400-byte raw block whose
    rowless vendor bytes are kept underneath the named fields. text
    is the 3,200-byte record as bytes, or a string to encode, or
    None for a fresh header. xtext is a list of 3,200-byte records
    or strings. fmt is the format code; None means the format the
    reel says it was read with, else 5 (IEEE) for float data, 2 for
    signed ints, 16 for uint8: code 1 (IBM) rounds a float32 no IBM
    word holds, so it is written only when read or asked for.
    '''
    data = np.asarray(data)
    if data.ndim != 2:
        raise SegyError(f'data must be (ntraces, ns); got shape '
                        f'{data.shape}')
    ntraces, ns = data.shape
    if ntraces == 0 or ns == 0:
        raise SegyError('refusing to write a SEG-Y file with no traces')

    if fmt is None:
        named = {'uint8': 16, 'float64': 6, 'int64': 9, 'uint32': 10,
                 'uint64': 12, 'uint16': 11, 'int16': 3, 'int8': 8}
        read  = (reel or {}).get('format')
        if read in FORMATS:
            fmt = read
        elif data.dtype.name in named:
            fmt = named[data.dtype.name]
        elif np.issubdtype(data.dtype, np.integer):
            fmt = 2
        else:
            fmt = 5
    if fmt not in FORMATS:
        raise SegyError(f'format code {fmt} is not one the standard '
                        f'defines')

    reel = dict(reel or {})
    hdt = reel.get('hdt', 0)

    if headers is None:
        headers = _minimal_headers(ntraces, ns, hdt)
    else:
        rev2 = reel.get('rmajor', 1) >= 2
        headers = _derived_rows(headers, ns,
                                (reel.get('xhdt', 0) if rev2 else 0) or hdt)
    headers = np.asarray(headers, dtype=np.int32)
    hdr_bytes = _encode_trace_headers(headers, ntraces)

    xrecs = []
    for rec in (xtext or []):
        if isinstance(rec, str):
            rec = encode_text(rec, ebcdic)
        if len(rec) != TEXT_LEN:
            raise SegyError(f'an extended textual record is exactly '
                            f'{TEXT_LEN} bytes; got {len(rec)}')
        xrecs.append(rec)

    if text is None:
        text = _default_text(ntraces, ns, hdt, fmt)
    if isinstance(text, str):
        text = encode_text(text, ebcdic)
    if len(text) != TEXT_LEN:
        raise SegyError(f'the textual header is exactly {TEXT_LEN} '
                        f'bytes; got {len(text)}')

    block = _encode_reel(reel, fmt, ns, ntraces, len(xrecs), binhdr)
    samples = _encode_samples(data, fmt)
    esize = FORMATS[fmt][0]

    with builtins.open(path, 'wb') as fh:
        fh.write(text)
        fh.write(block)
        for rec in xrecs:
            fh.write(rec)
        ## interleave headers and samples trace by trace without
        ## holding a second copy of the samples.
        view = np.frombuffer(samples, dtype=np.uint8)
        view = view.reshape(ntraces, ns * esize)
        out = np.empty((ntraces, TRACE_HDR + ns * esize), dtype=np.uint8)
        out[:, :TRACE_HDR] = hdr_bytes
        out[:, TRACE_HDR:] = view
        fh.write(out.tobytes())

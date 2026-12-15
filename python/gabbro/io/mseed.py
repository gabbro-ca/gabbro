# miniSEED from Python: the data records of versions 2 and 3, read only.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: implements miniSEED 2 and 3 data records, see docs/specs/mseed-v1.md
'''
miniSEED from Python: the data records of versions 2 and 3, read only.

A miniSEED file is a sequence of independent records, each holding
the samples of one channel over a span of time. This module reads the
records, joins each channel's records into series where they are
contiguous, and never across a gap or an overlap: a channel with a
gap comes back as two series, or as one with read(path, fill=value),
the gap's samples set to the value. It was written from the published
format descriptions (the FDSN SEED manual, version 2.4, chapter 8 and
appendix B, and the FDSN miniSEED 3 specification), and no ObsPy,
libmseed or other reader's source was consulted. docs/specs/mseed-v1.md
states what is read and every refusal.

    from gabbro.io import mseed

    for tr in mseed.read('day.mseed'):
        tr.id               # 'NET.STA.LOC.CHA'
        tr.start            # numpy datetime64[ns], the first sample, UTC
        tr.d                # [s] sample interval
        tr.data             # the samples: int16, int32, float32 or float64
        tr.notes            # sentences about the series, for stderr

Version 2: the fixed section of the data header in either byte order,
blockettes 1000 (required), 1001 and 100, and the encodings int16,
int32, float32, float64, Steim-1 and Steim-2 in the word order
blockette 1000 states. Version 3: the 40-byte header, the source
identifier, and the same encodings. Steim frames are decoded with
numpy over many records at once, not one sample at a time.
'''
import datetime
import fnmatch
import functools
import struct
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

import numpy as np

## the encodings read: code -> (name, numpy kind, bytes per sample);
## the steim codes have no fixed size
ENCODINGS = {
    1:  ('int16',   'i2', 2),
    3:  ('int32',   'i4', 4),
    4:  ('float32', 'f4', 4),
    5:  ('float64', 'f8', 8),
    10: ('steim1',  'i4', 0),
    11: ('steim2',  'i4', 0),
}
## names of the codes refused, for the sentence that refuses them
REFUSED = {
    0:   'text',
    2:   '24-bit integers',
    12:  'GEOSCOPE 24-bit',
    13:  'GEOSCOPE 16-bit gain ranged (3-bit exponent)',
    14:  'GEOSCOPE 16-bit gain ranged (4-bit exponent)',
    15:  'US National Network compression',
    16:  'CDSN 16-bit gain ranged',
    17:  'Graefenberg 16-bit gain ranged',
    18:  'IPG Strasbourg 16-bit gain ranged',
    19:  'Steim-3',
    30:  'SRO',
    31:  'HGLP',
    32:  'DWWSSN gain ranged',
    33:  'RSTN 16-bit gain ranged',
    100: 'opaque',
}
FRAME   = 64                        # [byte] a steim frame, 16 words
BLOCK   = 1 << 16                   # steim frames decoded at once
V3_HEAD = 40                        # [byte] the fixed header of version 3
YEARS   = (1900, 2100)              # the years that settle a byte order
RATE    = 1e-6                      # relative: rates this close are one
LEAP    = 1000000000                # [ns] a leap second
EPOCH   = datetime.date(1970, 1, 1).toordinal()


class MseedError(ValueError):
    pass


def fail(msg):
    raise MseedError(msg)


@dataclass
class Trace:
    '''one contiguous series of one channel, or one joined across
    gaps whose samples were filled (read with fill).'''
    id:       str                   # NET.STA.LOC.CHA
    start:    np.datetime64         # [ns] the first sample, UTC
    d:        float                 # [s] sample interval
    data:     np.ndarray            # the samples, in time order
    version:  int = 2               # the miniSEED version of the records
    encoding: str = ''              # the encodings met, comma separated
    drift:    float = 0.0           # [s] largest record time off the grid
    after:    np.datetime64 = None  # [ns] where the last record's samples end
    stray:    tuple = None          # (byte, [ns] start, [s] offset) of the
                                    # first record over a sample off the grid
    gaps:     list = field(default_factory=list)
                                    # (first sample, count) of each gap
                                    # filled, read with fill
    notes:    list = field(default_factory=list)


@dataclass
class _Rec:
    '''what the scan keeps of one record.'''
    pos:   int                      # [byte] the record's offset in the file
    sid:   str                      # NET.STA.LOC.CHA
    t0:    int                      # [ns] its first sample, since 1970
    n:     int                      # samples it holds
    rate:  Fraction                 # [1/s] samples per second
    enc:   int                      # encoding code
    big:   bool                     # data words big-endian
    beg:   int                      # [byte] its data, from the file start
    size:  int                      # [byte] the data region
    ver:   int                      # 2 or 3
    leap:  int = 0                  # +1 or -1: a leap second in the record
    step:  int = 0                  # [ns] the leap step joined before it


## ---- times -----------------------------------------------------------

_DAYS = {}


def _epoch_ns(year, doy, hh, mm, ss):
    '''nanoseconds since 1970 of a year, day of year and clock time,
    counted as POSIX time counts them (no leap seconds: a second of 60
    is the next minute's first second).'''
    days = _DAYS.get(year)
    if days is None:
        days = _DAYS[year] = datetime.date(year, 1, 1).toordinal() - EPOCH
    return ((((days + doy - 1) * 24 + hh) * 60 + mm) * 60 + ss) * 1000000000


def _num(x):
    '''a rate or a time in the shortest form that names it.'''
    return repr(float(x)).removesuffix('.0')


def same_rate(a, b):
    '''whether two rates are one: within RATE of each other, relative,
    as one rate stated two ways is (a period and a rate, blockette 100
    beside the factor and multiplier).'''
    return abs(a - b) <= RATE * max(abs(a), abs(b))


def iso(ns):
    '''an instant, nanoseconds since 1970 or a datetime64[ns], as the
    epoch<i> string.'''
    return np.datetime_as_string(np.datetime64(int(ns), 'ns'),
                                 unit='ns') + 'Z'


## ---- the record scan ---------------------------------------------------

@functools.lru_cache(maxsize=None)
def _rate_v2(fac, mul):
    '''the nominal rate of the fixed header's factor and multiplier,
    by the manual's four cases; 0 when either is 0.'''
    if fac == 0 or mul == 0:
        return Fraction(0)
    if fac > 0 and mul > 0:
        return Fraction(fac * mul)
    if fac > 0:
        return Fraction(fac, -mul)
    if mul > 0:
        return Fraction(mul, -fac)
    return Fraction(1, fac * mul)


def _v2_order(buf, p):
    '''the byte order of a version 2 header, from its year and day.'''
    for e in ('>', '<'):
        year, doy = struct.unpack_from(e + 'HH', buf, p + 20)
        if YEARS[0] <= year <= YEARS[1] and 1 <= doy <= 366:
            return e
    return None


def _scan_v2(buf, p, path):
    '''one version 2 record at byte p: (_Rec, record length).'''
    size = len(buf)
    if p + 48 > size:
        fail(f'{path}: {size - p} bytes at byte {p} are too few for a '
             f'record header (48)')
    kind = chr(buf[p + 6])
    if kind in 'VAST':
        fail(f'{path}: the record at byte {p} is a SEED control header '
             f'({kind}); a full SEED volume is not read, only its data '
             f'records as miniSEED')
    seq = bytes(buf[p:p + 6]).strip(b' 0123456789\0')
    if kind not in 'DRQM' or seq:
        fail(f'{path}: byte {p} does not start a miniSEED record (no '
             f'sequence number and D, R, Q or M)')
    e = _v2_order(buf, p)
    if e is None:
        fail(f'{path}: the record at byte {p} states a start year and day '
             f'that read as a date in neither byte order')
    text = bytes(buf[p + 8:p + 20]).decode('ascii', 'replace')
    sid  = '.'.join(text[a:z].strip(' \0') for a, z in
                    ((10, 12), (0, 5), (5, 7), (7, 10)))
    year, doy, hh, mm, ss, _, frac = struct.unpack_from(e + 'HHBBBBH', buf,
                                                        p + 20)
    n, fac, mul = struct.unpack_from(e + 'Hhh', buf, p + 30)
    act, _, _, nblk = struct.unpack_from('BBBB', buf, p + 36)
    tcorr, beg, off = struct.unpack_from(e + 'iHH', buf, p + 40)

    ## the blockette chain: each names the byte of the next, 0 ends it
    enc = word = lexp = None
    usec, rate = 0, _rate_v2(fac, mul)
    seen = 0
    while off:
        if off < 48 or p + off + 4 > size or seen > max(nblk, 8):
            fail(f'{path}: the record at byte {p} has a blockette chain '
                 f'that leaves the record (a blockette at byte {off})')
        btype, nxt = struct.unpack_from(e + 'HH', buf, p + off)
        need = {1000: 8, 1001: 8, 100: 12}.get(btype, 4)
        if p + off + need > size:
            fail(f'{path}: the record at byte {p} is cut short: its '
                 f'blockette {btype} at byte {off} needs {need} bytes, and '
                 f'the file ends {size - p - off} bytes into it')
        if btype == 1000:
            enc, word, lexp = buf[p + off + 4], buf[p + off + 5], \
                buf[p + off + 6]
        elif btype == 1001:
            usec = struct.unpack_from('b', buf, p + off + 5)[0]
        elif btype == 100:
            got = struct.unpack_from(e + 'f', buf, p + off + 4)[0]
            if got > 0 and not same_rate(Fraction(got), rate):
                rate = Fraction(got)
        seen += 1
        if nxt and nxt <= off:
            fail(f'{path}: the record at byte {p} has a blockette chain '
                 f'that goes back (from byte {off} to {nxt})')
        off = nxt
    if enc is None:
        fail(f'{path}: the record at byte {p} has no blockette 1000, so '
             f'neither its length nor its encoding is stated; a data '
             f'record of a full SEED volume needs the volume\'s control '
             f'headers, which are not read')
    reclen = 1 << lexp
    if reclen < 64 or beg > reclen or (n and beg < 48):
        fail(f'{path}: the record at byte {p} states a length of '
             f'{reclen} bytes and its data at byte {beg}, which do not fit')
    if p + reclen > size:
        fail(f'{path}: the record at byte {p} states {reclen} bytes, and '
             f'the file ends {size - p} bytes after its start')

    t0 = _epoch_ns(year, doy, hh, mm, ss) + frac * 100000 + usec * 1000
    if not act & 2:
        t0 += tcorr * 100000        # [ns] the correction not yet applied
    leap = 1 if act & 0x10 else (-1 if act & 0x20 else 0)
    return _Rec(p, sid, t0, n, rate, enc, word == 1, p + beg, reclen - beg,
                2, leap), reclen


def _sid_v3(text):
    '''NET.STA.LOC.CHA from an FDSN source identifier; any other
    identifier is kept whole.'''
    if text.startswith('FDSN:'):
        parts = text[5:].split('_')
        if len(parts) == 6:
            net, sta, loc, band, src, sub = parts
            return '.'.join((net, sta, loc, band + src + sub))
    return text


def _scan_v3(buf, p, path):
    '''one version 3 record at byte p: (_Rec, record length).'''
    size = len(buf)
    if p + V3_HEAD > size:
        fail(f'{path}: {size - p} bytes at byte {p} are too few for a '
             f'miniSEED 3 header (40)')
    (_, _, _, ns, year, doy, hh, mm, ss, enc, rate, n, _, _, lid, lext,
     lpay) = struct.unpack_from('<2sBBIHHBBBBdIIBBHI', buf, p)
    reclen = V3_HEAD + lid + lext + lpay
    if p + reclen > size:
        fail(f'{path}: the miniSEED 3 record at byte {p} states {reclen} '
             f'bytes, and the file ends {size - p} bytes after its start')
    sid = _sid_v3(bytes(buf[p + V3_HEAD:p + V3_HEAD + lid]).decode(
        'utf-8', 'replace'))
    t0  = _epoch_ns(year, doy, hh, mm, ss) + ns
    rf  = Fraction(rate) if rate > 0 else \
        (1 / Fraction(-rate) if rate < 0 else Fraction(0))
    beg = p + V3_HEAD + lid + lext
    return _Rec(p, sid, t0, n, rf, enc, enc in (10, 11), beg, lpay, 3), \
        reclen


def _scan(buf, path):
    '''every record of the file, in file order.'''
    recs, p, size = [], 0, len(buf)
    while p < size:
        if p + 2 < size and buf[p] == 0x4d and buf[p + 1] == 0x53 \
                and buf[p + 2] == 3:
            rec, step = _scan_v3(buf, p, path)
        else:
            rec, step = _scan_v2(buf, p, path)
        recs.append(rec)
        p += step
    return recs


## ---- decoding ------------------------------------------------------------

## the steim-2 sub-word layouts: (code, dnib) -> (count, bits)
STEIM2 = {(2, 1): (1, 30), (2, 2): (2, 15), (2, 3): (3, 10),
          (3, 0): (5, 6),  (3, 1): (6, 5),  (3, 2): (7, 4)}
STEIM1 = {1: (4, 8), 2: (2, 16), 3: (1, 32)}


def _unpack(words, sel, count, bits, out, cnt):
    '''count signed fields of bits each from the selected words, the
    most significant first, into out[sel, :count].'''
    w     = words[sel].astype(np.int64)
    shift = bits * np.arange(count - 1, -1, -1, dtype=np.int64)
    v     = (w[:, None] >> shift) & ((1 << bits) - 1)
    v    -= (v >> (bits - 1)) << bits
    out[sel, :count] = v
    cnt[sel] = count


def _steim_block(frames, steim2):
    '''the differences of a block of frames: (values, counts, bad),
    values (nword, 7) with the first counts[word] of each row in use,
    bad the words whose steim-2 decode bits name no layout. frames is
    (nframe, 16) uint32 in host order; word 0 of a frame holds the 16
    two-bit codes, c0 highest.'''
    nfr    = frames.shape[0]
    shifts = np.arange(30, -2, -2, dtype=np.uint32)
    codes  = ((frames[:, :1] >> shifts) & 3).astype(np.int8).ravel()
    words  = frames.ravel()
    out    = np.zeros((words.size, 7), np.int32)
    cnt    = np.zeros(words.size, np.int8)
    one    = codes == 1
    _unpack(words, one, 4, 8, out, cnt)
    if steim2:
        dnib = (words >> 30).astype(np.int8)
        for (c, dn), (count, bits) in STEIM2.items():
            sel = (codes == c) & (dnib == dn)
            if sel.any():
                _unpack(words, sel, count, bits, out, cnt)
        bad = ((codes == 2) & (dnib == 0)) | ((codes == 3) & (dnib == 3))
    else:
        for c in (2, 3):
            count, bits = STEIM1[c]
            sel = codes == c
            if sel.any():
                _unpack(words, sel, count, bits, out, cnt)
        bad = np.zeros(words.size, bool)
    return out, cnt.reshape(nfr, 16), bad.reshape(nfr, 16)


def _host_frames(raw, big, steim2):
    '''frames as (nframe, 16) uint32 words in host order, each word
    the value a big-endian frame holds. a little-endian frame (which
    the manual does not allow since 2003, and writers make on request)
    swaps each field on its own: a 32-bit word whole, a 16-bit
    difference of steim-1 within its half, and four 8-bit differences
    not at all.'''
    be = raw.view('>u4').reshape(-1, 16).astype(np.uint32)
    if big.all():
        return be
    le     = raw.view('<u4').reshape(-1, 16).astype(np.uint32)
    shifts = np.arange(30, -2, -2, dtype=np.uint32)
    codes  = (le[:, :1] >> shifts) & 3
    fix    = le.copy()
    one    = codes == 1
    fix[one] = be[one]
    if not steim2:
        two = codes == 2
        fix[two] = (le[two] << np.uint32(16)) | (le[two] >> np.uint32(16))
    return np.where(big[:, None], be, fix)


def _steim_records(buf, blk, steim2, sid, path):
    '''the samples of a block of steim records, int32, and the byte
    offsets of the records whose last sample is not the reverse
    integration constant they state.'''
    per = np.array([r.size // FRAME for r in blk], np.int64)
    if (per == 0).any():
        r = blk[int(np.argmax(per == 0))]
        fail(f'{path}: the {sid} record at byte {r.pos} holds no whole '
             f'steim frame')
    raw = np.concatenate([np.frombuffer(buf, np.uint8, count=FRAME * n,
                                        offset=r.beg)
                          for r, n in zip(blk, per)])
    big    = np.repeat(np.array([r.big for r in blk]), per)
    frames = _host_frames(raw, big, steim2)
    head = np.concatenate(([0], np.cumsum(per)[:-1]))
    x0   = frames[head, 1].view(np.int32).astype(np.int64)
    xn   = frames[head, 2].view(np.int32).astype(np.int64)

    out, cnt, bad = _steim_block(frames, steim2)
    ## word 0 of every frame, and words 1 and 2 of a record's first
    ## frame (its two integration constants), hold no differences
    cnt[:, 0] = 0
    cnt[head, 1:3] = 0
    bad[:, 0] = False
    bad[head, 1:3] = False
    recof = np.repeat(np.arange(len(blk)), per)
    if bad.any():
        r = blk[int(recof[int(np.argmax(bad.any(axis=1)))])]
        fail(f'{path}: the {sid} record at byte {r.pos} holds a steim-2 '
             f'word whose decode bits name no layout')

    have  = np.bincount(recof, weights=cnt.sum(axis=1),
                        minlength=len(blk)).astype(np.int64)
    need  = np.array([r.n for r in blk], np.int64)
    short = have < need
    if short.any():
        at = int(np.argmax(short))
        fail(f'{path}: the {sid} record at byte {blk[at].pos} states '
             f'{blk[at].n} samples, and its frames hold {int(have[at])}')
    flat  = cnt.reshape(-1, 1).astype(np.int64)
    diffs = out[np.arange(7) < flat].astype(np.int64)
    if (have > need).any():
        pos   = np.arange(diffs.size) - np.repeat(
            np.concatenate(([0], np.cumsum(have)[:-1])), have)
        diffs = diffs[pos < np.repeat(need, have)]

    ## each record's first difference is replaced by its forward
    ## integration constant, then the running sum restarts there
    first = np.concatenate(([0], np.cumsum(need)[:-1]))
    diffs[first] = 0
    run = np.cumsum(diffs)
    x   = (run - np.repeat(run[first] - x0, need)).astype(np.int32)
    off = x[first + need - 1].astype(np.int64) != xn
    return x, [blk[int(i)].pos for i in np.flatnonzero(off)]


def _steim(buf, recs, steim2, sid, path):
    '''the samples of records of one steim encoding, int32, in
    blocks of at most BLOCK frames; with the count of records that
    fail the integrity check and the offset of the first.'''
    out, bad = np.empty(sum(r.n for r in recs), np.int32), []
    k = at = 0
    while k < len(recs):
        j, nfr = k, 0
        while j < len(recs) and (j == k or
                                 nfr + recs[j].size // FRAME <= BLOCK):
            nfr += recs[j].size // FRAME
            j += 1
        x, off = _steim_records(buf, recs[k:j], steim2, sid, path)
        out[at:at + x.size] = x
        at  += x.size
        bad += off
        k = j
    return out, len(bad), (bad[0] if bad else None)


def _fixed(buf, recs, enc, sid, path):
    '''the samples of records of one fixed-size encoding.'''
    name, kind, size = ENCODINGS[enc]
    total = sum(r.n for r in recs)
    out   = np.empty(total, np.dtype(kind))
    at    = 0
    for r in recs:
        if r.n * size > r.size:
            fail(f'{path}: the {sid} record at byte {r.pos} states {r.n} '
                 f'{name} samples, {r.n * size} bytes, and holds '
                 f'{r.size} bytes of data')
        dt = np.dtype(('>' if r.big else '<') + kind)
        out[at:at + r.n] = np.frombuffer(buf, dt, count=r.n, offset=r.beg)
        at += r.n
    return out


def _decode(buf, recs, sid, path):
    '''the samples of a contiguous run of one channel's records, and
    the notes about them.'''
    notes, parts, names = [], [], []
    k = 0
    while k < len(recs):
        j = k
        while j < len(recs) and recs[j].enc == recs[k].enc:
            j += 1
        enc = recs[k].enc
        names.append(ENCODINGS[enc][0])
        if enc in (10, 11):
            x, nbad, at = _steim(buf, recs[k:j], enc == 11, sid, path)
            if nbad:
                notes.append(
                    f'{nbad} {sid} record{"s" if nbad > 1 else ""} '
                    f'(the first at byte {at}) end on a sample that is '
                    f'not the reverse integration constant the record '
                    f'states; the samples are kept as decoded')
            parts.append(x)
        else:
            parts.append(_fixed(buf, recs[k:j], enc, sid, path))
        k = j
    if len(parts) == 1:
        return parts[0], notes, names
    dtype = np.result_type(*parts)
    return np.concatenate([p.astype(dtype) for p in parts]), notes, names


## ---- the series --------------------------------------------------------

def _runs(recs):
    '''split a channel's records, sorted by time, where a record does
    not start within half a sample of where the one before ends. a
    record that states a leap second (activity bit 4, or 5) is followed
    one second early (or late) in POSIX time: that step joins, and is
    kept on the record after it.'''
    runs, cur = [], [recs[0]]
    for r in recs[1:]:
        prev = cur[-1]
        dt   = 1e9 / float(prev.rate)
        gap  = (r.t0 - prev.t0) - prev.n * dt   # [ns] integers first
        r.step = 0
        if abs(gap) <= 0.5 * dt:
            cur.append(r)
        elif prev.leap and abs(gap + prev.leap * LEAP) <= 0.5 * dt:
            r.step = -prev.leap * LEAP
            cur.append(r)
        else:
            runs.append(cur)
            cur = [r]
    runs.append(cur)
    return runs


def _groups(runs, fill):
    '''the runs of one channel that make one series each: every run
    alone, or with fill those after a gap joined to the run before,
    each paired with the samples filled before it (from the end of the
    record before, to the nearest sample). an overlap is never joined.'''
    out = [[(runs[0], 0)]]
    for run in runs[1:]:
        prev = out[-1][-1][0][-1]
        dt   = 1e9 / float(prev.rate)
        gap  = (run[0].t0 - prev.t0) - prev.n * dt      # [ns]
        if fill and gap > 0:
            out[-1].append((run, int(np.floor(gap / dt + 0.5))))
        else:
            out.append([(run, 0)])
    return out


def _filled(xs, fill):
    '''the samples of a series, each int of xs the count of samples
    filled with the value fill there. integers stay integers when the
    value is a whole number they hold, and float32 stays float32 when
    it holds the value; else the samples become float64.'''
    arrs = [x for x in xs if not isinstance(x, int)]
    if len(arrs) == len(xs):
        if len(arrs) == 1:
            return arrs[0]
        dtype = np.result_type(*arrs)
        return np.concatenate([x.astype(dtype) for x in arrs])
    dtype = np.result_type(*arrs)
    if not _holds(dtype, fill):
        dtype = np.dtype(np.float64)
    return np.concatenate([
        np.full(x, fill, dtype) if isinstance(x, int) else x.astype(dtype)
        for x in xs])


def _holds(dtype, value):
    '''whether a sample of dtype holds the value exactly.'''
    if dtype.kind == 'f':
        with np.errstate(over='ignore'):
            return np.isnan(value) or float(dtype.type(value)) == value
    if not np.isfinite(value) or value != int(value):
        return False
    info = np.iinfo(dtype)
    return info.min <= int(value) <= info.max


def _pattern(select):
    if select is None:
        return None
    pats = [s.strip() for s in select.split(',') if s.strip()]
    if not pats:
        fail('channel= names no channel')
    return pats


def read(path, select=None, fill=None):
    '''the contiguous series of every channel in the file, or of the
    channels select names (a comma list of NET.STA.LOC.CHA ids, each
    may hold * and ?): a list of Trace, by id and then by time. A gap
    or an overlap between two records of a channel starts a new
    series: nothing is joined across one. With fill, a number, a gap
    is joined instead, its samples (from the end of the record before,
    to the nearest sample) set to fill and listed in Trace.gaps as
    (first sample, count); an overlap still starts a new series.'''
    path = Path(path)
    data = np.memmap(path, dtype=np.uint8, mode='r') \
        if path.stat().st_size else np.zeros(0, np.uint8)
    if data.size == 0:
        fail(f'{path}: the file is empty; there is no record to read')
    buf  = memoryview(data)
    recs = _scan(buf, path)
    pats = _pattern(select)
    ids  = sorted({r.sid for r in recs})
    if pats is not None:
        keep = [i for i in ids
                if any(fnmatch.fnmatchcase(i, q) for q in pats)]
        for q in pats:
            if not any(fnmatch.fnmatchcase(i, q) for i in ids):
                fail(f'{path}: channel={q} matches none of the channels '
                     f'the file holds: {", ".join(ids)}')
        ids = keep

    byid = {}
    for r in recs:
        if r.n > 0:
            byid.setdefault(r.sid, []).append(r)
    out = []
    for sid in ids:
        mine = byid.get(sid)
        if not mine:
            continue
        for r in mine:
            if r.enc not in ENCODINGS:
                what = REFUSED.get(r.enc, 'a code the manual does not list')
                fail(f'{path}: the {sid} record at byte {r.pos} is '
                     f'encoded as {r.enc} ({what}), which is not read; '
                     f'the encodings read are int16, int32, float32, '
                     f'float64, steim-1 and steim-2, so name the channels '
                     f'to convert with channel= (select= from python)')
            if r.rate <= 0:
                fail(f'{path}: the {sid} record at byte {r.pos} states '
                     f'{r.n} samples and no sample rate')
        mine.sort(key=lambda r: (r.t0, r.pos))
        a = mine[0]
        b = next((r for r in mine if not same_rate(r.rate, a.rate)), None)
        if b is not None:
            fail(f'{path}: {sid} changes its sample rate from '
                 f'{_num(a.rate)} to {_num(b.rate)} samples per second at '
                 f'the record at byte {b.pos}; one series has one rate')
        for grp in _groups(_runs(mine), fill is not None):
            run = [r for part, _ in grp for r in part]
            xs, notes, names, gaps, at = [], [], [], [], 0
            for part, nfill in grp:
                if nfill:
                    gaps.append((at, nfill))
                    xs.append(nfill)
                    at += nfill
                x, nt, nm = _decode(buf, part, sid, path)
                xs.append(x)
                notes += nt
                names += nm
                at += x.size
            ## the samples filled before each record count on the grid
            pre  = [k for part, nfill in grp
                    for k in [nfill] + [0] * (len(part) - 1)]
            x    = _filled(xs, fill)
            dt   = 1e9 / float(run[0].rate)
            cum  = np.cumsum([0] + [r.n for r in run[:-1]]) + np.cumsum(pre)
            jump = np.cumsum([0] + [r.step for r in run[1:]])
            dev  = np.array([r.t0 - run[0].t0 for r in run],
                            np.float64) - cum * dt - jump
            for k, r in enumerate(run[1:]):
                if r.step:
                    sign = 'positive' if r.step < 0 else 'negative'
                    notes.append(
                        f'the {sid} record at byte {run[k].pos} states a '
                        f'{sign} leap second, and the record after it '
                        f'joins across the one-second step; on the grid '
                        f'(POSIX time, no leap seconds) the samples after '
                        f'it are one second '
                        f'{"late" if r.step < 0 else "early"}')
            last = run[-1]
            far  = np.flatnonzero(np.abs(dev) > dt)
            far  = int(far[0]) if far.size else -1
            out.append(Trace(
                id=sid, start=np.datetime64(run[0].t0, 'ns'),
                d=float(1 / run[0].rate), data=x, version=run[0].ver,
                encoding=','.join(dict.fromkeys(names)),
                drift=float(np.abs(dev).max()) * 1e-9,
                after=np.datetime64(last.t0 + int(round(last.n * 1e9 /
                                                        float(last.rate))),
                                    'ns'),
                stray=None if far < 0 else (
                    run[far].pos, run[far].t0, float(dev[far]) * 1e-9),
                gaps=gaps, notes=notes))
    del buf
    return out

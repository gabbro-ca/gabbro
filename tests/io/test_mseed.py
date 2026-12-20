#!/usr/bin/env python3
# the miniSEED suite: every encoding both ways, the joins, and every refusal.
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
the miniSEED suite: every encoding both ways, the joins, and every
refusal by name.

The files are made here, by a small writer of the suite's own written
from the same format descriptions as the reader (the FDSN SEED manual
2.4, chapter 8 and appendix B, and the miniSEED 3 specification), so
nothing outside the tree makes a fixture. The reader is held to the
samples and times the writer put in, and the converter to the axes,
keys and sentences of docs/specs/mseed-v1.md.

    python3 -B tests/io/test_mseed.py
'''
import contextlib
import datetime
import functools
import io
import struct
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent
                       / 'python'))

from gabbro.io import convert, mseed, rsf                     # noqa: E402

CHECKS = 0
FAILED = 0
T0     = datetime.datetime(2026, 12, 3, 18, 0, 0)  # the first record, UTC


def check(cond, what):
    global CHECKS, FAILED
    CHECKS += 1
    if not cond:
        FAILED += 1
        print(f'FAIL: {what}')


def run(*argv):
    '''convert.main under captured stderr; (rc, stderr text).'''
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        rc = convert.main(list(argv))
    return rc, err.getvalue()


def refuses(what, needle, fn, *args, **kw):
    try:
        fn(*args, **kw)
    except mseed.MseedError as exc:
        check(needle in str(exc), f'{what}: {exc} lacks {needle!r}')
        return
    check(False, f'{what}: not refused')


## ---- the suite's own writer, from the spec -------------------------

STEIM1 = ((1, 4, 8), (2, 2, 16), (3, 1, 32))
STEIM2 = ((3, 2, 7, 4), (3, 1, 6, 5), (3, 0, 5, 6), (1, None, 4, 8),
          (2, 3, 3, 10), (2, 2, 2, 15), (2, 1, 1, 30))


def fits(vals, bits):
    lim = 1 << (bits - 1)
    return all(-lim <= v < lim for v in vals)


def steim_words(d, steim2):
    '''the differences d packed greedily: a list of (code, word value,
    kind), kind naming the field layout for a little-endian writer.'''
    out, i = [], 0
    table = STEIM2 if steim2 else tuple((c, None, n, b) for c, n, b in STEIM1)
    while i < len(d):
        for code, dnib, count, bits in table:
            part = d[i:i + count]
            if len(part) == count and fits(part, bits):
                w = 0 if dnib is None else dnib << 30
                for k, v in enumerate(part):
                    w |= (v & ((1 << bits) - 1)) << (bits * (count - 1 - k))
                out.append((code, w & 0xffffffff, (count, bits)))
                i += count
                break
        else:
            raise ValueError(f'difference {d[i]} does not fit')
    return out


def le_word(w, kind):
    '''the four bytes a little-endian writer stores for a word: each
    field swapped on its own (the reader's spec, sect. 2).'''
    if kind == (4, 8):
        return struct.pack('>I', w)
    if kind == (2, 16):
        return struct.pack('<HH', w >> 16, w & 0xffff)
    return struct.pack('<I', w)


def steim_frames(x, prev, steim2, nframe, big=True):
    '''the frames of one record: frame 0 carries x0 and xn in words 1
    and 2; d0 is x0 less the previous record's last sample.'''
    x = [int(v) for v in x]
    d = [x[0] - prev] + [b - a for a, b in zip(x, x[1:])]
    words = steim_words(d, steim2)
    frames, k = [], 0
    for f in range(nframe):
        codes, body = [0], []
        if f == 0:
            codes += [0, 0]
            body  += [(x[0] & 0xffffffff, None), (x[-1] & 0xffffffff, None)]
        while len(codes) < 16:
            if k < len(words):
                c, w, kind = words[k]
                k += 1
            else:
                c, w, kind = 0, 0, None
            codes.append(c)
            body.append((w, kind))
        w0 = 0
        for c in codes:
            w0 = (w0 << 2) | c
        if big:
            raw = struct.pack('>I', w0) + b''.join(
                struct.pack('>I', w) for w, _ in body)
        else:
            raw = struct.pack('<I', w0) + b''.join(
                le_word(w, kind) if kind else struct.pack('<I', w)
                for w, kind in body)
        frames.append(raw)
    if k < len(words):
        raise ValueError('the record is too short for its samples')
    return b''.join(frames)


def btime(t, e):
    doy = t.timetuple().tm_yday
    return struct.pack(e + 'HHBBBBH', t.year, doy, t.hour, t.minute,
                       t.second, 0, t.microsecond // 100)


def rate_pair(rate):
    '''factor and multiplier for the rates the suite uses.'''
    return {500: (500, 1), 100: (100, 1), 250: (250, 1), 330.6: (3306, -10),
            1 / 60: (-60, 1), 0.1: (1, -10)}[rate]


def rec2(x, t=T0, sid='XX.N01.00.HHZ', rate=500, enc=3, e='>', word=None,
         reclen=512, usec=None, tcorr=0, applied=False, prev=0, kind=b'D',
         b100=None, b1000=True, seq=1, act=0):
    '''one version 2 record: the fixed header in byte order e, then
    blockettes 100, 1000 and 1001 as asked, then the data in the word
    order blockette 1000 states (word, default e).'''
    net, sta, loc, cha = sid.split('.')
    word = e if word is None else word
    fac, mul = rate_pair(rate)
    blks = []
    if b100 is not None:
        blks.append((100, struct.pack(e + 'f', b100) + bytes(4)))
    if b1000:
        lexp = reclen.bit_length() - 1
        blks.append((1000, struct.pack('BBBB', enc, word == '>', lexp, 0)))
    if usec is not None:
        blks.append((1001, struct.pack('BbBB', 100, usec, 0, 0)))
    body, off = b'', 48
    for k, (btype, payload) in enumerate(blks):
        nxt = off + 4 + len(payload) if k + 1 < len(blks) else 0
        body += struct.pack(e + 'HH', btype, nxt) + payload
        off  += 4 + len(payload)
    beg = 64 if off <= 64 else 128
    head = (b'%06d' % seq + kind + b' ' + sta.ljust(5).encode()
            + loc.ljust(2).encode() + cha.ljust(3).encode()
            + net.ljust(2).encode() + btime(t, e)
            + struct.pack(e + 'Hhh', len(x), fac, mul)
            + struct.pack('BBBB', act | (2 if applied else 0), 0, 0,
                          len(blks))
            + struct.pack(e + 'iHH', tcorr, beg, 48 if blks else 0))
    head = (head + body).ljust(beg, b'\0')
    if enc in (10, 11):
        data = steim_frames(x, prev, enc == 11, (reclen - beg) // 64,
                            big=word == '>')
    else:
        kind_ = {1: 'i2', 3: 'i4', 4: 'f4', 5: 'f8'}[enc]
        data = np.asarray(x).astype(word + kind_).tobytes()
    rec = head + data
    assert len(rec) <= reclen, (len(rec), reclen)
    return rec.ljust(reclen, b'\0')


def crc32c(data):
    '''the CRC-32C of RFC 3309, bit by bit: the suite's files are small.'''
    crc = 0xffffffff
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ (0x82f63b78 if crc & 1 else 0)
    return crc ^ 0xffffffff


def rec3(x, t=T0, sid='FDSN:XX_N01_00_H_H_Z', rate=500.0, enc=3, prev=0,
         ns=0, extra=b''):
    '''one version 3 record: the 40-byte little-endian header, the
    source identifier, extra headers, and the payload.'''
    if enc in (10, 11):
        nfr  = 1
        while True:
            try:
                pay = steim_frames(x, prev, enc == 11, nfr)
                break
            except ValueError:
                nfr += 1
    else:
        kind_ = {1: '<i2', 3: '<i4', 4: '<f4', 5: '<f8'}[enc]
        pay = np.asarray(x).astype(kind_).tobytes()
    ident = sid.encode()
    doy   = t.timetuple().tm_yday
    head  = struct.pack('<2sBBIHHBBBBdIIBBHI', b'MS', 3, 0,
                        t.microsecond * 1000 + ns, t.year, doy, t.hour,
                        t.minute, t.second, enc, rate, len(x), 0, 1,
                        len(ident), len(extra), len(pay))
    rec   = head + ident + extra + pay
    crc   = crc32c(rec)
    return rec[:28] + struct.pack('<I', crc) + rec[32:]


def series(n, seed=0, kind='walk'):
    rng = np.random.default_rng(seed)
    if kind == 'walk':
        return np.cumsum(rng.integers(-300, 300, n)).astype(np.int32)
    if kind == 'layouts':
        ## runs of differences that need 4 to 30 bits, the largest of
        ## alternating sign so that the samples stay within int32
        parts = [rng.integers(-(1 << (b - 1)) + 1, 1 << (b - 1), 40)
                 for b in (4, 5, 6, 8, 10, 15, 16, 4)]
        wide  = rng.integers(1 << 20, 1 << 28, 40)
        wide[1::2] *= -1
        return np.cumsum(np.concatenate(parts + [wide])).astype(np.int32)
    return rng.standard_normal(n)


def split(x, per, t=T0, rate=500, **kw):
    '''records of per samples each, contiguous, steim prev carried.'''
    out, prev = b'', 0
    for k in range(0, len(x), per):
        part = x[k:k + per]
        tk   = t + datetime.timedelta(seconds=k / rate)
        out += rec2(part, t=tk, rate=rate, prev=prev, seq=k // per + 1, **kw)
        prev = int(part[-1])
    return out


## ---- the checks --------------------------------------------------------

def encodings(tmp):
    '''every encoding, every byte order, one channel of several
    records: the samples and times come back as written.'''
    walk = series(300, 1)
    flt  = series(300, 2, 'float')
    cases = ((1, (walk // 64).astype(np.int16), 100),
             (3, walk, 100), (4, flt.astype(np.float32), 100),
             (5, flt, 50), (10, walk, 100), (11, walk, 100))
    for enc, x, per in cases:
        for e in '><':
            for word in '><':
                f = tmp / f'enc{enc}{e}{word}.mseed'
                f.write_bytes(split(x, per, enc=enc, e=e, word=word))
                got = mseed.read(f)
                what = f'encoding {enc}, header {e}, data {word}'
                check(len(got) == 1, f'{what}: {len(got)} series')
                g = got[0]
                check(g.id == 'XX.N01.00.HHZ', f'{what}: id {g.id}')
                check(g.data.dtype == x.dtype, f'{what}: {g.data.dtype}')
                check(np.array_equal(g.data, x), f'{what}: samples differ')
                check(str(g.start) == '2026-12-03T18:00:00.000000000',
                      f'{what}: start {g.start}')
                check(g.d == 0.002 and not g.notes,
                      f'{what}: d {g.d}, notes {g.notes}')

    ## every steim layout, in both word orders, and records of 4096
    lay = series(0, 3, 'layouts')
    for enc in (10, 11):
        for word in '><':
            f = tmp / f'lay{enc}{word}.mseed'
            f.write_bytes(split(lay, 100, enc=enc, word=word))
            g = mseed.read(f)[0]
            check(np.array_equal(g.data, lay),
                  f'steim {enc} layouts, words {word}: samples differ')
    f = tmp / 'big.mseed'
    f.write_bytes(split(lay, 400, enc=11, reclen=4096))
    check(np.array_equal(mseed.read(f)[0].data, lay), 'steim-2 in 4096')


def integrity(tmp):
    '''a record whose last sample is not its reverse constant is kept
    and reported.'''
    x = series(100, 4)
    r = bytearray(rec2(x, enc=11))
    r[64 + 8:64 + 12] = struct.pack('>i', int(x[-1]) + 1)
    f = tmp / 'xn.mseed'
    f.write_bytes(bytes(r))
    g = mseed.read(f)[0]
    check(np.array_equal(g.data, x), 'integrity: samples changed')
    check(len(g.notes) == 1 and 'reverse integration constant' in
          g.notes[0] and 'byte 0' in g.notes[0], f'integrity: {g.notes}')


def times(tmp):
    '''blockette 1001, the time correction, the rates, blockette 100.'''
    x = series(10, 5)
    t = datetime.datetime(2026, 12, 3, 18, 0, 0, 123400)
    for kw, want in (
            ({'usec': 56}, '18:00:00.123456000'),
            ({'usec': -7}, '18:00:00.123393000'),
            ({'tcorr': 25}, '18:00:00.125900000'),
            ({'tcorr': 25, 'applied': True}, '18:00:00.123400000')):
        f = tmp / 'time.mseed'
        f.write_bytes(rec2(x, t=t, **kw))
        g = mseed.read(f)[0]
        check(str(g.start).endswith(want), f'time {kw}: {g.start}')
    for rate, d in ((330.6, 1 / 330.6), (1 / 60, 60.0), (0.1, 10.0)):
        f = tmp / 'rate.mseed'
        f.write_bytes(rec2(x, rate=rate))
        g = mseed.read(f)[0]
        check(abs(g.d - d) < 1e-12 * d, f'rate {rate}: d {g.d}')
    f = tmp / 'b100.mseed'
    f.write_bytes(rec2(x, b100=400.0))
    check(mseed.read(f)[0].d == 0.0025, 'blockette 100 overrides')


def joins(tmp):
    '''contiguous records join, a gap or an overlap starts a new
    series, jitter within half a sample does not.'''
    x = series(400, 6)
    one = functools.partial(rec2, reclen=1024)
    f = tmp / 'gap.mseed'
    a = rec2(x[:200], enc=11)
    b = rec2(x[200:], t=T0 + datetime.timedelta(seconds=0.5), enc=11,
             prev=int(x[199]), seq=2)
    f.write_bytes(a + b)
    got = mseed.read(f)
    check(len(got) == 2 and got[1].start - got[0].start ==
          np.timedelta64(500, 'ms'), f'gap: {[g.start for g in got]}')
    rc, err = run('from=mseed', 'to=rsf', str(f), str(tmp / 'gap.rsf'))
    check(rc == 1 and 'is not one continuous series: a gap of 0.1 s '
          '(50 samples) before the record that starts at '
          '2026-12-03T18:00:00.500000000Z' in err,
          f'gap refusal: {err!r}')

    f = tmp / 'over.mseed'
    b = one(x[200:], t=T0 + datetime.timedelta(seconds=0.3), seq=2)
    f.write_bytes(one(x[:200]) + b + b)
    rc, err = run('from=mseed', 'to=rsf', str(f), str(tmp / 'over.rsf'))
    check(rc == 1 and 'an overlap of 0.1 s (50 samples)' in err
          and 'and 1 more gap or overlap after it' in err,
          f'overlap refusal: {err!r}')

    ## 0.4 ms early is within half a sample (1 ms): joined
    f = tmp / 'jitter.mseed'
    b = one(x[200:], t=T0 + datetime.timedelta(seconds=0.3996), seq=2)
    f.write_bytes(one(x[:200]) + b)
    got = mseed.read(f)
    check(len(got) == 1 and np.array_equal(got[0].data, x),
          'jitter: not joined')

    ## each record 0.4 ms late on the one before: every one joins, and
    ## the series strays 29 times that from the grid. up to one sample
    ## (2 ms) it is said in a line and written; past it, from the
    ## seventh record (byte 3072, 2.4 ms off), the conversion is refused
    drift = lambda nrec: b''.join(
        rec2(x[10 * k:10 * k + 10], seq=k + 1, t=T0 + datetime.timedelta(
            seconds=0.02 * k, microseconds=400 * k)) for k in range(nrec))
    f = tmp / 'drift.mseed'
    f.write_bytes(drift(30))
    got = mseed.read(f)
    check(len(got) == 1 and abs(got[0].drift - 0.0116) < 1e-9
          and got[0].stray[:2] == (3072, mseed._epoch_ns(2026, 337, 18, 0, 0)
                                   + 122400000)
          and abs(got[0].stray[2] - 0.0024) < 1e-12,
          f'drift: {[(g.start, g.drift, g.stray) for g in got]}')
    rc, err = run('from=mseed', 'to=rsf', str(f), str(tmp / 'drift.rsf'),
                  'pack=y')
    check(rc == 1 and err == f'convert: {f}: the record times of '
          'XX.N01.00.HHZ stray from the grid of its first sample by more '
          'than one sample, first by 0.0024 s (1.2 samples) at the record '
          'at byte 3072 that starts at 2026-12-03T18:00:00.122400000Z; '
          'written on that grid, which epoch1 and d1 state, its samples '
          'would be off their times by more than a sample, so the '
          'conversion is refused: cut the file at that record and convert '
          'the parts apart (channel= converts this channel apart from the '
          'others), or read the series from python with '
          'gabbro.io.mseed.read\n' and not (tmp / 'drift.rsf').exists(),
          f'drift refusal: rc={rc} {err!r}')
    for nrec, line in ((5, 'by up to 0.0016 s (0.8 samples)'),
                       (6, 'by up to 0.002 s')):
        f = tmp / f'drift{nrec}.mseed'
        f.write_bytes(drift(nrec))
        got = mseed.read(f)
        rc, err = run('from=mseed', 'to=rsf', str(f),
                      str(tmp / f'drift{nrec}.rsf'), 'pack=y')
        check(len(got) == 1 and got[0].stray is None and rc == 0
              and 'stray from the grid of its first sample ' + line in err,
              f'drift of {nrec} records: rc={rc} {err!r}')
        ## a drift that rounds to one sample reads "1 sample" (issue #489)
        if nrec == 6:
            check('(1 sample), each record within half a sample' in err,
                  f'drift of one sample: {err!r}')

    ## records out of order are put in time order
    f = tmp / 'order.mseed'
    b = one(x[200:], t=T0 + datetime.timedelta(seconds=0.4), seq=2)
    f.write_bytes(b + one(x[:200]))
    got = mseed.read(f)
    check(len(got) == 1 and np.array_equal(got[0].data, x),
          'out of order: not joined in time order')

    ## a rate change is refused
    f = tmp / 'rates.mseed'
    b = one(x[200:], t=T0 + datetime.timedelta(seconds=0.4), rate=250,
            seq=2)
    f.write_bytes(one(x[:200]) + b)
    refuses('rate change', 'changes its sample rate from 500 to 250',
            mseed.read, f)


def review(tmp):
    '''the review of 2026-12-13: one rate stated two ways is one rate,
    a positive leap second is a one-second step, a file cut inside a
    blockette is refused in a sentence.'''
    x = series(400, 12)
    ## a v3 period of 0.004 s and a rate of 250 are one rate
    f = tmp / 'two_ways.mseed'
    f.write_bytes(rec3(x[:200], rate=-0.004) + rec3(
        x[200:], t=T0 + datetime.timedelta(seconds=0.8), rate=250.0))
    got = mseed.read(f)
    check(len(got) == 1 and np.array_equal(got[0].data, x)
          and got[0].d == 0.004, f'period and rate: {len(got)} series')
    ## blockette 100's float32 0.1 beside the factor and multiplier
    f = tmp / 'b100_nominal.mseed'
    one = functools.partial(rec2, reclen=1024, rate=0.1)
    f.write_bytes(one(x[:100], b100=0.1) + one(
        x[100:200], t=T0 + datetime.timedelta(seconds=1000), seq=2))
    got = mseed.read(f)
    check(len(got) == 1 and got[0].d == 10.0,
          f'blockette 100 and nominal: {[(g.d, g.data.size) for g in got]}')
    ## a drifting actual rate, 100.00002 then 99.99998, is one series
    f = tmp / 'b100_drift.mseed'
    one = functools.partial(rec2, reclen=1024, rate=100)
    f.write_bytes(one(x[:200], b100=100.00002) + one(
        x[200:], t=T0 + datetime.timedelta(seconds=2), b100=99.99998,
        seq=2))
    got = mseed.read(f)
    check(len(got) == 1 and got[0].d == 0.01,
          f'blockette 100 drift: {[(g.d, g.data.size) for g in got]}')
    ## two rates that differ are told apart in the refusal
    f = tmp / 'rates2.mseed'
    f.write_bytes(one(x[:200]) + one(
        x[200:], t=T0 + datetime.timedelta(seconds=2), rate=250, seq=2))
    refuses('rate change named', 'from 100 to 250 samples per second',
            mseed.read, f)

    ## continuous across 2016-12-31 23:59:60: the flagged record is
    ## followed one second early in POSIX time, and that joins
    leap = datetime.datetime(2016, 12, 31, 23, 59, 59)
    after = datetime.datetime(2017, 1, 1, 0, 0, 0)
    one = functools.partial(rec2, reclen=1024, rate=100)
    for act, parts in ((0x10, 1), (0, 2)):
        f = tmp / f'leap{act}.mseed'
        f.write_bytes(one(x[:200], t=leap, act=act)
                      + one(x[200:300], t=after, seq=2))
        got = mseed.read(f)
        check(len(got) == parts, f'leap {act}: {len(got)} series')
        if parts == 1:
            check(np.array_equal(got[0].data, x[:300])
                  and any('leap second' in n for n in got[0].notes),
                  f'leap: {got[0].notes}')
            rc, err = run('from=mseed', 'to=rsf', str(f),
                          str(tmp / 'leap.rsf'), 'pack=y')
            ## a line names its file under the temp folder, whose path may
            ## hold any word, so a word it must not hold is looked for
            ## past the folder
            check(rc == 0 and 'positive leap second' in err
                  and 'stray' not in err.replace(str(tmp), ''),
                  f'leap line: rc={rc} {err!r}')

    ## a record cut inside its first blockette
    r = rec2(x[:20])
    for cut in (52, 53):
        f = tmp / 'cut.mseed'
        f.write_bytes(r[:cut])
        refuses(f'cut at {cut}', 'is cut short', mseed.read, f)
        rc, err = run('from=mseed', 'to=rsf', str(f), str(tmp / 'c.rsf'),
                      'pack=y')
        check(rc == 1 and 'is cut short' in err
              and 'Traceback' not in err.replace(str(tmp), ''),
              f'cut {cut}: rc={rc} {err!r}')

    ## a text channel beside the data points to channel=
    f = tmp / 'log.mseed'
    t = bytearray(rec2(x[:20], sid='XX.N01..LOG'))
    t[52] = 0
    f.write_bytes(rec2(x[:20]) + bytes(t))
    refuses('text channel', 'name the channels to convert with channel=',
            mseed.read, f)


def channels(tmp):
    '''three channels of one span go on axis 2 by id; channel= picks;
    a channel of another span is refused by name.'''
    x = series(300, 7)
    body = b''
    for cha in ('HHZ', 'HHN', 'HHE'):
        body += split(x + len(cha), 100, enc=11,
                      sid=f'XX.N01.00.{cha}')
    f = tmp / 'three.mseed'
    f.write_bytes(body)
    out = tmp / 'three.rsf'
    rc, err = run('from=mseed', 'to=rsf', str(f), str(out), 'pack=y')
    check(rc == 0 and err == '', f'three: rc={rc}, {err!r}')
    g = rsf.open(out)
    check(g.rsf_shape == (300, 3), f'three: shape {g.rsf_shape}')
    a1, a2 = g.axes
    check((a1.d, a1.o, a1.label, a1.unit) == (0.002, 0.0, 'Time', 's'),
          f'three: axis 1 {a1}')
    check(a2.label == 'Channel', f'three: axis 2 {a2}')
    check(g.header.get('epoch1') == '2026-12-03T18:00:00.000000000Z',
          f'three: epoch1 {g.header.get("epoch1")}')
    check(str(g.epochs[0]) == '2026-12-03T18:00:00.000000000',
          f'three: epochs {g.epochs}')
    check(g.header.get('mseed_ids') ==
          'XX.N01.00.HHE,XX.N01.00.HHN,XX.N01.00.HHZ',
          f'three: ids {g.header.get("mseed_ids")}')
    check(g.data_format == 'native_int', f'three: {g.data_format}')
    check(np.array_equal(np.asarray(g)[2], x + 3), 'three: HHZ differs')

    rc, err = run('from=mseed', 'to=rsf', str(f), str(tmp / 'z.rsf'),
                  'channel=*.HHZ', 'pack=y')
    z = rsf.open(tmp / 'z.rsf')
    check(rc == 0 and z.rsf_shape[:2] == (300, 1)
          and z.header.get('mseed_ids') == 'XX.N01.00.HHZ',
          f'channel=: rc={rc} {err!r}')
    rc, err = run('from=mseed', 'to=rsf', str(f), str(tmp / 'q.rsf'),
                  'channel=XX.N02.00.HHZ')
    check(rc == 1 and 'channel=XX.N02.00.HHZ matches none of the '
          'channels the file holds' in err, f'channel= none: {err!r}')

    f = tmp / 'mixed.mseed'
    f.write_bytes(body + split(x[:200], 100, sid='XX.N02.00.HHZ'))
    rc, err = run('from=mseed', 'to=rsf', str(f), str(tmp / 'm.rsf'))
    check(rc == 1 and 'XX.N02.00.HHZ has 200 samples, not 300 as '
          'XX.N01.00.HHE has' in err and 'channel=' in err,
          f'span refusal: {err!r}')


def fills(tmp):
    '''fill= writes its value into the samples of a gap, so a channel
    with one gap or with two comes out as one trace, the gaps listed in
    mseed_gaps; an overlap is still refused, and without fill= a gap is
    refused as before.'''
    x   = series(600, 8)
    sec = datetime.timedelta(seconds=1)
    ## 200 samples (0.4 s) a record at 500 per second: the second record
    ## 0.1 s late (50 samples), the third 0.05 s after that (25 samples)
    a = rec2(x[:200], enc=11)
    b = rec2(x[200:400], t=T0 + 0.5 * sec, enc=11, prev=int(x[199]),
             seq=2)
    c = rec2(x[400:], t=T0 + 0.95 * sec, enc=11, prev=int(x[399]), seq=3)

    f = tmp / 'fill1.mseed'
    f.write_bytes(a + b)
    got = mseed.read(f, fill=0.0)
    check(len(got) == 1 and got[0].gaps == [(200, 50)]
          and got[0].data.dtype == np.int32 and got[0].stray is None,
          f'fill one: {[(g.gaps, g.data.dtype) for g in got]}')
    check(len(mseed.read(f)) == 2, 'fill one: unset still splits')
    out = tmp / 'fill1.rsf'
    rc, err = run('from=mseed', 'to=rsf', str(f), str(out), 'fill=0',
                  'pack=y')
    check(rc == 0 and err == f'convert: {f}: 1 gap of XX.N01.00.HHZ, 50 '
          'samples, filled with 0 as fill= asks; mseed_gaps lists them\n',
          f'fill one: rc={rc} {err!r}')
    g = rsf.open(out)
    y = np.asarray(g)[0]
    check(g.rsf_shape[:2] == (450, 1) and g.data_format == 'native_int'
          and np.array_equal(y[:200], x[:200]) and not y[200:250].any()
          and np.array_equal(y[250:], x[200:400]),
          f'fill one: {g.rsf_shape} {g.data_format}')
    check(g.header.get('mseed_gaps') == '200+50@XX.N01.00.HHZ'
          and str(g.header.get('mseed_fill')) in ('0', '0.0')
          and g.header.get('epoch1') == '2026-12-03T18:00:00.000000000Z',
          f'fill one: keys {g.header.get("mseed_gaps")} '
          f'{g.header.get("mseed_fill")}')

    ## two gaps and a value integers do not hold: float64, nan between
    f = tmp / 'fill2.mseed'
    f.write_bytes(a + c + b)
    out = tmp / 'fill2.rsf'
    rc, err = run('from=mseed', 'to=rsf', str(f), str(out), 'fill=nan',
                  'pack=y')
    check(rc == 0 and '2 gaps of XX.N01.00.HHZ, 75 samples in all, '
          'filled with nan' in err, f'fill two: rc={rc} {err!r}')
    g = rsf.open(out)
    y = np.asarray(g)[0]
    hole = np.zeros(675, bool)
    hole[200:250] = hole[450:475] = True
    check(g.rsf_shape[:2] == (675, 1) and g.data_format == 'native_double'
          and np.array_equal(np.isnan(y), hole)
          and np.array_equal(y[~hole], x.astype(np.float64)),
          f'fill two: {g.rsf_shape} {g.data_format}')
    check(g.header.get('mseed_gaps') ==
          '200+50@XX.N01.00.HHZ,450+25@XX.N01.00.HHZ',
          f'fill two: mseed_gaps {g.header.get("mseed_gaps")}')
    got = mseed.read(f, fill=-1.0)
    check(len(got) == 1 and got[0].gaps == [(200, 50), (450, 25)]
          and got[0].data.dtype == np.int32
          and (got[0].data[hole] == -1).all(),
          f'fill two, read: {[(g.gaps, g.data.dtype) for g in got]}')

    ## a gap of 50.3 samples fills 50, the record after it 0.3 sample
    ## late on the grid, within half a sample: no line
    f = tmp / 'fill3.mseed'
    f.write_bytes(a + rec2(x[200:400], t=T0 + 0.5006 * sec, enc=11,
                           prev=int(x[199]), seq=2))
    rc, err = run('from=mseed', 'to=rsf', str(f), str(tmp / 'fill3.rsf'),
                  'fill=0', 'pack=y')
    check(rc == 0 and '50 samples, filled' in err
          and 'stray' not in err.replace(str(tmp), '')
          and rsf.open(tmp / 'fill3.rsf').rsf_shape[0] == 450,
          f'fill of 50.3 samples: rc={rc} {err!r}')

    ## an overlap is never filled; a fill= that is no number is refused
    f = tmp / 'fill4.mseed'
    f.write_bytes(a + rec2(x[200:400], t=T0 + 0.3 * sec, enc=11,
                           prev=int(x[199]), seq=2) + c)
    rc, err = run('from=mseed', 'to=rsf', str(f), str(tmp / 'fill4.rsf'),
                  'fill=0')
    check(rc == 1 and 'is not one continuous series: an overlap of 0.1 s '
          '(50 samples)' in err and 'with fill=, across a gap, never an '
          'overlap' in err and not (tmp / 'fill4.rsf').exists(),
          f'fill overlap: rc={rc} {err!r}')
    rc, err = run('from=mseed', 'to=rsf', str(tmp / 'fill1.mseed'),
                  str(tmp / 'fill5.rsf'), 'fill=zero')
    check(rc == 1 and err == "convert: fill= takes a number (nan too), "
          "the value written into the samples of a gap, not 'zero'\n",
          f'fill=zero: rc={rc} {err!r}')

    ## a filled channel beside a whole one: one length, axis 2 as ever
    f = tmp / 'fill6.mseed'
    f.write_bytes(a + b + split(x[:450] + 1, 150, enc=11,
                                sid='XX.N01.00.HHN'))
    rc, err = run('from=mseed', 'to=rsf', str(f), str(tmp / 'fill6.rsf'),
                  'fill=0', 'pack=y')
    g = rsf.open(tmp / 'fill6.rsf') if rc == 0 else None
    check(rc == 0 and g.rsf_shape[:2] == (450, 2)
          and g.header.get('mseed_gaps') == '200+50@XX.N01.00.HHZ'
          and np.array_equal(np.asarray(g)[0], x[:450] + 1),
          f'fill beside a whole channel: rc={rc} {err!r}')


def version3(tmp):
    '''version 3: the encodings, the source identifier, a period, and
    nanosecond times; a file of both versions joins.'''
    x = series(120, 8)
    flt = series(120, 9, 'float')
    t = datetime.datetime(2026, 12, 3, 18, 0, 0, 1)
    for enc, data in ((1, (x // 64).astype(np.int16)), (3, x),
                      (4, flt.astype(np.float32)), (5, flt), (10, x),
                      (11, x)):
        f = tmp / f'v3_{enc}.mseed'
        f.write_bytes(rec3(data, t=t, enc=enc, ns=7,
                           extra=b'{"FDSN":{"Time":{"Quality":100}}}'))
        g = mseed.read(f)[0]
        check(g.id == 'XX.N01.00.HHZ' and g.version == 3,
              f'v3 {enc}: id {g.id}')
        check(np.array_equal(g.data, data) and g.data.dtype == data.dtype,
              f'v3 {enc}: samples differ')
        check(str(g.start) == '2026-12-03T18:00:00.000001007',
              f'v3 {enc}: start {g.start}')
    f = tmp / 'v3_period.mseed'
    f.write_bytes(rec3(x[:5], rate=-10.0))
    check(mseed.read(f)[0].d == 10.0, 'v3 period')
    f = tmp / 'v3_sid.mseed'
    f.write_bytes(rec3(x[:5], sid='FDSN:XX_N01__L_H_Z'))
    check(mseed.read(f)[0].id == 'XX.N01..LHZ', 'v3 empty location')
    f = tmp / 'nul.mseed'
    r = bytearray(rec2(x[:5], sid='XX.N1.00.HHZ'))
    r[10:13] = bytes(3)
    f.write_bytes(bytes(r))
    check(mseed.read(f)[0].id == 'XX.N1.00.HHZ', 'v2 codes padded by NUL')
    ## half a sample at 500 sps is 1 ms: 50 ns past it is a gap, 50 ns
    ## short of it joins, decided on integer nanoseconds
    for late, parts in ((1000050, 2), (999950, 1)):
        f = tmp / 'edge.mseed'
        t1 = T0 + datetime.timedelta(seconds=0.12, microseconds=late // 1000)
        f.write_bytes(rec3(x[:60], enc=3) + rec3(x[60:], t=t1, enc=3,
                                                ns=late % 1000))
        got = mseed.read(f)
        check(len(got) == parts, f'edge {late} ns: {len(got)} series')
    f = tmp / 'v2v3.mseed'
    f.write_bytes(rec2(x[:60], enc=3) + rec3(
        x[60:], t=T0 + datetime.timedelta(seconds=0.12), enc=3))
    got = mseed.read(f)
    check(len(got) == 1 and np.array_equal(got[0].data, x),
          'v2 then v3: not joined')


def refusals(tmp):
    x = series(20, 10)
    f = tmp / 'r.mseed'
    f.write_bytes(b'')
    refuses('empty', 'the file is empty', mseed.read, f)
    f.write_bytes(rec2(x)[:300])
    refuses('truncated', 'states 512 bytes, and the file ends 300',
            mseed.read, f)
    f.write_bytes(b'000001V 010012602.3' + bytes(493))
    refuses('volume', 'SEED control header (V)', mseed.read, f)
    f.write_bytes(rec2(x, b1000=False))
    refuses('no 1000', 'has no blockette 1000', mseed.read, f)
    r = bytearray(rec2(x))
    r[52] = 19
    f.write_bytes(bytes(r))
    refuses('steim-3', 'encoded as 19 (Steim-3), which is not read',
            mseed.read, f)
    f.write_bytes(b'hello world, this is no record at all' + bytes(40))
    refuses('garbage', 'does not start a miniSEED record', mseed.read, f)
    r = bytearray(rec2(x))
    r[20:22] = b'\xff\xff'
    f.write_bytes(bytes(r))
    refuses('year', 'read as a date in neither byte order', mseed.read, f)
    r = bytearray(rec2(series(100, 11), enc=10))
    struct.pack_into('>H', r, 30, 120)
    f.write_bytes(bytes(r))
    refuses('short frames', 'states 120 samples, and its frames hold 100',
            mseed.read, f)

    rc, err = run('from=rsf', 'to=mseed', 'a.rsf', 'b.mseed')
    check(rc == 1 and 'to=mseed is not a format this tool writes' in err,
          f'to=mseed: {err!r}')


def main():
    with tempfile.TemporaryDirectory(prefix='gb-mseed-') as td:
        tmp = Path(td)
        encodings(tmp)
        integrity(tmp)
        times(tmp)
        joins(tmp)
        review(tmp)
        channels(tmp)
        fills(tmp)
        version3(tmp)
        refusals(tmp)
    print(f'mseed: {CHECKS} checks, {FAILED} failed')
    return 1 if FAILED else 0


if __name__ == '__main__':
    sys.exit(main())

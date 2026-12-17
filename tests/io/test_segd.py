#!/usr/bin/env python3
# the SEG-D suite: records written from the spec, read back, and every refusal.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: implements SEG-D rev 1, rev 2.0 and rev 2.1, see docs/specs/segd-v1.md
'''
the SEG-D suite: records written from the spec, read back, and every
refusal by name.

The records are made here, by a small writer of the suite's own
written from the same standards as the reader (SEG-D revisions 1, 2.0
and 2.1), so nothing outside the tree makes a fixture and no cut of a
real record is used. The reader is held to the samples, times and
header fields the writer put in, and the converter to the axes, keys,
table and sentences of docs/specs/segd-v1.md.

    python3 -B tests/io/test_segd.py
'''
import contextlib
import io
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent
                       / 'python'))

from gabbro.io import convert, rsf, segd                      # noqa: E402

CHECKS = 0
FAILED = 0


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
        rc = convert.main([str(a) for a in argv])
    return rc, err.getvalue()


def refuses(what, needle, path, *opts):
    '''a conversion refused, its sentence holding needle.'''
    rc, err = run('from=segd', 'to=rsf', path, path.with_suffix('.rsf'),
                  'hdr=none', 'pack=y', *opts)
    check(rc == 1 and needle in err, f'{what}: rc={rc}, {err!r} lacks '
          f'{needle!r}')


## ---- the suite's own writer, from the spec -------------------------

def put_bcd(blk, byte, nib, ndig, val):
    '''ndig BCD digits of val into a block from byte (counted from 1),
    from its high nibble (nib 0) or low (nib 1); val None writes all F.'''
    digs = [15] * ndig if val is None else \
        [int(c) for c in f'{val:0{ndig}d}']
    for k, x in enumerate(digs):
        at = byte - 1 + (nib + k) // 2
        if (nib + k) % 2 == 0:
            blk[at] = (blk[at] & 0x0F) | (x << 4)
        else:
            blk[at] = (blk[at] & 0xF0) | x


def put_u(blk, byte, n, val):
    blk[byte - 1:byte - 1 + n] = int(val).to_bytes(n, 'big')


def put_s(blk, byte, n, val):
    blk[byte - 1:byte - 1 + n] = int(val).to_bytes(n, 'big', signed=True)


def gh1(fmt=8058, year=13, doy=64, hh=9, mm=0, ss=0, nadd=2, base=32,
        ncs=1, nskew=0, next_=0, nextern=0, nst=1, file=100, rl=None,
        manuf=9, serial=1234, const=0):
    b = bytearray(32)
    put_bcd(b, 1, 0, 4, file)
    put_bcd(b, 3, 0, 4, fmt)
    put_bcd(b, 5, 0, 12, const)
    put_bcd(b, 11, 0, 2, year)
    b[11] = nadd << 4
    put_bcd(b, 12, 1, 3, doy)
    put_bcd(b, 14, 0, 2, hh)
    put_bcd(b, 15, 0, 2, mm)
    put_bcd(b, 16, 0, 2, ss)
    put_bcd(b, 17, 0, 2, manuf)
    put_bcd(b, 18, 0, 4, serial)
    b[22] = base
    b[25] = 0x80
    put_bcd(b, 26, 1, 3, rl)
    put_bcd(b, 28, 0, 2, nst)
    put_bcd(b, 29, 0, 2, ncs)
    put_bcd(b, 30, 0, 2, nskew)
    put_bcd(b, 31, 0, 2, next_)
    put_bcd(b, 32, 0, 2, nextern)
    return b


def gh2(rev=(2, 0), file=100, ncs=0, next_=0, nextern=0, ntrail=0,
        erl=3_600_000, seq=0):
    b = bytearray(32)
    put_u(b, 1, 3, file)
    put_u(b, 4, 2, ncs)
    put_u(b, 6, 2, next_)
    put_u(b, 8, 2, nextern)
    b[10], b[11] = rev
    put_u(b, 13, 2, ntrail)
    put_u(b, 15, 3, erl)
    b[18] = 2
    put_u(b, 21, 2, seq)
    return b


def ghn(n, sset=1, line=0.0, point=0.0, index=1, angle=0):
    b = bytearray(32)
    for byte, val in ((4, line), (9, point)):
        whole = int(np.floor(val))
        put_s(b, byte, 3, whole)
        put_u(b, byte + 3, 2, round((val - whole) * 65536))
    b[13], b[14], b[15] = index, 1, 1
    put_s(b, 17, 2, angle)
    b[18], b[19] = n, sset
    return b


def csd(cs=1, st=1, channels=4, ctype=1, sc=0, the=1, mp=0.0, start=0,
        end=60000, alias=214, aslope=589, lowcut=3, lslope=12,
        notch=(500, 0, 0), stack=1, cs_ff=False):
    b = bytearray(32)
    put_bcd(b, 1, 0, 2, st)
    put_bcd(b, 2, 0, 2, None if cs_ff else cs)
    put_u(b, 3, 2, start // 2)
    put_u(b, 5, 2, end // 2)
    mag = round(abs(mp) * 1024)
    b[7], b[6] = (mag >> 8) | (0x80 if mp < 0 else 0), mag & 0xFF
    put_bcd(b, 9, 0, 4, channels)
    b[10] = ctype << 4
    put_bcd(b, 12, 0, 1, sc)
    b[11] = (b[11] & 0xF0) | 3
    put_bcd(b, 13, 0, 4, alias)
    put_bcd(b, 15, 1, 3, aslope)
    put_bcd(b, 17, 0, 4, lowcut)
    put_bcd(b, 19, 1, 3, lslope)
    for k, x in enumerate(notch):
        put_bcd(b, 21 + 2 * k, 0, 4, x)
    put_u(b, 27, 2, cs)
    b[28] = the
    b[29] = stack
    return b


def encode(x, fmt):
    if fmt == 8058:
        return np.asarray(x, '>f4').tobytes()
    if fmt == 8038:
        return np.asarray(x, '>i4').tobytes()
    v = np.asarray(x, np.int64) & 0xFFFFFF
    return np.stack([(v >> 16) & 255, (v >> 8) & 255, v & 255],
                    axis=1).astype(np.uint8).tobytes()


def trace(x, fmt, cs=1, st=1, num=1, file=100, tw=0, skew=0, edit=0,
          tbw=0, nthe=1, rline=7, rpoint=101, rindex=1, ext_tail=None,
          cs_ff=False, file_ff=False, ns=None):
    h = bytearray(20)
    put_bcd(h, 1, 0, 4, None if file_ff else file)
    put_bcd(h, 3, 0, 2, None if cs_ff else st)
    put_bcd(h, 4, 0, 2, None if cs_ff else cs)
    put_bcd(h, 5, 0, 4, num)
    put_u(h, 7, 3, tw)
    h[9] = nthe
    h[10] = skew
    h[11] = edit
    put_u(h, 13, 3, tbw)
    put_u(h, 16, 2, cs)
    put_u(h, 18, 3, file)
    exts = b''
    if nthe:
        e = bytearray(32)
        put_s(e, 1, 3, rline)
        put_s(e, 4, 3, rpoint)
        put_s(e, 7, 1, rindex)
        put_u(e, 8, 3, len(x) if ns is None else ns)
        if ext_tail is not None:
            e[10:32] = ext_tail
        exts = bytes(e) + bytes(range(1, 33)) * (nthe - 1)
    return bytes(h) + exts + encode(x, fmt)


def record(fmt=8058, rev=(2, 0), sets=None, gh1_kw=None, gh2_kw=None,
           sources=((1, 101.5, 2003.25),), nskew=0, next_=0, nextern=0,
           ntrail=0, label=None, tail=b''):
    '''a record of channel sets, each (csd keywords, [trace bytes]).'''
    sets = sets or []
    kw1  = dict(fmt=fmt, nadd=1 + len(sources), ncs=len(sets), nskew=nskew,
                next_=next_, nextern=nextern)
    kw1.update(gh1_kw or {})
    kw2  = dict(rev=rev, ntrail=ntrail)
    kw2.update(gh2_kw or {})
    body = bytes(gh1(**kw1)) + bytes(gh2(**kw2))
    for n, (sset, line, point) in enumerate(sources, start=3):
        body += bytes(ghn(n, sset, line, point))
    body += b''.join(bytes(csd(**c)) for c, _ in sets)
    body += bytes(32) * (nskew + next_ + nextern)
    body += b''.join(t for _, ts in sets for t in ts)
    body += bytes(32) * ntrail
    head = b''
    if label is not None:
        head = (b'   1' + label.encode() + b'RECORD').ljust(128, b' ')
    return head + body + tail


def lalor_like(fmt=8058, n=6, ns=500, **kw):
    '''one seismic channel set of n traces with three extensions, the
    way the Lalor records lay theirs out.'''
    rng = np.random.default_rng(5)
    xs  = [rng.normal(size=ns).astype(np.float32) if fmt == 8058 else
           rng.integers(-2**23, 2**23, size=ns) for _ in range(n)]
    ts  = [trace(x, fmt, num=k + 1, nthe=3, rline=7, rpoint=101 + k)
           for k, x in enumerate(xs)]
    return record(fmt=fmt, sets=[(dict(channels=n, the=3), ts)], **kw), xs


def write(tmp, name, data):
    p = tmp / name
    p.write_bytes(data)
    return p


def table(path):
    g = rsf.open(path)
    names = [g.header.get(f'key{k}') for k in range(1, 18)]
    return names, np.asarray(g)


## ---- the cases -----------------------------------------------------

def basics(tmp):
    '''a revision 2.0 record laid out as the Lalor ones are.'''
    data, xs = lalor_like(next_=3)
    f = write(tmp, 'rec.sgd', data)
    out, hdr = tmp / 'rec.rsf', tmp / 'rec_hdr.rsf'
    rc, err = run('from=segd', 'to=rsf', f, out, f'hdr={hdr}', 'pack=y')
    check(rc == 0 and err == '', f'basics: rc={rc}, {err!r}')
    g = rsf.open(out)
    check(g.rsf_shape == (500, 6), f'basics: shape {g.rsf_shape}')
    a1, a2 = g.axes
    check((a1.d, a1.o, a1.label, a1.unit) == (0.002, 0.0, 'Time', 's'),
          f'basics: axis 1 {a1}')
    check(a2.label == 'Trace', f'basics: axis 2 {a2}')
    check(g.header.get('epoch1') == '2013-03-05T09:00:00.000000000Z',
          f'basics: epoch1 {g.header.get("epoch1")}')
    check(g.data_format == 'native_float', f'basics: {g.data_format}')
    check(all(np.array_equal(np.asarray(g)[k], xs[k]) for k in range(6)),
          'basics: the samples differ')
    want = {'segd_rev': '2.0', 'segd_format': '8058', 'segd_file': '100',
            'segd_manufacturer': '9', 'segd_serial': '1234',
            'segd_base_scan': '2', 'segd_record_length': '3600',
            'segd_extended_blocks': '3', 'segd_trailer_blocks': '0',
            'segd_source1_line': '101.5', 'segd_source1_point': '2003.25',
            'segd_cs1_type': '1', 'segd_cs1_channels': '6',
            'segd_cs1_alias': '214', 'segd_cs1_alias_slope': '589',
            'segd_cs1_lowcut': '3', 'segd_cs1_lowcut_slope': '12',
            'segd_cs1_notch1': '50', 'segd_cs1_end': '60000',
            'segd_cs1_stack': '1'}
    for key, val in want.items():
        check(str(g.header.get(key)).strip('"') == val,
              f'basics: {key}={g.header.get(key)}, not {val}')
    check('segd_sequence' not in g.header, 'basics: 2.0 has no sequence')
    names, t = table(hdr)
    check(tuple(names) == segd.TRACE_ROWS, f'basics: rows {names}')
    check(t.shape == (6, 17), f'basics: table shape {t.shape}')
    row = dict(zip(segd.TRACE_ROWS, t[3]))
    want = {'file': 100, 'scantype': 1, 'chanset': 1, 'trace': 4,
            'tw256': 0, 'nthe': 3, 'rline': 7, 'rlinef': 0, 'rpoint': 104,
            'rpointf': 0, 'rindex': 1, 'ns': 500, 'sensor': 0,
            'chantype': 1}
    for key, val in want.items():
        check(row[key] == val, f'basics: row {key}={row[key]}, not {val}')


def times(tmp):
    '''the timing word and skew to o1, and the century rule.'''
    x  = np.arange(40, dtype=np.float32)
    ts = [trace(x, 8058, num=1, tw=10 * 256 + 128, skew=64)]
    f  = write(tmp, 'tw.sgd', record(sets=[(dict(channels=1), ts)]))
    rc, err = run('from=segd', 'to=rsf', f, tmp / 'tw.rsf', 'hdr=none',
                  'pack=y')
    a1 = rsf.open(tmp / 'tw.rsf').axes[0] if rc == 0 else None
    check(rc == 0 and a1 is not None and abs(a1.o - 0.011) < 1e-12,
          f'times: o1 {a1}, {err!r}')
    for yy, year in ((99, 1999), (70, 1970), (69, 2069), (0, 2000)):
        f = write(tmp, f'y{yy}.sgd', record(
            sets=[(dict(channels=1), [trace(x, 8058)])],
            gh1_kw=dict(year=yy, doy=1, hh=0)))
        check(segd.open(f).t0 == int(np.datetime64(f'{year}-01-01', 'ns')
                                     .astype(np.int64)),
              f'times: year {yy:02d} is not {year}')


def formats(tmp):
    '''8038 and 8036 to the byte, negatives sign extended.'''
    x = np.array([0, 1, -1, 2**23 - 1, -2**23, 12345, -54321])
    for fmt, vals in ((8036, x), (8038, np.append(x, [2**31 - 1, -2**31]))):
        f = write(tmp, f'f{fmt}.sgd', record(
            fmt=fmt, sets=[(dict(channels=1), [trace(vals, fmt)])]))
        out = tmp / f'f{fmt}.rsf'
        rc, err = run('from=segd', 'to=rsf', f, out, 'hdr=none', 'pack=y')
        g = rsf.open(out) if rc == 0 else None
        check(g is not None and g.data_format == 'native_int' and
              np.array_equal(np.asarray(g)[0], vals),
              f'formats: {fmt} {err!r}')


def revisions(tmp):
    '''rev 1.0 leaves extension 1's tail unread; 2.1 reads the sequence
    and the fractional receiver numbers.'''
    x    = np.ones(10, np.float32)
    junk = bytes([0xFF] * 22)
    f = write(tmp, 'r1.sgd', record(rev=(1, 0), sets=[(dict(
        channels=1), [trace(x, 8058, ext_tail=junk)])]))
    rec = segd.open(f)
    check(rec.rev == (1, 0) and rec.traces[0].row['sensor'] == 0 and
          rec.traces[0].row['rlinef'] == 0, f'revisions: 1.0 {rec.traces}')
    check(rec.keys([1])['segd_rev'] == '1.0', 'revisions: 1.0 text')
    tail = bytearray(22)
    put_s(tail, 1, 3, -13)                  # line -12.5: whole part -13
    put_u(tail, 4, 2, 32768)
    put_s(tail, 6, 3, 2040)                 # point 2040.25
    put_u(tail, 9, 2, 16384)
    tail[10] = 2                            # a vertical geophone
    t = bytearray(trace(x, 8058, ext_tail=bytes(tail)))
    t[20:26] = b'\xff' * 6
    f = write(tmp, 'r21.sgd', record(rev=(2, 1), gh2_kw=dict(seq=7),
                                     sets=[(dict(channels=1), [bytes(t)])]))
    hdr = tmp / 'r21_hdr.rsf'
    rc, err = run('from=segd', 'to=rsf', f, tmp / 'r21.rsf', f'hdr={hdr}',
                  'pack=y')
    check(rc == 0, f'revisions: 2.1 rc={rc}, {err!r}')
    g = rsf.open(tmp / 'r21.rsf')
    check(g.header.get('segd_rev') == '2.1' and
          g.header.get('segd_sequence') == '7',
          f'revisions: 2.1 keys {g.header.get("segd_rev")} '
          f'{g.header.get("segd_sequence")}')
    row = dict(zip(segd.TRACE_ROWS, table(hdr)[1][0]))
    check((row['rline'], row['rlinef'], row['rpoint'], row['rpointf'],
           row['sensor']) == (-13, 32768, 2040, 16384, 2),
          f'revisions: 2.1 receiver {row}')


def layout(tmp):
    '''the label, the counts through FF, the binary numbers, and a
    manufacturer's extensions, all stepped over or followed.'''
    data, xs = lalor_like(n=2)
    f = write(tmp, 'lab.sgd', record(label='SD2.0', sets=[(dict(
        channels=2, the=3), [trace(x, 8058, num=k + 1, nthe=3) for k, x in
                             enumerate(xs)])]))
    rec = segd.open(f)
    check(rec.label == 'SD2.0' and np.array_equal(rec.samples(rec.traces[1]),
                                                  xs[1]),
          f'layout: label {rec.label}')
    check(rec.keys([1]).get('segd_label_rev') == 'SD2.0',
          'layout: segd_label_rev')
    x = np.arange(8, dtype=np.float32)
    f = write(tmp, 'ff.sgd', record(
        sets=[(dict(cs=120, channels=1, cs_ff=True),
               [trace(x, 8058, cs=120, cs_ff=True, file_ff=True,
                      file=123456)])],
        nskew=2, next_=4, nextern=150, ntrail=3,
        gh1_kw=dict(file=None, ncs=None, nextern=None, rl=None),
        gh2_kw=dict(file=123456, ncs=1, nextern=150, erl=12000)))
    rec = segd.open(f)
    check((rec.file, rec.ncs, rec.nextended, rec.nexternal, rec.ntrailer,
           rec.record_length) == (123456, 1, 4, 150, 3, 12.0),
          f'layout: counts {rec.file} {rec.ncs} {rec.nextended} '
          f'{rec.nexternal} {rec.ntrailer} {rec.record_length}')
    tr = rec.traces[0]
    check(tr.row['chanset'] == 120 and tr.row['file'] == 123456 and
          np.array_equal(rec.samples(tr), x), f'layout: binary {tr.row}')
    f = write(tmp, 'rl.sgd', record(sets=[(dict(channels=1), [trace(
        x, 8058)])], gh1_kw=dict(rl=105)))
    check(abs(segd.open(f).record_length - 10.752) < 1e-9,
          'layout: a BCD record length of 10.5 is 10.752 s')


def chansets(tmp):
    '''an auxiliary channel set beside a seismic one of another length.'''
    aux = np.arange(50, dtype=np.float32)
    sei = [np.full(100, k, np.float32) for k in range(3)]
    f = write(tmp, 'two.sgd', record(sets=[
        (dict(cs=1, channels=1, ctype=2), [trace(aux, 8058, cs=1)]),
        (dict(cs=2, channels=3, ctype=1, sc=1),
         [trace(x, 8058, cs=2, num=k + 1) for k, x in enumerate(sei)])]))
    rc, err = run('from=segd', 'to=rsf', f, tmp / 'two.rsf', 'hdr=none')
    check(rc == 1 and 'channel set 2 (seismic) has 100 samples at 0.001 s'
          in err and 'channel set 1 (time break) has 50 samples at 0.002 s'
          in err and 'chanset=' in err, f'chansets: {err!r}')
    out = tmp / 'two2.rsf'
    rc, err = run('from=segd', 'to=rsf', f, out, 'hdr=none', 'chanset=2',
                  'pack=y')
    g = rsf.open(out) if rc == 0 else None
    check(g is not None and g.rsf_shape == (100, 3) and g.axes[0].d == 0.001
          and np.array_equal(np.asarray(g)[2], sei[2]) and
          'segd_cs2_sc' in g.header and 'segd_cs1_type' not in g.header,
          f'chansets: chanset=2 {err!r}')
    refuses('chansets: none such', 'chanset=7 names no channel set of', f,
            'chanset=7')
    rc, err = run('from=segy', 'to=rsf', f, tmp / 'x.rsf', 'hdr=none',
                  'chanset=2')
    check(rc == 1 and 'with from=segd only' in err, f'chansets: segy {err!r}')


def skews(tmp):
    '''traces that start apart are written on the grid most share, with
    a line; a first timing word just under 65536 ms is just before time
    zero, unless the channel set starts after 32768 ms.'''
    x  = np.zeros(20, np.float32)
    ts = [trace(x, 8058, num=1), trace(x, 8058, num=2),
          trace(x, 8058, num=3, rpoint=555, tw=797),
          trace(x, 8058, num=4, tw=2**24 - 1)]
    f  = write(tmp, 'sk.sgd', record(sets=[(dict(channels=4), ts)]))
    hdr = tmp / 'sk_hdr.rsf'
    rc, err = run('from=segd', 'to=rsf', f, tmp / 'sk.rsf', f'hdr={hdr}',
                  'pack=y')
    check(rc == 0 and '2 of 4 traces start off the first sample most '
          'share (0 s after time zero), 1 of them by more than half a '
          'sample, by up to 0.003113281 s (1.557 '
          'samples) at trace 3 (receiver line 7, point 555)' in err,
          f'skews: {err!r}')
    check(rc == 0 and rsf.open(tmp / 'sk.rsf').axes[0].o == 0.0,
          'skews: o1 is the start most share')
    t = table(hdr)[1] if rc == 0 else None
    check(t is not None and t[3][4] == -1 and t[2][4] == 797,
          f'skews: tw256 {None if t is None else t[:, 4]}')
    ts = [trace(x, 8058, tw=2**24 - 1)]
    f  = write(tmp, 'late.sgd', record(sets=[(dict(channels=1,
                                                   start=40000), ts)]))
    check(segd.open(f).traces[0].row['tw256'] == 2**24 - 1,
          'skews: a set from 40 s reads the word unsigned')


def lenient(tmp):
    '''a bad nibble in a field only a key rests on leaves the key out.'''
    x = np.zeros(4, np.float32)
    data = bytearray(record(sets=[(dict(channels=1), [trace(x, 8058)])]))
    data[16] = 0xA1                         # the manufacturer code
    f = write(tmp, 'man.sgd', bytes(data))
    rc, err = run('from=segd', 'to=rsf', f, tmp / 'man.rsf', 'hdr=none',
                  'pack=y')
    check(rc == 0 and 'manufacturer code (byte offset 16)' in err and
          'segd_manufacturer' not in rsf.open(tmp / 'man.rsf').header,
          f'lenient: {err!r}')


def refusals(tmp):
    x  = np.zeros(4, np.float32)
    ok = [(dict(channels=1), [trace(x, 8058)])]
    cases = (
        ('rev 3.1', 'states SEG-D revision 3.1', record(rev=(3, 1), sets=ok)),
        ('rev 2.2', 'revisions 1, 2.0 and 2.1 are read',
         record(rev=(2, 2), sets=ok)),
        ('no block 2', 'states no revision',
         bytes(gh1(nadd=0)) + bytes(csd())),
        ('8015', 'format code 8015 (20-bit binary demultiplexed)',
         record(fmt=8015, sets=ok)),
        ('0058', 'format code 0058 (32-bit IEEE multiplexed)',
         record(fmt=58, sets=ok)),
        ('two scan types', 'states 2 scan types per record',
         record(sets=ok, gh1_kw=dict(nst=2))),
        ('no extension', 'has no trace header extension',
         record(sets=[(dict(channels=1), [trace(x, 8058, nthe=0)])])),
        ('wrong set', 'names scan type 1, channel set 2',
         record(sets=[(dict(channels=1), [trace(x, 8058, cs=2)])])),
        ('bad year', 'the year (byte offset 10) holds the nibble A',
         record(sets=ok, gh1_kw=dict(year=None))[:10] + b'\xa3'
         + record(sets=ok)[11:]),
        ('cut short', 'cut short in the samples of trace 1',
         record(sets=ok)[:-3]),
        ('a second record', '32 bytes follow the general trailer',
         record(sets=ok, tail=bytes(32))),
        ('empty', 'the file is empty', b''),
        ('a bad time', 'not a time of day of a year',
         record(sets=ok, gh1_kw=dict(hh=25))),
    )
    for what, needle, data in cases:
        refuses(f'refusals: {what}', needle, write(tmp, 'bad.sgd', data))
    rc, err = run('from=segd', 'to=rsf', write(tmp, 'ok.sgd', record(
        sets=ok)), tmp / 'ok.rsf')
    check(rc == 1 and 'reading SEG-D drops nothing quietly' in err,
          f'refusals: no hdr= {err!r}')


def main():
    with tempfile.TemporaryDirectory(prefix='gb-segd-') as td:
        tmp = Path(td)
        basics(tmp)
        times(tmp)
        formats(tmp)
        revisions(tmp)
        layout(tmp)
        chansets(tmp)
        skews(tmp)
        lenient(tmp)
        refusals(tmp)
    print(f'test_segd: {CHECKS} checks, {FAILED} failed')
    return 1 if FAILED else 0


if __name__ == '__main__':
    sys.exit(main())

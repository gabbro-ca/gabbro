#!/usr/bin/env python3
# the converter suite: segy to rsf to segy, byte-identical, and every refusal.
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
the converter suite: segy to rsf to segy, byte-identical, and every
refusal by name.

This drives gabbro.io.convert.main the way the convert tool does,
through argv, so the whole seam below the C shim is under test: the
pair table, the axis derivation, the segy_ keys on the cube, the
header table with its key names, the prose dumps, and the round trip
that is the phase 6 exit condition in miniature.

    python3 -B tests/io/test_convert.py
'''
import contextlib
import io
import os
import struct
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent
                       / 'python'))

from gabbro.io import convert, rsf, segy                      # noqa: E402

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
        rc = convert.main(list(argv))
    return rc, err.getvalue()


def ok(what, *argv):
    rc, err = run(*argv)
    check(rc == 0, f'{what}: rc={rc}, stderr={err.strip()!r}')
    return err


def refuses(what, needle, *argv):
    rc, err = run(*argv)
    check(rc == 1 and needle in err,
          f'{what}: rc={rc}, stderr={err.strip()!r} lacks {needle!r}')


def make_line(path, ntraces=6, ns=25):
    '''a small segy line via the writer test_segy already held to
    hand-built bytes: ibm floats, a real table, reel fields, prose.'''
    rng = np.random.default_rng(7)
    data = (rng.standard_normal((ntraces, ns)) * 100).astype(np.float32)
    table = segy._minimal_headers(ntraces, ns, 2000, delrt=200)
    table[:, segy.TRACE_NAMES['offset'] - 1] = \
        100 * np.arange(1, ntraces + 1)
    table[:, segy.TRACE_NAMES['cdp'] - 1] = 41
    reel = {'hdt': 2000, 'lino': 12, 'tsort': 2, 'mfeet': 1,
            'fold': 30}
    segy.write(path, data, headers=table, reel=reel, fmt=1)
    return path.read_bytes(), data, table


MINUTE = 1500                       # samples of a one-minute trace at 40 ms


def make_timed(path, starts, basis=4, year=2025, day=227, ns=MINUTE,
               hdt=40000, edit=None):
    '''a node's channel as recorders write it: one trace a minute, each
    trace's start in bytes 157-168. starts are seconds after midnight
    of the day; sample j of trace i holds 100000 i + j, so any sample
    read names where it came from. edit(table) may change the table.'''
    ntr  = len(starts)
    data = (100000 * np.arange(ntr)[:, None]
            + np.arange(ns)[None, :]).astype(np.float32)
    tab  = segy._minimal_headers(ntr, ns, hdt)
    name = segy.TRACE_NAMES
    for i, s in enumerate(starts):
        tab[i, name['year'] - 1]   = year
        tab[i, name['day'] - 1]    = day
        tab[i, name['hour'] - 1]   = s // 3600
        tab[i, name['minute'] - 1] = s // 60 % 60
        tab[i, name['sec'] - 1]    = s % 60
        tab[i, name['timbas'] - 1] = basis
        tab[i, name['trid'] - 1]   = 12
    if edit is not None:
        edit(tab)
    segy.write(path, data, headers=tab, reel={'hdt': hdt})
    return data, tab


def check_part(tmp):
    '''reading part of a SEG-Y file (spec, reading part of a file):
    traces by f2= and n2=, and a UTC window by start= and end=, each
    against the whole file read and then cut.'''
    line = tmp / 'part.sgy'
    _, _, _ = make_line(line, ntraces=9, ns=25)
    whole = segy.open(line)
    full, ftab = whole.data, whole.headers

    ## traces by number, as gbwindow names them
    out, hdr = tmp / 'part.rsf', tmp / 'part_hdr.rsf'
    ok('f2= n2= read', 'from=segy', 'to=rsf', str(line), str(out),
       f'hdr={hdr}', 'f2=2', 'n2=3', 'pack=y')
    g, h = rsf.open(out), rsf.open(hdr)
    check(g.rsf_shape == (25, 3) and np.array_equal(np.asarray(g), full[2:5])
          and g.axes[1].o == 2.0 and g.axes[0].o == 0.2,
          f'f2=2 n2=3: shape {g.rsf_shape}, o2 {g.axes[1].o}')
    check(h.rsf_shape == (92, 3) and np.array_equal(np.asarray(h), ftab[2:5])
          and h.axes[1].o == 2.0, f'f2=2 n2=3 table: {h.rsf_shape}')
    ok('f2= from the end', 'from=segy', 'to=rsf', str(line), str(out),
       'hdr=none', 'f2=-2', 'pack=y')
    g = rsf.open(out)
    check(g.rsf_shape == (25, 2) and np.array_equal(np.asarray(g), full[7:]),
          f'f2=-2: shape {g.rsf_shape}')
    ok('n2= alone', 'from=segy', 'to=rsf', str(line), str(out),
       'hdr=none', 'n2=1', 'pack=y')
    check(np.array_equal(np.asarray(rsf.open(out)).reshape(1, -1), full[:1]),
          'n2=1 is not the first trace')
    refuses('f2= past the file', 'f2=9 names no trace', 'from=segy',
            'to=rsf', str(line), str(out), 'hdr=none', 'f2=9')
    refuses('n2= past the file', 'from f2=7 n2= is at most 2',
            'from=segy', 'to=rsf', str(line), str(out), 'hdr=none',
            'f2=7', 'n2=3')
    refuses('n2=0', 'n2=0 keeps no trace', 'from=segy', 'to=rsf',
            str(line), str(out), 'hdr=none', 'n2=0')
    refuses('f2= not a number', 'f2= takes a whole number', 'from=segy',
            'to=rsf', str(line), str(out), 'hdr=none', 'f2=two')
    refuses('f2= with from=su', 'read with from=segy only', 'from=su',
            'to=rsf', str(line), str(out), 'hdr=none', 'f2=1')
    ## only the traces asked for are read: a trace outside the range
    ## that states another length refuses the whole file, not the range
    vary = tmp / 'vary_part.sgy'
    body = bytearray(line.read_bytes())
    at   = 3600 + 8 * (240 + 25 * 4) + 114
    body[at:at + 2] = struct.pack('>H', 24)
    vary.write_bytes(bytes(body))
    refuses('the whole file with a trace of another length',
            'varying trace lengths', 'from=segy', 'to=rsf', str(vary),
            str(out), 'hdr=none')
    ok('a range clear of that trace', 'from=segy', 'to=rsf', str(vary),
       str(out), 'hdr=none', 'f2=0', 'n2=8', 'pack=y')

    ## a UTC window from a node's minutes: 16:50 to 16:57 of 15 August
    ## 2025 (day 227); the window 16:51:59.5 to 16:53:00.1 keeps samples
    ## 1488 of the minute from 16:51 on to sample 2 of the one at 16:53
    node = tmp / 'node.sgy'
    t50  = 16 * 3600 + 50 * 60
    data, tab = make_timed(node, [t50 + 60 * i for i in range(8)])
    flat = data.reshape(-1)
    win, whdr = tmp / 'win.rsf', tmp / 'win_hdr.rsf'
    ok('a time window', 'from=segy', 'to=rsf', str(node), str(win),
       f'hdr={whdr}', 'start=2025-08-15T16:51:59.5Z',
       'end=2025-08-15T16:53:00.1Z', 'pack=y')
    g, h = rsf.open(win), rsf.open(whdr)
    want = flat[MINUTE + 1488:3 * MINUTE + 3]
    check(g.rsf_shape == (1515, 1) and np.array_equal(
          np.asarray(g).reshape(-1), want) and g.axes[0].o == 0.0
          and g.axes[0].d == 0.04,
          f'the window: shape {g.rsf_shape}, first {np.asarray(g).flat[0]}')
    check(g.header.get('epoch1') == '2025-08-15T16:51:59.520000000Z',
          f'the window\'s epoch1 {g.header.get("epoch1")}')
    check(h.rsf_shape == (92, 3) and np.array_equal(np.asarray(h), tab[1:4])
          and h.axes[1].o == 1.0,
          f'the window\'s table {h.rsf_shape}, o2 {h.axes[1].o}')
    ## on the trace boundaries: one whole minute, and a start between
    ## a minute's last sample and the next one's first
    ok('one whole minute', 'from=segy', 'to=rsf', str(node), str(win),
       f'hdr={whdr}', 'start=2025-08-15T16:52:00Z',
       'end=2025-08-15T16:53:00Z', 'pack=y')
    g, h = rsf.open(win), rsf.open(whdr)
    check(np.array_equal(np.asarray(g).reshape(-1), data[2])
          and h.rsf_shape == (92, 1) and h.axes[1].o == 2.0
          and g.header.get('epoch1') == '2025-08-15T16:52:00.000000000Z',
          f'one minute: {g.rsf_shape}, {h.rsf_shape}')
    ok('a start after a minute\'s last sample', 'from=segy', 'to=rsf',
       str(node), str(win), f'hdr={whdr}',
       'start=2025-08-15T16:52:59.97Z', 'end=2025-08-15T16:53:01Z',
       'pack=y')
    g, h = rsf.open(win), rsf.open(whdr)
    check(np.array_equal(np.asarray(g).reshape(-1), data[3, :25])
          and h.axes[1].o == 3.0,
          f'start after the last sample: {np.asarray(g).flat[0]}, '
          f'o2 {h.axes[1].o}')
    ok('the whole file', 'from=segy', 'to=rsf', str(node), str(win),
       'hdr=none', 'start=2025-08-15T16:50:00Z',
       'end=2025-08-15T16:58:00Z', 'pack=y')
    check(np.array_equal(np.asarray(rsf.open(win)).reshape(-1), flat),
          'the window of the whole file is not the file')
    for what, needle, t0, t1 in (
            ('before the first sample', 'before the file\'s first sample',
             '2025-08-15T16:49:59Z', '2025-08-15T16:50:10Z'),
            ('after the last sample', 'after the file\'s last sample',
             '2025-08-15T16:58:00Z', '2025-08-15T16:58:10Z'),
            ('ending after the last sample', 'ends at '
             '2025-08-15T16:58:00.040000000Z, after the file\'s last',
             '2025-08-15T16:57:50Z', '2025-08-15T16:58:00.04Z'),
            ('between two samples', 'holds no sample of the grid',
             '2025-08-15T16:51:00.01Z', '2025-08-15T16:51:00.02Z')):
        refuses(f'a window {what}', needle, 'from=segy', 'to=rsf',
                str(node), str(win), 'hdr=none', f'start={t0}',
                f'end={t1}')
    for what, needle, args in (
            ('start= alone', 'start= and end= are given together',
             ['start=2025-08-15T16:51:00Z']),
            ('end= before start=', 'is not after start=',
             ['start=2025-08-15T16:52:00Z', 'end=2025-08-15T16:51:00Z']),
            ('a time not in the epoch form', 'is not an instant of UTC',
             ['start=2025-08-15 16:51:00', 'end=2025-08-15T16:52:00Z']),
            ('a day that is not', 'is not an instant of UTC',
             ['start=2025-02-30T16:51:00Z', 'end=2025-08-15T16:52:00Z']),
            ('traces and a time both', 'give the one pair or the other',
             ['f2=1', 'start=2025-08-15T16:51:00Z',
              'end=2025-08-15T16:52:00Z'])):
        refuses(what, needle, 'from=segy', 'to=rsf', str(node), str(win),
                'hdr=none', *args)

    ## a minute missing, two at once, starts that go back, and the
    ## time bases a window cannot read
    gap = tmp / 'gap.sgy'
    make_timed(gap, [t50, t50 + 60, t50 + 180, t50 + 240])
    refuses('a window across a gap', 'the window holds a gap of 60 s '
            '(1500 samples) between trace 2 and trace 3', 'from=segy',
            'to=rsf', str(gap), str(win), 'hdr=none',
            'start=2025-08-15T16:51:30Z', 'end=2025-08-15T16:53:30Z')
    refuses('a window that starts in a gap', 'the window starts in a gap',
            'from=segy', 'to=rsf', str(gap), str(win), 'hdr=none',
            'start=2025-08-15T16:52:30Z', 'end=2025-08-15T16:53:30Z')
    ok('a window clear of the gap', 'from=segy', 'to=rsf', str(gap),
       str(win), 'hdr=none', 'start=2025-08-15T16:53:30Z',
       'end=2025-08-15T16:54:30Z', 'pack=y')
    dup = tmp / 'dup.sgy'
    make_timed(dup, [t50, t50 + 60, t50 + 60, t50 + 120])
    for t0, t1 in (('16:50:30', '16:52:30'), ('16:50:30', '16:51:30'),
                   ('16:51:30', '16:51:40')):
        refuses(f'two channels interleaved, {t0} to {t1}',
                'an overlap of 60 s', 'from=segy', 'to=rsf', str(dup),
                str(win), 'hdr=none', f'start=2025-08-15T{t0}Z',
                f'end=2025-08-15T{t1}Z')
    back = tmp / 'back_in_time.sgy'
    make_timed(back, [t50 + 60 * i for i in (0, 1, 2, 3, 4, 9, 6, 7)])
    refuses('starts that go back', 'which must not go back in time',
            'from=segy', 'to=rsf', str(back), str(win), 'hdr=none',
            'start=2025-08-15T16:55:30Z', 'end=2025-08-15T16:55:40Z')
    for basis, needle in ((1, 'time basis code 1 (local)'),
                          (3, 'time basis code 3 (other)'),
                          (0, 'no time basis code'),
                          (7, 'time basis code 7, which no revision')):
        odd = tmp / f'basis{basis}.sgy'
        make_timed(odd, [t50, t50 + 60], basis=basis)
        refuses(f'time basis {basis}', needle, 'from=segy', 'to=rsf',
                str(odd), str(win), 'hdr=none',
                'start=2025-08-15T16:50:30Z', 'end=2025-08-15T16:50:40Z')
    gmt = tmp / 'gmt.sgy'
    make_timed(gmt, [t50, t50 + 60], basis=2)
    ok('GMT read as UTC', 'from=segy', 'to=rsf', str(gmt), str(win),
       'hdr=none', 'start=2025-08-15T16:50:30Z',
       'end=2025-08-15T16:50:40Z', 'pack=y')
    ## GPS time is 18 s ahead of UTC since 2017: the minute stated as
    ## 16:50:00 GPS began at 16:49:42 UTC
    gps = tmp / 'gps.sgy'
    make_timed(gps, [t50, t50 + 60], basis=5)
    ok('GPS less the leap seconds', 'from=segy', 'to=rsf', str(gps),
       str(win), 'hdr=none', 'start=2025-08-15T16:49:42Z',
       'end=2025-08-15T16:49:43Z', 'pack=y')
    g = rsf.open(win)
    check(np.asarray(g).flat[0] == 0.0 and g.header.get('epoch1')
          == '2025-08-15T16:49:42.000000000Z',
          f'GPS: first {np.asarray(g).flat[0]}, epoch1 '
          f'{g.header.get("epoch1")}')
    old = tmp / 'year.sgy'
    make_timed(old, [t50, t50 + 60], year=25)
    refuses('a two-digit year', 'cannot say its century', 'from=segy',
            'to=rsf', str(old), str(win), 'hdr=none',
            'start=2025-08-15T16:50:30Z', 'end=2025-08-15T16:50:40Z')

    def delay(tab):
        tab[1, segy.TRACE_NAMES['delrt'] - 1] = 20

    def comp(tab):
        tab[1, segy.TRACE_NAMES['trid'] - 1] = 13

    def gps_fix(tab):
        tab[:, segy.TRACE_NAMES['gx'] - 1] = [100, 101]

    for what, edit, needle in (
            ('a delay', delay, 'a delay recording time of 20'),
            ('two components', comp, 'trace identification code 13')):
        odd = tmp / 'odd.sgy'
        make_timed(odd, [t50, t50 + 60], edit=edit)
        refuses(f'a window over {what}', needle, 'from=segy', 'to=rsf',
                str(odd), str(win), 'hdr=none',
                'start=2025-08-15T16:50:30Z', 'end=2025-08-15T16:51:30Z')
    ## the writer sets a dt row that disagrees to the reel's, so the
    ## second trace's is put on its bytes after (bytes 117-118)
    odd = tmp / 'odd.sgy'
    make_timed(odd, [t50, t50 + 60])
    body = bytearray(odd.read_bytes())
    at   = 3600 + (240 + 4 * MINUTE) + 116
    body[at:at + 2] = struct.pack('>H', 20000)
    odd.write_bytes(bytes(body))
    refuses('a window over two intervals', 'a sample interval of 20000',
            'from=segy', 'to=rsf', str(odd), str(win), 'hdr=none',
            'start=2025-08-15T16:50:30Z', 'end=2025-08-15T16:51:30Z')
    odd = tmp / 'odd.sgy'
    make_timed(odd, [t50, t50 + 60], edit=gps_fix)
    err = ok('positions that differ', 'from=segy', 'to=rsf', str(odd),
             str(win), 'hdr=none', 'start=2025-08-15T16:50:30Z',
             'end=2025-08-15T16:51:30Z', 'pack=y')
    check('different receiver positions (gx)' in err,
          f'positions that differ said nothing: {err.strip()!r}')


def main():
    with tempfile.TemporaryDirectory(prefix='gb-convert-') as td:
        tmp = Path(td)
        line = tmp / 'line.sgy'
        original, data, table = make_line(line)

        ## segy -> rsf: the cube, the table, and the keys.
        cube, hdr = tmp / 'line.rsf', tmp / 'hdr.rsf'
        ok('segy to rsf',
           'from=segy', 'to=rsf', str(line), str(cube),
           f'hdr={hdr}', 'pack=y')
        f = rsf.open(cube)
        check(f.rsf_shape == (25, 6), f'cube shape {f.rsf_shape}')
        check(f.axes[0].d == 0.002 and f.axes[0].label == 'Time',
              'time axis wrong')
        check(f.axes[0].o == 0.2, f'o1 {f.axes[0].o}, want 0.2 from '
              f'delrt=200')
        ## the cube holds what the file holds: the ibm-quantized
        ## values, which are within 3 low bits of the random draw.
        ondisk = segy.open(line).data
        check((np.asarray(f) == ondisk).all(), 'cube values differ')
        err = np.abs(ondisk.astype(np.float64) - data.astype(np.float64))
        check((err <= np.abs(data) * 2.0 ** -21).all(),
              'ibm quantization beyond hex alignment')
        check(f.header.get('segy_lino') == '12'
              and f.header.get('segy_format') == '1'
              and f.header.get('segy_text') == 'ebcdic',
              'segy_ keys missing or wrong')
        h = rsf.open(hdr)
        check(h.rsf_shape == (92, 6), f'table shape {h.rsf_shape}')
        check(h.header.get('key12') == 'offset'
              and h.header.get('key90') == 'smunit'
              and h.header.get('key92') == 'thn2',
              'table key names wrong')
        check((np.asarray(h) == table).all(), 'table values differ')
        check(f.header.get('segy_hdt') == '2000', 'segy_hdt missing')

        ## rsf -> segy: byte-identical to the original line, with the
        ## generated text supplied back verbatim.
        text = tmp / 'text.txt'
        ok('text dump', 'from=segy', 'to=rsf', str(line),
           str(tmp / 'again.rsf'), 'hdr=none', f'text={text}',
           'pack=y')
        back = tmp / 'back.sgy'
        ok('rsf to segy',
           'from=rsf', 'to=segy', str(cube), str(back),
           f'hdr={hdr}', f'text={text}')
        check(back.read_bytes() == original,
              'segy -> rsf -> segy is not byte-identical')

        ## the header-loss check: every named field that went in came
        ## back, none silently dropped.
        g = segy.open(back)
        for name in ('hdt', 'lino', 'tsort', 'mfeet', 'fold'):
            check(g.reel[name] == {'hdt': 2000, 'lino': 12, 'tsort': 2,
                                   'mfeet': 1, 'fold': 30}[name],
                  f'reel field {name} lost')
        check((g.headers == table).all(), 'trace headers lost')

        ## a bin dump is by name, numbers positional.
        binf = tmp / 'bin.txt'
        ok('bin dump', 'from=segy', 'to=rsf', str(line),
           str(tmp / 'b.rsf'), 'hdr=none', f'bin={binf}', 'pack=y')
        dump = binf.read_text()
        check('hdt=2000' in dump and 'format=1' in dump
              and 'rmajor=1' in dump, 'bin dump wrong')
        check('e+' not in dump and 'e-' not in dump,
              'bin dump carries exponent notation')

        ## a minimal table is built when hdr= is absent on write.
        nohdr = tmp / 'nohdr.sgy'
        ok('write without table',
           'from=rsf', 'to=segy', str(cube), str(nohdr))
        m = segy.open(nohdr)
        check((m.headers[:, 0] == np.arange(1, 7)).all(),
              'minimal table tracl wrong')
        check((m.headers[:, 35] == 200).all(),
              'minimal table delrt not derived from o1')

        ## refusals, each by name.
        refuses('hdr is not optional', 'hdr=',
                'from=segy', 'to=rsf', str(line), str(tmp / 'x.rsf'))
        refuses('identity pair', 'not a conversion',
                'from=rsf', 'to=rsf', str(cube), str(tmp / 'x.rsf'))
        refuses('unknown format', 'not a format',
                'from=segy', 'to=las', str(line), str(tmp / 'x.las'))
        refuses('unnamed pair', 'from= and to=', str(line),
                str(tmp / 'x.rsf'))
        refuses('one file', 'one input file and one output',
                'from=segy', 'to=rsf', str(line))
        refuses('output names input', 'is also an input',
                'from=segy', 'to=rsf', str(line), str(line),
                'hdr=none')
        refuses('pipes refused', 'seekable named files',
                'from=segy', 'to=rsf', '-', str(tmp / 'x.rsf'),
                'hdr=none')

        ## an input that is a folder, or a file we may not read, is
        ## one line naming it and the reason, for every pair that
        ## reads a file (issue #395); a folder is never measured as
        ## a short SEG-Y or SU file.
        adir, noread = tmp / 'adir', tmp / 'noread.dat'
        adir.mkdir()
        noread.write_bytes(b'x')
        noread.chmod(0)
        cases = [(adir, 'is a folder')]
        if not os.access(noread, os.R_OK):
            cases.append((noread, 'permission denied'))
        for frm, to in (('rsf', 'segy'), ('rsf', 'su'), ('rsf', 'zarr'),
                        ('segy', 'rsf'), ('segy', 'zarr'), ('su', 'rsf')):
            for src, why in cases:
                try:
                    rc, err = run(f'from={frm}', f'to={to}', 'hdr=none',
                                  str(src), str(tmp / 'never.out'))
                except Exception as exc:
                    rc, err = 2, f'{type(exc).__name__}: {exc}'
                said = err.strip().splitlines()
                check(rc == 1 and said == [f'convert: {src}: {why}'],
                      f'{frm} to {to}, {src.name}: rc={rc}, '
                      f'stderr={err.strip()!r}')
        noread.chmod(0o600)

        ## an 8-byte float line is native_double, exact; a format rsf
        ## cannot hold points at zarr by name.
        f6 = tmp / 'f6.sgy'
        d64 = np.arange(6, dtype=np.float64).reshape(2, 3) / 3
        segy.write(f6, d64, reel={'hdt': 1000}, fmt=6)
        r6 = tmp / 'f6.rsf'
        ok('float64 to rsf', 'from=segy', 'to=rsf', str(f6), str(r6),
           'hdr=none', 'pack=y')
        g6 = rsf.open(r6)
        check(g6.data_format == 'native_double'
              and (np.asarray(g6) == d64).all(),
              'float64 line not exact as native_double')
        f9 = tmp / 'f9.sgy'
        segy.write(f9, np.zeros((2, 3), dtype=np.int64),
                   reel={'hdt': 1000}, fmt=9)
        refuses('int64 to rsf', 'zarr',
                'from=segy', 'to=rsf', str(f9), str(tmp / 'x.rsf'),
                'hdr=none')

        ## writing with a table: each row goes to its bytes by its name
        ## (key<k>), so a table whose named rows are in another order
        ## is written right and without a word; a table with no names
        ## is taken in the fixed order, in one line that says so; one
        ## with some names missing is refused, the rows named; and a
        ## name the table does not hold, or holds twice, is refused
        ## (issue #288).
        haxes = (rsf.Axis(92), rsf.Axis(6))
        keys  = {f'key{k}': name for k, (name, _, _)
                 in enumerate(segy.TRACE_ROWS, start=1)}
        swap  = table.copy()
        swap[:, [0, 11]] = swap[:, [11, 0]]             # tracl and offset
        skeys = dict(keys, key1='offset', key12='tracl')
        some  = {k: v for k, v in keys.items()
                 if k not in ('key1', 'key12', 'key13', 'key14')}

        def table_file(name, tab, kw):
            with rsf.create(tmp / name, haxes, dtype='int32', keys=kw,
                            pack=True) as w:
                w.array[:] = tab
            return tmp / name

        def written(what, tab, kw, to='segy'):
            '''(stderr, bytes of the file written) with this table.'''
            src = table_file('tab.rsf', tab, kw)
            out = tmp / f'tab.{to}'
            out.unlink(missing_ok=True)
            err = ok(what, 'from=rsf', f'to={to}', str(cube), str(out),
                     f'hdr={src}',
                     *([f'text={text}'] if to == 'segy' else []))
            return err, (out.read_bytes() if out.exists() else b'')

        err, got = written('a named table in the fixed order', table, keys)
        check(err == '' and got == original,
              f'[control] the table of a read: stderr {err!r}, the same '
              f'bytes {got == original}')
        err, got = written('named rows in another order', swap, skeys)
        check(got == original,
              'a table with rows tracl and offset exchanged, their names '
              'with them, was not written by name')
        check(err == '', f'a table placed by name got a line: {err!r}')
        err, got = written('a table with no names', table, {})
        check(got == original,
              'a table with no names was not taken in the fixed order')
        check(err.count('\n') == 1 and 'tab.rsf' in err
              and 'no row' in err and 'fixed order' in err
              and 'key1=' in err,
              f'a table with no names: want one line that says the '
              f'fixed order is taken, got {err!r}')
        err, got = written('exchanged rows with no names', swap, {})
        tabh = segy.open(tmp / 'tab.segy').headers
        check('fixed order' in err and np.array_equal(tabh, swap),
              f'exchanged rows with no names are written as they lie, '
              f'with the line: {err!r}')
        last  = {k: v for k, v in keys.items() if k != 'key92'}
        for what, needle, kw in (
                ('some names missing', 'rows 1 and 12 to 14 of the header '
                 'table have no name', some),
                ('one name missing', 'row 92 of the header table has no '
                 'name', last),
                ('a name the table does not hold', 'row 5 is named bogus',
                 dict(keys, key5='bogus')),
                ('a name twice', 'rows 1 and 12 are both named offset',
                 dict(keys, key1='offset'))):
            bad = table_file('bad.rsf', table, kw)
            refuses(what, needle, 'from=rsf', 'to=segy', str(cube),
                    str(tmp / 'x.sgy'), f'hdr={bad}')
        check(not (tmp / 'x.sgy').exists(),
              'a refused table left an output file')

        ## SU takes the same table by the same rule.
        _, want = written('su, the table of a read', table, keys, to='su')
        err, got = written('su, named rows in another order', swap, skeys,
                           to='su')
        check(err == '' and got == want and len(want) > 0,
              f'to=su did not place the exchanged rows by name: {err!r}')

        ## no sample interval anywhere: refused, d1= is the escape.
        nod1 = tmp / 'nod1.sgy'
        raw = bytearray(original)
        raw[3216:3218] = b'\x00\x00'                  # hdt
        blk = 240 + 25 * 4
        for t in range(6):
            base = 3600 + t * blk + 116
            raw[base:base + 2] = b'\x00\x00'          # trace dt
        nod1.write_bytes(bytes(raw))
        refuses('no interval', 'd1=',
                'from=segy', 'to=rsf', str(nod1), str(tmp / 'x.rsf'),
                'hdr=none')
        ok('d1 escape', 'from=segy', 'to=rsf', str(nod1),
           str(tmp / 'd1.rsf'), 'hdr=none', 'd1=0.002', 'pack=y')
        check(rsf.open(tmp / 'd1.rsf').axes[0].d == 0.002,
              'd1= escape did not set the axis')

        ## a rev 0 vendor file: content in the rowless reel ranges
        ## rides the cube as segy_binhdr, vendor bytes in the rev 2
        ## float64 slot ride as a subnormal key, the revision stays
        ## 0, and the trip is byte-identical.
        vend = tmp / 'vendor.sgy'
        raw = bytearray(original)
        raw[3354:3362] = (1461137056).to_bytes(8, 'big')  # an "epoch"
        raw[3272:3280] = bytes.fromhex('80b2c3bb9a900500')  # "xhdt"
        raw[3500] = 0                                     # rev 0
        vend.write_bytes(bytes(raw))
        vcube = tmp / 'vendor.rsf'
        ok('vendor segy to rsf', 'from=segy', 'to=rsf', str(vend),
           str(vcube), f'hdr={hdr}', 'pack=y')
        fv = rsf.open(vcube)
        check('segy_binhdr' in fv.header
              and fv.header.get('segy_rmajor') == '0'
              and 'segy_xhdt' in fv.header,
              'binhdr, revision, or vendor xhdt keys missing')
        vback = tmp / 'vendor_back.sgy'
        ok('vendor rsf to segy', 'from=rsf', 'to=segy', str(vcube),
           str(vback), f'hdr={hdr}', f'text={text}')
        check(vback.read_bytes() == bytes(raw),
              'vendor reel bytes did not round trip through rsf')

        ## int formats survive the trip with their format code.
        ints = tmp / 'ints.sgy'
        idata = np.arange(-6, 6, dtype=np.int32).reshape(4, 3)
        segy.write(ints, idata, reel={'hdt': 1000}, fmt=3)
        icube = tmp / 'ints.rsf'
        ok('int16 segy to rsf', 'from=segy', 'to=rsf', str(ints),
           str(icube), 'hdr=none', 'pack=y')
        fi = rsf.open(icube)
        check(fi.header.get('data_format') == 'native_int'
              and (np.asarray(fi).reshape(-1, 3) == idata).all(),
              'int cube wrong')
        iback = tmp / 'ints_back.sgy'
        ok('int16 back', 'from=rsf', 'to=segy', str(icube), str(iback))
        check(iback.read_bytes() == ints.read_bytes(),
              'int16 line did not round trip byte for byte')

        ## su holds 4-byte floats: an int cube is told to run dd first,
        ## and a complex one is told the truth, since dd type=float
        ## would keep only its real part (issue #260). neither writes.
        rc, err = run('from=rsf', 'to=su', str(icube), str(tmp / 'i.su'))
        check(rc == 1 and 'SU holds 4-byte floats only. run dd first' in err
              and not (tmp / 'i.su').exists(),
              f'an int cube to su: rc={rc}, stderr={err.strip()!r}')
        ccube = tmp / 'cplx.rsf'
        with rsf.create(ccube, (rsf.Axis(3, 0.004, 0.0, 'Time', 's'),
                                rsf.Axis(4, 1.0, 0.0, 'Trace', None)),
                        dtype='complex64', pack=True) as g:
            g.array[:] = idata + 1j
        rc, err = run('from=rsf', 'to=su', str(ccube), str(tmp / 'c.su'))
        check(rc == 1 and 'run dd first' not in err
              and 'is native_complex; SU holds 4-byte floats only. complex '
                  'data is not taken, and gbdd type=float would keep only '
                  'the real part' in err
              and not (tmp / 'c.su').exists(),
              f'a complex cube to su: rc={rc}, stderr={err.strip()!r}')

        ## hdr= naming the output cube or the input is refused before
        ## anything is written (the 2026-09-26 review, F2).
        refuses('hdr= names the output', 'names the output',
                'from=segy', 'to=rsf', str(line), str(tmp / 'o2.rsf'),
                f'hdr={tmp / "o2.rsf"}', 'pack=y')
        refuses('hdr= names the input', 'names the input',
                'from=segy', 'to=rsf', str(line), str(tmp / 'o3.rsf'),
                f'hdr={line}', 'pack=y')

        ## a zero or negative sample interval is refused before writing
        ## (F5); a cube that did not come from SEG-Y is written as code
        ## 5, IEEE, bit for bit and with nothing to say, and code 1 only
        ## when asked or read (F1, ruled 2026-09-26); an origin below a
        ## millisecond travels through tscal, and one no scalar carries
        ## is refused (F4).
        for d1 in (0.0, -0.002):
            bad = tmp / f'd{d1}.rsf'
            with rsf.create(bad, axes=[rsf.Axis(8, d1, 0.0), rsf.Axis(3)],
                            pack=True) as w:
                w.array[:] = 1.0
            refuses(f'd1={d1} refused', 'not a positive sample interval',
                    'from=rsf', 'to=segy', 'hdr=none', str(bad),
                    str(tmp / 'bad.sgy'))
        sub = tmp / 'sub.rsf'
        with rsf.create(sub, axes=[rsf.Axis(8, 0.002, 0.0004), rsf.Axis(3)],
                        pack=True) as w:
            w.array[:] = 1.0
        err = ok('sub-millisecond o1 to segy', 'from=rsf', 'to=segy',
                 'hdr=none', str(sub), str(tmp / 'sub.sgy'))
        check('IBM' not in err and 'round' not in err,
              f'the default write spoke of rounding: {err!r}')
        rng  = np.random.default_rng(3)
        vals = (rng.standard_normal((3, 8)) * 1e-3).astype(np.float32)
        with rsf.create(tmp / 'fresh.rsf', axes=[rsf.Axis(8, 0.002, 0.0),
                                                 rsf.Axis(3)],
                        pack=True) as w:
            w.array[:] = vals
        ok('a fresh float cube to segy', 'from=rsf', 'to=segy', 'hdr=none',
           str(tmp / 'fresh.rsf'), str(tmp / 'fresh.sgy'))
        g = segy.open(tmp / 'fresh.sgy')
        check(g.format == 5 and np.array_equal(g.data.view(np.uint32),
                                               vals.view(np.uint32)),
              f'a fresh float cube was written as format {g.format}, '
              f'{int((g.data != vals).sum())} of {vals.size} samples changed')
        ok('format=1 asked', 'from=rsf', 'to=segy', 'hdr=none', 'format=1',
           str(tmp / 'fresh.rsf'), str(tmp / 'fresh1.sgy'))
        check(segy.open(tmp / 'fresh1.sgy').format == 1,
              'format=1 did not write IBM')
        ok('an IBM line read, written back', 'from=rsf', 'to=segy',
           'hdr=none', str(cube), str(tmp / 'again.sgy'))
        check(segy.open(tmp / 'again.sgy').format == 1,
              'a cube read as format 1 was not written as format 1')
        h = segy.open(tmp / 'sub.sgy').headers[0]
        delrt = int(h[segy.TRACE_NAMES['delrt'] - 1])
        tscal = int(h[segy.TRACE_NAMES['tscal'] - 1])
        check((delrt, tscal) == (4, -10),
              f'o1=0.0004 not carried as delrt=4 tscal=-10: {delrt} {tscal}')
        ok('sub-millisecond o1 back', 'from=segy', 'to=rsf', 'hdr=none',
           str(tmp / 'sub.sgy'), str(tmp / 'sub_back.rsf'), 'pack=y')
        check(abs(rsf.open(tmp / 'sub_back.rsf').axes[0].o - 0.0004) < 1e-12,
              'o1 lost through tscal')
        err = ok('format=5 is silent about rounding', 'from=rsf',
                 'to=segy', 'hdr=none', 'format=5', str(sub),
                 str(tmp / 'sub5.sgy'))
        check('IBM' not in err, f'format=5 warned: {err!r}')
        far = tmp / 'far.rsf'
        with rsf.create(far, axes=[rsf.Axis(8, 0.002, 0.00012345),
                                   rsf.Axis(3)], pack=True) as w:
            w.array[:] = 1.0
        refuses('an origin no scalar carries', 'cannot be carried',
                'from=rsf', 'to=segy', 'hdr=none', str(far),
                str(tmp / 'far.sgy'))

        ## a little-endian file without the rev 2 constant: the order
        ## is settled from the format code and the converter says which
        ## on stderr; a file carrying the constant gets no such line (F6).
        reelb = bytearray(400)
        for name, val in (('hdt', 2000), ('hns', 8), ('format', 5),
                          ('rmajor', 1)):
            _, first, width, _k = next(r for r in segy.REEL_ROWS
                                       if r[0] == name)
            reelb[first - 3201:first - 3201 + width] = \
                val.to_bytes(width, 'little')
        blocks = b''
        for t in range(3):
            hb = bytearray(segy._encode_trace_headers(
                segy._minimal_headers(1, 8, 2000), 1)[0].tobytes())
            for _n, first, width in segy.TRACE_ROWS:
                hb[first - 1:first - 1 + width] = \
                    hb[first - 1:first - 1 + width][::-1]
            blocks += bytes(hb) + np.arange(8, dtype='<f4').tobytes()
        le = tmp / 'le.sgy'
        le.write_bytes(segy.encode_text('C 1 little', True) + bytes(reelb)
                       + blocks)
        err = ok('little-endian without the constant', 'from=segy',
                 'to=rsf', 'hdr=none', str(le), str(tmp / 'le.rsf'),
                 'pack=y')
        check('little-endian' in err and 'no byte-order constant' in err,
              f'the settled order was not stated: {err!r}')
        tagged = tmp / 'tagged.sgy'
        segy.write(tagged, data, headers=table,
                   reel={'hdt': 2000, 'endian': segy.ENDIAN_TAG})
        err = ok('the constant present', 'from=segy', 'to=rsf', 'hdr=none',
                 str(tagged), str(tmp / 'tagged.rsf'), 'pack=y')
        check('byte-order' not in err,
              f'a file with the constant got the notice: {err!r}')

        ## a cube windowed and resampled, written with the header table
        ## of the full file: the ns and dt rows follow the cube, and the
        ## file reads back (issue #160).
        wcube = tmp / 'win.rsf'
        with rsf.create(wcube, (rsf.Axis(10, 0.004, 0.0, 'Time', 's'),
                                rsf.Axis(6, 1.0, 0.0, 'Trace', None)),
                        dtype='float32', pack=True) as g:
            g.array[:] = data[:, :20:2]
        ok('a windowed cube with the full table', 'from=rsf', 'to=segy',
           f'hdr={hdr}', str(wcube), str(tmp / 'win.sgy'))
        try:
            w  = segy.open(tmp / 'win.sgy')
            wh = w.headers
            check((wh[:, 38] == 10).all() and (wh[:, 39] == 4000).all()
                  and w.reel['hdt'] == 4000 and (w.data == data[:, :20:2]).all(),
                  f'windowed rows are ns {wh[0, 38]}, dt {wh[0, 39]}')
            rest = [k for k in range(92) if k not in (38, 39)]
            check(np.array_equal(wh[:, rest], table[:, rest]),
                  'a row other than ns and dt changed on the way')
        except segy.SegyError as exc:
            check(False, f'the windowed file does not read back: {exc}')

        ## traces longer than a 16-bit count (issue #502): the binary
        ## and trace counts at 65535 as a rev 1 writer clips them, 2
        ## traces of 70000 IEEE floats; refused by name, read with ns=
        reel = bytearray(400)
        reel[16:18] = struct.pack('>H', 2000)
        reel[20:22] = struct.pack('>H', 65535)
        reel[24:26] = struct.pack('>H', 5)
        body = bytearray(b'\x40' * 3200) + reel
        for t in range(2):
            th = bytearray(240)
            th[114:116] = struct.pack('>H', 65535)
            body += th + (np.arange(70000) + 1e6 * t).astype('>f4').tobytes()
        clip = tmp / 'clipped.sgy'
        clip.write_bytes(bytes(body))
        refuses('a count clipped at 65535', 'so unless the file is '
                'truncated give ns=', 'from=segy', 'to=rsf', str(clip),
                str(tmp / 'clip.rsf'), 'hdr=none', 'pack=y')
        ok('ns= gives the length', 'from=segy', 'to=rsf', str(clip),
           str(tmp / 'clip.rsf'), 'hdr=none', 'ns=70000', 'pack=y')
        g = rsf.open(tmp / 'clip.rsf')
        check(g.rsf_shape == (70000, 2) and float(np.asarray(g)[1, 69999])
              == 1069999.0, f'read with ns=70000: {g.rsf_shape}')
        ## written back, the long traces promote the file to rev 2,
        ## which states its byte order, so it reads back with no line
        ## about a missing constant
        ok('the long traces written back', 'from=rsf', 'to=segy',
           str(tmp / 'clip.rsf'), str(tmp / 'back.sgy'))
        err = ok('the rev 2 file read back', 'from=segy', 'to=rsf',
                 str(tmp / 'back.sgy'), str(tmp / 'back.rsf'), 'hdr=none',
                 'pack=y')
        h = segy.open(tmp / 'back.sgy')
        check(h.revision[0] == 2 and h.reel['endian'] == segy.ENDIAN_TAG
              and 'byte-order constant' not in err,
              f'the promoted file: rev {h.revision}, constant '
              f'{h.reel["endian"]}, stderr {err.strip()!r}')
        ## a count that wrapped (70000 kept as its low 16 bits, 4464)
        ## under rev 2's extended count reads, with one line that says so
        wrap = bytearray(body)
        wrap[3220:3222] = struct.pack('>H', 70000 % 65536)
        wrap[3268:3272] = struct.pack('>I', 70000)
        wrap[3500], wrap[3501] = 2, 0
        for t in range(2):
            o = 3600 + t * (240 + 4 * 70000)
            wrap[o + 114:o + 116] = struct.pack('>H', 70000 % 65536)
        (tmp / 'wrapped.sgy').write_bytes(bytes(wrap))
        err = ok('a wrapped count under rev 2', 'from=segy', 'to=rsf', str(tmp / 'wrapped.sgy'),
                 str(tmp / 'wrap.rsf'), 'hdr=none', 'pack=y')
        g = rsf.open(tmp / 'wrap.rsf')
        check(g.rsf_shape == (70000, 2) and float(np.asarray(g)[1, 69999]) == 1069999.0
              and 'the trace headers state 4464 samples a trace, the low 16 bits of the 70000 it holds' in err,
              f'the wrapped file: {g.rsf_shape}, stderr {err.strip()!r}')
        refuses('ns= with from=su', 'read with from=segy only',
                'from=su', 'to=rsf', str(clip), str(tmp / 'su.rsf'),
                'hdr=none', 'ns=70000')
        refuses('ns= not a number', 'ns= takes a whole number',
                'from=segy', 'to=rsf', str(clip), str(tmp / 'x.rsf'),
                'hdr=none', 'ns=7e4')

        check_part(tmp)

    print(f'test_convert: {CHECKS} checks, {FAILED} failed')
    return 1 if FAILED else 0


if __name__ == '__main__':
    sys.exit(main())

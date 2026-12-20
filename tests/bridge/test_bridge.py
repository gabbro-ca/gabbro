#!/usr/bin/env python3
# the bridge suite: SAC, geodesy, the SPECFEM3D deck and import, the MTUQ bridge.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the bridge suite: SAC, geodesy, the SPECFEM3D deck and import, the
MTUQ bridge.

Each piece against closed forms or hand-built fixtures; none needs
SPECFEM3D or MTUQ installed.

- SAC files built by struct.pack alone are read, and written files
  read back, in both byte orders; bad files are refused, and so is a
  key that disagrees with what the writer computes from the samples,
  a NaN for npts among them; one given as None is computed, any other
  the writer does not check given as None is taken as not given (nvhdr,
  iftype and leven, which it checks, and a key it does not name are
  refused as None), and a value no header word can hold is refused
  naming its key, on one line; a NaN or an infinity for b is refused,
  and for any other float key the writer neither computes nor checks
  is written unset. A float word of the header reads as the shortest
  decimal that names its four-byte float, so a version 6 file reads
  as the version 7 file of its trace, a header as read writes the
  bytes it came from, and an RSF axis made from it is the tools'.
- geodesy against Vincenty's (1975) worked example and the symmetries
  of the transverse Mercator projection.
- a deck from a small model and stand-in templates (data/templates,
  written for this suite): every file holds what the inputs say, and
  bad decks are refused naming the reason (units, physics, cover,
  resolution, Courant, the absorbing layer, a template's missing key
  or a template that cannot be read, refused before any file is
  written, a folder that held a deck keeping every byte).
- a value of the settings, the mesh or the frame that cannot work (a
  NaN, a time step, a length or a count of zero or below where it
  cannot be, a number given as text where the deck computes with it,
  a check limit given as NaN, a record, a sample interval or a moment
  that overflows, two counts whose product or sum the deck writes as
  an integer and that overflows), an elevation or an axis of the
  topography or the model that is not finite, and a station or a
  source position that is not finite, refused in one sentence naming
  it, every one at once, no file written, each check that does not
  read it still made; a value only the runs read warns, and
  write_source refuses the runs that read it and writes the others;
  write_source refuses a source position the deck refuses, and names
  a value of deck.json its placement reads that cannot work; values
  at the edge of what works, and text the bridge has always taken,
  build.
- numbers the decimals of a deck file cannot hold (a time step of
  4e-7 s, the half duration, depth, moment and force of a source, a
  grid spacing of 400.25 m, a block bottom at -4050 m) read back from
  the deck as given; numbers the bridge computes (the nodes of a grid
  at a decimal origin and spacing, a far corner, a depth, a moment)
  keep the decimals they always had; relief finer than a centimeter in
  the topography is kept to single precision; a count or a zone given
  as a whole float, and a zone given as bytes, is written as its
  integer.
- the installation is resolved before a run, and refused without
  SPECFEM_BIN, without a program, or with a launcher not found.
- the stored tiny run (data/tiny_run, made by data/make_tiny_run.py
  from closed forms) imports to the Green's functions the closed
  forms and the rotation give, sample for sample, its header holding
  the station map's positions as given.
- a run through stand-in programs, the full plumbing.
- the MTUQ bridge: the SAC layout read back, a stand-in driver run
  through its stages, its posterior imported; refine output that
  breaks the driver contract refused, a damaged npz among it, of
  arrays short and longer than zipfile's first read, a delta_95 that
  is not a pair of finite numbers, and an index or a template that
  does not read as a json object; samples that cannot be placed or
  weighted dropped and counted, a complex one among them; a value of
  the summary that is not a finite number, a best_full or a
  dbic_at_zbest that is not a json object, a fit_ok that is not a
  flag by its json form, or a family whose name makes no header key,
  left out of the header and said.

Two optional legs run when their environment is set and say so when
it is not: SPECFEM_BIN (a real run on a small homogeneous block) and
GB_SF3D_PARITY (a json naming an existing run and the Green's
functions another program made of it; tests/bridge/parity.py).

    python3 -B tests/bridge/test_bridge.py
'''
import io
import json
import math
import os
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / 'python'))

from gabbro.bridge import geodesy, mtuq, specfem3d as sf    # noqa: E402
from gabbro.io import rsf, sac                               # noqa: E402

CHECKS = 0
FAILED = 0


def check(cond, what):
    global CHECKS, FAILED
    CHECKS += 1
    if not cond:
        FAILED += 1
        print(f'FAIL: {what}')


def refuses(fn, what, needle, kind=Exception):
    try:
        fn()
    except kind as exc:
        check(needle in str(exc), f'{what}: message {str(exc)!r} lacks {needle!r}')
    else:
        check(False, f'{what}: no refusal')


## ---------------------------------------------------------------- sac

def test_sac(tmp):
    ## a file from struct.pack alone: delta 0.5, b -1, npts 3, kstnm
    for bo, little in (('<', True), ('>', False)):
        flt = [-12345.0] * 70
        its = [-12345] * 40
        flt[0], flt[5], flt[52] = 0.5, -1.0, 42.0
        its[6], its[9], its[15], its[35] = 6, 3, 1, 1
        txt = bytearray(b'-12345  ' * 24)
        txt[0:8] = b'STA1    '
        raw = struct.pack(bo + '70f', *flt) + struct.pack(bo + '40i', *its) + bytes(txt)
        raw += struct.pack(bo + '3f', 1.0, 2.0, 3.0)
        p = tmp / f'packed_{int(little)}.sac'
        p.write_bytes(raw)
        tr = sac.read(p)
        check(tr.little == little, f'byte order {little} read as {tr.little}')
        check(list(tr.data) == [1.0, 2.0, 3.0], f'samples {tr.data}')
        check(tr.header['delta'] == 0.5 and tr.header['b'] == -1.0
              and tr.header['baz'] == 42.0 and tr.header['kstnm'] == 'STA1',
              f'header {tr.header}')
        check('evla' not in tr.header and 'kcmpnm' not in tr.header,
              'unset values read as set')
    ## written and read back, both orders; e and npts computed
    x = np.linspace(-1, 1, 11).astype(np.float32)
    for little in (True, False):
        p = tmp / f'w{int(little)}.sac'
        sac.write(p, x, delta=0.025, b=-0.2, little=little, kstnm='S1',
                  kcmpnm='Z.Mrr', knetwk='XX', evdp=1.0, baz=123.5)
        tr = sac.read(p)
        check(np.array_equal(tr.data, x), 'written samples differ')
        check(tr.header['npts'] == 11 and abs(tr.header['e'] - (-0.2 + 0.25)) < 1e-6,
              f'npts and e {tr.header}')
        check(tr.header['kcmpnm'] == 'Z.Mrr' and tr.header['knetwk'] == 'XX',
              'text fields')
        check(p.stat().st_size == 632 + 4 * 11, 'file size')
    ## header version 7, from struct.pack alone: the header, the samples,
    ## then 22 doubles. the footer's delta, b and evlo are returned in
    ## double precision; its unset stla leaves the header's
    foot = [-12345.0] * 22
    foot[0], foot[1], foot[16] = 0.1, -1.0 / 3.0, -155.2834567891
    for bo, little in (('<', True), ('>', False)):
        flt = [-12345.0] * 70
        its = [-12345] * 40
        flt[0], flt[5], flt[31], flt[36] = 0.1, -1.0 / 3.0, 19.5, -155.2834567891
        its[6], its[9], its[15], its[35] = 7, 3, 1, 1
        raw = struct.pack(bo + '70f', *flt) + struct.pack(bo + '40i', *its) + b'-12345  ' * 24
        raw += struct.pack(bo + '3f', 1.0, 2.0, 3.0)
        p = tmp / f'v7_{int(little)}.sac'
        p.write_bytes(raw + struct.pack(bo + '22d', *foot))
        tr = sac.read(p)
        check(list(tr.data) == [1.0, 2.0, 3.0] and tr.header['nvhdr'] == 7,
              f'version 7 samples {tr.data}')
        check(tr.header['delta'] == 0.1 and tr.header['b'] == -1.0 / 3.0
              and tr.header['evlo'] == -155.2834567891,
              f'version 7 footer values {tr.header}')
        check(tr.header['stla'] == 19.5 and 'evla' not in tr.header,
              f'version 7 values the footer leaves unset {tr.header}')
        ## the control: without the footer the same header reads each
        ## word as the shortest decimal of its four-byte float (#287),
        ## delta 0.1 as the footer has it but b and evlo to single
        ## precision, so the checks of b and evlo above can fail
        p.write_bytes(raw)
        tr = sac.read(p)
        check(tr.header['delta'] == 0.1 and tr.header['b'] == -0.33333334
              and tr.header['evlo'] == -155.28346,
              f'[control] version 7 with no footer {tr.header}')
        p.write_bytes(raw + struct.pack(bo + '21d', *foot[:21]))
        refuses(lambda: sac.read(p), 'a version 7 footer cut short', 'footer of 176',
                sac.SacError)
    ## written as version 7 and read back; a footer after version 6 is refused
    for little in (True, False):
        p = tmp / f'w7{int(little)}.sac'
        sac.write(p, x, delta=0.1, b=-0.2, little=little, nvhdr=7, evla=19.4, stlo=-155.3)
        tr = sac.read(p)
        check(p.stat().st_size == 632 + 4 * 11 + 176, 'version 7 file size')
        check(np.array_equal(tr.data, x) and tr.header['delta'] == 0.1
              and tr.header['b'] == -0.2 and tr.header['e'] == -0.2 + 10 * 0.1
              and tr.header['evla'] == 19.4 and tr.header['stlo'] == -155.3,
              f'version 7 written and read back {tr.header}')
    six = tmp / 'six_foot.sac'
    six.write_bytes((tmp / 'w1.sac').read_bytes() + b'\x00' * 176)
    refuses(lambda: sac.read(six), 'a footer after header version 6', 'does not match',
            sac.SacError)
    ## refusals
    bad = tmp / 'cut.sac'
    bad.write_bytes((tmp / 'w1.sac').read_bytes()[:-4])
    refuses(lambda: sac.read(bad), 'truncated', 'does not match', sac.SacError)
    refuses(lambda: sac.read(tmp / 'w1.sac' if False else bad.with_name('none.sac')),
            'missing file', 'No such file', OSError)
    junk = tmp / 'junk.sac'
    junk.write_bytes(b'\x00' * 700)
    refuses(lambda: sac.read(junk), 'no version', 'nvhdr', sac.SacError)
    refuses(lambda: sac.write(tmp / 'x.sac', x, delta=0.0), 'zero delta', 'positive', sac.SacError)
    refuses(lambda: sac.write(tmp / 'x.sac', x, delta=1.0, kstnm='TOOLONGNAME'),
            'long text', 'longer than', sac.SacError)
    ## a value the writer computes, given as a key (issue #146): refused
    ## when it disagrees with the samples, naming the key and both values
    y = np.arange(5, dtype=np.float32)
    for key, val, calc in (('npts', 7, '5'), ('e', 99.0, '3.0'), ('depmin', -1.0, '0.0'),
                           ('depmax', 9.0, '4.0'), ('depmen', 0.0, '2.0')):
        refuses(lambda key=key, val=val: sac.write(tmp / 'k.sac', y, delta=0.5, b=1.0, **{key: val}),
                f'{key}={val} against five samples from 1 s at 0.5 s',
                f'{key}={val!r} is given and the samples give {calc}', sac.SacError)
    ## the version and the type are the ones this module writes
    for key, val in (('nvhdr', 5), ('iftype', 2), ('leven', 0)):
        refuses(lambda key=key, val=val: sac.write(tmp / 'k.sac', y, delta=0.5, b=1.0, **{key: val}),
                f'{key}={val}', f'{key}={val!r} is given', sac.SacError)
    check(not (tmp / 'k.sac').exists(), 'a refused write left a file')
    ## the control: the values as the writer computes them are accepted,
    ## and the file is the one written without them
    sac.write(tmp / 'k0.sac', y, delta=0.5, b=1.0)
    sac.write(tmp / 'k1.sac', y, delta=0.5, b=1.0, npts=5, e=3.0, depmin=0.0, depmax=4.0,
              depmen=2.0, nvhdr=6, iftype=1, leven=1)
    check((tmp / 'k1.sac').read_bytes() == (tmp / 'k0.sac').read_bytes(),
          '[control] computed values given as keys change the file')
    ## a computed value given as None is computed, as if left out (issue
    ## #192): npts=None is the length of the data, with samples or none
    for n in (5, 0):
        z = np.arange(n, dtype=np.float32)
        sac.write(tmp / f'none{n}.sac', z, delta=0.5, b=1.0)
        for key in ('npts', 'e', 'depmin', 'depmax', 'depmen'):
            p = tmp / f'none{n}_{key}.sac'
            try:
                sac.write(p, z, delta=0.5, b=1.0, **{key: None})
                got = p.read_bytes() == (tmp / f'none{n}.sac').read_bytes()
            except Exception as exc:
                got = f'{type(exc).__name__}: {exc}'
            check(got is True, f'{key}=None with {n} samples is not the file written without it: {got}')
    ## a value that is no number for npts, or for a key held to the one
    ## form written, is refused in the module's sentence naming the key,
    ## not by python's error of the conversion (issue #192)
    nan, inf = float('nan'), float('inf')
    for key, val in (('npts', nan), ('npts', inf), ('npts', -inf), ('npts', 'five'), ('nvhdr', nan),
                     ('iftype', inf), ('leven', 'one')):
        try:
            sac.write(tmp / 'k.sac', y, delta=0.5, b=1.0, **{key: val})
            got = 'written'
        except sac.SacError as exc:
            got = str(exc)
        except Exception as exc:
            got = f'{type(exc).__name__}: {exc}'
        check(got.startswith(f'{key}={val!r} is given and '), f'{key}={val!r} with five samples: {got}')
    check(not (tmp / 'k.sac').exists(), 'a refused write left a file')
    ## the control: npts is taken as int() takes it, as it always was, so
    ## 5.0 and 5.9 agree with five samples and give the file written
    ## without npts
    for val in (5.0, 5.9, np.int64(5)):
        sac.write(tmp / 'k3.sac', y, delta=0.5, b=1.0, npts=val)
        check((tmp / 'k3.sac').read_bytes() == (tmp / 'k0.sac').read_bytes(),
              f'[control] npts={val!r} with five samples is not the file written without it')
    ## a header as read goes back into the writer: its e, depmin, depmax
    ## and depmen are the file's four-byte floats and agree to single
    ## precision, in both versions
    for name in ('w1.sac', 'w71.sac'):
        tr  = sac.read(tmp / name)
        hdr = dict(tr.header)
        sac.write(tmp / 'k2.sac', tr.data, delta=hdr.pop('delta'), b=hdr.pop('b'), **hdr)
        t2  = sac.read(tmp / 'k2.sac')
        check(np.array_equal(t2.data, tr.data) and t2.header.keys() == tr.header.keys()
              and all(t2.header[k] == v if isinstance(v, (int, str)) else abs(t2.header[k] - v) <= 1e-6
                      for k, v in tr.header.items()),
              f'{name}: a header as read does not go back into the writer: {t2.header}')
    ## a key the writer neither computes nor checks, given as None, is
    ## taken as not given: the file is the one written without it, b 0,
    ## iztype 9, the station name unset (issue #216)
    sac.write(tmp / 'u0.sac', y, delta=0.5)
    skip = ('delta', 'npts', 'e', 'depmin', 'depmax', 'depmen', 'nvhdr', 'iftype', 'leven')
    for key in [k for k in (*sac.FLOATS, *sac.INTS, *sac.CHARS) if k not in skip]:
        p = tmp / f'u0_{key}.sac'
        try:
            sac.write(p, y, delta=0.5, **{key: None})
            got = p.read_bytes() == (tmp / 'u0.sac').read_bytes()
        except Exception as exc:
            got = f'{type(exc).__name__}: {exc}'
        check(got is True, f'{key}=None is not the file written without it: {got}')
    ## the control: the station name as the text None is another file,
    ## so the check above can fail
    sac.write(tmp / 'u1.sac', y, delta=0.5, kstnm='None')
    check(sac.read(tmp / 'u1.sac').header.get('kstnm') == 'None'
          and (tmp / 'u1.sac').read_bytes() != (tmp / 'u0.sac').read_bytes(),
          '[control] the station name None is the file written without it')
    ## delta, which has no default, as None or as text float() does not
    ## take, and a value no word can hold (text float() or int() does not
    ## take, a NaN or an infinity for an integer word, a number beyond its
    ## four-byte word, text that is not ASCII) are refused in one sentence
    ## naming the key, no file left (issue #216)
    zero = np.zeros(0, dtype=np.float32)
    for i, (key, val, z) in enumerate((('delta', None, y), ('delta', 'x', y), ('b', 'x', y),
                                       ('b', 1e39, y), ('stla', 'x', y), ('evdp', [1.0], y),
                                       ('baz', -3.5e38, y), ('depmin', 'x', zero),
                                       ('nzhour', 'twelve', y), ('nzyear', nan, y),
                                       ('nzjday', inf, y), ('nzmin', -inf, y), ('nzsec', '5.0', y),
                                       ('nzmsec', 2 ** 31, y), ('idep', -2 ** 31 - 1, y),
                                       ('kstnm', 'S\u00e9', y), ('kevnm', 'gr\u00fcn', y))):
        p    = tmp / f'v{i}.sac'
        need = (f'delta {val!r} is not a positive sample interval' if key == 'delta'
                else f'{key}={val!r} is not a value its ')
        try:
            sac.write(p, z, **dict(dict(delta=0.5, b=1.0), **{key: val}))
            got = 'written'
        except sac.SacError as exc:
            got = str(exc)
        except Exception as exc:
            got = f'{type(exc).__name__}: {exc}'
        check(got.startswith(need) and '\n' not in got and not p.exists(),
              f'{key}={val!r} with {len(z)} samples: {got}')
    ## the control: text that reads as a number is written as that
    ## number, as it always was, and a number at the edge of its word's
    ## range is written
    edge = dict(nzjday=-2 ** 31, nzmsec=2 ** 31 - 1, baz=3.4028235e38)
    sac.write(tmp / 'n0.sac', y, delta=0.5, b=1.0, stla=19.5, nzyear=2026, **edge)
    sac.write(tmp / 'n1.sac', y, delta=0.5, b='1.0', stla='19.5', nzyear='2026', **edge)
    hdr = sac.read(tmp / 'n1.sac').header
    check((tmp / 'n1.sac').read_bytes() == (tmp / 'n0.sac').read_bytes()
          and hdr['nzjday'] == -2 ** 31 and hdr['nzmsec'] == 2 ** 31 - 1
          and hdr['baz'] == 3.4028235e38 and hdr['stla'] == 19.5,
          f'[control] text that reads as a number, or a number at the edge of its word: {hdr}')
    ## delta given as text that reads as a number is taken as that
    ## number, like every float key, where numpy refused it (issue #216)
    try:
        sac.write(tmp / 'n2.sac', y, delta='0.5', b=1.0, stla=19.5, nzyear=2026, **edge)
        got = (tmp / 'n2.sac').read_bytes() == (tmp / 'n0.sac').read_bytes()
    except Exception as exc:
        got = f'{type(exc).__name__}: {exc}'
    check(got is True, f"delta='0.5' is not the file written with delta=0.5: {got}")
    ## the exceptions to None taken as not given: nvhdr, iftype and
    ## leven, which the writer checks, are refused as None, and a key it
    ## does not name is refused as None as for any value, no file left
    ## (issue #216)
    unnamed = 'kstnmm is not a header value this writer names'
    for i, (key, val, need) in enumerate((('nvhdr', None, 'nvhdr=None is given and '),
                                          ('iftype', None, 'iftype=None is given and '),
                                          ('leven', None, 'leven=None is given and '),
                                          ('kstnmm', None, unnamed), ('kstnmm', 'S1', unnamed))):
        p = tmp / f'q{i}.sac'
        try:
            sac.write(p, y, delta=0.5, **{key: val})
            got = 'written'
        except sac.SacError as exc:
            got = str(exc)
        except Exception as exc:
            got = f'{type(exc).__name__}: {exc}'
        check(got.startswith(need) and not p.exists(), f'{key}={val!r}: {got}')
    ## e is b + (npts - 1) delta: when b and delta fit their words and e
    ## does not, the refusal names b and delta, which were given, no file
    ## left (issue #216)
    for i, (dlt, b0) in enumerate(((3.4028235e38, 1.0), (1e38, 3.4e38))):
        p = tmp / f'e{i}.sac'
        try:
            sac.write(p, y, delta=dlt, b=b0)
            got = 'written'
        except sac.SacError as exc:
            got = str(exc)
        except Exception as exc:
            got = f'{type(exc).__name__}: {exc}'
        check(got.startswith('e=') and f'b={b0!r}' in got and f'delta={dlt!r}' in got
              and '\n' not in got and not p.exists(), f'e from b={b0!r} and delta={dlt!r}: {got}')
    ## an array of two dimensions, whose repr runs over lines, is named
    ## on one line, so the refusal stays one sentence (issue #216)
    for i, (key, val) in enumerate((('delta', np.full((2, 2), 0.5)), ('b', np.zeros((3, 1))),
                                    ('stla', np.zeros((2, 2))), ('nzyear', np.ones((2, 2))))):
        p = tmp / f'a{i}.sac'
        try:
            sac.write(p, y, **dict(dict(delta=0.5), **{key: val}))
            got = 'written'
        except sac.SacError as exc:
            got = str(exc)
        except Exception as exc:
            got = f'{type(exc).__name__}: {exc}'
        need = 'delta array(' if key == 'delta' else f'{key}=array('
        check(got.startswith(need) and '\n' not in got and not p.exists(),
              f'{key} as an array of shape {val.shape}: {got!r}')
    ## a NaN or an infinity for b, from which the time axis and e are
    ## computed, is refused naming it, no file left; for any other float
    ## key the writer neither computes nor checks it is SAC's unset
    ## value, so the file is the one written without the key, footer
    ## and all (issue #216, ruled 2026-12-03 21:26 MST)
    for i, val in enumerate((nan, inf, -inf, np.float32(nan), np.float64(-inf))):
        p = tmp / f'bn{i}.sac'
        try:
            sac.write(p, y, delta=0.5, b=val)
            got = 'written'
        except sac.SacError as exc:
            got = str(exc)
        except Exception as exc:
            got = f'{type(exc).__name__}: {exc}'
        check(got == f'b={val!r} is not a finite time of the first sample' and not p.exists(),
              f'b={val!r}: {got}')
    free = [k for k in sac.FLOATS if k not in ('delta', 'b', 'e', 'depmin', 'depmax', 'depmen')]
    for n, nv in ((5, 6), (5, 7), (0, 6), (0, 7)):
        z    = np.arange(n, dtype=np.float32)
        ref  = tmp / f'unset{n}_{nv}.sac'
        sac.write(ref, z, delta=0.5, b=1.0, nvhdr=nv)
        keys = free + (['depmin', 'depmax', 'depmen'] if n == 0 else [])
        got  = []
        for key in keys:
            for val in (nan, inf, -inf, np.float32(nan), np.float64(-inf)):
                p = tmp / f'unset{n}_{nv}_{key}.sac'
                try:
                    sac.write(p, z, delta=0.5, b=1.0, nvhdr=nv, **{key: val})
                    if p.read_bytes() != ref.read_bytes():
                        got.append(f'{key}={val!r}: another file')
                except Exception as exc:
                    got.append(f'{key}={val!r}: {type(exc).__name__}: {exc}')
        check(not got, f'{n} samples, version {nv}: a NaN or an infinity not written unset: {got}')
        ## the control: a finite value is written as given, so the check
        ## above can fail
        got = []
        for key in keys:
            p = tmp / f'unset{n}_{nv}_{key}_ok.sac'
            sac.write(p, z, delta=0.5, b=1.0, nvhdr=nv, **{key: 19.25})
            hv = sac.read(p).header.get(key)
            if hv != 19.25 or p.read_bytes() == ref.read_bytes():
                got.append(f'{key} read back as {hv!r}')
        check(not got, f'[control] {n} samples, version {nv}: 19.25 not written as given: {got}')
    ## a float word of the header reads as the shortest decimal that
    ## names its four-byte float (issue #287, ruled by the maintainer on
    ## 2026-12-05), so a version 6 file reads as the version 7 file of
    ## the same trace: delta=0.01 and b=0.1 read 0.01 and 0.1, not the
    ## words widened, 0.009999999776482582 and 0.10000000149011612
    t2  = 0.01 * np.arange(50)                                   # [s]
    s2  = np.sin(2 * np.pi * 2 * t2).astype(np.float32)
    kw  = dict(delta=0.01, b=0.1, stla=19.4, evdp=1.2, baz=123.4)
    hv  = {}
    for little in (True, False):
        for nv in (6, 7):
            p = tmp / f'd{nv}{int(little)}.sac'
            sac.write(p, s2, little=little, nvhdr=nv, **kw)
            hv[nv, little] = {k: v for k, v in sac.read(p).header.items() if k != 'nvhdr'}
    h6 = hv[6, True]
    check(h6['delta'] == 0.01 and h6['b'] == 0.1 and h6['e'] == 0.59 and h6['stla'] == 19.4
          and h6['evdp'] == 1.2 and h6['baz'] == 123.4,
          f'a version 6 header does not read the decimals it was written with: {h6}')
    check(all(h == h6 for h in hv.values()),
          f'version 6 and version 7 files of one trace read apart: {hv}')
    ## the control: each of those words widened is another number, so
    ## the two checks above can fail
    check(all(float(np.float32(v)) != v for v in (0.01, 0.1, 0.59, 19.4, 1.2, 123.4)),
          '[control] a value its four-byte float widens to')
    ## every named float word against numpy's shortest repr of a
    ## float32, an algorithm of its own, on words of every exponent from
    ## files built by struct.pack alone: each value read is that
    ## decimal and packs back to its word; a NaN and an infinity come
    ## back as they are, and -12345 is unset as before
    rng   = np.random.default_rng(287)
    edge  = [3.4028235e38, -3.4028235e38, 1e-45, -1e-45, 1.1754944e-38, 0.0, -0.0, 1.0,
             0.1, 0.01, 1e-10, 123456.79, float('inf'), float('-inf'), float('nan'), -12345.0]
    names = list(sac.FLOATS)
    bad   = []
    for i in range(41):
        if i == 0:
            vals = np.array(edge + [0.5] * (len(names) - len(edge)), dtype=np.float32)
        else:
            vals = rng.integers(0, 2 ** 32, size=len(names), dtype=np.uint64).astype(np.uint32)
            vals = vals.view(np.float32).copy()
            vals[~np.isfinite(vals) | (vals == -12345.0)] = 2.5
        flt = [-12345.0] * 70
        for k, v in zip(names, vals):
            flt[sac.FLOATS[k]] = float(v)
        its = [-12345] * 40
        its[6], its[9], its[15], its[35] = 6, 1, 1, 1
        p = tmp / 'words.sac'
        p.write_bytes(struct.pack('<70f', *flt) + struct.pack('<40i', *its)
                      + b'-12345  ' * 24 + struct.pack('<f', 1.0))
        hdr = sac.read(p).header
        for k, v in zip(names, vals):
            got = hdr.get(k)
            if v == -12345.0:
                ok = got is None
            elif not np.isfinite(v):
                ok = got is not None and (np.isnan(v) and math.isnan(got) or got == float(v))
            else:
                ok = (got == float(str(np.float32(v))) and math.copysign(1.0, got) == math.copysign(1.0, v)
                      and struct.pack('<f', got) == struct.pack('<f', v))
            if not ok:
                bad.append(f'{k}: word {float(v)!r} read {got!r}')
    check(not bad, f'float words not read as the shortest decimal of their four bytes: {bad[:6]}')
    ## written back, a header as read gives the file's own bytes, in both
    ## versions and both byte orders; a version 6 trace of 100000
    ## samples came back before with another e, the writer computing it
    ## from b and delta widened
    longer = np.sin(0.01 * np.arange(100_000)).astype(np.float32)
    bad    = []
    for little in (True, False):
        for nv in (6, 7):
            for z in (s2, longer):
                p, q = tmp / 'wb0.sac', tmp / 'wb1.sac'
                sac.write(p, z, little=little, nvhdr=nv, **kw)
                tr  = sac.read(p)
                hdr = dict(tr.header)
                sac.write(q, tr.data, delta=hdr.pop('delta'), b=hdr.pop('b'), little=tr.little, **hdr)
                if q.read_bytes() != p.read_bytes():
                    bad.append(f'version {nv}, little {little}, {z.size} samples')
    check(not bad, f'a header as read does not write the bytes it came from: {bad}')
    ## the issue's end to end: an RSF axis made from the values read is
    ## the tools' d1=0.01 o1=0.1, so gbadd and gbcat take the two files
    ## together, for a version 6 file as for a version 7 one
    gb = Path(os.environ.get('GB_BUILD', HERE.parent.parent / 'build-make')) / 'gb'
    if not gb.exists():
        print(f'test_bridge: no {gb}; the gbadd and gbcat leg of issue #287 is skipped')
    else:
        env  = dict(os.environ, GB_DATAPATH=f'{tmp}/')
        tool = tmp / 'axis_tool.rsf'
        p    = subprocess.run([str(gb), 'spike', 'n1=50', 'd1=0.01', 'o1=0.1', 'pack=y',
                               f'out={tool}'], capture_output=True, text=True, env=env)
        check(p.returncode == 0, f'gbspike for the tools\' axis: {p.stderr}')
        for nv in (6, 7):
            tr = sac.read(tmp / f'd{nv}1.sac')
            f  = tmp / f'axis_v{nv}.rsf'
            with rsf.create(f, axes=[rsf.Axis(n=tr.data.size, d=tr.header['delta'],
                                              o=tr.header['b'], label='Time', unit='s')],
                            pack=True) as w:
                w.array[:] = tr.data
            for verb in (['add'], ['cat', 'axis=2']):
                p = subprocess.run([str(gb), *verb, str(f), str(tool), 'pack=y',
                                    f'out={tmp / "axis_out.rsf"}'],
                                   capture_output=True, text=True, env=env)
                check(p.returncode == 0, f'gb{verb[0]} refuses the axis read from a version '
                                         f'{nv} file beside d1=0.01 o1=0.1: {p.stderr.strip()}')


## ---------------------------------------------------------------- geodesy

def dms(d, m, s):
    return math.copysign(abs(d) + m / 60.0 + s / 3600.0, d)


def test_geodesy():
    ## Vincenty's worked example on WGS84 (Flinders Peak to Buninyong)
    la1, lo1 = dms(-37, 57, 3.72030), dms(144, 25, 29.52440)
    la2, lo2 = dms(-37, 39, 10.15610), dms(143, 55, 35.38390)
    s, a12, a21 = geodesy.inverse(la1, lo1, la2, lo2)
    check(abs(s - 54972.271) < 1e-3, f'distance {s:.4f} m')
    check(abs(a12 - dms(306, 52, 5.37)) < 1e-5, f'forward azimuth {a12}')
    check(abs(a21 - dms(127, 10, 25.07)) < 1e-5, f'reverse azimuth {a21}')
    ## one degree of longitude on the equator is a / 180 * pi
    s, a12, _ = geodesy.inverse(0.0, 0.0, 0.0, 1.0)
    check(abs(s - geodesy.A_WGS84 * math.pi / 180.0) < 1e-6 and abs(a12 - 90.0) < 1e-9,
          f'equator: {s} m, az {a12}')
    check(geodesy.inverse(10.0, 20.0, 10.0, 20.0) == (0.0, 0.0, 0.0), 'coincident points')
    ## utm: the central meridian on the equator is (500 km, 0); the
    ## zone is symmetric about its meridian; scale k0 at the meridian
    e, n = geodesy.utm(0.0, -153.0, 5)
    check(abs(e - 500000.0) < 1e-9 and abs(n) < 1e-9, f'origin {e}, {n}')
    e1, n1 = geodesy.utm(19.4, -153.0 - 2.3, 5)
    e2, n2 = geodesy.utm(19.4, -153.0 + 2.3, 5)
    check(abs((e1 - 500000.0) + (e2 - 500000.0)) < 1e-6 and abs(n1 - n2) < 1e-6,
          'utm not symmetric about the central meridian')
    _, na = geodesy.utm(19.4, -153.0, 5)
    _, nb = geodesy.utm(19.4 + 1e-4, -153.0, 5)
    sm, _, _ = geodesy.inverse(19.4, -153.0, 19.4 + 1e-4, -153.0)
    check(abs((nb - na) / sm - geodesy.K0_UTM) < 1e-7, 'scale on the meridian not k0')
    ## a value of PROJ 9 (pyproj 3.7.1, MIT), run as a black box on
    ## 2026-11-16: EPSG:32605 of (19.421458, -155.271470)
    e, n = geodesy.utm(19.421458, -155.271470, 5)
    check(abs(e - 261487.36748) < 1e-3 and abs(n - 2149034.58297) < 1e-3,
          f'utm of a Kilauea station {e:.5f} {n:.5f}')
    refuses(lambda: geodesy.utm(0, 0, 61), 'zone 61', 'not a UTM zone', ValueError)


## ---------------------------------------------------------------- deck

FRAME = sf.Frame(zone=5, e0=261385.0, n0=2146170.0)


def small_model(vs=1000.0, vp=1800.0, rho=2000.0):
    '''a uniform model over x, y in [-4000, 4000] m, z in [-4000, 1200] m.'''
    nx, ny, nz = 9, 9, 14
    axes = [(-4000.0, 1000.0, nx), (-4000.0, 1000.0, ny), (-4000.0, 400.0, nz)]
    shape = (nz, ny, nx)
    return {'vp': (np.full(shape, vp), axes), 'vs': (np.full(shape, vs), axes),
            'rho': (np.full(shape, rho), axes)}


def small_top():
    '''a 5 by 5 surface over the block, 0 to 400 m.'''
    z = np.add.outer(np.arange(5) * 50.0, np.arange(5) * 50.0)
    return z, [(-4000.0, 2000.0, 5), (-4000.0, 2000.0, 5)]


MESH = sf.Mesh(x0=-4000.0, y0=-4000.0, lx=8000.0, ly=8000.0, nex_x=16, nex_y=16,
               z_bottom=-4000.0, interfaces=[-1000.0], layers=[4, 4], doublings=[4])
SET  = sf.Settings(dt=0.005, t_rec=2.0, dt_sample=0.025, hdur=0.1, m0_unit=1e13,
                   f_unit=1e10, network='GB', absorbing='pml', pml_m=1000.0,
                   pml_f0=0.5, fmax=0.5)


def stations_near():
    return [{'id': 'XX.A01.', 'lat': 19.405, 'lon': -155.265},
            {'id': 'XX.B02.00', 'lat': 19.390, 'lon': -155.290}]


def position():
    return {'name': 'p1', 'lat': 19.400, 'lon': -155.280, 'depth_km': 1.0}


def test_deck(tmp):
    tpl  = HERE / 'data' / 'templates'
    m    = small_model()
    top  = small_top()
    d    = tmp / 'deck'
    man  = sf.write_deck(d, m['vp'], m['vs'], m['rho'], top, MESH, FRAME, SET,
                         stations_near(), tpl / 'Par_file', tpl / 'Mesh_Par_file',
                         positions=[position()])
    ## the tomography file: header, count, x fastest
    rows = (d / 'DATA/tomo_files/tomography_model.xyz').read_text().splitlines()
    check(rows[0].split() == ['-4000.0', '-4000.0', '-4000.0', '4000.0', '4000.0', '1200.0'],
          f'tomography line 1 {rows[0]}')
    check(rows[1].split() == ['1000.0', '1000.0', '400.0'] and rows[2].split() == ['9', '9', '14'],
          f'tomography lines 2, 3 {rows[1]} {rows[2]}')
    check(rows[3].split() == ['1800.0', '1800.0', '1000.0', '1000.0', '2000.0', '2000.0'],
          f'tomography extremes {rows[3]}')
    check(len(rows) == 4 + 9 * 9 * 14, f'{len(rows)} tomography rows')
    check(rows[5].split()[:3] == ['-3000.0', '-4000.0', '-4000.0'], 'x is not fastest')
    check(rows[4 + 9].split()[:3] == ['-4000.0', '-3000.0', '-4000.0'], 'y is not next')
    ## the mesher files
    mp = (d / 'DATA/meshfem3D_files/Mesh_Par_file').read_text()
    for k, v in (('LATITUDE_MIN', '-4000.0d0'), ('LONGITUDE_MAX', '4000.0d0'),
                 ('DEPTH_BLOCK_KM', '4.0d0'), ('NEX_XI', '16'), ('NPROC_XI', '1'),
                 ('NDOUBLINGS', '1'), ('NZ_DOUBLING_1', '4'), ('NZ_DOUBLING_2', '0'),
                 ('THICKNESS_OF_Z_PML', '1000.0d0'), ('UTM_PROJECTION_ZONE', '5'),
                 ('SUPPRESS_UTM_PROJECTION', '.true.'), ('NMATERIALS', '1'),
                 ('NREGIONS', '1'), ('TRAILING_KEY', '7')):
        line = [l for l in mp.splitlines() if l.split('=')[0].strip() == k]
        check(len(line) == 1 and line[0].split('=')[1].split()[0] == v,
              f'Mesh_Par_file {k}: {line}')
    body = [l for l in mp.splitlines() if l.strip() and not l.startswith('#') and '=' not in l]
    check(body == ['-1 tomography elastic tomography_model.xyz 0 2', '1  16  1  16  1  8  -1'],
          f'material and region rows {body}')
    itf = [l.strip() for l in (d / 'DATA/meshfem3D_files/interfaces.dat').read_text().splitlines()
           if not l.startswith('#')]
    check(itf == ['2', '.true. 2 2 -4000.0 -4000.0 8000.0 8000.0', 'interface_1.dat',
                  '.true. 5 5 -4000.0 -4000.0 2000.0 2000.0', 'interface_top.dat', '4', '4'],
          f'interfaces.dat {itf}')
    tz = np.loadtxt(d / 'DATA/meshfem3D_files/interface_top.dat')
    check(np.array_equal(tz, top[0].ravel()), 'interface_top is not x fastest')
    ## the Par_files
    for fn, force in (('Par_file', '.false.'), ('Par_file.force', '.true.')):
        pf = (d / 'DATA' / fn).read_text()
        def val(k):
            return [l.split('=')[1].split()[0] for l in pf.splitlines() if l.split('=')[0].strip() == k]
        check(val('NSTEP') == ['400'] and val('DT') == ['0.005000'], f'{fn} NSTEP, DT')
        check(val('NTSTEP_BETWEEN_OUTPUT_SAMPLE') == ['5'], f'{fn} decimation')
        check(val('USE_FORCE_POINT_SOURCE') == [force], f'{fn} force flag')
        check(val('PML_CONDITIONS') == ['.true.'] and val('STACEY_ABSORBING_CONDITIONS') == ['.false.'],
              f'{fn} absorbing')
        check(val('UNTOUCHED_KEY') == ['42'] and '# a trailing note that stays' in pf,
              f'{fn} touched what it should not')
    ## STATIONS in the frame, y then x, and the map
    st = (d / 'DATA/STATIONS').read_text().splitlines()
    x, y = FRAME.xy(19.405, -155.265)
    check(st[0].split()[:2] == ['S0001', 'GB'] and abs(float(st[0].split()[2]) - y) < 1e-3
          and abs(float(st[0].split()[3]) - x) < 1e-3, f'STATIONS {st[0]}')
    smap = sf.read_station_map(d / 'DATA/station_map.csv')
    check([s['id'] for s in smap] == ['XX.A01.', 'XX.B02.00'], 'station map ids')
    check(man['checks']['layers'] and not man['checks']['warnings'], f'checks {man["checks"]}')
    ## a source run
    run = sf.write_source(d, position(), 'Mrr')
    cmt = (run / 'DATA/CMTSOLUTION').read_text()
    check('Mrr:          1.000000e+20' in cmt and 'Mtt:          0.000000e+00' in cmt,
          'unit moment in dyne cm')
    run = sf.write_source(d, position(), 'Fs')
    frc = (run / 'DATA/FORCESOLUTION').read_text()
    check('component dir vect source N:     -1.0' in frc and 'factor force source:             1.000e+10' in frc,
          'force direction and size')
    check(os.path.islink(run / 'OUTPUT_FILES/DATABASES_MPI'), 'databases not linked')
    refuses(lambda: sf.write_source(d, position(), 'Mxx'), 'unknown source', 'not one of')


def test_refusals(tmp):
    tpl = HERE / 'data' / 'templates'
    top = small_top()

    def deck(model=None, mesh=MESH, settings=SET, stations=None, positions=(),
             par=tpl / 'Par_file'):
        m = model or small_model()
        return sf.write_deck(tmp / 'bad', m['vp'], m['vs'], m['rho'], top, mesh, FRAME,
                             settings, stations if stations is not None else stations_near(),
                             par, tpl / 'Mesh_Par_file', positions=positions)

    E = sf.Specfem3dError
    refuses(lambda: deck(small_model(vs=1.0, vp=1.8, rho=2.0)), 'km/s model', 'km/s', E)
    refuses(lambda: deck(small_model(vs=1000.0, vp=1100.0)), 'vp/vs', 'sqrt(4/3)', E)
    m = small_model()
    m['vs'][0][3, 4, 4] = np.nan
    refuses(lambda: deck(m), 'NaN', 'not finite', E)
    refuses(lambda: deck(small_model(vs=0.0 + 1e-9 * 0)), 'fluid', 'fluid', E)
    import dataclasses as dc
    refuses(lambda: deck(settings=dc.replace(SET, dt=0.025)), 'Courant', 'Courant number', E)
    refuses(lambda: deck(settings=dc.replace(SET, fmax=2.0)), 'resolution', 'GLL points', E)
    refuses(lambda: deck(settings=dc.replace(SET, dt_sample=0.0123)), 'decimation', 'not a multiple', E)
    refuses(lambda: deck(mesh=dc.replace(MESH, nex_x=15)), 'nex', 'not a multiple', E)
    refuses(lambda: deck(mesh=dc.replace(MESH, layers=[8])), 'layers', 'one layer more', E)
    refuses(lambda: deck(mesh=dc.replace(MESH, interfaces=[300.0])), 'interface above ground',
            'reaches the lowest topography', E)
    refuses(lambda: deck(mesh=dc.replace(MESH, lx=10000.0, nex_x=20)), 'model short', 'short of the block', E)
    far = [{'id': 'XX.FAR.', 'lat': 19.60, 'lon': -155.27}]
    refuses(lambda: deck(stations=far), 'station outside', 'outside the block', E)
    edge = [{'id': 'XX.EDGE.', 'lat': 19.4, 'lon': -155.31}]
    x, _ = FRAME.xy(19.4, -155.31)
    check(-4000.0 < x < -3000.0, f'the edge station is not in the PML band ({x:.0f} m)')
    refuses(lambda: deck(stations=edge), 'station in the PML', 'absorbing layer', E)
    refuses(lambda: deck(positions=[dict(position(), depth_km=3.5)]), 'deep source',
            'bottom absorbing layer', E)
    bad = tmp / 'Par_file_old'
    bad.write_text((tpl / 'Par_file').read_text().replace('GPU_MODE', 'CUDA_MODE'))
    refuses(lambda: deck(par=bad), 'template key', 'GPU_MODE (0 times)', E)
    ## a template missing a key is refused before any file is written: a
    ## fresh folder is not made, and a folder that held a deck of another
    ## model keeps every byte (#466). the tomography file, the interface
    ## files and, for the Par_file, Mesh_Par_file were written before the
    ## refusal
    held = tmp / 'held'
    m    = small_model()
    sf.write_deck(held, m['vp'], m['vs'], m['rho'], top, MESH, FRAME, SET, stations_near(),
                  tpl / 'Par_file', tpl / 'Mesh_Par_file')
    def tree(d):
        return {str(f.relative_to(d)): f.read_bytes() for f in sorted(d.rglob('*')) if f.is_file()}
    was = tree(held)
    m   = small_model(vs=1050.0, vp=1900.0, rho=2100.0)
    for name, key in (('Mesh_Par_file', 'NEX_XI'), ('Par_file', 'NSTEP')):
        cut = tmp / f'{name}.cut'
        cut.write_text(''.join(ln for ln in (tpl / name).read_text().splitlines(True)
                               if not ln.lstrip().startswith(key + ' ')))
        par  = cut if name == 'Par_file' else tpl / 'Par_file'
        mpar = cut if name == 'Mesh_Par_file' else tpl / 'Mesh_Par_file'
        for root in (tmp / f'fresh_{name}', held):
            refuses(lambda root=root, par=par, mpar=mpar: sf.write_deck(
                        root, m['vp'], m['vs'], m['rho'], top, MESH, FRAME, SET, stations_near(),
                        par, mpar), f'{name} without {key} into {root.name}', f'{key} (0 times)', E)
        check(not (tmp / f'fresh_{name}').exists(),
              f'{name} without {key}: the fresh folder holds {sorted(tree(tmp / f"fresh_{name}"))}')
        now = tree(held)
        check(now == was, f'{name} without {key}: the folder that held a deck changed: '
                          f'{sorted(k for k in set(now) | set(was) if now.get(k) != was.get(k))}')
    ## a template file that cannot be read ended in python's
    ## FileNotFoundError: it is refused in one sentence naming the file,
    ## as the survey mode does, before any file is written (after #466)
    gone = tmp / 'no_such_template'
    for name, par, mpar in (('par_template', gone, tpl / 'Mesh_Par_file'),
                            ('mesh_par_template', tpl / 'Par_file', gone)):
        for root in (tmp / f'fresh_{name}', held):
            try:
                sf.write_deck(root, m['vp'], m['vs'], m['rho'], top, MESH, FRAME, SET,
                              stations_near(), par, mpar)
            except Exception as exc:
                msg = str(exc)
                check(isinstance(exc, E) and '\n' not in msg
                      and f'{name} ({gone}): cannot be read' in msg,
                      f'{name} missing, into {root.name}: {type(exc).__name__}: {msg}')
            else:
                check(False, f'{name} missing, into {root.name}: no refusal')
        check(not (tmp / f'fresh_{name}').exists(),
              f'{name} missing: the fresh folder holds {sorted(tree(tmp / f"fresh_{name}"))}')
        check(tree(held) == was, f'{name} missing: the folder that held a deck changed')
    ## a warning, not a refusal: ppw between the limits
    m = deck(settings=dc.replace(SET, fmax=1.0))
    check(any('GLL points' in w for w in m['checks']['warnings']),
          f'no resolution warning: {m["checks"]["warnings"]}')


def test_values(tmp):
    '''
    a value of the settings, the mesh or the frame that the deck reads
    and that cannot work is refused in one sentence naming it and its
    value, every one in one Specfem3dError, before any file is
    written, and a check that does not read it is still made; a value
    only the runs read warns, and write_source refuses the runs that
    read it (issue #191). The elevations and the axes of the
    topography and the model, the check limits, and values that
    overflow together are refused the same way, and write_source
    refuses a source position the deck refuses, naming a value of
    deck.json its placement reads that cannot work (issue #220).
    '''
    import dataclasses as dc
    tpl  = HERE / 'data' / 'templates'
    top  = small_top()
    E    = sf.Specfem3dError
    nan  = float('nan')
    inf  = float('inf')
    base = {'Settings': SET, 'Mesh': MESH, 'Frame': FRAME}

    def deck(name, mesh=MESH, frame=FRAME, settings=SET, stations=None, positions=(), model=None,
             topo=None):
        m = model or small_model()
        return sf.write_deck(tmp / name, m['vp'], m['vs'], m['rho'], topo or top, mesh, frame, settings,
                             stations_near() if stations is None else stations,
                             tpl / 'Par_file', tpl / 'Mesh_Par_file', positions=positions)

    def refused(fn, what, needles, out, count=1):
        '''a Specfem3dError holding every needle and count reasons; no
        file at out. a traceback fails the check.'''
        try:
            fn()
        except E as exc:
            why = str(exc).splitlines()[1:]
            check(all(n in str(exc) for n in needles) and len(why) == count,
                  f'{what}: {str(exc)!r} lacks {needles}, or has not {count} reason(s)')
        except Exception as exc:
            check(False, f'{what}: {type(exc).__name__}: {exc}')
        else:
            check(False, f'{what}: no refusal')
        check(not Path(out).exists(), f'{what}: a refused deck wrote {out}')

    def built(fn, what):
        '''what fn returns; None, and a failed check, when it raises.'''
        try:
            return fn()
        except Exception as exc:
            check(False, f'{what}: {type(exc).__name__}: {exc}')
            return None

    def files_of(d):
        '''every file of a deck but deck.json, which records the time.'''
        return {str(f.relative_to(d)): f.read_bytes() for f in sorted(Path(d).rglob('*'))
                if f.is_file() and f.name != 'deck.json'}
    ## each alone, with the two stations and with none: the issue's
    ## seven first (a NaN or zero dt, a zero nex_x or nproc_x, a NaN
    ## z_bottom, pml_m or hdur), then the rest of the family, and a
    ## number given as text where the deck computes with it
    cases = (('Settings', 'dt',         (nan, 0.0, -0.005, inf, '0.005')),
             ('Mesh',     'nex_x',      (0, -16, nan, 16.5, '16')),
             ('Mesh',     'nproc_x',    (0, -1, nan, 1.5)),
             ('Mesh',     'z_bottom',   (nan, inf, -inf)),
             ('Settings', 'pml_m',      (nan, inf, -1000.0)),
             ('Settings', 'hdur',       (nan, inf, -0.1, '0.1')),
             ('Settings', 't_rec',      (nan, inf, 0.0, -2.0)),
             ('Settings', 'dt_sample',  (nan, inf, 0.0, -0.025)),
             ('Settings', 'm0_unit',    (nan, inf, '1e13')),
             ('Settings', 'pml_f0',     (nan, inf, -0.5, 'x')),
             ('Settings', 'fmax',       (nan, inf, 0.0, -0.5)),
             ('Mesh',     'x0',         (nan, -inf)),
             ('Mesh',     'y0',         (nan,)),
             ('Mesh',     'lx',         (nan, inf, 0.0, -8000.0)),
             ('Mesh',     'ly',         (0.0, -8000.0)),
             ('Mesh',     'nex_y',      (0, -16)),
             ('Mesh',     'nproc_y',    (0,)),
             ('Mesh',     'interfaces', ([nan], [inf], ['-1000.0'])),
             ('Mesh',     'layers',     ([4, 0], [4, -4], [nan, 4], [4, 4.5])),
             ('Mesh',     'doublings',  ([0], [-1], [nan], [4.5])),
             ('Frame',    'zone',       (nan, 0, 61, 5.5, '5.0')),
             ('Frame',    'e0',         (nan, inf, '261385.0')),
             ('Frame',    'n0',         (nan,)))
    k = 0
    for cls, key, vals in cases:
        for v in vals:
            for st in (None, []):
                k  += 1
                arg = {cls.lower(): dc.replace(base[cls], **{key: v})}
                refused(lambda arg=arg, st=st, k=k: deck(f'v{k}', stations=st, **arg),
                        f'{cls}.{key} = {v!r}' + ('' if st is None else ', no stations'),
                        [f'{cls}.{key} = {v!r}: '], tmp / f'v{k}')
    ## several at once, beside a refusal of the model: every reason in
    ## one error, and no file
    mv = small_model()
    mv['vs'][0][3, 4, 4] = nan
    refused(lambda: deck('v_many', mesh=dc.replace(MESH, nex_x=0, z_bottom=nan),
                         settings=dc.replace(SET, dt=nan, hdur=nan), model=mv),
            'four values and a NaN in vs together',
            ['Mesh.nex_x = 0: ', 'Mesh.z_bottom = nan: ', 'Settings.dt = nan: ',
             'Settings.hdur = nan: ', 'vs holds 1 values that are not finite'],
            tmp / 'v_many', count=5)
    ## a refused value leaves out only the checks that read it: each of
    ## the others gives its reason in the same error, and nothing more.
    ## the per-layer checks among them: the resolution reads fmax, the
    ## Courant number dt, and the bottom layer alone z_bottom; only a
    ## fault of the geometry or the model stops them all
    north = {'id': 'XX.NOR.', 'lat': 19.60, 'lon': -155.27}
    east  = {'id': 'XX.EAS.', 'lat': 19.40, 'lon': -155.08}
    wide  = {'lx': 10000.0, 'nex_x': 20}
    cover = ['the topography spans x -4000.0 to 4000.0 m; the block is x -4000.0 to 6000.0 m',
             'the model spans x -4000.0 to 4000.0 m, short of the block']
    ## dt = dt_sample = 0.025 s gives layer 2 a Courant number of 1.042,
    ## fmax = 5 Hz both layers too few points per wavelength
    fast  = {'dt': 0.025, 'dt_sample': 0.025}
    cfl   = ['layer 2 (-1000 to 400 m): Courant number 1.042 above 0.6; lower dt']
    ppw   = ['layer 1 (-4000 to -1000 m): 0.80 GLL points per shortest S wavelength at 5.0 Hz',
             'layer 2 (-1000 to 400 m): 1.60 GLL points per shortest S wavelength at 5.0 Hz']
    gates = (('z_bottom = nan, the inner interfaces falling',
              {'mesh': dc.replace(MESH, z_bottom=nan, interfaces=[-1000.0, -2000.0],
                                  layers=[2, 2, 4])},
              ['Mesh.z_bottom = nan: ', 'the inner interfaces [-1000.0, -2000.0] must rise '
               'strictly']),
             ('z_bottom = nan, an inner interface above the topography',
              {'mesh': dc.replace(MESH, z_bottom=nan, interfaces=[300.0])},
              ['Mesh.z_bottom = nan: ', 'the highest inner interface (300.0 m) reaches the '
               'lowest topography (0.0 m)']),
             ('y0 = nan, the block too wide in x',
              {'mesh': dc.replace(MESH, y0=nan, **wide), 'stations': []},
              ['Mesh.y0 = nan: '] + cover),
             ('ly = nan, the block too wide in x',
              {'mesh': dc.replace(MESH, ly=nan, **wide), 'stations': []},
              ['Mesh.ly = nan: '] + cover),
             ('x0 = nan, a station far north',
              {'mesh': dc.replace(MESH, x0=nan), 'stations': stations_near() + [north]},
              ['Mesh.x0 = nan: ', '1 station(s) outside the block or inside its absorbing '
               'layer: XX.NOR.']),
             ('n0 = nan, a station and a source far east',
              {'frame': dc.replace(FRAME, n0=nan), 'stations': stations_near() + [east],
               'positions': [dict(position(), lon=-155.08)]},
              ['Frame.n0 = nan: ', '1 station(s) outside the block or inside its absorbing '
               'layer: XX.EAS.', 'source position p1 lies outside the block']),
             ('hdur = nan, a Courant number too high',
              {'settings': dc.replace(SET, hdur=nan, **fast)}, ['Settings.hdur = nan: '] + cfl),
             ('zone = 61 with no station, a Courant number too high',
              {'frame': dc.replace(FRAME, zone=61), 'settings': dc.replace(SET, **fast),
               'stations': []}, ['Frame.zone = 61: '] + cfl),
             ('nproc_x = 0, a Courant number too high',
              {'mesh': dc.replace(MESH, nproc_x=0), 'settings': dc.replace(SET, **fast)},
              ['Mesh.nproc_x = 0: '] + cfl),
             ('fmax = nan, a Courant number too high',
              {'settings': dc.replace(SET, fmax=nan, **fast)}, ['Settings.fmax = nan: '] + cfl),
             ('dt = nan, too few points per wavelength',
              {'settings': dc.replace(SET, dt=nan, fmax=5.0)}, ['Settings.dt = nan: '] + ppw),
             ('z_bottom = nan, a Courant number too high in the layer above the bottom one',
              {'mesh': dc.replace(MESH, z_bottom=nan), 'settings': dc.replace(SET, **fast)},
              ['Mesh.z_bottom = nan: '] + cfl),
             ## nor does a fault of the time axes or the placement, which
             ## the table does not read
             ('a station far north, a Courant number too high',
              {'settings': dc.replace(SET, **fast), 'stations': stations_near() + [north]},
              ['1 station(s) outside the block or inside its absorbing layer: XX.NOR.'] + cfl),
             ('a station longitude of nan, a Courant number too high',
              {'settings': dc.replace(SET, **fast),
               'stations': [stations_near()[0], dict(stations_near()[1], lon=nan)]},
              ['1 station(s) with a latitude or longitude that is not finite: XX.B02.00'] + cfl),
             ('dt_sample not a multiple of dt, a Courant number too high',
              {'settings': dc.replace(SET, dt=0.025, dt_sample=0.03)},
              ['dt_sample=0.03 is not a multiple of dt=0.025'] + cfl),
             ## the controls: no per-layer reason from a refused value
             ## the layer reads, or beside a check of the geometry that
             ## refuses, as before
             ('[control] z_bottom = nan, too few points per wavelength in the bottom layer alone',
              {'mesh': dc.replace(MESH, z_bottom=nan), 'settings': dc.replace(SET, fmax=1.5)},
              ['Mesh.z_bottom = nan: ']),
             ('[control] nex_x = 0, a Courant number too high',
              {'mesh': dc.replace(MESH, nex_x=0), 'settings': dc.replace(SET, **fast)},
              ['Mesh.nex_x = 0: ']),
             ('[control] hdur = nan, nex_x not a multiple, a Courant number too high',
              {'mesh': dc.replace(MESH, nex_x=15), 'settings': dc.replace(SET, hdur=nan, **fast)},
              ['Settings.hdur = nan: ', 'nex_x=15 is not a multiple of 2']))
    for i, (what, kw, needles) in enumerate(gates):
        refused(lambda kw=kw, i=i: deck(f'v_gate{i}', **kw), what, needles, tmp / f'v_gate{i}',
                count=len(needles))
    ## issue #220: an elevation of the topography and the origin or
    ## spacing of an axis of the topography or the model that is not
    ## finite, a check limit given as NaN, and two values that overflow
    ## together, each refused in one sentence naming it before any file
    ## or folder is made; a check that reads one is left out (the top
    ## layer, a source's depth and the inner interfaces read the
    ## elevations, a cover its axis, every layer the model's z axis, a
    ## check per layer its limit) and every other check is made
    tnan        = small_top()[0].copy()
    tnan[2, 3]  = nan
    elev        = 'the topography holds 1 elevation(s) [m] that are not finite, the first nan at x index 3'
    m_z, m_x    = small_model(), small_model()
    zaxes       = m_z['vp'][1][:2] + [(-4000.0, nan, 14)]
    m_z         = {k: (a, zaxes) for k, (a, _) in m_z.items()}
    m_x['vs']   = (m_x['vs'][0], [(nan, 1000.0, 9)] + m_x['vs'][1][1:])
    zsay        = [f'the z axis of {k}, (o, d, n) = (-4000.0, nan, 14): its origin and spacing [m] '
                   f'must be finite' for k in ('vp', 'vs', 'rho')]
    for nm, v in (('vp', 1800.0), ('vs', 1000.0), ('rho', 2000.0)):
        with rsf.create(tmp / f'v_rsf_{nm}.rsf', axes=[rsf.Axis(9, 1000.0, -4000.0), rsf.Axis(9, 1000.0, -4000.0),
                                                       rsf.Axis(14, nan, -4000.0)], pack=True) as wr:
            wr.array[:] = v
    m_rsf = {nm: str(tmp / f'v_rsf_{nm}.rsf') for nm in ('vp', 'vs', 'rho')}
    grids = (('[control] every elevation finite, a Courant number too high in the top layer',
              {'settings': dc.replace(SET, **fast)}, cfl),
             ('one elevation nan, a Courant number too high in the top layer',
              {'topo': (tnan, top[1]), 'settings': dc.replace(SET, **fast)}, [elev]),
             ('one elevation nan, too few points per wavelength in the bottom layer',
              {'topo': (tnan, top[1]), 'settings': dc.replace(SET, fmax=1.5)},
              [elev, 'layer 1 (-4000 to -1000 m): 2.67 GLL points per shortest S wavelength at 1.5 Hz']),
             ('one elevation nan, a source position 1 km deep',
              {'topo': (tnan, top[1]), 'positions': [position()]}, [elev]),
             ('the spacing of the x axis of the topography nan, the block too wide in x',
              {'topo': (top[0], [(-4000.0, nan, 5), top[1][1]]), 'mesh': dc.replace(MESH, **wide),
               'stations': []},
              ['the x axis of the topography, (o, d, n) = (-4000.0, nan, 5): its origin and spacing [m] '
               'must be finite',
               'the model spans x -4000.0 to 4000.0, y -4000.0 to 4000.0 m, short of the block']),
             ('the spacing of the z axis of the model nan, a Courant number too high',
              {'model': m_z, 'settings': dc.replace(SET, **fast)}, zsay),
             ('the origin of the x axis of vs nan, a Courant number too high',
              {'model': m_x, 'settings': dc.replace(SET, **fast)},
              ['the x axis of vs, (o, d, n) = (nan, 1000.0, 9): its origin and spacing [m] must be finite']
              + cfl),
             ('the spacing of the z axis of vp.rsf, vs.rsf and rho.rsf nan', {'model': m_rsf}, zsay),
             ('cfl_warn = nan, a Courant number too high',
              {'settings': dc.replace(SET, cfl_warn=nan, **fast)}, ['Settings.cfl_warn = nan: '] + cfl),
             ('cfl_refuse = nan, a Courant number too high',
              {'settings': dc.replace(SET, cfl_refuse=nan, **fast)}, ['Settings.cfl_refuse = nan: ']),
             ('ppw_warn = nan, too few points per wavelength',
              {'settings': dc.replace(SET, ppw_warn=nan, fmax=5.0)}, ['Settings.ppw_warn = nan: '] + ppw),
             ('ppw_refuse = nan, too few points per wavelength',
              {'settings': dc.replace(SET, ppw_refuse=nan, fmax=5.0)}, ['Settings.ppw_refuse = nan: ']),
             ("ppw_warn = '5.0' and cfl_refuse = None",
              {'settings': dc.replace(SET, ppw_warn='5.0', cfl_refuse=None)},
              ["Settings.ppw_warn = '5.0': ", 'Settings.cfl_refuse = None: ']),
             ('t_rec = 1e300 s at dt = 1e-10 s', {'settings': dc.replace(SET, t_rec=1e300, dt=1e-10)},
              ['Settings.t_rec = 1e+300: the record length [s] in steps of dt = 1e-10 s overflows']),
             ('dt_sample = 1e300 s at dt = 1e-10 s', {'settings': dc.replace(SET, dt_sample=1e300, dt=1e-10)},
              ['Settings.dt_sample = 1e+300: the output sample interval [s] in steps of dt = 1e-10 s '
               'overflows']),
             ('m0_unit = 1e302 N m', {'settings': dc.replace(SET, m0_unit=1e302)},
              ['Settings.m0_unit = 1e+302: the unit moment [N m] in dyne cm (times 1e7)']),
             ('m0_unit = -1e302 N m', {'settings': dc.replace(SET, m0_unit=-1e302)},
              ['Settings.m0_unit = -1e+302: ']),
             ## two counts the deck multiplies or adds into an integer key
             ('nproc_x = nproc_y = 1e200, their product NPROC',
              {'mesh': dc.replace(MESH, nex_x=1e200, nex_y=1e200, nproc_x=1e200, nproc_y=1e200, doublings=[]),
               'settings': dc.replace(SET, cfl_warn=inf, cfl_refuse=inf)},
              ['Mesh.nproc_x = 1e+200 and Mesh.nproc_y = 1e+200: their product, the MPI slices of the deck '
               '(NPROC), overflows a double']),
             ('layers = [1e308, 1e308], their sum the rows of the block',
              {'mesh': dc.replace(MESH, layers=[1e308, 1e308]),
               'settings': dc.replace(SET, cfl_warn=inf, cfl_refuse=inf)},
              ['Mesh.layers = [1e+308, 1e+308]: their sum, the element rows of the block, overflows a double']))
    for i, (what, kw, needles) in enumerate(grids):
        refused(lambda kw=kw, i=i: deck(f'v_grid{i}', **kw), what, needles, tmp / f'v_grid{i}',
                count=len(needles))
    ## a station or a source position that is not finite is refused as
    ## such, not as one outside the block or above the surface
    s = stations_near()
    s[1]['lon'] = nan
    refused(lambda: deck('v_sta', stations=s), 'a NaN station longitude',
            ['1 station(s) with a latitude or longitude that is not finite: XX.B02.00 at '
             'lat = 19.39, lon = nan'], tmp / 'v_sta')
    for key, v, needle in (('lat', nan, 'at lat = nan, lon = -155.28: '),
                           ('lon', inf, 'at lat = 19.4, lon = inf: '),
                           ('depth_km', nan, 'at depth_km = nan: '),
                           ('depth_km', -inf, 'at depth_km = -inf: '),
                           ('depth_km', '1.0', "at depth_km = '1.0': ")):
        k += 1
        q  = dict(position(), **{key: v})
        refused(lambda q=q, k=k: deck(f'v_pos{k}', positions=[q]),
                f'a source position at {key} = {v!r}', ['source position p1 ' + needle],
                tmp / f'v_pos{k}')
    ## the controls: values at the edge of what works build. the limits
    ## are only compared, and pml_m and pml_f0 are not read under
    ## Stacey, so their decks are the others' to the byte
    deck('v_base')
    deck('v_lim', settings=dc.replace(SET, ppw_refuse=0.0, cfl_refuse=inf))
    check(files_of(tmp / 'v_lim') == files_of(tmp / 'v_base'),
          '[control] limits that pass built another deck')
    ## an infinite limit can work (issue #220): limits that switch every
    ## check of the table off build the base deck, and a moment of 1e308
    ## dyne cm, the edge of the overflow, is written
    built(lambda: deck('v_lim_inf', settings=dc.replace(SET, ppw_warn=-inf, ppw_refuse=-inf, cfl_warn=inf,
                                                        cfl_refuse=inf)), '[control] infinite limits')
    check(files_of(tmp / 'v_lim_inf') == files_of(tmp / 'v_base'),
          '[control] infinite limits built another deck')
    built(lambda: deck('v_m0_edge', settings=dc.replace(SET, m0_unit=1e301)), '[control] m0_unit = 1e301 N m')
    check('Mrr:          1.000000e+308' in files_of(tmp / 'v_m0_edge').get('DATA/CMTSOLUTION', b'').decode(),
          '[control] m0_unit = 1e301 N m: the stand-in CMTSOLUTION has not Mrr 1e308 dyne cm')
    ## a limit that is an integer too large for a double compares as one,
    ## and a product and a sum of counts that a double holds are written
    built(lambda: deck('v_lim_int', settings=dc.replace(SET, cfl_refuse=10 ** 400)),
          '[control] cfl_refuse = 10**400')
    check(files_of(tmp / 'v_lim_int') == files_of(tmp / 'v_base'),
          '[control] cfl_refuse = 10**400 built another deck')
    for name, mesh, path, say in (('v_nproc_edge', dc.replace(MESH, nex_x=1e200, nproc_x=1e200, doublings=[]),
                                   'DATA/Par_file', f'= {int(1e200)}'),
                                  ('v_rows_edge', dc.replace(MESH, layers=[1e307, 1e307]),
                                   'DATA/meshfem3D_files/Mesh_Par_file', f'1  16  1  16  1  {int(2e307)}  -1')):
        built(lambda name=name, mesh=mesh: deck(name, mesh=mesh,
                                                settings=dc.replace(SET, cfl_warn=inf, cfl_refuse=inf)),
              f'[control] {name}')
        check(say in files_of(tmp / name).get(path, b'').decode(),
              f'[control] {name}: {path} lacks {say[:30]}...')
    deck('v_stacey', settings=dc.replace(SET, absorbing='stacey'))
    deck('v_stacey_nan', settings=dc.replace(SET, absorbing='stacey', pml_m=nan, pml_f0=nan))
    check(files_of(tmp / 'v_stacey_nan') == files_of(tmp / 'v_stacey'),
          '[control] pml_m and pml_f0 changed a Stacey deck')
    for i, (what, kw, pos) in enumerate((('a half duration of 0 s (a step)', {'hdur': 0.0}, ()),
                                         ('a unit moment and force below zero',
                                          {'m0_unit': -1e13, 'f_unit': -1e10}, ()),
                                         ('a C-PML of 0 m at 0 Hz', {'pml_m': 0.0, 'pml_f0': 0.0}, ()),
                                         ('a source at depth 0 km', {},
                                          [dict(position(), depth_km=0.0)]))):
        built(lambda i=i, kw=kw, pos=pos: deck(f'v_ok{i}', settings=dc.replace(SET, **kw),
                                               positions=pos), f'[control] {what}')
    ## text the bridge writes as given or converts itself builds the base
    ## deck, as it always did: the zone, pml_f0, and the latitude and
    ## longitude of a station and of a source position
    texts = (("the zone '5'", {'frame': dc.replace(FRAME, zone='5')}),
             ("pml_f0 '0.5'", {'settings': dc.replace(SET, pml_f0='0.5')}),
             ('a station and a source position at coordinates given as text',
              {'stations': [dict(s, lat=str(s['lat']), lon=str(s['lon'])) for s in stations_near()],
               'positions': [dict(position(), lat='19.4', lon='-155.28')]}))
    for i, (what, kw) in enumerate(texts):
        built(lambda i=i, kw=kw: deck(f'v_text{i}', **kw), f'[control] {what}')
        check(files_of(tmp / f'v_text{i}') == files_of(tmp / 'v_base'),
              f'[control] {what} built another deck')
    ## a value only the runs read is not refused: the deck is built with
    ## the base deck's files (the stand-in CMTSOLUTION carries m0_unit)
    ## and a warning naming the value, and write_source refuses the runs
    ## that read it and writes the others
    runs_of = (('f_unit',    (nan, -inf, 0.0, None, '1e10'), 'Fz',  'Mrr', set()),
               ('force_stf', (nan, 2.5, None, '2'),          'Fz',  'Mrr', set()),
               ('m0_unit',   (0.0,),                         'Mrr', 'Fz',  {'DATA/CMTSOLUTION'}))
    for key, vals, src, other, moved in runs_of:
        kind = 'force' if src in sf.FORCES else 'moment'
        for v in vals:
            k   += 1
            d    = tmp / f'v{k}'
            what = f'Settings.{key} = {v!r}'
            man  = built(lambda d=d, key=key, v=v: deck(d.name, settings=dc.replace(SET, **{key: v})),
                         f'{what}: refused, though only the {kind} runs read it')
            if man is None:
                continue
            a, b = files_of(d), files_of(tmp / 'v_base')
            check({p for p in set(a) | set(b) if a.get(p) != b.get(p)} == moved,
                  f'{what}: another deck')
            check(any(w.startswith(f'{what}: ') and w.endswith(f'write_source refuses the {kind} runs')
                      for w in man['checks']['warnings']),
                  f'{what}: no warning in {man["checks"]["warnings"]}')
            refused(lambda d=d, src=src: sf.write_source(d, position(), src),
                    f'{what}: write_source of {src}', [f'{what}: '], d / 'runs' / f'p1_{src}')
            run = built(lambda d=d, other=other: sf.write_source(d, position(), other),
                        f'[control] {what}: write_source of {other}')
            check(run is not None and (run / 'DATA' / 'Par_file').exists(),
                  f'[control] {what}: no {other} run')
    ## write_source: a position that is not finite, and a value of
    ## deck.json that its run reads (a deck.json of before #191, or one
    ## edited by hand, can hold one), refused naming it with no run
    ## written; a value the run does not read is not tested, and the
    ## other kind of run is written. each case has a position of its
    ## own, so each run folder is new
    d = tmp / 'v_src'
    deck('v_src')
    for key, v, needle in (('depth_km', nan, 'at depth_km = nan: '),
                           ('lat', inf, 'at lat = inf, lon = -155.28: '),
                           ('depth_km', '1.0', "at depth_km = '1.0': ")):
        k += 1
        q  = dict(position(), name=f'r{k}', **{key: v})
        refused(lambda q=q: sf.write_source(d, q, 'Mrr'), f'write_source at {key} = {v!r}',
                [f'source position r{k} ' + needle], d / 'runs' / f'r{k}_Mrr')
    run = built(lambda: sf.write_source(d, dict(position(), name='t', lat='19.4', lon='-155.28'),
                                        'Mrr'), '[control] write_source at text coordinates')
    ref = sf.write_source(d, dict(position(), name='n'), 'Mrr')
    check(run is not None and (run / 'DATA' / 'CMTSOLUTION').read_bytes()
          == (ref / 'DATA' / 'CMTSOLUTION').read_bytes(),
          '[control] a position at text coordinates wrote another CMTSOLUTION')
    good = json.loads((d / 'deck.json').read_text())

    def edit(**parts):
        '''the deck.json of d, with the values of parts by part.'''
        man = json.loads(json.dumps(good))
        for part, vals in parts.items():
            man[part].update(vals)
        (d / 'deck.json').write_text(json.dumps(man))
    ## read by both kinds of run: the frame and the half duration
    for part, key, v in (('frame', 'zone', 61), ('frame', 'zone', '5.0'), ('frame', 'e0', nan),
                         ('frame', 'n0', inf), ('settings', 'hdur', -0.1),
                         ('settings', 'hdur', nan)):
        edit(**{part: {key: v}})
        what = f'{part.title()}.{key} = {v!r}'
        for src in ('Mrr', 'Fz'):
            k += 1
            refused(lambda k=k, src=src: sf.write_source(d, dict(position(), name=f'r{k}'), src),
                    f'write_source of {src}, {what}', [f'{what}: '], d / 'runs' / f'r{k}_{src}')
    ## read by one kind of run only: that run is refused, the other written
    for key, v, src, other in (('m0_unit', 0.0, 'Mrr', 'Fz'), ('m0_unit', nan, 'Mrr', 'Fz'),
                               ('m0_unit', 1e302, 'Mrr', 'Fz'),
                               ('f_unit', nan, 'Fz', 'Mrr'), ('f_unit', 0.0, 'Fz', 'Mrr'),
                               ('force_stf', 2.5, 'Fz', 'Mrr'), ('force_stf', None, 'Fz', 'Mrr')):
        k   += 1
        what = f'Settings.{key} = {v!r}'
        edit(settings={key: v})
        refused(lambda k=k, src=src: sf.write_source(d, dict(position(), name=f'r{k}'), src),
                f'write_source of {src}, {what}', [f'{what}: '], d / 'runs' / f'r{k}_{src}')
        run = built(lambda k=k, other=other: sf.write_source(d, dict(position(), name=f'c{k}'),
                                                             other),
                    f'[control] write_source of {other}, {what}')
        check(run is not None and run.name == f'c{k}_{other}', f'[control] {what}: no {other} run')
    ## five at once: every reason in one error, and no run
    k += 1
    edit(frame={'e0': nan}, settings={'hdur': -0.1, 'f_unit': 0.0, 'force_stf': 2.5})
    refused(lambda: sf.write_source(d, dict(position(), name=f'r{k}', depth_km=nan), 'Fz'),
            'write_source of Fz with five values that cannot work',
            ['Frame.e0 = nan: ', 'Settings.hdur = -0.1: ', 'Settings.f_unit = 0.0: ',
             'Settings.force_stf = 2.5: ', f'source position r{k} at depth_km = nan: '],
            d / 'runs' / f'r{k}_Fz', count=5)
    edit()
    ## write_source refuses a position the Placement rule refuses, as
    ## write_deck does (issue #220), before it writes the run: outside the
    ## block, in its absorbing layer at a side or at the bottom, and above
    ## the surface, for the moment and the force runs alike
    side   = 'lies outside the block or inside its absorbing layer'
    places = (('north', {'lat': 19.60, 'lon': -155.27}, side),
              ('edge',  {'lat': 19.4, 'lon': -155.31}, side),
              ('above', {'depth_km': -0.5},
               'at depth -0.5 km is above the surface or within the bottom absorbing layer'),
              ('deep',  {'depth_km': 3.5},
               'at depth 3.5 km is above the surface or within the bottom absorbing layer'))
    for name, kw, say in places:
        for src in ('Mrr', 'Fz'):
            refused(lambda name=name, kw=kw, src=src: sf.write_source(d, dict(position(), name=name, **kw), src),
                    f'write_source of {src} at {name}', [f'source position {name} {say}'],
                    d / 'runs' / f'{name}_{src}')
    ## the controls: write_deck refuses the same positions, and a source at
    ## the surface and one just above the bottom absorbing layer are written
    refused(lambda: deck('v_place', positions=[dict(position(), name=n, **kw) for n, kw, _ in places]),
            '[control] write_deck given the same positions',
            [f'source position {n} {say}' for n, _, say in places], tmp / 'v_place', count=len(places))
    for name, z in (('surface', 0.0), ('low', 2.999)):
        run = built(lambda name=name, z=z: sf.write_source(d, dict(position(), name=name, depth_km=z), 'Mrr'),
                    f'[control] write_source at depth {z} km')
        check(run is not None and (run / 'DATA' / 'CMTSOLUTION').exists(),
              f'[control] write_source at depth {z} km: no run')
    ## a bound that reads a refused value of deck.json is left out and the
    ## other is made: a position far north is still refused along y when
    ## e0 is refused, and is not when n0 is, which y reads
    for key, more in (('e0', [side]), ('n0', [])):
        k += 1
        edit(frame={key: nan})
        refused(lambda k=k: sf.write_source(d, dict(position(), name=f'r{k}', lat=19.60, lon=-155.27), 'Mrr'),
                f'write_source far north, Frame.{key} = nan',
                [f'Frame.{key} = nan: '] + [f'source position r{k} {m}' for m in more],
                d / 'runs' / f'r{k}_Mrr', count=1 + len(more))
    ## a value of deck.json the placement reads and that cannot work is
    ## named, as write_deck names it, and each bound that does not read
    ## it is made: a position far north and 9 km deep is refused by its
    ## depth when ly is refused, by its y when z_bottom is, by both when
    ## x0 or the kind of absorbing layer is, and by the value alone when
    ## pml_m is, which every bound reads
    deep9 = 'at depth 9.0 km is above the surface or within the bottom absorbing layer'
    for part, key, v, needle, more in (('mesh', 'ly', nan, 'Mesh.ly = nan: ', [deep9]),
                                       ('mesh', 'z_bottom', nan, 'Mesh.z_bottom = nan: ', [side]),
                                       ('mesh', 'x0', nan, 'Mesh.x0 = nan: ', [side, deep9]),
                                       ('settings', 'pml_m', nan, 'Settings.pml_m = nan: ', []),
                                       ('settings', 'pml_m', -1.0, 'Settings.pml_m = -1.0: ', []),
                                       ('settings', 'absorbing', 'cpml', "absorbing='cpml': pml or stacey",
                                        [side, deep9])):
        k += 1
        edit(**{part: {key: v}})
        refused(lambda k=k: sf.write_source(d, dict(position(), name=f'r{k}', lat=19.60, lon=-155.27,
                                                    depth_km=9.0), 'Mrr'),
                f'write_source far north 9 km deep, {part}.{key} = {v!r}',
                [needle] + [f'source position r{k} {m}' for m in more], d / 'runs' / f'r{k}_Mrr',
                count=1 + len(more))
    ## the lowest topography deck.json records (a deck of before issue
    ## #220 records a NaN elevation there): named, and the depth left out
    man = json.loads(json.dumps(good))
    man['checks']['layers'][-1]['z_top_m'][0] = nan
    (d / 'deck.json').write_text(json.dumps(man))
    k += 1
    refused(lambda: sf.write_source(d, dict(position(), name=f'r{k}', lat=19.60, lon=-155.27, depth_km=9.0),
                                    'Mrr'),
            'write_source far north 9 km deep, the lowest topography recorded as nan',
            ['deck.json records the lowest topography (z_top_m of the top layer in its checks) as nan: ',
             f'source position r{k} {side}'], d / 'runs' / f'r{k}_Mrr', count=2)
    ## the control: under Stacey pml_m is not read, so a NaN one leaves a
    ## position inside the block written
    edit(settings={'absorbing': 'stacey', 'pml_m': nan})
    run = built(lambda: sf.write_source(d, dict(position(), name='stacey'), 'Mrr'),
                '[control] write_source under Stacey, pml_m = nan')
    check(run is not None and (run / 'DATA' / 'CMTSOLUTION').exists(),
          '[control] write_source under Stacey, pml_m = nan: no run')
    edit()
    ## a deck.json whose checks record no topography (one written by hand)
    ## leaves the depth out, and the rest is checked
    man = json.loads(json.dumps(good))
    del man['checks']
    (d / 'deck.json').write_text(json.dumps(man))
    k += 1
    refused(lambda: sf.write_source(d, dict(position(), name=f'r{k}', lat=19.60, lon=-155.27), 'Mrr'),
            'write_source far north, no checks in deck.json', [f'source position r{k} {side}'],
            d / 'runs' / f'r{k}_Mrr')
    run = built(lambda: sf.write_source(d, dict(position(), name='nochecks'), 'Mrr'),
                '[control] write_source with no checks in deck.json')
    check(run is not None and (run / 'DATA' / 'CMTSOLUTION').exists(),
          '[control] write_source with no checks in deck.json: no run')
    edit()


def test_steps(tmp):
    '''
    a step count above 2^31 - 1, the largest four-byte signed integer,
    builds with a warning naming NSTEP, NTSTEP_BETWEEN_OUTPUT_SEISMOS,
    t_rec and dt, and both Par_files carry it; one at 2^31 - 1 and the
    suite's 400 steps warn of nothing (issue #329, ruled 2026-12-03
    23:16 MST).
    '''
    import dataclasses as dc
    tpl = HERE / 'data' / 'templates'
    i4  = 2 ** 31 - 1

    def deck(name, settings):
        m = small_model()
        return sf.write_deck(tmp / name, m['vp'], m['vs'], m['rho'], small_top(), MESH, FRAME, settings,
                             stations_near(), tpl / 'Par_file', tpl / 'Mesh_Par_file', positions=[position()])

    def steps(name):
        '''NSTEP and NTSTEP_BETWEEN_OUTPUT_SEISMOS of both Par_files.'''
        out = []
        for fn in ('Par_file', 'Par_file.force'):
            pf = (tmp / name / 'DATA' / fn).read_text().splitlines()
            out += [l.split('=')[1].split()[0] for l in pf
                    if l.split('=')[0].strip() in ('NSTEP', 'NTSTEP_BETWEEN_OUTPUT_SEISMOS')]
        return out

    def said(man):
        return [w for w in man['checks']['warnings'] if 'NSTEP' in w]
    for name, what, s, n, warns in (('st_base', '[control] the suite\'s deck, 400 steps', SET, 400, False),
                                    ('st_edge', '[control] t_rec = 2147483.647 s at dt = 0.001 s, 2^31 - 1 steps',
                                     dc.replace(SET, t_rec=2147483.647, dt=0.001), i4, False),
                                    ('st_over', 't_rec = 2147483.648 s at dt = 0.001 s, 2^31 steps',
                                     dc.replace(SET, t_rec=2147483.648, dt=0.001), i4 + 1, True),
                                    ('st_big', 't_rec = 2 s at dt = 1e-10 s',
                                     dc.replace(SET, dt=1e-10), 20000000000, True),
                                    ('st_huge', 't_rec = 1e290 s at dt = 1e-10 s',
                                     dc.replace(SET, t_rec=1e290, dt=1e-10), int(round(1e290 / 1e-10)), True)):
        try:
            man = deck(name, s)
        except Exception as exc:
            check(False, f'{what}: {type(exc).__name__}: {exc}')
            continue
        check(steps(name) == [str(n)] * 4, f'{what}: the Par_files hold {steps(name)}, not {n}')
        w = said(man)
        if not warns:
            check(not w, f'{what}: a warning of its steps {w}')
            continue
        check(len(w) == 1 and all(k in w[0] for k in (f'NSTEP = {n}', 'NTSTEP_BETWEEN_OUTPUT_SEISMOS',
                                                      f't_rec = {s.t_rec!r} s', f'dt = {s.dt!r} s',
                                                      f'2^31 - 1 = {i4}')),
              f'{what}: no warning naming NSTEP, t_rec and dt in {man["checks"]["warnings"]}')
        check(json.loads((tmp / name / 'deck.json').read_text())['checks']['warnings'] == man['checks']['warnings'],
              f'{what}: deck.json does not record the warning')


def test_json(tmp):
    '''
    deck.json is RFC 8259 json: a float that is not finite in a deck
    that builds (an infinite limit, pml_m and pml_f0 under Stacey, an
    f_unit that only warns, a t_min_s of the checks) is written as the
    text NaN, Infinity or -Infinity, which the bridge reads back as the
    float, and a deck without one is written as before (issue #328).
    '''
    import dataclasses as dc
    tpl = HERE / 'data' / 'templates'
    nan = float('nan')
    inf = float('inf')

    def deck(name, settings):
        m = small_model()
        return sf.write_deck(tmp / name, m['vp'], m['vs'], m['rho'], small_top(), MESH, FRAME, settings,
                             stations_near(), tpl / 'Par_file', tpl / 'Mesh_Par_file', positions=[position()])

    def strict(path):
        '''deck.json read as RFC 8259 json, None when it holds a bare NaN or Infinity.'''
        def no(word):
            raise ValueError(word)
        try:
            return json.loads(Path(path).read_text(), parse_constant=no)
        except ValueError:
            return None

    def same(a, b):
        return a == b or (isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b))
    ## the control: a deck with no such value is written as json.dumps
    ## wrote it before
    man = deck('js_base', SET)
    check((tmp / 'js_base' / 'deck.json').read_text() == json.dumps(man, indent=1, default=float) + '\n',
          '[control] the base deck.json is not written as before')
    cases = (('cfl_refuse = inf', {'cfl_refuse': inf}, [('settings', 'cfl_refuse', 'Infinity')]),
             ('cfl_refuse = numpy float32 inf', {'cfl_refuse': np.float32(inf)},
              [('settings', 'cfl_refuse', 'Infinity')]),
             ('ppw_warn = -inf', {'ppw_warn': -inf},
              [('settings', 'ppw_warn', '-Infinity'), ('layer', 't_min_s', '-Infinity')]),
             ("absorbing = 'stacey', pml_m = pml_f0 = nan", {'absorbing': 'stacey', 'pml_m': nan, 'pml_f0': nan},
              [('settings', 'pml_m', 'NaN'), ('settings', 'pml_f0', 'NaN')]),
             ('f_unit = nan', {'f_unit': nan}, [('settings', 'f_unit', 'NaN')]))
    for i, (what, kw, keys) in enumerate(cases):
        d = tmp / f'js{i}'
        try:
            deck(d.name, dc.replace(SET, **kw))
        except Exception as exc:
            check(False, f'{what}: {type(exc).__name__}: {exc}')
            continue
        js = strict(d / 'deck.json')
        check(js is not None, f'{what}: deck.json is not RFC 8259 json')
        if js is None:
            continue
        settings, _, _, man = sf._settings_of(d)
        for part, key, text in keys:
            got  = [r[key] for r in js['checks']['layers']] if part == 'layer' else [js[part][key]]
            back = ([r[key] for r in man['checks']['layers']] if part == 'layer'
                    else [getattr(settings, key)])
            check(got and all(g == text for g in got), f'{what}: deck.json records {key} as {got}, not {text!r}')
            check(all(same(b, float(text)) for b in back), f'{what}: {key} reads back as {back}')
        run = None
        try:
            run = sf.write_source(d, position(), 'Mrr')
        except Exception as exc:
            check(False, f'{what}: write_source: {type(exc).__name__}: {exc}')
        check(run is not None and (run / 'DATA' / 'CMTSOLUTION').read_bytes()
              == (sf.write_source(tmp / 'js_base', position(), 'Mrr') / 'DATA' / 'CMTSOLUTION').read_bytes(),
              f'{what}: the Mrr run differs from the base deck\'s')
    ## the reader takes the text, and a bare NaN of a deck.json written
    ## before, where a number is expected; text stays text
    d   = tmp / 'js_base'
    man = json.loads((d / 'deck.json').read_text())
    man['settings'].update(f_unit='NaN', cfl_refuse='Infinity', network='NaN')
    man['frame']['e0'] = nan
    (d / 'deck.json').write_text(json.dumps(man))
    settings, _, frame, _ = sf._settings_of(d)
    check(same(settings.f_unit, nan) and settings.cfl_refuse == inf and settings.network == 'NaN'
          and same(frame.e0, nan), f'deck.json read back as {settings}, {frame}')
    refuses(lambda: sf.write_source(d, position(), 'Fz'), 'a force run of a deck.json whose f_unit is "NaN"',
            'Settings.f_unit = nan: ', sf.Specfem3dError)


def test_grids(tmp):
    '''
    vp, vs and rho not on one grid, by an axis or by the shape of an
    array, are refused by check_deck in a sentence naming the three
    grids, with every other reason, before any file or folder, and
    never in numpy's ValueError; the ratio vp/vs and the checks per
    layer, which read vs at vp's nodes, are left out (issue #330).
    '''
    import dataclasses as dc
    tpl  = HERE / 'data' / 'templates'
    E    = sf.Specfem3dError
    nan  = float('nan')
    xy   = small_model()['vp'][1][:2]
    grid = 'vp, vs and rho are on different grids: '
    fast = dc.replace(SET, dt=0.025, dt_sample=0.025)
    cfl  = 'layer 2 (-1000 to 400 m): Courant number 1.042 above 0.6; lower dt'

    def model(name=None, arr=None, z=None, vs=1000.0):
        '''the suite's small model, vs of vs m/s, and name on the array arr and the z axis z.'''
        m = small_model(vs=vs)
        if name:
            a, ax = m[name]
            m[name] = (a if arr is None else arr, xy + [z] if z else ax)
        return m

    def deck(name, m, settings=SET):
        return sf.write_deck(tmp / name, m['vp'], m['vs'], m['rho'], small_top(), MESH, FRAME, settings,
                             stations_near(), tpl / 'Par_file', tpl / 'Mesh_Par_file', positions=[position()])
    z15   = (-4000.0, 400.0, 15)
    z410  = (-4000.0, 410.0, 14)
    cases = (('vs on a z spacing of 410 m', model('vs', z=z410), SET, [grid], 1),
             ('vs on 15 z nodes', model('vs', np.full((15, 9, 9), 1000.0), z15), SET, [grid], 1),
             ('rho on 15 z nodes', model('rho', np.full((15, 9, 9), 2000.0), z15), SET, [grid], 1),
             ('vs an array of 15 z nodes on the axes of 14', model('vs', np.full((15, 9, 9), 1000.0)), SET,
              [grid, '(-4000.0, 400.0, 14)] in an array of shape (15, 9, 9)'], 1),
             ('vs on a z spacing of 410 m beside dt = nan', model('vs', z=z410), dc.replace(SET, dt=nan),
              [grid, 'Settings.dt = nan: '], 2),
             ('vs of 1700 m/s on a z spacing of 410 m, vp/vs 1.06', model('vs', z=z410, vs=1700.0), SET, [grid], 1),
             ('vs on a z spacing of 410 m, a Courant number too high', model('vs', z=z410), fast, [grid], 1),
             ('[control] vs of 1700 m/s on one grid', model(vs=1700.0), SET, ['vp/vs falls to 1.059'], 1),
             ('[control] one grid, a Courant number too high', model(), fast, [cfl], 1))
    for i, (what, m, s, needles, count) in enumerate(cases):
        out = tmp / f'gr{i}'
        try:
            deck(out.name, m, s)
            check(False, f'{what}: no refusal')
        except E as exc:
            why = str(exc).splitlines()[1:]
            check(all(n in str(exc) for n in needles) and len(why) == count,
                  f'{what}: {str(exc)!r} lacks {needles}, or has not {count} reason(s)')
        except Exception as exc:
            check(False, f'{what}: {type(exc).__name__}: {exc}')
        check(not out.exists(), f'{what}: a refused deck made {out}')
    ## check_deck alone refuses them, and write_tomography keeps its own
    ## refusal
    m = model('vs', z=z410)
    refuses(lambda: sf.check_deck(MESH, FRAME, SET, m, small_top(), stations_near(), [position()]),
            'check_deck of vs on a z spacing of 410 m', grid, E)
    refuses(lambda: sf.write_tomography(tmp / 'gr.xyz', m['vp'], m['vs'], m['rho']),
            'write_tomography of vs on a z spacing of 410 m', 'on different grids', E)


def test_numbers(tmp):
    '''a number the decimals of its file cannot hold is written in full.'''
    import dataclasses as dc
    tpl = HERE / 'data' / 'templates'
    m   = small_model()
    top = small_top()

    def deck(name, mesh=MESH, settings=SET, model=m, top=top, frame=FRAME):
        d = tmp / name
        sf.write_deck(d, model['vp'], model['vs'], model['rho'], top, mesh, frame, settings,
                      stations_near(), tpl / 'Par_file', tpl / 'Mesh_Par_file')
        return d

    def val(path, k, sep='='):
        return [l.split(sep)[1].split()[0] for l in Path(path).read_text().splitlines()
                if l.split(sep)[0].strip() == k]

    ## the time step (issue #141): a step six decimals cannot hold is in
    ## both Par_files as given, in fixed point
    for dt, text in ((3.125e-4, '0.0003125'), (4e-7, '0.0000004')):
        ## the control: six decimals do not hold this step
        check(float('%.6f' % dt) != dt, f'[control] six decimals hold dt={dt}')
        d = deck(f'num_dt_{text}', settings=dc.replace(SET, dt=dt, dt_sample=10 * dt, t_rec=250 * dt))
        for fn in ('Par_file', 'Par_file.force'):
            check(val(d / 'DATA' / fn, 'DT') == [text] and float(text) == dt,
                  f'{fn} DT of dt={dt}: {val(d / "DATA" / fn, "DT")}')
    ## the numbers of a source: half duration, depth, moment and force
    st  = dc.replace(SET, hdur=2.5e-5, m0_unit=1.2345678e13, f_unit=1.23456e10)
    d   = deck('num_src', settings=st)
    pos = dict(position(), depth_km=1.23456)
    cmt = sf.write_source(d, pos, 'Mrt') / 'DATA/CMTSOLUTION'
    frc = sf.write_source(d, pos, 'Fz') / 'DATA/FORCESOLUTION'
    check(float(val(cmt, 'half duration', ':')[0]) == 2.5e-5
          and float(val(frc, 'hdurorf0', ':')[0]) == 2.5e-5, 'half duration of 2.5e-5 s')
    check(float(val(cmt, 'depth', ':')[0]) == 1.23456 and float(val(frc, 'depth', ':')[0]) == 1.23456
          and cmt.read_text().splitlines()[0].split()[9] == '1.23456', 'depth of 1.23456 km')
    check(float(val(cmt, 'Mrt', ':')[0]) == 1.2345678e13 * 1e7 and val(cmt, 'Mrr', ':') == ['0.000000e+00'],
          f'moment of 1.2345678e13 N m: {val(cmt, "Mrt", ":")}')
    check(float(val(frc, 'factor force source', ':')[0]) == 1.23456e10,
          f'force of 1.23456e10 N: {val(frc, "factor force source", ":")}')
    ## the control: a number its decimals hold keeps the text it always had
    check(sf._num(0.005, 6) == '0.005000' and sf._num(0.1, 4) == '0.1000'
          and sf._num(1e20, 6, 'e') == '1.000000e+20' and sf._num(1e10, 3, 'e') == '1.000e+10'
          and sf._num(-4000.0) == '-4000.0' and sf._num(8000) == '8000.0',
          '[control] a number its decimals hold changed its text')
    ## the grids (issue #142): a model at 1000.125 m in y and 400.25 m in
    ## z, a topography at 1000.25 m, a block corner, a width and an inner
    ## interface off the 0.1 m
    check(float('%.1f' % 400.25) != 400.25 and float('%.1f' % 1000.125) != 1000.125,
          '[control] one decimal holds the spacings of this model')
    axes = [(-4000.0, 1000.0, 9), (-4000.0, 1000.125, 9), (-4000.0, 400.25, 14)]
    mg   = {k: (np.full((14, 9, 9), v), axes) for k, v in (('vp', 1800.0), ('vs', 1000.0), ('rho', 2000.0))}
    tg   = (np.add.outer(np.arange(9) * 25.0, np.arange(9) * 25.0),
            [(-4000.0, 1000.25, 9), (-4000.0, 1000.25, 9)])
    d    = deck('num_grid', mesh=dc.replace(MESH, x0=-3999.75, lx=7999.5, interfaces=[-1000.25]),
                model=mg, top=tg)
    rows = (d / 'DATA/tomo_files/tomography_model.xyz').read_text().splitlines()
    check(rows[0].split() == ['-4000.0', '-4000.000', '-4000.00', '4000.0', '4001.000', '1203.25'],
          f'tomography origin and end {rows[0]}')
    check(rows[1].split() == ['1000.0', '1000.125', '400.25'], f'tomography spacing {rows[1]}')
    o, sp, n = ([float(v) for v in rows[i].split()] for i in range(3))
    check(all((o[3 + i] - o[i]) / sp[i] + 1 == n[i] for i in range(3)),
          f'the tomography header contradicts its counts: {rows[:3]}')
    ## every node line reads back as its node; an axis one decimal holds
    ## keeps it, the others take what they need
    gx, gy, gz = (a[0] + a[1] * np.arange(a[2]) for a in axes)
    want = np.array([(x, y, z) for z in gz for y in gy for x in gx])
    xyz  = np.loadtxt(rows[4:])
    check(np.array_equal(xyz[:, :3], want), 'a node line does not read back as its node')
    check(rows[4 + (3 * 9 + 2) * 9 + 5].split() == ['1000.0', '-1999.750', '-2799.25', '1800.0', '1000.0', '2000.0'],
          f'a node line {rows[4 + (3 * 9 + 2) * 9 + 5]}')
    itf  = [l.strip() for l in (d / 'DATA/meshfem3D_files/interfaces.dat').read_text().splitlines()
            if l.strip().startswith('.true.')]
    check(itf == ['.true. 2 2 -3999.75 -4000.0 7999.5 8000.0', '.true. 9 9 -4000.0 -4000.0 1000.25 1000.25'],
          f'interfaces.dat grid lines {itf}')
    check((d / 'DATA/meshfem3D_files/interface_1.dat').read_text().split() == ['-1000.25'] * 4,
          'the inner interface at -1000.25 m')
    ## the block (issue #143): a bottom at -4050 m, a corner and a width
    ## off the 0.1 m, an absorbing layer of 1000.25 m
    check(float('%.1f' % 4.05) != 4.05, '[control] one decimal holds a depth of 4.05 km')
    axes = [(-4000.0, 1000.0, 9), (-4000.0, 1000.0, 9), (-4400.0, 400.0, 15)]
    mb   = {k: (np.full((15, 9, 9), v), axes) for k, v in (('vp', 1800.0), ('vs', 1000.0), ('rho', 2000.0))}
    d    = deck('num_block', mesh=dc.replace(MESH, x0=-3999.75, lx=7999.5, z_bottom=-4050.0),
                settings=dc.replace(SET, pml_m=1000.25), model=mb)
    mp   = d / 'DATA/meshfem3D_files/Mesh_Par_file'
    for k, v in (('DEPTH_BLOCK_KM', '4.05d0'), ('LONGITUDE_MIN', '-3999.75d0'),
                 ('LONGITUDE_MAX', '3999.75d0'), ('LATITUDE_MIN', '-4000.0d0'),
                 ('LATITUDE_MAX', '4000.0d0'), ('THICKNESS_OF_X_PML', '1000.25d0'),
                 ('THICKNESS_OF_Y_PML', '1000.25d0'), ('THICKNESS_OF_Z_PML', '1000.25d0')):
        check(val(mp, k) == [v], f'Mesh_Par_file {k}: {val(mp, k)}')
    ## a number the bridge computes from given ones carries the rounding
    ## of that arithmetic, and is held to that rounding and no closer
    ## (issues #142, #143). a node is o + d i: on grids at decimal origins
    ## and spacings the file is the one a single decimal always gave, to
    ## the byte, the expected text built here from the formats of before
    six = '%.1f %.1f %.1f %.1f %.1f %.1f'
    for name, axes in (('a', [(-4000.3, 50.0, 60), (0.0, 0.1, 12), (-100.0, 25.0, 3)]),
                       ('b', [(2150123.7, 33.3, 40), (0.1, 0.2, 50), (-4000.0, 400.0, 2)])):
        gx, gy, gz = (a[0] + a[1] * np.arange(a[2]) for a in axes)
        ## the control: nodes of both x and y are off the double of their decimal
        check(all(any(float('%.1f' % v) != v for v in g) for g in (gx, gy)),
              f'[control] grid {name}: every node is the double of its one decimal')
        cube = 1500.0 + 0.25 * np.arange(gz.size * gy.size * gx.size).reshape(gz.size, gy.size, gx.size)
        vp, vs, rho = 1.8 * cube, cube, cube + 500.0
        sf.write_tomography(tmp / f'num_dec_{name}.xyz', (vp, axes), (vs, axes), (rho, axes))
        old  = [six % (gx[0], gy[0], gz[0], gx[-1], gy[-1], gz[-1]),
                '%.1f %.1f %.1f' % (axes[0][1], axes[1][1], axes[2][1]),
                '%d %d %d' % (gx.size, gy.size, gz.size),
                six % (vp.min(), vp.max(), vs.min(), vs.max(), rho.min(), rho.max())]
        old += [six % (x, y, z, vp[k, j, i], vs[k, j, i], rho[k, j, i])
                for k, z in enumerate(gz) for j, y in enumerate(gy) for i, x in enumerate(gx)]
        check((tmp / f'num_dec_{name}.xyz').read_text() == '\n'.join(old) + '\n',
              f'grid {name}: not the tomography file one decimal gave')
    ## the far corners x0 + lx and y0 + ly, the depth -z_bottom / 1000 and
    ## a moment in dyne cm, each off the double of its decimal by rounding
    check(-3999.9 + 7999.7 != 3999.8 and 0.1 + 0.2 != 0.3 and 4000.2 / 1e3 != 4.0002
          and 9.5e21 * 1e7 != 9.5e28, '[control] these are the doubles of their decimals')
    mp   = tmp / 'num_mesh_par'
    mp.write_text(sf.mesh_par((tpl / 'Mesh_Par_file').read_text(),
                              dc.replace(MESH, x0=-3999.9, lx=7999.7, y0=0.1, ly=0.2, z_bottom=-4000.2),
                              SET, 5))
    for k, v in (('LONGITUDE_MIN', '-3999.9d0'), ('LONGITUDE_MAX', '3999.8d0'), ('LATITUDE_MIN', '0.1d0'),
                 ('LATITUDE_MAX', '0.3d0'), ('DEPTH_BLOCK_KM', '4.0002d0')):
        check(val(mp, k) == [v], f'Mesh_Par_file {k} of a computed number: {val(mp, k)}')
    sf.write_cmt(tmp / 'num_cmt', dc.replace(SET, m0_unit=9.5e21), 0.0, 0.0, 1.0, 'Mpp')
    check(val(tmp / 'num_cmt', 'Mpp', ':') == ['9.500000e+28'],
          f'moment of 9.5e21 N m: {val(tmp / "num_cmt", "Mpp", ":")}')
    ## the control: what rounding cannot explain still takes its decimals.
    ## a grid at 12.25 m writes 12.25 and nodes of two decimals
    axes = [(-4000.0, 1000.0, 2), (-4000.0, 1000.0, 2), (-4000.0, 12.25, 5)]
    one  = np.ones((5, 2, 2))
    sf.write_tomography(tmp / 'num_1225.xyz', (1800.0 * one, axes), (1000.0 * one, axes), (2000.0 * one, axes))
    rows = (tmp / 'num_1225.xyz').read_text().splitlines()
    check(rows[1].split() == ['1000.0', '1000.0', '12.25']
          and rows[4 + 4].split()[:3] == ['-4000.0', '-4000.0', '-3987.75'],
          f'[control] a grid at 12.25 m: {rows[1]}, {rows[4 + 4]}')
    ## the origin and the end of an axis carry the decimals of its nodes
    check(rows[0].split() == ['-4000.0', '-4000.0', '-4000.00', '-3000.0', '-3000.0', '-3951.00'],
          f'origin and end of a grid at 12.25 m: {rows[0]}')
    ## the topography (issue #192): an elevation two decimals do not hold
    ## as a four-byte float takes the fewest decimals that do, so relief
    ## finer than a centimeter is kept, on a block 1 m wide and on the
    ## suite's; one they hold keeps the text two decimals give
    def topo(name, tz, mesh=MESH, o=-4000.0, step=2000.0):
        dd = tmp / name
        dd.mkdir()
        sf.write_interfaces(dd, mesh, (tz, [(o, step, 5), (o, step, 5)]))
        return (dd / 'interface_top.dat').read_text()

    f4  = np.float32
    lab = dict(mesh=dc.replace(MESH, x0=-0.5, y0=-0.5, lx=1.0, ly=1.0, z_bottom=-0.5, interfaces=[-0.125]),
               o=-0.5, step=0.25)
    for name, tz, kw in (('top_lab', np.add.outer(np.arange(5) * 0.00625, np.arange(5) * 0.00625), lab),
                         ('top_mm', 100.0 + np.add.outer(np.arange(5) * 0.003, np.arange(5) * 0.004), {})):
        z = tz.ravel()
        check(any(f4(float('%.2f' % v)) != f4(v) for v in z), f'[control] two decimals hold {name}')
        txt = topo(name, tz, **kw).splitlines()
        check(np.array_equal(f4([float(t) for t in txt]), f4(z)),
              f'{name}: interface_top.dat is not the topography as four-byte floats: {txt}')
        check(all(t == '%.2f' % v for t, v in zip(txt, z) if f4(float('%.2f' % v)) == f4(v)),
              f'{name}: an elevation two decimals hold is not written with two: {txt}')
    ## the control: whole meters, and the four-byte floats of two decimals
    ## an RSF file holds, are written as two decimals give them
    t32 = np.round(np.random.default_rng(192).uniform(0.0, 400.0, (5, 5)), 2).astype(f4).astype(np.float64)
    for name, tz in (('top_m', small_top()[0]), ('top_f4', t32)):
        check(topo(name, tz) == ''.join('%.2f\n' % v for v in tz.ravel()),
              f'[control] {name}: not the text two decimals give')
    ## the integer keys (issue #220): a count or a zone given as a whole
    ## float is written as its integer, so the deck of nex_x = 16.0 is the
    ## deck of nex_x = 16, every file to the byte (deck.json records the
    ## inputs as given, and the time)
    def files_of(d):
        return {str(f.relative_to(d)): f.read_bytes() for f in sorted(Path(d).rglob('*'))
                if f.is_file() and f.name != 'deck.json'}
    di = deck('num_int', mesh=dc.replace(MESH, nproc_x=2, nproc_y=2))
    df = deck('num_float', mesh=dc.replace(MESH, nex_x=16.0, nex_y=np.float64(16.0), nproc_x=2.0,
                                           nproc_y=np.float64(2.0), doublings=[4.0]),
              frame=dc.replace(FRAME, zone=5.0))
    mp = di / 'DATA/meshfem3D_files/Mesh_Par_file'
    ## the control: the integers' deck holds the integers
    check([val(mp, k) for k in ('NEX_XI', 'NEX_ETA', 'NPROC_XI', 'NPROC_ETA', 'NZ_DOUBLING_1',
                                'UTM_PROJECTION_ZONE')] == [['16'], ['16'], ['2'], ['2'], ['4'], ['5']]
          and val(di / 'DATA/Par_file', 'NPROC') == ['4'] and val(di / 'DATA/Par_file.force', 'NPROC') == ['4'],
          f'[control] the integer keys of the integers\' deck: {mp.read_text()}')
    a, b = files_of(df), files_of(di)
    check(a == b, f'whole floats wrote another deck than the integers: '
                  f'{sorted(p for p in set(a) | set(b) if a.get(p) != b.get(p))}')
    ## a zone given as bytes, which the checks read as its integer, is
    ## written as that integer, not as b'5'
    a = files_of(deck('num_bytes', mesh=dc.replace(MESH, nproc_x=2, nproc_y=2),
                      frame=dc.replace(FRAME, zone=b'5')))
    check(a == b, f"a zone of b'5' wrote another deck than the zone 5: "
                  f'{sorted(p for p in set(a) | set(b) if a.get(p) != b.get(p))}')


## ---------------------------------------------------------------- runs

FAKE_SOLVER = '''#!{py}
import pathlib, math
out = pathlib.Path('OUTPUT_FILES')
for l in pathlib.Path('DATA/STATIONS').read_text().splitlines():
    code, net = l.split()[:2]
    for c in 'XYZ':
        rows = ['%14.6f %16.8e' % (-0.2 + 0.025 * k, math.sin(k + 'XYZ'.index(c))) for k in range(6)]
        (out / ('%s.%s.CX%s.semd' % (net, code, c))).write_text('\\n'.join(rows) + '\\n')
(out / 'output_solver.txt').write_text('{solved}\\n')
'''


def fake_install(tmp, broken=False):
    b = tmp / 'bin'
    b.mkdir(exist_ok=True)
    (b / 'xmeshfem3D').write_text('#!/bin/sh\ntouch OUTPUT_FILES/values_from_mesher.h\n'
                                  'echo db > OUTPUT_FILES/DATABASES_MPI/proc000000.bin\n')
    (b / 'xgenerate_databases').write_text('#!/bin/sh\nexit %d\n' % (3 if broken else 0))
    (b / 'xspecfem3D').write_text(FAKE_SOLVER.format(py=sys.executable, solved=sf.SOLVED))
    for p in b.iterdir():
        p.chmod(0o755)
    return b


def test_install_and_run(tmp):
    E = sf.Specfem3dError
    ## the runner's environment without any SPECFEM setting: a stand-in
    ## runs this python, which may need LD_LIBRARY_PATH to load
    env = {k: v for k, v in os.environ.items() if not k.startswith('SPECFEM')}
    refuses(lambda: sf.Install.resolve(env=env), 'no SPECFEM_BIN', 'set SPECFEM_BIN', E)
    empty = tmp / 'empty'
    empty.mkdir()
    refuses(lambda: sf.Install.resolve(bin_dir=empty, env=env), 'no programs', 'xspecfem3D', E)
    b = fake_install(tmp)
    refuses(lambda: sf.Install.resolve(bin_dir=b, launcher='no_such_launcher -np 1', env=env),
            'launcher', 'neither an executable path nor on PATH', E)
    inst = sf.Install.resolve(env=dict(env, SPECFEM_BIN=str(b), SPECFEM_LAUNCH='env'))
    check(inst.command('xspecfem3D')[0] == 'env', 'SPECFEM_LAUNCH not taken')
    ## the whole plumbing through the stand-ins
    tpl = HERE / 'data' / 'templates'
    m   = small_model()
    d   = tmp / 'rundeck'
    sf.write_deck(d, m['vp'], m['vs'], m['rho'], small_top(), MESH, FRAME, SET,
                  stations_near(), tpl / 'Par_file', tpl / 'Mesh_Par_file')
    rec = sf.run_mesher(d, inst)
    check((d / 'OUTPUT_FILES/mesh_done.json').exists() and 'xmeshfem3D' in rec, 'mesher record')
    for s in sf.SOURCES:
        sf.run_solver(sf.write_source(d, position(), s), inst, pause=0.0)
    check(sf.run_solver(d / 'runs' / 'p1_Mrr', inst) == 0.0, 'a done run ran again')
    keys = sf.import_position(d / 'runs', position(), d / 'DATA/station_map.csv',
                              tmp / 'gf_fake.rsf', settings=SET)
    f = rsf.open(tmp / 'gf_fake.rsf')
    with f:
        check(f.rsf_shape == (6, 3, 9, 2), f'cube shape {f.rsf_shape}')
        z = np.asarray(f.array)[1, 0, 0]
        check(np.allclose(z, np.sin(np.arange(6) + 2) / 1e13), 'Z of the stand-in run')
        check(abs(f.axes[0].o + 0.2) < 1e-9 and abs(f.axes[0].d - 0.025) < 1e-9, 'time axis')
    check(keys['stations'] == 'XX.A01.,XX.B02.00', 'station order')
    broken = tmp / 'broken'
    broken.mkdir()
    bb = fake_install(broken, broken=True)
    d2 = tmp / 'rundeck2'
    sf.write_deck(d2, m['vp'], m['vs'], m['rho'], small_top(), MESH, FRAME, SET,
                  stations_near(), tpl / 'Par_file', tpl / 'Mesh_Par_file')
    refuses(lambda: sf.run_mesher(d2, sf.Install.resolve(bin_dir=bb, env=env)),
            'failing database step', 'xgenerate_databases failed (exit 3)', E)


## ---------------------------------------------------------------- import

def test_import_tiny(tmp):
    sys.path.insert(0, str(HERE / 'data'))
    import make_tiny_run as tiny
    runs = HERE / 'data' / 'tiny_run'
    pos  = {'name': 'p1', 'lat': 19.418, 'lon': -155.283, 'depth_km': 1.2}
    out  = tmp / 'gf_tiny.rsf'
    sf.import_position(runs, pos, runs / 'station_map.csv', out, network='GB',
                       m0_unit=1e13, f_unit=1e10)
    f = rsf.open(out)
    with f:
        gf, ax = np.asarray(f.array, dtype=np.float64), f.axes
        hdr = {k: str(v).strip('"') for k, v in f.header.items()}
    ## the cube spans both records: moments from -0.2 s, forces one
    ## sample later, nine samples in all
    check(gf.shape == (2, 9, 3, 9), f'shape {gf.shape}')
    check(abs(ax[0].o + 0.2) < 1e-12 and abs(ax[0].d - 0.05) < 1e-12, 'time axis of the tiny run')
    check(hdr['sources'] == ','.join(sf.SOURCES) and hdr['components'] == 'Z,R,T', 'axis names')
    check(hdr['source_k0'] == '0,0,0,0,0,0,1,1,1' and hdr['source_n'] == ','.join(['8'] * 9),
          f'source records {hdr["source_k0"]} {hdr["source_n"]}')
    check(np.array_equal(gf[:, :6, :, 8], gf[:, :6, :, 7]) and np.array_equal(gf[:, 6:, :, 0], gf[:, 6:, :, 1]),
          'outside its record a trace does not hold its edge sample')
    k = np.arange(8)
    worst = 0.0
    for i, (_, _, la, lo) in enumerate(tiny.STATS):
        ## the radial points from the source to the station: azimuth at
        ## the station toward the source, plus 180 deg
        az = geodesy.inverse(la, lo, pos['lat'], pos['lon'])[1]
        ur = (math.sin(math.radians(az + 180)), math.cos(math.radians(az + 180)))
        ut = (math.sin(math.radians(az + 270)), math.cos(math.radians(az + 270)))
        for j, s in enumerate(sf.SOURCES):
            e = tiny.sample(i, j, 'X', k)
            n = tiny.sample(i, j, 'Y', k)
            z = tiny.sample(i, j, 'Z', k)
            scale = 1e10 if s.startswith('F') else 1e13
            want = np.array([z, e * ur[0] + n * ur[1], e * ut[0] + n * ut[1]]) / scale
            k0   = 1 if s.startswith('F') else 0
            worst = max(worst, float(np.abs(gf[i, j, :, k0:k0 + 8] - want).max() / np.abs(want).max()))
    check(worst < 1e-6, f'tiny run: worst relative error {worst:.2e}')
    ## the header records the station map's positions as given (issue
    ## #192): six decimals where they hold them, as before, and the
    ## fewest that do otherwise, for stations surveyed to 1e-8 deg
    check(hdr['station_lat'] == '19.430000,19.405000' and hdr['station_lon'] == '-155.270000,-155.300000',
          f'[control] positions of four decimals: {hdr["station_lat"]} {hdr["station_lon"]}')
    check(float('%.6f' % 19.43000123) != 19.43000123, '[control] six decimals hold 19.43000123')
    fine = tmp / 'station_map_fine.csv'
    fine.write_text('code,id,lat,lon,x_km,y_km\nS0001,XX.A01.,19.43000123,-155.27000456,0,0\n'
                    'S0002,XX.B02.00,19.40500789,-155.30000321,0,0\n')
    sf.import_position(runs, pos, fine, tmp / 'gf_fine.rsf', network='GB', m0_unit=1e13, f_unit=1e10)
    f = rsf.open(tmp / 'gf_fine.rsf')
    with f:
        hf = {k: str(v).strip('"') for k, v in f.header.items()}
    check(hf['station_lat'] == '19.43000123,19.40500789' and hf['station_lon'] == '-155.27000456,-155.30000321',
          f'station positions surveyed to 1e-8 deg: {hf["station_lat"]} {hf["station_lon"]}')
    refuses(lambda: sf.import_position(runs, dict(pos, name='p2'), runs / 'station_map.csv',
                                       tmp / 'x.rsf', network='GB', m0_unit=1e13, f_unit=1e10),
            'missing runs', 'missing or not done', sf.Specfem3dError)
    refuses(lambda: sf.import_position(runs, pos, runs / 'station_map.csv', tmp / 'x.rsf',
                                       network='KI', m0_unit=1e13, f_unit=1e10),
            'wrong network', 'seismograms of', sf.Specfem3dError)
    refuses(lambda: sf.import_position(runs, pos, runs / 'station_map.csv', tmp / 'x.rsf'),
            'no units', 'unit moment', sf.Specfem3dError)
    return out


## ---------------------------------------------------------------- mtuq

FAKE_RUN = '''import argparse, json, os
ap = argparse.ArgumentParser(); ap.add_argument('--par'); ap.add_argument('--stage')
a = ap.parse_args(); p = json.load(open(a.par))
os.makedirs(p['out_dir'], exist_ok=True)
open(os.path.join(p['out_dir'], a.stage + '.txt'), 'w').write(os.environ['NUMBA_NUM_THREADS'] + ' ' + os.getcwd() + ' ' + os.environ.get('PYTHONPATH', 'none'))
'''
FAKE_REFINE = '''import argparse, json, os
import numpy as np
ap = argparse.ArgumentParser(); ap.add_argument('--par'); a = ap.parse_args(); p = json.load(open(a.par))
n = len(os.listdir(p['greens_dir']))
rng = np.random.default_rng(1); g = rng.uniform(-30, 30, 1000); d = rng.uniform(-90, 90, 1000)
lw = -0.5 * ((d - 35.0) / 5.0) ** 2
np.savez(os.path.join(p['out_dir'], 'refine_lune_%s.npz' % p['run_name']), gamma=g, delta=d, logw=lw)
json.dump({'best_depth_km': 1.0, 'delta_95': [28.1, 45.5], 'ess': 1000.0, 'fit_ok': False,
           'best_full': {'gamma': -11.8, 'delta': 35.5, 'mw': 3.43},
           'dbic_at_zbest': {'full': 0.0, 'crack_1.5': 9.4}, 'n_greens': n},
          open(os.path.join(p['out_dir'], 'refine_%s.json' % p['run_name']), 'w'))
'''


def test_mtuq(tmp, gf):
    ## the SAC layout, read back
    out = tmp / 'sac_gf'
    idx = mtuq.export_greens([gf], out)
    check(idx == {'p1': {'lat': 19.418, 'lon': -155.283, 'depth_km': 1.2, 'n_sta': 2}},
          f'index {idx}')
    f = rsf.open(gf)
    with f:
        cube = np.asarray(f.array)
    tr = sac.read(out / 'p1' / 'XX.B02.00.R.Mtp.sac')
    check(np.array_equal(tr.data, cube[1, 5, 1, :8]), 'SAC samples are not the cube\'s')
    check(abs(tr.header['b'] + 0.2) < 1e-6 and abs(tr.header['delta'] - 0.05) < 1e-7,
          'SAC time axis')
    tf = sac.read(out / 'p1' / 'XX.A01..T.Fs.sac')
    check(np.array_equal(tf.data, cube[0, 7, 2, 1:9]) and abs(tf.header['b'] + 0.15) < 1e-6,
          'a force is not cut back to its own record')
    check(tr.header['knetwk'] == 'XX' and tr.header['kstnm'] == 'B02' and tr.header['khole'] == '00',
          f'SAC names {tr.header}')
    ## evdp is the depth in km: 1.2, not 1200
    check(abs(tr.header['evdp'] - 1.2) < 1e-6 and abs(tf.header['evdp'] - 1.2) < 1e-6,
          f'SAC evdp {tr.header["evdp"]} is not the depth in km')
    check(len(list((out / 'p1').glob('*.sac'))) == 2 * 9 * 3, 'SAC count')
    ## a stand-in driver, its stages, its posterior
    home = tmp / 'driver'
    home.mkdir()
    (home / 'm1_run.py').write_text(FAKE_RUN)
    (home / 'm1_refine.py').write_text(FAKE_REFINE)
    E = mtuq.MtuqError
    refuses(lambda: mtuq.Driver.resolve(env={}), 'no driver', 'MTUQ_PYTHON', E)
    refuses(lambda: mtuq.Driver.resolve(python=sys.executable, home=tmp, env={}),
            'no scripts', 'm1_run.py', E)
    has_mtuq = subprocess.run([sys.executable, '-c', 'import mtuq'], capture_output=True).returncode == 0
    if not has_mtuq:
        refuses(lambda: mtuq.Driver.resolve(python=sys.executable, home=home, env=dict(os.environ)),
                'no mtuq', 'cannot import mtuq', E)
    drv = mtuq.Driver.resolve(python=sys.executable, home=home, probe=False,
                              env=dict(os.environ, PYTHONPATH=str(tmp)))
    tpl = tmp / 'template.json'
    tpl.write_text(json.dumps({'run_name': 'orig', 'out_dir': 'out/orig', 'scratch_dir': 'data/runs',
                               'greens_dir': '~/old', 'windows': {'body': {'band': [0.5, 0.8]}}}))
    od  = tmp / 'mt_out'
    par = drv.write_par(tpl, tmp / 'run.json', run_name='gb', greens_dir=str(out),
                        out_dir=str(od), scratch_dir=str(tmp / 'scratch'))
    check(par['windows'] == {'body': {'band': [0.5, 0.8]}} and par['run_name'] == 'gb',
          'run par lost the template or the overrides')
    for st in ('scan', 'post', 'refine'):
        drv.run(tmp / 'run.json', st, tmp / 'logs' / f'{st}.txt', threads=2, nice=0)
    check((od / 'scan.txt').read_text().split()[0] == '2', 'thread cap not passed')
    check(Path((od / 'scan.txt').read_text().split()[1]).resolve() == home.resolve(),
          'stage did not run in the driver folder')
    check((od / 'scan.txt').read_text().split()[2] == 'none',
          'the driver got gabbro\'s PYTHONPATH')
    keys = mtuq.import_posterior(od, 'gb', tmp / 'lune.rsf')
    f = rsf.open(tmp / 'lune.rsf')
    with f:
        h = np.asarray(f.array, dtype=np.float64)
        check(f.rsf_shape == (60, 180), f'lune shape {f.rsf_shape}')
    check(abs(h.sum() - 1.0) < 1e-5, f'posterior sums to {h.sum()}')
    dmode = -90.0 + 1.0 * (np.argmax(h.sum(axis=1)) + 0.5)
    check(abs(dmode - 35.0) < 6.0, f'delta mode {dmode}')
    check(keys['delta_lo'] == 28.1 and keys['dbic_crack_1p5'] == 9.4, f'keys {keys}')
    refuses(lambda: mtuq.import_posterior(od, 'none', tmp / 'x.rsf'), 'no outputs', 'is missing', E)
    ## refine output that breaks the driver contract is refused in the
    ## bridge's own words, naming the file (issue #148)
    def refine(name, res, g, dl, lw, **kw):
        (od / f'refine_{name}.json').write_text(json.dumps(res))
        np.savez(od / f'refine_lune_{name}.npz', gamma=np.array(g), delta=np.array(dl), logw=np.array(lw))
        return lambda: mtuq.import_posterior(od, name, tmp / f'lune_{name}.rsf', **kw)

    g3, d3, l3 = [0.0, 5.0, -5.0], [10.0, 20.0, 30.0], [0.0, -1.0, -2.0]
    d95 = {'delta_95': [-10, 10]}
    refuses(refine('nod95', {'best_depth_km': 2.0}, g3, d3, l3), 'no delta_95',
            'refine_nod95.json holds no delta_95', E)
    refuses(refine('one95', {'delta_95': 12.0}, g3, d3, l3), 'a delta_95 that is no pair',
            'refine_one95.json holds no delta_95', E)
    refuses(refine('short', d95, g3, d3[:2], l3), 'arrays of different lengths',
            'refine_lune_short.npz: gamma, delta and logw hold 3, 2 and 3 samples', E)
    refuses(refine('empty', d95, [], [], []), 'no samples', 'refine_lune_empty.npz holds no samples', E)
    ## the control: the same three samples with the contract kept are imported
    k3 = refine('three', d95, g3, d3, l3)()
    check(k3['nsamples'] == 3 and k3['delta_lo'] == -10 and k3['delta_hi'] == 10,
          f'[control] three samples within the contract {k3}')
    ## a sample that cannot be placed or weighted is dropped and counted,
    ## and the cells still sum to one (issue #145): each case drops its
    ## middle sample and leaves the two of the pair
    nan, inf = float('nan'), float('inf')

    def lune(name):
        f = rsf.open(tmp / f'lune_{name}.rsf')
        with f:
            return np.array(f.array, dtype=np.float64)

    check(keys.get('nsamples') == 1000 and keys.get('ndropped') == 0, f'the stand-in run drops none {keys}')
    check(k3.get('ndropped') == 0, f'[control] three samples on the lune drop none {k3}')
    refine('pair', d95, [0.0, -5.0], [10.0, 30.0], [0.0, -2.0])()
    for name, g, dl, lw in (('nanw', g3, d3, [0.0, nan, -2.0]), ('infw', g3, d3, [0.0, inf, -2.0]),
                            ('nang', [0.0, nan, -5.0], d3, l3), ('offg', [0.0, 45.0, -5.0], d3, l3),
                            ('nand', g3, [10.0, nan, 30.0], l3), ('offd', g3, [10.0, -95.0, 30.0], l3)):
        said = []
        k = refine(name, d95, g, dl, lw, log=said.append)()
        h = lune(name)
        check(abs(h.sum() - 1.0) < 1e-6, f'{name}: the cells sum to {h.sum()}')
        check(k.get('nsamples') == 2 and k.get('ndropped') == 1, f'{name}: kept and dropped {k}')
        check(np.array_equal(h, lune('pair')), f'{name}: not the histogram of the two samples kept')
        ## the count is said once, where notes go
        check(len(said) == 1 and '1 of 3 samples dropped' in said[0], f'{name}: said {said}')
    ## a weight of zero (a logw of -inf) is a sample: kept, and it adds nothing
    k = refine('zerow', d95, g3, d3, [0.0, -inf, -2.0])()
    check(k.get('nsamples') == 3 and k.get('ndropped') == 0 and np.array_equal(lune('zerow'), lune('pair')),
          f'a weight of zero {k}')
    ## the edge of the lune is on it
    k = refine('edge', d95, [30.0, -30.0, 0.0], [90.0, -90.0, 0.0], l3)()
    check(k.get('ndropped') == 0 and abs(lune('edge').sum() - 1.0) < 1e-6, f'the edge of the lune {k}')
    refuses(refine('allzero', d95, g3, d3, [-inf] * 3), 'every weight zero', 'weight above zero', E)
    refuses(refine('alloff', d95, [45.0, nan, -50.0], d3, l3), 'every sample dropped',
            'weight above zero', E)
    ## the control: nothing is said when nothing is dropped
    said = []
    refine('three', d95, g3, d3, l3, log=said.append)()
    refine('zerow', d95, g3, d3, [0.0, -inf, -2.0], log=said.append)()
    check(not said, f'[control] said of samples all kept: {said}')

    ## refine output that does not read as json, as an npz or as numbers
    ## is refused in one sentence naming the file and the array, not by
    ## a traceback of json's or numpy's (issue #192)
    def refused(fn, what, *needles):
        try:
            fn()
        except E as exc:
            check('\n' not in str(exc) and all(n in str(exc) for n in needles),
                  f'{what}: message {str(exc)!r} is not one sentence with {needles}')
        except Exception as exc:
            check(False, f'{what}: {type(exc).__name__}: {exc}')
        else:
            check(False, f'{what}: no refusal')

    for name, raw in (('cut', json.dumps(d95)[:-3].encode()), ('bin', bytes(range(256)))):
        fn = refine(name, d95, g3, d3, l3)
        (od / f'refine_{name}.json').write_bytes(raw)
        refused(fn, f'a refine json that is not json ({name})', f'refine_{name}.json does not read as json')
    refused(refine('txt', d95, ['a', 'b', 'c'], d3, l3), 'a text array', 'refine_lune_txt.npz: gamma does not read')
    refused(refine('obj', d95, g3, d3, np.array([0.0, 'x', -2.0], dtype=object)), 'an object array',
            'refine_lune_obj.npz: logw does not read')
    fn = refine('nonpz', d95, g3, d3, l3)
    (od / 'refine_lune_nonpz.npz').write_text(json.dumps(d95))
    refused(fn, 'an npz that is json text', 'refine_lune_nonpz.npz does not read as an npz')
    fn = refine('npy', d95, g3, d3, l3)
    with open(od / 'refine_lune_npy.npz', 'wb') as fh:
        np.save(fh, np.array(g3))
    refused(fn, 'a .npy in the npz\'s place', 'refine_lune_npy.npz does not read as an npz')
    ## the control: a text array that reads as numbers is imported as before
    kt = refine('numtxt', d95, ['0.0', '5.0', '-5.0'], d3, l3)()
    check(kt['nsamples'] == 3 and np.array_equal(lune('numtxt'), lune('three')),
          f'[control] gamma as the text of three numbers {kt}')
    ## an npz left empty or cut short, as by a stage killed while writing
    ## it, does not read as one; a structured array does not read as
    ## numbers (issue #192)
    full = (od / 'refine_lune_three.npz').read_bytes()
    for name, raw in (('nobytes', b''), ('halfnpz', full[:len(full) // 2])):
        fn = refine(name, d95, g3, d3, l3)
        (od / f'refine_lune_{name}.npz').write_bytes(raw)
        refused(fn, f'an npz of {len(raw)} bytes', f'refine_lune_{name}.npz does not read as an npz')
    refused(refine('struct', d95, np.zeros(3, dtype=[('a', 'f8'), ('b', 'f8')]), d3, l3),
            'a structured array', 'refine_lune_struct.npz: gamma does not read as numbers')

    ## an array whose bytes are damaged in the zip does not read from the
    ## npz: stored, one byte of its samples flipped, so its CRC fails;
    ## deflated, its stream's first block given the reserved type 3
    def damage(name, comp):
        p = od / f'refine_lune_{name}.npz'
        if comp:
            np.savez_compressed(p, gamma=np.array(g3), delta=np.array(d3), logw=np.array(l3))
        raw = bytearray(p.read_bytes())
        with zipfile.ZipFile(p) as zf:
            h = zf.getinfo('gamma.npy').header_offset
        k = h + 30 + int.from_bytes(raw[h + 26:h + 28], 'little') + int.from_bytes(raw[h + 28:h + 30], 'little')
        if comp:
            raw[k] |= 0b110
        else:
            raw[k + 10 + int.from_bytes(raw[k + 8:k + 10], 'little')] ^= 0xFF
        p.write_bytes(bytes(raw))

    for name, comp in (('crc', False), ('zbad', True)):
        fn = refine(name, d95, g3, d3, l3)
        damage(name, comp)
        refused(fn, f'an npz whose gamma is damaged ({name})',
                f'refine_lune_{name}.npz: gamma does not read from the npz')
    ## the control: the same samples deflated and undamaged are imported
    fn = refine('zok', d95, g3, d3, l3)
    np.savez_compressed(od / 'refine_lune_zok.npz', gamma=np.array(g3), delta=np.array(d3), logw=np.array(l3))
    kz = fn()
    check(kz['nsamples'] == 3 and np.array_equal(lune('zok'), lune('three')),
          f'[control] the three samples in a deflated npz {kz}')
    ## arrays of 2000 samples (16128 bytes each), longer than zipfile's
    ## reads of 4096 bytes, as the stand-in's 1000 are: zipfile checks an
    ## array's CRC at the array's end, and numpy reads only as far as the
    ## array's header says, so damage numpy meets first, or that stops it
    ## more than one read short of the end, is refused all the same, and
    ## so is damage to what the zip says of an array's compression, flags
    ## or version (issue #192)
    def npy(a):
        buf = io.BytesIO()
        np.save(buf, a)
        return buf.getvalue()

    def zipped(name, arrs, comp=False, crc=None):
        '''the refine files of name, the npz written array by array from
        the bytes of each .npy, dated as numpy dates them; crc gives an
        array the CRC of other bytes, as damage after the writing leaves
        it.'''
        fn = refine(name, d95, g3, d3, l3)
        p  = od / f'refine_lune_{name}.npz'
        with zipfile.ZipFile(p, 'w') as zf:
            for k, raw in arrs.items():
                zf.writestr(zipfile.ZipInfo(k + '.npy'), raw, zipfile.ZIP_DEFLATED if comp else zipfile.ZIP_STORED)
        raw = bytearray(p.read_bytes())
        for k, was in (crc or {}).items():
            with zipfile.ZipFile(p) as zf:
                h, cd = zf.getinfo(k + '.npy').header_offset, zf.start_dir
            e = raw.index(k.encode() + b'.npy', cd) - 46
            raw[h + 14:h + 18] = zlib.crc32(was).to_bytes(4, 'little')
            raw[e + 16:e + 20] = zlib.crc32(was).to_bytes(4, 'little')
        p.write_bytes(bytes(raw))
        return fn

    rng  = np.random.default_rng(7)
    big  = dict(gamma=rng.uniform(-25.0, 25.0, 2000), delta=rng.uniform(-80.0, 80.0, 2000),
                logw=rng.uniform(-5.0, 0.0, 2000))
    arrs = {k: npy(v) for k, v in big.items()}
    buf  = io.BytesIO()
    np.savez(buf, **big)
    full = buf.getvalue()
    with zipfile.ZipFile(buf) as zf:
        cd = zf.start_dir
    k = 30 + int.from_bytes(full[26:28], 'little') + int.from_bytes(full[28:30], 'little')
    ## one bit of numpy's npz flipped: the opening quote of descr in
    ## gamma's header, and in gamma's entry of the central directory its
    ## compression method, its flag of encryption and the version it needs
    for name, at, bit, said in (('hdr', k + 11, 0, ': gamma does not read from the npz, which is damaged'),
                                ('cdm', cd + 10, 0, ': gamma does not read from the npz, which is damaged'),
                                ('cde', cd + 8, 0, ': gamma does not read from the npz, which is damaged'),
                                ('ver', cd + 6, 6, ' does not read as an npz')):
        raw = bytearray(full)
        raw[at] ^= 1 << bit
        fn = refine(name, d95, g3, d3, l3)
        (od / f'refine_lune_{name}.npz').write_bytes(bytes(raw))
        refused(fn, f'an npz of 2000 samples, bit {bit} of byte {at} flipped ({name})',
                f'refine_lune_{name}.npz{said}')
    ## logw's header names '<f4' where '<f8' was written, its CRC that of
    ## the bytes written: numpy reads half of logw, stored or deflated, and
    ## stops short of the check
    for name, comp in (('narrow', False), ('dnarrow', True)):
        fn = zipped(name, dict(arrs, logw=arrs['logw'].replace(b"'<f8'", b"'<f4'")), comp,
                    crc={'logw': arrs['logw']})
        refused(fn, f'an npz whose logw names a narrower type ({name})',
                f'refine_lune_{name}.npz: logw does not read from the npz, which is damaged')
    ## a zip that is whole, whose gamma's header does not parse, as a
    ## writer other than numpy could leave it, does not read as numbers
    bad = bytearray(arrs['gamma'])
    bad[11] ^= 1
    refused(zipped('badhdr', dict(arrs, gamma=bytes(bad))), 'an npz whose gamma\'s header does not parse',
            'refine_lune_badhdr.npz: gamma does not read as numbers')
    ## the controls: the 2000 samples stored and deflated are imported to
    ## one histogram, and so are they beside a fourth array whose CRC
    ## fails, which the import does not read
    kb = zipped('big', arrs)()
    kd = zipped('bigz', arrs, True)()
    kf = zipped('four', dict(arrs, kappa=npy(rng.uniform(0.0, 1.0, 2000))), crc={'kappa': b''})()
    check(kb['nsamples'] == kd['nsamples'] == kf['nsamples'] == 2000
          and np.array_equal(lune('big'), lune('bigz')) and np.array_equal(lune('big'), lune('four')),
          f'[control] 2000 samples stored, deflated and beside a damaged fourth array {kb} {kd} {kf}')

    ## the summary of the refine json is read as the contract has it
    ## (issue #217): a delta_95 whose values are not finite numbers holds
    ## no interval of delta and is refused naming the file, the value and
    ## its index, with no histogram written; NaN and the infinities are
    ## json's constants python writes and reads, or text; the other
    ## values are written when the json has them, so null is absent, and
    ## a best_full or a dbic_at_zbest that is not a json object, a value
    ## that is not a finite number, or a family whose name makes no
    ## header key, is left out of the header and said once
    import warnings
    res  = {'best_depth_km': 1.0, 'delta_95': [28.1, 45.5], 'ess': 1000.0, 'fit_ok': False,
            'best_full': {'gamma': -11.8, 'delta': 35.5, 'mw': 3.43},
            'dbic_at_zbest': {'full': 0.0, 'crack_1.5': 9.4}}
    best = ('gamma_best', 'delta_best', 'mw_best')
    dbic = ('dbic_full', 'dbic_crack_1p5')
    for name, v95, at in (('d95txt', ['a', 'b'], '[0] is "a"'),
                          ('d95obj', [{'lo': 28.1}, 45.5], '[0] is {"lo": 28.1}'),
                          ('d95lst', [[28.1], 45.5], '[0] is [28.1]'), ('d95null', [None, 45.5], '[0] is null'),
                          ('d95bool', [True, 45.5], '[0] is true'), ('d95nan', [nan, 45.5], '[0] is NaN'),
                          ('d95inf', [28.1, inf], '[1] is Infinity'), ('d95ntx', [28.1, 'nan'], '[1] is "nan"'),
                          ('d95big', ['1e400', 45.5], '[0] is "1e400"')):
        refused(refine(name, dict(res, delta_95=v95), g3, d3, l3), f'a delta_95 of {v95}',
                f'refine_{name}.json: delta_95{at}, not a finite number')
        check(not (tmp / f'lune_{name}.rsf').exists(), f'a delta_95 of {v95} refused, a histogram written')
    ## the control: the stand-in driver's json is written as written, and
    ## nothing is said
    said = []
    kr   = refine('res', res, g3, d3, l3, log=said.append)()
    sums = ('best_depth_km', 'delta_lo', 'delta_hi', 'ess') + best + dbic
    check(not said and {x: kr.get(x) for x in sums} == dict(
              best_depth_km=1.0, delta_lo=28.1, delta_hi=45.5, ess=1000.0, gamma_best=-11.8,
              delta_best=35.5, mw_best=3.43, dbic_full=0.0, dbic_crack_1p5=9.4),
          f'[control] the stand-in driver\'s json {kr}, said {said}')

    def summary(name, js, drop, *notes, ctl=False):
        '''the refine files of name with the three samples, imported: drop
        not written, every other key of the summary as the stand-in's, the
        histogram the stand-in's, and the notes said once, or nothing said
        when there are none; ctl marks a control.'''
        tag  = '[control] ' if ctl else ''
        said = []
        k    = refine(name, js, g3, d3, l3, log=said.append)()
        same = {x: kr[x] for x in kr if x not in drop + ('run_name', 'source')}
        check(not any(x in k for x in drop) and {x: k.get(x) for x in same} == same,
              f'{tag}{name}: written {k}')
        check(np.array_equal(lune(name), lune('res')), f'{tag}{name}: not the histogram of the stand-in json')
        check((not said) if not notes else (len(said) == 1 and f'refine_{name}.json' in said[0]
                                            and all(n in said[0] for n in notes)), f'{tag}{name}: said {said}')

    summary('bfnull', dict(res, best_full=None), best)
    summary('dbnull', dict(res, dbic_at_zbest=None), dbic, ctl=True)
    summary('bfnone', {x: v for x, v in res.items() if x != 'best_full'}, best, ctl=True)
    summary('bflist', dict(res, best_full=[-11.8, 35.5, 3.43]), best,
            'best_full is [-11.8, 35.5, 3.43], not a json object')
    summary('dblist', dict(res, dbic_at_zbest=[0.0, 9.4]), dbic, 'dbic_at_zbest is [0.0, 9.4], not a json object')
    summary('esstxt', dict(res, ess='many'), ('ess',), 'ess is "many", not a finite number')
    summary('essobj', dict(res, ess={'n': 1000}), ('ess',), 'ess is {"n": 1000}, not a finite number')
    summary('zbool', dict(res, best_depth_km=True), ('best_depth_km',), 'best_depth_km is true, not a finite number')
    summary('bfg', dict(res, best_full={'gamma': [-11.8], 'delta': 35.5, 'mw': 3.43}), ('gamma_best',),
            'gamma of best_full is [-11.8], not a finite number')
    summary('dbv', dict(res, dbic_at_zbest={'full': 0.0, 'crack_1.5': {'v': 9.4}}), ('dbic_crack_1p5',),
            'crack_1.5 of dbic_at_zbest is {"v": 9.4}, not a finite number')
    summary('two', dict(res, best_full='x', ess=[1000.0]), best + ('ess',),
            'best_full is "x", not a json object', 'ess is [1000.0], not a finite number')
    ## NaN and the infinities, as json's constants or as text, are no
    ## finite number
    summary('essnan', dict(res, ess=nan), ('ess',), 'ess is NaN, not a finite number')
    summary('zinf', dict(res, best_depth_km='inf'), ('best_depth_km',), 'best_depth_km is "inf", not a finite number')
    summary('mwinf', dict(res, best_full={'gamma': -11.8, 'delta': 35.5, 'mw': -inf}), ('mw_best',),
            'mw of best_full is -Infinity, not a finite number')
    summary('dbbig', dict(res, dbic_at_zbest={'full': 0.0, 'crack_1.5': '1e400'}), ('dbic_crack_1p5',),
            'crack_1.5 of dbic_at_zbest is "1e400", not a finite number')
    ## a family whose name makes no header key (letters, digits and
    ## underscores, a dot written p) is left out, the others written
    summary('dbkey', dict(res, dbic_at_zbest={'full': 0.0, 'crack_1.5': 9.4, 'dc+clvd': 3.1, 'crack 0.5': 2.0}),
            (), 'the family "dc+clvd" of dbic_at_zbest', 'the family "crack 0.5" of dbic_at_zbest')
    ## the control: fit_ok is a flag, 1 when true and 0 when false, null
    ## or absent, written each time
    for name, js, ok in (('fittrue', dict(res, fit_ok=True), 1), ('fitnull', dict(res, fit_ok=None), 0),
                         ('fitnone', {x: v for x, v in res.items() if x != 'fit_ok'}, 0)):
        k = refine(name, js, g3, d3, l3)()
        check(k.get('fit_ok') == ok, f'[control] {name}: fit_ok {k.get("fit_ok")}, not {ok}')
    ## fit_ok is read by its json form, not by python's truth (issue
    ## #326): a json boolean, the numbers 1 and 0, and text that reads as
    ## one of them in any case, blanks around it set aside, are that
    ## flag, with nothing said; anything else is left out and said
    for name, v, ok in (('fitone', 1, 1), ('fitzero', 0, 0), ('fitfone', 1.0, 1), ('fitfzero', 0.0, 0),
                        ('fitttrue', 'true', 1), ('fittfalse', 'false', 0), ('fittcase', 'False', 0),
                        ('fittblank', ' TRUE ', 1), ('fittone', '1', 1), ('fittzero', '0', 0),
                        ('fittfone', '1.0', 1)):
        said = []
        k    = refine(name, dict(res, fit_ok=v), g3, d3, l3, log=said.append)()
        check(k.get('fit_ok') == ok and not said, f'{name}: fit_ok {json.dumps(v)} written '
              f'{k.get("fit_ok")}, not {ok}, said {said}')
    summary('fitlist', dict(res, fit_ok=[False]), ('fit_ok',), 'fit_ok is [false], not a flag')
    summary('fitobj', dict(res, fit_ok={'ok': False}), ('fit_ok',), 'fit_ok is {"ok": false}, not a flag')
    summary('fitnan', dict(res, fit_ok=nan), ('fit_ok',), 'fit_ok is NaN, not a flag')
    summary('fitno', dict(res, fit_ok='no'), ('fit_ok',), 'fit_ok is "no", not a flag')
    summary('fittwo', dict(res, fit_ok=2), ('fit_ok',), 'fit_ok is 2, not a flag')

    ## text that reads as a number is that number: the header holds the
    ## lines the stand-in's numbers give, not quoted text
    def head(name):
        raw = (tmp / f'lune_{name}.rsf').read_bytes().split(rsf.SEPARATOR)[0].decode()
        return [x for x in raw.splitlines() if not x.startswith(('run_name=', 'source='))]

    kn = refine('numsum', dict(res, delta_95=['28.1', '45.5'], ess='1000', best_depth_km=' 1.0 ',
                               best_full={'gamma': '-11.8', 'delta': 35.5, 'mw': '3.43'},
                               dbic_at_zbest={'full': '0', 'crack_1.5': '9.4'}), g3, d3, l3)()
    check({x: kn.get(x) for x in sums} == {x: kr.get(x) for x in sums} and head('numsum') == head('res'),
          f'the summary as text that reads as numbers {kn}: {head("numsum")}')

    ## a complex sample whose imaginary part is not zero, or NaN, has no
    ## place on the lune: dropped and counted with no warning of numpy's,
    ## in gamma, delta or logw, the histogram that of the two kept, and
    ## the note names the complex array
    for name, g, dl, lw, arr in (('cg', [0.0, 5.0 + 2.0j, -5.0], d3, l3, 'gamma'),
                                 ('cgn', [0.0, complex(5.0, nan), -5.0], d3, l3, 'gamma'),
                                 ('cd', g3, [10.0, 20.0 - 1.0j, 30.0], l3, 'delta'),
                                 ('cw', g3, d3, [0.0, -1.0 + 1e-9j, -2.0], 'logw'),
                                 ('cgw', [0.0, 5.0 + 2.0j, -5.0], d3, [0.0, -1.0 + 1j, -2.0], 'gamma or logw')):
        said = []
        with warnings.catch_warnings(record=True) as ws:
            warnings.simplefilter('always')
            k = refine(name, d95, g, dl, lw, log=said.append)()
        check(k.get('nsamples') == 2 and k.get('ndropped') == 1 and np.array_equal(lune(name), lune('pair')),
              f'{name}: a complex sample kept {k}')
        check(not ws, f'{name}: numpy warned {[str(q.message) for q in ws]}')
        check(len(said) == 1 and '1 of 3 samples dropped' in said[0]
              and f'a complex {arr} whose imaginary part is not zero' in said[0], f'{name}: said {said}')
    ## every gamma complex leaves no sample, refused saying why
    refused(refine('call', d95, np.array(g3) + 1j, d3, l3), 'every gamma complex',
            'refine_lune_call.npz: none of its 3 samples has a weight above zero',
            'a complex gamma whose imaginary part is not zero')
    ## the controls: the three samples as complex arrays whose imaginary
    ## parts are zero are read as their real parts, with no warning; a
    ## drop with no complex array names none, in the reasons as before
    with warnings.catch_warnings(record=True) as ws:
        warnings.simplefilter('always')
        k = refine('c0', d95, np.array(g3) + 0j, np.array(d3) + 0j, np.array(l3) + 0j)()
    check(k.get('nsamples') == 3 and k.get('ndropped') == 0 and np.array_equal(lune('c0'), lune('three')),
          f'[control] complex arrays whose imaginary parts are zero {k}')
    check(not ws, f'complex arrays whose imaginary parts are zero: numpy warned {[str(q.message) for q in ws]}')
    said = []
    refine('realw', d95, g3, d3, [0.0, nan, -2.0], log=said.append)()
    ## the note begins with the file's path, which may hold any word, so
    ## the reasons are read past it
    check(len(said) == 1 and 'complex' not in said[0].removeprefix(f'{od / "refine_lune_realw.npz"}: ')
          and '(a NaN gamma, delta or logw, a logw of +inf, or a position off the lune)' in said[0],
          f'[control] a NaN logw in a real array said {said}')
    ## the index of export_greens and the template of write_par are read
    ## as json too: one that does not read as a json object is refused
    ## naming it, and nothing is written (issue #192)
    for name, raw in (('cut', '{"p1": '), ('list', '[]')):
        bd = tmp / f'sac_{name}'
        bd.mkdir()
        (bd / 'positions.json').write_text(raw)
        refused(lambda bd=bd: mtuq.export_greens([gf], bd), f'an index that is not a json object ({name})',
                f'{bd / "positions.json"} does not ' + ('read as json' if name == 'cut' else 'hold a json object'))
        check((bd / 'positions.json').read_text() == raw and not (bd / 'p1').exists(),
              f'a refused index ({name}) was changed, or Green\'s functions were written beside it')
        tb = tmp / f'template_{name}.json'
        tb.write_text(raw)
        refused(lambda tb=tb: drv.write_par(tb, tmp / f'run_{name}.json', run_name='x', out_dir='o', scratch_dir='s'),
                f'a template that is not a json object ({name})',
                f'{tb} does not ' + ('read as json' if name == 'cut' else 'hold a json object'))
        check(not (tmp / f'run_{name}.json').exists(), f'a refused template ({name}) wrote a run par')
    ## the control: an index export_greens wrote is read back and kept
    check(mtuq.export_greens([gf], out) == idx, '[control] a second export does not keep the index')
    (home / 'm1_refine.py').write_text('raise SystemExit(4)\n')
    refuses(lambda: drv.run(tmp / 'run.json', 'refine', tmp / 'logs' / 'r2.txt', nice=0),
            'failing stage', 'stage refine failed (exit 4)', E)


## ---------------------------------------------------------------- optional legs

def test_specfem(tmp):
    '''a real run on a small homogeneous block, when SPECFEM_BIN is set.'''
    if not os.environ.get('SPECFEM_BIN'):
        print('test_bridge: SPECFEM_BIN not set; the real-run leg is skipped')
        return
    inst = sf.Install.resolve()
    root = inst.bin_dir.parent
    par  = Path(os.environ.get('SPECFEM_PAR_TEMPLATE', root / 'DATA' / 'Par_file'))
    mpar = Path(os.environ.get('SPECFEM_MESH_PAR_TEMPLATE', root / 'DATA' / 'meshfem3D_files' / 'Mesh_Par_file'))
    import dataclasses as dc
    flat = (np.zeros((5, 5)), [(-4000.0, 2000.0, 5), (-4000.0, 2000.0, 5)])
    m    = small_model(vs=1500.0, vp=2600.0, rho=2200.0)
    st   = dc.replace(SET, gpu=os.environ.get('SPECFEM_GPU', '0') == '1', t_rec=3.0)
    d    = tmp / 'real'
    sf.write_deck(d, m['vp'], m['vs'], m['rho'], flat, MESH, FRAME, st, stations_near(),
                  par, mpar, positions=[position()])
    sf.run_mesher(d, inst)
    sf.run_solver(sf.write_source(d, position(), 'Mrr'), inst)
    sf.import_position(d / 'runs', position(), d / 'DATA/station_map.csv', tmp / 'real.rsf',
                       settings=st, sources=('Mrr',))
    f = rsf.open(tmp / 'real.rsf')
    with f:
        z, t = np.asarray(f.array)[:, 0, 0], f.axes[0]
    for i, s in enumerate(stations_near()):
        r = geodesy.inverse(s['lat'], s['lon'], position()['lat'], position()['lon'])[0]
        tp = math.hypot(r, 1000.0) / 2600.0
        v  = np.abs(np.gradient(z[i], t.d))
        k  = int(np.argmax(v >= 0.05 * v.max()))
        tk = t.o + k * t.d
        check(abs(tk - tp) < 0.3, f'real run: P onset {tk:.3f} s against {tp:.3f} s at {s["id"]}')
    print('test_bridge: the real-run leg ran')


def test_parity():
    cfg = os.environ.get('GB_SF3D_PARITY')
    if not cfg:
        print('test_bridge: GB_SF3D_PARITY not set; the parity leg is skipped')
        return
    r = subprocess.run([sys.executable, '-B', str(HERE / 'parity.py'), '--config', cfg])
    check(r.returncode == 0, 'the parity leg failed')


def main():
    with tempfile.TemporaryDirectory(prefix='gb-bridge-') as td:
        tmp = Path(td)
        test_sac(tmp)
        test_geodesy()
        test_deck(tmp)
        test_refusals(tmp)
        test_values(tmp)
        test_steps(tmp)
        test_json(tmp)
        test_grids(tmp)
        test_numbers(tmp)
        test_install_and_run(tmp)
        gf = test_import_tiny(tmp)
        test_mtuq(tmp, gf)
        test_specfem(tmp)
        test_parity()
    print(f'test_bridge: {CHECKS} checks, {FAILED} failed')
    return 1 if FAILED else 0


if __name__ == '__main__':
    sys.exit(main())

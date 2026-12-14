#!/usr/bin/env python3
# the 2-D bridge suite: the SPECFEM2D deck, its checks and refusals, the run, and the import.
#
# Written by Ahmed M. Ahmed, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: derived from m8r_specfem2d (Ahmed M. Ahmed, CWP_CTEAM 826b28a), Apache-2.0, see third_party/m8r_specfem2d/MANIFEST.toml
'''
the 2-D bridge suite: the SPECFEM2D deck, its checks and refusals,
the run, and the import.

Each piece against closed forms, hand-built fixtures, or a stored
run; none needs SPECFEM2D installed. The checks are those of
m8r_specfem2d's selftest.py, with gabbro's I/O.

- the stiffness helpers against closed forms (isotropy under any
  tilt, the Thomsen limits, rotation and back, the 90 deg swap), with
  a perturbation the checks must catch.
- a three-layer marine deck from stand-in templates (data/sf2d_templates,
  written for this suite): the stations, the source, t = 0 and the
  record on dt, the anisotropic materials and the taper bands.
- refusals, each a one-thing-wrong copy of that deck, naming the
  reason: km units, axes contradicting the labels, gridded anisotropy,
  water below solid, a template missing a key; a value that is not
  finite in any input, naming the file and the place; a Settings value
  that cannot work, naming it, a number given as text building the
  deck of the number and a flag given as text the deck of the flag;
  the resolution guard
  warns, refuses and is overridden, and never changes a good deck; a
  degenerate element is refused; a layer with relief is judged on its
  tallest elements, and steps on its shortest; the tomography file
  covers a tomographic layer whose top or bottom moves between two
  columns.
- a (z, x)-labelled model builds the same deck, and the same bytes
  unlabelled do not; wav= writes the external source; two shots write
  two sub-decks.
- the installation refused without SPECFEM2D_BIN, without a program,
  or with a launcher not found; a run through stand-in programs, the
  full plumbing, and a failed one.
- the import: synthetic seismograms sample for sample (vz flipped, the
  receivers in order), both layouts, a foreign run (no deck.json)
  refused without ztop and equal with it; and the stored run
  (data/sf2d_run, a real SPECFEM2D run made by data/make_sf2d_run.py,
  its ASCII pressure) against its geometry: the direct-wave moveout
  and the water speed.

One optional leg runs when SPECFEM2D_BIN and SPECFEM2D_DATA are set
and says so when they are not: a real run whose import re-reads the
solver's output bitwise, the known-answer kinematics, the polarity of
a wavelet against the solver's own Ricker, and two shots.

    python3 -B tests/bridge/test_specfem2d.py
'''
import json
import math
import os
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / 'python'))

from gabbro.bridge import specfem2d as sf    # noqa: E402
from gabbro.io import rsf                     # noqa: E402

DATA   = HERE / 'data'
PAR    = DATA / 'sf2d_templates' / 'Par_file'
SRC    = DATA / 'sf2d_templates' / 'SOURCE'
CHECKS = 0
FAILED = 0


def check(cond, what):
    global CHECKS, FAILED
    CHECKS += 1
    if not cond:
        FAILED += 1
        print(f'FAIL: {what}')
    return bool(cond)


def refuses(fn, what, needle, kind=sf.Specfem2dError):
    try:
        fn()
    except kind as exc:
        return check(needle in str(exc), f'{what}: message {str(exc)!r} lacks {needle!r}')
    return check(False, f'{what}: no refusal')


def refused(fn, what, *needles):
    '''a refusal in one sentence holding every needle; anything else
    that stops fn, a traceback of python's own, fails the check.'''
    try:
        fn()
    except sf.Specfem2dError as exc:
        msg = str(exc)
        return check('\n' not in msg and all(n in msg for n in needles),
                     f'{what}: message {msg!r} is not one sentence with {needles}')
    except Exception as exc:
        return check(False, f'{what}: {type(exc).__name__}: {exc}')
    return check(False, f'{what}: no refusal')


def quiet(msg):
    pass


class Log:
    '''a log that keeps what it is told.'''

    def __init__(self):
        self.lines = []

    def __call__(self, msg):
        self.lines.append(msg)

    def has(self, s):
        return any(s in line for line in self.lines)


def write(path, arr, axes, keys=None, dtype='float32'):
    with rsf.create(path, axes=axes, keys=keys, dtype=dtype, pack=True) as w:
        w.array[:] = arr


def read(path):
    f = rsf.open(path)
    with f:
        return np.array(f.array, dtype=np.float64), f.axes, dict(f.header)


def points(path, xz, what):
    write(path, np.asarray(xz, float),
          [rsf.Axis(2, 1.0, 0.0, 'x,z', 'm'), rsf.Axis(len(xz), 1.0, 0.0, what)],
          dtype='float64')


## ---------------------------------------------------------------- stiffness

def test_stiffness():
    rho, vp, vs = 2200.0, 2400.0, 1200.0
    iso   = sf.voigt_iso(rho, vp, vs)
    worst = max(max(abs(a - b) for a, b in zip(sf.bond_rotate(iso, math.radians(t)), iso))
                for t in (7.0, 23.0, 45.0, 61.0, 90.0, 137.0)) / iso[0]
    check(worst < 1e-14, f'isotropy changes under a tilt by {worst:.2e}')
    vti = sf.voigt_vti_thomsen(rho, vp, vs, 0.0, 0.0)
    check(max(abs(a - b) for a, b in zip(vti, iso)) / iso[0] < 1e-15,
          'eps = delta = 0 is not isotropic')
    eps, delta = 0.18, 0.09
    v = sf.voigt_vti_thomsen(rho, vp, vs, eps, delta)
    check(abs(math.sqrt(v[3] / rho) - vp) < 1e-9
          and abs(math.sqrt(v[0] / rho) - vp * math.sqrt(1 + 2 * eps)) < 1e-9,
          'the VTI vertical and horizontal qP speeds')
    back = sf.bond_rotate(sf.bond_rotate(v, math.radians(31.0)), math.radians(-31.0))
    check(max(abs(a - b) for a, b in zip(back, v)) / v[0] < 1e-14, 'rotate and back')
    q = sf.bond_rotate(v, math.pi / 2)
    check(abs(q[0] - v[3]) / v[0] < 1e-14 and abs(q[3] - v[0]) / v[0] < 1e-14
          and abs(q[1] - v[1]) / v[0] < 1e-14 and abs(q[5] - v[5]) / v[0] < 1e-14,
          'a 90 deg tilt swaps c11 and c33')
    ## the control: a 1e-6 perturbation is caught by the tolerance above
    bad = tuple(c * 1.000001 for c in sf.bond_rotate(iso, math.radians(45.0)))
    check(max(abs(a - b) for a, b in zip(bad, iso)) / iso[0] > 1e-14,
          '[control] a 1e-6 perturbation passes the isotropy check')


## ---------------------------------------------------------------- a deck

NX, DX, NZ, DZ = 76, 20.0, 41, 20.0           # [m] 1500 m by 800 m
WATER, MID     = 200.0, 500.0                 # [m] the sea floor, the second horizon
FPEAK, NT, DTS = 10.0, 900, 0.001
LAYERS = [(1500.0, 0.0, 1000.0, 0.0, 0.0),    # water
          (1800.0, 700.0, 1900.0, 0.12, 0.06),# VTI sediment
          (2400.0, 1200.0, 2200.0, 0.0, 0.0)] # isotropic basement
REC    = np.column_stack([400.0 + 50.0 * np.arange(20), np.full(20, 100.0)])


def three_layer(d, gridded_aniso=False, km=False, bad_labels=False, bump=False,
                zx=False, no_labels=False, poke=None):
    '''the inputs of a three-layer marine model in d; the flags are the
    one-thing-wrong mutations, and poke = (input, index, value) sets
    one value of one input.'''
    d.mkdir(parents=True, exist_ok=True)
    zz = (np.arange(NZ) * DZ)[:, None] + np.zeros((1, NX))
    k  = np.zeros((NZ, NX), int)
    k[zz >= WATER] = 1
    k[zz >= MID]   = 2
    if bump:                                  # solid with water under it
        k[(zz[:, NX // 2] >= 100.0) & (zz[:, NX // 2] < 140.0), NX // 2] = 1
    f = {nm: np.choose(k, [LAYERS[j][i] for j in range(3)]).astype(np.float64)
         for i, nm in enumerate(('vp', 'vs', 'rho', 'eps', 'delta'))}
    f['theta'] = np.zeros((NZ, NX))
    if gridded_aniso:
        f['eps'] = np.where(k == 1, 0.05 + 0.10 * (zz - WATER) / (MID - WATER), f['eps'])
    hor = np.vstack([np.full(NX, WATER), np.full(NX, MID)])
    sou = np.array([[300.0, 10.0]])
    rec = REC.copy()
    if poke is not None:
        nm, idx, val = poke
        dict(f, horizons=hor, sou=sou, rec=rec)[nm][idx] = val
    units = {'vp': 'm/s', 'vs': 'm/s', 'rho': 'kg/m3', 'eps': '', 'delta': '', 'theta': 'degrees'}
    for nm, a in f.items():
        u1  = 'km' if (km and nm == 'vp') else 'm'
        lab = ['z', 'x'] if zx else ['x', 'z']
        if bad_labels and nm == 'vp':
            lab = lab[::-1]
        if no_labels:
            lab = [None, None]
        n = (NZ, NX) if zx else (NX, NZ)
        dd = (DZ, DX) if zx else (DX, DZ)
        write(d / f'{nm}.rsf', a.T if zx else a,
              [rsf.Axis(n[0], dd[0], 0.0, lab[0], u1), rsf.Axis(n[1], dd[1], 0.0, lab[1], 'm')],
              {'unit': units[nm]} if units[nm] else None)
    write(d / 'horizons.rsf', hor,
          [rsf.Axis(NX, DX, 0.0, 'x', 'm'), rsf.Axis(2, 1.0, 0.0, 'horizon')], dtype='float64')
    points(d / 'sou.rsf', sou, 'source')
    points(d / 'rec.rsf', rec, 'receiver')


def settings(**kw):
    return sf.Settings(**dict(dict(fpeak=FPEAK, nt=NT, dt=DTS, hx=20.0, pad=400.0), **kw))


def deck_of(d, out='deck', sett=None, interfaces=True, aniso=True, axes=None, wav=None,
            log=quiet, par=PAR, src=SRC):
    return sf.write_deck(d / out, d / 'vp.rsf', d / 'vs.rsf', d / 'rho.rsf', d / 'sou.rsf',
                         d / 'rec.rsf', sett or settings(), par, src,
                         eps=d / 'eps.rsf' if aniso else None,
                         delta=d / 'delta.rsf' if aniso else None,
                         theta=d / 'theta.rsf' if aniso else None,
                         interfaces=d / 'horizons.rsf' if interfaces else None,
                         wav=wav, axes=axes, log=log)


def data_files(deck):
    dd = Path(deck) / 'DATA'
    return {f.name: f.read_bytes() for f in sorted(dd.iterdir()) if f.is_file()}


def test_deck(tmp):
    d = tmp / 'three'
    three_layer(d)
    deck = deck_of(d)[0]
    D    = d / 'deck'
    for f in ('DATA/Par_file', 'DATA/SOURCE', 'DATA/STATIONS', 'DATA/interfaces.dat', 'deck.json'):
        check((D / f).exists(), f'the deck lacks {f}')
    par = sf.read_par(D / 'DATA' / 'Par_file')
    big = sf.fortran_float(par['DT'])
    m   = int(par['NTSTEP_BETWEEN_OUTPUT_SAMPLE'])
    check(abs(big * m - DTS) < 1e-15, f'the record is not on dt: {big} x {m}')
    check(int(par['NSTEP']) // m >= NT, f'NSTEP {par["NSTEP"]} does not cover nt')
    st   = sf.read_stations(D / 'DATA' / 'STATIONS')
    ztop = deck['ZTOP']
    check(len(st) == len(REC), f'{len(st)} stations for {len(REC)} receivers')
    check(max(abs(s[2] - REC[i, 0]) for i, s in enumerate(st)) < 1e-9
          and max(abs(ztop - s[3] - REC[i, 1]) for i, s in enumerate(st)) < 1e-9,
          'the stations do not reproduce rec')
    src = sf.read_par(D / 'DATA' / 'SOURCE')
    check(abs(sf.fortran_float(src['xs']) - 300.0) < 1e-9
          and abs(ztop - sf.fortran_float(src['zs']) - 10.0) < 1e-9,
          'the source does not reproduce sou')
    check(src['time_function_type'] == '1' and src['factor'] == sf.FACTOR_RICKER,
          'the Ricker source and its factor')
    ut0 = sf.fortran_float(par['USER_T0'])
    check(abs(ut0 - 1.5 / FPEAK) < 1e-12 and abs(deck['t0'] - ut0) < 1e-12,
          f'USER_T0 {ut0} is not 1.5 / fpeak')
    ## every key the bridge sets, set; the template's values all gone
    check(par['use_existing_STATIONS'] == '.true.' and par['NPROC'] == '1'
          and par['seismotype'] == '2,4' and par['read_external_mesh'] == '.false.'
          and par['interfacesfile'] == 'interfaces.dat', 'the Par_file keys')
    text = (D / 'DATA' / 'Par_file').read_text()
    check(par['title'] == sf.Settings().title, f'the title is {par["title"]!r}')
    ## the materials: water, the VTI sediment, the basement, the VTI's
    ## isotropic twin and the taper bands; the anisotropic row carries c11
    mats = deck['materials']['lines']
    check(int(par['nbmodels']) == len(mats) == 3 + 1 + (deck['taper_bands'] - 1),
          f'nbmodels {par["nbmodels"]} for {len(mats)} rows, {deck["taper_bands"]} bands')
    ## the models are float32 on disk, so the row is of the rounded values
    c = sf.voigt_vti_thomsen(1900.0, 1800.0, 700.0, float(np.float32(0.12)),
                             float(np.float32(0.06)))
    check(('%.8e' % c[0]) in text and mats[1].split()[1] == '2',
          'the anisotropic material row')
    check(all(line in text for line in mats), 'a material row is not in the Par_file')
    regs = int(par['nbregions'])
    rows = [ln for ln in text.splitlines()[text.splitlines().index(
        next(ln for ln in text.splitlines() if ln.startswith('nbregions'))) + 1:]][:regs]
    check(all(len(r.split()) == 5 for r in rows), 'the region rows')
    check('1 1 1 1 1' not in text and '1 1 1.d0 1.d0' not in text,
          'a template row was left in place')
    res = deck['resolution']
    want = (sf.NGLL - 1) * (LAYERS[1][1] / (sf.SHOULDER * FPEAK)) / DX
    check(abs(res['ppw_min'] - want) < 1e-9 and res['ppw_min_layer'] == 1,
          f'GLL points per wavelength {res["ppw_min"]} for {want}, layer {res["ppw_min_layer"]}')
    man = json.loads((D / 'deck.json').read_text())
    check(man['conventions'] == 'docs/specs/specfem2d-bridge-v1.md'
          and man['inputs']['par_template'] == str(PAR), 'deck.json records its inputs')
    return d


def test_refusals(tmp):
    cases = (('km units on vp', {'km': True}, {}, 'not SI'),
             ('axes contradicting the labels', {}, {'axes': 'zx'}, "labels say n1 = x"),
             ('anisotropy varying in a layer', {'gridded_aniso': True}, {}, 'gridded anisotropy'),
             ('water below solid', {'bump': True}, {'interfaces': False}, 'multi-valued sea floor'),
             ('vp labelled the other way from vs', {'bad_labels': True}, {}, 'grid differs'))
    for i, (what, mut, kw, needle) in enumerate(cases):
        d = tmp / f'bad{i}'
        three_layer(d, **mut)
        refuses(lambda d=d, kw=kw: deck_of(d, **kw), what, needle)
    ## the unmutated deck is the control: it builds (test_deck)
    d = tmp / 'tmpl'
    three_layer(d)
    cut = tmp / 'Par_file.cut'
    cut.write_text('\n'.join(ln for ln in PAR.read_text().splitlines()
                             if not ln.startswith('USER_T0')) + '\n')
    refuses(lambda: deck_of(d, par=cut), 'a template without USER_T0', 'USER_T0 (0 times)')
    two = tmp / 'SOURCE.two'
    two.write_text(SRC.read_text() + 'xs = 1.0\n')
    refuses(lambda: deck_of(d, src=two), 'a template with xs twice', 'xs (2 times)')
    refuses(lambda: deck_of(d, sett=settings(nt=None)), 'no nt', 'fpeak, nt and dt')
    refuses(lambda: deck_of(d, sett=settings(hx=35.0)), 'hx not dividing', 'must divide')
    refuses(lambda: deck_of(d, sett=settings(rows=[2, 3])), 'rows for the wrong layers',
            'rows has 2 entries')
    points(d / 'rec.rsf', [[5000.0, 10.0]], 'receiver')
    refuses(lambda: deck_of(d), 'a receiver outside the box', 'outside the box')
    ## a model with no water, vs > 0 from the surface down, is refused in
    ## a sentence, with its sea-floor curve at 0 m and without one (#147)
    c  = tmp / 'land'
    kw = soft(c, 900.0, 10.0, 20.0, water=0.0)
    for itf in (True, False):
        refuses(lambda itf=itf: deck_of(c, sett=sf.Settings(**kw), aniso=False, interfaces=itf),
                f'a model with no water, interfaces {itf}', 'no water')
    ## a layer that pinches out, its bottom horizon meeting the sea floor
    ## at three columns, is refused naming the layer and where, with the
    ## rows the bridge chooses and with rows given (#190)
    p  = tmp / 'pinch'
    kw = soft(p, 900.0, 10.0, 20.0)
    h1 = np.full(121, 600.0)
    h1[60:63] = 300.0
    write(p / 'horizons.rsf', np.vstack([np.full(121, 300.0), h1]),
          [rsf.Axis(121, 20.0, 0.0, 'x', 'm'), rsf.Axis(2, 1.0, 0.0, 'horizon')], dtype='float64')
    for rows in (None, [15, 15, 20]):
        refuses(lambda rows=rows: deck_of(p, sett=sf.Settings(**kw, rows=rows), aniso=False),
                f'a layer that pinches out, rows {rows}',
                'layer 1 (iso) has no thickness at 3 of 121 columns, the first at x = 1200 m')
    ## the control: the same horizon one depth step below the sea floor builds
    h1[60:63] = 320.0
    write(p / 'horizons.rsf', np.vstack([np.full(121, 300.0), h1]),
          [rsf.Axis(121, 20.0, 0.0, 'x', 'm'), rsf.Axis(2, 1.0, 0.0, 'horizon')], dtype='float64')
    deck = deck_of(p, out='thin', sett=sf.Settings(**kw, rows=[15, 1, 20], resolution=False),
                   aniso=False)[0]
    check(deck['model']['layers'][1]['thick_min'] == 20.0,
          '[control] a layer 20 m thick at its thinnest builds')


def test_not_finite(tmp, base):
    ## a value that is not finite is refused where it is read, in one
    ## sentence: the file, how many, and where the first is (#144). a
    ## comparison is false for a NaN, so no later check stops it
    nan, inf = float('nan'), float('inf')
    spot = 'is at x index 10, depth index 35 (from 0): x = 200 m, depth = 700 m'
    for i, (nm, val) in enumerate((('vp', nan), ('vs', inf), ('rho', nan), ('eps', -inf),
                                   ('delta', nan), ('theta', nan))):
        d = tmp / f'nf{i}'
        three_layer(d, poke=(nm, (35, 10), val))
        refused(lambda d=d: deck_of(d), f'{val} in {nm}', f'{nm} ({d / nm}.rsf): 1 of '
                f'{NX * NZ} samples is not finite', f'the first, {val:g}, {spot}')
    ## two of them are counted, and the first in the file is the one named
    d = tmp / 'nf_two'
    three_layer(d, poke=('vp', (slice(35, 37), 10), nan))
    refused(lambda: deck_of(d), 'two NaN in vp', '2 of 3116 samples are not finite', spot)
    cases = (('a NaN horizon depth', ('horizons', (1, 5), nan),
              f'interfaces ({tmp}/nf_p0/horizons.rsf): 1 of {2 * NX} depths is not finite',
              'the first, nan, is at horizon index 1, x index 5 (from 0): x = 100 m'),
             ('a NaN receiver depth', ('rec', (0, 1), nan),
              f'rec ({tmp}/nf_p1/rec.rsf): 1 of {REC.size} coordinates is not finite',
              'the first, nan, is the depth of point 0 (from 0)'),
             ('an infinite receiver x', ('rec', (3, 0), inf), '1 of 40 coordinates',
              'the first, inf, is the x of point 3 (from 0)'),
             ('a NaN source x', ('sou', (0, 0), nan),
              f'sou ({tmp}/nf_p3/sou.rsf): 1 of 2 coordinates is not finite',
              'the first, nan, is the x of point 0 (from 0)'))
    for i, (what, poke, *needles) in enumerate(cases):
        d = tmp / f'nf_p{i}'
        three_layer(d, poke=poke)
        refused(lambda d=d: deck_of(d), what, *needles)
    ## a wavelet
    d = tmp / 'nf_wav'
    three_layer(d)
    w = ricker(DTS * np.arange(NT), FPEAK, 1.5 / FPEAK)
    w[[7, 9, 11]] = nan
    write(d / 'wav.rsf', w, [rsf.Axis(NT, DTS, 0.0, 't', 's')])
    refused(lambda: deck_of(d, sett=settings(nt=None, dt=None), wav=d / 'wav.rsf'),
            'three NaN wavelet samples', f'wav ({d}/wav.rsf): 3 of {NT} samples are not finite',
            'the first, nan, is at sample 7 (from 0): t = 0.007 s')
    ## the control: the same sample set to the value it holds is no
    ## refusal, and builds the deck of test_deck
    d = tmp / 'nf_ok'
    three_layer(d, poke=('vp', (35, 10), LAYERS[2][0]))
    deck_of(d)
    check(data_files(d / 'deck') == data_files(base / 'deck'),
          '[control] a finite sample set through poke built another deck')


def test_axes(tmp):
    ## an axis whose origin or sampling is not finite is refused where
    ## it is read, naming the input and the axis: the grid and the
    ## curves' x are built from them (a NaN o1 in the interfaces
    ## ended in a ValueError; one in vp's axes was refused as water with
    ## vs not 0). Aaron Girard's review of pull request 8 of m8r_specfem2d
    d = tmp / 'axes'
    three_layer(d)
    nan = float('nan')
    for name, which, field in (('horizons', 0, 'o'), ('vp', 0, 'o'), ('vp', 1, 'd'), ('rec', 1, 'o')):
        ctl = name == 'rec'                     # an index axis nothing reads: it builds
        w = tmp / f'axes_{name}{which}{field}'
        shutil.copytree(d, w)
        a, ax, hdr = read(d / f'{name}.rsf')
        ax = list(ax)
        b  = ax[which]
        ax[which] = rsf.Axis(b.n, nan if field == 'd' else b.d, nan if field == 'o' else b.o,
                             b.label, b.unit)
        write(w / f'{name}.rsf', a, ax, {'unit': hdr['unit']} if 'unit' in hdr else None,
              dtype='float64')
        if ctl:
            check(deck_of(w)[0]['nx_el'] == 155, '[control] a NaN origin on the receiver index axis, '
                  'which nothing reads, builds')
            continue
        refused(lambda w=w: deck_of(w), f'{name} axis {which + 1} {field} = nan',
                f'axis {which + 1} has', 'must be finite')
    ## an (array, axes) pair: 70 columns of values for an axis of 76
    vp = np.full((NZ, NX), 1500.0)
    vs, _, _ = read(d / 'vs.rsf')
    rh, _, _ = read(d / 'rho.rsf')
    gx = (0.0, DX, NX, 'x', 'm')
    gz = (0.0, DZ, NZ, 'z', 'm')
    refused(lambda: sf.read_model((vp[:, :70], (gx, gz)), (vs, (gx, gz)), (rh, (gx, gz)),
                                  log=quiet),
            'a misshaped (array, axes) pair', 'vp (array): shape (41, 70)', 'disagree')
    ## the control: well-shaped pairs are read, with and without a
    ## trailing n3 = 1 axis on the array and its axes
    good = sf.read_model((vp, (gx, gz)), (vs, (gx, gz)), (rh, (gx, gz)), log=quiet)
    g3   = (0.0, 1.0, 1)
    thin = sf.read_model((vp[None], (gx, gz, g3)), (vs, (gx, gz, g3)), (rh, (gx, gz)), log=quiet)
    check(good.vp.shape == (NZ, NX) and np.array_equal(thin.vp, good.vp)
          and np.array_equal(thin.vs, vs), '[control] well-shaped (array, axes) pairs are read')
    ## the same values transposed: the sizes agree, the shapes do not, and
    ## reshaping them would scramble the model without a word
    refused(lambda: sf.read_model((vp.T, (gx, gz)), (vs, (gx, gz)), (rh, (gx, gz)), log=quiet),
            'a transposed (array, axes) pair', 'vp (array): shape (76, 41)', 'need (41, 76)')
    ## a flat array of the axes' size is read in order, n1 fastest, as
    ## it always was: a flat vp, flat receivers and two flat horizons
    ## each build the deck of the 2-D pairs, byte for byte, and a flat
    ## vp a value short is refused (Aaron Girard's review of gabbro
    ## pull request 209). a transposed array whose n1 equals its n2
    ## has the right shape, and no check can see it
    ins = {}
    for nm in ('vp', 'vs', 'rho', 'sou', 'rec', 'horizons'):
        a, ax, _ = read(d / f'{nm}.rsf')
        ins[nm]  = (np.asarray(a, float), tuple((b.o, b.d, b.n, b.label, b.unit) for b in ax))

    def pairs(out, flat=None):
        p = {k: (v[0].reshape(-1), v[1]) if k == flat else v for k, v in ins.items()}
        sf.write_deck(tmp / out, p['vp'], p['vs'], p['rho'], p['sou'], p['rec'], settings(),
                      PAR, SRC, interfaces=p['horizons'], log=quiet)
        return data_files(tmp / out)
    two = pairs('pairs_2d')
    for nm in ('vp', 'rec', 'horizons'):
        check(pairs(f'pairs_flat_{nm}', nm) == two, f'a flat {nm} of its axes\' size built another deck')
    refused(lambda: sf.read_model((vp.reshape(-1)[:-1], (gx, gz)), (vs, (gx, gz)), (rh, (gx, gz)),
                                  log=quiet),
            'a flat vp a value short', f'vp (array): {NZ * NX - 1} values', f'need {NZ * NX}')
    ## the wavelet's time axis: a NaN o1 passed its check that o1 is 0
    write(d / 'wavn.rsf', ricker(DTS * np.arange(NT), FPEAK, 1.5 / FPEAK),
          [rsf.Axis(NT, DTS, nan, 't', 's')])
    refused(lambda: deck_of(d, out='wavn', sett=settings(nt=None, dt=None, fpeak=None),
                            wav=d / 'wavn.rsf'),
            'a wavelet with o1 = nan', 'wav (', 'axis 1 has o = nan')


def test_settings(tmp, base):
    ## a Settings value that cannot work is refused in one sentence that
    ## names it, not by python's ZeroDivisionError or ValueError, and a
    ## negative hx or pad not by a sentence about the C-PML (#149)
    nan, inf = float('nan'), float('inf')
    d = tmp / 'sett'
    three_layer(d)
    cases = (('hx', (0.0, -20.0, nan, inf)), ('pad', (-400.0, nan, inf)),
             ('pad_sem', (-800.0, nan)), ('dt', (0.0, nan, inf)), ('fpeak', (0.0, nan, inf)),
             ('nt', (1, nan, inf, 500.5)), ('courant', (0.0, -0.5, nan, inf)), ('zbot', (nan, inf)),
             ('pml_elems', (nan, 10.5, -1)), ('rows', ([10, nan, 15], [10, 15.5, 15])),
             ## a NaN limit switched its check off without a word, and
             ## deck.json recorded it as NaN, which is not json (#213)
             ('ppw_warn', (nan,)), ('ppw_refuse', (nan,)), ('aspect_warn', (nan,)),
             ('aspect_refuse', (nan,)), ('msub_warn', (nan,)), ('msub_refuse', (nan,)))
    for name, vals in cases:
        for v in vals:
            refused(lambda name=name, v=v: deck_of(d, sett=settings(**{name: v})),
                    f'Settings {name} = {v}', f'Settings.{name} = {v}: ')
    ## zbot not finite under rows given by hand, which wrote it into interfaces.dat
    refused(lambda: deck_of(d, sett=settings(zbot=nan, rows=[10, 15, 15])),
            'zbot = nan with rows', 'Settings.zbot = nan: ')
    ## the wavelet's own sample interval, which becomes dt
    write(d / 'wav0.rsf', ricker(DTS * np.arange(NT), FPEAK, 1.5 / FPEAK),
          [rsf.Axis(NT, 0.0, 0.0, 't', 's')])
    refused(lambda: deck_of(d, sett=settings(nt=None, dt=None, fpeak=None), wav=d / 'wav0.rsf'),
            'a wavelet with d1 = 0', f'wav ({d}/wav0.rsf): d1 = 0')
    refused(lambda: deck_of(d, sett=settings(pad=nan, pml=False)), 'pad = nan under Stacey',
            'Settings.pad = nan: ')
    ## a negative pad without a C-PML built a box inside the model, a
    ## crop nobody asked for (Aaron Girard's review of pull request 8 of
    ## m8r_specfem2d)
    refused(lambda: deck_of(d, sett=settings(pad=-20.0, pml=False)), 'pad = -20 under Stacey',
            'Settings.pad = -20.0: ', 'crops the model')
    refused(lambda: deck_of(d, sett=settings(pad=0.0, pad_sem=-200.0, pml=False)),
            'pad_sem = -200 under Stacey', 'Settings.pad_sem = -200.0: ')
    ## beside pad_sem, which sets the box, pad is not read: a negative
    ## pad there builds the deck of the pad that gives the same box,
    ## under Stacey and under a C-PML, and it only has to be finite
    ## (Aaron Girard's review of gabbro pull request 209)
    deck_of(d, out='sem_st', sett=settings(pad=-20.0, pad_sem=800.0, pml=False))
    deck_of(d, out='pad_st', sett=settings(pml=False))
    deck_of(d, out='sem_pml', sett=settings(pad=-20.0, pad_sem=800.0))
    check(data_files(d / 'sem_st') == data_files(d / 'pad_st')
          and data_files(d / 'sem_pml') == data_files(base / 'deck'),
          'a negative pad beside pad_sem = 800 built another box')
    refused(lambda: deck_of(d, sett=settings(pad=nan, pad_sem=800.0)), 'pad = nan beside pad_sem',
            'Settings.pad = nan: ', 'must be finite')
    ## the controls: values that work are not refused. no pad at all
    ## under Stacey, with a pml_elems it does not read, builds; nt and
    ## rows as whole floats, zbot at the model's last depth and limits
    ## that never bind build the deck of test_deck
    deck_of(d, out='stacey', sett=settings(pad=0.0, pml=False, pml_elems=10))
    check((d / 'stacey' / 'DATA' / 'Par_file').exists(), '[control] no pad under Stacey')
    ## a NaN is refused even where it is not read: pml_elems without a
    ## C-PML (it was recorded in deck.json as "nan"), seismos_every
    ## (where it acted as an infinity) and par (written into Par_file
    ## as nan), each before any file is written
    for out, sett, name in (('nan_pml', settings(pad=0.0, pml=False, pml_elems=nan),
                             'Settings.pml_elems = nan: '),
                            ('nan_seis', settings(seismos_every=nan), 'Settings.seismos_every = nan: '),
                            ('nan_par', settings(par={'f0_attenuation': nan}),
                             "Settings.par['f0_attenuation'] = nan: ")):
        refused(lambda sett=sett, out=out: deck_of(d, out=out, sett=sett), f'{out}', name)
        check(not (d / out).exists(), f'{out} wrote a deck')
    ## a value of par given as text that spells a number not finite (nan,
    ## inf, -inf in any case, a Fortran literal past a double) went into
    ## Par_file as that text, and so did a float infinity: each is refused
    ## as a float NaN is, naming the key (after #461)
    info = 'NTSTEP_BETWEEN_OUTPUT_INFO'
    for i, v in enumerate(('nan', 'NaN', ' NAN ', 'inf', '-inf', 'Infinity', '1.d999', inf, -inf)):
        refused(lambda v=v, i=i: deck_of(d, out=f'parx{i}', sett=settings(par={info: v})),
                f'Settings.par value {v!r}', f"Settings.par['{info}'] = {v}: ",
                'would be written into Par_file')
        check(not (d / f'parx{i}').exists(), f'Settings.par value {v!r} wrote a deck')
    ## the controls: a finite number as text and text that reads as no
    ## number are written as given
    deck_of(d, out='par_ok', sett=settings(par={info: '500', 'output_color_image': '.true.'}))
    got = sf.read_par(d / 'par_ok' / 'DATA' / 'Par_file')
    check(got[info] == '500' and got['output_color_image'] == '.true.',
          f'[control] par written as {got[info]}, {got["output_color_image"]}')
    ## the control: an infinite seismos_every builds, one write at the end
    deck_of(d, out='seis_inf', sett=settings(seismos_every=inf))
    ## a whole float pml_elems builds and is written as an integer (it
    ## was written as 10.0 into a key the solver reads as an integer)
    deck_of(d, out='pml10', sett=settings(pml_elems=10.0))
    nel = [ln.split('=', 1)[1].split('#', 1)[0].strip()
           for ln in open(d / 'pml10' / 'DATA' / 'Par_file')
           if ln.split('=', 1)[0].strip() == 'NELEM_PML_THICKNESS']
    check(nel == ['10'], f'pml_elems = 10.0 written as {nel}')
    ## a whole seismos_every given as a float is written as an integer
    ## (it was written as 500.0 into NTSTEP_BETWEEN_OUTPUT_SEISMOS, #214),
    ## with the control that the integer gives the same
    for v in (500.0, np.float64(500.0), 500):
        deck_of(d, out='seis', sett=settings(seismos_every=v))
        got = sf.read_par(d / 'seis' / 'DATA' / 'Par_file')['NTSTEP_BETWEEN_OUTPUT_SEISMOS']
        check(got == '500', f'seismos_every = {v!r} written as {got}')
    ## a fraction was cut by the clamp without a word (500.5 wrote 500):
    ## it is refused naming it, before any file is written (#457)
    for v in (500.5, np.float64(500.5)):
        refused(lambda v=v: deck_of(d, out='seis_frac', sett=settings(seismos_every=v)),
                f'seismos_every = {v!r}', f'Settings.seismos_every = {v}: ', 'whole number')
        check(not (d / 'seis_frac').exists(), f'seismos_every = {v!r} wrote a deck')
    rows = [float(r) for r in json.loads((base / 'deck' / 'deck.json').read_text())['rows']]
    deck_of(d, out='same', sett=settings(nt=float(NT), rows=rows, zbot=(NZ - 1) * DZ,
                                         ppw_refuse=0.0, aspect_refuse=inf, msub_refuse=inf))
    check(data_files(d / 'same') == data_files(base / 'deck'),
          '[control] settings that work built another deck')
    ## an infinite limit builds, and deck.json recorded it as Infinity,
    ## which is not json: it records the text "inf" or "-inf", read back
    ## as the float, and a NaN can never be written (#458)
    def strict(path):
        def no(word):
            raise ValueError(word)
        try:
            return json.loads(Path(path).read_text(), parse_constant=no)
        except ValueError:
            return None
    deck_of(d, out='neg', sett=settings(ppw_refuse=-inf))
    for out, keys in (('same', {'aspect_refuse': 'inf', 'msub_refuse': 'inf'}),
                      ('neg', {'ppw_refuse': '-inf'})):
        js = strict(d / out / 'deck.json')
        check(js is not None, f'{out}: deck.json is not RFC 8259 json')
        if js is None:
            continue
        thr  = {'aspect_refuse': 'aspect_refuse', 'msub_refuse': 'm_refuse',
                'ppw_refuse': 'ppw_refuse'}
        back = sf._read_deck(d / out / 'deck.json')
        for k, text in keys.items():
            check(js['settings'][k] == text and js['resolution']['thresholds'][thr[k]] == text,
                  f'{out}: deck.json records {k} as {js["settings"][k]!r}, not {text!r}')
            check(back['settings'][k] == float(text)
                  and back['resolution']['thresholds'][thr[k]] == float(text),
                  f'{out}: {k} reads back as {back["settings"][k]!r}')
        check(back['settings']['title'] == js['settings']['title']
              and sf.deck_info(d / out)['ZTOP'] == js['ZTOP'],
              f'{out}: deck.json read back as {back["settings"]}')
    check(data_files(d / 'neg') == data_files(base / 'deck'),
          '[control] ppw_refuse = -inf built another deck')
    ## a NaN, which no Settings value can now be, is still recorded as
    ## the text "nan" and read back as the float
    (d / 'nan.json').write_text(sf._json_dumps({'settings': {'pml_elems': float('nan')}}))
    js = strict(d / 'nan.json')
    check(js is not None and js['settings']['pml_elems'] == 'nan'
          and math.isnan(sf._read_deck(d / 'nan.json')['settings']['pml_elems']),
          f'deck.json records a NaN as {js and js["settings"]["pml_elems"]!r}')
    ## a number given as text, as a json file or a shell gives it, is
    ## read as the number it spells, every number of Settings and an
    ## entry of rows among them (#465): the deck of the number, every
    ## DATA/ file the same, deck.json recording the number. the first
    ## five ended in python's TypeError, and nt = '900.0' in a ValueError
    texts = (('ppw_refuse', '2.5', 2.5), ('msub_warn', '40', 40), ('pad', '400', 400),
             ('seismos_every', '500', 500), ('courant', '0.5', 0.5), ('hx', '20', 20),
             ('dt', '0.001', 0.001), ('nt', '900', 900), ('nt', '900.0', 900.0),
             ('fpeak', '1e1', 10.0), ('pad_sem', '800', 800), ('pml_elems', '10', 10),
             ('zbot', ' 800 ', 800), ('ppw_warn', '5', 5), ('aspect_warn', '8.0', 8.0),
             ('aspect_refuse', '40', 40), ('msub_refuse', 'inf', inf),
             ('rows', ['10', 15, '15.0'], [10, 15, 15.0]))
    for i, (name, text, num) in enumerate(texts):
        try:
            deck_of(d, out=f'txt{i}', sett=settings(**{name: text}))
        except Exception as exc:
            check(False, f'Settings.{name} = {text!r}: {type(exc).__name__}: {exc}')
            continue
        deck_of(d, out=f'num{i}', sett=settings(**{name: num}))
        got = json.loads((d / f'txt{i}' / 'deck.json').read_text())['settings'][name]
        want = json.loads((d / f'num{i}' / 'deck.json').read_text())['settings'][name]
        check(data_files(d / f'txt{i}') == data_files(d / f'num{i}') and got == want,
              f'Settings.{name} = {text!r} did not build the deck of {num!r} (deck.json {got!r})')
    ## nt and dt as text agree with a wavelet's axis of those numbers
    write(d / 'wav1.rsf', ricker(DTS * np.arange(NT), FPEAK, 1.5 / FPEAK),
          [rsf.Axis(NT, DTS, 0.0, 't', 's')])
    for out, nt, dt in (('wav_txt', str(NT), str(DTS)), ('wav_num', NT, DTS)):
        try:
            deck_of(d, out=out, sett=settings(nt=nt, dt=dt), wav=d / 'wav1.rsf')
        except Exception as exc:
            check(False, f'nt = {nt!r}, dt = {dt!r} with wav=: {type(exc).__name__}: {exc}')
    check((d / 'wav_txt').exists() and data_files(d / 'wav_txt') == data_files(d / 'wav_num'),
          'nt and dt as text with wav= did not build the deck of the numbers')
    ## text that spells no number is refused in one sentence naming it,
    ## and text that spells a NaN as a NaN is, before any file is written
    for out, sett, needle in (('t_hx', settings(hx='twenty'), 'Settings.hx = twenty: '),
                              ('t_ppw', settings(ppw_warn='nan'), 'Settings.ppw_warn = nan: '),
                              ('t_pml', settings(pad=0.0, pml=False, pml_elems='nan'),
                               'Settings.pml_elems = nan: '),
                              ('t_rows', settings(rows=['10', 'x', '15']), 'Settings.rows = ')):
        refused(lambda sett=sett, out=out: deck_of(d, out=out, sett=sett), out, needle)
        check(not (d / out).exists(), f'{out} wrote a deck')
    ## a flag given as text is read as the flag it spells, in any case;
    ## python's truth read any text but the empty as True, so pml =
    ## 'false' built a C-PML deck and deck.json recorded the text. other
    ## text is refused naming it, before any file is written (after #465)
    ref = {}
    for name in ('pml', 'resolution'):
        for flag in (True, False):
            ref[name, flag] = f'flag_{name}_{flag}'
            deck_of(d, out=ref[name, flag], sett=settings(**{name: flag}))
    flags = (('pml', 'false', False), ('pml', 'False', False), ('pml', ' NO ', False),
             ('pml', 'off', False), ('pml', '0', False), ('pml', 'true', True),
             ('pml', 'Yes', True), ('pml', 'ON', True), ('pml', '1', True),
             ('resolution', 'false', False), ('resolution', 'TRUE', True))
    for i, (name, text, flag) in enumerate(flags):
        deck_of(d, out=f'flag{i}', sett=settings(**{name: text}))
        got = json.loads((d / f'flag{i}' / 'deck.json').read_text())['settings'][name]
        check(data_files(d / f'flag{i}') == data_files(d / ref[name, flag]) and got is flag,
              f'Settings.{name} = {text!r} did not build the deck of {flag} (deck.json {got!r})')
    for i, (name, text) in enumerate((('pml', 'maybe'), ('pml', ''), ('resolution', 'nope'))):
        refused(lambda name=name, text=text, i=i: deck_of(d, out=f'flagx{i}',
                                                          sett=settings(**{name: text})),
                f'Settings.{name} = {text!r}', f'Settings.{name} = {text!r}: ', 'a flag')
        check(not (d / f'flagx{i}').exists(), f'Settings.{name} = {text!r} wrote a deck')
    ## a factor that is not finite, a float or a Fortran literal, was
    ## written into SOURCE as factor = nan: it is refused naming it,
    ## before any file is written (#467)
    for i, v in enumerate((nan, inf, -inf, np.float64(nan), 'nan', 'Inf', '-Infinity', '1.d999')):
        refused(lambda v=v, i=i: deck_of(d, out=f'fac{i}', sett=settings(factor=v)),
                f'Settings.factor = {v!r}', f'Settings.factor = {v}: ', 'finite')
        check(not (d / f'fac{i}').exists(), f'Settings.factor = {v!r} wrote a deck')
    ## the controls: the default's literal builds the deck of test_deck,
    ## and a finite float and another literal build
    deck_of(d, out='fac_lit', sett=settings(factor='1.d9'))
    check(data_files(d / 'fac_lit') == data_files(base / 'deck'),
          '[control] factor = 1.d9 built another deck than the default')
    for out, v, text in (('fac_f', 2.5e9, '2500000000.0'), ('fac_d', '2.5D+09', '2.5D+09')):
        deck_of(d, out=out, sett=settings(factor=v))
        got = [ln.split('=', 1)[1].split('#', 1)[0].strip()
               for ln in open(d / out / 'DATA' / 'SOURCE') if ln.split('=', 1)[0].strip() == 'factor']
        check(got == [text], f'[control] factor = {v!r} written as {got}')
    ## a factor of zero was taken as not given and replaced by the
    ## default without a word: it is written as zero, with one warning
    ## line, as a number or a literal; None or blank text is not given
    ## and builds the default's deck without the warning (after #467)
    for i, (v, text) in enumerate(((0, '0'), (0.0, '0.0'), (np.float64(-0.0), '-0.0'),
                                   ('0.d0', '0.d0'), (None, '1.d9'), ('', '1.d9'))):
        log = Log()
        deck_of(d, out=f'fac0_{i}', sett=settings(factor=v), log=log)
        got  = [ln.split('=', 1)[1].split('#', 1)[0].strip()
                for ln in open(d / f'fac0_{i}' / 'DATA' / 'SOURCE')
                if ln.split('=', 1)[0].strip() == 'factor']
        warn = [ln for ln in log.lines if 'zero amplitude' in ln]
        zero = text != '1.d9'
        check(got == [text] and len(warn) == int(zero)
              and all(ln.startswith('warning, factor: Settings.factor = ') for ln in warn),
              f'factor = {v!r} written as {got}, warned {warn}')
        if not zero:
            check(data_files(d / f'fac0_{i}') == data_files(base / 'deck'),
                  f'[control] factor = {v!r} built another deck than the default')
    ## a flag given as factor, python's or numpy's, was written into
    ## SOURCE as the text True or False: it is refused naming it, before
    ## any file is written (after #467)
    for i, v in enumerate((True, False, np.True_, np.False_)):
        refused(lambda v=v, i=i: deck_of(d, out=f'facb{i}', sett=settings(factor=v)),
                f'Settings.factor = {v!r}', f'Settings.factor = {v}: ', 'not a flag')
        check(not (d / f'facb{i}').exists(), f'Settings.factor = {v!r} wrote a deck')


def soft(d, vs, fpeak, hx, water=300.0, dz=20.0, nz=51, nx=121, dx=20.0):
    '''a two-layer model whose solid shear speed sets the resolution.'''
    d.mkdir(parents=True, exist_ok=True)
    zz = (np.arange(nz) * dz)[:, None] + np.zeros((1, nx))
    k  = (zz >= water).astype(int)
    grid = [rsf.Axis(nx, dx, 0.0, 'x', 'm'), rsf.Axis(nz, dz, 0.0, 'z', 'm')]
    for nm, vals, u in (('vp', [1500.0, 1800.0], 'm/s'), ('vs', [0.0, vs], 'm/s'),
                        ('rho', [1000.0, 1900.0], 'kg/m3')):
        write(d / f'{nm}.rsf', np.choose(k, vals), grid, {'unit': u})
    write(d / 'horizons.rsf', np.full((1, nx), water),
          [rsf.Axis(nx, dx, 0.0, 'x', 'm'), rsf.Axis(1, 1.0, 0.0, 'horizon')], dtype='float64')
    points(d / 'sou.rsf', [[400.0, 20.0]], 'source')
    points(d / 'rec.rsf', np.column_stack([500.0 + 50.0 * np.arange(10), np.full(10, water + 10)]),
           'receiver')
    return dict(fpeak=fpeak, nt=400, dt=0.001, hx=hx, pad=400.0)


def test_resolution(tmp):
    ## the guard reports only on a good deck: resolution=False changes no byte
    a, b = tmp / 'r_on', tmp / 'r_off'
    kw = soft(a, 900.0, 10.0, 20.0)
    soft(b, 900.0, 10.0, 20.0)
    deck_of(a, sett=sf.Settings(**kw), aniso=False)
    deck_of(b, sett=sf.Settings(**kw, resolution=False), aniso=False)
    check(data_files(a / 'deck') == data_files(b / 'deck'), 'resolution=False changed the deck')
    ## 4 points per wavelength warns and builds; 2 refuses; the override builds, loudly
    w   = tmp / 'r_warn'
    log = Log()
    deck_of(w, sett=sf.Settings(**soft(w, 600.0, 12.0, 20.0)), aniso=False, log=log)
    check(log.has('warning, resolution') and log.has('layer 1'), f'no warning: {log.lines}')
    r  = tmp / 'r_refuse'
    kw = soft(r, 300.0, 12.0, 20.0)
    refuses(lambda: deck_of(r, sett=sf.Settings(**kw), aniso=False),
            '2 points per wavelength', 'GLL points per minimum wavelength')
    log = Log()
    deck_of(r, sett=sf.Settings(**kw, resolution=False), aniso=False, log=log)
    check(log.has('not refused'), 'the override did not say so')
    ## a flat layer whose element is taller than wide is short of rows,
    ## not of hx: three rows of 100 m in 300 m of water at hx 20
    w   = tmp / 'r_rows'
    log = Log()
    deck_of(w, sett=sf.Settings(**dict(soft(w, 900.0, 10.0, 20.0), rows=[3, 2], ppw_refuse=0.0,
                                       aspect_refuse=1e9)), aniso=False, log=log)
    check(log.has('layer 0 (water): only 2.40 GLL points') and log.has('give the layer more rows or lower fpeak')
          and not log.has('layer 0 (water): only 2.40 GLL points per minimum wavelength (vmin 1500 m/s, '
                          'lambda_min 60 m at 25 Hz): dispersion at the Ricker\'s shoulder; refine hx'),
          f'the cure for rows that are short: {log.lines}')
    ## the control: elements as tall as wide, short of hx, say refine hx
    w   = tmp / 'r_hx'
    log = Log()
    deck_of(w, sett=sf.Settings(**dict(soft(w, 600.0, 12.0, 20.0))), aniso=False, log=log)
    check(log.has('refine hx or lower fpeak'), f'[control] the cure for hx: {log.lines}')
    ## the sub-step refusal names the layer whose Courant step binds DT:
    ## the solid (vp 1800 m/s) on the same 20 m elements as the water
    s = tmp / 'r_msub'
    refuses(lambda: deck_of(s, sett=sf.Settings(**dict(soft(s, 900.0, 10.0, 20.0), msub_refuse=1)),
                            aniso=False),
            'the sub-step refusal', 'layer 1 (iso) binds the step (Courant length 20 m, '
            'min(hx, its shortest element), vmax 1800 m/s)')
    ## a degenerate element: a 0.1 m water layer on 5 m elements
    t  = tmp / 'r_thin'
    kw = soft(t, 900.0, 10.0, 5.0, water=0.1, dz=0.25, nz=401, nx=201, dx=5.0)
    refuses(lambda: deck_of(t, sett=sf.Settings(**kw), aniso=False),
            'an aspect ratio of 50:1', 'aspect ratio')


def sloping(d, top=60.0, bot=600.0, nx=61, nz=51, h=20.0):
    '''a two-layer model whose sea floor deepens from top to bot across
    it, so the water's elements grow with it.'''
    d.mkdir(parents=True, exist_ok=True)
    x     = np.arange(nx) * h
    floor = top + (bot - top) * x / x[-1]
    k     = ((np.arange(nz) * h)[:, None] >= floor[None, :]).astype(int)
    grid  = [rsf.Axis(nx, h, 0.0, 'x', 'm'), rsf.Axis(nz, h, 0.0, 'z', 'm')]
    for nm, vals, u in (('vp', [1500.0, 3000.0], 'm/s'), ('vs', [0.0, 1700.0], 'm/s'),
                        ('rho', [1000.0, 2200.0], 'kg/m3')):
        write(d / f'{nm}.rsf', np.choose(k, vals), grid, {'unit': u})
    write(d / 'horizons.rsf', floor[None, :],
          [rsf.Axis(nx, h, 0.0, 'x', 'm'), rsf.Axis(1, 1.0, 0.0, 'horizon')], dtype='float64')
    points(d / 'sou.rsf', [[100.0, 20.0]], 'source')
    points(d / 'rec.rsf', [[300.0, 10.0]], 'receiver')
    return dict(fpeak=10.0, nt=500, dt=0.001, hx=h, pad=200.0)


def test_relief(tmp):
    ## a layer's rows are spread over its thickness at every x, so its
    ## tallest elements set the resolution and its shortest the time
    ## step (#140). three rows of water over a sea floor from 60 m to
    ## 600 m: 200 m elements, 1.2 points of the water's 60 m wavelength
    r  = tmp / 'relief'
    kw = sloping(r)
    refuses(lambda: deck_of(r, sett=sf.Settings(**kw, rows=[3, 10]), aniso=False),
            '200 m elements in 600 m of water', 'layer 0 (water): 1.20 GLL points')
    deck = deck_of(r, sett=sf.Settings(**kw, rows=[3, 10], resolution=False), aniso=False)[0]
    wat, sol = deck['resolution']['layers']
    check(abs(wat['hz'] - 20.0) < 1e-9 and abs(wat.get('hz_max', 0.0) - 200.0) < 1e-9
          and abs(wat['h_eff'] - 200.0) < 1e-9 and abs(wat['ppw'] - 1.2) < 1e-9
          and abs(wat['aspect'] - 10.0) < 1e-9,
          f'the water under relief: {wat}')
    ## the bottom layer, from the sea floor down to the flat bottom at 1000 m
    check(abs(sol['hz'] - 40.0) < 1e-9 and abs(sol.get('hz_max', 0.0) - 94.0) < 1e-9
          and abs(sol['ppw'] - (sf.NGLL - 1) * 68.0 / 94.0) < 1e-9
          and abs(sol['aspect'] - 4.7) < 1e-9,
          f'the bottom layer under relief: {sol}')
    res = deck['resolution']
    check(res['ppw_min_layer'] == 0 and abs(res['ppw_min'] - 1.2) < 1e-9
          and abs(res['aspect_max'] - 10.0) < 1e-9,
          f'the binding layer under relief: {res["ppw_min_layer"]}, {res["ppw_min"]}')
    ## twelve rows: 5 m to 50 m elements. the tallest warn (4.8 points),
    ## the shortest set the Courant step
    log  = Log()
    deck = deck_of(r, out='deck12', sett=sf.Settings(**kw, rows=[12, 10]), aniso=False, log=log)[0]
    wat  = deck['resolution']['layers'][0]
    check(log.has('warning, resolution: layer 0 (water): only 4.80 GLL points')
          and abs(wat['aspect'] - 4.0) < 1e-9, f'no warning for 50 m elements: {log.lines}')
    want = sf.COURANT * sf.GLL_GAP * 5.0 / 1500.0
    check(abs(deck['dt_suggested'] - want) < 1e-15,
          f'the Courant step {deck["dt_suggested"]} is not the 5 m elements\' {want}')
    ## rows left out are about one per hx where each layer is thickest:
    ## 30 rows of water, 20 m elements at the deep end and 2 m at the
    ## shallow one. taken where it is thinnest they were 3 rows, and
    ## that deck was refused as above (Aaron Girard's review of pull
    ## request 8 of m8r_specfem2d)
    log  = Log()
    deck = deck_of(r, out='deck_auto', sett=sf.Settings(**kw), aniso=False, log=log)[0]
    wat  = deck['resolution']['layers'][0]
    check(deck['rows'][0] == 30 and abs(wat['hz_max'] - 20.0) < 1e-9 and abs(wat['hz'] - 2.0) < 1e-9
          and abs(wat['ppw'] - 12.0) < 1e-9 and not log.has('warning, rows'),
          f'the default rows under relief: {deck["rows"]}, {wat}')
    ## where those rows would be refused and the thinnest point's would
    ## not, the thinnest point's are kept, with a warning, and the deck
    ## is the one they build by hand: 5 m to 300 m of water at 1 Hz and
    ## dt 0.002 s, whose 15 rows are 0.33 m (60:1) at the shallow end,
    ## and the slope above at 2 Hz and dt 0.025 s, whose 30 rows take
    ## 218 solver steps per sample (Aaron Girard's review of gabbro pull
    ## request 209)
    for nm, top, bot, fp, dts, want, why in (
            ('a', 5.0, 300.0, 1.0, 0.002, [1, 35], 'aspect ratio 60:1'),
            ('b', 60.0, 600.0, 2.0, 0.025, [3, 20], '218 solver steps')):
        k    = tmp / f'relief_keep_{nm}'
        kk   = dict(sloping(k, top=top, bot=bot), fpeak=fp, dt=dts)
        log  = Log()
        deck = deck_of(k, sett=sf.Settings(**kk), aniso=False, log=log)[0]
        deck_of(k, out='by_hand', sett=sf.Settings(**kk, rows=want), aniso=False)
        check(deck['rows'] == want and log.has('warning, rows: rows=') and log.has(why)
              and data_files(k / 'deck') == data_files(k / 'by_hand'),
              f'rows kept where the new ones are refused ({nm}): {deck["rows"]}, {log.lines}')
    ## the control: refused under both rules, the deck is refused with
    ## the new rows, whose 2 m elements bind the step
    refuses(lambda: deck_of(r, out='deck_both', sett=sf.Settings(**kw, msub_refuse=1),
                            aniso=False),
            'refused under both rules', 'Courant length 2 m')
    ## the control: the same rows over a flat sea floor at 60 m are 20 m
    ## elements at 12 points, one height, and build
    c    = tmp / 'relief_flat'
    kw   = sloping(c, bot=60.0)
    deck = deck_of(c, sett=sf.Settings(**kw, rows=[3, 10]), aniso=False)[0]
    wat  = deck['resolution']['layers'][0]
    check(wat['hz'] == wat.get('hz_max') == 20.0 and abs(wat['ppw'] - 12.0) < 1e-9
          and abs(wat['aspect'] - 1.0) < 1e-9,
          f'[control] a flat sea floor under the same rows: {wat}')


def test_curve_pinch(tmp):
    ## the mesher's curves are sampled at 10 m on a 20 m grid: the
    ## second horizon meets the sea floor at x = 610 m alone, between
    ## two columns, where the grid's own check sees 10 m of layer. the
    ## two solid layers are one material, so the grid agrees with any
    ## second horizon and only the thickness can refuse
    d = tmp / 'pinch'
    three_layer(d)
    zz = (np.arange(NZ) * DZ)[:, None] + np.zeros((1, NX))
    for i, (nm, u) in enumerate((('vp', 'm/s'), ('vs', 'm/s'), ('rho', 'kg/m3'))):
        write(d / f'{nm}.rsf', np.where(zz >= WATER, LAYERS[2][i], LAYERS[0][i]),
              [rsf.Axis(NX, DX, 0.0, 'x', 'm'), rsf.Axis(NZ, DZ, 0.0, 'z', 'm')], {'unit': u})
    cx  = np.arange(2 * NX - 1) * (DX / 2)
    mid = np.maximum(WATER, MID - (MID - WATER) * np.clip(1.0 - np.abs(cx - 610.0) / 300.0, 0.0, 1.0))
    write(d / 'horizons.rsf', np.vstack([np.full(cx.size, WATER), mid]),
          [rsf.Axis(cx.size, DX / 2, 0.0, 'x', 'm'), rsf.Axis(2, 1.0, 0.0, 'horizon')],
          dtype='float64')
    refused(lambda: deck_of(d, sett=settings(rows=[10, 15, 15], resolution=False), aniso=False),
            'a pinch-out between columns', 'layer 1', "samples of the mesher's curves",
            'x = 610 m')


def test_curve_thickness(tmp, base):
    ## a layer's thickness is measured on the mesher's curves, not at the
    ## grid's columns (#212): the second horizon sampled at 5 m on the
    ## 20 m grid rises 200 m at x = 750 m alone, between the columns at
    ## 740 m and 760 m, so the sediment is 100 m to 300 m thick there and
    ## the basement 300 m to 500 m, where the columns saw 300 m of each
    d  = tmp / 'thick'
    three_layer(d)
    cx = np.arange(4 * (NX - 1) + 1) * (DX / 4)
    hm = np.full(cx.size, MID)
    hm[np.argmin(np.abs(cx - 750.0))] = MID - 200.0
    write(d / 'horizons.rsf', np.vstack([np.full(cx.size, WATER), hm]),
          [rsf.Axis(cx.size, DX / 4, 0.0, 'x', 'm'), rsf.Axis(2, 1.0, 0.0, 'horizon')],
          dtype='float64')
    zbot = (NZ - 1) * DZ
    for rows in (None, [10, 15, 15]):
        deck = deck_of(d, out=f'deck_{rows is None}', sett=settings(rows=rows))[0]
        lays = deck['model']['layers']
        rep  = {r['layer']: r for r in deck['resolution']['layers']}
        want = {0: (WATER, WATER), 1: (100.0, MID - WATER), 2: (zbot - MID, zbot - MID + 200.0)}
        for k, (lo, hi) in want.items():
            n   = deck['rows'][k]
            cfl = lays[k]['vmax'] * deck['DT'] / (sf.GLL_GAP * min(deck['hx'], lo / n))
            check(abs(rep[k]['hz'] - lo / n) < 1e-9 and abs(rep[k]['hz_max'] - hi / n) < 1e-9
                  and cfl <= sf.COURANT * (1 + 1e-9)
                  and (k == 2 or (lays[k]['thick_min'], lays[k]['thick_max']) == (lo, hi)),
                  f'layer {k} on the mesher\'s curves, rows {deck["rows"]}: hz {rep[k]["hz"]} to '
                  f'{rep[k]["hz_max"]} for {lo / n} to {hi / n}, Courant number {cfl:.3f}')
    ## the control: the same horizons flat at 5 m give the heights of
    ## the deck of test_deck, its horizons at the grid's 20 m
    hm[:] = MID
    write(d / 'horizons.rsf', np.vstack([np.full(cx.size, WATER), hm]),
          [rsf.Axis(cx.size, DX / 4, 0.0, 'x', 'm'), rsf.Axis(2, 1.0, 0.0, 'horizon')],
          dtype='float64')
    flat = deck_of(d, out='flat')[0]
    grid = json.loads((base / 'deck' / 'deck.json').read_text())
    check(flat['resolution']['layers'] == grid['resolution']['layers']
          and flat['rows'] == grid['rows'] and flat['DT'] == grid['DT'],
          '[control] flat horizons at 5 m built other elements than at 20 m')


def test_tomo_extent(tmp):
    ## the depth range of tomo_file.xyz is taken on the mesher's curves,
    ## as a layer's thickness is (#212, #464): the second horizon sampled
    ## at 5 m on the 20 m grid moves 280 m at x = 750 m alone, between
    ## the columns at 740 m and 760 m. up, it is the top of a tomographic
    ## basement; down, the bottom of a tomographic sediment over a
    ## homogeneous basement. either way the layer reaches 80 m past the
    ## margin of rows the columns gave the file
    cx = np.arange(4 * (NX - 1) + 1) * (DX / 4)
    at = np.argmin(np.abs(cx - 750.0))

    def model(d, tomo, move):
        three_layer(d)
        for nm in ('vp', 'vs'):
            a, ax, _ = read(d / f'{nm}.rsf')
            a[tomo] += 0.5 * np.arange(NX)[None, :]
            write(d / f'{nm}.rsf', a, ax, {'unit': 'm/s'})
        hm     = np.full(cx.size, MID)
        hm[at] = MID + move
        write(d / 'horizons.rsf', np.vstack([np.full(cx.size, WATER), hm]),
              [rsf.Axis(cx.size, DX / 4, 0.0, 'x', 'm'), rsf.Axis(2, 1.0, 0.0, 'horizon')],
              dtype='float64')

    def tomo_file(d, out):
        deck = deck_of(d, out=out, sett=settings(rows=[10, 15, 15]), aniso=False)[0]
        rows = (d / out / 'DATA' / 'tomo_file.xyz').read_text().splitlines()
        return deck, [float(v) for v in rows[0].split()], np.loadtxt(rows[4:])

    rise = tmp / 'tomo_rise'
    model(rise, np.s_[int(MID / DZ):, :], -280.0)
    deck, head, nodes = tomo_file(rise, 'deck')
    reach = deck['ZTOP'] - (MID - 280.0)            # z_sem of the basement's highest point
    check(head[3] >= reach + sf.TOMO_MARGIN * DZ - 1e-9,
          f'a basement rising 280 m between two columns: tomo_file.xyz reaches z_sem '
          f'{head[3]:g} m, the basement {reach:g} m, the margin {sf.TOMO_MARGIN} rows')
    ## a node above the basement's top at a column takes the column's
    ## first tomographic sample, as the nodes the columns gave did
    vp, _, _ = read(rise / 'vp.rsf')
    i740 = int(740.0 / DX)
    up   = nodes[(nodes[:, 0] == 740.0) & (nodes[:, 1] > deck['ZTOP'] - MID)]
    check(up.size and np.all(np.abs(up[:, 2] - vp[int(MID / DZ), i740]) < 1e-3),
          f'the nodes above the basement at x = 740 m do not hold its first sample '
          f'{vp[int(MID / DZ), i740]:g}: {np.unique(up[:, 2]) if up.size else "none"}')
    dip = tmp / 'tomo_dip'
    model(dip, np.s_[int(WATER / DZ):int(MID / DZ), :], 280.0)
    deck, head, _ = tomo_file(dip, 'deck')
    reach = deck['ZTOP'] - (MID + 280.0)            # z_sem of the sediment's lowest point
    check(head[1] <= reach - sf.TOMO_MARGIN * DZ + 1e-9 or head[1] == 0.0,
          f'a sediment dipping 280 m between two columns: tomo_file.xyz reaches z_sem '
          f'{head[1]:g} m, the sediment {reach:g} m')
    ## the control: the horizon flat at 5 m gives the tomo_file.xyz of
    ## the horizon at the grid's 20 m
    model(rise, np.s_[int(MID / DZ):, :], 0.0)
    tomo_file(rise, 'flat5')
    write(rise / 'horizons.rsf', np.vstack([np.full(NX, WATER), np.full(NX, MID)]),
          [rsf.Axis(NX, DX, 0.0, 'x', 'm'), rsf.Axis(2, 1.0, 0.0, 'horizon')], dtype='float64')
    tomo_file(rise, 'flat20')
    check(data_files(rise / 'flat5')['tomo_file.xyz'] == data_files(rise / 'flat20')['tomo_file.xyz'],
          '[control] a flat horizon at 5 m wrote another tomo_file.xyz than at 20 m')


def tree(deck):
    '''every file under a deck folder, its bytes by path.'''
    return {str(f.relative_to(deck)): f.read_bytes() for f in sorted(Path(deck).rglob('*'))
            if f.is_file()}


def test_refused_writes_nothing(tmp):
    ## a refused deck writes nothing, and a folder that held a deck holds
    ## it still, its files and its deck.json in agreement: interfaces.dat,
    ## tomo_file.xyz and STATIONS were written before the resolution, the
    ## receiver and the source checks (#211). the basement is a gradient,
    ## a tomographic layer, so tomo_file.xyz is written
    d  = tmp / 'nothing'
    three_layer(d)
    zz = (np.arange(NZ) * DZ)[:, None] + np.zeros((1, NX))
    vp = np.where(zz >= MID, 2400.0 + 0.5 * (zz - MID),
                  np.where(zz >= WATER, LAYERS[1][0], LAYERS[0][0]))
    write(d / 'vp.rsf', vp, [rsf.Axis(NX, DX, 0.0, 'x', 'm'), rsf.Axis(NZ, DZ, 0.0, 'z', 'm')],
          {'unit': 'm/s'})
    deck_of(d, out='kept')
    was = tree(d / 'kept')
    check('DATA/tomo_file.xyz' in was and 'DATA/STATIONS' in was,
          f'[control] the tomographic deck\'s files: {sorted(was)}')
    rec = REC.copy()
    rec[0] = (5000.0, 10.0)
    for out, what, sett, sou, rc, needle in (
            ('res', 'its resolution', settings(fpeak=40.0), [[300.0, 10.0]], REC,
             'under-resolved'),
            ('rec', 'a receiver', settings(), [[300.0, 10.0]], rec, 'a receiver lies outside'),
            ('sou', 'the source', settings(), [[5000.0, 10.0]], REC, 'the source (5000, 10)'),
            ('shots', 'its second shot\'s source', settings(), [[300.0, 10.0], [5000.0, 10.0]],
             REC, 'the source (5000, 10)')):
        points(d / 'sou.rsf', sou, 'source')
        points(d / 'rec.rsf', rc, 'receiver')
        refuses(lambda out=out, sett=sett: deck_of(d, out=out, sett=sett),
                f'a deck refused for {what}', needle)
        check(not (d / out).exists(), f'a deck refused for {what} wrote {sorted(tree(d / out))}')
        ## the folder that holds a deck, rebuilt with the receivers 50 m
        ## deeper and refused, holds it still
        points(d / 'rec.rsf', rc + np.array([0.0, 50.0]), 'receiver')
        refuses(lambda sett=sett: deck_of(d, out='kept', sett=sett),
                f'a rebuild refused for {what}', needle)
        now = tree(d / 'kept')
        check(now == was, f'a rebuild refused for {what} changed '
              f'{sorted(k for k in set(now) | set(was) if now.get(k) != was.get(k))}')



def test_rebuild_stale(tmp):
    ## a rebuild into a folder that holds a deck left the earlier deck's
    ## tomo_file.xyz or stf.txt in DATA/ under a deck.json that records
    ## none: the files of the bridge's own set the new deck does not
    ## write are removed, every other file is kept, and a refused
    ## rebuild still removes nothing (#459)
    d  = tmp / 'stale'
    three_layer(d)
    deck_of(d, out='fresh')
    fresh = data_files(d / 'fresh')
    zz = (np.arange(NZ) * DZ)[:, None] + np.zeros((1, NX))
    vp = np.where(zz >= MID, 2400.0 + 0.5 * (zz - MID),
                  np.where(zz >= WATER, LAYERS[1][0], LAYERS[0][0]))
    ax = [rsf.Axis(NX, DX, 0.0, 'x', 'm'), rsf.Axis(NZ, DZ, 0.0, 'z', 'm')]
    t  = DTS * np.arange(NT)
    write(d / 'wav.rsf', ricker(t, FPEAK, 1.5 / FPEAK), [rsf.Axis(NT, DTS, 0.0, 't', 's')])
    for name, first in (('tomo_file.xyz', 'a tomographic deck'), ('stf.txt', 'a wavelet\'s deck')):
        out = 'tomo' if name == 'tomo_file.xyz' else 'wav'
        three_layer(d)
        if out == 'tomo':
            write(d / 'vp.rsf', vp, ax, {'unit': 'm/s'})
            deck_of(d, out=out)
        else:
            deck_of(d, out=out, sett=settings(nt=None, dt=None), wav=d / 'wav.rsf')
        (d / out / 'DATA' / 'notes.txt').write_text('kept\n')
        (d / out / 'notes.txt').write_text('kept\n')
        check(name in data_files(d / out), f'[control] {first} writes {name}')
        ## refused (a receiver outside the box), it removes nothing
        three_layer(d)
        was = tree(d / out)
        points(d / 'rec.rsf', [[5000.0, 10.0]], 'receiver')
        refuses(lambda out=out: deck_of(d, out=out), f'{first} rebuilt and refused',
                'a receiver lies outside')
        check(tree(d / out) == was, f'{first} rebuilt and refused changed its folder')
        ## rebuilt as the homogeneous deck with the solver's Ricker
        three_layer(d)
        deck_of(d, out=out)
        now = data_files(d / out)
        kept = now.pop('notes.txt', None)
        check(now == fresh, f'{first} rebuilt holds {sorted(now)}, not {sorted(fresh)}')
        check(kept == b'kept\n' and (d / out / 'notes.txt').read_text() == 'kept\n',
              f'{first} rebuilt removed a file not its own')
        dj = json.loads((d / out / 'deck.json').read_text())
        check(dj['tomo_file'] is False and dj['source']['stf'] == 'ricker',
              f'{first} rebuilt records {dj["tomo_file"]}, {dj["source"]["stf"]}')
    ## a folder that holds no deck keeps a file of those names
    (d / 'own' / 'DATA').mkdir(parents=True)
    (d / 'own' / 'DATA' / 'stf.txt').write_text('mine\n')
    deck_of(d, out='own')
    check((d / 'own' / 'DATA' / 'stf.txt').read_text() == 'mine\n',
          '[control] a folder with no deck lost its own stf.txt')
    ## every name a deck of this suite writes is in the bridge's set
    names = {f.name for f in tmp.rglob('DATA/*') if f.is_file()} - {'notes.txt'}
    check(names <= set(getattr(sf, 'DATA_FILES', ())),
          f'DATA/ files {sorted(names)} not all in the bridge\'s set')


def test_paths(tmp, base):
    ## a (z, x)-labelled model builds the same deck as the (x, z) one
    zx = tmp / 'zx'
    three_layer(zx, zx=True)
    lz = Log()
    deck_of(zx, log=lz)
    check(data_files(zx / 'deck') == data_files(base / 'deck'),
          'the (z, x) model built another deck')
    check(not lz.has('warning, axes'), f'the labelled (z, x) model warned: {lz.lines}')
    ## the control: the same bytes unlabelled are read as (x, z) and do not build that deck
    nl = tmp / 'zx_nolabel'
    three_layer(nl, zx=True, no_labels=True)
    ln = Log()
    try:
        deck_of(nl, log=ln)
        same = data_files(nl / 'deck') == data_files(base / 'deck')
    except sf.Specfem2dError:
        same = False
    check(not same, '[control] the unlabelled (z, x) bytes built the (x, z) deck')
    ## and they are warned about, one line per file naming it and the order taken (#375)
    warn = [s for s in ln.lines if s.startswith('warning, axes: ')]
    keys = ('vp', 'vs', 'rho', 'eps', 'delta', 'theta')
    check(len(warn) == len(keys)
          and all(f'{k} ({nl / (k + ".rsf")}): unlabelled axes and no axes=, taken as n1 = x, '
                  f'n2 = z' in s and 'label the axes' in s and 'axes=zx' in s
                  for k, s in zip(keys, warn)),
          f'the unlabelled (z, x) model\'s warnings: {warn}')
    ## with axes=zx the same bytes build the (x, z) deck, and there is no warning
    la = Log()
    deck_of(nl, out='axes', axes='zx', log=la)
    check(data_files(nl / 'axes') == data_files(base / 'deck'),
          'the unlabelled (z, x) model read with axes=zx built another deck')
    check(not la.has('warning, axes'), f'axes=zx warned: {la.lines}')
    ## the warning is on stderr when no log is given
    import contextlib
    import io
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        try:
            sf.read_model(nl / 'vp.rsf', nl / 'vs.rsf', nl / 'rho.rsf')
        except sf.Specfem2dError:
            pass
    check(f'[specfem2d] warning, axes: vp ({nl / "vp.rsf"}): ' in err.getvalue(),
          f'no warning on stderr: {err.getvalue()!r}')
    ## wav= writes the external source, verbatim, factor 1
    wv = tmp / 'wav'
    three_layer(wv)
    t = DTS * np.arange(NT)
    write(wv / 'wav.rsf', ricker(t, FPEAK, 1.5 / FPEAK), [rsf.Axis(NT, DTS, 0.0, 't', 's')])
    deck = deck_of(wv, sett=settings(nt=None, dt=None), wav=wv / 'wav.rsf')[0]
    src  = sf.read_par(wv / 'deck' / 'DATA' / 'SOURCE')
    stf  = np.loadtxt(wv / 'deck' / 'DATA' / 'stf.txt')
    check(src['time_function_type'] == '8' and src['name_of_source_file'] == './DATA/stf.txt'
          and src['factor'] == sf.FACTOR_WAV, 'the external source keys')
    check(stf.shape == (deck['NSTEP'], 2) and abs(stf[0, 0] + 1.5 / FPEAK) < 1e-9,
          f'stf.txt {stf.shape} does not start at -t0')
    m = deck['sample']
    check(np.abs(stf[::m, 1] - ricker(t, FPEAK, 1.5 / FPEAK)).max() < 1e-6,
          'stf.txt does not hold the wavelet on the output samples')
    refuses(lambda: deck_of(wv, sett=settings(nt=NT + 1, dt=None), wav=wv / 'wav.rsf'),
            'nt against the wavelet', 'disagree with the wavelet')
    ## two shots, two sub-decks, each with its own source
    ts = tmp / 'shots'
    three_layer(ts)
    points(ts / 'sou.rsf', [[300.0, 10.0], [600.0, 10.0]], 'source')
    decks = deck_of(ts)
    xs = [sf.fortran_float(sf.read_par(ts / 'deck' / f'shot{k:04d}' / 'DATA' / 'SOURCE')['xs'])
          for k in (0, 1)]
    check(len(decks) == 2 and abs(xs[1] - xs[0] - 300.0) < 1e-9, f'two shots: xs {xs}')
    check([p.name for p in sf.shot_dirs(ts / 'deck')] == ['shot0000', 'shot0001'],
          'shot_dirs')


def ricker(t, f, t0):
    '''the textbook Ricker, a positive peak at t0.'''
    a = (math.pi * f * (t - t0)) ** 2
    return (1.0 - 2.0 * a) * np.exp(-a)


## ---------------------------------------------------------------- install and run

STAND_IN = '''#!/bin/sh
## a stand-in {prog}: it records that it ran and, as the solver,
## writes seismograms of the deck's size and the solver's closing line
echo "{prog} ran in $PWD"
[ "{prog}" = "xspecfem2D" ] || exit 0
{fail}
python3 - <<'PY'
import numpy as np
def key(f, k):
    for line in open(f):
        s = line.split('#', 1)[0]
        if '=' in s and s.split('=', 1)[0].strip() == k:
            return s.split('=', 1)[1].strip()
nstep = int(key('DATA/Par_file', 'NSTEP'))
m     = int(key('DATA/Par_file', 'NTSTEP_BETWEEN_OUTPUT_SAMPLE'))
nrec  = sum(1 for line in open('DATA/STATIONS') if line.split())
for i, name in enumerate(('Up_file_single_p.bin', 'Ux_file_single_v.bin', 'Uz_file_single_v.bin')):
    a = np.arange(nrec * (nstep // m), dtype='<f4').reshape(nrec, -1) + 1000.0 * i
    a.tofile('OUTPUT_FILES/' + name)
PY
echo "Total number of time steps done: $(date +%s)"
'''


def stand_in(tmp, fail=False):
    b = tmp / ('fakebin_fail' if fail else 'fakebin')
    b.mkdir(exist_ok=True)
    for prog in sf.PROGRAMS:
        p = b / prog
        p.write_text(STAND_IN.format(prog=prog, fail='echo boom; exit 3' if fail else ''))
        p.chmod(0o755)
    return b


def test_install_and_run(tmp, base):
    ## the runner's environment without any SPECFEM setting: a stand-in
    ## runs this python, which may need LD_LIBRARY_PATH to load
    env = {k: v for k, v in os.environ.items() if not k.startswith('SPECFEM')}
    refuses(lambda: sf.Install.resolve(env=env), 'no SPECFEM2D_BIN', 'set SPECFEM2D_BIN')
    empty = tmp / 'empty_bin'
    empty.mkdir()
    refuses(lambda: sf.Install.resolve(env=dict(env, SPECFEM2D_BIN=str(empty))),
            'no programs', 'holds no executable')
    b = stand_in(tmp)
    refuses(lambda: sf.Install.resolve(env=dict(env, SPECFEM2D_BIN=str(b),
                                                SPECFEM_LAUNCH='no_such_launcher -np 1')),
            'a launcher not found', "'no_such_launcher'")
    inst = sf.Install.resolve(env=dict(os.environ, SPECFEM2D_BIN=str(b), SPECFEM_LAUNCH='env'))
    check(inst.launcher == ('env',) and inst.command('xspecfem2D')[-1].endswith('xspecfem2D'),
          f'the install {inst}')
    ## the full plumbing through the stand-ins: deck, mesher, solver, done, import
    run = tmp / 'run'
    shutil.copytree(base / 'deck' / 'DATA', run / 'DATA')
    shutil.copyfile(base / 'deck' / 'deck.json', run / 'deck.json')
    walls = sf.run_deck(run, inst, log=quiet)
    out   = run / 'OUTPUT_FILES'
    check(len(walls) == 1 and (out / 'done').exists() and 'xmeshfem2D ran' in
          (out / 'mesh.log').read_text(), 'the stand-in run')
    check(sf.run_deck(run, inst, log=quiet) == [0.0], 'a done run ran again')
    sf.import_run(run, out=tmp / 'run.rsf', log=quiet)
    g, ax, h = read(tmp / 'run.rsf')
    info = sf.deck_info(run)
    want = np.arange(info['nrec'] * info['ns'], dtype=np.float64).reshape(info['nrec'], -1)
    check(h['comps'] == 'p,vx,vz' and np.array_equal(g[0, :, 0, :].T, want)
          and np.array_equal(g[0, :, 2, :].T, -(want + 2000.0)),
          'the stand-in run imported')
    ## a failing solver is reported with its log
    bad = tmp / 'run_fail'
    shutil.copytree(base / 'deck' / 'DATA', bad / 'DATA')
    inst_bad = sf.Install.resolve(env=dict(os.environ, SPECFEM2D_BIN=str(stand_in(tmp, True))))
    refuses(lambda: sf.run_deck(bad, inst_bad, log=quiet), 'a failing solver', 'boom')


## ---------------------------------------------------------------- import

def test_import(tmp, base):
    D    = tmp / 'imp'
    shutil.copytree(base / 'deck', D)
    info = sf.deck_info(D)
    rng  = np.random.default_rng(7)
    syn  = {}
    for comp, fn in (('p', 'Up_file_single_p.bin'), ('vx', 'Ux_file_single_v.bin'),
                     ('vz', 'Uz_file_single_v.bin')):
        a = rng.standard_normal((info['nrec'], info['ns'])).astype('<f4')
        a.tofile(D / 'OUTPUT_FILES' / fn)
        syn[comp] = a.astype(np.float64)
    keys = sf.import_run(D, out=tmp / 'g.rsf', reccoord=tmp / 'rc.rsf', log=quiet)
    g, ax, h = read(tmp / 'g.rsf')
    check([a.n for a in ax] == [info['nrec'], 3, info['ns'], 1] and h['comps'] == 'p,vx,vz'
          and keys['comps'] == 'p,vx,vz', f'the gather layout {[a.n for a in ax]}')
    check(abs(ax[2].o) < 1e-12 and abs(ax[2].d - DTS) < 1e-12 and ax[2].label == 't',
          f'the time axis o {ax[2].o} d {ax[2].d}')
    for c, comp in enumerate(('p', 'vx', 'vz')):
        want = syn[comp] * (-1.0 if comp == 'vz' else 1.0)
        check(np.array_equal(g[0, :, c, :].T, want), f'{comp} sample for sample')
    rc, rax, _ = read(tmp / 'rc.rsf')
    check(rc.shape == REC.shape and np.abs(rc - REC).max() < 1e-9,
          'reccoord is rec point by point, in order')
    ## the trs layout, from the same run
    sf.import_run(D, layout='trs', p=tmp / 'tp.rsf', vz=tmp / 'tvz.rsf', log=quiet)
    tp, tax, th = read(tmp / 'tp.rsf')
    check([a.n for a in tax] == [info['ns'], info['nrec'], 1] and th['comp'] == 'p'
          and np.array_equal(tp[0], syn['p']), 'trs p')
    tz, _, tzh = read(tmp / 'tvz.rsf')
    check(np.array_equal(tz[0], -syn['vz']) and tzh['vz'] == 'positive down', 'trs vz')
    refuses(lambda: sf.import_run(D, layout='trs', log=quiet), 'trs with no files', 'needs p=')
    refuses(lambda: sf.import_run(D, layout='xyz', out='x', log=quiet), 'a bad layout', 'rct')
    ## a run this bridge did not write: no deck.json, so ztop is needed
    F = tmp / 'foreign'
    shutil.copytree(D / 'DATA', F / 'DATA')
    shutil.copytree(D / 'OUTPUT_FILES', F / 'OUTPUT_FILES')
    refuses(lambda: sf.import_run(F, out=tmp / 'f.rsf', log=quiet), 'a foreign run, no ztop',
            'give ztop=')
    sf.import_run(F, out=tmp / 'f.rsf', reccoord=tmp / 'frc.rsf', ztop=info['ZTOP'], log=quiet)
    f, _, _ = read(tmp / 'f.rsf')
    frc, _, _ = read(tmp / 'frc.rsf')
    check(np.array_equal(f, g) and np.abs(frc - REC).max() < 1e-9,
          'the foreign run with ztop is the same gather')
    ## a short binary is refused, not reshaped
    (F / 'OUTPUT_FILES' / 'Up_file_single_p.bin').write_bytes(b'\0' * 8)
    refuses(lambda: sf.import_run(F, out=tmp / 'f2.rsf', ztop=info['ZTOP'], log=quiet),
            'a short binary', 'samples, expected')


## the stored run's geometry (data/make_sf2d_run.py)
SEA, SX, SZ, VW = 600.0, 200.0, 300.0, 1500.0
RX = 300.0 + 100.0 * np.arange(4)


def kinematics(g, ax, comps, rx):
    '''(worst moveout misfit [s], fitted speed, intercept - t0 [s])
    of the direct wave in the pressure of one shot.'''
    ip = comps.split(',').index('p')
    dt = ax[2].d
    t  = ax[2].o + dt * np.arange(ax[2].n)
    per, t0 = 1.0 / 10.0, 1.5 / 10.0
    r  = np.hypot(rx - SX, 0.0)

    def window(i):
        pred = t0 + r[i] / VW
        return (t >= pred - 0.5 * per) & (t <= pred + 0.5 * per)
    ref   = g[0, :, ip, 0] * window(0)
    worst = 0.0
    for i in range(rx.size):
        cc    = np.correlate(g[0, :, ip, i] * window(i), ref, 'full')
        lag   = (int(np.argmax(np.abs(cc))) - (ref.size - 1)) * dt
        worst = max(worst, abs(lag - (r[i] - r[0]) / VW))
    tp = np.array([t[int(np.argmax(np.abs(g[0, :, ip, i]) * window(i)))] for i in range(rx.size)])
    slope, icept = np.polyfit(r, tp, 1)
    return worst, 1.0 / slope, icept - t0, float(np.abs(tp - (icept + slope * r)).max())


def test_stored_run(tmp):
    run = DATA / 'sf2d_run'
    sf.import_run(run, out=tmp / 'stored.rsf', reccoord=tmp / 'stored_rc.rsf', log=quiet)
    g, ax, h = read(tmp / 'stored.rsf')
    check([a.n for a in ax] == [RX.size, 1, 480, 1] and h['comps'] == 'p'
          and abs(ax[2].d - 0.001) < 1e-12 and abs(ax[2].o) < 1e-12,
          f'the stored run\'s axes {[a.n for a in ax]}, comps {h["comps"]}')
    rc, _, _ = read(tmp / 'stored_rc.rsf')
    check(np.abs(rc - np.column_stack([RX, np.full(RX.size, SZ)])).max() < 1e-9,
          'the stored run\'s receivers')
    worst, c, shift, resid = kinematics(g, ax, h['comps'], RX)
    check(worst <= 2.0 * ax[2].d, f'the moveout misses dr/c by {worst:.4g} s')
    check(abs(c - VW) / VW < 0.01, f'the water speed {c:.1f} m/s')
    check(abs(shift) < 0.15 * 0.1 and resid < 0.15 * 0.1,
          f'the arrival is not a constant shift after t0 + r/c ({shift:+.4g} s)')
    ## the control: the same run read with t0 dropped does not pass
    sf.import_run(run, out=tmp / 'stored_t0.rsf', t0=0.0, log=quiet)
    g0, ax0, h0 = read(tmp / 'stored_t0.rsf')
    w0, _, s0, _ = kinematics(g0, ax0, h0['comps'], RX)
    check(abs(ax0[2].o + 0.15) < 1e-12 and not (w0 <= 2.0 * ax0[2].d and abs(s0) < 0.015),
          f'[control] t0=0 (origin {ax0[2].o:+.4g} s) still passes the kinematics')


## ---------------------------------------------------------------- the worked example

def test_example(tmp):
    '''the worked example's deck, from the stand-in templates: the box
    and the time axis its spec records.'''
    sys.path.insert(0, str(HERE))
    import example_specfem2d as ex
    log   = Log()
    deck  = ex.main(tmp / 'example', PAR, SRC, run=False, log=log)
    kinds = {int(k): v for k, v in deck['materials']['kinds'].items()}
    check((deck['nx_el'], deck['nz_el'], deck['NSTEP'], deck['sample']) == (200, 75, 4000, 2)
          and deck['rows'] == [17, 20, 18],
          f'the example deck {deck["nx_el"]} x {deck["nz_el"]}, NSTEP {deck["NSTEP"]}')
    check(kinds == {0: 'water', 1: 'aniso', 2: 'iso'} and deck['taper_bands'] == 8
          and deck['pml_elems'] == 20, f'the example\'s layers {kinds}')
    ## the rows left out are sized where each layer is thickest: the
    ## sediment's 20 rows span 310 m to 390 m of it, 15.5 m to 19.5 m
    ## elements, so hx (20 m) is the coarser side and it holds 6 points
    ## of its 30 m wavelength, with no warning. with rows taken where it
    ## is thinnest (16) its tallest elements, 24.375 m, held 4.92 (#140)
    res = deck['resolution']
    sed = res['layers'][1]
    check(abs(res['ppw_min'] - (sf.NGLL - 1) * 30.0 / 20.0) < 1e-9 and res['ppw_min_layer'] == 1
          and abs(sed['hz'] - 15.5) < 1e-9 and abs(sed.get('hz_max', 0.0) - 19.5) < 1e-9
          and not log.has('warning, resolution'),
          f'the example\'s resolution {res["ppw_min"]}, layer {res["ppw_min_layer"]}: {log.lines}')


## ---------------------------------------------------------------- the real solver

def clean(d, sources=((SX, SZ),), rx=RX):
    '''the stored run's geometry, as inputs.'''
    d.mkdir(parents=True, exist_ok=True)
    nx, dx, nz, dz = 49, 25.0, 33, 25.0
    lay  = ((np.arange(nz) * dz)[:, None] + np.zeros((1, nx)) >= SEA).astype(int)
    grid = [rsf.Axis(nx, dx, 0.0, 'x', 'm'), rsf.Axis(nz, dz, 0.0, 'z', 'm')]
    for nm, vals, u in (('vp', [VW, 2000.0], 'm/s'), ('vs', [0.0, 900.0], 'm/s'),
                        ('rho', [1000.0, 2000.0], 'kg/m3')):
        write(d / f'{nm}.rsf', np.choose(lay, vals), grid, {'unit': u})
    write(d / 'horizons.rsf', np.full((1, nx), SEA),
          [rsf.Axis(nx, dx, 0.0, 'x', 'm'), rsf.Axis(1, 1.0, 0.0, 'horizon')], dtype='float64')
    points(d / 'sou.rsf', list(sources), 'source')
    points(d / 'rec.rsf', np.column_stack([rx, np.full(rx.size, SZ)]), 'receiver')


def test_specfem(tmp):
    '''real runs, when SPECFEM2D_BIN and SPECFEM2D_DATA are set.'''
    data = os.environ.get('SPECFEM2D_DATA')
    if not os.environ.get('SPECFEM2D_BIN') or not data:
        print('test_specfem2d: SPECFEM2D_BIN or SPECFEM2D_DATA not set; the real-run leg '
              'is skipped')
        return
    inst = sf.Install.resolve()
    par, src = Path(data, 'Par_file'), Path(data, 'SOURCE')
    kw   = dict(fpeak=10.0, nt=800, dt=0.001, hx=25.0, pad=300.0)

    def deck(d, name, sett, wav=None):
        return sf.write_deck(d / name, d / 'vp.rsf', d / 'vs.rsf', d / 'rho.rsf', d / 'sou.rsf',
                             d / 'rec.rsf', sett, par, src, interfaces=d / 'horizons.rsf',
                             wav=wav, log=quiet)
    d = tmp / 'real'
    clean(d)
    deck(d, 'deck', sf.Settings(**kw))
    sf.run_deck(d / 'deck', inst, log=quiet)
    sf.import_run(d / 'deck', out=d / 'g.rsf', reccoord=d / 'rc.rsf', log=quiet)
    g, ax, h = read(d / 'g.rsf')
    check(np.isfinite(g).all() and np.abs(g).max() > 0, 'the real run is finite and not zero')
    ## the import re-reads the solver's own output bitwise
    p = np.fromfile(d / 'deck' / 'OUTPUT_FILES' / 'Up_file_single_p.bin', '<f4')
    check(np.array_equal(g[0, :, 0, :].T.ravel(), p.astype(np.float64)),
          'the import is not the solver\'s pressure bitwise')
    worst, c, shift, resid = kinematics(g, ax, h['comps'], RX)
    check(worst <= 2.0 * ax[2].d and abs(c - VW) / VW < 0.01 and abs(shift) < 0.015,
          f'the real run\'s kinematics: misfit {worst:.4g} s, {c:.1f} m/s, shift {shift:+.4g} s')
    ## the polarity: a +Ricker through wav= with factor -1.d9 is the fpeak run
    t = 0.001 * np.arange(800)
    write(d / 'wav.rsf', ricker(t, 10.0, 0.15), [rsf.Axis(800, 0.001, 0.0, 't', 's')])
    deck(d, 'deck_wav', sf.Settings(fpeak=10.0, hx=25.0, pad=300.0, factor='-1.d9'),
         wav=d / 'wav.rsf')
    sf.run_deck(d / 'deck_wav', inst, log=quiet)
    sf.import_run(d / 'deck_wav', out=d / 'gw.rsf', log=quiet)
    gw, _, _ = read(d / 'gw.rsf')
    num, den = np.linalg.norm(g - gw), np.linalg.norm(g)
    check(num / den < 0.02, f'wav= with factor -1.d9 is not the fpeak run: {num / den:.3e}')
    check(np.linalg.norm(g + gw) / den > 1.0, '[control] the polarity does not matter')
    ## two shots, one gather with n4 = 2, two different wavefields
    s2 = tmp / 'real_shots'
    clean(s2, sources=((SX, SZ), (SX + 300.0, SZ)))
    deck(s2, 'deck', sf.Settings(**kw))
    sf.run_deck(s2 / 'deck', inst, log=quiet)
    sf.import_run(s2 / 'deck', out=s2 / 'g.rsf', log=quiet)
    gs, axs, _ = read(s2 / 'g.rsf')
    rel = np.linalg.norm(gs[0] - gs[1]) / np.linalg.norm(gs[0])
    check(axs[3].n == 2 and rel > 0.1, f'two shots: n4 {axs[3].n}, difference {rel:.3f}')
    print('test_specfem2d: the real-run leg ran')


def main():
    old = os.environ.pop('GB_DATAPATH', None)
    try:
        with tempfile.TemporaryDirectory() as t:
            tmp = Path(t)
            test_stiffness()
            base = test_deck(tmp)
            test_refusals(tmp)
            test_not_finite(tmp, base)
            test_settings(tmp, base)
            test_axes(tmp)
            test_resolution(tmp)
            test_relief(tmp)
            test_curve_pinch(tmp)
            test_curve_thickness(tmp, base)
            test_tomo_extent(tmp)
            test_refused_writes_nothing(tmp)
            test_rebuild_stale(tmp)
            test_paths(tmp, base)
            test_install_and_run(tmp, base)
            test_import(tmp, base)
            test_stored_run(tmp)
            test_example(tmp)
            test_specfem(tmp)
    finally:
        if old is not None:
            os.environ['GB_DATAPATH'] = old
    print(f'test_specfem2d: {CHECKS} checks, {FAILED} failed')
    return 1 if FAILED else 0


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
# the survey suite: the SPECFEM3D survey mode's input files, checks and refusals, the run, and the import.
#
# Written by Ahmed M. Ahmed, Center for Wave Phenomena,
# Colorado School of Mines, December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: derived from sem3d_bridge (Ahmed M. Ahmed, sem3d_bridge_2026-12-02), Apache-2.0, see third_party/sem3d_bridge/MANIFEST.toml
'''
the survey suite: the SPECFEM3D survey mode's input files, checks and
refusals, the run, and the import.

Each piece against closed forms, hand-built inputs or stored files;
none needs SPECFEM3D installed. The checks of the package's own
self-test that concern its RSF route keep their names (A1 to A6, B1
to B3, C1, C2, D1, D2, D6, E1, E2, R1 to R5, G1 to G3, T1 to T4, and
the C-PML's), on gabbro's I/O, each with its control where it has
one; gabbro's own checks follow them:

- a marine survey from stand-in templates (data/sf3d_survey_templates,
  written for this suite): the stations, the source, the wavelet,
  the mesh, the tomography file, the sea floor.
- refusals, each a one-thing-wrong copy of a good survey, naming the
  reason; a value that is not finite in any input, naming the file
  and the place; a SurveySettings value that cannot work, naming it,
  with the controls that values at the edge of what works build;
  several refusals raised together and no file written, a check limit
  that is NaN or not a number among them, which leaves out its own
  check alone.
- land, under a flat ground and under topography; the C-PML.
- the import from synthetic seismograms of a field linear in x, y and
  depth: both clocks, the pairs extrapolated exactly, vz flipped.
- the installation and a run through stand-in programs; write_source
  refused on a survey folder.
- the five stored surveys (data/sf3d_survey, made by
  data/make_sf3d_survey.py from the package) compared file by file,
  each deliberate difference named.

Two legs run when their environment is set and say so when it is not:
GB_SEM3D_PARITY (the package's folder: its RSF command run on the
stored surveys' inputs and compared as the stored files are) and
SPECFEM_BIN (a marine and a land survey through the solver, with the
installation's templates from SPECFEM_PAR_TEMPLATE and
SPECFEM_MESH_PAR_TEMPLATE).

    python3 -B tests/bridge/test_specfem3d_survey.py
'''
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / 'python'))
sys.path.insert(0, str(HERE / 'data'))

import make_sf3d_survey as make                       # noqa: E402
from gabbro.bridge import specfem3d as sf             # noqa: E402
from gabbro.bridge import specfem3d_survey as sv      # noqa: E402
from gabbro.io import rsf                             # noqa: E402

DATA   = HERE / 'data'
TPL    = DATA / 'sf3d_survey_templates'
PAR    = TPL / 'Par_file'
MPAR   = TPL / 'Mesh_Par_file'
STORED = DATA / 'sf3d_survey'
CHECKS = 0
FAILED = 0


def check(cond, what):
    global CHECKS, FAILED
    CHECKS += 1
    if not cond:
        FAILED += 1
        print(f'FAIL: {what}')
    return bool(cond)


def refused(fn, what, *needles):
    '''a refusal holding every needle; anything else that stops fn, a
    traceback of python's own, fails the check.'''
    try:
        fn()
    except sf.Specfem3dError as exc:
        msg = str(exc)
        return check(all(n in msg for n in needles), f'{what}: message {msg!r} lacks {needles}')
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


def write(path, arr, axes, dtype='float32', keys=None):
    with rsf.create(path, axes=axes, dtype=dtype, keys=keys, pack=True) as w:
        w.array[:] = arr


def read(path):
    f = rsf.open(path)
    with f:
        return np.array(f.array, dtype=np.float64), f.axes, dict(f.header)


def points(path, p, what):
    p = np.asarray(p, float).reshape(len(p), -1)
    write(path, p, [rsf.Axis(p.shape[1], 1.0, 0.0, 'x,y,z', 'm'),
                    rsf.Axis(len(p), 1.0, 0.0, what)], dtype='float64')


def files_of(deck):
    '''{path under DATA: bytes} of every file a survey wrote there.'''
    dd = Path(deck) / 'DATA'
    return {str(f.relative_to(dd)): f.read_bytes() for f in sorted(dd.rglob('*')) if f.is_file()}


def par(path):
    '''KEY to value of a parameter file, comments dropped.'''
    out = {}
    for line in open(path):
        s = line.split('#', 1)[0]
        if '=' in s:
            k, v = s.split('=', 1)
            out[k.strip()] = v.strip()
    return out


def num(t):
    '''a token as a number (a Fortran d exponent allowed), else itself.'''
    try:
        return float(re.sub(r'(?<=[0-9.])[dD](?=[-+0-9])', 'e', t))
    except ValueError:
        return t


## ---------------------------------------------------------------- the self-test's model

NC, HH = (24, 20), 10.0                     # [m] cells in x, y; the grid spacing
F0, DTS, NTS = 20.0, 5e-4, 300              # [Hz], [s]
NZ, DZ = 31, 10.0                           # [m] samples in depth, 300 m
WATER, SOLID = (1025.0, 1500.0), (2600.0, 1500.0, 2200.0)   # (rho, vp), (vp, vs, rho)
HYD   = np.array([(95.0, 87.0, 33.0), (133.0, 121.0, 61.0)])
NODES = np.array([(111.0, 93.0), (150.0, 104.0)])
SRC   = (77.0, 101.0, 21.0)
LGEO  = np.array([(95.0, 87.0, 0.0), (133.0, 121.0, 0.0), (150.0, 104.0, 30.0)])


def ricker(nt=NTS, dt=DTS, f=F0):
    t = np.arange(nt) * dt
    u = np.pi * f * (t - 1.2 / f)
    return (1 - 2 * u * u) * np.exp(-u * u)


def bathy(x, y):
    return 100.0 + 12.0 * np.exp(-((x - 120.0) ** 2 + (y - 100.0) ** 2) / (2 * 40.0 ** 2)) \
        + 0.03 * (x - 120.0)


def grid_xy(origin=(0.0, 0.0)):
    x = origin[0] + HH * np.arange(NC[0] + 1)
    y = origin[1] + HH * np.arange(NC[1] + 1)
    return x, y


def cubes(d, C, order, origin, oz=0.0, unit='m', labels=True):
    '''the three cubes [z, y, x] of C as RSF in axis order `order`.'''
    nz = C['vp'].shape[0]
    ax = {'x': rsf.Axis(NC[0] + 1, HH, origin[0], 'x' if labels else None, unit),
          'y': rsf.Axis(NC[1] + 1, HH, origin[1], 'y' if labels else None, unit),
          'z': rsf.Axis(nz, DZ, oz, 'z' if labels else None, unit)}
    perm = [2 - order.index(c) for c in 'zyx']
    for k, a in C.items():
        write(d / f'{k}.rsf', np.transpose(a, np.argsort(perm)), [ax[c] for c in order])


def marine(d, order='zxy', origin=(0.0, 0.0), mutate=None, unit='m', vp_w=1500.0,
           hyd=HYD, nodes=NODES, src=SRC, labels=True, B=None):
    '''the self-test's marine model as RSF in d; returns its inputs.'''
    d.mkdir(parents=True, exist_ok=True)
    x, y = grid_xy()
    Bt   = bathy(x[None, :], y[:, None]) if B is None else B
    z    = DZ * np.arange(NZ)
    wet  = z[:, None, None] < Bt[None]
    C    = {'vp': np.where(wet, vp_w, SOLID[0]), 'vs': np.where(wet, 0.0, SOLID[1]),
            'rho': np.where(wet, WATER[0], SOLID[2])}
    if mutate:
        mutate(C)
    cubes(d, C, order, origin, unit=unit, labels=labels)
    o = np.array(origin)
    write(d / 'bathy.rsf', Bt, [rsf.Axis(NC[0] + 1, HH, origin[0], 'x', 'm'),
                                rsf.Axis(NC[1] + 1, HH, origin[1], 'y', 'm')], dtype='float64')
    points(d / 'sou.rsf', [(src[0] + o[0], src[1] + o[1], src[2])], 'source')
    out = {'vp': d / 'vp.rsf', 'vs': d / 'vs.rsf', 'rho': d / 'rho.rsf', 'sou': d / 'sou.rsf',
           'wav': d / 'wav.rsf', 'bathy': d / 'bathy.rsf'}
    if hyd is not None:
        points(d / 'rec.rsf', np.asarray(hyd) + np.array([o[0], o[1], 0.0]), 'receiver')
        out['rec'] = d / 'rec.rsf'
    if nodes is not None:
        points(d / 'nodes.rsf', np.asarray(nodes) + o, 'node')
        out['nodes'] = d / 'nodes.rsf'
    write(d / 'wav.rsf', ricker(), [rsf.Axis(NTS, DTS, 0.0, 't', 's')], dtype='float64')
    return out


def land(d, origin=(0.0, 0.0), src=(77.0, 101.0, 40.0), geo=LGEO):
    '''the self-test's land model (no water) as RSF in d.'''
    d.mkdir(parents=True, exist_ok=True)
    z  = DZ * np.arange(NZ)
    vs = 1500.0 + 2.0 * z[:, None, None] + np.zeros((NZ, NC[1] + 1, NC[0] + 1))
    cubes(d, {'vp': 1.7 * vs, 'vs': vs, 'rho': 2200.0 + 0.0 * vs}, 'zxy', origin)
    o = np.array(origin)
    points(d / 'sou.rsf', [(src[0] + o[0], src[1] + o[1], src[2])], 'source')
    points(d / 'rec.rsf', np.asarray(geo) + np.array([o[0], o[1], 0.0]), 'receiver')
    write(d / 'wav.rsf', ricker(), [rsf.Axis(NTS, DTS, 0.0, 't', 's')], dtype='float64')
    return {k: d / f'{k}.rsf' for k in ('vp', 'vs', 'rho', 'sou', 'rec', 'wav')}


def hill(x, y):
    '''the ground's elevation [m] of the topography checks, up.'''
    return 30.0 * np.exp(-((x - 110.0) ** 2 + (y - 90.0) ** 2) / (2 * 50.0 ** 2)) - 5.0 + 0.04 * x


def topo(d, mode='solid', rec_z=None, sou_z=None):
    '''a land model under the hill, z from -40 m: rock to the top
    (solid), air above the ground (air: vs 0, vp 340), or each column
    continued upward by hand from its first sample at or below the
    ground (filled), or from one sample deeper (filled1, a control).'''
    d.mkdir(parents=True, exist_ok=True)
    nz, oz = 35, -40.0
    z  = oz + DZ * np.arange(nz)
    x, y = grid_xy()
    E  = hill(x[None, :], y[:, None])
    vs = 1500.0 + 2.0 * (z[:, None, None] + 0.1 * x[None, None, :]) + np.zeros((nz, NC[1] + 1, NC[0] + 1))
    C  = {'vp': 1.7 * vs, 'vs': vs.copy(), 'rho': 2200.0 + 0.0 * vs}
    above = z[:, None, None] < -E[None] - 1e-9
    if mode == 'air':
        C['vp'][above], C['vs'][above], C['rho'][above] = 340.0, 0.0, 1.2
    if mode in ('filled', 'filled1'):
        if mode == 'filled1':
            above = z[:, None, None] < -E[None] + DZ - 1e-9
        k0 = np.argmax(~above, axis=0)
        for k in C:
            C[k] = np.where(above, np.take_along_axis(C[k], k0[None], axis=0), C[k])
    cubes(d, C, 'zxy', (0.0, 0.0), oz=oz)
    write(d / 'topo.rsf', E, [rsf.Axis(NC[0] + 1, HH, 0.0, 'x', 'm'),
                              rsf.Axis(NC[1] + 1, HH, 0.0, 'y', 'm')], dtype='float64')
    points(d / 'sou.rsf', [(77.0, 101.0, 40.0 if sou_z is None else sou_z)], 'source')
    r = LGEO.copy()
    if rec_z is not None:
        r[:, 2] = rec_z
    points(d / 'rec.rsf', r, 'receiver')
    write(d / 'wav.rsf', ricker(), [rsf.Axis(NTS, DTS, 0.0, 't', 's')], dtype='float64')
    return {k: d / f'{k}.rsf' for k in ('vp', 'vs', 'rho', 'sou', 'rec', 'wav', 'topo')}


def survey(d, files, out='deck', log=quiet, par_t=PAR, mpar_t=MPAR, axes=None, **kw):
    '''write_survey of the inputs `files` into d/out, SurveySettings from kw.'''
    kw = dict({'fpeak': F0}, **kw)
    f  = dict(files)
    return sf.write_survey(d / out, f.pop('vp'), f.pop('vs'), f.pop('rho'), f.pop('sou'),
                           f.pop('wav'), sf.SurveySettings(**kw), par_t, mpar_t, axes=axes,
                           log=log, **f)


def solver_floor(deck_dir, D):
    '''the solver's sea floor rebuilt from the files written (seafloor.dat
    and deck.json), not from the writer's memory.'''
    S, M, B = D['seafloor'], D['mesh'], D['box']
    g = -np.loadtxt(Path(deck_dir, 'DATA', 'meshfem3D_files', 'seafloor.dat'))
    g = g.reshape(S['grid_n'][1], S['grid_n'][0])
    return sv.SolverSurface(g, S['grid_o'], S['grid_d'], B['xmin'], B['ymin'], M['hsem'],
                            M['nex'], M['ney'])


## ---------------------------------------------------------------- A, B, E: the files say what went in

def test_marine(tmp):
    d  = tmp / 'a'
    fs = marine(d)
    D  = survey(d, fs, hsem=20.0, margin=40.0)
    A  = d / 'deck'
    st = [ln.split() for ln in open(A / 'DATA' / 'STATIONS')]
    h  = np.array([[float(s[3]), float(s[2]), -float(s[5])] for s in st if s[0].startswith('H')])
    check(np.abs(h - HYD).max() < 1e-8, 'A1: STATIONS holds the hydrophones as (y, x, 0, -depth)')
    sw = np.array([[float(s[2]), float(s[3]), -float(s[5])] for s in st if s[0].startswith('H')])
    check(np.abs(sw - HYD).max() > 1.0, 'A1-c [control]: the same read with x and y swapped misses')
    check(all(s[1] == 'GB' for s in st), 'A1: the network is SurveySettings.network')
    fl = solver_floor(A, D)
    nd = {s[0]: -float(s[5]) for s in st}
    a1, a2 = D['node_offsets']
    e  = max(abs(nd['NW%05d' % i] - (float(fl.depth(*NODES[i])) - a1))
             + abs(nd['NX%05d' % i] - (float(fl.depth(*NODES[i])) - a2))
             + abs(nd['NS%05d' % i] - (float(fl.depth(*NODES[i])) + a1))
             + abs(nd['NT%05d' % i] - (float(fl.depth(*NODES[i])) + a2)) for i in range(len(NODES)))
    check(e < 1e-8, f'A2: the node pairs lie {a1} and {a2} m either side of the solver\'s sea '
                    f'floor, read back from seafloor.dat: {e:.1e} m')
    fs_ = (A / 'DATA' / 'FORCESOLUTION').read_text().split('\n')

    def val(k):
        return num(fs_[k].split(':')[1].strip())
    check((val(3), val(4), val(5)) == (SRC[1], SRC[0], -SRC[2])
          and abs(val(7) - WATER[0] * WATER[1] ** 2) < 1e-3 and fs_[11] == './DATA/stf.txt'
          and len(fs_) == 13, 'A3: FORCESOLUTION: latitude y, longitude x, depth -z, factor '
                              'rho c^2, the wavelet file on line 12')
    p = par(A / 'DATA' / 'Par_file')
    T = D['time']
    check(num(p['DT']) * T['m'] == DTS or abs(num(p['DT']) * T['m'] - DTS) < 1e-18,
          'A4: DT = dt / m')
    check(int(p['NSTEP']) == (NTS + 1) * T['m'] and int(p['NTSTEP_BETWEEN_OUTPUT_SAMPLE']) * 2
          == T['m'] and T['m'] % 2 == 0 and p['USE_SOURCES_RECEIVERS_Z'] == '.true.'
          and p['USE_EXTERNAL_SOURCE_FILE'] == '.true.' and p['SAVE_SEISMOGRAMS_STRAIN'] == '.false.'
          and p['SUPPRESS_UTM_PROJECTION'] == '.true.' and p['MODEL'] == 'default'
          and p['SAVE_SEISMOGRAMS_PRESSURE'] == '.true.' and p['UNTOUCHED_KEY'] == '42',
          'A4: NSTEP = (nt + 1) m, a sample every m / 2 steps, z coordinates, the external '
          'wavelet, strain off, the template\'s other keys kept')
    check('# a trailing note that stays' in (A / 'DATA' / 'Par_file').read_text(),
          'A4: a trailing comment of a template key is kept')
    mp = (A / 'DATA' / 'meshfem3D_files' / 'Mesh_Par_file').read_text()
    it = [ln for ln in open(A / 'DATA' / 'meshfem3D_files' / 'interfaces.dat')
          if not ln.startswith('#')]
    M  = D['mesh']
    check(par(A / 'DATA' / 'meshfem3D_files' / 'Mesh_Par_file')['NEX_XI'] == str(M['nex'])
          and int(it[-2]) == M['nz_solid'] and int(it[-1]) == M['nz_water']
          and ('1 %d 1 %d %d %d 1' % (M['nex'], M['ney'], M['nz_solid'] + 1,
                                      M['nz_solid'] + M['nz_water'])) in mp
          and '1 1025 1500 0 9999. 9999. 0 1' in mp and 'TRAILING_KEY = 7' in mp,
          f'A5: {M["nex"]} x {M["ney"]} elements, {M["nz_solid"]} solid rows under '
          f'{M["nz_water"]} water rows, the water region on top, the template\'s tail kept')
    stf = np.loadtxt(A / 'DATA' / 'stf.txt')
    q   = ricker()
    dq  = np.gradient(stf, DTS / T['m'])[::T['m']][:NTS]
    e6  = np.abs(dq[2:-2] - q[2:-2]).max() / np.abs(q).max()
    check(stf.size == (NTS + 1) * T['m'] and e6 < 2e-3,
          f'A6: stf.txt holds one value per solver step, its derivative q to {e6:.1e}')
    rq = np.gradient(sv._sf2.resample_wavelet(q, T['m']), DTS / T['m'])[::T['m']][:NTS]
    check(np.abs(rq[2:-2] - q[2:-2]).max() / np.abs(q).max() > 0.5,
          'A6-c [control]: q itself in place of its integral misses')
    ## B: the solver's sea floor
    x, y = grid_xy()
    X, Y = np.meshgrid(x, y)
    pl = tmp / 'b'
    Dp = survey(pl, marine(pl, B=100.0 + 0.04 * X - 0.02 * Y), hsem=20.0, margin=40.0)
    check(Dp['seafloor']['seafloor_misfit'] < 1e-9,
          f'B1: a planar sea floor is the solver\'s own to {Dp["seafloor"]["seafloor_misfit"]:.1e} m')
    m20 = D['seafloor']['seafloor_misfit']
    m40 = survey(tmp / 'b40', marine(tmp / 'b40'), hsem=40.0, margin=40.0,
                 resolution=False)['seafloor']['seafloor_misfit']
    check(2.5 < m40 / m20 < 6.0, f'B2: a curved sea floor misses by {m40:.3f} m at 40 m '
                                 f'elements and {m20:.3f} m at 20 m (ratio {m40 / m20:.1f}, '
                                 f'about 4)')
    S  = D['seafloor']
    sf_ = -np.loadtxt(A / 'DATA' / 'meshfem3D_files' / 'seafloor.dat').reshape(S['grid_n'][1], S['grid_n'][0])
    k  = int(round(-S['grid_o'][0] / HH))
    kk = int(round(-S['grid_o'][1] / HH))
    check(np.abs(sf_[kk:kk + NC[1] + 1, k:k + NC[0] + 1] - bathy(X, Y)).max() < 1e-8
          and (sf_[:kk + 1] == sf_[kk]).all() and (sf_[:, :k + 1] == sf_[:, k:k + 1]).all(),
          'B3: seafloor.dat, x fastest: the model\'s nodes inside, their edge values held '
          'across the margins')
    ## E: the tomography file of a solid that varies in x, y and depth
    e  = tmp / 'e'

    def grad(C):
        zz = DZ * np.arange(NZ)[:, None, None]
        xx = HH * np.arange(NC[0] + 1)[None, None, :]
        yy = HH * np.arange(NC[1] + 1)[None, :, None]
        solid = C['vs'] > 0
        C['vp'] = np.where(solid, 2000.0 + 2.0 * zz + 0.5 * xx + 0.25 * yy, C['vp'])
        C['vs'] = np.where(solid, C['vp'] / 1.8, 0.0)
    De = survey(e, marine(e, mutate=grad), hsem=20.0, margin=40.0, resolution=False)
    L  = (e / 'deck' / 'DATA' / 'tomo_files' / 'tomography_model.xyz').read_text().split('\n')
    n_ = [int(v) for v in L[2].split()]
    Ar = np.loadtxt(L[4:4 + n_[0] * n_[1] * n_[2]])
    xs_, ys_, zs_ = Ar[:, 0], Ar[:, 1], Ar[:, 2]
    zc   = np.clip(-zs_, 0.0, DZ * (NZ - 1))
    xc   = np.clip(xs_, 0.0, HH * NC[0])
    yc   = np.clip(ys_, 0.0, HH * NC[1])
    ins  = (xs_ == xc) & (ys_ == yc) & (-zs_ == zc)
    first = bathy(xc, yc)
    deep = zc >= np.ceil(first / DZ) * DZ
    want = 2000.0 + 2.0 * zc + 0.5 * xc + 0.25 * yc
    e_in = np.abs(Ar[ins & deep, 3] - want[ins & deep]).max()
    order = (Ar[1, 0] > Ar[0, 0] and Ar[n_[0], 1] > Ar[0, 1] and Ar[n_[0] * n_[1], 2] > Ar[0, 2]
             and float(L[0].split()[5]) == 0.0)
    check(e_in < 0.051 and order and '-1 tomography elastic tomography_model.xyz 0 2' in
          (e / 'deck' / 'DATA' / 'meshfem3D_files' / 'Mesh_Par_file').read_text(),
          f'E1: tomography_model.xyz, x fastest, then y, then z up from the deepest plane; vp '
          f'read back to {e_in:.2g} m/s (one decimal)')
    bad = np.abs(Ar[ins & deep, 3] - (2000.0 + 2.0 * (zs_[ins & deep] - zs_.min())
                                      + 0.5 * xc[ins & deep] + 0.25 * yc[ins & deep])).max()
    check(bad > 100.0, 'E1-c [control]: the same file read with z as depth from its first plane misses')
    e_out = np.abs(Ar[~ins & deep, 3] - want[~ins & deep]).max()
    check(xs_.min() <= De['box']['xmin'] and xs_.max() >= De['box']['xmax']
          and zs_.min() <= De['box']['z_sem_bottom'] and (~ins).sum() > 0 and e_out < 0.051,
          'E2: the grid covers the solver\'s box (margins and the deeper bottom) by the '
          'model\'s edge values')
    wcol = np.abs(Ar[:, 4]).min() > 0
    check(wcol, 'R4: the tomography file holds no water: vs > 0 in every sample')
    return d


## ---------------------------------------------------------------- C, R: refusals

def test_refusals(tmp, base):
    cases = (('the source below the sea floor', {'src': (77.0, 101.0, 150.0)}, {}, 'is not in the water'),
             ('a hydrophone below the sea floor', {'hyd': [(95.0, 87.0, 140.0)]}, {}, 'is not in the water'),
             ('a hydrophone outside the model', {'hyd': [(300.0, 87.0, 30.0)]}, {}, 'is outside the model'),
             ('an element that does not divide the model', {}, {'hsem': 70.0}, 'must divide'),
             ('an under-resolved mesh', {}, {'rows': [1, 10]}, 'GLL points per minimum wavelength'),
             ('vs = 0 below the sea floor', {'mutate': lambda C: C['vs'].__setitem__((25, 3, 4), 0.0)}, {},
              'below the sea floor'),
             ('a column without water on top', {'mutate': lambda C: C['vs'].__setitem__((0, 3, 4), 900.0)},
              {}, 'no water on top'),
             ('vp in km/s', {'mutate': lambda C: C.__setitem__('vp', C['vp'] / 1000.0)}, {}, 'km/s'),
             ('unit=km on the axes', {'unit': 'km'}, {}, "unit1='km'"),
             ('water that is not constant', {'vp_w': 1500.0,
                                             'mutate': lambda C: C['vp'].__setitem__((0, 0, 0), 1490.0)},
              {}, 'the water is not constant'),
             ('no receivers', {'hyd': None, 'nodes': None}, {}, 'no receivers'))
    ok = []
    for i, (what, mk, kw, needle) in enumerate(cases):
        d = tmp / f'c{i}'
        ok.append(refused(lambda d=d, mk=mk, kw=kw: survey(d, marine(d, **mk), **dict({'hsem': 20.0,
                                                                                       'margin': 40.0}, **kw)),
                          f'C1/R5: {what}', needle))
    check(all(ok), 'C1/R5: every one-thing-wrong survey refused naming its reason')
    d = tmp / 'c_two'
    fs = marine(d)
    points(d / 'sou.rsf', [(77.0, 101.0, 21.0), (80.0, 101.0, 21.0)], 'source')
    refused(lambda: survey(d, fs, hsem=20.0), 'R5: two sources', 'one per survey')
    ## C2: resolution=False writes the under-resolved survey, with warnings
    d   = tmp / 'c2'
    log = Log()
    survey(d, marine(d), hsem=20.0, margin=40.0, rows=[1, 10], resolution=False, log=log)
    check((d / 'deck' / 'DATA' / 'Par_file').exists() and log.has('not refused'),
          'C2: resolution=False writes the under-resolved survey with warnings')
    ## the guard reports only: resolution=False changes no byte of a good survey
    d = tmp / 'c2_same'
    survey(d, marine(d), hsem=20.0, margin=40.0, resolution=False)
    check(files_of(d / 'deck') == files_of(base / 'deck'), 'resolution=False changed a good survey')
    ## R2-c and the axis rule: labels contradicting axes= are refused
    d = tmp / 'r2c'
    refused(lambda: survey(d, marine(d, order='xyz'), axes='zxy', hsem=20.0),
            'R2-c: axes contradicting the labels', "labels say n1 = x, n2 = y, n3 = z but axes=zxy")
    ## a template missing a key, and one holding a key twice, refused naming it
    d   = tmp / 'tmpl'
    fs  = marine(d)
    cut = tmp / 'Par_file.cut'
    cut.write_text(''.join(ln for ln in PAR.open() if not ln.startswith('USE_LDDRK')))
    refused(lambda: survey(d, fs, par_t=cut, hsem=20.0), 'a Par_file without USE_LDDRK',
            'USE_LDDRK (0 times)')
    two = tmp / 'Mesh_Par_file.two'
    two.write_text(MPAR.read_text() + 'NEX_XI = 3\n')
    refused(lambda: survey(d, fs, mpar_t=two, hsem=20.0), 'a Mesh_Par_file with NEX_XI twice',
            'NEX_XI (2 times)')
    check(not (d / 'deck').exists(), 'a refused template wrote a file')
    ## several refusals at once, in one error, and no file written
    d  = tmp / 'many'
    fs = marine(d, hyd=[(300.0, 87.0, 30.0)], src=(77.0, 101.0, 150.0))
    refused(lambda: survey(d, fs, hsem=20.0, margin=-5.0, courant=0.0),
            'three refusals together', 'SurveySettings.margin = -5.0', 'SurveySettings.courant = 0.0')
    refused(lambda: survey(d, fs, hsem=20.0), 'two point refusals together',
            'receiver 0 at (300, 87) m is outside the model', 'the source at depth 150 m is not in the water')
    check(not (d / 'deck').exists(), 'a refused survey wrote a file')
    ## marine keys on land, and the reverse
    d  = tmp / 'keys'
    fl = land(d)
    for kw, needle in (({'floor': 'mid'}, 'floor is a marine model\'s sea floor'),):
        refused(lambda kw=kw: survey(d, fl, hsem=20.0, **kw), f'G3: {kw} on a land model', needle)
    refused(lambda: survey(d, dict(fl, nodes=base / 'nodes.rsf'), hsem=20.0),
            'G3: nodes on a land model', 'nodes are sea-floor stations of a marine model')
    refused(lambda: survey(d, dict(fl, bathy=base / 'bathy.rsf'), hsem=20.0),
            'G3: bathy on a land model', 'bathy with a model that has no water')
    refused(lambda: survey(d, fl, hsem=20.0, source='vibrator'), 'G3: source=vibrator',
            "SurveySettings.source = 'vibrator': force or explosion")
    d = tmp / 'keys_m'
    refused(lambda: survey(d, marine(d), hsem=20.0, source='force'), 'G3: source on a marine model',
            'SurveySettings.source is for a land model')
    refused(lambda: survey(d, marine(d), hsem=20.0, zref='datum'), 'G3: zref on a marine model',
            'SurveySettings.zref is for a land model')
    ## write_source on a survey folder is refused in a sentence
    refused(lambda: sf.write_source(base / 'deck', {'name': 'p', 'lat': 0.0, 'lon': 0.0,
                                                    'depth_km': 0.01}, 'Mrr'),
            'write_source on a survey', 'holds a survey')


def test_not_finite(tmp, base):
    ## a value that is not finite is refused where it is read, in one
    ## sentence naming the file, how many, and where the first is
    nan, inf = float('nan'), float('inf')
    for i, (name, val) in enumerate((('vp', nan), ('vs', inf), ('rho', nan))):
        d = tmp / f'nf{i}'

        def poke(C, name=name, val=val):
            C[name][25, 3, 4] = val
        refused(lambda d=d, poke=poke: survey(d, marine(d, mutate=poke), hsem=20.0),
                f'{val} in {name}', f'{name} ({d / name}.rsf): 1 of {NZ * 21 * 25} samples is not finite',
                'is at x index 4, y index 3, z index 25 (from 0): x = 40 m, y = 30 m, z = 250 m')
    d  = tmp / 'nf_pts'
    fs = marine(d)
    points(d / 'rec.rsf', [(95.0, 87.0, nan), (133.0, inf, 61.0)], 'receiver')
    points(d / 'nodes.rsf', [(nan, 93.0)], 'node')
    refused(lambda: survey(d, fs, hsem=20.0), 'a NaN depth and an infinite y in rec, a NaN x in nodes',
            f'rec ({d}/rec.rsf): 2 of 6 coordinates are not finite (NaN or infinite); the first, '
            f'nan, is the z of point 0 (from 0)', f'nodes ({d}/nodes.rsf): 1 of 2 coordinates')
    d  = tmp / 'nf_sou'
    fs = marine(d)
    points(d / 'sou.rsf', [(77.0, nan, 21.0)], 'source')
    refused(lambda: survey(d, fs, hsem=20.0), 'a NaN source y', 'the first, nan, is the y of point 0')
    d  = tmp / 'nf_wav'
    fs = marine(d)
    w  = ricker()
    w[[7, 9]] = nan
    write(d / 'wav.rsf', w, [rsf.Axis(NTS, DTS, 0.0, 't', 's')], dtype='float64')
    refused(lambda: survey(d, fs, hsem=20.0), 'two NaN wavelet samples',
            f'wav ({d}/wav.rsf): 2 of {NTS} samples are not finite', 'is at sample 7 (from 0): t = 0.0035 s')
    d  = tmp / 'nf_bathy'
    x, y = grid_xy()
    B  = bathy(x[None, :], y[:, None])
    fs = marine(d)
    B[2, 5] = inf
    write(d / 'bathy.rsf', B, [rsf.Axis(25, HH, 0.0, 'x', 'm'), rsf.Axis(21, HH, 0.0, 'y', 'm')],
          dtype='float64')
    refused(lambda: survey(d, fs, hsem=20.0), 'an infinite bathy',
            'bathy (', '1 of 525 values is not finite', 'is at x index 5, y index 2 (from 0): x = 50 m, y = 20 m')
    ## the wavelet's own axis
    d  = tmp / 'nf_d1'
    fs = marine(d)
    write(d / 'wav.rsf', ricker(), [rsf.Axis(NTS, 0.0, 0.0, 't', 's')], dtype='float64')
    refused(lambda: survey(d, fs, hsem=20.0), 'a wavelet with d1 = 0', 'd1 = 0')
    write(d / 'wav.rsf', np.tile(ricker(), (2, 1)), [rsf.Axis(NTS, DTS, 0.0, 't', 's'), rsf.Axis(2)],
          dtype='float64')
    refused(lambda: survey(d, fs, hsem=20.0), 'a wavelet of two traces', 'one trace, n1 = nt')
    ## the control: the same sample set to the value it holds builds the same survey
    d = tmp / 'nf_ok'

    def same(C):
        C['vp'][25, 3, 4] = SOLID[0]
    survey(d, marine(d, mutate=same), hsem=20.0, margin=40.0)
    check(files_of(d / 'deck') == files_of(base / 'deck'),
          '[control] a finite sample set to its own value built another survey')


def test_settings(tmp, base):
    ## a SurveySettings value that cannot work is refused naming it
    nan, inf = float('nan'), float('inf')
    d  = tmp / 'sett'
    fs = marine(d)
    cases = (('hsem', (0.0, -20.0, nan, inf)), ('fpeak', (0.0, nan, inf)),
             ('margin', (-1.0, nan, inf)), ('zmargin', (-1.0, nan)), ('courant', (0.0, -0.4, nan, inf)),
             ('cpml', (-1, 1, 2, 2.5, nan, 'x')), ('nproc', ((0, 1), (1,), (1.5, 1), 4)),
             ('rows', ([0, 10], [nan, 10], 3)), ('node_offsets', ((0.6, 0.3), (0.0, 0.6), (nan, 0.6))),
             ('floor', ('top',)), ('network', ('', 'G B')))
    for name, vals in cases:
        for v in vals:
            refused(lambda name=name, v=v: survey(d, fs, **dict({'hsem': 20.0}, **{name: v})),
                    f'SurveySettings {name} = {v!r}', f'SurveySettings.{name} = {v!r}: ')
    dl = tmp / 'sett_land'
    fl = land(dl)
    for v in ((0.0, 0.0, 0.0), (1.0, nan, 0.0), (1.0, 0.0)):
        refused(lambda v=v: survey(dl, fl, hsem=20.0, fdir=v), f'SurveySettings fdir = {v}',
                f'SurveySettings.fdir = {v!r}: ')
    refused(lambda: survey(d, fs, hsem=20.0, rows=[3]), 'one row count on a marine model',
            'SurveySettings.rows has 1 entries; a marine model has two layers')
    refused(lambda: survey(d, fs, hsem=20.0, cpml=3, gpu=True), 'a marine C-PML on a GPU',
            'cannot run on a GPU')
    ## the controls: values at the edge of what works build the base survey
    survey(d, fs, out='same', hsem=20.0, margin=40.0, zmargin=40.0, nproc=(1, 1), courant=0.4,
           node_offsets=(0.3, 0.6), ppw_refuse=0.0, aspect_refuse=inf, msub_refuse=inf, cpml=0)
    check(files_of(d / 'same') == files_of(base / 'deck'),
          '[control] settings that work built another survey')
    ## a check limit that is NaN or not a number is refused naming it, as
    ## in the earthquake mode (issue #220): a NaN one switched its check
    ## off, so an under-resolved survey refused by default was written,
    ## and text or None ended in python's TypeError
    for name in ('ppw_warn', 'ppw_refuse', 'aspect_warn', 'aspect_refuse', 'msub_warn', 'msub_refuse'):
        for v in (nan, None, '5.0'):
            refused(lambda name=name, v=v: survey(d, fs, **{'hsem': 20.0, name: v}),
                    f'SurveySettings {name} = {v!r}', f'SurveySettings.{name} = {v!r}: ')
    refused(lambda: survey(d, fs, out='nan_ppw', hsem=20.0, margin=40.0, rows=[1, 10], ppw_refuse=nan),
            'an under-resolved survey at ppw_refuse = nan', 'SurveySettings.ppw_refuse = nan: ')
    check(not (d / 'nan_ppw').exists(), 'an under-resolved survey at ppw_refuse = nan wrote a file')
    ## the control: infinite limits, and an integer one too large for a
    ## double, can work and build the base survey
    survey(d, fs, out='lims', hsem=20.0, margin=40.0, ppw_warn=-inf, ppw_refuse=-inf, aspect_warn=inf,
           msub_warn=10 ** 400)
    check(files_of(d / 'lims') == files_of(base / 'deck'),
          '[control] infinite limits built another survey')
    ## its deck.json is RFC 8259 json, each infinite limit the text
    ## Infinity or -Infinity, which _deck_of reads back as the float; a
    ## survey with none is written as json.dumps wrote it before (issue
    ## #328)
    def no(word):
        raise ValueError(word)
    try:
        js = json.loads((d / 'lims' / 'deck.json').read_text(), parse_constant=no)
    except ValueError as exc:
        js = None
        check(False, f'infinite limits: deck.json is not RFC 8259 json ({exc})')
    if js is not None:
        keys = ('ppw_warn', 'ppw_refuse', 'aspect_warn')
        rd   = sv._deck_of(d / 'lims')
        got  = [js['settings'][k] for k in keys] + [js['resolution']['thresholds'][k] for k in keys]
        back = [rd['settings'][k] for k in keys] + [rd['resolution']['thresholds'][k] for k in keys]
        check(got == ['-Infinity', '-Infinity', 'Infinity'] * 2 and js['settings']['msub_warn'] == 10 ** 400,
              f'infinite limits: deck.json records {got}')
        check(back == [-inf, -inf, inf] * 2, f'infinite limits: _deck_of reads back {back}')
    D0 = survey(d, fs, out='js0', hsem=20.0, margin=40.0)
    check((d / 'js0' / 'deck.json').read_text() == json.dumps(D0, indent=1, default=sv._json) + '\n',
          '[control] the deck.json of a survey with no such value is not written as before')
    ## a refused limit is read by its own check alone, so it stops no
    ## other: each limit given as NaN, None or text is refused beside a
    ## hydrophone outside the model, and beside the under-resolved
    ## survey's refusal by another limit, every reason in one error and
    ## no file written, as check_deck refuses one of its four (issue
    ## #220, ruled 2026-12-03 21:26 MST)
    limits = ('ppw_warn', 'ppw_refuse', 'aspect_warn', 'aspect_refuse', 'msub_warn', 'msub_refuse')
    do     = tmp / 'sett_out'
    fo     = marine(do, hyd=[(300.0, 87.0, 30.0)])
    out    = 'receiver 0 at (300, 87) m is outside the model'
    low    = 'GLL points per minimum wavelength (vmin'
    for name in limits:
        for v in (nan, None, '5.0'):
            refused(lambda name=name, v=v: survey(do, fo, hsem=20.0, margin=40.0, **{name: v}),
                    f'SurveySettings {name} = {v!r} beside a hydrophone outside the model',
                    f'SurveySettings.{name} = {v!r}: ', out)
        if name != 'ppw_refuse':
            refused(lambda name=name: survey(d, fs, out='nan_low', hsem=20.0, margin=40.0, rows=[1, 10],
                                             **{name: nan}),
                    f'the under-resolved survey at {name} = nan', f'SurveySettings.{name} = nan: ', low)
    refused(lambda: survey(do, fo, hsem=20.0, margin=40.0, **dict.fromkeys(limits, nan)),
            'the six limits nan beside a hydrophone outside the model',
            *(f'SurveySettings.{name} = nan: ' for name in limits), out)
    check(not (do / 'deck').exists() and not (d / 'nan_low').exists(),
          'a survey refused for a limit beside another reason wrote a file')
    D = survey(d, fs, out='np', hsem=20.0, margin=40.0, nproc=(2, 3))
    check(D['mesh']['nex'] % 2 == 0 and D['mesh']['ney'] % 3 == 0,
          f'each MPI slice holds whole elements: {D["mesh"]["nex"]} x {D["mesh"]["ney"]}')
    ## check_survey called alone: a sample interval that cannot work is
    ## refused naming it, its one reason, whether fpeak is given or would
    ## come from the spectrum (write_survey takes the interval from the
    ## wavelet, which refuses it there); the wavelet's own interval, as a
    ## number or as text, is the control
    mdl = sv.read_survey_model(fs['vp'], fs['vs'], fs['rho'], bathy=fs['bathy'], log=quiet)
    sou = read(fs['sou'])[0].reshape(-1, 3)
    rec = read(fs['rec'])[0].reshape(-1, 3)
    for dt in (nan, inf, 0.0, -DTS, None, 'x'):
        for fp in (F0, None):
            what = f'check_survey at dt = {dt!r}, fpeak = {fp}'
            try:
                sv.check_survey(mdl, sou, ricker(), dt, sf.SurveySettings(fpeak=fp, hsem=20.0),
                                rec=rec, log=quiet)
                check(False, f'{what}: no refusal')
            except sf.Specfem3dError as exc:
                why = str(exc).splitlines()[1:]
                check(len(why) == 1 and why[0].strip().startswith(f'dt = {dt!r}: '),
                      f'{what}: {why}')
            except Exception as exc:
                check(False, f'{what}: {type(exc).__name__}: {exc}')
    plans = []
    for dt in (DTS, str(DTS)):
        try:
            plans.append(sv.check_survey(mdl, sou, ricker(), dt, sf.SurveySettings(hsem=20.0),
                                         rec=rec, log=quiet))
        except Exception as exc:
            check(False, f'[control] check_survey at dt = {dt!r}: {type(exc).__name__}: {exc}')
    check(len(plans) == 2 and plans[0]['DT'] == plans[1]['DT'] and plans[0]['dt'] == DTS,
          '[control] the wavelet\'s interval given as text made another plan')
    ## a step count above 2^31 - 1, the largest four-byte signed integer,
    ## is planned with a note naming NSTEP, NTSTEP_BETWEEN_OUTPUT_SEISMOS,
    ## the wavelet's nt and dt and m, and nothing is refused (issue #329,
    ## ruled 2026-12-03 23:16 MST); the suite's plan notes nothing of it
    i4 = 2 ** 31 - 1
    for cour, big in ((0.4, False), (1e-8, True)):
        what = f'check_survey at courant = {cour}'
        lg   = Log()
        try:
            plan = sv.check_survey(mdl, sou, ricker(), DTS,
                                   sf.SurveySettings(fpeak=F0, hsem=20.0, courant=cour, msub_warn=inf,
                                                     msub_refuse=inf), rec=rec, log=lg)
        except Exception as exc:
            check(False, f'{what}: {type(exc).__name__}: {exc}')
            continue
        n    = plan['NSTEP']
        said = [w for w in plan['warnings'] if 'NSTEP' in w]
        if not big:
            check(n <= i4 and not said and not lg.has('NSTEP'), f'[control] {what}: NSTEP {n}, {said}')
            continue
        check(n > i4 and len(said) == 1 and lg.has(said[0])
              and all(k in said[0] for k in (f'NSTEP = {n}', 'NTSTEP_BETWEEN_OUTPUT_SEISMOS', f'nt = {NTS}',
                                             f'dt = {DTS!r} s', f'm = {plan["m"]}', f'2^31 - 1 = {i4}')),
              f'{what}: NSTEP {n} and no note naming it, nt, dt and m in {plan["warnings"]}')


## ---------------------------------------------------------------- R: the RSF route

def test_route(tmp, base):
    ## R1: an (array, axes) pair builds the same survey as the RSF files
    d  = tmp / 'r1'
    fs = marine(d)

    def pair(p):
        a, ax, h = read(p)
        return (a, [(x.o, x.d, x.n, x.label, x.unit) for x in ax])
    arr = {k: pair(v) for k, v in fs.items()}
    survey(d, arr, hsem=20.0, margin=40.0)
    check(files_of(d / 'deck') == files_of(base / 'deck'),
          'R1: (array, axes) pairs built another survey than the RSF files')
    ## R2: the model stored x, y, z with its origin at (5000, -300): the
    ## same input files (axes from the labels, positions from the origin)
    d  = tmp / 'r2'
    l2 = Log()
    D  = survey(d, marine(d, order='xyz', origin=(5000.0, -300.0)), hsem=20.0, margin=40.0, log=l2)
    check(files_of(d / 'deck') == files_of(base / 'deck') and D['origin'] == [5000.0, -300.0],
          'R2: the model stored x, y, z with an origin built another survey')
    check(not l2.has('warning, axes'), f'the labelled x, y, z cube warned: {l2.lines}')
    ## an unlabelled cube is n1 = x; axes='zxy' reads the package's order, with no warning
    d  = tmp / 'r2u'
    lu = Log()
    survey(d, marine(d, order='zxy', labels=False), axes='zxy', hsem=20.0, margin=40.0, log=lu)
    check(files_of(d / 'deck') == files_of(base / 'deck'),
          'an unlabelled (z, x, y) cube read with axes=zxy built another survey')
    check(not lu.has('warning, axes'), f'axes=zxy warned: {lu.lines}')
    d   = tmp / 'r2n'
    log = Log()
    try:
        survey(d, marine(d, order='zxy', labels=False), hsem=20.0, margin=40.0, log=log)
        same = files_of(d / 'deck') == files_of(base / 'deck')
    except sf.Specfem3dError:
        same = False
    check(not same, '[control] the unlabelled (z, x, y) bytes read as (x, y, z) built the same survey')
    ## and they are warned about, one line per cube naming it and the order taken (#375)
    warn = [s for s in log.lines if s.startswith('warning, axes: ')]
    keys = ('vp', 'vs', 'rho')
    check(len(warn) == len(keys)
          and all(f'{k} ({d / (k + ".rsf")}): unlabelled axes and no axes=, taken as n1 = x, '
                  f'n2 = y, n3 = z' in s and 'label the axes' in s and 'axes=zxy' in s
                  for k, s in zip(keys, warn)),
          f'the unlabelled (z, x, y) cube\'s warnings: {warn}')
    ## the warning is on stderr when no log is given
    import contextlib
    import io
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        try:
            sv.read_survey_model(d / 'vp.rsf', d / 'vs.rsf', d / 'rho.rsf')
        except sf.Specfem3dError:
            pass
    check(f'[specfem3d] warning, axes: vp ({d / "vp.rsf"}): ' in err.getvalue(),
          f'no warning on stderr: {err.getvalue()!r}')
    ## R3: without bathy the sea floor is the first vs > 0 sample of each
    ## column, floor='mid' half a sample above it
    d  = tmp / 'r3'
    fs = {k: v for k, v in marine(d).items() if k != 'bathy'}
    survey(d, fs, out='s', hsem=40.0, margin=0.0, rows=None, resolution=False)
    survey(d, fs, out='m', hsem=40.0, margin=0.0, floor='mid', resolution=False)
    fl = {k: -np.loadtxt(d / k / 'DATA' / 'meshfem3D_files' / 'seafloor.dat') for k in ('s', 'm')}
    x, y = grid_xy()
    Bt = bathy(x[None, :], y[:, None])
    check(np.allclose(fl['s'], 10.0 * np.ceil(Bt / 10.0).ravel()) and np.allclose(fl['s'] - fl['m'], 5.0),
          'R3: the staircase sea floor, and floor=mid half a sample above it')
    ## bathy more than a depth step from the cube's sea floor is refused
    d  = tmp / 'r3b'
    fs = marine(d)
    write(d / 'bathy.rsf', Bt - 25.0, [rsf.Axis(25, HH, 0.0, 'x', 'm'), rsf.Axis(21, HH, 0.0, 'y', 'm')],
          dtype='float64')
    refused(lambda: survey(d, fs, hsem=20.0), 'a bathy 25 m off the cube', 'within one depth step')


## ---------------------------------------------------------------- G, T, C: land, topography, the C-PML

def test_land(tmp):
    d  = tmp / 'g'
    D  = survey(d, land(d), hsem=20.0, margin=0.0, fdir=(1.0, 2.0, 2.0))
    dd = d / 'deck' / 'DATA'
    fs = (dd / 'FORCESOLUTION').read_text().split('\n')

    def val(key):
        return num([ln for ln in fs if ln.startswith(key)][0].split(':')[1].strip())
    st = [ln.split() for ln in open(dd / 'STATIONS')]
    itf = [ln for ln in open(dd / 'meshfem3D_files' / 'interfaces.dat') if not ln.startswith('#')]
    check(D['kind'] == 'land' and D['mesh']['nz_water'] == 0 and itf[0].split() == ['1']
          and abs(val('component dir vect source E') - 1 / 3) < 1e-15
          and abs(val('component dir vect source N') - 2 / 3) < 1e-15
          and abs(val('component dir vect source Z_UP') + 2 / 3) < 1e-15
          and val('depth') == -40.0 and fs[7].split(':')[1].strip() == '1.d0'
          and np.allclose([[float(s[3]), float(s[2]), -float(s[5])] for s in st], LGEO)
          and par(dd / 'Par_file')['SAVE_SEISMOGRAMS_PRESSURE'] == '.false.'
          and np.allclose(np.loadtxt(dd / 'stf.txt')[:2 * NTS:2], ricker(), atol=1e-6),
          'G1: vs > 0 everywhere is a land survey: one layer under a free surface, the force '
          'with its z turned up, factor 1, the wavelet itself, geophones at their depths, no pressure')
    e  = tmp / 'g_ex'
    survey(e, land(e), hsem=20.0, source='explosion')
    cm = (e / 'deck' / 'DATA' / 'CMTSOLUTION').read_text()
    check(cm.count('1.0e7') == 3 and par(e / 'deck' / 'DATA' / 'Par_file')['USE_FORCE_POINT_SOURCE']
          == '.false.' and not (e / 'deck' / 'DATA' / 'FORCESOLUTION').exists(),
          'G2: an explosion is a CMTSOLUTION of 1 N m (1e7 dyne cm three times), no force file')
    refused(lambda: survey(tmp / 'g_exf', land(tmp / 'g_exf'), hsem=20.0, source='explosion',
                           fdir=(0.0, 0.0, 1.0)),
            'an explosion given fdir (G2 is its control)',
            "SurveySettings.fdir with source = 'explosion': fdir is the direction of a force")
    s0 = tmp / 'g_surf'
    refused(lambda: survey(s0, land(s0, src=(77.0, 101.0, 0.0)), hsem=20.0, source='explosion'),
            'G3: an explosion on the free surface', 'radiates nothing')
    log = Log()
    f2  = tmp / 'g_face'
    survey(f2, land(f2, src=(80.0, 101.0, 40.0)), hsem=20.0, source='explosion', log=log)
    check(log.has('the explosion is on an element face (x'),
          'an explosion on an element face is noted')
    refused(lambda: survey(tmp / 'g_dt', land(tmp / 'g_dt'), hsem=20.0, zref='datum'),
            'T4: zref without topo', 'SurveySettings.zref is for a land model with topo')


def sem_elev(x, y):
    '''the solver's ground by hand: the hill at the 20 m element corners,
    bilinear inside an element.'''
    i, j = min(int(x // 20), NC[0] // 2 - 1), min(int(y // 20), NC[1] // 2 - 1)
    a_, b_ = x / 20 - i, y / 20 - j

    def c(ii, jj):
        return hill(20.0 * ii, 20.0 * jj)
    return (1 - b_) * ((1 - a_) * c(i, j) + a_ * c(i + 1, j)) + b_ * ((1 - a_) * c(i, j + 1) + a_ * c(i + 1, j + 1))


def test_topo(tmp):
    t0 = tmp / 't0'
    D  = survey(t0, topo(t0), hsem=20.0, margin=0.0)
    dd = t0 / 'deck' / 'DATA'
    zs = np.array([float(ln.split()[5]) for ln in open(dd / 'STATIONS')])
    want = np.array([sem_elev(x, y) - z for x, y, z in LGEO])
    x, y = grid_xy()
    Et = hill(x[None, :], y[:, None])
    itf = (dd / 'meshfem3D_files' / 'interfaces.dat').read_text().splitlines()
    dep = num([ln for ln in (dd / 'FORCESOLUTION').read_text().splitlines()
               if ln.startswith('depth')][0].split()[1])
    rng = max(hill(20.0 * i, 20.0 * j) for i in range(NC[0] // 2 + 1) for j in range(NC[1] // 2 + 1))
    check(np.abs(zs - want).max() < 1e-6
          and np.allclose(np.loadtxt(dd / 'meshfem3D_files' / 'top.dat').reshape(21, 25), Et, atol=1e-8)
          and any(ln.split()[:3] == ['.true.', '25', '21'] for ln in itf)
          and abs(dep - (sem_elev(77.0, 101.0) - 40.0)) < 1e-6 and abs(D['topo']['range'][1] - rng) < 1e-9,
          'T1: topo is the mesher\'s top interface (x fastest); the source and the geophones '
          'are placed from the solver\'s own ground, depth below it')
    off = float(np.abs(zs[:2] - np.array([hill(x_, y_) for x_, y_, _ in LGEO[:2]])).max())
    check(off > 0.05, f'T1-c [control]: the same stations against the given ground miss by {off:.2f} m')
    t1 = tmp / 't1'
    zr = np.array([z - sem_elev(x_, y_) for x_, y_, z in LGEO])
    survey(t1, topo(t1, rec_z=zr, sou_z=40.0 - sem_elev(77.0, 101.0)), hsem=20.0, margin=0.0,
           zref='datum')
    same = all((t0 / 'deck' / 'DATA' / n).read_text() == (t1 / 'deck' / 'DATA' / n).read_text()
               for n in ('STATIONS', 'FORCESOLUTION'))
    check(same, 'T2: zref=datum (the model\'s own z) writes the stations and source of zref=surface')
    tm = 'DATA/tomo_files/tomography_model.xyz'
    ea, ef, e1 = tmp / 't2', tmp / 't3', tmp / 't3c'
    survey(ea, topo(ea, mode='air'), hsem=20.0, margin=0.0)
    survey(ef, topo(ef, mode='filled'), hsem=20.0, margin=0.0)
    survey(e1, topo(e1, mode='filled1'), hsem=20.0, margin=0.0)
    check((ea / 'deck' / tm).read_text() == (ef / 'deck' / tm).read_text(),
          'T3: air above the ground (vs 0, vp 340) never reaches the mesh: the tomography file '
          'is that of the model continued upward by hand')
    check((ea / 'deck' / tm).read_text() != (e1 / 'deck' / tm).read_text(),
          'T3-c [control]: continued from one sample deeper, the file differs')
    t4 = tmp / 't4'
    tf = topo(t4)
    x, y = grid_xy()
    write(t4 / 'bathy.rsf', hill(x[None, :], y[:, None]), [rsf.Axis(25, HH, 0.0, 'x', 'm'),
                                                           rsf.Axis(21, HH, 0.0, 'y', 'm')], dtype='float64')
    refused(lambda: survey(t4, dict(tf, bathy=t4 / 'bathy.rsf'), hsem=20.0), 'T4: topo with bathy',
            'bathy with topo')
    t5 = tmp / 't5'
    refused(lambda: survey(t5, topo(t5, rec_z=np.array([-60.0, 0.0, 30.0])), hsem=20.0, zref='datum'),
            'T4: a geophone above the ground under zref=datum', 'above the ground')
    t6 = tmp / 't6'
    refused(lambda: survey(t6, {k: v for k, v in topo(t6, mode='air').items() if k != 'topo'}, hsem=20.0),
            'T4: an air model without topo', 'the depth axis starts at -40 m')
    t7 = tmp / 't7'
    log = Log()
    survey(t7, topo(t7), hsem=20.0, log=log, margin=0.0)
    check(not log.has('below the highest ground'), 'a model starting above the ground is not noted')


def test_cpml(tmp):
    d  = tmp / 'c1'
    D  = survey(d, marine(d), hsem=20.0, cpml=3)
    dd = d / 'deck' / 'DATA'
    p  = par(dd / 'Par_file')
    mp = par(dd / 'meshfem3D_files' / 'Mesh_Par_file')
    hs = D['mesh']['hsem']
    itf = [ln.strip() for ln in (dd / 'meshfem3D_files' / 'interfaces.dat').read_text().splitlines()
           if ln.strip() and not ln.startswith('#')]
    check(p['PML_CONDITIONS'] == '.true.' and p['STACEY_ABSORBING_CONDITIONS'] == '.false.'
          and num(p['f0_FOR_PML']) == F0 and p['PML_INSTEAD_OF_FREE_SURFACE'] == '.false.'
          and all(num(mp['THICKNESS_OF_%s_PML' % c]) == 3 * hs for c in 'XYZ')
          and mp['ADD_PML_AS_EXTRA_MESH_LAYERS'] == '.false.'
          and itf[0] == '3' and itf[2] == 'pmltop.dat'
          and itf[-3:] == ['3', str(D['mesh']['nz_solid']), str(D['mesh']['nz_water'])]
          and np.allclose(np.loadtxt(dd / 'meshfem3D_files' / 'pmltop.dat'), D['box']['z_sem_bottom'] + 3 * hs)
          and D['box']['xmin'] == -3 * hs and D['box']['z_sem_bottom'] == -(D['box']['zbot'] + 3 * hs)
          and D['absorb']['kind'] == 'cpml',
          'C1 (C-PML): C-PML on and Stacey off, f0_FOR_PML the peak, the three thicknesses and '
          'the margins 3 elements, a flat interface at the model\'s bottom over 3 rows')
    e  = tmp / 'c0'
    survey(e, marine(e), hsem=20.0)
    p0 = par(e / 'deck' / 'DATA' / 'Par_file')
    check(p0['PML_CONDITIONS'] == '.false.' and p0['STACEY_ABSORBING_CONDITIONS'] == '.true.'
          and p0['f0_FOR_PML'] == '1.0'
          and not (e / 'deck' / 'DATA' / 'meshfem3D_files' / 'pmltop.dat').exists(),
          'C1-c [control]: without cpml the survey has Stacey faces, two interfaces, and '
          'the template\'s C-PML keys untouched')
    log = Log()
    survey(tmp / 'c_note', marine(tmp / 'c_note'), hsem=20.0, cpml=3, margin=100.0, log=log)
    check(log.has('cpml = 3 sets the margins to 60 m') and log.has('of the fastest P wavelength'),
          'a C-PML that overrides the margin, and one under half a P wavelength, are noted')


## ---------------------------------------------------------------- D: the import

def sig(t, w):
    return np.sin(w * t) * t


def synthetic(D, deck_dir, grad=(0.5, -0.25, 0.125), net='GB'):
    '''seismograms of fields linear in (x, y, depth), each station's own,
    four-byte binary as the run writes them.'''
    T  = D['time']
    ts = np.arange(T['n_samples']) * T['sample_dt']
    out = Path(deck_dir, 'OUTPUT_FILES')
    for s in D['stations']:
        lin = grad[0] * s['x'] + grad[1] * s['y'] + grad[2] * s.get('z', s['depth'])
        ((1.0 + lin) * sig(ts, 40.0)).astype('<f4').tofile(out / f'{net}.{s["name"]}.FXP.semp')
        for c, w in (('X', 31.0), ('Y', 37.0), ('Z', 43.0)):
            ((2.0 + lin) * sig(ts, w)).astype('<f4').tofile(out / f'{net}.{s["name"]}.FX{c}.semv')


def test_import(tmp, base):
    d = tmp / 'imp'
    shutil.copytree(base / 'deck', d)
    D = json.loads((d / 'deck.json').read_text())
    synthetic(D, d)
    fl = solver_floor(d, D)
    g  = (0.5, -0.25, 0.125)
    rel = lambda a, b: float(np.abs(a - b).max() / np.abs(b).max())    # noqa: E731
    for clock, kp, kv in (('staggered', 0.5, 1.0), ('dt', 0.0, 0.0)):
        R  = sf.survey_records(d, clock)
        tp = (np.arange(NTS) + kp) * DTS
        tv = (np.arange(NTS) + kv) * DTS
        exh = np.stack([(1.0 + g[0] * x + g[1] * y + g[2] * z) * sig(tp, 40.0) for x, y, z in HYD])
        bn  = [float(fl.depth(x, y)) for x, y in NODES]
        exn = np.stack([(1.0 + g[0] * x + g[1] * y + g[2] * b) * sig(tp, 40.0)
                        for (x, y), b in zip(NODES, bn)])
        check(rel(R['p'], exh) < 1e-6 and rel(R['nodep'], exn) < 1e-5 and abs(R['t_p'][0] - kp * DTS) < 1e-18,
              f'D1 ({clock}): pressure at (k + {kp}) dt, the nodes\' extrapolated onto the sea floor')
        shf = np.stack([(1.0 + g[0] * x + g[1] * y + g[2] * z) * sig(tp + (0.5 - 2.0 * kp) * DTS, 40.0)
                        for x, y, z in HYD])
        check(rel(R['p'], shf) > 1e-3, f'D1-c ({clock}) [control]: the same samples on the other clock miss')
        ex = {c: np.stack([(2.0 + g[0] * x + g[1] * y + g[2] * b) * sig(tv, w)
                           for (x, y), b in zip(NODES, bn)]) for c, w in (('vx', 31.0), ('vy', 37.0), ('vz', 43.0))}
        check(rel(R['vx'], ex['vx']) < 1e-5 and rel(R['vy'], ex['vy']) < 1e-5
              and rel(R['vz'], -ex['vz']) < 1e-5,
              f'D2 ({clock}): the nodes\' velocities at (k + {kv}) dt, vz flipped to z down')
        check(rel(R['vz'], ex['vz']) > 1.0, f'D2-c ({clock}) [control]: without the flip vz misses')
    ## the gathers as RSF, and the coordinates in the model's frame
    keys = sf.import_survey(d, p=tmp / 'p.rsf', nodep=tmp / 'np.rsf', vz=tmp / 'vz.rsf',
                            reccoord=tmp / 'rc.rsf', nodecoord=tmp / 'nc.rsf', clock='staggered', log=quiet)
    p, pax, ph = read(tmp / 'p.rsf')
    vz, vax, vh = read(tmp / 'vz.rsf')
    R = sf.survey_records(d, 'staggered')
    check([a.n for a in pax] == [NTS, 2, 1] and abs(pax[0].o - 0.5 * DTS) < 1e-12
          and abs(vax[0].o - DTS) < 1e-12 and abs(pax[0].d - DTS) < 1e-12 and pax[1].label == 'receiver'
          and vax[1].label == 'node' and np.allclose(p[0], R['p'], rtol=1e-6, atol=0)
          and vh['vz'].startswith('positive down') and ph['clock'] == 'staggered'
          and keys['comp'] == 'vz', 'the gathers: n1 t on its clock, n2 receiver, n3 shot')
    rc, _, _ = read(tmp / 'rc.rsf')
    nc, _, _ = read(tmp / 'nc.rsf')
    check(np.abs(rc - HYD).max() < 1e-9 and np.abs(nc[:, :2] - NODES).max() < 1e-9
          and np.abs(nc[:, 2] - np.array([fl.depth(x, y) for x, y in NODES]).ravel()).max() < 1e-9,
          'reccoord and nodecoord: the points in the model\'s frame, a node on the solver\'s sea floor')
    refused(lambda: sf.import_survey(d, p=tmp / 'x.rsf', clock='both', log=quiet), 'a bad clock', 'clock=')
    ## D6: a missing seismogram is an error naming the station
    (d / 'OUTPUT_FILES' / 'GB.H000001.FXP.semp').unlink()
    refused(lambda: sf.survey_records(d), 'D6: a missing seismogram', '0 files match station H000001')
    ## land: no pressure
    gl = tmp / 'imp_land'
    Dl = survey(gl, land(gl), hsem=20.0)
    refused(lambda: sf.import_survey(gl / 'deck', p=tmp / 'lp.rsf', log=quiet), 'G3: p on a land survey',
            'a land survey records no pressure')
    synthetic(Dl, gl / 'deck')
    R = sf.survey_records(gl / 'deck')
    want = np.stack([-(2.0 + g[0] * x + g[1] * y + g[2] * z) * sig(np.arange(NTS) * DTS, 43.0)
                     for x, y, z in LGEO])
    check(rel(R['vz'], want) < 1e-5, 'the geophones\' vz on the dt clock, flipped')


## ---------------------------------------------------------------- DAS rows (sect. 11.11)

## the self-test's cable: rows 0 and 2 lie on an element face in x at
## hsem = 20 m, margin = 40 m (x = 100 and 140 m), row 1 inside
DAS = np.array([(100.0, 90.0, 0.0, 0.8, 0.0, 0.6, 0.5, 0), (130.0, 90.0, 0.0, 0.8, 0.0, 0.6, 0.5, 0),
                (140.0, 110.0, 0.0, 0.0, 1.0, 0.0, 1.0, 1)])


def das_file(path, rows):
    rows = np.asarray(rows, float).reshape(-1, 8)
    write(path, rows, [rsf.Axis(8, 1.0, 0.0, 'x,y,depth,tx,ty,tz,weight,channel'),
                       rsf.Axis(len(rows), 1.0, 0.0, 'row')], dtype='float64')
    return path


def dsig(t, w):
    return np.sin(w * t) + w * t * np.cos(w * t)


def strain_files(D, deck_dir, grad=(0.5, -0.25, 0.125), net='GB'):
    '''ASCII strain seismograms (time, value), as the solver writes them
    whatever USE_BINARY_FOR_SEISMOGRAMS says: component j of a field
    linear in (x, y, depth), (3 + lin) (j + 1) sig(t, 23).'''
    T  = D['time']
    ts = np.arange(T['n_samples']) * T['sample_dt']
    out = Path(deck_dir, 'OUTPUT_FILES')
    for s in D['stations']:
        if not s['kind'].startswith('das_'):
            continue
        lin = grad[0] * s['x'] + grad[1] * s['y'] + grad[2] * s['depth']
        for j, ij in enumerate(sv.SIJ):
            np.savetxt(out / f'{net}.{s["name"]}.S{ij}.semd',
                       np.column_stack([ts, (3.0 + lin) * (j + 1) * sig(ts, 23.0)]))


def das_expected(D, fl, tv, flip=True, grad=(0.5, -0.25, 0.125)):
    '''the closed form of each channel's strain and rate at times tv,
    from the rows deck.json records and the solver's sea floor.'''
    rows = np.asarray(D['das']['rows'])
    nch  = int(rows[:, 7].max()) + 1
    e, r = np.zeros((nch, len(tv))), np.zeros((nch, len(tv)))
    for x, y, dep, tx, ty, tz, w, ch in rows:
        t = np.array([tx, ty, -tz if flip else tz])
        a = 3.0 + grad[0] * x + grad[1] * y + grad[2] * (float(fl.depth(x, y)) + dep)
        c = (t[0] ** 2 * 1 + t[1] ** 2 * 2 + t[2] ** 2 * 3
             + 2 * (t[0] * t[1] * 4 + t[0] * t[2] * 5 + t[1] * t[2] * 6))
        e[int(ch)] += w * a * c * sig(tv, 23.0)
        r[int(ch)] += w * a * c * dsig(tv, 23.0)
    return e, r


def test_das(tmp, base):
    d  = tmp / 'das'
    fs = dict(marine(d), das=das_file(d / 'das.rsf', DAS))
    log = Log()
    D  = survey(d, fs, hsem=20.0, margin=40.0, log=log)
    A  = d / 'deck'
    rows = np.asarray(D['das']['rows'])
    ## the face split: rows 0 and 2 in two each, 0.2 m off the face, row 1 alone
    check(len(rows) == 5 and D['counts']['das_rows'] == 5 and D['counts']['das_rows_split'] == 2
          and np.allclose(sorted(rows[rows[:, 7] == 1, 0]), [139.8, 140.2])
          and np.allclose(sorted(rows[np.isclose(rows[:, 1], 90.0), 0]), [99.8, 100.2, 130.0])
          and np.allclose(rows[np.isclose(rows[:, 0], 130.0), 6], 0.5)
          and np.allclose(rows[np.isclose(rows[:, 0], 99.8), 6], 0.25)
          and abs(rows[rows[:, 7] == 1, 6].sum() - 1.0) < 1e-12
          and log.has('2 DAS row(s) on an element face'),
          'D7: a DAS row on an element face split in 2, 0.2 m off it on either side, the weight '
          'shared; a row inside an element left alone; noted')
    ## the stations: DA and DB a1 and a2 under the row on the solver's sea floor
    st = [ln.split() for ln in open(A / 'DATA' / 'STATIONS')]
    nd = {s[0]: (float(s[3]), float(s[2]), -float(s[5])) for s in st}
    fl = solver_floor(A, D)
    a1, a2 = D['node_offsets']
    e  = max(max(abs(nd['DA%05d' % i][2] - (float(fl.depth(r[0], r[1])) + r[2] + a1)),
                 abs(nd['DB%05d' % i][2] - (float(fl.depth(r[0], r[1])) + r[2] + a2)),
                 abs(nd['DA%05d' % i][0] - r[0]), abs(nd['DB%05d' % i][1] - r[1]))
             for i, r in enumerate(rows))
    check(sum(1 for s in st if s[0][:2] in ('DA', 'DB')) == 2 * len(rows) and e < 1e-8,
          f'A2-DAS: each row a pair of strain stations {a1} and {a2} m under it on the solver\'s '
          f'sea floor, read back from seafloor.dat: {e:.1e} m')
    p  = par(A / 'DATA' / 'Par_file')
    pb = par(base / 'deck' / 'DATA' / 'Par_file')
    check(p['SAVE_SEISMOGRAMS_STRAIN'] == '.true.' and pb['SAVE_SEISMOGRAMS_STRAIN'] == '.false.'
          and p['SAVE_SEISMOGRAMS_VELOCITY'] == '.true.' and p['SAVE_SEISMOGRAMS_PRESSURE'] == '.true.',
          'A4-DAS: SAVE_SEISMOGRAMS_STRAIN set with DAS rows, and not without them [control]')
    same = {k: v for k, v in files_of(A).items() if k not in ('STATIONS', 'Par_file')}
    check(same == {k: v for k, v in files_of(base / 'deck').items() if k not in ('STATIONS', 'Par_file')},
          'the DAS rows change STATIONS and Par_file only')
    ## das_face = 0 leaves the rows on the faces; a row on an edge is split in 4
    d0 = tmp / 'das0'
    D0 = survey(d0, dict(marine(d0), das=das_file(d0 / 'das.rsf', DAS)), hsem=20.0, margin=40.0,
                das_face=0.0)
    check(len(D0['das']['rows']) == 3 and D0['counts']['das_rows_split'] == 0,
          'D7-c [control]: das_face = 0 leaves the rows on the faces')
    r4, par4, n4 = sv.split_das_rows([(100.0, 100.0, 0.0, 1, 0, 0, 1.0, 0)], 20.0, (-40.0, -40.0),
                                     (280.0, 240.0))
    check(n4 == 1 and len(r4) == 4 and np.allclose(sorted(set(r4[:, 0])), [99.8, 100.2])
          and np.allclose(sorted(set(r4[:, 1])), [99.8, 100.2]) and np.allclose(r4[:, 6], 0.25)
          and list(par4) == [0, 0, 0, 0], 'D7: a row on an element edge split in 4, a quarter of '
                                          'the weight each')
    r1, _, n1 = sv.split_das_rows([(0.0, 95.0, 0.0, 1, 0, 0, 1.0, 0)], 20.0, (0.0, 0.0), (240.0, 200.0))
    check(n1 == 0 and len(r1) == 1 and np.allclose(r1[0, :2], [0.2, 95.0]) and r1[0, 6] == 1.0,
          'D7: a row on the mesh\'s own face moves inside it whole')
    ## the reading and the contraction, against the closed form, both clocks
    shutil.rmtree(A / 'OUTPUT_FILES')
    (A / 'OUTPUT_FILES').mkdir()
    synthetic(D, A)
    strain_files(D, A)
    for clock, kv in (('staggered', 1.0), ('dt', 0.0)):
        R  = sf.survey_records(A, clock)
        tv = (np.arange(NTS) + kv) * DTS
        ee, er = das_expected(D, fl, tv)
        rel = lambda a, b: float(np.abs(a - b).max() / np.abs(b).max())    # noqa: E731
        check(R['strain'].shape == (2, NTS) and rel(R['strain'], ee) < 1e-6,
              f'D3 ({clock}): the strain, the tangent (z turned up) contracted with the pairs\' '
              f'strain extrapolated onto the row, the weighted rows summed per channel: '
              f'{rel(R["strain"], ee):.1e}')
        check(rel(R['strainrate'], er) < 2e-4,
              f'D3 ({clock}): the strain rate by a centred time difference: '
              f'{rel(R["strainrate"], er):.1e}')
        bad_e, bad_r = das_expected(D, fl, tv, flip=False)
        check(rel(R['strain'], bad_e) > 0.1 and rel(R['strainrate'], bad_r) > 0.1,
              f'D3-c ({clock}) [control]: the tangent\'s z left down against the solver\'s z-up '
              f'strain misses')
        late = das_expected(D, fl, tv + DTS)[0]
        check(rel(R['strain'], late) > 1e-2, f'D3-c ({clock}) [control]: the strain a step late misses')
    ## the gathers
    keys = sf.import_survey(A, strain=tmp / 'e.rsf', strainrate=tmp / 'edot.rsf', clock='staggered',
                            log=quiet)
    R    = sf.survey_records(A, 'staggered')
    ea, eax, eh = read(tmp / 'e.rsf')
    ra, rax, rh = read(tmp / 'edot.rsf')
    check([a.n for a in eax] == [NTS, 2, 1] and eax[1].label == 'channel' and abs(eax[0].o - DTS) < 1e-12
          and np.allclose(ea[0], R['strain'], rtol=1e-6, atol=0)
          and np.allclose(ra[0], R['strainrate'], rtol=1e-6, atol=0) and eh['comp'] == 'strain'
          and 'rate' in rh['das'] and keys['comp'] == 'strainrate',
          'the DAS gathers: n1 t on the velocity\'s clock, n2 channel, n3 shot; strain and rate')
    refused(lambda: sf.import_survey(base / 'deck', strain=tmp / 'x.rsf', log=quiet),
            'strain= on a survey without DAS rows', 'has no DAS rows')
    ## a survey of DAS rows alone has receivers
    dd = tmp / 'das_only'
    Dd = survey(dd, dict(marine(dd, hyd=None, nodes=None), das=das_file(dd / 'das.rsf', DAS[1:2])),
                hsem=20.0, margin=40.0)
    check(Dd['counts']['das_rows'] == 1 and Dd['counts']['stations'] == 2,
          'a survey of DAS rows alone is written')
    ## refusals, each a one-thing-wrong copy, and land
    cases = (('a DAS row above the sea floor', [(100.0, 90.0, -5.0, 1, 0, 0, 1.0, 0)], {},
              'above the sea floor'),
             ('a DAS channel that is not whole', [(100.0, 90.0, 0.0, 1, 0, 0, 1.0, 1.5)], {},
              'not a whole number'),
             ('a DAS row outside the model', [(300.0, 90.0, 0.0, 1, 0, 0, 1.0, 0)], {},
              'DAS row 0 at (300, 90) m is outside the model'),
             ('a DAS row whose pair is under the model', [(130.0, 90.0, 199.8, 1, 0, 0, 1.0, 0)], {},
              'below the model\'s bottom'),
             ('a NaN DAS weight', [(130.0, 90.0, 0.0, 1, 0, 0, float('nan'), 0)], {},
              'the first, nan, is the weight of row 0'),
             ('das_face of 0.6', DAS, {'das_face': 0.6}, 'SurveySettings.das_face = 0.6'))
    for i, (what, rows_, kw, needle) in enumerate(cases):
        dc = tmp / f'das_c{i}'
        refused(lambda dc=dc, rows_=rows_, kw=kw: survey(dc, dict(marine(dc), das=das_file(dc / 'das.rsf', rows_)),
                                                          **dict({'hsem': 20.0, 'margin': 40.0}, **kw)),
                f'{what} refused', needle)
        check(not (dc / 'deck').exists(), f'{what}: a file was written')
    dc = tmp / 'das_n1'
    dc.mkdir(parents=True)
    write(dc / 'das.rsf', np.zeros((2, 7)), [rsf.Axis(7, 1.0, 0.0), rsf.Axis(2, 1.0, 0.0)], dtype='float64')
    refused(lambda: survey(dc, dict(marine(dc), das=dc / 'das.rsf'), hsem=20.0, margin=40.0),
            'DAS rows of n1 = 7 refused', 'n1 = 8 is needed')
    gl = tmp / 'das_land'
    refused(lambda: survey(gl, dict(land(gl), das=das_file(gl / 'das.rsf', DAS)), hsem=20.0),
            'DAS rows on a land model refused in one sentence', 'das rows are marine only for now')
    refused(lambda: survey(gl, land(gl), hsem=20.0, das_face=0.02),
            'das_face on a land model refused', 'SurveySettings.das_face splits marine DAS rows')
    log = Log()
    dn = tmp / 'das_note'
    survey(dn, dict(marine(dn), das=das_file(dn / 'das.rsf', [(130.0, 90.0, 0.0, 2.0, 0, 0, 1.0, 2)])),
           hsem=20.0, margin=40.0, log=log)
    check(log.has('DAS channel(s) 0, 1 have no row') and log.has('not of unit length'),
          'a channel with no row, and a tangent not of unit length, are noted, not refused')


## ---------------------------------------------------------------- install and run

FAKE_SOLVER = '''#!{py}
## a stand-in solver: binary seismograms of the run's size for every
## station of DATA/STATIONS, and the solver's closing line
import numpy as np
from pathlib import Path
def key(k):
    for line in open('DATA/Par_file'):
        s = line.split('#', 1)[0]
        if '=' in s and s.split('=', 1)[0].strip() == k:
            return s.split('=', 1)[1].strip()
ns = int(key('NSTEP')) // int(key('NTSTEP_BETWEEN_OUTPUT_SAMPLE'))
for i, line in enumerate(open('DATA/STATIONS')):
    name, net = line.split()[:2]
    for c, ext in (('P', 'semp'), ('X', 'semv'), ('Y', 'semv'), ('Z', 'semv')):
        (np.arange(ns) + 1000.0 * i).astype('<f4').tofile('OUTPUT_FILES/%s.%s.FX%s.%s' % (net, name, c, ext))
Path('OUTPUT_FILES/output_solver.txt').write_text('{solved}\\n')
'''


def fake_install(tmp):
    b = tmp / 'bin'
    b.mkdir(exist_ok=True)
    (b / 'xmeshfem3D').write_text('#!/bin/sh\necho db > OUTPUT_FILES/DATABASES_MPI/proc000000.bin\n')
    (b / 'xgenerate_databases').write_text('#!/bin/sh\nexit 0\n')
    (b / 'xspecfem3D').write_text(FAKE_SOLVER.format(py=sys.executable, solved=sf.SOLVED))
    for p in b.iterdir():
        p.chmod(0o755)
    return b


def test_install_and_run(tmp, base):
    env  = {k: v for k, v in os.environ.items() if not k.startswith('SPECFEM')}
    inst = sf.Install.resolve(env=dict(env, SPECFEM_BIN=str(fake_install(tmp))))
    run  = tmp / 'run'
    shutil.copytree(base / 'deck', run)
    rec = sf.run_mesher(run, inst)
    sf.run_solver(run, inst, pause=0.0)
    check('xmeshfem3D' in rec and (run / 'OUTPUT_FILES' / 'done').exists(),
          'the stand-in mesher and solver ran in the survey folder')
    R = sf.survey_records(run, 'dt')
    check(np.array_equal(R['p'][1], 1000.0 + 2.0 * np.arange(NTS)),
          'the stand-in run imported: hydrophone 1 on the dt clock is its samples 2 k')


## ---------------------------------------------------------------- the stored surveys

def tokens(text):
    return [num(t) for line in text.splitlines() if not line.startswith('#') for t in line.split()]


def same_numbers(a, b, tol_abs=1e-9, tol_rel=1e-11, net=None):
    '''(equal, worst) of two token lists: numbers within tolerance,
    words equal (net names a network pair taken as equal).'''
    if len(a) != len(b):
        return False, f'{len(a)} tokens against {len(b)}'
    worst = 0.0
    for x, y in zip(a, b):
        if isinstance(x, float) and isinstance(y, float):
            e = abs(x - y)
            worst = max(worst, e)
            if e > tol_abs + tol_rel * abs(y):
                return False, f'{x!r} against {y!r}'
        elif x != y and (x, y) != net:
            return False, f'{x!r} against {y!r}'
    return True, worst


def compare_case(name, kept, tmp, label):
    '''gabbro's survey of a stored case against what the package wrote
    (kept: a folder as make_sf3d_survey.keep writes it).'''
    c    = make.CASES[name]
    fs   = make.inputs(name, tmp / name / 'in')
    kw   = dict(c['settings'], fpeak=make.FPEAK)
    D    = survey(tmp / name, fs, out='g', **kw)
    g    = tmp / name / 'g' / 'DATA'
    kept = Path(kept)
    ok   = []
    for f, rel in (('STATIONS', 'STATIONS'), ('FORCESOLUTION', 'FORCESOLUTION'),
                   ('CMTSOLUTION', 'CMTSOLUTION'), ('interfaces.dat', 'meshfem3D_files/interfaces.dat'),
                   ('seafloor.dat', 'meshfem3D_files/seafloor.dat'), ('top.dat', 'meshfem3D_files/top.dat'),
                   ('pmltop.dat', 'meshfem3D_files/pmltop.dat')):
        if not (kept / f).exists():
            ok.append(check(not (g / rel).exists(), f'{label} {name}: gabbro wrote {f}, the package did not'))
            continue
        eq, worst = same_numbers(tokens((g / rel).read_text()), tokens((kept / f).read_text()),
                                 net=('GB', 'CW'))
        ok.append(check(eq, f'{label} {name}: {f} differs: {worst}'))
    ## stf.txt: an FFT made it
    a, b = np.loadtxt(g / 'stf.txt'), np.loadtxt(kept / 'stf.txt')
    ok.append(check(a.shape == b.shape and np.abs(a - b).max() <= 1e-8 * np.abs(b).max(),
                    f'{label} {name}: stf.txt differs'))
    ## the tomography file: written by write_tomography, vp, vs, rho to one decimal
    tg = (g / 'tomo_files' / 'tomography_model.xyz').read_text().splitlines()
    tk = (kept / ('tomography_model.head' if (kept / 'tomography_model.head').exists()
                  else 'tomography_model.xyz')).read_text().splitlines()
    head = [same_numbers(tokens(tg[i]), tokens(tk[i]), tol_abs=0.05 if i == 3 else 1e-9)[0]
            for i in range(4)]
    body = True
    if len(tk) > 4:
        A, B = np.loadtxt(tg[4:]), np.loadtxt(tk[4:])
        body = A.shape == B.shape and np.abs(A[:, :3] - B[:, :3]).max() < 1e-9 \
            and np.abs(A[:, 3:] - B[:, 3:]).max() <= 0.05 + 1e-9
    ok.append(check(all(head) and body, f'{label} {name}: tomography_model.xyz differs '
                                         f'(header {head}, body {body})'))
    ## the keys the package sets, and the material and region rows
    for f, rel in (('Par_file.keys', 'Par_file'), ('Mesh_Par_file.keys', 'meshfem3D_files/Mesh_Par_file')):
        want = par(kept / f)
        got  = par(g / rel)
        bad  = [k for k, v in want.items() if k not in ('NMATERIALS', 'NREGIONS')
                and not same_numbers([num(got.get(k, '?'))], [num(v)])[0]]
        ok.append(check(not bad, f'{label} {name}: {f}: {[(k, got.get(k), want[k]) for k in bad]}'))
    rows = [ln for ln in (kept / 'Mesh_Par_file.keys').read_text().splitlines() if '=' not in ln]
    mp   = [' '.join(ln.split()) for ln in (g / 'meshfem3D_files' / 'Mesh_Par_file').read_text().splitlines()]
    ok.append(check(all(r in mp for r in rows), f'{label} {name}: the material and region rows differ'))
    ## the numbers of deck.json
    E = json.loads((kept / 'expected.json').read_text())
    num_ok = (all(abs(D['box'][k] - v) <= 1e-9 for k, v in E['box'].items())
              and all(D['mesh'][k] == v for k, v in E['mesh'].items())
              and all(D['time'][k] == v for k, v in E['time'].items() if k != 'dt_courant')
              and abs(D['time']['dt_courant'] - E['time']['dt_courant']) <= 1e-15 * E['time']['dt_courant']
              and abs(D['clean_until'] - E['clean_until']) <= 1e-12
              and all(abs(r['ppw'] - p) <= 1e-12 * p for r, p in zip(D['resolution']['layers'], E['ppw']))
              and all(s['name'] == e['name'] and abs(s['x'] - e['x']) + abs(s['y'] - e['y'])
                      + abs(s['depth'] - e['depth']) <= 1e-9 for s, e in zip(D['stations'], E['stations']))
              and len(D['stations']) == len(E['stations'])
              and all(abs(D['source'][k] - v) <= 1e-9 for k, v in E['source'].items()))
    for k in ('seafloor', 'topo'):
        if k in E:
            mis = 'seafloor_misfit' if k == 'seafloor' else 'sem_misfit'
            num_ok = num_ok and abs(D[k][mis] - E[k][mis]) <= 1e-12 and \
                np.allclose(D[k]['range' if k == 'topo' else 'sem_range'],
                            E[k]['range' if k == 'topo' else 'sem_range'], rtol=0, atol=1e-12)
    ok.append(check(num_ok, f'{label} {name}: the numbers of deck.json differ from the package\'s'))
    return all(ok), D, E


def test_stored(tmp):
    asp = []
    for name in make.CASES:
        eq, D, E = compare_case(name, STORED / name, tmp / 'stored', 'stored')
        asp.append((D['resolution']['layers'], E['aspect_package']))
    ## the deliberate differences: the network, and the aspect ratio
    st = (tmp / 'stored' / 'marine' / 'g' / 'DATA' / 'STATIONS').read_text().split()
    check(st[1] == 'GB' and (STORED / 'marine' / 'STATIONS').read_text().split()[1] == 'CW',
          'the network is GB where the package writes CW')
    diff = [(r['aspect'], a) for rows, ap in asp for r, a in zip(rows, ap) if abs(r['aspect'] - a) > 1e-12]

    def two_d(h, hz):
        return max(h, hz) / min(h, hz)
    mine = all(abs(r['aspect'] - max(two_d(r['hsem'], r['hz']), two_d(r['hsem'], r['hz_max']))) < 1e-12
               for rows, _ in asp for r in rows)
    check(bool(diff) and mine, f'the aspect ratio is the 2-D bridge\'s, the worse of the two '
                               f'heights, not the package\'s ({diff[:2]})')


def test_parity(tmp):
    pkg = os.environ.get('GB_SEM3D_PARITY')
    if not pkg:
        print('test_specfem3d_survey: GB_SEM3D_PARITY not set; the parity leg is skipped')
        return
    for name in make.CASES:
        w = tmp / 'parity' / name
        deck = make.run(pkg, name, w)
        make.keep(deck, w / 'kept', make.CASES[name]['settings'].get('cpml', 0))
        eq, _, _ = compare_case(name, w / 'kept', tmp / 'parity_g', 'parity')
        check(eq, f'parity {name}: the package and the bridge disagree')
    ## DAS rows: the package's array route on the suite's marine model
    ## and cable, its STATIONS and its reading of the same records
    d  = tmp / 'parity_das'
    D  = survey(d, dict(marine(d), das=das_file(d / 'das.rsf', DAS)), hsem=20.0, margin=40.0,
                network='CW')
    A  = d / 'deck'
    synthetic(D, A, net='CW')
    strain_files(D, A, net='CW')
    x, y = grid_xy()
    args = {'nc': list(NC), 'h': [HH, HH], 'water': {'rho': WATER[0], 'vp': WATER[1]},
            'solid': {'vp': SOLID[0], 'vs': SOLID[1], 'rho': SOLID[2]}, 'zbot': (NZ - 1) * DZ,
            'source': {'x': SRC[0], 'y': SRC[1], 'depth': SRC[2]}, 'dt': DTS, 'f0': F0,
            'hsem': 20.0, 'margin': 40.0}
    arrs = {'B': bathy(x[None, :], y[:, None]), 'wav': ricker(), 'hyd': HYD, 'nodes': NODES,
            'das': DAS}
    pk, rate = make.run_das(pkg, d / 'pkg_run', args, arrs, recs=A / 'OUTPUT_FILES')
    das_lines = lambda f: [ln for ln in open(f) if ln[:2] in ('DA', 'DB')]    # noqa: E731
    pd = json.loads((pk / 'deck.json').read_text())
    check(das_lines(A / 'DATA' / 'STATIONS') == das_lines(pk / 'DATA' / 'STATIONS')
          and np.array_equal(np.asarray(D['das']['rows']), np.asarray(pd['das_rows'])),
          'parity DAS: the DA and DB stations and the split rows are the package\'s to the byte')
    R = sf.survey_records(A, 'staggered')
    check(np.abs(R['strainrate'] - rate.T).max() <= 1e-12 * np.abs(rate).max(),
          'parity DAS: the strain rate on the staggered clock is the package\'s')
    print('test_specfem3d_survey: the parity leg ran')


## ---------------------------------------------------------------- the real solver

def test_specfem(tmp):
    '''a marine and a land survey through the solver, when SPECFEM_BIN is set.'''
    if not os.environ.get('SPECFEM_BIN'):
        print('test_specfem3d_survey: SPECFEM_BIN not set; the real-run leg is skipped')
        return
    inst = sf.Install.resolve()
    root = inst.bin_dir.parent
    pt   = Path(os.environ.get('SPECFEM_PAR_TEMPLATE', root / 'DATA' / 'Par_file'))
    mt   = Path(os.environ.get('SPECFEM_MESH_PAR_TEMPLATE', root / 'DATA' / 'meshfem3D_files' / 'Mesh_Par_file'))
    d    = tmp / 'real'
    D    = survey(d, marine(d), par_t=pt, mpar_t=mt, hsem=40.0, margin=0.0)
    sf.run_mesher(d / 'deck', inst)
    sf.run_solver(d / 'deck', inst)
    lg   = (d / 'deck' / 'OUTPUT_FILES' / 'output_solver.txt').read_text()
    dom  = [ln.strip() for ln in lg.split('\n') if ln.strip() in ('in acoustic domain', 'in elastic domain')]
    want = ['in acoustic domain'] * (1 + len(HYD)) + ['in acoustic domain', 'in acoustic domain',
                                                      'in elastic domain', 'in elastic domain'] * len(NODES)
    R  = sf.survey_records(d / 'deck', 'staggered')
    check(dom == want and np.abs(R['p']).max() > 0 and np.abs(R['vz']).max() > 0,
          'F1: the source, every hydrophone and water pair found in the fluid, every solid pair in '
          'the solid; the records not zero')
    sug = [float(ln.split('=')[1]) for ln in lg.split('\n') if 'Maximum suggested time step' in ln]
    check(bool(sug) and D['time']['DT'] <= sug[0], 'F3: DT is under the solver\'s own suggested step')
    sf.import_survey(d / 'deck', p=d / 'p.rsf', vz=d / 'vz.rsf', clock='staggered', log=quiet)
    p, _, _ = read(d / 'p.rsf')
    vz, _, _ = read(d / 'vz.rsf')
    check(np.abs(p[0] - R['p']).max() <= 1e-6 * np.abs(R['p']).max()
          and np.abs(vz[0] - R['vz']).max() <= 1e-6 * np.abs(R['vz']).max(),
          'R6: the gathers are the records')
    check(np.abs(-vz[0] - R['vz']).max() > np.abs(R['vz']).max(), 'R6-c [control]: vz with its sign turned misses')
    g  = tmp / 'real_land'
    survey(g, land(g), par_t=pt, mpar_t=mt, hsem=20.0, margin=0.0)
    sf.run_mesher(g / 'deck', inst)
    sf.run_solver(g / 'deck', inst)
    lg = (g / 'deck' / 'OUTPUT_FILES' / 'output_solver.txt').read_text()
    Rl = sf.survey_records(g / 'deck')
    check(lg.count('in elastic domain') == 1 + len(LGEO) and 'in acoustic domain' not in lg
          and np.abs(Rl['vz']).max() > 0, 'G4: a land run, the source and the geophones in the solid')
    print('test_specfem3d_survey: the real-run leg ran')


def main():
    old = os.environ.pop('GB_DATAPATH', None)
    try:
        with tempfile.TemporaryDirectory(prefix='gb-sf3d-survey-') as t:
            tmp  = Path(t)
            base = test_marine(tmp)
            test_refusals(tmp, base)
            test_not_finite(tmp, base)
            test_settings(tmp, base)
            test_route(tmp, base)
            test_land(tmp)
            test_topo(tmp)
            test_cpml(tmp)
            test_import(tmp, base)
            test_das(tmp, base)
            test_install_and_run(tmp, base)
            test_stored(tmp)
            test_parity(tmp)
            test_specfem(tmp)
    finally:
        if old is not None:
            os.environ['GB_DATAPATH'] = old
    print(f'test_specfem3d_survey: {CHECKS} checks, {FAILED} failed')
    return 1 if FAILED else 0


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
# the stored surveys of the survey suite: their inputs, and what the package wrote for them.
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
the stored surveys of the survey suite: their inputs, and what the
package wrote for them.

Five small surveys (CASES): a marine model with bathy, an origin and a
Stacey margin; the same model as a staircase (no bathy, floor='mid');
a marine model under a C-PML on two MPI slices; a flat land model
with a slanted force; a land model under topography with an
explosion and a C-PML. Every input is built here from polynomials (no
transcendental function, so every platform builds the same bits) and
written with gabbro.io.rsf; the survey suite builds the same inputs
from inputs() and compares its own files with the stored ones.

Run with the package's folder, this runs its RSF command on each
case as a separate process (with DATAPATH, PYTHONPATH, RSFROOT,
RSFSRC, SPECFEM_BIN and SEM3_TEMPLATES removed from its environment,
in a scratch folder), and keeps in sf3d_survey/<case>/ what may be
stored: STATIONS, the source file, stf.txt, interfaces.dat without
its comment lines, seafloor.dat, top.dat, pmltop.dat, the tomography
file (its four header lines only under a C-PML, to keep the fixture
small), the key lines the package sets in its Par_file and
Mesh_Par_file with their material and region rows (Par_file.keys,
Mesh_Par_file.keys: those two files are the solver's own text with
edits, and are not stored), and the numbers of its deck.json the
suite compares (expected.json). run() is also the parity leg's.

    python3 -B tests/bridge/data/make_sf3d_survey.py --package <its folder>
'''
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent.parent / 'python'))

from gabbro.io import rsf    # noqa: E402

OUT     = HERE / 'sf3d_survey'
SCRIPT  = Path('bridge') / 'sfspecfem3d.py'
UNSET   = ('DATAPATH', 'PYTHONPATH', 'RSFROOT', 'RSFSRC', 'SPECFEM_BIN', 'SEM3_TEMPLATES',
           'GB_DATAPATH')
H, NX, NY = 20.0, 6, 5                     # [m] the grid, 100 m by 80 m
FPEAK, DT, NT = 10.0, 0.002, 100           # [Hz], [s]
PAR_KEYS  = ('SIMULATION_TYPE', 'SUPPRESS_UTM_PROJECTION', 'NPROC', 'NSTEP', 'DT', 'LTS_MODE',
             'USE_LDDRK', 'NGNOD', 'MODEL', 'TOMOGRAPHY_PATH', 'APPROXIMATE_OCEAN_LOAD',
             'TOPOGRAPHY', 'ANISOTROPY', 'GRAVITY', 'ATTENUATION', 'PML_CONDITIONS',
             'STACEY_ABSORBING_CONDITIONS', 'STACEY_INSTEAD_OF_FREE_SURFACE',
             'BOTTOM_FREE_SURFACE', 'MOVIE_SURFACE', 'MOVIE_VOLUME', 'CREATE_SHAKEMAP',
             'SAVE_MESH_FILES', 'LOCAL_PATH', 'NTSTEP_BETWEEN_OUTPUT_INFO',
             'USE_SOURCES_RECEIVERS_Z', 'USE_FORCE_POINT_SOURCE', 'USE_RICKER_TIME_FUNCTION',
             'USE_EXTERNAL_SOURCE_FILE', 'PRINT_SOURCE_TIME_FUNCTION',
             'NTSTEP_BETWEEN_OUTPUT_SEISMOS', 'NTSTEP_BETWEEN_OUTPUT_SAMPLE',
             'SAVE_SEISMOGRAMS_DISPLACEMENT', 'SAVE_SEISMOGRAMS_VELOCITY',
             'SAVE_SEISMOGRAMS_ACCELERATION', 'SAVE_SEISMOGRAMS_PRESSURE',
             'SAVE_SEISMOGRAMS_STRAIN', 'USE_BINARY_FOR_SEISMOGRAMS', 'SU_FORMAT', 'ASDF_FORMAT',
             'HDF5_FORMAT', 'WRITE_SEISMOGRAMS_BY_MAIN', 'SAVE_ALL_SEISMOS_IN_ONE_FILE',
             'USE_TRICK_FOR_BETTER_PRESSURE', 'COUPLE_WITH_INJECTION_TECHNIQUE', 'GPU_MODE')
PML_KEYS  = ('PML_INSTEAD_OF_FREE_SURFACE', 'f0_FOR_PML', 'UNDO_ATTENUATION_AND_OR_PML')
MESH_KEYS = ('LATITUDE_MIN', 'LATITUDE_MAX', 'LONGITUDE_MIN', 'LONGITUDE_MAX', 'DEPTH_BLOCK_KM',
             'SUPPRESS_UTM_PROJECTION', 'INTERFACES_FILE', 'NEX_XI', 'NEX_ETA', 'NPROC_XI',
             'NPROC_ETA', 'USE_REGULAR_MESH', 'NDOUBLINGS', 'ADD_PML_AS_EXTRA_MESH_LAYERS',
             'LOCAL_PATH')
CPML_MESH = ('THICKNESS_OF_X_PML', 'THICKNESS_OF_Y_PML', 'THICKNESS_OF_Z_PML')

## each case: the model, its settings (gabbro's SurveySettings keys),
## and the receivers; positions are in the model's own frame
CASES = {
    'marine':    {'model': 'marine', 'order': 'zxy', 'origin': (5000.0, -300.0), 'bathy': True,
                  'settings': {'hsem': 20.0, 'margin': 20.0},
                  'sou': [(37.0, 33.0, 15.0)], 'rec': [(55.0, 47.0, 25.0), (81.0, 21.0, 32.0)],
                  'nodes': [(43.0, 29.0), (71.0, 58.0)]},
    'staircase': {'model': 'marine', 'order': 'xyz', 'origin': (0.0, 0.0), 'bathy': False,
                  'settings': {'hsem': 20.0, 'floor': 'mid'},
                  'sou': [(37.0, 33.0, 15.0)], 'rec': [(55.0, 47.0, 25.0)],
                  'nodes': [(43.0, 29.0), (71.0, 58.0)]},
    'marine_cpml': {'model': 'marine', 'order': 'zxy', 'origin': (0.0, 0.0), 'bathy': True,
                    'settings': {'hsem': 20.0, 'cpml': 3, 'nproc': (2, 1)},
                    'sou': [(37.0, 33.0, 15.0)], 'rec': [(55.0, 47.0, 25.0)],
                    'nodes': [(71.0, 58.0)]},
    'land':      {'model': 'land', 'order': 'zxy', 'origin': (0.0, 0.0),
                  'settings': {'hsem': 20.0, 'fdir': (1.0, 2.0, 2.0)},
                  'sou': [(37.0, 33.0, 40.0)],
                  'rec': [(55.0, 47.0, 0.0), (81.0, 21.0, 0.0), (63.0, 52.0, 30.0)]},
    'topo':      {'model': 'topo', 'order': 'zxy', 'origin': (0.0, 0.0),
                  'settings': {'hsem': 20.0, 'cpml': 3, 'source': 'explosion'},
                  'sou': [(37.0, 33.0, 27.0)],
                  'rec': [(55.0, 47.0, 0.0), (81.0, 21.0, 0.0), (63.0, 52.0, 30.0)]},
}


def wavelet(nt=NT, dt=DT):
    '''a Ricker-like polynomial pulse, (1 - 3 u^2)(1 - u^2)^3 on |u| < 1,
    u = (t - 0.1 s) / 0.08 s: decayed at both ends, and the same bits on
    every platform.'''
    u = (np.arange(nt) * dt - 0.1) / 0.08
    return np.where(np.abs(u) < 1.0, (1.0 - 3.0 * u * u) * (1.0 - u * u) ** 3, 0.0)


def bathy(x, y):
    '''the sea floor's depth [m], 44 m to 55 m.'''
    return 44.0 + 0.06 * x + 0.04 * y + 0.0008 * (x - 50.0) ** 2


def elevation(x, y):
    '''the ground's elevation [m] above the datum, 7 m to 21 m.'''
    return 12.0 + 0.08 * x - 0.06 * y + 0.0012 * (y - 40.0) ** 2


def model(kind):
    '''(z axis (o, n), {vp, vs, rho} [z, y, x], bathy or elevation [y, x]).'''
    x, y = H * np.arange(NX), H * np.arange(NY)
    X, Y = np.meshgrid(x, y)
    if kind == 'marine':
        oz, nz = 0.0, 7
        z  = oz + H * np.arange(nz)
        B  = bathy(X, Y)
        wet = z[:, None, None] < B[None]
        Z  = z[:, None, None] + 0.0 * B[None]
        f  = {'vp': np.where(wet, 1500.0, 2200.0 + 1.5 * Z),
              'vs': np.where(wet, 0.0, 1100.0 + 1.0 * Z),
              'rho': np.where(wet, 1025.0, 2100.0 + 0.5 * Z)}
        return (oz, nz), f, B
    if kind == 'land':
        oz, nz = 0.0, 7
        z  = oz + H * np.arange(nz)
        vs = 1000.0 + 2.0 * z[:, None, None] + 0.0 * X[None]
        return (oz, nz), {'vp': 1.7 * vs, 'vs': vs, 'rho': 2000.0 + 0.0 * vs}, None
    oz, nz = -40.0, 9
    z   = oz + H * np.arange(nz)
    E   = elevation(X, Y)
    air = z[:, None, None] < -E[None]
    vs  = 1000.0 + 2.0 * (z[:, None, None] + 40.0) + 0.0 * X[None]
    return (oz, nz), {'vp': np.where(air, 340.0, 1.7 * vs), 'vs': np.where(air, 0.0, vs),
                      'rho': np.where(air, 1.2, 2000.0)}, E


def write(path, arr, axes, dtype='float32'):
    with rsf.create(path, axes=axes, dtype=dtype, pack=True) as w:
        w.array[:] = arr


def inputs(name, d):
    '''the inputs of one case in folder d; returns {input: path}.'''
    c = CASES[name]
    d = Path(d)
    d.mkdir(parents=True, exist_ok=True)
    (oz, nz), f, surf = model(c['model'])
    ox, oy = c['origin']
    ax = {'x': rsf.Axis(NX, H, ox, 'x', 'm'), 'y': rsf.Axis(NY, H, oy, 'y', 'm'),
          'z': rsf.Axis(nz, H, oz, 'z', 'm')}
    order = c['order']
    perm  = [2 - order.index(k) for k in 'zyx']
    out   = {}
    for k, a in f.items():
        write(d / f'{k}.rsf', np.transpose(a, np.argsort(perm)), [ax[o] for o in order])
        out[k] = d / f'{k}.rsf'
    grid = [rsf.Axis(NX, H, ox, 'x', 'm'), rsf.Axis(NY, H, oy, 'y', 'm')]
    if c.get('bathy'):
        write(d / 'bathy.rsf', surf, grid, dtype='float64')
        out['bathy'] = d / 'bathy.rsf'
    if c['model'] == 'topo':
        write(d / 'topo.rsf', surf, grid, dtype='float64')
        out['topo'] = d / 'topo.rsf'
    sh = np.array([ox, oy, 0.0])
    for k, n in (('sou', 3), ('rec', 3), ('nodes', 2)):
        if k in c:
            p = np.asarray(c[k], float) + sh[:n]
            write(d / f'{k}.rsf', p, [rsf.Axis(n, 1.0, 0.0, 'x,y,z'[:2 * n - 1], 'm'),
                                      rsf.Axis(len(p), 1.0, 0.0, k)], dtype='float64')
            out[k] = d / f'{k}.rsf'
    write(d / 'wav.rsf', wavelet(), [rsf.Axis(NT, DT, 0.0, 't', 's')], dtype='float64')
    out['wav'] = d / 'wav.rsf'
    return out


def package_args(name, files, deck):
    '''the package's command-line arguments of one case.'''
    c    = CASES[name]
    s    = c['settings']
    args = [f'{k}={files[k]}' for k in ('vp', 'vs', 'rho', 'sou', 'wav', 'rec', 'nodes', 'bathy',
                                         'topo') if k in files]
    args += [f'deck={deck}', 'run=n', f'f0={FPEAK:g}']
    for k in ('hsem', 'margin', 'zmargin', 'cpml', 'floor'):
        if k in s:
            args.append(f'{k}={s[k]:g}' if isinstance(s[k], float) else f'{k}={s[k]}')
    if 'nproc' in s:
        args.append('nproc=%d,%d' % tuple(s['nproc']))
    if 'fdir' in s:
        args.append('fdir=%g,%g,%g' % tuple(s['fdir']))
    if 'source' in s:
        args.append(f'src={s["source"]}')
    return args


def run(package, name, work):
    '''the package's RSF command on one case, as a separate process;
    returns its folder of input files.'''
    work  = Path(work)
    files = inputs(name, work / 'in')
    deck  = work / 'pkg'
    env   = {k: v for k, v in os.environ.items() if k not in UNSET}
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    r = subprocess.run([sys.executable, '-B', str(Path(package) / SCRIPT)]
                       + package_args(name, files, deck),
                       cwd=work, env=env, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f'the package refused case {name}: {r.stderr[-2000:]}')
    return deck


## the package's array route, the only one that takes DAS rows: its
## deck writer on arrays, and with a records folder its reader too
DAS_RUN = """
import json, shutil, sys
import numpy as np
pkg, work, recs = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, pkg + '/bridge')
import sem3_deck, sem3_io
a  = json.load(open(work + '/args.json'))
B  = np.load(work + '/B.npy')
kw = {k: np.load(work + '/' + k + '.npy') for k in ('hyd', 'nodes', 'das')}
sem3_deck.build(work + '/pkg', a['nc'], a['h'], B, a['water'], a['solid'], a['zbot'],
                a['source'], np.load(work + '/wav.npy'), a['dt'], a['f0'], hsem=a['hsem'],
                margin=a['margin'], log=lambda m: None, **kw)
if recs != '-':
    shutil.rmtree(work + '/pkg/OUTPUT_FILES')
    shutil.copytree(recs, work + '/pkg/OUTPUT_FILES')
    np.save(work + '/das_out.npy', sem3_io.read_run(work + '/pkg')['das'])
"""


def run_das(package, work, args, arrays, recs=None):
    '''
    The package's array route (sem3_deck.build) on a marine model with
    DAS rows, as a separate process; with recs, a folder of records,
    its reader (sem3_io.read_run) on them too.

    Args:
        package (str) : the package's folder
        work    (str) : a scratch folder
        args    (dict): nc, h, water, solid, zbot, source, dt, f0, hsem, margin
        arrays  (dict): B, wav, hyd, nodes, das as arrays
        recs    (str) : the records folder, or None

    Returns:
        tuple: (its folder of input files, its DAS strain rate [nt, nchan]
        or None).
    '''
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    (work / 'args.json').write_text(json.dumps(args))
    for k, v in arrays.items():
        np.save(work / f'{k}.npy', np.asarray(v, np.float64))
    env = {k: v for k, v in os.environ.items() if k not in UNSET}
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    r = subprocess.run([sys.executable, '-I', '-B', '-c', DAS_RUN, str(package), str(work),
                        str(recs) if recs else '-'], cwd=work, env=env, capture_output=True,
                       text=True)
    if r.returncode:
        raise RuntimeError(f'the package refused the DAS case: {r.stderr[-2000:]}')
    out = work / 'das_out.npy'
    return work / 'pkg', (np.load(out) if recs else None)


def key_lines(path, keys, rows=False):
    '''KEY = value of each key set, comments dropped; with rows, the
    count keys and the material and region rows after them.'''
    vals, tail, on = {}, [], False
    for line in Path(path).read_text().splitlines():
        s = line.split('#', 1)[0].strip()
        if not s:
            continue
        if '=' in s:
            k, v = (t.strip() for t in s.split('=', 1))
            if k in keys:
                vals[k] = v
            on = rows and k in ('NMATERIALS', 'NREGIONS')
            if on:
                tail.append(f'{k} = {v}')
        elif on:
            tail.append(' '.join(s.split()))
    return ''.join(f'{k} = {vals[k]}\n' for k in sorted(vals)) + ''.join(t + '\n' for t in tail)


def expected(deck):
    '''the numbers of the package's deck.json the suite compares.'''
    D = json.loads(Path(deck, 'deck.json').read_text())
    out = {'box': D['box'], 'time': {k: D['time'][k] for k in ('m', 'DT', 'NSTEP', 'sample',
                                                               'n_samples', 'dt_courant')},
           'mesh': {k: D['mesh'].get(k, 0) for k in ('hsem', 'nex', 'ney', 'nz_solid',
                                                     'nz_water', 'elements', 'nz_pml')},
           'clean_until': D['clean_until'],
           'ppw': [r['ppw'] for r in D['resolution']['layers']],
           'aspect_package': [r['aspect'] for r in D['resolution']['layers']],
           'stations': [{k: s[k] for k in ('name', 'x', 'y', 'depth')} for s in D['stations']],
           'source': {k: D['source'][k] for k in ('x', 'y', 'depth')}}
    for k in ('seafloor', 'topo'):
        if k in D:
            out[k] = {kk: v for kk, v in D[k].items() if kk != 'note'}
    return out


def keep(deck, dest, cpml):
    '''what may be stored of the package's folder, in dest.'''
    deck, dest = Path(deck), Path(dest)
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    dd, mf = deck / 'DATA', deck / 'DATA' / 'meshfem3D_files'
    for p in (dd / 'STATIONS', dd / 'FORCESOLUTION', dd / 'CMTSOLUTION', dd / 'stf.txt',
              mf / 'seafloor.dat', mf / 'top.dat', mf / 'pmltop.dat'):
        if p.exists():
            shutil.copyfile(p, dest / p.name)
    (dest / 'interfaces.dat').write_text(''.join(line for line in (mf / 'interfaces.dat').open()
                                                 if not line.startswith('#')))
    tomo = (dd / 'tomo_files' / 'tomography_model.xyz').read_text()
    if cpml:
        (dest / 'tomography_model.head').write_text(''.join(tomo.splitlines(True)[:4]))
    else:
        (dest / 'tomography_model.xyz').write_text(tomo)
    (dest / 'Par_file.keys').write_text(key_lines(dd / 'Par_file',
                                                  PAR_KEYS + (PML_KEYS if cpml else ())))
    (dest / 'Mesh_Par_file.keys').write_text(key_lines(mf / 'Mesh_Par_file',
                                                       MESH_KEYS + (CPML_MESH if cpml else ()),
                                                       rows=True))
    (dest / 'expected.json').write_text(json.dumps(expected(deck), indent=1) + '\n')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--package', required=True, help='the package\'s folder')
    a  = ap.parse_args()
    for name in CASES:
        with tempfile.TemporaryDirectory(prefix='gb-sf3d-') as t:
            deck = run(a.package, name, t)
            keep(deck, OUT / name, CASES[name]['settings'].get('cpml', 0))
        print(f'{name}: kept in {OUT / name}')
    h = hashlib.sha256((Path(a.package) / SCRIPT).read_bytes()).hexdigest()
    print(f'the package\'s RSF command: sha256 {h}')
    return 0


if __name__ == '__main__':
    sys.exit(main())

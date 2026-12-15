# SPECFEM3D surveys at arm's length: marine and land input files from RSF, the run, and the records back as RSF gathers.
#
# Written by Ahmed M. Ahmed, Center for Wave Phenomena,
# Colorado School of Mines, December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: derived from sem3d_bridge (Ahmed M. Ahmed, sem3d_bridge_2026-12-02), Apache-2.0, see third_party/sem3d_bridge/MANIFEST.toml
# Algorithm:  after Ahmed (2026), sem3d_bridge (sem3_deck.py, sem3_io.py,
#             its RSF command), the author's own program; the GLL
#             spacing after Komatitsch and Tromp (1999), Geophysical
#             Journal International 139(3):806-822,
#             doi:10.1046/j.1365-246x.1999.00967.x.
# Notice:     sem3d_bridge, Copyright 2026 Ahmed Ahmed; its LICENSE
#             and NOTICE are carried in third_party/sem3d_bridge/.
'''
SPECFEM3D surveys at arm's length: marine and land input files from
RSF, the run, and the records back as RSF gathers.

The survey mode of the SPECFEM3D bridge (docs/specs/specfem3d-bridge-v1.md
sect. 11): one source, its wavelet and receivers over a marine model
(one water layer over an isotropic elastic solid: an air gun in the
water, hydrophones, stations on the sea floor) or a land model (an
isotropic elastic solid under a flat or topographic free surface: a
force or an explosion, geophones). Depth is positive down, 0 at the
sea surface or the datum; the earthquake mode's frame (elevation up)
is not this one. A marine survey may also carry DAS rows (sect.
11.11): each row a pair of strain stations under the sea floor, read
back as the axial strain and strain rate of its channel.

Its names are reached from gabbro.bridge.specfem3d:

    from gabbro.bridge import specfem3d as sf

    sett = sf.SurveySettings(hsem=20.0, margin=40.0)
    sf.write_survey('survey', 'vp.rsf', 'vs.rsf', 'rho.rsf', 'sou.rsf',
                    'wav.rsf', sett, par_template, mesh_par_template,
                    rec='rec.rsf', nodes='nodes.rsf', bathy='bathy.rsf')
    inst = sf.Install.resolve()
    sf.run_mesher('survey', inst)
    sf.run_solver('survey', inst)
    sf.import_survey('survey', p='p.rsf', vz='vz.rsf')

    ## a cable on the sea floor: das='das.rsf' to write_survey, then
    sf.import_survey('survey', strain='e.rsf', strainrate='edot.rsf')

Every input is read and checked before anything is written: every
value finite, SI units, the axes by their labels, the model marine or
land by its shear speed, the settings usable, the points in their
medium, the resolution, aspect ratio and solver sub-steps per layer.
Every refusal is one sentence, and they are raised together in one
Specfem3dError.
'''
import glob
import json
import math
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

from . import specfem2d as _sf2
from . import specfem3d as _sf3
from .specfem3d import (GLL_GAP, INT4, NGLL, Specfem3dError, _json_dumps, _json_number, _limit, _num,
                        _numbers_of, _slack)

SHOULDER     = 2.5                        # [x fpeak] the wavelet's high-frequency shoulder
COURANT      = 0.4                        # of the smallest GLL spacing over the fastest vp
PPW_RULE     = 5.0                        # GLL points per wavelength the default element takes
CPML_MIN     = 3                          # C-PML elements that absorb
NODE_OFFSETS = (0.3, 0.6)                 # [m] a sea-floor pair either side of the face
DAS_FACE     = 0.01                       # [x hsem] a DAS row split this far off a face
DAS_COLS     = ('x', 'y', 'depth below the sea floor', 'tx', 'ty', 'tz', 'weight', 'channel')
SIJ          = ('XX', 'YY', 'ZZ', 'XY', 'XZ', 'YZ')
WATER_RTOL   = 1e-6                       # relative tolerance of a constant water column
SPEC         = 'docs/specs/specfem3d-bridge-v1.md'
BAD_UNITS    = ('km', 'km/s', 'g/cc', 'g/cm3', 'g/cm^3', 'ft', 'ft/s', 'kft')
LENGTH_OK    = ('m', 'meter', 'meters', 'metre', 'metres', '')
LABELS       = {'x': ('x', 'x (m)'), 'y': ('y', 'y (m)'),
                'z': ('z', 'depth', 'z (m)', 'depth (m)')}


def _stderr(msg):
    print(f'[specfem3d] {msg}', file=sys.stderr)


def _refused(bad):
    return Specfem3dError('the survey is refused:\n  ' + '\n  '.join(bad))


def _reasons(exc):
    '''the sentences of a refusal, one per line of a collected one.'''
    msg = str(exc)
    if msg.startswith('the survey is refused:\n'):
        return [line.strip() for line in msg.splitlines()[1:] if line.strip()]
    return [msg]


def _src(src):
    return 'array' if isinstance(src, tuple) else str(src)


## ---------------------------------------------------------------- settings

@dataclass
class SurveySettings:
    '''
    What a survey computes and records, and the limits of its checks.
    A value left at None takes its default; a marine key given on a
    land model, or the reverse, is refused; so is a limit that is NaN
    or not a number (an infinite one can work).

    Args:
        fpeak         (float): [Hz] the wavelet's peak frequency (default
                               its spectral peak, the spectrum padded to
                               8 nt); it sets the resolution, the default
                               element and f0 of the source files
        hsem          (float): [m] element edge in x and y (default the
                               five-point rule on whole model cells)
        margin        (float): [m] added at the four sides (Stacey)
        zmargin       (float): [m] added under the model (default margin)
        cpml          (int)  : C-PML elements at the sides and the bottom
                               (0, the default, for the Stacey faces)
        rows          (list) : element rows per layer, water first
        nproc         (tuple): MPI slices in x and y
        gpu           (bool) : GPU_MODE of the solver
        source        (str)  : land: 'force' (default) or 'explosion'
        fdir          (tuple): land force direction, z down (default 0, 0, 1)
        floor         (str)  : marine without bathy: 'sample' (default) or 'mid'
        zref          (str)  : land with topo: 'surface' (default) or 'datum'
        node_offsets  (tuple): [m] a sea-floor station's pair offsets
        das_face      (float): marine with das: a DAS row on an element
                               face is split this fraction of hsem off it
                               either side (default 0.01; 0 does not
                               split)
        network       (str)  : the network code STATIONS carries
        courant       (float): the Courant number the step is set by
        resolution    (bool) : refuse past the refusal limits; False
                               reports them as warnings and writes
        ppw_warn      (float): GLL points per minimum wavelength that warn
        ppw_refuse    (float): GLL points per minimum wavelength that refuse
        aspect_warn   (float): element aspect ratio that warns
        aspect_refuse (float): element aspect ratio that refuses
        msub_warn     (int)  : solver steps per wavelet sample that warn
        msub_refuse   (int)  : solver steps per wavelet sample that refuse
        par           (dict) : further Par_file keys and values
    '''
    fpeak:         float = None
    hsem:          float = None
    margin:        float = 0.0
    zmargin:       float = None
    cpml:          int   = 0
    rows:          list  = None
    nproc:         tuple = (1, 1)
    gpu:           bool  = False
    source:        str   = None
    fdir:          tuple = None
    floor:         str   = None
    zref:          str   = None
    node_offsets:  tuple = NODE_OFFSETS
    das_face:      float = None
    network:       str   = 'GB'
    courant:       float = COURANT
    resolution:    bool  = True
    ppw_warn:      float = 5.0
    ppw_refuse:    float = 2.5
    aspect_warn:   float = 8.0
    aspect_refuse: float = 40.0
    msub_warn:     int   = 40
    msub_refuse:   int   = 200
    par:           dict  = field(default_factory=dict)


def _number(v):
    '''v as a float, NaN when it is no number.'''
    try:
        return float(v)
    except (TypeError, ValueError):
        return float('nan')


def _whole(v, least):
    f = _number(v)
    return math.isfinite(f) and f == int(f) and f >= least and not isinstance(v, bool)


def _check_settings(s, bad):
    '''every SurveySettings value that cannot work, one sentence each;
    returns the names of the check limits among them.'''
    fin = math.isfinite
    one = (('fpeak',   s.fpeak is not None,   lambda v: fin(v) and v > 0,
            'the peak frequency [Hz] must be finite and above zero'),
           ('hsem',    s.hsem is not None,    lambda v: fin(v) and v > 0,
            'the element edge [m] must be finite and above zero'),
           ('margin',  True,                  lambda v: fin(v) and v >= 0,
            'the margin [m] must be finite and not negative'),
           ('zmargin', s.zmargin is not None, lambda v: fin(v) and v >= 0,
            'the margin under the model [m] must be finite and not negative'),
           ('courant', True,                  lambda v: fin(v) and v > 0,
            'the Courant number must be finite and above zero'))
    for name, read, ok, must in one:
        v = getattr(s, name)
        if read and not ok(_number(v)):
            bad.append(f'SurveySettings.{name} = {v!r}: {must}')
    if not _whole(s.cpml, 0):
        bad.append(f'SurveySettings.cpml = {s.cpml!r}: the C-PML thickness in elements '
                   f'must be a whole number, 0 for the Stacey faces')
    elif 0 < int(s.cpml) < CPML_MIN:
        bad.append(f'SurveySettings.cpml = {s.cpml!r}: a C-PML thinner than {CPML_MIN} '
                   f'elements does not absorb')
    np_ = s.nproc if isinstance(s.nproc, (tuple, list)) else ()
    if len(np_) != 2 or not all(_whole(v, 1) for v in np_):
        bad.append(f'SurveySettings.nproc = {s.nproc!r}: two whole numbers of MPI slices, '
                   f'each at least 1')
    if s.rows is not None and (not isinstance(s.rows, (tuple, list))
                               or not all(_whole(r, 1) for r in s.rows)):
        bad.append(f'SurveySettings.rows = {s.rows!r}: whole numbers of element rows, '
                   f'each at least 1, water first')
    off = s.node_offsets if isinstance(s.node_offsets, (tuple, list)) else ()
    a   = [_number(v) for v in off]
    if len(a) != 2 or not all(fin(v) for v in a) or not 0 < a[0] < a[1]:
        bad.append(f'SurveySettings.node_offsets = {s.node_offsets!r}: two finite '
                   f'offsets [m], 0 < a1 < a2')
    if s.das_face is not None and not (fin(_number(s.das_face)) and 0 <= _number(s.das_face) < 0.5):
        bad.append(f'SurveySettings.das_face = {s.das_face!r}: the split of a DAS row off an '
                   f'element face, a fraction of hsem, must be finite, from 0 to under 0.5')
    if s.fdir is not None:
        f = [_number(v) for v in s.fdir] if isinstance(s.fdir, (tuple, list)) else []
        if len(f) != 3 or not all(fin(v) for v in f) or not any(f):
            bad.append(f'SurveySettings.fdir = {s.fdir!r}: three finite numbers (x, y, z '
                       f'down), not all zero')
    for name, words in (('source', ('force', 'explosion')), ('floor', ('sample', 'mid')),
                        ('zref', ('surface', 'datum'))):
        v = getattr(s, name)
        if v is not None and v not in words:
            bad.append(f'SurveySettings.{name} = {v!r}: {" or ".join(words)}')
    if not isinstance(s.network, str) or not s.network or len(s.network.split()) != 1:
        bad.append(f'SurveySettings.network = {s.network!r}: one word, the network code')
    if not isinstance(s.par, dict):
        bad.append(f'SurveySettings.par = {s.par!r}: a dict of Par_file keys and values')
    ## a limit is only compared: an infinite one can work, and a NaN one
    ## switches its check off without a word (_limit). a refused one is
    ## read by its own check alone, which _resolution leaves out
    off = set()
    for name, what in (('ppw_warn',      'GLL points per minimum wavelength that warn'),
                       ('ppw_refuse',    'GLL points per minimum wavelength that refuse'),
                       ('aspect_warn',   'element aspect ratio that warns'),
                       ('aspect_refuse', 'element aspect ratio that refuses'),
                       ('msub_warn',     'solver steps per wavelet sample that warn'),
                       ('msub_refuse',   'solver steps per wavelet sample that refuse')):
        v = getattr(s, name)
        if not _limit(v):
            off.add(name)
            bad.append(f'SurveySettings.{name} = {v!r}: the {what} must be a number, not NaN')
    return off


## ---------------------------------------------------------------- inputs

def _rsf(src, what):
    try:
        return _sf2._rsf(src, what)
    except _sf2.Specfem2dError as exc:
        raise Specfem3dError(str(exc)) from None


def _not_finite(arr, what, src, noun, where):
    '''the sentence refusing values that are not finite, or None.'''
    bad = ~np.isfinite(arr)
    if not bad.any():
        return None
    n   = int(bad.sum())
    idx = tuple(int(i) for i in np.argwhere(bad)[0])
    return (f'{what} ({_src(src)}): {n} of {arr.size} {noun} {"is" if n == 1 else "are"} '
            f'not finite (NaN or infinite); the first, {arr[idx]:g}, {where(idx)}')


def _units(ax, hdr, what, lengths):
    '''the sentences refusing a unit that is not SI, axis by axis.'''
    out = []
    for i, a in enumerate(ax, start=1):
        u = a['unit'].lower()
        if u in BAD_UNITS:
            out.append(f'{what}: unit{i}={a["unit"]!r} is not SI (m, m/s, kg/m^3, s); '
                       f'convert it first')
        elif i <= lengths and u not in LENGTH_OK:
            out.append(f'{what}: unit{i}={a["unit"]!r} is not a length in metres')
    u = hdr.get('unit', '')
    if u.lower() in BAD_UNITS:
        out.append(f'{what}: unit={u!r} is not SI (m, m/s, kg/m^3); convert it first')
    return out


def _name_of(label):
    lab = label.lower()
    for c, names in LABELS.items():
        if lab in names:
            return c
    return '?' if lab else ''


def _cube(src, what, axes, log, bad):
    '''
    One model cube as (array [z, y, x], {'x': axis, 'y': ..., 'z': ...})
    by the axis rule of sect. 11.3, or None with its refusals in bad.
    '''
    arr, ax, hdr = _rsf(src, what)
    if len(ax) < 3 or any(a['n'] != 1 for a in ax[3:]):
        bad.append(f'{what} ({_src(src)}): a 3-D cube is needed, got axes '
                   f'{[a["n"] for a in ax]}')
        return None
    ax  = ax[:3]
    arr = arr.reshape(ax[2]['n'], ax[1]['n'], ax[0]['n'])
    out = _units(ax, hdr, what, 3)
    lab = [_name_of(a['label']) for a in ax]
    if sorted(lab) == ['x', 'y', 'z']:
        order = ''.join(lab)
        if axes and axes != order:
            out.append(f'{what}: the file\'s labels say n1 = {order[0]}, n2 = {order[1]}, '
                       f'n3 = {order[2]} but axes={axes} was given')
    elif any(lab):
        out.append(f'{what}: labels {[a["label"] for a in ax]} do not name the axes '
                   f'(x, y, and z or depth): label the file, or pass axes= for an '
                   f'unlabelled one')
        order = None
    else:
        order = axes or 'xyz'
        if axes:
            log(f'{what}: unlabelled axes, taken as n1 = {order[0]}, n2 = {order[1]}, '
                f'n3 = {order[2]} (axes={order})')
        else:
            ## n1 = x by sect. 11.3, so a cube stored depth fastest is misread (#375)
            log(f'warning, axes: {what} ({_src(src)}): unlabelled axes and no axes=, taken as '
                f'n1 = x, n2 = y, n3 = z; to say otherwise, label the axes x, y and z, or pass '
                f'axes= in the file\'s order (axes=zxy for n1 = z, n2 = x, n3 = y)')
    for i, a in enumerate(ax, start=1):
        if not (math.isfinite(a['o']) and math.isfinite(a['d']) and a['d'] > 0):
            out.append(f'{what}: axis {i} has o = {a["o"]:g}, d = {a["d"]:g}; every axis '
                       f'must start at a finite o and rise by a finite d above zero')
    if out or order is None:
        bad.extend(out)
        return None
    arr = np.transpose(arr, [2 - order.index(c) for c in 'zyx'])
    axd = {c: ax[order.index(c)] for c in 'xyz'}
    x, y, z = (_sf2._coords(axd[c]) for c in 'xyz')
    msg = _not_finite(arr, what, src, 'samples',
                      lambda i: f'is at x index {i[2]}, y index {i[1]}, z index {i[0]} (from '
                                f'0): x = {x[i[2]]:g} m, y = {y[i[1]]:g} m, z = {z[i[0]]:g} m')
    if msg:
        bad.append(msg)
        return None
    return arr, axd


def _surface(src, what, axd, bad):
    '''bathy or topo, n1 = x, n2 = y on the model's grid: [y, x], or None.'''
    try:
        arr, ax, hdr = _rsf(src, what)
    except Specfem3dError as exc:
        bad.append(str(exc))
        return None
    ax_x, ax_y = axd['x'], axd['y']
    ok = (len(ax) >= 2 and all(a['n'] == 1 for a in ax[2:]) and ax[0]['n'] == ax_x['n']
          and ax[1]['n'] == ax_y['n']
          and all(abs(a['o'] - m['o']) <= 1e-6 * m['d'] and abs(a['d'] - m['d']) <= 1e-6 * m['d']
                  for a, m in ((ax[0], ax_x), (ax[1], ax_y))))
    if not ok:
        bad.append(f'{what} ({_src(src)}): n1 = x, n2 = y on the model\'s own x, y grid is '
                   f'needed ({ax_x["n"]} by {ax_y["n"]}, o {ax_x["o"]:g} {ax_y["o"]:g}, d '
                   f'{ax_x["d"]:g} {ax_y["d"]:g})')
        return None
    out = _units(ax[:2], hdr, what, 2)
    if out:
        bad.extend(out)
        return None
    arr = arr.reshape(ax[1]['n'], ax[0]['n'])
    x, y = _sf2._coords(ax_x), _sf2._coords(ax_y)
    msg = _not_finite(arr, what, src, 'values',
                      lambda i: f'is at x index {i[1]}, y index {i[0]} (from 0): x = '
                                f'{x[i[1]]:g} m, y = {y[i[0]]:g} m')
    if msg:
        bad.append(msg)
        return None
    return arr


@dataclass
class SurveyModel:
    '''
    A survey model, depth positive down, read and checked.

    Args:
        kind        (str)  : 'marine' or 'land'
        o, d        (tuple): [m] origin and spacing of x, y, z
        n           (tuple): samples in x, y, z
        vp, vs, rho (array): [z, y, x] the solid the mesh sees: water
                             samples (or air above the ground) replaced
                             by the column's first solid sample
        water       (tuple): (vp [m/s], rho [kg/m^3]) of the water, marine
        bathy       (array): [m] [y, x] the sea floor's depth, marine
        topo        (array): [m] [y, x] the ground's elevation, land
                             with topography, else None
        zbot        (float): [m] the model's deepest z
        notes       (list) : what the reading noted
    '''
    kind:  str
    o:     tuple
    d:     tuple
    n:     tuple
    vp:    np.ndarray
    vs:    np.ndarray
    rho:   np.ndarray
    water: tuple
    bathy: np.ndarray
    topo:  np.ndarray
    zbot:  float
    notes: list


def read_survey_model(vp, vs, rho, bathy=None, topo=None, axes=None, floor=None,
                      log=_stderr):
    '''
    The model of a survey, read and checked (sect. 11.3).

    Args:
        vp, vs, rho (str): RSF cubes, labelled z (or depth), x, y in any
                           order, unlabelled n1 = x, n2 = y, n3 = z; or
                           (array, axes) pairs
        bathy       (str): marine, the sea floor's depth [m], n1 = x, n2 = y
        topo        (str): land, the ground's elevation [m], n1 = x, n2 = y
        axes        (str): the order of an unlabelled cube, as 'zxy'
        floor       (str): marine without bathy: 'sample' or 'mid'
        log         (fn) : where notes go

    Returns:
        SurveyModel: the model.
    '''
    bad = []
    if axes is not None and (not isinstance(axes, str) or sorted(axes) != ['x', 'y', 'z']):
        raise _refused([f'axes={axes!r}: the three letters x, y, z in the files\' order, '
                        f'axis 1 first'])
    if floor not in (None, 'sample', 'mid'):
        raise _refused([f'floor={floor!r}: sample or mid'])
    cube = {}
    for name, src in (('vp', vp), ('vs', vs), ('rho', rho)):
        try:
            cube[name] = _cube(src, name, axes, log, bad)
        except Specfem3dError as exc:
            bad.append(str(exc))
    if bad:
        raise _refused(bad)
    a_vp, axd = cube['vp']
    for name in ('vs', 'rho'):
        other = cube[name][1]
        if any(other[c]['n'] != axd[c]['n'] or abs(other[c]['o'] - axd[c]['o']) > 1e-9
               or abs(other[c]['d'] - axd[c]['d']) > 1e-12 * axd[c]['d'] for c in 'xyz'):
            bad.append(f'{name}: its grid differs from vp\'s (every model cube must share '
                       f'n, o and d)')
    if bad:
        raise _refused(bad)
    a_vs, a_rh = cube['vs'][0], cube['rho'][0]
    nz, ny, nx = a_vp.shape
    o  = tuple(float(axd[c]['o']) for c in 'xyz')
    d  = tuple(float(axd[c]['d']) for c in 'xyz')
    if min(nx, ny) < 2:
        bad.append(f'the model has {nx} by {ny} samples in x and y; it needs at least 2 '
                   f'in each')
    if a_vp.max() < 100.0 or a_rh.max() < 100.0:
        bad.append(f'vp max {a_vp.max():g} and rho max {a_rh.max():g} look like km/s or '
                   f'g/cc: this bridge takes m/s and kg/m^3; convert them')
    for name, arr, low in (('vp', a_vp, 0.0), ('rho', a_rh, 0.0)):
        if (arr <= low).any():
            bad.append(f'{name} has {int((arr <= low).sum())} samples at or below 0; it '
                       f'must be positive')
    if (a_vs < 0).any():
        bad.append(f'vs has {int((a_vs < 0).sum())} samples below 0; it must be 0 (water) '
                   f'or positive')
    if bad:
        raise _refused(bad)
    z     = o[2] + d[2] * np.arange(nz)
    kk    = np.arange(nz)[:, None, None]
    notes = []
    if topo is not None:
        for key, v in (('bathy', bathy), ('floor', floor)):
            if v is not None:
                bad.append(f'{key} with topo: topo is a land model\'s free surface, {key} '
                           f'a marine model\'s sea floor')
        E = _surface(topo, 'topo', axd, bad)
        if E is None:
            raise _refused(bad)
        if z[-1] <= -E.min():
            bad.append(f'the model\'s deepest sample (z = {z[-1]:g} m) is not below the '
                       f'lowest ground (z = {-E.min():g} m, elevation {E.min():g} m)')
        if o[2] > -E.max() + 1e-6 * d[2]:
            notes.append(f'the model starts at z = {o[2]:g} m, below the highest ground '
                         f'(z = {-E.max():g} m, elevation {E.max():g} m): its top sample is '
                         f'continued upward')
        k0    = np.clip(np.ceil((-E - o[2]) / d[2] - 1e-9).astype(int), 0, nz - 1)
        below = kk >= k0[None]
        if (a_vs[below] <= 0).any():
            bad.append('vs = 0 at or below the ground that topo gives: a land model is '
                       'solid under its free surface (water over a sea floor is a marine '
                       'model, with bathy)')
        if bad:
            raise _refused(bad)
        fill = [np.where(below, a, np.take_along_axis(a, k0[None], axis=0))
                for a in (a_vp, a_vs, a_rh)]
        for note in notes:
            log(f'note: {note}')
        return SurveyModel('land', o, d, (nx, ny, nz), *fill, None, None, E,
                           float(z[-1]), notes)
    if abs(o[2]) > 1e-6 * d[2]:
        bad.append(f'the depth axis starts at {o[2]:g} m; without topo it must start at 0, '
                   f'the sea surface or the ground')
    wet = a_vs == 0
    if not wet.any():
        for key, v in (('bathy', bathy), ('floor', floor)):
            if v is not None:
                bad.append(f'{key} with a model that has no water (vs > 0 everywhere): '
                           f'{key} is a marine model\'s sea floor')
        if bad:
            raise _refused(bad)
        return SurveyModel('land', o, d, (nx, ny, nz), a_vp, a_vs, a_rh, None, None, None,
                           float((nz - 1) * d[2]), notes)
    k0  = np.argmax(~wet, axis=0)
    x   = o[0] + d[0] * np.arange(nx)
    y   = o[1] + d[1] * np.arange(ny)
    allw = wet.all(axis=0)
    if allw.any():
        j, i = np.argwhere(allw)[0]
        bad.append(f'{int(allw.sum())} column(s) are water to the bottom of the model, the '
                   f'first at x = {x[i]:g} m, y = {y[j]:g} m')
    dry = (k0 == 0) & ~allw
    if dry.any():
        j, i = np.argwhere(dry)[0]
        bad.append(f'{int(dry.sum())} column(s) have no water on top (vs > 0 at z = 0) '
                   f'while others do, the first at x = {x[i]:g} m, y = {y[j]:g} m: a model '
                   f'is all marine (water on every column) or all land (vs > 0 everywhere), '
                   f'and a shoreline is not written')
    deep = (wet & (kk > k0[None])).any(axis=0)
    if deep.any():
        j, i = np.argwhere(deep)[0]
        bad.append(f'vs = 0 below the sea floor in {int(deep.sum())} column(s), the first '
                   f'at x = {x[i]:g} m, y = {y[j]:g} m: one water layer on top is all this '
                   f'bridge writes')
    wvp, wrh = a_vp[wet], a_rh[wet]
    vw, rw   = float(np.median(wvp)), float(np.median(wrh))
    if (np.abs(wvp - vw) > WATER_RTOL * vw).any() or (np.abs(wrh - rw) > WATER_RTOL * rw).any():
        bad.append(f'the water is not constant (vp {wvp.min():g} to {wvp.max():g} m/s, rho '
                   f'{wrh.min():g} to {wrh.max():g} kg/m^3): the solver\'s water is one '
                   f'material; give a constant water column')
    if bathy is not None:
        if floor is not None:
            bad.append('floor with bathy: floor chooses the sea floor of a model without '
                       'bathy')
        B = _surface(bathy, 'bathy', axd, bad)
        if B is not None and not allw.any():
            off = B - d[2] * k0
            if (np.abs(off) > d[2] * (1.0 + 1e-9)).any():
                bad.append(f'bathy is {off.min():g} to {off.max():g} m from the first vs > 0 '
                           f'sample of the columns: it must lie within one depth step '
                           f'({d[2]:g} m) of it, either side')
    else:
        fl = floor or 'sample'
        B  = d[2] * (k0 - (0.5 if fl == 'mid' else 0.0))
    if B is not None and B.min() <= 0:
        bad.append(f'the water depth is not positive everywhere (min {B.min():g} m)')
    if bad:
        raise _refused(bad)
    fill = [np.where(kk < k0[None], np.take_along_axis(a, k0[None], axis=0), a)
            for a in (a_vp, a_vs, a_rh)]
    return SurveyModel('marine', o, d, (nx, ny, nz), *fill, (vw, rw), B, None,
                       float((nz - 1) * d[2]), notes)


def _points(src, what, ncomp, bad):
    '''sou, rec ([n, 3]: x, y, z) or nodes ([n, 2]: x, y), or None.'''
    try:
        arr, ax, hdr = _rsf(src, what)
    except Specfem3dError as exc:
        bad.append(str(exc))
        return None
    if ax[0]['n'] != ncomp:
        bad.append(f'{what} ({_src(src)}): n1 = {ax[0]["n"]}; n1 = {ncomp} is needed '
                   f'({"x, y, z" if ncomp == 3 else "x, y"})')
        return None
    out = [u for u in _units(ax[:1], hdr, what, 0)]
    if out:
        bad.extend(out)
        return None
    arr  = arr.reshape(-1, ncomp)
    axis = ('x', 'y', 'z')
    msg  = _not_finite(arr, what, src, 'coordinates',
                       lambda i: f'is the {axis[i[1]]} of point {i[0]} (from 0)')
    if msg:
        bad.append(msg)
        return None
    return arr


def _das(src, bad):
    '''
    The DAS rows ([n, 8]: x, y, depth below the sea floor, tx, ty, tz,
    weight, channel; sect. 11.11), or None.
    '''
    try:
        arr, ax, hdr = _rsf(src, 'das')
    except Specfem3dError as exc:
        bad.append(str(exc))
        return None
    if ax[0]['n'] != 8:
        bad.append(f'das ({_src(src)}): n1 = {ax[0]["n"]}; n1 = 8 is needed (x, y, depth '
                   f'below the sea floor, tx, ty, tz, weight, channel)')
        return None
    out = _units(ax[:1], hdr, 'das', 0)
    if out:
        bad.extend(out)
        return None
    arr = arr.reshape(-1, 8).astype(np.float64)
    msg = _not_finite(arr, 'das', src, 'values',
                      lambda i: f'is the {DAS_COLS[i[1]]} of row {i[0]} (from 0)')
    if msg:
        bad.append(msg)
        return None
    ch = arr[:, 7]
    nw = (ch < 0) | (ch != np.round(ch))
    if nw.any():
        i = int(np.argmax(nw))
        bad.append(f'das ({_src(src)}): {int(nw.sum())} row(s) have a channel that is not a '
                   f'whole number from 0, the first row {i} (from 0), channel {ch[i]:g}')
    up = arr[:, 2] < 0
    if up.any():
        i = int(np.argmax(up))
        bad.append(f'das ({_src(src)}): {int(up.sum())} row(s) are above the sea floor, the '
                   f'first row {i} (from 0), at depth {arr[i, 2]:g} m below it')
    if nw.any() or up.any():
        return None
    return arr


def _wavelet(src, bad):
    '''(samples, nt, dt) of wav, n1 = nt, d1 = dt, o1 = 0, or None.'''
    try:
        arr, ax, hdr = _rsf(src, 'wav')
    except Specfem3dError as exc:
        bad.append(str(exc))
        return None
    out = _units(ax[:1], hdr, 'wav', 0)
    u   = ax[0]['unit'].lower()
    if u and u not in ('s', 'sec', 'seconds'):
        out.append(f'wav: unit1={ax[0]["unit"]!r}: the wavelet\'s axis must be seconds')
    if any(a['n'] != 1 for a in ax[1:]):
        out.append(f'wav ({_src(src)}): axes {[a["n"] for a in ax]}; one trace, n1 = nt, is '
                   f'needed')
    if abs(ax[0]['o']) > 1e-12:
        out.append(f'wav: o1 = {ax[0]["o"]:g}; the wavelet must start at t = 0 (its first '
                   f'sample is the solver\'s time 0)')
    if not (math.isfinite(ax[0]['d']) and ax[0]['d'] > 0):
        out.append(f'wav ({_src(src)}): d1 = {ax[0]["d"]:g}; the wavelet\'s sample interval '
                   f'[s] must be finite and above zero')
    if ax[0]['n'] < 2:
        out.append(f'wav ({_src(src)}): n1 = {ax[0]["n"]}; a wavelet of at least 2 samples '
                   f'is needed')
    arr = arr.reshape(-1)
    msg = _not_finite(arr, 'wav', src, 'samples',
                      lambda i: f'is at sample {i[0]} (from 0): t = {ax[0]["d"] * i[0]:g} s')
    if msg:
        out.append(msg)
    if out:
        bad.extend(out)
        return None
    return arr, ax[0]['n'], ax[0]['d']


## ---------------------------------------------------------------- geometry

def _bil(a, o, d, x, y):
    '''a [ny, nx] on the grid o + d i, bilinear at x, y, clamped at its edges.'''
    x  = np.asarray(x, float)
    y  = np.asarray(y, float)
    ny, nx = a.shape
    u  = np.clip((x - o[0]) / d[0], 0.0, nx - 1.0)
    v  = np.clip((y - o[1]) / d[1], 0.0, ny - 1.0)
    i  = np.minimum(u.astype(int), max(nx - 2, 0))
    j  = np.minimum(v.astype(int), max(ny - 2, 0))
    fa = u - i
    fb = v - j
    i1 = np.minimum(i + 1, nx - 1)
    j1 = np.minimum(j + 1, ny - 1)
    return (1 - fb) * ((1 - fa) * a[j, i] + fa * a[j, i1]) + fb * ((1 - fa) * a[j1, i] + fa * a[j1, i1])


class SolverSurface:
    '''
    The solver's own surface (sea floor or ground): the grid sampled at
    the element corners, bilinear inside an element, as the internal
    mesher's eight-node elements make it.

    Args:
        grid       (array): [y, x] the surface on its grid (depth, down)
        go, gd     (tuple): [m] the grid's origin and spacing
        x0, y0     (float): [m] the mesh's near corner
        h          (float): [m] the element edge
        nex, ney   (int)  : elements in x and y
    '''

    def __init__(self, grid, go, gd, x0, y0, h, nex, ney):
        self.x0, self.y0, self.h = x0, y0, h
        X, Y   = np.meshgrid(x0 + h * np.arange(nex + 1), y0 + h * np.arange(ney + 1))
        self.c = _bil(grid, go, gd, X, Y)

    def depth(self, x, y):
        return _bil(self.c, (self.x0, self.y0), (self.h, self.h), x, y)


def split_das_rows(rows, h, lo, hi, face=DAS_FACE):
    '''
    The DAS rows with every row on an element face split to either
    side of it (sect. 11.11): 2 rows on a face, 4 on an edge, face h
    off it, the weight shared. A side outside the mesh is not used,
    and a row on the mesh's own face moves inside it whole.

    Args:
        rows  (array): [n, 8] the rows, x and y in the solver's frame
        h     (float): [m] the element edge; faces at lo + k h
        lo    (tuple): [m] the mesh's near corner (xmin, ymin)
        hi    (tuple): [m] the mesh's far corner (xmax, ymax)
        face  (float): the split, a fraction of h (0 does not split)

    Returns:
        tuple: (rows [m, 8], the index of each one's row in rows [m],
        the number of rows split).
    '''
    rows = np.asarray(rows, np.float64).reshape(-1, 8)
    if not face:
        return rows.copy(), np.arange(len(rows)), 0
    e    = face * h
    out  = []
    par  = []
    nsplit = 0
    for j, r in enumerate(rows):
        offs = []
        for v, v0, v1 in ((r[0], lo[0], hi[0]), (r[1], lo[1], hi[1])):
            q = (v - v0) / h
            if abs(q - round(q)) < 1e-4:
                offs.append([o for o in (-e, e) if v0 <= v + o <= v1])
            else:
                offs.append([0.0])
        nsplit += len(offs[0]) * len(offs[1]) > 1
        k = len(offs[0]) * len(offs[1])
        for ox in offs[0]:
            for oy in offs[1]:
                rr     = r.copy()
                rr[0] += ox
                rr[1] += oy
                rr[6]  = r[6] / k
                out.append(rr)
                par.append(j)
    return np.asarray(out, np.float64).reshape(-1, 8), np.asarray(par, int), nsplit


def _span(L, h, margin, npr, what, bad):
    '''(elements, low edge, high edge) of one side, or None.'''
    n0 = L / h
    if abs(n0 - round(n0)) > 1e-9:
        bad.append(f'hsem = {h:g} m must divide the model\'s {what} side, {L:g} m (the '
                   f'element faces then lie on the model\'s faces)')
        return None
    n0 = int(round(n0))
    lo = hi = int(math.ceil(margin / h - 1e-9))
    while (n0 + lo + hi) % npr:
        hi += 1
    return n0 + lo + hi, -lo * h, L + hi * h


def _aspect(h, hz):
    return max(h, hz) / min(h, hz) if min(h, hz) > 0 else float('inf')


def _resolution(layers, h, fpeak, m, s, off=()):
    '''
    Per layer, the GLL points per minimum wavelength on its largest
    element dimension, the aspect ratio at the worse of its two
    heights, and the solver steps per wavelet sample (sect. 11.5). A
    check whose limit is named in off, refused by _check_settings, is
    left out, and every other check is made.

    Returns:
        tuple: (rows, warnings, refusals).
    '''
    def ok(name):
        return name not in off
    f_hi = SHOULDER * fpeak
    rows, warn, refuse = [], [], []
    for ly in layers:
        h_lo   = ly['h_lo']
        h_hi   = max(h_lo, ly['h_hi'])
        h_eff  = max(h, h_hi)
        lam    = ly['vmin'] / f_hi
        ppw    = (NGLL - 1) * lam / h_eff
        h_asp  = h_lo if _aspect(h, h_lo) >= _aspect(h, h_hi) else h_hi
        aspect = _aspect(h, h_asp)
        rows.append({'layer': ly['name'], 'vmin': ly['vmin'], 'lambda_min': lam,
                     'fmax': f_hi, 'hsem': h, 'hz': h_lo, 'hz_max': h_hi, 'h_eff': h_eff,
                     'ppw': ppw, 'aspect': aspect, 'rows': ly['rows']})
        tag = f'the {ly["name"]}'
        if ok('ppw_refuse') and ppw < s.ppw_refuse:
            refuse.append(f'{tag}: {ppw:.2f} GLL points per minimum wavelength (vmin '
                          f'{ly["vmin"]:g} m/s, lambda_min {lam:.3g} m at {f_hi:.3g} Hz, '
                          f'element {h_eff:g} m), below {s.ppw_refuse:g}')
        elif ok('ppw_warn') and ppw < s.ppw_warn:
            warn.append(f'{tag}: only {ppw:.2f} GLL points per minimum wavelength (vmin '
                        f'{ly["vmin"]:g} m/s, lambda_min {lam:.3g} m at {f_hi:.3g} Hz, '
                        f'element {h_eff:g} m): dispersion at the wavelet\'s shoulder; '
                        f'lower hsem, add rows, or lower fpeak')
        if ok('aspect_refuse') and aspect > s.aspect_refuse:
            why = ('the layer is far thinner than an element and collapses the time step'
                   if h_asp < h else 'its elements are far taller than they are wide')
            refuse.append(f'{tag}: element aspect ratio {aspect:.0f}:1 (hsem {h:g} m, '
                          f'height {h_asp:g} m), above {s.aspect_refuse:g}; {why}')
        elif ok('aspect_warn') and aspect > s.aspect_warn:
            warn.append(f'{tag}: element aspect ratio {aspect:.1f}:1 (hsem {h:g} m, height '
                        f'{h_asp:g} m)')
    if ok('msub_refuse') and m > s.msub_refuse:
        refuse.append(f'{m} solver steps per wavelet sample, above {s.msub_refuse}: a layer '
                      f'far thinner than an element collapses the time step')
    elif ok('msub_warn') and m > s.msub_warn:
        warn.append(f'{m} solver steps per wavelet sample')
    return rows, warn, refuse


def _fpeak(w, nt, dt):
    '''the amplitude spectrum's peak, the spectrum padded to 8 nt.'''
    f = np.fft.rfftfreq(8 * nt, dt)
    return float(f[np.argmax(np.abs(np.fft.rfft(w, 8 * nt)))])


def _cover(o, d, n, lo, hi):
    '''the grid of one axis continued to cover [lo, hi]: (coords, index).'''
    k0 = min(int(np.floor((lo - o) / d + 1e-9)), 0)
    k1 = max(int(np.ceil((hi - o) / d - 1e-9)), n - 1)
    return o + d * np.arange(k0, k1 + 1), np.clip(np.arange(k0, k1 + 1), 0, n - 1)


def check_survey(model, sou, wav, dt, settings, rec=None, nodes=None, das=None, log=_stderr):
    '''
    Every check of a survey before it is written (sect. 11.5):
    refusals raised together, warnings returned.

    Args:
        model    (SurveyModel)   : read_survey_model's
        sou      (array)         : [m] [1, 3] x, y, z of the source
        wav      (array)         : the wavelet, nt samples at k dt
        dt       (float)         : [s] its sample interval, finite and
                                   above zero
        settings (SurveySettings): the survey's settings
        rec      (array)         : [m] [n, 3] the receivers, or None
        nodes    (array)         : [m] [n, 2] the sea-floor stations, or None
        das      (array)         : [n, 8] the DAS rows (sect. 11.11), or None
        log      (fn)            : where notes go

    Returns:
        dict: the plan write_survey writes; 'warnings' lists every note.
    '''
    s, M  = settings, model
    bad   = []
    notes = list(M.notes)
    off   = _check_settings(s, bad)
    marine = M.kind == 'marine'
    ## the keys of the other kind of model
    if marine:
        for name in ('source', 'fdir', 'zref'):
            if getattr(s, name) is not None:
                bad.append(f'SurveySettings.{name} is for a land model; this model has '
                           f'water on top (marine): the source is an air gun in the water')
    else:
        if nodes is not None:
            bad.append('nodes are sea-floor stations of a marine model; this model has no '
                       'water (land): rec are its geophones')
        if s.floor is not None:
            bad.append('SurveySettings.floor with a model that has no water (vs > 0 '
                       'everywhere): floor is a marine model\'s sea floor')
        if s.zref is not None and M.topo is None:
            bad.append('SurveySettings.zref is for a land model with topo')
        if das is not None:
            bad.append('das rows are marine only for now (a cable on the sea floor): a land '
                       'model takes no das')
        if s.das_face is not None:
            bad.append('SurveySettings.das_face splits marine DAS rows; this model has no '
                       'water (land)')
        if s.fdir is not None and s.source == 'explosion':
            bad.append("SurveySettings.fdir with source = 'explosion': fdir is the direction "
                       "of a force, and an explosion has none")
    sou = np.asarray(sou, float).reshape(-1, 3)
    if len(sou) != 1:
        bad.append(f'sou holds {len(sou)} sources; one per survey')
    rec   = None if rec is None else np.asarray(rec, float).reshape(-1, 3)
    nodes = None if nodes is None else np.asarray(nodes, float).reshape(-1, 2)
    das   = None if das is None or not marine else np.asarray(das, float).reshape(-1, 8)
    nrec  = 0 if rec is None else len(rec)
    nnod  = 0 if nodes is None else len(nodes)
    ndas  = 0 if das is None else len(das)
    if marine and nrec + nnod + ndas == 0:
        bad.append('no receivers: rec (hydrophones, n1 = 3), nodes (sea-floor stations, '
                   'n1 = 2) and/or das (DAS rows, n1 = 8)')
    if not marine and nrec == 0:
        bad.append('no receivers: rec (geophones, n1 = 3)')
    wav = np.asarray(wav, float).ravel()
    nt  = int(wav.size)
    ## write_survey takes dt from the wavelet, which refuses it there; a
    ## caller of this function gives it
    okdt = math.isfinite(_number(dt)) and _number(dt) > 0
    if not okdt:
        bad.append(f'dt = {dt!r}: the wavelet\'s sample interval [s] must be finite and above '
                   f'zero')
    dt    = _number(dt)
    fpeak = s.fpeak
    fsrc  = 'given'
    if fpeak is None and okdt:
        fpeak = _fpeak(wav, nt, dt)
        fsrc  = 'spectral peak'
        if not fpeak > 0:
            bad.append('the wavelet\'s spectral peak is at 0 Hz; give SurveySettings.fpeak')
        else:
            log(f'wav: no fpeak, its spectral peak {fpeak:.4g} Hz is used')
    if abs(wav[-1]) > 0.02 * np.abs(wav).max():
        notes.append(f'the wavelet has not decayed at its last sample ({abs(wav[-1]) / np.abs(wav).max():.2g} '
                     f'of its peak): its FFT resampling rings over the last solver steps')
    ## a refused limit is read by its own check alone (_resolution), so
    ## it stops no other check, as in sect. 4
    if len(bad) > len(off):
        raise _refused(bad)
    nx, ny, nz = M.n
    hx, hy, dz = M.d
    ox, oy     = M.o[0], M.o[1]
    ncx, ncy   = nx - 1, ny - 1
    Lx, Ly     = ncx * hx, ncy * hy
    S          = {'vp': M.vp, 'vs': M.vs, 'rho': M.rho}
    vs_min     = float(S['vs'].min())
    vw, rw     = M.water if marine else (None, None)
    vp_max     = float(max(S['vp'].max(), vw)) if marine else float(S['vp'].max())
    lam_min    = (min(vw, vs_min) if marine else vs_min) / (SHOULDER * fpeak)
    ## the element: five GLL points per shortest wavelength, whole model cells
    hsem = s.hsem
    if hsem is None:
        k = max(1, int(np.floor((NGLL - 1) * lam_min / PPW_RULE / hx + 1e-9)))
        while k > 1 and (ncx % k or abs(Ly / (k * hx) - round(Ly / (k * hx))) > 1e-9):
            k -= 1
        hsem = k * hx
    hsem  = float(hsem)
    npx, npy = int(s.nproc[0]), int(s.nproc[1])
    cpml  = int(s.cpml)
    gpu   = bool(s.gpu)
    margin, zmargin = float(s.margin), s.zmargin
    if cpml:
        if marine and gpu:
            bad.append(f'cpml = {cpml} with water cannot run on a GPU: the solver has no '
                       f'C-PML for its acoustic elements there; run it on CPUs (gpu=False) '
                       f'or use the Stacey faces with a margin')
        w = cpml * hsem
        if (margin and abs(margin - w) > 1e-9) or (zmargin is not None and abs(zmargin - w) > 1e-9):
            notes.append(f'cpml = {cpml} sets the margins to {w:g} m ({cpml} elements) at the '
                         f'sides and the bottom: margin and zmargin are not used')
        margin, zmargin = w, w
    zmargin = float(margin if zmargin is None else zmargin)
    zbot    = float(M.zbot)
    zb      = zbot + zmargin
    zl      = zbot if cpml else zb
    sx      = _span(Lx, hsem, margin, npx, 'x', bad)
    sy      = _span(Ly, hsem, margin, npy, 'y', bad)
    ## the points against the model's extent, in the caller's frame
    pts = [('the source', sou[0])] + [(f'receiver {i}', p) for i, p in enumerate(rec if rec is not None else [])]
    pts += [(f'sea-floor station {i}', p) for i, p in enumerate(nodes if nodes is not None else [])]
    pts += [(f'DAS row {i}', p) for i, p in enumerate(das if das is not None else [])]
    out = set()
    for k, (what, p) in enumerate(pts):
        if not (ox <= p[0] <= ox + Lx and oy <= p[1] <= oy + Ly):
            bad.append(f'{what} at ({p[0]:g}, {p[1]:g}) m is outside the model (x {ox:g} '
                       f'to {ox + Lx:g} m, y {oy:g} to {oy + Ly:g} m)')
            out.add(k)
    if sx is None or sy is None:
        raise _refused(bad)
    (nex, xmin, xmax), (ney, ymin, ymax) = sx, sy
    ## the surface grid: the model's nodes, held constant into the margins
    kx0 = int(np.ceil(-xmin / hx - 1e-9))
    kx1 = int(np.ceil((xmax - Lx) / hx - 1e-9))
    ky0 = int(np.ceil(-ymin / hy - 1e-9))
    ky1 = int(np.ceil((ymax - Ly) / hy - 1e-9))
    go  = (-kx0 * hx, -ky0 * hy)
    Xn, Yn = np.meshgrid(hx * np.arange(ncx + 1), hy * np.arange(ncy + 1))
    plan = {'kind': M.kind, 'origin': (ox, oy), 'nt': nt, 'dt': dt, 'fpeak': float(fpeak),
            'fpeak_from': fsrc, 'hsem': hsem, 'cpml': cpml, 'nproc': (npx, npy), 'gpu': gpu,
            'box': {'Lx': Lx, 'Ly': Ly, 'xmin': xmin, 'xmax': xmax, 'ymin': ymin,
                    'ymax': ymax, 'zbot': zbot, 'z_sem_bottom': -zb, 'margin': margin,
                    'zmargin': zmargin},
            'grid': {'n': None, 'o': list(go), 'd': [hx, hy]}, 'wav': wav,
            'vp_max': vp_max, 'vs_min': vs_min}
    layers = []
    if marine:
        B    = np.asarray(M.bathy, float)
        Bg   = np.pad(B, ((ky0, ky1), (kx0, kx1)), mode='edge')
        surf = SolverSurface(Bg, go, (hx, hy), xmin, ymin, hsem, nex, ney)
        misfit     = float(np.abs(surf.depth(Xn, Yn) - B).max())
        Cmin, Cmax = float(surf.c.min()), float(surf.c.max())
        Bmax       = float(B.max())
        if zbot <= Bmax:
            bad.append(f'the model\'s bottom ({zbot:g} m) must lie below the deepest sea '
                       f'floor ({Bmax:g} m)')
            raise _refused(bad)
        hw = min(hsem, (NGLL - 1) * (vw / (SHOULDER * fpeak)) / PPW_RULE)
        nw = max(1, int(np.ceil(Cmax / hw - 1e-9)))
        ns = max(1, int(np.ceil((zl - Cmin) / hsem - 1e-9)))
        if s.rows is not None:
            if len(s.rows) != 2:
                bad.append(f'SurveySettings.rows has {len(s.rows)} entries; a marine model has '
                           f'two layers, water first')
                raise _refused(bad)
            nw, ns = int(s.rows[0]), int(s.rows[1])
        layers = [{'name': 'water', 'vmin': vw, 'h_lo': Cmin / nw, 'h_hi': Cmax / nw, 'rows': nw},
                  {'name': 'solid', 'vmin': vs_min, 'h_lo': (zl - Cmax) / ns,
                   'h_hi': (zl - Cmin) / ns, 'rows': ns}]
        plan.update(surface=Bg, seafloor={'grid_n': [Bg.shape[1], Bg.shape[0]],
                                          'grid_o': list(go), 'grid_d': [hx, hy],
                                          'B_range': [float(B.min()), Bmax],
                                          'sem_range': [Cmin, Cmax], 'seafloor_misfit': misfit})
        zsurf = None
    else:
        E = M.topo
        if E is not None:
            Eg   = np.pad(E, ((ky0, ky1), (kx0, kx1)), mode='edge')
            surf = SolverSurface(-Eg, go, (hx, hy), xmin, ymin, hsem, nex, ney)
            Emin, Emax = float(-surf.c.max()), float(-surf.c.min())
            tmis = float(np.abs(-surf.depth(Xn, Yn) - E).max())
            if zbot + Emin <= 0:
                bad.append(f'the model\'s bottom (z = {zbot:g} m) must lie below the lowest '
                           f'ground (elevation {Emin:g} m)')
                raise _refused(bad)
            plan.update(surface=Eg, topo={'range': [Emin, Emax], 'sem_misfit': tmis,
                                          'grid_n': [Eg.shape[1], Eg.shape[0]],
                                          'grid_o': list(go), 'grid_d': [hx, hy]})
        else:
            surf, Emin, Emax = None, 0.0, 0.0
        ns = max(1, int(np.ceil((zl + Emin) / hsem - 1e-9)))
        if s.rows is not None:
            if len(s.rows) != 1:
                bad.append(f'SurveySettings.rows has {len(s.rows)} entries; a land model has '
                           f'one layer')
                raise _refused(bad)
            ns = int(s.rows[0])
        nw = 0
        layers = [{'name': 'solid', 'vmin': vs_min, 'h_lo': (zl + Emin) / ns,
                   'h_hi': (zl + Emax) / ns, 'rows': ns}]
        zsurf  = surf
    ## the time step: the Courant rule on the smallest GLL spacing of the mesh
    dmin = min([hsem] + [ly['h_lo'] for ly in layers])
    dt_c = s.courant * GLL_GAP * dmin / vp_max
    m    = int(np.ceil(dt / dt_c - 1e-9))
    m   += m % 2
    m    = max(m, 2)
    DT   = dt / m
    ## a step count above a four-byte integer is noted: what the solver
    ## reads NSTEP into we haven't clarified yet (issue #329)
    if (nt + 1) * m > INT4:
        notes.append(f'NSTEP = {(nt + 1) * m}, the steps of the wavelet\'s nt = {nt} samples at '
                     f'dt = {dt!r} s in m = {m} solver steps each, written as NSTEP and '
                     f'NTSTEP_BETWEEN_OUTPUT_SEISMOS of the Par_file, is above 2^31 - 1 = {INT4}, '
                     f'the largest four-byte signed integer; whether xspecfem3D reads it into one '
                     f'we haven\'t clarified yet')
    rows, warn, refuse = _resolution(layers, hsem, fpeak, m, s, off)
    for w_ in warn:
        log(f'warning, resolution: {w_}')
    if s.resolution:
        bad.extend(refuse)
        if refuse:
            bad.append('(SurveySettings(resolution=False) reports the resolution refusals '
                       'as warnings and writes the survey anyway)')
    else:
        for r in refuse:
            log(f'warning, resolution (not refused, resolution=False): {r}')
    a1, a2 = (float(v) for v in s.node_offsets)
    if (nnod or ndas) and a2 >= min(ly['h_lo'] for ly in layers):
        bad.append(f'the sea-floor pair offset {a2:g} m is not inside one element row (the '
                   f'thinnest is {min(ly["h_lo"] for ly in layers):g} m)')
    ## the points: the solver's x, y are the model's less its origin
    def sh(v, o):
        return v - o

    table = []
    das_rows, nsplit = np.zeros((0, 8)), 0
    xs, ys, zs = sh(sou[0, 0], ox), sh(sou[0, 1], oy), float(sou[0, 2])
    kind = s.source or 'force'
    fdir = None
    if marine:
        def floor_at(x, y):
            return float(surf.depth(x, y))
        if 0 not in out and not 0.0 < zs < floor_at(xs, ys):
            bad.append(f'the source at depth {zs:g} m is not in the water (the solver\'s sea '
                       f'floor there is at {floor_at(xs, ys):.3f} m)')
        src = {'x': xs, 'y': ys, 'depth': zs, 'z': zs, 'kind': 'air gun',
               'factor': rw * vw ** 2, 'given': (sou[0, 0], sou[0, 1])}
        for i, (x, y, z) in enumerate(rec if rec is not None else []):
            x_, y_ = sh(x, ox), sh(y, oy)
            if (1 + i) not in out and not 0.0 <= z < floor_at(x_, y_):
                bad.append(f'receiver {i} at depth {z:g} m is not in the water (the solver\'s '
                           f'sea floor there is at {floor_at(x_, y_):.3f} m)')
            table.append({'name': 'H%06d' % i, 'kind': 'hyd', 'index': i, 'x': x_, 'y': y_,
                          'depth': float(z), 'placed': False, 'given': (x, y)})
        for i, (x, y) in enumerate(nodes if nodes is not None else []):
            x_, y_ = sh(x, ox), sh(y, oy)
            b = floor_at(x_, y_)
            for tag, off in (('NW', -a1), ('NX', -a2), ('NS', a1), ('NT', a2)):
                table.append({'name': '%s%05d' % (tag, i), 'kind': 'node_' + tag, 'index': i,
                              'x': x_, 'y': y_, 'depth': b + off, 'placed': True,
                              'given': (x, y), 'floor': b})
        ## a DAS row: a pair of strain stations a1 and a2 under the row's
        ## own depth below the solver's sea floor, the row split off an
        ## element face first (sect. 11.11)
        if ndas:
            face = DAS_FACE if s.das_face is None else float(s.das_face)
            dr   = das.copy()
            dr[:, 0] -= ox
            dr[:, 1] -= oy
            ok   = [k for k in range(ndas) if (len(pts) - ndas + k) not in out]
            das_rows, par, nsplit = split_das_rows(dr[ok], hsem, (xmin, ymin), (xmax, ymax),
                                                   face)
            if nsplit:
                notes.append(f'{nsplit} DAS row(s) on an element face, each split into rows '
                             f'{face * hsem:.3g} m off it on either side (das_face)')
            deep = set()
            for i, r in enumerate(das_rows):
                b = floor_at(r[0], r[1])
                if b + r[2] + a2 > zbot:
                    if ok[par[i]] not in deep:
                        bad.append(f'DAS row {ok[par[i]]} at depth {r[2]:g} m below the sea '
                                   f'floor reaches z = {b + r[2] + a2:g} m with its pair, '
                                   f'below the model\'s bottom ({zbot:g} m)')
                    deep.add(ok[par[i]])
                    continue
                g = (r[0] + ox, r[1] + oy)
                for tag, off in (('DA', a1), ('DB', a2)):
                    table.append({'name': '%s%05d' % (tag, i), 'kind': 'das_' + tag, 'index': i,
                                  'x': float(r[0]), 'y': float(r[1]), 'depth': b + r[2] + off,
                                  'placed': True, 'given': g, 'floor': b})
            nch  = int(das[:, 7].max()) + 1
            gaps = sorted(set(range(nch)) - set(int(c) for c in das[:, 7]))
            if gaps:
                notes.append(f'DAS channel(s) {", ".join(str(c) for c in gaps[:8])}'
                             f'{" ..." if len(gaps) > 8 else ""} have no row: their records are '
                             f'zero')
            tn   = np.sqrt((das[:, 3:6] ** 2).sum(1))
            unit = np.abs(tn - 1.0) > 1e-6
            if unit.any():
                i = int(np.argmax(unit))
                notes.append(f'{int(unit.sum())} DAS row(s) have a tangent that is not of unit '
                             f'length, the first row {i} (from 0, length {tn[i]:.6g}): the '
                             f'tangent is used as given, so the row reads that multiple of the '
                             f'axial strain')
    else:
        def zs_at(x, y):
            return float(zsurf.depth(x, y)) if zsurf is not None else 0.0
        datum = s.zref == 'datum'

        def below(what, k, x, y, z):
            '''the depth below the ground of a point, by zref; None when refused.'''
            if datum:
                dz_ = z - zs_at(x, y)
                if dz_ < -1e-6:
                    bad.append(f'{what} at z = {z:g} m is {-dz_:.3g} m above the ground (z = '
                               f'{zs_at(x, y):g} m there)')
                    return None
                z = max(dz_, 0.0)
            if k not in out and not (0.0 <= z and z + zs_at(x, y) <= zbot):
                bad.append(f'{what} at depth {z:g} m below the ground is outside the model '
                           f'(the ground, down to z = {zbot:g} m)')
                return None
            return z
        zs_ = below('the source', 0, xs, ys, zs)
        if kind == 'explosion' and zs_ is not None and zs_ <= 0:
            bad.append('an explosion on the free surface radiates nothing: give it a depth '
                       'below the ground')
        if kind == 'force':
            f = np.asarray(s.fdir if s.fdir is not None else (0.0, 0.0, 1.0), float)
            fdir = f / np.linalg.norm(f)
        zs   = zs_ if zs_ is not None else 0.0
        zsa  = zs + zs_at(xs, ys)
        if kind == 'explosion' and zs_ is not None:
            hz  = (zl - zs_at(xs, ys)) / ns
            onf = [c for c, v, v0, e in (('x', xs, xmin, hsem), ('y', ys, ymin, hsem),
                                         ('z', zs, 0.0, hz))
                   if abs((v - v0) / e - round((v - v0) / e)) < 1e-4]
            if onf:
                notes.append(f'the explosion is on an element face ({", ".join(onf)}): the '
                             f'solver\'s moment-tensor source is several times less accurate '
                             f'there; move it a metre or two, or choose hsem so that it is '
                             f'inside an element')
        src = {'x': xs, 'y': ys, 'depth': zs, 'z': zsa, 'kind': kind,
               'dir': None if fdir is None else fdir.tolist(), 'factor': 1.0,
               'given': (sou[0, 0], sou[0, 1]), 'placed': M.topo is not None}
        for i, (x, y, z) in enumerate(rec if rec is not None else []):
            x_, y_ = sh(x, ox), sh(y, oy)
            z_ = below(f'receiver {i}', 1 + i, x_, y_, float(z))
            z_ = 0.0 if z_ is None else z_
            table.append({'name': 'G%06d' % i, 'kind': 'geo', 'index': i, 'x': x_, 'y': y_,
                          'depth': z_, 'z': z_ + zs_at(x_, y_), 'placed': M.topo is not None,
                          'given': (x, y)})
    if bad:
        raise _refused(bad)
    ## when a side or bottom face's reflection can first reach a receiver
    ## (straight rays at the fastest speed: a lower bound)
    R     = np.array([[t['x'], t['y'], t.get('z', t['depth'])] for t in table])
    sp    = np.array([src['x'], src['y'], src['z']])
    clean = np.inf
    for ax_, c in ((0, xmin), (0, xmax), (1, ymin), (1, ymax), (2, zb)):
        img      = sp.copy()
        img[ax_] = 2 * c - sp[ax_]
        clean    = min(clean, float(np.sqrt(((R - img) ** 2).sum(1)).min()) / vp_max)
    if cpml:
        lam = vp_max / fpeak
        if cpml * hsem < 0.5 * lam:
            notes.append(f'the C-PML is {cpml * hsem / lam:.2f} of the fastest P wavelength '
                         f'at fpeak ({lam:g} m); half a wavelength or more absorbs better: '
                         f'cpml = {int(np.ceil(0.5 * lam / hsem - 1e-9))} or more')
    elif clean < nt * dt:
        notes.append(f'the Stacey faces can reflect into the record after {clean:.3f} s '
                     f'(record {nt * dt:.3f} s): compare before that, raise margin, or set '
                     f'cpml')
    for note in notes[len(M.notes):]:
        log(f'note: {note}')
    plan.update(nex=nex, ney=ney, nw=nw, ns=ns, layers=layers, m=m, DT=DT,
                NSTEP=(nt + 1) * m, sample=m // 2, dt_courant=dt_c, src=src, stations=table,
                das_rows=das_rows, das_split=nsplit, clean_until=clean, node_offsets=[a1, a2],
                zl=zl, zb=zb,
                resolution={'layers': rows, 'm': int(m), 'warnings': warn, 'refusals': refuse,
                            'enforced': bool(s.resolution),
                            'thresholds': {'ppw_warn': s.ppw_warn, 'ppw_refuse': s.ppw_refuse,
                                           'aspect_warn': s.aspect_warn,
                                           'aspect_refuse': s.aspect_refuse,
                                           'm_warn': s.msub_warn, 'm_refuse': s.msub_refuse}},
                warnings=notes + warn + ([] if s.resolution else refuse))
    return plan


## ---------------------------------------------------------------- texts

def _pos(v, placed=False, given=None):
    '''a coordinate as STATIONS and the source files carry it: data
    on a surface the bridge built at %.9f, a given one by _num, one
    given less the origin held to the rounding of that difference.'''
    if placed:
        return '%.9f' % v
    if given is None or given[1] == 0.0:
        return _num(v, 9)
    return _num(v, 9, tol=_slack(given[0], given[1], v))


def source_stf(q, dt, m, nstep):
    '''
    s(t), the integral of the volume rate q from 0, at the solver's
    steps j dt / m, j < nstep: the trapezoid rule on q resampled by
    FFT interpolation, held at its last value past the wavelet.
    '''
    qf = _sf2.resample_wavelet(q, m)
    s  = np.concatenate([[0.0], np.cumsum(0.5 * (qf[1:] + qf[:-1]))]) * (dt / m)
    if s.size < nstep:
        s = np.concatenate([s, np.full(nstep - s.size, s[-1])])
    return s[:nstep]


def _lines(vals, fmt):
    return ''.join(fmt % v + '\n' for v in np.asarray(vals, float).ravel())


def _texts(plan, model, s, ptext, mtext):
    '''every text file of a survey, {path under root: text}.'''
    marine = plan['kind'] == 'marine'
    T, F   = '.true.', '.false.'
    cpml   = plan['cpml']
    b      = plan['box']
    hsem   = plan['hsem']
    npx, npy = plan['nproc']
    xmin, xmax, ymin, ymax = b['xmin'], b['xmax'], b['ymin'], b['ymax']
    hx, hy = model.d[0], model.d[1]
    go     = plan['grid']['o']
    src    = plan['src']
    fpk    = plan['fpeak']
    f0     = _num(fpk, 9, 'g') if plan['fpeak_from'] == 'given' else _num(fpk, 9, 'g', tol=_slack(fpk))
    nstep, m = plan['NSTEP'], plan['m']
    force  = src['kind'] in ('air gun', 'force')
    bad    = []
    out    = {}
    ## Par_file
    vals = {'SIMULATION_TYPE': '1', 'SUPPRESS_UTM_PROJECTION': T, 'NPROC': str(npx * npy),
            'NSTEP': str(nstep), 'DT': _num(plan['DT'], 17, 'e', tol=_slack(plan['dt'], plan['DT'])),
            'LTS_MODE': F, 'USE_LDDRK': F, 'NGNOD': '8', 'MODEL': 'default',
            'TOMOGRAPHY_PATH': './DATA/tomo_files/', 'APPROXIMATE_OCEAN_LOAD': F,
            'TOPOGRAPHY': F, 'ANISOTROPY': F, 'GRAVITY': F, 'ATTENUATION': F,
            'PML_CONDITIONS': T if cpml else F, 'STACEY_ABSORBING_CONDITIONS': F if cpml else T,
            'STACEY_INSTEAD_OF_FREE_SURFACE': F, 'BOTTOM_FREE_SURFACE': F, 'MOVIE_SURFACE': F,
            'MOVIE_VOLUME': F, 'CREATE_SHAKEMAP': F, 'SAVE_MESH_FILES': F,
            'LOCAL_PATH': './OUTPUT_FILES/DATABASES_MPI',
            'NTSTEP_BETWEEN_OUTPUT_INFO': str(max(100, nstep // 20)),
            'USE_SOURCES_RECEIVERS_Z': T, 'USE_FORCE_POINT_SOURCE': T if force else F,
            'USE_RICKER_TIME_FUNCTION': F, 'USE_EXTERNAL_SOURCE_FILE': T,
            'PRINT_SOURCE_TIME_FUNCTION': F, 'NTSTEP_BETWEEN_OUTPUT_SEISMOS': str(nstep),
            'NTSTEP_BETWEEN_OUTPUT_SAMPLE': str(plan['sample']),
            'SAVE_SEISMOGRAMS_DISPLACEMENT': F, 'SAVE_SEISMOGRAMS_VELOCITY': T,
            'SAVE_SEISMOGRAMS_ACCELERATION': F, 'SAVE_SEISMOGRAMS_PRESSURE': T if marine else F,
            'SAVE_SEISMOGRAMS_STRAIN': T if len(plan['das_rows']) else F,
            'USE_BINARY_FOR_SEISMOGRAMS': T, 'SU_FORMAT': F,
            'ASDF_FORMAT': F, 'HDF5_FORMAT': F, 'WRITE_SEISMOGRAMS_BY_MAIN': F,
            'SAVE_ALL_SEISMOS_IN_ONE_FILE': F, 'USE_TRICK_FOR_BETTER_PRESSURE': F,
            'COUPLE_WITH_INJECTION_TECHNIQUE': F, 'GPU_MODE': T if plan['gpu'] else F}
    if cpml:
        vals.update({'PML_INSTEAD_OF_FREE_SURFACE': F, 'f0_FOR_PML': f0,
                     'UNDO_ATTENUATION_AND_OR_PML': F})
    vals.update({k: str(v) for k, v in s.par.items()})
    try:
        out['DATA/Par_file'] = _sf3.patch_keys(ptext, vals, 'Par_file')
    except Specfem3dError as exc:
        bad.append(str(exc))
    ## Mesh_Par_file
    zkm  = plan['zb'] / 1000.0
    mval = {'LATITUDE_MIN': _num(ymin, 9, tol=_slack(ymin)),
            'LATITUDE_MAX': _num(ymax, 9, tol=_slack(b['Ly'], ymax)),
            'LONGITUDE_MIN': _num(xmin, 9, tol=_slack(xmin)),
            'LONGITUDE_MAX': _num(xmax, 9, tol=_slack(b['Lx'], xmax)),
            'DEPTH_BLOCK_KM': _num(zkm, 12, tol=_slack(zkm)),
            'SUPPRESS_UTM_PROJECTION': T, 'INTERFACES_FILE': 'interfaces.dat',
            'NEX_XI': str(plan['nex']), 'NEX_ETA': str(plan['ney']), 'NPROC_XI': str(npx),
            'NPROC_ETA': str(npy), 'USE_REGULAR_MESH': T, 'NDOUBLINGS': '0',
            'ADD_PML_AS_EXTRA_MESH_LAYERS': F, 'LOCAL_PATH': './OUTPUT_FILES/DATABASES_MPI'}
    if cpml:
        w = cpml * hsem
        for a in 'XYZ':
            mval[f'THICKNESS_OF_{a}_PML'] = _num(w, 9, tol=_slack(w)) + 'd0'
    nw, ns = plan['nw'], plan['ns']
    nex, ney = plan['nex'], plan['ney']
    tomo = '-1 tomography elastic tomography_model.xyz 0 2'
    if marine:
        vw, rw = model.water
        mats = ['1 %s %s 0 9999. 9999. 0 1' % (_num(rw, 9, 'g'), _num(vw, 9, 'g')), tomo]
        regs = ['1 %d 1 %d 1 %d -1' % (nex, ney, ns + cpml),
                '1 %d 1 %d %d %d 1' % (nex, ney, ns + cpml + 1, ns + cpml + nw)]
    else:
        mats = [tomo]
        regs = ['1 %d 1 %d 1 %d -1' % (nex, ney, ns + cpml)]
    try:
        mp = _sf3.patch_keys(mtext, mval, 'Mesh_Par_file')
        mp = _sf3.replace_block(mp, 'NMATERIALS', mats, 'Mesh_Par_file')
        out['DATA/meshfem3D_files/Mesh_Par_file'] = _sf3.replace_block(mp, 'NREGIONS', regs,
                                                                       'Mesh_Par_file')
    except Specfem3dError as exc:
        bad.append(str(exc))
    if bad:
        raise _refused(bad)
    ## interfaces.dat and its surfaces
    mf = 'DATA/meshfem3D_files/'

    def flat(name):
        return (' .true. 2 2 %s %s %s %s\n %s\n'
                % (_num(xmin, 9, tol=_slack(xmin)), _num(ymin, 9, tol=_slack(ymin)),
                   _num(xmax - xmin, 9, tol=_slack(xmin, xmax)),
                   _num(ymax - ymin, 9, tol=_slack(ymin, ymax)), name))

    def grid(name, g):
        return (' .true. %d %d %s %s %s %s\n %s\n'
                % (g.shape[1], g.shape[0], _num(go[0], 9, tol=_slack(go[0])),
                   _num(go[1], 9, tol=_slack(go[1])), _num(hx, 9), _num(hy, 9), name))
    head = '# written by gabbro.bridge.specfem3d, the survey mode: interfaces bottom first\n'
    rows = []
    itf  = []
    if cpml:
        out[mf + 'pmltop.dat'] = _lines(np.full(4, -plan['box']['zbot']), '%.9f')
        itf.append('# the top of the bottom C-PML, flat: utm suppressed, nx, ny, x0, y0, '
                   'dx, dy of its grid, then its file\n' + flat('pmltop.dat'))
        rows.append(cpml)
    if marine:
        out[mf + 'seafloor.dat'] = _lines(-plan['surface'], '%.9f')
        out[mf + 'top.dat']      = _lines(np.zeros(4), '%.1f')
        itf.append('# the sea floor\n' + grid('seafloor.dat', plan['surface']))
        itf.append('# the sea surface, flat\n' + flat('top.dat'))
        rows += [ns, nw]
    elif model.topo is not None:
        out[mf + 'top.dat'] = _lines(plan['surface'], '%.9f')
        itf.append('# the free surface, the elevation of the ground\n' + grid('top.dat', plan['surface']))
        rows.append(ns)
    else:
        out[mf + 'top.dat'] = _lines(np.zeros(4), '%.1f')
        itf.append('# the free surface, flat\n' + flat('top.dat'))
        rows.append(ns)
    out[mf + 'interfaces.dat'] = (head + '# number of interfaces\n %d\n' % len(itf) + ''.join(itf)
                                  + '# element rows per layer, bottom first\n'
                                  + ''.join(' %d\n' % r for r in rows))
    ## STATIONS
    net = s.network
    st  = []
    for t in plan['stations']:
        z = -t.get('z', t['depth'])
        st.append('%s %s %s %s 0.0 %s\n'
                  % (t['name'], net, _pos(t['y'], given=(t['given'][1], plan['origin'][1])),
                     _pos(t['x'], given=(t['given'][0], plan['origin'][0])),
                     _pos(z, placed=t['placed'])))
    out['DATA/STATIONS'] = ''.join(st)
    ## the source
    gy  = (src['given'][1], plan['origin'][1])
    gx  = (src['given'][0], plan['origin'][0])
    lat = _pos(src['y'], given=gy)
    lon = _pos(src['x'], given=gx)
    dep = _pos(-src['z'], placed=src.get('placed', False))
    if marine:
        kap = src['factor']
        out['DATA/FORCESOLUTION'] = (
            'FORCE  001\ntime shift:     0.0\nf0:             %s\nlatorUTM:       %s\n'
            'longorUTM:      %s\ndepth:          %s\nsource time function:            0\n'
            'factor force source:             %s\ncomponent dir vect source E:     0.d0\n'
            'component dir vect source N:     0.d0\ncomponent dir vect source Z_UP:  1.d0\n'
            './DATA/stf.txt\n' % (f0, lat, lon, dep, _num(kap, 12, 'e', tol=_slack(kap))))
        stf = source_stf(plan['wav'], plan['dt'], m, nstep)
    else:
        if src['kind'] == 'force':
            fd = src['dir']
            out['DATA/FORCESOLUTION'] = (
                'FORCE  001\ntime shift:     0.0\nf0:             %s\nlatorUTM:       %s\n'
                'longorUTM:      %s\ndepth:          %s\nsource time function:            0\n'
                'factor force source:             1.d0\ncomponent dir vect source E:     %s\n'
                'component dir vect source N:     %s\ncomponent dir vect source Z_UP:  %s\n'
                './DATA/stf.txt\n' % (f0, lat, lon, dep,
                                      *(_num(v, 12, 'e', tol=_slack(v)) for v in (fd[0], fd[1], -fd[2]))))
        else:
            km = src['z'] / 1000.0
            out['DATA/CMTSOLUTION'] = (
                'PDE  2000 1 1 0 0 0.0 %s %s %s 0.0 0.0 explosion\nevent name:       explosion\n'
                'time shift:       0.0\nhalf duration:    0.0\nlatorUTM:         %s\n'
                'longorUTM:        %s\ndepth:            %s\nMrr:              1.0e7\n'
                'Mtt:              1.0e7\nMpp:              1.0e7\nMrt:              0.0\n'
                'Mrp:              0.0\nMtp:              0.0\n./DATA/stf.txt\n'
                % (_num(src['y'], 6, tol=_slack(src['y'])), _num(src['x'], 6, tol=_slack(src['x'])),
                   _num(km, 6, tol=_slack(km)), lat, lon, dep))
        stf = _sf2.resample_wavelet(plan['wav'], m)
        stf = np.concatenate([stf, np.zeros(max(0, nstep - stf.size))])[:nstep]
    out['DATA/stf.txt'] = _lines(stf, '%.9e')
    return out


def _tomography(plan, model):
    '''the solid's cubes on a grid covering the box, z rising, as
    write_tomography takes them.'''
    b   = plan['box']
    hx, hy, dz = model.d
    nx, ny, nz = model.n
    top = -plan['topo']['range'][1] if 'topo' in plan else 0.0
    xt, ix = _cover(0.0, hx, nx, b['xmin'], b['xmax'])
    yt, iy = _cover(0.0, hy, ny, b['ymin'], b['ymax'])
    zt, iz = _cover(model.o[2], dz, nz, top, plan['zb'])
    ax  = [(float(xt[0]), hx, len(xt)), (float(yt[0]), hy, len(yt)), (float(-zt[-1]), dz, len(zt))]
    return [(a[np.ix_(iz[::-1], iy, ix)], ax) for a in (model.vp, model.vs, model.rho)]


def _json(v):
    if isinstance(v, np.generic):
        return v.item()
    if isinstance(v, np.ndarray):
        return v.tolist()
    return str(v)


def write_survey(root, vp, vs, rho, sou, wav, settings, par_template, mesh_par_template,
                 rec=None, nodes=None, bathy=None, topo=None, axes=None, das=None,
                 log=_stderr):
    '''
    Check and write the input files of one survey (sect. 11.4): DATA/,
    the mesher's files, the tomography file, OUTPUT_FILES/DATABASES_MPI
    and deck.json, a float that is not finite as the text NaN,
    Infinity or -Infinity (sect. 3). Nothing is written when anything
    is refused.

    Args:
        root              (str)           : the folder (its own run folder)
        vp, vs, rho       (str)           : RSF cubes (read_survey_model)
        sou               (str)           : RSF, n1 = 3 (x, y, z), one source
        wav               (str)           : RSF wavelet, n1 = nt, d1 = dt, o1 = 0
        settings          (SurveySettings): the survey's settings
        par_template      (str)           : the installation's Par_file
        mesh_par_template (str)           : a Mesh_Par_file of the installation
        rec               (str)           : RSF, n1 = 3, hydrophones or geophones
        nodes             (str)           : RSF, n1 = 2, sea-floor stations
        bathy             (str)           : marine, the sea floor's depth
        topo              (str)           : land, the ground's elevation
        axes              (str)           : the order of an unlabelled cube
        das               (str)           : marine, RSF, n1 = 8, the DAS rows
                                            (sect. 11.11)
        log               (fn)            : where notes go

    Returns:
        dict: what deck.json records.
    '''
    t_start = time.time()
    if not isinstance(settings, SurveySettings):
        raise _refused([f'settings is a {type(settings).__name__}; a SurveySettings is needed'])
    s   = SurveySettings(**asdict(settings))
    bad = []
    model = None
    try:
        fl    = s.floor if s.floor in ('sample', 'mid') else None
        model = read_survey_model(vp, vs, rho, bathy=bathy, topo=topo, axes=axes,
                                  floor=fl, log=log)
    except Specfem3dError as exc:
        bad.extend(_reasons(exc))
    pts = {}
    for name, src, nc in (('sou', sou, 3), ('rec', rec, 3), ('nodes', nodes, 2)):
        if src is not None:
            pts[name] = _points(src, name, nc, bad)
    if das is not None:
        pts['das'] = _das(das, bad)
    if sou is None:
        bad.append('sou is needed: one source, n1 = 3 (x, y, z)')
    wv = None
    if wav is None:
        bad.append('wav is needed: the wavelet, n1 = nt, d1 = dt, o1 = 0')
    else:
        wv = _wavelet(wav, bad)
    txt = {}
    for name, path in (('par_template', par_template), ('mesh_par_template', mesh_par_template)):
        try:
            txt[name] = Path(path).read_text()
        except (OSError, TypeError, UnicodeDecodeError) as exc:
            bad.append(f'{name} ({path}): cannot be read ({exc})')
    if bad:
        raise _refused(bad)
    w, nt, dt = wv
    plan  = check_survey(model, pts['sou'], w, dt, s, rec=pts.get('rec'),
                         nodes=pts.get('nodes'), das=pts.get('das'), log=log)
    texts = _texts(plan, model, s, txt['par_template'], txt['mesh_par_template'])
    root  = Path(root)
    for sub in ('DATA/tomo_files', 'DATA/meshfem3D_files', 'OUTPUT_FILES/DATABASES_MPI'):
        (root / sub).mkdir(parents=True, exist_ok=True)
    for rel, text in texts.items():
        (root / rel).write_text(text)
    tomo = _sf3.write_tomography(root / 'DATA' / 'tomo_files' / 'tomography_model.xyz',
                                 *_tomography(plan, model))
    deck = _record(plan, model, s, tomo)
    from .. import __version__
    deck['inputs'] = {name: _src(v) for name, v in
                      (('vp', vp), ('vs', vs), ('rho', rho), ('sou', sou), ('wav', wav),
                       ('rec', rec), ('nodes', nodes), ('bathy', bathy), ('topo', topo),
                       ('das', das), ('par_template', par_template),
                       ('mesh_par_template', mesh_par_template)) if v is not None}
    deck.update({'settings': asdict(s), 'written': time.strftime('%Y-%m-%d %H:%M %Z'),
                 'gabbro': __version__, 'seconds': round(time.time() - t_start, 1)})
    (root / 'deck.json').write_text(_json_dumps(deck, _json))
    b = plan['box']
    log(f'survey {root} ({plan["kind"]}): box x {b["xmin"]:g} to {b["xmax"]:g} m, y '
        f'{b["ymin"]:g} to {b["ymax"]:g} m, depth {plan["zb"]:g} m; {plan["nex"]} x '
        f'{plan["ney"]} x {plan["ns"] + plan["cpml"] + plan["nw"]} elements of '
        f'{plan["hsem"]:g} m; DT {plan["DT"]:.4e} = dt / {plan["m"]}, NSTEP {plan["NSTEP"]}; '
        f'{len(plan["stations"])} stations; first face reflection at '
        f'{plan["clean_until"]:.3f} s (record {plan["nt"] * plan["dt"]:.3f} s)')
    log('  resolution: ' + '; '.join(f'{r["layer"]} {r["ppw"]:.2f} GLL points per minimum '
                                     f'wavelength, aspect {r["aspect"]:.1f}:1'
                                     for r in plan['resolution']['layers']))
    if plan['origin'] != (0.0, 0.0):
        log(f'  the solver\'s x, y are the model\'s less its origin ({plan["origin"][0]:g}, '
            f'{plan["origin"][1]:g}) m')
    return deck


def _record(plan, model, s, tomo):
    '''what deck.json records of a survey.'''
    b, src = plan['box'], plan['src']
    nt, dt, m = plan['nt'], plan['dt'], plan['m']
    stations = [{k: v for k, v in t.items() if k not in ('given', 'placed')}
                for t in plan['stations']]
    deck = {'writer': 'gabbro.bridge.specfem3d (survey mode)', 'mode': 'survey',
            'kind': plan['kind'], 'origin': list(plan['origin']), 'box': b,
            'mesh': {'hsem': plan['hsem'], 'nex': plan['nex'], 'ney': plan['ney'],
                     'nz_solid': plan['ns'], 'nz_water': plan['nw'], 'nz_pml': plan['cpml'],
                     'elements': plan['nex'] * plan['ney'] * (plan['ns'] + plan['cpml'] + plan['nw']),
                     'nproc': list(plan['nproc']), 'gpu': plan['gpu']},
            'solid': {'kind': 'tomography', 'vp_max': float(model.vp.max()),
                      'vs_min': plan['vs_min'], 'tomo': tomo},
            'source': {k: v for k, v in src.items() if k not in ('given', 'placed')},
            'time': {'dt': dt, 'nt': nt, 'fpeak': plan['fpeak'], 'fpeak_from': plan['fpeak_from'],
                     'm': m, 'DT': plan['DT'], 'NSTEP': plan['NSTEP'], 'sample': plan['sample'],
                     'n_samples': plan['NSTEP'] // plan['sample'], 'sample_dt': dt / 2,
                     't_first': 0.0, 'dt_courant': plan['dt_courant'],
                     'clocks': {'dt': 'every record at k dt: solver sample 2 k',
                                'staggered': 'p at (k + 1/2) dt, solver sample 2 k + 1; v at '
                                             '(k + 1) dt, solver sample 2 k + 2'}},
            'node_offsets': plan['node_offsets'], 'resolution': plan['resolution'],
            'clean_until': plan['clean_until'], 'warnings': plan['warnings'],
            'counts': {'stations': len(stations),
                       'hyd': sum(1 for t in stations if t['kind'] == 'hyd'),
                       'nodes': sum(1 for t in stations if t['kind'] == 'node_NW'),
                       'geo': sum(1 for t in stations if t['kind'] == 'geo')},
            'stations': stations, 'network': s.network,
            'absorb': ({'kind': 'cpml', 'elements': plan['cpml'],
                        'thickness': plan['cpml'] * plan['hsem'],
                        'faces': 'the four sides and the bottom'}
                       if plan['cpml'] else {'kind': 'stacey', 'margin': b['margin'],
                                             'zmargin': b['zmargin']}),
            'conventions': SPEC + ' sect. 11'}
    if plan['kind'] == 'marine':
        deck['water'] = {'vp': model.water[0], 'rho': model.water[1]}
        deck['seafloor'] = plan['seafloor']
    if 'topo' in plan:
        deck['topo'] = plan['topo']
    rows = plan['das_rows']
    if len(rows):
        deck['counts'].update(das_rows=len(rows), das_rows_split=int(plan['das_split']),
                              das_channels=int(rows[:, 7].max()) + 1)
        deck['das'] = {'rows': rows.tolist(),
                       'columns': 'x, y (the solver\'s frame), depth below the sea floor, tx, '
                                  'ty, tz (z down), weight, channel',
                       'strain': 'the tangent, z turned up, contracted with the six strain '
                                 'components of its pair extrapolated onto the row, the '
                                 'weighted rows summed per channel',
                       'strainrate': 'a centred difference of the strain over the two solver '
                                     'samples either side, dt apart'}
    return deck


## ---------------------------------------------------------------- import

def _deck_of(root):
    p = Path(root, 'deck.json')
    if not p.exists():
        raise Specfem3dError(f'{root} holds no deck.json: a survey this bridge did not write '
                             f'cannot be imported by import_survey')
    deck = json.loads(p.read_text())
    if deck.get('mode') != 'survey':
        raise Specfem3dError(f'{root}/deck.json is not a survey\'s (mode '
                             f'{deck.get("mode")!r}); import_position reads the earthquake '
                             f'mode\'s runs')
    ## the parts that hold numbers, a float that is not finite as its
    ## text (_json_number); the input paths and the warnings are text
    for part in ('origin', 'box', 'mesh', 'solid', 'source', 'time', 'node_offsets', 'resolution',
                 'clean_until', 'counts', 'stations', 'absorb', 'water', 'seafloor', 'topo', 'das',
                 'seconds'):
        if part in deck:
            deck[part] = _json_number(deck[part])
    if isinstance(deck.get('settings'), dict):
        deck['settings'] = _numbers_of(SurveySettings, deck['settings'])
    return deck


def _trace(root, name, chan, ext, ns):
    '''one seismogram of one station: ns four-byte samples, or two
    ASCII columns (time, value).'''
    g = sorted(glob.glob(str(Path(root, 'OUTPUT_FILES', f'*.{name}.{chan}.{ext}'))))
    if len(g) != 1:
        raise Specfem3dError(f'{len(g)} files match station {name} channel {chan} .{ext} in '
                             f'{root}/OUTPUT_FILES (the run did not finish, or wrote another '
                             f'format)')
    p = Path(g[0])
    if p.stat().st_size == 4 * ns:
        return np.fromfile(p, '<f4').astype(np.float64)
    try:
        a = np.loadtxt(p, ndmin=2)
    except ValueError:
        raise Specfem3dError(f'{p} is neither {ns} four-byte samples nor two ASCII columns') from None
    if a.shape != (ns, 2):
        raise Specfem3dError(f'{p} holds {a.shape[0]} rows of {a.shape[1]}; {ns} samples of '
                             f'time and value were expected')
    return a[:, 1]


def survey_records(root, clock='dt'):
    '''
    The records of a survey's run as arrays (sect. 11.7).

    Args:
        root  (str): the survey's folder
        clock (str): 'dt' (every record at k dt) or 'staggered'
                     (pressure at (k + 1/2) dt, velocity at (k + 1) dt)

    Returns:
        dict: 'p' [nrec, nt], 'nodep' [nnode, nt], 'vx', 'vy', 'vz'
        [n, nt] (vz positive down), 'strain' and 'strainrate' [nchan,
        nt] (DAS, on the velocity's clock), 't_p', 't_v' [s], and
        'deck'.
    '''
    if clock not in ('dt', 'staggered'):
        raise Specfem3dError(f'clock={clock!r}: dt (every record at k dt) or staggered '
                             f'(pressure at (k + 1/2) dt, velocity at (k + 1) dt)')
    deck = _deck_of(root)
    T    = deck['time']
    nt, ns, dt = int(T['nt']), int(T['n_samples']), float(T['dt'])
    if T['sample'] * 2 != T['m']:
        raise Specfem3dError(f'{root}: the run does not record at dt / 2')
    k  = np.arange(nt)
    kp = 2 * k if clock == 'dt' else 2 * k + 1
    kv = 2 * k if clock == 'dt' else 2 * k + 2
    a1, a2 = deck['node_offsets']
    by = {}
    for t in deck['stations']:
        by.setdefault(t['kind'], []).append(t)
    for v in by.values():
        v.sort(key=lambda t: t['index'])

    def rd(t, what):
        if what == 'p':
            return _trace(root, t['name'], '??P', 'semp', ns)
        if what[0] == 's':
            return _trace(root, t['name'], 'S' + what[1:], 'semd', ns)
        return _trace(root, t['name'], '??' + what[1].upper(), 'semv', ns)

    def ext(fa, fb):
        return (a2 * fa - a1 * fb) / (a2 - a1)
    out = {'deck': deck, 't_p': (k + (0.0 if clock == 'dt' else 0.5)) * dt,
           't_v': (k + (0.0 if clock == 'dt' else 1.0)) * dt}
    if by.get('hyd'):
        out['p'] = np.stack([rd(t, 'p')[kp] for t in by['hyd']])
    if by.get('node_NW'):
        n = len(by['node_NW'])
        out['nodep'] = np.stack([ext(rd(by['node_NW'][i], 'p'), rd(by['node_NX'][i], 'p'))[kp]
                                 for i in range(n)])
        for c, sgn in (('vx', 1.0), ('vy', 1.0), ('vz', -1.0)):
            out[c] = np.stack([sgn * ext(rd(by['node_NS'][i], c), rd(by['node_NT'][i], c))[kv]
                               for i in range(n)])
    if by.get('geo'):
        for c, sgn in (('vx', 1.0), ('vy', 1.0), ('vz', -1.0)):
            out[c] = np.stack([sgn * rd(t, c)[kv] for t in by['geo']])
    if by.get('das_DA'):
        ## the tangent, z turned up to the solver's frame, contracted with
        ## the strain of the row's pair extrapolated onto the row
        rows = np.asarray(deck['das']['rows'], np.float64).reshape(-1, 8)
        e    = np.zeros((int(rows[:, 7].max()) + 1, ns))
        for i, r in enumerate(rows):
            t  = (r[3], r[4], -r[5])
            E  = {ij: ext(rd(by['das_DA'][i], 's' + ij), rd(by['das_DB'][i], 's' + ij))
                  for ij in SIJ}
            ax = (t[0] ** 2 * E['XX'] + t[1] ** 2 * E['YY'] + t[2] ** 2 * E['ZZ']
                  + 2.0 * (t[0] * t[1] * E['XY'] + t[0] * t[2] * E['XZ'] + t[1] * t[2] * E['YZ']))
            e[int(r[7])] += r[6] * ax
        ## the rate by a centred difference over the samples either side,
        ## dt / 2 each from it; the first and last samples are 0
        rate = np.zeros_like(e)
        rate[:, 1:-1] = (e[:, 2:] - e[:, :-2]) / dt
        out['strain']     = e[:, kv]
        out['strainrate'] = rate[:, kv]
    return out


def import_survey(root, p=None, nodep=None, vx=None, vy=None, vz=None, reccoord=None,
                  nodecoord=None, strain=None, strainrate=None, clock='dt', pack=True,
                  log=_stderr):
    '''
    The records of a survey's run as RSF gathers (sect. 11.7): each n1
    t [s], n2 receiver, n3 shot (1); vz positive down.

    Args:
        root      (str) : the survey's folder
        p         (str) : the hydrophones' pressure (marine)
        nodep     (str) : the sea-floor stations' pressure (marine)
        vx, vy, vz (str): the sea-floor stations' (marine) or the
                          geophones' (land) velocity
        reccoord  (str) : the receivers, n1 = 3 (x, y, z), model frame
        nodecoord (str) : the sea-floor stations, n1 = 3
        strain    (str) : DAS, the axial strain per channel (marine)
        strainrate (str): DAS, its rate [1/s] per channel (marine)
        clock     (str) : 'dt' or 'staggered'
        pack      (bool): one self-contained file per output
        log       (fn)  : where notes go

    Returns:
        dict: the keys written to the gathers' headers.
    '''
    from ..io import rsf
    asked = {k: v for k, v in (('p', p), ('nodep', nodep), ('vx', vx), ('vy', vy),
                               ('vz', vz), ('strain', strain), ('strainrate', strainrate)) if v}
    if not asked and not reccoord and not nodecoord:
        raise Specfem3dError('nothing to write: give p=, nodep=, vx=, vy=, vz=, strain=, '
                             'strainrate=, reccoord= or nodecoord=')
    deck  = _deck_of(root)
    kind  = deck['kind']
    kinds = {t['kind'] for t in deck['stations']}
    bad   = []
    if kind == 'land':
        for k in ('p', 'nodep'):
            if k in asked:
                bad.append(f'{k}= asked, but a land survey records no pressure: vx=, vy=, vz= '
                           f'are its geophones')
        if nodecoord:
            bad.append('nodecoord= asked, but a land survey has no sea-floor stations')
        for k in ('strain', 'strainrate'):
            if k in asked:
                bad.append(f'{k}= asked, but a land survey has no DAS rows (they are marine '
                           f'only for now)')
    else:
        for k in ('strain', 'strainrate'):
            if k in asked and 'das_DA' not in kinds:
                bad.append(f'{k}= asked, but the survey has no DAS rows (das)')
        if 'p' in asked and 'hyd' not in kinds:
            bad.append('p= asked, but the survey has no hydrophones (rec)')
        if 'hyd' not in kinds and reccoord:
            bad.append('reccoord= asked, but the survey has no hydrophones (rec)')
        for k in ('nodep', 'vx', 'vy', 'vz'):
            if k in asked and 'node_NW' not in kinds:
                bad.append(f'{k}= asked, but the survey has no sea-floor stations (nodes)')
        if nodecoord and 'node_NW' not in kinds:
            bad.append('nodecoord= asked, but the survey has no sea-floor stations (nodes)')
    if bad:
        raise _refused(bad)
    R  = survey_records(root, clock)
    T  = deck['time']
    dt = float(T['dt'])
    ox, oy = deck['origin']
    base = {'depth': 'positive down, 0 at the ' + ('sea surface' if kind == 'marine' else 'datum'),
            'clock': clock, 'sem_DT': float(T['DT']), 'sem_sample': int(T['sample']),
            'convention': SPEC + ' sect. 11'}
    keys = {}
    for comp, name in asked.items():
        keys = dict(base, comp=comp)
        if comp == 'vz':
            keys['vz'] = 'positive down (the solver\'s sign flipped)'
        if comp in ('strain', 'strainrate'):
            keys['das'] = ('the axial strain' + (' rate [1/s]' if comp == 'strainrate' else '')
                           + ' along each row\'s tangent, the weighted rows summed per channel')
        arr  = R[comp]
        t0   = (R['t_p'] if comp in ('p', 'nodep') else R['t_v'])[0]
        if comp in ('strain', 'strainrate'):
            who = 'channel'
        else:
            who = 'node' if (comp == 'nodep' or (kind == 'marine' and comp != 'p')) else 'receiver'
        axes = [rsf.Axis(arr.shape[1], dt, float(t0), 't', 's'),
                rsf.Axis(arr.shape[0], 1.0, 0.0, who), rsf.Axis(1, 1.0, 0.0, 'shot')]
        with rsf.create(name, axes=axes, keys=keys, pack=pack) as wr:
            wr.array[0] = arr
        log(f'wrote {name}: {arr.shape[1]} samples (dt {dt:.6g}, o {t0:.6g}) x '
            f'{arr.shape[0]} {who}s')
    for name, kinds_, what in ((reccoord, ('hyd', 'geo'), 'receiver'),
                               (nodecoord, ('node_NW',), 'node')):
        if not name:
            continue
        rows = sorted((t for t in deck['stations'] if t['kind'] in kinds_),
                      key=lambda t: t['index'])
        xyz  = np.array([[t['x'] + ox, t['y'] + oy,
                          t.get('floor', t.get('z', t['depth']))] for t in rows], dtype=np.float64)
        with rsf.create(name, axes=[rsf.Axis(3, 1.0, 0.0, 'x,y,z', 'm'),
                                    rsf.Axis(len(rows), 1.0, 0.0, what)],
                        dtype='float64', keys={'depth': base['depth']}, pack=pack) as wr:
            wr.array[:] = xyz
    return keys

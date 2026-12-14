# SPECFEM3D Cartesian at arm's length: decks from RSF, runs, and Green's functions back as RSF.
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
# Algorithm:  after Girard (2026), Kilauea MTUQ scripts mt_sf3d_build.py
#             and mt_sf3d_collect.py, a maintainer's program; the
#             resolution and Courant estimates after Komatitsch and
#             Tromp (1999), Geophysical Journal International
#             139(3):806-822, doi:10.1046/j.1365-246x.1999.00967.x.
'''
SPECFEM3D Cartesian at arm's length: decks from RSF, runs, and
Green's functions back as RSF.

SPECFEM3D is GPL-3.0, so gabbro never links, vendors or bundles it
(docs/design/dependency-policy.md). This module writes the files a
user's own installation reads, runs its three programs as separate
processes through a launcher, and reads their ASCII seismograms back.
The deck files that carry SPECFEM3D's own text (Par_file and
Mesh_Par_file) are never written from scratch: the user's templates,
from their installation, are patched key by key, and a key the
template does not hold exactly once is refused, so a template of
another version fails loudly rather than silently.

The chain, each step usable alone (docs/specs/specfem3d-bridge-v1.md
states every convention):

    from gabbro.bridge import specfem3d as sf

    inst = sf.Install.resolve()                    # SPECFEM_BIN, SPECFEM_LAUNCH
    rep  = sf.write_deck('deck', vp='vp.rsf', vs='vs.rsf', rho='rho.rsf',
                         top='topo.rsf', mesh=mesh, frame=frame,
                         settings=settings, stations=stations,
                         par_template=..., mesh_par_template=...)
    sf.run_mesher('deck', inst)                    # xmeshfem3D, xgenerate_databases
    run  = sf.write_source('deck', position, 'Mrr')
    sf.run_solver(run, inst)                       # xspecfem3D
    sf.import_position('deck/runs', position, 'deck/DATA/station_map.csv',
                       'gf.rsf', settings=settings)

import_position also reads a run this module did not write (an
existing run folder), given its station map and units.

The deck is checked before any CPU is spent (check_deck): the model
covers the mesh, the units are SI, every station and source sits
inside the block and outside the absorbing layer, the resolution in
GLL points per minimum shear wavelength and the Courant number of
each layer are within their limits. A check past its warning limit
warns; past its refusal limit the deck is refused, naming the layer.
A value of the mesh, the frame or the settings that cannot work (a
NaN, or a time step, a length or a count of zero or below where it
cannot be) is refused in a sentence naming it, with every other
reason at once. A value only the runs read (the unit force and the
source time function code of the force runs, a zero unit moment)
warns, and write_source refuses the runs that read it.

The survey mode (the spec's sect. 11: one source, its wavelet and
receivers over a marine or a land model, depth positive down) is in
specfem3d_survey.py, derived from another author's package; its names
(SURVEY below) are reached from this module.
'''
import csv
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass, field, fields, replace
from pathlib import Path

import numpy as np

from . import geodesy

SOURCES  = ('Mrr', 'Mtt', 'Mpp', 'Mrt', 'Mrp', 'Mtp', 'Fe', 'Fs', 'Fz')
MOMENTS  = SOURCES[:6]
FORCES   = {'Fe': (1.0, 0.0, 0.0),            # east, north, up direction
            'Fs': (0.0, -1.0, 0.0),
            'Fz': (0.0, 0.0, 1.0)}
COMPS    = ('Z', 'R', 'T')
PROGRAMS = ('xmeshfem3D', 'xgenerate_databases', 'xspecfem3D')
NGLL     = 5                                  # GLL points per element edge
GLL_GAP  = (1.0 - math.sqrt(3.0 / 7.0)) / 2.0 # smallest GLL spacing per element size
DYNE_CM  = 1.0e7                              # [dyne cm] per [N m]
SOLVED   = 'End of the simulation'            # the solver's closing line
INT4     = 2 ** 31 - 1                        # the largest four-byte signed integer
NONFIN   = ('NaN', 'Infinity', '-Infinity')   # deck.json's text of a float not finite
SURVEY   = ('SurveySettings', 'SurveyModel', 'read_survey_model', 'check_survey',
            'write_survey', 'import_survey', 'survey_records')


class Specfem3dError(ValueError):
    '''a deck, an installation or a run this module refuses, with
    every reason at once.'''


def __getattr__(name):
    '''the survey mode's names, from specfem3d_survey.py.'''
    if name in SURVEY:
        from . import specfem3d_survey
        return getattr(specfem3d_survey, name)
    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')


## ---------------------------------------------------------------- setup

@dataclass
class Install:
    '''
    A SPECFEM3D Cartesian installation, resolved before anything runs.

    Args:
        bin_dir  (Path) : the folder holding the three programs
        launcher (tuple): the words before a program (mpirun -np 1),
                          empty to run a serial build directly
        env      (dict) : the environment the programs get
    '''
    bin_dir:  Path
    launcher: tuple = ()
    env:      dict  = field(default_factory=dict, repr=False)

    @classmethod
    def resolve(cls, bin_dir=None, launcher=None, env=None):
        '''
        The installation of bin_dir (default SPECFEM_BIN) and launcher
        (default SPECFEM_LAUNCH, else none), each checked.

        Args:
            bin_dir  (str) : the folder of xmeshfem3D,
                             xgenerate_databases and xspecfem3D
            launcher (str) : the launcher words, as a shell would split
            env      (dict): the environment (default os.environ)

        Returns:
            Install: the resolved installation.
        '''
        env  = dict(os.environ if env is None else env)
        bdir = bin_dir or env.get('SPECFEM_BIN')
        if not bdir:
            raise Specfem3dError('no SPECFEM3D installation: set SPECFEM_BIN '
                                 'to the folder holding xmeshfem3D, '
                                 'xgenerate_databases and xspecfem3D, or '
                                 'pass bin_dir=')
        bdir = Path(bdir).expanduser()
        miss = [p for p in PROGRAMS if not os.access(bdir / p, os.X_OK)]
        if miss:
            raise Specfem3dError(f'{bdir} holds no executable '
                                 f'{", ".join(miss)}; SPECFEM_BIN must name '
                                 f'the bin folder of a built SPECFEM3D '
                                 f'Cartesian')
        words = shlex.split(launcher if launcher is not None
                            else env.get('SPECFEM_LAUNCH', ''))
        if words:
            first = words[0]
            found = (os.access(first, os.X_OK) if os.path.isabs(first)
                     else shutil.which(first, path=env.get('PATH')))
            if not found:
                raise Specfem3dError(f'the launcher {first!r} is neither an '
                                     f'executable path nor on PATH; give '
                                     f'SPECFEM_LAUNCH an absolute path or '
                                     f'load its module first')
        return cls(bin_dir=bdir, launcher=tuple(words), env=env)

    def command(self, program):
        '''the argument list that runs one of the three programs.'''
        return [*self.launcher, str(self.bin_dir / program)]


@dataclass
class Frame:
    '''
    The model frame: x east and y north in metres from an origin in a
    UTM zone, z elevation in metres (up). check_deck refuses a zone
    that is not a whole number from 1 to 60 and an origin that is not
    finite, naming it (_values). A zone given as a float (5.0) or as
    bytes (b'5') is written into the deck as its integer (_int).

    Args:
        zone  (int)  : the UTM zone
        e0    (float): [m] easting of the frame origin
        n0    (float): [m] northing of the frame origin
        south (bool) : a southern-hemisphere zone
    '''
    zone:  int
    e0:    float
    n0:    float
    south: bool = False

    def xy(self, lat, lon):
        '''frame x, y [m] of geographic points [deg].'''
        e, n = geodesy.utm(lat, lon, self.zone, self.south)
        return e - self.e0, n - self.n0


@dataclass
class Mesh:
    '''
    The block and its element layers. check_deck refuses a value that
    cannot work, in one sentence naming it (_values): a corner, the
    bottom or an inner interface not finite, a width not finite or
    not above zero, and a count (nex_x, nex_y, the rows of a layer or
    a doubling, nproc_x, nproc_y) not a whole number of at least 1;
    nproc_x and nproc_y whose product (NPROC), or rows per layer whose
    sum, overflows a double. A count given as a float (16.0) is
    written into the deck as its integer (_int).

    Args:
        x0, y0     (float): [m] south-west corner in the frame
        lx, ly     (float): [m] block widths east and north
        nex_x      (int)  : elements across x at the surface
        nex_y      (int)  : elements across y at the surface
        z_bottom   (float): [m] elevation of the block bottom
        interfaces (list) : [m] elevations of the flat interfaces
                            inside the block, bottom first; the top
                            is the topography
        layers     (list) : element rows per layer, bottom first, one
                            more than the interfaces
        doublings  (list) : element rows (from the bottom) at which
                            the mesh doubles; rows at or below one
                            are twice as wide; at most two
        nproc_x    (int)  : MPI slices across x
        nproc_y    (int)  : MPI slices across y
    '''
    x0:         float
    y0:         float
    lx:         float
    ly:         float
    nex_x:      int
    nex_y:      int
    z_bottom:   float
    interfaces: list = field(default_factory=list)
    layers:     list = field(default_factory=lambda: [1])
    doublings:  list = field(default_factory=list)
    nproc_x:    int  = 1
    nproc_y:    int  = 1


@dataclass
class Settings:
    '''
    What a run computes and records, and the limits of the checks.
    check_deck refuses a value that cannot work, in one sentence
    naming it (_values): dt, t_rec, dt_sample or fmax not finite or
    not above zero; t_rec or dt_sample more steps of dt than a double
    holds; hdur, or pml_m and pml_f0 under a C-PML, not finite or
    below zero; m0_unit not finite, or not finite in the dyne cm of
    the stand-in CMTSOLUTION, which carries it; one of the four
    limits NaN or not a number (an infinite one can work). The values
    only the runs read warn there, and write_source refuses the runs
    that read them (_run_values): m0_unit zero for a moment run,
    f_unit not finite or zero or force_stf not a whole number for a
    force run.

    Args:
        dt          (float): [s] solver time step
        t_rec       (float): [s] record length
        dt_sample   (float): [s] output sample interval, a multiple of dt
        hdur        (float): [s] half duration of the source step
        force_stf   (int)  : source time function code of the force
                             runs (2, the Heaviside, as the moments)
        m0_unit     (float): [N m] moment of each moment-tensor run
        f_unit      (float): [N] force of each force run
        network     (str)  : network code the STATIONS file carries
        absorbing   (str)  : 'pml' or 'stacey'
        pml_m       (float): [m] C-PML thickness inside the block
        pml_f0      (float): [Hz] the C-PML reference frequency
        gpu         (bool) : GPU_MODE of the solver
        fmax        (float): [Hz] highest frequency the runs must carry
        ppw_warn    (float): GLL points per wavelength that warn
        ppw_refuse  (float): GLL points per wavelength that refuse
        cfl_warn    (float): Courant number that warns
        cfl_refuse  (float): Courant number that refuses
        event_time  (str)  : the PDE line's date and time
        par         (dict) : further Par_file keys and values
    '''
    dt:         float
    t_rec:      float
    dt_sample:  float
    hdur:       float = 0.1
    force_stf:  int   = 2
    m0_unit:    float = 1.0e13
    f_unit:     float = 1.0e10
    network:    str   = 'GB'
    absorbing:  str   = 'pml'
    pml_m:      float = 0.0
    pml_f0:     float = 0.5
    gpu:        bool  = True
    fmax:       float = 1.0
    ppw_warn:   float = 5.0
    ppw_refuse: float = 3.0
    cfl_warn:   float = 0.45
    cfl_refuse: float = 0.6
    event_time: str   = '2000 01 01 00 00 00.00'
    par:        dict  = field(default_factory=dict)

    @property
    def nstep(self):
        return int(round(self.t_rec / self.dt))

    @property
    def nsample(self):
        return int(round(self.dt_sample / self.dt))


## ---------------------------------------------------------------- numbers

def _slack(*vals):
    '''
    The rounding a number computed from given ones can carry: four
    spacings of doubles at the largest magnitude of vals, which are
    the nodes of an axis, the terms of a sum and the sum, or the
    result of a product or a quotient.
    '''
    big = np.abs(np.asarray(vals, dtype=np.float64)).max(initial=0.0)
    return 4.0 * float(np.spacing(big))


def _decimals(vals, nd, kind='f', tol=0.0):
    '''
    The fewest decimals, nd or more, at which the text of every value
    of vals reads back within tol of it: as the same double when tol
    is zero.
    '''
    vals = [float(v) for v in vals]
    while any(abs(float(('%.*' + kind) % (nd, v)) - v) > tol for v in vals):
        nd += 1
    return nd


def _num(v, nd=1, kind='f', tol=0.0):
    '''
    A number as a deck file carries it: with nd decimals, the text the
    file has always had, when that text reads back as the number, and
    otherwise with the fewest decimals that do. A number the caller
    gives reads back as the same double (tol zero). A number computed
    here from given ones (a sum, a product, a quotient) carries the
    rounding of that arithmetic, one or two units in its last place,
    and is held to that rounding and no closer (tol of _slack): the
    corner 0.1 + 0.2 is written 0.3, not 0.30000000000000004. A
    fixed-point number stays fixed point and takes no exponent, so a
    d0 suffix follows it as before.

    Args:
        v    (float): the number
        nd   (int)  : the decimals the file has always carried
        kind (str)  : 'f' fixed point, 'e' with an exponent (the
                      moments and the force)
        tol  (float): how far the text may read back from v

    Returns:
        str: the text.
    '''
    return ('%.*' + kind) % (_decimals([v], nd, kind, tol), v)


def _int(v):
    '''
    A whole number as an integer key of a parameter file carries it,
    with no decimals (NEX_XI = 16): one given as a float (16.0) or as
    bytes (a zone of b'5') as its integer, an integer as given, and
    text (a zone of '5') as given, as it always was. _values has
    passed it as a whole number.
    '''
    return v if isinstance(v, str) else int(v)


## ---------------------------------------------------------------- models

def _grid(path_or_array, what):
    '''
    A model or surface as (values, axes), from an RSF path or from an
    (array, axes) pair; axes as (o, d, n) per RSF axis, axis 1 first.
    '''
    if isinstance(path_or_array, tuple):
        arr, axes = path_or_array
        return np.asarray(arr, dtype=np.float64), [tuple(a) for a in axes]
    from ..io import rsf
    f = rsf.open(path_or_array)
    with f:
        unit = str(f.header.get('unit', '')).strip('"').lower()
        if unit.startswith('km') or unit.startswith('g/'):
            raise Specfem3dError(f'{what}: {path_or_array} says unit={unit}; '
                                 f'this bridge takes m, m/s and kg/m^3 only')
        for i, a in enumerate(f.axes, start=1):
            if a.unit and a.unit.strip('"').lower() == 'km':
                raise Specfem3dError(f'{what}: axis {i} of {path_or_array} '
                                     f'is in km; the frame is in metres')
        arr  = np.array(f.array, dtype=np.float64)
        axes = [(a.o, a.d, a.n) for a in f.axes]
    return arr, axes


def _coords(ax):
    o, d, n = ax
    return o + d * np.arange(n)


def write_tomography(path, vp, vs, rho):
    '''
    The tomography file of the deck from three cubes on one grid. The
    spacing reads back as given (_num). A node is o + d * i, so each
    axis takes the decimals that hold every node of it to the rounding
    of that sum (_slack): one, as every deck had, on a grid at decimal
    origins and spacings, and more only when one cannot hold the grid
    (two at 12.25 m). The origin and the end in the header carry the
    decimals of their axis on the node lines. vp, vs and rho are
    written to one decimal.

    Args:
        path (str)  : the file to write
        vp   (tuple): (array [z, y, x] m/s, axes x, y, z) as _grid gives
        vs   (tuple): the same for vs
        rho  (tuple): the same for rho [kg/m^3]

    Returns:
        dict: points, and the min and max of each field.
    '''
    (a_p, ax), (a_s, ax_s), (a_r, ax_r) = vp, vs, rho
    if not (ax == ax_s == ax_r):
        raise Specfem3dError(f'vp, vs and rho are on different grids: '
                             f'{ax}, {ax_s}, {ax_r}')
    x, y, z = (_coords(a) for a in ax)
    lo = [float(a.min()) for a in (a_p, a_s, a_r)]
    hi = [float(a.max()) for a in (a_p, a_s, a_r)]
    X, Y = np.meshgrid(x, y)
    nds  = [_decimals(c, 1, tol=_slack(c)) for c in (x, y, z)]
    fmt  = ' '.join('%%.%df' % nd for nd in nds) + ' %.1f %.1f %.1f'
    with open(path, 'w') as f:
        f.write(' '.join('%.*f' % (nd, c[i]) for i in (0, -1) for nd, c in zip(nds, (x, y, z))) + '\n')
        f.write(' '.join(_num(a[1]) for a in ax) + '\n')
        f.write('%d %d %d\n' % (len(x), len(y), len(z)))
        f.write('%.1f %.1f %.1f %.1f %.1f %.1f\n' % (lo[0], hi[0], lo[1], hi[1], lo[2], hi[2]))
        for k, zk in enumerate(z):
            blk = np.column_stack([X.ravel(), Y.ravel(), np.full(X.size, zk),
                                   a_p[k].ravel(), a_s[k].ravel(), a_r[k].ravel()])
            np.savetxt(f, blk, fmt=fmt)
    return {'points': int(len(x) * len(y) * len(z)), 'vp': [lo[0], hi[0]],
            'vs': [lo[1], hi[1]], 'rho': [lo[2], hi[2]]}


## ---------------------------------------------------------------- checks

def _number(v, text=False):
    '''
    v as a float; NaN when it is not a number. Text is a number only
    when text is True: for a value the bridge writes as given or
    converts itself (pml_f0, the latitude and longitude of a station
    or a source position), as it always did. Elsewhere text would end
    in an error of python's own where the value is used.
    '''
    if isinstance(v, (str, bytes)) and not text:
        return math.nan
    try:
        return float(v)
    except (TypeError, ValueError, OverflowError):
        return math.nan


def _finite(*vals, text=False):
    '''every one of vals is a finite number (_number).'''
    return all(math.isfinite(_number(v, text)) for v in vals)


def _whole(v, lo=1, hi=math.inf):
    '''v is a whole number from lo to hi; a bool is not one.'''
    f = _number(v)
    return not isinstance(v, bool) and math.isfinite(f) and f == int(f) and lo <= f <= hi


def _limit(v):
    '''
    v can be a check limit: a number that is not NaN. A limit is only
    compared, so an infinite one can work, and so can an integer too
    large for a double; a NaN one switches its check off without a
    word, and text or None ends in an error of python's own. The
    survey mode tests its limits with it too.
    '''
    return isinstance(v, int) or not math.isnan(_number(v))


def _intable(v):
    '''v, a count the deck computes and writes as an integer, is one:
    not a product or a sum that overflowed a double.'''
    try:
        int(v)
    except (OverflowError, ValueError):
        return False
    return True


def _dyne(settings):
    '''
    The sentence refusing a unit moment that is finite in N m and is
    not in the dyne cm a CMTSOLUTION carries (DYNE_CM times it), or
    None.
    '''
    v = _number(settings.m0_unit)
    if math.isfinite(v) and not math.isfinite(v * DYNE_CM):
        return (f'Settings.m0_unit = {settings.m0_unit!r}: the unit moment [N m] in dyne cm '
                f'(times 1e7), as a CMTSOLUTION carries it, overflows a double')
    return None


def _values(mesh, frame, settings):
    '''
    The values of the mesh, the frame and the settings that the deck
    reads and that cannot work, each tested for what it must be, since
    a NaN fails every comparison: a length, a time or a frequency not
    finite, or not above zero where it divides or is divided; a count
    not a whole number of at least 1; a coordinate, an elevation or
    the unit moment of the stand-in CMTSOLUTION not finite; a limit
    that is NaN or not a number (_limit). Values that pass alone can
    still overflow together, and those that do are refused: t_rec or
    dt_sample over dt, more steps than a double holds; the unit moment
    in dyne cm (_dyne); and the counts the deck writes as integers
    from two that pass, NPROC (nproc_x times nproc_y) and the rows of
    the block (the sum of the rows per layer). What can work passes: a
    negative coordinate, a half duration of zero (a step), a C-PML of
    zero, a unit moment below zero, and an infinite limit. pml_m and
    pml_f0 are not read under Stacey, and f_unit and force_stf are
    read by the force runs alone (_run_values), so none of them is
    tested here.

    Args:
        mesh     (Mesh)    : the block
        frame    (Frame)   : the frame
        settings (Settings): run settings and check limits

    Returns:
        dict: the name of each value refused, to its sentence.
    '''
    def above(v):
        return _finite(v) and _number(v) > 0

    def least0(v):
        return _finite(v) and _number(v) >= 0

    def f0(v):
        ## the Par_file takes pml_f0 as given, so text that reads as a
        ## number is one, as it always was
        return _finite(v, text=True) and _number(v, True) >= 0

    def zone(v):
        ## geodesy reads the zone with int(), so text it reads is a zone
        if isinstance(v, (str, bytes)):
            try:
                v = int(v)
            except ValueError:
                return False
        return _whole(v, 1, 60)

    def levels(v):
        return isinstance(v, (list, tuple)) and _finite(*v)

    def counts(v):
        return isinstance(v, (list, tuple)) and all(_whole(e) for e in v)
    corner = 'the south-west corner of the block [m] must be finite'
    width  = 'the width of the block [m] must be finite and above zero'
    across = 'the elements across the block must be a whole number, at least 1'
    slices = 'the MPI slices must be a whole number, at least 1'
    m = {'x0':         (_finite, corner),
         'y0':         (_finite, corner),
         'lx':         (above,   width),
         'ly':         (above,   width),
         'nex_x':      (_whole,  across),
         'nex_y':      (_whole,  across),
         'z_bottom':   (_finite, 'the elevation of the block bottom [m] must be finite'),
         'interfaces': (levels,  'the inner interfaces must be a list of finite elevations [m]'),
         'layers':     (counts,  'the rows per layer must be a list of whole numbers, each at least 1'),
         'doublings':  (counts,  'the doubling rows must be a list of whole numbers, each at least 1'),
         'nproc_x':    (_whole,  slices),
         'nproc_y':    (_whole,  slices)}
    f = {'zone':       (zone,    'the UTM zone must be a whole number from 1 to 60'),
         'e0':         (_finite, 'the easting of the frame origin [m] must be finite'),
         'n0':         (_finite, 'the northing of the frame origin [m] must be finite')}
    s = {'dt':         (above,   'the solver time step [s] must be finite and above zero'),
         't_rec':      (above,   'the record length [s] must be finite and above zero'),
         'dt_sample':  (above,   'the output sample interval [s] must be finite and above zero'),
         'hdur':       (least0,  'the half duration [s] must be finite and not negative'),
         'm0_unit':    (_finite, 'the unit moment [N m] must be finite'),
         'pml_m':      (least0,  'the C-PML thickness [m] must be finite and not negative'),
         'pml_f0':     (f0,      'the C-PML reference frequency [Hz] must be finite and not negative'),
         'fmax':       (above,   'the highest frequency [Hz] must be finite and above zero'),
         'ppw_warn':   (_limit,  'the GLL points per wavelength that warn must be a number, not NaN'),
         'ppw_refuse': (_limit,  'the GLL points per wavelength that refuse must be a number, not NaN'),
         'cfl_warn':   (_limit,  'the Courant number that warns must be a number, not NaN'),
         'cfl_refuse': (_limit,  'the Courant number that refuses must be a number, not NaN')}
    unread = () if settings.absorbing == 'pml' else ('pml_m', 'pml_f0')
    out    = {}
    for obj, cls, rules in ((mesh, 'Mesh', m), (frame, 'Frame', f), (settings, 'Settings', s)):
        for name, (ok, must) in rules.items():
            v = getattr(obj, name)
            if name not in unread and not ok(v):
                out[name] = f'{cls}.{name} = {v!r}: {must}'
    ## the steps of the record and of a sample, each over a dt that passed
    for name, what in (('t_rec', 'the record length'), ('dt_sample', 'the output sample interval')):
        v = getattr(settings, name)
        if not {name, 'dt'} & out.keys() and not math.isfinite(_number(v) / _number(settings.dt)):
            out[name] = (f'Settings.{name} = {v!r}: {what} [s] in steps of dt = {settings.dt!r} s '
                         f'overflows a double')
    ## the counts the deck makes of two that passed and writes as
    ## integers: NPROC of the Par_files, nproc_x times nproc_y, and the
    ## rows of the region row of Mesh_Par_file, the sum of the rows per
    ## layer. the deck's own arithmetic, which int() refuses where it
    ## overflowed a double
    with np.errstate(over='ignore'):
        nproc = None if {'nproc_x', 'nproc_y'} & out.keys() else mesh.nproc_x * mesh.nproc_y
        rows  = None if 'layers' in out else sum(mesh.layers)
    if nproc is not None and not _intable(nproc):
        out['nproc'] = (f'Mesh.nproc_x = {mesh.nproc_x!r} and Mesh.nproc_y = {mesh.nproc_y!r}: their '
                        f'product, the MPI slices of the deck (NPROC), overflows a double')
    if rows is not None and not _intable(rows):
        out['layers'] = (f'Mesh.layers = {mesh.layers!r}: their sum, the element rows of the block, '
                         f'overflows a double')
    ## the unit moment in dyne cm; one refused above is not finite, and
    ## _dyne passes it
    why = _dyne(settings)
    if why:
        out['m0_unit'] = why
    return out


def _run_values(settings, force):
    '''
    The values of the settings that only the runs read, tested for
    what a run needs: for a moment run, the unit moment finite and not
    zero (import_position divides by it), and finite in the dyne cm
    its CMTSOLUTION carries (_dyne); for a force run, the unit force
    finite and not zero, and the source time function code a whole
    number. Below zero they work, divided back out on import.

    Args:
        settings (Settings): run settings
        force    (bool)    : the force runs, else the moment runs

    Returns:
        dict: the name of each value refused, to its sentence.
    '''
    def nonzero(v):
        return _finite(v) and _number(v) != 0

    def code(v):
        return _whole(v, -math.inf)
    if force:
        rules = {'f_unit':    (nonzero, 'the unit force [N] must be finite and not zero'),
                 'force_stf': (code,    'the source time function code of the force runs '
                                        'must be a whole number')}
    else:
        rules = {'m0_unit':   (nonzero, 'the unit moment [N m] must be finite and not zero')}
    out = {name: f'Settings.{name} = {getattr(settings, name)!r}: {must}'
           for name, (ok, must) in rules.items() if not ok(getattr(settings, name))}
    ## a unit moment refused above is not finite or zero, and _dyne
    ## passes it
    why = None if force else _dyne(settings)
    if why:
        out['m0_unit'] = why
    return out


def _position_refusals(q):
    '''the sentences refusing a source position whose latitude,
    longitude or depth is not a finite number.'''
    out = []
    if not _finite(q['lat'], q['lon'], text=True):
        out.append(f'source position {q["name"]} at lat = {q["lat"]!r}, lon = {q["lon"]!r}: '
                   f'its latitude and longitude [deg] must be finite')
    if not _finite(q['depth_km']):
        out.append(f'source position {q["name"]} at depth_km = {q["depth_km"]!r}: its depth '
                   f'[km] must be finite')
    return out


def _grids(model, top):
    '''
    The elevations of the topography and the origin and spacing of
    each axis of the model and of the topography, tested for being
    finite, since a NaN fails every comparison and the deck files
    carry them.

    Args:
        model (dict) : 'vp', 'vs', 'rho' as (array, axes)
        top   (tuple): topography (array [y, x], axes x, y)

    Returns:
        dict: 'top' for the elevations and '<field> <axis>' for an
        axis ('top x', 'vs z'), each refused, to its sentence.
    '''
    tz, tax = top
    out = {}
    nf  = ~np.isfinite(tz)
    if nf.any():
        j, i = (int(k) for k in np.argwhere(nf)[0])
        out['top'] = (f'the topography holds {int(nf.sum())} elevation(s) [m] that are not '
                      f'finite, the first {tz[j, i]} at x index {i}, y index {j}')
    for name, axes in (('top', tax), *((k, model[k][1]) for k in ('vp', 'vs', 'rho'))):
        what = 'the topography' if name == 'top' else name
        for a, ax in zip('xyz', axes):
            if not _finite(ax[0], ax[1]):
                out[f'{name} {a}'] = (f'the {a} axis of {what}, (o, d, n) = {tuple(ax)!r}: its '
                                      f'origin and spacing [m] must be finite')
    return out


def _bounds(mesh, frame, settings, off, tmin):
    '''
    The bounds of the Placement rule (sect. 4) that the values which
    passed give (off names those refused): x and y inside the block
    and outside its absorbing layer, along each axis whose corner,
    width, frame origin, zone and C-PML thickness passed; and the
    depth of a source below the surface and above the bottom
    absorbing layer, when z_bottom, the C-PML thickness and the
    lowest topography tmin [m] passed (None or NaN when it did not).

    Returns:
        tuple: lim ({axis: (lo, hi)} [m]), the frame's xy with a
        refused origin at 0, and the depth's (lo, hi) [m] or None.
    '''
    def ok(*names):
        return not any(n in off for n in names)
    pad  = settings.pml_m if settings.absorbing == 'pml' else 0.0
    lim  = {a: (o + pad, o + w - pad) for a, o, w in (('x', mesh.x0, mesh.lx), ('y', mesh.y0, mesh.ly))
            if ok(a + '0', 'l' + a, 'zone', 'pml_m', 'e0' if a == 'x' else 'n0')}
    ## a refused origin is not read: its axis is left out of lim
    fxy  = Frame(frame.zone, frame.e0 if ok('e0') else 0.0, frame.n0 if ok('n0') else 0.0,
                 frame.south).xy
    deep = (0.0, tmin - mesh.z_bottom - pad) if _finite(tmin) and ok('z_bottom', 'pml_m') else None
    return lim, fxy, deep


def _placed(q, lim, fxy, deep):
    '''
    The sentences refusing a source position that the bounds of
    _bounds refuse: outside lim along an axis of it, or at a depth
    outside deep. A coordinate that is not finite is not placed
    (_position_refusals refuses it).
    '''
    out = []
    if lim and _finite(q['lat'], q['lon'], text=True):
        x, y = fxy(q['lat'], q['lon'])
        if not all(lim[a][0] < float(v) < lim[a][1] for a, v in (('x', x), ('y', y)) if a in lim):
            out.append(f'source position {q["name"]} lies outside the block '
                       f'or inside its absorbing layer')
    if deep and _finite(q['depth_km']) and not deep[0] <= q['depth_km'] * 1e3 < deep[1]:
        out.append(f'source position {q["name"]} at depth '
                   f'{q["depth_km"]} km is above the surface or within '
                   f'the bottom absorbing layer')
    return out


def layer_table(mesh, top, model, settings):
    '''
    The element sizes, model extremes, resolution and Courant number
    of every layer.

    Args:
        mesh     (Mesh)    : the block
        top      (tuple)   : the topography (array [y, x], axes x, y)
        model    (dict)    : 'vp', 'vs' as (array [z, y, x], axes)
        settings (Settings): dt, fmax

    Returns:
        list: one dict per layer, bottom first.
    '''
    tz      = top[0]
    tmin    = float(tz.min())
    tmax    = float(tz.max())
    bounds  = [mesh.z_bottom] + list(mesh.interfaces)
    z       = _coords(model['vp'][1][2])
    base_x  = mesh.lx / mesh.nex_x
    base_y  = mesh.ly / mesh.nex_y
    rows    = []
    r0      = 0
    for k, nk in enumerate(mesh.layers):
        zb      = bounds[k]
        zt_lo   = mesh.interfaces[k] if k < len(mesh.interfaces) else tmin
        zt_hi   = mesh.interfaces[k] if k < len(mesh.interfaces) else tmax
        hz_min  = (zt_lo - zb) / nk
        hz_max  = (zt_hi - zb) / nk
        c_lo    = sum(1 for d in mesh.doublings if d >= r0 + 1)
        c_hi    = sum(1 for d in mesh.doublings if d >= r0 + nk)
        hh_max  = max(base_x, base_y) * 2 ** c_lo
        hh_min  = min(base_x, base_y) * 2 ** c_hi
        band    = (z >= zb - 1e-6) & (z <= zt_hi + 1e-6)
        if not band.any():
            band = np.argmin(np.abs(z - zb)) == np.arange(len(z))
        vs_min  = float(model['vs'][0][band].min())
        vp_max  = float(model['vp'][0][band].max())
        h_max   = max(hh_max, hz_max)
        h_min   = min(hh_min, hz_min)
        ppw     = vs_min * (NGLL - 1) / (settings.fmax * h_max)
        cfl     = vp_max * settings.dt / (GLL_GAP * h_min)
        rows.append({'layer': k + 1, 'rows': nk, 'z_bottom_m': zb,
                     'z_top_m': [zt_lo, zt_hi], 'h_horiz_m': [hh_min, hh_max],
                     'h_vert_m': [hz_min, hz_max], 'vs_min': vs_min,
                     'vp_max': vp_max, 'ppw': ppw, 'cfl': cfl,
                     't_min_s': h_max * settings.ppw_warn / ((NGLL - 1) * vs_min)})
        r0 += nk
    return rows


def check_deck(mesh, frame, settings, model, top, stations, positions=()):
    '''
    Every check of a deck before it is written: warnings returned,
    refusals raised together. A value of the mesh, the frame or the
    settings that cannot work (_values), an elevation of the
    topography or the origin or spacing of an axis of the model or the
    topography that is not finite (_grids), and a station or a source
    position whose coordinates are not finite, are refused naming
    them. A check that would read such a value is not made, and every
    other check is: the cover and the placement along x when y0 is
    refused, the order of the inner interfaces when z_bottom is, the
    Courant number of each layer when fmax is, the resolution when dt
    is, and both in every layer but the bottom one when z_bottom is;
    the cover along an axis of the topography or the model that is
    refused; the highest inner interface, the model top, a source's
    depth and the checks of the top layer when an elevation is; the
    start and the top of the model and every check per layer when its
    z axis is; a check per layer whose limit is refused; and the ratio
    vp/vs and every check per layer when vp, vs and rho are not on one
    grid (their axes or the shapes of their arrays differ), which is
    refused naming the three. The
    checks per layer are made only when no check of the geometry or
    the model refuses the deck, whose table would mislead. A value
    that only the runs read and that cannot work (_run_values: f_unit
    or force_stf for the force runs, a zero m0_unit for the moment
    runs) is not refused here: it warns, and write_source refuses the
    runs that read it. A step count above INT4 builds and warns,
    naming NSTEP, t_rec and dt (issue #329).

    Args:
        mesh      (Mesh)    : the block
        frame     (Frame)   : the frame
        settings  (Settings): run settings and check limits
        model     (dict)    : 'vp', 'vs', 'rho' as (array, axes)
        top       (tuple)   : topography (array [y, x], axes x, y)
        stations  (list)    : dicts with id, lat, lon
        positions (list)    : dicts with name, lat, lon, depth_km

    Returns:
        dict: 'layers' (layer_table), 'warnings' (list of str).
    '''
    off  = {**_values(mesh, frame, settings), **_grids(model, top)}
    bad  = list(off.values())
    ## a value only the runs read warns, and write_source refuses the
    ## runs that read it
    warn = [f'{why}; write_source refuses the {runs} runs'
            for force, runs in ((False, 'moment'), (True, 'force'))
            for name, why in _run_values(settings, force).items() if name not in off]

    def ok(*names):
        return not any(n in off for n in names)

    def grid_ok(a):
        '''the model's axis a passed, in vp, vs and rho'''
        return ok(*(f'{n} {a}' for n in ('vp', 'vs', 'rho')))

    def seq(*vals):
        return all(isinstance(v, (list, tuple)) for v in vals)
    ## the block along each axis whose corner and width passed
    box = {a: (o, o + w) for a, o, w in (('x', mesh.x0, mesh.lx), ('y', mesh.y0, mesh.ly))
           if ok(a + '0', 'l' + a)}

    def short(g):
        '''a grid {axis: coordinates} falls short of the block along an axis of both'''
        return any(g[a][0] > lo + 1e-6 or g[a][-1] < hi - 1e-6 for a, (lo, hi) in box.items() if a in g)

    def spans(g, of=None):
        '''the span of g along each axis of box that the grid of (g by default) has'''
        return ', '.join(f'{a} {g[a][0]:.1f} to {g[a][-1]:.1f}' for a in box
                         if a in (g if of is None else of))
    ## the layers and the doublings
    if seq(mesh.layers, mesh.interfaces) and len(mesh.layers) != len(mesh.interfaces) + 1:
        bad.append(f'{len(mesh.layers)} layers for {len(mesh.interfaces)} '
                   f'inner interfaces; there is one layer more than inner '
                   f'interfaces')
    if seq(mesh.doublings) and len(mesh.doublings) > 2:
        bad.append(f'{len(mesh.doublings)} doublings; the mesher takes two')
    if ok('layers', 'doublings') and any(not 1 <= d < sum(mesh.layers) for d in mesh.doublings):
        bad.append(f'doublings {mesh.doublings} must be element rows inside '
                   f'the {sum(mesh.layers)} rows of the block')
    ## each slice holds whole elements, halved evenly at each doubling
    nfac = 2 ** len(mesh.doublings) if seq(mesh.doublings) else 0
    for ax, nex, npr in (('x', mesh.nex_x, mesh.nproc_x), ('y', mesh.nex_y, mesh.nproc_y)):
        if nfac and ok(f'nex_{ax}', f'nproc_{ax}') and nex % (nfac * npr):
            bad.append(f'nex_{ax}={nex} is not a multiple of {nfac * npr} '
                       f'({npr} slices, {len(mesh.doublings)} doublings)')
    ## the bottom and the inner interfaces rise strictly; a refused one
    ## is left out
    zs = (([mesh.z_bottom] if ok('z_bottom') else [])
          + (list(mesh.interfaces) if ok('interfaces') else []))
    if any(b <= a for a, b in zip(zs[:-1], zs[1:])):
        what = 'the bottom and interfaces' if ok('z_bottom') else 'the inner interfaces'
        bad.append(f'{what} {zs} must rise strictly')
    ## the topography covers the block and stays above the highest
    ## inner interface, or the bottom when there is none, along each
    ## axis and with elevations that passed
    tz, (tx, ty) = top
    tg = {a: _coords(t) for a, t in (('x', tx), ('y', ty)) if ok('top ' + a)}
    if short(tg):
        bad.append(f'the topography spans {spans(tg)} m; the block is {spans(box, tg)} m')
    if ok('interfaces', 'top') and (len(mesh.interfaces) or ok('z_bottom')):
        zt = mesh.interfaces[-1] if len(mesh.interfaces) else mesh.z_bottom
        if zt >= float(tz.min()):
            bad.append(f'the highest inner interface ({zt:.1f} m) reaches '
                       f'the lowest topography ({float(tz.min()):.1f} m)')
    ## the three cubes on one grid, as write_tomography writes them: the
    ## shapes of their arrays and each axis, by its n alone where an
    ## origin or a spacing is refused (_grids). vs and rho are read at
    ## vp's nodes only when they share it (issue #330)
    shapes = {k: np.shape(model[k][0]) for k in ('vp', 'vs', 'rho')}
    grids  = {k: [tuple(ax) if grid_ok(a) else ax[2] for a, ax in zip('xyz', model[k][1])]
              for k in ('vp', 'vs', 'rho')}
    one    = shapes['vp'] == shapes['vs'] == shapes['rho'] and grids['vp'] == grids['vs'] == grids['rho']
    if not one:
        bad.append('vp, vs and rho are on different grids: '
                   + '; '.join(f'{k} on the axes (o, d, n) {[tuple(ax) for ax in model[k][1]]} in an '
                               f'array of shape {shapes[k]}' for k in ('vp', 'vs', 'rho'))
                   + '; the three must share one grid')
    ## the model: SI, physical, and covering the block
    for name in ('vp', 'vs', 'rho'):
        a = model[name][0]
        if not np.isfinite(a).all():
            bad.append(f'{name} holds {int((~np.isfinite(a)).sum())} values '
                       f'that are not finite')
        elif a.min() <= 0:
            bad.append(f'{name} reaches {a.min():g}; vs = 0 (fluid) is not '
                       f'supported by this bridge, and every field must be '
                       f'positive')
    vp, vs = model['vp'][0], model['vs'][0]
    if np.isfinite(vp).all() and np.isfinite(vs).all() and vs.min() > 0:
        if vp.max() < 100.0 or vs.max() < 50.0:
            bad.append(f'vp reaches only {vp.max():g} and vs {vs.max():g}: '
                       f'km/s, not m/s; convert first')
        if model['rho'][0].max() < 100.0:
            bad.append(f'rho reaches only {model["rho"][0].max():g}: g/cm^3, '
                       f'not kg/m^3; convert first')
        r = vp / vs if one else None
        if r is not None and r.min() <= math.sqrt(4.0 / 3.0):
            bad.append(f'vp/vs falls to {r.min():.3f}, at or below sqrt(4/3) '
                       f'(a negative bulk modulus)')
    ## along each axis of the model that passed
    mg = {a: _coords(model['vp'][1][i]) for i, a in enumerate('xyz') if grid_ok(a)}
    if short(mg):
        bad.append(f'the model spans {spans(mg)} m, short of the block')
    mz = mg.get('z')
    if mz is not None and ok('z_bottom') and mz[0] > mesh.z_bottom + 1e-6:
        bad.append(f'the model starts at {mz[0]:.1f} m, above the block '
                   f'bottom {mesh.z_bottom:.1f} m')
    if mz is not None and ok('top') and mz[-1] < float(tz.max()):
        warn.append(f'the topography reaches {float(tz.max()):.1f} m, above '
                    f'the model top {mz[-1]:.1f} m: the points above take '
                    f'whatever the solver assigns outside its grid; extend '
                    f'the model to cover them')
    ## the table per layer reads the block and the model, not the time
    ## axes or the placement: a fault of either of the first stops it
    sound = len(bad) == len(off)
    ## the run's time axes
    if ok('dt', 't_rec') and settings.nstep < 1:
        bad.append(f'dt={settings.dt} and t_rec={settings.t_rec} give no time step')
    ## a step count above a four-byte integer builds with a warning: what
    ## the solver reads NSTEP into we haven't clarified yet (issue #329)
    elif ok('dt', 't_rec') and settings.nstep > INT4:
        warn.append(f'NSTEP = {settings.nstep}, the steps of t_rec = {settings.t_rec!r} s at '
                    f'dt = {settings.dt!r} s, written as NSTEP and NTSTEP_BETWEEN_OUTPUT_SEISMOS '
                    f'of both Par_files, is above 2^31 - 1 = {INT4}, the largest four-byte '
                    f'signed integer; whether xspecfem3D reads it into one we haven\'t clarified yet')
    if ok('dt', 'dt_sample') and (abs(settings.nsample * settings.dt - settings.dt_sample)
                                  > 1e-9 * settings.dt_sample):
        bad.append(f'dt_sample={settings.dt_sample} is not a multiple of '
                   f'dt={settings.dt}')
    if settings.absorbing not in ('pml', 'stacey'):
        bad.append(f'absorbing={settings.absorbing!r}: pml or stacey')
    ## stations and sources inside the block, outside the absorbing layer,
    ## along each axis whose bounds passed: x reads e0, y reads n0, both
    ## the zone and pml_m; and a source's depth, which reads z_bottom,
    ## pml_m and the elevations. a coordinate that is not finite is
    ## refused as such
    lim, fxy, deep = _bounds(mesh, frame, settings, off, tz.min() if ok('top') else None)

    def inside(x, y):
        return all(lim[a][0] < v < lim[a][1] for a, v in (('x', x), ('y', y)) if a in lim)
    if stations:
        nf = [s for s in stations if not _finite(s['lat'], s['lon'], text=True)]
        st = [s for s in stations if _finite(s['lat'], s['lon'], text=True)]
        if nf:
            bad.append(f'{len(nf)} station(s) with a latitude or longitude that is '
                       f'not finite: ' + ', '.join(f'{s["id"]} at lat = {s["lat"]!r}, '
                                                   f'lon = {s["lon"]!r}' for s in nf[:5]))
        if lim and st:
            sx, sy = fxy(np.array([s['lat'] for s in st]), np.array([s['lon'] for s in st]))
            out = [s['id'] for s, x, y in zip(st, sx, sy) if not inside(x, y)]
            if out:
                bad.append(f'{len(out)} station(s) outside the block or inside '
                           f'its absorbing layer: {", ".join(out[:5])}')
    for q in positions:
        bad += _position_refusals(q) + _placed(q, lim, fxy, deep)
    ## resolution and stability per layer, of a sound block and model. a
    ## refused value leaves out what reads it: a width, a count, the
    ## inner interfaces, the layers, the doublings or the model's z axis
    ## every layer; z_bottom the bottom layer; the elevations the top
    ## layer; fmax the resolution; dt the Courant number; a limit its
    ## own check. the table takes a refused z_bottom, fmax, dt or
    ## ppw_warn as NaN
    layers = []
    if sound and grid_ok('z') and ok('lx', 'ly', 'nex_x', 'nex_y', 'interfaces', 'layers', 'doublings'):
        layers = layer_table(replace(mesh, z_bottom=mesh.z_bottom if ok('z_bottom') else math.nan),
                             top, model,
                             replace(settings, dt=settings.dt if ok('dt') else math.nan,
                                     fmax=settings.fmax if ok('fmax') else math.nan,
                                     ppw_warn=settings.ppw_warn if ok('ppw_warn') else math.nan))
        for r in layers:
            if r['layer'] == 1 and not ok('z_bottom'):
                continue
            if r['layer'] == len(layers) and not ok('top'):
                continue
            tag = f'layer {r["layer"]} ({r["z_bottom_m"]:.0f} to {r["z_top_m"][1]:.0f} m)'
            if ok('fmax', 'ppw_refuse') and r['ppw'] < settings.ppw_refuse:
                bad.append(f'{tag}: {r["ppw"]:.2f} GLL points per shortest S '
                           f'wavelength at {settings.fmax} Hz, below '
                           f'{settings.ppw_refuse}; refine the layer or lower fmax')
            elif ok('fmax', 'ppw_warn') and r['ppw'] < settings.ppw_warn:
                warn.append(f'{tag}: {r["ppw"]:.2f} GLL points per shortest '
                            f'S wavelength at {settings.fmax} Hz, below '
                            f'{settings.ppw_warn}')
            if ok('dt', 'cfl_refuse') and r['cfl'] > settings.cfl_refuse:
                bad.append(f'{tag}: Courant number {r["cfl"]:.3f} above '
                           f'{settings.cfl_refuse}; lower dt')
            elif ok('dt', 'cfl_warn') and r['cfl'] > settings.cfl_warn:
                warn.append(f'{tag}: Courant number {r["cfl"]:.3f} above '
                            f'{settings.cfl_warn}')
    if bad:
        raise Specfem3dError('the deck is refused:\n  ' + '\n  '.join(bad))
    return {'layers': layers, 'warnings': warn}


## ---------------------------------------------------------------- deck files

def patch_keys(text, values, what):
    '''
    Set KEY = value lines of a SPECFEM parameter file, keeping any
    trailing comment; a key found other than once is refused.

    Args:
        text   (str) : the template text
        values (dict): key to value (written with str())
        what   (str) : the template's name, for the message

    Returns:
        str: the patched text.
    '''
    miss = []
    for k, v in values.items():
        text, n = re.subn(r'^(%s\s*=\s*)\S+' % re.escape(k),
                          lambda m, v=v: m.group(1) + str(v), text, flags=re.M)
        if n != 1:
            miss.append(f'{k} ({n} times)')
    if miss:
        raise Specfem3dError(f'{what}: keys not found exactly once: '
                             f'{", ".join(miss)}; the template is not of the '
                             f'version this bridge was built for')
    return text


def replace_block(text, key, lines, what):
    '''
    Set a count key (NMATERIALS, NREGIONS) and replace the rows that
    follow it with ours.

    Args:
        text  (str) : the template text
        key   (str) : the count key
        lines (list): the rows to write after it
        what  (str) : the template's name, for the message

    Returns:
        str: the patched text.
    '''
    out = text.splitlines(keepends=True)
    hit = [i for i, l in enumerate(out) if re.match(r'^%s\s*=' % re.escape(key), l)]
    if len(hit) != 1:
        raise Specfem3dError(f'{what}: {key} found {len(hit)} times')
    i   = hit[0]
    m   = re.match(r'^(%s\s*=\s*)(\d+)' % re.escape(key), out[i])
    if not m:
        raise Specfem3dError(f'{what}: {key} carries no count')
    old = int(m.group(2))
    out[i] = m.group(1) + str(len(lines)) + out[i][m.end():]
    ## the old rows are the next old lines that are neither blank nor
    ## comment; ours take the place of the first, comments stay put
    rows = []
    j    = i + 1
    while len(rows) < old and j < len(out):
        s = out[j].strip()
        if s and not s.startswith('#'):
            rows.append(j)
        j += 1
    if len(rows) < old:
        raise Specfem3dError(f'{what}: {key} = {old} but only {len(rows)} rows follow')
    new = [l + '\n' for l in lines]
    if not rows:
        out[i + 1:i + 1] = new
    else:
        for j in reversed(rows[1:]):
            del out[j]
        out[rows[0]:rows[0] + 1] = new
    return ''.join(out)


def mesh_par(template, mesh, settings, zone):
    '''
    The Mesh_Par_file text: the template with the block's keys. The
    near corners and the absorbing-layer thickness read back as given
    (_num); the far corners, x0 + lx and y0 + ly, and the depth,
    -z_bottom / 1000, are held to the rounding of that arithmetic
    (_slack). Each keeps the d0 suffix it always had. The counts and
    the zone are written as integers, a whole float among them (_int).
    '''
    nz  = sum(mesh.layers)
    nzd = list(mesh.doublings) + [0] * (2 - len(mesh.doublings))
    pml = _num(settings.pml_m if settings.absorbing == 'pml' else 0.0) + 'd0'
    x1  = mesh.x0 + mesh.lx
    y1  = mesh.y0 + mesh.ly
    km  = -mesh.z_bottom / 1e3
    s = patch_keys(template, {
        'LATITUDE_MIN': _num(mesh.y0) + 'd0',
        'LATITUDE_MAX': _num(y1, tol=_slack(mesh.y0, mesh.ly, y1)) + 'd0',
        'LONGITUDE_MIN': _num(mesh.x0) + 'd0',
        'LONGITUDE_MAX': _num(x1, tol=_slack(mesh.x0, mesh.lx, x1)) + 'd0',
        'DEPTH_BLOCK_KM': _num(km, tol=_slack(km)) + 'd0', 'UTM_PROJECTION_ZONE': _int(zone),
        'SUPPRESS_UTM_PROJECTION': '.true.',
        'INTERFACES_FILE': 'interfaces.dat', 'NEX_XI': _int(mesh.nex_x), 'NEX_ETA': _int(mesh.nex_y),
        'NPROC_XI': _int(mesh.nproc_x), 'NPROC_ETA': _int(mesh.nproc_y), 'USE_REGULAR_MESH': '.false.',
        'NDOUBLINGS': len(mesh.doublings), 'NZ_DOUBLING_1': _int(nzd[0]), 'NZ_DOUBLING_2': _int(nzd[1]),
        'LOCAL_PATH': './OUTPUT_FILES/DATABASES_MPI', 'THICKNESS_OF_X_PML': pml,
        'THICKNESS_OF_Y_PML': pml, 'THICKNESS_OF_Z_PML': pml}, 'Mesh_Par_file')
    s = replace_block(s, 'NMATERIALS', ['-1 tomography elastic tomography_model.xyz 0 2'], 'Mesh_Par_file')
    s = replace_block(s, 'NREGIONS', ['1  %d  1  %d  1  %d  -1' % (mesh.nex_x, mesh.nex_y, nz)], 'Mesh_Par_file')
    return s


def write_interfaces(d, mesh, top):
    '''
    interfaces.dat and its surface files: the flat inner interfaces
    on a 2 by 2 grid over the block, the topography on its own grid,
    x fastest, then the element rows per layer. The corner and spacing
    of each grid and the elevation of a flat interface read back as
    given (_num). An elevation of the topography is written to the
    centimeter when two decimals hold it as a four-byte float, the
    precision of an RSF file, and otherwise with the fewest decimals
    that do, so relief finer than a centimeter is kept.
    '''
    tz, (tx, ty) = top
    rows = ['# written by gabbro.bridge.specfem3d: interfaces bottom first',
            ' %d' % (len(mesh.interfaces) + 1)]
    for k, z in enumerate(mesh.interfaces):
        fn = 'interface_%d.dat' % (k + 1)
        Path(d, fn).write_text('%s\n' % _num(z) * 4)
        rows += [' .true. 2 2 ' + ' '.join(_num(v) for v in (mesh.x0, mesh.y0, mesh.lx, mesh.ly)), ' ' + fn]
    elev = []
    for v in tz.ravel():
        nd = 2
        while math.isfinite(v) and np.float32(float('%.*f' % (nd, v))) != np.float32(v):
            nd += 1
        elev.append('%.*f\n' % (nd, v))
    Path(d, 'interface_top.dat').write_text(''.join(elev))
    rows += [' .true. %d %d ' % (tx[2], ty[2]) + ' '.join(_num(v) for v in (tx[0], ty[0], tx[1], ty[1])),
             ' interface_top.dat', '# element rows per layer, bottom first']
    rows += [' %d' % n for n in mesh.layers]
    Path(d, 'interfaces.dat').write_text('\n'.join(rows) + '\n')


def par_file(template, settings, nproc, force, zone):
    '''the Par_file text of the moment-tensor runs or the force runs; NPROC
    and the zone as integers, a whole float among them (_int).'''
    pml  = settings.absorbing == 'pml'
    vals = {'NPROC': _int(nproc), 'NSTEP': settings.nstep, 'DT': _num(settings.dt, 6),
            'NGNOD': 8, 'MODEL': 'tomo', 'TOMOGRAPHY_PATH': './DATA/tomo_files/',
            'TOPOGRAPHY': '.false.', 'ATTENUATION': '.false.',
            'PML_CONDITIONS': '.true.' if pml else '.false.',
            'STACEY_ABSORBING_CONDITIONS': '.false.' if pml else '.true.',
            'STACEY_INSTEAD_OF_FREE_SURFACE': '.false.', 'UTM_PROJECTION_ZONE': _int(zone),
            'SUPPRESS_UTM_PROJECTION': '.true.',
            'USE_SOURCES_RECEIVERS_Z': '.false.', 'USE_FORCE_POINT_SOURCE': '.true.' if force else '.false.',
            'USE_RICKER_TIME_FUNCTION': '.false.', 'USE_EXTERNAL_SOURCE_FILE': '.false.',
            'PRINT_SOURCE_TIME_FUNCTION': '.true.', 'NTSTEP_BETWEEN_OUTPUT_SEISMOS': settings.nstep,
            'NTSTEP_BETWEEN_OUTPUT_SAMPLE': settings.nsample, 'NTSTEP_BETWEEN_OUTPUT_INFO': 4000,
            'SAVE_SEISMOGRAMS_DISPLACEMENT': '.true.', 'SAVE_SEISMOGRAMS_VELOCITY': '.false.',
            'SAVE_SEISMOGRAMS_ACCELERATION': '.false.', 'SAVE_SEISMOGRAMS_PRESSURE': '.false.',
            'USE_BINARY_FOR_SEISMOGRAMS': '.false.', 'SAVE_ALL_SEISMOS_IN_ONE_FILE': '.false.',
            'WRITE_SEISMOGRAMS_BY_MAIN': '.false.', 'SU_FORMAT': '.false.', 'SAVE_MESH_FILES': '.false.',
            'LOCAL_PATH': './OUTPUT_FILES/DATABASES_MPI', 'GPU_MODE': '.true.' if settings.gpu else '.false.',
            'MOVIE_SURFACE': '.false.', 'MOVIE_VOLUME': '.false.', 'CREATE_SHAKEMAP': '.false.'}
    if pml:
        vals['f0_FOR_PML'] = settings.pml_f0
    vals.update(settings.par)
    return patch_keys(template, vals, 'Par_file')


def write_stations(d, stations, frame, network):
    '''
    STATIONS in the frame and station_map.csv, the code of each
    station and its id, latitude, longitude and frame position.

    Returns:
        int: the number of stations.
    '''
    sx, sy = frame.xy(np.array([s['lat'] for s in stations]),
                      np.array([s['lon'] for s in stations]))
    with open(Path(d, 'STATIONS'), 'w') as f, open(Path(d, 'station_map.csv'), 'w') as g:
        g.write('code,id,lat,lon,x_km,y_km\n')
        for i, s in enumerate(stations):
            code = 'S%04d' % (i + 1)
            f.write('%s %s %.3f %.3f 0.0 0.0\n' % (code, network, sy[i], sx[i]))
            g.write('%s,%s,%s,%s,%.4f,%.4f\n' % (code, s['id'], s['lat'], s['lon'],
                                                sx[i] / 1e3, sy[i] / 1e3))
    return len(stations)


def write_cmt(path, settings, x, y, depth_km, elem):
    '''CMTSOLUTION of one unit moment-tensor element at frame x, y [m].'''
    m = {e: 0.0 for e in MOMENTS}
    m[elem] = settings.m0_unit * DYNE_CM
    rows = ['PDE %s 0.0 0.0 %s 0.0 0.0 %s' % (settings.event_time, _num(depth_km, 3), elem),
            'event name:      %s' % elem, 'time shift:      0.0000',
            'half duration:   %s' % _num(settings.hdur, 4), 'latorUTM:        %.3f' % y,
            'longorUTM:       %.3f' % x, 'depth:           %s' % _num(depth_km, 4)]
    ## the moment in dyne cm is a product: held to its rounding
    rows += ['%s:%s%s' % (e, ' ' * (13 - len(e)), _num(m[e], 6, 'e', tol=_slack(m[e]))) for e in MOMENTS]
    Path(path).write_text('\n'.join(rows) + '\n')


def write_force(path, settings, x, y, depth_km, comp):
    '''FORCESOLUTION of one unit force along comp at frame x, y [m].'''
    e, n, u = FORCES[comp]
    rows = ['FORCE  001', 'time shift:     0.0000', 'hdurorf0:       %s' % _num(settings.hdur, 4),
            'latorUTM:       %.3f' % y, 'longorUTM:      %.3f' % x,
            'depth:          %s' % _num(depth_km, 4),
            'source time function:            %d' % settings.force_stf,
            'factor force source:             %s' % _num(settings.f_unit, 3, 'e'),
            'component dir vect source E:     %.1f' % e,
            'component dir vect source N:     %.1f' % n,
            'component dir vect source Z_UP:  %.1f' % u]
    Path(path).write_text('\n'.join(rows) + '\n')


def _json_text(v):
    '''
    v as deck.json records it, RFC 8259 json: a float that is not
    finite as the text that names it (NONFIN), through dicts, lists
    and tuples; every other value as it is.
    '''
    if isinstance(v, dict):
        return {k: _json_text(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_json_text(x) for x in v]
    if isinstance(v, float) and not math.isfinite(v):
        return NONFIN[0] if math.isnan(v) else NONFIN[1 if v > 0 else 2]
    return v


def _json_dumps(v, default):
    '''the text of deck.json: v as _json_text records it, a value json
    does not take through default and then _json_text.'''
    return json.dumps(_json_text(v), indent=1, allow_nan=False,
                      default=lambda o: _json_text(default(o))) + '\n'


def _json_number(v):
    '''
    v of deck.json where a number is expected, read back: the text of
    a float that is not finite (NONFIN) as that float, through dicts
    and lists.
    '''
    if isinstance(v, dict):
        return {k: _json_number(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_json_number(x) for x in v]
    return float(v) if isinstance(v, str) and v in NONFIN else v


def _numbers_of(cls, rec):
    '''the fields of a dataclass cls that deck.json records in rec,
    each read by _json_number but text and dicts.'''
    text = {f.name for f in fields(cls) if f.type in (str, dict)}
    return {k: v if k in text else _json_number(v) for k, v in rec.items()}


def _settings_of(d):
    '''the settings, mesh and frame a deck.json records.'''
    man = json.loads(Path(d, 'deck.json').read_text())
    if man.get('mode') == 'survey':
        raise Specfem3dError(f'{d} holds a survey (the spec\'s sect. 11), whose source is '
                             f'written with it; write_source writes the earthquake mode\'s '
                             f'runs')
    for part in ('checks', 'tomography'):
        if part in man:
            man[part] = _json_number(man[part])
    return (Settings(**_numbers_of(Settings, man['settings'])), Mesh(**_numbers_of(Mesh, man['mesh'])),
            Frame(**_numbers_of(Frame, man['frame'])), man)


def write_deck(root, vp, vs, rho, top, mesh, frame, settings, stations,
               par_template, mesh_par_template, positions=()):
    '''
    Check and write the deck of one model: the tomography file, the
    mesher files, STATIONS and its map, the two Par_files, and
    deck.json, which records every input and the checks, a float that
    is not finite as the text NaN, Infinity or -Infinity (_json_text).
    The checks and the templates' keys come before any file is
    written: a refused deck writes nothing, and a folder that held a
    deck keeps every byte.

    Args:
        root              (str)     : the deck folder (DATA/ and
                                      OUTPUT_FILES/ go inside it)
        vp, vs, rho       (str)     : RSF cubes, n1 = x, n2 = y, n3 = z
                                      (elevation, up), m, m/s, kg/m^3;
                                      or (array [z, y, x], axes) pairs
        top               (str)     : RSF topography, n1 = x, n2 = y, m
        mesh              (Mesh)    : the block
        frame             (Frame)   : the frame of x and y
        settings          (Settings): run settings and check limits
        stations          (list)    : dicts with id (net.sta.loc), lat, lon
        par_template      (str)     : the installation's Par_file
        mesh_par_template (str)     : a Mesh_Par_file of the installation
        positions         (list)    : source positions to check now

    Returns:
        dict: the manifest written to deck.json.
    '''
    t0    = time.time()
    model = {'vp': _grid(vp, 'vp'), 'vs': _grid(vs, 'vs'), 'rho': _grid(rho, 'rho')}
    for k, (a, ax) in model.items():
        if len(ax) != 3:
            raise Specfem3dError(f'{k} has {len(ax)} axes; a model is n1 = x, '
                                 f'n2 = y, n3 = z')
    tz, tax = _grid(top, 'topography')
    tgrid = (tz.reshape(tax[1][2], tax[0][2]), tax[:2])
    rep   = check_deck(mesh, frame, settings, model, tgrid, stations, positions)
    ## the templates read and patched before any file is written: one
    ## that cannot be read, as in the survey mode, or that misses a key
    ## is refused with the folder as it was (#466)
    txt, bad = {}, []
    for name, path in (('mesh_par_template', mesh_par_template), ('par_template', par_template)):
        try:
            txt[name] = Path(path).read_text()
        except (OSError, TypeError, UnicodeDecodeError) as exc:
            bad.append(f'{name} ({path}): cannot be read ({exc})')
    if bad:
        raise Specfem3dError('; '.join(bad))
    nproc = mesh.nproc_x * mesh.nproc_y
    mtext = mesh_par(txt['mesh_par_template'], mesh, settings, frame.zone)
    ptext = txt['par_template']
    texts = {'meshfem3D_files/Mesh_Par_file': mtext,
             'Par_file':                      par_file(ptext, settings, nproc, False, frame.zone),
             'Par_file.force':                par_file(ptext, settings, nproc, True, frame.zone)}
    root  = Path(root)
    dd    = root / 'DATA'
    for sub in (dd / 'tomo_files', dd / 'meshfem3D_files', root / 'OUTPUT_FILES' / 'DATABASES_MPI'):
        sub.mkdir(parents=True, exist_ok=True)
    tomo  = write_tomography(dd / 'tomo_files' / 'tomography_model.xyz',
                             model['vp'], model['vs'], model['rho'])
    write_interfaces(dd / 'meshfem3D_files', mesh, tgrid)
    for rel, text in texts.items():
        (dd / rel).write_text(text)
    nsta  = write_stations(dd, stations, frame, settings.network)
    ## the mesher reads a source file, so one stands in until the runs
    write_cmt(dd / 'CMTSOLUTION', settings, 0.5 * mesh.lx + mesh.x0,
              0.5 * mesh.ly + mesh.y0, 1.0, 'Mrr')
    from .. import __version__
    man = {'written': time.strftime('%Y-%m-%d %H:%M %Z'), 'gabbro': __version__,
           'settings': asdict(settings), 'mesh': asdict(mesh), 'frame': asdict(frame),
           'inputs': {'vp': str(vp) if not isinstance(vp, tuple) else 'array',
                      'vs': str(vs) if not isinstance(vs, tuple) else 'array',
                      'rho': str(rho) if not isinstance(rho, tuple) else 'array',
                      'top': str(top) if not isinstance(top, tuple) else 'array',
                      'par_template': str(par_template),
                      'mesh_par_template': str(mesh_par_template)},
           'stations': nsta, 'tomography': tomo, 'checks': rep,
           'conventions': 'docs/specs/specfem3d-bridge-v1.md',
           'seconds': round(time.time() - t0, 1)}
    (root / 'deck.json').write_text(_json_dumps(man, float))
    return man


def write_source(root, position, source, runs='runs'):
    '''
    The run folder of one unit source at one position: its Par_file,
    STATIONS and source file, with the deck's databases linked in. A
    position whose latitude, longitude or depth is not finite is
    refused, and so is a value of the deck's frame or settings that
    this run's source file takes and that cannot work: the zone, the
    frame origin and the half duration (_values), and the unit moment
    of a moment run or the unit force and source time function code
    of a force run (_run_values). A deck.json of before issue #191,
    or one edited by hand, can hold one, and check_deck only warns of
    the run values. A position the Placement rule refuses, outside
    the block or inside its absorbing layer, above the surface or
    within the bottom absorbing layer, is refused as check_deck
    refuses it (_bounds, _placed): with the block, the frame and the
    settings of deck.json and the lowest topography its checks record
    (the top layer's z_top_m). A value the placement reads and that
    cannot work is refused naming it, as check_deck refuses it: the
    corner, a width, z_bottom, pml_m under a C-PML, the kind of
    absorbing layer, and a lowest topography recorded that is not
    finite. A bound that reads such a value is left out and the others
    are checked, as in check_deck, and a deck.json whose checks record
    no topography leaves the depth out. Every reason is given at once,
    before anything is written; a value the run does not read is not
    tested.

    Args:
        root     (str) : the deck folder of write_deck
        position (dict): name, lat, lon, depth_km
        source   (str) : one of SOURCES
        runs     (str) : the folder of run folders, inside root

    Returns:
        Path: the run folder.
    '''
    if source not in SOURCES:
        raise Specfem3dError(f'source {source!r} is not one of {", ".join(SOURCES)}')
    settings, mesh, frame, man = _settings_of(root)
    force = source in FORCES
    off   = _values(mesh, frame, settings)
    ## the values the run's source file takes, then those the placement
    ## reads: the block, its bottom, the C-PML and its thickness
    bad   = [off[k] for k in ('zone', 'e0', 'n0', 'hdur', 'x0', 'y0', 'lx', 'ly', 'z_bottom', 'pml_m')
             if k in off]
    if settings.absorbing not in ('pml', 'stacey'):
        bad.append(f'absorbing={settings.absorbing!r}: pml or stacey')
    bad  += list(_run_values(settings, force).values()) + _position_refusals(position)
    ## the lowest topography the deck's checks record; a deck.json that
    ## records none leaves the depth out
    try:
        tmin = man['checks']['layers'][-1]['z_top_m'][0]
    except (KeyError, IndexError, TypeError):
        tmin = None
    if tmin is not None and not _finite(tmin):
        bad.append(f'deck.json records the lowest topography (z_top_m of the top layer in its checks) '
                   f'as {tmin!r}: an elevation [m] must be finite')
    bad  += _placed(position, *_bounds(mesh, frame, settings, off, tmin))
    if bad:
        raise Specfem3dError(f'the run of {source} at {position["name"]} is refused:\n  '
                             + '\n  '.join(bad))
    root  = Path(root).resolve()
    run   = root / runs / f'{position["name"]}_{source}'
    (run / 'DATA').mkdir(parents=True, exist_ok=True)
    (run / 'OUTPUT_FILES').mkdir(parents=True, exist_ok=True)
    shutil.copyfile(root / 'DATA' / ('Par_file.force' if force else 'Par_file'), run / 'DATA' / 'Par_file')
    shutil.copyfile(root / 'DATA' / 'STATIONS', run / 'DATA' / 'STATIONS')
    x, y  = frame.xy(position['lat'], position['lon'])
    if force:
        write_force(run / 'DATA' / 'FORCESOLUTION', settings, float(x), float(y), position['depth_km'], source)
    else:
        write_cmt(run / 'DATA' / 'CMTSOLUTION', settings, float(x), float(y), position['depth_km'], source)
    for name in ('DATABASES_MPI', 'values_from_mesher.h'):
        link = run / 'OUTPUT_FILES' / name
        if not os.path.lexists(link):
            os.symlink(root / 'OUTPUT_FILES' / name, link)
    return run


## ---------------------------------------------------------------- runs

def _run(cmd, cwd, env, log):
    with open(log, 'w') as f:
        return subprocess.call(cmd, cwd=cwd, env=env, stdout=f, stderr=subprocess.STDOUT)


def run_mesher(root, install):
    '''
    xmeshfem3D then xgenerate_databases in the deck folder; their logs
    go to OUTPUT_FILES/mesh.log and gendb.log, and mesh_done.json
    records the times.

    Returns:
        dict: what mesh_done.json records.
    '''
    root = Path(root)
    out  = root / 'OUTPUT_FILES'
    rec  = {'started': time.strftime('%Y-%m-%d %H:%M %Z')}
    for prog, log in (('xmeshfem3D', 'mesh.log'), ('xgenerate_databases', 'gendb.log')):
        t0 = time.time()
        rc = _run(install.command(prog), root, install.env, out / log)
        rec[prog] = round(time.time() - t0, 1)
        if rc:
            tail = (out / log).read_text(errors='replace').splitlines()[-10:]
            raise Specfem3dError(f'{prog} failed (exit {rc}) in {root}; the last '
                                 f'lines of {out / log}:\n' + '\n'.join(tail))
    if not any((out / 'DATABASES_MPI').iterdir()):
        raise Specfem3dError(f'{out / "DATABASES_MPI"} is empty after the mesher')
    (out / 'mesh_done.json').write_text(json.dumps(rec, indent=1) + '\n')
    return rec


def run_solver(run, install, retries=1, pause=10.0):
    '''
    xspecfem3D in one run folder; success is exit 0 and the solver's
    closing line in OUTPUT_FILES/output_solver.txt, recorded in
    OUTPUT_FILES/done. A run with done is not run again. A failure is
    retried after pause seconds (runs sharing one database folder can
    collide at their start).

    Returns:
        float: the solver's wall time [s], or 0 for a run already done.
    '''
    run  = Path(run)
    done = run / 'OUTPUT_FILES' / 'done'
    if done.exists():
        return 0.0
    for attempt in range(retries + 1):
        t0 = time.time()
        rc = _run(install.command('xspecfem3D'), run, install.env, run / 'OUTPUT_FILES' / 'solver.log')
        wall = time.time() - t0
        txt  = run / 'OUTPUT_FILES' / 'output_solver.txt'
        if rc == 0 and txt.exists() and SOLVED in txt.read_text(errors='replace'):
            done.write_text('%.0f s\n' % wall)
            return wall
        if attempt < retries:
            time.sleep(pause)
    tail = (run / 'OUTPUT_FILES' / 'solver.log').read_text(errors='replace').splitlines()[-10:]
    raise Specfem3dError(f'xspecfem3D failed in {run} (exit {rc}); the last '
                         f'lines of solver.log:\n' + '\n'.join(tail))


## ---------------------------------------------------------------- import

def read_semd(path):
    '''time [s] and samples of one ASCII seismogram of the solver.'''
    a = np.loadtxt(path, dtype=np.float64)
    if a.ndim != 2 or a.shape[1] != 2:
        raise Specfem3dError(f'{path} is not two columns of time and sample')
    return a[:, 0], a[:, 1]


def read_station_map(path):
    '''the rows of a station_map.csv: code, id, lat, lon.'''
    with open(path) as f:
        return [{'code': r['code'], 'id': r['id'], 'lat': float(r['lat']),
                 'lon': float(r['lon'])} for r in csv.DictReader(f)]


def rotate_zrt(e, n, az):
    '''
    East and north into radial and transverse.

    Args:
        e, n (array): east and north samples
        az   (float): [deg] azimuth at the station toward the source

    Returns:
        tuple: radial (away from the source) and transverse (the
        radial turned 90 deg clockwise seen from above).
    '''
    s, c = math.sin(math.radians(az)), math.cos(math.radians(az))
    return -e * s - n * c, -e * c + n * s


def import_position(runs, position, station_map, out, settings=None,
                    network=None, m0_unit=None, f_unit=None,
                    sources=SOURCES, require_done=True):
    '''
    The Green's functions of one source position, from its run
    folders <runs>/<position>_<source>/OUTPUT_FILES, as one RSF cube:
    n1 = time, n2 = component (Z, R, T), n3 = source, n4 = station;
    displacement per unit moment [m/(N m)] or per unit force [m/N].

    Args:
        runs         (str)     : the folder of run folders
        position     (dict)    : name, lat, lon, depth_km
        station_map  (str)     : the station_map.csv of the deck
        out          (str)     : the RSF file to write (packed)
        settings     (Settings): network, m0_unit, f_unit (or give them
                                 one by one for a run with no deck)
        network      (str)     : the network code of the seismograms
        m0_unit      (float)   : [N m] the moment of each run
        f_unit       (float)   : [N] the force of each run
        sources      (tuple)   : the sources to read, in order
        require_done (bool)    : refuse a run with no done marker

    Returns:
        dict: the keys written to the header.
    '''
    from ..io import rsf
    net  = network or (settings.network if settings else None)
    m0u  = m0_unit or (settings.m0_unit if settings else None)
    fu   = f_unit or (settings.f_unit if settings else None)
    if net is None or m0u is None or (fu is None and any(s in FORCES for s in sources)):
        raise Specfem3dError('the network and the unit moment and force of '
                             'the runs are needed: pass settings= or '
                             'network=, m0_unit=, f_unit=')
    smap = read_station_map(station_map)
    dirs = [Path(runs) / f'{position["name"]}_{s}' for s in sources]
    miss = [str(d) for d in dirs if not d.is_dir()
            or (require_done and not (d / 'OUTPUT_FILES' / 'done').exists())]
    if miss:
        raise Specfem3dError(f'{len(miss)} run(s) missing or not done: '
                             f'{", ".join(miss[:3])}')
    az   = [geodesy.inverse(s['lat'], s['lon'], position['lat'], position['lon'])[1] for s in smap]
    ## every source's runs share one time axis; sources may differ (the
    ## force runs of a Heaviside start later than the moment runs)
    traces, axes_t = [], []
    for j, (src, d) in enumerate(zip(sources, dirs)):
        scale = fu if src in FORCES else m0u
        t_src, rows = None, []
        for i, s in enumerate(smap):
            comp = {}
            ## the solver names the channels X (east), Y (north), Z (up)
            for c, sc in (('E', 'X'), ('N', 'Y'), ('Z', 'Z')):
                f = sorted((d / 'OUTPUT_FILES').glob(f'{net}.{s["code"]}.??{sc}.semd'))
                if len(f) != 1:
                    raise Specfem3dError(f'{len(f)} {sc} seismograms of '
                                         f'{s["code"]} in {d}/OUTPUT_FILES')
                t, comp[c] = read_semd(f[0])
            if t_src is None:
                t_src = t
            elif len(t) != len(t_src) or np.abs(t - t_src).max() > 1e-6:
                raise Specfem3dError(f'{d}: {s["code"]} has another time axis '
                                     f'than the run\'s first seismogram')
            r, tt = rotate_zrt(comp['E'], comp['N'], az[i])
            rows.append(np.stack([comp['Z'], r, tt]) / scale)
        traces.append(rows)
        axes_t.append(t_src)
    ## one cube axis over the union of the records, at the common interval
    dts = [float(t[1] - t[0]) for t in axes_t]
    dt  = dts[0]
    t0  = min(float(t[0]) for t in axes_t)
    k0  = [int(round((float(t[0]) - t0) / dt)) for t in axes_t]
    bad = [src for src, t, k, d_ in zip(sources, axes_t, k0, dts)
           if abs(d_ - dt) > 1e-6 * dt or abs(float(t[0]) - t0 - k * dt) > 1e-3 * dt]
    if bad:
        raise Specfem3dError(f'the runs of {", ".join(bad)} are not on the '
                             f'first run\'s sample grid; import them apart')
    nt  = max(k + len(t) for k, t in zip(k0, axes_t))
    gf  = np.zeros((len(smap), len(sources), 3, nt), dtype=np.float32)
    for j, (rows, k, t) in enumerate(zip(traces, k0, axes_t)):
        n = len(t)
        for i, x in enumerate(rows):
            ## outside its own record a trace holds its edge samples
            gf[i, j, :, k:k + n] = x
            gf[i, j, :, :k] = x[:, :1]
            gf[i, j, :, k + n:] = x[:, -1:]
    keys = {'position': position['name'], 'src_lat': position['lat'],
            'src_lon': position['lon'], 'src_depth_km': position['depth_km'],
            'components': ','.join(COMPS), 'sources': ','.join(sources),
            'stations': ','.join(s['id'] for s in smap),
            'station_lat': ','.join(_num(s['lat'], 6) for s in smap),
            'station_lon': ','.join(_num(s['lon'], 6) for s in smap),
            'station_az': ','.join('%.9f' % a for a in az),
            'source_t0': ','.join(repr(float(t[0])) for t in axes_t),
            'source_dt': ','.join(repr(d_) for d_ in dts),
            'source_n': ','.join(str(len(t)) for t in axes_t),
            'source_k0': ','.join(str(k) for k in k0),
            'unit_moment': 'm/(N m)', 'unit_force': 'm/N',
            'convention': 'docs/specs/specfem3d-bridge-v1.md'}
    axes = [rsf.Axis(nt, dt, t0, 'time', 's'),
            rsf.Axis(3, 1.0, 0.0, 'component'), rsf.Axis(len(sources), 1.0, 0.0, 'source'),
            rsf.Axis(len(smap), 1.0, 0.0, 'station')]
    with rsf.create(out, axes=axes, keys=keys, pack=True) as w:
        w.array[:] = gf
    return keys

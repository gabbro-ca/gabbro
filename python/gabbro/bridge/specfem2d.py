# SPECFEM2D at arm's length: decks from RSF marine models, runs, and the seismograms back as RSF.
#
# Written by Ahmed M. Ahmed, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: derived from m8r_specfem2d (Ahmed M. Ahmed, CWP_CTEAM 826b28a and its pull requests 8 and 11), Apache-2.0, see third_party/m8r_specfem2d/MANIFEST.toml
# Algorithm:  after Ahmed (2026), m8r_specfem2d (sem_deck.py, sem_io.py,
#             its model readers, mfd_inputs.py), the author's own program;
#             the GLL spacing after Komatitsch and Tromp (1999),
#             Geophysical Journal International 139(3):806-822,
#             doi:10.1046/j.1365-246x.1999.00967.x; the stiffnesses
#             from Thomsen (1986), Geophysics 51(10):1954-1966,
#             doi:10.1190/1.1442051, rotated after Bond (1943), Bell
#             System Technical Journal 22(1):1-72.
# Notice:     m8r_specfem2d, Copyright 2026 Ahmed Ahmed; its LICENSE
#             and NOTICE are carried in third_party/m8r_specfem2d/.
'''
SPECFEM2D at arm's length: decks from RSF marine models, runs, and
the seismograms back as RSF.

SPECFEM2D is GPL-3.0, so gabbro never links, vendors or bundles it
(docs/design/dependency-policy.md). This module writes the files a
user's own installation reads, runs its two programs as separate
processes through a launcher, and reads their seismograms back. The
two deck files that carry SPECFEM2D's own text, Par_file and SOURCE,
are never written from scratch: the user's templates, from their
installation, are patched key by key, and a key a template does not
hold exactly once is refused, so a template of another version
fails loudly rather than silently.

The chain, each step usable alone (docs/specs/specfem2d-bridge-v1.md
states every convention):

    from gabbro.bridge import specfem2d as sf

    inst  = sf.Install.resolve()                   # SPECFEM2D_BIN, SPECFEM_LAUNCH
    sett  = sf.Settings(fpeak=10.0, nt=3000, dt=5e-4, hx=10.0, pad=400.0)
    decks = sf.write_deck('run1', vp='vp.rsf', vs='vs.rsf', rho='rho.rsf',
                          sou='sou.rsf', rec='rec.rsf', settings=sett,
                          interfaces='horizons.rsf',
                          par_template=..., source_template=...)
    sf.run_deck('run1', inst)                      # xmeshfem2D, xspecfem2D
    sf.import_run('run1', out='gathers.rsf', reccoord='reccoord.rsf')

import_run also reads a run this module did not write, given ztop,
the SPECFEM2D z of the free surface.

The deck is checked before any CPU is spent: SI units and the axis
order of every input, every value finite, a single-valued sea floor,
anisotropy constant within each layer, and per layer the GLL points
per minimum wavelength, the element aspect ratio and the solver
sub-steps per output sample. A check past its warning limit warns;
past its refusal limit the deck is refused, naming the layer, unless
Settings.resolution is False, which reports the same and builds.
'''
import io
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field, fields, replace
from pathlib import Path

import numpy as np

from . import specfem3d as _sf3

PROGRAMS      = ('xmeshfem2D', 'xspecfem2D')
COMPS         = ('p', 'vx', 'vz')
NGLL          = 5                                  # GLL points per element edge
GLL_GAP       = (1.0 - math.sqrt(3.0 / 7.0)) / 2.0 # smallest GLL spacing per element size
COURANT       = 0.5                                # the Courant number the time step is set by
SHOULDER      = 2.5                                # [x fpeak] the Ricker's high-frequency shoulder
N_TAPER       = 8                                  # column bands of the anisotropy taper in the pad
TOMO_MARGIN   = 10                                 # tomography rows kept above and below its layers
CONST_RTOL    = 1e-6                               # relative tolerance of "constant within a layer"
FACTOR_RICKER = '1.d9'                             # source amplitude of the solver's own Ricker
FACTOR_WAV    = '1.d0'                             # source amplitude of a wavelet injected verbatim
SOLVED        = ('Total number of time steps done', 'End of the simulation')
LENGTH_OK     = ('m', 'meter', 'meters', 'metre', 'metres', '')
BAD_UNITS     = ('km', 'km/s', 'g/cc', 'g/cm3', 'g/cm^3', 'ft', 'kft', 'ms')
Z_LABELS      = ('z', 'depth', 'z (m)', 'depth (m)')
X_LABELS      = ('x', 'distance', 'offset', 'x (m)', 'distance (m)')
NONFIN        = ('nan', 'inf', '-inf')             # deck.json's text of a float not finite
FLAG_TEXT     = {'true': True, 'yes': True, 'on': True, '1': True, 'false': False,
                 'no': False, 'off': False, '0': False}  # a flag given as text, any case
DATA_FILES    = ('Par_file', 'SOURCE', 'STATIONS', 'interfaces.dat', 'tomo_file.xyz',
                 'stf.txt')                        # every DATA/ file a deck can write


class Specfem2dError(ValueError):
    '''a deck, an installation or a run this module refuses.'''


def _stderr(msg):
    print(f'[specfem2d] {msg}', file=sys.stderr)


## ---------------------------------------------------------------- setup

@dataclass
class Install:
    '''
    A SPECFEM2D installation, resolved before anything runs.

    Args:
        bin_dir  (Path) : the folder holding xmeshfem2D and xspecfem2D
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
        The installation of bin_dir (default SPECFEM2D_BIN) and
        launcher (default SPECFEM_LAUNCH, else none), each checked.

        Args:
            bin_dir  (str) : the folder of xmeshfem2D and xspecfem2D
            launcher (str) : the launcher words, as a shell would split
            env      (dict): the environment (default os.environ)

        Returns:
            Install: the resolved installation.
        '''
        env  = dict(os.environ if env is None else env)
        bdir = bin_dir or env.get('SPECFEM2D_BIN')
        if not bdir:
            raise Specfem2dError('no SPECFEM2D installation: set SPECFEM2D_BIN '
                                 'to the folder holding xmeshfem2D and '
                                 'xspecfem2D, or pass bin_dir= (write_deck '
                                 'needs neither)')
        bdir = Path(bdir).expanduser()
        miss = [p for p in PROGRAMS if not os.access(bdir / p, os.X_OK)]
        if miss:
            raise Specfem2dError(f'{bdir} holds no executable '
                                 f'{", ".join(miss)}; SPECFEM2D_BIN must name '
                                 f'the bin folder of a built SPECFEM2D')
        words = shlex.split(launcher if launcher is not None
                            else env.get('SPECFEM_LAUNCH', ''))
        if words:
            first = words[0]
            found = (os.access(first, os.X_OK) if os.path.isabs(first)
                     else shutil.which(first, path=env.get('PATH')))
            if not found:
                raise Specfem2dError(f'the launcher {first!r} is neither an '
                                     f'executable path nor on PATH '
                                     f'({env.get("PATH") or "empty"}); give '
                                     f'SPECFEM_LAUNCH an absolute path or '
                                     f'load its module first')
        return cls(bin_dir=bdir, launcher=tuple(words), env=env)

    def command(self, program):
        '''the argument list that runs one of the two programs.'''
        return [*self.launcher, str(self.bin_dir / program)]


@dataclass
class Settings:
    '''
    What a deck computes and records, and the limits of its checks.
    write_deck and build refuse a value that cannot work (a NaN, an
    hx, dt or fpeak not above zero), in one sentence naming it. A
    number given as text, as a json file or a shell gives it ('20',
    '2.5', 'inf'), is read as the number it spells, an entry of rows
    too, and a flag (pml, resolution) given as text as the flag it
    spells (true or false, yes or no, on or off, 1 or 0, any case;
    other text is refused); deck.json records the number or the flag.

    Args:
        nt            (int)  : output samples (t = k dt, k < nt); taken
                               from wav= when one is given
        dt            (float): [s] output sample interval; from wav=
                               when one is given
        fpeak         (float): [Hz] the Ricker's peak frequency; with
                               wav= the spectral peak when not given
        hx            (float): [m] element width, dividing the model
        rows          (list) : element rows per layer, water first;
                               None for about one per hx of each
                               layer's largest thickness (build)
        pad           (float): [m] the absorbing pad; the solver's
                               pad is 2 ceil(pad / hx) elements
        pad_sem       (float): [m] the solver's pad, overriding that
        pml_elems     (int)  : C-PML thickness in elements (default
                               the outer half of the pad)
        pml           (bool) : C-PML; False for Stacey
        zbot          (float): [m] depth of the box's flat bottom
                               (default the model's last depth)
        factor        (str)  : the source amplitude, a Fortran literal
                               (default 1.d9 for the Ricker, 1.d0
                               for wav=); one not finite, or a flag,
                               is refused, and zero is zero, with a
                               warning
        courant       (float): the Courant number the step is set by
        resolution    (bool) : refuse past the refusal limits; False
                               reports them as warnings and builds
        ppw_warn      (float): GLL points per minimum wavelength that warn
        ppw_refuse    (float): GLL points per minimum wavelength that refuse
        aspect_warn   (float): element aspect ratio that warns
        aspect_refuse (float): element aspect ratio that refuses
        msub_warn     (int)  : solver steps per output sample that warn
        msub_refuse   (int)  : solver steps per output sample that refuse
        title         (str)  : the Par_file title
        seismos_every (int)  : solver steps between seismogram writes
        par           (dict) : further Par_file keys and values
    '''
    nt:            int   = None
    dt:            float = None
    fpeak:         float = None
    hx:            float = 10.0
    rows:          list  = None
    pad:           float = 0.0
    pad_sem:       float = None
    pml_elems:     int   = None
    pml:           bool  = True
    zbot:          float = None
    factor:        str   = None
    courant:       float = COURANT
    resolution:    bool  = True
    ppw_warn:      float = 5.0
    ppw_refuse:    float = 2.5
    aspect_warn:   float = 8.0
    aspect_refuse: float = 40.0
    msub_warn:     int   = 40
    msub_refuse:   int   = 200
    title:         str   = 'gabbro.bridge.specfem2d'
    seismos_every: int   = 20000
    par:           dict  = field(default_factory=dict)


def _number(v):
    '''v as a float, NaN when it is no number.'''
    try:
        return float(v)
    except (TypeError, ValueError):
        return float('nan')


def _spelled(v):
    '''v, or the number it spells when it is text, as python reads
    it: '20' as 20, '2.5' as 2.5, 'inf' as an infinity. text that
    spells no number is kept, for the checks to refuse.'''
    if not isinstance(v, str):
        return v
    for kind in (int, float):
        try:
            return kind(v)
        except ValueError:
            pass
    return v


def _amplitude(v):
    '''a value as the solver reads it, a Fortran literal (1.d9) or a
    number, as a float; None when it reads as neither.'''
    try:
        return fortran_float(v) if isinstance(v, str) else float(v)
    except (TypeError, ValueError):
        return None


def _read_text(settings):
    '''
    settings with each number given as text read as the number it
    spells (_spelled), an entry of rows among them, so that a value
    from a json file or a shell builds the deck of the number (#465),
    and each flag given as text that spells one (FLAG_TEXT) as that
    flag; settings itself when it holds no such text.
    '''
    s   = settings
    new = {f.name: _spelled(getattr(s, f.name)) for f in fields(Settings)
           if f.type in (int, float) and isinstance(getattr(s, f.name), str)}
    new.update({f.name: FLAG_TEXT[getattr(s, f.name).strip().lower()] for f in fields(Settings)
                if f.type is bool and isinstance(getattr(s, f.name), str)
                and getattr(s, f.name).strip().lower() in FLAG_TEXT})
    if s.rows is not None and any(isinstance(r, str) for r in s.rows):
        new['rows'] = [_spelled(r) for r in s.rows]
    return replace(s, **new) if new else s


def _check_settings(settings):
    '''
    Refuse a Settings value that cannot work, in one sentence naming
    it. Each is tested for what it must be, since a NaN fails no
    comparison. A value left at None, and pml_elems without a C-PML,
    are not read and not tested. The six limits are only compared, so
    they need only be numbers: a NaN limit, which no comparison passes,
    would switch its check off without a word (#213). nt, pml_elems,
    the rows and seismos_every (which is clamped) are counts, so a
    fraction is refused rather than cut (#457). A
    negative pad is refused with or without a C-PML: without one it
    used to build a box inside the model, a crop nobody asked for.
    Beside pad_sem, which sets the box, pad is not read, so it only
    has to be finite (deck.json records it). A NaN is refused even
    where it is not read (pml_elems without a C-PML) and in
    seismos_every, where it acted as an infinity, and a value of par
    that is not finite, a float or text (nan, inf, -inf), which went
    into Par_file as that text; so is a factor that is not finite,
    which went into SOURCE the same way (#467).
    '''
    s   = settings
    fin = math.isfinite

    def whole(v):
        return fin(v) and v == math.floor(v)

    def two(v):
        return whole(v) and v >= 2

    def pos(v):
        return fin(v) and v > 0

    def nonneg(v):
        return fin(v) and v >= 0

    def count(v):
        return whole(v) and v >= 0

    def num(v):
        return not math.isnan(v)

    def steps(v):
        return not math.isnan(v) and (not fin(v) or v == math.floor(v))

    def isnan(v):
        return isinstance(v, (float, np.floating)) and math.isnan(v)
    ## a flag given as text that spells none, which python's truth read
    ## as True, is refused before the checks that read it (after #465)
    for f in fields(Settings):
        v = getattr(s, f.name)
        if f.type is bool and isinstance(v, str) and v.strip().lower() not in FLAG_TEXT:
            raise Specfem2dError(f'Settings.{f.name} = {v!r}: a flag must be True or False, or '
                                 f'text that spells one (true or false, yes or no, on or off, '
                                 f'1 or 0, in any case)')
    crop = '(a negative pad crops the model)'
    if s.pad_sem is None:
        pad, padded = nonneg, f'the absorbing pad [m] must be finite and not negative {crop}'
    else:
        pad, padded = fin,    'the absorbing pad [m] must be finite (pad_sem sets the box)'
    rules = (('nt',        two,    'the number of output samples must be a whole number, at '
                                   'least 2'),
             ('dt',        pos,    'the output sample interval [s] must be finite and above zero'),
             ('fpeak',     pos,    'the peak frequency [Hz] must be finite and above zero'),
             ('hx',        pos,    'the element width [m] must be finite and above zero'),
             ('courant',   pos,    'the Courant number must be finite and above zero'),
             ('pad',       pad,    padded),
             ('pad_sem',   nonneg, f'the solver\'s pad [m] must be finite and not negative {crop}'),
             ('zbot',      fin,    'the depth of the flat bottom [m] must be finite'),
             ('pml_elems', count,  'the C-PML thickness in elements must be a whole number, '
                                   'not negative'))
    ## a count the clamp would cut: a fraction is refused (#457)
    rules += (('seismos_every', steps, 'the solver steps between seismogram writes must be a '
                                       'whole number or inf'),)
    limit = 'a check limit must be a number (a NaN switches its check off)'
    rules += tuple((name, num, limit) for name in ('ppw_warn', 'ppw_refuse', 'aspect_warn',
                                                   'aspect_refuse', 'msub_warn', 'msub_refuse'))
    unread = {'pad_sem': s.pad_sem is None, 'zbot': s.zbot is None,
              'pml_elems': s.pml_elems is None or not s.pml}
    for name, ok, must in rules:
        v = getattr(s, name)
        if unread.get(name) and isnan(v):
            raise Specfem2dError(f'Settings.{name} = {v}: a NaN is refused even where the '
                                 f'value is not read')
        if not unread.get(name) and not ok(_number(v)):
            raise Specfem2dError(f'Settings.{name} = {v}: {must}')
    ## a value of par is written into Par_file as given: one that reads
    ## as a number not finite, a float or text (nan, inf, -inf in any
    ## case, a Fortran literal past a double), is refused (#461)
    for k, v in s.par.items():
        x = _amplitude(v)
        if x is not None and not math.isfinite(x):
            what = 'a NaN' if math.isnan(x) else 'an infinity'
            raise Specfem2dError(f'Settings.par[{k!r}] = {v}: {what} would be written into '
                                 f'Par_file')
    ## factor is written into SOURCE as given: one that reads as a
    ## number, a Fortran literal or a float, and is not finite is
    ## refused (#467); text that reads as no number is written as before.
    ## a flag, python's or numpy's, went in as the text True or False
    if isinstance(s.factor, (bool, np.bool_)):
        raise Specfem2dError(f'Settings.factor = {s.factor}: the source amplitude must be a '
                             f'number or a Fortran literal such as 1.d9, not a flag')
    amp = None if s.factor is None else _amplitude(s.factor)
    if amp is not None and not math.isfinite(amp):
        raise Specfem2dError(f'Settings.factor = {s.factor}: the source amplitude must be '
                             f'finite (a Fortran literal such as 1.d9, written into SOURCE)')
    if s.rows is not None and not all(whole(_number(r)) for r in s.rows):
        raise Specfem2dError(f'Settings.rows = {list(s.rows)}: every entry must be a '
                             f'whole number of element rows')


## ---------------------------------------------------------------- stiffness

def voigt_vti_thomsen(rho, vp0, vs0, eps, delta):
    '''
    The 2-D P-SV Voigt entries of a VTI medium from its Thomsen
    parameters about a vertical symmetry axis.

    Args:
        rho   (float): [kg/m^3] density
        vp0   (float): [m/s] vertical P speed
        vs0   (float): [m/s] vertical S speed
        eps   (float): Thomsen epsilon
        delta (float): Thomsen delta

    Returns:
        tuple: (c11, c13, c15, c33, c35, c55) [Pa], the (xx, zz, xz) order.
    '''
    c33 = rho * vp0 ** 2
    c55 = rho * vs0 ** 2
    c11 = c33 * (1.0 + 2.0 * eps)
    c13 = math.sqrt(2.0 * delta * c33 * (c33 - c55) + (c33 - c55) ** 2) - c55
    return (c11, c13, 0.0, c33, 0.0, c55)


def bond_rotate(c6, tilt):
    '''
    A (c11, c13, c15, c33, c35, c55) tensor rotated about the
    out-of-plane axis. In SPECFEM2D's frame, z up, where this bridge
    writes it, a positive tilt is a bed deepening with x. For a c6
    with c15 = c35 = 0, as voigt_vti_thomsen gives, a code whose z
    points down holds the same medium as bond_rotate(c6, -tilt):
    c15 and c35 change sign and the other four do not.

    Args:
        c6   (tuple): the six entries
        tilt (float): [rad] the symmetry-axis tilt

    Returns:
        tuple: the six rotated entries.
    '''
    c11, c13, c15, c33, c35, c55 = c6
    v  = [[c11, c13, c15], [c13, c33, c35], [c15, c35, c55]]
    m  = math.cos(tilt)
    n  = math.sin(tilt)
    t  = [[m * m, n * n, 2.0 * m * n], [n * n, m * m, -2.0 * m * n],
          [-m * n, m * n, m * m - n * n]]
    tc = [[sum(t[i][k] * v[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
    c  = [[sum(tc[i][k] * t[j][k] for k in range(3)) for j in range(3)] for i in range(3)]
    return (c[0][0], c[0][1], c[0][2], c[1][1], c[1][2], c[2][2])


def voigt_iso(rho, vp, vs):
    '''the isotropic entries in the same order.'''
    mu  = rho * vs * vs
    lam = rho * vp * vp - 2.0 * mu
    return (lam + 2.0 * mu, lam, 0.0, lam + 2.0 * mu, 0.0, mu)


def _voigt_line(rho, vp, vs, eps, delta, theta_deg):
    c = voigt_vti_thomsen(rho, vp, vs, eps, delta)
    if theta_deg != 0.0:
        c = bond_rotate(c, math.radians(theta_deg))
    c11, c13, c15, c33, c35, c55 = c
    return c11, c13, c15, c33, c35, c55, c11 - 2.0 * c55, c13, 0.0


## ---------------------------------------------------------------- inputs

def _unq(v):
    return str(v or '').strip().strip('"').strip()


def _rsf(src, what):
    '''
    An input as (array in numpy order, axes, header): from an RSF
    path, or from an (array, axes) pair whose axes are (o, d, n) or
    (o, d, n, label, unit) per RSF axis, axis 1 first.
    '''
    if isinstance(src, tuple):
        arr, axes = src
        ax = []
        for a in axes:
            a = tuple(a) + (None,) * (5 - len(a))
            ax.append({'o': float(a[0]), 'd': float(a[1]), 'n': int(a[2]),
                       'label': _unq(a[3]), 'unit': _unq(a[4])})
        arr  = np.asarray(arr, dtype=np.float64)
        want = tuple(a['n'] for a in reversed(ax))
        big  = [n for n in arr.shape if n != 1]
        ns   = [a['n'] for a in ax]
        ## a flat array, one axis longer than 1, is read in order, n1
        ## fastest, when its size is the axes'; an array of two or more
        ## such axes must have their shape. a transposed array whose n1
        ## equals its n2 has that shape, and nothing here can tell
        if len(big) <= 1 and arr.size != math.prod(want):
            raise Specfem2dError(f'{what} (array): {arr.size} values, but its axes '
                                 f'(n = {ns}) need {math.prod(want)}: the array and its '
                                 f'axes disagree')
        if len(big) > 1 and big != [n for n in want if n != 1]:
            raise Specfem2dError(f'{what} (array): shape {arr.shape}, but its axes '
                                 f'(n = {ns}) need {want} in numpy order, the last '
                                 f'index n1: the array and its axes disagree')
        return arr.reshape([a['n'] for a in reversed(ax)]), ax, {}
    from ..header import RsfError
    from ..io import rsf
    try:
        f = rsf.open(src)
    except (OSError, ValueError, RsfError) as exc:
        raise Specfem2dError(f'{what} ({src}): {exc}') from None
    with f:
        ax  = [{'o': a.o, 'd': a.d, 'n': a.n, 'label': _unq(a.label),
                'unit': _unq(a.unit)} for a in f.axes]
        arr = np.array(f.array, dtype=np.float64)
        hdr = {k: _unq(v) for k, v in f.header.items()}
    return arr, ax, hdr


def _finite_axes(ax, what, src):
    '''
    Refuse axes whose origin or sampling is not finite, in one
    sentence naming the input and the axis. Called on the axes whose
    coordinates are used (a model's x and depth, the curves' x, the
    wavelet's time): a NaN fails no comparison, so no later check
    would stop it.
    '''
    for i, a in enumerate(ax):
        if not (math.isfinite(a['o']) and math.isfinite(a['d'])):
            raise Specfem2dError(f'{what} ({"array" if isinstance(src, tuple) else src}): '
                                 f'axis {i + 1} has o = {a["o"]:g} and d = {a["d"]:g}: '
                                 f'the origin and the sampling of every axis must be finite')


def _check_units(ax, hdr, name, kind):
    '''kind: model (axis lengths, the field), coord, curve, wav.'''
    units = [('unit1', ax[0]['unit'] if ax else ''),
             ('unit2', ax[1]['unit'] if len(ax) > 1 else ''),
             ('unit', hdr.get('unit', ''))]
    for k, u in units:
        if u.lower() in BAD_UNITS:
            raise Specfem2dError(f'{name}: {k}={u!r} is not SI (m, m/s, kg/m^3, '
                                 f's only); convert it first')
    if kind in ('model', 'curve', 'coord'):
        for k, u in units[:2]:
            if u and u.lower() not in LENGTH_OK and not (kind == 'coord' and k == 'unit2'):
                raise Specfem2dError(f'{name}: {k}={u!r} is not a length in metres')
    if kind == 'wav':
        u = units[0][1].lower()
        if u and u not in ('s', 'sec', 'seconds'):
            raise Specfem2dError(f'{name}: unit1={units[0][1]!r}: the wavelet\'s '
                                 f'axis must be seconds')


def _coords(a):
    return a['o'] + a['d'] * np.arange(a['n'])


def _finite(arr, what, src, noun, where):
    '''
    Refuse an input holding values that are not finite, in one
    sentence: the file, how many, and where the first is. A NaN fails
    no comparison, so no later check would stop it.

    Args:
        arr   (array): the values
        what  (str)  : the input (vp, rec, wav)
        src   (str)  : its path, or its (array, axes) pair
        noun  (str)  : what the values are called (samples)
        where (fn)   : the place of an index tuple, in words
    '''
    bad = ~np.isfinite(arr)
    if not bad.any():
        return
    n   = int(bad.sum())
    idx = tuple(int(i) for i in np.argwhere(bad)[0])
    raise Specfem2dError(f'{what} ({"array" if isinstance(src, tuple) else src}): {n} of '
                         f'{arr.size} {noun} {"is" if n == 1 else "are"} not finite '
                         f'(NaN or infinite); the first, {arr[idx]:g}, {where(idx)}')


def _field(src, what, axes, ref, log):
    '''(x, z, field [z, x], header) of one model input, by the axis rule.'''
    arr, ax, hdr = _rsf(src, what)
    if len(ax) < 2 or any(a['n'] != 1 for a in ax[2:]):
        raise Specfem2dError(f'{what} ({src if not isinstance(src, tuple) else "array"}): '
                             f'a 2-D model is needed, got axes '
                             f'{[a["n"] for a in ax]}')
    arr = arr.reshape(ax[1]['n'], ax[0]['n'])
    _finite_axes(ax[:2], what, src)
    _check_units(ax, hdr, what, 'model')
    l1, l2 = ax[0]['label'].lower(), ax[1]['label'].lower()
    pref   = axes or 'xz'
    if l1 in Z_LABELS and l2 in X_LABELS:
        order = 'zx'
    elif l1 in X_LABELS and l2 in Z_LABELS:
        order = 'xz'
    elif l1 or l2:
        raise Specfem2dError(f'{what}: labels {ax[0]["label"]!r} / {ax[1]["label"]!r} '
                             f'do not name the axes (x, z): label the file, or '
                             f'pass axes=xz or axes=zx for an unlabelled one')
    else:
        order = pref
        if axes:
            log(f'{what}: unlabelled axes, taken as n1 = {order[0]}, n2 = {order[1]} '
                f'(axes={pref})')
        else:
            ## n1 = x by the spec's rule, so a model stored depth fastest is misread (#375)
            log(f'warning, axes: {what} ({src if not isinstance(src, tuple) else "array"}): '
                f'unlabelled axes and no axes=, taken as n1 = x, n2 = z; to say otherwise, '
                f'label the axes x and z, or pass axes=zx for n1 = z')
    if axes and order != axes and (l1 or l2):
        raise Specfem2dError(f'{what}: the file\'s labels say n1 = {order[0]} but '
                             f'axes={axes} was given')
    if order == 'zx':
        arr       = arr.T
        zax, xax  = ax[0], ax[1]
    else:
        zax, xax  = ax[1], ax[0]
    x, z = _coords(xax), _coords(zax)
    if zax['d'] < 0:
        raise Specfem2dError(f'{what}: the depth axis decreases (d = {zax["d"]:g}): '
                             f'depth is positive down, o = 0 at the sea surface')
    if ref is not None:
        rx, rz = ref
        if (rx.size != x.size or rz.size != z.size or np.abs(rx - x).max() > 1e-9
                or np.abs(rz - z).max() > 1e-9):
            raise Specfem2dError(f'{what}: its grid differs from vp\'s (every model '
                                 f'field must share n, o and d exactly)')
    _finite(arr, what, src, 'samples',
            lambda i: f'is at x index {i[1]}, depth index {i[0]} (from 0): x = '
                      f'{x[i[1]]:g} m, depth = {z[i[0]]:g} m')
    return x, z, arr, hdr


@dataclass
class Model:
    '''
    A gridded marine model, depth positive down from the sea surface.

    Args:
        x, z           (array): [m] the grid axes
        vp, vs, rho    (array): [m/s], [m/s], [kg/m^3], each [z, x]
        eps, delta     (array): Thomsen parameters [z, x]
        theta          (array): [deg] symmetry-axis tilt [z, x]
        cx             (array): [m] x samples of the interface curves
        curves         (array): [m] interface depths [k, cx], top-down,
                                curve 0 the sea floor
    '''
    x:      np.ndarray
    z:      np.ndarray
    vp:     np.ndarray
    vs:     np.ndarray
    rho:    np.ndarray
    eps:    np.ndarray
    delta:  np.ndarray
    theta:  np.ndarray
    cx:     np.ndarray
    curves: np.ndarray


def read_model(vp, vs, rho, eps=None, delta=None, theta=None, interfaces=None,
               axes=None, log=_stderr):
    '''
    The model of a deck, read and checked.

    Args:
        vp, vs, rho       (str): RSF models, n1 = x, n2 = z (depth, down),
                                 SI; a file labelled (z, x) is transposed;
                                 or (array [n2, n1], axes) pairs
        eps, delta, theta (str): optional Thomsen and tilt [deg] models
        interfaces        (str): RSF curves, n1 = x samples, n2 = horizons
                                 top-down, values depth [m]; horizon 1 is
                                 the sea floor. None: the sea floor is the
                                 first vs > 0 sample of each column and
                                 the solid is one layer
        axes              (str): xz or zx, for unlabelled files
        log               (fn) : where notes go

    Returns:
        Model: the grid, the fields and the curves.
    '''
    if axes not in (None, 'xz', 'zx'):
        raise Specfem2dError(f'axes={axes!r}: xz (n1 = x, the default) or zx')
    x, z, a_vp, h_vp = _field(vp, 'vp', axes, None, log)
    _, _, a_vs, _    = _field(vs, 'vs', axes, (x, z), log)
    _, _, a_rh, _    = _field(rho, 'rho', axes, (x, z), log)
    opt = {}
    for key, src in (('eps', eps), ('delta', delta), ('theta', theta)):
        opt[key] = (np.zeros_like(a_vp) if src is None
                    else _field(src, key, axes, (x, z), log)[2])
    if not h_vp.get('unit'):
        if a_vp.max() < 100.0 or a_rh.max() < 100.0:
            raise Specfem2dError(f'vp max {a_vp.max():g} and rho max {a_rh.max():g} '
                                 f'look like km/s or g/cm^3: this bridge takes SI; '
                                 f'label the files (unit=m/s) or convert them')
        log(f'vp: no unit=, taken as m/s (max {a_vp.max():g})')
    if (a_vp <= 0).any() or (a_rh <= 0).any() or (a_vs < 0).any():
        raise Specfem2dError('vp and rho must be positive and vs at least 0')
    if interfaces is None:
        ## the first vs > 0 sample of every column; water below solid refused
        sea = np.empty(x.size)
        for i in range(x.size):
            solid = a_vs[:, i] > 0
            if not solid.any():
                raise Specfem2dError(f'column x = {x[i]:g} has no solid sample')
            j0 = int(np.argmax(solid))
            if not solid[j0:].all():
                raise Specfem2dError(f'column x = {x[i]:g} has water (vs = 0) below '
                                     f'solid: a multi-valued sea floor is refused')
            sea[i] = z[j0]
        cx, curves = x, sea[None, :]
        log(f'no interfaces: the sea floor is the first vs > 0 sample of each '
            f'column (to the depth step {z[1] - z[0]:g} m), one solid layer')
    else:
        arr, ax, hdr = _rsf(interfaces, 'interfaces')
        _check_units(ax, hdr, 'interfaces', 'curve')
        _finite_axes(ax[:1], 'interfaces', interfaces)
        curves = arr.reshape(-1, ax[0]['n'])
        cx     = _coords(ax[0])
        _finite(curves, 'interfaces', interfaces, 'depths',
                lambda i: f'is at horizon index {i[0]}, x index {i[1]} (from 0): x = '
                          f'{cx[i[1]]:g} m')
        log(f'interfaces: {curves.shape[0]} horizons at {cx.size} x samples '
            f'({cx[0]:g} to {cx[-1]:g} m)')
    return Model(x=x, z=z, vp=a_vp, vs=a_vs, rho=a_rh, eps=opt['eps'],
                 delta=opt['delta'], theta=opt['theta'], cx=cx, curves=curves)


def read_points(src, what):
    '''
    Source or receiver positions, n1 = 2 (x, depth), n2 = points.

    Returns:
        array: [n, 2] in m, depth positive down.
    '''
    arr, ax, hdr = _rsf(src, what)
    if ax[0]['n'] != 2:
        raise Specfem2dError(f'{what}: n1 must be 2 (x, z), got n1 = {ax[0]["n"]}')
    _check_units(ax, hdr, what, 'coord')
    arr = arr.reshape(-1, 2)
    _finite(arr, what, src, 'coordinates',
            lambda i: f'is the {("x", "depth")[i[1]]} of point {i[0]} (from 0)')
    if (arr[:, 1] < 0).any():
        raise Specfem2dError(f'{what}: negative depths (z is depth below the sea '
                             f'surface, positive down)')
    return arr


def read_wavelet(src):
    '''
    A wavelet, n1 = nt, d1 = dt, o1 = 0.

    Returns:
        tuple: (samples, nt, dt).
    '''
    arr, ax, hdr = _rsf(src, 'wav')
    _check_units(ax, hdr, 'wav', 'wav')
    if abs(ax[0]['o']) > 1e-12:
        raise Specfem2dError(f'wav: o1 = {ax[0]["o"]:g}; the wavelet must start at '
                             f't = 0 (its first sample is the simulation start)')
    if not (math.isfinite(ax[0]['d']) and ax[0]['d'] > 0):
        raise Specfem2dError(f'wav ({"array" if isinstance(src, tuple) else src}): d1 = '
                             f'{ax[0]["d"]:g}; the wavelet\'s sample interval [s] must be '
                             f'finite and above zero')
    _finite_axes(ax[:1], 'wav', src)
    arr = arr.reshape(-1)
    _finite(arr, 'wav', src, 'samples',
            lambda i: f'is at sample {i[0]} (from 0): t = {ax[0]["d"] * i[0]:g} s')
    return arr, ax[0]['n'], ax[0]['d']


## ---------------------------------------------------------------- layers

def layer_of(zz, curves_at_x):
    '''layer index of depths zz in a column whose interfaces (top-down)
    are curves_at_x: 0 water, k between curve k-1 and k, K below.'''
    return np.searchsorted(curves_at_x, zz, side='right')


def analyse_layers(x, z, vp, vs, rho, eps, delta, theta, curves):
    '''
    Classify every layer: water, tomo, iso, aniso, or empty.

    Args:
        x, z            (array): grid axes (z depth)
        vp ... theta    (array): fields [z, x]
        curves          (array): interface depths at every column [k, x]
                                 (build measures thick_min and thick_max
                                 again on the mesher's curves)

    Returns:
        tuple: (list of K + 1 dicts, 0 the water; the layer index [z, x]).
    '''
    nz, nx = vp.shape
    nk     = curves.shape[0]
    lay    = np.empty((nz, nx), int)
    for i in range(nx):
        lay[:, i] = layer_of(z, curves[:, i])
    out = []
    for k in range(nk + 1):
        m   = lay == k
        d   = {'index': k, 'mask': m, 'n': int(m.sum())}
        top = np.zeros(nx) if k == 0 else curves[k - 1]
        bot = curves[k] if k < nk else None
        d['thick_min'] = float((bot - top).min()) if bot is not None else None
        d['thick_max'] = float((bot - top).max()) if bot is not None else None
        if m.sum() == 0:
            d['kind'] = 'empty'
            out.append(d)
            continue

        def const(f):
            v   = f[m]
            ref = float(np.median(v))
            tol = CONST_RTOL * max(abs(ref), 1e-30)
            return bool((np.abs(v - ref) <= tol).all()), ref
        cvp, vp0  = const(vp)
        cvs, vs0  = const(vs)
        crho, rh0 = const(rho)
        ce, e0    = const(eps)
        cd, d0    = const(delta)
        ct, t0    = const(theta)
        zero = ce and cd and ct and e0 == 0.0 and d0 == 0.0 and t0 == 0.0
        d.update(vp=vp0, vs=vs0, rho=rh0, eps=e0, delta=d0, theta=t0,
                 const_vel=cvp and cvs and crho, const_aniso=ce and cd and ct,
                 aniso_zero=zero, vp_min=float(vp[m].min()), vp_max=float(vp[m].max()),
                 vs_min=float(vs[m].min()), vs_max=float(vs[m].max()),
                 rho_min=float(rho[m].min()), rho_max=float(rho[m].max()))
        if k == 0:
            if not (vs[m] == 0).all():
                raise Specfem2dError('the water (above the sea floor) has vs != 0 '
                                     'somewhere: the sea-floor curve disagrees with '
                                     'the gridded model')
            if not (cvp and crho):
                raise Specfem2dError(f'the water is not homogeneous (vp {d["vp_min"]:g} '
                                     f'to {d["vp_max"]:g}, rho {d["rho_min"]:g} to '
                                     f'{d["rho_max"]:g}): the solver\'s one tomography '
                                     f'file cannot hold a fluid layer beside solid '
                                     f'ones without mixing them at the sea floor; '
                                     f'give a constant water column')
            d['kind'] = 'water'
            d['vmax'] = vp0
        else:
            if (vs[m] == 0).any():
                raise Specfem2dError(f'layer {k} holds vs = 0 samples below the sea '
                                     f'floor: water below solid, or interfaces that '
                                     f'disagree with the gridded model (a '
                                     f'multi-valued sea floor is refused)')
            if d['const_vel'] and d['const_aniso']:
                d['kind'] = 'iso' if zero else 'aniso'
                d['vmax'] = vp0 * math.sqrt(1.0 + 2.0 * max(e0, 0.0))
            elif zero:
                d['kind'] = 'tomo'
                d['vmax'] = d['vp_max']
            else:
                raise Specfem2dError(f'layer {k} has gridded anisotropy (eps {e0}, '
                                     f'delta {d0}, theta {t0}; constant: {ce} {cd} '
                                     f'{ct}; velocities constant: {d["const_vel"]}): '
                                     f'SPECFEM2D takes anisotropy only as per-material '
                                     f'constants; make (eps, delta, theta) and (vp, '
                                     f'vs, rho) constant within the layer, or split '
                                     f'it with interfaces (refused, not approximated)')
        out.append(d)
    return out, lay


def layer_vmin(ly):
    '''the speed that sets a layer's shortest wavelength: vp in the
    fluid, the smallest vs in a solid.'''
    if ly.get('kind') == 'water':
        return float(ly.get('vp_min', ly.get('vp')))
    v = ly.get('vs_min', ly.get('vs'))
    return float(v) if v else float(ly.get('vp_min', ly.get('vp')))


def _aspect(hx, h):
    '''the aspect ratio of an element hx wide and h tall.'''
    return max(hx, h) / min(hx, h) if min(hx, h) > 0 else float('inf')


def resolution_report(layers, hz, hx, fpeak, m, settings, log=_stderr, hz_max=None,
                      dt_bind=None):
    '''
    Resolution and cost, per layer: the Courant rule guards stability,
    this guards the rest. The mesher spreads a layer's rows over its
    thickness at every x, so its elements are hz tall at its thinnest
    point and hz_max at its thickest.

        ppw    GLL points per minimum wavelength,
               (NGLL - 1) lambda_min / max(hx, hz_max), with
               lambda_min = vmin / (SHOULDER fpeak)
        aspect max(hx, h) / min(hx, h), the worse of h = hz and
               h = hz_max
        m      dt / DT_courant, the solver steps per output sample

    Args:
        layers   (list)    : analyse_layers' list
        hz       (dict)    : [m] smallest element height per layer (and
                             'slab'), the one the Courant rule takes
        hx       (float)   : [m] element width
        fpeak    (float)   : [Hz] the Ricker's peak
        m        (int)     : solver steps per output sample
        settings (Settings): the limits, and resolution
        hz_max   (dict)    : [m] largest element height per layer; None
                             for layers of one thickness (hz)
        dt_bind  (dict)    : the layer (or 'slab') whose Courant step
                             is the smallest, its length min(hx, hz)
                             and its vmax: the sub-step refusal names
                             it (build passes it)

    Returns:
        dict: the report; a refusal raises unless settings.resolution
        is False, which logs it as a warning.
    '''
    s = _read_text(settings)
    f_hi = SHOULDER * float(fpeak)
    rows, thin, warn, refuse = [], [], [], []
    for k, ly in enumerate(layers):
        if ly.get('kind') == 'empty' or k not in hz:
            continue
        h_lo   = hz[k]
        h_hi   = max(h_lo, (hz_max or hz).get(k, h_lo))
        h_eff  = max(hx, h_hi)
        vmin   = layer_vmin(ly)
        lam    = vmin / f_hi
        ppw    = (NGLL - 1) * lam / h_eff
        h_asp  = h_lo if _aspect(hx, h_lo) >= _aspect(hx, h_hi) else h_hi
        aspect = _aspect(hx, h_asp)
        rows.append({'layer': k, 'kind': ly.get('kind'), 'vmin': vmin, 'lambda_min': lam,
                     'hz': h_lo, 'hz_max': h_hi, 'h_eff': h_eff, 'ppw': ppw, 'aspect': aspect})
        thin.append(_aspect(hx, h_lo))
        tag  = f'layer {k} ({ly.get("kind")})'
        ## a layer with relief whose tallest elements are its coarse
        ## dimension: say so, since hx alone does not show it
        tall  = h_hi > max(hx, h_lo)
        where = ', its tallest, where the layer is thickest' if tall else ''
        size  = f', element {h_eff:g} m{where}'              if tall else ''
        cure  = 'give the layer more rows'                   if h_hi > hx else 'refine hx'
        if ppw < s.ppw_refuse:
            refuse.append(f'{tag}: {ppw:.2f} GLL points per minimum wavelength (vmin '
                          f'{vmin:g} m/s, lambda_min {lam:.3g} m at {f_hi:.3g} Hz, '
                          f'element {h_eff:g} m{where}), below {s.ppw_refuse:.1f}')
        elif ppw < s.ppw_warn:
            warn.append(f'{tag}: only {ppw:.2f} GLL points per minimum wavelength '
                        f'(vmin {vmin:g} m/s, lambda_min {lam:.3g} m at {f_hi:.3g} Hz{size}): '
                        f'dispersion at the Ricker\'s shoulder; {cure} or lower fpeak')
        if aspect > s.aspect_refuse:
            why = ('the layer is far thinner than an element and collapses the time step'
                   if h_asp < hx else 'its elements are far taller than they are wide')
            refuse.append(f'{tag}: element aspect ratio {aspect:.0f}:1 (hx {hx:g}, hz '
                          f'{h_asp:g}), above {s.aspect_refuse:.0f}; {why}')
        elif aspect > s.aspect_warn:
            warn.append(f'{tag}: element aspect ratio {aspect:.1f}:1 (hx {hx:g}, hz {h_asp:g})')
    binding  = min(rows, key=lambda r: r['ppw']) if rows else None
    worst    = max(rows, key=lambda r: r['aspect']) if rows else None
    thinnest = rows[thin.index(max(thin))] if rows else None
    if m > s.msub_refuse:
        if dt_bind is not None:
            kb  = dt_bind['layer']
            who = ('the bottom C-PML slab' if kb == 'slab'
                   else f'layer {kb} ({layers[kb].get("kind")})')
            why = (f'; {who} binds the step (Courant length {dt_bind["h"]:g} m, '
                   f'min(hx, its shortest element), vmax {dt_bind["vmax"]:g} m/s)')
        else:
            why = ('' if thinnest is None else
                   f'; layer {thinnest["layer"]} ({thinnest["kind"]}), {thinnest["hz"]:g} m '
                   f'elements, binds it')
        refuse.append(f'dt / DT_courant = {m} solver steps per output sample (above '
                      f'{s.msub_refuse}){why}')
    elif m > s.msub_warn:
        warn.append(f'dt / DT_courant = {m} solver steps per output sample')
    rep = {'shoulder': SHOULDER, 'fpeak': float(fpeak), 'layers': rows, 'm': int(m),
           'ppw_min': None if binding is None else binding['ppw'],
           'ppw_min_layer': None if binding is None else binding['layer'],
           'aspect_max': None if worst is None else worst['aspect'],
           'thresholds': {'ppw_warn': s.ppw_warn, 'ppw_refuse': s.ppw_refuse,
                          'aspect_warn': s.aspect_warn, 'aspect_refuse': s.aspect_refuse,
                          'm_warn': s.msub_warn, 'm_refuse': s.msub_refuse},
           'enforced': bool(s.resolution), 'warnings': warn, 'refusals': refuse}
    for w in warn:
        log(f'warning, resolution: {w}')
    if refuse:
        if s.resolution:
            raise Specfem2dError('the deck is under-resolved or degenerate:\n  - '
                                 + '\n  - '.join(refuse)
                                 + '\n(Settings(resolution=False) reports these as '
                                   'warnings and builds the deck anyway)')
        for r in refuse:
            log(f'warning, resolution (not refused, resolution=False): {r}')
    return rep


def _rows_by_hx(layers, key, bottom, hx):
    '''
    About one element row per hx of each layer's thickness.

    Args:
        layers (list) : analyse_layers' list
        key    (str)  : 'thick_max' or 'thick_min'
        bottom (float): [m] the bottom layer's thickness, down to zbot
        hx     (float): [m] element width

    Returns:
        list: the rows, water first, each at least 1
    '''
    return [max(1, int(round((ly[key] if ly[key] is not None else bottom) / hx)))
            for ly in layers]


def _time_step(layers, rows, slab_rows, zslab, hx, zbot, cpad, courant, dt):
    '''
    The element heights a choice of rows gives and the time step they
    set. The mesher spreads a layer's rows over its thickness at every
    x: its smallest element height (hz) sets the step, its largest
    (hz_max) the resolution; the bottom layer ends at the flat zbot.
    cpad holds the mesher's curves [k, sample], the bottom layer's top
    last.

    Returns:
        tuple: hz, hz_max and vmax (dicts per layer, and 'slab'), the
               layer (or 'slab') whose Courant step binds DT, that
               step, and m, the solver steps per output sample
    '''
    hz, hz_max = {}, {}
    for k, ly in enumerate(layers):
        th        = ly['thick_min'] if ly['thick_min'] is not None else (zbot - float(cpad[-1].max()))
        tx        = ly['thick_max'] if ly['thick_max'] is not None else (zbot - float(cpad[-1].min()))
        hz[k]     = th / rows[k]
        hz_max[k] = tx / rows[k]
    vmax = {k: layers[k]['vmax'] for k in range(len(layers))}
    if slab_rows:
        hz['slab']   = zslab / slab_rows
        vmax['slab'] = layers[-1]['vmax']
    dt_k = {k: courant * GLL_GAP * min(hx, hz[k]) / vmax[k] for k in hz}
    k_dt = min(dt_k, key=dt_k.get)                  # the layer (or the slab) that binds DT
    m    = int(math.ceil(dt / dt_k[k_dt] - 1e-9))
    return hz, hz_max, vmax, k_dt, dt_k[k_dt], m


def _refusals(layers, rows, slab_rows, hx, zbot, cpad, fpeak, dt, settings):
    '''the refusals resolution_report would make for a choice of rows,
    with nothing logged and nothing raised.'''
    hz, hz_max, vmax, kb, _, m = _time_step(layers, rows, slab_rows, slab_rows * hx, hx,
                                            zbot, cpad, settings.courant, dt)
    rep = resolution_report(layers, hz, hx, fpeak, m, replace(settings, resolution=False),
                            log=lambda msg: None, hz_max=hz_max,
                            dt_bind={'layer': kb, 'h': min(hx, hz[kb]), 'vmax': vmax[kb]})
    return rep['refusals']


## ---------------------------------------------------------------- deck files

def _fd(v):
    '''a Fortran double literal: integral values as 2150.d0, else %.8e.'''
    v = float(v)
    if v == math.floor(v) and abs(v) < 1e15:
        return '%d.d0' % int(v)
    return '%.8e' % v


def patch_keys(text, values, what):
    '''
    Set KEY = value lines of a SPECFEM2D parameter file, keeping any
    trailing comment; a key found other than once is refused, naming
    it (gabbro.bridge.specfem3d's rule).
    '''
    try:
        return _sf3.patch_keys(text, values, what)
    except _sf3.Specfem3dError as exc:
        raise Specfem2dError(str(exc)) from None


def replace_block(text, key, lines, what):
    '''
    Set a count key (nbmodels, nbregions) and replace the rows that
    follow it with ours (gabbro.bridge.specfem3d's rule).
    '''
    try:
        return _sf3.replace_block(text, key, lines, what)
    except _sf3.Specfem3dError as exc:
        raise Specfem2dError(str(exc)) from None


def resample_wavelet(w, m):
    '''
    A wavelet at k dt (k < nt) at j dt / m (j < nt m), by zero-padded
    FFT (sinc) interpolation; m = 1 returns it unchanged. The wavelet
    is taken to have decayed at both ends.
    '''
    w = np.asarray(w, dtype=np.float64)
    if m == 1:
        return w.copy()
    n    = w.size
    nfft = 1 << int(math.ceil(math.log2(2 * n)))
    spec = np.fft.rfft(w, nfft)
    up   = np.fft.irfft(spec, nfft * m) * m
    return up[:n * m]


def build(sem_dir, model, src_xz, rec_xz, settings, par_text, source_text,
          wavelet=None, log=_stderr):
    '''
    One deck: DATA/Par_file, SOURCE, STATIONS, interfaces.dat, the
    tomography file (when a layer is tomographic), stf.txt (with a
    wavelet), and deck.json, in sem_dir. Lengths in m, depth positive
    down, SI.

    The box spans x from -pad_sem to L + pad_sem; the inner half of
    the pad tapers every anisotropic layer's Thomsen parameters to
    zero in N_TAPER column bands and the outer half is the C-PML,
    because the solver's C-PML takes an anisotropic element as
    isotropic. The sea surface (free) is on top and the box's bottom
    is flat at zbot; a slab of pml_elems rows of height hx under it
    is the bottom C-PML, as thick as the sides. The solver's z is up:
    z_sem = ZTOP - depth, ZTOP = zbot + the slab.

    The time step is the Courant rule on min(hx, hz) per layer, then
    DT = dt / m with m = ceil(dt / DT_courant) and m solver steps per
    output sample, so the seismograms land exactly on dt. t = 0 is the
    source time function's first sample: USER_T0 = 1.5 / fpeak.

    The mesher spreads a layer's rows over its thickness at every x,
    measured on its curves (not at the grid's columns), so its elements
    are thick_min / rows to thick_max / rows tall:
    the Courant rule takes the smallest height (hz), the resolution
    check the largest (resolution_report). Rows not given are about
    one per hx of each layer's largest thickness; where those would
    be refused and one per hx of its smallest thickness would not,
    the latter are used, with a warning.

    Args:
        sem_dir     (str)     : the deck folder
        model       (Model)   : read_model's
        src_xz      (array)   : [m] (x, depth) of the source
        rec_xz      (array)   : [m] [n, 2] (x, depth) of the receivers
        settings    (Settings): nt, dt, fpeak and the rest
        par_text    (str)     : the installation's Par_file
        source_text (str)     : the installation's SOURCE
        wavelet     (array)   : nt samples at k dt, or None for the
                                solver's own Ricker
        log         (fn)      : where notes go

    Every check is made before any file is written: a refused deck
    writes nothing, and a folder that held a deck keeps it. A deck
    that builds into such a folder removes the files of DATA_FILES it
    does not write, and no other file.

    Returns:
        dict: the deck, as deck.json records it.
    '''
    deck, files = _compose(sem_dir, model, src_xz, rec_xz, settings, par_text,
                           source_text, wavelet=wavelet, log=log)
    _write_files(sem_dir, files)
    return deck


def _write_files(sem_dir, files):
    '''
    write a composed deck's DATA/ files, by name, and make its
    OUTPUT_FILES/. Into a folder that holds a deck (DATA/Par_file),
    the files of DATA_FILES this deck does not write (tomo_file.xyz of
    a tomographic deck, stf.txt of a wavelet) are removed, so DATA/
    matches deck.json; no other file is touched (#459).
    '''
    extra = sorted(set(files) - set(DATA_FILES))
    if extra:
        raise Specfem2dError(f'internal: DATA_FILES does not name {extra}')
    d     = Path(sem_dir, 'DATA')
    stale = [d / n for n in DATA_FILES if n not in files] if (d / 'Par_file').is_file() else []
    d.mkdir(parents=True, exist_ok=True)
    Path(sem_dir, 'OUTPUT_FILES').mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (d / name).write_text(text)
    for f in stale:
        if f.is_file():
            f.unlink()


def _compose(sem_dir, model, src_xz, rec_xz, settings, par_text, source_text,
             wavelet=None, log=_stderr):
    '''
    build's deck and its DATA/ files (name: text), every check made
    and nothing written; the arguments are build's.
    '''
    files  = {}
    s      = _read_text(settings)
    _check_settings(s)
    x, z   = np.asarray(model.x, float), np.asarray(model.z, float)
    vp, vs, rho = model.vp, model.vs, model.rho
    nz, nx = vp.shape
    nt, dt, fpeak, hx = int(s.nt), float(s.dt), float(s.fpeak), float(s.hx)
    if x.size != nx or z.size != nz:
        raise Specfem2dError(f'grid axes ({nx}, {nz}) do not match the fields {vp.shape}')
    if abs(z[0]) > 1e-9:
        raise Specfem2dError(f'the model must start at the sea surface: the depth '
                             f'axis origin is {z[0]:g}, not 0')
    dxg, dzg = float(x[1] - x[0]), float(z[1] - z[0])
    if dxg <= 0 or dzg <= 0:
        raise Specfem2dError(f'axes must increase (x step {dxg:g}, depth step {dzg:g}): '
                             f'depth is positive down')
    curves   = np.atleast_2d(np.asarray(model.curves, float))
    curves_x = np.asarray(model.cx, float)
    nk       = curves.shape[0]
    l0, l1   = float(x[0]), float(x[-1])
    if curves_x[0] > l0 + 1e-9 or curves_x[-1] < l1 - 1e-9:
        raise Specfem2dError(f'the interface curves (x {curves_x[0]:g} to {curves_x[-1]:g}) '
                             f'do not span the model (x {l0:g} to {l1:g})')
    if (np.diff(curves, axis=0) < 0).any():
        raise Specfem2dError('interfaces cross: they must be ordered top-down and '
                             'single-valued')
    ## the interfaces at the grid columns, linear along the curve samples
    cg = np.array([np.interp(x, curves_x, c) for c in curves])
    layers, lay = analyse_layers(x, z, vp, vs, rho, model.eps, model.delta,
                                 model.theta, cg)
    if layers[0]['kind'] == 'empty':
        raise Specfem2dError('the model has no water: no sample lies above the sea '
                             'floor. this bridge builds marine models, water over a '
                             'sea floor, and a land model is not built')
    ## a layer of no thickness at a column cannot hold its element rows
    for ly in layers:
        if ly['thick_min'] is not None and ly['thick_min'] <= 0:
            k    = ly['index']
            top  = np.zeros(nx) if k == 0 else cg[k - 1]
            gone = np.flatnonzero(cg[k] - top <= 0)
            raise Specfem2dError(f'layer {k} ({ly["kind"]}) has no thickness at '
                                 f'{gone.size} of {nx} columns, the first at x = '
                                 f'{x[gone[0]]:g} m: its top and its bottom meet there, '
                                 f'and a layer that pinches out cannot hold its '
                                 f'element rows')
    ## the gridded sea floor agrees with curve 0 within one depth step
    first = np.array([z[np.argmax(vs[:, i] > 0)] if (vs[:, i] > 0).any() else np.inf
                      for i in range(nx)])
    off = first - cg[0]
    if (off < -1e-9).any() or (off > dzg + 1e-9).any():
        raise Specfem2dError(f'the gridded sea floor (first vs > 0 sample) is '
                             f'{off.min():g} to {off.max():g} m from the sea-floor '
                             f'curve: it must lie within one depth step ({dzg:g} m) '
                             f'below it')
    zbot = float(z[-1] if s.zbot is None else s.zbot)
    if zbot <= cg[-1].max():
        raise Specfem2dError(f'the flat bottom (depth {zbot:g}) must lie below the '
                             f'deepest interface ({cg[-1].max():g})')

    ## ---- the box
    if abs((l1 - l0) / hx - round((l1 - l0) / hx)) > 1e-9:
        raise Specfem2dError(f'hx = {hx:g} must divide the model length {l1 - l0:g}')
    n_half  = int(math.ceil(s.pad / hx - 1e-9))
    n_pad   = 2 * n_half if s.pad_sem is None else int(math.ceil(s.pad_sem / hx - 1e-9))
    pad_sem = n_pad * hx
    pml_elems = s.pml_elems
    if s.pml:
        if pml_elems is None:
            pml_elems = n_pad // 2
        pml_elems = int(pml_elems)                  # a whole number (checked), written as one
        if pml_elems > n_pad:
            raise Specfem2dError(f'a C-PML of {pml_elems} elements does not fit the '
                                 f'{n_pad}-element pad')
        if pml_elems < 1:
            given = f'pad={s.pad:g}' if s.pad_sem is None else f'pad_sem={s.pad_sem:g}'
            raise Specfem2dError(f'pml needs a pad: {given} m gives {pml_elems} '
                                 f'C-PML elements')
    else:
        pml_elems = 0
    n_taper = n_pad - pml_elems
    ## ---- the mesher's curves: the interfaces at their own x sampling,
    ## held constant into the pads
    slab_rows = pml_elems
    zslab     = slab_rows * hx
    ztop      = zbot + zslab
    xmin      = l0 - pad_sem
    xmax      = l1 + pad_sem
    dcx = float(curves_x[1] - curves_x[0]) if curves_x.size > 1 else (xmax - xmin)
    k0  = int(math.ceil((xmin - curves_x[0]) / dcx - 1e-9))
    k1  = int(math.floor((xmax - curves_x[0]) / dcx + 1e-9))
    xi  = curves_x[0] + dcx * np.arange(k0, k1 + 1)
    if xi[0] > xmin + 1e-9:
        xi = np.concatenate([[xmin], xi])
    if xi[-1] < xmax - 1e-9:
        xi = np.append(xi, xmax)
    xic   = np.clip(xi, curves_x[0], curves_x[-1])
    cpad  = np.array([np.interp(xic, curves_x, c) for c in curves])
    if (ztop - cpad[-1]).min() <= zslab:
        raise Specfem2dError('the deepest interface reaches the C-PML slab')
    ## the mesher's curves are linear between their own samples, which
    ## need not fall on the grid's columns: a layer of no thickness at
    ## one of them has elements of no height there too
    thick = np.vstack([cpad[:1], np.diff(cpad, axis=0)])
    for k in range(nk):
        gone = np.flatnonzero(thick[k] <= 0)
        if gone.size:
            raise Specfem2dError(f'layer {k} ({layers[k]["kind"]}) has no thickness at '
                                 f'{gone.size} of {xi.size} samples of the mesher\'s '
                                 f'curves, the first at x = {xi[gone[0]]:g} m: its top '
                                 f'and its bottom meet there, and a layer that pinches out '
                                 f'cannot hold its element rows')
    ## a layer's thickness, and so its element heights, are those of the
    ## mesher's curves: a horizon sampled more finely than the grid is
    ## thinner or thicker between the columns than at them (#212)
    for k in range(nk):
        layers[k]['thick_min'] = float(thick[k].min())
        layers[k]['thick_max'] = float(thick[k].max())

    rows = s.rows
    if rows is None:
        ## about one row per hx where each layer is thickest: the guard
        ## judges a layer on its tallest elements (#140), so rows taken
        ## where it is thinnest refused most models with relief. where
        ## those would be refused (elements far flatter than wide, or
        ## too many solver steps per sample) and the thinnest point's
        ## would not, the thinnest point's are kept: that deck built
        ## before, and it still builds, with a warning
        rows = _rows_by_hx(layers, 'thick_max', zbot - float(cpad[-1].min()), hx)
        thin = _rows_by_hx(layers, 'thick_min', zbot - float(cpad[-1].max()), hx)
        if thin != rows:
            new = _refusals(layers, rows, pml_elems, hx, zbot, cpad, fpeak, dt, s)
            if new and not _refusals(layers, thin, pml_elems, hx, zbot, cpad, fpeak, dt, s):
                log(f'warning, rows: rows={rows}, one per hx of each layer\'s largest '
                    f'thickness, would be refused by the guard ({new[0]}); the deck is built '
                    f'with rows={thin}, one per hx of its smallest thickness, which are '
                    f'not. Settings.rows chooses them by hand')
                rows = thin
    rows = [int(r) for r in rows]
    if len(rows) != nk + 1:
        raise Specfem2dError(f'rows has {len(rows)} entries; the model has {nk + 1} '
                             f'layers (water and {nk})')
    if min(rows) < 1:
        raise Specfem2dError(f'every layer needs at least one element row: rows={rows}')
    nx_el     = int(round((l1 - l0) / hx)) + 2 * n_pad
    all_rows  = rows + [slab_rows]
    nz_el     = sum(all_rows)
    if s.pml and layers[-1]['kind'] not in ('iso', 'tomo'):
        raise Specfem2dError(f'with pml the bottom layer feeds the C-PML slab and must '
                             f'be isotropic (it is {layers[-1]["kind"]})')

    ## ---- interfaces.dat (the solver's z up)
    clist = [[(xmin, 0.0), (xmax, 0.0)], [(xmin, zslab), (xmax, zslab)]]
    for k in range(nk - 1, -1, -1):
        clist.append(list(zip(xi, ztop - cpad[k])))
    clist.append([(xmin, ztop), (xmax, ztop)])
    if slab_rows == 0:
        clist = clist[1:]                           # no slab: the bottom curve is the box's
    rows_up = list(reversed(all_rows)) if slab_rows else list(reversed(rows))
    lines   = [' %d\n' % len(clist)]
    for c in clist:
        lines.append(' %d\n' % len(c))
        lines += [' %.6f %.6f\n' % (xx, zz) for xx, zz in c]
    lines += [' %d\n' % n for n in rows_up]
    files['interfaces.dat'] = ''.join(lines)

    ## ---- the tomography grid: the model grid, extended constant into
    ## the pads and down to the box bottom when the bottom layer is
    ## tomographic (the C-PML slab samples it). its depth range is the
    ## tomographic layers' on the mesher's curves, which a horizon
    ## sampled more finely than the grid takes above or below the
    ## columns (#464)
    tomo_layers  = [ly['index'] for ly in layers if ly['kind'] == 'tomo']
    tomo_written = False
    if tomo_layers:
        kx0 = int(math.floor((xmin - x[0]) / dxg + 1e-9))
        kx1 = int(math.ceil((xmax - x[0]) / dxg - 1e-9))
        xt  = x[0] + dxg * np.arange(kx0, kx1 + 1)
        ixt = np.clip(np.rint((np.clip(xt, x[0], x[-1]) - x[0]) / dxg).astype(int), 0, nx - 1)
        tomo_top = min(cpad[k - 1].min() for k in tomo_layers)
        tomo_bot = ztop if nk in tomo_layers else max(cpad[k].max() for k in tomo_layers)
        kz0 = max(0, int(math.floor((tomo_top - z[0]) / dzg + 1e-9)) - TOMO_MARGIN)
        kz1 = int(math.ceil((min(ztop, tomo_bot + TOMO_MARGIN * dzg) - z[0]) / dzg - 1e-9))
        zt  = z[0] + dzg * np.arange(kz0, kz1 + 1)
        izt = np.clip(np.rint((np.clip(zt, z[0], z[-1]) - z[0]) / dzg).astype(int), 0, nz - 1)
        cols_without = [i for i in range(nx) if not np.isin(lay[:, i], tomo_layers).any()]
        if cols_without:
            raise Specfem2dError(f'{len(cols_without)} grid columns hold no tomographic '
                                 f'sample (a tomographic layer thinner than the depth '
                                 f'step {dzg:g} m?)')
        ## column by column: a sample outside every tomographic layer
        ## takes the nearest tomographic sample, so the solver's
        ## bilinear lookup never mixes water or a homogeneous layer in
        fill = []
        for f in (vp, vs, rho):
            g = f.copy()
            for i in range(nx):
                col = np.isin(lay[:, i], tomo_layers)
                jj  = np.where(col)[0]
                j0, j1 = jj[0], jj[-1]
                g[:j0, i]     = f[j0, i]
                g[j1 + 1:, i] = f[j1, i]
                inside = np.zeros(nz, bool)
                inside[j0:j1 + 1] = True
                for j in np.where(inside & ~col)[0]:
                    up = jj[jj < j].max()
                    dn = jj[jj > j].min()
                    g[j, i] = f[up, i] if (j - up) <= (dn - j) else f[dn, i]
            fill.append(g[np.ix_(izt, ixt)][::-1])  # rows from the deepest (z_sem lowest)
        zt_sem = (ztop - zt)[::-1]
        t_vp, t_vs, t_rh = fill
        with io.StringIO() as fp:
            fp.write('%.6f %.6f %.6f %.6f\n' % (xt[0], zt_sem[0], xt[-1], zt_sem[-1]))
            fp.write('%.6f %.6f\n' % (dxg, dzg))
            fp.write('%d %d\n' % (len(xt), len(zt_sem)))
            fp.write('%.3f %.3f %.3f %.3f %.3f %.3f\n' % (t_vp.min(), t_vp.max(), t_vs.min(),
                                                         t_vs.max(), t_rh.min(), t_rh.max()))
            gx = np.broadcast_to(xt[None, :], t_vp.shape)
            gz = np.broadcast_to(zt_sem[:, None], t_vp.shape)
            np.savetxt(fp, np.column_stack([gx.ravel(), gz.ravel(), t_vp.ravel(),
                                            t_vs.ravel(), t_rh.ravel()]),
                       fmt='%.3f %.3f %.4f %.4f %.4f')
            files['tomo_file.xyz'] = fp.getvalue()
        tomo_written = True
        if (xt[0] > xmin + 1e-9 or xt[-1] < xmax - 1e-9 or zt[0] > tomo_top - 1e-9
                or zt[-1] < min(ztop, tomo_bot) - 1e-9):
            raise Specfem2dError('internal: the tomography grid does not cover the '
                                 'tomographic layers')

    ## ---- materials: 1 the water, 2 the tomography (if any), the
    ## homogeneous layers top-down, then for each anisotropic layer its
    ## isotropic C-PML twin and the taper bands
    w      = layers[0]
    mats   = ['1 1 %s %s 0.d0 0 0 9999 9999 0 0 0 0 0 0' % (_fd(w['rho']), _fd(w['vp']))]
    matnum = {0: 1}
    if tomo_layers:
        mats.append('2 -1 0 0 1 0 0 0 0 0 0 0 0 0 0')
        for k in tomo_layers:
            matnum[k] = 2
    for ly in layers[1:]:
        if ly['kind'] in ('iso', 'aniso'):
            n = len(mats) + 1
            matnum[ly['index']] = n
            if ly['kind'] == 'iso':
                mats.append('%d 1 %s %s %s 0 0 9999 9999 0 0 0 0 0 0'
                            % (n, _fd(ly['rho']), _fd(ly['vp']), _fd(ly['vs'])))
            else:
                c = _voigt_line(ly['rho'], ly['vp'], ly['vs'], ly['eps'], ly['delta'], ly['theta'])
                mats.append('%d 2 %s %s %s %s %s %s %s %s %s %s 0 9999 9999'
                            % ((n, _fd(ly['rho'])) + tuple('%.8e' % v if v != 0.0 else '0'
                                                          for v in c)))
        elif ly['kind'] == 'empty':
            raise Specfem2dError(f'layer {ly["index"]} holds no grid sample (thinner '
                                 f'than the depth step?)')
    ## the taper bands, only with a C-PML (it is what mishandles anisotropy)
    taper_cols = ([c.size for c in np.array_split(np.arange(n_taper), min(N_TAPER, max(n_taper, 1)))]
                  if (n_taper and s.pml) else [])
    steps    = len(taper_cols)
    iso_twin = {}
    band_mat = {}
    for ly in layers[1:]:
        if ly['kind'] != 'aniso' or not s.pml:
            continue
        n0 = len(mats) + 1
        iso_twin[ly['index']] = n0
        mats.append('%d 1 %s %s %s 0 0 9999 9999 0 0 0 0 0 0'
                    % (n0, _fd(ly['rho']), _fd(ly['vp']), _fd(ly['vs'])))
        band_mat[ly['index']] = {}
        for kb in range(1, steps):
            f = 1.0 - kb / steps
            c = _voigt_line(ly['rho'], ly['vp'], ly['vs'], ly['eps'] * f, ly['delta'] * f,
                            ly['theta'])
            mats.append('%d 2 %s %s %s %s %s %s %s %s %s %s 0 9999 9999'
                        % ((n0 + kb, _fd(ly['rho'])) + tuple('%.8e' % v if v != 0.0 else '0'
                                                            for v in c)))
            band_mat[ly['index']][kb] = n0 + kb

    ## ---- regions, bottom-up (rows from 1 at the bottom): the slab, the
    ## layers K to 1, the water
    regions = []
    r       = np.cumsum([0] + rows_up)
    ridx    = 0
    if slab_rows:
        regions.append((1, nx_el, r[0] + 1, r[1], matnum[nk]))
        ridx = 1
    for k in range(nk, -1, -1):
        ra, rb = r[ridx] + 1, r[ridx + 1]
        ridx  += 1
        ly     = layers[k]
        if ly['kind'] == 'aniso' and s.pml:
            m_iso = iso_twin[k]
            regions.append((1, pml_elems, ra, rb, m_iso))
            regions.append((nx_el - pml_elems + 1, nx_el, ra, rb, m_iso))
            col = pml_elems
            for kb, ncol in enumerate(reversed(taper_cols)):
                kk  = steps - 1 - kb
                mat = m_iso if kk == steps - 1 else band_mat[k][kk + 1]
                regions.append((col + 1, col + ncol, ra, rb, mat))
                regions.append((nx_el - col - ncol + 1, nx_el - col, ra, rb, mat))
                col += ncol
            if col != n_pad:
                raise Specfem2dError('internal: the taper bands do not fill the pad')
            regions.append((n_pad + 1, nx_el - n_pad, ra, rb, matnum[k]))
        else:
            regions.append((1, nx_el, ra, rb, matnum[k]))
    reg_lines = ['%d %d %d %d %d' % tuple(int(v) for v in rg) for rg in regions]

    ## ---- the time step: stability here, resolution and cost reported.
    ## the mesher spreads a layer's rows over its thickness at every x:
    ## its smallest element height (hz) sets the step, its largest
    ## (hz_max) the resolution. the bottom layer ends at the flat zbot
    hz, hz_max, vmax, k_dt, dt_sugg, m = _time_step(layers, rows, slab_rows, zslab, hx, zbot,
                                                    cpad, s.courant, dt)
    big_dt  = dt / m
    nstep   = nt * m
    res     = resolution_report(layers, hz, hx, fpeak, m, s, log=log, hz_max=hz_max,
                                dt_bind={'layer': k_dt, 'h': min(hx, hz[k_dt]),
                                         'vmax': vmax[k_dt]})
    t0      = 1.5 / fpeak
    ## a count of solver steps, written as an integer however it is given (#214)
    seis    = int(max(m, (min(nstep, s.seismos_every) // m) * m))

    ## ---- stations (x unchanged; depth to z_sem)
    rec_xz = np.asarray(rec_xz, float).reshape(-1, 2)
    if ((rec_xz[:, 0] < xmin).any() or (rec_xz[:, 0] > xmax).any()
            or (rec_xz[:, 1] < 0).any() or (rec_xz[:, 1] > zbot).any()):
        raise Specfem2dError(f'a receiver lies outside the box (x {xmin:g} to {xmax:g}, '
                             f'depth 0 to {zbot:g})')
    st = ['S%04d AA %.6f %.6f 0.0 0.0\n' % (i + 1, xx, ztop - zz)
          for i, (xx, zz) in enumerate(rec_xz)]
    files['STATIONS'] = ''.join(st)

    ## ---- SOURCE (the template patched) and an external wavelet
    xs, zs = float(src_xz[0]), float(src_xz[1])
    if not (xmin <= xs <= xmax and 0 <= zs <= zbot):
        raise Specfem2dError(f'the source ({xs:g}, {zs:g}) lies outside the box')
    ## a factor of zero is zero, not the default, and says so (#467);
    ## None or blank text is not given
    given  = s.factor is not None and not (isinstance(s.factor, str) and not s.factor.strip())
    factor = s.factor if given else (FACTOR_RICKER if wavelet is None else FACTOR_WAV)
    if given and _amplitude(factor) == 0:
        log(f'warning, factor: Settings.factor = {factor}: the source then has zero amplitude, '
            f'and every seismogram is zero')
    spatch = {'xs': '%.6f' % xs, 'zs': '%.6f' % (ztop - zs), 'f0': '%.6f' % fpeak,
              'factor': str(factor), 'source_type': '1'}
    if wavelet is None:
        spatch['time_function_type'] = '1'
    else:
        wavelet = np.asarray(wavelet, float)
        if wavelet.size != nt:
            raise Specfem2dError(f'the wavelet has {wavelet.size} samples, nt = {nt}')
        stf = resample_wavelet(wavelet, m)          # values at (it - 1) DT
        files['stf.txt'] = ''.join('%.9e %.12e\n' % (it * big_dt - t0, stf[it])
                                   for it in range(nstep))
        spatch['time_function_type']  = '8'
        spatch['name_of_source_file'] = './DATA/stf.txt'
    files['SOURCE'] = patch_keys(source_text, spatch, 'SOURCE')

    ## ---- Par_file (the template patched)
    ppatch = {'title': s.title, 'SIMULATION_TYPE': '1', 'NPROC': '1', 'P_SV': '.true.',
              'NSTEP': str(nstep), 'DT': '%.17e' % big_dt, 'time_stepping_scheme': '1',
              'MODEL': 'default', 'NSOURCES': '1', 'initialfield': '.false.',
              'seismotype': '2,4', 'NTSTEP_BETWEEN_OUTPUT_SEISMOS': str(seis),
              'NTSTEP_BETWEEN_OUTPUT_SAMPLE': str(m), 'USER_T0': '%.6fd0' % t0,
              'save_ASCII_seismograms': '.false.', 'save_binary_seismograms_single': '.true.',
              'save_binary_seismograms_double': '.false.', 'use_existing_STATIONS': '.true.',
              'PML_BOUNDARY_CONDITIONS': '.true.' if s.pml else '.false.',
              'NELEM_PML_THICKNESS': str(max(pml_elems, 1)),
              'STACEY_ABSORBING_CONDITIONS': '.false.' if s.pml else '.true.',
              'TOMOGRAPHY_FILE': './DATA/tomo_file.xyz', 'read_external_mesh': '.false.',
              'interfacesfile': 'interfaces.dat', 'xmin': '%.6fd0' % xmin,
              'xmax': '%.6fd0' % xmax, 'nx': str(nx_el), 'absorbbottom': '.true.',
              'absorbright': '.true.', 'absorbtop': '.false.', 'absorbleft': '.true.',
              'NTSTEP_BETWEEN_OUTPUT_INFO': '2000', 'output_color_image': '.false.',
              'NTSTEP_BETWEEN_OUTPUT_IMAGES': str(nstep)}
    ppatch.update({k: str(v) for k, v in s.par.items()})
    ptxt = patch_keys(par_text, ppatch, 'Par_file')
    ptxt = replace_block(ptxt, 'nbmodels', mats, 'Par_file')
    ptxt = replace_block(ptxt, 'nbregions', reg_lines, 'Par_file')
    files['Par_file'] = ptxt

    kinds = {ly['index']: ly['kind'] for ly in layers}
    deck  = {
        'writer': 'gabbro.bridge.specfem2d', 'title': s.title,
        'model': {'x0': l0, 'x1': l1, 'dx': dxg, 'dz': dzg, 'nx': nx, 'nz': nz,
                  'n_interfaces': nk,
                  'layers': [{'index': ly['index'], 'kind': ly['kind'], 'vp': ly.get('vp'),
                              'vs': ly.get('vs'), 'rho': ly.get('rho'), 'eps': ly.get('eps'),
                              'delta': ly.get('delta'), 'theta': ly.get('theta'),
                              'vmax': ly.get('vmax'), 'thick_min': ly['thick_min'],
                              'thick_max': ly['thick_max'], 'material': matnum.get(ly['index'])}
                             for ly in layers]},
        'pad': float(s.pad), 'pad_sem': pad_sem, 'hx': hx, 'rows': rows,
        'pml_slab_rows': slab_rows, 'nx_el': nx_el, 'nz_el': nz_el,
        'n_elements': nx_el * nz_el, 'pml_elems': pml_elems, 'n_taper': n_taper,
        'taper_bands': steps, 'pml': bool(s.pml), 'ZTOP': ztop, 'ZBOT': zbot,
        'ZSLAB': zslab, 'xmin': xmin, 'xmax': xmax, 'f0': fpeak,
        'source': {'x': xs, 'depth': zs, 'factor': str(factor),
                   'stf': 'external' if wavelet is not None else 'ricker'},
        'DT': float(big_dt), 'dt_suggested': float(dt_sugg), 'NSTEP': nstep, 'sample': m,
        't0': t0, 'resolution': res, 'record': float(nt * dt),
        'rsf': {'nt': nt, 'dt': dt, 'ot': 0.0, 'time': 't = k dt = solver file time + t0',
                'vz': 'positive down (the solver\'s sign flipped)',
                'axes': 'receiver, component, time, shot'},
        'receivers': {'x': rec_xz[:, 0].tolist(), 'depth': rec_xz[:, 1].tolist()},
        'nrec': len(st), 'tomo_file': tomo_written,
        'materials': {'water': [w['rho'], w['vp']], 'lines': mats, 'kinds': kinds},
        'conventions': 'docs/specs/specfem2d-bridge-v1.md'}
    log(f'deck {sem_dir}: box x {xmin:g} to {xmax:g} m, {nx_el} x {nz_el} = '
        f'{nx_el * nz_el} elements (rows {rows} and a slab of {slab_rows}), C-PML '
        f'{pml_elems} elements, taper {n_taper} columns in {steps} bands; DT '
        f'{big_dt:.4e} = dt / {m} (Courant rule {dt_sugg:.4e}), NSTEP {nstep}, '
        f'{len(st)} stations; layers: '
        + ', '.join(f'{k}:{v}' for k, v in kinds.items()))
    ppw = '%.2f' % res['ppw_min'] if res['ppw_min'] is not None else 'n/a'
    log(f'  resolution: {ppw} GLL points per minimum wavelength (layer '
        f'{res["ppw_min_layer"]} binds), aspect '
        + ('%.1f:1' % res['aspect_max'] if res['aspect_max'] is not None else 'n/a')
        + f', {res["m"]} solver steps per sample (warn {s.ppw_warn:.1f}, refuse '
          f'{s.ppw_refuse:.1f})')
    return deck, files


def write_deck(root, vp, vs, rho, sou, rec, settings, par_template, source_template,
               eps=None, delta=None, theta=None, interfaces=None, wav=None, axes=None,
               log=_stderr):
    '''
    Check and write the deck of one model, one sub-deck per shot
    (root/shot0000, ...) when sou holds more than one: DATA/ and
    deck.json in each, which records every input and the checks.

    Args:
        root            (str)     : the deck folder
        vp, vs, rho     (str)     : RSF models (read_model)
        sou, rec        (str)     : RSF points, n1 = 2 (x, depth), n2 = n
        settings        (Settings): the deck's settings
        par_template    (str)     : the installation's Par_file
        source_template (str)     : the installation's SOURCE
        eps, delta, theta (str)   : optional anisotropy models
        interfaces      (str)     : optional RSF curves (read_model)
        wav             (str)     : optional RSF wavelet, n1 = nt,
                                    d1 = dt, o1 = 0, injected verbatim
        axes            (str)     : xz or zx, for unlabelled files
        log             (fn)      : where notes go

    Returns:
        list: one deck dict per shot, as deck.json records it.
    '''
    t_start = time.time()
    s       = _read_text(Settings(**asdict(settings)))
    model   = read_model(vp, vs, rho, eps, delta, theta, interfaces, axes, log)
    src     = read_points(sou, 'sou')
    rcv     = read_points(rec, 'rec')
    w       = None
    if wav is not None:
        w, nt, dt = read_wavelet(wav)
        if (s.nt is not None and s.nt != nt) or (s.dt is not None and abs(s.dt - dt) > 1e-12):
            raise Specfem2dError(f'nt and dt disagree with the wavelet\'s axis ({nt}, {dt:g})')
        s.nt, s.dt = nt, dt
        if s.fpeak is None:
            ## the amplitude spectrum's peak: for the t0 rule and the checks only
            f       = np.fft.rfftfreq(8 * nt, dt)
            s.fpeak = float(f[np.argmax(np.abs(np.fft.rfft(w, 8 * nt)))])
            log(f'wav: no fpeak, the spectral peak {s.fpeak:.4g} Hz is used for the '
                f't0 rule')
    elif s.fpeak is None or s.nt is None or s.dt is None:
        raise Specfem2dError('give wav=, or Settings fpeak, nt and dt')
    _check_settings(s)
    ptext  = Path(par_template).read_text()
    stext  = Path(source_template).read_text()
    root   = Path(root)
    nshot  = src.shape[0]
    decks  = []
    from .. import __version__
    ## every shot composed (and checked) before any file is written
    shots = []
    for k in range(nshot):
        sd   = root if nshot == 1 else root / ('shot%04d' % k)
        sk   = Settings(**asdict(s))
        if nshot > 1:
            sk.title = f'{s.title} shot {k}'
        shots.append((sd, sk) + _compose(sd, model, src[k], rcv, sk, ptext, stext,
                                         wavelet=w, log=log))
    ## every deck.json composed before any file is written: a float
    ## that is not finite stops it there (#458)
    texts = []
    for k, (sd, sk, deck, files) in enumerate(shots):
        deck['inputs'] = {name: (str(v) if not isinstance(v, tuple) else 'array')
                          for name, v in (('vp', vp), ('vs', vs), ('rho', rho), ('eps', eps),
                                          ('delta', delta), ('theta', theta),
                                          ('interfaces', interfaces), ('wav', wav),
                                          ('sou', sou), ('rec', rec),
                                          ('par_template', par_template),
                                          ('source_template', source_template))
                          if v is not None}
        deck.update({'shot': k, 'nshot': nshot, 'settings': asdict(sk),
                     'written': time.strftime('%Y-%m-%d %H:%M %Z'), 'gabbro': __version__,
                     'seconds': round(time.time() - t_start, 1)})
        texts.append(_json_dumps(deck))
    for (sd, sk, deck, files), text in zip(shots, texts):
        _write_files(sd, files)
        (sd / 'deck.json').write_text(text)
        decks.append(deck)
    return decks


def _json(v):
    if isinstance(v, np.generic):
        return v.item()
    if isinstance(v, np.ndarray):
        return v.tolist()
    return str(v)


def _json_text(v):
    '''
    v as deck.json records it, RFC 8259 json: a float that is not
    finite as the text that names it (NONFIN: an infinite limit, say),
    through dicts, lists and
    tuples; every other value as it is (#458).
    '''
    if isinstance(v, dict):
        return {k: _json_text(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_json_text(x) for x in v]
    if isinstance(v, (float, np.floating)) and not math.isfinite(v):
        return NONFIN[0] if math.isnan(v) else NONFIN[1 if v > 0 else 2]
    return v


def _json_dumps(deck):
    '''the text of deck.json: deck as _json_text records it, a value
    json does not take through _json and then _json_text, so that no
    float that is not finite is written as a bare NaN or Infinity.'''
    return json.dumps(_json_text(deck), indent=1, allow_nan=False,
                      default=lambda o: _json_text(_json(o))) + '\n'


def _json_number(v):
    '''v of deck.json where a number is expected, read back: the text
    of a float that is not finite (NONFIN) as that float, through dicts
    and lists.'''
    if isinstance(v, dict):
        return {k: _json_number(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_json_number(x) for x in v]
    return float(v) if isinstance(v, str) and v in NONFIN else v


def _read_deck(path):
    '''
    A deck.json read back, its numbers as numbers: the text "inf",
    "-inf" or "nan" (NONFIN) of any number of the settings (text and
    dicts left as they are) and of the resolution report (its
    sentences left as they are), as that float (#458).

    Args:
        path (str): the deck.json

    Returns:
        dict: the deck.
    '''
    deck = json.loads(Path(path).read_text())
    text = {f.name for f in fields(Settings) if f.type in (str, dict)}
    if isinstance(deck.get('settings'), dict):
        deck['settings'] = {k: v if k in text else _json_number(v)
                            for k, v in deck['settings'].items()}
    if isinstance(deck.get('resolution'), dict):
        deck['resolution'] = {k: v if k in ('warnings', 'refusals') else _json_number(v)
                              for k, v in deck['resolution'].items()}
    for k in ('t0', 'ZTOP'):
        if k in deck:
            deck[k] = _json_number(deck[k])
    return deck


## ---------------------------------------------------------------- runs

def shot_dirs(root):
    '''the deck folders under root: root itself, or its shot* folders.'''
    root = Path(root)
    if (root / 'DATA').is_dir():
        return [root]
    subs = sorted(p for p in root.glob('shot[0-9][0-9][0-9][0-9]') if (p / 'DATA').is_dir())
    if not subs:
        raise Specfem2dError(f'{root} holds no DATA/ folder and no shot*/DATA/ folders')
    return subs


def _run(cmd, cwd, env, log):
    with open(log, 'w') as f:
        return subprocess.call(cmd, cwd=cwd, env=env, stdout=f, stderr=subprocess.STDOUT)


def run_deck(root, install, log=_stderr):
    '''
    xmeshfem2D then xspecfem2D in each deck folder of root; their logs
    go to OUTPUT_FILES/mesh.log and solver.log. Success is exit 0 and
    the solver's closing line in its log, recorded in
    OUTPUT_FILES/done; a deck with done is not run again.

    Returns:
        list: the solver's wall time [s] per deck, 0 for one already done.
    '''
    walls = []
    for d in shot_dirs(root):
        out  = d / 'OUTPUT_FILES'
        out.mkdir(exist_ok=True)
        done = out / 'done'
        if done.exists():
            walls.append(0.0)
            continue
        t0 = time.time()
        for prog, name in (('xmeshfem2D', 'mesh.log'), ('xspecfem2D', 'solver.log')):
            rc = _run(install.command(prog), d, install.env, out / name)
            if rc:
                tail = (out / name).read_text(errors='replace').splitlines()[-15:]
                raise Specfem2dError(f'{prog} failed (exit {rc}) in {d}; the last lines '
                                     f'of {out / name}:\n' + '\n'.join(tail))
        txt = (out / 'solver.log').read_text(errors='replace')
        if not any(line in txt for line in SOLVED):
            tail = txt.splitlines()[-15:]
            raise Specfem2dError(f'xspecfem2D in {d} exited 0 without its closing line; '
                                 f'the last lines of solver.log:\n' + '\n'.join(tail))
        wall = time.time() - t0
        done.write_text('%.0f s\n' % wall)
        log(f'SPECFEM2D done in {d} ({wall:.0f} s)')
        walls.append(wall)
    return walls


## ---------------------------------------------------------------- import

def read_par(path):
    '''key to raw value string of a parameter file (the first =
    splits; comments stripped; a key given twice keeps the last).'''
    out = {}
    for line in open(path):
        s = line.split('#', 1)[0].strip()
        if not s or '=' not in s:
            continue
        k, v = s.split('=', 1)
        out[k.strip()] = v.strip()
    return out


def fortran_float(s):
    return float(re.sub(r'[dD]', 'e', s.strip()))


def fortran_bool(s):
    return s.strip().lower() in ('.true.', 'true', 't', '1')


def read_stations(path):
    '''[(name, network, x, z_sem), ...] of a STATIONS file.'''
    st = []
    for line in open(path):
        t = line.split()
        if len(t) >= 4:
            st.append((t[0], t[1], float(t[2]), float(t[3])))
    return st


def deck_info(sem_dir, ztop=None, t0=None):
    '''
    What the import needs of one run: DT, NSTEP, the samples per
    output sample, t0 (the solver's), ZTOP (the solver z of the free
    surface: deck.json's, else ztop), and the stations.

    The solver's sample k (from 0) of a station is the field at time
    step 1 + k sample, file time k DT sample - t0, with t0 = USER_T0
    when positive, else 1.2 / f0 of the source (2 / f0 for types 5
    and 11, 0 for type 10) plus tshift.
    '''
    sem_dir = Path(sem_dir)
    par  = read_par(sem_dir / 'DATA' / 'Par_file')
    dj   = sem_dir / 'deck.json'
    deck = _read_deck(dj) if dj.exists() else None
    try:
        big_dt = fortran_float(par['DT'])
        nstep  = int(par['NSTEP'])
    except (KeyError, ValueError) as exc:
        raise Specfem2dError(f'{sem_dir}/DATA/Par_file: no readable {exc}') from None
    sample  = int(par.get('NTSTEP_BETWEEN_OUTPUT_SAMPLE', '1'))
    user_t0 = fortran_float(par.get('USER_T0', '0'))
    if t0 is None:
        if user_t0 > 0:
            t0 = user_t0
        elif deck is not None and 't0' in deck:
            t0 = float(deck['t0'])
        else:
            src    = read_par(sem_dir / 'DATA' / 'SOURCE')
            f0     = fortran_float(src.get('f0', '0'))
            tft    = int(src.get('time_function_type', '1'))
            tshift = fortran_float(src.get('tshift', '0'))
            hdur   = 1.0 / f0 if f0 > 0 else 0.0
            t0     = (2.0 * hdur if tft in (5, 11) else (0.0 if tft == 10 else 1.2 * hdur)) + tshift
    if ztop is None:
        if deck is not None and 'ZTOP' in deck:
            ztop = float(deck['ZTOP'])
        else:
            raise Specfem2dError(f'{sem_dir}: no deck.json with ZTOP; give ztop= (the '
                                 f'solver z of the free surface, so that depth = '
                                 f'ztop - z_sem)')
    st = read_stations(sem_dir / 'DATA' / 'STATIONS')
    return {'DT': big_dt, 'NSTEP': nstep, 'sample': sample, 'ns': nstep // sample,
            't0': float(t0), 'ZTOP': float(ztop), 'stations': st, 'nrec': len(st),
            'single': fortran_bool(par.get('save_binary_seismograms_single', '.false.')),
            'double': fortran_bool(par.get('save_binary_seismograms_double', '.false.')),
            'ascii': fortran_bool(par.get('save_ASCII_seismograms', '.true.')),
            'seismotype': [int(v) for v in re.split(r'[,\s]+', par.get('seismotype', '1').strip())
                           if v],
            'deck': deck}


def read_outputs(sem_dir, info, comps=COMPS):
    '''
    The seismograms of one run as {comp: array [nrec, ns]}, vz
    positive down (the solver's sign flipped); a component the run did
    not record is absent. Binary double, then single, then ASCII.
    '''
    out  = {}
    od   = Path(sem_dir) / 'OUTPUT_FILES'
    nrec, ns = info['nrec'], info['ns']
    tags = {1: 'd', 2: 'v', 3: 'a'}
    kin  = next((tags[t] for t in (2, 1, 3) if t in info['seismotype']), None)
    for comp in comps:
        got = None
        if comp == 'p':
            cands = [('Up_file_double_p.bin', '<f8'), ('Up_file_single_p.bin', '<f4')]
        else:
            if kin is None:
                continue
            u     = 'Ux' if comp == 'vx' else 'Uz'
            cands = [(f'{u}_file_double_{kin}.bin', '<f8'), (f'{u}_file_single_{kin}.bin', '<f4')]
        for fn, dty in cands:
            p = od / fn
            if p.exists():
                a = np.fromfile(p, dtype=dty)
                if a.size != nrec * ns:
                    raise Specfem2dError(f'{p}: {a.size} samples, expected {nrec} x {ns}')
                got = a.reshape(nrec, ns).astype(np.float64)
                break
        if got is None:
            ext  = 'semp' if comp == 'p' else 'sem' + (kin or 'v')
            chan = 'BXX' if comp == 'vx' else ('BXZ' if comp == 'vz' else 'PRE')
            rows = []
            for name, net, _, _ in info['stations']:
                fn = od / f'{net}.{name}.{chan}.{ext}'
                if not fn.exists():
                    rows = None
                    break
                rows.append(np.loadtxt(fn)[:, 1])
            if rows is None:
                continue
            got = np.array(rows)[:, :ns]
        if comp == 'vz':
            got = -got                               # z positive down
        out[comp] = got
    return out


def import_run(root, out=None, reccoord=None, layout='rct', p=None, vx=None, vz=None,
               ztop=None, t0=None, pack=True, log=_stderr):
    '''
    The seismograms of a run (one deck folder, or the shot folders
    write_deck made) as RSF.

    layout 'rct' writes out: n1 receiver, n2 component (the comps key
    names those recorded among p, vx, vz), n3 t, n4 shot. layout 'trs'
    writes p, vx, vz: n1 t, n2 receiver, n3 shot. vz is positive down;
    t = 0 is the source time function's first sample (the solver's t0
    added back) unless t0 says otherwise (t = solver file time + t0).
    reccoord is the receivers used, n1 = 2 (x, depth), n2 = nrec.

    Args:
        root     (str)  : the run folder (DATA/, OUTPUT_FILES/)
        out      (str)  : the gather of layout rct
        reccoord (str)  : the receivers, optional
        layout   (str)  : rct or trs
        p, vx, vz (str) : the files of layout trs
        ztop     (float): [m] the solver z of the free surface, for a
                          run with no deck.json
        t0       (float): [s] the RSF time of the solver's file time 0
        pack     (bool) : one self-contained file per output
        log      (fn)   : where notes go

    Returns:
        dict: the keys written to the headers.
    '''
    from ..io import rsf
    if layout not in ('rct', 'trs'):
        raise Specfem2dError(f'layout={layout!r}: rct (receiver, component, time) or '
                             f'trs (time, receiver, shot files)')
    if layout == 'rct' and not out:
        raise Specfem2dError('layout rct needs out= (the receiver, component, time file)')
    if layout == 'trs' and not (p or vx or vz):
        raise Specfem2dError('layout trs needs p=, vx= or vz=')
    dirs  = shot_dirs(root)
    infos = [deck_info(d, ztop=ztop) for d in dirs]
    outs  = [read_outputs(d, i) for d, i in zip(dirs, infos)]
    info  = infos[0]
    for d, i in zip(dirs[1:], infos[1:]):
        if (i['ns'], i['nrec'], i['DT'] * i['sample']) != (info['ns'], info['nrec'],
                                                           info['DT'] * info['sample']):
            raise Specfem2dError(f'{d}: its record differs from {dirs[0]}\'s; import '
                                 f'the shots apart')
    comps = [c for c in COMPS if all(c in o for o in outs)]
    if not comps:
        raise Specfem2dError(f'no seismograms found in {dirs[0]}/OUTPUT_FILES')
    log(f'{root}: DT {info["DT"]:.6g} x {info["NSTEP"]} steps, every {info["sample"]} '
        f'-> {info["ns"]} samples of {info["DT"] * info["sample"]:.6g} s; t0 '
        f'{info["t0"]:.6g}; ZTOP {info["ZTOP"]:.6g}; {info["nrec"]} stations; '
        f'{len(dirs)} shot(s); seismotype {info["seismotype"]}')
    ns     = info['ns']
    dt_out = info['DT'] * info['sample']
    tz     = info['t0'] if t0 is None else float(t0)
    ot     = -info['t0'] + tz
    st     = info['stations']
    nshot  = len(dirs)
    base   = {'vz': 'positive down', 'depth': 'positive down, 0 at the sea surface',
              'sem_t0': info['t0'], 'sem_DT': info['DT'], 'sem_sample': info['sample'],
              'convention': 'docs/specs/specfem2d-bridge-v1.md'}
    if reccoord:
        xz = np.array([[x, info['ZTOP'] - zs] for _, _, x, zs in st], dtype=np.float64)
        with rsf.create(reccoord, axes=[rsf.Axis(2, 1.0, 0.0, 'x,z', 'm'),
                                        rsf.Axis(len(st), 1.0, 0.0, 'receiver')],
                        dtype='float64', keys={'depth': base['depth']}, pack=pack) as wr:
            wr.array[:] = xz
    if layout == 'rct':
        keys = dict(base, comps=','.join(comps))
        axes = [rsf.Axis(len(st), 1.0, 0.0, 'receiver'), rsf.Axis(len(comps), 1.0, 0.0, 'comp'),
                rsf.Axis(ns, dt_out, ot, 't', 's'), rsf.Axis(nshot, 1.0, 0.0, 'shot')]
        with rsf.create(out, axes=axes, keys=keys, pack=pack) as wr:
            for k in range(nshot):
                for c, comp in enumerate(comps):
                    wr.array[k, :, c, :] = outs[k][comp].T
        log(f'wrote {out}: {len(st)} receivers x {len(comps)} components '
            f'({",".join(comps)}) x {ns} samples (dt {dt_out:.6g}, o {ot:.6g}) x {nshot} shot(s)')
        return keys
    keys = {}
    for comp, name in (('p', p), ('vx', vx), ('vz', vz)):
        if not name or comp not in comps:
            continue
        keys = dict(base, comp=comp)
        if comp != 'vz':
            keys.pop('vz')
        axes = [rsf.Axis(ns, dt_out, ot, 't', 's'), rsf.Axis(len(st), 1.0, 0.0, 'receiver'),
                rsf.Axis(nshot, 1.0, 0.0, 'shot')]
        with rsf.create(name, axes=axes, keys=keys, pack=pack) as wr:
            for k in range(nshot):
                wr.array[k] = outs[k][comp]
        log(f'wrote {name}: {ns} samples (dt {dt_out:.6g}, o {ot:.6g}) x {len(st)} '
            f'receivers x {nshot} shot(s)')
    return keys

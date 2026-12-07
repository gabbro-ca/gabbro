# MTUQ at arm's length: Green's functions out as SAC, a driver run in its own environment, the posterior back as RSF.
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
# Algorithm:  after Girard (2026), Kilauea MTUQ scripts mt_sf3d_client.py
#             and the r3_mt drivers m1_run.py, m1_refine.py and
#             m1_batch.py, a maintainer's program; the lune coordinates
#             after Tape and Tape (2012), Geophysical Journal
#             International 190(1):476-498,
#             doi:10.1111/j.1365-246X.2012.05491.x.
'''
MTUQ at arm's length: Green's functions out as SAC, a driver run in
its own environment, the posterior back as RSF.

MTUQ (BSD-2-Clause) needs ObsPy, which is LGPL-3.0 and barred as a
gabbro dependency (docs/design/dependency-policy.md), so this module
never imports either. It does three things around a moment-tensor
driver the user installs and runs in an environment of their own:

1. export_greens: the Green's function cubes of
   gabbro.bridge.specfem3d.import_position, written in the layout an
   MTUQ client of SPECFEM3D seismograms reads,
   <dir>/<position>/<net.sta.loc>.<C>.<source>.sac, with an index
   positions.json of every position's latitude, longitude and depth.
2. Driver.run: the driver's stages as separate processes, with a run
   par written from a template and the bridge's overrides, a thread
   cap and a nice level, in the driver's own folder.
3. import_posterior: the posterior on the lune (Tape and Tape, 2012)
   as an RSF histogram over gamma and delta, and its summary as
   header keys.

The driver contract (docs/specs/specfem3d-bridge-v1.md, sect. 6): a
stage is `<python> <script> --par <run par> [--stage <stage>]`, run
in the driver's folder; the refine stage writes, in the par's
out_dir, refine_<run_name>.json (best_depth_km, delta_95, ess,
best_full, dbic_at_zbest) and refine_lune_<run_name>.npz (gamma,
delta, logw, the importance-weighted samples). The maintainer's r3_mt
chain (m1_run.py scan and post, m1_refine.py) is such a driver.

    from gabbro.bridge import mtuq

    mtuq.export_greens(['gf/a.rsf', 'gf/b.rsf'], 'sac_gf')
    drv = mtuq.Driver.resolve(python='~/env/bin/python', home='~/r3_mt')
    par = drv.write_par('template.json', 'run.json', run_name='x', greens_dir='sac_gf', ...)
    drv.run('run.json', 'scan'); drv.run('run.json', 'post'); drv.run('run.json', 'refine')
    mtuq.import_posterior(par['out_dir'], 'x', 'lune.rsf')
'''
import json
import math
import os
import shlex
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ..io import sac

STAGES = {'scan': ('scan_script', ['--stage', 'scan']),
          'post': ('scan_script', ['--stage', 'post']),
          'refine': ('refine_script', [])}


class MtuqError(ValueError):
    '''an environment, a run par or an output this bridge refuses.'''


def _stderr(msg):
    print(f'[mtuq] {msg}', file=sys.stderr)


def _keys(f):
    '''the free header keys of an RSF file, quotes stripped.'''
    return {k: str(v).strip('"') for k, v in f.header.items()}


def _json(path, why):
    '''the json of a file; one that does not read as json is refused,
    naming the file, and why says what it should hold.'''
    try:
        return json.loads(Path(path).read_text())
    except ValueError as exc:
        raise MtuqError(f'{path} does not read as json ({exc}); {why}') from None


## ---------------------------------------------------------------- greens

def export_greens(gf_paths, out_dir, little=True):
    '''
    Write Green's function cubes in the SAC layout of an MTUQ client
    of SPECFEM3D seismograms, and update the index positions.json.
    The source depth is written in evdp in km, the unit of the SAC
    manual and the one MTUQ's SAC reader takes. An index that does
    not read as a json object is refused, naming it, before anything
    is written.

    Args:
        gf_paths (list): RSF cubes of gabbro.bridge.specfem3d.import_position
        out_dir  (str) : the folder of position folders
        little   (bool): little-endian SAC

    Returns:
        dict: the index, position name to lat, lon, depth_km, n_sta.
    '''
    from ..io import rsf
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    idx_path = out / 'positions.json'
    why = 'export_greens writes it as the index of positions, a json object'
    idx = _json(idx_path, why) if idx_path.exists() else {}
    if not isinstance(idx, dict):
        raise MtuqError(f'{idx_path} does not hold a json object; {why}')
    for p in gf_paths:
        f = rsf.open(p)
        with f:
            k     = _keys(f)
            need  = ('position', 'src_lat', 'src_lon', 'src_depth_km', 'components',
                     'sources', 'stations', 'station_lat', 'station_lon', 'station_az')
            miss  = [n for n in need if n not in k]
            if miss or f.ndim != 4:
                raise MtuqError(f'{p} is not a Green\'s function cube of '
                                f'specfem3d.import_position (missing '
                                f'{", ".join(miss) or "the four axes"})')
            t     = f.axes[0]
            comps = k['components'].split(',')
            srcs  = k['sources'].split(',')
            ids   = k['stations'].split(',')
            lat   = [float(x) for x in k['station_lat'].split(',')]
            lon   = [float(x) for x in k['station_lon'].split(',')]
            az    = [float(x) for x in k['station_az'].split(',')]
            gf    = np.asarray(f.array)
            if gf.shape != (len(ids), len(srcs), len(comps), t.n):
                raise MtuqError(f'{p}: shape {gf.shape} does not match its '
                                f'stations, sources and components')
            pos   = k['position']
            d     = out / pos
            ## each source's own record: its first time, interval, count
            ## and offset in the cube, or the cube's axis
            rec   = [(float(a), float(b_), int(n), int(o)) for a, b_, n, o in zip(
                     *(k[x].split(',') for x in ('source_t0', 'source_dt', 'source_n', 'source_k0')))] \
                    if 'source_t0' in k else [(t.o, t.d, t.n, 0)] * len(srcs)
            for i, sid in enumerate(ids):
                net, sta, loc = (sid.split('.') + ['', ''])[:3]
                for j, s in enumerate(srcs):
                    b0, dt, n, k0 = rec[j]
                    for c, comp in enumerate(comps):
                        sac.write(d / f'{sid}.{comp}.{s}.sac', gf[i, j, c, k0:k0 + n], delta=dt,
                                  b=b0, little=little, knetwk=net, kstnm=sta,
                                  khole=loc, kcmpnm=f'{comp}.{s}',
                                  evla=float(k['src_lat']), evlo=float(k['src_lon']),
                                  evdp=float(k['src_depth_km']), stla=lat[i],
                                  stlo=lon[i], baz=az[i])
            idx[pos] = {'lat': float(k['src_lat']), 'lon': float(k['src_lon']),
                        'depth_km': float(k['src_depth_km']), 'n_sta': len(ids)}
        idx_path.write_text(json.dumps(idx, indent=1) + '\n')
    return idx


## ---------------------------------------------------------------- driver

@dataclass
class Driver:
    '''
    A moment-tensor driver in its own environment.

    Args:
        python        (str) : the interpreter of the driver's
                              environment (one that imports mtuq)
        home          (Path): the driver's folder; stages run there
        scan_script   (str) : the script of the scan and post stages
        refine_script (str) : the script of the refine stage
        env           (dict): the environment the stages get
    '''
    python:        str
    home:          Path
    scan_script:   str  = 'm1_run.py'
    refine_script: str  = 'm1_refine.py'
    env:           dict = field(default_factory=dict, repr=False)

    @classmethod
    def resolve(cls, python=None, home=None, scan_script='m1_run.py',
                refine_script='m1_refine.py', env=None, probe=True,
                keep_pythonpath=False):
        '''
        The driver of python (default MTUQ_PYTHON) and home (default
        MTUQ_HOME), checked: the interpreter runs, imports mtuq's
        Origin, and the two scripts exist. The driver runs in its own
        environment: PYTHONPATH and PYTHONHOME are dropped (a folder
        of gabbro's on the path can shadow the driver's packages)
        unless keep_pythonpath is set.

        Returns:
            Driver: the resolved driver.
        '''
        env  = dict(os.environ if env is None else env)
        if not keep_pythonpath:
            for k in ('PYTHONPATH', 'PYTHONHOME'):
                env.pop(k, None)
        py   = python or env.get('MTUQ_PYTHON')
        hd   = home or env.get('MTUQ_HOME')
        if not py or not hd:
            raise MtuqError('no MTUQ driver: set MTUQ_PYTHON to the '
                            'interpreter of an environment with mtuq and '
                            'MTUQ_HOME to the driver\'s folder, or pass '
                            'python= and home=')
        py, hd = os.path.expanduser(py), Path(os.path.expanduser(str(hd)))
        miss = [s for s in (scan_script, refine_script) if not (hd / s).is_file()]
        if miss:
            raise MtuqError(f'{hd} holds no {", ".join(miss)}')
        if probe:
            try:
                r = subprocess.run([py, '-c', 'from mtuq import Origin'], env=env,
                                   capture_output=True, text=True, timeout=120)
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise MtuqError(f'{py} does not run: {exc}') from None
            if r.returncode:
                raise MtuqError(f'{py} cannot import mtuq: '
                                f'{r.stderr.strip().splitlines()[-1:]}')
        return cls(python=py, home=hd, scan_script=scan_script,
                   refine_script=refine_script, env=env)

    def write_par(self, template, path, **overrides):
        '''
        A run par: the template's keys with the overrides set; a path
        the driver resolves against its own folder is made absolute.
        A template that does not read as a json object is refused,
        naming it.

        Args:
            template  (str): the template par (json)
            path      (str): the run par to write
            **overrides    : keys to set (run_name, greens_dir, out_dir,
                             scratch_dir, and any other)

        Returns:
            dict: the run par written.
        '''
        tp  = Path(os.path.expanduser(str(template)))
        why = 'write_par reads a template as a json object of par keys'
        par = _json(tp, why)
        if not isinstance(par, dict):
            raise MtuqError(f'{tp} does not hold a json object; {why}')
        for k in ('run_name', 'out_dir', 'scratch_dir'):
            if k not in par and k not in overrides:
                raise MtuqError(f'{template} has no {k} and none is given')
        par.update(overrides)
        par['_gabbro'] = ('written by gabbro.bridge.mtuq on %s from %s; set: %s'
                          % (time.strftime('%Y-%m-%d %H:%M %Z'), template,
                             ', '.join(sorted(overrides))))
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(par, indent=1) + '\n')
        return par

    def command(self, par, stage):
        '''the argument list of one stage.'''
        if stage not in STAGES:
            raise MtuqError(f'stage {stage!r} is not one of {", ".join(STAGES)}')
        script, extra = STAGES[stage]
        return [self.python, str(self.home / getattr(self, script)),
                '--par', str(Path(par).resolve())] + extra

    def run(self, par, stage, log, threads=1, nice=10):
        '''
        One stage in the driver's folder, its output to log.

        Args:
            par     (str): the run par
            stage   (str): scan, post or refine
            log     (str): the log file
            threads (int): numba, OpenMP and BLAS threads
            nice    (int): the nice level

        Returns:
            float: the wall time [s].
        '''
        env = dict(self.env, NUMBA_NUM_THREADS=str(threads), OMP_NUM_THREADS=str(threads),
                   MKL_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1')
        cmd = ['nice', '-n', str(int(nice))] + self.command(par, stage)
        Path(log).parent.mkdir(parents=True, exist_ok=True)
        t0  = time.time()
        with open(log, 'w') as f:
            f.write('# %s: %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S %Z'), shlex.join(cmd)))
            f.flush()
            rc = subprocess.call(cmd, cwd=self.home, env=env, stdout=f, stderr=subprocess.STDOUT)
        if rc:
            tail = Path(log).read_text(errors='replace').splitlines()[-10:]
            raise MtuqError(f'stage {stage} failed (exit {rc}); the last lines '
                            f'of {log}:\n' + '\n'.join(tail))
        return time.time() - t0


## ---------------------------------------------------------------- posterior

def _number(v):
    '''a value of the refine json as a finite number, or None: a json
    number as given, text that reads as a number (as the text of an
    array is read) as that number; a bool, null, an object, a list,
    other text, NaN or an infinity is none.'''
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        return None
    if isinstance(v, int):
        return v
    try:
        x = float(v)
    except ValueError:
        return None
    return x if math.isfinite(x) else None


def _flag(v):
    '''the refine json's fit_ok as a flag, 1 or 0, or None: a json
    boolean as itself, the numbers 1 and 0 as given, and text that
    reads as one of them (true or false in any case, or a number, as
    _number reads it, blanks around it set aside) as that flag; null,
    a list, an object, NaN, other text or another number is none.'''
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, str) and v.strip().lower() in ('true', 'false'):
        return int(v.strip().lower() == 'true')
    x = _number(v)
    return int(x) if x in (0, 1) else None


def _jtext(v, n=40):
    '''a value of the refine json as the json writes it, cut to n
    characters.'''
    s = json.dumps(v)
    return s if len(s) <= n else s[:n - 3] + '...'


def _samples(z, key, path):
    '''one array of the refine npz as float64 samples, and whether one
    of them is complex with an imaginary part that is not zero; one
    whose bytes are damaged in the zip, or that does not read as
    numbers, is refused, naming the file and the array. A complex
    sample is its real part when its imaginary part is zero, and NaN
    otherwise, so it is dropped and counted as a sample that cannot be
    placed.'''
    ## the array is read to its end, where zipfile checks its CRC, before
    ## numpy reads it: numpy reads only as far as the array's header says,
    ## so a damaged header could fail in numpy's parser, or name a narrower
    ## type and leave the rest, and its CRC, unread
    name = key if key in z.zip.namelist() else key + '.npy'
    try:
        z.zip.read(name)
    except Exception as exc:                                  # noqa: BLE001
        raise MtuqError(f'{path}: {key} does not read from the npz, which is '
                        f'damaged ({exc})') from None
    try:
        a  = np.asarray(z[key])
        cx = False
        if np.iscomplexobj(a):
            bad = a.imag != 0
            cx  = bool(bad.any())
            a   = np.where(bad, np.nan, a.real)
        return np.asarray(a, dtype=np.float64).ravel(), cx
    except Exception as exc:                                  # noqa: BLE001
        raise MtuqError(f'{path}: {key} does not read as numbers ({exc}); the refine '
                        f'stage writes gamma, delta and logw as numbers') from None


def import_posterior(out_dir, run_name, out, ngamma=60, ndelta=180, log=_stderr):
    '''
    The refine stage's posterior on the lune as an RSF histogram:
    n1 = gamma (-30 to 30 deg), n2 = delta (-90 to 90 deg), the
    normalized importance weights summed per cell; the summary of
    refine_<run_name>.json in the header.

    A sample that cannot be placed or weighted is dropped and
    counted: a NaN gamma, delta or logw, a logw of +inf, a position
    off the lune, or a complex value whose imaginary part is not zero
    (an array whose imaginary parts are all zero is read as its real
    parts). The weights are normalized over the samples kept, so the
    cells sum to one; nsamples is the number kept and ndropped the
    number dropped, said once through log when it is not zero. A logw
    of -inf is a weight of zero and is kept.

    The summary's values are written as finite numbers: delta_95,
    best_depth_km, ess, the gamma, delta and mw of best_full, and the
    Delta BIC of each family in dbic_at_zbest. A json number is
    written as given and text that reads as a number (as the text of
    an array is read) as that number; NaN and the infinities, which
    python writes and reads as json, are no finite number. delta_95
    is required (below). The rest are written when the json has them:
    null is absent, and a value that is not a finite number, a
    best_full or a dbic_at_zbest that is not a json object, or a
    family whose name makes no header key (letters, digits and
    underscores, a dot written p) is left out of the header and said
    once through log, naming the file, the key and the value. fit_ok
    is a flag, read by its json form: a json boolean, the numbers 1
    and 0, and text that reads as one of them (true or false in any
    case, or a number, blanks around it set aside) are written as that
    flag, 1 or 0, and null or no fit_ok as 0; anything else (a list,
    an object, NaN, other text or another number) is left out of the
    header and said the same way.

    Refine output that breaks the driver contract is refused, naming
    the file: a json or an npz that is missing, a json that does not
    read as json or holds no delta_95 pair of finite numbers (naming
    the value and its index), an npz that does not read as one (empty
    or cut short among them), without gamma, delta or logw, with one
    of them damaged in the zip or that does not read as numbers
    (named), with arrays of different lengths, with no samples, or
    with no sample of a weight above zero.

    Args:
        out_dir  (str): the run's out_dir
        run_name (str): the run name
        out      (str): the RSF file to write (packed)
        ngamma   (int): cells across gamma
        ndelta   (int): cells across delta
        log      (fn) : where notes go

    Returns:
        dict: the header keys written.
    '''
    from ..io import rsf
    d   = Path(out_dir)
    js  = d / f'refine_{run_name}.json'
    nz  = d / f'refine_lune_{run_name}.npz'
    for p in (js, nz):
        if not p.is_file():
            raise MtuqError(f'{p} is missing; the refine stage writes it')
    res = _json(js, 'the refine stage writes it as json')
    d95 = res.get('delta_95') if isinstance(res, dict) else None
    if not isinstance(d95, (list, tuple)) or len(d95) != 2:
        raise MtuqError(f'{js} holds no delta_95, the 95 per cent interval '
                        f'of delta as a pair; the refine stage writes it')
    for i, v in enumerate(d95):
        if _number(v) is None:
            raise MtuqError(f'{js}: delta_95[{i}] is {_jtext(v)}, not a finite number; '
                            f'delta_95 is the 95 per cent interval of delta, a pair of '
                            f'finite numbers')
    d95 = [_number(v) for v in d95]
    ## a file that does not open as an npz is refused whatever stops it,
    ## without the reason: for a file that is no npz, numpy's message
    ## advises loading it with pickles allowed (its refusal of an object
    ## array is passed on, in _samples); a .npy opens as one array, which
    ## is no npz either; a file the system will not open is python's
    ## error, as the json's is
    try:
        z = np.load(nz, allow_pickle=False)
    except OSError:
        raise
    except Exception:                                         # noqa: BLE001
        z = None
    if not isinstance(z, np.lib.npyio.NpzFile):
        raise MtuqError(f'{nz} does not read as an npz; the refine stage writes '
                        f'gamma, delta and logw in one')
    with z:
        miss = [k for k in ('gamma', 'delta', 'logw') if k not in z.files]
        if miss:
            raise MtuqError(f'{nz} lacks {", ".join(miss)}')
        got = {k: _samples(z, k, nz) for k in ('gamma', 'delta', 'logw')}
    g, dl, lw = (a for a, _ in got.values())
    cplx      = [k for k, (_, cx) in got.items() if cx]
    if not len(g) == len(dl) == len(lw):
        raise MtuqError(f'{nz}: gamma, delta and logw hold {len(g)}, {len(dl)} '
                        f'and {len(lw)} samples; a sample is one of each')
    if not len(g):
        raise MtuqError(f'{nz} holds no samples; the refine stage writes '
                        f'the samples of the posterior')
    ## a sample that cannot be placed or weighted is dropped and counted
    n     = len(g)
    keep  = (np.abs(g) <= 30.0) & (np.abs(dl) <= 90.0) & (lw < np.inf)
    g, dl, lw = g[keep], dl[keep], lw[keep]
    ndrop = n - len(lw)
    ## a complex array is named among the reasons only when there is one
    cx    = ' or '.join(cplx) if len(cplx) < 3 else 'gamma, delta or logw'
    why   = ('a NaN gamma, delta or logw, a logw of +inf, '
             + (f'a position off the lune, or a complex {cx} whose imaginary part is not zero'
                if cplx else 'or a position off the lune'))
    if not len(lw) or lw.max() == -np.inf:
        raise MtuqError(f'{nz}: none of its {n} samples has a weight above '
                        f'zero ({ndrop} dropped for {why}, {len(lw)} with a '
                        f'logw of -inf)')
    if ndrop:
        log(f'{nz}: {ndrop} of {n} samples dropped ({why}); the weights are '
            f'normalized over the {len(lw)} kept')
    w   = np.exp(lw - lw.max())
    w  /= w.sum()
    h, _, _ = np.histogram2d(dl, g, bins=[ndelta, ngamma], range=[[-90, 90], [-30, 30]], weights=w)
    ## the rest of the summary is written when the json has it: null is
    ## absent, and what is not a finite number, not the json object it
    ## should be, or a family that makes no header key, is left out and
    ## said, since the histogram needs none
    left = []

    def num(v, what):
        x = _number(v)
        if x is None and v is not None:
            left.append(f'{what} is {_jtext(v)}, not a finite number')
        return x

    def obj(k):
        v = res.get(k)
        if v is not None and not isinstance(v, dict):
            left.append(f'{k} is {_jtext(v)}, not a json object')
        return v if isinstance(v, dict) else {}

    def flag(v):
        x = _flag(v)
        if x is None and v is not None:
            left.append(f'fit_ok is {_jtext(v)}, not a flag (true or false, 1 or 0)')
        return 0 if v is None else x

    bf, db = obj('best_full'), obj('dbic_at_zbest')
    keys = {'run_name': run_name, 'best_depth_km': num(res.get('best_depth_km'), 'best_depth_km'),
            'delta_lo': d95[0], 'delta_hi': d95[1], 'ess': num(res.get('ess'), 'ess'),
            'gamma_best': num(bf.get('gamma'), 'gamma of best_full'),
            'delta_best': num(bf.get('delta'), 'delta of best_full'),
            'mw_best': num(bf.get('mw'), 'mw of best_full'), 'fit_ok': flag(res.get('fit_ok')),
            'nsamples': int(len(w)), 'ndropped': int(ndrop), 'source': js.name}
    for fam, v in db.items():
        k = 'dbic_' + fam.replace('.', 'p')
        if not rsf._KEY_NAME.fullmatch(k) or len(k) >= rsf.KEY_MAX:
            left.append(f'the family {_jtext(fam)} of dbic_at_zbest, whose name makes no '
                        f'header key (letters, digits and underscores, a dot written p)')
            continue
        keys[k] = num(v, f'{fam} of dbic_at_zbest')
    keys = {k: v for k, v in keys.items() if v is not None}
    if left:
        log(f'{js}: left out of the header: {"; ".join(left)}')
    axes = [rsf.Axis(ngamma, 60.0 / ngamma, -30.0 + 30.0 / ngamma, 'gamma', 'deg'),
            rsf.Axis(ndelta, 180.0 / ndelta, -90.0 + 90.0 / ndelta, 'delta', 'deg')]
    with rsf.create(out, axes=axes, keys=keys, pack=True) as wr:
        wr.array[:] = h.astype(np.float32)
    return keys

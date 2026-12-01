# the rayleigh tool: Rayleigh-wave phase and group velocity, ellipticity and the H/V peak of layered columns.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the rayleigh tool: docs/specs/joint-vs-v1.md sect. 3. The forward
model of a layered column over a half space, column by column, by the
kernel of surfwave.py: the phase or group velocity of one mode, the
ellipticity of the fundamental mode on a frequency axis, or the
frequency of its largest magnitude (the H/V peak). With solver=fe the
fundamental mode's phase or group velocity by finite elements
(ferayleigh.py, an independent check of the kernel). kernelout= writes
the logarithmic kernels d ln v / d ln p of each layer's Vp, Vs and
density, the other two held: the variational kernels under solver=fe,
forward differences of step fdstep= in the log of each under the
default solver (the derivative the joint inversion's Jacobian takes).
'''
import sys
import tempfile
from pathlib import Path

import numpy as np

from .. import cliargs
from ..io import rsf
from . import ferayleigh as fe
from . import surfwave as sw

PROG    = 'rayleigh'
KINDS   = ('phase', 'group', 'ellipticity', 'hvpeak')
SOLVERS = ('kernel', 'fe')


def fail(msg):
    raise rsf.RsfError(msg)


def parse_args(argv):
    return cliargs.parse_args(argv, fail=fail, doc=__doc__)


def getf(opt, name, default=None):
    if name not in opt:
        if default is None:
            fail(f'{name}= must be given')
        return default
    try:
        return float(opt[name])
    except ValueError:
        fail(f'{name}= takes a number, not {opt[name]!r}')


def geti(opt, name, default=None):
    if name not in opt:
        if default is None:
            fail(f'{name}= must be given')
        return default
    try:
        return int(opt[name])
    except ValueError:
        fail(f'{name}= takes an integer, not {opt[name]!r}')


def open_input(name, scratch):
    '''the named model, or the one piped in, spooled to scratch'''
    if name not in (None, '-'):
        return rsf.open(name)
    if sys.stdin.isatty():
        fail('no input: name a model file or pipe one in')
    spool = Path(scratch) / 'stdin.rsf'
    spool.write_bytes(sys.stdin.buffer.read())
    return rsf.open(spool)


def read_model(m, garda, gardb):
    '''
    the columns of a model file: float, n1 = 3 (thickness m, Vp m/s, Vs
    m/s; density by Gardner) or 4 (and density kg/m^3), n2 = layers, the
    last the half space; every further axis numbers columns.

    Returns:
        (list, list): per column (th, vp, vs, rho) in km, km/s, g/cm^3,
                      and the input's axes above axis 2
    '''
    ax = m.axes
    if len(ax) < 2 or ax[0].n not in (3, 4):
        fail('the model holds n1 = 3 (thickness, vp, vs) or 4 (and density), n2 = layers')
    nf, nl = ax[0].n, ax[1].n
    a  = np.asarray(m.array, dtype='=f8').reshape(-1, nl, nf)
    out = []
    for c, col in enumerate(a):
        th, vp, vs = col[:, 0] * 1e-3, col[:, 1] * 1e-3, col[:, 2] * 1e-3
        rho = col[:, 3] * 1e-3 if nf == 4 else sw.gardner(vp, garda, gardb)
        try:
            sw.columns(th, vp, vs, rho)
        except ValueError as e:
            fail(f'column {c}: {e}')
        out.append((th, vp, vs, rho))
    return out, ax[2:]


def fd_kernels(f, col, kind, mode, par, step):
    '''
    forward differences of ln v in ln Vp, ln Vs and ln rho of each layer
    (the other two held), step in the log, by the kernel of surfwave.py

    Returns:
        (array, array): v (nf) [km/s], K (nf, nl, 3)
    '''
    fn = sw.phase_velocity if kind == 'phase' else sw.group_velocity
    th, vp, vs, rho = col
    v0 = fn(f, th, vp, vs, rho, mode=mode, par=par)
    K  = np.zeros((len(f), len(th), 3))
    for l in range(len(th)):
        for j in range(3):
            q = [vp.copy(), vs.copy(), rho.copy()]
            q[j][l] *= np.exp(step)
            K[:, l, j] = (np.log(fn(f, th, q[0], q[1], q[2], mode=mode, par=par)) - np.log(v0)) / step
    return v0, K


def fe_column(f, col, kind):
    '''
    the fundamental by finite elements at each frequency: its velocity
    and variational kernels (ferayleigh.py); nan where it is not found

    Returns:
        (array, array): v (nf) [km/s], K (nf, nl, 3)
    '''
    th, vp, vs, rho = col
    v = np.full(len(f), np.nan)
    K = np.full((len(f), len(th), 3), np.nan)
    for i, fi in enumerate(f):
        try:
            o = fe.solve(th, vp, vs, rho, fi, group=(kind == 'group'))
        except ValueError:
            continue
        pre  = 'K_' if kind == 'phase' else 'KU_'
        v[i] = o['c'] if kind == 'phase' else o['U']
        K[i] = np.stack([o[pre + 'vp'], o[pre + 'vs'], o[pre + 'rho']], -1)
    return v, K


def main(argv):
    try:
        opt, pos = parse_args(argv)
        pack  = True if opt.get('pack', 'n').lower() in ('y', '1', 'true') else None
        files = [opt['input']] if opt.get('input') else []
        files += pos
        out   = opt.get('out', opt.get('output'))
        if out is None and len(files) > 1:
            out = files.pop()
        if len(files) > 1:
            fail(f'one model file; got {len(files)}')
        if out in (None, '-', ''):
            fail('the curves are written to a named file: out=curves.rsf or a second positional')
        kind = opt.get('kind', 'phase')
        if kind not in KINDS:
            fail(f'kind={kind} is not one of {", ".join(KINDS)}')
        mode  = geti(opt, 'mode', 0)
        if mode < 0:
            fail('mode= must not be negative')
        if kind in ('ellipticity', 'hvpeak') and mode != 0:
            fail(f'kind={kind} is of the fundamental mode; mode= must be 0')
        par = {'dc': getf(opt, 'dc', sw.DEFAULTS['dc']), 'c_lo': getf(opt, 'clo', sw.DEFAULTS['c_lo'])}
        if not (0 < par['dc'] < 0.5 and 0 < par['c_lo'] < 1):
            fail('need 0 < dc < 0.5 and 0 < clo < 1')
        solver = opt.get('solver', 'kernel')
        if solver not in SOLVERS:
            fail(f'solver={solver} is not one of {", ".join(SOLVERS)}')
        if (solver == 'fe' or opt.get('kernelout')) and (kind not in ('phase', 'group') or mode != 0):
            fail('solver=fe and kernelout= are of the fundamental mode\'s phase or group velocity (kind=phase|group, mode=0)')
        step = getf(opt, 'fdstep', 0.02)
        if not 0 < step < 0.5:
            fail('need 0 < fdstep < 0.5')
        with tempfile.TemporaryDirectory(prefix='gb-rayleigh-') as scratch:
            cols, upper = read_model(open_input(files[0] if files else None, scratch),
                                     getf(opt, 'garda', 0.31), getf(opt, 'gardb', 0.25))
        ker = None
        if kind == 'hvpeak':
            flo, fhi, ne = getf(opt, 'fmin'), getf(opt, 'fmax'), geti(opt, 'ne', 24)
            if not (0 < flo < fhi and ne >= 3):
                fail('kind=hvpeak needs 0 < fmin < fmax and ne at least 3')
            res = np.array([[sw.hv_peak(*c, flo, fhi, ne, par)] for c in cols])
            fax = rsf.Axis(1, 1.0, 0.0, 'H/V peak', 'Hz')
        else:
            flo, fhi, nf = getf(opt, 'fmin'), getf(opt, 'fmax'), geti(opt, 'nf')
            if not (0 < flo <= fhi and nf >= 1) or (nf == 1 and fhi != flo):
                fail('need 0 < fmin <= fmax and nf at least 1 (fmin = fmax when nf = 1)')
            f   = np.linspace(flo, fhi, nf)
            res = np.zeros((len(cols), nf))
            ker = np.zeros((len(cols), nf, len(cols[0][0]), 3)) if opt.get('kernelout') else None
            for i, c in enumerate(cols):
                if solver == 'fe' or ker is not None:
                    v, K = fe_column(f, c, kind) if solver == 'fe' else fd_kernels(f, c, kind, mode, par, step)
                    res[i] = 1e3 * v
                    if ker is not None:
                        ker[i] = K
                elif kind == 'phase':
                    res[i] = 1e3 * sw.phase_velocity(f, *c, mode=mode, par=par)
                elif kind == 'group':
                    res[i] = 1e3 * sw.group_velocity(f, *c, mode=mode, par=par)
                else:
                    res[i] = sw.ellipticity(f, *c, par=par)
            fax = rsf.Axis(nf, (fhi - flo) / (nf - 1) if nf > 1 else 1.0, flo, 'Frequency', 'Hz')
        miss = int(np.isnan(res).sum())
        if miss:
            print(f'{PROG}: {miss} of {res.size} values without the mode (written as zero)', file=sys.stderr)
        res  = np.where(np.isfinite(res), res, 0.0)
        unit = {'phase': 'm/s', 'group': 'm/s', 'ellipticity': None, 'hvpeak': 'Hz'}[kind]
        line = cliargs.stamp(PROG, opt, files)
        axes = [fax] + (list(upper) if upper else [rsf.Axis(1, 1.0, 0.0, 'column', None)])
        with rsf.create(out, axes, dtype='float32', history=line, keys={'rayleigh_kind': kind, 'rayleigh_unit': unit or 'ratio',
                        'rayleigh_solver': solver}, pack=pack) as g:
            g.array[:] = res.reshape([a.n for a in axes[::-1]]).astype('=f4')
        if ker is not None:
            kax = [rsf.Axis(3, 1.0, 0.0, 'vp, vs, rho', None), rsf.Axis(ker.shape[2], 1.0, 0.0, 'layer', None)] + axes
            how = 'variational' if solver == 'fe' else f'forward differences of {step:g} in the log'
            with rsf.create(opt['kernelout'], kax, dtype='float64', history=line, pack=pack,
                            keys={'rayleigh_kind': kind, 'rayleigh_solver': solver, 'rayleigh_kernel': how}) as g:
                g.array[:] = np.where(np.isfinite(ker), ker, 0.0).reshape([a.n for a in kax[::-1]]).astype('=f8')
        return 0
    except rsf.RsfError as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

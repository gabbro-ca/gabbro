# the rayleigh tool: Rayleigh-wave phase and group velocity, ellipticity and the H/V peak of layered columns.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
# Updated January 2027.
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

run() is the tool: typed arguments in, the curves and the kernels out
as stores held in memory, by name (ADR 0046, the amendment of
2026-12-01); the kernels are computed the first time they are read.
main(argv) is its command line, which the C shim (tools/rayleigh)
execs after validating the call against the registry: it parses,
calls run() and writes, the kernels only when kernelout= names a
file; a piped model is spooled only once run() has checked its
parameters. run() reports the count of values without the mode, and of
those where the scan passed over two modes closer than dc=, on the
logger gabbro.tool.rayleigh, the lines the command line prints on
stderr.
'''
import sys
import tempfile

import numpy as np

from .. import ToolError, cliargs
from ..io import rsf
from ..io import store
from . import corrpairs as cp
from . import ferayleigh as fe
from . import simgrid as sg
from . import surfwave as sw

PROG    = 'rayleigh'
KINDS   = ('phase', 'group', 'ellipticity', 'hvpeak')
SOLVERS = ('kernel', 'fe')
OUTPUTS = ('kernelout',)
## the refusal of solver=fe and of kernelout= off the fundamental's
## phase or group velocity
FUND_ONLY = ("solver=fe and kernelout= are of the fundamental mode's phase or group velocity "
             "(kind=phase|group, mode=0)")


def fail(msg):
    raise ToolError(PROG, msg)


def fundamental(kind, mode):
    '''whether the call is of the fundamental's phase or group velocity, which have kernels'''
    return kind in ('phase', 'group') and mode == 0


def parse_args(argv):
    return cliargs.parse_args(argv, fail=fail, doc=__doc__, tool=PROG)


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
    return rsf.spool_stdin(scratch)


def read_model(m, garda, gardb):
    '''
    the columns of a model file: float or double, read in double, n1 = 3
    (thickness m, Vp m/s, Vs m/s; density by Gardner) or 4 (and density
    kg/m^3), n2 = layers, the last the half space; every further axis
    numbers columns.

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


def curve(f, col, kind, mode, par):
    '''
    one column's phase or group velocity [km/s] or ellipticity at f, and
    where the scan took another mode for the one asked for

    Returns:
        (array, array): the values (nf), nan without the mode, and bool (nf)
    '''
    cols = sw.columns(*col)
    mi   = np.zeros(len(f), int)
    c    = sw.roots(f, cols, mi, mode, par=par)
    off  = sw.miscounted(f, c, cols, mi, mode)
    if kind == 'group':
        return sw.group_from_phase(f, c, cols, mi, par), off
    if kind == 'ellipticity':
        return sw.ellipticity_at(f, c, cols, mi, par), off
    return c, off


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


def fe_column(f, col, kind, group=False):
    '''
    the fundamental by finite elements at each frequency: its velocity
    and variational kernels (ferayleigh.py); nan where it is not found.
    the phase kernels come with the root; the group kernels need
    group, two more roots at each frequency, and are nan without it

    Returns:
        (array, array): v (nf) [km/s], K (nf, nl, 3)
    '''
    th, vp, vs, rho = col
    v   = np.full(len(f), np.nan)
    K   = np.full((len(f), len(th), 3), np.nan)
    pre = 'K_' if kind == 'phase' else 'KU_'
    for i, fi in enumerate(f):
        try:
            o = fe.solve(th, vp, vs, rho, fi, group=group)
        except ValueError:
            continue
        v[i] = o['c'] if kind == 'phase' else o['U']
        if kind == 'phase' or group:
            K[i] = np.stack([o[pre + 'vp'], o[pre + 'vs'], o[pre + 'rho']], -1)
    return v, K


class Later(store.Store):
    '''
    the kernels, computed the first time they are read, as jointvs
    computes its side outputs: make() returns the store, held from
    then on. it answers what a MemoryStore answers from the store it
    holds; its repr makes nothing.
    '''

    path = None

    def __init__(self, make):
        self._make = make
        self._held = None

    def _store(self):
        if self._held is None:
            self._held = self._make()
        return self._held

    axes      = property(lambda self: self._store().axes)
    shape     = property(lambda self: self._store().shape)
    rsf_shape = property(lambda self: self._store().rsf_shape)
    header    = property(lambda self: self._store().header)
    history   = property(lambda self: self._store().history)
    array     = property(lambda self: self._store().array)
    dtype     = property(lambda self: self._store().dtype)
    ndim      = property(lambda self: self._store().ndim)
    size      = property(lambda self: self._store().size)

    def __getitem__(self, key):
        return self._store()[key]

    def __array__(self, dtype=None, copy=None):
        return self._store().__array__(dtype=dtype, copy=copy)

    def __repr__(self):
        return repr(self._held) if self._held is not None else '<Later, made when first read>'


def run(model, *, kind='phase', fmin=None, fmax=None, nf=None, ne=200, mode=0, dc=0.001,
        clo=0.85, garda=0.31, gardb=0.25, solver='kernel', fdstep=0.002):
    '''
    Rayleigh-wave phase and group velocity, ellipticity and the H/V
    peak of layered columns over a half space, each column alone, and
    the logarithmic kernels of the fundamental's phase or group
    velocity.

    Args:
        model  (str or Store): the columns: n1 = 3 (thickness [m], Vp [m/s], Vs [m/s]) or 4 (and density [kg/m^3]), n2 = layers from the surface down, the half space last; every axis above numbers columns
        kind   (str):          phase, group, ellipticity or hvpeak
        fmin   (float):        the lowest frequency [Hz]; must be given
        fmax   (float):        the highest frequency [Hz]; must be given
        nf     (int):          frequencies evenly spaced from fmin to fmax; must be given except under kind=hvpeak
        ne     (int):          kind=hvpeak: log-spaced frequencies the ellipticity is searched on, at least 3
        mode   (int):          the mode, 0 the fundamental; kind=ellipticity and kind=hvpeak take 0 only
        dc     (float):        the relative step of the root scan in phase velocity; a value where two modes closer than this were passed over is reported on the logger gabbro.tool.rayleigh
        clo    (float):        the scan starts at this fraction of the least Vs of the column
        garda  (float):        with n1 = 3, Gardner's factor: density [g/cm^3] is garda (Vp [m/s]) ** gardb
        gardb  (float):        with n1 = 3, Gardner's exponent
        solver (str):          kernel (the propagator of surfwave.py) or fe (the fundamental by finite elements, an independent check; kind=phase or group, mode 0)
        fdstep (float):        the step in the log of each parameter of the forward-difference kernels, above 0 and below 0.5

    Returns:
        (dict): name to store, out first: out, float64 for a double model and float32 otherwise, frequency on axis 1 [Hz] (one sample, the peak, under kind=hvpeak), the model's columns above it; phase or group velocity [m/s], the signed ellipticity, or the H/V peak [Hz], zero where a column has no value of the mode; the keys rayleigh_kind and rayleigh_unit, and rayleigh_solver under solver=fe. kernelout, under kind=phase or group with mode 0 only, computed the first time it is read: float64, d ln v / d ln p of each layer's Vp, Vs and density with the other two held, n1 = 3 (Vp, Vs, density), n2 = layers, out's axes above; variational under solver=fe, forward differences of fdstep in the log otherwise; zero where a kernel has no value; the keys rayleigh_kind, rayleigh_solver and rayleigh_kernel

    Raises:
        ToolError: the refusal the command line prints
    '''
    log  = cliargs.notes(PROG)
    call = dict(kind=kind, fmin=fmin, fmax=fmax, nf=nf, ne=ne, mode=mode, dc=dc, clo=clo,
                garda=garda, gardb=gardb, solver=solver, fdstep=fdstep)
    kind = str(kind)
    if kind not in KINDS:
        fail(f'kind={kind} is not one of {", ".join(KINDS)}')
    mode = int(mode)
    if mode < 0:
        fail('mode= must not be negative')
    if kind in ('ellipticity', 'hvpeak') and mode != 0:
        fail(f'kind={kind} is of the fundamental mode; mode= must be 0')
    par = {'dc': float(dc), 'c_lo': float(clo)}
    if not (0 < par['dc'] < 0.5 and 0 < par['c_lo'] < 1):
        fail('need 0 < dc < 0.5 and 0 < clo < 1')
    solver = str(solver)
    if solver not in SOLVERS:
        fail(f'solver={solver} is not one of {", ".join(SOLVERS)}')
    if solver == 'fe' and not fundamental(kind, mode):
        fail(FUND_ONLY)
    step = float(fdstep)
    if not 0 < step < 0.5:
        fail('need 0 < fdstep < 0.5')
    src  = store.as_store(model)
    cols, upper = read_model(src, float(garda), float(gardb))
    sg.given(fail, 'fmin', fmin)
    sg.given(fail, 'fmax', fmax)
    flo, fhi = float(fmin), float(fmax)
    if kind == 'hvpeak':
        ne = int(ne)
        if not (0 < flo < fhi and ne >= 3):
            fail('kind=hvpeak needs 0 < fmin < fmax and ne at least 3')
        fe  = np.exp(np.linspace(np.log(flo), np.log(fhi), ne))
        els = [curve(fe, c, 'ellipticity', 0, par) for c in cols]
        res = np.array([[sw.peak_of(fe, el)] for el, _ in els])
        off = np.array([o for _, o in els])
        fax = rsf.Axis(1, 1.0, 0.0, 'H/V peak', 'Hz')
    else:
        nf = int(sg.given(fail, 'nf', nf))
        if not (0 < flo <= fhi and nf >= 1) or (nf == 1 and fhi != flo):
            fail('need 0 < fmin <= fmax and nf at least 1 (fmin = fmax when nf = 1)')
        f    = np.linspace(flo, fhi, nf)
        res  = np.zeros((len(cols), nf))
        off  = np.zeros((len(cols), nf), bool)
        held = [None] * len(cols)
        for i, c in enumerate(cols):
            if solver == 'fe':
                v, held[i] = fe_column(f, c, kind)
                res[i]     = 1e3 * v
            else:
                v, off[i] = curve(f, c, kind, mode, par)
                res[i]    = v if kind == 'ellipticity' else 1e3 * v
        fax = rsf.Axis(nf, (fhi - flo) / (nf - 1) if nf > 1 else 1.0, flo, 'Frequency', 'Hz')
    miss = int(np.isnan(res).sum())
    if miss:
        log.info(f'{miss} of {res.size} values without the mode (written as zero)')
    if off.any():
        what = 'of the ellipticities searched' if kind == 'hvpeak' else 'values'
        log.info(f'{int(off.sum())} of {off.size} {what} may be of another mode: two modes lie within '
                 f'one step of dc={par["dc"]:g} there; give a smaller dc=')
    res  = np.where(np.isfinite(res), res, 0.0)
    unit = {'phase': 'm/s', 'group': 'm/s', 'ellipticity': None, 'hvpeak': 'Hz'}[kind]
    axes = [fax] + (list(upper) if upper else [rsf.Axis(1, 1.0, 0.0, 'column', None)])
    hist = [cliargs.stamp_call(PROG, call, [model])]
    keys = {'rayleigh_kind': kind, 'rayleigh_unit': unit or 'ratio'}
    if solver == 'fe':
        keys['rayleigh_solver'] = solver
    ## the curves in the model's type (issue #195): a double model gives
    ## double curves, any other float32, as before
    odt  = cp.out_type(src)
    arr  = store.result_array(tuple(a.n for a in axes[::-1]), odt)
    arr[...] = res.reshape(arr.shape).astype(odt)
    out  = {'out': store.MemoryStore(arr, axes, header=keys, history=hist)}
    if not fundamental(kind, mode):
        return out

    def kernels():
        '''the kernels of every column: (columns, nf, layers, 3)'''
        ker = np.zeros((len(cols), nf, len(cols[0][0]), 3))
        for i, c in enumerate(cols):
            if solver == 'fe':
                ker[i] = held[i] if kind == 'phase' else fe_column(f, c, kind, group=True)[1]
            else:
                ker[i] = fd_kernels(f, c, kind, mode, par, step)[1]
        kax = [rsf.Axis(3, 1.0, 0.0, 'vp, vs, rho', None), rsf.Axis(ker.shape[2], 1.0, 0.0, 'layer', None)] + axes
        how = 'variational' if solver == 'fe' else f'forward differences of {step:g} in the log'
        arr = store.result_array(tuple(a.n for a in kax[::-1]), '=f8')
        arr[...] = np.where(np.isfinite(ker), ker, 0.0).reshape(arr.shape)
        return store.MemoryStore(arr, kax, history=hist,
                                 header={'rayleigh_kind': kind, 'rayleigh_solver': solver, 'rayleigh_kernel': how})
    out['kernelout'] = Later(kernels)
    return out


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
        ## the numbers in the order the command line always read them;
        ## nf= is read only off kind=hvpeak and ne= only under it
        kw = {k: opt[k] for k in ('kind', 'solver') if k in opt}
        hv = opt.get('kind') == 'hvpeak'
        for name in ('mode', 'dc', 'clo', 'fdstep', 'garda', 'gardb', 'fmin', 'fmax', 'ne' if hv else 'nf'):
            if name in opt:
                kw[name] = geti(opt, name) if name in ('mode', 'ne', 'nf') else getf(opt, name)
        ## kernelout= is the command line's to refuse off the fundamental's
        ## phase or group velocity; a kind or a mode run() refuses anyway
        ## is left to run()
        kind, mode = kw.get('kind', 'phase'), kw.get('mode', 0)
        if opt.get('kernelout') and kind in KINDS and mode >= 0 and not fundamental(kind, mode):
            fail(FUND_ONLY)
        with tempfile.TemporaryDirectory(prefix='gb-rayleigh-') as scratch, \
                cliargs.notes_on_stderr(PROG):
            name = files[0] if files else None
            src  = name if name not in (None, '-') else cp.Piped(lambda: open_input(None, scratch))
            res  = run(src, **kw)
        ## the curves, then the kernels, computed only when kernelout=
        ## names a file
        line = cliargs.stamp(PROG, opt, files)
        store.write(out, res['out'], history=line, pack=pack)
        if opt.get('kernelout'):
            store.write(opt['kernelout'], res['kernelout'], history=line, pack=pack)
        return 0
    except (ToolError, OSError, rsf.RsfError) as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

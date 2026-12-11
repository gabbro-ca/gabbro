# the noisecorr tool: the correlation volume of a synthetic noise field from membrane Green's functions.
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
# Algorithm:  after Girard (2026), Kilauea_ambient REV3 r3_e2e script
#             d1_xcorr.py, a maintainer's program; the correlation of a
#             diffuse field after Snieder (2004), Physical Review E
#             69:046610, doi:10.1103/PhysRevE.69.046610.
'''
the noisecorr tool: docs/specs/noise-synthetics-v1.md sect. 5.

run() is the tool: typed arguments in, the correlation volume out as
a store held in memory (ADR 0046, the amendment of 2026-12-01).
main(argv) is its command line, which the C shim (tools/noisecorr)
execs after validating the call against the registry: it parses, calls
run() and writes. Per frequency, the annulus sources of one seed
(power 1/n each) and the local source (power p(f) relative to the
annulus total), mutually uncorrelated, with the random phase of a
finite stack of K spectral estimates:

    S = conj(G) D^(1/2) M D^(1/2) G^T,   M = I + E,   E_ss' ~ CN(0, 1/K)

then the coherency S_mr / sqrt(S_mm S_rr), a cosine taper over the
first and last ntaper= frequencies, and the sum to lags. A wave from
the master to the receiver is at negative lag: energy that reaches
the master later is at positive lag, as xcorr writes it. numpy only.

run() reports each frequency on the logger at DEBUG and the summary
at INFO; the command line prints the first with verbose=y, and the
second always.
'''
import logging
import sys
import time

import numpy as np

from .. import ToolError, cliargs
from ..io import rsf
from ..io import store
from . import simgrid as sg

PROG   = 'noisecorr'
EPS    = 1e-12
FLOATS = ('pow1', 'pow2', 'f1', 'f2', 'maxlag', 'dt')
INTS   = ('seed', 'nstack', 'seedph', 'ntaper', 'chunk')


## ---- the numerics, pure functions the reference test repeats ----------

def taper(nf, nt):
    '''cosine weights over the first and last nt of nf frequencies.'''
    w = np.ones(nf)
    if nt > 0:
        ramp = 0.5 * (1.0 - np.cos(np.pi * (np.arange(nt) + 0.5) / nt))
        w[:nt]  = ramp
        w[-nt:] = ramp[::-1]
    return w


def power_law(f, f1, f2, p1, p2):
    '''the local source's power per frequency: p1 at and below f1, p2
    at and above f2, linear between.'''
    if f2 <= f1:
        return np.full(len(f), float(p1))
    return np.interp(f, [f1, f2], [p1, p2])


def coherency(G, rows, row_loc, ploc, k, seed, nstack, seedph):
    '''
    The coherency of every station pair at one frequency.

    Args:
        G       (array): [ntarget, nsta] Green's functions at frequency index k
        rows    (array): target rows of the seed's annulus sources
        row_loc (int):   target row of the local source, or -1
        ploc    (float): its power, relative to the annulus total
        k, seed (int):   frequency index and seed, for the phase draw
        nstack  (int):   K, the spectral estimates stacked; 0 for none
        seedph  (int):   offset of the phase generator

    Returns:
        array: [nsta, nsta] complex128, S_mr / sqrt(S_mm S_rr)
    '''
    ns  = len(rows)
    use = np.append(rows, row_loc) if row_loc >= 0 else np.asarray(rows)
    Gt  = G[use].astype(np.complex128).T
    pw  = np.full(len(use), 1.0 / ns)
    if row_loc >= 0:
        pw[-1] = ploc
    nsrc = len(use)
    Gl  = np.conj(Gt) * np.sqrt(pw)[None, :]
    if nstack > 0:
        rng = np.random.default_rng((seedph + seed, k))
        E   = ((rng.standard_normal((nsrc, nsrc)) + 1j * rng.standard_normal((nsrc, nsrc)))
               / np.sqrt(2.0 * nstack))
        E   = np.triu(E, 1)
        T   = Gl @ (np.eye(nsrc) + E + E.conj().T)
    else:
        T   = Gl
    dg = np.real(np.sum(T * np.conj(Gl), axis=1))
    return (T @ Gl.conj().T) / np.sqrt(np.outer(dg, dg) + EPS)


def lag_matrix(f, df, lag, ntaper):
    '''[nf, nlag] complex: 2 df w(f) exp(2 pi i f tau).'''
    w = taper(len(f), ntaper)
    return (2.0 * df * w[:, None]) * np.exp(2j * np.pi * f[:, None] * lag[None, :])


def run(g, *, srcs=None, seed=1, pow1=0.0, pow2=None, f1=None, f2=None, nstack=0,
        seedph=2000, ntaper=2, maxlag=None, dt=None, chunk=64):
    '''
    The correlation volume of a synthetic noise field from membrane
    Green's functions.

    Args:
        g      (str or Store): the Green's functions: complex, stations on axis 1, targets on axis 2, frequencies evenly spaced on axis 3 [Hz]
        srcs   (str or Store): the target table membrane was given: n1 >= 3 (x, y [m], group)
        seed   (int):          the group of annulus sources summed; also seeds the cross terms
        pow1   (float):        the local source's power at and below f1, relative to the annulus total
        pow2   (float):        its power at and above f2; pow1 when None
        f1     (float):        the frequency the power ramps from [Hz]; the first when None
        f2     (float):        the frequency the power ramps to [Hz]; the last when None
        nstack (int):          K, the spectral estimates the stack holds; 0 makes the sources exactly uncorrelated
        seedph (int):          added to the seed to seed the cross terms' generator
        ntaper (int):          frequencies tapered by a cosine at each end
        maxlag (float):        the largest lag [s]; half the period of the frequency step when None
        dt     (float):        the lag step [s]; a quarter period of the highest frequency when None
        chunk  (int):          masters summed to lags at once

    Returns:
        (MemoryStore): float32, lag on axis 1 [s], receivers on axis 2, masters on axis 3, one block on axis 4, xcorr_blocks=ZZ; a result over half of gabbro.io.store.mem_budget() is held in a temporary file, not in memory

    Raises:
        ToolError: the refusal the command line prints
    '''
    fail = sg.refusal(PROG)
    log  = cliargs.notes(PROG)
    call = dict(srcs=None if srcs is None else cliargs.name_of(srcs), seed=seed, pow1=pow1,
                pow2=pow2, f1=f1, f2=f2, nstack=nstack, seedph=seedph, ntaper=ntaper,
                maxlag=maxlag, dt=dt, chunk=chunk)
    sg.given(fail, 'srcs', srcs)
    src = store.as_store(g)
    if np.dtype(src.dtype).kind != 'c' or len(src.axes) < 3:
        fail('the input must be what membrane writes: complex, stations on '
             'axis 1, targets on axis 2, frequency on axis 3')
    nsta, ntgt, nf = src.axes[0].n, src.axes[1].n, src.axes[2].n
    f  = sg.centres(src.axes[2])
    df = float(src.axes[2].d)
    if nf < 2 or df <= 0 or f[0] <= 0:
        fail('axis 3 must be at least two frequencies above 0 Hz, evenly spaced')
    tab = sg.read_table(srcs, 3, fail, 'srcs=')
    if len(tab) != ntgt:
        fail(f'srcs= holds {len(tab)} sources for the {ntgt} targets of the input')
    seed = int(seed)
    grp  = np.rint(tab[:, 2]).astype(int)
    rows = np.flatnonzero(grp == seed)
    if len(rows) == 0:
        fail(f'no source of seed {seed} in srcs=: the seeds there are '
             + ', '.join(str(s) for s in sorted(set(grp[grp > 0]))))
    loc     = np.flatnonzero(grp == 0)
    row_loc = int(loc[0]) if len(loc) else -1
    p1      = float(pow1)
    p2      = p1 if pow2 is None else float(pow2)
    f1      = float(f[0]) if f1 is None else float(f1)
    f2      = float(f[-1]) if f2 is None else float(f2)
    if p1 < 0 or p2 < 0:
        fail('need pow1 >= 0 and pow2 >= 0')
    if (p1 > 0 or p2 > 0) and row_loc < 0:
        fail('a local-source power needs the local source, group 0, in srcs=')
    nstack = int(nstack)
    seedph = int(seedph)
    ntaper = int(ntaper)
    maxlag = 0.5 / df if maxlag is None else float(maxlag)
    dt     = 0.25 / float(f[-1]) if dt is None else float(dt)
    chunk  = int(chunk)
    if nstack < 0 or ntaper < 0 or 2 * ntaper > nf or chunk < 1:
        fail('need nstack >= 0, 0 <= 2 ntaper <= the frequencies, chunk >= 1')
    if maxlag <= 0 or dt <= 0 or dt > maxlag:
        fail('need 0 < dt <= maxlag')
    nlag = int(round(2.0 * maxlag / dt)) + 1
    lag  = -maxlag + dt * np.arange(nlag)
    ploc = power_law(f, f1, f2, p1, p2)
    Em   = lag_matrix(f, df, lag, ntaper)

    t0  = time.time()
    Gv  = np.asarray(src.array).reshape(nf, ntgt, nsta)
    coh = np.zeros((nf, nsta, nsta), np.complex64)
    for k in range(nf):
        coh[k] = coherency(Gv[k], rows, row_loc, float(ploc[k]), k, seed, nstack,
                           seedph).astype(np.complex64)
        log.debug(f'{f[k]:.4g} Hz')
    t1   = time.time()
    axes = [rsf.Axis(nlag, dt, -maxlag, 'Lag', 's'),
            rsf.Axis(nsta, 1.0, 0.0, 'Receiver', None),
            rsf.Axis(nsta, 1.0, 0.0, 'Master', None),
            rsf.Axis(1, 1.0, 0.0, 'Block', None)]
    vol  = store.result_array((1, nsta, nsta, nlag), '=f4')
    arr  = vol.reshape(nsta, nsta, nlag)
    for m0 in range(0, nsta, chunk):
        m1 = min(m0 + chunk, nsta)
        arr[m0:m1] = np.real(np.tensordot(coh[:, m0:m1, :], Em,
                                          axes=([0], [0]))).astype('=f4')
    log.info(f'seed {seed}, {len(rows)} annulus sources'
             + (f' and the local source at power {ploc[0]:.3g} to {ploc[-1]:.3g}'
                if row_loc >= 0 else '')
             + f'; {nsta} stations, {nlag} lags; spectra {t1 - t0:.0f} s, lags '
             f'{time.time() - t1:.0f} s')
    line = cliargs.stamp_call(PROG, call, [g])
    return store.MemoryStore(vol, axes, header={'xcorr_blocks': 'ZZ'}, history=[line])


def main(argv):
    try:
        opt, pos = cliargs.parse_args(argv, fail=sg.Tool(PROG, {}).fail, doc=__doc__, tool=PROG)
        t    = sg.Tool(PROG, opt)
        pack = True if opt.get('pack', 'n').lower() in ('y', '1', 'true') else None
        verb = opt.get('verbose', 'n').lower() in ('y', '1', 'true')
        files = [opt['input']] if opt.get('input') else []
        files += pos
        out  = opt.get('out', opt.get('output'))
        if out is None and len(files) > 1:
            out = files.pop()
        if len(files) != 1:
            t.fail('one Green\'s-function volume, named: the input is read whole')
        if out in (None, '-', ''):
            t.fail('the correlations are written to a named file: out=c.rsf or a '
                   'second positional')
        kw = {name: opt[name] for name in ('srcs',) if name in opt}
        kw.update({name: t.f(name) for name in FLOATS if name in opt})
        kw.update({name: t.i(name) for name in INTS if name in opt})
        with cliargs.notes_on_stderr(PROG) as log:
            ## each frequency, when asked
            if verb:
                log.setLevel(logging.DEBUG)
                for h in log.handlers:
                    h.setLevel(logging.DEBUG)
            res = run(files[0], **kw)
        store.write(out, res, history=cliargs.stamp(PROG, opt, files), pack=pack)
        return 0
    except (ToolError, OSError, rsf.RsfError) as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

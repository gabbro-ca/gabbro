# the backproject tool: correlation envelopes stacked on a source grid at the lags a point source would produce.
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
# Algorithm:  after Girard (2026), Kilauea_ambient SRCTEST script
#             backproject.py, a maintainer's program; the source grid
#             search after Shapiro, Ritzwoller and Bensen (2006),
#             Geophysical Research Letters 33:L18310,
#             doi:10.1029/2006GL027010, and Ballmer, Wolfe, Okubo,
#             Haney and Thurber (2013), Geophysical Journal
#             International 194(1):512-523, doi:10.1093/gji/ggt112.
'''
the backproject tool: docs/specs/source-location-v1.md sect. 3 items
1, 2, 4, 5 and 7.

run() is the tool: typed arguments in, the maps and the table of their
peaks out as stores held in memory (ADR 0046, the amendment of
2026-12-01). main(argv) is its command line, which the C shim
(tools/backproject) execs after validating the call against the
registry: it parses, calls run() and writes. Every station pair whose
band-passed envelope peak inside the velocity window stands above the
noise is kept, its envelope divided by its rms inside the window; at
every node of a source grid, every velocity and sign, the envelopes
are read at the lag a source at the node would produce and averaged.
The map peaks where the one-sided energy of many pairs agrees on one
source. numpy only.

run() reports the pairs it drops, the peak of each map and the
summary on the logger at INFO, and its progress at DEBUG; the command
line prints the first always, the peaks and the summary once the maps
are written, and the second with verbose=y or on a terminal.
'''
import sys
import tempfile

import numpy as np

from .. import ToolError, cliargs
from ..io import rsf
from ..io import store
from . import corrpairs as cp

PROG    = 'backproject'
OUTPUTS = ('peakout',)
FLOATS  = ('flo', 'fhi', 'vlo', 'dx', 'dy', 'margin', 'taper', 'dmin', 'dmax', 'guard', 'smin')
INTS    = ('nnoise', 'nsub', 'seed')

fail = cp.refusal(PROG)


def getf(opt, name, default=None):
    if name not in opt:
        if default is None:
            fail(f'{name}= must be given')
        return default
    try:
        return float(opt[name])
    except ValueError:
        fail(f'{name}= takes a number, not {opt[name]!r}')


def geti(opt, name, default):
    if name not in opt:
        return default
    try:
        return int(opt[name])
    except ValueError:
        fail(f'{name}= takes an integer, not {opt[name]!r}')


## ---- the numerics, pure functions the reference test repeats ----------

def gate(x, r, lag, win, nfft, vlo, guard, nnoise, odt='=f4'):
    '''
    The ratio of sect. 3 item 4 and the normalised envelopes of item 7, for the pairs of one master.

    Args:
        x      (array): correlations [npair, n1], float64
        r      (array): pair distances [npair], metres
        lag    (array): lags [n1], seconds
        win    (array): band window, cp.band_window
        nfft   (int):   transform length, cp.nfft_of
        vlo    (float): slow edge of the window [m/s]
        guard  (float): gap beyond the window before the noise [s]
        nnoise (int):   fewest noise samples for a ratio
        odt    (str):   the envelopes' type: float32, float64 for a double volume

    Returns:
        tuple: snr [npair], normalised envelopes [npair, n1] of type odt
    '''
    xb, env = cp.band_envelope(x, nfft, win)
    thi     = (r / vlo)[:, None]
    inw     = np.abs(lag[None, :]) <= thi
    far     = np.abs(lag[None, :]) > thi + guard
    nfar    = far.sum(1)
    noise   = np.sqrt((xb ** 2 * far).sum(1) / np.maximum(nfar, 1))
    pk      = (env * inw).max(1)
    snr     = np.where(nfar >= nnoise, cp.ratio(pk, noise), 0.0)
    rms     = np.sqrt((env ** 2 * inw).sum(1) / np.maximum(inw.sum(1), 1))
    return snr, cp.ratio(env, rms[:, None]).astype(odt)


def node_values(x0, y0, xm, ym, xr, yr, env, o1, dt, vels, signs):
    '''
    The mean normalised envelope at the lags a source at (x0, y0) would
    produce, for every (sign, velocity), sect. 3 item 7.

    Args:
        x0, y0 (float): the node [m]
        xm, ym (array): masters of the pairs [m]
        xr, yr (array): receivers of the pairs [m]
        env    (array): normalised envelopes [npair, n1]
        o1, dt (float): the lag axis [s]
        vels   (array): velocities [m/s]
        signs  (list):  lag signs, +1 first

    Returns:
        array: values [len(signs), len(vels)]
    '''
    npair, n1 = env.shape
    rows = np.arange(npair)
    dd   = np.hypot(x0 - xm, y0 - ym) - np.hypot(x0 - xr, y0 - yr)
    val  = np.zeros((len(signs), len(vels)))
    for i, s in enumerate(signs):
        for j, v in enumerate(vels):
            k  = np.rint((s * dd / v - o1) / dt).astype(np.int64)
            ok = (k >= 0) & (k < n1)
            val[i, j] = env[rows[ok], k[ok]].sum(dtype='=f8') / npair
    return val


def vel_text(v):
    '''a velocity as backproject_vels= holds it: six significant digits
    where they read back as v, and every digit v needs otherwise (D20).'''
    s = f'{v:g}'
    return s if float(s) == v else repr(float(v))


def run(vol, *, recs=None, block=None, flo=None, fhi=None, vlo=None, vels=None, dx=None,
        dy=None, margin=0.0, taper=0.1, dmin=0.0, dmax=None, guard=2.0, nnoise=10, smin=3.0,
        nsub=400000, seed=2, sign='1'):
    '''
    Correlation envelopes stacked on a source grid at the lags a point
    source would produce.

    Args:
        vol    (str or Store): the correlation volume: lag on axis 1 [s], receiver on axis 2, master on axis 3, blocks above, real data
        recs   (str or Store): the stations: x, y [m] per column, n1 = 2
        block  (str):          the block stacked, by name from xcorr_blocks= or by index; ZZ, the only block, or 0 when None
        flo    (float):        the low corner of the band [Hz]
        fhi    (float):        the high corner of the band [Hz], below the Nyquist frequency
        vlo    (float):        the slow edge of the velocity window [m/s]
        vels   (list):         the velocities stacked [m/s], one or more, each positive
        dx     (float):        the grid step along x [m]
        dy     (float):        the grid step along y [m]; dx when None
        margin (float):        the grid's reach beyond the stations [m]
        taper  (float):        the fractional width of each corner's cosine taper
        dmin   (float):        the shortest pair distance kept [m]
        dmax   (float):        the longest pair distance kept [m]; no limit when None
        guard  (float):        the gap beyond the window before the noise [s]
        nnoise (int):          the fewest noise samples for a signal-to-noise ratio
        smin   (float):        the least signal-to-noise ratio of a pair stacked
        nsub   (int):          the most pairs stacked, a draw of them beyond
        seed   (int):          the seed of that draw, zero or more
        sign   (str):          the lag signs stacked: 1, -1 or both

    Returns:
        (dict): name to MemoryStore, float32, float64 each when the volume is double: out the maps (x on axis 1, y on axis 2 [m], velocity index on axis 3, sign on axis 4, backproject_vels= the velocities), peakout the peak of each map (velocity, sign, x, y, value, value over the median)

    Raises:
        ToolError: the refusal the command line prints
    '''
    log  = cliargs.notes(PROG)
    vals = None if vels is None else [float(v) for v in np.atleast_1d(vels)]
    call = dict(recs=None if recs is None else cliargs.name_of(recs), block=block, flo=flo,
                fhi=fhi, vlo=vlo, vels=vals, dx=dx, dy=dy, margin=margin, taper=taper,
                dmin=dmin, dmax=dmax, guard=guard, nnoise=nnoise, smin=smin, nsub=nsub,
                seed=seed, sign=sign)
    for name, val in (('recs', recs), ('vels', vels), ('flo', flo), ('fhi', fhi), ('vlo', vlo),
                      ('dx', dx)):
        if val is None:
            fail(f'{name}= must be given')
    if not vals:
        fail("vels= takes a comma list of velocities, not ''")
    flo, fhi, vlo = float(flo), float(fhi), float(vlo)
    dx     = float(dx)
    dy     = dx if dy is None else float(dy)
    margin = float(margin)
    taper  = float(taper)
    dmin   = float(dmin)
    dmax   = np.inf if dmax is None else float(dmax)
    guard  = float(guard)
    nnoise = int(nnoise)
    smin   = float(smin)
    nsub   = int(nsub)
    seed   = int(seed)
    signs  = cp.signs_of(sign, fail)
    vels   = np.array(vals)
    if not (0 < flo < fhi) or vlo <= 0 or not (0 < taper < 1):
        fail('need 0 < flo < fhi, vlo > 0 and 0 < taper < 1')
    ## the grid and the stack need finite numbers; dmax= may be inf (D17)
    for name, val in (('dx', dx), ('dy', dy), ('margin', margin)):
        if not np.isfinite(val):
            fail(f'{name}={cliargs.spell(val)} is not a finite number')
    bad = [cliargs.spell(v) for v in vals if not np.isfinite(v)]
    if bad:
        fail(f'vels={cliargs.spell(vals)} holds {bad[0]}, which is not a finite velocity')
    if np.any(vels <= 0):
        fail('every velocity of vels= must be positive')
    if dx <= 0 or dy <= 0 or margin < 0 or nsub < 1 or nnoise < 1:
        fail('need positive dx, dy, nsub and nnoise, and margin >= 0')
    if dmin < 0 or dmax < dmin or guard < 0:
        fail('need 0 <= dmin <= dmax and guard >= 0')

    src          = cp.volume(vol, fail)
    data, o1, dt = cp.read_block(src, block, fail)
    nrec, n1     = data.shape[1], data.shape[2]
    xy           = cp.read_recs(recs, nrec, fail)
    cp.finite_recs(xy, cliargs.name_of(recs), fail)
    im, ir, d    = cp.pair_list(xy, dmin, dmax)
    same         = d <= 0
    if same.any():
        log.info(f'{int(same.sum())} pair(s) of stations at one point dropped')
        im, ir, d = im[~same], ir[~same], d[~same]
    if fhi >= 0.5 / dt:
        fail(f'fhi={fhi:g} is not below the Nyquist frequency {0.5 / dt:g} Hz')
    if len(im) == 0:
        fail('no pair to stack: check dmin= and dmax=')
    lag  = o1 + dt * np.arange(n1)
    nfft = cp.nfft_of(n1)
    win  = cp.band_window(nfft, dt, flo, fhi, taper)
    cp.band_check(win, nfft, dt, flo, fhi, taper, fail)
    odt  = cp.out_type(src)
    ## pass 1: the normalised envelopes of the pairs the gate keeps, in odt
    envs, kms, krs = [], [], []
    masters = np.unique(im)
    prog = cp.Progress(PROG, 'masters', len(masters), log)
    prog.step(0)
    for k, m in enumerate(masters):
        sel  = np.nonzero(im == m)[0]
        x    = np.array(data[m, ir[sel], :], dtype='=f8')
        snr, env = gate(x, d[sel], lag, win, nfft, vlo, guard, nnoise, odt)
        keep = snr >= smin
        if keep.any():
            envs.append(env[keep])
            kms.append(np.full(int(keep.sum()), m))
            krs.append(ir[sel][keep])
        prog.step(k + 1)
    if not envs:
        fail(f'no pair passes snr >= {smin:g} among {len(im)}: lower smin=')
    env = np.concatenate(envs)
    km  = np.concatenate(kms)
    kr  = np.concatenate(krs)
    npass = len(km)
    if npass > nsub:
        if seed < 0:
            fail(f'seed={seed} is negative, where the draw of {nsub} pairs of {npass} '
                 f'takes a seed of zero or more')
        sel = np.random.default_rng(seed).choice(npass, nsub, replace=False)
        env, km, kr = env[sel], km[sel], kr[sel]
    xm, ym = xy[km, 0], xy[km, 1]
    xr, yr = xy[kr, 0], xy[kr, 1]

    ## pass 2: the stack at the predicted lag
    gx, gy = cp.source_grid(xy, dx, dy, margin, fail)
    maps = np.zeros((len(signs), len(vels), len(gy), len(gx)))
    prog = cp.Progress(PROG, 'rows', len(gy), log)
    prog.step(0)
    for iy, y0 in enumerate(gy):
        for ix, x0 in enumerate(gx):
            maps[:, :, iy, ix] = node_values(x0, y0, xm, ym, xr, yr, env,
                                             o1, dt, vels, signs)
        prog.step(iy + 1)

    peaks = []
    for i, s in enumerate(signs):
        for j, v in enumerate(vels):
            mp     = maps[i, j]
            jy, jx = np.unravel_index(int(np.argmax(mp)), mp.shape)
            med    = float(np.median(mp))
            sharp  = float(mp.max()) / med if med > 0 else 0.0
            peaks.append([v, s, gx[jx], gy[jy], float(mp.max()), sharp])
    peaks = np.array(peaks)

    line = cliargs.stamp_call(PROG, call, [vol])
    axes = [rsf.Axis(len(gx), dx, float(gx[0]), 'x', 'm'),
            rsf.Axis(len(gy), dy, float(gy[0]), 'y', 'm'),
            rsf.Axis(len(vels), 1.0, 0.0, 'Velocity index', None),
            rsf.Axis(len(signs), -2.0 if len(signs) > 1 else 1.0, signs[0], 'Sign', None)]
    keys = {'backproject_vels': ','.join(vel_text(v) for v in vels)}
    if odt == '=f4':
        res  = {'out':     store.MemoryStore(maps.astype('=f4'), axes, header=keys,
                                             history=[line]),
                'peakout': store.MemoryStore(peaks.astype('=f4'),
                                             [rsf.Axis(6, 1.0, 0.0, None, None),
                                              rsf.Axis(len(peaks), 1.0, 0.0, 'Map', None)],
                                             history=[line])}
    else:
        ## a double volume (issue #195): the maps and the peaks in double.
        ## the float lines above keep their text and their line numbers,
        ## so that a warning numpy prints for float input is as before
        res  = {'out':     store.MemoryStore(maps, axes, header=keys, history=[line]),
                'peakout': store.MemoryStore(peaks, [rsf.Axis(6, 1.0, 0.0, None, None),
                                                     rsf.Axis(len(peaks), 1.0, 0.0, 'Map', None)],
                                             history=[line])}
    for row in peaks:
        log.info(f'{row[0]:g} m/s, sign {int(row[1]):+d}: peak at '
                 f'({row[2]:g}, {row[3]:g}) m, {row[4]:.4g}, {row[5]:.3f} times '
                 f'the median', extra=cp.CLOSING)
    b = int(np.argmax(peaks[:, 5]))
    log.info(f'{len(km)} pairs of {npass} that pass, of {len(im)}; the sharpest '
             f'map is {peaks[b, 0]:g} m/s, sign {int(peaks[b, 1]):+d}, peak at '
             f'({peaks[b, 2]:g}, {peaks[b, 3]:g}) m', extra=cp.CLOSING)
    return res


def main(argv):
    try:
        opt, pos = cliargs.parse_args(argv, fail=fail, doc=__doc__, outputs=OUTPUTS)
        pack  = True if opt.get('pack', 'n').lower() in ('y', '1', 'true') else None
        verb  = opt.get('verbose', 'n').lower() in ('y', '1', 'true')
        files = [opt['input']] if opt.get('input') else []
        files += pos
        out   = opt.get('out', opt.get('output'))
        if out is None and len(files) > 1:
            out = files.pop()
        if len(files) > 1:
            fail(f'one correlation volume; got {len(files)}')
        if 'recs' not in opt:
            fail('recs= must be given')
        if 'vels' not in opt:
            fail('vels= must be given')
        if out in (None, '-', ''):
            fail('the maps are written to a named file: out=maps.rsf or a '
                 'second positional')
        kw = {name: opt[name] for name in ('recs', 'block', 'sign') if name in opt}
        kw.update({name: getf(opt, name) for name in FLOATS if name in opt})
        kw.update({name: geti(opt, name, None) for name in INTS if name in opt})
        try:
            kw['vels'] = [float(v) for v in opt['vels'].split(',')]
        except ValueError:
            fail(f'vels= takes a comma list of velocities, not {opt["vels"]!r}')
        ## a number that is not finite, named as it was typed
        for name in ('dx', 'dy', 'margin'):
            if name in kw and not np.isfinite(kw[name]):
                fail(f'{name}={opt[name]} is not a finite number')
        bad = [s.strip() for s, v in zip(opt['vels'].split(','), kw['vels'])
               if not np.isfinite(v)]
        if bad:
            fail(f'vels={opt["vels"]} holds {bad[0]}, which is not a finite velocity')
        with tempfile.TemporaryDirectory(prefix='gb-backproject-') as scratch, \
                cp.notes_on_stderr(PROG, verb):
            name = files[0] if files else None
            src  = name if name not in (None, '-') else \
                cp.Piped(lambda: cp.open_input(None, scratch, fail))
            res  = run(src, **kw)
            line = cliargs.stamp(PROG, opt, files)
            store.write(out, res['out'], history=line, pack=pack)
            if opt.get('peakout'):
                store.write(opt['peakout'], res['peakout'], history=line, pack=pack)
        return 0
    except (ToolError, OSError, rsf.RsfError) as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
# the line example's claims, checked against the model the shots were made from.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the line example's claims, checked on the flow's outputs against the
model the shots were made from.

The SEG-Y read gives back the shots as written. The ridge picked in
each cell is the phase velocity the cell's spreads see, the true
slowness averaged along each spread. The Vs section predicts every
pick, holds the true time-averaged Vs over the top 5 and 10 m, and
finds the soft layer thickening along the line. The start model keeps
the section's Vs, with Vp and density from it. The FWI's shots are
zero ahead of the mute line, have a peak of one on every trace and
little energy outside the band, and the line-source kernel integrates
1/sqrt(t) over each sample. Run after gb run, in the flow's directory;
exits 1 when any claim fails.
'''
import sys

import numpy as np

import gabbro

## the flow's parameters and geometry, read from its source: no byte
## code is written, so an edit to flow.py can never be shadowed by a stale one
sys.dont_write_bytecode = True
from flow import (CFG, cell_x, delays, node_x, shot_x, spreads,   # noqa: E402
                  thickness)

PICK_MAX  = 1.0     # [%] most error of a pick against the spreads' true phase velocity
PICK_MED  = 0.3     # [%] most median error in a cell
PICK_BAND = (15.0, 30.0)  # [Hz] the band every cell's picks must cover
FIT_MAX   = 1.0     # [%] most misfit of the section's prediction of a pick
VS5_MAX   = 6.0     # [%] most error of the time-averaged Vs over the top 5 m
VS10_MAX  = 2.0     # [%] the same over the top 10 m
START_MAX = 2.0     # [%] most change of the 10 m average by the start model's smoothing
REL_EPS   = 1e-6    # float32 rounding, relative
BAND_OUT  = 0.5     # [%] most energy of the prepared shots outside flo/2 to 2 fhi


def report(name, ok, detail):
    '''print one claim's verdict.

    Args:
        name   : what is claimed
        ok     : whether it holds
        detail : the numbers behind the verdict

    Returns:
        ok
    '''
    print(f'{"ok  " if ok else "FAIL"} {name}: {detail}')
    return ok


def read(path):
    '''(values in double, axes) of an rsf file.'''
    f = gabbro.open(path)
    return np.asarray(f.array, dtype=np.float64), f.axes


def coords(ax):
    '''the coordinates along one axis.'''
    return ax.o + ax.d * np.arange(ax.n)


def true_vs(z, h):
    '''[m/s] the model's Vs at depths z [m] under a soft layer h [m] thick.'''
    vs = CFG['vs']
    return np.where(z < h, vs[0], np.where(z < CFG['z2'], vs[1], vs[2]))


def time_average(z, v, depth):
    '''[m/s] depth over the vertical S time to depth, v sampled at z.'''
    m = z <= depth
    return depth / np.trapezoid(1.0 / v[m], z[m])


def spread_truth(truth, f):
    '''[m/s] the phase velocity each cell's spreads see at f: in each
    spread, the slope of a line fitted to the true delay over the
    offsets (the phase-shift transform takes no common phase), the
    slownesses averaged over the cell's spreads.'''
    c    = CFG
    tau  = delays(c, truth, f)
    xr   = np.array(node_x(c))
    xs   = np.array(shot_x(c))
    n    = c['spread'][0]
    slow = np.zeros((c['cells'][0], f.size))
    cnt  = np.zeros(c['cells'][0])
    for s in spreads(c):
        idx  = s['lo'] + np.arange(n)
        off  = np.abs(xr[idx] - xs[s['shot']])
        a    = np.c_[off, np.ones(n)]
        slow[s['cell']] += np.linalg.lstsq(a, tau[s['shot'], idx, :], rcond=None)[0][0]
        cnt[s['cell']]  += 1
    return cnt[:, None] / slow


def check_segy():
    '''the shots read from SEG-Y are the shots written.'''
    a, _ = read('synthetic.rsf')
    b, _ = read('raw.rsf')
    same = a.size == b.size and np.array_equal(a.ravel(), b.ravel())
    return report('SEG-Y read', same, f'{b.size} samples, identical to those written: {same}')


def check_picks():
    '''every pick against the phase velocity the cell's spreads see.'''
    c       = CFG
    tr, ta  = read('truth.rsf')
    tr      = tr.reshape(ta[1].n, ta[0].n)
    pk, pa  = read('picks.rsf')
    fp      = coords(pa[0])
    pk      = pk.reshape(-1, fp.size)
    want    = spread_truth(tr, fp)
    ok      = True
    p       = c['pick']
    for i in range(pk.shape[0]):
        m    = (pk[i] > 0) & (fp >= p['fmin']) & (fp <= p['fmax'])
        err  = 100 * np.abs(pk[i][m] / want[i][m] - 1)
        span = (fp[m].min(), fp[m].max()) if m.any() else (np.nan, np.nan)
        good = (m.sum() > 0 and err.max() <= PICK_MAX and np.median(err) <= PICK_MED
                and span[0] <= PICK_BAND[0] and span[1] >= PICK_BAND[1])
        ok  &= report(f'cell {i} picks', good,
                      f'{m.sum()} from {span[0]:.1f} to {span[1]:.1f} Hz, '
                      f'error max {err.max():.2f}% (at most {PICK_MAX}), median '
                      f'{np.median(err):.2f}% (at most {PICK_MED})')
    return ok


def check_fit():
    '''the section predicts every row of the table.'''
    pred, _ = read('vs-pred.rsf')
    tab, _  = read('table.rsf')
    pred    = pred.reshape(-1, 2)[:, 0]
    tab     = tab.reshape(-1, 7)
    err     = 100 * np.abs(np.log(tab[:, 1] / pred))
    return report('the section fits the table', err.max() <= FIT_MAX,
                  f'{tab.shape[0]} rows, |ln data - ln prediction| at most {err.max():.2f}% '
                  f'(at most {FIT_MAX})')


def check_section():
    '''the section's time-averaged Vs against the model's at each cell
    centre, and its trend along the line.'''
    c       = CFG
    vs, va  = read('vs.rsf')
    top, _  = read('vs-top.rsf')
    nl      = va[0].n
    vs      = vs.reshape(-1, nl)
    top     = top.reshape(-1, nl)
    z       = np.linspace(0.0, 10.0, 4001)
    ok      = True
    got10   = []
    for i, x in enumerate(cell_x(c)):
        lay  = np.clip(np.searchsorted(-top[i], z, side='right') - 1, 0, nl - 1)
        inv  = vs[i][lay]
        tru  = true_vs(z, thickness(c, x))
        for depth, most in ((5.0, VS5_MAX), (10.0, VS10_MAX)):
            g   = time_average(z, inv, depth)
            w   = time_average(z, tru, depth)
            err = 100 * (g / w - 1)
            ok &= report(f'cell {i} at {x:g} m, Vs over the top {depth:g} m', abs(err) <= most,
                         f'{g:.1f} m/s, true {w:.1f}: {err:+.2f}% (at most {most})')
            if depth == 10.0:
                got10.append(g)
    fall = bool(np.all(np.diff(got10) < 0))
    ok  &= report('the soft layer thickens along the line', fall,
                  f'Vs over the top 10 m falls from {got10[0]:.1f} to {got10[-1]:.1f} m/s '
                  f'cell by cell: {fall}')
    return ok


def check_start():
    '''the start model keeps the section; Vp and density follow from it.'''
    c        = CFG
    g, ga    = read('vs-grid.rsf')
    s0, _    = read('start-vs.rsf')
    vp, _    = read('start-vp.rsf')
    rho, _   = read('start-rho.rsf')
    z, x     = coords(ga[0]), coords(ga[1])
    g        = g.reshape(x.size, z.size)
    s0       = s0.reshape(x.size, z.size)
    worst    = 0.0
    for xc in cell_x(c):
        k     = int(np.argmin(np.abs(x - xc)))
        ratio = time_average(z, s0[k], 10.0) / time_average(z, g[k], 10.0)
        worst = max(worst, abs(100 * (ratio - 1)))
    ok  = report('the start model keeps the section', worst <= START_MAX,
                 f'its smoothing moves the 10 m average by at most {worst:.2f}% at the cells '
                 f'(at most {START_MAX})')
    ga_, gb_ = c['gardner']
    evp  = np.abs(vp.ravel() / (c['vpvs'] * s0.ravel()) - 1).max()
    erh  = np.abs(rho.ravel() / (ga_ * vp.ravel() ** gb_) - 1).max()
    ok  &= report('Vp and density of the start model', evp <= REL_EPS and erh <= REL_EPS,
                  f'Vp/Vs {c["vpvs"]} to {evp:.1e}, Gardner density to {erh:.1e} '
                  f'(at most {REL_EPS})')
    return ok


def check_fwi():
    '''the FWI's shots: muted, scaled, in the band; the kernel.'''
    c        = CFG
    p, pa    = read('prepared.rsf')
    t, xr    = coords(pa[0]), coords(pa[1])
    p        = p.reshape(pa[2].n, xr.size, t.size)
    mu       = c['mute']
    ahead    = 0
    for k, xs in enumerate(shot_x(c)):
        line   = mu['t0'] + np.abs(xr - xs) / mu['v0']
        ahead += np.count_nonzero(p[k][t[None, :] < line[:, None]])
    ok  = report('the mute', ahead == 0,
                 f'{ahead} nonzero samples ahead of the line t0 + |x - xs|/v0 in {pa[2].n} shots')
    peak = np.abs(p).max(-1)
    ok  &= report('a peak of one per trace', np.abs(peak - 1).max() <= REL_EPS,
                  f'{peak.size} traces, peaks from {peak.min():.7f} to {peak.max():.7f}')
    dt   = pa[0].d
    pw   = np.abs(np.fft.rfft(p, axis=-1)) ** 2
    f    = np.fft.rfftfreq(t.size, dt)
    lo   = c['band']['flo'] / 2
    hi   = c['band']['fhi'] * 2
    out  = 100 * pw[..., (f < lo) | (f > hi)].sum() / pw.sum()
    ok  &= report('the band', out <= BAND_OUT,
                  f'{out:.3f}% of the energy below {lo:g} Hz or above {hi:g} Hz '
                  f'(at most {BAND_OUT})')
    k, ka = read('kernel.rsf')
    tk    = coords(ka[0])
    run   = np.cumsum(k) * ka[0].d
    err   = np.abs(run / (2 * np.sqrt(tk + 0.5 * ka[0].d)) - 1).max()
    ok   &= report('the line-source kernel', err <= REL_EPS,
                   f'its running sum times dt is 2 sqrt(t + dt/2), the integral of '
                   f'1/sqrt(t), to {err:.1e} (at most {REL_EPS})')
    return ok


def main():
    ok  = check_segy()
    ok &= check_picks()
    ok &= check_fit()
    ok &= check_section()
    ok &= check_start()
    ok &= check_fwi()
    print('all claims hold' if ok else 'a claim failed')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())

# the pickdisp tool: two-station phase-velocity curves from a correlation volume.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
# Algorithm:  Magrini, Lauro, Kastle and Boschi (2022), Geophysical
#             Journal International 231(2):1011-1030,
#             doi:10.1093/gji/ggac236; after Kastle, Soomro, Weemstra,
#             Boschi and Meier (2016), Geophysical Journal International
#             207(3):1493-1512, doi:10.1093/gji/ggw341; the per-pair
#             image after Girard (2026), unpublished design, and Aki
#             (1957), Bull. Earthq. Res. Inst. 35:415-456; its far-field
#             phase after Lin, Moschetti and Ritzwoller (2008),
#             Geophysical Journal International 173(1):281-298,
#             doi:10.1111/j.1365-246X.2008.03720.x.
'''
the pickdisp tool: docs/specs/two-station-v1.md, tier 1.

run() is the tool: typed arguments in, the curves and the four side
outputs out as stores held in memory (ADR 0046, the amendment of
2026-12-01). main(argv) is its command line, which the C shim
(tools/pickdisp) execs after validating the call against the
registry: it parses, calls run() and writes the outputs the call
names. Per station pair the correlation's two
branches are folded and the causal half transformed, the per-pair
image Re[S/|S| exp(+i (2 pi f r / c - pi/4))] is built on a velocity
grid, and its ridge is followed against a reference curve and scored
by the image around each pick; the symmetric trace's
zero crossings and their Bessel branches are written as a
diagnostic, and tier 2, the maintainer's sweeps around seislib's
picker (seislib_pick, translated), catches the pairs the ridge
cannot follow. kernel=dj1 reads a horizontal block (RR or TT) with the
J0 - J2 kernel of Love and radial Rayleigh waves in both tiers (ADR
0072). numpy only.

run() reports each pair it drops, refuses in part or moves, and the
count of pairs, on the logger gabbro.tool.pickdisp; the command line
prints those lines on stderr.
'''
import sys
import tempfile

import numpy as np

from .. import ToolError, cliargs
from ..io import rsf
from ..io import store
from . import corrpairs as cp
from . import seislib_pick as sp

PROG    = 'pickdisp'
SAVGOL7 = np.array([-2.0, 3.0, 6.0, 7.0, 6.0, 3.0, -2.0]) / 21.0
QWIN    = 4             # [independent frequencies] each side of a pick the quality spans
OUTPUTS = ('qout', 'tierout', 'pairout', 'zcout')
## the numbers of a call, in the order the command line reads them
NUMS    = ('fmin', 'fmax', 'vmin', 'vmax', 'vfmin', 'vfmax', 'dmin', 'dmax', 'minlam',
           'minlam2', 'nv', 'sigma', 'sigmin', 'jump', 'amin', 'mute', 'minpicks', 'xstep',
           'nstep', 'maxiter', 'qfloor', 'pad', 'df')
INTS    = ('nv', 'minpicks', 'nstep', 'maxiter', 'pad')


## what ref= may be, the words of its refusals, ftan's and eikonal's
REF_LAYOUT = ('ref= is a curve: n1 = 2 (frequency in Hz, phase velocity in m/s), '
              'n2 >= 2 points, or one axis of a velocity per frequency bin, unit1=Hz')


def fail(msg):
    raise ToolError(PROG, msg)


def parse_args(argv):
    '''the C front end's grammar, bound once for every python tool
    (gabbro.cliargs); the tool has no bool parameters of its own.'''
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


def geti(opt, name, default):
    if name not in opt:
        return default
    try:
        return int(opt[name])
    except ValueError:
        fail(f'{name}= takes an integer, not {opt[name]!r}')


def as_flag(name, val):
    '''a bool parameter of run(): a bool, or a string as the command
    line spells it, y, 1 or true for on and n, 0 or false for off.'''
    if isinstance(val, str):
        low = val.lower()
        if low in ('y', '1', 'true'):
            return True
        if low in ('n', '0', 'false'):
            return False
        fail(f'{name}= takes y or n, not {val!r}')
    return bool(val)


def stamp(opt, inputs):
    '''the history line the C tools write, with their skip list.'''
    return cliargs.stamp(PROG, opt, inputs)


def _open_input(name, scratch):
    '''the named file as given, or stdin spooled to a file in scratch.'''
    if name not in (None, '-'):
        return name
    if sys.stdin.isatty():
        fail('no input: name an rsf file or pipe one in')
    return rsf.spool_stdin(scratch)


## ---- the numerics, each a pure function the reference test repeats ---

bessel_j0 = sp.bessel_j0
j0_zeros  = sp.j0_zeros


def cycle_jump(f, v, r):
    '''the velocity difference of one cycle in r f / c at (f, v).'''
    return np.abs(v - 1.0 / (1.0 / (r * f) + 1.0 / v))


def curve_pairs(vals, o1, d1):
    '''a curve on its frequency axis, one velocity per bin as pickpanel
    writes it, as (frequency, velocity) pairs [n, 2] in the values' own
    type: bin k at o1 + k d1, the frequency pickpanel refout= writes,
    and a bin of zero, outside the curve, left out (issue #358).'''
    v  = np.asarray(vals).reshape(-1)
    fq = o1 + d1 * np.arange(len(v))                        # [Hz]
    on = v != 0
    dt = v.dtype if v.dtype.kind == 'f' else np.dtype('=f8')
    return np.column_stack([fq[on].astype(dt), v[on].astype(dt)])


def group_delay(f, ref_f, ref_v, r):
    '''r d(f/c_ref)/df at f, the reference curve's group arrival over
    the distance r, with c_ref linear between its points and held
    beyond them, as np.interp reads it.'''
    c  = np.interp(f, ref_f, ref_v)
    k  = np.clip(np.searchsorted(ref_f, f, side='right') - 1, 0, len(ref_f) - 2)
    dc = np.where((f >= ref_f[0]) & (f <= ref_f[-1]),
                  np.diff(ref_v)[k] / np.diff(ref_f)[k], 0.0)
    return r * (c - f * dc) / c ** 2


def zero_lag_mute(u, i0, dt, r, vfmax, frac):
    '''zero |tau| < r/vfmax and roll on with a cosine of frac times
    that length on each side; returns a copy.'''
    u = u.astype('=f8').copy()
    n = len(u)
    tmute = r / vfmax
    nm = max(1, int(tmute / dt))
    nr = int(round(frac * nm))
    tau = (np.arange(n) - i0) * dt
    w = np.ones(n)
    w[np.abs(tau) < tmute] = 0.0
    if nr > 0:
        for side in (+1, -1):
            for j in range(nr):
                i = i0 + side * (nm + j)
                if 0 <= i < n:
                    w[i] = 0.5 * (1.0 - np.cos(np.pi * (j + 1) / (nr + 1)))
    return u * w


def velocity_filter(us, dt, r, vfmin, vfmax, p=0.05):
    '''seislib's time-domain window on the symmetric trace (index 0 is
    zero lag, positive lags follow, negative lags wrap at the end):
    keep [r/vfmax, r/vfmin] widened by p/2 on each side with cosine
    ends, mirrored to the wrap-around side.'''
    n = len(us)
    out = np.zeros(n)
    tmin = (r / vfmax) / dt * (1.0 - p / 2.0)
    tmax = (r / vfmin) / dt * (1.0 + p / 2.0)
    i1 = max(0, int(tmin))
    i2 = min(n // 2, int(tmax))
    if i1 >= i2:
        return out
    m = i2 - i1
    win = np.ones(m)
    nt = max(1, int(p * m))
    ramp = 0.5 * (1.0 - np.cos(np.pi * np.arange(nt) / nt))
    win[:nt] *= ramp
    win[m - nt:] *= ramp[::-1]
    out[i1:i2] = us[i1:i2] * win
    ## the mirror: the same lags on the negative side
    lo = n - i2 + 1
    hi = n - i1 + 1
    if i1 == 0:
        hi = n
    seg = us[lo:hi] * win[::-1][:hi - lo]
    out[lo:hi] = seg
    return out


def pair_image(spec_c, freqs, r, kcols, vgrid):
    '''Re[S/|S| exp(+i (2 pi f r / c - pi/4))] on the grid columns kcols.
    the causal branch of a diffuse-field correlation has the far-field
    phase -(k r - pi/4) (Yao and others 2006; Lin, Moschetti and
    Ritzwoller 2008), so the ridge sits at c(f) and not 1/(8 r/lambda)
    above it.'''
    S = spec_c[kcols]
    mag = np.abs(S)
    unit = np.where(mag > 0, S / np.where(mag > 0, mag, 1.0), 0.0)
    f = freqs[kcols]
    ph = np.exp(1j * (2 * np.pi * f[None, :] * r / vgrid[:, None] - np.pi / 4))
    img = np.real(unit[None, :] * ph)
    return np.clip(img, -1.0, 1.0)                 # (nv, ncols)


def ridge_choose(vc, dc, vpred, f, r, sigma, sigmin):
    '''sect. 3 item 5's choice among a column's maxima vc of image value
    dc around the prediction vpred: returns (index of the best, width,
    whether the next alias sits inside the width too).'''
    cj = cycle_jump(f, vpred, r)
    ## the width, half the local cycle jump within sigmin= and sigma=,
    ## its floor never above one cycle jump (the 2026-09-26 review, 4.2)
    sg = min(max(0.5 * cj, min(sigmin, cj)), sigma)
    score = dc * np.exp(-0.5 * ((vc - vpred) / sg) ** 2)
    order = np.argsort(-score, kind='stable')
    return int(order[0]), sg, len(order) > 1 and abs(vc[order[1]] - vpred) <= sg


def ridge_follow(img, vgrid, fcols, ref_f, ref_v, r, sigma, sigmin,
                 jump, amin, minpicks, repick=False):
    '''sect. 3 item 5: returns (picked mask, velocities, image value at
    the pick, ok, columns refused, columns re-picked) on the columns.
    the image value is one at a pick by construction, for noise too;
    the pair's quality is ridge_quality's. repick keeps every pick on
    the reference's branch.'''
    nv, nc = img.shape
    dv = vgrid[1] - vgrid[0]
    picked = np.zeros(nc, dtype=bool)
    vel = np.zeros(nc)
    qual = np.zeros(nc)
    nref = nset = 0
    last_v = last_f = None
    inner = np.arange(1, nv - 1)
    for ic in range(nc):
        col = img[:, ic]
        cmax = col.max()
        if cmax < 1e-6:
            continue
        f = fcols[ic]
        rf = np.interp(f, ref_f, ref_v)
        ismax = (col[inner] > col[inner - 1]) & (col[inner] >= col[inner + 1]) \
            & (col[inner] >= amin * cmax)
        cand = inner[ismax]
        if len(cand) == 0:
            continue
        dl, dc, dr = col[cand - 1], col[cand], col[cand + 1]
        den = dl - 2.0 * dc + dr
        sub = cand + np.where(den != 0, 0.5 * (dl - dr) / np.where(den != 0, den, 1.0), 0.0)
        vc = vgrid[0] + sub * dv
        fresh = last_v is None
        vpred = rf if fresh else last_v + (rf - np.interp(last_f, ref_f, ref_v))
        b, sg, alias = ridge_choose(vc, dc, vpred, f, r, sigma, sigmin)
        ## repick: a candidate more than half a cycle from the reference
        ## has left its branch, so the column is picked afresh from the
        ## reference and held to jump= against it, rather than walked onto
        ## the next cycle or dropped (rulings 33 and 34 of the 2026-09-26
        ## triage); sound only for a reference within half a cycle of c(f)
        again = repick and not fresh and abs(vc[b] - rf) > 0.5 * cycle_jump(f, rf, r)
        if again:
            b, sg, alias = ridge_choose(vc, dc, rf, f, r, sigma, sigmin)
        ## the next alias inside the width too: the prediction cannot
        ## choose the cycle (Kastle and others 2016), so the column is
        ## refused and counted rather than walked
        if alias:
            nref += 1
            continue
        best = vc[b]
        if best <= 0.0:
            continue
        if not fresh and abs(best - (rf if again else last_v)) > jump * sg:
            continue
        nset += int(again)
        picked[ic] = True
        vel[ic] = best
        qual[ic] = dc[b]
        last_v, last_f = best, f
    if picked.sum() < minpicks:
        return picked, vel, qual, False, nref, nset
    idx = np.nonzero(picked)[0]
    v = vel[idx]
    if len(v) >= 7:
        sm = v.copy()
        for k in range(3, len(v) - 3):
            sm[k] = np.dot(SAVGOL7, v[k - 3:k + 4])
        v = sm
    vel[idx] = v
    return picked, vel, qual, True, nref, nset


def ridge_quality(spec, freqs, r, fcols, curve, ref_f, ref_v, span):
    '''sect. 3 item 8: at every column the curve holds, the image averaged
    over the transform bins within QWIN/span of it (span the folded
    trace's length, so 2 QWIN + 1 independent frequencies), along the
    reference's shape through the pick. a ridge stays near one there;
    noise has a random phase away from the pick's own frequency, so it
    averages toward 1/(2 QWIN + 1).'''
    mag  = np.abs(spec)
    unit = np.where(mag > 0, spec / np.where(mag > 0, mag, 1.0), 0.0)
    qual = np.zeros(len(fcols))
    for j in np.nonzero(curve > 0)[0]:
        sel = np.abs(freqs - fcols[j]) <= QWIN / span
        fk  = freqs[sel]
        vk  = curve[j] + np.interp(fk, ref_f, ref_v) - np.interp(fcols[j], ref_f, ref_v)
        ok  = vk > 0
        ph  = np.exp(1j * (2 * np.pi * fk[ok] * r / vk[ok] - np.pi / 4))
        qual[j] = np.sum(np.real(unit[sel][ok] * ph)) / len(fk)
    return qual


def curve_on_grid(picked, vel):
    '''linear between picked columns, zero outside the picked span.'''
    out = np.zeros(len(vel))
    idx = np.nonzero(picked)[0]
    if len(idx) == 0:
        return out
    span = np.arange(idx[0], idx[-1] + 1)
    out[span] = np.interp(span, idx, vel[idx])
    return out


def near_cut(curve, far, minpicks):
    '''zero the columns where the pair is nearer than the wavelength
    gate allows; None when fewer than minpicks picks remain.'''
    out = np.where(far, curve, 0.0)
    return out if np.count_nonzero(out) >= minpicks else None


def zero_crossings(freqs, re_spec, r, fmin, fmax, vmin, vmax, horizontal=False):
    '''Kastle's enumeration, seislib's translation, in metres: rows
    (f, c, branch), against the zeros of J0, or of J0 - J2 when
    horizontal.'''
    km = 1e-3
    zc = sp.get_zero_crossings(freqs, re_spec, r * km, freqmin=fmin, freqmax=fmax,
                               cmin=vmin * km, cmax=vmax * km,
                               horizontal_polarization=horizontal, return_indexes=True)
    if len(zc) == 0:
        return np.zeros((0, 3))
    zc = zc.copy()
    zc[:, 1] /= km
    return zc


## ---- tier 2: the maintainer's sweeps around seislib's picker -----------
## original work (the BHP/Ocelot notebooks of 2026, see the core's audit):
## filter presets from tight to loose, a geometric x_step schedule, a
## reference-guided bootstrap scored against the reference's shape with
## flat-velocity sweeps as the fallback, then refinement with the
## reference blended toward the picks. seislib's units: km, km/s.

FILTER_PRESETS = [(3.4, 0.9, 2), (4.2, 1.2, 1), (5.5, 1.5, 1),
                  (6.5, 2.0, 0), (8.0, 3.0, 0)]     # (fw, fh, pick threshold x100)
GOOD_ND, SIGMA_REF = 15, 0.5                        # picks, km/s
GOOD_CYC           = 0.5                            # [local cycle jumps] the early exit's rms


def cycle_rms(curve, ref_f, ref_v, r_km):
    '''the rms distance of the picks from the reference, each in units
    of GOOD_CYC times the local cycle jump at its own frequency; the
    early exit takes a curve at one or under (ruling 17 of the
    2026-09-26 triage, where it was 0.4 km/s for every pair).'''
    rv  = np.interp(curve[:, 0], ref_f, ref_v)
    tol = GOOD_CYC * cycle_jump(curve[:, 0], rv, r_km)
    return float(np.sqrt(np.mean(((curve[:, 1] - rv) / tol) ** 2)))


def nearest_branch(curve, ref_f, ref_v, r_km):
    '''a curve more than one cycle from the reference (cycle_rms above
    2) moved whole by the number of J0 zero-crossing branches, half a
    cycle each (pi in 2 pi f r / c), that brings it nearest the
    reference in rms; the curve's own shape is kept (rulings 33 and 34
    of the 2026-09-26 triage: re-picked, not dropped). returns (curve,
    branches moved, positive toward lower velocity).'''
    if cycle_rms(curve, ref_f, ref_v, r_km) <= 2.0:
        return curve, 0
    f, v = curve[:, 0], curve[:, 1]
    rv   = np.interp(f, ref_f, ref_v)
    x    = 2 * np.pi * f * r_km / v
    k0   = int(np.round(np.median((2 * np.pi * f * r_km / rv - x) / np.pi)))
    best = (np.inf, 0, v)
    for k in range(k0 - 2, k0 + 3):
        xk = x + k * np.pi
        if np.any(xk <= 0):
            continue
        vk  = 2 * np.pi * f * r_km / xk
        rms = float(np.sqrt(np.mean((vk - rv) ** 2)))
        if rms < best[0]:
            best = (rms, k, vk)
    if best[1] == 0:
        return curve, 0
    out = curve.copy()
    out[:, 1] = best[2]
    return out, best[1]


def xstep_schedule(fw, x_step_min=0.05, n_steps=6):
    x_start = fw * 0.9
    if n_steps <= 1:
        return [None, x_start]
    ratio = (x_step_min / x_start) ** (1.0 / (n_steps - 1))
    return [None] + [x_start * ratio ** i for i in range(n_steps)]


def refcurve_from_picks(pf, pv, fmin, fmax, df, vmin, vmax):
    '''the median pick per frequency bin, Savitzky-Golay smoothed.'''
    out_f, out_v = [], []
    edges = np.arange(fmin, fmax + df, df)
    for f0, f1 in zip(edges[:-1], edges[1:]):
        sel = (pf >= f0) & (pf < f1) & (pv >= vmin) & (pv <= vmax)
        if sel.any():
            out_f.append(0.5 * (f0 + f1))
            out_v.append(float(np.median(pv[sel])))
    out_f, out_v = np.array(out_f), np.array(out_v)
    if len(out_v) >= 7:
        sm = out_v.copy()
        for k in range(3, len(out_v) - 3):
            sm[k] = np.dot(SAVGOL7, out_v[k - 3:k + 4])
        out_v = sm
    return out_f, out_v


def blend_ref(new_f, new_v, old_f, old_v, alpha):
    return alpha * new_v + (1.0 - alpha) * np.interp(new_f, old_f, old_v)


def _extract(freqs, spec, r_km, ref_f, ref_v, fmin, fmax, vmin, vmax, fw, fh,
             xstep, pt, horizontal=False):
    ref = np.column_stack([ref_f, ref_v])
    try:
        _, curve = sp.extract_dispcurve(freqs, spec, r_km, ref, freqmin=fmin,
                                        freqmax=fmax, cmin=vmin, cmax=vmax,
                                        filt_width=fw, filt_height=fh,
                                        x_step=xstep, pick_threshold=max(pt, 0.01),
                                        horizontal_polarization=horizontal)
    except (ValueError, IndexError, FloatingPointError):
        return np.zeros((0, 3))
    return curve


def bootstrap(freqs, spec, r_km, ref_f, ref_v, fmin, fmax, vmin, vmax,
              x_step_min, n_steps, horizontal=False):
    '''phase 1: the reference seed over presets and steps, exit early on a
    shape match; phase 2: flat-velocity seeds, best score kept.'''
    refs = [(np.asarray(ref_f, float), np.asarray(ref_v, float))]
    flo, fhi = max(0.1, fmin), min(fmax, 5.0)
    vswp_max = min(vmax, ref_v[0] * 1.5)
    vswp_max = max(vswp_max, vmin + 0.3)
    vf = vmin
    while vf <= vswp_max + 0.01 and len(refs) < 30:
        refs.append((np.array([flo, fhi]), np.array([vf, vf])))
        vf += 0.3
    best = (-1e30, None, None)
    for ri, (rf, rv) in enumerate(refs):
        if ri == 0:
            start = 3 if r_km >= 5.0 else 2 if r_km >= 3.0 else 1
        else:
            start = 0
        done = False
        for fw, fh, pt in FILTER_PRESETS[start:]:
            for xs in xstep_schedule(fw, x_step_min, n_steps):
                curve = _extract(freqs, spec, r_km, rf, rv, fmin, fmax, vmin, vmax,
                                 fw, fh, xs, pt / 100.0, horizontal)
                if len(curve) < 4:
                    continue
                rms = np.sqrt(np.mean((curve[:, 1] - np.interp(curve[:, 0], refs[0][0], refs[0][1])) ** 2))
                score = len(curve) * np.exp(-rms / SIGMA_REF)
                if score > best[0]:
                    best = (score, curve, (rf, rv))
                if ri == 0 and len(curve) >= GOOD_ND \
                        and cycle_rms(curve, refs[0][0], refs[0][1], r_km) <= 1.0:
                    done = True
                    break
            if done:
                break
        if done:
            break
        if ri == 0 and best[1] is not None:
            if cycle_rms(best[1], refs[0][0], refs[0][1], r_km) <= 2.0:
                break
    return best[1], best[2]


def refine(freqs, spec, r_km, curve, ref_f, ref_v, fmin, fmax, vmin, vmax,
           max_iter, x_step_min, n_steps, horizontal=False):
    last = curve
    for _ in range(max_iter):
        got = None
        for fw, fh, pt in FILTER_PRESETS:
            for xs in xstep_schedule(fw, x_step_min, n_steps):
                c = _extract(freqs, spec, r_km, ref_f, ref_v, fmin, fmax, vmin, vmax,
                             fw, fh, xs, pt / 100.0, horizontal)
                if len(c) >= 4:
                    got = c
                    break
            if got is not None:
                break
        if got is None:
            break
        last = got
        nf_, nv_ = refcurve_from_picks(got[:, 0], got[:, 1], fmin, fmax, 0.05, vmin, vmax)
        if len(nf_) >= 4:
            ref_v = blend_ref(nf_, nv_, ref_f, ref_v, 0.35)
            ref_f = nf_
    return last


def tier2_curve(freqs, spec_sym, r, ref_f, ref_v, fmin, fmax, vmin, vmax,
                fcols, x_step_min=0.05, n_steps=6, max_iter=4, repick=False,
                horizontal=False):
    '''the fallback in metres in and out: returns the curve on the grid
    columns (zero outside the picked span), its quality, and the
    branches nearest_branch moved it under repick, or None; against the
    zeros of J0 - J2 when horizontal.'''
    km = 1e-3
    curve, seed = bootstrap(freqs, spec_sym, r * km, np.asarray(ref_f), np.asarray(ref_v) * km,
                            fmin, fmax, vmin * km, vmax * km, x_step_min, n_steps,
                            horizontal)
    if curve is None:
        return None
    rf, rv = seed
    nf_, nv_ = refcurve_from_picks(curve[:, 0], curve[:, 1], fmin, fmax, 0.05, vmin * km, vmax * km)
    if len(nf_) >= 4:
        rv = blend_ref(nf_, nv_, rf, rv, 0.5)
        rf = nf_
    curve = refine(freqs, spec_sym, r * km, curve, rf, rv, fmin, fmax, vmin * km, vmax * km,
                   max_iter, x_step_min, n_steps, horizontal)
    if len(curve) < 4:
        return None
    moved = 0
    if repick:
        curve, moved = nearest_branch(curve, np.asarray(ref_f), np.asarray(ref_v) * km, r * km)
    out  = np.zeros(len(fcols))
    qual = np.zeros(len(fcols))
    span = (fcols >= curve[0, 0]) & (fcols <= curve[-1, 0])
    out[span] = np.interp(fcols[span], curve[:, 0], curve[:, 1]) / km
    ## the kernel-density amplitude of the pick, two-station D6. it is
    ## not a coherence and is not comparable with tier 1's image value;
    ## the tier marker is what tells them apart.
    if curve.shape[1] > 2:
        qual[span] = np.interp(fcols[span], curve[:, 0], curve[:, 2])
    return out, qual, moved


## ---- the tool ---------------------------------------------------------

def run(vol, *, recs=None, ref=None, fmin=None, fmax=None, vmin=None, vmax=None, df=None,
        dmin=0.0, minlam=0.0, minlam2=None, dmax=None, vfmin=None, vfmax=None, pad=None,
        nv=300, sigma=500.0, sigmin=50.0, jump=0.65, amin=0.25, mute=0.2, kernel='j0',
        tier='auto', xstep=0.05, nstep=6, maxiter=4, minpicks=4, block=None, qfloor=None,
        repick=False):
    '''
    Two-station phase-velocity curves from a correlation volume, with
    the quality of each pick, the tier of each pair, the pair geometry
    and the zero crossings beside them.

    Args:
        vol      (str or Store): the time-domain correlation volume: lag on axis 1 [s], receivers on axis 2, masters on axis 3, blocks after
        recs     (str or Store): the station coordinates: n1 = 2 (x, y [m]), n2 = receivers
        ref      (str or Store): the reference curve: n1 = 2 (frequency [Hz], velocity [m/s]), n2 = points; or one axis whose unit is Hz, a velocity [m/s] per frequency bin, a bin of zero left out; a point or bin that is not finite left out
        fmin     (float):        the lowest frequency picked [Hz]
        fmax     (float):        the highest frequency picked [Hz]
        vmin     (float):        the lowest phase velocity searched [m/s]
        vmax     (float):        the highest phase velocity searched [m/s]
        df       (float):        the output frequency step [Hz]; the transform's bin when None
        dmin     (float):        the shortest pair distance kept [m]
        minlam   (float):        the shortest pair distance kept at each frequency, in wavelengths of the reference curve; 0 is off
        minlam2  (float):        the same gate for the tier 2 fallback; minlam when None
        dmax     (float):        the longest pair distance kept [m]; unbounded when None
        vfmin    (float):        the velocity filter's lowest velocity for the zero-crossing trace [m/s]; vmin when None
        vfmax    (float):        the velocity filter's highest velocity, and the zero-lag mute's [m/s]; vmax when None
        pad      (int):          the transform length; n1 when None
        nv       (int):          velocity samples of the per-pair image
        sigma    (float):        the proximity width's cap [m/s]
        sigmin   (float):        the proximity width's floor [m/s]
        jump     (float):        a pick further than this many widths from the last is skipped
        amin     (float):        a column's local maxima below this fraction of its maximum are ignored
        mute     (float):        the zero-lag mute's cosine roll-on, as a fraction of the mute length
        kernel   (str):          the block's diffuse-field form: j0 (ZZ) or dj1 (RR, TT)
        tier     (str):          auto, 1 or 2
        xstep    (float):        tier 2: the smallest x-step of the schedule, in zero-crossing spacings
        nstep    (int):          tier 2: steps in the geometric x-step schedule
        maxiter  (int):          tier 2: refinement passes with the reference blended toward the picks
        minpicks (int):          a pair with fewer picks is dropped
        block    (str):          the block picked, by name from xcorr_blocks= or by index; ZZ, the only block, or 0 when None
        qfloor   (float):        drop a tier 1 pair whose mean quality is under this; off when None
        repick   (bool or str):  re-pick a column off the reference's branch on it, and move a fallback curve to the branch nearest it; a string as the command line spells it, y, 1 or true for on, n, 0 or false for off

    Returns:
        (dict): name to MemoryStore, float32 each, in this order: out, the curves (frequency on axis 1 [Hz], pairs on axis 2, zero where unpicked); qout, the quality of every pick on the curves' axes; tierout, the tier of each pair's curve; pairout, the pair geometry (n1 = 6); zcout, the zero crossings and branches (n1 = 4)

    Raises:
        ToolError: the refusal the command line prints
    '''
    log  = cliargs.notes(PROG)
    call = dict(recs=None if recs is None else cliargs.name_of(recs),
                ref=None if ref is None else cliargs.name_of(ref), fmin=fmin, fmax=fmax,
                vmin=vmin, vmax=vmax, df=df, dmin=dmin, minlam=minlam, minlam2=minlam2,
                dmax=dmax, vfmin=vfmin, vfmax=vfmax, pad=pad, nv=nv, sigma=sigma,
                sigmin=sigmin, jump=jump, amin=amin, mute=mute, kernel=kernel, tier=tier,
                xstep=xstep, nstep=nstep, maxiter=maxiter, minpicks=minpicks, block=block,
                qfloor=qfloor, repick=repick)
    for name, val in (('recs', recs), ('ref', ref), ('fmin', fmin), ('fmax', fmax),
                      ('vmin', vmin), ('vmax', vmax)):
        if val is None:
            fail(f'{name}= must be given')
    fmin, fmax, vmin, vmax = float(fmin), float(fmax), float(vmin), float(vmax)
    if not fmin > 0:
        fail(f'fmin={fmin:g} must be positive; a cycle at zero frequency '
             f'has no length')
    if not (fmin < fmax) or not (0 < vmin < vmax):
        fail('need 0 < fmin < fmax and 0 < vmin < vmax')
    vfmin = vmin if vfmin is None else float(vfmin)
    vfmax = vmax if vfmax is None else float(vfmax)
    dmin  = float(dmin)
    dmax  = np.inf if dmax is None else float(dmax)
    ## the distance in wavelengths of the reference curve, per
    ## frequency (two-station D7); tier 2 has its own, since the
    ## bessel picture holds below a wavelength and the ridge's
    ## far-field phase does not
    minlam  = float(minlam)
    minlam2 = minlam if minlam2 is None else float(minlam2)
    if minlam < 0 or minlam2 < 0:
        fail('need minlam >= 0 and minlam2 >= 0')
    nv       = int(nv)
    sigma    = float(sigma)
    sigmin   = float(sigmin)
    jump     = float(jump)
    amin     = float(amin)
    mute     = float(mute)
    minpicks = int(minpicks)
    tier     = str(tier)
    if tier not in ('auto', '1', '2'):
        fail(f'tier={tier} is not auto, 1, or 2')
    ## the block's kernel (ADR 0072): J0 for ZZ; J0 - J2 for RR and TT,
    ## whose far-field phase is J0's, so tier 1 reads them unchanged
    ## and tier 2 against the zeros of J0 - J2. ZR and RZ (J1) wait:
    ## the sign of J1 follows the Rayleigh wave's ellipticity, which
    ## turns prograde over a soft layer, and both tiers need it
    if kernel == 'j1':
        fail('kernel=j1 (ZR, RZ) is not read yet: the sign of J1 follows the Rayleigh '
             "wave's ellipticity, and both tiers need it (ADR 0072)")
    if kernel not in ('j0', 'dj1'):
        fail(f'kernel={kernel} is not j0 (ZZ) or dj1 (RR, TT)')
    horizontal = kernel == 'dj1'
    xstep   = float(xstep)
    nstep   = int(nstep)
    maxiter = int(maxiter)
    if xstep <= 0 or nstep < 1 or maxiter < 1:
        fail('need positive xstep, nstep and maxiter at least 1')
    if nv < 3 or minpicks < 2 or sigma <= 0 or sigmin <= 0 or jump <= 0:
        fail('need nv >= 3, minpicks >= 2, and positive sigma, sigmin, jump')
    ## the floor on a tier 1 pair's mean quality (two-station D6,
    ## ruled 2026-09-26: the user's to set, off unless given)
    qfloor = None if qfloor is None else float(qfloor)
    ## rulings 33 and 34 of the 2026-09-26 triage: a pick off the
    ## reference's branch re-picked on it, not dropped; the user's to
    ## ask for, since it trusts the reference to half a cycle
    repick         = as_flag('repick', repick)
    call['repick'] = repick
    if qfloor is not None and not (-1.0 <= qfloor <= 1.0):
        fail('need -1 <= qfloor <= 1, the range of the tier 1 quality')

    src = store.as_store(vol)
    ax  = src.axes
    if len(ax) < 3:
        fail('the volume needs lag, receiver, and master axes')
    n1, n2, n3 = ax[0].n, ax[1].n, ax[2].n
    nblk = int(np.prod([a.n for a in ax[3:]])) if len(ax) > 3 else 1
    if n3 != n2:
        fail(f'v1 needs every station as a master: n3={n3} but n2={n2}')
    dt = ax[0].d
    if dt <= 0 or ax[0].o >= 0:
        fail('axis 1 must be lag with o1 < 0 and d1 > 0, as xcorr domain=time writes')
    i0 = int(round(-ax[0].o / dt))
    if not (0 <= i0 < n1):
        fail('the zero lag lies outside axis 1')
    tlast = (min(i0 + 1, n1 - i0) - 1) * dt  # [s] the last lag the fold holds
    ib, name = cp.block_of(src, block, nblk, fail)
    ## a rotated block the header names has one kernel, whether
    ## block= gives its name or its index (ADR 0072, amended for
    ## issue #368); xcorr's single-component 'self', an unrotated
    ## block, or a volume with no list is the user's to match. the only
    ## block of a volume, read with no block=, meets its name the same
    ## way (issue #270), so kernel=dj1 asks for block= only beside ZZ
    if name is not None:
        if horizontal and block is None and name == 'ZZ':
            fail('kernel=dj1 reads RR or TT: name the block with block=')
        lbl  = name if block is None or str(block) == name else f'{block} ({name})'
        want = {'ZZ': 'j0', 'RR': 'dj1', 'TT': 'dj1'}.get(name)
        if name in ('ZR', 'RZ'):
            fail(f'block {lbl} reads with J1, which is not read yet: its sign '
                 "follows the Rayleigh wave's ellipticity (ADR 0072)")
        if name in ('RT', 'TR', 'ZT', 'TZ'):
            fail(f'block {lbl} vanishes in a diffuse field; no kernel reads it')
        if want is not None and want != kernel:
            fail(f'block {lbl} reads with kernel={want}, not kernel={kernel}')
    if horizontal and minlam < 1.5:
        log.info('kernel=dj1: the other wave type adds J0 + J2, which falls '
                 'as (kr)^-3/2, a tenth of the signal at 1.5 wavelengths; '
                 'minlam=1.5 keeps the pairs nearer than that from tier 1')
    data = np.asarray(src.array).reshape(nblk, n3, n2, n1)[ib]
    ## a block of one T index turns sign with T: RT, TR, ZT and TZ are
    ## refused above, and TP and PT read under xcorr_transverse=
    ## (surface-wave D6, issue #69)
    if cp.transverse_sign(src, name, log) < 0:
        data = -data

    xy = cp.as_pairs(store.as_store(recs), 'recs', cliargs.name_of(recs), fail)
    if xy.shape[0] != n2:
        fail(f'recs= holds {xy.shape[0]} stations for {n2} receivers')
    ## ref= is pairs, or one axis in Hz, the curve gbpickpanel writes,
    ## read as the pairs of its bins (issue #358), as ftan and eikonal
    ## read it. one axis with another unit or none cannot be told from
    ## pairs written in a row, which as_pairs takes for recs=, and is
    ## refused with what to add: a rising curve read two by two gave
    ## (velocity, velocity) points without a word (issue #271).
    reff  = store.as_store(ref)
    rname = cliargs.name_of(ref)
    shp   = list(reff.rsf_shape)
    while len(shp) > 1 and shp[-1] == 1:
        shp.pop()
    if len(shp) < 2:
        unit = reff.axes[0].unit
        if unit != 'Hz':
            has = f'unit1={unit}' if unit else 'no unit1'
            fail(f'{REF_LAYOUT}; ref={rname} has one axis of {shp[0]} values and {has}, so '
                 f'give it unit1=Hz with put if o1 and d1 place its bins in Hz')
        if shp[0] < 2:
            fail(REF_LAYOUT)
        rc = curve_pairs(reff.array, reff.axes[0].o, reff.axes[0].d)
        if len(rc) < 2:
            fail(f'ref={rname} holds {len(rc)} of its {shp[0]} frequency bins on the curve, '
                 f'the rest zero, where a reference needs two')
        if len(rc) < shp[0]:
            log.info(f'ref={rname}: {shp[0] - len(rc)} of its {shp[0]} frequency bins are '
                     f'zero, outside the curve, and left out')
    elif shp[0] != 2:
        fail(f'{REF_LAYOUT}; ref={rname} has n1={shp[0]}')
    else:
        rc = cp.as_pairs(reff, 'ref', rname, fail)
    ## a point whose frequency or velocity is not finite is left out and
    ## counted, as a bin of zero is: a nan passed ref_v <= 0, and the
    ## run ended with no curve, or at exit 0 with picks on another
    ## branch where the reference was lost. what is left is held as
    ## before, in the sentence ftan and eikonal say
    fin = np.isfinite(rc).all(axis=1)
    if not fin.all():
        what = 'frequency bins' if len(shp) < 2 else 'points'
        nall = shp[0]           if len(shp) < 2 else len(rc)
        log.info(f'ref={rname}: {int((~fin).sum())} of its {nall} {what} are not finite '
                 f'and left out')
        rc = rc[fin]
    ref_f, ref_v = rc[:, 0].astype('=f8'), rc[:, 1].astype('=f8')
    if len(ref_f) < 2 or not (np.all(np.diff(ref_f) > 0) and np.all(ref_v > 0)):
        fail('ref= needs increasing frequencies and positive velocities')

    pad = n1 if pad is None else int(pad)
    if pad < n1:
        fail(f'pad={pad} is shorter than n1={n1}')
    freqs = np.fft.rfftfreq(pad, dt)
    dfbin = freqs[1]
    df    = dfbin if df is None else float(df)
    fgrid = np.arange(fmin, fmax + 0.5 * df, df)
    kcols = np.searchsorted(freqs, fgrid - 1e-9 * dfbin)
    kcols = kcols[kcols < len(freqs)]
    fcols = freqs[kcols]
    if len(kcols) < minpicks:
        fail('too few frequency bins between fmin= and fmax=; pad= or widen the band')
    vgrid = np.linspace(vmin, vmax, nv)
    lam   = np.interp(fcols, ref_f, ref_v) / np.maximum(fcols, 1e-12)   # [m]

    curves, geom, zcs, dropped, tiers = [], [], [], 0, []
    quals  = []
    nfloor = 0
    for m in range(n2):
        for rr in range(m + 1, n2):
            r = float(np.hypot(*(xy[rr] - xy[m])))
            if r <= 0:
                dropped += 1
                log.info(f'pair {m} {rr} dropped: both stations are at '
                         f'({rsf._fmt(float(xy[m][0]))}, {rsf._fmt(float(xy[m][1]))}), '
                         'a distance of zero')
                continue
            if r < dmin or r > dmax:
                continue
            ## a column whose group arrival r d(f/c_ref)/df lies past
            ## the fold's last lag holds no arrival to pick: unpicked
            ## in both tiers, counted, and said (ruling 18 of the
            ## 2026-09-26 triage)
            late  = group_delay(fcols, ref_f, ref_v, r) > tlast
            nlate = int(late.sum())
            far1  = (r >= minlam * lam) & (fcols > 0) & ~late
            far2  = (r >= minlam2 * lam) & (fcols > 0) & ~late
            run1  = tier != '2' and far1.sum() >= minpicks
            run2  = tier != '1' and far2.sum() >= minpicks
            if nlate:
                log.info(f'pair {m} {rr} at {rsf._fmt(r)} m: {nlate} '
                         f'column{"" if nlate == 1 else "s"} unpicked, the '
                         "reference's group arrival r d(f/c_ref)/df past the "
                         f'last lag, {rsf._fmt(tlast)} s')
            if not (run1 or run2):
                continue
            u = zero_lag_mute(data[m, rr], i0, dt, r, vfmax, mute)
            ## the branches folded, the causal and the time-reversed
            ## acausal averaged (Bensen and others 2007), zero lag at
            ## index 0, zero padded: the trace tier 1 transforms and
            ## the symmetric trace the crossings read
            nsym = min(i0 + 1, n1 - i0)
            us = np.zeros(pad)
            us[:nsym] = 0.5 * (u[i0:i0 + nsym] + u[i0::-1][:nsym])
            spec_c = np.fft.rfft(us)
            img = pair_image(spec_c, freqs, r, kcols, vgrid)
            img[:, late] = 0.0                     # a zero column is never picked
            if not run1:
                picked, vel, qual, ok, nref, nset = (np.zeros(len(fcols), bool),
                                                     np.zeros(len(fcols)),
                                                     np.zeros(len(fcols)), False, 0, 0)
            else:
                picked, vel, qual, ok, nref, nset = ridge_follow(
                    img, vgrid, fcols, ref_f, ref_v, r, sigma, sigmin, jump,
                    amin, minpicks, repick)
            if nref:
                log.info(f'pair {m} {rr} at {rsf._fmt(r)} m: {nref} '
                         f'column{"" if nref == 1 else "s"} refused, the next cycle '
                         'within one width of the prediction; sigmin= floors that '
                         'width, so lower it only for a reference that close')
            ## the symmetric trace's crossings
            usf = velocity_filter(us, dt, r, vfmin, vfmax)
            spec_sym = np.fft.rfft(usf)
            zc = zero_crossings(freqs, np.real(spec_sym), r,
                                fmin, fmax, vmin, vmax, horizontal)
            curve = near_cut(curve_on_grid(picked, vel), far1, minpicks) \
                if ok else None
            ## tier 1's quality, sect. 3 item 8, on the columns the
            ## curve keeps
            cq  = ridge_quality(spec_c, freqs, r, fcols, curve, ref_f, ref_v,
                                nsym * dt) if curve is not None else None
            how = 'tier 1'
            ## qfloor= drops a tier 1 pair whose mean quality is
            ## under it, and the fallback is not tried on it, since
            ## its flat sweeps can pick a curve out of noise
            if qfloor is not None and curve is not None:
                qm = float(cq[curve > 0].mean())
                if qm < qfloor:
                    dropped += 1
                    nfloor  += 1
                    log.info(f'pair {m} {rr} at {rsf._fmt(r)} m dropped, '
                             f'its mean tier 1 quality {qm:.2f} under '
                             f'qfloor={rsf._fmt(qfloor)}')
                    continue
            moved = 0
            if curve is None and run2:
                t2 = tier2_curve(freqs, spec_sym, r, ref_f, ref_v, fmin, fmax,
                                 vmin, vmax, fcols, xstep, nstep, maxiter,
                                 repick, horizontal)
                if t2 is not None:
                    curve, cq, moved = t2
                    curve = near_cut(curve, far2, minpicks)
                    if curve is not None:
                        cq = np.where(curve != 0.0, cq, 0.0)
                else:
                    curve = None
                how = 'tier 2'
            if curve is not None and cq is not None:
                cq = np.where(curve != 0.0, cq, 0.0)
            if curve is None:
                dropped += 1
                log.info(f'pair {m} {rr} at {r:.1f} m dropped, '
                         f'{int(picked.sum())} ridge picks, no fallback curve')
                continue
            if how == 'tier 1' and nset:
                log.info(f'pair {m} {rr} at {rsf._fmt(r)} m: {nset} '
                         f'column{"" if nset == 1 else "s"} re-picked on the '
                         "reference's branch, the candidate having been more than "
                         'half a cycle from it (repick=y)')
            if how == 'tier 2' and moved:
                log.info(f'pair {m} {rr} at {rsf._fmt(r)} m: the fallback '
                         'curve was more than a cycle from the reference and moved '
                         f'{abs(moved)} zero-crossing branch{"" if abs(moved) == 1 else "es"} '
                         f'{"slower" if moved > 0 else "faster"}, half a cycle each, '
                         'to the one nearest it (repick=y)')
            col = len(curves)
            curves.append(curve)
            quals.append(cq if cq is not None else np.zeros(len(fcols)))
            tiers.append(how)
            geom.append([m, rr, xy[m][0], xy[m][1], xy[rr][0], xy[rr][1]])
            if len(zc):
                zcs.append(np.column_stack([zc, np.full(len(zc), col)]))
    if not curves:
        fail(f'no pair yielded a curve ({dropped} dropped)')
    curves = np.array(curves, dtype='=f4')
    hist   = [cliargs.stamp_call(PROG, call, [vol])]
    axes   = [rsf.Axis(len(fcols), float(df), float(fcols[0]), 'Frequency', 'Hz'),
              rsf.Axis(len(curves), 1.0, 0.0, 'Pair', None)]
    ## two-station D6: the quality of every pick, on the curves' own
    ## axes, zero where there is no pick. tier 1 writes the image
    ## averaged around the pick, in [-1, 1] (sect. 3 item 8); tier 2
    ## the kernel-density amplitude of seislib's picker, which is not
    ## a coherence and is not comparable with it. read tierout=
    ## alongside before comparing pairs.
    qa = np.array(quals, dtype='=f4')
    tv = np.array([1.0 if t == 'tier 1' else 2.0 for t in tiers], dtype='=f4')
    gm = np.array(geom, dtype='=f4')
    zz = np.vstack(zcs).astype('=f4') if zcs else np.zeros((1, 4), '=f4')
    res = {'out':     store.MemoryStore(curves, axes, header={'pickdisp_kernel': kernel},
                                        history=hist),
           'qout':    store.MemoryStore(qa, axes, history=hist),
           'tierout': store.MemoryStore(tv, [rsf.Axis(len(tv), 1.0, 0.0, 'Pair', None)],
                                        history=hist),
           'pairout': store.MemoryStore(gm, [rsf.Axis(6, 1.0, 0.0, None, None),
                                             rsf.Axis(len(gm), 1.0, 0.0, 'Pair', None)],
                                        history=hist),
           'zcout':   store.MemoryStore(zz, [rsf.Axis(4, 1.0, 0.0, None, None),
                                             rsf.Axis(len(zz), 1.0, 0.0, 'Crossing', None)],
                                        history=hist)}
    n2t = sum(1 for t in tiers if t == 'tier 2')
    if nfloor:
        log.info(f'{nfloor} pair{"" if nfloor == 1 else "s"} under '
                 f'qfloor={rsf._fmt(qfloor)} dropped')
    log.info(f'{len(curves)} pairs picked ({n2t} by the fallback), {dropped} dropped')
    return res


def main(argv):
    try:
        opt, pos = parse_args(argv)
        ## the launcher's pack=y packs every output; anything else
        ## leaves the datapath rule to the writer
        pack = True if opt.get('pack', 'n').lower() in ('y', '1', 'true') else None
        files = [opt['input']] if opt.get('input') else []
        files += pos
        out = opt.get('out', opt.get('output'))
        if out is None and len(files) > 1:
            out = files.pop()
        if len(files) > 1:
            fail(f'one correlation volume; got {len(files)}')
        for name in ('recs', 'ref'):
            if name not in opt:
                fail(f'{name}= must be given')
        if out in (None, '-', ''):
            fail('the curves are written to a named file: out=curves.rsf or a '
                 'second positional; a pipe holds nothing seekable')
        kw = {name: opt[name] for name in ('recs', 'ref', 'kernel', 'tier', 'block')
              if name in opt}
        kw.update({name: geti(opt, name, None) if name in INTS else getf(opt, name)
                   for name in NUMS if name in opt})
        kw['repick'] = opt.get('repick', 'n').lower() in ('y', '1', 'true')
        with tempfile.TemporaryDirectory(prefix='gb-pickdisp-') as scratch:
            vol = _open_input(files[0] if files else None, scratch)
            with cliargs.notes_on_stderr(PROG):
                res = run(vol, **kw)
            line = stamp(opt, files)
            store.write(out, res['out'], history=line, pack=pack)
            for name in OUTPUTS:
                if opt.get(name):
                    store.write(opt[name], res[name], history=line, pack=pack)
        return 0
    except (ToolError, OSError, rsf.RsfError) as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

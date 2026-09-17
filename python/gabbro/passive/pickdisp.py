# the pickdisp tool: two-station phase-velocity curves from a correlation volume.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
#
# Copyright 2026 The gabbro authors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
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
#             (1957), Bull. Earthq. Res. Inst. 35:415-456.
'''
the pickdisp tool: docs/specs/two-station-v1.md, tier 1.

The C shim (tools/pickdisp) validates the call against the registry
and execs this module. Per station pair the causal half of the
correlation is transformed, the per-pair image
Re[S/|S| exp(+i 2 pi f r / c)] is built on a velocity grid, and its
ridge is followed against a reference curve; the symmetric trace's
zero crossings and their Bessel branches are written as a
diagnostic. numpy only.
'''
import os
import sys
import tempfile
from pathlib import Path

import numpy as np

from ..io import rsf

PROG = 'pickdisp'
SAVGOL7 = np.array([-2.0, 3.0, 6.0, 7.0, 6.0, 3.0, -2.0]) / 21.0


def fail(msg):
    raise rsf.RsfError(msg)


def parse_args(argv):
    opt, pos = {}, []
    k = 0
    while k < len(argv):
        tok = argv[k]
        if tok in ('-i', '--input'):
            k += 1
            opt['input'] = argv[k] if k < len(argv) else fail(f'{tok} needs a file')
        elif tok in ('-o', '--output'):
            k += 1
            opt['out'] = argv[k] if k < len(argv) else fail(f'{tok} needs a file')
        elif '=' in tok and tok[0].isalpha():
            name, _, val = tok.partition('=')
            opt[name] = val
        else:
            pos.append(tok)
        k += 1
    return opt, pos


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


def stamp(opt, inputs):
    '''the history line the C tools write: params with = turned to :.'''
    ver = os.environ.get('GB_TOOL_VERSION', '0.0.0')
    parts = [f'# {PROG} {ver}']
    for name, val in opt.items():
        if name in ('input', 'output', 'out'):
            continue
        parts.append(f'{name}:{val}'.replace('=', ':'))
    if inputs:
        parts.append('<')
        parts += [str(p) for p in inputs]
    return ' '.join(parts)


def _open_input(name, scratch):
    if name not in (None, '-'):
        return rsf.open(name)
    if sys.stdin.isatty():
        fail('no input: name an rsf file or pipe one in')
    spool = Path(scratch) / 'stdin.rsf'
    spool.write_bytes(sys.stdin.buffer.read())
    return rsf.open(spool)


## ---- the numerics, each a pure function the reference test repeats ---

def bessel_j0(x):
    '''J0 by its power series below 12 and the asymptotic form above.'''
    x = np.asarray(x, dtype='=f8')
    out = np.empty_like(x)
    small = np.abs(x) < 12.0
    xs = x[small]
    term = np.ones_like(xs)
    acc = np.ones_like(xs)
    q = -(xs * xs) / 4.0
    for k in range(1, 60):
        term = term * q / (k * k)
        acc = acc + term
    out[small] = acc
    xl = x[~small]
    ## hankel's asymptotic expansion, five terms each
    p = np.ones_like(xl)
    qq = np.zeros_like(xl)
    mu = 0.0
    a = 1.0
    for k in range(1, 6):
        a = a * (mu - (2 * k - 1) ** 2) / (k * 8.0)
        if k % 2 == 1:
            qq = qq + (-1) ** ((k - 1) // 2) * a / xl ** k
        else:
            p = p + (-1) ** (k // 2) * a / xl ** k
    out[~small] = np.sqrt(2.0 / (np.pi * xl)) * (
        p * np.cos(xl - np.pi / 4.0) - qq * np.sin(xl - np.pi / 4.0))
    return out


def bessel_j1(x):
    x = np.asarray(x, dtype='=f8')
    out = np.empty_like(x)
    small = np.abs(x) < 12.0
    xs = x[small]
    term = xs / 2.0
    acc = term.copy()
    q = -(xs * xs) / 4.0
    for k in range(1, 60):
        term = term * q / (k * (k + 1))
        acc = acc + term
    out[small] = acc
    xl = x[~small]
    p = np.ones_like(xl)
    qq = np.zeros_like(xl)
    mu = 4.0
    a = 1.0
    for k in range(1, 6):
        a = a * (mu - (2 * k - 1) ** 2) / (k * 8.0)
        if k % 2 == 1:
            qq = qq + (-1) ** ((k - 1) // 2) * a / xl ** k
        else:
            p = p + (-1) ** (k // 2) * a / xl ** k
    out[~small] = np.sqrt(2.0 / (np.pi * xl)) * (
        p * np.cos(xl - 3 * np.pi / 4.0) - qq * np.sin(xl - 3 * np.pi / 4.0))
    return out


def j0_zeros(n):
    '''the first n zeros of J0: McMahon's expansion, then two Newton
    steps (J0' = -J1), four of them.'''
    k = np.arange(1, n + 1, dtype='=f8')
    b = (k - 0.25) * np.pi
    z = b - 1.0 / (8 * b) + 124.0 / (3 * (8 * b) ** 3) \
        - 120928.0 / (15 * (8 * b) ** 5)
    for _ in range(4):
        z = z + bessel_j0(z) / bessel_j1(z)
    return z


def cycle_jump(f, v, r):
    '''the velocity difference of one cycle in r f / c at (f, v).'''
    return np.abs(v - 1.0 / (1.0 / (r * f) + 1.0 / v))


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
    '''Re[S/|S| exp(+i 2 pi f r / c)] on the grid columns kcols.'''
    S = spec_c[kcols]
    mag = np.abs(S)
    unit = np.where(mag > 0, S / np.where(mag > 0, mag, 1.0), 0.0)
    f = freqs[kcols]
    ph = np.exp(1j * 2 * np.pi * f[None, :] * r / vgrid[:, None])
    img = np.real(unit[None, :] * ph)
    return np.clip(img, -1.0, 1.0)                 # (nv, ncols)


def ridge_follow(img, vgrid, fcols, ref_f, ref_v, r, sigma, sigmin,
                 jump, amin, minpicks):
    '''sect. 3 item 5: returns (picked mask, velocities) on the columns.'''
    nv, nc = img.shape
    dv = vgrid[1] - vgrid[0]
    picked = np.zeros(nc, dtype=bool)
    vel = np.zeros(nc)
    last_v = last_f = None
    for ic in range(nc):
        col = img[:, ic]
        cmax = col.max()
        if cmax < 1e-6:
            continue
        f = fcols[ic]
        rf = np.interp(f, ref_f, ref_v)
        if last_v is None:
            vpred = rf
        else:
            vpred = last_v + (rf - np.interp(last_f, ref_f, ref_v))
        cj = cycle_jump(f, vpred, r)
        sg = min(max(0.5 * cj, sigmin), sigma)
        inner = np.arange(1, nv - 1)
        ismax = (col[inner] > col[inner - 1]) & (col[inner] >= col[inner + 1]) \
            & (col[inner] >= amin * cmax)
        cand = inner[ismax]
        if len(cand) == 0:
            continue
        dl, dc, dr = col[cand - 1], col[cand], col[cand + 1]
        den = dl - 2.0 * dc + dr
        sub = cand + np.where(den != 0, 0.5 * (dl - dr) / np.where(den != 0, den, 1.0), 0.0)
        vc = vgrid[0] + sub * dv
        score = dc * np.exp(-0.5 * ((vc - vpred) / sg) ** 2)
        b = int(np.argmax(score))
        best = vc[b]
        if best <= 0.0:
            continue
        if last_v is not None and abs(best - last_v) > jump * sg:
            continue
        picked[ic] = True
        vel[ic] = best
        last_v, last_f = best, f
    if picked.sum() < minpicks:
        return picked, vel, False
    idx = np.nonzero(picked)[0]
    v = vel[idx]
    if len(v) >= 7:
        sm = v.copy()
        for k in range(3, len(v) - 3):
            sm[k] = np.dot(SAVGOL7, v[k - 3:k + 4])
        v = sm
    vel[idx] = v
    return picked, vel, True


def curve_on_grid(picked, vel):
    '''linear between picked columns, zero outside the picked span.'''
    out = np.zeros(len(vel))
    idx = np.nonzero(picked)[0]
    if len(idx) == 0:
        return out
    span = np.arange(idx[0], idx[-1] + 1)
    out[span] = np.interp(span, idx, vel[idx])
    return out


def zero_crossings(freqs, re_spec, r, fmin, fmax, vmin, vmax):
    '''Kastle's enumeration as seislib does it; rows (f, c, branch).'''
    m = (freqs >= fmin) & (freqs <= fmax)
    f = freqs[m]
    y = re_spec[m]
    ic = np.nonzero(y[:-1] * y[1:] < 0)[0]
    if len(ic) == 0:
        return np.zeros((0, 3))
    fc = f[ic] - y[ic] * (f[ic + 1] - f[ic]) / (y[ic + 1] - y[ic])
    left = y[ic]
    nzeros = int(2 * np.pi * f[-1] * r / vmin / np.pi) + 2
    jz = j0_zeros(nzeros)
    odd_zeros = jz[1::2]           # the second, fourth, ...
    even_zeros = jz[0::2]          # the first, third, ...
    rows = []
    for kind, zeros in ((left < 0, odd_zeros), (left > 0, even_zeros)):
        sel = np.nonzero(kind)[0]
        for j, i in enumerate(sel):
            c = fc[i] * 2 * np.pi * r / zeros
            br = np.arange(len(zeros)) - j
            ok = (c > vmin) & (c < vmax)
            rows.append(np.column_stack([np.full(ok.sum(), fc[i]), c[ok], br[ok]]))
    rows = np.vstack(rows) if rows else np.zeros((0, 3))
    if len(rows):
        rows[:, 2] -= rows[:, 2].min()
        rows = rows[np.argsort(rows[:, 0], kind='stable')]
    return rows


## ---- the tool ---------------------------------------------------------

def main(argv):
    try:
        opt, pos = parse_args(argv)
        files = [opt['input']] if opt.get('input') else []
        files += pos
        out = opt.get('out')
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
        fmin = getf(opt, 'fmin')
        fmax = getf(opt, 'fmax')
        vmin = getf(opt, 'vmin')
        vmax = getf(opt, 'vmax')
        if not (0 <= fmin < fmax) or not (0 < vmin < vmax):
            fail('need 0 <= fmin < fmax and 0 < vmin < vmax')
        vfmin = getf(opt, 'vfmin', vmin)
        vfmax = getf(opt, 'vfmax', vmax)
        dmin = getf(opt, 'dmin', 0.0)
        dmax = getf(opt, 'dmax', np.inf)
        nv = geti(opt, 'nv', 300)
        sigma = getf(opt, 'sigma', 500.0)
        sigmin = getf(opt, 'sigmin', 50.0)
        jump = getf(opt, 'jump', 0.65)
        amin = getf(opt, 'amin', 0.25)
        mute = getf(opt, 'mute', 0.2)
        minpicks = geti(opt, 'minpicks', 4)
        if nv < 3 or minpicks < 2 or sigma <= 0 or sigmin <= 0 or jump <= 0:
            fail('need nv >= 3, minpicks >= 2, and positive sigma, sigmin, jump')

        with tempfile.TemporaryDirectory(prefix='gb-pickdisp-') as scratch:
            vol = _open_input(files[0] if files else None, scratch)
            ax = vol.axes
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
            names = vol.header.get('xcorr_blocks')
            names = [s.strip() for s in names.split(',')] if names else None
            blk = opt.get('block', 'ZZ' if names else '0')
            if names and blk in names:
                ib = names.index(blk)
            else:
                try:
                    ib = int(blk)
                except ValueError:
                    fail(f'block={blk} is not among {names}')
            if not (0 <= ib < nblk):
                fail(f'block index {ib} outside {nblk} blocks')
            data = np.asarray(vol.array).reshape(nblk, n3, n2, n1)[ib]

            recs = rsf.open(opt['recs'])
            xy = np.asarray(recs.array).reshape(-1, 2)
            if xy.shape[0] != n2:
                fail(f'recs= holds {xy.shape[0]} stations for {n2} receivers')
            refc = rsf.open(opt['ref'])
            rc = np.asarray(refc.array).reshape(-1, 2)
            ref_f, ref_v = rc[:, 0].astype('=f8'), rc[:, 1].astype('=f8')
            if len(ref_f) < 2 or np.any(np.diff(ref_f) <= 0):
                fail('ref= needs at least two points with increasing frequency')

            pad = geti(opt, 'pad', n1)
            if pad < n1:
                fail(f'pad={pad} is shorter than n1={n1}')
            freqs = np.fft.rfftfreq(pad, dt)
            dfbin = freqs[1]
            df = getf(opt, 'df', dfbin)
            fgrid = np.arange(fmin, fmax + 0.5 * df, df)
            kcols = np.searchsorted(freqs, fgrid - 1e-9 * dfbin)
            kcols = kcols[kcols < len(freqs)]
            fcols = freqs[kcols]
            if len(kcols) < minpicks:
                fail('too few frequency bins between fmin= and fmax=; pad= or widen the band')
            vgrid = np.linspace(vmin, vmax, nv)

            curves, geom, zcs, dropped = [], [], [], 0
            for m in range(n2):
                for rr in range(m + 1, n2):
                    r = float(np.hypot(*(xy[rr] - xy[m])))
                    if r < dmin or r > dmax or r <= 0:
                        continue
                    u = zero_lag_mute(data[m, rr], i0, dt, r, vfmax, mute)
                    ## the causal half, zero padded
                    uc = np.zeros(pad)
                    uc[:n1 - i0] = u[i0:]
                    spec_c = np.fft.rfft(uc)
                    img = pair_image(spec_c, freqs, r, kcols, vgrid)
                    picked, vel, ok = ridge_follow(img, vgrid, fcols, ref_f, ref_v, r,
                                                   sigma, sigmin, jump, amin, minpicks)
                    ## the symmetric trace and its crossings, zero lag at index 0
                    nsym = min(i0 + 1, n1 - i0)
                    us = np.zeros(pad)
                    us[:nsym] = 0.5 * (u[i0:i0 + nsym] + u[i0::-1][:nsym])
                    usf = velocity_filter(us, dt, r, vfmin, vfmax)
                    zc = zero_crossings(freqs, np.real(np.fft.rfft(usf)), r,
                                        fmin, fmax, vmin, vmax)
                    if not ok:
                        dropped += 1
                        print(f'{PROG}: pair {m} {rr} at {r:.1f} m dropped, '
                              f'{int(picked.sum())} picks', file=sys.stderr)
                        continue
                    col = len(curves)
                    curves.append(curve_on_grid(picked, vel))
                    geom.append([m, rr, xy[m][0], xy[m][1], xy[rr][0], xy[rr][1]])
                    if len(zc):
                        zcs.append(np.column_stack([zc, np.full(len(zc), col)]))
            if not curves:
                fail(f'no pair yielded a curve ({dropped} dropped)')
            curves = np.array(curves, dtype='=f4')
            line = stamp(opt, files)
            axes = [rsf.Axis(len(fcols), float(df), float(fcols[0]), 'Frequency', 'Hz'),
                    rsf.Axis(len(curves), 1.0, 0.0, 'Pair', None)]
            with rsf.create(out, axes, dtype='float32', history=line) as g:
                g.array[:] = curves
            if opt.get('pairout'):
                gm = np.array(geom, dtype='=f4')
                with rsf.create(opt['pairout'],
                                [rsf.Axis(6, 1.0, 0.0, None, None),
                                 rsf.Axis(len(gm), 1.0, 0.0, 'Pair', None)],
                                dtype='float32', history=line) as g:
                    g.array[:] = gm
            if opt.get('zcout'):
                zz = np.vstack(zcs).astype('=f4') if zcs else np.zeros((1, 4), '=f4')
                with rsf.create(opt['zcout'],
                                [rsf.Axis(4, 1.0, 0.0, None, None),
                                 rsf.Axis(len(zz), 1.0, 0.0, 'Crossing', None)],
                                dtype='float32', history=line) as g:
                    g.array[:] = zz
            print(f'{PROG}: {len(curves)} pairs picked, {dropped} dropped', file=sys.stderr)
        return 0
    except rsf.RsfError as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

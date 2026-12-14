# parity of ttfield, hypoloc and ddreloc against the maintainer's r3_reloc python they were ported from.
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
'''
parity_location: docs/specs/earthquake-location-v1.md sect. 6, L7.

The same inputs through the tools and through the source they were
ported from, the maintainer's REV3 r3_reloc tt_lib.py and loc_lib.py
with the selection rule of reloc_multistart.py, on a small cube with
topography and noisy picks with outliers:

- travel times: one level and two, three stations, every node of the
  stored fields compared after both are rounded to float32;
- absolute locations from five starts, the start kept, the
  convergence, and the systematic depth range (six until #84: the
  first, 2000 m deep, lay 650 m below this cube and is now refused);
- the double difference from those positions.

With --onesided the source's absolute step takes the vertical
derivative next to the ground surface as hypoloc has since #81 (D10),
and its double difference keeps the central one, as ddreloc does: the
start the script puts on the ground limit is then run alike on both
sides (issue #468).

Not part of ci: it needs the source tree, which is not in this
repository, and scikit-fmm, which the tools do not use.

    python3 tests/tools/parity_location.py --r3 <r3_reloc/code> --build build-make [--onesided]
'''
import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'python'))
from gabbro.io import rsf   # noqa: E402


def write(path, arr, axes):
    with rsf.create(path, axes, dtype='float32', pack=True) as f:
        f.array[:] = np.asarray(arr).astype('=f4')


def tool(build, *args):
    p = subprocess.run([str(Path(build) / 'gb')] + [str(a) for a in args], capture_output=True, text=True)
    if p.returncode != 0:
        raise SystemExit(f'parity_location: {args[0]} failed: {p.stderr}')
    return p.stderr.strip()


class OneSided:
    '''the source's model with hypoloc's vertical derivative next to the ground surface (D10)'''
    def __init__(self, model):
        self.model = model

    def __getattr__(self, name):
        return getattr(self.model, name)

    def time_grad(self, ista, iph, x, y, z, h=50.0):
        ## the backward difference from the point where the upper point of the central one is above the ground
        t, gx, gy, gz = self.model.time_grad(ista, iph, x, y, z, h)
        up = z + h > self.model.z_top(x, y)
        if up.any():
            tl, _, _, _ = self.model.time_grad(ista[up], iph[up], x[up], y[up], z[up] - h, h)
            gz[up] = (t[up] - tl) / h
        return t, gx, gy, gz


def model(seed=3, nz=48, ny=40, nx=44, d=25.0):
    '''a cube with a hill and a valley, a gradient and noise, air above'''
    rng = np.random.default_rng(seed)
    x = 255000.0 + d * np.arange(nx)
    y = 2140000.0 + d * np.arange(ny)
    z = 1000.0 - d * np.arange(nz)
    X, Y = np.meshgrid(x, y)
    top = 900.0 - 150 * np.exp(-((X - x.mean()) ** 2 + (Y - y.mean()) ** 2) / (2 * 250.0 ** 2)) + 60 * np.sin(X / 180.0)
    gnd = z[:, None, None] <= top[None]
    v = 1500.0 + 0.8 * (top[None] - z[:, None, None]) + 150 * rng.standard_normal((nz, ny, nx))
    v = np.where(gnd, v, np.nan).astype(np.float32).astype(np.float64)
    return dict(x=x, y=y, z=z, d=d), v, gnd


def cube_axes(ax):
    return [rsf.Axis(len(ax['z']), ax['d'], -ax['z'][0], 'Depth', 'm'),
            rsf.Axis(len(ax['x']), ax['d'], ax['x'][0], 'x', 'm'),
            rsf.Axis(len(ax['y']), ax['d'], ax['y'][0], 'y', 'm')]


def times(build, tt_lib, work):
    '''L7a: ttfield against tt_field and tt_field_2lev, every stored node'''
    ax, v, gnd = model()
    write(work / 'v.rsf', np.transpose(np.where(gnd, v, 0.0), (1, 2, 0)), cube_axes(ax))
    sta = []
    for a, b in ((8, 10), (20, 22), (31, 35)):
        k = int(np.argmax(gnd[:, a, b]))
        sta.append((ax['x'][b] + 7.0, ax['y'][a] - 4.0, ax['z'][k] + 3.0))
    sta = np.array(sta)
    write(work / 's.rsf', np.c_[sta[:, :2], -sta[:, 2]], [rsf.Axis(3), rsf.Axis(len(sta))])
    out = {}
    for lab, args in (('one level', ['r0=3']), ('two levels', ['fine=10', 'boxh=10', 'boxup=4', 'boxdown=12'])):
        msg = tool(build, 'ttfield', 'stations=' + str(work / 's.rsf'), *args, work / 'v.rsf', work / 't.rsf')
        got = np.asarray(rsf.open(work / 't.rsf').array)
        worst, nfall = 0.0, msg
        for s in range(len(sta)):
            if lab == 'two levels':
                t, _ = tt_lib.tt_field_2lev(tuple(sta[s]), v, gnd, ax, order=2, hf=10.0, half_w=100.0,
                                            up=40.0, down=120.0, r0_f=3.0, frac=0.8)
            else:
                src, dl, r0 = tt_lib.station_source(*sta[s], ax, gnd, v, 3.0)
                t = tt_lib.tt_field(src, v, gnd, ax, order=2, r0=r0, init='ray') + dl
            t = tt_lib.fill_air(t, gnd, v, ax).astype(np.float32)
            worst = max(worst, float(np.abs(np.transpose(got[s], (2, 0, 1)) - t).max()))
        out[lab] = dict(max_abs_s=worst, nodes=int(v.size * len(sta)), tool=nfall)
    return out


def locations(build, tt_lib, loc_lib, r3, work, onesided=False):
    '''L7b: hypoloc and ddreloc against loc_lib and the multistart rule'''
    rng = np.random.default_rng(11)
    nz, ny, nx, d = 40, 48, 48, 50.0
    x, y, z = d * np.arange(nx), d * np.arange(ny), 600.0 - d * np.arange(nz)
    X, Y = np.meshgrid(x, y)
    top = 450.0 + 60 * np.sin(X / 400.0) * np.cos(Y / 500.0)
    gnd = z[:, None, None] <= top[None]
    vp  = np.where(gnd, 2000.0 + 0.5 * (top[None] - z[:, None, None]) + 80 * rng.standard_normal((nz, ny, nx)), 0.0)
    ax  = [rsf.Axis(nz, d, -z[0], 'Depth', 'm'), rsf.Axis(nx, d, x[0], 'x', 'm'), rsf.Axis(ny, d, y[0], 'y', 'm')]
    write(work / 'lvp.rsf', np.transpose(vp, (1, 2, 0)), ax)
    write(work / 'lvs.rsf', np.transpose(vp / 1.78, (1, 2, 0)), ax)
    ns = 24
    sx, sy = rng.uniform(150, 2200, ns), rng.uniform(150, 2200, ns)
    sz = np.array([top[int(round(b / d)), int(round(a / d))] for a, b in zip(sx, sy)]) + 1.0
    write(work / 'lsta.rsf', np.stack([sx, sy, -sz], -1), [rsf.Axis(3), rsf.Axis(ns)])
    for ph, v in (('p', 'lvp'), ('s', 'lvs')):
        tool(build, 'ttfield', 'stations=' + str(work / 'lsta.rsf'), 'r0=4', work / f'{v}.rsf', work / f'ltt{ph}.rsf')

    def field(name):
        a = np.asarray(rsf.open(work / name).array)
        return tt_lib.Field(np.ascontiguousarray(np.transpose(a, (0, 3, 1, 2))), x, y, z)
    M = loc_lib.FieldModel('T', field('lttp.rsf'), field_s=field('ltts.rsf'), top=loc_lib.ground_top(gnd, x, y, z))
    ne = 40
    ex = np.c_[rng.normal(1150, 150, ne), rng.normal(1150, 150, ne), rng.uniform(-900, -300, ne)]
    rows = [(e, s, ph) for e in range(ne) for s in range(ns) for ph in (0, 1) if rng.random() < 0.85]
    iev, ista, iph = (np.array(c) for c in zip(*rows))
    t0, _, _, _ = M.time_grad(ista, iph, ex[iev, 0], ex[iev, 1], ex[iev, 2])
    unc = np.where(iph == 0, 0.02, 0.04)
    tt  = t0 + 0.03 * rng.standard_normal(ne)[iev] + unc * rng.standard_normal(len(iev))
    bad = rng.random(len(iev)) < 0.04
    tt[bad] += rng.uniform(0.2, 0.6, bad.sum())
    tt, unc = tt.astype(np.float32).astype(float), unc.astype(np.float32).astype(float)
    write(work / 'lpicks.rsf', np.stack([iev, ista, iph, tt, unc], -1), [rsf.Axis(5), rsf.Axis(len(iev))])
    cat = (ex + rng.normal(0, 200, ex.shape)).astype(np.float32).astype(float)
    write(work / 'lcat.rsf', np.c_[cat[:, :2], -cat[:, 2]], [rsf.Axis(3), rsf.Axis(ne)])
    pk = dict(iev=iev, ista=ista, iph=iph, tt=tt, unc=unc)

    ## the source: reloc_multistart's absolute step, its choice, and the double difference
    starts = [-1000.0, -500.0, 0.0, 500.0]
    Ma     = OneSided(M) if onesided else M
    P, R, C, U = [], [], [], []
    for zz in [np.full(ne, s) for s in starts] + [cat[:, 2]]:
        ab = loc_lib.locate_abs(Ma, pk, np.c_[cat[:, :2], zz], r3['loc'], n_ev=ne)
        P.append(ab['pos'])
        U.append(ab['tau'])
        C.append(ab['conv'])
        R.append(np.array([np.median(np.abs(ab['resid'][iev == k])) for k in range(ne)]))
    P, R, C, U = map(np.array, (P, R, C, U))
    ib = np.nanargmin(np.where(C, R, R + 1e3), axis=0)
    e  = np.arange(ne)
    pos, tau = P[ib, e], U[ib, e]
    near = (R <= R[ib, e][None, :] + 0.002) & (C | ~C[ib, e][None, :])
    zlo  = np.where(near, P[:, :, 2], np.inf).min(0)
    zhi  = np.where(near, P[:, :, 2], -np.inf).max(0)
    ddp  = dict(r3['dd'], n_iter=20)
    dc   = loc_lib.relocate_dd(M, pk, pos, tau, loc_lib.make_pairs(pos, pk, ne, ddp), ddp, r3['loc'])
    ps   = np.where(dc['active'][:, None], dc['pos'], pos)

    ## the tools
    common = ['ttp=' + str(work / 'lttp.rsf'), 'tts=' + str(work / 'ltts.rsf'), 'ground=' + str(work / 'lvp.rsf')]
    tool(build, 'hypoloc', *common, 'hypo=' + str(work / 'lcat.rsf'), 'zstarts=1000,500,0,-500',
         work / 'lpicks.rsf', work / 'labs.rsf')
    tool(build, 'ddreloc', *common, 'hypo=' + str(work / 'labs.rsf'), 'niter=20', work / 'lpicks.rsf', work / 'ldd.rsf')
    ha = np.asarray(rsf.open(work / 'labs.rsf').array, float).reshape(ne, 13)
    hd = np.asarray(rsf.open(work / 'ldd.rsf').array, float).reshape(ne, 6)
    return dict(events=ne, picks=int(len(iev)),
                source_dz='one-sided next to the surface (D10)' if onesided else 'central',
                abs_max_m=float(np.abs(np.c_[ha[:, :2], -ha[:, 2]] - pos).max()),
                abs_tau_max_s=float(np.abs(ha[:, 3] - tau).max()),
                same_start=int((ha[:, 10] == ib).sum()), same_conv=int((ha[:, 8] == C[ib, e]).sum()),
                zrange_max_m=float(max(np.abs(-ha[:, 11] - zhi).max(), np.abs(-ha[:, 12] - zlo).max())),
                dd_max_m=float(np.abs(np.c_[hd[:, :2], -hd[:, 2]] - ps).max()),
                same_active=int((hd[:, 4] == dc['active']).sum()))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--r3', required=True, help='the r3_reloc code directory (tt_lib.py, loc_lib.py, r3_reloc_par.json)')
    ap.add_argument('--build', default=os.environ.get('GB_BUILD', 'build-make'))
    ap.add_argument('--onesided', action='store_true',
                    help="the source's absolute step takes hypoloc's vertical derivative next to the surface (D10)")
    a = ap.parse_args()
    sys.path.insert(0, os.path.expanduser(a.r3))
    import loc_lib
    import tt_lib
    r3 = json.load(open(os.path.join(os.path.expanduser(a.r3), 'r3_reloc_par.json')))
    with tempfile.TemporaryDirectory() as tmp:
        res = dict(times=times(a.build, tt_lib, Path(tmp)),
                   locations=locations(a.build, tt_lib, loc_lib, r3, Path(tmp), a.onesided))
    print(json.dumps(res, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())

# the travel-time model, the absolute locations and the double difference shared by hypoloc and ddreloc.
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
# Algorithm:  after Girard (2026), Kilauea_ambient REV3 r3_reloc loc_lib.py
#             and tt_lib.py and the MTUQ script reloc_multistart.py, a
#             maintainer's program; Gauss-Newton location after Geiger
#             (1912), Bulletin of Saint Louis University 8:60-71; the
#             biweight after Beaton and Tukey (1974), Technometrics
#             16(2):147-185, doi:10.1080/00401706.1974.10489171; the
#             double difference after Waldhauser and Ellsworth (2000),
#             Bulletin of the Seismological Society of America
#             90(6):1353-1368, doi:10.1785/0120000006.
'''
the arithmetic of hypoloc and ddreloc: docs/specs/earthquake-location-v1.md
sect. 4 and 5.

Positions are held as (x, y, elevation) in metres inside this module,
elevation up, as the source library held them, so that its arithmetic
carries over operation for operation; the tools read and write depth,
positive down, the frame of the velocity cube, and negate at the edge.
Times are seconds. numpy only.
'''
import numpy as np

from ..io import rsf

MAD_K    = 1.4826
VOID_TOL = 1e-9         # [cell] a weight, or a distance to a line of nodes, below this is the rounding


def fail(msg):
    raise rsf.RsfError(msg)


## ---- the travel-time fields --------------------------------------------

class Field:
    '''
    Trilinear interpolation of stored fields on a regular grid: what
    ttfield writes, depth on axis 1, x on axis 2, y on axis 3, the
    station on axis 4, read as a memory map.
    '''

    def __init__(self, path, what):
        f = rsf.open(path)
        if f.ndim < 3 or f.ndim > 4:
            fail(f'{what}= must be a ttfield output: depth, x, y and station on axes 1 to 4')
        a1, a2, a3 = f.axes[:3]
        if not (a1.d > 0 and a2.d > 0 and a3.d > 0):
            fail(f'{what}= needs positive d1, d2 and d3')
        self.data = np.asarray(f.array).reshape(-1, a3.n, a2.n, a1.n)     # (sta, y, x, depth)
        self.x0, self.y0, self.z0 = a2.o, a3.o, -a1.o
        self.dx, self.dy, self.dz = a2.d, a3.d, a1.d
        self.nx, self.ny, self.nz = a2.n, a3.n, a1.n
        self.nsta = self.data.shape[0]
        self.axes = (a1, a2, a3)

    def index(self, x, y, z):
        fx = np.clip((x - self.x0) / self.dx, 0, self.nx - 1.000001)
        fy = np.clip((y - self.y0) / self.dy, 0, self.ny - 1.000001)
        fz = np.clip((self.z0 - z) / self.dz, 0, self.nz - 1.000001)
        ix = np.floor(fx).astype(int)
        iy = np.floor(fy).astype(int)
        iz = np.floor(fz).astype(int)
        return ix, iy, iz, fx - ix, fy - iy, fz - iz

    def box(self):
        '''the first and the last node of each axis [m], as (x, y, elevation)'''
        lo = np.array([self.x0, self.y0, self.z0 - (self.nz - 1) * self.dz])
        hi = np.array([self.x0 + (self.nx - 1) * self.dx, self.y0 + (self.ny - 1) * self.dy, self.z0])
        return lo, hi

    def time(self, ista, x, y, z):
        '''
        Times at points for the stations ista.

        Args:
            ista    (array): station index of each point
            x, y, z (array): positions [m], z elevation

        Returns:
            array: times [s]
        '''
        ix, iy, iz, ax, ay, az = self.index(x, y, z)
        D   = self.data
        out = 0.0
        for dz_, wz in ((0, 1 - az), (1, az)):
            for dy_, wy in ((0, 1 - ay), (1, ay)):
                for dx_, wx in ((0, 1 - ax), (1, ax)):
                    out = out + wz * wy * wx * D[ista, iy + dy_, ix + dx_, iz + dz_]
        return out

    def time_grad(self, ista, x, y, z, h, zt=None, sides=None):
        '''
        times and their gradient [s/m] by central differences of step h on
        the interpolant; given the ground top zt, the vertical one is the
        backward difference from the point where its upper point would be
        above zt, and a difference with a point off the grid is taken
        from the point itself and the point h from it on the grid; given
        sides (Model.sides), a horizontal difference one of whose points
        reads a column with no ground is taken from the point itself and
        the other point (issue #470)
        '''
        t  = self.time(ista, x, y, z)
        gx = (self.time(ista, x + h, y, z) - self.time(ista, x - h, y, z)) / (2 * h)
        gy = (self.time(ista, x, y + h, z) - self.time(ista, x, y - h, z)) / (2 * h)
        gz = (self.time(ista, x, y, z + h) - self.time(ista, x, y, z - h)) / (2 * h)
        if zt is not None:
            up = z + h > zt
            gz[up] = (t[up] - self.time(ista[up], x[up], y[up], z[up] - h)) / h
            lo, hi = self.box()
            q      = [x, y, z]
            for a, g in ((0, gx), (1, gy), (2, gz)):
                for s, e in ((-1.0, q[a] + h > hi[a]), (1.0, q[a] - h < lo[a])):
                    if a == 2:
                        e = e & ~up
                    if e.any():
                        d    = [c[e] for c in q]
                        d[a] = d[a] + s * h
                        g[e] = s * (self.time(ista[e], *d) - t[e]) / h
        if sides is not None:
            q = [x, y, z]
            for a, g, (fw, bw, _) in ((0, gx, sides[0]), (1, gy, sides[1])):
                for s, e in ((1.0, fw), (-1.0, bw)):
                    if e.any():
                        d    = [c[e] for c in q]
                        d[a] = d[a] + s * h
                        g[e] = s * (self.time(ista[e], *d) - t[e]) / h
        return t, gx, gy, gz


def ground_top(path, air):
    '''
    The ground surface of a velocity cube: the elevation of each
    column's shallowest node whose velocity is finite and above air,
    -inf for a column with none.

    Returns:
        tuple: (x0, y0, dx, dy, top (ny, nx) elevation [m])
    '''
    f = rsf.open(path)
    if f.ndim != 3:
        fail('ground= must be the velocity cube: depth, x and y on axes 1 to 3')
    a1, a2, a3 = f.axes
    v   = np.asarray(f.array, dtype='=f4')                # (y, x, depth)
    gnd = np.isfinite(v) & (v > air)
    k   = np.argmax(gnd, axis=2)
    z   = -(a1.o + a1.d * np.arange(a1.n))
    zt  = z[k].astype(float)
    zt[~gnd.any(axis=2)] = -np.inf
    return (a2.o, a3.o, a2.d, a3.d, zt)


class Model:
    '''
    Travel times of one velocity model: P from its field, S from its own
    field or vpvs times the P field. onesided, off until the caller sets
    it, takes the vertical derivative from points in the ground where the
    central difference would reach above the ground top, and any
    derivative from points on the grid where it would reach past a face
    (sect. 4 item 1). In both tools a column with no ground is a face:
    a horizontal difference one of whose points would read a node of
    one is one-sided (sides), a step is cut where its time would first
    read one (void_cut), and a position that reads one is put on the
    face (to_face), issue #470.
    '''

    def __init__(self, fp, fs=None, ratio=None, top=None, h=50.0):
        self.fp, self.fs, self.ratio, self.top, self.h = fp, fs, ratio, top, h
        self.onesided = False

    def time_grad(self, ista, iph, x, y, z):
        zt = self.z_top(x, y) if self.onesided else None
        sd = self.sides(x, y)
        ## an inf in a field gives nan here, which finite_times refuses in a line of its own: numpy's warning is not wanted
        with np.errstate(invalid='ignore'):
            t, gx, gy, gz = self.fp.time_grad(ista, x, y, z, self.h, zt, sd)
            s = iph == 1
            if self.fs is not None and s.any():
                zs = zt[s] if self.onesided else None
                ss = None if sd is None else [tuple(m[s] for m in k) for k in sd]
                ts, sx, sy, sz = self.fs.time_grad(ista[s], x[s], y[s], z[s], self.h, zs, ss)
                t[s], gx[s], gy[s], gz[s] = ts, sx, sy, sz
            elif self.ratio is not None and s.any():
                t[s] *= self.ratio
                gx[s] *= self.ratio
                gy[s] *= self.ratio
                gz[s] *= self.ratio
        return t, gx, gy, gz

    def z_top(self, x, y):
        '''ground-top elevation [m] at positions, the nearest column'''
        x0, y0, dx, dy, zt = self.top
        ix = np.clip(np.rint((x - x0) / dx).astype(int), 0, zt.shape[1] - 1)
        iy = np.clip(np.rint((y - y0) / dy).astype(int), 0, zt.shape[0] - 1)
        return zt[iy, ix]

    def beside(self, x, y):
        '''
        whether positions read a node of a column with no ground, which
        holds no travel time, where the rule of the faces cannot keep
        them from it (sect. 4 item 5, issue #470): the time at the
        position itself, or a difference along x or y neither of whose
        points h from it reads no such node (and is on the grid, where
        the faces of the grid take one-sided differences too)
        '''
        out = self.reads_void(x, y)
        sd  = self.sides(x, y)
        if sd is not None:
            out |= sd[0][2] | sd[1][2]
        return out

    def on_face(self, x, y):
        '''
        whether positions are on the face of a column with no ground, to
        the rounding of a float table (issue #470): the time at the
        position reads no node of one, and a point that rounding from it
        along x or y, at least twice VOID_TOL of a cell, does
        '''
        if self.void_nodes() is None:
            return np.zeros(len(x), bool)
        f  = self.fp
        ex = np.maximum(np.spacing(np.abs(x).astype('=f4')).astype(float), 2 * VOID_TOL * f.dx)
        ey = np.maximum(np.spacing(np.abs(y).astype('=f4')).astype(float), 2 * VOID_TOL * f.dy)
        near = (self.reads_void(x + ex, y) | self.reads_void(x - ex, y)
                | self.reads_void(x, y + ey) | self.reads_void(x, y - ey))
        return ~self.reads_void(x, y) & near

    def void_nodes(self):
        '''
        whether each node of the fields in x and y is over a column with
        no ground, the nearest column of ground=, (ny, nx) bool; None
        where none is
        '''
        if not hasattr(self, '_void'):
            f  = self.fp
            gx = np.tile(f.x0 + np.arange(f.nx) * f.dx, f.ny)
            gy = np.repeat(f.y0 + np.arange(f.ny) * f.dy, f.nx)
            vn = ~np.isfinite(self.z_top(gx, gy)).reshape(f.ny, f.nx)
            self._void = vn if vn.any() else None
            ## the count of such nodes in each box of nodes from the first, for the test of a step
            self._vsum = np.pad(vn.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
        return self._void

    def reads_void(self, x, y):
        '''
        whether the time at positions reads a node over a column with no
        ground: a corner of its cell that the interpolant weighs by more
        than the rounding (VOID_TOL)
        '''
        vn = self.void_nodes()
        if vn is None:
            return np.zeros(np.shape(x), bool)
        f = self.fp
        ix, iy, _, ax, ay, _ = f.index(x, y, np.full(np.shape(x), f.z0))
        x0, x1 = 1.0 - ax > VOID_TOL, ax > VOID_TOL
        y0, y1 = 1.0 - ay > VOID_TOL, ay > VOID_TOL
        return ((vn[iy, ix] & x0 & y0) | (vn[iy, ix + 1] & x1 & y0)
                | (vn[iy + 1, ix] & x0 & y1) | (vn[iy + 1, ix + 1] & x1 & y1))

    def sides(self, x, y):
        '''
        The horizontal differences that a column with no ground makes
        one-sided (issue #470), as a face of the grid does in hypoloc:
        along x and along y, where one point h= from the position reads
        a node of such a column and the other does not (nor is off the
        grid, where the faces of the grid take one-sided differences
        too, onesided), the difference is taken from the position and
        that other point.

        Returns:
            list: along x and along y, (forward, backward, neither), each (n,) bool, neither where a point
                  reads such a node and no one-sided difference fits; None where every column has ground
        '''
        if self.void_nodes() is None:
            return None
        lo, hi = self.fp.box()
        q, out = (x, y), []
        for a in (0, 1):
            pp, pm = [x, y], [x, y]
            pp[a]  = q[a] + self.h
            pm[a]  = q[a] - self.h
            vp, vm = self.reads_void(*pp), self.reads_void(*pm)
            up, um = ~vp, ~vm
            if self.onesided:
                up &= ~(pp[a] > hi[a])
                um &= ~(pm[a] < lo[a])
            fw, bw = vm & up, vp & um
            out.append((fw, bw, (vp | vm) & ~fw & ~bw))
        return out

    def void_cut(self, pos, dm):
        '''
        The share of each step that keeps its event clear of the columns
        with no ground (issues #469, #470), as edge_cut keeps it on the
        grid: the step shortened along its direction to where its time
        would first read a node of such a column, the face of the
        column. An event on that face loses the part of its step across
        it, in dm, and keeps the rest. An event not clear of them
        already, one that to_face found no face for, is kept off the
        columns themselves: its step is cut where it would first be over
        one (#85).

        Args:
            pos (array): (n_ev, 3) positions [m], on the grid
            dm  (array): (n_ev, 3 or 4) steps, the first three [m]; changed in place

        Returns:
            array: (n_ev,) the share of each step to take, 0 to 1
        '''
        fr = np.ones(len(pos))
        if self.void_nodes() is None:
            return fr
        k = np.flatnonzero(self._near(pos, dm) & (dm[:, :2] != 0).any(axis=1))
        if len(k) == 0:
            return fr
        p, clear = pos[k, :2], ~self.reads_void(pos[k, 0], pos[k, 1])
        t  = self._first(p, dm[k, :2], clear)
        on = t < 1e-6
        if on.any():
            j, d = k[on], dm[k[on], :2]
            ## the part of the step across the face is taken off, and the rest kept: an axis alone across it, or
            ## the shorter part where only the two together are
            bx = self._first(p[on], d * [1.0, 0.0], clear[on]) < 1e-6
            by = self._first(p[on], d * [0.0, 1.0], clear[on]) < 1e-6
            sx = np.abs(d[:, 0]) <= np.abs(d[:, 1])
            dm[j[bx | (~bx & ~by & sx)], 0] = 0.0
            dm[j[by | (~bx & ~by & ~sx)], 1] = 0.0
            tn = self._first(p[on], dm[j, :2], clear[on])
            ## a step still across a face at once keeps no horizontal part
            st = tn < 1e-6
            dm[j[st], :2] = 0.0
            tn[st] = 1.0
            t[on] = tn
        fr[k] = t
        return fr

    def _near(self, pos, dm):
        '''whether the box of nodes about each step, one node wider on each side, holds one over a column with no ground'''
        f    = self.fp
        o, s = np.array([f.x0, f.y0]), np.array([f.dx, f.dy])
        n    = np.array([f.nx, f.ny])
        u0   = (pos[:, :2] - o) / s
        u1   = u0 + dm[:, :2] / s
        a    = np.clip(np.floor(np.minimum(u0, u1)).astype(int) - 1, 0, n - 1)
        b    = np.clip(np.ceil(np.maximum(u0, u1)).astype(int) + 1, 0, n - 1)
        S    = self._vsum
        return (S[b[:, 1] + 1, b[:, 0] + 1] - S[a[:, 1], b[:, 0] + 1] - S[b[:, 1] + 1, a[:, 0]] + S[a[:, 1], a[:, 0]]) > 0

    def _first(self, p, d, clear):
        '''
        the share of each step d from p, (n, 2) [m], before its first
        part whose time reads a node of a column with no ground (an
        event clear) or that is over such a column (not clear); 1 where
        none is. The step is split where it crosses a line of nodes or
        of half nodes, so that each part reads one set of nodes and lies
        over one column; a line within the rounding of the start is the
        start's own
        '''
        f    = self.fp
        o, s = np.array([f.x0, f.y0]), np.array([f.dx, f.dy])
        u, v = (p - o) / s, d / s
        ts   = [np.zeros((len(p), 1))]
        for a in (0, 1):
            w, e, du = 2 * u[:, a], 2 * (u[:, a] + v[:, a]), v[:, a]
            lo = np.where(du > 0, np.floor(w + VOID_TOL) + 1, np.floor(e) + 1)
            hi = np.where(du > 0, np.ceil(e) - 1, np.ceil(w - VOID_TOL) - 1)
            nl = np.where(du != 0, np.maximum(hi - lo + 1, 0), 0).astype(int)
            m  = int(nl.max()) if len(nl) else 0
            if m == 0:
                continue
            L  = np.where(du[:, None] > 0, lo[:, None] + np.arange(m), hi[:, None] - np.arange(m))
            ok = np.arange(m) < nl[:, None]
            ts.append(np.where(ok, (L / 2 - u[:, a, None]) / np.where(du[:, None] != 0, du[:, None], 1.0), 1.0))
        T   = np.concatenate([np.sort(np.concatenate(ts, axis=1), axis=1), np.ones((len(p), 1))], axis=1)
        mid = 0.5 * (T[:, :-1] + T[:, 1:])
        px  = p[:, 0, None] + mid * d[:, 0, None]
        py  = p[:, 1, None] + mid * d[:, 1, None]
        bad = np.where(clear[:, None], self.reads_void(px, py), ~np.isfinite(self.z_top(px, py)))
        bad &= T[:, 1:] > T[:, :-1]
        first = np.argmax(bad, axis=1)
        return np.where(bad.any(axis=1), T[np.arange(len(p)), first], 1.0)

    def to_face(self, pos, sel=None):
        '''
        Put positions whose time reads a node of a column with no ground
        on the face of such columns (issue #470), as a position past a
        face of the grid is put on it: the nearest point, in x and y, of
        a cell of the fields within two cells whose four corners hold
        ground. A position with no such cell near stays where it is.

        Args:
            pos (array): (n_ev, 3) positions [m], on the grid; changed in place
            sel (array): optional (n_ev,) bool, the positions to look at

        Returns:
            array: (n_ev,) bool, the positions moved
        '''
        mv = np.zeros(len(pos), bool)
        vn = self.void_nodes()
        if vn is None:
            return mv
        k = self.reads_void(pos[:, 0], pos[:, 1])
        k = np.flatnonzero(k if sel is None else k & sel)
        if len(k) == 0:
            return mv
        f    = self.fp
        o, s = np.array([f.x0, f.y0]), np.array([f.dx, f.dy])
        cmax = np.array([f.nx - 2, f.ny - 2])
        good = ~(vn[:-1, :-1] | vn[:-1, 1:] | vn[1:, :-1] | vn[1:, 1:])
        u    = (pos[k, :2] - o) / s
        c0   = np.clip(np.floor(u).astype(int), 0, cmax)
        best = np.full(len(k), np.inf)
        bu   = u.copy()
        for cy in range(-2, 3):
            for cx in range(-2, 3):
                c  = c0 + [cx, cy]
                ok = (c >= 0).all(axis=1) & (c <= cmax).all(axis=1)
                c  = np.clip(c, 0, cmax)
                ok &= good[c[:, 1], c[:, 0]]
                w  = np.clip(u, c, c + 1)
                dd = (((w - u) * s) ** 2).sum(axis=1)
                b  = ok & (dd < best)
                best[b] = dd[b]
                bu[b]   = w[b]
        hit = np.isfinite(best)
        new = np.where(bu == u, pos[k, :2], o + bu * s)
        pos[k[hit], :2] = new[hit]
        mv[k[hit]] = True
        return mv


def open_model(opt, getf, air):
    '''
    the model of ttp=, tts= or vpvs=, and ground=, from the options; an
    air= that is not finite or that leaves no ground is refused, and an
    h= that is not finite or is more than half an axis of the fields
    '''
    if not np.isfinite(air):
        fail('air= must be finite')
    if 'ttp' not in opt:
        fail('ttp= must be given, the P travel-time fields of ttfield')
    if 'ground' not in opt:
        fail('ground= must be given, the velocity cube the fields were made from')
    if 'tts' in opt and 'vpvs' in opt:
        fail('tts= and vpvs= are two ways to the S times: give one')
    fp = Field(opt['ttp'], 'ttp')
    fs = Field(opt['tts'], 'tts') if 'tts' in opt else None
    if fs is not None and (fs.nsta != fp.nsta
                           or any((a.n, a.d, a.o) != (b.n, b.d, b.o) for a, b in zip(fs.axes, fp.axes))):
        fail('tts= must have the stations and the grid of ttp=')
    ratio = getf(opt, 'vpvs', 0.0) or None
    if ratio is not None and not np.isfinite(ratio):
        fail('vpvs= must be finite')
    if ratio is not None and not ratio > 0:
        fail('vpvs= must be positive')
    top = ground_top(opt['ground'], air)
    if not np.isfinite(top[4]).any():
        fail('every node of ground= is air: no velocity above air=')
    h   = getf(opt, 'h', 50.0)
    if not np.isfinite(h):
        fail('h= must be finite')
    if not h > 0:
        fail('h= must be positive')
    ## past half an axis there are positions with no point h away on the grid on either side
    lo, hi = fp.box()
    ext    = hi - lo
    k      = int(np.argmin(ext))
    if h > 0.5 * ext[k]:
        fail(f'h= is {h:g} m, more than half the {ext[k]:g} m of ttp= along {("x", "y", "depth")[k]}: '
             'no difference of that step fits there')
    return Model(fp, fs, ratio, top, h)


def read_picks(path, model):
    '''
    The picks table: float, n1 = 5 (event, station, phase 0 P or 1 S,
    travel time [s] after the event's origin, uncertainty [s]).

    Returns:
        dict: iev, ista, iph (int), tt, unc (float)
    '''
    f = rsf.open(path)
    if f.axes[0].n != 5:
        fail('the picks must be n1 = 5 (event, station, phase, time, uncertainty)')
    a = np.asarray(f.array, dtype='=f8').reshape(-1, 5)
    if not len(a):
        fail('the picks hold no rows, so there is no event to locate (pickphase none=empty '
             'writes them so for a record with no event)')
    if not np.isfinite(a).all():
        fail('the picks hold a value that is nan or inf')
    pk = dict(iev=a[:, 0].astype(np.int64), ista=a[:, 1].astype(np.int64),
              iph=a[:, 2].astype(np.int64), tt=a[:, 3], unc=a[:, 4])
    if (pk['iev'] < 0).any() or (pk['ista'] < 0).any():
        fail('the picks hold a negative event or station index')
    if pk['ista'].max() >= model.fp.nsta:
        fail(f'the picks name station {pk["ista"].max()}, beyond the {model.fp.nsta} of ttp=')
    if not np.isin(pk['iph'], (0, 1)).all():
        fail('a phase is 0 (P) or 1 (S)')
    if (pk['iph'] == 1).any() and model.fs is None and model.ratio is None:
        fail('the picks hold S: give tts= or vpvs=')
    if not (pk['unc'] > 0).all():
        fail('every uncertainty must be positive')
    return pk


def finite_times(model, picks, pos, t, gx, gy, gz):
    '''
    Refuse a time or a derivative that is nan or inf: ttfield writes
    none, so ttp= or tts= holds such a value where an event reads it.
    The line names the file, the event, the station and the place.

    Args:
        model     (Model): travel times
        picks     (dict):  iev, ista, iph
        pos       (array): (n_ev, 3) the positions the times were read at [m], z elevation
        t, gx, gy, gz (array): the times [s] and their derivatives [s/m] of every pick
    '''
    bad = ~(np.isfinite(t) & np.isfinite(gx) & np.isfinite(gy) & np.isfinite(gz))
    if bad.any():
        k    = int(np.argmax(bad))
        e    = int(picks['iev'][k])
        what = 'tts' if picks['iph'][k] == 1 and model.fs is not None else 'ttp'
        fail(f'{what}= holds a value that is nan or inf where event {e} reads it: station {int(picks["ista"][k])}, '
             f'about x = {pos[e, 0]:g} m, y = {pos[e, 1]:g} m, depth {-pos[e, 2]:g} m')


def finite_rows(row):
    '''
    refuse rows about to be written that hold a nan or an inf, naming the
    first such event: no location that is not finite reaches an output
    '''
    fin = np.isfinite(row).all(axis=1)
    if not fin.all():
        fail(f'event {int(np.argmin(fin))} has a location that is not finite, nan or inf: nothing is written')


def read_table(path, ncol, what):
    '''an event table, float, n1 >= ncol, one column per event'''
    f = rsf.open(path)
    n1 = f.axes[0].n
    if n1 < ncol:
        fail(f'{what} must be n1 >= {ncol}, one column per event')
    a = np.asarray(f.array, dtype='=f8').reshape(-1, n1)
    if not np.isfinite(a[:, :ncol]).all():
        fail(f'{what} holds a coordinate that is nan or inf')
    return a


## ---- robust helpers ----------------------------------------------------

def biweight(r, c):
    '''Tukey biweight weights of residuals r with cutoff c'''
    u = r / c
    return np.where(np.abs(u) < 1.0, (1.0 - u * u) ** 2, 0.0)


def group_mad(vals, grp, n_grp, mult=None):
    '''per-group median and normalized MAD (1.4826 times the median absolute deviation), each value taken mult times'''
    order  = np.argsort(grp, kind='stable')
    g      = grp[order]
    v      = vals[order]
    k      = None if mult is None else np.asarray(mult, int)[order]
    bounds = np.searchsorted(g, np.arange(n_grp + 1))
    out    = np.full(n_grp, np.nan)
    med    = np.full(n_grp, np.nan)
    for e in range(n_grp):
        s = v[bounds[e]:bounds[e + 1]]
        if k is not None:
            s = np.repeat(s, k[bounds[e]:bounds[e + 1]])
        if len(s) == 0:
            continue
        m = np.median(s)
        med[e] = m
        out[e] = MAD_K * np.median(np.abs(s - m))
    return med, out


def misfit(resid, iev, n_ev, mult=None):
    '''median absolute residual of each event's picks [s], each pick taken mult times'''
    out = np.full(n_ev, np.nan)
    for k in range(n_ev):
        if mult is None:
            r = resid[iev == k]
        else:
            s = (iev == k) & (mult > 0)
            r = np.repeat(resid[s], mult[s])
        if len(r):
            out[k] = np.median(np.abs(r))
    return out


def boot_mult(iev, n_ev, seed):
    '''
    The multiplicity of each pick in one bootstrap replicate, sect. 4
    item 9: every event's picks drawn with replacement, as many as it has,
    by numpy's default generator seeded with seed.

    Returns:
        array: (n_picks,) int, 0 for a pick not drawn
    '''
    rng    = np.random.default_rng(seed)
    order  = np.argsort(iev, kind='stable')
    bounds = np.searchsorted(iev[order], np.arange(n_ev + 1))
    mult   = np.zeros(len(iev), int)
    for e in range(n_ev):
        k = order[bounds[e]:bounds[e + 1]]
        if len(k) == 0:
            continue
        draw = rng.integers(0, len(k), len(k))
        np.add.at(mult, k[draw], 1)
    return mult


## ---- absolute locations, sect. 4 ----------------------------------------

def edge_cut(lo, hi, pos, dm):
    '''
    The share of each step that stays in the box lo to hi, the step
    shortened along its direction. An event already on a face loses the
    part of its step across that face, in dm, and keeps the rest.

    Args:
        lo, hi (array): (3,) the box [m]
        pos    (array): (n_ev, 3) positions [m], inside the box
        dm     (array): (n_ev, 3 or 4) steps, the first three [m]; changed in place

    Returns:
        array: (n_ev,) the share of each step to take, 0 to 1
    '''
    fr = np.ones(len(pos))
    for a in range(3):
        d    = dm[:, a]
        room = np.where(d > 0, hi[a] - pos[:, a], pos[:, a] - lo[a])
        out  = np.abs(d) > room
        fa   = np.where(out, np.clip(room / np.where(out, np.abs(d), 1.0), 0.0, 1.0), 1.0)
        on   = out & (fa < 1e-6)
        dm[on, a] = 0.0
        fa[on]    = 1.0
        fr = np.minimum(fr, fa)
    return fr


def ground_limit(model, x, y, below):
    '''
    The ground limit of the columns at positions: the ground top less
    below, or the last node of the fields where that would be under it.
    The fields hold no time past their last node, so the limit never
    moves an event off the grid.

    Args:
        model (Model): travel times, with the ground top
        x, y  (array): positions [m]
        below (float): the least depth below the ground top [m]

    Returns:
        array: elevations [m]; -inf over a column with no ground
    '''
    zl = model.z_top(x, y) - below
    return np.where(np.isfinite(zl), np.maximum(zl, model.fp.box()[0][2]), zl)


def below_fits(model, below):
    '''
    Refuse a below that puts the ground limit under the last node of
    the fields in every column: no event could be placed (D16). One
    that is too deep under some columns only is taken, and the limit
    there is the last node (ground_limit).

    Args:
        model (Model): travel times, with the ground top
        below (float): the least depth below the ground top [m]
    '''
    zt    = model.top[4]
    reach = float(zt[np.isfinite(zt)].max() - model.fp.box()[0][2])
    if below > reach:
        fail(f'below= is {below:g} m, deeper than the fields under every column: their last node is {reach:g} m '
             'under the ground at most')


def locate_abs(model, picks, x0, par, n_ev, mult=None):
    '''
    Absolute locations of all events at once: weighted Gauss-Newton on
    P and S times, the origin-time shift free, biweight reweighting
    from iteration rw_from, a step cap, step halving where the misfit
    grows, and the ground rule. No event leaves the grid of the fields
    or the columns that hold ground: the ground limit is never under
    the last node of the fields, and a below_m that would put it there
    in every column is refused. A column with no ground is a face
    (issue #470): a start whose time reads its nodes is put on it, a
    step is cut at it, and a difference that would read it is
    one-sided (Model.sides).

    Args:
        model (Model): travel times
        picks (dict):  iev, ista, iph, tt [s], unc [s]
        x0    (array): (n_ev, 3) start positions [m], z elevation, over ground
        par   (dict):  max_iter, step_tol_m, rw_from, biweight_c, below_m, max_step_m, mad_floor
        n_ev  (int):   number of events
        mult  (array): optional multiplicity of each pick (a bootstrap replicate), 0 drops it

    Returns:
        dict: pos (n_ev, 3), tau (n_ev,) [s], n_used, rms_s, n_iter, clamped, conv, void, resid, w
    '''
    below_fits(model, par['below_m'])
    iev, ista, iph, tt, unc = picks['iev'], picks['ista'], picks['iph'], picks['tt'], picks['unc']
    m       = np.ones(len(iev)) if mult is None else np.asarray(mult, float)
    use     = m > 0
    w0      = np.where(use, np.sqrt(m) / unc, 0.0)
    ## the reweighting reads each drawn copy's residual over its uncertainty
    wu      = np.where(use, 1.0 / unc, 0.0)
    pos     = np.array(x0, float).copy()
    tau     = np.zeros(n_ev)
    active  = np.ones(n_ev, bool)
    conv    = np.zeros(n_ev, bool)
    ## a start above the ground limit is put on it
    zt0 = ground_limit(model, pos[:, 0], pos[:, 1], par['below_m'])
    hi0 = pos[:, 2] > zt0
    pos[hi0, 2] = zt0[hi0]
    blo, bhi = model.fp.box()
    np.clip(pos, blo, bhi, out=pos)
    ## a start whose time reads a node of a column with no ground is put on the face of the column, and on the ground
    ## limit there if it is above it (issue #470)
    mv = model.to_face(pos)
    if mv.any():
        pos[mv, 2] = np.minimum(pos[mv, 2], ground_limit(model, pos[mv, 0], pos[mv, 1], par['below_m']))
    void = model.beside(pos[:, 0], pos[:, 1])
    rw   = np.ones(len(iev))
    n_it = np.zeros(n_ev, int)
    mad_floor = par['mad_floor']

    def wmisfit(p_, t_, w_):
        tq, _, _, _ = model.time_grad(ista, iph, p_[iev, 0], p_[iev, 1], p_[iev, 2])
        rq = tt - tq - t_[iev]
        return np.bincount(iev, w_ * rq * rq, n_ev)

    for it in range(1, par['max_iter'] + 1):
        t, gx, gy, gz = model.time_grad(ista, iph, pos[iev, 0], pos[iev, 1], pos[iev, 2])
        finite_times(model, picks, pos, t, gx, gy, gz)
        r = tt - t - tau[iev]
        if it >= par['rw_from']:
            med, mad = group_mad(wu * r, iev, n_ev, mult)
            mad = np.where(np.isfinite(mad), np.maximum(mad, mad_floor), np.inf)
            rw  = biweight(wu * r - np.nan_to_num(med[iev]), par['biweight_c'] * mad[iev])
        w = (w0 * rw) ** 2
        ## position columns in s/km so that all four columns have comparable scale
        J = np.stack([1e3 * gx, 1e3 * gy, 1e3 * gz, np.ones_like(gx)], -1)
        A = np.zeros((n_ev, 4, 4))
        b = np.zeros((n_ev, 4))
        np.add.at(A, iev, w[:, None, None] * J[:, :, None] * J[:, None, :])
        np.add.at(b, iev, (w * r)[:, None] * J)
        ## a negligible damping keeps singular systems finite
        A += 1e-12 * np.trace(A, axis1=1, axis2=2)[:, None, None] * np.eye(4)[None] + 1e-30 * np.eye(4)[None]
        dm = np.linalg.solve(A, b[..., None])[..., 0]
        dm[:, :3] *= 1e3
        step      = np.linalg.norm(dm[:, :3], axis=1)
        step_full = step.copy()
        cap = np.where(step > par['max_step_m'], par['max_step_m'] / np.maximum(step, 1e-12), 1.0)
        dm *= cap[:, None]
        dm[~active] = 0.0
        ## the step is shortened along its direction where it would leave the grid of the fields
        dm *= edge_cut(blo, bhi, pos, dm)[:, None]
        ## and where its time would read a node of a column with no ground, at the face of the column (issue #470)
        dm *= model.void_cut(pos, dm)[:, None]
        ## the step is shortened along its direction where it would cross the ground limit
        zl = ground_limit(model, pos[:, 0] + dm[:, 0], pos[:, 1] + dm[:, 1], par['below_m'])
        up = (pos[:, 2] + dm[:, 2] > zl) & (dm[:, 2] > 0)
        fr = np.where(up, np.clip((zl - pos[:, 2]) / np.where(dm[:, 2] > 0, dm[:, 2], 1.0), 0.0, 1.0), 1.0)
        ## an event already on the limit keeps its horizontal and time step, the vertical part removed
        on = up & (fr < 1e-6)
        dm[on, 2] = 0.0
        fr[on] = 1.0
        dm *= fr[:, None]
        ## halve the step (at most 5 times) where the weighted misfit would grow
        f0 = np.bincount(iev, w * r * r, n_ev)
        sc = np.ones(n_ev)
        for _ in range(5):
            f1 = wmisfit(pos + sc[:, None] * dm[:, :3], tau + sc * dm[:, 3], w)
            worse = active & (f1 > f0 * (1 + 1e-9)) & (sc > 0.04)
            if not worse.any():
                break
            sc[worse] *= 0.5
        dm *= sc[:, None]
        step = np.linalg.norm(dm[:, :3], axis=1)
        pos += dm[:, :3]
        tau += dm[:, 3]
        np.clip(pos, blo, bhi, out=pos)
        zt = ground_limit(model, pos[:, 0], pos[:, 1], par['below_m'])
        hi = pos[:, 2] > zt
        pos[hi, 2] = zt[hi]
        n_it[active] = it
        done = active & (step_full < par['step_tol_m']) & (it > par['rw_from'])
        conv   |= done
        active &= ~done
        if not active.any():
            break
    t, gx, gy, gz = model.time_grad(ista, iph, pos[iev, 0], pos[iev, 1], pos[iev, 2])
    finite_times(model, picks, pos, t, gx, gy, gz)
    r   = tt - t - tau[iev]
    wf  = (w0 * rw) ** 2
    num = np.bincount(iev, wf * r * r, n_ev)
    den = np.bincount(iev, wf, n_ev)
    n_used = np.bincount(iev, (wf > 0).astype(float), n_ev).astype(int)
    rms = np.sqrt(num / np.maximum(den, 1e-30))
    ## held at the ground: the solution is on the ground limit of its column
    clamped = pos[:, 2] >= ground_limit(model, pos[:, 0], pos[:, 1], par['below_m'])
    ## an event that starts or ends beside a column with no ground is not marked converged: nothing else of it changes
    void |= model.beside(pos[:, 0], pos[:, 1])
    conv &= ~void
    return dict(pos=pos, tau=tau, n_used=n_used, rms_s=rms, n_iter=n_it, clamped=clamped,
                conv=conv, void=void, resid=r, w=wf)


def locate_multi(model, picks, xy, starts, par, n_ev, tol, mult=None):
    '''
    Absolute locations from several starts, sect. 4 item 6: per event the
    converged start of lowest misfit (median absolute residual), the
    others after it; the elevations of the starts whose misfit lies
    within tol of the best bound a systematic depth error.

    Args:
        starts (list): (n_ev,) start elevations [m], one array per start
        mult  (array): optional multiplicity of each pick, as locate_abs

    Returns:
        dict: the chosen start's locate_abs fields, plus start (index),
              misfit_s, z_lo and z_hi (elevations [m])
    '''
    P, R, C, U, runs = [], [], [], [], []
    for z in starts:
        ab = locate_abs(model, picks, np.c_[xy, z], par, n_ev, mult)
        P.append(ab['pos'])
        U.append(ab['tau'])
        C.append(ab['conv'])
        R.append(misfit(ab['resid'], picks['iev'], n_ev, mult))
        runs.append(ab)
    P, R, C, U = np.array(P), np.array(R), np.array(C), np.array(U)
    key  = np.where(C, R, R + 1e3)
    ib   = np.nanargmin(key, axis=0)
    e    = np.arange(n_ev)
    near = (R <= R[ib, e][None, :] + tol) & (C | ~C[ib, e][None, :])
    out  = {k: np.array([runs[ib[i]][k][i] for i in range(n_ev)])
            for k in ('n_used', 'rms_s', 'n_iter', 'clamped', 'conv', 'void')}
    out['pos']      = P[ib, e]
    out['tau']      = U[ib, e]
    out['start']    = ib
    out['misfit_s'] = R[ib, e]
    out['z_lo']     = np.where(near, P[:, :, 2], np.inf).min(0)
    out['z_hi']     = np.where(near, P[:, :, 2], -np.inf).max(0)
    out['resid']    = _resid_of(runs, ib, picks['iev'])
    return out


def _resid_of(runs, ib, iev):
    '''each pick's residual at its event's chosen start'''
    r = np.empty(len(iev))
    for k, ab in enumerate(runs):
        sel = ib[iev] == k
        r[sel] = ab['resid'][sel]
    return r


## ---- the double difference, sect. 5 ------------------------------------

def grid_box(model):
    '''
    the first and the last node of each axis of the fields [m], as
    (x, y, elevation), and the rounding of a float table at them
    '''
    blo, bhi = model.fp.box()
    return blo, bhi, np.spacing(np.abs(np.r_[blo, bhi]).astype('=f4')).reshape(2, 3).max(0)


def left_out(model, pos):
    '''
    The events that take no part in the double difference, from where
    they are given (sect. 5 item 4): off the grid of the fields, an x
    or y before the first or past the last node or a depth below the
    last node, by more than the rounding of a float table; or on the
    grid over a column with no ground, where no depth is under the
    ground.

    Args:
        model (Model): travel times, with the ground top
        pos   (array): (n_ev, 3) positions as given [m], z elevation

    Returns:
        tuple: (off, void), each (n_ev,) bool
    '''
    blo, bhi, eps = grid_box(model)
    off  = (((pos[:, :2] < blo[:2] - eps[:2]) | (pos[:, :2] > bhi[:2] + eps[:2])).any(axis=1)
            | (pos[:, 2] < blo[2] - eps[2]))
    void = ~off & ~np.isfinite(model.z_top(pos[:, 0], pos[:, 1]))
    return off, void


def make_pairs(pos, picks, n_ev, par, out=None):
    '''
    Event pairs: each event with up to max_ngh nearest neighbours within
    max_sep that share at least min_lnk station-phase arrivals; every
    shared arrival a differential-time row. An event of out, one that
    takes no part (left_out), is no neighbour and takes none: it is in
    no pair, so it takes no neighbour's place and no row of it is made.

    Args:
        pos   (array): (n_ev, 3) the positions the pairs are found from [m]
        picks (dict):  iev, ista, iph
        n_ev  (int):   number of events
        par   (dict):  max_sep_km, max_ngh, min_lnk
        out   (array): optional (n_ev,) bool, the events that take no part

    Returns:
        dict: pi, pj (pair events), ka, kb (pick indices of each row), rp (row to pair), n_pairs, and n_out, the
              pairs not made because one of their events takes no part
    '''
    iev, ista, iph = picks['iev'], picks['ista'], picks['iph']
    key   = ista.astype(np.int64) * 2 + iph
    by_ev = [dict() for _ in range(n_ev)]
    for k in range(len(iev)):
        by_ev[iev[k]][int(key[k])] = k
    sep   = par['max_sep_km'] * 1e3
    D     = np.sqrt(((pos[:, None, :] - pos[None, :, :]) ** 2).sum(-1))
    gone  = np.zeros(n_ev, bool) if out is None else np.asarray(out, bool)
    pairs, lost = set(), set()
    for i in range(n_ev):
        order = np.argsort(D[i])
        n_ok  = 0
        for j in order:
            if j == i:
                continue
            if D[i, j] > sep or n_ok >= par['max_ngh']:
                break
            com = by_ev[i].keys() & by_ev[j].keys()
            if len(com) < par['min_lnk']:
                continue
            ## a pair with an event that takes no part is not made, and is no neighbour counted
            if gone[i] or gone[j]:
                lost.add((min(i, j), max(i, j)))
                continue
            pairs.add((min(i, j), max(i, j)))
            n_ok += 1
    pairs = sorted(pairs)
    pi, pj, ka, kb, rp = [], [], [], [], []
    for p, (i, j) in enumerate(pairs):
        com = sorted(by_ev[i].keys() & by_ev[j].keys())
        ka.extend(by_ev[i][c] for c in com)
        kb.extend(by_ev[j][c] for c in com)
        rp.extend([p] * len(com))
        pi.append(i)
        pj.append(j)
    return dict(pi=np.array(pi, int), pj=np.array(pj, int), ka=np.array(ka, int),
                kb=np.array(kb, int), rp=np.array(rp, int), n_pairs=len(pairs), n_out=len(lost))


def given_pairs(path, picks):
    '''
    The rows of the double difference as given: float, n1 = 2
    (pick a, pick b, indices into the picks table), one row each; a pair
    is the two events of its rows.

    Returns:
        dict: as make_pairs
    '''
    f = rsf.open(path)
    if f.axes[0].n != 2:
        fail('pairs= must be n1 = 2 (pick a, pick b)')
    a = np.asarray(f.array).reshape(-1, 2)
    if not np.isfinite(a).all() or (a != np.round(a)).any():
        fail('pairs= holds a pick index that is not a whole number')
    ka, kb = a[:, 0].astype(np.int64), a[:, 1].astype(np.int64)
    n_pk = len(picks['iev'])
    if len(ka) == 0:
        fail('pairs= holds no row')
    if (ka < 0).any() or (kb < 0).any() or (ka >= n_pk).any() or (kb >= n_pk).any():
        fail(f'pairs= names a pick outside the {n_pk} of the picks table')
    ei, ej = picks['iev'][ka], picks['iev'][kb]
    if (ei == ej).any():
        fail('pairs= holds a row of two picks of one event')
    if ((picks['ista'][ka] != picks['ista'][kb]) | (picks['iph'][ka] != picks['iph'][kb])).any():
        fail('pairs= holds a row of two picks of different stations or phases')
    pp, rp = np.unique(np.stack([np.minimum(ei, ej), np.maximum(ei, ej)], -1), axis=0, return_inverse=True)
    return dict(pi=pp[:, 0], pj=pp[:, 1], ka=ka, kb=kb, rp=rp.ravel(), n_pairs=len(pp))


def clusters(n, a, b):
    '''
    The connected clusters of n events under the links a[k] to b[k]:
    two events are of one cluster when a chain of links joins them, and
    an event that no link names is a cluster of one. numpy only: each
    event takes the least label among its own and its neighbours' until
    none changes.

    Args:
        n (int):   the events
        a (array): one event of each link, 0 to n - 1
        b (array): the other

    Returns:
        tuple: (the label of each event's cluster, (n,) int, 0 to the count less one in the order of each
               cluster's first event; the count)
    '''
    lab = np.arange(n)
    while True:
        new = lab.copy()
        np.minimum.at(new, a, lab[b])
        np.minimum.at(new, b, lab[a])
        new = new[new]
        if np.array_equal(new, lab):
            break
        lab = new
    first, lab = np.unique(lab, return_inverse=True)
    return lab.ravel(), len(first)


def _normal(gc, gv, d, na, wc, lam, cl):
    '''
    the damped normal equations of the double difference, dense: G'G from
    the eight entries of each row, the constraint rows' C'C, four rows
    for each cluster of the labels cl (clusters), and lam^2 on the
    diagonal; with G'd. with one cluster the equations are those of
    one tie for every event, term for term.
    '''
    nu  = 4 * na
    N   = np.zeros(nu * nu)
    ii  = gc[:, :, None] * nu + gc[:, None, :]
    N  += np.bincount(ii.ravel(), (gv[:, :, None] * gv[:, None, :]).ravel(), nu * nu)
    N   = N.reshape(nu, nu)
    k   = np.arange(nu)
    ce  = cl[k // 4]
    N  += (wc * wc) * ((k[:, None] % 4 == k[None, :] % 4) & (ce[:, None] == ce[None, :]))
    N[k, k] += lam * lam
    rhs = np.bincount(gc.ravel(), (gv * d[:, None]).ravel(), nu)
    return N, rhs


def _solve_cg(gc, gv, d, na, wc, lam, cl, nc, tol=1e-12, maxit=20000):
    '''
    the same normal equations by conjugate gradients, matrix free, for a
    system too large to hold dense (sect. 5 D5): the tie's term is the
    sum of each kind of unknown over each of the nc clusters of the
    labels cl, given to every event of the cluster
    '''
    nu  = 4 * na
    rhs = np.bincount(gc.ravel(), (gv * d[:, None]).ravel(), nu)

    def apply(v):
        gvv = (gv * v[gc]).sum(1)
        out = np.bincount(gc.ravel(), (gv * gvv[:, None]).ravel(), nu)
        v4  = v.reshape(na, 4)
        ## one cluster: the sum as it was taken for one tie, so that such a catalogue keeps its bytes
        if nc == 1:
            cs = np.tile(v4.sum(0), na)
        else:
            cs = np.stack([np.bincount(cl, v4[:, q], nc) for q in range(4)], -1)[cl].ravel()
        out += (wc * wc) * cs
        return out + lam * lam * v

    diag = np.bincount(gc.ravel(), (gv * gv).ravel(), nu) + wc * wc + lam * lam
    x    = np.zeros(nu)
    r    = rhs.copy()
    z    = r / diag
    p    = z.copy()
    rz   = r @ z
    nr0  = np.sqrt(rhs @ rhs)
    for _ in range(maxit):
        if np.sqrt(r @ r) <= tol * nr0:
            break
        q  = apply(p)
        al = rz / (p @ q)
        x += al * p
        r -= al * q
        z  = r / diag
        rn = r @ z
        p  = z + (rn / rz) * p
        rz = rn
    return x


def give_back(dx, dtau, full, tfull, act, lab, cap):
    '''
    What the faces and the ground limit cut from the steps of a cluster,
    given back to it (issue #229): the sum of the parts cut from its
    events' steps, the origin shift with them, is added in equal shares
    to the steps of its events whose step was not cut, so that the tie
    holds on the steps taken. A cluster whose every step was cut gets
    nothing back. A share turns no step against itself: where it would,
    the share of that event is shortened until its step stops along its
    own direction. The step and its share are then held to cap,
    shortened along themselves, the origin shift with them. What either
    takes from a share is not given back.

    Args:
        dx    (array): (n_ev, 3) the steps taken [m]; changed in place
        dtau  (array): (n_ev,) the origin-shift steps taken [s]; changed in place
        full  (array): (n_ev, 3) the steps before the two rules cut them [m]
        tfull (array): (n_ev,) the origin-shift steps before the two rules cut them [s]
        act   (array): (n_ev,) bool, the events in the system
        lab   (array): (n_ev,) int, the cluster of each event in the system
        cap   (float): the longest step, maxstep= [m]
    '''
    cut = act & ((dx != full).any(axis=1) | (dtau != tfull))
    if not cut.any():
        return
    ## every cluster at once (the decision on #229's speed, 2026-12-13): the cut events by cluster, in their order
    nl = int(lab.max()) + 1
    k  = np.flatnonzero(cut)
    k  = k[np.argsort(lab[k], kind='stable')]
    lk = lab[k]
    cs = np.flatnonzero(np.r_[True, lk[1:] != lk[:-1]])
    c  = lk[cs]
    nk = np.diff(np.r_[cs, len(k)])
    ng = np.bincount(lab[act & ~cut], minlength=nl)[c]
    ## the sums of the clusters with as many cut events summed together, as numpy sums one cluster's
    s, st = np.zeros((len(c), 3)), np.zeros(len(c))
    for m in np.unique(nk):
        j     = np.flatnonzero(nk == m)
        ev    = k[cs[j, None] + np.arange(m)]
        s[j]  = (full[ev] - dx[ev]).sum(1)
        st[j] = (tfull[ev] - dtau[ev]).sum(1)
    on = ng > 0
    sh, sht, has = np.zeros((nl, 3)), np.zeros(nl), np.zeros(nl, bool)
    sh[c[on]]  = s[on] / ng[on, None]
    sht[c[on]] = st[on] / ng[on]
    has[c[on]] = True
    g = np.flatnonzero(act & ~cut & has[np.maximum(lab, 0)])
    if len(g) == 0:
        return
    ## the share of an event whose step it opposes is no longer than stops that step along its own direction
    sg  = sh[lab[g]]
    d   = dx[g]
    dot = np.matmul(d[:, None, :], sg[:, :, None])[:, 0, 0]
    al  = np.where(dot < 0, np.minimum(1.0, (d * d).sum(1) / np.where(dot < 0, -dot, 1.0)), 1.0)
    dx[g]   += al[:, None] * sg
    dtau[g] += al * sht[lab[g]]
    ## the step and its share no longer than maxstep=
    n   = np.linalg.norm(dx[g], axis=1)
    f   = np.where(n > cap, cap / np.maximum(n, 1e-300), 1.0)
    dx[g]   *= f[:, None]
    dtau[g] *= f


def relocate_dd(model, picks, pos0, tau0, pairs, par, par_loc, verbose=None, mult=None):
    '''
    Double-difference relocation: damped least squares on catalogue
    differential times through the normal equations, four rows holding
    the mean change of each cluster of the active events at zero, the
    reweighting schedule, and the step cap, the rule of the faces and
    the ground rule of the absolute locations: a step is cut at a face
    of the grid of the fields, and no event in the system leaves the
    grid. What the faces and the ground limit cut from the steps of a
    cluster is given back, in equal shares, to its events whose step
    was not cut, so that the tie holds on the steps taken (issue
    #229); after the step, as before, an event past a face is put on
    it and one above the ground limit on the limit.
    The four rows are written once for each connected cluster of the
    active events, the clusters found in each iteration from the rows
    in use in it and counted for the last: where no row joins two
    clusters each keeps its own mean, as it does run alone, and with
    one cluster the equations are those of one tie for every active
    event (issue #429). An active event with no row in use, each of
    its rows of weight being with an event that is not active, is a
    cluster of one: its tie holds it and it does not move.
    A column with no ground is a face here too (issues #469, #470): an
    event whose time reads its nodes is put on it, the move given back
    to its cluster in the first iteration as a cut is, a step is cut at
    it and the cut given back, and a difference that would read it is
    one-sided.
    An event given off the grid, or over a column with no ground, is
    out of the system from the start, its rows without weight: it is
    not active and is not moved. A below_m under the last node of the
    fields in every column is refused, as in locate_abs.
    An event relocated onto a face of the grid, or onto the ground
    limit of its column, is held there: face and limit say which, from
    the solution, to the rounding of a float table.
    An active event whose start, held to the grid, or whose solution is
    beside a column with no ground (Model.beside, as locate_abs tests
    it) is said so by side, and nothing else of it changes (issue #229).
    With mult (the multiplicity of each pick, a bootstrap replicate) a
    row of picks a and b stands for its m_a m_b copies: it weighs
    sqrt(m_a m_b) more and counts m_a m_b times in the median and the
    deviation of the reweighting, 0 dropping it.

    Returns:
        dict: pos, tau, active, n_dt, rms_dt, history, resid, w; off
              and void (n_ev,) whether each event was given off the
              grid, or on it over a column with no ground; face and
              limit (n_ev,) whether each active event ends on a face
              of the grid (x, y or the last depth node), or else on
              the ground limit of its column; vface (n_ev,) whether
              each active event on neither ends on the face of a
              column with no ground (Model.on_face); n_clu, the connected
              clusters of the active events under the rows in use at
              the last iteration, an active event with no row in use
              a cluster of one; side (n_ev,) whether each active event
              starts or ends beside a column with no ground
    '''
    below_fits(model, par_loc['below_m'])
    iev, ista, iph, tt, unc = picks['iev'], picks['ista'], picks['iph'], picks['tt'], picks['unc']
    n_ev = len(pos0)
    ka, kb = pairs['ka'], pairs['kb']
    ei, ej = iev[ka], iev[kb]
    dt_obs = tt[ka] - tt[kb]
    m   = np.ones(len(iev)) if mult is None else np.asarray(mult, float)
    w0  = np.where((m[ka] > 0) & (m[kb] > 0), np.sqrt(m[ka] * m[kb]) / np.sqrt(unc[ka] ** 2 + unc[kb] ** 2), 0.0)
    pos = np.array(pos0, float).copy()
    tau = np.array(tau0, float).copy()
    ## an event given off the grid of the fields, or over a column of ground= with no ground, is out of the system:
    ## the rows given of it carry no weight and it is left where it was given
    blo, bhi, eps = grid_box(model)
    off, void     = left_out(model, pos)
    out           = off | void
    ong           = ~out
    w0[out[ei] | out[ej]] = 0.0
    if out.any() and not (w0 > 0).any():
        what = ' or '.join(t for t, k in (('off the grid of ttp=', off), ('over a column of ground= with no ground', void))
                           if k.any())
        fail(f'{int(out.sum())} of the {n_ev} events of hypo= are {what}, and no pair is left without one: '
             'nothing to relocate')
    ## the reweighting's scale and counts, from the weights left once the events off the grid are out
    wu  = np.where(w0 > 0, 1.0 / np.sqrt(unc[ka] ** 2 + unc[kb] ** 2), 0.0)
    cnt = np.where(w0 > 0, m[ka] * m[kb], 0.0).astype(np.int64)
    ## the others are held to the grid, and a start above the ground limit is put on it
    pos[ong] = np.clip(pos[ong], blo, bhi)
    zt0 = ground_limit(model, pos[:, 0], pos[:, 1], par_loc['below_m'])
    hi0 = ong & (pos[:, 2] > zt0)
    pos[hi0, 2] = zt0[hi0]
    ## an event whose time reads a node of a column with no ground is put on the face of the column, and on the ground
    ## limit there if it is above it; the move is given back to its cluster in the first iteration, as a cut is (#470)
    p1 = pos.copy()
    mv = model.to_face(pos, ong)
    if mv.any():
        pos[mv, 2] = np.minimum(pos[mv, 2], ground_limit(model, pos[mv, 0], pos[mv, 1], par_loc['below_m']))
    side = model.beside(pos[:, 0], pos[:, 1])
    hist = []
    rw   = np.ones(len(ka))
    act  = np.ones(n_ev, bool)
    n_dt = np.zeros(n_ev)
    for it in range(1, par['n_iter'] + 1):
        t, gx, gy, gz = model.time_grad(ista, iph, pos[iev, 0], pos[iev, 1], pos[iev, 2])
        finite_times(model, picks, pos, t, gx, gy, gz)
        r   = dt_obs - ((t[ka] + tau[ei]) - (t[kb] + tau[ej]))
        rw_ = wu * r
        if it < par['iter_c6']:
            rw = (np.abs(r) <= par['cut_abs_s']).astype(float)
        else:
            c   = par['c6'] if it < par['iter_c4'] else par['c4']
            sel = (w0 > 0) & (rw > 0)
            if not sel.any():
                fail('every differential time was cut: raise cut= or check the picks')
            v   = rw_[sel] if mult is None else np.repeat(rw_[sel], cnt[sel])
            med = np.median(v)
            mad = max(MAD_K * np.median(np.abs(v - med)), par['mad_floor'])
            rw  = biweight(rw_ - med, c * mad)
        w = w0 * rw
        ## events with too few rows leave the system
        n_dt = np.bincount(ei, (w > 0).astype(float), n_ev) + np.bincount(ej, (w > 0).astype(float), n_ev)
        act  = n_dt >= par['min_dt']
        use  = (w > 0) & act[ei] & act[ej]
        idx  = np.flatnonzero(use)
        if len(idx) == 0:
            fail(f'no differential time remains after iteration {it}: lower mindt= or raise cut=')
        col = -np.ones(n_ev, int)
        col[act] = np.arange(act.sum())
        na  = int(act.sum())
        ci  = col[ei[idx]]
        cj  = col[ej[idx]]
        ## the clusters of the active events under the pairs that have a row in use (issue #429)
        up  = np.unique(pairs['rp'][idx])
        cl, ncl = clusters(na, col[pairs['pi'][up]], col[pairs['pj'][up]])
        gc  = np.stack([4 * ci, 4 * ci + 1, 4 * ci + 2, 4 * ci + 3, 4 * cj, 4 * cj + 1, 4 * cj + 2, 4 * cj + 3], -1)
        a, b = ka[idx], kb[idx]
        gv  = np.stack([1e3 * gx[a], 1e3 * gy[a], 1e3 * gz[a], np.ones(len(idx)),
                        -1e3 * gx[b], -1e3 * gy[b], -1e3 * gz[b], -np.ones(len(idx))], -1) * w[idx][:, None]
        d   = r[idx] * w[idx]
        wc  = par['w_con'] * np.median(w[idx])
        lam = par['damp'] * np.median(w[idx])
        if 4 * na <= par['dense_max']:
            N, rhs = _normal(gc, gv, d, na, wc, lam, cl)
            sol = np.linalg.solve(N, rhs)
        else:
            sol = _solve_cg(gc, gv, d, na, wc, lam, cl, ncl)
        dm   = sol.reshape(na, 4)
        dx   = np.zeros((n_ev, 3))
        dtau = np.zeros(n_ev)
        dx[act]   = 1e3 * dm[:, :3]
        dtau[act] = dm[:, 3]
        step = np.linalg.norm(dx, axis=1)
        cap  = np.where(step > par_loc['max_step_m'], par_loc['max_step_m'] / np.maximum(step, 1e-12), 1.0)
        dx   *= cap[:, None]
        dtau *= cap
        full, tfull = dx.copy(), dtau.copy()
        ## the step is shortened along its direction where it would leave the grid of the fields
        fe    = edge_cut(blo, bhi, np.clip(pos, blo, bhi), dx)
        dx   *= fe[:, None]
        dtau *= fe
        ## and where its time would read a node of a column with no ground, at the face of the column (#469, #470)
        fv    = model.void_cut(np.clip(pos, blo, bhi), dx)
        dx   *= fv[:, None]
        dtau *= fv
        ## the step is shortened along its direction where it would cross the ground limit
        zl = ground_limit(model, pos[:, 0] + dx[:, 0], pos[:, 1] + dx[:, 1], par_loc['below_m'])
        hi = (pos[:, 2] + dx[:, 2] > zl) & (dx[:, 2] > 0)
        fr = np.where(hi, np.clip((zl - pos[:, 2]) / np.where(dx[:, 2] > 0, dx[:, 2], 1.0), 0.0, 1.0), 1.0)
        on = hi & (fr < 1e-6)
        dx[on, 2] = 0.0
        fr[on] = 1.0
        dx   *= fr[:, None]
        dtau *= fr
        ## what the two rules cut is given back to the cut event's own cluster (#229)
        lab = np.full(n_ev, -1)
        lab[act] = cl
        if it == 1 and mv.any():
            full[mv] -= pos[mv] - p1[mv]
        give_back(dx, dtau, full, tfull, act, lab, par_loc['max_step_m'])
        pos += dx
        tau += dtau
        pos[ong] = np.clip(pos[ong], blo, bhi)
        ## an event that a share took past the face of a column with no ground is put on it, as at a face of the grid
        model.to_face(pos, act)
        zt  = ground_limit(model, pos[:, 0], pos[:, 1], par_loc['below_m'])
        hi2 = ong & (pos[:, 2] > zt)
        pos[hi2, 2] = zt[hi2]
        hi |= hi2
        rms = float(np.sqrt(np.sum((w[idx] * r[idx]) ** 2) / np.sum(w[idx] ** 2)))
        hist.append(dict(it=it, n_rows=int(len(idx)), n_act=na, rms_s=rms,
                         step_med_m=float(np.median(step[act])), step_max_m=float(step[act].max()),
                         n_clamped=int(hi.sum()), n_clu=ncl))
        if verbose is not None:
            verbose(hist[-1])
    t, gx, gy, gz = model.time_grad(ista, iph, pos[iev, 0], pos[iev, 1], pos[iev, 2])
    finite_times(model, picks, pos, t, gx, gy, gz)
    r = dt_obs - ((t[ka] + tau[ei]) - (t[kb] + tau[ej]))
    ## where the solution of an active event is: on a face of the grid, or else on the ground limit of its column,
    ## which is a face where it is the last node of the fields
    zl   = ground_limit(model, pos[:, 0], pos[:, 1], par_loc['below_m'])
    face = act & (((np.abs(pos[:, :2] - blo[:2]) <= eps[:2]) | (np.abs(pos[:, :2] - bhi[:2]) <= eps[:2])).any(axis=1)
                  | (np.abs(pos[:, 2] - blo[2]) <= eps[2]))
    lim  = act & ~face & np.isfinite(zl) & (pos[:, 2] >= zl - eps[2])
    ## or else on the face of a column with no ground, which is said as a face of the grid is (#470)
    vfac = act & ~face & ~lim & model.on_face(pos[:, 0], pos[:, 1])
    ## an event relocated that starts or ends beside a column with no ground, where a time or a difference reads
    ## nodes that hold no travel time: said, as hypoloc marks it, and nothing else of it changes (#116, #229)
    side = act & (side | model.beside(pos[:, 0], pos[:, 1]))
    return dict(pos=pos, tau=tau, active=act, n_dt=n_dt.astype(int), rms_dt=hist[-1]['rms_s'],
                history=hist, resid=r, w=w, off=off, void=void, face=face, limit=lim, n_clu=hist[-1]['n_clu'],
                side=side, vface=vfac)

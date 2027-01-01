# the datavec tool: the data vector of the joint inversion: eikonal and tomography phase agreed cell by cell, H/V peaks and array rows.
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
# Algorithm:  after Girard (2026), Kilauea_ambient REV2
#             c16_agree/c16_agree.py and REV3 run5/code/run5_freeze.py,
#             a maintainer's programs.
'''
the datavec tool: docs/specs/data-vector-v1.md. Per station cell and
band the eikonal phase velocity and the path-tomography phase velocity
of the same cell are compared; a band enters a cell where the two
agree within their errors, at the spread of the two as its error;
the eikonal phase enters alone where there is no tomography, the
eikonal group where its band is asked for, and one H/V row per cell,
the log-mean of its stations' site peaks. Cells without a station
inside holes= enter on the tomography alone where the checkerboard
recovered. The array rows follow, the P refraction at psig= and the
grouped first-mode rows at m1sig= times the square root of their
group's size. Writes the table and the cells jointvs reads, the
agreement per station and band, and the table as text. numpy only.

run() is the tool: typed arguments in, the table, the cells and the
agreement out as stores held in memory and the text form as a string,
by output name (ADR 0046, the amendment of 2026-12-01). main(argv) is
its command line, which the C shim (tools/datavec) execs after
validating the call against the registry: it parses, calls run() and
writes what was asked for. What the command line prints on stderr,
run() reports on the logger gabbro.tool.datavec.
'''
import os
import sys

import numpy as np

from .. import ToolError, cliargs
from ..io import rsf
from ..io import store
from . import vref

PROG    = 'datavec'
TYPES   = ('rayleigh_phase', 'rayleigh_group', 'hvsr_peak', 's_refraction', 'p_refraction')
OUTPUTS = ('cellsout', 'agreeout', 'textout')

## the defaults: the program's PAR, run3's rows (run5's rules off)
PAR = {
    'phase'     : None,       # [Hz] bands where the eikonal phase enters (None: every band of eik=)
    'group'     : [],         # [Hz] bands where the eikonal group enters
    'tomo_err'  : {},         # [Hz] band to error where the tomography is compared
    'tomo_drop' : [],         # [Hz] bands whose tomography row is withheld (run5 rule 3)
    'one_phase' : False,      # one phase row per agreed cell and band (run5 rule 4)
    'floor_c'   : 0.05,       # relative error floor of a phase datum
    'floor_u'   : 0.08,       # relative error of a group datum
    'floor_h'   : 0.10,       # relative error of an H/V peak in the reference set
    'floor_h2'  : 0.20,       # the same outside it
    'agree_k'   : 1.0,        # agreement when |ratio - 1| <= agree_k * quadrature sum of the errors
    'nmin'      : 10,         # sources per eikonal cell
    'chk_min'   : 0.5,        # checker recovery a hole cell's band needs
    'nnz'       : 3,          # nearest stations of a hole cell without a DEM value
    'p_sig'     : None,       # error of a P refraction row (None: as given; run5 rule 5)
    'm1_sig'    : None,       # first-mode error per sqrt(group size) (None: the row's own; run5 rule 6)
    'band_tol'  : 0.006,      # [Hz] two band frequencies within this are one band
}


def fail(msg):
    raise ToolError(PROG, msg)


## ---------------------------------------------------------------- reading

def open_rsf(path, what):
    '''an rsf file, the refusal naming the parameter, or a store as it is'''
    if not isinstance(path, (str, os.PathLike)):
        return store.as_store(path)
    try:
        return rsf.open(path)
    except (OSError, rsf.RsfError) as e:
        fail(f'{what}: {e}')


def freqs_of(f):
    '''the frequency of every band on axis 3: coord3 when bound (an rsf
    file), else o3 + i d3'''
    if len(f.axes) < 3:
        return np.array([float(f.header.get('o3', 0.0))])
    c = f.coords[2] if hasattr(f, 'coords') else None
    if c is not None:
        return np.asarray(c, float)
    a = f.axes[2]
    return a.o + a.d * np.arange(a.n)


def read_map(path, what):
    '''
    a map on the grid: x on axis 1, y on axis 2, band on axis 3.

    Returns:
        (array, RsfFile, array): values [band, y, x] float64, the file,
                                 the band frequencies [Hz]
    '''
    f  = open_rsf(path, what)
    nd = len(f.axes)
    if nd > 3:
        fail(f'{what} has {nd} axes; a map holds x, y and band')
    n1 = f.axes[0].n
    n2 = f.axes[1].n if nd > 1 else 1
    n3 = f.axes[2].n if nd > 2 else 1
    a  = np.asarray(f.array, dtype='=f8').reshape(n3, n2, n1)
    return a, f, freqs_of(f)


def same_grid(f, g, what, ref='eik='):
    '''refuse a map whose x and y axes are not the reference's'''
    for k in range(2):
        a = f.axes[k] if len(f.axes) > k else rsf.Axis(1)
        b = g.axes[k] if len(g.axes) > k else rsf.Axis(1)
        span = max(abs(a.d) * a.n, 1.0)
        if a.n != b.n or abs(a.o - b.o) > 1e-6 * span or abs(a.d - b.d) > 1e-6 * abs(a.d):
            fail(f'{what} is not on {ref}\'s grid: axis {k + 1} n={b.n} o={b.o:g} d={b.d:g} '
                 f'against n={a.n} o={a.o:g} d={a.d:g}')


def read_table(path, ncol, what):
    '''a table: ncol values on axis 1, rows on axis 2, float64 [rows, ncol]'''
    f = open_rsf(path, what)
    if f.axes[0].n != ncol:
        fail(f'{what} has n1={f.axes[0].n}; it holds n1 = {ncol}')
    return np.asarray(f.array, dtype='=f8').reshape(-1, ncol)


def read_stations(path, what):
    '''
    the station table: x, y and elevation [m], positive up, float64
    [stations, 3]. The header key vertical= says what the third column
    holds: a table of depths ("depth", what ttfield stations= reads) is
    refused, and one that says nothing is read as elevation, as before,
    and said on the logger (issue #371).
    '''
    f    = open_rsf(path, what)
    recs = read_table(f, 3, what)
    vert = str(f.header.get('vertical', '')).strip('"')
    if vert == 'depth':
        fail(f'{what} holds depth, positive down (vertical="depth" in its header), and datavec reads elevation, '
             f'positive up; give the stations\' elevations under vertical="elevation"')
    if vert not in ('', 'elevation'):
        fail(f'{what} says vertical="{vert}", which is neither "elevation" nor "depth"')
    if not vert:
        cliargs.notes(PROG).info(f'{what} does not say whether its third column is elevation or depth '
                                 f'(no vertical= in its header) and is taken for elevation, positive up')
    ## a vertical_from the table gives is one of the four (#713); datavec meets no second table of positions
    vref.said(f.header, what, fail)
    return recs


## ---------------------------------------------------------------- bands

def band_index(freqs, bands, tol, what, strict=True):
    '''
    the index on axis 3 of every band of a list, within tol Hz.

    Returns:
        list: indices, None for a band not on the axis (refused when strict)
    '''
    out = []
    for b in bands:
        d = np.abs(freqs - b)
        k = int(np.argmin(d))
        if d[k] > tol:
            if strict:
                fail(f'{what}: the band {b:g} Hz is not on eik=\'s axis 3 ({", ".join("%g" % q for q in freqs)} Hz) '
                     f'within bandtol={tol:g}')
            out.append(None)
        else:
            out.append(k)
    return out


## ---------------------------------------------------------------- the rule

def agreement(ce_map, scat, hits, ct_map, sig_t, tadm, par):
    '''
    the eikonal datum, its error, the tomography and the agreement of
    every cell and band (sect. 3).

    Args:
        ce_map (array): eikonal phase velocity [band, y, x], m/s
        scat   (array): its scatter over the sources, fraction
        hits   (array): sources per cell
        ct_map (array): tomography phase velocity, non-positive where none
        sig_t  (array): the tomography error per band (floor_c where not compared)
        tadm   (array): bool per band, the tomography compared there
        par    (dict) : the constants

    Returns:
        dict: ce (nan where no datum), se, ct (nan where none), ratio,
              spread, agree, each [band, y, x]
    '''
    ce     = np.where((hits >= par['nmin']) & (ce_map > 0), ce_map, np.nan)
    se     = np.maximum(par['floor_c'], scat / np.sqrt(np.maximum(hits, 1)))
    ct     = np.where(ct_map > 0, ct_map, np.nan)
    st     = sig_t[:, None, None]
    ratio  = ct / ce
    spread = np.abs(ct - ce) / (0.5 * (ct + ce))
    agree  = np.isfinite(ratio) & tadm[:, None, None] & (np.abs(ratio - 1.0) <= par['agree_k'] * np.sqrt(se ** 2 + st ** 2))
    return dict(ce=ce, se=se, ct=ct, ratio=ratio, spread=spread, agree=agree)


def cell_name(ix, iy):
    return 'c%03d_%03d' % (ix, iy)


def dem_mean(dem, x0, y0, dx, dy):
    '''the mean of the DEM over [x0, x0 + dx) x [y0, y0 + dy), nan samples ignored; nan when none'''
    xa, ya, z = dem
    kx = (xa >= x0) & (xa < x0 + dx)
    ky = (ya >= y0) & (ya < y0 + dy)
    v  = z[np.ix_(ky, kx)]
    return float(np.nanmean(v)) if np.isfinite(v).any() else np.nan


def assemble(maps, recs, hv, holes, dem, arr, mode1, lines, par):
    '''
    the rows and the cells (sect. 3).

    Args:
        maps  (dict) : eik, scat, hits, group, tomo, checker [band, y, x]
                       (group, tomo, checker may be None), freqs, and the
                       grid: nx, ny, ex, ey (the edges of cell 0), dx, dy
        recs  (array): stations [ns, 3] (x, y, elevation) m
        hv    (array): [ns, 2] (site peak Hz, nan where none; set) or None
        holes (array): [ny, nx] 1 where a cell without a station may enter, or None
        dem   (tuple): (x axis, y axis, z [ny, nx]) m, or None
        arr   (array): array rows [n, 7] or None
        mode1 (array): grouped rows [n, 8] or None
        lines (array): [n, 3] (group, ix, iy) or None
        par   (dict) : the constants

    Returns:
        dict: rows (list of (f, value, sigma, type, mode, cell, depth,
              source)), cells (list of (ix, iy, x, y, z)), agree [ns,
              nb, 8], counts, log (lines for stderr)
    '''
    fr  = maps['freqs']
    nb  = len(fr)
    nx, ny = maps['nx'], maps['ny']
    ex, ey, dx, dy = maps['ex'], maps['ey'], maps['dx'], maps['dy']
    tol = par['band_tol']
    log = []

    kph = set(range(nb)) if par['phase'] is None else set(band_index(fr, par['phase'], tol, 'phase='))
    kgr = set(band_index(fr, par['group'], tol, 'group='))
    ker = band_index(fr, list(par['tomo_err']), tol, 'tomoerr=')
    kdr = band_index(fr, par['tomo_drop'], tol, 'tomodrop=', strict=False)
    for b, k in zip(par['tomo_drop'], kdr):
        if k is None:
            log.append('tomodrop=: no band at %g Hz on eik=\'s axis 3, nothing withheld there' % b)
        elif k not in ker:
            log.append('tomodrop=: %g Hz is not a band of tomoerr=, nothing withheld there' % b)
    kdr   = {k for k in kdr if k is not None}
    tadm  = np.zeros(nb, bool)
    sig_t = np.full(nb, par['floor_c'])
    if maps['tomo'] is not None:
        for k, s in zip(ker, par['tomo_err'].values()):
            tadm[k]  = True
            sig_t[k] = max(par['floor_c'], s)
    tomo = maps['tomo'] if maps['tomo'] is not None else np.zeros_like(maps['eik'])
    ag   = agreement(maps['eik'], maps['scat'], maps['hits'], tomo, sig_t, tadm, par)
    chk  = maps['checker'] if maps['checker'] is not None else np.zeros_like(maps['eik'])

    ## the stations' cells: a station falls in floor((x - edge) / d)
    ns  = len(recs)
    six = np.floor((recs[:, 0] - ex) / dx).astype(int)
    siy = np.floor((recs[:, 1] - ey) / dy).astype(int)
    off = np.flatnonzero((six < 0) | (six >= nx) | (siy < 0) | (siy >= ny))
    if len(off):
        i = off[0]
        fail(f'station {i} at x {recs[i, 0]:g} m, y {recs[i, 1]:g} m is off the grid '
             f'(x {ex:g} to {ex + nx * dx:g} m, y {ey:g} to {ey + ny * dy:g} m); {len(off)} stations off it')
    cells = {}
    for i in range(ns):
        cells.setdefault((int(six[i]), int(siy[i])), dict(sta=[], hole=False))['sta'].append(i)
    n_sta = len(cells)

    ## the hole cells: no station, inside holes=, some band with tomography and a recovered checker
    dz, n_dem = [], 0
    if holes is not None:
        ok = (np.isfinite(ag['ct']) & (chk >= par['chk_min'])).any(axis=0)
        for iy, ix in zip(*np.nonzero((holes > 0.5) & ok)):
            if (ix, iy) in cells:
                continue
            xc, yc = ex + (ix + 0.5) * dx, ey + (iy + 0.5) * dy
            d  = np.hypot(recs[:, 0] - xc, recs[:, 1] - yc)
            zn = recs[np.argsort(d)[:par['nnz']], 2].mean()
            z  = zn
            if dem is not None:
                zd = dem_mean(dem, ex + ix * dx, ey + iy * dy, dx, dy)
                if np.isfinite(zd):
                    dz.append(zd - zn)
                    z = zd
                    n_dem += 1
            cells[(int(ix), int(iy))] = dict(sta=[], hole=True, z=z)
    n_hole = len(cells) - n_sta

    keys  = sorted(cells)
    index = {k: c for c, k in enumerate(keys)}
    clist = []
    for ix, iy in keys:
        c = cells[(ix, iy)]
        z = c['z'] if c['hole'] else float(np.mean(recs[c['sta'], 2]))
        clist.append((ix, iy, ex + (ix + 0.5) * dx, ey + (iy + 0.5) * dy, z))

    ## the rows of the cells, in the cells' order
    rows = []
    cnt  = dict(tomo=0, eik=0, hole=0, group=0, hvsr=0, array=0, mode1=0, drop_tomo=0, drop_hole=0, one_phase=0)
    for (ix, iy), c in zip(keys, (cells[k] for k in keys)):
        ci = index[(ix, iy)]
        if c['hole']:
            for b in range(nb):
                if b not in kph or not tadm[b] or not np.isfinite(ag['ct'][b, iy, ix]) or not chk[b, iy, ix] >= par['chk_min']:
                    continue
                if b in kdr:
                    cnt['drop_hole'] += 1
                    continue
                rows.append((fr[b], ag['ct'][b, iy, ix], sig_t[b], 0, 0, ci, 0.0, 'tomo'))
                cnt['hole'] += 1
            continue
        for b in range(nb):
            ce, ct = ag['ce'][b, iy, ix], ag['ct'][b, iy, ix]
            if b in kph and np.isfinite(ce):
                if not tadm[b] or not np.isfinite(ct):
                    ## no tomography at this band or cell: the eikonal phase alone at its error
                    rows.append((fr[b], ce, ag['se'][b, iy, ix], 0, 0, ci, 0.0, 'eik'))
                    cnt['eik'] += 1
                elif ag['agree'][b, iy, ix]:
                    sig = max(par['floor_c'], ag['spread'][b, iy, ix])
                    if b in kdr:
                        cnt['drop_tomo'] += 1
                    else:
                        rows.append((fr[b], ct, sig, 0, 0, ci, 0.0, 'tomo'))
                        cnt['tomo'] += 1
                    if b in kdr or not par['one_phase']:
                        rows.append((fr[b], ce, sig, 0, 0, ci, 0.0, 'eik'))
                        cnt['eik'] += 1
                    else:
                        cnt['one_phase'] += 1
            if b in kgr and maps['hits'][b, iy, ix] >= par['nmin'] and maps['group'][b, iy, ix] > 0:
                rows.append((fr[b], maps['group'][b, iy, ix], par['floor_u'], 1, 0, ci, 0.0, 'eik'))
                cnt['group'] += 1
        if hv is not None:
            sel = [i for i in c['sta'] if np.isfinite(hv[i, 0])]
            if sel:
                fpk = float(np.exp(np.mean(np.log(hv[sel, 0]))))
                rows.append((fpk, fpk, par['floor_h'] if (hv[sel, 1] > 0.5).any() else par['floor_h2'], 2, 0, ci, 0.0,
                             'hvsr'))
                cnt['hvsr'] += 1

    ## the array rows, as given; the P refraction at psig=
    if arr is not None:
        for r in arr:
            sig = par['p_sig'] if (par['p_sig'] is not None and int(round(r[3])) == 4) else r[2]
            rows.append((r[0], r[1], sig, int(round(r[3])), int(round(r[4])), -1, r[6], 'array'))
            cnt['array'] += 1

    ## the grouped rows: the error times the square root of the group's size
    n_grp = {}
    if mode1 is not None:
        grp = {}
        for g, ix, iy in np.rint(lines).astype(int):
            grp.setdefault(int(g), set()).add((int(ix), int(iy)))
        for j, r in enumerate(mode1):
            g, ix, iy = (int(round(v)) for v in (r[7], r[5], r[6]))
            if g not in grp:
                fail(f'mode1= row {j}: group {g} is not in lines=')
            if (ix, iy) not in grp[g]:
                fail(f'mode1= row {j}: cell {cell_name(ix, iy)} is not on group {g} in lines=')
            if (ix, iy) not in index:
                fail(f'mode1= row {j}: cell {cell_name(ix, iy)} is not a cell of the vector')
            if par['m1_sig'] is not None and abs(r[2] - par['m1_sig']) > 1e-6:
                fail(f'mode1= row {j}: its error {r[2]:g} is not m1sig={par["m1_sig"]:g}')
            base = r[2] if par['m1_sig'] is None else par['m1_sig']
            rows.append((r[0], r[1], base * np.sqrt(len(grp[g])), int(round(r[3])), int(round(r[4])), index[(ix, iy)], 0.0,
                         'mode1 group %d' % g))
            cnt['mode1'] += 1
            n_grp[g] = n_grp.get(g, 0) + 1
        for g in sorted(n_grp):
            if par['m1_sig'] is None:
                log.append('group %d: %d grouped rows, their errors times sqrt %d' % (g, n_grp[g], len(grp[g])))
            else:
                log.append('group %d: %d grouped rows at error %.4f (%g sqrt %d)'
                           % (g, n_grp[g], par['m1_sig'] * np.sqrt(len(grp[g])), par['m1_sig'], len(grp[g])))

    ## the agreement per station and band, the program's table
    agr = np.zeros((ns, nb, 8))
    for i in range(ns):
        ix, iy = six[i], siy[i]
        agr[i, :, 0] = np.nan_to_num(ag['ce'][:, iy, ix])
        agr[i, :, 1] = maps['scat'][:, iy, ix]
        agr[i, :, 2] = maps['hits'][:, iy, ix]
        agr[i, :, 3] = np.nan_to_num(ag['ct'][:, iy, ix])
        agr[i, :, 4] = np.nan_to_num(chk[:, iy, ix])
        agr[i, :, 5] = np.nan_to_num(ag['ratio'][:, iy, ix])
        agr[i, :, 6] = np.nan_to_num(ag['spread'][:, iy, ix])
        agr[i, :, 7] = ag['agree'][:, iy, ix]

    log.insert(0, 'cells: %d with stations, %d hole cells admitted (%d on the DEM, %d on the %d nearest stations)'
               % (n_sta, n_hole, n_dem, n_hole - n_dem, par['nnz']))
    if dz:
        log.insert(1, 'hole cells, DEM minus the mean of the %d nearest stations: median %.0f m, range %.0f to %.0f m, '
                      '%d cells more than 50 m below them' % (par['nnz'], np.median(dz), min(dz), max(dz),
                                                              int((np.array(dz) < -50).sum())))
    return dict(rows=rows, cells=clist, agree=agr, counts=cnt, log=log, n_sta=n_sta, n_hole=n_hole)


## ---------------------------------------------------------------- writing

def text_line(r, cells):
    '''one row in the program's text form'''
    f, v, s, t, m, ci, dep, src = r
    cid = 'array' if ci < 0 else cell_name(cells[ci][0], cells[ci][1])
    vs  = '%.1f' % v if v >= 10 else '%.3f' % v
    ss  = '%.4f' % s if src.startswith('mode1') else '%6.3f' % s
    ds  = '%.0f' % dep if t in (3, 4) and np.isfinite(dep) else ''
    return '%-8.3f %8s %6s   %-15s %d   %-10s %-6s # %s' % (f, vs, ss, TYPES[t], m, cid, ds, src)


def text_of(rows, cells, line):
    '''the table in the program's text form, under the history line line'''
    return ''.join(['## datavec: the data vector, %d rows over %d cells\n' % (len(rows), len(cells)),
                    '## %s\n' % line.lstrip('# '),
                    '## f[Hz]   value   sigma_rel   type            mode   cell        depth_m\n']
                   + [text_line(r, cells) + '\n' for r in rows])


def restamp(text, line):
    '''a text form with its history line, the second, replaced by line'''
    first, _, rest = text.partition('\n')
    return '%s\n## %s\n%s' % (first, line.lstrip('# '), rest.partition('\n')[2])


def text_store(text, keys, line):
    '''the text form as a store of its bytes: native_uchar, one axis'''
    raw = np.frombuffer(text.encode('utf-8'), dtype=np.uint8).copy()
    return store.MemoryStore(raw, [rsf.Axis(len(raw), 1.0, 0.0, 'text', None)], header=keys, history=[line])


def text_from(st):
    '''
    The text form a text store holds.

    Args:
        st (Store): the textout store run() returns

    Returns:
        (str): the table in the program's text form
    '''
    return np.asarray(st[:], dtype=np.uint8).tobytes().decode('utf-8')


## ---------------------------------------------------------------- the tool

def parse_args(argv):
    return cliargs.parse_args(argv, bools={'onephase'}, fail=fail, doc=__doc__, tool=PROG)


def getf(opt, name, default):
    if name not in opt:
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


def getlist(opt, name, default):
    if name not in opt:
        return default
    if opt[name].strip().lower() in ('', 'none'):
        return []
    try:
        return [float(v) for v in opt[name].split(',') if v.strip()]
    except ValueError:
        fail(f'{name}= takes numbers separated by commas, not {opt[name]!r}')


def getbool(opt, name, default):
    if name not in opt:
        return default
    v = opt[name].lower()
    if v not in ('y', 'n', 'yes', 'no', '1', '0', 'true', 'false'):
        fail(f'{name}= takes y or n, not {opt[name]!r}')
    return v in ('y', 'yes', '1', 'true')


def get_pairs(opt, name):
    '''band:error pairs separated by commas, in their order'''
    out = {}
    if opt.get(name, '').strip().lower() in ('', 'none'):
        return out
    for tok in opt[name].split(','):
        b, sep, s = tok.partition(':')
        try:
            out[float(b)] = float(s)
        except ValueError:
            fail(f'{name}= takes band:error pairs separated by commas, not {tok!r}')
        if not sep:
            fail(f'{name}= takes band:error pairs separated by commas, not {tok!r}')
    return out


def args_of(opt):
    '''the parameters of the command line that were given, typed, in
    the order it always read them'''
    kw = {}
    if 'phase' in opt:
        kw['phase'] = getlist(opt, 'phase', None)
    if 'group' in opt:
        kw['group'] = getlist(opt, 'group', [])
    if 'tomoerr' in opt:
        kw['tomoerr'] = get_pairs(opt, 'tomoerr')
    if 'tomodrop' in opt:
        kw['tomodrop'] = getlist(opt, 'tomodrop', [])
    if 'onephase' in opt:
        kw['onephase'] = getbool(opt, 'onephase', PAR['one_phase'])
    for name in ('floorc', 'flooru', 'floorh', 'floorh2', 'agreek', 'chkmin', 'bandtol'):
        if name in opt:
            kw[name] = getf(opt, name, None)
    for name in ('nmin', 'nnz'):
        if name in opt:
            kw[name] = geti(opt, name, None)
    for name in ('psig', 'm1sig'):
        if name in opt:
            kw[name] = getf(opt, name, None)
    return kw


def par_of(phase, group, tomoerr, tomodrop, onephase, floorc, flooru, floorh, floorh2, agreek, nmin,
           chkmin, nnz, psig, m1sig, bandtol):
    '''the constants, typed; one that could never work is refused'''
    p = dict(PAR)
    p['phase']     = None if phase is None else [float(v) for v in np.atleast_1d(phase)]
    p['group']     = [float(v) for v in np.atleast_1d(group)]
    p['tomo_err']  = {float(b): float(e) for b, e in dict(tomoerr or {}).items()}
    p['tomo_drop'] = [float(v) for v in np.atleast_1d(tomodrop)]
    p['one_phase'] = bool(onephase)
    for key, val in (('floor_c', floorc), ('floor_u', flooru), ('floor_h', floorh), ('floor_h2', floorh2),
                     ('agree_k', agreek), ('chk_min', chkmin), ('band_tol', bandtol)):
        p[key] = float(val)
    p['nmin']   = int(nmin)
    p['nnz']    = int(nnz)
    p['p_sig']  = None if psig is None else float(psig)
    p['m1_sig'] = None if m1sig is None else float(m1sig)
    for key, name in (('floor_c', 'floorc'), ('floor_u', 'flooru'), ('floor_h', 'floorh'), ('floor_h2', 'floorh2'),
                      ('p_sig', 'psig'), ('m1_sig', 'm1sig')):
        if p[key] is not None and not p[key] > 0:
            fail(f'{name}= is an error and must be positive, not {p[key]:g}')
    for b, s in p['tomo_err'].items():
        if not s > 0:
            fail(f'tomoerr=: the error at {b:g} Hz must be positive, not {s:g}')
    if not (p['agree_k'] > 0 and p['band_tol'] >= 0 and p['nnz'] >= 1):
        fail('need agreek > 0, bandtol >= 0 and nnz >= 1')
    return p


def load(opt, par):
    '''the inputs, checked against eik='s grid'''
    for k in ('eik', 'eikscat', 'eikhits', 'recs'):
        if not opt.get(k):
            fail(f'{k}= must be given')
    eik, fe, fr = read_map(opt['eik'], 'eik=')
    maps = dict(eik=eik, freqs=fr)
    for key, name, need in (('scat', 'eikscat', True), ('hits', 'eikhits', True), ('group', 'eikgroup', False),
                            ('tomo', 'tomo', False), ('checker', 'checker', False)):
        if not opt.get(name):
            maps[key] = None
            continue
        a, f, q = read_map(opt[name], f'{name}=')
        if a.shape != eik.shape:
            fail(f'{name}= holds (n1, n2, n3) = {a.shape[::-1]}; eik= holds {eik.shape[::-1]}')
        same_grid(fe, f, f'{name}=')
        if np.abs(q - fr).max() > par['band_tol']:
            fail(f'{name}=\'s bands ({", ".join("%g" % v for v in q)} Hz) are not eik=\'s')
        maps[key] = a
    if par['group'] and maps['group'] is None:
        fail('group= needs eikgroup=, the eikonal group velocity')
    if par['tomo_err'] and maps['tomo'] is None:
        fail('tomoerr= needs tomo=, the tomography')
    if maps['tomo'] is not None and not par['tomo_err']:
        fail('tomo= needs tomoerr=, the bands where the tomography is compared and its error there')
    ax, ay = fe.axes[0], (fe.axes[1] if len(fe.axes) > 1 else rsf.Axis(1))
    if not (ax.d > 0 and ay.d > 0):
        fail('eik=\'s grid needs d1 > 0 and d2 > 0')
    maps.update(nx=ax.n, ny=ay.n, dx=ax.d, dy=ay.d, ex=ax.o - 0.5 * ax.d, ey=ay.o - 0.5 * ay.d)

    recs = read_stations(opt['recs'], 'recs=')
    hv   = None
    if opt.get('hv'):
        hv = read_table(opt['hv'], 2, 'hv=')
        if len(hv) != len(recs):
            fail(f'hv= holds {len(hv)} stations; recs= holds {len(recs)}, in the same order')
    holes = None
    if opt.get('holes'):
        if maps['tomo'] is None or maps['checker'] is None:
            fail('holes= needs tomo= and checker=: a hole cell enters on the tomography where the checker recovered')
        h, fh, _ = read_map(opt['holes'], 'holes=')
        if h.shape[0] != 1 or h.shape[1:] != eik.shape[1:]:
            fail(f'holes= holds (n1, n2, n3) = {h.shape[::-1]}; it is one plane of eik=\'s grid, {eik.shape[:0:-1]}')
        same_grid(fe, fh, 'holes=')
        holes = h[0]
    dem = None
    if opt.get('dem'):
        z, fd, _ = read_map(opt['dem'], 'dem=')
        if z.shape[0] != 1:
            fail('dem= is one plane: x on axis 1, y on axis 2')
        a1 = fd.axes[0]
        a2 = fd.axes[1] if len(fd.axes) > 1 else rsf.Axis(1)
        dem = (a1.o + a1.d * np.arange(a1.n), a2.o + a2.d * np.arange(a2.n), z[0])
    arr = None
    if opt.get('array'):
        arr = read_table(opt['array'], 7, 'array=')
        for j, r in enumerate(arr):
            if int(round(r[5])) != -1:
                fail(f'array= row {j}: an array row names cell -1, not {r[5]:g}')
            if int(round(r[3])) not in range(len(TYPES)):
                fail(f'array= row {j}: type {r[3]:g} is not 0 to {len(TYPES) - 1}')
            if not (r[1] > 0 and r[2] > 0):
                fail(f'array= row {j}: a value and an error must be positive (got {r[1]:g}, {r[2]:g})')
    mode1 = lines = None
    if opt.get('mode1'):
        if not opt.get('lines'):
            fail('mode1= needs lines=, the cells of each group')
        mode1 = read_table(opt['mode1'], 8, 'mode1=')
        lines = read_table(opt['lines'], 3, 'lines=')
        for j, r in enumerate(mode1):
            if not (r[1] > 0 and r[2] > 0):
                fail(f'mode1= row {j}: a value and an error must be positive (got {r[1]:g}, {r[2]:g})')
            if int(round(r[3])) not in range(len(TYPES)):
                fail(f'mode1= row {j}: type {r[3]:g} is not 0 to {len(TYPES) - 1}')
    elif opt.get('lines'):
        fail('lines= without mode1=: the groups have no rows')
    return maps, recs, hv, holes, dem, arr, mode1, lines


INPUTS = ('eik', 'eikscat', 'eikhits', 'eikgroup', 'tomo', 'checker', 'holes', 'recs', 'hv', 'dem', 'array',
          'mode1', 'lines')


def run(*, eik=None, eikscat=None, eikhits=None, eikgroup=None, tomo=None, checker=None, holes=None,
        recs=None, hv=None, dem=None, array=None, mode1=None, lines=None, phase=None, group=(),
        tomoerr=None, tomodrop=(), onephase=False, floorc=0.05, flooru=0.08, floorh=0.10, floorh2=0.20,
        agreek=1.0, nmin=10, chkmin=0.5, nnz=3, psig=None, m1sig=None, bandtol=0.006):
    '''
    The data vector of the joint inversion: eikonal and tomography
    phase agreed cell by cell, H/V peaks and array rows.

    Args:
        eik      (str or Store): the eikonal phase velocity [m/s], zero where none: x, y, band [Hz] on axes 1 to 3
        eikscat  (str or Store): the scatter of the phase slowness over the sources, a fraction, on eik's grid
        eikhits  (str or Store): the sources per cell, on eik's grid
        eikgroup (str or Store): the eikonal group velocity [m/s] on eik's grid; needed by group
        tomo     (str or Store): the path-tomography phase velocity [m/s], non-positive where none, on eik's grid; needs tomoerr
        checker  (str or Store): the checkerboard recovery of each cell, on eik's grid; needed by holes
        holes    (str or Store): one plane of eik's grid, 1 where a cell without a station may enter on the tomography alone
        recs     (str or Store): the stations: n1 = 3 (x, y, elevation [m], positive up), n2 = stations; its header key vertical says "elevation", a table that says "depth" is refused, and one without the key is taken for elevation and said
        hv       (str or Store): per station, in recs' order: n1 = 2 (site peak [Hz], nan where none; 1 inside the reference set, 0 outside)
        dem      (str or Store): the surface elevation [m], x on axis 1 and y on axis 2, any spacing, nan where none
        array    (str or Store): array-scale rows in the table's form: n1 = 7, cell -1
        mode1    (str or Store): grouped rows: n1 = 8 (f, value, sigma, type, mode, ix, iy, group); needs lines
        lines    (str or Store): the cells of each group: n1 = 3 (group, ix, iy)
        phase    (list):         the bands where the eikonal phase enters [Hz]; every band of eik when None
        group    (list):         the bands where the eikonal group enters [Hz]
        tomoerr  (dict):         band [Hz] to the tomography's relative error there, the bands where it is compared, in order
        tomodrop (list):         the bands whose tomography row is withheld [Hz]
        onephase (bool):         one phase row per agreed cell and band, the tomography's
        floorc   (float):        the relative error floor of a phase row
        flooru   (float):        the relative error of a group row
        floorh   (float):        the relative error of an H/V row with a station in the reference set
        floorh2  (float):        the same without one
        agreek   (float):        the agreement factor on the quadrature sum of the two errors
        nmin     (int):          the sources an eikonal cell needs
        chkmin   (float):        the checker recovery a hole cell's band needs
        nnz      (int):          the nearest stations whose mean elevation a hole cell takes where the DEM has no value
        psig     (float):        the relative error of a P refraction row of array; as given when None
        m1sig    (float):        the error of a mode1 row before the square root of its group's size; the row's own when None
        bandtol  (float):        within this two band frequencies are one band [Hz]

    Returns:
        (dict): out, the table, float64, n1 = 7 (f, value, sigma, type, mode, cell, depth), rows on axis 2; cellsout, the cells, n1 = 5 (ix, iy, x, y, surface), n2 = 0 when the vector holds array rows only; agreeout, per station and band n1 = 8 (c_e, s, n, c_t, checker, ratio, spread, admitted); textout, the table in the program's text form as a store of its bytes (native_uchar, n1 = its length), which text_from() turns back into the text

    Raises:
        ToolError: the refusal the command line prints
    '''
    notes = cliargs.notes(PROG)
    ins   = dict(eik=eik, eikscat=eikscat, eikhits=eikhits, eikgroup=eikgroup, tomo=tomo, checker=checker,
                 holes=holes, recs=recs, hv=hv, dem=dem, array=array, mode1=mode1, lines=lines)
    par   = par_of(phase, group, tomoerr, tomodrop, onephase, floorc, flooru, floorh, floorh2, agreek, nmin,
                   chkmin, nnz, psig, m1sig, bandtol)
    maps, xyz, hvp, hol, dz, arr, m1, lin = load(ins, par)
    res   = assemble(maps, xyz, hvp, hol, dz, arr, m1, lin, par)
    rows, cells, cnt = res['rows'], res['cells'], res['counts']
    if not rows:
        fail('no row: no cell and band carries a datum')
    call  = {k: None if v is None else cliargs.name_of(v) for k, v in ins.items()}
    call.update(phase=par['phase'], group=par['group'] or None,
                tomoerr=','.join(f'{cliargs.spell(b)}:{cliargs.spell(e)}'
                                 for b, e in par['tomo_err'].items()) or None,
                tomodrop=par['tomo_drop'] or None, onephase=par['one_phase'], floorc=par['floor_c'],
                flooru=par['floor_u'], floorh=par['floor_h'], floorh2=par['floor_h2'], agreek=par['agree_k'],
                nmin=par['nmin'], chkmin=par['chk_min'], nnz=par['nnz'], psig=par['p_sig'],
                m1sig=par['m1_sig'], bandtol=par['band_tol'])
    line  = cliargs.stamp_call(PROG, call)
    for msg in res['log']:
        notes.info(msg)
    notes.info('rows: %d: tomography phase %d at station cells and %d at hole cells, eikonal phase %d, group %d, '
               'H/V %d, array %d, grouped %d' % (len(rows), cnt['tomo'], cnt['hole'], cnt['eik'], cnt['group'],
                                                 cnt['hvsr'], cnt['array'], cnt['mode1']))
    notes.info('removed: tomodrop= withheld %d tomography rows at station cells and %d at hole cells; onephase= '
               'left out %d eikonal rows' % (cnt['drop_tomo'], cnt['drop_hole'], cnt['one_phase']))
    n_used = len({r[5] for r in rows if r[5] >= 0})
    notes.info('the vector: %d rows over %d cells, of which %d carry rows' % (len(rows), len(cells), n_used))
    keys = {'datavec_rows': str(len(rows)), 'datavec_cells': str(len(cells))}
    a    = res['agree']
    fr   = maps['freqs']
    ak   = dict(keys, datavec_bands=','.join('%g' % v for v in fr))
    return {
        'out': store.MemoryStore(np.array([r[:7] for r in rows], float),
                                 [rsf.Axis(7, 1.0, 0.0, 'f, value, sigma, type, mode, cell, depth', None),
                                  rsf.Axis(len(rows), 1.0, 0.0, 'row', None)], header=keys, history=[line]),
        'cellsout': store.MemoryStore(np.array(cells, float).reshape(-1, 5),
                                      [rsf.Axis(5, 1.0, 0.0, 'ix, iy, x, y, surface', None),
                                       rsf.Axis(len(cells), 1.0, 0.0, 'cell', None)], header=keys, history=[line]),
        'agreeout': store.MemoryStore(a, [rsf.Axis(8, 1.0, 0.0, 'c_e, s, n, c_t, checker, ratio, spread, admitted',
                                                   None),
                                          rsf.Axis(len(fr), fr[1] - fr[0] if len(fr) > 1 else 1.0, fr[0], 'band',
                                                   'Hz'),
                                          rsf.Axis(len(a), 1.0, 0.0, 'station', None)], header=ak, history=[line]),
        'textout': text_store(text_of(rows, cells, line), keys, line),
    }


def main(argv):
    try:
        opt, pos = parse_args(argv)
        pack = True if opt.get('pack', 'n').lower() in ('y', '1', 'true') else None
        out  = opt.get('out', opt.get('output'))
        if out is None and len(pos) == 1:
            out = pos.pop()
        if pos or opt.get('input'):
            fail('takes no positional input: the maps and tables are named (eik=, recs=, ...)')
        if out in (None, '-', ''):
            fail('the table is written to a named file: out=table.rsf or a positional')
        kw = args_of(opt)
        kw.update({k: opt[k] for k in INPUTS if k in opt})
        with cliargs.notes_on_stderr(PROG):
            res = run(**kw)
        line = cliargs.stamp(PROG, opt, [])
        store.write(out, res['out'], history=line, pack=pack)
        if opt.get('cellsout'):
            if not res['cellsout'].axes[1].n:
                fail('cellsout=: no cell, the vector holds array rows only')
            store.write(opt['cellsout'], res['cellsout'], history=line, pack=pack)
        if opt.get('agreeout'):
            store.write(opt['agreeout'], res['agreeout'], history=line, pack=pack)
        if opt.get('textout'):
            with open(opt['textout'], 'w') as o:
                o.write(restamp(text_from(res['textout']), line))
        return 0
    except (ToolError, OSError, rsf.RsfError) as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

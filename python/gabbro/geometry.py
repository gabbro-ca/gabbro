#!/usr/bin/env python3
# the geometry tool: station and source coordinates from a table, a line fitted through the stations, and the distances between them.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, December 2026.
# Updated January 2027.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the geometry tool.

run() is the tool: a table of stations (and one of sources) in, their
coordinates, a line fitted through the stations, every point's
distance along and across it, the source-receiver distances and a
filled trace header table out as stores held in memory, by name with
out first (ADR 0046, the amendment of 2026-12-01). main(argv) is its
command line, which the C shim (tools/geometry) execs.

A table is CSV with a header row: a name column and x, y and z
columns, named by cols= (default the first four columns in order).
With epsg= the coordinates are in that coordinate reference system
and are projected into to= (default epsg= itself, which must then be
projected) through pyproj, the optional extra gabbro[geo], by the one
most accurate transformation PROJ knows for the extent of every
position, refused where it needs a grid PROJ lacks (issue #712);
without epsg= they are taken as metres in a projected frame as they
stand, and pyproj is not imported. The line is the least-squares line
through the stations (fit=line, the principal axis of their
positions) or the line from the first station to the last
(fit=ends); along it s is measured from the first station's foot,
toward the last station, and n across it, positive to the left.
'''
import csv
import sys

import numpy as np

from . import ToolError, cliargs
from .io import rsf
from .io import store

PROG    = 'geometry'
OUTPUTS = ('srcout', 'distout', 'hdrout')
FIELDS  = ('x', 'y', 'z', 's', 'n', 'id')
FITS    = ('line', 'ends')
DISTS   = ('2d', '3d')
GEO_DOC = 'the manual section "Coordinates in another reference system"'


def fail_with(msg):
    raise ToolError(PROG, msg)


def read_table(path, cols, what):
    '''(names, x, y, z) of a CSV table with a header row, by the column names cols or the first four columns'''
    try:
        with open(path, newline='') as fh:
            rows = [r for r in csv.reader(fh) if r and any(c.strip() for c in r)]
    except OSError as e:
        fail_with(f'{what}: {cliargs.os_line(e)}')
    if len(rows) < 2:
        fail_with(f'{what} {path} holds no row under its header')
    head = [h.strip().lower() for h in rows[0]]
    if cols is None:
        if len(head) < 4:
            fail_with(f'{what} {path} has {len(head)} columns; a table needs a name, x, y and z, or cols= naming them')
        idx = [0, 1, 2, 3]
    else:
        idx = []
        for c in cols:
            if c.lower() not in head:
                fail_with(f'{what} {path} has no column {c!r}; its header names {", ".join(head)}')
            idx.append(head.index(c.lower()))
    names, xyz = [], []
    for k, r in enumerate(rows[1:], start=2):
        try:
            names.append(r[idx[0]].strip())
            xyz.append([float(r[i]) for i in idx[1:]])
        except (IndexError, ValueError):
            fail_with(f'{what} {path} line {k}: {",".join(r)!r} has no number in each of the x, y and z columns')
    if len(set(names)) != len(names):
        fail_with(f'{what} {path} names a point twice; every name must be its own')
    a = np.array(xyz, dtype='=f8')
    return names, a[:, 0], a[:, 1], a[:, 2]


def accuracy(a):
    '''PROJ's accuracy of an operation in metres as the header writes it, or None where PROJ states none'''
    return rsf._fmt(float(a)) if a is not None and a >= 0 else None


def accurate_to(a):
    '''PROJ's accuracy of an operation in words'''
    return f'accurate to {accuracy(a)} m' if accuracy(a) is not None else 'of an accuracy PROJ does not state'


def extent(src, x, y):
    '''the AreaOfInterest, in degrees, of the points (x, y) of src, or None where it cannot be had'''
    from pyproj import Transformer
    from pyproj.aoi import AreaOfInterest
    try:
        if src.is_geographic:
            lon, lat = np.asarray(x, '=f8'), np.asarray(y, '=f8')
        else:
            lon, lat = Transformer.from_crs(src, src.geodetic_crs, always_xy=True).transform(x, y)
        lon, lat = np.asarray(lon, '=f8'), np.asarray(lat, '=f8')
        ok = np.isfinite(lon) & np.isfinite(lat)
        if not ok.any():
            return None
        return AreaOfInterest(float(lon[ok].min()), float(lat[ok].min()), float(lon[ok].max()), float(lat[ok].max()))
    except Exception:
        return None


def transformation(epsg, to, x, y):
    '''
    The one transformation from epsg= into to= for every position given,
    the most accurate PROJ knows for their extent.

    Args:
        epsg (int):   the EPSG code of the coordinates
        to   (int):   the projected EPSG code to measure in; None for epsg= itself
        x    (array): the first coordinate of every position, the stations' and the sources'
        y    (array): the second

    Returns:
        (tuple): the pyproj Transformer, the EPSG code of to=, the header keys naming the transformation and
        its accuracy, and the line for stderr that says them; None without epsg=

    Raises:
        ToolError: pyproj missing, an unknown code, a geographic to=, or a most accurate transformation whose
        grid PROJ does not have
    '''
    if epsg is None:
        return None
    try:
        import warnings
        from pyproj import CRS
        from pyproj.transformer import TransformerGroup
    except ImportError:
        fail_with(f'epsg= needs pyproj, the optional extra gabbro[geo] (pip install "gabbro[geo]"); without epsg= '
                  f'the coordinates are taken as metres as they stand ({GEO_DOC})')
    try:
        src, dst = CRS.from_epsg(int(epsg)), CRS.from_epsg(int(to if to is not None else epsg))
    except Exception as e:
        fail_with(f'no coordinate reference system EPSG:{to if to is not None else epsg} in pyproj ({e}); {GEO_DOC}')
    if not dst.is_projected:
        fail_with(f'EPSG:{dst.to_epsg()} ({dst.name}) is geographic, in degrees; give to= a projected system in metres, '
                  f'a UTM zone or the national grid ({GEO_DOC})')
    pair = f'EPSG:{src.to_epsg()} ({src.name}) to EPSG:{dst.to_epsg()} ({dst.name})'
    ## pyproj warns where the best transformation is missing; that case is refused below, in words of its own
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        tg = TransformerGroup(src, dst, always_xy=True, area_of_interest=extent(src, x, y))
    if not tg.best_available:
        op    = tg.unavailable_operations[0]
        grids = [g.short_name for g in op.grids if not g.available] or ['a grid']
        have  = (f'the best this installation has is "{tg.transformers[0].description}" '
                 f'({accurate_to(tg.transformers[0].accuracy)})') if tg.transformers else \
                'this installation has no other'
        fail_with(f'{pair}: the most accurate transformation for these positions, "{op.name}" '
                  f'({accurate_to(op.accuracy)}), needs the grid {", ".join(grids)}, which PROJ does not have here, and '
                  f'{have}; fetch the grid with "pyproj sync --file {grids[0]}", or run with PROJ_NETWORK=ON to '
                  f'fetch it as it goes, and run again ({GEO_DOC})')
    if not tg.transformers:
        fail_with(f'{pair}: PROJ knows no transformation for these positions ({GEO_DOC})')
    t    = tg.transformers[0]
    acc  = accuracy(t.accuracy)
    keys = {'transformation': t.description, 'transformation_accuracy': 'unknown' if acc is None else float(t.accuracy)}
    return t, dst.to_epsg(), keys, f'{pair} by "{t.description}", {accurate_to(t.accuracy)}'


def project(x, y, tr):
    '''(x, y) through the transformation tr of transformation(); as they are without one'''
    if tr is None:
        return x, y
    px, py = tr[0].transform(x, y)
    return np.asarray(px, '=f8'), np.asarray(py, '=f8')


def fit_line(x, y, fit):
    '''the origin (the first station's foot) and the unit direction (toward the last station) of the line'''
    p = np.column_stack([x, y])
    if fit == 'ends':
        u = p[-1] - p[0]
        c = p[0]
    else:
        c = p.mean(0)
        _, _, vt = np.linalg.svd(p - c, full_matrices=False)
        u = vt[0]
        if np.dot(p[-1] - p[0], u) < 0:
            u = -u
    nu = float(np.hypot(*u))
    if nu == 0.0:
        fail_with('the stations lie on one point, and no line runs through them')
    u = u / nu
    o = c + np.dot(p[0] - c, u) * u
    return o, u


def table(names, x, y, z, o, u, p0):
    '''(fields, points): x, y, z, s along the line from the foot of p0, n across it (to the left), id (the name if a number, else its row)'''
    s = (x - p0[0]) * u[0] + (y - p0[1]) * u[1]
    n = -(x - o[0]) * u[1] + (y - o[1]) * u[0]
    try:
        ids = np.array([float(v) for v in names])
    except ValueError:
        ids = np.arange(len(names), dtype='=f8')
    return np.stack([x, y, z, s, n, ids])


def run(stations, *, src=None, cols=None, epsg=None, to=None, fit='line', dist='2d', hdr=None, skey=None,
        rkey=None, scalco=-100, scalel=-100):
    '''
    Station and source coordinates from a table, a line fitted through
    the stations, and the distances between them.

    Args:
        stations (str):        the stations' CSV table, its header row naming the columns
        src      (str):        the sources' CSV table, the same columns
        cols     (str):        the columns of name, x, y and z, comma-separated; default the first four
        epsg     (int):        the EPSG code of the tables' coordinates; default metres as they stand, no projection
        to       (int):        the projected EPSG code to measure in; default epsg=
        fit      (str):        line, the least-squares line through the stations; ends, first station to last
        dist     (str):        2d, the horizontal source-receiver distance; 3d, with the elevations
        hdr      (str or Store): a trace header table to fill (n1 = its rows, key<k> naming each, a column per trace)
        skey     (str):        the header row holding each trace's source name, a number
        rkey     (str):        the header row holding each trace's station name, a number
        scalco   (int):        the SEG-Y coordinate scalar written: negative divides, positive multiplies
        scalel   (int):        the SEG-Y elevation scalar written

    Returns:
        (dict): name to MemoryStore, out first: out the stations' table (n1 = 6: x, y, z, s, n, id; n2 = stations),
        srcout the sources' table, distout the source-receiver distances (n1 = stations, n2 = sources), hdrout the
        header table with sx, sy, gx, gy, selev, gelev, offset, scalco, scalel and counit filled

    Raises:
        ToolError: the refusal the command line prints
    '''
    note = cliargs.notes(PROG)
    call = dict(src=src, cols=None if cols is None else ','.join(cols) if not isinstance(cols, str) else cols,
                epsg=epsg, to=to, fit=fit, dist=dist, hdr=None if hdr is None else cliargs.name_of(hdr),
                skey=skey, rkey=rkey, scalco=scalco, scalel=scalel)
    if fit not in FITS:
        fail_with(f'fit={fit} is not one of {", ".join(FITS)}: line fits the stations, ends joins the first and last')
    if dist not in DISTS:
        fail_with(f'dist={dist} is not one of {", ".join(DISTS)}')
    if isinstance(cols, str):
        cols = [c.strip() for c in cols.split(',')]
    if cols is not None and len(cols) != 4:
        fail_with(f'cols= names four columns, name, x, y and z, not {len(cols)}')
    if to is not None and epsg is None:
        fail_with(f'to= projects from the system epsg= names; give epsg= too ({GEO_DOC})')
    if hdr is not None and (src is None or skey is None or rkey is None):
        fail_with('hdr= is filled from both tables: give src=, and skey= and rkey= naming the header rows that hold '
                  'each trace\'s source and station names')
    if int(scalco) == 0 or int(scalel) == 0:
        fail_with('scalco= and scalel= are SEG-Y scalars: a negative one divides, a positive one multiplies, 0 is none')

    rn, rx, ry, rz = read_table(stations, cols, 'the stations\' table')
    if len(rn) < 2:
        fail_with('a line needs two stations or more')
    if src is not None:
        sn, sx, sy, sz = read_table(src, cols, 'the sources\' table')
    ## one transformation for every position, chosen for the extent of both tables
    tr = transformation(epsg, to, np.concatenate([rx] + ([sx] if src is not None else [])),
                        np.concatenate([ry] + ([sy] if src is not None else [])))
    rx, ry = project(rx, ry, tr)
    o, u = fit_line(rx, ry, fit)
    p0   = (rx[0], ry[0])
    rt   = table(rn, rx, ry, rz, o, u, p0)
    keys = {f'key{k + 1}': f'"{v}"' for k, v in enumerate(FIELDS)}
    keys.update(line_x0=rsf._fmt(float(o[0])), line_y0=rsf._fmt(float(o[1])),
                line_ux=rsf._fmt(float(u[0])), line_uy=rsf._fmt(float(u[1])))
    tkeys = {} if tr is None else tr[2]
    if tr is not None:
        keys['epsg'] = str(tr[1])
        keys.update(tkeys)
        note.info(tr[3])
    across = float(np.abs(rt[4]).max())
    note.info(f'{len(rn)} stations on a line of {rsf._fmt(round(float(rt[3].max() - rt[3].min()), 3))} m '
              f'(fit={fit}), the farthest {rsf._fmt(round(across, 3))} m off it')
    line = cliargs.stamp_call(PROG, call, [stations])
    tax  = [rsf.Axis(6, 1, 0, 'Field', None)]
    res  = {'out': store.MemoryStore(rt.T.astype('=f8'), tax + [rsf.Axis(len(rn), 1, 0, 'Station', 'index')],
                                     history=[line], header=keys)}
    res.update(srcout=None, distout=None, hdrout=None)
    if src is None:
        return res
    sx, sy = project(sx, sy, tr)
    st = table(sn, sx, sy, sz, o, u, p0)
    res['srcout'] = store.MemoryStore(st.T.astype('=f8'), tax + [rsf.Axis(len(sn), 1, 0, 'Source', 'index')],
                                      history=[line], header=keys)
    dd = np.hypot(rx[None, :] - sx[:, None], ry[None, :] - sy[:, None])
    if dist == '3d':
        dd = np.hypot(dd, rz[None, :] - sz[:, None])
    res['distout'] = store.MemoryStore(dd.astype('=f8'), [rsf.Axis(len(rn), 1, 0, 'Station', 'index'),
                                                          rsf.Axis(len(sn), 1, 0, 'Source', 'index')],
                                       history=[line], header={'dist': f'"{dist}"', **tkeys})
    if hdr is None:
        return res
    res['hdrout'] = fill_headers(hdr, rn, rt, sn, st, skey, rkey, int(scalco), int(scalel), dist, line, tkeys)
    return res


def scaled(v, sc):
    '''v written under the SEG-Y scalar sc: a negative one divides the stored integer, so it is multiplied here'''
    return np.rint(v * (-sc if sc < 0 else 1.0 / sc)).astype('=i8')


def fill_headers(hdr, rn, rt, sn, st, skey, rkey, scalco, scalel, dist, line, extra):
    '''the header table with each trace's source and station put in by name'''
    h    = store.as_store(hdr)
    a    = np.array(h.array, dtype='=i8').reshape(-1, h.axes[0].n)    # (traces, rows)
    rows = {}
    for k in range(h.axes[0].n):
        v = h.header.get(f'key{k + 1}')
        if v is not None:
            rows[str(v).strip('"')] = k
    need = ('sx', 'sy', 'gx', 'gy', 'selev', 'gelev', 'offset', 'scalco', 'scalel', 'counit', skey, rkey)
    miss = [k for k in need if k not in rows]
    if miss:
        fail_with(f'hdr= names no row {", ".join(miss)}; a header table of convert from=segy names all of them '
                  f'(docs/specs/segy-v1.md, "The trace header, 240 bytes")')
    rid = {float(v): i for i, v in enumerate(rt[5])}
    sid = {float(v): i for i, v in enumerate(st[5])}
    ri  = [rid.get(float(v)) for v in a[:, rows[rkey]]]
    si  = [sid.get(float(v)) for v in a[:, rows[skey]]]
    bad = [k for k, (p, q) in enumerate(zip(ri, si)) if p is None or q is None]
    if bad:
        k = bad[0]
        fail_with(f'{len(bad)} of {len(ri)} traces name a station ({rkey}) or a source ({skey}) the tables do not '
                  f'hold, the first trace {k + 1} with {rkey}={a[k, rows[rkey]]} and {skey}={a[k, rows[skey]]}')
    ri, si = np.array(ri), np.array(si)
    hd  = np.hypot(rt[0, ri] - st[0, si], rt[1, ri] - st[1, si])
    if dist == '3d':
        hd = np.hypot(hd, rt[2, ri] - st[2, si])
    sgn = np.where(rt[3, ri] >= st[3, si], 1.0, -1.0)
    out = a.copy()
    out[:, rows['sx']], out[:, rows['sy']] = scaled(st[0, si], scalco), scaled(st[1, si], scalco)
    out[:, rows['gx']], out[:, rows['gy']] = scaled(rt[0, ri], scalco), scaled(rt[1, ri], scalco)
    out[:, rows['selev']], out[:, rows['gelev']] = scaled(st[2, si], scalel), scaled(rt[2, ri], scalel)
    out[:, rows['offset']] = np.rint(sgn * hd).astype('=i8')
    out[:, rows['scalco']], out[:, rows['scalel']], out[:, rows['counit']] = scalco, scalel, 1
    if np.abs(out).max() > 2 ** 31 - 1:
        fail_with(f'a coordinate under scalco={scalco} or scalel={scalel} does not fit the header\'s 32 bits; '
                  f'give a scalar that divides less (docs/specs/segy-v1.md, "The trace header, 240 bytes")')
    keys = {k: v for k, v in h.header.items() if k.startswith('key')}
    keys.update(extra)
    return store.MemoryStore(out.astype('=i4').reshape(h.shape), list(h.axes), header=keys, history=[line])


def main(argv):
    try:
        opt, pos = cliargs.parse_args(argv, fail=fail_with, doc=__doc__, tool=PROG)
        files = [opt['input']] if opt.get('input') else []
        files += pos
        out = opt.get('out', opt.get('output'))
        if out is None and len(files) > 1:
            out = files.pop()
        if len(files) != 1:
            fail_with('one stations\' table, named')
        if out in (None, '-', ''):
            fail_with('the stations\' table is written to a named file: out=st.rsf or a second positional')
        kw = {k: opt[k] for k in ('src', 'cols', 'fit', 'dist', 'hdr', 'skey', 'rkey') if k in opt}
        for k in ('epsg', 'to', 'scalco', 'scalel'):
            if k in opt:
                try:
                    kw[k] = int(opt[k])
                except ValueError:
                    fail_with(f'{k}= takes an integer, not {opt[k]!r}')
        if opt.get('hdrout') and 'hdr' not in opt:
            fail_with('hdrout= writes the header table hdr= names, filled; give hdr= too')
        for k in ('srcout', 'distout'):
            if opt.get(k) and 'src' not in opt:
                fail_with(f'{k}= needs the sources\' table, src=')
        with cliargs.notes_on_stderr(PROG):
            res = run(files[0], **kw)
        line = cliargs.stamp(PROG, opt, files)
        pack = True if opt.get('pack', 'n').lower() in ('y', '1', 'true') else None
        store.write(out, res['out'], history=line, pack=pack)
        for name in OUTPUTS:
            if opt.get(name) and res[name] is not None:
                store.write(opt[name], res[name], history=line, pack=pack)
        return 0
    except (ToolError, OSError, rsf.RsfError) as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

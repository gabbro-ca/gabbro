#!/usr/bin/env python3
# the plot suite: the three drawings, their geometry, and every refusal.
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
'''
the plot suite: the three drawings checked on their geometry (the
extents, the inverted time axis, the darkness of a known pixel),
the picture files by their bytes, and every refusal by name.
skipped out loud when matplotlib is absent, since plotting is an
optional extra by design.

    python3 -B tests/plot/test_plot.py
'''
import contextlib
import io
import os
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent
                       / 'python'))

os.environ['MPLBACKEND'] = 'Agg'

from gabbro import __version__                                # noqa: E402
from gabbro.io import rsf                                     # noqa: E402

CHECKS = 0
FAILED = 0


def check(cond, what):
    global CHECKS, FAILED
    CHECKS += 1
    if not cond:
        FAILED += 1
        print(f'FAIL: {what}')


def refuses(fn, what, needle=''):
    try:
        fn()
    except rsf.RsfError as exc:
        check(needle in str(exc),
              f'{what}: message {str(exc)!r} lacks {needle!r}')
    else:
        check(False, f'{what}: no refusal')


def main():
    try:
        import matplotlib                                     # noqa: F401
    except ImportError:
        print('test_plot: SKIPPED (matplotlib not installed; it is an '
              'optional dependency, pip install matplotlib to run '
              'this)')
        return 0
    import matplotlib.image as mpimg
    import matplotlib.pyplot as plt

    from gabbro import plot
    from gabbro.plot import cli

    with tempfile.TemporaryDirectory(prefix='gb-plot-') as td:
        tmp = Path(td)

        ## an rsf cube with labels: a single positive spike.
        cube = tmp / 'c.rsf'
        axes = (rsf.Axis(20, 0.004, 0.0, 'Time', 's'),
                rsf.Axis(10, 0.1, 1.0, 'Distance', 'km'))
        vals = np.zeros((10, 20), dtype=np.float32)
        vals[4, 10] = 1.0
        with rsf.create(cube, axes, dtype='float32', pack=True) as w:
            w.array[:] = vals
        f = rsf.open(cube)

        ## grey: extents from the axes, time down, the spike dark.
        ax = plot.grey(f)
        x0, x1 = ax.get_xlim()
        y0, y1 = ax.get_ylim()
        check((x0, x1) == (1.0, 2.0), f'grey x extent {x0} {x1}')
        check((y0, y1) == (0.08, 0.0), f'grey time axis not down: '
              f'{y0} {y1}')
        check(ax.get_ylabel() == 'Time (s)'
              and ax.get_xlabel() == 'Distance (km)',
              'grey labels wrong')
        img = ax.images[0].get_array()
        check(img.shape == (20, 10) and img[10, 4] == 1.0,
              'grey draws the transpose of the cube')
        plt.close(ax.figure)

        ## the pixel check: a saved png is dark at the spike and
        ## light away from it.
        png = tmp / 'g.png'
        ax = plot.grey(f)
        ax.figure.savefig(png, dpi=100)
        plt.close(ax.figure)
        pix = mpimg.imread(png)
        check(pix.ndim == 3 and pix.shape[0] > 50, 'png did not read')
        ## the spike sits at x=1.4, t=0.04: middle of the drawn box.
        h, w2 = pix.shape[0], pix.shape[1]
        center = pix[h // 2 - 5:h // 2 + 5,
                     w2 // 2 - 5:w2 // 2 + 5, :3].min()
        corner = pix[h // 2 - 5:h // 2 + 5, 5:15, :3].min()
        check(center < 0.3, f'spike pixel not dark: {center}')
        check(corner > 0.9, f'edge column not light: {corner}')

        ## wiggle: time inverted, one line per trace plus fills.
        ax = plot.wiggle(f, xcur=1.5)
        y0, y1 = ax.get_ylim()
        check(y0 > y1, 'wiggle time axis not down')
        check(len(ax.lines) == 10, f'{len(ax.lines)} wiggle lines')
        ax2 = plot.wiggle(f, skip=2, fill=False)
        check(len(ax2.lines) == 5, 'skip=2 drew the wrong count')
        check(len(ax2.collections) == 0, 'fill=n still filled')
        plt.close(ax.figure)
        plt.close(ax2.figure)

        ## graph: coordinate across, one curve per trace; 1-D works.
        ax = plot.graph(f)
        check(len(ax.lines) == 10, 'graph curve count wrong')
        check(ax.get_xlabel() == 'Time (s)', 'graph xlabel wrong')
        line = ax.lines[0]
        check(float(line.get_xdata()[-1]) == 0.076,
              'graph abscissa wrong')
        plt.close(ax.figure)
        ax = plot.graph(vals[0])
        check(len(ax.lines) == 1, 'bare 1-D array did not draw')
        plt.close(ax.figure)

        ## a bare array draws with default axes.
        ax = plot.grey(vals)
        check(ax.get_xlim() == (0.0, 10.0), 'bare array extent wrong')
        plt.close(ax.figure)

        ## the color scale: symmetric for signed data, zero-based for
        ## one-signed data (an envelope), per the manual.
        signed = vals - 0.5 * vals.max()
        ax = plot.grey(signed)
        lo, hi = ax.images[0].get_clim()
        check(lo == -hi and hi > 0, f'signed scale not symmetric: '
              f'{lo} {hi}')
        plt.close(ax.figure)
        ax = plot.grey(vals)
        lo, hi = ax.images[0].get_clim()
        check(lo == 0.0 and hi > 0, f'one-signed scale not zero '
              f'based: {lo} {hi}')
        plt.close(ax.figure)

        ## picks over a section (issue #507): a table of two columns,
        ## trace index and time, and one of pickphase's (its times after
        ## each event's start, from events=) land where they say
        def table(path, rows, cols=None, dtype='float32'):
            rows = np.asarray(rows, dtype=dtype)
            keys = {'pickphase_columns': cols} if cols else {}
            with rsf.create(path, (rsf.Axis(rows.shape[1], 1.0, 0.0),
                                   rsf.Axis(rows.shape[0], 1.0, 0.0)),
                            dtype=dtype, pack=True, keys=keys) as w:
                w.array[:] = rows
            return rsf.open(path)

        two = table(tmp / 'pk2.rsf', [[4, 0.04], [7, 0.012]])
        ax  = plot.grey(f, picks=two)
        seg = ax.collections[-1].get_segments()
        check(len(seg) == 2 and np.allclose(seg[0], [[1.36, 0.04], [1.44, 0.04]])
              and np.allclose(seg[1], [[1.66, 0.012], [1.74, 0.012]]),
              f'picks= bars not at their traces and times: {seg}')
        plt.close(ax.figure)
        pk = table(tmp / 'pkp.rsf', [[0, 4, 0, 0.01, 0.05], [1, 2, 0, 0.0, 0.05],
                                     [1, 3, 1, 0.02, 0.05]], 'event,station,phase,time,unc')
        ev = table(tmp / 'pkev.rsf', [[3, 0.03, 1], [5, 0.05, 2]], None, 'float64')
        ax = plot.wiggle(f, picks=pk, events=ev, picks2=two)
        bars = [c for c in ax.collections if hasattr(c, 'get_segments')]
        t0 = sorted(float(s_[0][1]) for s_ in bars[-2].get_segments())
        rings = [ln for ln in ax.lines if ln.get_marker() == 'o']
        check(np.allclose(t0, [0.04, 0.05]) and len(rings) >= 1
              and np.allclose(rings[0].get_ydata(), [0.07]),
              f'pickphase\'s picks not at start plus time: P {t0}, others '
              f'{[r.get_ydata() for r in rings]}')
        plt.close(ax.figure)
        refuses(lambda: plot.grey(f, picks=pk), 'picks after starts with no events=',
                'give events=')
        refuses(lambda: plot.grey(f, picks=table(tmp / 'pkx.rsf', [[12, 0.01]])),
                'a pick past the traces', 'row 0 names trace 12, not one of the 10 traces')
        refuses(lambda: plot.grey(f, picks=table(tmp / 'pkt.rsf', [[2, 0.5]])),
                'a pick past the times', 'row 0 is at time 0.5, outside the section')

        ## points at coordinates (graph points=): x, y and a value; and
        ## firstmotion's polout= by station from stations=, one event
        pts = table(tmp / 'pts.rsf', [[0, 0, -1], [100, 0, 1], [0, 100, 0]])
        ax  = plot.graph(None, points=pts)
        sc  = ax.collections[0]
        check(np.allclose(sc.get_offsets(), [[0, 0], [100, 0], [0, 100]])
              and np.allclose(sc.get_array(), [-1, 1, 0]) and sc.get_clim() == (-1.0, 1.0),
              f'points= not at x, y with a scale symmetric about zero: '
              f'{sc.get_offsets()} {sc.get_clim()}')
        plt.close(ax.figure)
        sta = table(tmp / 'sta.rsf', [[10, 20, 0], [30, 40, 0], [50, 60, 0]])
        with rsf.create(tmp / 'pol.rsf', (rsf.Axis(4, 1.0, 0.0), rsf.Axis(4, 1.0, 0.0)),
                        dtype='float64', pack=True,
                        keys={'firstmotion_polcolumns': 'event,station,motion,ratio'}) as w:
            w.array[:] = np.array([[0, 0, 1, 5], [0, 2, -1, 4], [1, 1, 1, 9], [1, 2, 1, 3]], '=f8')
        pol = rsf.open(tmp / 'pol.rsf')
        ax  = plot.graph(None, points=pol, stations=sta, color='motion', event=0)
        sc  = ax.collections[0]
        check(np.allclose(sc.get_offsets(), [[10, 20], [50, 60]]) and np.allclose(sc.get_array(), [1, -1]),
              f'polout= event 0 not at its stations\' x, y: {sc.get_offsets()} {sc.get_array()}')
        plt.close(ax.figure)
        ax = plot.graph(None, points=pol, stations=sta, color='motion', event=1)
        check(ax.collections[0].get_clim() == (-1.0, 1.0),
              'a value of one sign only, all 1, not scaled symmetric about zero')
        plt.close(ax.figure)
        refuses(lambda: plot.graph(None, points=pol, stations=sta, color='motion'),
                'several events and no event=', 'name one with event=')
        refuses(lambda: plot.graph(None, points=pol, color='motion', event=0),
                'stations by index and no stations=', 'give stations=')
        refuses(lambda: plot.graph(None, points=pol, stations=sta, color='nosuch', event=0),
                'a color= column it lacks', 'has no column named nosuch')

        ## refusals by name.
        refuses(lambda: plot.grey(np.zeros((3, 4, 5))), '3 live axes',
                'window')
        refuses(lambda: plot.grey(f, clip=0.0), 'clip zero', 'clip=')
        refuses(lambda: plot.grey(f, clip=1.5), 'clip above 1', 'clip=')
        refuses(lambda: plot.wiggle(f, skip=0), 'skip zero', 'skip=')

        ## the cli: files written by extension, refusals to stderr.
        def run(*argv):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = cli.main(list(argv))
            return rc, err.getvalue()

        for suffix in ('png', 'pdf', 'svg'):
            out = tmp / f'o.{suffix}'
            rc, err = run('grey', str(cube), f'out={out}')
            check(rc == 0 and out.stat().st_size > 500,
                  f'cli {suffix}: rc={rc} {err.strip()!r}')
        rc, err = run('wiggle', str(cube), f'out={tmp / "w.png"}',
                      'xcur=2', 'skip=2', 'fill=n', 'title=t')
        check(rc == 0, f'cli wiggle rc={rc} {err.strip()!r}')
        rc, err = run('graph', str(cube), str(tmp / 'p.pdf'))
        check(rc == 0 and (tmp / 'p.pdf').exists(),
              'positional output did not land')
        rc, err = run('graph', f'points={tmp / "pol.rsf"}', f'stations={tmp / "sta.rsf"}',
                      'color=motion', 'event=0', f'out={tmp / "map.png"}')
        check(rc == 0 and (tmp / 'map.png').stat().st_size > 500,
              f'graph points= alone: rc={rc} {err.strip()!r}')
        rc, err = run('grey', str(cube), f'picks={tmp / "pkp.rsf"}', f'events={tmp / "pkev.rsf"}',
                      f'out={tmp / "pk.png"}')
        check(rc == 0 and (tmp / 'pk.png').stat().st_size > 500,
              f'grey picks= events=: rc={rc} {err.strip()!r}')
        rc, err = run('grey', str(cube), f'points={tmp / "pol.rsf"}', f'out={tmp / "no.png"}')
        check(rc == 1 and 'points= is not a parameter of grey' in err, f'grey points=: {err.strip()!r}')

        ## a picture drawn twice is the same bytes in every format, a
        ## second apart or more: a pdf and an svg carry no date, and
        ## an svg's ids are not salted at random. gb repro compares a
        ## figure byte for byte, so one that differed on every run was
        ## reported as not reproduced.
        first = {}
        for suffix in ('png', 'pdf', 'svg'):
            out = tmp / f'twice.{suffix}'
            rc, err = run('grey', str(cube), f'out={out}', 'title=t')
            first[suffix] = out.read_bytes() if rc == 0 else None
        time.sleep(1.1)
        for suffix in ('png', 'pdf', 'svg'):
            out = tmp / f'twice.{suffix}'
            rc, err = run('grey', str(cube), f'out={out}', 'title=t')
            check(rc == 0 and first[suffix] is not None
                  and out.read_bytes() == first[suffix],
                  f'cli {suffix}: two writes a second apart differ')
        check(b'CreationDate' not in first['pdf'],
              'the pdf carries a creation date')
        check(b'<dc:date>' not in first['svg'],
              'the svg carries a date')

        rc, err = run('grey', str(cube))
        check(rc == 1 and 'picture file is the product' in err,
              f'missing out: {err.strip()!r}')
        rc, err = run('grey', str(cube), 'out=o.tiff')
        check(rc == 1 and '.png' in err,
              f'unknown extension: {err.strip()!r}')
        rc, err = run('grey', str(tmp / 'no.rsf'), 'out=o.png')
        check(rc == 1 and 'no such file' in err,
              f'missing input: {err.strip()!r}')

        ## an input that is a folder, or a file we may not read, is
        ## one line naming it and the reason (issue #395).
        adir, noread = tmp / 'adir', tmp / 'noread.rsf'
        adir.mkdir()
        noread.write_bytes(b'x')
        noread.chmod(0)
        cases = [(adir, 'is a folder')]
        if not os.access(noread, os.R_OK):
            cases.append((noread, 'permission denied'))
        for tool in ('grey', 'graph', 'wiggle'):
            for src, why in cases:
                try:
                    rc, err = run(tool, str(src), f'out={tmp / "never.png"}')
                except Exception as exc:
                    rc, err = 2, f'{type(exc).__name__}: {exc}'
                said = err.strip().splitlines()
                check(rc == 1 and said == [f'{tool}: {src}: {why}'],
                      f'{tool}, {src.name}: rc={rc}, stderr={err.strip()!r}')
        noread.chmod(0o600)

        ## one NaN or inf must not collapse the scale: it is left out
        ## of the quantile and the sign test and counted on stderr
        ## (the 2026-09-26 review, F9).
        nan_vals = (np.sin(np.arange(200)) * 1e-6).astype(np.float32)
        nan_vals = nan_vals.reshape(4, 50)
        nan_vals[1, 7] = np.nan
        nan_vals[2, 9] = np.inf

        class Cube:
            axes  = (rsf.Axis(50, 0.004, 0.0, 'Time', 's'),
                     rsf.Axis(4, 10.0, 0.0, 'Offset', 'm'))
            array = nan_vals

        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            ax = plot.grey(Cube())
        lo, hi = ax.images[0].get_clim()
        check(hi < 2e-6 and lo == -hi,
              f'a NaN collapsed the grey scale: clim=({lo}, {hi})')
        check('2 of 200' in err.getvalue(),
              f'the NaN count was not reported: {err.getvalue()!r}')
        plt.close(ax.figure)

        ## the shared grammar (gabbro.cliargs): --key value, --key=value,
        ## key=value, -i and -o, and a bool taking no value, bound as
        ## the C front end binds them, for the plot tools and the
        ## passive ones alike (the 2026-09-26 review, U13); and the
        ## stamp with the C tools' skip list, so pack= and binary=
        ## never reach the history line (U20).
        from gabbro import cliargs
        from gabbro.passive import pickdisp, raytomo
        opt, pos = cli.parse_args(['--clip', '0.9', '--fill', 'x.rsf',
                                   'out=a.png', '--title=t u', '-o', 'b.png'])
        check(opt == {'clip': '0.9', 'fill': 'y', 'out': 'a.png',
                      'title': 't u', 'output': 'b.png'}
              and pos == ['x.rsf'], f'plot grammar: {opt} {pos}')
        refuses(lambda: cli.parse_args(['--nosuch', '1']),
                'plot unknown option', 'unknown option')
        opt, pos = pickdisp.parse_args(['recs=r.rsf', '--fmin', '1',
                                        '--fmax=6', 'c.rsf', 'out=cv.rsf'])
        check(opt.get('fmin') == '1' and opt.get('fmax') == '6'
              and opt.get('recs') == 'r.rsf' and pos == ['c.rsf'],
              f'pickdisp grammar: {opt} {pos}')
        opt, pos = raytomo.parse_args(['--nx', '2', 'ny=1', '--pack',
                                       'cur.rsf'])
        check(opt.get('nx') == '2' and opt.get('pack') == 'y'
              and pos == ['cur.rsf'], f'raytomo grammar: {opt} {pos}')
        ver = os.environ.get('GB_TOOL_VERSION', __version__)
        line = pickdisp.stamp({'recs': 'r.rsf', 'fmin': '1', 'pack': 'y',
                               'binary': 'beside', 'out': 'cv.rsf',
                               'input': 'c.rsf', 'tier': 'a=b'}, ['c.rsf'])
        check(line == f'# pickdisp {ver} recs:r.rsf fmin:1 tier:a:b < c.rsf',
              f'pickdisp stamp: {line!r}')
        check(raytomo.stamp({'nx': '2', 'pack': 'y'}, ['-'])
              == f'# raytomo {ver} nx:2 < -', 'raytomo stamp')
        check(cliargs.STAMP_SKIP == {'input', 'output', 'out', 'pack',
                                     'binary'}, 'the stamp skip list')

    print(f'test_plot: {CHECKS} checks, {FAILED} failed')
    return 1 if FAILED else 0


if __name__ == '__main__':
    sys.exit(main())

# a real array: two minutes of ambient noise on 994 stations over a mine.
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
a real array: two minutes of ambient noise on 994 stations over a mine.

Two minutes of the Kylylahti ambient recordings, an openly licensed
survey of 994 vertical geophones on 19 lines over a mine in eastern
Finland. The record is cut from the published files and is not in the
repository: GB_EXAMPLE_DATA names the directory holding it, and
make_excerpt.py makes it (README.md says from what). The stations'
positions and the outlines of two roads and the mine's fence are the
tables beside this file. The flow does four things with the record: a
first look (the rms of every station on the map, and spectra), a
vehicle followed along a road by the time each roadside station is
loudest, a beam of the whole array at 3 to 5 Hz, and the
cross-correlation of one receiver line with its first station.

    gb plan --tree
    gb run
    python3 check.py
'''
import csv
import os
from pathlib import Path

from gabbro import tools as T
from gabbro.flow import FlowError, Task

## the example check skips this example when one of these is unset
NEEDS_ENV = ('GB_EXAMPLE_DATA',)  # the directory holding the record
DATA_VAR  = NEEDS_ENV[0]

## every number the example depends on; check.py, make_excerpt.py and
## make_tables.py read them here
CFG = {
    'gather'        : 'gather_228.02.mat',     # the hour, as published
    'gather_sha256' : ('19f455a16597049aa232c38f5893e6ce'
                       '678fd8d0eb3d6ade78d564ba3e3abd6c'),
    'coords_sha256' : ('5caac69ea6becd5c82d79261ede816b1'
                       'a1335ea2e463e2b0dacb37f09cbd1ac7'),
    'dataset'  : 'gather',                     # the matrix in the hour
    'nhour'    : 900000,                       # samples of the hour
    'record'   : 'kylylahti_228_02_0249.rsf',  # the excerpt
    'sha256'   : ('d9afc15887a2ef0800ec8ce455d5bab1'
                  'd015f30e9ccc3df9911a56709f290ab9'),  # its sha256
    'stations' : 'stations.csv',               # peg, line, x, y
    'outlines' : 'outlines.csv',               # the roads and the fence
    'tables'   : {'stations.csv': ('198416d64b521e11b638b0fb3f8ecf75'
                                   '775f2874334e31443fb32c1b8366b85c'),
                  'outlines.csv': ('e30f18319b38fbbacf730af21d603f30'
                                   '0525a26bd9b18d3936c7453d3bb862be')},
    'epoch'    : '2016-08-15T02:49:00Z',       # the record's first sample
    't0'       : 2640.0,                       # [s] its start in the hour
    'nt'       : 30000,                        # samples per trace, 120 s
    'dt'       : 0.004,                        # [s] sample interval
    'ntr'      : 994,                          # stations, one trace each
    'nlive'    : 985,                          # traces not zero throughout
    'dead'     : ('118', '147', '337', '341', '827', '912', '1554',
                  '1635', '1817'),             # the pegs of the others
    ## the first look
    'win'      : 2500,                         # samples per window, 10 s
    'flo'      : 10.0,                         # [Hz] the band holding
    'fhi'      : 90.0,                         # [Hz] most of the power
    'fmin'     : 1.0,                          # [Hz] lowest frequency drawn
    'fence'    : 'mine_fence',                 # the outline of the mine
    'reach'    : 250.0,                        # [m] near the mine or a road
    ## the vehicle
    'road'     : 'road_2',                     # the road it is on
    'cross'    : 'road_1',                     # the road that one crosses
    'vlo'      : 8.0,                          # [Hz] band of its noise
    'vhi'      : 30.0,                         # [Hz]
    'order'    : 4,                            # bandpass order, both corners
    'rect'     : 500,                          # envelope smoothing, 2 s
    'side'     : 60.0,                         # [m] a roadside station
    ## the beam
    'blo'      : 3.0,                          # [Hz] its band
    'bhi'      : 5.0,                          # [Hz]
    'pmax'     : 1.0e-3,                       # [s/m] slowness, each way
    'np'       : 41,                           # slownesses each way
    'dring'    : 0.05e-3,                      # [s/m] width of a ring
    ## the correlation
    'line'     : 16,                           # the receiver line
    'clo'      : 4.0,                          # [Hz] its band
    'chi'      : 12.0,                         # [Hz]
    'cwin'     : 5000,                         # samples per window, 20 s
    'maxlag'   : 500,                          # lags each way, 2 s
    'vscan'    : (1500.0, 4000.0, 25.0),       # [m/s] speeds tried
    ## the figures
    'clip'     : 0.99,                         # quantile the images clip at
    'size'     : [8.0, 6.0],                   # [in] figure width and height
    'dpi'      : 100,                          # [dots/in] figure resolution
}


def record_path(c):
    '''where the record is: GB_EXAMPLE_DATA, or a refusal that says so.'''
    root = os.environ.get(DATA_VAR)
    if not root:
        raise FlowError(f'this example reads a record that is not in the '
                        f'repository: set {DATA_VAR} to the directory '
                        f'holding {c["record"]} (README.md says how to '
                        f'make it)')
    return str(Path(root) / c['record'])


## ---- the geometry tables, and distances on them ----------------------

def stations(path):
    '''the station table: (pegs, lines, xy), in the order of the
    record's traces.

    Args:
        path : stations.csv

    Returns:
        list of str, numpy array of int, numpy array [stations, 2] in m
    '''
    import numpy as np

    with open(path, newline='') as fp:
        rows = list(csv.DictReader(fp))
    return ([r['peg'] for r in rows],
            np.array([int(r['line']) for r in rows]),
            np.array([[float(r['x']), float(r['y'])] for r in rows]))


def outlines(path):
    '''the outlines: {name: numpy array [points, 2] in m}.'''
    import numpy as np

    out = {}
    with open(path, newline='') as fp:
        for r in csv.DictReader(fp):
            out.setdefault(r['name'], []).append([float(r['x']),
                                                  float(r['y'])])
    return {k: np.array(v) for k, v in out.items()}


def along(line, pts):
    '''where points are against an outline: the distance along it of
    the nearest point on it, and the distance to that point.

    Args:
        line : [points, 2] the outline, in m
        pts  : [n, 2] the points, in m

    Returns:
        ([m] distance along the outline, [m] distance to it), each [n]
    '''
    import numpy as np

    seg  = np.diff(line, axis=0)
    slen = np.hypot(seg[:, 0], seg[:, 1])
    cum  = np.concatenate([[0.0], np.cumsum(slen)])
    best = np.full(len(pts), np.inf)
    arc  = np.zeros(len(pts))
    for k in np.flatnonzero(slen > 0):
        t  = np.clip(((pts - line[k]) @ seg[k]) / slen[k] ** 2, 0.0, 1.0)
        d  = pts - (line[k] + t[:, None] * seg[k])
        d  = np.hypot(d[:, 0], d[:, 1])
        up = d < best
        best[up] = d[up]
        arc[up]  = cum[k] + t[up] * slen[k]
    return arc, best


def crossing(line, other):
    '''[m] the distance along one outline at which it comes nearest
    another: where two roads cross.'''
    import numpy as np

    seg  = np.diff(line, axis=0)
    slen = np.hypot(seg[:, 0], seg[:, 1])
    ## the outline sampled every metre, each sample's distance to the other
    cum  = np.concatenate([[0.0], np.cumsum(slen)])
    s    = np.arange(0.0, cum[-1], 1.0)
    k    = np.clip(np.searchsorted(cum, s, side='right') - 1, 0,
                   len(seg) - 1)
    pts  = line[k] + ((s - cum[k]) / np.maximum(slen[k], 1e-9))[:, None] \
        * seg[k]
    return float(s[np.argmin(along(other, pts)[1])])


## ---- what the outputs are measured by ----------------------------------

def vehicle(tpeak, arc, dist, live, c, start):
    '''the vehicle's speed along the road, from the roadside stations
    past where the roads cross: a line through the time each is
    loudest against its distance along the road.

    Args:
        tpeak : [s] time of each station's largest smoothed envelope
        arc   : [m] each station's distance along the road
        dist  : [m] each station's distance to the road
        live  : which stations recorded
        c     : CFG
        start : [m] where along the road the other one crosses

    Returns:
        (speed [m/s], R squared, stations used, [m] rms misfit)
    '''
    import numpy as np

    use  = np.flatnonzero((dist < c['side']) & live & (arc > start))
    fit  = np.polyfit(tpeak[use], arc[use], 1)
    res  = arc[use] - np.polyval(fit, tpeak[use])
    r2   = 1.0 - res.var() / arc[use].var()
    return float(fit[0]), float(r2), use, float(res.std())


def ring(panel, p, c):
    '''the ring of a slowness panel: the radius whose mean is largest.

    Args:
        panel : [py, px] the beam
        p     : [s/m] the slowness of each row and column
        c     : CFG

    Returns:
        ([s/m] radius, its mean over the panel's median, the profile's
        radii, the profile over the panel's median)
    '''
    import numpy as np

    px, py = np.meshgrid(p, p)
    rad    = np.hypot(px, py)
    w      = c['dring']
    radii  = np.arange(w, c['pmax'] - w / 2, w)
    prof   = np.array([panel[(rad >= r - w / 2) & (rad < r + w / 2)].mean()
                       for r in radii]) / np.median(panel)
    k      = int(np.argmax(prof))
    return float(radii[k]), float(prof[k]), radii, prof


def moveout(cc, lag, off, use, c):
    '''the speed at which the correlation's energy moves out along the
    line: the one whose line lag = -offset / speed collects the most
    envelope over the stations used; and how much more that line
    collects than its mirror image, lag = +offset / speed.

    Args:
        cc  : [stations, lags] the correlation, each trace scaled
        lag : [s] the lags
        off : [m] each station's distance from the first
        use : the stations to stack over
        c   : CFG

    Returns:
        (speed [m/s], the mean envelope along its line over the mean
        along the mirror line)
    '''
    import numpy as np

    ## the envelope: the magnitude of the analytic signal
    n    = cc.shape[1]
    spec = np.fft.fft(cc, axis=1)
    h    = np.zeros(n)
    h[0] = 1.0
    h[1:(n + 1) // 2] = 2.0
    if n % 2 == 0:
        h[n // 2] = 1.0
    env  = np.abs(np.fft.ifft(spec * h, axis=1))

    def collect(sign, v):
        at = np.rint((sign * off[use] / v - lag[0])
                     / (lag[1] - lag[0])).astype(int)
        ok = (at >= 0) & (at < n)
        return env[use[ok], at[ok]].mean()

    lo, hi, step = c['vscan']
    speeds = np.arange(lo, hi + step / 2, step)
    v      = float(speeds[int(np.argmax([collect(-1, v) for v in speeds]))])
    return v, float(collect(-1, v) / collect(+1, v))


## ---- python actions ----------------------------------------------------

def write_recs(inputs, output, params):
    '''the stations' positions as beamsteer reads them: n1 = 2 (x then
    y, in metres), n2 = stations, double.

    Args:
        inputs : [stations.csv]
        output : the rsf file to write, packed
        params : none read

    Returns:
        None; the table is written at output
    '''
    import gabbro

    _, _, xy = stations(inputs[0])
    out = gabbro.create(output, [gabbro.Axis(n=2),
                                 gabbro.Axis(n=len(xy), label='Station')],
                        dtype='float64', pack=True)
    out.array[:] = xy
    out.close()


def _map(ax, xy, lines, cen):
    '''the roads and the fence on a map in km from the array's centre.'''
    for name, line in lines.items():
        ax.plot((line[:, 0] - cen[0]) / 1e3, (line[:, 1] - cen[1]) / 1e3,
                color='red' if 'fence' in name else 'black', linewidth=1)
    ax.set_xlim((xy[:, 0].min() - cen[0]) / 1e3 - 0.3,
                (xy[:, 0].max() - cen[0]) / 1e3 + 0.3)
    ax.set_ylim((xy[:, 1].min() - cen[1]) / 1e3 - 0.3,
                (xy[:, 1].max() - cen[1]) / 1e3 + 0.3)
    ax.set_aspect('equal')
    ax.set_xlabel('East of the array\'s centre (km)')
    ax.set_ylabel('North (km)')


def draw_map(inputs, output, params):
    '''the rms of every station on the map, the roads and the fence.

    Args:
        inputs : [rms of each trace, stations.csv, outlines.csv]
        output : the png to write
        params : size, dpi

    Returns:
        None; the png is written at output
    '''
    import numpy as np
    import gabbro
    from matplotlib.figure import Figure

    rms       = np.asarray(gabbro.open(inputs[0]).array,
                           dtype=np.float64).ravel()
    _, _, xy  = stations(inputs[1])
    lines     = outlines(inputs[2])
    live      = rms > 0
    cen       = xy.mean(axis=0)
    level     = 20 * np.log10(rms[live] / np.median(rms[live]))

    fig = Figure(figsize=params['size'], dpi=params['dpi'])
    ax  = fig.subplots()
    _map(ax, xy, lines, cen)
    sc  = ax.scatter((xy[live, 0] - cen[0]) / 1e3,
                     (xy[live, 1] - cen[1]) / 1e3, c=level, s=9,
                     cmap='viridis', vmin=-10, vmax=30)
    ax.scatter((xy[~live, 0] - cen[0]) / 1e3, (xy[~live, 1] - cen[1]) / 1e3,
               marker='x', color='red', s=25, label='no record')
    fig.colorbar(sc, ax=ax, label='rms over the median station (dB)')
    ax.set_title('two minutes of noise: the rms of each station')
    ax.legend(loc='lower left')
    fig.tight_layout()
    fig.savefig(output, format='png')


def groups(xy, lines, c):
    '''which stations are near the mine, near a road and not the mine,
    and near neither: three boolean arrays.'''
    import numpy as np

    mine = along(lines[c['fence']], xy)[1] < c['reach']
    road = np.minimum(along(lines[c['road']], xy)[1],
                      along(lines[c['cross']], xy)[1]) < c['reach']
    return mine, road & ~mine, ~road & ~mine


def draw_spectra(inputs, output, params):
    '''the median spectrum of the stations near the mine, near a road,
    and of the rest.

    Args:
        inputs : [psd of every window of every trace, stations.csv,
                 outlines.csv]
        output : the png to write
        params : CFG

    Returns:
        None; the png is written at output
    '''
    import numpy as np
    import gabbro
    from matplotlib.figure import Figure

    c    = params
    f    = gabbro.open(inputs[0])
    arr  = np.asarray(f.array, dtype=np.float64)       # window, trace, freq
    a1   = f.axes[0]
    freq = a1.o + a1.d * np.arange(a1.n)
    _, _, xy = stations(inputs[1])
    live = arr.max(axis=(0, 2)) > 0
    show = freq >= c['fmin']

    fig = Figure(figsize=c['size'], dpi=c['dpi'])
    ax  = fig.subplots()
    ax.axvspan(c['flo'], c['fhi'], color='0.9',
               label=f'{c["flo"]:g} to {c["fhi"]:g} Hz')
    for sel, name, color in zip(groups(xy, outlines(inputs[2]), c),
                                ('the mine', 'a road', 'neither'),
                                ('red', 'black', '0.5')):
        med = np.median(arr[:, sel & live], axis=(0, 1))
        ax.plot(freq[show], med[show], color=color,
                label=f'within {c["reach"]:g} m of {name}: '
                      f'{int((sel & live).sum())} stations')
    ax.set_xscale('log')
    ax.set_yscale('log')
    ax.set_xlabel('Frequency (Hz)')
    ax.set_ylabel('power per Hz, median over stations and windows')
    ax.legend(loc='lower left')
    fig.tight_layout()
    fig.savefig(output, format='png')


def draw_track(inputs, output, params):
    '''the roadside stations' envelopes against time, in order along
    the road, and the line through the times they are loudest.

    Args:
        inputs : [smoothed envelope of every trace, the time of each
                 trace's largest value, stations.csv, outlines.csv]
        output : the png to write
        params : CFG

    Returns:
        None; the png is written at output
    '''
    import numpy as np
    import gabbro
    from matplotlib.figure import Figure

    c     = params
    f     = gabbro.open(inputs[0])
    env   = np.asarray(f.array, dtype=np.float64)       # trace, sample
    a1    = f.axes[0]
    tpeak = np.asarray(gabbro.open(inputs[1]).array,
                       dtype=np.float64).ravel()
    _, _, xy  = stations(inputs[2])
    lines     = outlines(inputs[3])
    arc, dist = along(lines[c['road']], xy)
    start     = crossing(lines[c['road']], lines[c['cross']])
    live      = env.max(axis=1) > 0
    v, r2, use, _ = vehicle(tpeak, arc, dist, live, c, start)

    side  = np.flatnonzero((dist < c['side']) & live)
    side  = side[np.argsort(arc[side])]
    img   = env[side] / env[side].max(axis=1, keepdims=True)
    fig   = Figure(figsize=c['size'], dpi=c['dpi'])
    ax    = fig.subplots()
    ax.pcolormesh(a1.o + a1.d * np.arange(a1.n)[::25], arc[side] / 1e3,
                  img[:, ::25], cmap='gray_r', shading='nearest')
    ax.plot(tpeak[use], arc[use] / 1e3, 'o', color='red', markersize=4,
            label='loudest, past the crossing')
    tt = np.array([tpeak[use].min(), tpeak[use].max()])
    fit = np.polyfit(tpeak[use], arc[use], 1)
    ax.plot(tt, np.polyval(fit, tt) / 1e3, color='red', linewidth=1,
            label=f'{v:.1f} m/s')
    ax.axhline(start / 1e3, color='black', linestyle='--', linewidth=1,
               label='where the roads cross')
    ax.set_xlabel('Time (s)')
    ax.set_ylabel('Distance along the road (km)')
    ax.set_title(f'{c["vlo"]:g} to {c["vhi"]:g} Hz envelope of the '
                 f'stations within {c["side"]:g} m of the road')
    ax.legend(loc='upper left')
    fig.tight_layout()
    fig.savefig(output, format='png')


def draw_beam(inputs, output, params):
    '''the beam's slowness panel, the ring marked.

    Args:
        inputs : [the stacked beam], an rsf path
        output : the png to write
        params : CFG

    Returns:
        None; the png is written at output
    '''
    import numpy as np
    import gabbro
    from matplotlib.figure import Figure

    c     = params
    f     = gabbro.open(inputs[0])
    a1    = f.axes[0]
    p     = a1.o + a1.d * np.arange(a1.n)
    panel = np.asarray(f.array, dtype=np.float64).reshape(a1.n, a1.n)
    r, _, _, _ = ring(panel, p, c)

    fig = Figure(figsize=c['size'], dpi=c['dpi'])
    ax  = fig.subplots()
    im  = ax.pcolormesh(p * 1e3, p * 1e3, panel, cmap='viridis',
                        shading='nearest')
    th  = np.linspace(0, 2 * np.pi, 181)
    ax.plot(r * 1e3 * np.cos(th), r * 1e3 * np.sin(th), color='white',
            linestyle='--', linewidth=1,
            label=f'{r * 1e3:.2f} s/km: {1 / r / 1e3:.2f} km/s')
    ax.set_aspect('equal')
    ax.set_xlabel('Slowness to the east (s/km)')
    ax.set_ylabel('Slowness to the north (s/km)')
    ax.set_title(f'the beam of the array, {c["blo"]:g} to {c["bhi"]:g} Hz, '
                 f'along propagation')
    fig.colorbar(im, ax=ax, label='semblance')
    ax.legend(loc='lower right')
    fig.tight_layout()
    fig.savefig(output, format='png')


def line_of(c, path):
    '''the traces of the correlation's line: (first trace, count).'''
    import numpy as np

    _, lines, _ = stations(path)
    idx = np.flatnonzero(lines == c['line'])
    return int(idx[0]), int(idx.size)


def draw_corr(inputs, output, params):
    '''the correlation of the line with its first station, the moveout
    and the road marked.

    Args:
        inputs : [the stacked correlation, stations.csv, outlines.csv]
        output : the png to write
        params : CFG

    Returns:
        None; the png is written at output
    '''
    import numpy as np
    import gabbro
    from matplotlib.figure import Figure

    c    = params
    f    = gabbro.open(inputs[0])
    a1   = f.axes[0]
    lag  = a1.o + a1.d * np.arange(a1.n)
    cc   = np.asarray(f.array, dtype=np.float64).reshape(-1, a1.n)
    first, count = line_of(c, inputs[1])
    _, _, xy = stations(inputs[1])
    xy   = xy[first:first + count]
    off  = np.hypot(*(xy - xy[0]).T)
    road = int(np.argmin(along(outlines(inputs[2])[c['road']], xy)[1]))
    live = np.abs(cc).max(axis=1) > 0
    cc   = cc / np.maximum(np.abs(cc).max(axis=1, keepdims=True), 1e-30)
    use  = np.flatnonzero(live & (np.arange(count) > 0)
                          & (np.arange(count) < road))
    v, _ = moveout(cc, lag, off, use, c)

    fig = Figure(figsize=c['size'], dpi=c['dpi'])
    ax  = fig.subplots()
    ax.pcolormesh(off / 1e3, lag, cc.T, cmap='gray', vmin=-0.7, vmax=0.7,
                  shading='nearest')
    ax.plot(off[:road + 1] / 1e3, -off[:road + 1] / v, color='red',
            linewidth=1, label=f'{v / 1e3:.2f} km/s toward the first '
                               f'station')
    ax.axvline(off[road] / 1e3, color='black', linestyle='--', linewidth=1,
               label='where the road crosses the line')
    ax.set_ylim(lag[-1], lag[0])
    ax.set_xlabel('Distance from the first station (km)')
    ax.set_ylabel('Lag (s)')
    ax.set_title(f'line {c["line"]} against its first station, '
                 f'{c["clo"]:g} to {c["chi"]:g} Hz')
    ax.legend(loc='lower left')
    fig.tight_layout()
    fig.savefig(output, format='png')


def build(f):
    '''declare the record's tasks.

    Args:
        f : the flow

    Returns:
        None
    '''
    c    = CFG
    rec  = f.fetch(record_path(c))
    sta  = f.fetch(c['stations'], trust=False)
    out  = f.fetch(c['outlines'], trust=False)
    cut  = [T.segment(len=c['win'], hop=c['win']), T.transp(plane=23)]
    band = {'nlo': c['order'], 'nhi': c['order']}
    look = {'size': c['size'], 'dpi': c['dpi']}
    ## what the actions read of CFG: its numbers and outline names. a
    ## file's name among a task's parameters would make that task the
    ## file's writer, so the tables reach an action as inputs only
    pars = {k: v for k, v in c.items()
            if k not in ('gather', 'record', 'stations', 'outlines',
                         'tables')}

    ## a first look: the rms of each station, and its spectra
    rms  = f.run('rms.rsf', inputs=[rec], pipeline=[
        T.stack(axis=1, op='rms')])
    psd  = f.run('psd.rsf', inputs=[rec], pipeline=cut + [T.psd()])
    png1 = f.add(Task(name='draw-map', tool='py',
                      inputs=[rms.output, sta, out], output='map.png',
                      action=draw_map, params=look))
    png2 = f.add(Task(name='draw-spectra', tool='py',
                      inputs=[psd.output, sta, out], output='spectra.png',
                      action=draw_spectra, params=pars))
    f.result('look', [rms, psd, png1, png2])

    ## a vehicle on the road: when each station is loudest
    env  = f.run('envelope.rsf', inputs=[rec], pipeline=[
        T.bandpass(flo=c['vlo'], fhi=c['vhi'], **band), T.envelope(),
        T.smooth(rect1=c['rect'])])
    tpk  = f.run('tpeak.rsf', inputs=[env], pipeline=[
        T.stack(axis=1, op='argmax')])
    png3 = f.add(Task(name='draw-track', tool='py',
                      inputs=[env.output, tpk.output, sta, out],
                      output='track.png', action=draw_track,
                      params=pars))
    f.result('vehicle', [env, tpk, png3])

    ## the beam of the array: windows, each trace scaled, then steered
    recs = f.add(Task(name='recs', tool='py', inputs=[sta],
                      output='recs.rsf', action=write_recs, params={}))
    bwin = f.run('beamwin.rsf', inputs=[rec], pipeline=[
        T.bandpass(flo=c['blo'], fhi=c['bhi'], **band)] + cut + [
        T.scale(axis=1)])
    beam = f.run('beam.rsf', inputs=[bwin, recs], pipeline=[
        T.beamsteer(recs=recs.output, pmax=c['pmax'], np=c['np'],
                    fmin=c['blo'], fmax=c['bhi'], stack=True)])
    png4 = f.add(Task(name='draw-beam', tool='py', inputs=[beam.output],
                      output='beam.png', action=draw_beam, params=pars))
    f.result('beam', [beam, png4])

    ## one line against its first station
    first, count = line_of(c, sta)
    lwin = f.run('linewin.rsf', inputs=[rec], pipeline=[
        T.window(f2=first, n2=count),
        T.bandpass(flo=c['clo'], fhi=c['chi'], **band),
        T.segment(len=c['cwin'], hop=c['cwin']), T.transp(plane=23),
        T.scale(axis=1)])
    src  = f.run('source.rsf', inputs=[lwin], pipeline=[
        T.window(n2=1), T.spray(axis=2, n=count)])
    corr = f.run('corr.rsf', inputs=[lwin, src], pipeline=[
        T.correlate(maxlag=c['maxlag']), T.stack(axis=3)])
    png5 = f.add(Task(name='draw-corr', tool='py',
                      inputs=[corr.output, sta, out], output='corr.png',
                      action=draw_corr, params=pars))
    f.result('line', [corr, png5])

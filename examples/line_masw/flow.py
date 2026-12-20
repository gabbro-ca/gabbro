# a synthetic 2D line of shots and nodes taken from SEG-Y to a Vs section and FWI-ready data.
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
a synthetic 2D line of shots recorded by a row of nodes, taken from
its SEG-Y file to a shear-velocity section by roll-along MASW, and on
to the inputs of a full-waveform inversion: a start model, a source
wavelet, and the shots prepared for the misfit.

A soft layer that thickens along the line lies over a stiffer one and
a half space. rayleigh gives the fundamental mode's phase velocity of
every column of the model; a python action makes the shots from it,
the phase of each frequency accumulated along the path through the
local phase velocity, and writes them out, as a field record would
come, to SEG-Y. From there on the flow does what it would do with
field data:

1. the SEG-Y read, its traces given the line's geometry (convert, put);
2. a one-sided spread on each side of each shot (window, reverse, put)
   and its phase-shift panel (dispersion), in one pipe;
3. the mean panel of each cell along the line (cat, stack);
4. the fundamental mode's ridge picked in each cell (window, pickpanel),
   and binned into the joint inversion's table (a python action);
5. the Vs section (jointvs), the Vp/Vs ratio held at the model's;
6. the start model of the FWI on its grid (a python action, smooth, math);
7. the FWI's shots and source: the shots cut in time (window), a
   Ricker (wavelet), the line-source correction (math, convolve), the
   band (bandpass) of both, each shot muted ahead of its first arrival
   (window, mutter, cat), each trace scaled to a peak of one (scale);
8. figures of the record, a spread, the Vs section and the wavelet
   (grey, wiggle, graph) and of a cell's panel with its picks.

    gb plan --tree
    gb run
    python3 check.py
'''
from gabbro import tools as T
from gabbro.flow import Resources, Task, resolve

## every number the example depends on; check.py reads them here
CFG = {
    ## the line
    'nodes'  : [60, 2.0, 0.0],        # count, spacing [m], x of the first [m]
    'shots'  : [15, 8.0, 1.0],        # count, spacing [m], x of the first [m]
    'dt'     : 0.002,                 # [s] sampling of the records
    'nt'     : 512,                   # samples per trace
    ## the model: a soft layer thickening along the line, a stiffer layer, a half space
    'vs'     : [160.0, 300.0, 500.0], # [m/s] Vs of the three
    'vpvs'   : 2.0,                   # Vp/Vs of all three
    'h1'     : [2.0, 5.0],            # [m] the soft layer's thickness at x = 0 and x = 118 m
    'z2'     : 12.0,                  # [m] the depth of the half space
    'dxm'    : 4.0,                   # [m] the spacing of the model's columns
    'truth'  : [2.0, 50.0, 49],       # [Hz] fmin, fmax, count of the true phase velocities
    ## the source and the noise
    'f0'     : 15.0,                  # [Hz] the source's Ricker peak frequency
    't0'     : 0.08,                  # [s] its peak's time
    'taper'  : [2.0, 3.0, 45.0, 50.0],  # [Hz] its band: cosine ramps 2 to 3 and 45 to 50 Hz
    'rmin'   : 1.0,                   # [m] the least offset in the geometric spreading
    'noise'  : 0.05,                  # noise rms over the median trace rms
    'seed'   : 11,                    # its seed
    ## spreads, panels, cells, picks
    'spread' : [24, 3.0],             # nodes per spread, least offset [m]
    'cells'  : [9, 8.0, 25.0],        # count, spacing [m], x of the first centre [m]
    'panel'  : {'vmin': 100.0, 'vmax': 600.0, 'nv': 501, 'fmin': 4.0, 'fmax': 40.0,
                'pad': 2048},
    'pick'   : {'fmin': 6.0, 'fmax': 35.0, 'f0': 15.0, 'df': 2.0, 'sigma': 0.02},
    ## the inversion
    'th'     : '1,1,1,1.5,1.5,2,2,2.5,3',  # [m] its layers' thicknesses over the half space
    'start'  : [200.0, 25.0],         # [m/s] the start column: first layer, increase per layer
    'invert' : {'betalat': 1.0, 'betaver': 1.0, 'niter': 10, 'vmin': 80.0,
                'vmax': 1000.0, 'kappa': [1.99, 2.01], 'alphak': 1000.0},
    'cpus'   : 4,                     # the inversion's cpus; the same result at any count
    ## the FWI's inputs
    'grid'   : [0.5, 20.0],           # [m] the model grid's spacing and depth
    'rect'   : [3, 5],                # the start model's triangle smoothing, depth and x [samples]
    'gardner': [310.0, 0.25],         # density [kg/m^3] = a Vp^b
    'tmax'   : 0.8,                   # [s] the FWI's record length
    'dtprop' : 0.0002,                # [s] the propagator's interval, the wavelet's
    'band'   : {'flo': 5.0, 'fhi': 25.0, 'nlo': 4, 'nhi': 4, 'pad': True},
    'mute'   : {'v0': 600.0, 't0': 0.02, 'tlen': 0.03},  # [m/s], [s], [s]
    ## the figures
    'shown'  : {'shot': 7, 'spread': 0, 'cell': 4},
}


def node_x(c):
    '''[m] the nodes' x along the line.'''
    n, d, o = c['nodes']
    return [o + d * j for j in range(n)]


def shot_x(c):
    '''[m] the shots' x along the line.'''
    n, d, o = c['shots']
    return [o + d * k for k in range(n)]


def cell_x(c):
    '''[m] the cells' centres along the line.'''
    n, d, o = c['cells']
    return [o + d * i for i in range(n)]


def spreads(c):
    '''the one-sided spreads: for every shot and side, the spread's
    nodes from the first at least the least offset away, outward,
    kept when they all lie on the line.

    Args:
        c : CFG

    Returns:
        list of dicts: shot, side (-1 or 1), lo (the lowest node's
        index), off0 [m] (the nearest node's offset), mid [m] (the
        spread's centre), cell (its index)
    '''
    xr         = node_x(c)
    n, omin    = c['spread']
    _, dc, oc  = c['cells']
    out        = []
    for k, xs in enumerate(shot_x(c)):
        for side in (-1, 1):
            cand = [j for j, x in enumerate(xr) if side * (x - xs) >= omin]
            if len(cand) < n:
                continue
            j0  = cand[0] if side > 0 else cand[-1]
            idx = [j0 + side * i for i in range(n)]
            mid = sum(xr[j] for j in idx) / n
            out.append({'shot': k, 'side': side, 'lo': min(idx),
                        'off0': abs(xr[j0] - xs), 'mid': mid,
                        'cell': int(round((mid - oc) / dc))})
    return out


def thickness(c, x):
    '''[m] the soft layer's thickness at x.'''
    a, b = c['h1']
    xr   = node_x(c)
    return a + (b - a) * (x - xr[0]) / (xr[-1] - xr[0])


def model_columns(c, xs):
    '''the layered columns at xs: (thickness m, Vp m/s, Vs m/s) per
    layer, the half space last.'''
    out = []
    for x in xs:
        h = thickness(c, x)
        out.append([[h, c['vpvs'] * c['vs'][0], c['vs'][0]],
                    [c['z2'] - h, c['vpvs'] * c['vs'][1], c['vs'][1]],
                    [0.0, c['vpvs'] * c['vs'][2], c['vs'][2]]])
    return out


def model_x(c):
    '''[m] the x of the model's columns.'''
    import math

    xr = node_x(c)
    n  = math.ceil((xr[-1] - xr[0]) / c['dxm'] - 1e-9) + 1
    return [xr[0] + c['dxm'] * i for i in range(n)]


def make_model(inputs, output, params):
    '''write the true model's columns as rayleigh reads them: n1 = 3
    (thickness m, Vp m/s, Vs m/s), n2 = layers, n3 = columns.

    Args:
        inputs : none
        output : the rsf file to write, packed
        params : CFG

    Returns:
        None; the model is written at output
    '''
    import numpy as np
    import gabbro

    xm  = model_x(params)
    col = np.array(model_columns(params, xm), dtype=np.float64)
    out = gabbro.create(output, [gabbro.Axis(n=3, label='Field'),
                                 gabbro.Axis(n=3, label='Layer'),
                                 gabbro.Axis(n=len(xm), d=params['dxm'], o=xm[0],
                                             label='x', unit='m')],
                        dtype='float64', pack=True)
    out.array[:] = col
    out.close()


def source(c, f):
    '''the source's spectrum at f [Hz]: a Ricker of peak f0 at t0, in a
    band with cosine ramps at its ends.'''
    import numpy as np

    f0          = c['f0']
    a, b, d, e  = c['taper']
    amp         = 2.0 / np.sqrt(np.pi) * f ** 2 / f0 ** 3 * np.exp(-(f / f0) ** 2)
    w           = np.zeros_like(f)
    w[(f >= b) & (f <= d)] = 1.0
    lo          = (f > a) & (f < b)
    hi          = (f > d) & (f < e)
    w[lo]       = 0.5 * (1 - np.cos(np.pi * (f[lo] - a) / (b - a)))
    w[hi]       = 0.5 * (1 + np.cos(np.pi * (f[hi] - d) / (e - d)))
    return amp * w * np.exp(-2j * np.pi * f * c['t0'])


def delays(c, truth, f):
    '''[s] the phase delay of every frequency between every shot and
    every node, the slowness of the columns integrated along the line.

    Args:
        c     : CFG
        truth : the true phase velocity (columns, frequencies of CFG truth) [m/s]
        f     : [Hz] the frequencies wanted, within the truth's band

    Returns:
        array (shots, nodes, frequencies) [s]
    '''
    import numpy as np

    fa, fb, nf = c['truth']
    ft  = np.linspace(fa, fb, nf)
    xm  = np.array(model_x(c))
    s   = np.stack([np.interp(f, ft, 1.0 / truth[i]) for i in range(xm.size)])
    ## the running integral of the slowness along the line, by trapezoids
    cum = np.concatenate([np.zeros((1, f.size)),
                          np.cumsum(0.5 * (s[1:] + s[:-1]) * np.diff(xm)[:, None], 0)])
    at  = lambda x: np.stack([np.interp(x, xm, cum[:, k]) for k in range(f.size)], -1)
    xs  = np.array(shot_x(c))
    xr  = np.array(node_x(c))
    return np.abs(at(xr)[None, :, :] - at(xs)[:, None, :])


def make_shots(inputs, output, params):
    '''write the shots: time on axis 1, nodes on axis 2, shots on axis 3.

    Each trace is the fundamental mode alone, its spectrum the source's
    times the geometric spreading 1/sqrt(r) times the phase delay
    accumulated along the path, plus white noise of a fixed seed.

    Args:
        inputs : the true phase velocities from rayleigh (frequency, column)
        output : the rsf file to write, packed
        params : CFG

    Returns:
        None; the shots are written at output
    '''
    import numpy as np
    import gabbro

    c     = params
    truth = np.asarray(gabbro.open(inputs[0]).array, dtype=np.float64)
    nfft  = 4 * c['nt']
    f     = np.fft.rfftfreq(nfft, c['dt'])
    live  = (f > c['taper'][0]) & (f < c['taper'][3])
    tau   = delays(c, truth, f[live])
    xs    = np.array(shot_x(c))
    xr    = np.array(node_x(c))
    r     = np.maximum(np.abs(xr[None, :] - xs[:, None]), c['rmin'])
    spec  = np.zeros((xs.size, xr.size, f.size), dtype=complex)
    spec[..., live] = (source(c, f[live])[None, None, :] / np.sqrt(r)[..., None]
                       * np.exp(-2j * np.pi * f[live] * tau))
    rec   = np.fft.irfft(spec, nfft, axis=-1)[..., :c['nt']] / c['dt']
    rms   = np.median(np.sqrt(np.mean(rec ** 2, -1)))
    rng   = np.random.default_rng(c['seed'])
    rec  += c['noise'] * rms * rng.standard_normal(rec.shape)
    axes  = [gabbro.Axis(n=c['nt'], d=c['dt'], o=0.0, label='Time', unit='s'),
             gabbro.Axis(n=xr.size, d=1.0, o=0.0, label='Trace'),
             gabbro.Axis(n=xs.size, d=1.0, o=0.0, label='Record')]
    out   = gabbro.create(output, axes, pack=True)
    out.array[:] = rec.astype(np.float32)
    out.close()


def make_table(inputs, output, params):
    '''write the joint inversion's table from the picked ridges: in every
    cell, the median pick in each df band within fmin to fmax, as a
    Rayleigh phase velocity of the fundamental mode (type 0, mode 0).

    Args:
        inputs : pickpanel's curves (frequency, cell), zero off the ridge
        output : the rsf file to write, packed
        params : the pick dictionary of CFG

    Returns:
        None; the table is written at output
    '''
    import numpy as np
    import gabbro

    p    = params
    src  = gabbro.open(inputs[0])
    ax   = src.axes[0]
    fr   = ax.o + ax.d * np.arange(ax.n)
    cur  = np.asarray(src.array, dtype=np.float64).reshape(-1, ax.n)
    rows = []
    for i, cv in enumerate(cur):
        m = (cv > 0) & (fr >= p['fmin']) & (fr <= p['fmax'])
        b = np.round(fr[m] / p['df']).astype(int)
        for k in np.unique(b):
            rows.append([k * p['df'], np.median(cv[m][b == k]), p['sigma'], 0, 0, i, 0])
    out = gabbro.create(output, [gabbro.Axis(n=7, label='Field'),
                                 gabbro.Axis(n=len(rows), label='Row')], pack=True)
    out.array[:] = np.array(rows, dtype=np.float32)
    out.close()


def make_cells(inputs, output, params):
    '''write the cells as jointvs reads them: n1 = 5 (ix, iy, x m, y m,
    surface elevation m), n2 = cells.'''
    import numpy as np
    import gabbro

    xc  = cell_x(params)
    out = gabbro.create(output, [gabbro.Axis(n=5, label='Field'),
                                 gabbro.Axis(n=len(xc), label='Cell')], pack=True)
    out.array[:] = np.array([[i, 0, x, 0, 0] for i, x in enumerate(xc)], dtype=np.float32)
    out.close()


def make_grid(inputs, output, params):
    '''write the section's Vs on the FWI's grid (depth, x): each cell's
    layers read at the grid's depths, ln Vs interpolated linearly
    between the cells along x and held beyond the end cells.

    Args:
        inputs : jointvs's Vs (layer, cell, 1) and its topout= (the same)
        output : the rsf file to write, packed
        params : CFG

    Returns:
        None; the grid is written at output
    '''
    import numpy as np
    import gabbro

    c      = params
    vs     = np.asarray(gabbro.open(inputs[0]).array, dtype=np.float64)
    top    = np.asarray(gabbro.open(inputs[1]).array, dtype=np.float64)
    nl     = vs.shape[-1]
    vs     = vs.reshape(-1, nl)
    top    = top.reshape(-1, nl)
    dx, zm = c['grid']
    xr     = node_x(c)
    x      = np.arange(xr[0], xr[-1] + 0.5 * dx, dx)
    z      = np.arange(0.0, zm + 0.5 * dx, dx)
    ## the layer holding each depth, per cell (the tops are elevations, zero at the surface)
    lay    = np.stack([np.searchsorted(-top[i], z, side='right') - 1 for i in range(vs.shape[0])])
    col    = np.log(np.take_along_axis(vs, np.clip(lay, 0, nl - 1), 1))
    xc     = np.array(cell_x(c))
    grid   = np.stack([np.interp(x, xc, col[:, k]) for k in range(z.size)])
    out    = gabbro.create(output, [gabbro.Axis(n=z.size, d=dx, o=0.0, label='Depth', unit='m'),
                                    gabbro.Axis(n=x.size, d=dx, o=x[0], label='x', unit='m')],
                           pack=True)
    out.array[:] = np.exp(grid).T.astype(np.float32)
    out.close()


def draw_panel(inputs, output, params):
    '''draw one cell's mean panel with its picks and the true phase
    velocity of the cell's centre.

    Args:
        inputs : the cells' panels (frequency, velocity, cell), the picks
                 (frequency, cell), the true phase velocities (frequency, column)
        output : the png to write
        params : CFG

    Returns:
        None; the figure is written at output
    '''
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np
    import gabbro

    c    = params
    i    = c['shown']['cell']
    pan  = gabbro.open(inputs[0])
    a1, a2 = pan.axes[0], pan.axes[1]
    p    = np.asarray(pan.array, dtype=np.float64).reshape(-1, a2.n, a1.n)[i]
    fr   = a1.o + a1.d * np.arange(a1.n)
    vv   = a2.o + a2.d * np.arange(a2.n)
    pk   = gabbro.open(inputs[1])
    cur  = np.asarray(pk.array, dtype=np.float64).reshape(-1, pk.axes[0].n)[i]
    fp   = pk.axes[0].o + pk.axes[0].d * np.arange(pk.axes[0].n)
    tr   = np.asarray(gabbro.open(inputs[2]).array, dtype=np.float64)
    fa, fb, nf = c['truth']
    ft   = np.linspace(fa, fb, nf)
    xm   = np.array(model_x(c))
    k    = int(np.argmin(np.abs(xm - cell_x(c)[i])))
    fig, ax = plt.subplots(figsize=(5, 4), dpi=100)
    ax.pcolormesh(fr, vv, p, cmap='magma', shading='nearest')
    ax.plot(fp[cur > 0], cur[cur > 0], 'c.', ms=3, label='picked')
    ax.plot(ft, tr[k], 'w--', lw=1, label='true, at the centre')
    ax.set_xlim(fr[0], fr[-1])
    ax.set_xlabel('Frequency (Hz)')
    ax.set_ylabel('Phase velocity (m/s)')
    ax.set_title(f'cell {i} at x = {cell_x(c)[i]:g} m')
    ax.legend(loc='upper right', fontsize=8)
    fig.tight_layout()
    fig.savefig(output, metadata={'Software': None})
    plt.close(fig)


def build(f):
    '''declare the line's synthesis, its MASW, its Vs section and the
    FWI's inputs.

    Args:
        f : the flow

    Returns:
        None
    '''
    c = CFG
    for name in ('rayleigh', 'jointvs', 'convolve', 'grey', 'wiggle', 'graph'):
        f.tool(resolve(name))
    nn, dn, xn0 = c['nodes']
    ns, ds, xs0 = c['shots']

    ## the truth: the model's columns and their fundamental mode
    mod   = f.add(Task(name='model', tool='py', inputs=[], output='model.rsf',
                       params=dict(c), action=make_model))
    fa, fb, nf = c['truth']
    truth = f.add(Task(name='truth', tool='rayleigh', inputs=[mod.output],
                       output='truth.rsf', params={'fmin': fa, 'fmax': fb, 'nf': nf}))

    ## the field record: written to SEG-Y, read back as any would be, and
    ## given the line's geometry (nodes along axis 2, shots along axis 3)
    syn   = f.add(Task(name='synthetic', tool='py', inputs=[truth.output],
                       output='synthetic.rsf', params=dict(c), action=make_shots))
    sgy   = f.add(Task(name='segy', tool='convert', inputs=[syn.output],
                       output='line.sgy', params={'from': 'rsf', 'to': 'segy'}))
    raw   = f.add(Task(name='read', tool='convert', inputs=[sgy.output],
                       output='raw.rsf', params={'from': 'segy', 'to': 'rsf',
                                                 'hdr': 'none'}))
    shots = f.run('shots.rsf', inputs=[raw], pipeline=[T.put(
        n2=nn, d2=dn, o2=xn0, label2='x', unit2='m',
        n3=ns, d3=ds, o3=xs0, label3='Shot', unit3='m')])

    ## a spread on each side of each shot, its nodes outward from the
    ## shot, cut and transformed to its phase-shift panel in one pipe
    pp    = c['panel']
    cut   = lambda s: [T.window(f2=s['lo'], n2=c['spread'][0], f3=s['shot'], n3=1)] + \
        ([T.reverse(which=2)] if s['side'] < 0 else []) + \
        [T.put(o2=s['off0'], d2=dn, label2='Offset', unit2='m')]
    pans  = [f.run(f'panel-{i:02d}.rsf', inputs=[shots], pipeline=cut(s) + [
                 T.dispersion(vmin=pp['vmin'], vmax=pp['vmax'], nv=pp['nv'],
                              fmin=pp['fmin'], fmax=pp['fmax'], pad=pp['pad'])])
             for i, s in enumerate(spreads(c))]

    ## the mean panel of each cell, the panels of every cell in one cube
    cells = []
    for k in range(c['cells'][0]):
        mine = [p for p, s in zip(pans, spreads(c)) if s['cell'] == k]
        cells.append(f.run(f'cell-{k}.rsf', inputs=mine, pipeline=[
            T.cat(axis=3), T.stack(axis=3, op='mean')]))
    nc, dc, oc = c['cells']
    panels = f.run('panels.rsf', inputs=cells, pipeline=[
        T.cat(axis=3), T.put(d3=dc, o3=oc, label3='Cell', unit3='m')])

    ## the ridge of each cell, binned into the inversion's table
    pk    = c['pick']
    picks = f.run('picks.rsf', inputs=[panels], pipeline=[
        T.window(min1=pk['fmin'], max1=pk['fmax']),
        T.pickpanel(method='ridge', f0=pk['f0'])])
    table = f.add(Task(name='table', tool='py', inputs=[picks.output],
                       output='table.rsf', params=dict(pk), action=make_table))

    ## the Vs section: every cell at once, Vp/Vs held at the model's
    nl    = len(c['th'].split(',')) + 1
    start = f.run('start.rsf', pipeline=[T.math(
        n1=nl, d1=1, o1=0, result=f"{c['start'][0]}+{c['start'][1]}*x1")])
    cpos  = f.add(Task(name='cells', tool='py', inputs=[], output='cells.rsf',
                       params=dict(c), action=make_cells))
    iv    = c['invert']
    vs    = f.add(Task(name='jointvs', tool='jointvs',
                       inputs=[table.output, start.output, cpos.output],
                       output='vs.rsf',
                       params={'start': start.output, 'cells': cpos.output,
                               'hang': 'fixed', 'th': c['th'], 'ndeep': 0,
                               'kappa0': c['vpvs'], 'kmin': iv['kappa'][0],
                               'kmax': iv['kappa'][1], 'alphak': iv['alphak'],
                               'betalat': iv['betalat'],
                               'betaver': iv['betaver'], 'niter': iv['niter'],
                               'vmin': iv['vmin'], 'vmax': iv['vmax'],
                               'nprobe': 0, 'quiet': True,
                               'topout': 'vs-top.rsf', 'predout': 'vs-pred.rsf'},
                       resources=Resources(cpus=c['cpus'])))

    ## the FWI's start model: the section on the grid, smoothed; Vp and density from it
    vgrid = f.add(Task(name='grid', tool='py', inputs=[vs.output, 'vs-top.rsf'],
                       output='vs-grid.rsf', params=dict(c), action=make_grid))
    vs0   = f.run('start-vs.rsf', inputs=[vgrid], pipeline=[
        T.smooth(rect1=c['rect'][0], rect2=c['rect'][1])])
    vp0   = f.run('start-vp.rsf', inputs=[vs0], pipeline=[
        T.math(result=f"{c['vpvs']}*input")])
    ga, gb = c['gardner']
    f.run('start-rho.rsf', inputs=[vp0], pipeline=[
        T.math(result=f'{ga}*input^{gb}')])

    ## the FWI's shots and source: cut in time, the line-source correction
    ## (convolution with 1/sqrt(t) integrated over each sample), the band,
    ## the mute ahead of the first arrival, a peak of one per trace
    dt    = c['dt']
    ntf   = int(round(c['tmax'] / dt))
    fws   = f.run('fwi-shots.rsf', inputs=[shots], pipeline=[T.window(n1=ntf)])
    h     = 0.5 * dt
    kern  = f.run('kernel.rsf', pipeline=[T.math(
        n1=ntf, d1=dt, o1=0, label1='Time', unit1='s',
        result=f'(2*sqrt(x1+{h!r})-2*sqrt((x1-{h!r}+abs(x1-{h!r}))/2))/{dt!r}')])
    lsc   = f.add(Task(name='line-source', tool='convolve',
                       inputs=[fws.output, kern.output], output='line-source.rsf'))
    band  = f.run('band.rsf', inputs=[lsc], pipeline=[T.bandpass(**c['band'])])
    mu    = c['mute']
    muted = [f.run(f'mute-{k:02d}.rsf', inputs=[band], pipeline=[
                 T.window(f3=k, n3=1),
                 T.mutter(t0=mu['t0'], v0=mu['v0'], x0=xs, tlen=mu['tlen'])])
             for k, xs in enumerate(shot_x(c))]
    prep  = f.run('prepared.rsf', inputs=muted, pipeline=[
        T.cat(axis=3), T.put(d3=ds, o3=xs0, label3='Shot', unit3='m'),
        T.scale(axis=1)])
    nts   = int(round(c['tmax'] / c['dtprop']))
    rick  = f.run('ricker.rsf', pipeline=[T.wavelet(
        n1=nts, d1=c['dtprop'], o1=0, t0=c['t0'], freq=c['f0'])])
    rband = f.run('ricker-band.rsf', inputs=[rick], pipeline=[T.bandpass(**c['band'])])

    ## the figures
    sh    = c['shown']
    plot  = lambda name, tool, src, **par: f.add(Task(
        name=name, tool=tool, inputs=[src.output], output=f'{name}.png', params=par))
    rec   = f.run('shown-record.rsf', inputs=[shots], pipeline=[
        T.window(f3=sh['shot'], n3=1)])
    rdy   = f.run('shown-prepared.rsf', inputs=[prep], pipeline=[
        T.window(f3=sh['shot'], n3=1)])
    spr   = f.run('shown-spread.rsf', inputs=[shots], pipeline=cut(spreads(c)[sh['spread']]))
    wavs  = f.run('wavelets.rsf', inputs=[rick, rband], pipeline=[T.cat(axis=2)])
    figs  = [
        plot('fig-record', 'grey', rec, title='a shot as recorded'),
        plot('fig-prepared', 'grey', rdy, title='the shot prepared for the FWI'),
        plot('fig-spread', 'wiggle', spr, title='a one-sided spread'),
        plot('fig-section', 'grey', vgrid, cmap='viridis', clip=1.0,
             title='the Vs section on the FWI grid'),
        plot('fig-wavelet', 'graph', wavs, title='the Ricker and its band'),
        f.add(Task(name='fig-panel', tool='py',
                   inputs=[panels.output, picks.output, truth.output],
                   output='fig-panel.png', params=dict(c), action=draw_panel)),
    ]
    f.result('section', [vs, vs0, vp0, table])
    f.result('fwi', [prep, rband, kern])
    f.result('figures', figs)

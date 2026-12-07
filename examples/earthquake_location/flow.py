# earthquakes located in a 3D model with topography: travel-time fields, absolute and double-difference locations.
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
earthquakes located in a 3D model with topography: the travel-time
fields of every station, absolute locations from several start depths,
and the double difference.

A python action writes the P velocity: a gradient under a hill and a
valley, air above the ground. math makes the S velocity from it.
ttfield solves the first-arrival time from every station to every node,
P and S, the air masked. A second action plants a cluster of events,
and a third reads their P and S times from the fields, adds an origin
shift per event, a delay per station and phase that the model lacks
(the part of a real model's error that every event of a cluster
shares), pick noise, and a few late outliers. hypoloc locates the
events from the catalogue's rough positions and from three start
depths, and ddreloc relocates them on their differential times. A last
action draws the truth and both solutions.

    gb plan --tree
    gb run
    python3 check.py
'''
from gabbro.flow import Task, resolve

## every number the example depends on; check.py reads them here
CFG = {
    'n'      : [41, 41, 41],          # nodes along x, y and depth
    'd'      : 50.0,                  # [m] node spacing
    'ztop'   : -400.0,                # [m] depth of the first node (above sea level)
    'v0'     : 2200.0,                # [m/s] P velocity at the ground surface
    'grad'   : 0.8,                   # [1/s] P velocity gradient below the surface
    'vpvs'   : 1.75,                  # P over S
    'hill'   : [300.0, 450.0],        # [m] hill height and width, at the grid centre
    'wave'   : [60.0, 380.0],         # [m] amplitude and wavelength of the ridges
    'nsta'   : 16,                    # stations on the surface
    'nev'    : 30,                    # events
    'centre' : [1000.0, 1000.0, 700.0],   # [m] the cluster's centre (x, y, depth)
    'spread' : [200.0, 120.0, 150.0],     # [m] its standard deviation per axis
    'unc'    : [0.005, 0.01],          # [s] P and S pick uncertainty
    'static' : [0.06, 0.10],          # [s] spread of the P and S station delays the model lacks
    'tau'    : 0.05,                  # [s] spread of the origin shifts
    'outl'   : [0.05, 0.2, 0.5],      # share of late picks, and their delay range [s]
    'cat'    : 150.0,                 # [m] scatter of the catalogue's positions
    'seed'   : 7,                     # seed of the stations, events and picks
    'zstarts': '200,700,1200',        # [m] hypoloc's start depths
    'dd'     : {'niter': 12, 'minlnk': 8, 'mindt': 8},
    'size'   : [10.0, 4.5],           # [in] figure width and height
    'dpi'    : 100,                   # [dots/in] figure resolution
}


def ground(x, y, c):
    '''the depth of the ground surface [m] at (x, y): a hill at the
    grid's centre and ridges across it.

    Args:
        x, y : [m] positions (numpy arrays)
        c    : CFG

    Returns:
        depth of the surface, negative above sea level
    '''
    import numpy as np

    xc = 0.5 * c['d'] * (c['n'][0] - 1)
    yc = 0.5 * c['d'] * (c['n'][1] - 1)
    h, w = c['hill']
    a, l = c['wave']
    return (-h * np.exp(-((x - xc) ** 2 + (y - yc) ** 2) / (2 * w * w))
            - a * np.sin(2 * np.pi * x / l) * np.cos(2 * np.pi * y / l))


def make_model(inputs, output, params):
    '''write the P velocity cube: depth on axis 1, x on 2, y on 3, air 0.

    Args:
        inputs : none
        output : the rsf file to write, packed
        params : CFG

    Returns:
        None; the cube is written at output
    '''
    import numpy as np
    import gabbro

    c      = params
    nx, ny, nz = c['n']
    x      = c['d'] * np.arange(nx)
    y      = c['d'] * np.arange(ny)
    z      = c['ztop'] + c['d'] * np.arange(nz)
    top    = ground(x[None, :], y[:, None], c)              # (y, x)
    below  = z[None, None, :] - top[:, :, None]             # (y, x, depth)
    vel    = np.where(below >= 0, c['v0'] + c['grad'] * below, 0.0)
    axes   = [gabbro.Axis(n=nz, d=c['d'], o=c['ztop'], label='Depth', unit='m'),
              gabbro.Axis(n=nx, d=c['d'], o=0.0, label='x', unit='m'),
              gabbro.Axis(n=ny, d=c['d'], o=0.0, label='y', unit='m')]
    out    = gabbro.create(output, axes, pack=True)
    out.array[:] = vel.astype(np.float32)
    out.close()


def make_stations(inputs, output, params):
    '''write the stations, scattered over the grid on its surface:
    n1 = 3 (x, y, depth), n2 = stations.'''
    import numpy as np
    import gabbro

    c   = params
    rng = np.random.default_rng(c['seed'])
    ext = c['d'] * (np.array(c['n'][:2]) - 1)
    xy  = rng.uniform(0.1 * ext, 0.9 * ext, (c['nsta'], 2))
    sta = np.c_[xy, ground(xy[:, 0], xy[:, 1], c)]
    ## the table says that its third column is depth, as ttfield reads it
    out = gabbro.create(output, [gabbro.Axis(n=3), gabbro.Axis(n=c['nsta'], label='Station')],
                        keys={'vertical': 'depth'}, pack=True)
    out.array[:] = sta.astype(np.float32)
    out.close()


def make_truth(inputs, output, params):
    '''write the true events: n1 = 4 (x, y, depth, origin shift [s]),
    n2 = events.'''
    import numpy as np
    import gabbro

    c   = params
    rng = np.random.default_rng(c['seed'] + 1)
    pos = np.array(c['centre']) + rng.standard_normal((c['nev'], 3)) * np.array(c['spread'])
    tau = rng.normal(0.0, c['tau'], c['nev'])
    out = gabbro.create(output, [gabbro.Axis(n=4), gabbro.Axis(n=c['nev'], label='Event')], pack=True)
    out.array[:] = np.c_[pos, tau].astype(np.float32)
    out.close()


def read_times(path, ista, x, y, z):
    '''the fields' times at points, trilinear, as hypoloc reads them'''
    import numpy as np
    import gabbro

    f  = gabbro.open(path)
    a1, a2, a3 = f.axes[:3]
    D  = np.asarray(f.array, dtype=np.float64)              # (station, y, x, depth)
    fx = np.clip((x - a2.o) / a2.d, 0, a2.n - 1.000001)
    fy = np.clip((y - a3.o) / a3.d, 0, a3.n - 1.000001)
    fz = np.clip((z - a1.o) / a1.d, 0, a1.n - 1.000001)
    ix, iy, iz = (np.floor(v).astype(int) for v in (fx, fy, fz))
    ax, ay, az = fx - ix, fy - iy, fz - iz
    t = 0.0
    for dz, wz in ((0, 1 - az), (1, az)):
        for dy, wy in ((0, 1 - ay), (1, ay)):
            for dx, wx in ((0, 1 - ax), (1, ax)):
                t = t + wz * wy * wx * D[ista, iy + dy, ix + dx, iz + dz]
    return t


def make_picks(inputs, output, params):
    '''write the picks of the true events: every station, P and S, the
    times read from the fields plus the origin shift, a delay per
    station and phase that the model does not hold, noise, and a few
    late outliers; n1 = 5 (event, station, phase, time, uncertainty).

    Args:
        inputs : [P fields, S fields, truth]
        output : the rsf file to write, packed
        params : CFG

    Returns:
        None; the picks are written at output
    '''
    import numpy as np
    import gabbro

    c     = params
    rng   = np.random.default_rng(c['seed'] + 2)
    tr    = np.asarray(gabbro.open(inputs[2]).array, dtype=np.float64)
    ne, ns = len(tr), c['nsta']
    iev   = np.repeat(np.arange(ne), 2 * ns)
    ista  = np.tile(np.repeat(np.arange(ns), 2), ne)
    iph   = np.tile([0, 1], ne * ns)
    t     = np.where(iph == 0,
                     read_times(inputs[0], ista, tr[iev, 0], tr[iev, 1], tr[iev, 2]),
                     read_times(inputs[1], ista, tr[iev, 0], tr[iev, 1], tr[iev, 2]))
    unc   = np.where(iph == 0, c['unc'][0], c['unc'][1])
    delay = rng.standard_normal((ns, 2)) * np.array(c['static'])
    t     = t + tr[iev, 3] + delay[ista, iph] + unc * rng.standard_normal(len(t))
    late  = rng.random(len(t)) < c['outl'][0]
    t[late] += rng.uniform(c['outl'][1], c['outl'][2], late.sum())
    out   = gabbro.create(output, [gabbro.Axis(n=5), gabbro.Axis(n=len(t), label='Pick')], pack=True)
    out.array[:] = np.c_[iev, ista, iph, t, unc].astype(np.float32)
    out.close()


def make_catalogue(inputs, output, params):
    '''write the catalogue's rough positions, the starts of hypoloc:
    the truth scattered by cat metres on each axis.'''
    import numpy as np
    import gabbro

    c   = params
    rng = np.random.default_rng(c['seed'] + 3)
    tr  = np.asarray(gabbro.open(inputs[0]).array, dtype=np.float64)
    cat = tr[:, :3] + rng.normal(0.0, c['cat'], (len(tr), 3))
    out = gabbro.create(output, [gabbro.Axis(n=3), gabbro.Axis(n=len(tr), label='Event')], pack=True)
    out.array[:] = cat.astype(np.float32)
    out.close()


def draw(inputs, output, params):
    '''the truth, the absolute and the double-difference locations, in
    map view and in an x-depth section.

    Args:
        inputs : [truth, absolute, double difference, stations]
        output : the png to write
        params : CFG

    Returns:
        None; the png is written at output
    '''
    import numpy as np
    import gabbro
    from matplotlib.figure import Figure

    tr, ab, dd, st = (np.asarray(gabbro.open(p).array, dtype=np.float64) for p in inputs)
    fig = Figure(figsize=params['size'], dpi=params['dpi'])
    m, s = fig.subplots(1, 2)
    for a, (i, j), lab in ((m, (0, 1), 'y [m]'), (s, (0, 2), 'depth [m]')):
        a.plot(tr[:, i], tr[:, j], 'o', mfc='none', mec='k', label='truth')
        a.plot(ab[:, i], ab[:, j], '.', color='tab:blue', label='hypoloc')
        a.plot(dd[:, i], dd[:, j], '.', color='tab:red', label='ddreloc')
        a.set_xlabel('x [m]')
        a.set_ylabel(lab)
    m.plot(st[:, 0], st[:, 1], 'v', color='0.4', label='stations')
    s.invert_yaxis()
    m.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(output, format='png')


def build(f):
    '''declare the model, the fields, the picks and the locations.

    Args:
        f : the flow

    Returns:
        None
    '''
    c = CFG
    for name in ('ttfield', 'hypoloc', 'ddreloc'):
        f.tool(resolve(name))

    ## the model and the stations
    vp  = f.add(Task(name='vp', tool='py', inputs=[], output='vp.rsf',
                     params=dict(c), action=make_model))
    vs  = f.run('vs.rsf', inputs=[vp], pipeline=[('math', {'result': f'input/{c["vpvs"]}'})])
    sta = f.add(Task(name='stations', tool='py', inputs=[], output='stations.rsf',
                     params=dict(c), action=make_stations))

    ## one first-arrival field per station, P and S
    ttp = f.add(Task(name='ttp', tool='ttfield', inputs=[vp.output, sta.output],
                     output='ttp.rsf', params={'stations': sta.output}))
    tts = f.add(Task(name='tts', tool='ttfield', inputs=[vs.output, sta.output],
                     output='tts.rsf', params={'stations': sta.output}))

    ## the events, their picks, and the catalogue's rough positions
    tru = f.add(Task(name='truth', tool='py', inputs=[], output='truth.rsf',
                     params=dict(c), action=make_truth))
    pks = f.add(Task(name='picks', tool='py', inputs=[ttp.output, tts.output, tru.output],
                     output='picks.rsf', params=dict(c), action=make_picks))
    cat = f.add(Task(name='catalogue', tool='py', inputs=[tru.output],
                     output='catalogue.rsf', params=dict(c), action=make_catalogue))

    ## absolute locations from the catalogue and three start depths, then
    ## the double difference from them
    model = {'ttp': ttp.output, 'tts': tts.output, 'ground': vp.output}
    ab  = f.add(Task(name='hypoloc', tool='hypoloc',
                     inputs=[pks.output, ttp.output, tts.output, vp.output, cat.output],
                     output='abs.rsf',
                     params={**model, 'hypo': cat.output, 'zstarts': c['zstarts']}))
    dd  = f.add(Task(name='ddreloc', tool='ddreloc',
                     inputs=[pks.output, ttp.output, tts.output, vp.output, ab.output],
                     output='dd.rsf', params={**model, 'hypo': ab.output, **c['dd']}))

    png = f.add(Task(name='draw', tool='py',
                     inputs=[tru.output, ab.output, dd.output, sta.output],
                     output='locations.png', params=dict(c), action=draw))
    f.result('locations', [ab, dd, png])

# blast labels on a synthetic array record: from SEG-Y to the label and the place of each event.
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
blast labels on a synthetic array record: the field file read from
SEG-Y, the events found on a band, their P onsets picked on the record
high-passed a decade below it, the first motion of every pick read on
the record as recorded, a label for each event, and its place from
the same picks.

A python action writes the record of an 80-station surface array: an
explosion at 20 s, whose P is a compression at every station, and a
strike-slip at 40 s, whose P is a compression in two quadrants and a
dilatation in the other two, in white noise. The samples follow the
SEG standard, an upward motion of the ground written as a negative
number, so the flow runs firstmotion with up=-1. The record goes out
to SEG-Y and is read back, as a field file would be, and its start
is given to it with put, since its trace headers hold no time.

    gb plan --tree
    gb run
    python3 check.py
'''
from gabbro import tools as T
from gabbro.flow import Task, resolve

## every number the example depends on; check.py reads them here
CFG = {
    'grid'   : [8, 10],               # stations along x and y
    'step'   : 150.0,                 # [m] station spacing
    'corner' : [975.0, 825.0],        # [m] the first station (x, y)
    'd1'     : 0.002,                 # [s] sampling
    'n1'     : 30000,                 # samples, 60 s
    'epoch'  : '2013-03-06T12:00:00.000Z',  # the record's first sample, UTC
    'vp'     : 5000.0,                # [m/s] P velocity, uniform
    'cube'   : [31, 61, 61],          # nodes along depth, x and y
    'dx'     : 50.0,                  # [m] node spacing
    'events' : [                      # time [s], x, y, depth [m], kind
        [20.0, 1500.0, 1500.0, 800.0, 'blast'],
        [40.0, 1350.0, 1650.0, 900.0, 'slip'],
    ],
    'peak'   : 40.0,                  # arrival peak over the noise rms
    'f0'     : 40.0,                  # [Hz] the arrival's frequency
    'tau'    : 0.03,                  # [s] its decay
    'seed'   : 2013,                  # seed of the noise
    'band'   : {'flo': 20, 'fhi': 100, 'nlo': 4, 'nhi': 4, 'pad': True},
    'hp'     : {'flo': 2, 'nlo': 4, 'pad': True},
    'stalta' : {'sta': 0.05, 'lta': 10, 'on': 4, 'off': 1.5, 'coin': 20,
                'win': 1.0, 'sigmas': 5},
    'pick'   : {'method': 'aic', 'before': 0.3, 'after': 0.15},
    'motion' : {'up': -1, 'nmin': 10},
    'start'  : [1500.0, 1500.0, 500.0],  # [m] hypoloc's start for every event
    'shown'  : [[19.9, 20.5], [39.9, 40.5]],  # [s] the windows drawn
}


def stations(c):
    '''the stations' x and y [m], row by row of the grid.'''
    import numpy as np

    nx, ny = c['grid']
    k      = np.arange(nx * ny)
    return (c['corner'][0] + c['step'] * (k % nx),
            c['corner'][1] + c['step'] * (k // nx))


def make_record(inputs, output, params):
    '''write the record: time on axis 1, a trace per station on axis 2,
    upward ground motion negative (the SEG standard).

    Args:
        inputs : none
        output : the rsf file to write, packed
        params : CFG

    Returns:
        None; the record is written at output
    '''
    import numpy as np
    import gabbro

    c    = params
    x, y = stations(c)
    t    = np.arange(c['n1']) * c['d1']
    rng  = np.random.default_rng(c['seed'])
    rec  = rng.standard_normal((x.size, t.size))
    for t0, ex, ey, ez, kind in c['events']:
        r   = np.hypot(x - ex, y - ey)
        ta  = t0 + np.hypot(r, ez) / c['vp']
        ## the sign and size of the P first motion: a compression
        ## everywhere for the blast; for a vertical strike-slip along x,
        ## sin(2 azimuth) times the squared sine of the takeoff angle
        amp = np.ones(x.size) if kind == 'blast' else \
            np.sin(2 * np.arctan2(y - ey, x - ex)) * r ** 2 / (r ** 2 + ez ** 2)
        for i in range(x.size):
            s = t[t >= ta[i]] - ta[i]
            w = np.sin(2 * np.pi * c['f0'] * s) * np.exp(-s / c['tau'])
            rec[i, t >= ta[i]] -= c['peak'] * amp[i] * w
    axes = [gabbro.Axis(n=t.size, d=c['d1'], o=0.0, label='Time', unit='s'),
            gabbro.Axis(n=x.size, d=1.0, o=0.0, label='Station')]
    out  = gabbro.create(output, axes, pack=True)
    out.array[:] = rec.astype(np.float32)
    out.close()


def make_stations(inputs, output, params):
    '''write the stations as ttfield reads them: n1 = 3 (x, y, depth),
    n2 = stations, in the order of the record's traces.'''
    import numpy as np
    import gabbro

    x, y = stations(params)
    out  = gabbro.create(output, [gabbro.Axis(n=3), gabbro.Axis(n=x.size, label='Station')],
                         keys={'vertical': 'depth'}, pack=True)
    out.array[:] = np.c_[x, y, np.zeros(x.size)].astype(np.float32)
    out.close()


def make_start(inputs, output, params):
    '''write hypoloc's start: one column, which hypoloc takes as every
    event's start.'''
    import numpy as np
    import gabbro

    out = gabbro.create(output, [gabbro.Axis(n=3), gabbro.Axis(n=1)], pack=True)
    out.array[:] = np.array(params['start'], dtype=np.float32).reshape(1, 3)
    out.close()


def make_event_picks(inputs, output, params):
    '''write the P picks of one event as wiggle's two columns, the trace
    and the time on the record: its start plus the pick's time.

    Args:
        inputs : pickphase's picks and its eventsout=
        output : the rsf file to write, packed
        params : the event, as event=

    Returns:
        None; the table is written at output
    '''
    import numpy as np
    import gabbro

    pk  = np.asarray(gabbro.open(inputs[0]).array, dtype=np.float64).reshape(-1, 5)
    ev  = np.asarray(gabbro.open(inputs[1]).array, dtype=np.float64).reshape(-1, 3)
    k   = params['event']
    row = (pk[:, 0] == k) & (pk[:, 2] == 0)
    out = gabbro.create(output, [gabbro.Axis(n=2), gabbro.Axis(n=int(row.sum()))],
                        dtype='float64', pack=True)
    out.array[:] = np.c_[pk[row, 1], ev[k, 1] + pk[row, 3]]
    out.close()


def make_map(inputs, output, params):
    '''draw one event's first motions on a map of the stations, as
    gbgraph points= stations= color=motion event= draws them: a flow
    hands a task's first input to its tool by position, and graph
    would draw that as a curve too.

    Args:
        inputs : firstmotion's polout= and the stations
        output : the png to write
        params : the event, as event=

    Returns:
        None; the map is written at output
    '''
    from gabbro.plot import cli

    argv = ['graph', f'points={inputs[0]}', f'stations={inputs[1]}',
            'color=motion', f"event={params['event']}", f'out={output}']
    if cli.main(argv) != 0:
        raise RuntimeError(f'graph did not draw {output}')


def build(f):
    '''declare the record, the chain, the labels and the places.

    Args:
        f : the flow

    Returns:
        None
    '''
    c = CFG
    for name in ('ttfield', 'hypoloc', 'wiggle'):
        f.tool(resolve(name))

    ## the field file: written to SEG-Y here, read as any would be
    syn = f.add(Task(name='synthetic', tool='py', inputs=[], output='synthetic.rsf',
                     params=dict(c), action=make_record))
    sgy = f.add(Task(name='segy', tool='convert', inputs=[syn.output],
                     output='record.sgy', params={'from': 'rsf', 'to': 'segy'}))
    rec = f.add(Task(name='read', tool='convert', inputs=[sgy.output],
                     output='raw.rsf', params={'from': 'segy', 'to': 'rsf',
                                               'hdr': 'none'}))
    rec = f.run('rec.rsf', inputs=[rec], pipeline=[T.put(epoch1=c['epoch'])])

    ## the events on the band; their P onsets on the record high-passed
    ## a decade below the band's low corner
    band = f.run('band.rsf', inputs=[rec], pipeline=[T.bandpass(**c['band'])])
    hp   = f.run('hp.rsf', inputs=[rec], pipeline=[T.bandpass(**c['hp'])])
    f.run('events.rsf', inputs=[band],
          pipeline=[T.stalta(**c['stalta'], trigout='trig.rsf')])
    pks  = f.run('picks.rsf', inputs=[hp, 'trig.rsf'],
                 pipeline=[T.pickphase(**c['pick'], trig='trig.rsf',
                                       eventsout='ev.rsf')])

    ## the first motions, read on the record as recorded
    lab  = f.run('labels.rsf', inputs=[rec, 'picks.rsf', 'ev.rsf'],
                 pipeline=[T.firstmotion(**c['motion'], picks='picks.rsf',
                                         events='ev.rsf', polout='pol.rsf')])

    ## the same picks read on the record's noise alone, the arrivals left
    ## out (the same seed, peak 0): the count nmin= is set from
    qr   = f.add(Task(name='noise_alone', tool='py', inputs=[], output='quiet_raw.rsf',
                      params=dict(c, peak=0.0), action=make_record))
    qt   = f.run('quiet.rsf', inputs=[qr], pipeline=[T.put(epoch1=c['epoch'])])
    nlab = f.run('noise.rsf', inputs=[qt, 'picks.rsf', 'ev.rsf'],
                 pipeline=[T.firstmotion(**c['motion'], picks='picks.rsf',
                                         events='ev.rsf')])

    ## the place of each event, from the same picks
    nz, nx, ny = c['cube']
    vp  = f.run('vp.rsf', pipeline=[T.math(
        n1=nz, n2=nx, n3=ny, d1=c['dx'], d2=c['dx'], d3=c['dx'],
        label1='Depth', unit1='m', label2='x', unit2='m', label3='y', unit3='m',
        result=str(c['vp']))])
    sta = f.add(Task(name='stations', tool='py', inputs=[], output='stations.rsf',
                     params=dict(c), action=make_stations))
    ttp = f.add(Task(name='ttp', tool='ttfield', inputs=[vp.output, sta.output],
                     output='ttp.rsf', params={'stations': sta.output}))
    st0 = f.add(Task(name='start', tool='py', inputs=[], output='start.rsf',
                     params=dict(c), action=make_start))
    loc = f.add(Task(name='hypoloc', tool='hypoloc',
                     inputs=[pks.output, ttp.output, vp.output, st0.output],
                     output='places.rsf',
                     params={'ttp': ttp.output, 'ground': vp.output,
                             'hypo': st0.output, 'vpvs': 1.73}))

    ## each event as recorded with its picks, and its first motions on
    ## a map of the stations
    pngs = []
    for k, (a, b) in enumerate(c['shown']):
        cut = f.run(f'shown{k}.rsf', inputs=[rec], pipeline=[T.window(min1=a, max1=b)])
        its = f.add(Task(name=f'picks{k}', tool='py', inputs=['picks.rsf', 'ev.rsf'],
                         output=f'picks{k}.rsf', params={'event': k},
                         action=make_event_picks))
        pngs.append(f.add(Task(name=f'draw{k}', tool='wiggle',
                               inputs=[cut.output, its.output],
                               output=f'event{k}.png',
                               params={'skip': 2, 'picks': its.output})))
        pngs.append(f.add(Task(name=f'map{k}', tool='py',
                               inputs=['pol.rsf', sta.output],
                               output=f'map{k}.png', params={'event': k},
                               action=make_map)))
    f.result('labels', [lab, nlab, loc] + pngs)

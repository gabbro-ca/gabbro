# P and S picks with an SNR class on a downhole fibre and a 3C node array.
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
P and S picks with an SNR class on a downhole fibre and a 3C node
array, for catalogued mine events and a surface shot, and the events
found by detection.

A python action writes the records: a fibre down a hole and back up
(DAS, strain rate along the fibre) and eight surface 3C nodes, with a
shot at the surface and three mine events at 760, 1290 and 1860 m, the
P on the fibre weaker than the S. The catalogue route picks P and S
in windows predicted from the catalogue; detection finds the events
with stalta and picks the first arrival of each. Every pick gets the
SNR around it and a class, good, nominal or bad.

With DAS_NODE_DATA set to a directory holding das.rsf, catalog.csv and
das_receivers.csv (and geo_z.rsf, geo_n.rsf, geo_e.rsf and
geo_receivers.csv for the nodes), the same flow picks those instead.

    gb plan --tree
    gb run
    python3 check.py
'''
import csv
import os
import sys
from pathlib import Path

from gabbro import tools as T

## every number the example depends on; check.py reads them here
CFG = {
    'epoch'   : '2026-07-30T17:00:00.000Z',  # the records' first sample, utc
    'dur'     : 24.0,                         # [s] record length
    'd1_das'  : 0.0005,                       # [s] das sampling
    'd1_geo'  : 0.001,                        # [s] node sampling
    'nch'     : 56,                           # das channels, down and back up
    'dz'      : 20.0,                         # [m] channel spacing along the fibre
    'vp'      : 4750.0,                       # [m/s] p speed (the 2022 hyperbola fits)
    'vs'      : 2750.0,                       # [m/s] s speed, vp/vs 1.73
    'fp'      : 150.0,                        # [Hz] p wavelet frequency
    'fs'      : 90.0,                         # [Hz] s wavelet frequency
    'taup'    : 0.008,                        # [s] p wavelet decay
    'taus'    : 0.015,                        # [s] s wavelet decay
    'seed'    : 2026,                         # seed of the noise
    'geo'     : [[300, 0], [0, 300], [-300, 0], [0, -300],
                 [600, 400], [-500, 500], [-450, -550], [650, -350]],  # [m] nodes
    ## id, kind, origin [s on the record], x, y, z [m], magnitude, p and s peak over the noise
    'events'  : [
        ['shot1', 'shot',  4.0,   30.0,   0.0,    0.0, '',  30.0,  0.0],
        ['ev_g',  'mine',  8.0,  600.0,   0.0, 1000.0, 0.5,  8.0, 24.0],
        ['ev_n',  'mine', 13.0, 1200.0, 300.0,  900.0, 0.3,  3.0,  9.0],
        ['ev_b',  'mine', 18.0, 1700.0, 500.0, 1100.0, 0.1,  1.2,  3.0],
    ],
    'das_band': {'flo': 40, 'fhi': 250, 'nlo': 4, 'nhi': 4, 'pad': True},
    'das_hp'  : {'flo': 4, 'nlo': 4, 'pad': True},
    'geo_band': {'flo': 20, 'fhi': 200, 'nlo': 4, 'nhi': 4, 'pad': True},
    'geo_hp'  : {'flo': 2, 'nlo': 4, 'pad': True},
    'stalta'  : {'sta': 0.01, 'lta': 2, 'on': 4, 'off': 1.5, 'coin': 15,
                 'win': 0.3, 'sigmas': 5},
    'pick_a'  : {'before': 0.05, 'after': 0.03},   # [s] detection's first arrivals
    'pick_p'  : {'before': 0.03, 'after': 0.03},   # [s] around the predicted p
    'pick_s'  : {'before': 0.05, 'after': 0.05},   # [s] around the predicted s
    'min_sp'  : 0.05,                              # [s] s only where s less p is this or more
    'snr'     : {'noise': 0.05, 'signal': 0.03, 'gap': 0.005,
                 'good': 5.0, 'bad': 2.0},          # [s] windows; amplitude cuts
    'shown'   : [-0.05, 0.75],                     # [s] each event drawn from its origin
}

DATA_VAR = 'DAS_NODE_DATA'      # a directory of records to pick instead
FILES    = {'das': 'das.rsf', 'catalog': 'catalog.csv', 'das_rx': 'das_receivers.csv',
            'geo_z': 'geo_z.rsf', 'geo_n': 'geo_n.rsf', 'geo_e': 'geo_e.rsf',
            'geo_rx': 'geo_receivers.csv'}
NODES    = ('geo_z', 'geo_n', 'geo_e', 'geo_rx')
PICK_MIN = 4                    # the fewest windows of an event pickphase keeps


def fibre_xyz(c):
    '''
    The das channels: a fibre down a vertical hole and back up.

    Args:
        c   (dict): CFG

    Returns:
        (ndarray): x, y, z [m] of each channel, z down, shape (nch, 3)
    '''
    import numpy as np
    half = c['nch'] // 2
    k    = np.arange(c['nch'])
    z    = c['dz'] * np.where(k < half, k, c['nch'] - 1 - k)
    return np.c_[np.zeros(k.size), np.zeros(k.size), z]


def node_xyz(c):
    '''the nodes' x, y, z [m], at the surface.'''
    import numpy as np
    return np.array([[x, y, 0.0] for x, y in c['geo']])


def wavelet(s, f, tau):
    '''a causal decaying sine, zero before its onset at s = 0.'''
    import numpy as np
    sp = np.clip(s, 0, None)
    return np.where(s >= 0, np.sin(2 * np.pi * f * sp) * np.exp(-sp / tau), 0.0)


def make_record(inputs, output, params):
    '''
    Write one synthetic record: the das, or one component of the nodes.

    Args:
        inputs  (list): none
        output  (str): the rsf file to write, packed
        params  (dict): CFG and 'part', one of das, z, n, e

    Returns:
        None; the record is written at output
    '''
    import numpy as np
    import gabbro
    c    = params
    part = c['part']
    das  = part == 'das'
    d1   = c['d1_das'] if das else c['d1_geo']
    rxyz = fibre_xyz(c) if das else node_xyz(c)
    t    = np.arange(int(round(c['dur'] / d1))) * d1
    rng  = np.random.default_rng([c['seed'], 'das z n e'.split().index(part)])
    rec  = rng.standard_normal((rxyz.shape[0], t.size))
    for _, kind, t0, x, y, z, _, ap, as_ in c['events']:
        ray  = rxyz - [x, y, z]
        dist = np.linalg.norm(ray, axis=1)
        cosz = np.abs(ray[:, 2]) / dist
        hor  = np.sqrt(1 - cosz ** 2)
        az   = np.arctan2(ray[:, 0], ray[:, 1])
        ## das: strain along a vertical fibre, p by cos^2 of the ray to
        ## it, s by sin 2 of it; nodes: p on z by the cosine of
        ## incidence, s on the horizontals split by azimuth
        if das:
            gp = np.maximum(cosz ** 2, 0.15)
            gs = np.maximum(2 * cosz * hor, 0.15)
            fall = np.minimum(1.0, (60.0 / dist) ** 2)
        else:
            gp = {'z': np.maximum(cosz, 0.2), 'n': hor * np.cos(az), 'e': hor * np.sin(az)}[part]
            gs = {'z': 0.3 * hor, 'n': np.abs(np.sin(az)) + 0.3, 'e': np.abs(np.cos(az)) + 0.3}[part]
            fall = np.minimum(1.0, (300.0 / dist) ** 2)
        if kind == 'shot':
            gp = gp * fall
        for i in range(rxyz.shape[0]):
            rec[i] += ap * gp[i] * wavelet(t - t0 - dist[i] / c['vp'], c['fp'], c['taup'])
            if as_ > 0:
                rec[i] += as_ * gs[i] * wavelet(t - t0 - dist[i] / c['vs'], c['fs'], c['taus'])
    axes = [gabbro.Axis(n=t.size, d=d1, o=0.0, label='Time', unit='s'),
            gabbro.Axis(n=rxyz.shape[0], d=1.0, o=0.0, label='Channel' if das else 'Station')]
    out  = gabbro.create(output, axes, keys={'epoch1': c['epoch']}, pack=True)
    out.array[:] = rec.astype(np.float32)
    out.close()


def make_catalog(inputs, output, params):
    '''write the catalogue as a csv: id, kind, origin_utc, x, y, z, mag.'''
    import numpy as np
    t0 = np.datetime64(params['epoch'].rstrip('Z'), 'ns')
    with open(output, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['id', 'kind', 'origin_utc', 'x', 'y', 'z', 'mag'])
        for eid, kind, ot, x, y, z, mag, _, _ in params['events']:
            utc = t0 + np.timedelta64(int(round(ot * 1e9)), 'ns')
            w.writerow([eid, kind, f'{utc}Z', x, y, z, mag])


def make_receivers(inputs, output, params):
    '''write the receivers as a csv: trace, x, y, z, in trace order.'''
    xyz = fibre_xyz(params) if params['part'] == 'das' else node_xyz(params)
    with open(output, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['trace', 'x', 'y', 'z'])
        for i, r in enumerate(xyz):
            w.writerow([i] + ['%g' % v for v in r])


def read_rows(path):
    '''the rows of a csv as dicts.'''
    with open(path, newline='') as f:
        return list(csv.DictReader(f))


def to_xyz(rows, ref):
    '''
    Positions in metres, z down, from rows of x, y, z, or of lon, lat
    with depth (down) or elev (up), lon and lat made metres east and
    north of ref on a sphere: enough across a few kilometres.

    Args:
        rows    (list): csv rows as dicts
        ref     (tuple): lon, lat [deg] of the local origin, or None

    Returns:
        (ndarray): x, y, z [m], shape (len(rows), 3)
    '''
    import numpy as np
    if 'x' in rows[0]:
        return np.array([[float(r['x']), float(r['y']), float(r['z'])] for r in rows])
    if ref is None:
        raise ValueError('rows of lon and lat need a reference: the first row of das_receivers.csv')
    lon = np.array([float(r['lon']) for r in rows])
    lat = np.array([float(r['lat']) for r in rows])
    z   = np.array([float(r['depth']) if 'depth' in r else -float(r['elev']) for r in rows])
    rad = 6371000.0 * np.pi / 180.0
    return np.c_[(lon - ref[0]) * rad * np.cos(np.radians(ref[1])), (lat - ref[1]) * rad, z]


def reference(das_rx):
    '''the local origin: the first das channel's lon and lat, if given so.'''
    r = read_rows(das_rx)[0]
    return (float(r['lon']), float(r['lat'])) if 'lon' in r else None


def record_info(path):
    '''
    epoch1 as datetime64[ns], o1 [s], d1 [s] and the traces of a
    record. epoch1 is the utc of axis 1's zero, so sample j is at
    epoch1 + o1 + j d1 (docs/specs/rsf-v1.md, "Absolute time").
    '''
    import numpy as np
    import gabbro
    h  = gabbro.open(path).header
    ep = h.get('epoch1')
    if ep is None:
        raise ValueError(f'{path} has no epoch1, the utc of its time axis\'s zero (the first '
                         f'sample is at epoch1 + o1); give it with gbput o1=0 '
                         f'epoch1=YYYY-MM-DDTHH:MM:SS.sssZ, the utc of the first sample')
    return (np.datetime64(f'{ep}'.strip('"').rstrip('Z'), 'ns'), float(h.get('o1', 0.0)),
            float(h['d1']), int(h.get('n2', 1)))


def reached(sxyz, rxyz, params):
    '''
    The traces each event gets a window on: all of them for the p; for
    the s those whose predicted s less p is min_sp or more, so that an
    s window never reaches back over the p.

    Args:
        sxyz    (ndarray): the events' x, y, z [m], shape (events, 3)
        rxyz    (ndarray): the receivers' x, y, z [m], shape (traces, 3)
        params  (dict): phase (p or s), vp, vs [m/s], min_sp [s]

    Returns:
        (ndarray): bool, shape (events, traces)
    '''
    import numpy as np
    d = np.linalg.norm(rxyz[None, :, :] - sxyz[:, None, :], axis=2)
    if params['phase'] == 'p':
        return np.ones(d.shape, dtype=bool)
    return d * (1 / params['vs'] - 1 / params['vp']) >= params['min_sp']


def make_windows(inputs, output, params):
    '''
    Write a trigger table, laid out as stalta's trigout= is, that begins
    at each catalogued event's predicted arrival on each trace, for
    pickphase trig= to search around.

    Args:
        inputs  (list): the record, catalog.csv, its receivers, das_receivers.csv
        output  (str): the rsf table to write
        params  (dict): phase (p or s), vp, vs [m/s], min_sp, after [s]

    Returns:
        None; the table is written at output
    '''
    import numpy as np
    import gabbro
    ep, o1, d1, ntr = record_info(inputs[0])
    ref  = reference(inputs[3])
    cat  = read_rows(inputs[1])
    rxyz = to_xyz(read_rows(inputs[2]), ref)
    if rxyz.shape[0] != ntr:
        raise ValueError(f'{inputs[0]} has {ntr} traces and {inputs[2]} lists {rxyz.shape[0]}')
    vel  = params['vp'] if params['phase'] == 'p' else params['vs']
    sxyz = to_xyz(cat, ref)
    ok   = reached(sxyz, rxyz, params)
    rows = []
    for k, ev in enumerate(cat):
        t0 = (np.datetime64(ev['origin_utc'].rstrip('Z'), 'ns') - ep) / np.timedelta64(1, 's')
        d  = np.linalg.norm(rxyz - sxyz[k], axis=1)
        tt = t0 + d / vel
        for i in np.argsort(tt, kind='stable'):
            if ok[k, i]:
                rows.append([k, i, tt[i], tt[i] + params['after']])
    tab = np.array(rows, dtype=np.float64)
    out = gabbro.create(output, [gabbro.Axis(n=4), gabbro.Axis(n=tab.shape[0], label='Trigger')],
                        dtype='float64', keys={'record_epoch1': f'{ep}Z'}, pack=True)
    out.array[:] = tab
    out.close()


def snr_class(s, good, bad):
    '''good at good or above, bad below bad (or nan), nominal between.'''
    return 'good' if s >= good else ('nominal' if s >= bad else 'bad')


def make_table(inputs, output, params):
    '''
    Write every pick as a csv row: event, id, record, trace, phase,
    time on the record, utc, snr and class; and print a line per event.

    Args:
        inputs  (list): catalog.csv, then a band record, picks and
                        eventsout= for each set of params['sets']
        output  (str): the csv to write
        params  (dict): sets ([record, phase] each, three inputs each,
                        in order), snr windows and cuts, detected (true
                        when the events are stalta's, not the catalogue's)

    Returns:
        None; the table is written at output
    '''
    import numpy as np
    import gabbro
    q    = params['snr']
    ids  = [r['id'] for r in read_rows(inputs[0])]
    rows = []
    for j, (rec, ph) in enumerate(params['sets']):
        band, picks, events = inputs[1 + 3 * j:4 + 3 * j]
        ep, o1, d1, ntr = record_info(band)
        x   = np.asarray(gabbro.open(band).array, dtype=np.float64).reshape(ntr, -1)
        pk  = np.asarray(gabbro.open(picks).array, dtype=np.float64).reshape(-1, 5)
        ev  = np.asarray(gabbro.open(events).array, dtype=np.float64).reshape(-1, 3)
        nn, ns, gap = (int(round(q[k] / d1)) for k in ('noise', 'signal', 'gap'))
        for e, sta, _, tp, _ in pk:
            idx = int(ev[int(e), 0])
            t   = ev[int(e), 1] + tp
            i   = int(round((t - o1) / d1))
            tr  = x[int(sta)]
            s   = float('nan')
            if i - gap - nn >= 0 and i + ns <= tr.size:
                s = np.sqrt(np.mean(tr[i:i + ns] ** 2) / np.mean(tr[i - gap - nn:i - gap] ** 2))
            utc = ep + np.timedelta64(int(round(t * 1e9)), 'ns')
            eid = f'det{idx}' if params['detected'] else ids[idx]
            rows.append([idx, eid, rec, int(sta), ph, f'{t:.4f}', f'{utc}Z',
                         f'{s:.2f}', snr_class(s, q['good'], q['bad'])])
    with open(output, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['event', 'id', 'record', 'trace', 'phase', 'time_s', 'utc', 'snr', 'class'])
        w.writerows(rows)
    for rec, ph in params['sets']:
        for eid in dict.fromkeys(r[1] for r in rows if r[2] == rec and r[4] == ph):
            s = np.array([float(r[7]) for r in rows if (r[1], r[2], r[4]) == (eid, rec, ph)])
            print(f'{rec:4s} {eid:6s} {ph}  {s.size:3d} picks  median snr {np.nanmedian(s):6.2f}  '
                  f'{snr_class(np.nanmedian(s), q["good"], q["bad"])}')


def make_events(inputs, output, params):
    '''
    Write one row per catalogued event, record and phase: its magnitude,
    the distance to the nearest receiver, the picks, their median snr
    and the class of the median.

    Args:
        inputs  (list): picks.csv, catalog.csv, das_receivers.csv, and
                        geo_receivers.csv where the nodes were picked
        output  (str): the csv to write
        params  (dict): the snr cuts

    Returns:
        None; the table is written at output
    '''
    import numpy as np
    q    = params['snr']
    pk   = read_rows(inputs[0])
    cat  = read_rows(inputs[1])
    ref  = reference(inputs[2])
    sxyz = to_xyz(cat, ref)
    rx   = {'das': to_xyz(read_rows(inputs[2]), ref)}
    if len(inputs) > 3:
        rx['geo'] = to_xyz(read_rows(inputs[3]), ref)
    with open(output, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['id', 'kind', 'mag', 'record', 'phase', 'distance_m', 'picks',
                    'median_snr', 'class'])
        for k, ev in enumerate(cat):
            for rec in rx:
                d = np.linalg.norm(rx[rec] - sxyz[k], axis=1).min()
                for ph in ('P', 'S'):
                    s = [float(r['snr']) for r in pk
                         if (r['id'], r['record'], r['phase']) == (ev['id'], rec, ph)]
                    med = float(np.nanmedian(s)) if s else float('nan')
                    w.writerow([ev['id'], ev['kind'], ev.get('mag', ''), rec, ph, f'{d:.0f}',
                                len(s), f'{med:.2f}', snr_class(med, q['good'], q['bad']) if s else ''])


def shown_windows(cat, ep, o1, d1, nt, shown):
    '''
    The part of each catalogued event's window that is on the record.

    Args:
        cat     (list): the catalogue's rows
        ep      (datetime64): the record's epoch1
        o1      (float): [s] the record's first time
        d1      (float): [s] the record's sampling
        nt      (int): the record's samples
        shown   (list): [s] the window's start and end after each origin

    Returns:
        (list): for each event with any of its window on the record,
                its row, its origin [s on the record], its first and one
                past its last sample, and the top and bottom edges of
                its samples [s after the origin], half a sample beyond
                the first and last
    '''
    import numpy as np
    a, b = shown
    on   = []
    for ev in cat:
        t0 = (np.datetime64(ev['origin_utc'].rstrip('Z'), 'ns') - ep) / np.timedelta64(1, 's')
        i0 = min(max(0, int(round((t0 + a - o1) / d1))), nt)
        i1 = min(max(0, int(round((t0 + b - o1) / d1))), nt)
        if i1 > i0:
            on.append((ev, t0, i0, i1, o1 + (i0 - 0.5) * d1 - t0, o1 + (i1 - 0.5) * d1 - t0))
    return on


def draw_events(inputs, output, params):
    '''
    Draw each catalogued event on the fibre, from its origin on, with
    its p picks in blue and its s picks in red. A window is cut to the
    record, and an event with none of its window on the record is left
    out.

    Args:
        inputs  (list): the das band, picks.csv, catalog.csv
        output  (str): the png to write
        params  (dict): shown, the window [s] after each origin; the snr cuts

    Returns:
        None; the figure is written at output
    '''
    import numpy as np
    import gabbro
    from matplotlib.figure import Figure
    ep, o1, d1, ntr = record_info(inputs[0])
    x   = np.asarray(gabbro.open(inputs[0]).array, dtype=np.float32).reshape(ntr, -1)
    pk  = read_rows(inputs[1])
    on  = shown_windows(read_rows(inputs[2]), ep, o1, d1, x.shape[1], params['shown'])
    fig = Figure(figsize=(3.2 * max(1, len(on)), 4.5))
    if not on:
        ax = fig.add_subplot(1, 1, 1)
        ax.text(0.5, 0.5, 'no catalogued event on the record', ha='center', va='center')
        ax.set_axis_off()
    for k, (ev, t0, i0, i1, top, bot) in enumerate(on):
        win = x[:, i0:i1]
        clip = np.quantile(np.abs(win), 0.99) or 1.0
        ax  = fig.add_subplot(1, len(on), k + 1)
        ax.imshow(win.T, aspect='auto', cmap='gray', vmin=-clip, vmax=clip,
                  extent=[-0.5, ntr - 0.5, bot, top])
        cls = []
        for ph, col in (('P', 'tab:blue'), ('S', 'tab:red')):
            sel = [r for r in pk if (r['id'], r['record'], r['phase']) == (ev['id'], 'das', ph)]
            ax.plot([int(r['trace']) for r in sel], [float(r['time_s']) - t0 for r in sel],
                    '_', color=col, markersize=7, markeredgewidth=2)
            med = np.nanmedian([float(r['snr']) for r in sel]) if sel else float('nan')
            cls.append(f"{ph} {snr_class(med, params['good'], params['bad']) if sel else 'none'}")
        ax.set_ylim(bot, top)
        ax.set_title(f"{ev['id']} ({ev['kind']}): {', '.join(cls)}", fontsize=9)
        ax.set_xlabel('Channel')
        if k == 0:
            ax.set_ylabel('Time after origin (s)')
    fig.tight_layout()
    fig.savefig(output, format='png', dpi=100)


def sources(f, c):
    '''
    The records and tables: DAS_NODE_DATA's files when it is set, the
    synthetic ones otherwise; the nodes only when all four are there.
    The records are fetched trusted, hashed once; the csv tables are
    not, so that an edit of one reruns what reads it.

    Args:
        f   : the flow
        c   (dict): CFG

    Returns:
        (dict): a path for each key of FILES the flow has
    '''
    from gabbro.flow import Task
    root = os.environ.get(DATA_VAR)
    if root:
        have = {k: Path(root) / v for k, v in FILES.items()}
        keys = [k for k in FILES if k not in NODES or all(have[n].exists() for n in NODES)]
        return {k: f.fetch(str(have[k]), trust=not FILES[k].endswith('.csv')) for k in keys}
    src = {}
    for part, key in (('das', 'das'), ('z', 'geo_z'), ('n', 'geo_n'), ('e', 'geo_e')):
        src[key] = f.add(Task(name=key, tool='py', inputs=[], output=FILES[key],
                              params=dict(c, part=part), action=make_record)).output
    src['catalog'] = f.add(Task(name='catalog', tool='py', inputs=[], output=FILES['catalog'],
                                params={'epoch': c['epoch'], 'events': c['events']},
                                action=make_catalog)).output
    for part, key in (('das', 'das_rx'), ('geo', 'geo_rx')):
        src[key] = f.add(Task(name=key, tool='py', inputs=[], output=FILES[key],
                              params=dict(c, part=part), action=make_receivers)).output
    return src


def phases(src, c, vel):
    '''
    The phases each record is picked for. A phase is left out, with a
    line on stderr, where no event has a window on PICK_MIN traces or
    more, so that it ends with no picks and not the run with an error.

    Args:
        src     (dict): the records and tables, as sources() gives them
        c       (dict): CFG
        vel     (dict): vp, vs [m/s] and min_sp [s]

    Returns:
        (dict): das, and geo where the nodes are there, each to its
                phases, p, s or both
    '''
    import numpy as np
    if os.environ.get(DATA_VAR):
        ref  = reference(src['das_rx'])
        sxyz = to_xyz(read_rows(src['catalog']), ref)
        rx   = {k: to_xyz(read_rows(src[f'{k}_rx']), ref) for k in ('das', 'geo')
                if f'{k}_rx' in src}
    else:
        sxyz = np.array([e[3:6] for e in c['events']], dtype=np.float64)
        rx   = {'das': fibre_xyz(c), 'geo': node_xyz(c)}
    out = {}
    for rec, rxyz in rx.items():
        out[rec] = []
        for ph in ('p', 's'):
            most = int(reached(sxyz, rxyz, dict(vel, phase=ph)).sum(axis=1).max(initial=0))
            if most >= PICK_MIN:
                out[rec].append(ph)
                continue
            why = (f'; a trace gets an s window only where its predicted s less p is '
                   f'min_sp={vel["min_sp"]:g} s or more' if ph == 's' else '')
            print(f'{rec} {ph.upper()}: not picked: no event has more than {most} window(s), '
                  f'and pickphase keeps an event with {PICK_MIN} picks or more{why} '
                  f'(README.md, step 3)', file=sys.stderr)
    return out


def build(f):
    '''declare the flow's tasks.

    Args:
        f : the flow

    Returns:
        None
    '''
    from gabbro.flow import Task
    c     = CFG
    src   = sources(f, c)
    nodes = 'geo_z' in src
    vel   = {'vp': c['vp'], 'vs': c['vs'], 'min_sp': c['min_sp']}

    ## the band, for detection and snr; the record high-passed a decade
    ## below it, for the picks
    das_band = f.run('das_band.rsf', inputs=[src['das']], pipeline=[T.bandpass(**c['das_band'])])
    das_hp   = f.run('das_hp.rsf', inputs=[src['das']], pipeline=[T.bandpass(**c['das_hp'])])

    ## detection on the fibre: stalta's events, the first arrival of each;
    ## a record where stalta finds no event, or no event keeps four picks
    ## at three stations, is written with no rows (none=empty), and the
    ## run goes on
    f.run('das_events.rsf', inputs=[das_band],
          pipeline=[T.stalta(**c['stalta'], trigout='das_trig.rsf', none='empty')])
    f.run('das_first.rsf', inputs=[das_hp, 'das_trig.rsf'],
          pipeline=[T.pickphase(**c['pick_a'], trig='das_trig.rsf', eventsout='das_first_ev.rsf',
                                none='empty')])
    det = f.add(Task(name='detected', tool='py', output='detected.csv',
                     inputs=[src['catalog'], das_band.output, 'das_first.rsf', 'das_first_ev.rsf'],
                     params={'sets': [['das', 'P']], 'snr': c['snr'], 'detected': True},
                     action=make_table))

    ## the catalogue route: p and s searched around their predicted times;
    ## a phase where no event keeps four picks at three stations, as for
    ## a catalogue of events off the record, is written with no picks
    ## (none=empty), and the run goes on to the tables and the figure
    recs = [('das', src['das'], das_hp.output, das_hp.output, src['das_rx'])]
    if nodes:
        geo_h = f.run('geo_h.rsf', inputs=[src['geo_n'], src['geo_e']],
                      pipeline=[T.math(east=src['geo_e'], result='sqrt(input*input+east*east)')])
        geoz_hp = f.run('geoz_hp.rsf', inputs=[src['geo_z']], pipeline=[T.bandpass(**c['geo_hp'])])
        geoh_hp = f.run('geoh_hp.rsf', inputs=[geo_h], pipeline=[T.bandpass(**c['geo_hp'])])
        recs.append(('geo', src['geo_z'], geoz_hp.output, geoh_hp.output, src['geo_rx']))
    bands = {'das': (das_band.output, das_band.output)}
    if nodes:
        geoz_band = f.run('geoz_band.rsf', inputs=[src['geo_z']], pipeline=[T.bandpass(**c['geo_band'])])
        geoh_band = f.run('geoh_band.rsf', inputs=[geo_h], pipeline=[T.bandpass(**c['geo_band'])])
        bands['geo'] = (geoz_band.output, geoh_band.output)
    pick = phases(src, c, vel)
    sets, ins = [], [src['catalog']]
    for rec, raw, hp_p, hp_s, rx in recs:
        for ph, hp, band in (('p', hp_p, bands[rec][0]), ('s', hp_s, bands[rec][1])):
            if ph not in pick[rec]:
                continue
            win = f.add(Task(name=f'{rec}_{ph}win', tool='py', output=f'{rec}_{ph}win.rsf',
                             inputs=[raw, src['catalog'], rx, src['das_rx']],
                             params=dict(vel, phase=ph, after=c[f'pick_{ph}']['after']),
                             action=make_windows))
            evo = f'{rec}_{ph}ev.rsf'
            pks = f.run(f'{rec}_{ph}.rsf', inputs=[hp, win.output],
                        pipeline=[T.pickphase(**c[f'pick_{ph}'], trig=win.output, eventsout=evo,
                                              none='empty')])
            sets.append([rec, ph.upper()])
            ins += [band, pks.output, evo]
    tab = f.add(Task(name='picks', tool='py', output='picks.csv', inputs=ins,
                     params={'sets': sets, 'snr': c['snr'], 'detected': False},
                     action=make_table))
    evs = f.add(Task(name='events', tool='py', output='events.csv',
                     inputs=[tab.output, src['catalog'], src['das_rx']] + ([src['geo_rx']] if nodes else []),
                     params={'snr': c['snr']}, action=make_events))
    fig = f.add(Task(name='draw', tool='py', output='events.png',
                     inputs=[das_band.output, tab.output, src['catalog']],
                     params={'shown': c['shown'], 'good': c['snr']['good'], 'bad': c['snr']['bad']}, action=draw_events))
    f.result('picks', [det, tab, evs, fig])

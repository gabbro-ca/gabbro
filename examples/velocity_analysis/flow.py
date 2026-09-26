# velocity analysis of three synthetic CMP gathers of known velocity.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
#
# Copyright 2026 The gabbro authors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
velocity analysis of three synthetic CMP gathers with known rms
velocities: a semblance scan, an automatic pick, moveout correction
with the picked velocities, and a stack.

Each gather is made inside the flow by math: four reflections, each a
Ricker wavelet on its own hyperbola t = sqrt(t0^2 + x^2 / v^2), the
velocity rising with t0 and differing from gather to gather, plus
seeded noise. f.map runs one velan scan over the three gathers; a
python action picks each scan's semblance maxima into an rms velocity
trace, which nmo reads through vel= before the gather is stacked.

    gb plan --tree
    gb run
    python3 check.py
'''
from gabbro import tools as T
from gabbro.flow import Task

## every number the example depends on; check.py reads them here
CFG = {
    'nt'    : 500,                    # samples per trace
    'dt'    : 0.004,                  # [s] sample interval
    'nx'    : 30,                     # traces per gather
    'dx'    : 0.04,                   # [km] offset spacing
    'ox'    : 0.04,                   # [km] nearest offset
    'freq'  : 20.0,                   # [Hz] Ricker peak frequency
    't0'    : [0.6, 1.0, 1.4, 1.8],   # [s] zero-offset times
    'amp'   : [1.0, 0.8, 0.7, 0.6],   # reflection amplitudes
    'grad'  : 0.4,                    # [km/s/s] rise of vrms with t0
    'v0'    : {'cmp-a': 1.5,          # [km/s] vrms at t0 = 0, per gather
               'cmp-b': 1.7,
               'cmp-c': 1.9},
    'var'   : 0.01,                   # noise variance
    'seed'  : 1,                      # first noise seed, one per gather
    'vmin'  : 1.4,                    # [km/s] first trial velocity
    'dv'    : 0.02,                   # [km/s] trial velocity step
    'nv'    : 81,                     # trial velocities
    'rect'  : 5,                      # semblance window half-width plus one
    'thresh': 0.3,                    # least semblance a pick may have
    'gap'   : 0.2,                    # [s] least time between picks
    'frac'  : 0.95,                   # share of a peak its centroid takes in
    'half'  : 0.04,                   # [s] time half-width of the centroid
    'size'  : [10.0, 5.0],            # [in] figure width and height
    'dpi'   : 100,                    # [dots/in] figure resolution
}


def vrms(name, t0):
    '''the true rms velocity of a gather at a zero-offset time.

    Args:
        name : the gather, a key of CFG['v0']
        t0   : [s] zero-offset time

    Returns:
        [km/s] the velocity the gather was made with
    '''
    return CFG['v0'][name] + CFG['grad'] * t0


def hyperbola(t0, v, amp, freq):
    '''a math expression for one Ricker reflection on its hyperbola.

    Args:
        t0   : [s] zero-offset time
        v    : [km/s] rms velocity
        amp  : peak amplitude
        freq : [Hz] Ricker peak frequency

    Returns:
        the expression, in x1 (time) and x2 (offset)
    '''
    arg = f'(pi*{freq}*(x1-sqrt({t0}^2+x2^2/{v}^2)))^2'
    return f'{amp}*(1-2*{arg})*exp(-{arg})'


def pick(inputs, output, params):
    '''pick a semblance scan's maxima into an rms velocity trace.

    A peak is a time whose best semblance is a local maximum of at
    least thresh, and the greatest within gap of it. Its pick is the
    semblance-weighted centroid, in time and velocity, of the scan
    within half seconds of the peak, over the samples whose semblance
    is at least frac of the greatest there: the centre of the peak,
    not its single highest sample, which sits a few samples off the
    event on a tilted ridge. The trace holds the picks on the scan's
    time axis, linear between them and constant beyond the ends.

    Args:
        inputs : [the velan scan], time on axis 1, velocity on axis 2
        output : the rms velocity trace to write
        params : thresh, gap [s], frac, half [s], as above

    Returns:
        None; the trace is written at output
    '''
    import numpy as np
    import gabbro

    scan        = gabbro.open(inputs[0])
    at, av      = scan.axes[0], scan.axes[1]
    sem         = np.asarray(scan.array, dtype=np.float64)
    best        = sem.max(axis=0)
    peak        = np.r_[False, (best[1:-1] >= best[:-2]) &
                        (best[1:-1] > best[2:]), False]
    cand        = [i for i in np.argsort(-best) if peak[i]
                   and best[i] >= params['thresh']]
    gap         = round(params['gap'] / at.d)
    kept        = []
    for i in cand:
        if all(abs(i - k) >= gap for k in kept):
            kept.append(int(i))

    ## each pick: the centroid of the peak's top, not its top sample
    half        = round(params['half'] / at.d)
    t           = at.o + at.d * np.arange(at.n)
    v           = av.o + av.d * np.arange(av.n)
    times, vels = [], []
    for i in sorted(kept):
        lo, hi = max(i - half, 0), min(i + half + 1, at.n)
        sub    = sem[:, lo:hi]
        wts    = np.where(sub >= params['frac'] * sub.max(), sub, 0.0)
        times.append(float(wts.sum(axis=0) @ t[lo:hi] / wts.sum()))
        vels.append(float(wts.sum(axis=1) @ v / wts.sum()))
    out = gabbro.create(output, [gabbro.Axis(n=at.n, d=at.d, o=at.o,
                                             label=at.label, unit=at.unit)],
                        pack=True)
    out.array[:] = np.interp(t, times, vels)
    out.close()


def draw(inputs, output, params):
    '''one gather, its scan with the picked and true velocities, and
    the gather after moveout correction.

    Args:
        inputs : [gather, scan, picked velocity, corrected gather]
        output : the png to write
        params : true (t0, v) pairs, size, dpi

    Returns:
        None; the png is written at output
    '''
    import numpy as np
    import gabbro
    import gabbro.plot as gp
    from matplotlib.figure import Figure

    fig = Figure(figsize=params['size'], dpi=params['dpi'])
    axs = fig.subplots(1, 3)
    gp.wiggle(gabbro.open(inputs[0]), ax=axs[0], title='gather')
    scan = gabbro.open(inputs[1])
    gp.grey(scan, ax=axs[1], cmap='viridis', title='semblance')
    vel  = gabbro.open(inputs[2])
    t    = vel.axes[0].o + vel.axes[0].d * np.arange(vel.axes[0].n)
    axs[1].plot(np.asarray(vel.array), t, color='white', linewidth=1.0,
                label='picked')
    tt, vv = zip(*params['true'])
    axs[1].plot(vv, tt, 'o', markerfacecolor='none', color='red',
                label='true')
    axs[1].legend(loc='upper right')
    gp.wiggle(gabbro.open(inputs[3]), ax=axs[2], title='corrected')
    fig.tight_layout()
    fig.savefig(output, format='png')


def build(f):
    '''declare the three gathers and their analysis.

    Args:
        f : the flow

    Returns:
        None
    '''
    c     = CFG
    grid  = dict(n1=c['nt'], n2=c['nx'], d1=c['dt'], d2=c['dx'], o2=c['ox'],
                 label2='Offset')
    names = sorted(c['v0'])

    cmps = []
    for i, name in enumerate(names):
        expr = '+'.join(hyperbola(t0, vrms(name, t0), a, c['freq'])
                        for t0, a in zip(c['t0'], c['amp']))
        cmps.append(f.run(f'{name}.rsf', pipeline=[
            T.math(result=expr, **grid),
            T.noise(seed=c['seed'] + i, var=c['var'])]))

    scans = f.map('{stem}-scan.rsf', cmps, pipeline=[
        T.velan(v0=c['vmin'], dv=c['dv'], nv=c['nv'], rect=c['rect'])])

    vels, nmos, stacks = [], [], []
    for name, cmp, scan in zip(names, cmps, scans):
        vel = f.add(Task(name=f'pick-{name}', tool='py', inputs=[scan.output],
                         output=f'{name}-vel.rsf', action=pick,
                         params={k: c[k] for k in ('thresh', 'gap', 'frac',
                                                   'half')}))
        nmo = f.run(f'{name}-nmo.rsf', inputs=[cmp, vel],
                    pipeline=[T.nmo(vel=vel.output)])
        vels.append(vel)
        nmos.append(nmo)
        stacks.append(f.run(f'{name}-stack.rsf', inputs=[nmo],
                            pipeline=[T.stack(axis=2)]))

    first = names[0]
    png   = f.add(Task(name='draw', tool='py',
                       inputs=[cmps[0].output, scans[0].output,
                               vels[0].output, nmos[0].output],
                       output='velan.png', action=draw,
                       params={'true': [[t0, vrms(first, t0)]
                                        for t0 in c['t0']],
                               'size': c['size'], 'dpi': c['dpi']}))
    f.result('velocities', vels)
    f.result('stacks', stacks + [png])

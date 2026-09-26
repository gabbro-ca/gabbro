# the slant stack of known linear events, and its dot-product test.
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
the slant stack of known linear events, and the dot-product test of
its adjoint.

The gather is made inside the flow by math: three Ricker events on
lines t = tau + p x, each with its own intercept and slope. slant
maps each line to a point of the tau-p panel. The dot-product test
takes a random gather x and a random panel y (noise rep=y over the
shapes of the gather and the panel) and applies slant to x and slant
inv=y to y, so check.py can compare <L x, y> with <x, L' y>.

    gb plan --tree
    gb run
    python3 check.py
'''
from gabbro import tools as T
from gabbro.flow import Task

## every number the example depends on; check.py reads them here
CFG = {
    'nt'    : 300,                    # samples per trace
    'dt'    : 0.004,                  # [s] sample interval
    'nx'    : 48,                     # traces
    'dx'    : 0.025,                  # [km] trace spacing
    'ox'    : 0.0,                    # [km] offset of the first trace
    'freq'  : 25.0,                   # [Hz] Ricker peak frequency
    'tau'   : [0.2, 0.5, 0.8],        # [s] intercepts of the events
    'p'     : [0.2, 0.5, -0.2],       # [s/km] slopes of the events
    'amp'   : [1.0, -0.8, 0.6],       # event amplitudes
    'p0'    : -0.6,                   # [s/km] first slope of the panel
    'dp'    : 0.02,                   # [s/km] slope step
    'np'    : 61,                     # slopes
    'seeds' : [21, 22],               # seeds of the random x and y
    'size'  : [9.0, 5.0],             # [in] figure width and height
    'dpi'   : 100,                    # [dots/in] figure resolution
}


def line(tau, p, amp, freq):
    '''a math expression for one Ricker event on the line t = tau + p x.

    Args:
        tau  : [s] intercept
        p    : [s/km] slope
        amp  : peak amplitude
        freq : [Hz] Ricker peak frequency

    Returns:
        the expression, in x1 (time) and x2 (offset)
    '''
    arg = f'(pi*{freq}*(x1-{tau}-{p}*x2))^2'
    return f'{amp}*(1-2*{arg})*exp(-{arg})'


def draw(inputs, output, params):
    '''the gather and its tau-p panel, side by side.

    Args:
        inputs : [gather, panel]
        output : the png to write
        params : titles, size, dpi

    Returns:
        None; the png is written at output
    '''
    import gabbro
    import gabbro.plot as gp
    from matplotlib.figure import Figure

    fig = Figure(figsize=params['size'], dpi=params['dpi'])
    axs = fig.subplots(1, 2, sharey=True)
    for ax, path, title in zip(axs, inputs, params['titles']):
        gp.grey(gabbro.open(path), ax=ax, title=title)
    fig.tight_layout()
    fig.savefig(output, format='png')


def build(f):
    '''declare the gather, its panel, and the dot-product test.

    Args:
        f : the flow

    Returns:
        None
    '''
    c    = CFG
    grid = dict(n1=c['nt'], n2=c['nx'], d1=c['dt'], d2=c['dx'], o2=c['ox'],
                label2='Offset')
    scan = dict(p0=c['p0'], dp=c['dp'], np=c['np'])
    expr = '+'.join(line(tau, p, a, c['freq'])
                    for tau, p, a in zip(c['tau'], c['p'], c['amp']))

    gather = f.run('gather.rsf', pipeline=[T.math(result=expr, **grid)])
    panel  = f.run('taup.rsf', inputs=[gather], pipeline=[T.slant(**scan)])

    x   = f.run('x.rsf', inputs=[gather],
                pipeline=[T.noise(rep=True, seed=c['seeds'][0])])
    y   = f.run('y.rsf', inputs=[panel],
                pipeline=[T.noise(rep=True, seed=c['seeds'][1])])
    lx  = f.run('lx.rsf', inputs=[x], pipeline=[T.slant(**scan)])
    lty = f.run('lty.rsf', inputs=[y], pipeline=[T.slant(inv=True)])

    png = f.add(Task(name='draw', tool='py',
                     inputs=[gather.output, panel.output],
                     output='taup.png', action=draw,
                     params={'titles': ['gather', 'tau-p panel'],
                             'size': c['size'], 'dpi': c['dpi']}))
    f.result('taup', [panel, png])
    f.result('dot-product test', [lx, lty])

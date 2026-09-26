# dip estimation, and smoothing along the dip against across traces.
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
dip estimation by plane-wave destruction, and smoothing along the dip
it finds, against smoothing across traces that ignores it.

The panel is made inside the flow by math: Ricker events on parallel
lines t = tau + p x, plus seeded noise. dip estimates the slope field
from the noisy panel alone. f.map then runs the same two smoothers
over the noise-free panel and the noisy one: pwsmooth along the
estimated dip (the dip file is part of each element, since pwsmooth
reads it through dip=) and smooth across traces with the same
half-width.

    gb plan --tree
    gb run
    python3 check.py
'''
from gabbro import tools as T
from gabbro.flow import Task

## every number the example depends on; check.py reads them here
CFG = {
    'nt'    : 250,                    # samples per trace
    'dt'    : 0.004,                  # [s] sample interval
    'nx'    : 60,                     # traces
    'dx'    : 0.025,                  # [km] trace spacing
    'tau'   : [0.12, 0.3, 0.45, 0.6], # [s] event intercepts
    'amp'   : [1.0, -0.8, 0.6, -0.9], # event amplitudes
    'p'     : 0.12,                   # [s/km] slope: 0.75 samples per trace
    'freq'  : 25.0,                   # [Hz] Ricker peak frequency
    'var'   : 0.04,                   # noise variance
    'seed'  : 5,                      # noise seed
    'rect1' : 10,                     # dip update smoothing along time
    'rect2' : 5,                      # dip update smoothing across traces
    'niter' : 5,                      # dip Gauss-Newton passes
    'rect'  : 5,                      # [traces] smoothers' half-width plus one
    'size'  : [11.0, 4.5],            # [in] figure width and height
    'dpi'   : 100,                    # [dots/in] figure resolution
}


def ricker(tau, p, amp, freq):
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
    '''the noisy panel, its dip field, and the two smoothings of it.

    Args:
        inputs : [noisy, dip, along-dip smoothed, across-trace smoothed]
        output : the png to write
        params : titles, size, dpi

    Returns:
        None; the png is written at output
    '''
    import gabbro
    import gabbro.plot as gp
    from matplotlib.figure import Figure

    fig = Figure(figsize=params['size'], dpi=params['dpi'])
    axs = fig.subplots(1, len(inputs), sharey=True)
    for ax, path, title in zip(axs, inputs, params['titles']):
        if title == 'dip':
            gp.grey(gabbro.open(path), ax=ax, cmap='viridis', title=title)
            fig.colorbar(ax.images[0], ax=ax, label='samples per trace')
        else:
            gp.grey(gabbro.open(path), ax=ax, title=title)
    fig.tight_layout()
    fig.savefig(output, format='png')


def build(f):
    '''declare the panels, the dip, the smoothers, and the figure.

    Args:
        f : the flow

    Returns:
        None
    '''
    c     = CFG
    expr  = '+'.join(ricker(tau, c['p'], a, c['freq'])
                     for tau, a in zip(c['tau'], c['amp']))
    clean = f.run('clean.rsf', pipeline=[
        T.math(n1=c['nt'], n2=c['nx'], d1=c['dt'], d2=c['dx'],
               label2='Offset', result=expr)])
    noisy = f.run('noisy.rsf', inputs=[clean],
                  pipeline=[T.noise(seed=c['seed'], var=c['var'])])
    dip   = f.run('dip.rsf', inputs=[noisy], pipeline=[
        T.dip(rect1=c['rect1'], rect2=c['rect2'], niter=c['niter'])])

    along  = f.map('{stem}-along.rsf', [(clean, dip), (noisy, dip)],
                   pipeline=[T.pwsmooth(dip=dip.output, rect=c['rect'])])
    across = f.map('{stem}-across.rsf', [clean, noisy],
                   pipeline=[T.smooth(rect2=c['rect'])])

    png = f.add(Task(name='draw', tool='py',
                     inputs=[noisy.output, dip.output, along[1].output,
                             across[1].output],
                     output='dip.png', action=draw,
                     params={'titles': ['noisy', 'dip', 'along the dip',
                                        'across traces'],
                             'size': c['size'], 'dpi': c['dpi']}))
    f.result('dip', [dip, along[1], across[1], png])

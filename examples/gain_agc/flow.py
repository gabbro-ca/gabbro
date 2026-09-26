# programmed gain and automatic gain control on a decaying trace.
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
programmed gain and automatic gain control on a decaying trace.

The trace is made inside the flow by math: a sine whose amplitude
falls as exp(-alpha t) / t, the spreading and absorption a recorded
wave suffers. gain with tpow=1 and epow=alpha undoes a decay it is
told; agc divides by the rms in a sliding window and flattens a decay
it is not told. agc also runs on the gained trace, whose amplitude is
already constant.

    gb plan --tree
    gb run
    python3 check.py
'''
from gabbro import tools as T
from gabbro.flow import Task

## every number the example depends on; check.py reads them here
CFG = {
    'nt'    : 500,                # samples in the trace
    'dt'    : 0.004,              # [s] sample interval
    'ot'    : 0.3,                # [s] time of the first sample
    'freq'  : 25.0,               # [Hz] sine frequency, ten samples a period
    'alpha' : 1.5,                # [1/s] absorption rate
    'rect'  : 13,                 # agc window half-width plus one: 25 samples
    'level' : 1.0,                # rms agc scales the output to
    'size'  : [8.0, 6.0],         # [in] figure width and height
    'dpi'   : 100,                # [dots/in] figure resolution
}


def draw(inputs, output, params):
    '''the decaying trace, gained, and under agc, one above the other.

    Args:
        inputs : [decayed, gained, agc of decayed]
        output : the png to write
        params : titles, size, dpi

    Returns:
        None; the png is written at output
    '''
    import gabbro
    import gabbro.plot as gp
    from matplotlib.figure import Figure

    fig = Figure(figsize=params['size'], dpi=params['dpi'])
    axs = fig.subplots(len(inputs), 1, sharex=True)
    for ax, path, title in zip(axs, inputs, params['titles']):
        gp.graph(gabbro.open(path), ax=ax, title=title)
    fig.tight_layout()
    fig.savefig(output, format='png')


def build(f):
    '''declare the trace, its two corrections, and the figure.

    Args:
        f : the flow

    Returns:
        None
    '''
    c     = CFG
    expr  = f"exp(-{c['alpha']}*x1)/x1*sin(2*pi*{c['freq']}*x1)"
    agc   = T.agc(rect1=c['rect'], level=c['level'])

    decay = f.run('decay.rsf', pipeline=[
        T.math(n1=c['nt'], d1=c['dt'], o1=c['ot'], result=expr)])
    gain  = f.run('gain.rsf', inputs=[decay],
                  pipeline=[T.gain(tpow=1.0, epow=c['alpha'])])
    agcd  = f.run('agc.rsf', inputs=[decay], pipeline=[agc])
    agcg  = f.run('gain-agc.rsf', inputs=[gain], pipeline=[agc])

    png   = f.add(Task(name='draw', tool='py',
                       inputs=[decay.output, gain.output, agcd.output],
                       output='gain.png', action=draw,
                       params={'titles': ['decaying', 'gain tpow=1 epow=alpha',
                                          'agc'],
                               'size': c['size'], 'dpi': c['dpi']}))
    f.result('gain', [gain, agcd, agcg, png])

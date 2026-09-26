# the spectrum of three tones in white noise, by fft1 and by psd.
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
the spectrum of a known signal: three tones in white noise, through
fft1 and back, and through psd.

The trace is made inside the flow by math, three sines whose
frequencies sit exactly on bins of the transform, plus seeded white
noise. fft1 takes it to its complex half spectrum and fft1 inv=y
brings it back; psd gives its one-sided power spectral density with
no taper, and a python action draws that density on a log scale.

    gb plan --tree
    gb run
    python3 check.py
'''
from gabbro import tools as T
from gabbro.flow import Task

## every number the example depends on; check.py reads them here
CFG = {
    'nt'    : 1000,                   # samples in the trace
    'dt'    : 0.004,                  # [s] sample interval
    'freq'  : [10.0, 25.0, 60.0],     # [Hz] tones, on the 1/(nt dt) grid
    'amp'   : [1.0, 0.5, 0.3],        # tone amplitudes
    'var'   : 0.0025,                 # noise variance
    'seed'  : 3,                      # noise seed
    'size'  : [8.0, 4.0],             # [in] figure width and height
    'dpi'   : 100,                    # [dots/in] figure resolution
}


def draw(inputs, output, params):
    '''the power spectral density on a log scale.

    Args:
        inputs : [the psd]
        output : the png to write
        params : size, dpi

    Returns:
        None; the png is written at output
    '''
    import gabbro
    import gabbro.plot as gp
    from matplotlib.figure import Figure

    fig = Figure(figsize=params['size'], dpi=params['dpi'])
    ax  = gp.graph(gabbro.open(inputs[0]), ax=fig.subplots(),
                   title='power spectral density')
    ax.set_yscale('log')
    ax.set_ylabel('power per Hz')
    fig.tight_layout()
    fig.savefig(output, format='png')


def build(f):
    '''declare the signal, its transforms, and the figure.

    Args:
        f : the flow

    Returns:
        None
    '''
    c    = CFG
    expr = '+'.join(f'{a}*sin(2*pi*{fr}*x1)'
                    for fr, a in zip(c['freq'], c['amp']))

    sig  = f.run('signal.rsf', pipeline=[
        T.math(n1=c['nt'], d1=c['dt'], result=expr),
        T.noise(seed=c['seed'], var=c['var'])])
    spec = f.run('spectrum.rsf', inputs=[sig], pipeline=[T.fft1()])
    back = f.run('back.rsf', inputs=[spec], pipeline=[T.fft1(inv=True)])
    psd  = f.run('psd.rsf', inputs=[sig], pipeline=[T.psd(taper='none')])
    png  = f.add(Task(name='draw', tool='py', inputs=[psd.output],
                      output='psd.png', action=draw,
                      params={'size': c['size'], 'dpi': c['dpi']}))
    f.result('spectra', [spec, back, psd, png])

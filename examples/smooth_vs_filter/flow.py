# three low-pass filters compared by their frequency responses.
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
three low-pass filters compared by their frequency responses:
triangle smoothing, a Butterworth bandpass, and a trapezoid filter.

The input is made inside the flow by math: one sine per trace, the
trace's axis-2 coordinate being its frequency, every frequency on the
grid of the transform. smooth, bandpass, and filter each run over the
whole panel, and a python action draws each filter's gain per
frequency, measured from the traces, over its response from theory.

    gb plan --tree
    gb run
    python3 check.py
'''
from gabbro import tools as T
from gabbro.flow import Task

## every number the example depends on; check.py reads them here
CFG = {
    'nt'    : 500,                # samples per trace
    'dt'    : 0.004,              # [s] sample interval
    'nf'    : 49,                 # tones, one per trace
    'f0'    : 0.0,                # [Hz] first tone
    'df'    : 2.5,                # [Hz] tone step, a multiple of 1/(nt dt)
    'rect'  : 4,                  # triangle half-width plus one
    'fhi'   : 30.0,               # [Hz] Butterworth high corner
    'nhi'   : 4,                  # Butterworth order
    'ftrap' : [20.0, 40.0],       # [Hz] trapezoid breakpoints
    'atrap' : [1.0, 0.0],         # trapezoid amplitudes at them
    'size'  : [8.0, 4.5],         # [in] figure width and height
    'dpi'   : 100,                # [dots/in] figure resolution
}


def responses(freq):
    '''the three filters' amplitude responses, from theory.

    Args:
        freq : [Hz] frequencies, a numpy array

    Returns:
        dict of filter name to response at freq
    '''
    import numpy as np

    c   = CFG
    r   = c['rect']
    arg = np.pi * freq * c['dt']
    with np.errstate(invalid='ignore', divide='ignore'):
        tri = np.where(arg == 0, 1.0,
                       (np.sin(r * arg) / (r * np.sin(arg))) ** 2)
    but = 1 / np.sqrt(1 + (freq / c['fhi']) ** (2 * c['nhi']))
    trp = np.interp(freq, c['ftrap'], c['atrap'])
    return {'smooth': tri, 'bandpass': but, 'filter': trp}


def gains(tones, out, lo=0, hi=None):
    '''each trace's gain: the least-squares scale from input to
    output over samples lo to hi.

    Args:
        tones : input panel, numpy order (trace, sample)
        out   : output panel, the same shape
        lo    : first sample used
        hi    : one past the last sample used

    Returns:
        the gain per trace
    '''
    a = tones[:, lo:hi]
    b = out[:, lo:hi]
    return (a * b).sum(axis=1) / (a * a).sum(axis=1)


def draw(inputs, output, params):
    '''each filter's measured gain over its theoretical response.

    Args:
        inputs : [tones, smoothed, bandpassed, filtered]
        output : the png to write
        params : size, dpi, and rect for the interior of smooth

    Returns:
        None; the png is written at output
    '''
    import numpy as np
    import gabbro
    from matplotlib.figure import Figure

    tones = gabbro.open(inputs[0])
    ax2   = tones.axes[1]
    freq  = ax2.o + ax2.d * np.arange(ax2.n)
    fine  = np.linspace(freq[0], freq[-1], 500)
    theo  = responses(fine)
    a     = np.asarray(tones.array, dtype=np.float64)
    edge  = params['rect'] - 1
    fig   = Figure(figsize=params['size'], dpi=params['dpi'])
    ax    = fig.subplots()
    for name, path in zip(('smooth', 'bandpass', 'filter'), inputs[1:]):
        b    = np.asarray(gabbro.open(path).array, dtype=np.float64)
        g    = gains(a, b, edge, a.shape[1] - edge)
        line = ax.plot(fine, theo[name], linewidth=1.0, label=name)[0]
        ax.plot(freq, g, 'o', markersize=3, color=line.get_color())
    ax.set_xlabel('Frequency (Hz)')
    ax.set_ylabel('gain')
    ax.set_title('measured (dots) and theoretical (lines) responses')
    ax.legend()
    fig.tight_layout()
    fig.savefig(output, format='png')


def build(f):
    '''declare the tone panel, its three filterings, and the figure.

    Args:
        f : the flow

    Returns:
        None
    '''
    c     = CFG
    fstr  = ','.join(str(x) for x in c['ftrap'])
    astr  = ','.join(str(x) for x in c['atrap'])
    tones = f.run('tones.rsf', pipeline=[
        T.math(n1=c['nt'], n2=c['nf'], d1=c['dt'], d2=c['df'], o2=c['f0'],
               label2='Frequency', unit2='Hz', result='cos(2*pi*x2*x1)')])
    sm = f.run('smooth.rsf', inputs=[tones],
               pipeline=[T.smooth(rect1=c['rect'])])
    bp = f.run('bandpass.rsf', inputs=[tones],
               pipeline=[T.bandpass(fhi=c['fhi'], nhi=c['nhi'])])
    tr = f.run('filter.rsf', inputs=[tones],
               pipeline=[T.filter(f=fstr, a=astr)])
    png = f.add(Task(name='draw', tool='py',
                     inputs=[tones.output, sm.output, bp.output, tr.output],
                     output='responses.png', action=draw,
                     params={'size': c['size'], 'dpi': c['dpi'],
                             'rect': c['rect']}))
    f.result('responses', [sm, bp, tr, png])

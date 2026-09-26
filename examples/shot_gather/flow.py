# a synthetic shot gather, windowed, filtered, and drawn to a png.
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
a synthetic shot gather, windowed, filtered, and drawn to a png.

The gather is made inside the flow: three reflections put on their
hyperbolas by inverse moveout, a direct arrival on its line, both
convolved with a Ricker wavelet, and seeded white noise added. f.map
carries the noise-free gather and the noisy one through the same
window and the same bandpass, so check.py can measure what the filter
removed. A python action draws the noisy gather before and after the
filter.

    gb plan --tree
    gb run
    python3 check.py
'''
from gabbro import tools as T
from gabbro.flow import Task

## every number the example depends on; check.py reads them here
CFG = {
    'nt'    : 1000,               # samples per trace
    'dt'    : 0.002,              # [s] sample interval
    'nx'    : 60,                 # traces in the shot
    'dx'    : 0.025,              # [km] trace spacing
    'ox'    : 0.0,                # [km] offset of the first trace
    't0'    : [0.3, 0.6, 0.9],    # [s] zero-offset times of the reflections
    'amp'   : [1.0, -0.7, 0.5],   # reflection amplitudes
    'vrms'  : 2.0,                # [km/s] moveout velocity of the reflections
    'vdir'  : 1.5,                # [km/s] speed of the direct arrival
    'adir'  : 0.8,                # amplitude of the direct arrival
    'wdir'  : 0.004,              # [s] width of the direct arrival's pulse
    'freq'  : 25.0,               # [Hz] Ricker peak frequency
    'nw'    : 101,                # samples in the wavelet, centred
    'var'   : 0.04,               # noise variance
    'seed'  : 11,                 # noise seed
    'tmax'  : 1.5,                # [s] last time the window keeps
    'ntr'   : 48,                 # traces the window keeps
    'flo'   : 8.0,                # [Hz] bandpass low corner
    'fhi'   : 45.0,               # [Hz] bandpass high corner
    'order' : 4,                  # bandpass order, both corners
    'clip'  : 0.99,               # amplitude quantile the figure clips at
    'size'  : [8.0, 5.0],         # [in] figure width and height
    'dpi'   : 100,                # [dots/in] figure resolution
}


def draw(inputs, output, params):
    '''the noisy gather before and after the filter, side by side.

    Args:
        inputs : [windowed gather, filtered gather], rsf paths
        output : the png to write
        params : titles, size, dpi, clip

    Returns:
        None; the png is written at output
    '''
    import gabbro
    import gabbro.plot as gp
    from matplotlib.figure import Figure

    fig = Figure(figsize=params['size'], dpi=params['dpi'])
    axs = fig.subplots(1, 2, sharey=True)
    for ax, path, title in zip(axs, inputs, params['titles']):
        gp.grey(gabbro.open(path), ax=ax, clip=params['clip'], title=title)
    fig.savefig(output, format='png')


def build(f):
    '''declare the shot gather's tasks.

    Args:
        f : the flow

    Returns:
        None
    '''
    c     = CFG
    grid  = dict(n1=c['nt'], n2=c['nx'], d1=c['dt'], d2=c['dx'], o2=c['ox'],
                 label2='Offset')
    k1    = ','.join(str(round(t / c['dt']) + 1) for t in c['t0'])
    mag   = ','.join(str(a) for a in c['amp'])
    half  = c['nw'] // 2
    pulse = f"{c['adir']}*exp(-((x1-x2/{c['vdir']})/{c['wdir']})^2)"

    wav    = f.run('wavelet.rsf', pipeline=[
        T.wavelet(n1=c['nw'], d1=c['dt'], o1=-half * c['dt'], t0=0.0,
                  freq=c['freq'])])
    refl   = f.run('refl.rsf', pipeline=[
        T.spike(nsp=len(c['t0']), k1=k1, mag=mag, **grid),
        T.inmo(v=c['vrms'])])
    direct = f.run('direct.rsf', pipeline=[T.math(result=pulse, **grid)])
    spikes = f.run('events.rsf', inputs=[refl, direct], pipeline=[T.add()])
    clean  = f.run('clean.rsf', inputs=[spikes, wav],
                   pipeline=[T.convolve()])
    noisy  = f.run('noisy.rsf', inputs=[clean],
                   pipeline=[T.noise(seed=c['seed'], var=c['var'])])

    wind = f.map('{stem}-wind.rsf', [clean, noisy],
                 pipeline=[T.window(max1=c['tmax'], n2=c['ntr'])])
    filt = f.map('{stem}-filt.rsf', wind,
                 pipeline=[T.bandpass(flo=c['flo'], fhi=c['fhi'],
                                      nlo=c['order'], nhi=c['order'])])

    png = f.add(Task(name='draw', tool='py',
                     inputs=[wind[1].output, filt[1].output],
                     output='shot.png', action=draw,
                     params={'titles': ['windowed', 'windowed and filtered'],
                             'size': c['size'], 'dpi': c['dpi'],
                             'clip': c['clip']}))
    f.result('shot', [filt[1], png])

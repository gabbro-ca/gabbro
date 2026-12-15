# a real record: a catalogued quarry blast on a 144-station nodal array.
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
a real record: a catalogued quarry blast on a 144-station nodal array.

Eight minutes of the vertical component at the 144 stations of the
WA DNR long-duration array, around a quarry blast 101 km away whose
origin the regional network catalogued. The record is not in the
repository: GB_EXAMPLE_DATA names the directory holding it, and
make_excerpt.py makes it (README.md says from what). The flow tapers
and bandpasses the record and takes its envelope, cuts it into 20 s
windows and lets winselect keep the quiet ones, takes the spectrum of
every window with psd, scales each trace for display and windows a
close-up of the blast, and draws three figures.

    gb plan --tree
    gb run
    python3 check.py
'''
import os
from pathlib import Path

from gabbro import tools as T
from gabbro.flow import FlowError, Task

## the example check skips this example when one of these is unset
NEEDS_ENV = ('GB_EXAMPLE_DATA',)  # the directory holding the record
DATA_VAR  = NEEDS_ENV[0]

## every number the example depends on; check.py and make_excerpt.py
## read them here
CFG = {
    'record' : 'wadnr_quarry_blast_z.rsf', # the excerpt, in GB_EXAMPLE_DATA
    'sha256' : ('204eeef5d72a33eec9cd04fdd8785bc5'
                'df050243ee619be987e7712083423697'),  # its sha256
    'comp'   : 'z',                        # the component: vertical
    'nt'     : 24000,                      # samples per trace, 480 s
    'dt'     : 0.02,                       # [s] sample interval, 50 Hz
    'o1'     : -184.77,                    # [s] first sample, from origin
    'ntr'    : 144,                        # stations, one trace each
    'nlive'  : 131,                        # traces not zero throughout
    'origin' : '2025-09-22T22:31:04.770Z', # catalogued origin time
    'lat'    : 45.6307,                    # [deg] catalogued latitude
    'lon'    : -121.1700,                  # [deg] catalogued longitude
    'dist'   : 101.45,                     # [km] median station distance
    'vp'     : 6.0,                        # [km/s] P speed predicted
    'taper'  : 250,                        # samples tapered per end, 5 s
    'flo'    : 2.0,                        # [Hz] bandpass low corner
    'fhi'    : 10.0,                       # [Hz] bandpass high corner
    'order'  : 4,                          # bandpass order, both corners
    'win'    : 1000,                       # samples per window, 20 s
    'keep'   : 75,                         # winselect rms percentile
    'tquiet' : -60.0,                      # [s] quiet windows end by this
    'fmin'   : 0.1,                        # [Hz] lowest frequency drawn
    'rect'   : 25,                         # display smoothing, 0.5 s
    'tmin'   : 10.0,                       # [s] close-up starts
    'tmax'   : 25.0,                       # [s] close-up ends
    'clip'   : 0.99,                       # quantile the images clip at
    'size'   : [8.0, 6.0],                 # [in] figure width and height
    'dpi'    : 100,                        # [dots/in] figure resolution
}


def record_path(c):
    '''where the record is: GB_EXAMPLE_DATA, or a refusal that says so.'''
    root = os.environ.get(DATA_VAR)
    if not root:
        raise FlowError(f'this example reads a real record that is not in '
                        f'the repository: set {DATA_VAR} to the directory '
                        f'holding {c["record"]} (README.md says how to '
                        f'make it)')
    return str(Path(root) / c['record'])


def p_time(c):
    '''[s] the predicted P arrival at the median distance.'''
    return c['dist'] / c['vp']


def draw_record(inputs, output, params):
    '''the envelope of the whole record, and the rms of each window.

    Args:
        inputs : [smoothed envelope, each trace scaled; windows of the
                 filtered record], rsf paths
        output : the png to write
        params : clip, keep, size, dpi

    Returns:
        None; the png is written at output
    '''
    import numpy as np
    import gabbro
    import gabbro.plot as gp
    from matplotlib.figure import Figure
    from matplotlib.ticker import NullFormatter, ScalarFormatter

    win  = gabbro.open(inputs[1])
    arr  = np.asarray(win.array, dtype=np.float64)
    rms  = np.sqrt(np.mean(arr ** 2, axis=(1, 2)))
    a1   = win.axes[0]
    a3   = win.axes[2]
    span = a1.n * a1.d
    mid  = a3.o + a3.d * np.arange(a3.n) + span / 2
    ref  = np.median(rms)

    fig = Figure(figsize=params['size'], dpi=params['dpi'])
    axs = fig.subplots(1, 2, sharey=True, width_ratios=[3, 1])
    gp.grey(gabbro.open(inputs[0]), ax=axs[0], clip=params['clip'],
            title='envelope, each trace scaled')
    axs[1].barh(mid, rms / ref, height=span * 0.9, color='0.6')
    axs[1].axvline(np.quantile(rms, params['keep'] / 100) / ref,
                   color='black', linestyle='--', linewidth=1,
                   label=f'keep={params["keep"]}')
    axs[1].set_xscale('log')
    axs[1].set_xticks([1, 2, 5, 10])
    axs[1].xaxis.set_major_formatter(ScalarFormatter())
    axs[1].xaxis.set_minor_formatter(NullFormatter())
    axs[1].set_xlabel('window rms / median')
    axs[1].set_title('winselect')
    axs[1].legend(loc='lower right')
    fig.tight_layout()
    fig.savefig(output, format='png')


def draw_blast(inputs, output, params):
    '''the close-up of the blast, the predicted P time marked.

    Args:
        inputs : [the close-up], an rsf path
        output : the png to write
        params : clip, tp, vp, size, dpi

    Returns:
        None; the png is written at output
    '''
    import gabbro
    import gabbro.plot as gp
    from matplotlib.figure import Figure

    fig = Figure(figsize=params['size'], dpi=params['dpi'])
    ax  = gp.grey(gabbro.open(inputs[0]), ax=fig.subplots(),
                  clip=params['clip'], title='the blast, each trace scaled')
    ax.axhline(params['tp'], color='red', linestyle='--', linewidth=1,
               label=f'P at {params["vp"]} km/s from the catalogued origin')
    ax.legend(loc='lower right')
    fig.tight_layout()
    fig.savefig(output, format='png')


def draw_spectra(inputs, output, params):
    '''the median spectrum of the quiet windows and of the blast's.

    Args:
        inputs : [psd of every window of every trace], an rsf path
        output : the png to write
        params : tp, tquiet, fmin, flo, fhi, size, dpi

    Returns:
        None; the png is written at output
    '''
    import numpy as np
    import gabbro
    from matplotlib.figure import Figure

    f    = gabbro.open(inputs[0])
    arr  = np.asarray(f.array, dtype=np.float64)       # window, trace, freq
    a1   = f.axes[0]
    a3   = f.axes[2]
    freq = a1.o + a1.d * np.arange(a1.n)
    ends = a3.o + a3.d * np.arange(1, a3.n + 1)
    live = arr.max(axis=(0, 2)) > 0
    blst = int((params['tp'] - a3.o) // a3.d)
    qui  = np.median(arr[ends <= params['tquiet']][:, live], axis=(0, 1))
    bla  = np.median(arr[blst, live], axis=0)
    show = freq >= params['fmin']

    fig = Figure(figsize=params['size'], dpi=params['dpi'])
    ax  = fig.subplots()
    ax.axvspan(params['flo'], params['fhi'], color='0.9', label='passband')
    ax.plot(freq[show], qui[show], color='black', label='quiet windows')
    ax.plot(freq[show], bla[show], color='red', label='the blast\'s window')
    ax.set_xscale('log')
    ax.set_yscale('log')
    ax.set_xlabel('Frequency (Hz)')
    ax.set_ylabel('power per Hz, median over stations')
    ax.legend()
    fig.tight_layout()
    fig.savefig(output, format='png')


def build(f):
    '''declare the record's tasks.

    Args:
        f : the flow

    Returns:
        None
    '''
    c    = CFG
    rec  = f.fetch(record_path(c))
    cut  = [T.segment(len=c['win'], hop=c['win']), T.transp(plane=23)]
    look = {'clip': c['clip'], 'size': c['size'], 'dpi': c['dpi']}

    filt  = f.run('filtered.rsf', inputs=[rec], pipeline=[
        T.taper(len1=c['taper']),
        T.bandpass(flo=c['flo'], fhi=c['fhi'], nlo=c['order'],
                   nhi=c['order'], pad=True)])
    env   = f.run('envelope.rsf', inputs=[filt], pipeline=[T.envelope()])
    wins  = f.run('windows.rsf', inputs=[filt], pipeline=cut)
    quiet = f.run('quiet.rsf', inputs=[wins], pipeline=[
        T.winselect(keep=c['keep'], keepout='kept.rsf',
                    rmsout='winrms.rsf')])
    psd   = f.run('psd.rsf', inputs=[rec], pipeline=cut + [T.psd()])
    shown = f.run('section.rsf', inputs=[env], pipeline=[
        T.smooth(rect1=c['rect']), T.scale(axis=1)])
    close = f.run('closeup.rsf', inputs=[filt], pipeline=[
        T.window(min1=c['tmin'], max1=c['tmax']), T.scale(axis=1)])

    png1 = f.add(Task(name='draw-record', tool='py',
                      inputs=[shown.output, wins.output],
                      output='record.png', action=draw_record,
                      params=dict(look, keep=c['keep'])))
    png2 = f.add(Task(name='draw-blast', tool='py', inputs=[close.output],
                      output='blast.png', action=draw_blast,
                      params=dict(look, tp=p_time(c), vp=c['vp'])))
    png3 = f.add(Task(name='draw-spectra', tool='py', inputs=[psd.output],
                      output='spectra.png', action=draw_spectra,
                      params=dict(look, tp=p_time(c), tquiet=c['tquiet'],
                                  fmin=c['fmin'], flo=c['flo'], fhi=c['fhi'])))
    f.result('blast', [env, quiet, psd, close, png1, png2, png3])

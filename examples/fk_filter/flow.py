# an f-k filter built from gabbro tools: a mask applied to a gather's spectrum.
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
an f-k filter built from gabbro tools alone (issue #535): the slow
event of a gather kept and the fast one removed by a mask on the
frequency and wavenumber plane.

The gather is made inside the flow by math: two Ricker events on the
lines t = t0 + x / v, one slow and one fast. fft1 takes each trace to
its half spectrum and fft3 transforms that along the traces, zero
wavenumber in the middle. The mask is written by math on the same
grid (dd type=float of the spectrum gives a real file with its axes):
one where |k| is above f / vb, slower than the boundary velocity vb,
and zero where it is below, with a tanh taper of width kw. add
mode=mul multiplies the complex spectrum by the real mask, and the two
inverse transforms give the filtered gather back. A mask of ones goes
through the same chain, so check.py can show that the chain itself
changes nothing.

    gb plan --tree
    gb run
    python3 check.py
'''
from gabbro import tools as T

## every number the example depends on; check.py reads them here
CFG = {
    'nt'    : 256,                    # samples per trace
    'dt'    : 0.002,                  # [s] sample interval
    'nx'    : 96,                     # traces
    'dx'    : 5.0,                    # [m] trace spacing
    'freq'  : 25.0,                   # [Hz] Ricker peak frequency
    't0'    : 0.1,                    # [s] time of both events at the first trace
    'vslow' : 800.0,                  # [m/s] the event kept
    'vfast' : 3200.0,                 # [m/s] the event removed
    'vb'    : 1600.0,                 # [m/s] the boundary: slower is kept
    'kw'    : 0.002,                  # [1/m] the width of the mask's taper
}


def ricker(t0, v, freq):
    '''a math expression for one Ricker event on the line t = t0 + x / v.

    Args:
        t0   : [s] time at the first trace
        v    : [m/s] apparent velocity
        freq : [Hz] Ricker peak frequency

    Returns:
        the expression, in x1 (time) and x2 (offset)
    '''
    arg = f'(pi*{freq}*(x1-{t0}-x2/{v}))^2'
    return f'(1-2*{arg})*exp(-{arg})'


def build(f):
    '''declare the gathers, the spectrum, the masks and the filtered gathers.

    Args:
        f : the flow

    Returns:
        None
    '''
    c    = CFG
    grid = dict(n1=c['nt'], d1=c['dt'], n2=c['nx'], d2=c['dx'], o2=0.0, label2='Offset', unit2='m')
    slow = ricker(c['t0'], c['vslow'], c['freq'])
    fast = ricker(c['t0'], c['vfast'], c['freq'])

    gather = f.run('gather.rsf', pipeline=[T.math(result=f'{slow}+{fast}', **grid)])
    alone  = f.run('slow.rsf', pipeline=[T.math(result=slow, **grid)])
    fk     = f.run('fk.rsf', inputs=[gather], pipeline=[T.fft1(), T.fft3(axis=2)])
    ones   = f.run('ones.rsf', inputs=[fk], pipeline=[T.dd(type='float'), T.math(result='1+0*input')])
    mask   = f.run('mask.rsf', inputs=[fk], pipeline=[
        T.dd(type='float'),
        T.math(result=f"0.5*(1+tanh((abs(x2)-x1/{c['vb']})/{c['kw']}))")])
    kept   = f.run('kept.rsf', inputs=[fk, mask], pipeline=[
        T.add(mode='mul'), T.fft3(axis=2, inv=True), T.fft1(inv=True)])
    same   = f.run('same.rsf', inputs=[fk, ones], pipeline=[
        T.add(mode='mul'), T.fft3(axis=2, inv=True), T.fft1(inv=True)])
    f.result('the slow event kept', [gather, alone, mask, kept])
    f.result('a mask of ones changes nothing', [same])

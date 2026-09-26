# the 3-D Fourier transform of a plane wave, and the way back.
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
the 3-D Fourier transform of a plane wave: fft1 along time, then fft3
along each of the two space axes, and the whole way back.

The cube is made inside the flow by math: one Ricker wavelet on the
plane t = t0 + px x + py y, time on axis 1, x on axis 2, y on axis 3.
fft1 takes each trace to its half spectrum and fft3 transforms the
complex result along axis 2 and then along axis 3, zero wavenumber in
the middle. The inverse runs the three transforms in reverse.

    gb plan --tree
    gb run
    python3 check.py
'''
from gabbro import tools as T

## every number the example depends on; check.py reads them here
CFG = {
    'nt'    : 128,                    # samples per trace
    'dt'    : 0.004,                  # [s] sample interval
    'nx'    : 32,                     # traces along x
    'dx'    : 0.025,                  # [km] trace spacing along x
    'ny'    : 24,                     # traces along y
    'dy'    : 0.025,                  # [km] trace spacing along y
    't0'    : 0.2,                    # [s] time of the plane at the origin
    'px'    : 0.1,                    # [s/km] slowness along x
    'py'    : -0.15,                  # [s/km] slowness along y
    'freq'  : 20.0,                   # [Hz] Ricker peak frequency
    'fband' : [8.0, 40.0],            # [Hz] frequencies check.py inspects
}


def build(f):
    '''declare the cube, its transform, and the way back.

    Args:
        f : the flow

    Returns:
        None
    '''
    c    = CFG
    arg  = f"(pi*{c['freq']}*(x1-{c['t0']}-{c['px']}*x2-{c['py']}*x3))^2"
    cube = f.run('cube.rsf', pipeline=[
        T.math(n1=c['nt'], n2=c['nx'], n3=c['ny'], d1=c['dt'], d2=c['dx'],
               d3=c['dy'], label2='X', label3='Y',
               result=f'(1-2*{arg})*exp(-{arg})')])
    fk   = f.run('fk.rsf', inputs=[cube], pipeline=[
        T.fft1(), T.fft3(axis=2), T.fft3(axis=3)])
    back = f.run('back.rsf', inputs=[fk], pipeline=[
        T.fft3(axis=3, inv=True), T.fft3(axis=2, inv=True),
        T.fft1(inv=True)])
    f.result('fk', [fk, back])

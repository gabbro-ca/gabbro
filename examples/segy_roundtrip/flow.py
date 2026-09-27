# SEG-Y round trips through convert: IEEE, IBM, and byte for byte.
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
SEG-Y round trips through convert: IEEE floats exactly, IBM floats to
the rounding the format allows, and SEG-Y to RSF to SEG-Y byte for
byte.

A python action writes the input cube through the io layer: seeded
random values of both signs spread over six decades, so the IBM
conversion rounds at every exponent. convert runs as plain tasks,
since it reads and writes named files, never pipes: the cube goes to
SEG-Y with IEEE floats (format 5, the default for a cube that did not
come from SEG-Y) and with IBM floats (format=1, asked for), each
comes back to RSF, and the IBM cube read back is written to SEG-Y a
second time, as format 1 again because it was read so. Reading SEG-Y
takes hdr=none, stating that the trace header table is dropped: a
task has one output, and the table would be a second.

    gb plan --tree
    gb run
    python3 check.py
'''
from gabbro.flow import Task, resolve

## every number the example depends on; check.py reads them here
CFG = {
    'nt'    : 500,                # samples per trace
    'dt'    : 0.004,              # [s] sample interval
    'ntr'   : 24,                 # traces
    'seed'  : 5,                  # value seed
    'decade': [-3.0, 3.0],        # [log10] range of the magnitudes
}


def make_cube(inputs, output, params):
    '''write the input cube: random values over several decades.

    Args:
        inputs : none
        output : the rsf file to write, packed
        params : nt, dt, ntr, seed, decade, as in CFG

    Returns:
        None; the cube is written at output
    '''
    import numpy as np
    import gabbro

    rng    = np.random.default_rng(params['seed'])
    lo, hi = params['decade']
    size   = (params['ntr'], params['nt'])
    vals   = (rng.choice([-1.0, 1.0], size=size)
              * 10.0 ** rng.uniform(lo, hi, size=size))
    axes   = [gabbro.Axis(n=params['nt'], d=params['dt'], o=0.0,
                          label='Time', unit='s'),
              gabbro.Axis(n=params['ntr'], d=1.0, o=0.0, label='Trace')]
    out    = gabbro.create(output, axes, pack=True)
    out.array[:] = vals.astype(np.float32)
    out.close()


def build(f):
    '''declare the cube and its conversions.

    Args:
        f : the flow

    Returns:
        None
    '''
    to_segy = {'from': 'rsf', 'to': 'segy'}
    to_rsf  = {'from': 'segy', 'to': 'rsf', 'hdr': 'none'}

    f.tool(resolve('convert'))
    cube      = f.add(Task(name='cube', tool='py', inputs=[],
                           output='cube.rsf', params=dict(CFG),
                           action=make_cube))
    ibm       = f.add(Task(name='ibm', tool='convert', inputs=[cube.output],
                           output='ibm.sgy',
                           params={**to_segy, 'format': 1}))
    ieee      = f.add(Task(name='ieee', tool='convert', inputs=[cube.output],
                           output='ieee.sgy', params=to_segy))
    ibm_back  = f.add(Task(name='ibm-back', tool='convert',
                           inputs=[ibm.output], output='ibm-back.rsf',
                           params=to_rsf))
    ieee_back = f.add(Task(name='ieee-back', tool='convert',
                           inputs=[ieee.output], output='ieee-back.rsf',
                           params=to_rsf))
    again     = f.add(Task(name='ibm-again', tool='convert',
                           inputs=[ibm_back.output], output='ibm-again.sgy',
                           params=to_segy))
    f.result('segy', [ibm_back, ieee_back, again])

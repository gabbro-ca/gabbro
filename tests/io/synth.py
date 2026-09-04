#!/usr/bin/env python3
# the synthetic corpus: small, deterministic, committed-nothing.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, August 2026.
# Updated September 2026.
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
# Provenance: implements RSF v1, see docs/specs/rsf-v1.md
'''
the synthetic corpus: small, deterministic, committed-nothing.

The real corpus is user data and is never committed (PLAN sect. 5.5),
so no ci job can see it, and the phase 1 parity criterion was a
measurement no push could ever repeat. These files exist to carry the
edge cases into ci: every data_format, higher axis counts, and the
axis tokens that found real bugs in this project, the negative zero
and the non-finite values. Nothing here is copied from anywhere; the
values are arithmetic.

Both golden.py and crosscheck.py generate the same files by calling
write_corpus, so a case added here is covered by both without either
being edited.
'''
import math
import warnings
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
import sys
sys.path.insert(0, str(HERE.parent.parent / 'python'))

from gabbro.io import rsf                                     # noqa: E402


def _vals(fmt, shape):
    '''deterministic values, format-appropriate, all finite.'''
    n = int(np.prod(shape))
    if fmt == 'native_int':
        return np.arange(-(n // 2), n - (n // 2), dtype='=i4').reshape(shape)
    if fmt == 'native_uchar':
        return (np.arange(n, dtype='=u1') * 11).reshape(shape)
    if fmt == 'native_complex':
        re_ = np.arange(n, dtype='=f4') * 0.75
        im_ = np.arange(n, dtype='=f4') * -0.5
        return (re_ + 1j * im_).astype('=c8').reshape(shape)
    base = (np.arange(n, dtype='=f4') - n / 3) * 0.25
    return base.astype(rsf.DTYPES[fmt]).reshape(shape)


## name -> (data_format, axes). shapes stay small; the point is the
## metadata, not the binary. axes are (n, d, o, label, unit) innermost
## first, matching rsf.Axis.
CASES = {
    'f2d.rsf': ('native_float', [
        rsf.Axis(5, 0.004, 0.0, 'Time', 's'),
        rsf.Axis(3, 25.0, -100.0, 'Offset x', 'm')]),      # space in label
    'i1d.rsf': ('native_int', [
        rsf.Axis(7, 1.0, 0.0, 'Trace', None)]),
    'c2d.rsf': ('native_complex', [
        rsf.Axis(4, 0.5, -1.0, 'Frequency', 'Hz'),
        rsf.Axis(3, 1.0, 0.0, None, None)]),
    'u2d.rsf': ('native_uchar', [
        rsf.Axis(6, 1.0, 0.0, None, None),
        rsf.Axis(4, 1.0, 0.0, None, None)]),
    'x2d.rsf': ('xdr_float', [
        rsf.Axis(5, 0.002, 0.0, 'Time', 's'),
        rsf.Axis(2, 12.5, 0.0, 'Offset', 'km')]),
    'f3d.rsf': ('native_float', [
        rsf.Axis(4, 0.008, 0.0, 'Time', 's'),
        rsf.Axis(3, 10.0, 0.0, 'Receiver', None),
        rsf.Axis(2, 50.0, 0.0, 'Shot', None)]),
    ## the two token classes that found real bugs. -0.0 lost its sign
    ## in the python writer and again in gbin --json; inf and nan
    ## crashed the writer outright. they stay here so neither can
    ## regress without a failed build.
    'negzero.rsf': ('native_float', [
        rsf.Axis(4, -0.0, 0.0, 'Depth', 'm'),
        rsf.Axis(2, 1.0, -0.0, None, None)]),
    'nonfinite.rsf': ('native_float', [
        rsf.Axis(3, 1.0, math.inf, None, None),
        rsf.Axis(2, math.nan, 0.0, None, None)]),
    'prec.rsf': ('native_float', [
        rsf.Axis(5, 0.0261745, 0.1, 'Frequency', 'Hz'),
        rsf.Axis(3, 1e-7, 3.14159265, None, None)]),
}


def write_corpus(outdir):
    '''write every case into outdir; returns the sorted names.'''
    warnings.simplefilter('ignore', rsf.RsfLayoutWarning)
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    for name, (fmt, axes) in CASES.items():
        ## corpus files as found in the wild: header and binary side
        ## by side, which the golden texts pin as in="<name>@".
        with rsf.create(outdir / name, axes=axes, data_format=fmt,
                        binary='beside') as w:
            w.array[:] = _vals(fmt, w.shape)
    return sorted(CASES)


if __name__ == '__main__':
    out = sys.argv[1] if len(sys.argv) > 1 else 'synth-corpus'
    for name in write_corpus(out):
        print(name)

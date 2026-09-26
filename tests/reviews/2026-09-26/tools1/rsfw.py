# a small rsf writer for hostile headers: no validation, every byte under the caller's control.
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
a small rsf writer for hostile headers: no validation, every byte
under the caller's control. shared by the sweep and the repro scripts.
'''
import numpy as np

SEP = b'\x0c\x0c\x04'


def header_text(keys, hist=b''):
    '''render key=value lines; keys is a list of (key, value) with the
    value already spelled (quoted or bare); hist is prose put first.

    Args:
        keys: list of (key, text) pairs in emission order
        hist: bytes of prose lines placed before the keys

    Returns:
        bytes of the header text, newline terminated
    '''
    out = bytearray(hist)
    for k, v in keys:
        out += f'{k}={v}\n'.encode()
    return bytes(out)


def axes_keys(shape, d=None, o=None):
    '''axis keys for a shape given fastest first.'''
    keys = []
    for i, n in enumerate(shape, start=1):
        keys.append((f'n{i}', str(n)))
        keys.append((f'd{i}', str(d[i - 1]) if d else '1'))
        keys.append((f'o{i}', str(o[i - 1]) if o else '0'))
    return keys


def write_split(path, keys, data, hist=b'', binname=None):
    '''header at path, binary beside it as <name>@ unless binname says
    otherwise; in= records the bare relative name.'''
    binname = binname or (path.split('/')[-1] + '@')
    binpath = path.rsplit('/', 1)[0] + '/' + binname if '/' in path else binname
    text    = header_text(keys + [('in', f'"{binname}"')], hist)
    with open(path, 'wb') as f:
        f.write(text)
    with open(binpath, 'wb') as f:
        f.write(data)
    return path


def packed_bytes(keys, data, hist=b''):
    '''the one-stream form: header, blank line, separator, binary.'''
    return header_text(keys + [('in', '"stdin"')], hist) + b'\n' + SEP + data


def write_packed(path, keys, data, hist=b''):
    with open(path, 'wb') as f:
        f.write(packed_bytes(keys, data, hist))
    return path


def float_ramp(shape, seed=0):
    '''positive, increasing along axis 1, a little noise: fastest axis
    first in shape, C order reversed for numpy.'''
    n   = int(np.prod(shape))
    rng = np.random.default_rng(seed)
    v   = 1.0 + 0.01 * np.arange(n, dtype='<f4') + 0.001 * rng.standard_normal(n).astype('<f4')
    return v.astype('<f4')


def base_keys(shape=(20, 6), fmt='native_float', esize=4, d=None, o=None):
    d = d or [0.004] + [1] * (len(shape) - 1)
    o = o or [0] * len(shape)
    keys  = axes_keys(shape, d, o)
    keys += [('esize', str(esize)), ('data_format', f'"{fmt}"')]
    return keys

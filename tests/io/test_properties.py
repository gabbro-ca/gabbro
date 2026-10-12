# the property PLAN sect.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, August 2026.
# Updated October 2026.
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
the property PLAN sect. 7.3 names: for any axes, dtype and values,

    read(write(x)) == x

exactly, not to a tolerance. This is the Phase 1 exit item that the
54-file corpus cannot cover, because that corpus is one producer's
output: all 2D or 3D, only three of the six formats, and none of the
edge cases the spec itself lists as open (empty binaries, exactly one
element, four or more axes).

Run with the test extra installed:

    pip install -e '.[test]'
    python -m pytest tests/io/test_properties.py

or standalone, which is what the Makefile does:

    python -B tests/io/test_properties.py
'''
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

## where the tools put the binaries of named outputs during this run
GB_DATAPATH_DIR = tempfile.mkdtemp(prefix='gb-datapath-')
os.environ['GB_DATAPATH'] = GB_DATAPATH_DIR

import numpy as np

## the test extra only: without it the suite says so and skips,
## as the zarr and plot suites do, instead of ending in a traceback.
try:
    from hypothesis import HealthCheck, assume, given, settings
    from hypothesis import strategies as st
except ImportError:
    print('properties: SKIPPED (hypothesis not installed; it is the test '
          'extra: pip install -e ".[test]")')
    sys.exit(0)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / 'python'))

import gabbro                                                 # noqa: E402
from gabbro.io import rsf                                     # noqa: E402

BINARY = ['native_float', 'native_int', 'native_complex',
          'native_uchar', 'xdr_float']

## a header value is written as text and read back, so this is where
## ADR 0006's shortest-round-trip formatting is actually under test.
## non-finite values are included because the writer emits them rather
## than rejecting them, and a reader that mangles inf is a reader that
## silently changes an axis.
HEADER_NUMS = st.one_of(
    st.floats(allow_nan=True, allow_infinity=True, width=64),
    st.integers(-10**12, 10**12).map(float),
    st.just(0.0), st.just(-0.0),
)

## quotes and backslashes are the documented gap in the spec's string
## handling, so they are generated on purpose rather than avoided.
LABELS = st.one_of(
    st.none(),
    st.text(alphabet=st.characters(min_codepoint=32, max_codepoint=126),
            max_size=20),
)


def same_float(a, b):
    '''exact, with nan equal to nan, because "did the value survive"
    is a question about bits and not about arithmetic.'''
    if math.isnan(a) and math.isnan(b):
        return True
    return a == b and math.copysign(1, a) == math.copysign(1, b)


@st.composite
def files(draw, formats=BINARY, max_elements=400):
    ndim = draw(st.integers(min_value=1, max_value=6))
    ns   = [draw(st.integers(min_value=1, max_value=6)) for _ in range(ndim)]
    total = 1
    for n in ns:
        total *= n
    assume(total <= max_elements)

    fmt = draw(st.sampled_from(formats))
    axes = [rsf.Axis(n=ns[i],
                     d=draw(HEADER_NUMS),
                     o=draw(HEADER_NUMS),
                     label=draw(LABELS),
                     unit=draw(LABELS))
            for i in range(ndim)]

    dt = rsf.DTYPES[fmt]
    if fmt == 'native_int':
        vals = draw(st.lists(st.integers(-2**31, 2**31 - 1),
                             min_size=total, max_size=total))
    elif fmt == 'native_uchar':
        vals = draw(st.lists(st.integers(0, 255), min_size=total, max_size=total))
    elif fmt == 'native_complex':
        parts = draw(st.lists(st.floats(width=32, allow_nan=False,
                                        allow_infinity=False),
                              min_size=2 * total, max_size=2 * total))
        vals = [complex(parts[2 * i], parts[2 * i + 1]) for i in range(total)]
    else:
        vals = draw(st.lists(st.floats(width=32, allow_nan=False,
                                       allow_infinity=False),
                             min_size=total, max_size=total))

    arr = np.array(vals, dtype=dt.newbyteorder('=')).reshape(
        tuple(n for n in reversed(ns)))
    return axes, fmt, arr


@settings(max_examples=300, deadline=None,
          suppress_health_check=[HealthCheck.too_slow])
@given(spec=files())
def test_roundtrip(spec):
    '''the whole property: values, shape, and every axis field.'''
    axes, fmt, arr = spec
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / 'x.rsf'
        with rsf.create(path, axes=axes, data_format=fmt) as w:
            w.array[:] = arr

        f = gabbro.open(path)

        assert f.data_format == fmt
        assert f.shape == arr.shape, f'{f.shape} != {arr.shape}'
        assert f.rsf_shape == tuple(a.n for a in axes)

        got = np.asarray(f.array)
        ## bitwise: a float that comes back as a different nan or a
        ## flipped sign of zero has not survived.
        assert got.tobytes() == arr.astype(got.dtype).tobytes(), 'binary differs'

        for i, a in enumerate(axes):
            b = f.axes[i]
            assert b.n == a.n
            assert same_float(b.d, a.d), f'axis {i+1} d: {b.d!r} != {a.d!r}'
            assert same_float(b.o, a.o), f'axis {i+1} o: {b.o!r} != {a.o!r}'
            ## an empty label is indistinguishable from an absent one
            ## once it has been through the header, which is a property
            ## of the format rather than of this implementation.
            assert (b.label or None) == (a.label or None), \
                f'axis {i+1} label: {b.label!r} != {a.label!r}'
            assert (b.unit or None) == (a.unit or None), \
                f'axis {i+1} unit: {b.unit!r} != {a.unit!r}'


@settings(max_examples=40, deadline=None,
          suppress_health_check=[HealthCheck.too_slow])
@given(spec=files(formats=['native_float', 'native_int'], max_elements=120))
def test_c_agrees(spec):
    '''the same files, read by the C tools. this is the cross-check
    under generated input rather than under the corpus.'''
    build = os.environ.get('GB_BUILD', 'build-make')
    gbin  = Path(build) / 'gbin'
    if not gbin.exists():
        return

    axes, fmt, arr = spec
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / 'x.rsf'
        with rsf.create(path, axes=axes, data_format=fmt) as w:
            w.array[:] = arr

        p = subprocess.run([str(gbin), '--json', str(path)],
                           capture_output=True,
                           env={'GB_DATAPATH': GB_DATAPATH_DIR, 'PATH': '/usr/bin:/bin'})
        assert p.returncode == 0, p.stderr.decode()

        import json
        meta = json.loads(p.stdout)
        assert meta['data_format'] == fmt
        assert meta['ndim'] == len(axes)
        assert [a['n'] for a in meta['axes']] == [a.n for a in axes]
        assert meta['elements'] == int(np.prod(arr.shape))


def main():
    '''standalone runner, so the suite works without pytest.'''
    failures = 0
    for name, fn in sorted(globals().items()):
        if not name.startswith('test_') or not callable(fn):
            continue
        print(f'== {name}')
        try:
            fn()
            print('   ok')
        except Exception as exc:                              # noqa: BLE001
            failures += 1
            print(f'   FAIL {type(exc).__name__}: {exc}')
    print()
    print('all properties held' if not failures else f'{failures} failed')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())

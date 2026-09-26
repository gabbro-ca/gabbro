#!/usr/bin/env python3
# the other half of the Phase 3 exit criterion (PLAN.md sect.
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
# Provenance: original work.
'''
the other half of the Phase 3 exit criterion (PLAN.md sect. 8): the
50-node reference flow must plan in under 100 ms and a 5000-node
synthetic under 2 s.

The warm number is the one that matters. It includes a topological
sort, five key components computed per task, a stat fingerprint per
input and per output, and a sqlite lookup per node. Cold is easier
because a missing output short-circuits before any of that.

    tests/flow/bench.py
'''
import shutil
import statistics
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent / 'python'))

import spec                                                   # noqa: E402
from adapters import FlowAdapter                              # noqa: E402
from gabbro import flow                                       # noqa: E402

BUDGET_50   = 100.0     # ms
BUDGET_5000 = 2000.0    # ms


def median_ms(fn, iters):
    ts = []
    for _ in range(iters):
        t0 = time.perf_counter()
        fn()
        ts.append(time.perf_counter() - t0)
    return statistics.median(ts) * 1000.0


def main():
    root = Path(tempfile.mkdtemp(prefix='flow-bench-'))
    adapter = FlowAdapter(flow, spec)
    ok = True

    s = spec.reference_flow(root / 'ref')
    h = adapter.build(s)
    cold = median_ms(lambda: adapter.plan(h), 3)
    adapter.run(h)
    warm = median_ms(lambda: adapter.plan(h), 5)
    up   = len(s.tasks) - len(adapter.plan(h))

    print('== 50-node reference flow ==')
    print(f'  tasks: {len(s.tasks)}')
    print(f'  plan, cold cache: {cold:7.2f} ms')
    print(f'  plan, warm cache: {warm:7.2f} ms   (budget {BUDGET_50:.0f} ms)')
    print(f'  up to date after a run: {up}/{len(s.tasks)}')
    ok &= warm < BUDGET_50 and up == len(s.tasks)

    print()
    print('== headroom: synthetic linear chains ==')
    for n in (500, 5000):
        d = root / f'syn_{n}'
        sp = spec.linear_flow(d, n_nodes=n)
        hh = adapter.build(sp)
        t  = median_ms(lambda: adapter.plan(hh), 3)
        per = t / n * 1000.0
        print(f'  n={n:5d}  plan, cold: {t:8.2f} ms  ({per:.1f} us/node)')
        if n == 5000:
            ok &= t < BUDGET_5000

    print()
    print('== why, on a real rebuild chain ==')
    s2 = spec.reference_flow(root / 'why')
    h2 = adapter.build(s2)
    adapter.run(h2)
    adapter.set_params(h2, 'window_03',
                       {**s2.by_name('window_03').params, 'j1': 4})
    print(adapter.why(h2, 'stack_03'))

    print()
    print('PASS' if ok else 'FAIL')
    if ok:
        shutil.rmtree(root, ignore_errors=True)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())

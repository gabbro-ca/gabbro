#!/usr/bin/env python3
# run the Phase 3 perturbation suite against an engine.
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
run the Phase 3 perturbation suite against an engine.

    tests/flow/run_scenarios.py [--engine bespoke-spike] [--workdir DIR]

Three outcomes per scenario:

    pass        the exact expected rebuild set came back
    FAIL        the wrong set. a FAIL that under-rebuilds is marked
                CRITICAL, because that is stale output surviving a run,
                which PLAN sect. 10 calls release-blocking
    gap         the engine cannot express the perturbation at all

The suite is the specification. It was written before the engine, so
gaps are expected until Phase 3 closes them, and the gap list is the
work remaining.

stdlib only. exits nonzero if anything failed.
'''
import argparse
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import scenarios                                                    # noqa: E402
from adapters import (BespokeSpikeAdapter, FlowAdapter,             # noqa: E402
                      MutantAdapter, Unsupported)


def _spike_adapter():
    spike = HERE.parent.parent / 'spikes' / 'flow_bespoke'
    sys.path.insert(0, str(spike))
    import engine

    return BespokeSpikeAdapter(engine)


def _flow_adapter(jobs=1):
    sys.path.insert(0, str(HERE.parent.parent / 'python'))
    import spec
    from gabbro import flow

    return FlowAdapter(flow, spec, jobs=jobs)


def load_engine(name, jobs=1):
    if name in ('flow', 'gabbro.flow'):
        return _flow_adapter(jobs)
    if name == 'bespoke-spike':
        return _spike_adapter()
    ## the two mutants exist to prove the suite can fail. see
    ## MutantAdapter for why that is worth a command-line flag.
    ## the mutants wrap the real engine, so that what they prove is
    ## that the suite can fail against the thing being shipped.
    if name == 'mutant-never':
        return MutantAdapter(_flow_adapter(jobs), mode='never')
    if name == 'mutant-always':
        return MutantAdapter(_flow_adapter(jobs), mode='always')
    raise SystemExit(f'no adapter named {name!r}')


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--engine', default='flow')
    ap.add_argument('--workdir', default=None, help='the work directory (default: a fresh one under the temp root, removed when the suite passes)')
    ap.add_argument('--verbose', action='store_true')
    ap.add_argument('--jobs', type=int, default=1,
                    help='run each scenario flow with this concurrency')
    args = ap.parse_args()

    adapter = load_engine(args.engine, jobs=args.jobs)
    auto    = args.workdir is None
    root    = Path(args.workdir or tempfile.mkdtemp(prefix='flow-scenarios-'))

    passed, failed, gaps, critical = [], [], [], []

    for i, fn in enumerate(scenarios.ALL, 1):
        case_dir = root / f'case_{i:02d}'
        try:
            res = fn(adapter, case_dir)
        except Unsupported as exc:
            name = fn.__doc__.strip().splitlines()[0] if fn.__doc__ else fn.__name__
            gaps.append((fn.__name__, str(exc)))
            print(f'  gap   {fn.__name__}: engine cannot express {exc}')
            continue
        except Exception as exc:                              # noqa: BLE001
            failed.append((fn.__name__, f'{type(exc).__name__}: {exc}'))
            print(f'  ERROR {fn.__name__}: {type(exc).__name__}: {exc}')
            continue

        if res.passed:
            passed.append(res)
            extra = f'  ({res.detail})' if res.detail and args.verbose else ''
            print(f'  pass  {res.name}{extra}')
        else:
            failed.append((res.name, res.detail))
            tag = 'CRITICAL' if res.critical else 'FAIL'
            print(f'  {tag:8s} {res.name}: {res.detail}')
            if res.critical:
                critical.append(res.name)

    total = len(scenarios.ALL)
    print()
    print(f'scenarios: {total}  pass: {len(passed)}  '
          f'fail: {len(failed)}  gap: {len(gaps)}')
    if critical:
        print()
        print('CRITICAL (under-rebuilt, stale output would survive):')
        for c in critical:
            print(f'  {c}')
    if gaps:
        print()
        print('gaps, which are the Phase 3 work list:')
        for name, what in gaps:
            print(f'  {name}: {what}')

    if auto and not failed:
        shutil.rmtree(root, ignore_errors=True)
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())

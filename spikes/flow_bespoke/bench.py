# benchmark the bespoke spike:
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, July 2026.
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
benchmark the bespoke spike:

  1. plan time on a 50-node reference flow, cold and warm cache.
  2. plan time on synthetic 500, 5000 nodes (headroom check).
  3. rebuild-detection correctness over perturbation scenarios.
  4. false-negative check: never say "up to date" when it isn't.

emits a plain-text report to stdout suitable for pasting into
docs/design/flow-engine-tradeoff.md.
'''
import os
import shutil
import statistics
import time
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from engine import Flow
from reference_flow import build, build_synthetic

def median_ms(times):
    return statistics.median(times) * 1000.0

def bench_plan_time(flow: Flow, iters: int = 5):
    ts = []
    for _ in range(iters):
        t0 = time.perf_counter()
        _  = flow.plan()
        ts.append(time.perf_counter() - t0)
    return median_ms(ts)

def clean(p: Path):
    if p.exists():
        shutil.rmtree(p)

def scenario_report(name, ok):
    tag = 'OK ' if ok else 'FAIL'
    print(f'  [{tag}] {name}')

def touch(path):
    ## bump mtime by 2s but keep content identical
    st = os.stat(path)
    os.utime(path, (st.st_atime, st.st_mtime + 2))

def bytes_replace_first(path, new_first_byte):
    b = Path(path).read_bytes()
    Path(path).write_bytes(bytes([new_first_byte]) + b[1:])

def main():
    root = Path('/tmp/gabbro-flow-bench')
    clean(root)

    print('== 50-node reference flow ==')
    f = build(root / 'ref')
    print(f'  tasks: {len(f.tasks)}')

    ## cold cache: outputs missing, so plan will say all rebuild.
    t_cold = bench_plan_time(f, iters=3)
    print(f'  plan time (cold cache, 3 iters, median): {t_cold:6.2f} ms')

    ## build once so the cache is warm and outputs exist.
    f.run()

    t_warm = bench_plan_time(f, iters=5)
    print(f'  plan time (warm cache, 5 iters, median): {t_warm:6.2f} ms')
    n_up_to_date = sum(1 for (_, need, _) in f.plan() if not need)
    print(f'  up-to-date after warm run: {n_up_to_date}/{len(f.tasks)}')

    print()
    print('== headroom check: synthetic linear chains ==')
    for n in (500, 5000):
        clean(root / f'syn_{n}')
        f2 = build_synthetic(root / f'syn_{n}', n_nodes=n)
        t2 = bench_plan_time(f2, iters=3)
        print(f'  n={n:5d}  plan (cold, median of 3): {t2:8.2f} ms  ({t2/n*1000:.1f} us/node)')

    print()
    print('== perturbation scenarios (should all detect rebuild need) ==')
    ## start each scenario from a warm, complete state.
    def fresh():
        clean(root / 'pert')
        ff = build(root / 'pert')
        ff.run()
        return ff

    ## 1. param change on one task
    ff = fresh()
    ## mutate the params of task 'window_00'
    for t in ff.tasks:
        if t.name == 'window_00':
            t.params = {**t.params, 'j1': 4}
            break
    plan = ff.plan()
    rebuilt = [t.name for t, need, _ in plan if need]
    ## expect window_00 to rebuild; its downstream should too because its
    ## input hash changes (after re-run), but at plan time before re-run,
    ## only window_00 has changed keys.
    ok = 'window_00' in rebuilt
    scenario_report('param change on window_00 flagged', ok)

    ## 2. input touch (mtime bump only, same content)
    ff = fresh()
    raw = str(root / 'pert' / 'raw' / 'shot_03.rsf')
    touch(raw)
    plan = ff.plan()
    ## with verify=stat, mtime bump invalidates the cached hash, but the
    ## re-hash comes back the same, so the task key is unchanged, and
    ## the task should NOT rebuild.
    n_rebuild = sum(1 for _, need, _ in plan if need)
    scenario_report(f'mtime touch alone does not force rebuild (rebuilt={n_rebuild})',
                    n_rebuild == 0)

    ## 3. input content change
    ff = fresh()
    raw = str(root / 'pert' / 'raw' / 'shot_04.rsf')
    bytes_replace_first(raw, 0xAB)
    plan   = ff.plan()
    names  = [t.name for t, need, _ in plan if need]
    ## shot_04's five stages must all rebuild.
    expected = {f'{s}_04' for s in ['dd', 'window', 'bandpass', 'nmo', 'stack']}
    ok = expected.issubset(set(names))
    scenario_report(f'content change of shot_04 rebuilds all 5 stages (got {names})', ok)

    ## 4. output deletion (nmo_07 and its downstream stack_07)
    ff = fresh()
    victim = str(root / 'pert' / 'work' / 'nmo_07.rsf')
    Path(victim).unlink()
    plan  = ff.plan()
    names = [t.name for t, need, _ in plan if need]
    scenario_report(f'delete nmo_07 -> {{nmo_07, stack_07}} rebuild (got {names})',
                    set(names) == {'nmo_07', 'stack_07'})

    ## 5. output corruption of bandpass_02 (and its downstream nmo_02, stack_02)
    ff = fresh()
    victim = str(root / 'pert' / 'work' / 'bandpass_02.rsf')
    Path(victim).write_bytes(b'corrupted')
    plan  = ff.plan()
    names = [t.name for t, need, _ in plan if need]
    scenario_report(f'corrupt bandpass_02 -> {{bandpass_02, nmo_02, stack_02}} (got {names})',
                    set(names) == {'bandpass_02', 'nmo_02', 'stack_02'})

    ## 6. false-negative check: no change, everything up to date
    ff = fresh()
    n = sum(1 for _, need, _ in ff.plan() if need)
    scenario_report(f'no change -> zero rebuilds (got {n})', n == 0)

    ## 7. why() explains a rebuild
    ff = fresh()
    victim = str(root / 'pert' / 'work' / 'stack_01.rsf')
    Path(victim).unlink()
    msg = ff.why(victim)
    scenario_report(f'why({victim}) returns explanation: {msg!r}',
                    'rebuild required' in msg)

if __name__ == '__main__':
    main()

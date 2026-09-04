# the twenty perturbation scenarios of the Phase 3 exit criterion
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
the twenty perturbation scenarios of the Phase 3 exit criterion
(PLAN.md sect. 8). each one puts a flow into a known-good state, does
one thing to it, and asserts the exact set of tasks that must rebuild.

exact, not "at least". a scenario that rebuilds too much is a
performance bug and is reported as a failure here; a scenario that
rebuilds too little is the release-blocking defect PLAN sect. 10 calls
fatal, and several of these exist only to hunt for it.

the seven categories PLAN names are param change, input touch, input
content change, tool rebuild, env change, output deleted, and output
corrupted. the twenty below cover those and the cases that sit between
them, which is where a caching bug actually lives.

each scenario is a function taking an engine adapter and a working
directory and returning a Result. no engine is imported here.
'''
import os
from dataclasses import dataclass
from pathlib import Path

from spec import (ENV_ALLOWLIST, IMPLICIT_DEFAULTS, STAGES, downstream_of,
                  reference_flow, shot_chain)


@dataclass
class Result:
    name:     str
    passed:   bool
    detail:   str = ''
    critical: bool = False      # a false negative, not merely wrong


def _cmp(name, got, want, critical_if_missing=True):
    '''compare rebuild sets. under-rebuilding is flagged critical: that
    is stale output surviving a run.'''
    got, want = set(got), set(want)
    if got == want:
        return Result(name, True)
    missing = want - got
    extra   = got - want
    bits = []
    if missing:
        bits.append(f'MISSED {sorted(missing)}')
    if extra:
        bits.append(f'spurious {sorted(extra)}')
    return Result(name, False, '; '.join(bits),
                  critical=bool(missing) and critical_if_missing)


def _steady(adapter, root, mutate_spec=None):
    '''build a flow, optionally alter it, run it to completion, and
    return (spec, handle) in a state where nothing needs rebuilding.'''
    import shutil

    if Path(root).exists():
        shutil.rmtree(root)
    spec = reference_flow(root)
    if mutate_spec:
        mutate_spec(spec)
    handle = adapter.build(spec)
    adapter.run(handle)
    return spec, handle


## ---- inputs -------------------------------------------------------------

def s01_input_content_changed(adapter, root):
    '''the ordinary case. one raw input differs, its whole chain goes.'''
    spec, h = _steady(adapter, root)
    p = Path(spec.root / 'raw' / 'shot_04.rsf')
    p.write_bytes(b'\xab' + p.read_bytes()[1:])
    return _cmp('01 input content changed', adapter.plan(h), shot_chain(4))


def s02_input_touched_only(adapter, root):
    '''mtime moves, content does not. nothing may rebuild. this is the
    case that makes timestamp-only engines useless on large data.'''
    spec, h = _steady(adapter, root)
    p  = spec.root / 'raw' / 'shot_03.rsf'
    st = p.stat()
    os.utime(p, (st.st_atime, st.st_mtime + 120))
    return _cmp('02 input touched, content identical', adapter.plan(h), set(),
                critical_if_missing=False)


def s03_input_rewritten_identical(adapter, root):
    '''deleted and rewritten byte for byte: new inode, new mtime, same
    content. a stat-keyed cache must fall through to the content hash
    and conclude nothing changed.'''
    spec, h = _steady(adapter, root)
    p    = spec.root / 'raw' / 'shot_05.rsf'
    data = p.read_bytes()
    p.unlink()
    p.write_bytes(data)
    return _cmp('03 input rewritten with identical bytes', adapter.plan(h),
                set(), critical_if_missing=False)


def s04_input_truncated(adapter, root):
    spec, h = _steady(adapter, root)
    p = spec.root / 'raw' / 'shot_06.rsf'
    p.write_bytes(p.read_bytes()[:8])
    return _cmp('04 input truncated', adapter.plan(h), shot_chain(6))


def s05_input_appended(adapter, root):
    spec, h = _steady(adapter, root)
    p = spec.root / 'raw' / 'shot_07.rsf'
    p.write_bytes(p.read_bytes() + b'extra')
    return _cmp('05 input grew', adapter.plan(h), shot_chain(7))


def s06_input_changed_same_size_and_mtime(adapter, root):
    '''the adversarial one. content differs, size identical, mtime
    restored to what it was. a stat-tiered cache is designed to miss
    this, so the contract is: verify=stat may miss it, verify=hash must
    not. an engine that misses it under verify=hash has the fatal
    defect.'''
    spec, h = _steady(adapter, root)
    p  = spec.root / 'raw' / 'shot_08.rsf'
    st = p.stat()
    old = p.read_bytes()
    p.write_bytes(b'\x99' + old[1:])
    assert len(p.read_bytes()) == len(old)
    ## restore the timestamp to the nanosecond. going through float
    ## seconds loses precision, which leaves the fingerprint different
    ## and lets a stat-keyed cache notice the change for the wrong
    ## reason, so this scenario would pass without testing anything.
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
    assert p.stat().st_mtime_ns == st.st_mtime_ns
    assert p.stat().st_size     == st.st_size

    ## the stat tier is observed FIRST. a verify=hash pass recomputes
    ## and stores the new digest, so asking it first would leave the
    ## stat tier reading a corrected fingerprint and appearing to have
    ## caught what it is designed to miss.
    got_stat = set(adapter.plan(h, verify='stat'))
    got_hash = adapter.plan(h, verify='hash')

    r = _cmp('06 input changed, size and mtime unchanged (verify=hash)',
             got_hash, shot_chain(8))
    if not r.passed:
        return r
    note = ('stat tier also caught it' if got_stat
            else 'stat tier missed it, as designed')
    return Result(r.name, True, note)


def s07_raw_input_deleted(adapter, root):
    '''an input nothing produces has gone. this must be an error, and
    must never be reported as up to date.'''
    spec, h = _steady(adapter, root)
    (spec.root / 'raw' / 'shot_09.rsf').unlink()
    try:
        got = set(adapter.plan(h))
    except Exception as exc:                                  # noqa: BLE001
        return Result('07 raw input deleted', True, f'raised {type(exc).__name__}')
    ok = bool(got & shot_chain(9))
    return Result('07 raw input deleted', ok,
                  '' if ok else 'reported up to date with a missing input',
                  critical=not ok)


## ---- parameters ---------------------------------------------------------

def s08_param_value_changed(adapter, root):
    spec, h = _steady(adapter, root)
    adapter.set_params(h, 'window_00', {**spec.by_name('window_00').params,
                                        'j1': 4})
    return _cmp('08 param value changed', adapter.plan(h),
                downstream_of(spec, 'window_00'))


def s09_param_added(adapter, root):
    spec, h = _steady(adapter, root)
    adapter.set_params(h, 'bandpass_01',
                       {**spec.by_name('bandpass_01').params, 'taper': 5})
    return _cmp('09 param added', adapter.plan(h),
                downstream_of(spec, 'bandpass_01'))


def s10_param_removed(adapter, root):
    spec, h = _steady(adapter, root)
    p = dict(spec.by_name('window_02').params)
    p.pop('f1')
    adapter.set_params(h, 'window_02', p)
    return _cmp('10 param removed', adapter.plan(h),
                downstream_of(spec, 'window_02'))


def s11_param_order_changed(adapter, root):
    '''same parameters, different insertion order. the key is over
    canonical form, so nothing may rebuild.'''
    spec, h = _steady(adapter, root)
    p = spec.by_name('window_03').params
    adapter.set_params(h, 'window_03',
                       {k: p[k] for k in reversed(list(p))})
    return _cmp('11 param order changed only', adapter.plan(h), set(),
                critical_if_missing=False)


def s12_param_set_to_its_default(adapter, root):
    '''stating a default explicitly must not change the key. PLAN
    sect. 6.4: defaults are resolved and included, so a flow that omits
    one and a flow that states it are the same flow.'''
    spec, h = _steady(adapter, root)
    implicit = IMPLICIT_DEFAULTS['window']
    if not implicit:
        return Result('12 param set to its own default', True, 'no default to state')
    adapter.set_params(h, 'window_04',
                       {**spec.by_name('window_04').params, **implicit})
    return _cmp('12 param set to its own default', adapter.plan(h), set(),
                critical_if_missing=False)


## ---- tool identity ------------------------------------------------------

def s13_tool_binary_changed(adapter, root):
    '''the tool at the same path is now different bytes. every task
    that uses it rebuilds. PLAN sect. 6.4 folds a hash of the binary
    into tool_identity precisely for this.'''
    spec, h = _steady(adapter, root)
    adapter.set_tool_hash(h, 'window', 'deadbeef')
    want = set()
    for t in spec.tasks:
        if t.tool == 'window':
            want |= downstream_of(spec, t.name)
    return _cmp('13 tool binary content changed', adapter.plan(h), want)


def s14_tool_version_changed(adapter, root):
    spec, h = _steady(adapter, root)
    adapter.set_tool_id(h, 'nmo', 'nmo@0.2')
    want = set()
    for t in spec.tasks:
        if t.tool == 'nmo':
            want |= downstream_of(spec, t.name)
    return _cmp('14 tool version changed', adapter.plan(h), want)


## ---- environment --------------------------------------------------------

def s15_allowlisted_env_changed(adapter, root):
    spec, h = _steady(adapter, root)
    adapter.set_env(h, {ENV_ALLOWLIST[0]: '8'})
    return _cmp('15 allowlisted env var changed', adapter.plan(h),
                set(spec.names()))


def s16_unlisted_env_changed(adapter, root):
    '''anything outside the allowlist must be invisible, or the cache
    never hits twice on the same machine.'''
    spec, h = _steady(adapter, root)
    adapter.set_env(h, {'SOME_UNRELATED_VAR': 'whatever'})
    return _cmp('16 unlisted env var changed', adapter.plan(h), set(),
                critical_if_missing=False)


## ---- outputs ------------------------------------------------------------

def s17_output_deleted(adapter, root):
    spec, h = _steady(adapter, root)
    Path(spec.by_name('nmo_07').output).unlink()
    return _cmp('17 output deleted', adapter.plan(h),
                downstream_of(spec, 'nmo_07'))


def s18_output_corrupted(adapter, root):
    '''an intermediate edited in place. the engine must regenerate it,
    not merely rebuild what reads it. doit fails this one by default;
    see docs/design/flow-engine-tradeoff.md.'''
    spec, h = _steady(adapter, root)
    Path(spec.by_name('bandpass_02').output).write_bytes(b'corrupted')
    return _cmp('18 output corrupted in place', adapter.plan(h),
                downstream_of(spec, 'bandpass_02'))


def s19_output_truncated(adapter, root):
    spec, h = _steady(adapter, root)
    p = Path(spec.by_name('dd_05').output)
    p.write_bytes(p.read_bytes()[:4])
    return _cmp('19 output truncated', adapter.plan(h),
                downstream_of(spec, 'dd_05'))


def s20_output_touched_only(adapter, root):
    spec, h = _steady(adapter, root)
    p  = Path(spec.by_name('stack_06').output)
    st = p.stat()
    os.utime(p, (st.st_atime, st.st_mtime + 120))
    return _cmp('20 output touched, content identical', adapter.plan(h),
                set(), critical_if_missing=False)


## ---- whole-flow invariants ----------------------------------------------

def s21_no_change(adapter, root):
    '''the canary. if this ever fails the cache is not a cache.'''
    _spec, h = _steady(adapter, root)
    return _cmp('21 nothing changed', adapter.plan(h), set(),
                critical_if_missing=False)


def s22_engine_version_bumped(adapter, root):
    spec, h = _steady(adapter, root)
    adapter.set_engine_version(h, 'bumped')
    return _cmp('22 engine version bumped', adapter.plan(h), set(spec.names()))


def s23_params_returned_to_original(adapter, root):
    '''the ABA case, and the sharpest false-negative hunt here. run with
    j1=2, run with j1=4, then set j1 back to 2. the cache holds an entry
    for the original key whose output path exists, but the bytes on disk
    are now the ones the second run wrote. an engine that trusts the key
    alone reports up to date and leaves the wrong file in place forever.'''
    spec, h = _steady(adapter, root)
    original = dict(spec.by_name('window_08').params)

    adapter.set_params(h, 'window_08', {**original, 'j1': 4})
    adapter.run(h)
    adapter.set_params(h, 'window_08', original)

    return _cmp('23 params changed and changed back (ABA)', adapter.plan(h),
                downstream_of(spec, 'window_08'))


def s24_cache_deleted(adapter, root):
    '''losing the cache must cost time, never correctness. outputs are
    all present and valid, so an engine may legitimately rebuild
    everything; what it may not do is claim to know they are current
    when it has no record of producing them.'''
    _spec, h = _steady(adapter, root)
    adapter.drop_cache(h)
    got = set(adapter.plan(h))
    ok  = len(got) > 0
    return Result('24 cache deleted', ok,
                  '' if ok else 'claimed up to date with no cache',
                  critical=not ok)


def s25_downstream_task_added(adapter, root):
    '''extending a flow rebuilds only the extension.'''
    spec, h = _steady(adapter, root)
    new_out = str(spec.root / 'work' / 'extra_00.rsf')
    adapter.add_task(h, name='extra_00', tool='stack',
                     inputs=[spec.by_name('stack_00').output],
                     output=new_out, params={'axis': 3},
                     tool_id='stack@0.1')
    return _cmp('25 downstream task added', adapter.plan(h), {'extra_00'})


## ---- explanation ---------------------------------------------------------
## PLAN sect. 8 asks not only that the right things rebuild but that
## `why` explains each. an explanation that says "the key did not match"
## is true and useless, so these require the specific cause to appear.

def s26_why_names_the_param(adapter, root):
    spec, h = _steady(adapter, root)
    adapter.set_params(h, 'window_05',
                       {**spec.by_name('window_05').params, 'j1': 9})
    msg = adapter.why(h, 'window_05')
    ok  = 'j1' in msg and '9' in msg
    return Result('26 why names the parameter that changed', ok,
                  '' if ok else f'said: {msg!r}')


def s27_why_follows_the_chain(adapter, root):
    '''the target itself did not change; something four stages upstream
    did. the explanation has to walk back to it.'''
    spec, h = _steady(adapter, root)
    adapter.set_params(h, 'window_06',
                       {**spec.by_name('window_06').params, 'j1': 9})
    msg = adapter.why(h, 'stack_06')
    ok  = 'window_06' in msg and 'j1' in msg
    return Result('27 why follows the chain to the cause', ok,
                  '' if ok else f'said: {msg!r}')


def s28_why_on_a_current_target(adapter, root):
    _spec, h = _steady(adapter, root)
    msg = adapter.why(h, 'stack_07')
    ok  = 'up to date' in msg
    return Result('28 why on a target that is current', ok,
                  '' if ok else f'said: {msg!r}')


ALL = [
    s01_input_content_changed,
    s02_input_touched_only,
    s03_input_rewritten_identical,
    s04_input_truncated,
    s05_input_appended,
    s06_input_changed_same_size_and_mtime,
    s07_raw_input_deleted,
    s08_param_value_changed,
    s09_param_added,
    s10_param_removed,
    s11_param_order_changed,
    s12_param_set_to_its_default,
    s13_tool_binary_changed,
    s14_tool_version_changed,
    s15_allowlisted_env_changed,
    s16_unlisted_env_changed,
    s17_output_deleted,
    s18_output_corrupted,
    s19_output_truncated,
    s20_output_touched_only,
    s21_no_change,
    s22_engine_version_bumped,
    s23_params_returned_to_original,
    s24_cache_deleted,
    s25_downstream_task_added,
    s26_why_names_the_param,
    s27_why_follows_the_chain,
    s28_why_on_a_current_target,
]

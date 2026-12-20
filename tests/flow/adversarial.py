# the adversarial false-negative suite.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, August 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the adversarial false-negative suite.

The 28 perturbation scenarios check the polite failure modes. The Phase
3 exit criterion (PLAN.md sect. 8) says zero false-negative rebuilds is
release-blocking and says to test it adversarially, so these scenarios
attack the engine the way an unlucky filesystem or a hostile user
would: binaries edited behind unchanged headers, content swaps that
preserve size and mtime, rewrites in the second of a whole-second
time, clocks that run backwards, binaries replaced in place, and the
cache database corrupted or deleted mid-run.

Unlike scenarios.py, this suite imports the shipped engine directly:
several attacks aim at rsf header/binary semantics and at the
sqlite cache file itself, which the engine-neutral adapter surface has
no vocabulary for. What is engine-neutral about it is the mutation
rule: run_adversarial.py --engine mutant-never must fail every scenario
here, or the suite has stopped testing anything.

Each task in these flows reads real header+binary pairs and writes
real header+binary pairs, so a stale binary shows up as wrong bytes
and not merely as a wrong verdict.
'''
import __future__
import contextlib
import functools
import hashlib
import importlib
import importlib.util
import json
import os
import runpy
import shutil
import subprocess
import sys
import time
import warnings
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent / 'python'))

from scenarios import Result                                  # noqa: E402
from spec import ENV_ALLOWLIST                                # noqa: E402
from gabbro.flow import Flow, FlowError, ProcExecutor, Task, ToolInfo  # noqa: E402
from gabbro.flow.cli import load_flow                         # noqa: E402
from gabbro.flow.graph import run_action                      # noqa: E402


## ---- the engine under test ----------------------------------------------

class Engine:
    '''the shipped engine, driven directly.'''

    name = 'flow'

    def new_flow(self, workdir):
        return Flow(workdir=workdir, env=dict(os.environ),
                    allowlist=list(ENV_ALLOWLIST))

    def plan_set(self, flow, verify='stat'):
        return flow.stale(verify=verify)

    def run(self, flow, executor=None):
        return flow.run(executor=executor)

    def why(self, flow, name):
        return flow.why(name)


class MutantNever(Engine):
    '''claims everything is always up to date. every scenario in this
    file must fail against it, which is what proves the scenarios can
    fail at all. see tests/flow/README.md.'''

    name = 'mutant-never'

    def plan_set(self, flow, verify='stat'):
        return set()


## ---- rsf pairs and the tasks that consume them --------------------------

def write_pair(hdr_path, binary):
    '''an rsf header and its binary, written by hand.'''
    hdr = Path(hdr_path)
    Path(f'{hdr}@').write_bytes(binary)
    hdr.write_text(f'n1={len(binary)}\nesize=1\n'
                   f'data_format="native_uchar"\nin="{hdr.name}@"\n')
    return hdr


def read_binary(hdr_path):
    '''the binary the header points at, resolved the way a tool would.'''
    hdr = Path(hdr_path)
    raw = hdr.read_bytes()
    try:
        text = raw.decode('utf-8')
    except UnicodeDecodeError:
        text = raw.decode('latin-1')    # a34 writes one latin-1 header
    for line in text.splitlines():
        if line.startswith('in="') and line.endswith('"'):
            return (hdr.parent / line[4:-1]).read_bytes()
    raise AssertionError(f'{hdr}: no in= binding')


def act(tool):
    '''what a tool does: digest everything it read, header and binary
    both, plus its parameters. a stale input therefore produces wrong
    output bytes, not just a wrong rebuild verdict.'''
    def action(inputs, output, params):
        h = hashlib.blake2b(digest_size=16)
        for p in inputs:
            h.update(Path(p).read_bytes())
            h.update(read_binary(p))
        h.update(repr(sorted(params.items())).encode())
        Path(output).parent.mkdir(parents=True, exist_ok=True)
        write_pair(output, tool.encode() + h.digest())
    return action


def _build(eng, root):
    '''the two-task chain over whatever files are already at root:
    seed.rsf -> t1(filt) -> b.rsf -> t2(stk) -> c.rsf. tools are fake
    binaries on disk so tool identity goes through the content cache
    exactly as it would for a built gb binary.'''
    root = Path(root)
    flow = eng.new_flow(root / '.flow')
    flow.tool(ToolInfo(name='filt', tool_id='filt@1',
                       binary=str(root / 'bin' / 'gbfilt')))
    flow.tool(ToolInfo(name='stk', tool_id='stk@1',
                       binary=str(root / 'bin' / 'gbstk')))
    flow.add(Task(name='t1', tool='filt',
                  inputs=[str(root / 'raw' / 'seed.rsf')],
                  output=str(root / 'work' / 'b.rsf'),
                  params={'a': 1}, action=act('filt')))
    flow.add(Task(name='t2', tool='stk',
                  inputs=[str(root / 'work' / 'b.rsf')],
                  output=str(root / 'work' / 'c.rsf'),
                  params={}, action=act('stk')))
    return flow


def _steady(eng, root):
    '''fresh files, a built flow, and a completed run: the state in
    which nothing needs rebuilding.'''
    root = Path(root)
    if root.exists():
        shutil.rmtree(root)
    for d in ('raw', 'bin', 'work'):
        (root / d).mkdir(parents=True)
    write_pair(root / 'raw' / 'seed.rsf', bytes(range(64)))
    (root / 'bin' / 'gbfilt').write_bytes(b'fake filt binary v1' + b'\0' * 45)
    (root / 'bin' / 'gbstk').write_bytes(b'fake stk binary v1' + b'\0' * 46)
    flow = _build(eng, root)
    eng.run(flow)
    return flow


def _swap_preserving_stat(path, new_bytes):
    '''replace a file's content while keeping size and mtime_ns, the
    fingerprint the stat tier trusts.'''
    p  = Path(path)
    st = p.stat()
    assert len(new_bytes) == st.st_size, 'the swap must preserve size'
    p.write_bytes(new_bytes)
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
    assert p.stat().st_mtime_ns == st.st_mtime_ns
    assert p.stat().st_size     == st.st_size


def _cmp(name, got, want, critical_if_missing=True):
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


## ---- the scenarios ------------------------------------------------------

def a01_binary_edited_behind_header(eng, root):
    '''the binary changes; the header, which is the path the
    flow names, does not. an engine that hashes only the named file
    reports up to date while every downstream byte is stale.'''
    flow = _steady(eng, root)
    pay  = Path(root) / 'raw' / 'seed.rsf@'
    pay.write_bytes(bytes(reversed(range(64))))
    r = _cmp('a01 binary edited behind unchanged header',
             eng.plan_set(flow), {'t1', 't2'})
    if not r.passed:
        return r
    why = eng.why(flow, 't1')
    if 'input' not in why:
        return Result(r.name, False,
                      f'rebuilds, but why() does not name the input: {why!r}')
    return r


def a02_binary_swap_same_size_and_mtime(eng, root):
    '''a01 with the stat fingerprint preserved too. the contract is the
    same as scenario 06: verify=stat is designed to miss this,
    verify=hash must not.'''
    flow = _steady(eng, root)
    _swap_preserving_stat(Path(root) / 'raw' / 'seed.rsf@',
                          bytes(reversed(range(64))))
    got_stat = set(eng.plan_set(flow, verify='stat'))
    got_hash = eng.plan_set(flow, verify='hash')
    r = _cmp('a02 binary swap, size and mtime preserved (verify=hash)',
             got_hash, {'t1', 't2'})
    if not r.passed:
        return r
    note = ('stat tier also caught it' if got_stat
            else 'stat tier missed it, as designed')
    return Result(r.name, True, note)


def a03_intermediate_binary_corrupted(eng, root):
    '''an intermediate output's binary rots on disk. its producer must
    rerun (the recorded result is gone) and its consumer must rerun
    (its input is not what it read).'''
    flow = _steady(eng, root)
    pay  = Path(root) / 'work' / 'b.rsf@'
    pay.write_bytes(b'\xde\xad' + pay.read_bytes()[2:])
    return _cmp('a03 intermediate binary corrupted',
                eng.plan_set(flow), {'t1', 't2'})


def a04_final_binary_deleted(eng, root):
    '''the terminal output's binary is deleted; its header survives.
    the target looks present to any check that stops at the named
    file.'''
    flow = _steady(eng, root)
    (Path(root) / 'work' / 'c.rsf@').unlink()
    return _cmp('a04 final output binary deleted',
                eng.plan_set(flow), {'t2'})


def a05_input_binary_missing(eng, root):
    '''a raw input's binary is gone. this must never read as up to
    date; rebuild or a loud error are both honest answers.'''
    flow = _steady(eng, root)
    (Path(root) / 'raw' / 'seed.rsf@').unlink()
    try:
        got = set(eng.plan_set(flow))
    except Exception as exc:                                  # noqa: BLE001
        return Result('a05 input binary missing', True,
                      f'raised {type(exc).__name__}')
    ok = 't1' in got
    return Result('a05 input binary missing', ok,
                  '' if ok else 'reported up to date with a missing binary',
                  critical=not ok)


def a06_input_swapped_with_backdated_mtime(eng, root):
    '''same-size content swap with the mtime set into the past, the
    shape of a file restored from backup or written under clock skew.
    an engine that compares mtimes by ordering instead of equality
    trusts anything older than its record.'''
    flow = _steady(eng, root)
    p    = Path(root) / 'raw' / 'seed.rsf@'
    st   = p.stat()
    p.write_bytes(bytes(reversed(range(64))))
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns - 10**10))
    return _cmp('a06 input swapped, mtime backdated',
                eng.plan_set(flow), {'t1', 't2'})


def a07_binary_swapped_same_size_and_mtime(eng, root):
    '''the tool binary is replaced in place, size and mtime preserved,
    version string untouched: a rebuilt tool that lies about itself as
    hard as the filesystem allows. same contract as a02: verify=hash
    must catch what the stat tier is designed to miss.'''
    flow = _steady(eng, root)
    binf = Path(root) / 'bin' / 'gbfilt'
    _swap_preserving_stat(binf, b'fake filt binary v2' + b'\0' * 45)
    got_stat = set(eng.plan_set(flow, verify='stat'))
    got_hash = eng.plan_set(flow, verify='hash')
    r = _cmp('a07 binary swapped, size and mtime preserved (verify=hash)',
             got_hash, {'t1', 't2'})
    if not r.passed:
        return r
    note = ('stat tier also caught it' if got_stat
            else 'stat tier missed it, as designed')
    return Result(r.name, True, note)


def _whole_second():
    '''the whole second the clock is in, in ns: the time a filesystem
    that keeps whole seconds (HFS+) gives a write made now.'''
    return time.time_ns() // 10**9 * 10**9


def _rewrite_in_its_second(eng, root, flow):
    '''the raw binary given the whole second the clock is in, as such
    a filesystem gives its write; a plan, which fingerprints it in that
    second; then the binary rewritten in place at its own size and
    given the same second, as that filesystem gives the rewrite. the
    content did not change at the first plan, so nothing may rebuild
    there: a [control] message when something did, else None.'''
    pay = Path(root) / 'raw' / 'seed.rsf@'
    sec = _whole_second()
    os.utime(pay, ns=(sec, sec))
    got = set(eng.plan_set(flow))
    if got:
        return f'[control] the time alone rebuilt {sorted(got)}'
    pay.write_bytes(bytes(reversed(range(64))))
    os.utime(pay, ns=(sec, sec))
    return None


def _rsf_digest(hdr):
    '''the digest the engine keys an rsf pair by (Cache.file_digest:
    the header's blake2b at 128 bits, a +, the binary's), recomputed
    independently of any engine.'''
    def b2(data):
        return hashlib.blake2b(data, digest_size=16).hexdigest()
    return f'{b2(Path(hdr).read_bytes())}+{b2(read_binary(hdr))}'


def a38_rewritten_in_the_second_of_its_time(eng, root):
    '''a filesystem that keeps whole seconds (HFS+) gives every write
    in one second that second's time, so a raw binary rewritten in
    place at its own size in the second the stat tier fingerprinted
    it keeps size, inode and time with nothing put back (issue #221;
    the suite with its temp root on HFS+ missed s01, a01, a03 and
    more this way). simulated on any filesystem by giving the binary,
    and then its rewrite, the whole second the clock is in. a02 and
    a07, the stat tier's stated blind spot, rewrite a file and then
    put back the time it had, which the filesystem would not give the
    rewrite where times are finer than a second; here nothing is put
    back, the rewrite has the time a filesystem that keeps whole
    seconds gives any write in that second, and a fingerprint taken
    while a later write could still share its time is no evidence:
    both tasks rebuild, and b.rsf is made from the bytes on disk.'''
    name = 'a38 binary rewritten at its size in its whole second'
    flow = _steady(eng, root)
    ctl  = _rewrite_in_its_second(eng, root, flow)
    if ctl:
        return Result(name, False, ctl)
    r = _cmp(name, eng.plan_set(flow), {'t1', 't2'})
    if not r.passed:
        return r
    eng.run(flow)
    want = b'filt' + _digest_of(root, 'raw/seed.rsf', {'a': 1})
    ok   = read_binary(Path(root) / 'work' / 'b.rsf') == want
    return Result(name, ok, '' if ok else 'b.rsf is not made from the '
                                          'bytes on disk', critical=not ok)


def a39_rebuilt_output_records_the_bytes_on_disk(eng, root):
    '''a38, with b.rsf deleted after the rewrite, so its task rebuilds
    for that reason whatever the stat tier says (issue #221). the run
    must key it, and its sidecar record it, by the raw binary on disk,
    not by the bytes the rewrite replaced: a sidecar describes the run
    that produced the bytes beside it (docs/specs/gabbro-prov-1.md),
    and a key taken from the stale fingerprint would call b.rsf current
    at every later plan.'''
    name = 'a39 a rebuild after it records the bytes on disk'
    root = Path(root)
    flow = _steady(eng, root)
    ctl  = _rewrite_in_its_second(eng, root, flow)
    if ctl:
        return Result(name, False, ctl)
    (root / 'work' / 'b.rsf').unlink()
    r = _cmp(name, eng.plan_set(flow), {'t1', 't2'})
    if not r.passed:
        return r
    eng.run(flow)
    side = json.loads((root / 'work' / 'b.rsf.prov.json').read_text())
    have = side['inputs'][0]['hash']
    want = _rsf_digest(root / 'raw' / 'seed.rsf')
    if have != want:
        return Result(name, False, f'the sidecar of b.rsf records seed.rsf '
                                   f'as {have}, the file on disk is {want}',
                      critical=True)
    left = set(eng.plan_set(flow, verify='hash'))
    return Result(name, not left, '' if not left else
                  f'--verify hash still rebuilds {sorted(left)}: the record '
                  f'is keyed by bytes no longer on disk', critical=bool(left))


def act_packed(tool):
    '''act(), writing one self-contained file instead of a pair, as a
    packed pipeline output is.'''
    def action(inputs, output, params):
        h = hashlib.blake2b(digest_size=16)
        for p in inputs:
            h.update(Path(p).read_bytes())
            h.update(read_binary(p))
        h.update(repr(sorted(params.items())).encode())
        Path(output).parent.mkdir(parents=True, exist_ok=True)
        Path(output).write_bytes(tool.encode() + h.digest())
    return action


class HashedAsWritten:
    '''an executor that plays a packed pipeline's copy loop (ADR 0019)
    on a filesystem that keeps whole seconds: the action writes its
    one self-contained output, the output is given the whole second
    the clock is in, as such a filesystem gives the write, and its
    digest goes back to the engine as one taken from the bytes as
    they were written, which the engine records through
    Cache.remember with no read.'''

    def run(self, task, gpus=None, cpus=None):
        run_action(task)
        out = Path(task.output)
        sec = _whole_second()
        os.utime(out, ns=(sec, sec))
        return {'output_hash': hashlib.blake2b(out.read_bytes(),
                                               digest_size=16).hexdigest()}


def a40_output_rewritten_in_the_second_it_was_written(eng, root):
    '''the output side of a38 (issue #221). an output whose digest the
    executor took as it was written is recorded through Cache.remember
    with the fingerprint the file has then. on a filesystem that keeps
    whole seconds that fingerprint's time is the second of the write,
    and a rewrite of the output in place at its own size in that
    second keeps size, inode and time with nothing put back, so a
    fingerprint kept with that time would call the rewritten output
    the cached result. simulated on any filesystem by HashedAsWritten
    and by giving the rewrite the same second: t1 must rebuild, and
    the run leave the bytes t1 makes.'''
    name = 'a40 output rewritten at its size in the second it was written'
    root = Path(root)
    if root.exists():
        shutil.rmtree(root)
    for d in ('raw', 'bin', 'work'):
        (root / d).mkdir(parents=True)
    write_pair(root / 'raw' / 'seed.rsf', bytes(range(64)))
    (root / 'bin' / 'gbfilt').write_bytes(b'fake filt binary v1' + b'\0' * 45)
    out  = root / 'work' / 'b.bin'
    flow = eng.new_flow(root / '.flow')
    flow.tool(ToolInfo(name='filt', tool_id='filt@1',
                       binary=str(root / 'bin' / 'gbfilt')))
    flow.add(Task(name='t1', tool='filt',
                  inputs=[str(root / 'raw' / 'seed.rsf')], output=str(out),
                  params={'a': 1}, action=act_packed('filt')))
    took = []
    keep = flow.cache.remember

    def remember(path, digest):
        took.append(path)
        return keep(path, digest)

    flow.cache.remember = remember
    eng.run(flow, executor=HashedAsWritten())
    if str(out) not in took:
        return Result(name, False, '[control] the engine read b.bin back '
                                   'instead of recording the digest it was '
                                   'given (Cache.remember)')
    got = set(eng.plan_set(flow))
    if got:
        return Result(name, False, f'[control] the run alone rebuilt '
                                   f'{sorted(got)}')
    sec = out.stat().st_mtime_ns
    with open(out, 'r+b') as f:         # in place, at its own size
        f.write(b'tlif')
    os.utime(out, ns=(sec, sec))
    r = _cmp(name, eng.plan_set(flow), {'t1'})
    if not r.passed:
        return r
    eng.run(flow, executor=HashedAsWritten())
    want = b'filt' + _digest_of(root, 'raw/seed.rsf', {'a': 1})
    ok   = out.read_bytes() == want
    return Result(name, ok, '' if ok else 'b.bin is not the bytes t1 makes',
                  critical=not ok)


def a08_cache_db_corrupted(eng, root):
    '''the cache database is garbage. losing the cache may cost time;
    it may never cost correctness and it may never be fatal: the honest
    answers are a full rebuild or a loud error, and silence is the
    defect.'''
    flow = _steady(eng, root)
    flow.cache.close()
    db = Path(root) / '.flow' / 'cache.db'
    for extra in (f'{db}-wal', f'{db}-shm'):
        Path(extra).unlink(missing_ok=True)
    db.write_bytes(b'this is not a sqlite database ' * 64)
    try:
        fresh = _build(eng, root)
        got   = set(eng.plan_set(fresh))
    except Exception as exc:                                  # noqa: BLE001
        return Result('a08 cache db corrupted', False,
                      f'engine died: {type(exc).__name__}: {exc}')
    return _cmp('a08 cache db corrupted', got, {'t1', 't2'},
                critical_if_missing=True)


def a09_cache_db_deleted_mid_run(eng, root):
    '''the cache database vanishes while a run is executing. the run in
    flight and every later plan must stay correct; the only acceptable
    cost is rebuilding what the lost records covered.'''
    flow = _steady(eng, root)
    db   = Path(root) / '.flow' / 'cache.db'

    ## make both tasks stale, then have t1 delete the db mid-run.
    flow.by_name['t1'].params = {'a': 2}
    inner = flow.by_name['t1'].action

    def sabotage(inputs, output, params):
        inner(inputs, output, params)
        db.unlink(missing_ok=True)
        Path(f'{db}-wal').unlink(missing_ok=True)
        Path(f'{db}-shm').unlink(missing_ok=True)

    flow.by_name['t1'].action = sabotage
    try:
        eng.run(flow)
    except Exception as exc:                                  # noqa: BLE001
        return Result('a09 cache db deleted mid-run', False,
                      f'run died: {type(exc).__name__}: {exc}')

    ## a fresh engine over the survivors: the records are lost, so
    ## nothing can be verified against them and the only honest answer
    ## is a full rebuild. up to date is a claim with no evidence.
    fresh = _build(eng, root)
    fresh.by_name['t1'].params = {'a': 2}
    got = set(eng.plan_set(fresh))
    r = _cmp('a09 cache db deleted mid-run', got, {'t1', 't2'})
    if not r.passed:
        return r
    expect_b = b'filt' + _digest_of(root, 'raw/seed.rsf', {'a': 2})
    eng.run(fresh)
    left = set(eng.plan_set(fresh))
    if left:
        return Result('a09 cache db deleted mid-run', False,
                      f'still stale after a run: {sorted(left)}')
    if read_binary(Path(root) / 'work' / 'b.rsf') != expect_b:
        return Result('a09 cache db deleted mid-run', False,
                      'final bytes are not the params={a:2} result',
                      critical=True)
    return Result('a09 cache db deleted mid-run', True,
                  f'rebuilt {sorted(got)} after the loss')


def a10_coincidental_text_is_not_a_header(eng, root):
    '''a text input that happens to bind in= is not an rsf header
    unless it also binds the structure a real header cannot lack
    (an axis, the phase 3 gate's ruling as amended 2026-12-02). the
    task here reads only the text file itself, so editing the file
    the text merely mentions must not rebuild anything.'''
    root = Path(root)
    if root.exists():
        shutil.rmtree(root)
    for d in ('bin', 'work'):
        (root / d).mkdir(parents=True)
    note = root / 'note.txt'
    side = root / 'notes.txt'
    note.write_text('config notes: results go in="notes.txt" for now\n')
    side.write_text('first draft\n')
    (root / 'bin' / 'gbcopy').write_bytes(b'fake copy binary v1' + b'\0' * 45)

    def copy_action(inputs, output, params):
        Path(output).write_bytes(Path(inputs[0]).read_bytes())

    flow = eng.new_flow(root / '.flow')
    flow.tool(ToolInfo(name='copy', tool_id='copy@1',
                       binary=str(root / 'bin' / 'gbcopy')))
    flow.add(Task(name='t1', tool='copy', inputs=[str(note)],
                  output=str(root / 'work' / 'out.txt'),
                  params={}, action=copy_action))
    eng.run(flow)

    ## first, editing the note itself must rebuild: the half of the
    ## scenario a mutant that never rebuilds anything cannot pass.
    note.write_text('config notes v2: results go in="notes.txt" still\n')
    got = set(eng.plan_set(flow))
    if got != {'t1'}:
        return Result('a10 coincidental text is not a header', False,
                      f'editing the input planned {sorted(got)}, '
                      f'not [\'t1\']', critical='t1' not in got)
    eng.run(flow)

    ## then, editing the file the text merely mentions must not.
    side.write_text('second draft\n')
    got = eng.plan_set(flow)
    if got:
        return Result('a10 coincidental text is not a header', False,
                      f'spurious rebuild {sorted(got)}: a file the task '
                      f'never reads was folded into a non-header digest')
    return Result('a10 coincidental text is not a header', True)


def a11_header_without_esize_still_folds(eng, root):
    '''a header binding n1 and data_format but no esize is still a
    header: the classifier needs an axis and in=, and neither esize
    nor data_format (a37 holds the header with neither). the binary
    edit behind it must rebuild.'''
    flow = _steady(eng, root)
    hdr  = Path(root) / 'raw' / 'seed.rsf'
    pay  = Path(f'{hdr}@')
    hdr.write_text(f'n1={pay.stat().st_size}\n'
                   f'data_format="native_uchar"\nin="{hdr.name}@"\n')
    eng.run(flow)
    pay.write_bytes(b'\xde\xad' + pay.read_bytes()[2:])
    return _cmp('a11 header without esize still folds',
                eng.plan_set(flow), {'t1', 't2'})


def a12_header_without_data_format_still_folds(eng, root):
    '''the mirror of a11: n1 and esize, no data_format.'''
    flow = _steady(eng, root)
    hdr  = Path(root) / 'raw' / 'seed.rsf'
    pay  = Path(f'{hdr}@')
    hdr.write_text(f'n1={pay.stat().st_size}\nesize=1\n'
                   f'in="{hdr.name}@"\n')
    eng.run(flow)
    pay.write_bytes(b'\xde\xad' + pay.read_bytes()[2:])
    return _cmp('a12 header without data_format still folds',
                eng.plan_set(flow), {'t1', 't2'})


def a37_header_without_esize_or_data_format_still_folds(eng, root):
    '''an axis and in=, and neither esize nor data_format: both
    readers read it, as native_float, so the key must follow its
    binary (outside review 2026-12-01, issue #164, ruled that the
    engine follows the readers).'''
    flow = _steady(eng, root)
    hdr  = Path(root) / 'raw' / 'seed.rsf'
    pay  = Path(f'{hdr}@')
    hdr.write_text(f'n1={pay.stat().st_size // 4}\nin="{hdr.name}@"\n')
    eng.run(flow)
    pay.write_bytes(b'\xde\xad' + pay.read_bytes()[2:])
    return _cmp('a37 header without esize or data_format still folds',
                eng.plan_set(flow), {'t1', 't2'})


def a13_truncated_binary_behind_intact_header(eng, root):
    '''the binary is truncated; the header, which still declares the
    full size, is untouched. the gate rejected size-equality
    classification precisely because it would declassify this header
    and reopen the hole: classification may tighten on structure
    only, never on binary state.'''
    flow = _steady(eng, root)
    pay  = Path(root) / 'raw' / 'seed.rsf@'
    pay.write_bytes(pay.read_bytes()[:16])
    return _cmp('a13 truncated binary behind intact header',
                eng.plan_set(flow), {'t1', 't2'})


def a14_renamed_target_reads_up_to_date(eng, root):
    '''the task key ignores the output path, so renaming a target
    matches the old cached result while the newly named file does
    not exist at all: gb run answers up to date and builds nothing.
    found by the phase 4 orphan-clean test; the recorded result must
    be for this task's output, not merely for this key.'''
    _steady(eng, root)
    root = Path(root)
    flow2 = eng.new_flow(root / '.flow')
    flow2.tool(ToolInfo(name='filt', tool_id='filt@1',
                        binary=str(root / 'bin' / 'gbfilt')))
    flow2.tool(ToolInfo(name='stk', tool_id='stk@1',
                        binary=str(root / 'bin' / 'gbstk')))
    flow2.add(Task(name='t1', tool='filt',
                   inputs=[str(root / 'raw' / 'seed.rsf')],
                   output=str(root / 'work' / 'b.rsf'),
                   params={'a': 1}, action=act('filt')))
    flow2.add(Task(name='t2', tool='stk',
                   inputs=[str(root / 'work' / 'b.rsf')],
                   output=str(root / 'work' / 'c2.rsf'),
                   params={}, action=act('stk')))
    got = set(eng.plan_set(flow2))
    if 't2' not in got:
        return Result('a14 renamed target reads up to date', False,
                      'the renamed target was reported up to date '
                      'while its file does not exist', critical=True)
    eng.run(flow2)
    ok = (root / 'work' / 'c2.rsf').exists()
    return Result('a14 renamed target reads up to date', ok,
                  '' if ok else 'run built nothing at the new name',
                  critical=not ok)


def a34_non_ascii_header_still_folds(eng, root):
    '''a header whose unit carries a non-ascii character, the micro
    sign a tool writes in utf-8 or an older tool in latin-1, is a
    header: the reader decodes it, so the key must follow its binary.
    before the fix the key read any non-ascii byte as an opaque file
    and the binary edit behind it was invisible to plan and run
    (review 2026-10-10, P1).'''
    flow = _steady(eng, root)
    hdr  = Path(root) / 'raw' / 'seed.rsf'
    pay  = Path(f'{hdr}@')
    for enc, mark in (('utf-8', b'\xde\xad'), ('latin-1', b'\xbe\xef')):
        hdr.write_text(f'n1={pay.stat().st_size}\nd1=1\nunit1="\u00b5s"\n'
                       f'esize=1\ndata_format="native_uchar"\n'
                       f'in="{hdr.name}@"\n', encoding=enc)
        eng.run(flow)
        pay.write_bytes(mark + pay.read_bytes()[2:])
        r = _cmp(f'a34 non-ascii header ({enc}) still folds',
                 eng.plan_set(flow), {'t1', 't2'})
        if not r.passed:
            return r
    return Result('a34 non-ascii header still folds', True,
                  'utf-8 and latin-1')


def a35_prose_in_binds_nothing(eng, root):
    '''a history line that opens with prose and carries in= binds
    nothing: the reader takes a key only as the first token of a
    line, and the key must follow the binary the reader follows, not
    the one the prose mentions (review 2026-10-10, P2). the prose
    line sits after the real binding, where a last-binding-wins scan
    of the whole text would take it. editing the decoy must rebuild
    nothing; editing the real binary must rebuild everything.'''
    flow  = _steady(eng, root)
    hdr   = Path(root) / 'raw' / 'seed.rsf'
    pay   = Path(f'{hdr}@')
    decoy = Path(root) / 'raw' / 'decoy.rsf@'
    decoy.write_bytes(bytes(64))
    hdr.write_text(f'n1={pay.stat().st_size}\nesize=1\n'
                   f'data_format="native_uchar"\nin="{hdr.name}@"\n'
                   f'gbwindow 0.1 n1=3 in="{decoy.name}" < {hdr.name}\n')
    eng.run(flow)
    decoy.write_bytes(b'\xde\xad' + decoy.read_bytes()[2:])
    got = eng.plan_set(flow)
    if got:
        return Result('a35 prose in= binds nothing', False,
                      f'spurious rebuild {sorted(got)}: the key followed '
                      f'a binary the reader never opens')
    pay.write_bytes(b'\xde\xad' + pay.read_bytes()[2:])
    return _cmp('a35 prose in= binds nothing', eng.plan_set(flow),
                {'t1', 't2'})


def a15_binary_rebuilt_while_task_runs(eng, root):
    '''`make` while `gb run` is running (review 2026-09-25, 2.1): the
    tool binary is replaced while its task executes. the key the
    engine records must be the one it decided on, before the run;
    a key taken afterwards carries the new binary's hash, the task
    reads as accounted for under a binary that never produced its
    output, and nothing ever reruns it.'''
    _steady(eng, root)
    root = Path(root)
    tool = root / 'bin' / 'gbfilt'
    inner = act('filt')

    def rebuild_then_act(inputs, output, params):
        tool.write_bytes(b'fake filt binary v2' + b'\0' * 45)
        inner(inputs, output, params)

    flow2 = _build(eng, root)
    flow2.by_name['t1'].params = {'a': 2}
    flow2.by_name['t1'].action = rebuild_then_act
    eng.run(flow2)
    flow3 = _build(eng, root)
    flow3.by_name['t1'].params = {'a': 2}
    return _cmp('a15 binary rebuilt while the task runs',
                eng.plan_set(flow3), {'t1', 't2'})


def a16_action_source_edited(eng, root):
    '''an action-backed task has no binary; its code is its
    identity (PLAN sect. 6.3). editing the function that writes the
    output must rebuild it (review 2026-09-25, 2.2). the function
    lives in a file, as a flow's helpers do, and is reloaded the
    way gb reloads a flow.'''
    root = Path(root)
    if root.exists():
        shutil.rmtree(root)
    (root / 'work').mkdir(parents=True)
    (root / 'raw').mkdir()
    write_pair(root / 'raw' / 'seed.rsf', bytes(range(64)))
    mod = root / 'helpers.py'

    def load(version):
        mod.write_text(
            'from pathlib import Path\n'
            'def action(inputs, output, params):\n'
            f'    Path(output).write_bytes(b"algorithm v{version}")\n')
        spec = importlib.util.spec_from_file_location(
            f'a16_helpers_{version}', mod)
        m = importlib.util.module_from_spec(spec)
        src = spec.loader.get_source(spec.name)
        exec(compile(src, str(mod), 'exec'), m.__dict__)
        return m.action

    def build(version):
        flow = eng.new_flow(root / '.flow')
        flow.add(Task(name='t1', tool='py',
                      inputs=[str(root / 'raw' / 'seed.rsf')],
                      output=str(root / 'work' / 'out.txt'),
                      params={}, action=load(version)))
        return flow

    eng.run(build(1))
    flow = build(2)
    got  = set(eng.plan_set(flow))
    r = _cmp('a16 action source edited', got, {'t1'})
    if not r.passed:
        return r
    eng.run(flow)
    ok = (root / 'work' / 'out.txt').read_bytes() == b'algorithm v2'
    return Result('a16 action source edited', ok,
                  '' if ok else 'the output is still algorithm v1',
                  critical=not ok)


def a17_trusted_input_replaced_under_verify_hash(eng, root):
    '''f.fetch trusts by default: an edited raw file is invisible to
    the stat tier, by contract. --verify=hash is the escape hatch
    PLAN sect. 6.4 names, and it must beat trust (review 2026-09-25,
    2.3): a raw file a colleague replaced is seen by exactly that
    verb.'''
    root = Path(root)
    _steady(eng, root)
    seed = root / 'raw' / 'seed.rsf'

    def trusting():
        f = _build(eng, root)
        f.fetch(str(seed))
        return f

    eng.run(trusting())
    write_pair(seed, bytes(range(63, -1, -1)))
    stat_set = set(eng.plan_set(trusting()))
    hash_set = set(eng.plan_set(trusting(), verify='hash'))
    r1 = _cmp('a17 trusted input replaced (stat tier, by contract)',
              stat_set, set(), critical_if_missing=False)
    r2 = _cmp('a17 trusted input replaced (verify=hash)',
              hash_set, {'t1', 't2'})
    if not r2.passed:
        return r2
    if not r1.passed:
        return r1
    return Result('a17 trusted input replaced, seen by verify=hash', True)


GB_HDR_MAX = 1 << 20    # src/libgb/hdr.h, the library's own cap, on
                        # purpose not the engine's copy of it


def a18_big_header_binary_swapped(eng, root):
    '''a header longer than the engine's old 64 KB cap was treated
    as self-contained and its binary never hashed (review
    2026-09-25, 2.4): the a01 hole reopened by size. a header the
    library reads (GB_HDR_MAX, 1 MB) is a header the key follows, so
    this one is one line short of the cap (review 2026-09-26, 1.10:
    a 96 KB header passed against a cap of 128 KB).'''
    root = Path(root)
    _steady(eng, root)
    seed = root / 'raw' / 'seed.rsf'
    tail = 'n1=64\nesize=1\ndata_format="native_uchar"\nin="seed.rsf@"\n'
    line = f'hist="{"x" * 70}"\n'
    n    = (GB_HDR_MAX - len(tail)) // len(line) - 1
    seed.write_text(line * n + tail)
    size = seed.stat().st_size
    assert GB_HDR_MAX - 2 * len(line) < size <= GB_HDR_MAX - len(line)
    eng.run(_build(eng, root))
    (root / 'raw' / 'seed.rsf@').write_bytes(bytes(range(63, -1, -1)))
    return _cmp('a18 binary swapped behind a header one line under '
                'GB_HDR_MAX', eng.plan_set(_build(eng, root)), {'t1', 't2'})


def a15b_binary_built_while_task_runs(eng, root):
    '''`make` finishing while `gb run` runs (review 2026-09-26,
    1.10): the tool binary is not there when the task is decided, so
    its identity is nothing, and a separate process writes it while
    the action runs. the key recorded must be the one decided on. a
    key recomputed after the run would carry the new binary's hash
    and read the task as accounted for under a tool that never
    produced its output; a15 cannot see that, because its binary is
    memoized before the run and a recompute behind the memo reads
    the old hash. here the memo never held the binary.'''
    _steady(eng, root)
    root = Path(root)
    tool = root / 'bin' / 'gbfilt'
    tool.unlink()
    inner = act('filt')
    prog  = ('import sys\n'
             'open(sys.argv[1], "wb").write(b"fake filt binary v2" '
             '+ b"\\0" * 45)\n')

    def build_then_act(inputs, output, params):
        subprocess.run([sys.executable, '-c', prog, str(tool)], check=True)
        inner(inputs, output, params)

    flow2 = _build(eng, root)
    flow2.by_name['t1'].params = {'a': 2}
    flow2.by_name['t1'].action = build_then_act
    eng.run(flow2)
    flow3 = _build(eng, root)
    flow3.by_name['t1'].params = {'a': 2}
    return _cmp('a15b binary built by another process while the task runs',
                eng.plan_set(flow3), {'t1', 't2'})


def a16b_helper_source_edited(eng, root):
    '''a16 edits the action's own body; this edits a helper the
    action reaches by name and leaves the action's text alone
    (review 2026-09-26, 1.10). the reaching half of the identity is
    what rebuilds the output.'''
    root = _fresh_root(root)
    tpl  = ("from pathlib import Path\n"
            "def helper():\n"
            "    return b'algorithm v%d'\n"
            "def action(inputs, output, params):\n"
            "    Path(output).write_bytes(helper())\n")
    return _edit_case('a16b helper source edited', eng, root,
                      {'flow.py': _flow(root, 'from helpers import action',
                                        '{}', 'action'),
                       'helpers.py': tpl % 1},
                      [('the helper edited', {'helpers.py': tpl % 2},
                        'algorithm v2')],
                      lambda r: (Path(r) / 'work' / 'out.txt').read_text())


def a16c_helper_outside_the_tree(eng, root):
    '''a helper in a sibling directory, outside the flow file's own
    tree, the way two flows share code (review 2026-09-26, E8): the
    identity walk follows any file that is not the environment, so
    editing the shared helper rebuilds the output. the helper's
    directory joins the trees _load imports afresh, as a new gb
    process would.'''
    root = _fresh_root(root)
    flow = root / 'flow'
    _ROOTS.add(str((root / 'lib').resolve()))
    steps = ("import sys\n"
             "from pathlib import Path\n"
             "LIB = str(Path(__file__).resolve().parent.parent / 'lib')\n"
             "if LIB not in sys.path:\n"
             "    sys.path.insert(0, LIB)\n"
             "from sibhelp import helper\n"
             "def action(inputs, output, params):\n"
             "    Path(output).write_bytes(helper())\n")
    tpl  = "def helper():\n    return b'shared v%d'\n"
    return _edit_case('a16c helper outside the flow\'s tree edited', eng,
                      flow,
                      {'flow.py': _flow(flow, 'from steps import action',
                                        '{}', 'action'),
                       'steps.py': steps,
                       '../lib/sibhelp.py': tpl % 1},
                      [('the shared helper edited',
                        {'../lib/sibhelp.py': tpl % 2}, 'shared v2')],
                      lambda r: (Path(r) / 'work' / 'out.txt').read_text())


## ---- an action's code and its text (issues #333, #338) ------------------
## a41 to a44 drive a flow through the API from one python session, as
## a notebook or a sweep does, and then ask what gb would say: the same
## flow loaded through cli.load_flow, which compiles the file's text.

ACT_TPL = ("from pathlib import Path\n\n\n"
           "def action(inputs, output, params):\n"
           "    Path(output).write_text('algorithm v%d')\n")


def _api_flow(root, action):
    '''the one-task flow of FLOW_TPL built through the API, over the
    record gb reads: the workdir, environment and allowlist of
    cli.load_flow, so the session and gb take one key for one code.'''
    root = Path(root)
    flow = Flow(workdir=root / '.flow', env=dict(os.environ), allowlist=[])
    flow.add(Task(name='t1', tool='py', inputs=[],
                  output=str(root / 'work' / 'out.txt'), params={},
                  action=action))
    return flow


@contextlib.contextmanager
def _plain_session(root):
    '''a python session that imports its modules as python does: from
    root, through the bytecode cache, with the finders cli.load_flow
    left on sys.meta_path for earlier cases set aside (they compile a
    flow's modules from their text and write no .pyc).'''
    finders = [f for f in sys.meta_path
               if type(f).__name__ == '_FlowTreeFinder']
    saved_b = sys.dont_write_bytecode
    for f in finders:
        sys.meta_path.remove(f)
    sys.dont_write_bytecode = False
    sys.path.insert(0, str(root))
    importlib.invalidate_caches()
    try:
        yield
    finally:
        sys.path.remove(str(root))
        sys.dont_write_bytecode = saved_b
        sys.meta_path[:0] = finders
        importlib.invalidate_caches()


def a41_action_file_rewritten_in_its_second(eng, root):
    '''a16 on a filesystem that keeps whole seconds (issue #333; a16
    itself, with the suite's temp root on HFS+). in one python process
    an action's file is rewritten in place at its own size in the
    second of its last write and the action loaded again. python's
    linecache tells a file by its size and time, so a walk that read
    the action's source through it kept the replaced text, and the
    plan called the replaced code's output up to date. simulated on
    any filesystem by giving both writes the whole second the clock
    is in: t1 must rebuild, the run leave what the loaded action
    writes, and that run be recorded, since its code is its text.'''
    name = 'a41 action file rewritten at its size in the second of its time'
    root = _fresh_root(root)
    mod  = root / 'act.py'
    sec  = _whole_second()

    def load(version):
        mod.write_text(ACT_TPL % version)
        os.utime(mod, ns=(sec, sec))
        return runpy.run_path(str(mod))['action']

    eng.run(_api_flow(root, load(1)))
    flow = _api_flow(root, load(2))
    r = _cmp(name, eng.plan_set(flow), {'t1'})
    if not r.passed:
        return r
    eng.run(flow)
    have = (root / 'work' / 'out.txt').read_text()
    if have != 'algorithm v2':
        return Result(name, False, f'the output is {have!r}', critical=True)
    left = set(eng.plan_set(flow))
    return Result(name, not left, '' if not left else
                  f'the run of the rewritten action left no record: '
                  f'{sorted(left)} rebuilds again')


def _old_code_case(name, eng, root, modname, reload, step=5 * 10**8):
    '''a session whose action runs the code of v1 while its file holds
    v2, then gb. the session imports the module at v1 and runs its
    flow; the file is rewritten at its own size within the same
    second; with `reload` the session calls importlib.reload, which
    takes the .pyc for current (it records its source's size and
    whole-second time) and keeps v1's code, and without it the
    session keeps the function it has. the session plans and runs a
    flow of that action. the flow loaded as gb loads it, v2's code,
    must then rebuild t1 and leave v2's output: nothing the old code
    wrote may be on record under the new text's key, in the cache or
    in a sidecar beside the output. the rewrite is
    given a time `step` ns after the first write's whole second: half
    a second, as a filesystem with finer times gives it, or none, as
    one that keeps whole seconds does.'''
    root = _fresh_root(root)
    mod  = root / f'{modname}.py'
    out  = root / 'work' / 'out.txt'
    sec  = _whole_second()
    _write(root, {'flow.py': _flow(root, f'from {modname} import action',
                                   '{}', 'action')})
    with _plain_session(root):
        mod.write_text(ACT_TPL % 1)
        os.utime(mod, ns=(sec, sec))
        m = importlib.import_module(modname)
        eng.run(_api_flow(root, m.action))
        ## the same whole second, so the .pyc still passes; half a
        ## second on is another time to linecache, which then reads
        ## the new text itself
        mod.write_text(ACT_TPL % 2)
        os.utime(mod, ns=(sec + step, sec + step))
        if reload:
            m = importlib.reload(m)
        m.action([], str(root / 'probe.txt'), {})
        if (root / 'probe.txt').read_text() != 'algorithm v1':
            return Result(name, False, '[control] the session runs the new '
                                       'code: no bytecode cache was read')
        flow = _api_flow(root, m.action)
        r = _cmp(f'{name}: the session', eng.plan_set(flow), {'t1'})
        if not r.passed:
            return r
        eng.run(flow)
        again = set(eng.plan_set(flow))
        side  = Path(f'{out}.prov.json').exists()
    later = _load(root)
    if _key_of(flow) != _key_of(later):
        return Result(name, False, '[control] the session and the loader '
                                   'take two keys for one text')
    r = _cmp(f'{name}: gb after the session', eng.plan_set(later), {'t1'})
    if not r.passed:
        return r
    eng.run(later)
    have = out.read_text()
    if have != 'algorithm v2':
        return Result(name, False, f'the output is {have!r}', critical=True)
    if again != {'t1'}:
        return Result(name, False, 'the session called the output of its '
                                   'old code up to date', critical=True)
    if side:
        return Result(name, False, 'the session left a sidecar beside the '
                                   'output of its old code')
    left = set(eng.plan_set(_load(root)))
    return Result(name, not left, '' if not left else
                  f'the run of the loaded flow left no record: '
                  f'{sorted(left)} rebuilds again')


def a42_action_reloaded_from_a_stale_bytecode_cache(eng, root):
    '''a module rewritten at its own size within one second and loaded
    again with importlib.reload runs its old code from python's
    bytecode cache, on any filesystem, while the identity walk reads
    the new text (issue #338): the old code's output was recorded
    under the new text's key, and gb plan and gb run called it up to
    date. the engine now holds the text against the code object that
    runs, runs such a task and records nothing for it.'''
    return _old_code_case('a42 action reloaded from a stale bytecode cache',
                          eng, root, 'a42_act', True)


def a42b_stale_bytecode_cache_and_whole_seconds(eng, root):
    '''a42 where file times are whole seconds, the two issues at once
    (#333 and #338): python keeps the old code and its linecache the
    old text, so a session that keyed the cached text was consistent,
    and a walk that reads the file's text without holding it against
    the code that runs would make a42's wrong record here too.'''
    return _old_code_case('a42b a stale bytecode cache where times are '
                          'whole seconds', eng, root, 'a42b_act', True,
                          step=0)


def a43_action_file_edited_after_it_was_loaded(eng, root):
    '''the plainer way to the same record (issue #338): the file is
    edited and the session keeps the function it loaded. the walk
    reads the new text, the old code runs.'''
    return _old_code_case('a43 action file edited after it was loaded',
                          eng, root, 'a43_act', False)


## a45 and a46 (issue #424): a statement python ran once as the module
## loaded, a class attribute or a module-level value read through
## getattr, edited in a session that keeps what it loaded. {v} is the
## version.
VALUE_SHAPES = {
    'a45': ('a45_act.py', {
        'a45_act.py': ("from pathlib import Path\n\n\n"
                       "class Writer:\n"
                       "    TAG = 'algorithm v{v}'\n\n"
                       "    def __call__(self, inputs, output, params):\n"
                       "        Path(output).write_text(self.TAG)\n\n\n"
                       "action = Writer()\n")}),
    'a46': ('a46_consts.py', {
        'a46_act.py': ("from pathlib import Path\n"
                       "import a46_consts\n\n\n"
                       "def action(inputs, output, params):\n"
                       "    Path(output).write_text("
                       "getattr(a46_consts, 'T' + 'AG'))\n"),
        'a46_consts.py': "TAG = 'algorithm v{v}'\n"}),
}


def _old_value_case(name, eng, root, tag):
    '''a session whose action reads the value of v1 while its file
    holds v2, then gb (issue #424). the session imports the flow's
    code at v1 and runs its flow; the key it takes then must be the
    one another process takes for the same text. the edited file is
    rewritten at v2 and not loaded again, and the session plans and
    runs a flow of the action it holds: the walk reads v2's text, the
    old value runs. the session's key must then be its own, text and
    value both, since the record it makes is of v1's value; the flow
    loaded as gb loads it must rebuild t1, leave v2's output, and be
    recorded by that run.'''
    edited, files = VALUE_SHAPES[tag]
    root = _fresh_root(root)
    out  = root / 'work' / 'out.txt'
    _write(root, {'flow.py': _flow(root, f'from {tag}_act import action',
                                   '{}', 'action')})
    _write(root, {k: v.replace('{v}', '1') for k, v in files.items()})
    with _plain_session(root):
        for k in files:
            sys.modules.pop(k[:-3], None)
        m = importlib.import_module(f'{tag}_act')
        eng.run(_api_flow(root, m.action))
        mine   = _key_of(_api_flow(root, m.action))
        theirs = _key_elsewhere(root, 1)
        if mine != theirs:
            return Result(name, False, f'[control] the session and another '
                                       f'process take two keys for one text '
                                       f'and value: {mine} and {theirs}')
        _write(root, {edited: files[edited].replace('{v}', '2')})
        m.action([], str(root / 'probe.txt'), {})
        if (root / 'probe.txt').read_text() != 'algorithm v1':
            return Result(name, False, '[control] the session reads the new '
                                       'value: the file was loaded again')
        flow = _api_flow(root, m.action)
        r = _cmp(f'{name}: the session', eng.plan_set(flow), {'t1'})
        if not r.passed:
            return r
        eng.run(flow)
        for k in files:
            sys.modules.pop(k[:-3], None)
    later = _load(root)
    if _key_of(flow) == _key_of(later):
        return Result(name, False, 'the session keyed the old value\'s '
                                   'output by the new text alone, the key gb '
                                   'takes', critical=True)
    r = _cmp(f'{name}: gb after the session', eng.plan_set(later), {'t1'})
    if not r.passed:
        return r
    eng.run(later)
    have = out.read_text()
    if have != 'algorithm v2':
        return Result(name, False, f'the output is {have!r}', critical=True)
    left = set(eng.plan_set(_load(root)))
    return Result(name, not left, '' if not left else
                  f'the run of the loaded flow left no record: '
                  f'{sorted(left)} rebuilds again')


def a45_class_attribute_edited_after_it_was_loaded(eng, root):
    '''a43 for a statement of a class body outside its methods (issue
    #424): a class attribute the action reads, edited in a session
    that keeps the instance it loaded. python ran the class body once
    and kept no code to hold against the text, so the engine keys the
    attribute's value beside the text.'''
    return _old_value_case('a45 class attribute edited after it was loaded',
                           eng, root, 'a45')


def a46_whole_module_value_edited_after_it_was_loaded(eng, root):
    '''a43 for a module-level value of a module the walk takes whole
    (issue #424): the action reads it through getattr, by a name the
    code does not spell, and the session keeps the module it loaded.
    the engine keys the module's values beside its text.'''
    return _old_value_case('a46 module-level value read through getattr, '
                           'edited after it was loaded', eng, root, 'a46')


LOCKED = ("import threading\n"
          "from pathlib import Path\n\n\n"
          "class Writer:\n"
          "    TAG  = 'algorithm v1'\n"
          "    lock = threading.Lock()\n\n"
          "    def __call__(self, inputs, output, params):\n"
          "        with self.lock:\n"
          "            Path(output).write_text(self.TAG)\n\n\n"
          "action = Writer()\n")


def a47_class_value_the_key_cannot_fold(eng, root):
    '''the conservative side of a45 (issue #424): a class attribute
    the key cannot fold (a lock, whose identity is its address) is
    not refused, since the code never names it, and nothing could
    tell a session's old lock from the text's: the task runs at every
    plan, the plan names the value, and no record or sidecar is kept,
    as for code that is not its text (issue #338).'''
    name = 'a47 a class value the key cannot fold'
    root = _fresh_root(root)
    out  = root / 'work' / 'out.txt'
    _write(root, {'flow.py': _flow(root, 'from a47_act import action', '{}',
                                   'action'),
                  'a47_act.py': LOCKED})
    flow = _load(root)
    r = _cmp(f'{name}: the first plan', eng.plan_set(flow), {'t1'})
    if not r.passed:
        return r
    eng.run(flow)
    if out.read_text() != 'algorithm v1':
        return Result(name, False, f'the output is {out.read_text()!r}')
    flow = _load(root)
    r = _cmp(f'{name}: the second plan', eng.plan_set(flow), {'t1'})
    if not r.passed:
        return r
    why = flow.why('t1')
    if 'a47_act.py (Writer.lock, a _thread.lock)' not in why:
        return Result(name, False, f'the plan does not name the value: '
                                   f'{why.splitlines()[1:2]}')
    if Path(f'{out}.prov.json').exists():
        return Result(name, False, 'a sidecar was left beside the output')
    return Result(name, True)


KINDS = """import abc
import collections
import dataclasses
import enum
import functools
import logging
import typing
from pathlib import Path

TAG = 'kinds'
T   = typing.TypeVar('T')


class Base(abc.ABC):
    @abc.abstractmethod
    def __call__(self, inputs, output, params): ...


class Color(enum.Enum):
    RED  = 1
    BLUE = 2


class Bits(enum.IntFlag):
    A = 1
    B = 2


@dataclasses.dataclass
class Cfg:
    n:  int  = 3
    xs: list = dataclasses.field(default_factory=list)


@dataclasses.dataclass(frozen=True, slots=True)
class Frozen:
    n: int = 4


class Pair(typing.NamedTuple):
    a: int
    b: float = 2.0


class Proto(typing.Protocol):
    def f(self) -> int: ...


class Box(typing.Generic[T]):
    x: int = 1


class Writer(Base):
    __slots__ = ()
    HOME  = Path(__file__).parent / 'data'
    LOG   = logging.getLogger('a48')
    TABLE = collections.OrderedDict(a=1)
    ON    = Bits.A | Bits.B

    @property
    def p(self):
        return Color.RED.name

    @functools.cached_property
    def q(self):
        return 0

    def __call__(self, inputs, output, params):
        Path(output).write_text(' '.join(str(x) for x in (
            getattr(globals()['typing'], 'Any'), self.p, Cfg().n, Frozen().n,
            Pair(1).b, Box.x, self.ON, self.TABLE['a'], TAG)))


action = Writer()
"""


def a48_class_kinds_keyed_alike_everywhere(eng, root):
    '''the other side of a45 and a46 (issue #424): the values python
    and the standard library leave in a class's namespace and a
    module's (abc's registry, an enum's tables, a dataclass's fields,
    a NamedTuple's, a protocol's, a property, a slot, a path beside
    the module) are folded, or left out, the same in every process:
    the task is recorded by its run and a second plan rebuilds
    nothing.'''
    name = 'a48 class kinds keyed alike everywhere'
    root = _fresh_root(root)
    _write(root, {'flow.py': _flow(root, 'from a48_act import action',
                                   '{}', 'action'),
                  'a48_kinds.py': KINDS,
                  'a48_act.py': ("import a48_kinds\n\n\n"
                                 "def action(inputs, output, params):\n"
                                 "    getattr(a48_kinds, 'act' + 'ion')"
                                 "(inputs, output, params)\n")})
    flow = _load(root)
    r = _cmp(f'{name}: the first plan', eng.plan_set(flow), {'t1'})
    if not r.passed:
        return r
    eng.run(flow)
    left = set(eng.plan_set(_load(root)))
    if left:
        why = _load(root).why('t1').splitlines()[1:2]
        return Result(name, False, f'spurious {sorted(left)}: {why}')
    return _stable_across_processes(name, root)


SHAPES = """import functools
from pathlib import Path

SCALE = 2


def deco(fn):
    @functools.wraps(fn)
    def inner(inputs, output, params):
        return fn(inputs, output, params)
    return inner


def helper(x: int) -> list:
    return [v * SCALE for v in range(x) if v in {1, 2, 'a'}]


@deco
def wrapped(inputs, output, params):
    Path(output).write_text(str(helper(4)))


class Writer:
    def __init__(self, tag):
        self.tag = tag

    def __call__(self, inputs, output, params):
        Path(output).write_text(self.tag)

    def method(self, inputs, output, params):
        Path(output).write_text(self.tag * 2)


def scaled(inputs, output, params, by=1):
    Path(output).write_text(str(SCALE * by))


short = lambda i, o, p: Path(o).write_text('s'); other = lambda: 0
"""


def a44_code_that_is_its_text_is_recorded(eng, root):
    '''the other side of a42 and a43: the engine doubts only code
    that is not the text of its file. a decorated function, a
    partial and a lambda that shares its line with another, loaded
    four ways (an import that writes the bytecode cache, one that
    reads it, runpy, and exec of a text compiled with a __future__
    feature of its caller's), with a callable instance and a bound
    method where the class has a module to be found in (the
    imports), and run until python has specialized their bytecode:
    each is recorded by its run, and a second plan rebuilds none.'''
    name = 'a44 code that is its text is recorded'
    root = _fresh_root(root)
    _write(root, {'a44_steps.py': SHAPES})
    path = str(root / 'a44_steps.py')

    def by_import():
        with _plain_session(root):
            sys.modules.pop('a44_steps', None)
            return vars(importlib.import_module('a44_steps'))

    def by_exec():
        ns = {'__name__': 'a44_exec', '__file__': path}
        exec(compile(SHAPES, path, 'exec',
                     __future__.annotations.compiler_flag), ns)
        return ns

    def build(ns, tag):
        flow = Flow(workdir=root / '.flow', env=dict(os.environ),
                    allowlist=[])
        acts = {'wrapped': ns['wrapped'], 'short': ns['short'],
                'partial': functools.partial(ns['scaled'], by=3)}
        if ns['__name__'] == 'a44_steps':
            acts.update(instance=ns['Writer']('w'),
                        method=ns['Writer']('m').method)
        for k, act in acts.items():
            flow.add(Task(name=f'{tag}_{k}', tool='py', inputs=[],
                          output=str(root / 'work' / f'{tag}_{k}.txt'),
                          params={}, action=act))
        return flow

    for tag, load in (('import', by_import), ('pyc', by_import),
                      ('runpy', lambda: runpy.run_path(path)),
                      ('exec', by_exec)):
        ns   = load()
        flow = build(ns, tag)
        want = {t.name for t in flow.tasks}
        r = _cmp(f'{name}: {tag}, the first plan', eng.plan_set(flow), want)
        if not r.passed:
            return r
        eng.run(flow)
        for _ in range(3000):
            ns['helper'](4)
            ns['wrapped']([], str(root / 'work' / 'hot.txt'), {})
        left = set(eng.plan_set(build(ns, tag)))
        if left:
            why = build(ns, tag).why(sorted(left)[0]).splitlines()[1].strip()
            return Result(f'{name}: {tag}', False,
                          f'spurious {sorted(left)}: {why}')
    return Result(name, True)


## ---- the identity walk (review 2026-09-26, 1.1 and 1.2) ----------------
## each of a19 to a28 is a two-version flow built the way a16 builds
## one: the helpers are written to disk, loaded through cli.load_flow
## (the loader gb uses), run, edited, and planned again. the edit
## changes what the action writes without touching the action's own
## text, which is the blind spot each scenario exists to hold.

FLOW_TPL = (
    "from pathlib import Path\n"
    "from gabbro.flow import Task\n"
    "%(pre)s\n"
    "def build(f):\n"
    "    f.add(Task(name='t1', tool='py', inputs=[], output=%(out)r,"
    " params=%(params)s, action=%(action)s))\n")


def _flow(root, pre, params, action):
    '''a one-task flow file over the helpers at root, its output
    absolute: the suite runs the flow from its own cwd, gb from the
    flow's.'''
    return FLOW_TPL % dict(pre=pre, params=params, action=action,
                           out=str(Path(root) / 'work' / 'out.txt'))


def _write(root, files):
    for name, text in files.items():
        q = Path(root) / name
        q.parent.mkdir(parents=True, exist_ok=True)
        q.write_text(text)


_ROOTS = set()      # every flow directory _load has imported from


def _load(root):
    '''the flow at root/flow.py, as gb loads it: from its own
    directory, with every module of any case's tree imported afresh
    (a gb process starts with none of them) and no bytecode written.'''
    root = str(Path(root).resolve())
    _ROOTS.add(root)
    for name, mod in list(sys.modules.items()):
        f = getattr(mod, '__file__', None)
        if f and any(str(Path(f).resolve()).startswith(r + os.sep)
                     for r in _ROOTS):
            del sys.modules[name]
    saved_b = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    sys.path.insert(0, root)
    cwd = os.getcwd()
    os.chdir(root)
    try:
        return load_flow(Path(root) / 'flow.py', Path(root) / '.flow')
    finally:
        os.chdir(cwd)
        sys.path.remove(root)
        sys.dont_write_bytecode = saved_b


def _key_of(flow):
    flow.cache.forget()
    t = flow.tasks[0]
    return flow._key(flow._parts(t, 'stat'))


KEY_PROBE = (
    "import os, sys\n"
    "os.chdir(sys.argv[1]); sys.path.insert(0, os.getcwd())\n"
    "from gabbro.flow.cli import load_flow\n"
    "flow = load_flow('flow.py', '.flow')\n"
    "t = flow.tasks[0]\n"
    "print(flow._key(flow._parts(t, 'stat')))\n")


def _key_elsewhere(root, seed):
    '''the task's key as another process computes it, under a given
    hash seed: what a second gb run would see.'''
    env = dict(os.environ, PYTHONHASHSEED=str(seed),
               PYTHONPATH=str(HERE.parent.parent / 'python'))
    p = subprocess.run([sys.executable, '-B', '-c', KEY_PROBE, str(root)],
                       capture_output=True, text=True, env=env)
    if p.returncode != 0:
        return f'ERROR: {p.stderr.strip().splitlines()[-1]}'
    return p.stdout.strip()


def _fresh_root(root):
    root = Path(root)
    if root.exists():
        shutil.rmtree(root)
    (root / 'work').mkdir(parents=True)
    return root


def _edit_case(name, eng, root, files, edits, out_of):
    '''run the flow at version 1, then for each edit (files to
    rewrite, the output the action now writes) plan, which must
    rebuild t1, run, and read the output back. returns the Result
    of the first failure, or a pass.'''
    _write(root, files)
    eng.run(_load(root))
    for label, change, want in edits:
        _write(root, change)
        flow = _load(root)
        got  = set(eng.plan_set(flow))
        r = _cmp(f'{name}: {label}', got, {'t1'})
        if not r.passed:
            return r
        eng.run(flow)
        have = out_of(root)
        if have != want:
            return Result(f'{name}: {label}', False,
                          f'the output is {have!r}, not {want!r}',
                          critical=True)
    return Result(name, True)


def _stable_across_processes(name, root, seeds=(1, 2)):
    '''the key must not depend on the process: no address, no hash
    seed. a key that moves per process rebuilds forever.'''
    ks = [_key_elsewhere(root, s) for s in seeds]
    if len(set(ks)) != 1 or ks[0].startswith('ERROR'):
        return Result(name, False, f'keys differ per process: {ks}')
    return Result(name, True)


def _out(root):
    return (Path(root) / 'work' / 'out.txt').read_text()


def a19_dispatch_table_of_functions(eng, root):
    '''a dict or list of functions at module level, the way a flow
    picks a helper by name. the repr of a function carries its
    address, so a container folded by repr keys differently in every
    process (perpetual rebuild), and editing a member must move the
    key.'''
    root  = _fresh_root(root)
    steps = ("from pathlib import Path\n"
             "def fa(x):\n"
             "    return x * %d\n"
             "def fb(x):\n"
             "    return x + 1\n"
             "HELPERS = {'a': fa, 'b': fb}\n"
             "ORDER = [fa, fb]\n"
             "def act(inputs, output, params):\n"
             "    Path(output).write_text(str(HELPERS['a'](2)) + ':' +"
             " str(ORDER[0](3)))\n")
    flow  = _flow(root, 'from steps import act', '{}', 'act')
    r = _edit_case('a19 dispatch table of functions', eng, root,
                   {'flow.py': flow, 'steps.py': steps % 1},
                   [('a member edited', {'steps.py': steps % 2}, '4:6')],
                   _out)
    if not r.passed:
        return r
    return _stable_across_processes('a19 dispatch table of functions', root)


def a20_set_constants(eng, root):
    '''a frozenset constant, a set inside a tuple, and a set-valued
    parameter: iteration order follows the hash seed, so a set folded
    by repr keys differently per process. sorted, it is stable, and
    an edit to the members moves the key.'''
    root  = _fresh_root(root)
    steps = ("from pathlib import Path\n"
             "KEEP = frozenset({'a', 'b', 'c', %s})\n"
             "PAIR = ('x', {'p', 'q', 'r', 's'})\n"
             "def act(inputs, output, params):\n"
             "    Path(output).write_text(str(sorted(KEEP)) + "
             "str(sorted(PAIR[1])) + str(sorted(params['keep'])))\n")
    flow  = _flow(root, 'from steps import act',
                  "{'keep': {'m', 'n', 'o', 'p'}}", 'act')
    want  = "['a', 'b', 'c', '%s']['p', 'q', 'r', 's']['m', 'n', 'o', 'p']"
    r = _edit_case('a20 set constants and a set-valued param', eng, root,
                   {'flow.py': flow, 'steps.py': steps % "'d'"},
                   [('a member edited', {'steps.py': steps % "'e'"},
                     want % 'e')], _out)
    if not r.passed:
        return r
    return _stable_across_processes(
        'a20 set constants and a set-valued param', root)


def a21_callable_instance(eng, root):
    '''the action is a callable class instance: an attribute set in
    __init__ from the constructor argument, and a module-level helper
    __call__ reaches, are what it computes with. the instance's state
    and its class are the key; the class source alone is not.'''
    root = _fresh_root(root)
    cls  = ("from pathlib import Path\n"
            "def helper(x):\n"
            "    return x * %(mult)d\n"
            "class Scale:\n"
            "    def __init__(self, k):\n"
            "        self.k = k\n"
            "    def __call__(self, inputs, output, params):\n"
            "        Path(output).write_text(str(helper(self.k)))\n"
            "act = Scale(%(k)d)\n")
    flow = _flow(root, 'from steps import act', '{}', 'act')
    return _edit_case(
        'a21 callable instance', eng, root,
        {'flow.py': flow, 'steps.py': cls % dict(mult=1, k=3)},
        [('__init__ argument 3 -> 4', {'steps.py': cls % dict(mult=1, k=4)},
          '4'),
         ('helper __call__ reaches edited',
          {'steps.py': cls % dict(mult=2, k=4)}, '8')], _out)


def a22_bound_method(eng, root):
    '''the action is a bound method reading self: the instance's
    attribute, and a method it calls through self, both move the
    output and must both move the key. a bound method keeps its
    instance.'''
    root = _fresh_root(root)
    cls  = ("from pathlib import Path\n"
            "class Proc:\n"
            "    def __init__(self, k):\n"
            "        self.k = k\n"
            "    def inner(self):\n"
            "        return self.k * %(mult)d\n"
            "    def run(self, inputs, output, params):\n"
            "        Path(output).write_text(str(self.inner()))\n"
            "act = Proc(%(k)d).run\n")
    flow = _flow(root, 'from steps import act', '{}', 'act')
    return _edit_case(
        'a22 bound method', eng, root,
        {'flow.py': flow, 'steps.py': cls % dict(mult=1, k=3)},
        [('self.k 3 -> 4', {'steps.py': cls % dict(mult=1, k=4)}, '4'),
         ('self.inner() edited', {'steps.py': cls % dict(mult=2, k=4)},
          '8')], _out)


def a23_module_attribute_constant(eng, root):
    '''a constant reached through a module attribute (steps.SCALE)
    is folded like a bare global SCALE: an edit to it moves the key.'''
    root = _fresh_root(root)
    act  = ("from pathlib import Path\n"
            "import steps\n"
            "def act(inputs, output, params):\n"
            "    Path(output).write_text(str(steps.SCALE))\n")
    flow = _flow(root, 'from act_mod import act', '{}', 'act')
    return _edit_case(
        'a23 module attribute constant', eng, root,
        {'flow.py': flow, 'act_mod.py': act, 'steps.py': 'SCALE = 3\n'},
        [('steps.SCALE 3 -> 4', {'steps.py': 'SCALE = 4\n'}, '4')], _out)


def a24_nonplain_constants(eng, root):
    '''a numpy array of weights (the commonest constant a flow
    reads), a dataclass instance, and a set constant, each edited.
    numpy is optional here: without it the array case is a list, and
    the scenario says so.'''
    root = _fresh_root(root)
    try:
        import numpy                                          # noqa: F401
        arr, note = 'np.array(%s)', ''
        pre = 'import numpy as np\n'
    except ImportError:
        arr, note = 'list(%s)', 'numpy absent: the array case is a list'
        pre = ''
    steps = (pre +
             "from dataclasses import dataclass\n"
             "from pathlib import Path\n"
             "TAPS = " + arr + "\n"
             "@dataclass\n"
             "class Cfg:\n"
             "    k: int\n"
             "CFG = Cfg(%s)\n"
             "KEEP = {%s}\n"
             "def act(inputs, output, params):\n"
             "    Path(output).write_text(str(float(sum(TAPS))) + ':' + "
             "str(CFG.k) + ':' + str(sorted(KEEP)))\n")
    flow = _flow(root, 'from steps import act', '{}', 'act')
    v1 = steps % ('[1.0, 2.0, 3.0]', '3', "'a', 'b'")
    v2 = steps % ('[1.0, 2.0, 4.0]', '3', "'a', 'b'")
    v3 = steps % ('[1.0, 2.0, 4.0]', '4', "'a', 'b'")
    v4 = steps % ('[1.0, 2.0, 4.0]', '4', "'a', 'c'")
    r = _edit_case(
        'a24 ndarray, dataclass, and set constants', eng, root,
        {'flow.py': flow, 'steps.py': v1},
        [('array edited', {'steps.py': v2}, "7.0:3:['a', 'b']"),
         ('dataclass edited', {'steps.py': v3}, "7.0:4:['a', 'b']"),
         ('set edited', {'steps.py': v4}, "7.0:4:['a', 'c']")], _out)
    if r.passed and note:
        return Result(r.name, True, note)
    return r


def a25_wraps_decorator_body(eng, root):
    '''an action under a functools.wraps decorator: the wrapper runs
    on every call, and inspect.getsource follows __wrapped__ past it.
    editing the wrapper's body must move the key.'''
    root = _fresh_root(root)
    deco = ("import functools\n"
            "from pathlib import Path\n"
            "def logged(fn):\n"
            "    @functools.wraps(fn)\n"
            "    def wrapper(inputs, output, params):\n"
            "        fn(inputs, output, params)\n"
            "        Path(output).write_text(Path(output).read_text() + "
            "' post-%s')\n"
            "    return wrapper\n"
            "@logged\n"
            "def act(inputs, output, params):\n"
            "    Path(output).write_text('body')\n")
    flow = _flow(root, 'from steps import act', '{}', 'act')
    return _edit_case(
        'a25 decorator body under functools.wraps', eng, root,
        {'flow.py': flow, 'steps.py': deco % 'v1'},
        [('wrapper body v1 -> v2', {'steps.py': deco % 'v2'},
          'body post-v2')], _out)


def a26_function_defaults(eng, root):
    '''a default bound from a global (scale=SCALE), and a lambda
    built in a comprehension with k=k: __defaults__ change behaviour
    with no change to the text the key hashes, and neither name is
    loaded by the action's own code.'''
    root = _fresh_root(root)
    df   = ("from pathlib import Path\n"
            "SCALE = %s\n"
            "def act(inputs, output, params, scale=SCALE):\n"
            "    Path(output).write_text(str(scale))\n")
    sub  = _fresh_root(root / 'df')
    r = _edit_case(
        'a26 function defaults', eng, sub,
        {'flow.py': _flow(sub, 'from steps import act', '{}', 'act'),
         'steps.py': df % '3'},
        [('default bound from a global 3 -> 4', {'steps.py': df % '4'},
          '4')], _out)
    if not r.passed:
        return r
    lam  = ("from pathlib import Path\n"
            "KS = %s\n"
            "acts = [lambda i, o, p, k=k: Path(o).write_text(str(k))"
            " for k in KS]\n"
            "act = acts[0]\n")
    sub  = _fresh_root(root / 'lam')
    return _edit_case(
        'a26 function defaults', eng, sub,
        {'flow.py': _flow(sub, 'from steps import act', '{}', 'act'),
         'steps.py': lam % '(1, 2, 3)'},
        [('comprehension lambda k=k', {'steps.py': lam % '(9, 2, 3)'},
          '9')], _out)


def a27_params_through_the_encoder(eng, root):
    '''an action-backed task's parameters go through the same
    encoder: a 2000-element array with one element changed moves the
    key (str abbreviates it); a dict with int and str keys plans
    without a crash; an object-valued parameter keys the same in
    every process, and editing its class moves the key. numpy is
    optional here: without it the array case is a list, and the
    scenario says so.'''
    root = _fresh_root(root)
    try:
        import numpy                                          # noqa: F401
        pre, arr, note = 'import numpy as np\n', 'np.arange(2000.0)', ''
        alt = 'np.where(np.arange(2000) == 1000, -1.0, np.arange(2000.0))'
    except ImportError:
        pre, arr = '', 'list(range(2000))'
        alt      = '[-1.0 if i == 1000 else float(i) for i in range(2000)]'
        note     = 'numpy absent: the array case is a list'
    steps = ("from pathlib import Path\n"
             "class Model:\n"
             "    tag = %s\n"
             "def act(inputs, output, params):\n"
             "    Path(output).write_text(str(float(sum(params['taps']))) "
             "+ ':' + str(sorted(params['m'].items(), key=repr)) + ':' + "
             "params['model'].tag)\n")
    flow  = _flow(root, pre + 'from steps import act, Model',
                  "{'taps': %s, 'm': {1: 'a', 'b': 2}, 'model': Model()}",
                  'act')
    want  = "%s:[('b', 2), (1, 'a')]:%s"
    r = _edit_case(
        'a27 params through the encoder', eng, root,
        {'flow.py': flow % arr, 'steps.py': steps % "'one'"},
        [('one array element changed', {'flow.py': flow % alt},
          want % ('1997999.0', 'one')),
         ('the object parameter\'s class edited',
          {'steps.py': steps % "'two'"}, want % ('1997999.0', 'two'))],
        _out)
    if not r.passed:
        return r
    r = _stable_across_processes('a27 params through the encoder', root)
    if r.passed and note:
        return Result(r.name, True, note)
    return r


def a28_unfoldable_value_refused(eng, root):
    '''a parameter the encoder cannot fold (a lock, whose repr is an
    address) is refused at plan time with a sentence naming it, not
    keyed by its address: a refusal the user reads beats a key that
    differs per process.'''
    root = _fresh_root(root)
    act  = ("from pathlib import Path\n"
            "def act(inputs, output, params):\n"
            "    Path(output).write_text('x')\n")
    flow = _flow(root, 'import threading\nfrom steps import act',
                 "{'lock': threading.Lock()}", 'act')
    _write(root, {'flow.py': flow, 'steps.py': act})
    flow = _load(root)
    try:
        got = set(eng.plan_set(flow))
    except FlowError as exc:
        ok = 'lock' in str(exc) and 't1' in str(exc)
        return Result('a28 unfoldable parameter refused', ok,
                      '' if ok else f'the refusal names neither: {exc}')
    return Result('a28 unfoldable parameter refused', False,
                  f'planned {sorted(got)} instead of refusing a parameter '
                  f'that keys by its address', critical=True)


def a29_edges_by_normalised_path(eng, root):
    '''the producer names `work/b.rsf`, the consumer `work/./b.rsf`:
    one file, two spellings (review 2026-09-25, 2.5). matched by
    string, the consumer's input has no producer, the pool runs both
    at once, and the consumer reads a file that is not there yet or
    is stale. the edge must hold: the consumer rebuilds with its
    producer, why walks to it, and a pooled run works.'''
    _steady(eng, root)
    root = Path(root)
    flow2 = eng.new_flow(root / '.flow')
    flow2.tool(ToolInfo(name='filt', tool_id='filt@1',
                        binary=str(root / 'bin' / 'gbfilt')))
    flow2.tool(ToolInfo(name='stk', tool_id='stk@1',
                        binary=str(root / 'bin' / 'gbstk')))
    flow2.add(Task(name='t1', tool='filt',
                   inputs=[str(root / 'raw' / 'seed.rsf')],
                   output=str(root / 'work' / 'b.rsf'),
                   params={'a': 1}, action=act('filt')))
    flow2.add(Task(name='t2', tool='stk',
                   inputs=[f'{root}/work/./b.rsf'],
                   output=f'{root}/work/../work/c.rsf',
                   params={}, action=act('stk')))
    write_pair(root / 'raw' / 'seed.rsf', bytes(range(63, -1, -1)))
    r = _cmp('a29 edges matched by normalised path', eng.plan_set(flow2),
             {'t1', 't2'})
    if not r.passed:
        return r
    why = eng.why(flow2, 't2')
    if 'upstream t1' not in why:
        return Result(r.name, False, f'why does not see the producer: '
                                     f'{why!r}')
    try:
        flow2.run(jobs=2)
    except Exception as exc:                                  # noqa: BLE001
        return Result(r.name, False, f'a pooled run died: '
                                     f'{type(exc).__name__}: {exc}')
    want = b'stk' + _digest_of(root, 'work/b.rsf', {})
    ok   = read_binary(root / 'work' / 'c.rsf') == want
    return Result(r.name, ok, '' if ok else 'the consumer read a stale '
                                            'producer output', critical=not ok)


def a30_map_with_a_duplicate_element(eng, root):
    '''f.map over inputs with a duplicate (review 2026-09-25, 2.6):
    two elements with one computation and two outputs. keyed on the
    computation alone they shared one record, the second replacing
    the first, and plan and run disagreed on every invocation. the
    output path is a key component: an edit to the shared raw file
    rebuilds both elements and the stack, and the run after it
    leaves nothing to do.'''
    root = _fresh_root(root)
    (root / 'raw').mkdir()
    for i in range(2):
        (root / 'raw' / f's{i}.txt').write_text(f'shot {i}\n')
    sh = root / 'pass.sh'
    sh.write_text('#!/bin/sh\ncat "$@"\n')
    sh.chmod(0o755)

    def build():
        flow = eng.new_flow(root / '.flow')
        flow.tool(ToolInfo(name='pass', tool_id='pass@1', binary=str(sh),
                           param_names=()))
        raws  = [str(root / 'raw' / 's0.txt'), str(root / 'raw' / 's0.txt'),
                 str(root / 'raw' / 's1.txt')]
        shots = flow.map(str(root / 'work' / 'w-{i}.txt'), raws,
                         pipeline=[('pass', {})])
        flow.run(str(root / 'work' / 'stack.txt'), inputs=shots,
                 pipeline=[('pass', {})])
        return flow

    flow = build()
    flow.run(executor=ProcExecutor(flow))
    (root / 'raw' / 's0.txt').write_text('shot 0, take two\n')
    flow = build()
    r = _cmp('a30 f.map with a duplicate element', eng.plan_set(flow),
             {'w-0', 'w-1', 'stack'})
    if not r.passed:
        return r
    ran = flow.run(executor=ProcExecutor(flow))
    if ran != 3:
        return Result(r.name, False, f'the run rebuilt {ran}, not 3')
    left = set(eng.plan_set(build()))
    if left:
        return Result(r.name, False, f'still stale after a run: '
                                     f'{sorted(left)}; plan and run disagree')
    text = (root / 'work' / 'stack.txt').read_text()
    ok   = text == 'shot 0, take two\nshot 0, take two\nshot 1\n'
    return Result(r.name, ok, '' if ok else f'the stack holds {text!r}',
                  critical=not ok)


## ---- what the walk reaches past the action's globals (2026-10-08) -------
## each of a31 to a33 edits a helper the action reaches through no
## global the walk read before: an import in its own body, a submodule
## attribute, a getattr. gb runs a flow from its own directory, so a
## module beside the flow imports at run time; each case runs so too.

def _on_path(root, case):
    '''case() with root on sys.path, as gb runs a flow from its own
    directory, so an import in an action finds the module beside it.'''
    root = str(Path(root).resolve())
    sys.path.insert(0, root)
    try:
        return case()
    finally:
        sys.path.remove(root)


def a31_import_in_the_action_body(eng, root):
    '''the action imports its helpers in its own body (`import steps`,
    `from kit import tools`), so they sit in no global the walk reads:
    the import statements say what it reaches, and editing either
    helper rebuilds the output.'''
    root  = _fresh_root(root)
    act   = ("from pathlib import Path\n"
             "def act(inputs, output, params):\n"
             "    import steps\n"
             "    from kit import tools\n"
             "    Path(output).write_text(str(steps.scale(2)) + ':' +"
             " str(tools.SHIFT))\n")
    steps = "def scale(x):\n    return x * %d\n"
    tools = "SHIFT = %d\n"
    flow  = _flow(root, 'from act_mod import act', '{}', 'act')
    return _on_path(root, lambda: _edit_case(
        'a31 import in the action body', eng, root,
        {'flow.py': flow, 'act_mod.py': act, 'steps.py': steps % 3,
         'kit/__init__.py': '', 'kit/tools.py': tools % 1},
        [('steps.scale edited', {'steps.py': steps % 4}, '8:1'),
         ('kit.tools.SHIFT edited', {'kit/tools.py': tools % 5}, '8:5')],
        _out))


def a32_submodule_attribute(eng, root):
    '''`import kit.tools` at module level and `kit.tools.shift()` in
    the action: the walk reaches the package and must go on through
    its submodule attribute to the function, and a constant the
    function reads, both edited.'''
    root  = _fresh_root(root)
    act   = ("from pathlib import Path\n"
             "import kit.tools\n"
             "def act(inputs, output, params):\n"
             "    Path(output).write_text(str(kit.tools.shift(10)))\n")
    tools = ("STEP = %(step)d\n"
             "def shift(x):\n"
             "    return x + STEP * %(mult)d\n")
    flow  = _flow(root, 'from act_mod import act', '{}', 'act')
    return _on_path(root, lambda: _edit_case(
        'a32 submodule attribute', eng, root,
        {'flow.py': flow, 'act_mod.py': act, 'kit/__init__.py': '',
         'kit/tools.py': tools % dict(step=1, mult=1)},
        [('kit.tools.shift edited',
          {'kit/tools.py': tools % dict(step=1, mult=7)}, '17'),
         ('kit.tools.STEP edited',
          {'kit/tools.py': tools % dict(step=2, mult=7)}, '24')], _out))


def a33_getattr_dispatch(eng, root):
    '''the action picks its helper by name with getattr, so no
    attribute its code spells names the helper: the module it reaches
    is taken whole, and editing the helper it dispatches to rebuilds.'''
    root  = _fresh_root(root)
    act   = ("from pathlib import Path\n"
             "import disp\n"
             "def act(inputs, output, params):\n"
             "    fn = getattr(disp, params['which'])\n"
             "    Path(output).write_text(str(fn(3)))\n")
    disp  = ("def fa(x):\n"
             "    return x * %d\n"
             "def fb(x):\n"
             "    return x + 100\n")
    flow  = _flow(root, 'from act_mod import act', "{'which': 'fa'}", 'act')
    return _on_path(root, lambda: _edit_case(
        'a33 getattr dispatch', eng, root,
        {'flow.py': flow, 'act_mod.py': act, 'disp.py': disp % 2},
        [('the dispatched helper edited', {'disp.py': disp % 4}, '12')],
        _out))


def a36_one_function_two_arrays(eng, root):
    '''two tasks of one function, each a partial over a 2000-element
    array of its own, and then an array changed in place inside one
    Flow object (outside review 2026-12-01, issue #163). the memo of
    an action's identity was keyed by repr(), which numpy shortens
    past 1000 elements: the second task took the first's identity,
    and an edit to the middle of an array was not seen. numpy is
    optional here: without it the arrays are lists, and the scenario
    says so.'''
    root = _fresh_root(root)
    try:
        import numpy                                          # noqa: F401
        pre, arr, note = 'import numpy as np\n', 'np.zeros(2000)', ''
    except ImportError:
        pre, arr = '', '[0.0] * 2000'
        note     = 'numpy absent: the arrays are lists'
    steps = ("from pathlib import Path\n"
             "def save(arr, inputs, output, params):\n"
             "    Path(output).write_text(str(float(sum(arr))))\n")
    flow  = ("import functools\n"
             "from pathlib import Path\n"
             "from gabbro.flow import Task\n"
             "from steps import save\n"
             "%(pre)s"
             "A = %(arr)s\n"
             "B = %(arr)s\n"
             "B[1000] = %%s\n"
             "def build(f):\n"
             "    for name, arr in (('ta', A), ('tb', B)):\n"
             "        f.add(Task(name=name, tool='py', inputs=[],\n"
             "                   output=str(Path(%(work)r) / (name + '.txt')),\n"
             "                   action=functools.partial(save, arr)))\n"
             ) % dict(pre=pre, arr=arr, work=str(root / 'work'))
    name = 'a36 one function, two arrays'

    def out(task):
        return (root / 'work' / f'{task}.txt').read_text()

    _write(root, {'steps.py': steps, 'flow.py': flow % '1'})
    eng.run(_load(root))
    _write(root, {'flow.py': flow % '9'})
    f = _load(root)
    r = _cmp(f'{name}: the second array edited', eng.plan_set(f), {'tb'})
    if not r.passed:
        return r
    eng.run(f)
    if out('tb') != '9.0':
        return Result(name, False, f'tb.txt holds {out("tb")!r}, not 9.0',
                      critical=True)
    f.by_name['ta'].action.args[0][1000] = 7
    r = _cmp(f'{name}: an array changed in place in one Flow object',
             eng.plan_set(f), {'ta'})
    if not r.passed:
        return r
    eng.run(f)
    if out('ta') != '7.0':
        return Result(name, False, f'ta.txt holds {out("ta")!r}, not 7.0',
                      critical=True)
    return Result(name, True, note)


def _digest_of(root, rel, params):
    '''what act('filt') writes for one input pair, recomputed
    independently of any engine.'''
    hdr = Path(root) / rel
    h = hashlib.blake2b(digest_size=16)
    h.update(hdr.read_bytes())
    h.update(read_binary(hdr))
    h.update(repr(sorted(params.items())).encode())
    return h.digest()


## ---- builtin names and the environment (issue #552) ---------------------
## a module of the environment that warns when asked for a name it does
## not hold, as numpy 2 does for `np.str`.
ENV_KIT = (
    "import warnings\n"
    "\n"
    "\n"
    "def __getattr__(name):\n"
    "    if name in ('str', 'max'):\n"
    "        warnings.warn(f'envkit.{name} asked for', FutureWarning,\n"
    "                      stacklevel=2)\n"
    "    raise AttributeError(name)\n"
    "\n"
    "\n"
    "def scale(x):\n"
    "    return x * 2\n")


def a49_builtin_name_not_asked_of_the_environment(eng, root):
    '''issue #552: an action that loads the builtins `str` and `max`
    beside a module of the environment had the walk ask that module
    for every name the code loads, the builtins among them, and numpy
    2 warns at every plan when asked for `np.str`. here the module is
    one under a site-packages directory whose __getattr__ warns the
    same way. the walk asks a module of the environment for no builtin
    name: the plan warns nothing, `gb why` still names the module's
    file, and the task runs, writes its output, and stays up to
    date.'''
    name = 'a49 a builtin name not asked of the environment'
    root = _fresh_root(root)
    site = root / 'site-packages'
    _write(root, {
        'flow.py': _flow(root, 'from a49_act import act', '{}', 'act'),
        'site-packages/envkit.py': ENV_KIT,
        'a49_act.py': ("from pathlib import Path\n"
                       "import envkit\n\n\n"
                       "def act(inputs, output, params):\n"
                       "    Path(output).write_text("
                       "str(max(envkit.scale(3), 1)))\n")})

    def case():
        with warnings.catch_warnings(record=True) as heard:
            warnings.simplefilter('always')
            flow = _load(root)
            got  = eng.plan_set(flow)
            env  = flow.environment_of(flow.tasks[0])
        asked = sorted({str(w.message) for w in heard
                        if 'envkit' in str(w.message)})
        if asked:
            return Result(name, False, f'the plan asked {asked}')
        if not any(f.endswith('envkit.py') for f in env):
            return Result(name, False,
                          f'gb why no longer names envkit.py: {env}')
        r = _cmp(f'{name}: the first plan', got, {'t1'})
        if not r.passed:
            return r
        eng.run(flow)
        if _out(root) != '6':
            return Result(name, False,
                          f'the output is {_out(root)!r}, not \'6\'',
                          critical=True)
        left = set(eng.plan_set(_load(root)))
        if left:
            return Result(name, False,
                          f'spurious {sorted(left)} after the run')
        return Result(name, True)

    return _on_path(site, case)


def a50_builtin_name_in_the_flows_own_module(eng, root):
    '''the other side of a49: a module of the flow's own code is
    still asked for every name its caller loads, so a helper of its
    own named like a builtin (`a50_kit.max`) is followed, and editing
    it rebuilds.'''
    root = _fresh_root(root)
    act  = ("from pathlib import Path\n"
            "import a50_kit\n\n\n"
            "def act(inputs, output, params):\n"
            "    Path(output).write_text(str(a50_kit.max([1, 2])))\n")
    kit  = ("def max(xs):\n"
            "    return sum(xs) * %d\n")
    flow = _flow(root, 'from a50_act import act', '{}', 'act')
    return _on_path(root, lambda: _edit_case(
        "a50 a builtin name in the flow's own module", eng, root,
        {'flow.py': flow, 'a50_act.py': act, 'a50_kit.py': kit % 1},
        [('a50_kit.max edited', {'a50_kit.py': kit % 5}, '15')], _out))


ALL = [
    a01_binary_edited_behind_header,
    a02_binary_swap_same_size_and_mtime,
    a03_intermediate_binary_corrupted,
    a04_final_binary_deleted,
    a05_input_binary_missing,
    a06_input_swapped_with_backdated_mtime,
    a07_binary_swapped_same_size_and_mtime,
    a08_cache_db_corrupted,
    a09_cache_db_deleted_mid_run,
    a10_coincidental_text_is_not_a_header,
    a11_header_without_esize_still_folds,
    a12_header_without_data_format_still_folds,
    a13_truncated_binary_behind_intact_header,
    a14_renamed_target_reads_up_to_date,
    a15_binary_rebuilt_while_task_runs,
    a15b_binary_built_while_task_runs,
    a16_action_source_edited,
    a16b_helper_source_edited,
    a16c_helper_outside_the_tree,
    a17_trusted_input_replaced_under_verify_hash,
    a18_big_header_binary_swapped,
    a19_dispatch_table_of_functions,
    a20_set_constants,
    a21_callable_instance,
    a22_bound_method,
    a23_module_attribute_constant,
    a24_nonplain_constants,
    a25_wraps_decorator_body,
    a26_function_defaults,
    a27_params_through_the_encoder,
    a28_unfoldable_value_refused,
    a29_edges_by_normalised_path,
    a30_map_with_a_duplicate_element,
    a31_import_in_the_action_body,
    a32_submodule_attribute,
    a33_getattr_dispatch,
    a34_non_ascii_header_still_folds,
    a35_prose_in_binds_nothing,
    a36_one_function_two_arrays,
    a37_header_without_esize_or_data_format_still_folds,
    a38_rewritten_in_the_second_of_its_time,
    a39_rebuilt_output_records_the_bytes_on_disk,
    a40_output_rewritten_in_the_second_it_was_written,
    a41_action_file_rewritten_in_its_second,
    a42_action_reloaded_from_a_stale_bytecode_cache,
    a42b_stale_bytecode_cache_and_whole_seconds,
    a43_action_file_edited_after_it_was_loaded,
    a44_code_that_is_its_text_is_recorded,
    a45_class_attribute_edited_after_it_was_loaded,
    a46_whole_module_value_edited_after_it_was_loaded,
    a47_class_value_the_key_cannot_fold,
    a48_class_kinds_keyed_alike_everywhere,
    a49_builtin_name_not_asked_of_the_environment,
    a50_builtin_name_in_the_flows_own_module,
]

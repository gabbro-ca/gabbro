# ADR 0008: Flow engine architecture, revisited

**Status:** accepted
**Date:** 2026-08-25
**Deciders:** aaronjgirard
**Supersedes:** ADR 0004 (flow engine architecture)
**Related:** `docs/design/flow-engine-tradeoff.md`, `PLAN.md` sect. 6

Updated 2026-12-14 15:31 MST

## Context

ADR 0004 decided to build a bespoke DAG core and wrap Parsl for HPC
execution. It gave three reasons. All three have since been measured,
and none of them survived.

`PLAN.md` sect. 6.2 asked for a spike comparing the **top two**
candidates on a realistic 50-node flow. Only one was ever built. The
tradeoff document measured the bespoke option in detail and disposed of
seven alternatives in prose, giving `doit` six words. ADR 0004 was
decided on that basis.

Two later spikes supplied the missing half.

**Reason one, tiered hashing, was wrong.** ADR 0004 and the tradeoff
document treat content hashing at seismic scale as the differentiator:
hashing a 200 GB input on every invocation is unusable, so an existing
engine cannot serve. doit's default checker is `(timestamp, size,
md5)`: it does not hash when the timestamp matches, it skips the hash
when the size differs, and it computes a digest only for the same-size,
different-timestamp case. That is the same three-tier design as
`PLAN.md` sect. 6.4, arrived at independently. The criticism is true of
SCons and was carried across to doit without being checked.

**Reason two, explainability, was wrong.** doit already returns
structured reasons: `get_status(..., get_log=True)` yields
`{'missing_target': [...]}` and similar. Not the chained narration
`gb why` wants, but not the blank slate assumed either.

**Reason three, cluster execution, was wrong.** "Weak cluster story"
cannot disqualify a component that ADR 0004 was never going to let
schedule jobs; that was already Parsl's job. The real question was
whether Parsl could be driven from underneath doit's runner, and it
can. `spikes/flow_doit/executor_runner.py` does it in 91 lines of code
against the stdlib `submit()` protocol. Measured with real Parsl over
the 50-node flow: all 50 tasks run, outputs correct, and a second pass
runs nothing, so doit's caching holds even when doit is not executing.
Independent work overlaps fourfold on four workers; strictly chained
work does not overlap at all.

One genuine gap did appear, and it is not one ADR 0004 predicted. doit
tracks whether a target exists, not what it contains, so an
intermediate corrupted in place is never regenerated and its corruption
feeds downstream. That is the failure mode `PLAN.md` sect. 10 calls
fatal. It is closed by a fifteen-line `uptodate` checker that hashes a
task's own targets.

The cost estimate was also wrong. ADR 0004 and the sect. 10 risk
register budget 2 to 3 kLOC for the core. The bespoke spike implements
the DAG, task keys, tiered hashing, the SQLite cache, `plan`, `run`,
and `why` in **171 lines of code**. The doit path needs about 150 lines
of glue. The two options are close to a wash.

## Decision

**Retain the decision of ADR 0004: build the bespoke DAG core, wrap
Parsl for HPC execution. Replace its reasoning entirely.**

The decision stands on three arguments, all weaker than the ones it
replaces, and stated at their real strength:

1. **doit's remaining contribution is small.** Once we supply a runner,
   a target-verifying checker, plan-time transitive visibility, and a
   `why` translation layer, what is left is doit's dispatcher generator
   and its dependency database. Those are the two things the bespoke
   spike already implements inside its 171 lines. We would be taking a
   dependency for the part we have already written.
2. **Zero runtime dependencies is worth more here than elsewhere.** The
   single reason this project exists is that a dependency graph, not a
   file format, forced Madagascar's licence (`PLAN.md` sect. 1.4). doit
   is MIT and poses no licence problem whatsoever; the argument is
   about not repeating the habit, not about this particular package.
3. **We control the task-key semantics.** Resolved defaults, an
   environment allowlist, and a key stable enough for a cache shared
   across users are specified in `PLAN.md` sect. 6.4. They are ours to
   impose under either choice, but under doit they would be imposed
   through `config_changed` on top of a model that does not share those
   commitments.

## Why this is a close call, stated plainly

The honest counter, which ADR 0004 did not record and which this ADR
should:

- **doit's dispatcher is battle-tested and ours is not.** The invariant
  `PLAN.md` sect. 10 marks release-blocking is zero false-negative
  rebuilds. Trusting 171 lines of our own code with that is a real
  risk, and the seven scenarios the spike passes are seven, not the
  twenty the Phase 3 exit criterion demands.
- **doit is faster than our spike at the stated design point.** 0.66 ms
  versus 1.02 ms warm on 50 nodes. It is slower per node at 5000, which
  nobody has.
- **The line counts do not favour either option.** Anyone re-reading
  this should understand the decision was made on ownership and
  dependency posture, not on effort.

If the Phase 3 exit criterion proves hard, the migration path is now
mapped rather than hypothetical: the spikes in `spikes/flow_doit/`
demonstrate every piece.

## Consequences

- Phase 3 builds the bespoke core, targeting a few hundred lines rather
  than the 2 to 3 kLOC previously budgeted. If it approaches 1 kLOC,
  that is a signal to re-read this ADR.
- The twenty perturbation scenarios of the Phase 3 exit criterion are
  the real test. Seven passing in a spike is not evidence of the
  invariant holding.
- `spikes/flow_doit/` is kept, not deleted. It is the evidence base for
  this ADR and the migration path if the decision is reopened.
- ADR 0004 is superseded but retained. Its reasoning was wrong and the
  record should show that it was wrong, not that it never existed.

## Revised rescope triggers

Reopen this decision if:

- the bespoke core passes **1 kLOC** of code, revised down from the 2 to
  3 kLOC in ADR 0004 now that the true size is known;
- the Phase 3 exit criterion slips twice;
- a false-negative rebuild is found in the wild after 1.0. That is the
  defect the whole design exists to prevent, and finding one would be
  direct evidence that battle-tested plumbing was the better trade.

## Amendment, 2026-08-31: the 1 kLOC trigger, re-examined at the gate

The phase 3 gate review measured the flow package at 965 lines
(`wc -l python/gabbro/flow/*.py`, docstrings and comments included),
within sight of the trigger above. The reviewer ruled: raise the
line rather than reopen the decision, for two reasons.

First, the number no longer measures what it was set against. The
trigger was calibrated to the 171-line spike core; the package now
also carries the CLI (about 190 lines, added by ADR 0010, which this
budget predates) and roughly a third of the total is docstring
prose. Second, the risk the trigger guarded against has been
discharged in the direction that favours the bespoke core: the exit
criterion did not slip, 28 perturbation and 9 adversarial scenarios
pass with mutant inversions proving the suites can fail, and the
false-negative invariant held against attacks a dispatcher library
would not have prevented (the rsf header/binary split was a domain
gap, not a plumbing gap).

The rescope line is now **2 kLOC**, measured the same way (`wc -l`
over `python/gabbro/flow/*.py`, prose included), covering the phase
4 work already commissioned: the `--jobs N` process pool, `gb plan
--tree`/`--boxy`, and orphan-aware `gb clean`. The other two
triggers (the exit criterion slipping twice, a false-negative
rebuild found in the wild after 1.0) stand unchanged.

## Amendment, 2026-09-01: the 2 kLOC line is soft

The phase 4 cluster ladder crossed the line: `Resources`, the
SLURM submit executor with its worker and pending-record
absorption, and the boxy edge drawing (adjacent-layer connectors,
then margin lanes for layer-skipping edges, both commissioned by
the maintainer against the Kilauea xcorr flow shapes) put the
package at 2076 lines. The maintainer ruled the line a **soft
constraint**: a size to keep in view, not a trigger that reopens
the engine decision on its own. The reasoning of the 2026-08-31
amendment carries: the count includes the CLI, the SLURM executor,
and the visualizations, none of which a dispatcher library would
have absorbed, and the false-negative record is unbroken. The
other two triggers (the exit criterion slipping twice, a
false-negative rebuild found in the wild after 1.0) remain hard
and stand unchanged.

## References

- `docs/design/flow-engine-tradeoff.md`, including the 2026-08-25
  addendum with all measurements.
- `spikes/flow_bespoke/` (194 lines, 171 of code) and
  `spikes/flow_doit/` (the doit, Parsl, corruption, and overlap tests).
- `PLAN.md` sect. 6, sect. 6.2, sect. 6.4, sect. 6.5, sect. 8, sect. 10.
- ADR 0004, superseded by this document.

## Reopened, 2026-09-25: the false-negative record broke before 1.0

An external review of the tree at `eac8dbc`
(`docs/design/critic-review-2026-09-25.md`, sect. 2) found four
false-negative rebuilds in the shipped engine, each reproduced twice:
the task key was computed after the task ran, so a binary rebuilt or
an input replaced during a run was recorded as accounted for (2.1); a
task backed by a python callable had no code identity, so editing
the function never rebuilt its output (2.2); `--verify=hash` did not
override `f.fetch`'s default trust (2.3); and a header over 64 KB was
classified as self-contained and its binary never hashed (2.4). The
package measured 3998 lines the same way the two amendments above
measure it.

The hard trigger reads "a false-negative rebuild found in the wild
after 1.0". These were found before 1.0, by a reviewer rather than a
user, which is the same finding at a cheaper time; and both
amendments above rested on "the false-negative record is unbroken",
which it now is not. So this ADR reopens on its own terms rather
than taking a third amendment.

What the four holes were, and were not. None is a DAG, scheduling,
or dependency-resolution defect, the plumbing a dispatcher library
supplies. All four are key policy: when the key is taken, what
identifies a callable, whether the escape hatch beats trust, how
long a header may be. `docs/design/flow-engine-tradeoff.md` said in
August that the key policy is the part any engine has to write
itself, and the bespoke core versus the doit spike differed in
exactly that layer. The four are fixed on branch `critic-review`
with adversarial scenarios a15 to a18 that fail against the engine
as it stood and against `mutant-never`.

**Ruled 2026-09-25 20:40 MDT, Aaron Girard: keep the bespoke core.** The
question was the one this ADR asked in August: keep the bespoke
core, or rescope onto a library. With the ruling, the triggers are
rewritten as the session recommended: the line count is retired as
a trigger (it was moved three times and measured nothing the review
found); the exit-criterion trigger stands; and the "after 1.0"
trigger becomes **any false-negative rebuild found by anyone, before
or after 1.0, reopens this ADR**, with the finding and its
adversarial scenario recorded here. The 2026-09-25 findings and
a15 to a18 are the first entry under it.

## Reopened 2026-10-09 13:29 MDT: the outside review of 2026-10-08

Under the rule above, two false-negative rebuilds found by the outside
review of 2026-10-08 reopen this ADR. Both are key policy again, in
what identifies the code a task runs, and neither is a DAG or
scheduling defect.

1. **The identity walk missed three ways an action reaches a helper**:
   an import in the action's own body, a submodule reached as an
   attribute (`pkg.mod.f()`), and dispatch by `getattr`. Editing the
   helper left the key unchanged; plan, why and `--verify hash` all
   reported a stale output as up to date. Adversarial a31 to a33 hold
   it; each misses against the engine as it stood and against
   `mutant-never`.
2. **A tool that runs the python package was keyed by the launcher
   binary alone**: `gbconvert`, `gbgrey`, `gbwiggle`, `gbgraph`,
   `gbpickdisp`, `gbraytomo`, and gbin's chunkstore path. An edit to
   their python left their outputs stale. `tests/flow/test_real_tool.py`
   holds it: an edit to `io/convert.py` rebuilds the task, which the
   engine as it stood left up to date.

Both are fixed on branch `review-fixes-py` (gabbro-ca/gabbro#6). The
ruling on whether to keep the bespoke core is the maintainer's to make
again.

## Reopened 2026-12-03 11:20 MST: whole-second file times (issue #221)

Under the rule above, a false-negative rebuild seen by the round 3
fix of #207 reopens this ADR. A filesystem that keeps whole seconds
gives every write in one second that second's time: HFS+, and BeeGFS
on wendian, where the WA DNR chain runs (the rocky9 leg of ci, whose
temp root is there, printed that it keeps whole seconds on
2026-12-03, at e66ffc09). A file rewritten in place at its own size
in the second the stat tier fingerprinted it kept size, inode, and
time with nothing put back (seen on an HFS+ image; BeeGFS keeps whole
seconds too, so the same holds there). `gb plan` and `gb run` then
called an output made from the replaced bytes up to date, an output
rebuilt for another reason recorded their
digest in its sidecar, and `gb repro`'s watch named no such write
into the flow directory (issue #221, whose script is
`whole_seconds.sh`). The suites showed it as soon as their temp root
was an HFS+ image: scenario 01 and up to eleven adversarial scenarios
(a01, a03, a11, a12, a15, a16, a18, a29, a34, a35, and a37 in one run,
all but a11 and a37 in another) were CRITICAL, which of them in a run
depending on whether a case's steps shared a second. It is key policy
again, in what the stat tier takes as evidence, and no DAG or
scheduling defect.

**Ruled 2026-12-03 07:29 MST, Aaron Girard:** a false-negative
rebuild under this ADR, not part of the stat tier's trade.

The fix, in `python/gabbro/flow/cache.py`: a whole-second time is
kept in a fingerprint only once the clock is two seconds past it (the
second it names, and one more for a filesystem clock up to a second
behind the machine's or a filesystem that keeps two-second times),
whether the fingerprint follows a read (`Cache.content_hash`) or the
digest taken as an output was written (`Cache.remember`, ADR 0019).
Until then the row keeps the digest without a time, which no stat
matches, so the next look reads the file. A time with a fraction of a
second is kept at once, as before, and nothing changes where times
have one. On a filesystem that keeps whole seconds every look at a
file within two seconds of its time reads it, and so does the first
look after them: an output the engine hashed as it wrote it is read
by the task that reads it in the same run and again by the first plan
after the two seconds (three reads of an intermediate output when
`gb plan` follows `gb run` at once, where times finer than a second
read it never).
On BeeGFS that brings back the read ADR 0019 saves, on the critical
path of the run, and adds one at the next plan; ADR 0019 is amended.
`gb repro`'s watch is amended in ADR 0021.

The adversarial scenarios are **a38**, the raw binary given the whole
second the clock is in, fingerprinted by a plan in that second, then
rewritten at its own size and given the same second: both tasks must
rebuild and `b.rsf` be made from the bytes on disk; **a39**, the
same with `b.rsf` deleted after the rewrite, so it rebuilds for that
reason: its sidecar must record the binary on disk; and **a40**, the
output side: an output whose digest its executor took as it was
written, recorded through `Cache.remember` with no read, is given the
whole second the clock is in, then rewritten in place at its own size
and given the same second: its task must rebuild and the run leave
the bytes the task makes. They simulate whole-second times on any
filesystem with `os.utime` to the whole second, and each is CRITICAL
against the engine as it stood and against `mutant-never`; a40 is
CRITICAL as well against the fix with only its change to
`Cache.remember` reverted. They differ from scenario 06, a02, and
a07, the stated blind spot, in where the time comes from: there the
file is rewritten and its old time put back with `os.utime`, a time
the filesystem would not give the rewrite where times are finer than
a second; here nothing is put back, and the rewrite has the time a
filesystem that keeps whole seconds gives any write in that second.
Where the temp root keeps whole seconds, the fingerprints of a02 and
a07 are themselves taken within two seconds of their times, and the
stat tier catches those two as well.

Seen and not fixed here, and fixed since (issue #333, the entry of
2026-12-06 below): with the temp root on HFS+, a16 still missed
after this fix. Within one python process an action's source rewritten
at its own size in the second of the last plan kept the action's
identity, because `inspect.getsource` reads through python's
`linecache`, which tells a file by its size and mtime (emptying the
cache before each plan made a16 pass there). `gb plan` and `gb run`
start a process each and were not affected; a flow driven from one
long-lived process was. The identity walk is in
`python/gabbro/flow/graph.py`, outside this fix.

Seen and not fixed here, too: a time with a fraction of a second is
kept at once, which takes the filesystem's clock to step finer than
the gap between a fingerprint and a rewrite. exFAT keeps 10 ms: on an
exFAT image a 64-byte file written, fingerprinted, and rewritten in
place at once kept its fingerprint in 284 of 300 tries with the fix
and 274 of 300 without it, and in none on APFS. Linux has long
stamped file times from a clock that moves once per scheduler tick,
which may leave the same window at the tick's length, a few ms (not
measured here). It is this ruling's class at a finer grain. Closing it
would read every file fingerprinted within one step of its time, the
outputs ADR 0019 hashes as they are written on every filesystem among
them, so the fix keeps such times trusted at once; whether that
window is part of the stat tier's trade is the maintainer's ruling,
which we haven't clarified yet.

The fix is on branch `fix-221`, and the ruling on whether to keep the
bespoke core is the maintainer's to make again.

**Ruled 2026-12-03 21:26 MST, Aaron Girard: this ADR stands, and the
engine keeps its own core.** The false-negative rebuild of issue
#221, which reopened the ADR under its own rule, is fixed by pull
request #227. Noted 2026-12-03 21:47 MST.

## Reopened 2026-12-06 00:19 MST: an action's code and the text of its file (issues #338 and #333)

Under the rule above, two false-negative rebuilds seen in round 5
(#333 by the fix of #221, #338 while showing #333) reopen this ADR,
both in one place: the identity walk of
`python/gabbro/flow/graph.py`, which hashed the source text
`inspect.getsource` returned, read apart from the code object the
action runs. Both need a flow driven through `gabbro.flow` from one
long-lived python process; `gb plan` and `gb run`, which start a
process each and compile the text they key (`cli._pin_source`, review
2026-09-26, E9), showed neither. Key policy again, in what identifies
the code a task runs, and no DAG or scheduling defect.

1. **The old code under the new text's key (issue #338).** A module
   rewritten at its own size within one second and loaded again with
   `importlib.reload` keeps its old code, on any filesystem: a
   `.pyc` records the size of its source and its time in whole
   seconds, and the loader takes it for current while both match. The
   walk read the new text, the plan rebuilt, the old code ran, and its
   output was recorded under the new text's key, which `gb` computes
   too: `gb plan` and `gb run` then called the old code's output up
   to date (the issue's script is `action_pyc_reload.sh`). A file
   edited after its function was loaded, and not loaded again, made
   the same record with no bytecode cache at all.
2. **The old text over the new code (issue #333).** The paragraph
   "Seen and not fixed here" of the entry above: where file times are
   whole seconds, python's `linecache` kept an action's replaced text
   while the session ran the new code, and the plan called the
   replaced code's output up to date (adversarial a16 with its temp
   root on HFS+; the issue's script is `action_source_hfs.sh`).

**Ruled 2026-12-03 23:16 MST, Aaron Girard (issue #338), course 2:**
the key stays the source text. The engine compiles the text the
identity walk read and compares it with the code object the action
runs; where they differ the engine is unsure, so it runs the task and
does not record its output under the text's identity, and a later
`gb plan` rebuilds it. Nothing is refused. #333 needed no ruling:
it is the rewrite the ruling on #221 covers, met through `linecache`
instead of the stat tier.

The fix, designed as one (`_Texts` in `python/gabbro/flow/graph.py`):

- The walk reads the file's own text. The first time a walk asks for
  a file, a `linecache` entry that carries a time is dropped and the
  file read again, so the text is the file's as it is when the key is
  taken, whatever its size and time. An entry with no time is left:
  it is the text a loader compiled and stored as such (`gb`'s, a
  notebook's cell), which is why the command line is as it was.
- Each function the walk follows is held against that text. The text
  is compiled once per file and process (with the `__future__`
  features the function's code carries), and the function's code
  object must be one the text compiles to, by name, first line and
  python's own comparison of code objects. A function that is not is
  named, the task's plan says `the action's code is not the text of
  its file: <file> (<function>)`, the task runs at every run, and
  `Flow._record` keeps no record of it and removes the sidecar of the
  result it replaced (a sidecar describes the run that made the bytes
  beside it, and none is written for this one). The key is what it
  was: `ENGINE_VERSION` does not move.

Either half alone leaves a miss, which is why they are one design.
Reading the file's text without the comparison makes the first
finding's wrong record on a filesystem that keeps whole seconds,
where python kept the old text beside the old code and the session
was at least consistent. The comparison without the fresh read runs
the second finding's task rightly and then never records it.

The adversarial scenarios, each a session through the API followed by
the same flow loaded as `gb` loads it: **a41**, a16 with both writes
of the action's file given the whole second the clock is in, loaded
with `runpy`: the task must rebuild, the run leave what the loaded
action writes, and that run be recorded; **a42**, a module imported
through the bytecode cache, rewritten at its own size half a second
on, and reloaded: the session's task must rebuild at every plan, and
the flow loaded afterwards from the text must rebuild it and leave
the new code's output, with no sidecar left by the session; **a42b**,
the same with both writes in one whole-second time, the two findings
at once; **a43**, the file edited and the function kept; and **a44**,
the other side: a decorated function, a callable instance, a bound
method, a partial and a lambda sharing its line, loaded by an import
that writes the bytecode cache, one that reads it, `runpy`, and
`exec` of a text compiled with a `__future__` feature of its
caller's, run until python has specialized their bytecode, are each
recorded by their run. a41 to a43 are CRITICAL against the engine as
it stood and against `mutant-never`; a41 fails against the
comparison alone, a42, a42b and a43 are CRITICAL against the fresh
read alone, and a42b against the comparison alone.

What it costs: one more compile of each file of the flow's code the
walk follows, once per process (about 5 ms for a helper of 2000 lines
and 200 functions, measured on `gb`'s loader, where the first plan
went from 55 ms to 60 ms). And code that is rightly not its text is
doubted too: a function a tool rewrote as it was imported (pytest
rewrites the `assert` statements of a test module) has its task run
at every run, which the guide says.

Seen and not fixed here: the comparison holds functions, since a
function keeps the code object it runs. The statements of a class
body outside its methods (a class attribute) and the module-level
statements of a module taken whole (one an action reads through
`getattr`) ran once when the module loaded and left no code object
to compare, while the walk hashes their text. A session that edits
such a statement and does not load the file again (or loads it again
from a stale bytecode cache) still records the old value's output
under the new text's key, and `gb` then calls it up to date. Folding
a class's attributes and such a module's values as they are, the way
the walk folds a module constant an action names, would key what
runs, and would move the key of every such task, so it is a change
of `ENGINE_VERSION` and the maintainer's ruling, which we haven't
clarified yet. The guide's "What the engine does not track" names
the case.

The fix is on branch `flow-action-identity`, and the ruling on
whether to keep the bespoke core is the maintainer's to make again.
Issue #333 joined this entry, first written for #338, 2026-12-06 00:26 MST.

## Reopened 2026-12-14 15:31 MST: a class body and a module taken whole (issue #424)

Under the rule above, the case the last entry recorded as "Seen and
not fixed here", filed as issue #424, reopens this ADR: a session
that drives a flow through `gabbro.flow`, edits a class attribute of
the action's class or a module-level value of a module the walk takes
whole (one the action reads through `getattr`), and does not load the
file again, ran the old value, and its output was recorded under the
new text's key, which `gb` computes too, so `gb plan` and `gb run`
called it up to date (the issue's script is `action_class_body.sh`).
Python runs a class body and a module's top level once, when the
module loads, and keeps no code object of them, so the comparison of
the last entry had nothing to hold their text against. Key policy
again, in what identifies the code a task runs, and no DAG or
scheduling defect.

**Ruled 2026-12-14, Aaron Girard (issue #424), course 1, "key what
runs", for 0.2.0.**

The fix (`_values_of` and `_fold_values` in
`python/gabbro/flow/graph.py`): beside the text of each class the
walk follows, and of each module it takes whole, it folds the values
that text left, as they are in the process taking the key, by
`keys.canonical`, as it always folded a module constant an action
names. For a class these are its attributes that are not code; for a
module, its values that are neither code nor modules. Left out: a
dunder name (python's own, `__module__`, `__doc__`, `__file__`,
`__builtins__`, or a protocol hook), abc's registry `_abc_impl`, and
a descriptor (a property, a slot), which is code of its class. A
session that holds an old value then takes a key of its own, the new
text with the old value, which `gb` never computes, so the session's
record is true of what ran and `gb` rebuilds. This moves the key of
every task whose action reaches a class or a module taken whole, so
`ENGINE_VERSION` goes from 3 to 4, and every record made before
misses once.

A value the encoder cannot fold (a lock, a random generator whose
repr carries its address) is not refused there: the code does not
name it, so a refusal would stop flows that ran before, and nothing
can tell a session's old value from the text's. The engine is unsure,
so the task runs at every run and is not recorded, as code that is
not its text is (#338), and the plan names the value: `the action
reaches a value that cannot be folded into its key: <file>
(<class or module>.<name>, a <type>)`. A value named by the code is
refused at plan time as before.

The adversarial scenarios: **a45**, a class attribute edited in a
session that keeps the instance it loaded; **a46**, a module-level
value read through `getattr`, edited in a session that keeps the
module; in both the session's key must first be the one another
process takes for the same text, then, after the edit, its own, and
the flow loaded as `gb` loads it must rebuild and leave the new
value's output; **a47**, a class attribute the key cannot fold: the
task runs at every plan, with no record and no sidecar, and the plan
names the value; and **a48**, the other side: what python and the
standard library leave in a class's namespace and a module's (abc,
enum, dataclass, NamedTuple, protocol, property, slots) is keyed
alike in every process, and the task is recorded. a45, a46 and a47
are CRITICAL against the engine as it stood, a48 passes it, and all
four fail against `mutant-never`. The issue's script exits 0.

What it costs: one encoding of each such value per key a plan takes,
memoized per action as before. And a value that differs from process
to process (a time read at import, say) moves the key at every run,
so its task reruns, which is the safe side.

The fix is on branch `engine-values-424`, and the ruling on whether to
keep the bespoke core is the maintainer's to make again.

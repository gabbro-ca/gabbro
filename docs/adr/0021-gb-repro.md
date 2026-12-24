# ADR 0021: gb repro reruns a flow in a scratch tree and holds every output to its sidecar

**Status:** accepted (the maintainer's ruling of 2026-11-30 12:22 MST), amended by ADR 0083 (2026-12-24)
**Date:** 2026-09-26 08:16 MDT (proposed), 2026-09-26 08:30 MDT
(revised: files a parameter names are copied, not linked),
2026-11-30 12:22 MST (accepted)
**Deciders:** aaronjgirard
**Related:** PLAN.md sect. 6.6 and 6.7, ADR 0008 (stdlib only),
ADR 0010 (the verbs and the reserved names), ADR 0013 (where a
binary goes), ADR 0019 (hash while writing), ADR 0020 (the local
budget), `docs/specs/gabbro-prov-1.md`,
`docs/design/reviews/2026-09-25-external.md` item 2.9,
`python/gabbro/flow/repro.py`, `tests/flow/test_repro.py`

Updated 2026-12-24 11:57 MST

## Context

PLAN.md sect. 6.6 lists `gb lock` ("freeze tool versions + input
hashes") and `gb repro <flow.py>` ("run from a lockfile, verify
output hashes"), and sect. 6.7 closes with "`gb repro` reads the
`.prov.json` tree and reruns, then diffs output hashes. That is a
reproducibility claim with teeth." ADR 0010 counted both among the
additions `gabbro.flow.cli` would take. The external review of
2026-09-25 (item 2.9) found that neither exists.

Four facts decide what a rerun can be:

- A tool's output header is deterministic, but its history lines
  carry each input path as it was written (`# bandpass 0.0.0
  flo:0.1 < s.rsf`). An output rerun from other path strings hashes
  differently even when every sample is the same.
- The engine never changes directory: a task's paths are relative
  to where `gb` runs.
- An output's digest is `header+binary` when its binary is detached
  and the header file's alone when it is packed (the spec's digest
  rule).
- A split output (`pack=False`) puts its binary under the
  `GB_DATAPATH` mirror of the header's absolute path (ADR 0013), so
  its header's `in=` line depends on where it was written.

A rerun in place would overwrite the outputs it is meant to be held
against. A copy of the flow directory would keep the path strings
but cost a copy of the raw data, which on real work is hundreds of
gigabytes. A rerun from different paths would differ in every header
for a reason that says nothing about the computation.

## Decision

- **The verb.** `gb repro [-f flow.py] [--workdir .gabbro] [--jobs N]
  [--into DIR] [--keep] [--json] [targets...]`, dispatched like every
  flow verb (`flow_verbs[]` in `src/cli/main.c`, held to codegen's
  `FLOW_VERBS`, which reserves the name; no tool is called `repro`).
  A target is a task name or an output path; none means every task. A
  target is rerun with everything upstream of it and nothing else.
- **Everything to reproduce must be recorded.** The flow is loaded as
  `gb run` would load it, in the flow directory, with a throwaway work
  directory so the original cache is never opened. Every selected
  task and every task upstream of one must have a sidecar
  (`<output>.prov.json`); one without is reported `not recorded`, its
  own line, and is a failure, since there is nothing to hold its
  rerun to.
- **A shadow tree, lndir style.** A scratch directory is made, a fresh
  `<workdir>/repro-<time>` by default or the `--into` directory, which
  must be absent or empty. Every entry of the flow directory is linked
  into it except the work directory, the scratch tree itself, the
  flow's outputs and every file belonging to one (its binary beside
  it, its sidecar); a directory holding any of those is made real and
  mirrored the same way, one level down. The flow file, the modules
  it imports (`sys.path` is moved into the scratch tree for the load)
  and the raw inputs resolve through the links, so the rerun sees the
  same relative paths the record saw, and no declared raw input is
  copied.
- **What a parameter names is copied, not linked.** Tools write side
  outputs a parameter names (`offgather foldout=`, `winselect
  keepout=`, `raytomo hitsout=`), and tools and actions read files a
  parameter names (`fold=`, `pairs=`, a table an action opens), none
  of them a declared output and none with a sidecar. Every string in
  the parameters of every task to be rerun (plain parameters and each
  pipeline stage's, containers walked) that names a path inside the
  flow directory and is not a declared output is kept out of the
  links: a file there is copied into the scratch tree (with its
  binary when it is a split header whose binary lies in the flow
  directory too; a binary under `GB_DATAPATH` is only ever read, and
  a tool writing over the copied header puts its new binary in the
  scratch tree's mirror), a directory there is made real, a path not
  there is left absent, and every directory on the way to one is made
  real. A copy serves an undeclared read (the bytes are the same) and
  an undeclared write (it lands in the copy) alike, so no guess is
  made about which a parameter is. The wa_dnr chain's first repro
  wrote seven such files through links into the original; this is
  what prevents it.
- **Containment before anything runs.** An output that is an absolute
  path or climbs out with `..` (one built from `__file__` is absolute)
  is refused before the scratch tree exists, and so is a parameter
  naming a path inside the flow directory absolutely, which a rerun
  would read or write in place whatever the scratch tree holds. The
  flow is then loaded
  again inside the scratch tree with a fresh work directory there, and
  it must declare the same tasks, outputs, and inputs as it did in the
  flow directory (a build that globs its own outputs does not, and
  cannot be rerun apart from them). Every output of the rerun must
  resolve inside the scratch tree and must not be a link. Any failure
  is one sentence naming the task and the path, exit 2, the scratch
  tree removed, nothing run.
- **The rerun is `gb run`'s.** The scratch flow, cut to the selected
  closure, runs through the cli's own local path with `--jobs` passed
  through, so pipelines, python actions, `f.map` groups, and the
  hash-while-writing path behave exactly as they do under `gb run`.
  The working directory and `sys.path` are restored however it ends.
- **The comparison.** Per target, the recorded sidecar against the
  fresh one:
  - `reproduced`: `output_hash` equal. A split output whose binary
    digest matches and whose header differs only in its `in=` line
    (both header files read, still hashing to their records, lines
    compared with `in=` struck) is reproduced with a note. When the
    bytes agree but the key moved, the moved parts are noted.
  - `differs`: anything else, with the half that moved by the `+`
    split (header, binary, both, or the packed file), and why. The
    same key with different bytes is a nondeterministic computation,
    the most important finding, and is said in those words. Otherwise
    the key parts that drifted between the record and now: `tool_id`
    or `tool_hash` (the binary, or an action's code, changed since the
    record), `params` (per stage for a pipeline), an input's digest by
    path (a raw input changed on disk, or an upstream output differed,
    named by the upstream task that differed first so the report
    points at the root cause and not at every descendant), `env`, and
    `engine_version`. A key that moved only because an upstream split
    header's `in=` line did, or because a stat-trusted input's stat
    digest names the scratch path while the original's stat has not
    moved, is no drift.
  - `not recorded`: no sidecar, or one that cannot be read.
  `host`, `started`, `elapsed_s`, and the phase 4 fields are never
  compared.
- **The report.** One line per target in `gb plan`'s idiom (verdict,
  task, reason), then `repro: N of M reproduced`; `--json` is a list
  of per-target records on stdout, the rerun's own chatter on stderr.
  When the rerun wrote files parameters name, one line names them:
  they have no sidecars, so gb repro does not compare them. A copy
  whose time a later write could still share (below) is given a time
  two whole seconds behind the clock as it is made, so every write the
  rerun makes to it moves that time, one of its own bytes again
  included (amended for issue #221).
  Exit 0 when every target reproduced, 1 when any differs or is not
  recorded, 2 for a refusal or a usage error (a flow that does not
  load is one).
- **The scratch tree's fate.** Removed when everything reproduced,
  with the binaries its split outputs and side outputs put in the
  `GB_DATAPATH` mirror, unless `--keep`; kept, and its path printed,
  when anything did not, so the fresh outputs and sidecars can be
  inspected beside the records.
- **Watching the flow directory.** Every file and link under the flow
  directory (less the work directory and the scratch tree) is listed
  by size, mtime, and inode before the rerun and after it, and one
  whose time a later write could still share by its content as well,
  a file by a digest of its bytes and a link by its target. A
  filesystem that keeps whole seconds gives every write in one second
  that second's time, so a whole-second time is taken to tell a later
  write only once the clock is two seconds past it, and a time with a
  fraction of a second at once (amended for issue #221; what that
  leaves is under "What gb repro cannot prove"). Any change is named
  on stderr and makes the exit 1.
- **`gb lock` is not built.** The sidecar tree is the lock: it records
  every tool by id and digest, every parameter in canonical form, and
  every input and output by path and digest, per output and beside
  the data. A second file freezing the same facts would be a second
  place for them to disagree.

## Consequences

- PLAN sect. 6.7's claim has its teeth: a directory of results and
  their sidecars can be rerun and held to them with one command, and
  the answer says what moved, not only that something did.
- Nothing of the flow directory is written by gb repro: the rerun's
  outputs, sidecars, cache, and work directory are all inside the
  scratch tree, the flow's links are read, and a file a parameter
  names is a copy. The suite digests the whole flow directory around
  every call, every outcome included.
- The copies cost what they weigh. Side outputs are usually small;
  a large raw file a parameter names (rather than an input) is copied
  whole on every repro.
- A repro costs a full rerun of the selected closure. Targets bound
  it; there is no partial comparison without running.
- A kept scratch tree is the user's to remove, and its split binaries
  stay in the `GB_DATAPATH` mirror until then; once the tree is gone,
  `gb orphans` finds them.
- The rerun happens in the same process as the comparison, so the
  flow's own modules are forgotten and imported afresh through the
  scratch tree before the second load; installed packages and
  extension modules are not reloaded.

## What gb repro cannot prove

- **A read it was never told about.** A tool or action that reads a
  file it never declared reads it through the scratch tree's links or
  its copies, the same bytes the flow directory holds now, but no
  digest of it is in any key or sidecar. If it changed since the
  record, a difference is reported against whatever else moved, or as
  nondeterminism when nothing did.
- **A raw input with no sidecar to say what it was.** A raw input has
  no sidecar of its own; its digest lives in its consumer's. A change
  to it is seen and named, but the recorded bytes are gone and cannot
  be rerun. An absolute raw input outside the flow directory is read
  in place by the rerun, and one read undeclared, or keyed by its stat
  (`trust='stat'`) and changed with its size and mtime kept, changes
  with nothing to say so.
- **Nondeterminism that agrees this time.** One rerun that matches
  shows the bytes can be made again, not that they always will be: a
  race or an uninitialized read that happened to land the same way
  reads as reproduced.
- **A write through a path no parameter names.** A write to any
  path a parameter names lands in the scratch tree's copy and is
  prevented from reaching the original. A write to a path no
  parameter names (one hardcoded in a python action, say) that exists
  in the flow directory goes through the scratch tree's link into the
  original. gb repro names that change afterwards and exits 1; it
  cannot prevent it.
- **A side output is not compared.** A file written through a
  parameter has no sidecar, so the rerun's copy is named in the
  report and not held to anything; only what a downstream task makes
  of it is.
- **A write that leaves a file as it was.** A write through a link
  that keeps a file's bytes, size, inode, and time (its own bytes
  again, in the second of its whole-second time) changes nothing a
  later read can see, and no comparison of the file can tell it, so
  it is not named. The watch takes a filesystem's clock to be within
  a second of the machine's: on one further behind, a rewrite at the
  same size in the second of a file's time can go unnamed. It also
  takes a time with a fraction of a second to come from a clock that
  steps finer than the gap between two writes: on a filesystem that
  steps coarser (exFAT keeps 10 ms), the rerun's rewrite at the same
  size of a file last written in the same 10 ms can go unnamed.
- **What the key leaves out.** The environment beyond the allowlist,
  the libraries a tool links, the machine: a repro on the machine that
  made the record proves less than one on another.

## Amended 2026-12-03 11:20 MST: whole-second file times (issue #221)

Ruled on #221, 2026-12-03 07:29 MST: on a filesystem that keeps whole
seconds, the watch must name a write the rerun makes into the flow
directory in the second of a file's time; it named none, since size,
time, and inode were all it compared, and the side-output line left
out copies the rerun wrote in their originals' second. The census now
holds a file whose time a later write could still share by its
content too (`_census` and `_content` in `python/gabbro/flow/repro.py`),
and a copy of a side output whose time could be shared is given one
no later write can share (`_unshared`). Neither waits for the clock,
and nothing changes where times have a fraction of a second; on a
filesystem that keeps whole seconds the census reads each file whose
time is within two seconds of the clock twice, before the rerun and
after it, and writes nothing there. The one
write no comparison can tell, a file's own bytes again in the second
of its time, is stated under "What gb repro cannot prove", with the
window a time with a fraction of a second leaves where the clock
steps coarser than the writes. The `whole` case of
`tests/flow/test_repro.py` simulates whole-second times on any
filesystem and fails without the change; its `slow` case, a rerun
that outlasts the two seconds, fails unless the census after the
rerun holds by content the files the census before it held.

## Amended 2026-12-24 11:57 MST: across machines (ADR 0083)

The maintainer's ruling on issue #685. The comparison above is the
promise on the machine and the build that made the record. Every
sidecar records the machine, out of the key, and on another machine
`gb repro` reruns each stage from the recorded bytes of its inputs and
holds its output to the comparison its tool declares (`exact`, a
tolerance, or one of its own for decisions). An output that differs
where the machine differs is reported as such, not as nondeterminism.
Until that work is merged, `gb repro` behaves as written above.
ADR 0083 has the reasons and the parts.

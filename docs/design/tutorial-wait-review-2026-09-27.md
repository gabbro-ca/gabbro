# Review of `fix/tutorial-wait` (gabbro, commit `7f9d91f`)

Updated 2026-09-27 11:16 MDT

Read-only review, nothing committed, pushed or edited. Branch
`fix/tutorial-wait` at `7f9d91f`, based on `origin/main` `ab8430d`;
`10fb0f6` only records it in `HISTORY.md`. Reviewed on the maintainer's
mac from a throwaway worktree of the branch, since Wendian is not
reachable from here. No Madagascar source, selfdoc, wiki or program was
read or run.

**Verdict: merge with changes.** The hang is real and the fix removes
it, but the two guide pages adopt the one wait pattern the engine
documents as wrong, and the tutorial's loop carries a shell defect that
bites the reader rather than the tutorial.

## F1, high. `docs/guide/provenance.md:270` uses the `squeue -j` form the engine forbids

Three places in the tree say so: `python/gabbro/flow/slurm.py:216-217`
("the queue is read per user, never per id: squeue rejects a whole
request when one id has aged out of the controller"),
`docs/adr/0012-srun-and-reporting.md:29`, and
`docs/phase-4-review.md:175`.

Failure scenario: `raw` finishes, `smooth` runs on for minutes, `raw`
passes the site's `MinJobAge` (300 s by default) and leaves the
controller. `squeue -h -j "159,160"` then rejects the whole request,
prints nothing and exits nonzero; `2>/dev/null` hides the message and
`pipefail` turns it into a false "the queue is empty". The loop exits
with `smooth` still running, `gb plan` absorbs a partial set, and the
page's own `expect: 0 of 2 task(s) would run` at `:281` is what fails.

Fix, which keeps the held `sidecar(s) amended from sacct` expect at
`:309` intact because it never calls `gb status`:

```sh
while squeue -h -r -u "$USER" -o '%i' | grep -qE "^(${ids//,/|})$"; do sleep 5; done
```

## F2, medium. `docs/guide/resources-and-executors.md:340`, the same form with one id

An aged-out single id means the job has finished, so the early exit is
mostly harmless, but it is the same rule violation, and `2>/dev/null`
still converts a real failure (a `slurmctld` restart, a bad `$id`) into
a silent pass. Fix:

```sh
while squeue -h -r -u "$USER" -o '%i' | grep -qx "$id"; do sleep 2; done
```

## F3, medium. The three `gb status | grep -q` loops exit at once for a flow big enough to fill a pipe

`docs/tutorials/03-same-flow-on-slurm.md:133,282,319`. `grep -q` exits
at its first match, the upstream dies of a broken pipe, and under `bash
-e -o pipefail` (`tests/docs/run_tutorials.py:399`) the pipeline is
nonzero, so the loop body never runs. `python/gabbro/flow/cli.py`
installs no SIGPIPE handler, unlike `python/gabbro/io/info.py:42`, so
the reader also gets a `BrokenPipeError` traceback on stderr.

Reproduced here: multi-line output over the 64 KB pipe buffer gives
`iterations=0`. At about 65 bytes per row the threshold is roughly 1000
tasks, so the tutorial's own 3 and 9 tasks are safe and so is ci, but a
tutorial invites the reader to copy the loop into a flow with an `f.map`
over a few thousand files.

Fix, one word: drop `-q` and test for emptiness, so grep drains its
input.

```sh
while [ -n "$(gb status | grep -E '^(pending|running) ')" ]; do sleep 5; done
```

## F4, medium-low. The pattern is narrower than the engine's own notion of a live job

`LIVE_STATES` (`python/gabbro/flow/slurm.py:269-270`) includes
`COMPLETING` and `RESIZING`; `_status_rows`
(`python/gabbro/flow/cli.py:374-394`) maps neither, so a task whose
record is not yet absorbed while its job is completing prints `unknown`,
and the loop exits early. On BeeGFS, where this tutorial actually runs,
a slow epilog is ordinary, and the block's `3 done` then reads `2 done,
1 unknown`.

Adding `unknown` to the pattern is not the fix: a genuinely unknown task
would hang forever, which is the bug being fixed. State the limitation
in prose instead, that the loop stops when nothing is pending or
running and any other state is a question for `gb why`.

## F5, low. The trimmed output blocks are unchecked, and one of them asserts an absence

The three trimmed blocks are `<!-- output -->`, which the runner shows
and does not hold (`tests/docs/run_tutorials.py:41-45`), so nothing in
ci protects the trims. They match the Wendian transcript, but the
amendment count depends on when `sacct` first has data: if the last
job's row lands after the loop exits, the reader's `gb status` does
print `1 sidecar(s) amended from sacct`, and the block now asserts its
absence. One clause in the prose covers it.

## On the two waiting styles

The split is justified by exactly one thing, the held expect at
`provenance.md:309`, which forbids a `gb status` wait on that page. With
F1 and F2 applied, all three pages wait on the queue filtered to their
own jobs, the split disappears, F3 and F4 disappear with it, and the
three sidecar lines come back into the tutorial's blocks. That is the
end state to merge. If the `gb status` wait stays in the tutorial for
teaching reasons, F3 and F4 must be fixed in place.

## The old loop, and coverage

No old loop is left: `git grep 'squeue -h -u'` is clean on the branch.
Lines 108 and 228 of the tutorial still show `squeue -u "$USER"` as a
display of the queue, which is correct there.

`STUB_SQUEUE` (`tests/docs/run_tutorials.py:321-323`) prints nothing and
ignores its arguments, and the stub runs each job to completion inside
`sbatch`, so under ci every one of these loops exits on its first
iteration. Ci cannot catch a regression in any of the three lines, nor a
malformed `-j` list. The Wendian run is the only real coverage, and
`resources-and-executors.md` has none at all, since its example submits
to a partition that exists only on the ci cluster.

## What was run, and what was not

The ci-style check on the branch, in a worktree of it, against this
machine's `build-make`:

```
python3 -B tests/docs/run_tutorials.py --build <mac>/build-make \
    02-first-flow.md 03-same-flow-on-slurm.md provenance.md \
    resources-and-executors.md
```

141 checks, 24 failed. All 24 are this machine's stale binaries, not the
branch: every one is `gb: no tool named 'repro'`, and `main` at `ab8430d`
fails identically, the same 24 checks with line numbers one lower. The
141 total is therefore confirmed, and the branch adds no new failure.

F3 was reproduced directly under `bash -e -o pipefail`. F1, F2 and F4
are by reading the code and the ADR. F1's `squeue -j` rejection is
asserted by three documents in the tree and could not be exercised
without a scheduler; confirming it on Wendian is one command:
`squeue -h -j <a purged id>,<a running id>`.

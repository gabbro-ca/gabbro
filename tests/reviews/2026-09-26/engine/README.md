# Engine and concurrency: findings (sub-review A, completed by the reconciler)

Updated 2026-09-26 02:40 MDT

Worktree <gabbro root> at 5d49867. Scripts under ,
each taking the worktree root as its first argument, exit 1 when the
defect is present. The sub-reviewer wrote e01 to e19 and was stopped
before writing this file; the reconciler ran every script, read the
five most consequential, wrote e20 to e28, and wrote this record.
The worktree is clean (git status --short is empty); e20 patches
copies of the python tree, never the tree itself.

## Findings

E1. VERIFIED. A module-level dict or list of functions makes the key
differ on every process (perpetual rebuild). graph.py:97 (_PLAIN
includes dict and list), :146-147 (repr folded into the digest);
the repr of a function carries its address. e01: dict of functions,
key process A e655232baf6f, process B 25e416e6fd67. Consequence:
a flow with a dispatch table rebuilds every task on every gb run,
and gb why says the tool changed. Fix: fold containers by walking
their values (functions followed, plain values repr'd), never by
repr of a container holding a non-plain value.

E2. VERIFIED. A set or frozenset constant, and a set-valued action
param, key differently under each hash seed (perpetual rebuild).
graph.py:97, :147; keys.py:103 (json.dumps default=str). e02:
frozenset constant PYTHONHASHSEED=1 a35a171534af, =2 cba63038252a;
set-valued param 8444ff57207e versus 306ae1ead651. Fix: sort
sets before folding; refuse unorderable containers at plan time.

E3. VERIFIED. A callable class instance as the action, and a bound
method reading self attributes: an attribute set in __init__ edited,
or a method it calls edited, leaves the key unchanged (false
negative). graph.py:515 (a bound method loses its instance),
:517 (an instance is keyed by its class). e03: self.k 3 -> 4,
output still '3', key unchanged. Fix: fold the instance's __dict__
(plain values) and follow its methods; refuse an instance whose
state is not plain.

E4. VERIFIED. A constant reached through a module attribute
(steps.SCALE) is not folded; a bare global constant is. graph.py:
142-145 (a module's attributes are followed only when they are
functions or classes). e04: steps.SCALE 3 -> 4, output '3', key
unchanged. Fix: fold plain module attributes the same way as bare
globals.

E5. VERIFIED. A numpy array, a dataclass instance, and a set constant
a helper reads are silently ignored by the identity walk (false
negative). graph.py:97, :146. e05: numpy array edited, output '6.0',
key unchanged; dataclass and set the same. The docstring says only
plain constants are hashed; the consequence is a documented false
negative on the commonest non-plain constant a geophysicist writes
(a numpy array of weights). Fix: fold ndarray by tobytes plus dtype
and shape, dataclasses by fields, sets sorted; refuse the rest at
plan time so the user learns the limit before it bites.

E6. VERIFIED. With functools.wraps, editing the decorator body does
not move the key; inspect.getsource follows __wrapped__ and the walk
never hashes the wrapper's own code. graph.py:494-560 (getsource on
the wrapper). e06: decorator body v1 -> v2, output 'body post-v1',
key unchanged; without wraps the key moves. Fix: hash the wrapper's
own source via its __code__ (co_filename, co_firstlineno) before
unwrapping, and follow __wrapped__ as a reached function.

E7. VERIFIED. A function's __defaults__ are not hashed: a default
bound from a global, and a comprehension lambda bound with k=k,
keep their key when the bound value changes. graph.py:494-560.
e07: default bound from a global 3 -> 4, output '3', key unchanged.
Fix: fold __defaults__ and __kwdefaults__ as plain values.

E8. VERIFIED. A helper outside the flow file's directory tree (a
sibling lib/ shared by two flows) is not followed: editing it moves
neither flow's key. graph.py:554. e08: lib/sibhelp.py edited, keys
unchanged in both flows. This is the documented boundary; it is a
false negative for the layout the docs recommend for shared code.
Fix: follow any file that is not under an installed package or the
gabbro package itself (site-packages test), instead of a tree test
anchored at the flow file.

E9. VERIFIED. The flow file itself bypasses __pycache__ (the
2026-09-25 fix) but a helper module imported by it does not:
steps.py rewritten at the same size within the same second runs the
stale bytecode and plans up to date. cli.py:64-99 (the bypass covers
the flow file only). e09: steps.py is v2, out.txt holds v1, gb plan
0 of 1 would run. Already noted as residual in the triage (2.2
NOTE); now reproduced against the shipped code. Fix: run the flow
with sys.dont_write_bytecode and PYTHONDONTWRITEBYTECODE for the
flow's own tree, or key helpers by file digest.

E10. VERIFIED. An action-backed task's numpy array parameter longer
than numpy's print threshold is keyed by its abbreviated str; a
2000-element array with one element changed keeps its key (false
negative). keys.py:103 (json.dumps default=str). e10. Fix: a
canonical encoder for params: ndarray by tobytes, sets sorted,
unknown objects refused.

E11. VERIFIED. A dict param with mixed int and str keys crashes gb
plan with a bare TypeError from json.dumps(sort_keys=True).
keys.py:103. e11. Fix: the same canonical encoder, and a FlowError.

E12. VERIFIED. An object-valued param (a plain class instance) is
keyed by its default repr, which carries an address: a different key
per process (perpetual rebuild). keys.py:103. e12. Fix: as E10.

E13. VERIFIED. A trusted input (f.fetch default) replaced on disk and
a task submitted under sbatch: the driver keys with the digest it
recorded at first sight (tier trust, never re-read), the worker keys
from a private empty cache that reads the file (slurm.py:546, :598),
the pending record lands under the worker's key, the driver never
matches it, and every gb run --executor slurm resubmits the task
until --verify=hash. e13: after the worker ran, gb plan says run t,
input raw.txt changed; submissions so far 2; second gb run submits
again; plan --verify=hash 0 of 1. Consequence: unbounded cluster
resubmission of a task whose output is correct. Fix: the worker
should carry the driver's input digests in its job (write them into
the manifest or the script) rather than recompute them, or the
driver should absorb a record whose parts differ only in a trusted
input's digest and refresh its fingerprint row.

E14. VERIFIED. gb orphans --remove deletes the binary of a header
moved to another directory. The C writer records an absolute in=,
so the moved header reads its binary (gbattr rc 0 before); datapath
looks for a claimant only in the directory the mirror inverts to
(datapath.py:172, _claimant at :104) and classifies the binary
orphan; --remove deletes it and gbattr then fails. e14. This is the
4.1 data-loss route one directory over, and the ADR 0013 amendment
documents it as intended. It is not defensible: mv to a
subdirectory is the same user action as mv within one. Fix: before
removing, index every header's in= under the flow tree (or refuse
--remove without a --root-of-headers walk), or require the binary's
mtime to predate the header's disappearance and print what would be
deleted with a --yes gate.

E15. VERIFIED. datapath._in_value parses only a line that starts
with in= and strips double quotes only (datapath.py:99-100), while
the library reads in= anywhere on a line and single-quoted (both
gbattr rc 0). A header with in= mid-line reports unreadable; one
with single-quoted in= reports detached, and --remove deletes its
live binary. e15. Fix: share cache.rsf_binary's parser.

E16. VERIFIED. Two tasks with different names and the same output are
accepted (graph.py:245 keeps the last in by_out; _declare checks the
name only). Under --jobs 2 both run at once; the file holds
whichever finished last; both records vouch for it; gb plan reports
0 of 2 would run while one task's output is not on disk. e16. Fix:
refuse a second task naming an existing output at add time.

E17. VERIFIED. gb why on a target whose upstream task name contains a
space crashes with KeyError: 'my' (graph.py:707 splits the reason
text on whitespace to recover the producer's name). Task names come
from output stems, so 'my file.rsf' is enough. e17. Fix: carry the
producer's name beside the reason instead of parsing prose.

E18. VERIFIED. Two gb runs racing on a lock left by a dead pid both
end up holding the flow: each reads the dead holder, each unlinks
(the second removes the first's fresh lock, lock.py:97), each links
its own. e18 widens the window with a sleep inside _dead and patches
nothing else: 2 holders. Consequence: the one-run-per-flow guarantee
fails exactly on the recovery path. Fix: take over by renaming the
stale lock to a unique name first (rename is atomic and fails for
the loser), or by O_EXCL on a lock whose content names the dead pid
and link(2) of a fresh temp over a compare-and-swap.

E19. VERIFIED. gb plan writes files: a fresh plan creates cache.db and
inserts fingerprint rows (cache.py:260) and consumes pending records
(graph.py:665, cache.py:343-354). The phase 4 rule (docs/phase-4-
handoff.md sect. 4) says gb plan never writes a file; the triage's
2.10 covers the lock, not this. e19. Fix: either amend the rule to
name the cache as the exception, or give plan a read-only absorb.

E20. VERIFIED. Three of the four adversarial scenarios added for the
2026-09-25 fixes pass against a broken variant of the fix they exist
to hold. e20 patches a copy of the engine and runs run_adversarial:
a18 passes with HDR_MAX at 1 << 17 (its header is 96 KB,
adversarial.py:603-606, not near GB_HDR_MAX); a15 passes when
_record recomputes the parts after the run without cache.forget()
(the memo masks the recompute; with forget() it fails as it should),
so a15 cannot see a worker-side recompute at all; a16 passes when
_action_identity does not follow what the callable reaches (a16
edits the action body only, so the reaching half of fix 2.2 is
untested). a17 catches trust beating hash. Fix: a18's header at
GB_HDR_MAX minus a line; an a15b that swaps the binary from a
separate process with a fresh cache; an a16b that edits a helper.

E21. Well built. The sbatch worker keys before executing: the action
rewrites its own input after reading it, and the pending record
carries the pre-run key (e21).

E22. Well built. A worker killed mid-write leaves a partial output
and no record; the next plan rebuilds; the requeued worker overwrites
and records (e22).

E25. VERIFIED. The worker re-executes the flow file, so f.fetch's
glob is expanded again on the compute node (slurm.py:546); a raw
file that appears between submit and run shifts every f.map index
and the worker for element 1 reads a different file than the driver
planned. e25: driver planned cp-1 from raw/c.txt, the worker wrote
out/1.txt = 'shot b'. Consequence: the executed computation is not
the planned one; the record is self-consistent so nothing is stale,
but the queued jobs compute a different map than gb plan showed and
the last element is never submitted. Fix: pin the planned inputs in
the job (manifest carries task name plus input paths) and refuse in
the worker when the reloaded task's inputs differ.

E28. VERIFIED, minor. An exception raised by a python action reaches
the user as a bare traceback (cli.py:210 catches FlowError and
ProcError only); the pool's stop-on-first-error behaviour itself is
correct: c recorded, b never written, exit 1 (e28).

## SUSPECTED, by reading

E23. Two workers with the same key (a duplicate-key flow, triage 2.6,
or a resubmission, 2.7) write the same temp name
.gabbro/pending/.<key>.tmp (slurm.py:623) concurrently; interleaved
writes leave invalid json, which absorb_pending unlinks (cache.py:
343), so both completions are lost and the task reruns. Not
reproduced: the race needs two workers finishing within the same
write.

E24. A cancelled producer under afterok: --kill-on-invalid-dep=yes
reaps the dependents, none writes a record, and the next plan
resubmits producer and dependents (correct by reading of
slurm.py:296-325 and graph.plan). gb status reports the dependent as
failed (DependencyNeverSatisfied) only while squeue still lists it;
after the reap it reads unknown. Not modelled by the stub; a real
scheduler is needed.

E26. Array throttling: --array=0-N%K is emitted correctly
(slurm.py:449-451); the throttle is per chunk, so a 3000-element map
runs up to 3K at once, not K. Minor, by reading.

E27. lineage._history splits a history line at the first ' < ', so a
parameter value containing ' < ' (math expr="a < b") is read as the
input list (lineage.py:74). By reading.

## Coverage of the brief

Checked and correct: closure values folded (a16 passes and the
closure cases in e06/e07 move the key where the closure holds the
edited function); a bare global plain constant edited moves the key;
a helper in the same file and in a subdirectory of the flow's tree
is followed; the pending record is written by atomic rename and the
absorb glob skips the dot-prefixed temp; a partial submit failure
cancels what was queued (existing test, slurm.py:302-305); the
worker keys before the run (e21); mid-write kill and requeue (e22);
the pool drains in-flight work and exits nonzero on a failure (e28).
Not assessed: SrunExecutor beyond reading; two drivers in one
workdir (triage 2.7); viz.py.

## Could not assess

A real scheduler (afterok on a cancelled array, requeue on
NODE_FAIL, MaxArraySize), a shared filesystem (sqlite WAL with two
hosts, mtime resolution on NFS and BeeGFS), the srun executor under
an allocation.

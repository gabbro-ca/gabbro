# The external review of 2026-09-25: triage, rulings, and what landed

Updated 2026-09-25 20:40 MDT

The review is `~/gabbro_critic_reviews/gabbro_review_2026-09-25.md`
(594 lines, off-repo; three sub-reviewers; gabbro at `eac8dbc`,
gabbro-passive at `487408f`; no Madagascar source, selfdoc or binary
consulted). This file is its record in the tree: every finding by
the review's own number, what was verified against the code, what
was ruled, what landed on branch `critic-review`, and what is
queued. Keep the numbering; the review is the reference.

Verification here means the cited lines were read and the claim
matched the code. The review's numeric reproductions (the pi/4 bias
table, the endian collision, the ASAN stack overflow) were not
rerun; each cites a line, and the code at that line does what the
review says.

## Status vocabulary

| status | meaning |
|---|---|
| LANDED | fixed on `critic-review`, with the test named |
| RULED | the maintainer ruled on 2026-09-25; the ruling is recorded where named |
| PENDING | needs a ruling the agent cannot make |
| BATCH 2 | passive numerics, the next work session (sect. 3 below) |
| BATCH 3 | C, I/O boundary, CLI, docs, gates (sect. 4 and 5 below) |
| NOTE | recorded; no action proposed, with the reason |

## 1. Foundational

| # | finding | status | record |
|---|---|---|---|
| 1.1 | the clean room binds the agent, not the author; no maintainer attestation | RULED, attestation SIGNED 2026-09-25 | audit rule 4 (`cwp-cteam-audit.md`): a self-authored `M*.c` is clean and may be read; unpublished ones are the maintainer's and put to gabbro, prior projects cited only where necessary. `docs/design/maintainer-attestation.md` is drafted for his signature; its sect. 1 bracketed sentence is his to confirm. Ownership stays with counsel (sect. 3 there). |
| 1.1 | hvsr provenance headers name a document never fetched | BATCH 3 (gabbro-passive) | the header should name the maintainer's programs read under rule 4 |
| 1.1 | the `cullenyoung/` reading ruled no incident | NOTE | stands as recorded; the review disputes the framing, not the facts |
| 1.2 | ADR 0008's trigger rewritten each time it fired | RULED: keep the bespoke core; triggers rewritten | ADR 0008 "Reopened, 2026-09-25": the record is broken, the ADR reopens on its own terms; recommendation written, ruling for the maintainers |
| 1.3 | phase 7 exit signed against superseded wording; evidence off-repo; amplitude constant unpinned | RULED and LANDED: `docs/phase-7-review.md` rewritten to the amended clause with a dated correction; `docs/phase-7-evidence.md` commits the hashed summary; the constant was pinned at 3.1e-5 by the full run | see the note below this table |
| 1.4 | `make test` does not run the reference suite | BATCH 3 | a `make check` umbrella, or `test:` gaining `reference:`; the Makefile's headline target should be the gate the prompt names |
| 1.4 | `pytest tests/flow` collects nothing, exit 5 | BATCH 3 | a one-line `conftest.py` or README sentence; the suites are stdlib runners by design |
| 1.4 | `test_threads` cannot fail under clang without libomp | NOTE | the gcc ci leg is where the contract is tested; a skip message on the clang build is BATCH 3 |
| 1.4 | T7's `try/except ImportError` reads as 0 failed | BATCH 3 | print "skipped" and count it |
| 1.4 | fixtures leave out drift, Bessel physics, dead traces, zero bins | BATCH 2 | the fixtures gap is the passive batch's test design |

**On 1.3, in plain terms.** The phase 7 exit clause in `PLAN.md`
sect. 8 originally read "on an open continuous dataset". On
2026-09-17 the plan review amended it to "a real continuous array
dataset", because the WA DNR data is not open today (its DOI is due
in October 2026). `docs/phase-7-review.md` then marked the exit met
by quoting the *old* wording and arguing the data will be open, and
called the amendment "not needed" although it had already been
applied. The review's point is that the closure document and the
plan disagree about which sentence was satisfied, and that the
evidence for it (the run packet in `~/CODE/gabbro_wa_timing`, the
comparison against `ZZ9.rsf`, the amplitude constant of order 1e-6)
is committed nowhere, so nobody can check it. Two ways to settle
it: (a) rewrite the phase 7 review to quote the amended clause and
commit a summary of the evidence with hashes; or (b) leave the
review as signed and add a dated note saying the exit was judged
on the amended clause and the evidence is off-repo by design. The maintainer picked (a) on 2026-09-25, and it landed the same evening.

## 2. The rebuild model

| # | finding | status | record |
|---|---|---|---|
| 2.1 | the task key is computed after the task runs | LANDED | `graph._decide` returns the parts with the verdict; `_record` stores those, never recomputes; the sbatch worker keys before it executes. Adversarial **a15**. |
| 2.2 | an action task has no code identity | LANDED (rule narrowed, see below) | `graph._action_identity`: the callable's source, its closure values, and everything it reaches by name in the flow's own code tree (functions, classes, plain constants), recursively; installed packages and gabbro are not followed. Adversarial **a16**. |
| 2.2 | `__pycache__` validated by mtime+size runs stale helper bytecode | NOTE, residual | above the engine. With 2.2 landed the *key* sees the edit, so the run is no longer silently up to date; the stale bytecode can still execute once if the edit preserved size and second. `load_flow` bypasses the cache for the flow file only. A hash-based pyc mode or `-B` for helpers is BATCH 3. |
| 2.3 | `f.fetch` trusts by default and `--verify=hash` does not override | LANDED | `_verify_of`: hash beats trust; a `trust='stat'` input is re-stat'ed (`cache` tier `restat`), never read. Adversarial **a17**; `test_cli` and `test_map` assert the contract. PLAN sect. 6.4 line amended to match. |
| 2.4 | headers over 64 KB classified self-contained | LANDED | `HDR_MAX = 1 << 20` in `cache.py`, `lineage.py`, `datapath.py`, matching `GB_HDR_MAX`. Adversarial **a18**. |
| 2.5 | DAG edges matched by string, not path | BATCH 3 | normalise at `_declare` and `add`; one scenario |
| 2.6 | two tasks with the same computation share one key | BATCH 3 | key on the output too, or refuse at plan time; the a14 patch rejects rather than keys |
| 2.7 | submit-and-exit resubmits a queued DAG; jobs file forgets the first set | BATCH 3 | plan against the queue as well as the cache; append, never overwrite |
| 2.8 | `gb why` says "an input changed" | LANDED | names the input and both digests, and the half (header or binary) that moved |
| 2.9 | `gb lock`, `gb repro`, `gb graph --html` do not exist | NOTE | phase 8 scope (`docs/phase-8-handoff.md` lists `gb repro`); `gb graph` can never be a verb under ADR 0010, the handoff should say `gb plan --html` or similar |
| 2.10 | MaxArraySize constant; logs by name; unquoted `#SBATCH`; reporting verbs write WAL without the lock; fixed `/tmp` paths | BATCH 3 | five small items |

**Why 2.2 is narrower than "source plus module file".** The agreed
mechanism was the callable's source plus a hash of its module file.
Built that way, every edit to a flow file rebuilt every action task
in it, which `tests/flow/test_slurm.py` caught at once (its "perturb
b, a and d stay" case). The rule that landed keys on what the
callable can actually reach: its own text, its closure, and the
functions, classes and constants it names inside the file's
directory tree, followed recursively. A helper edit or a constant
edit moves the key; an unrelated task's edit does not; a library
upgrade is an environment question, covered by `engine_version` and
the tool binaries. The same-file case the review raised is covered
(a helper beside the action is reached by name).

## 3. Numerics and geophysics (all BATCH 2 unless marked)

| # | finding | status | note |
|---|---|---|---|
| 3.1 | tier 1 omits the far-field pi/4; picks biased high by about 1/(8 r/lambda) | BATCH 2 | add the term to `pair_image`; the reference fixture must not share the omission |
| 3.2 | tier 1 returns a confident wrong curve from a pair with no causal signal; `qout` is one for noise | BATCH 2 | transform both branches or fold them; replace `qout` with a measure that is not one for noise |
| 3.3 | `raytomo` clamps slowness silently; defaults regularise nothing; L-curve sweep never reaches the flagship's corner | BATCH 2 | say so on stderr and in `hitsout`; ship a sweep that brackets `wa_dnr.json`'s 1e2 to 1e7; the Fresnel caveat D1 ordered into the tool.toml is missing |
| 3.4 | `bandpass` and `filter` are circular | BATCH 2 | pad to the next length, or say so where the user meets it |
| 3.5 | `xcorr norm=decon\|coherency` writes NaN at a zero-power bin | BATCH 2 (gabbro-passive) | the sibling `ellipticity` already handles it |
| 3.6 | `ellipticity` accepts a `norm=coherency` volume and reports H/V = 1 | BATCH 2 (gabbro-passive) | read `xcorr_norm` |
| 3.7 | `norm=coherency` is per-window whitening, not Prieto's coherency | BATCH 2 (gabbro-passive) | rename or re-derive; the spec's own sentence describes what is built |
| 3.8 | `eventmask` under D8: no ramp in the windows it exists for; spec and code disagree | BATCH 2 | settle D8 in the spec first |
| 3.9 | `detrend` leaves an end ramp under default smoothing; a test comment claims a check that does not exist | BATCH 2 | |
| 3.10 | `dispersion` ignores the time origin; `side=` is read as the lag branch | BATCH 2 | |
| 3.11 | `xcorr` is a circular correlation and nothing says so; even-length lag axis drops a sample | BATCH 2 (gabbro-passive) | |
| 3.12 | `resamp` no anti-alias; `stack` divides by dead traces; `rotate=y` handedness unpinned; `hvsr combine=nakamura` misdocumented; parity note; `add` shape-only; `winselect lta=` asymmetric | BATCH 2 / 3 | small each |
| 3.12 | tautological references (a numpy transcription of the C loop) | BATCH 2 | the list is in the review; the independent ones are named too |

## 4. C, I/O boundary, CLI

| # | finding | status | note |
|---|---|---|---|
| 4.1 | `gb orphans --remove` deletes a renamed header's binary | LANDED | `datapath.scan` consults headers beside the inverted path; `renamed` is reported and never removed. `test_recovery` covers the `mv` route. ADR 0013 amended. |
| 4.2 | `dd`, `cp`, `noise`, `mask` treat a short pipe as success | BATCH 3 | `clip` has the right pattern |
| 4.3 | SU reader misreads big-endian files at `ns=2048` | BATCH 3 | the tie rule needs a second signal |
| 4.4 | `gbexpr` recurses without bound | BATCH 3 | a depth cap |
| 4.5 | a newline or the packed separator in a string parameter corrupts the header | BATCH 3 | refuse before writing |
| 4.6 | float to int undefined out of range; arm64 and x86 differ | BATCH 3 | saturate explicitly |
| 4.7 | `hvsr` STA/LTA keeps NaN and Inf | BATCH 3 (gabbro-passive) | |
| 4.8 | a write failure leaves a well-formed truncated output; header written twice | BATCH 3 | |
| 4.9 | header divergences between the C and python readers | BATCH 3, one ruling | which side changes for `esize` versus `data_format` is the maintainer's; the rest are bugs |
| 4.10 | booleans by first character; `help=` as a param; `--pack y >`; ints and floats accepting `inf`/`nan`; O(keys^2) parse; `pad` overflow; int64 shape overflow on pipe input; Konno-Ohmachi O(n^2) | BATCH 3 | |

## 5. Claims versus code and the gates

| # | finding | status | note |
|---|---|---|---|
| 5 | gates are string checks described as more; PLAN 7.4 gates 1 and 3 missing; gabbro-passive's `check_third_party` fails and is not in ci | BATCH 3 | |
| 5 | `PROVENANCE.md` has no `seislib` or `pickdisp` entry | BATCH 3 | |
| 5 | the "third independent implementation" is loaded only under `--rsf-io`, which the Makefile never passes | BATCH 3 | say so when absent |
| 5 | binaries and wheels omit licence texts; `setuptools` pins contradict | BATCH 3 | |
| 5 | DCO on merges and six commits; the AI co-author trailer has no policy | PENDING | policy is the maintainers' |
| 5 | three documents disagree on m8r `--help` | PENDING | |
| 5 | documented behaviour the code lacks (ADR 0007 platforms, ADR 0006 history line, ADR 0013 `myhome`, README counts, `GB_VERSION` 0.0.0, IBM subnormals) | BATCH 3 | |
| 5 | CUDA float32 accumulation may drift past the gate at production counts | BATCH 2 | test the gate at 1e5 windows on Wendian |

## 6. What the review got right about the build, kept

Sect. 8 of the review lists what it found well built. Nothing there
is disputed. Sect. 7 lists what it could not assess (CUDA, SLURM,
network filesystems, the off-repo phase 7 packet); the phase 7
packet is the 1.3 question above.

## 7. Batch plan

1. **Batch 1, this branch.** 2.1, 2.2, 2.3, 2.4, 2.8, 4.1; ADR 0008
   reopened; audit rule 4; the attestation draft. Every flow suite
   green, `mutant-never` fails all 18 adversarial scenarios.
2. **Batch 2, passive.** Sect. 3 in the order 3.1, 3.2, 3.3, 3.5,
   3.6, then the rest; the phase 7 velocity map is re-derived after
   it. gabbro-passive work in `~/CODE/gabbro-passive-a`.
3. **Batch 3, hygiene.** Sect. 4 and 5, plus 2.5 to 2.7 and 2.10,
   plus the 1.4 items.

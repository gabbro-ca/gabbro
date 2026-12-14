# ADR 0032: The chunked store is Zarr v3, not HDF5

**Status:** accepted
**Date:** 2026-07-09 (the plan's recommendation), 2026-09-07 (built), 2026-09-08 (approved at the phase 6 gate)
**Deciders:** not recorded as a ruling on `PLAN.md` sect. 11 item 5; the plan named Zarr v3 in its phase 6 entry, and aaronjgirard approved the phase 6 gate that built it
**Related:** `PLAN.md` sect. 4.4, sect. 8 (phase 6) and sect. 11
item 5, `docs/specs/chunkstore-v1.md`,
`docs/design/dependency-policy.md` (Zarr v3),
`docs/phase-6-review.md` sect. 3.5 and 8

Updated 2026-12-14 00:14 MST

Backfilled on 2026-09-26 from `PLAN.md` sect. 4.4, the phase 6
entry of `PLAN.md` sect. 8, and `docs/phase-6-review.md`. `PLAN.md`
sect. 7.5.4 names "the Zarr-vs-HDF5 choice" as one that must have an
ADR.

## Context

RSF's flat binary "is excellent for pipes and terrible for: random
chunk access, compression, cloud object stores, and concurrent
writes from a SLURM array" (`PLAN.md` sect. 4.4). The plan called for
a second backend behind a `Store` interface, named two candidates,
"Zarr v3 (MIT) or HDF5 (BSD-3 via h5py)", and listed the choice among
the decisions the human must make (sect. 11 item 5).

## Decision

Zarr v3. The reasoning on record is the plan's one sentence:
"Recommendation: Zarr v3. HDF5's parallel story requires MPI-IO and
its C library is a maintenance burden."

The plan's phase 6 entry named "`ChunkStore` on Zarr v3" from its
first draft (2026-07-09). Phase 6 built it on 2026-09-07 as one Zarr
v3 array per cube through zarr-python 3 (`docs/specs/chunkstore-v1.md`),
and the maintainer approved the gate on 2026-09-08.

We found no record that HDF5 was re-examined after the plan was
written, or that sect. 11 item 5 was answered as a question in its
own right. The decision was taken by building what the plan named,
and the recorded reasoning is thin.

## Consequences

- zarr-python 3 (MIT) is an optional extra, imported only by
  `io/zarr_store.py`, so the core works without it.
- The store holds what RSF cannot (64-bit integers), which is where
  the SEG-Y sample formats the RSF conversion refuses go. RSF does
  hold float64 (`native_double`, `docs/specs/rsf-v1.md`); which tools
  take it, and in what order, is the addendum below (2026-12-03).
- There is no HDF5 reader or writer. HDF5-based formats, such as the
  vendor DAS formats `docs/design/ecosystem-interop.md` mentions,
  reach gabbro, if at all, through other libraries.
- Pipes still force RSF (`PLAN.md` sect. 4.4).

## Addendum (2026-12-03 03:45 MST): float64 through the tools, the order

The consequence above said float64 is something "RSF cannot" hold.
The format can: `native_double` is in `docs/specs/rsf-v1.md`, and
`dd` converts to and from it. What could not was the tools: 41 of the
44 tool pages the issue lists, and `math`, refused double ("float
data only; run dd first"); the other three, `backproject`, `pairasym`
and `srclocate`, already read it (their pages say so since issue
#130) and write float32. So float64 work was narrowed to float32 at
the first tool of a chain (issue #195, raised in the outside review
of 2026-12-01 as part of #187). The maintainer ruled on 2026-12-01
12:30 MST that this goes ahead now; the in-memory hypercube type of
#187 waits for the trial of #188 and is not part of it.

The order is recorded here, beside the line it corrects, rather than
in an ADR of its own: it is the same fact (what RSF holds) seen from
the tools, and one number fewer avoids a clash with the ADRs other
streams are writing at the same time.

**The contract of a converted tool.** It reads float32
(`native_float`, `xdr_float`, `ascii_float`) or float64
(`native_double`). Double in gives double out, computed in double
throughout; float in gives float out, the same to the byte as before.
A tool whose output type is its own (`mask` writes int) keeps it. A
tool with two data inputs of different types promotes to double,
since every converted tool computes in double and the promotion
loses nothing; no call that ran before is refused. Anything else is
refused in one line, "float or double data only; run dd first". The
shared reading and writing is `src/cli/gbreal.h` (`gb_real_kind`,
`gb_read_reals`, `gb_write_reals`), so no tool repeats it. Each
converted tool gets a double case in `tests/tools/test_reference.py`
against numpy in float64 at a double tolerance, and a check that its
output is `native_double`.

**Tranche 1: tools that only move, scale or filter samples.** First,
because their float output can be proved unchanged byte for byte.
Most stream a sample or a trace at a time; `sort`, `threshold`,
`mutter`, `envelope`, `filter`, `resamp` and `stretch` hold the whole
input in memory, as they did before.
`math`, `clip`, `gain`, `mask`, `threshold`, `cut`, `mutter`,
`noise`, `sort`, `agc`, `envelope`, `bandpass`, `filter`, `detrend`,
`resamp`, `stretch`.

**Tranche 2: tools that compute in double already and narrow only at
the read and the write.** The change is the read, the write and the
buffers that carry samples between them. In C: `stack`, `histogram`,
`quantile`, `correlate`, `psd`, `deco`, `dix`, `nmo`, `inmo`,
`velan`, `pwd`, `pwsmooth`, `winselect`, `ftan`, `eikonal`,
`ttfield`. In python, whose numpy work is float64 and which narrow
when they write: `pairasym`, `raytomo`, `refrhead`, `srclocate`,
`hypoloc`, `ddreloc`. These were placed from where their arithmetic happens
(float buffers against double accumulators), not from a reading of
every line: a conversion reads its tool first, and a tool found to do
float32 arithmetic on a buffer it has already narrowed moves to
tranche 3.

**Tranche 3: the rest.** `slant`, `beamsteer`, `dispersion`, `dip`
and `backproject` do float32 arithmetic on a buffer they have already
narrowed: `slant` sums each line into its float output, `beamsteer`
with stack=y sums its panels in float, `dispersion` with fnorm=y
divides its float panel by the float maximum of each frequency, `dip`
stores each pass's slope field as float and adds the next pass's step
to the stored value, and `backproject` narrows its envelopes to
float32 before it sums them in float64. Holding those buffers as
double would change their float output, so each needs a double branch
beside its unchanged float path, as `clip` and `sort` have (`dip` and
`backproject` have one since the second pull request, `beamsteer` and
`dispersion` since the third, `slant` and `smooth` since the fourth).
`slant` waited for #322 and `smooth` for #230, which changed their
files, and `rayleigh` for the Kilauea draft #120, which changed
`rayleigh.py`; all three are merged.
The python tools of tranches 2 and 3 also follow the work of #197,
which is rewriting their modules as functions a flow calls;
converting one before that work is merged would conflict with it.
One tool is ruled to stay float32, `fft1` (2026-12-13, below); a
tool whose conversion finds a reason to (a float32 file format it
writes, a table it must match) says so on its page, and that page
closes its part of #195. The tools still float-only when #195 closed,
`deburst`, `eventmask`, `pickpanel`, `zerocross` and `fft1`, are left
to #471.

The first pull request converts tranche 1, `math` (the example the
issue gives) among it. A converted tool's page says it takes float or
double; the others keep their "float data only" line until their own
pull request.

Corrected on review of the first pull request:

- 2026-12-03 04:42 MST: `slant`, `beamsteer` and `dispersion` move
  from tranche 2 to tranche 3, since they narrow inside their
  arithmetic and not only at the read and the write.
- 2026-12-03 04:43 MST: 41 of the issue's 44 pages refused double,
  not 44; three read it already (issue #130).
- 2026-12-03 04:43 MST: tranche 1 is named for what its tools do, not
  as streaming tools; seven of them hold the whole input.
- 2026-12-03 04:44 MST: the first pull request converts all of
  tranche 1, not only `math`.
- 2026-12-03 04:44 MST: the python tools of tranches 2 and 3 follow
  #197.

Corrected on review of the second pull request:

- 2026-12-03 18:58 MST: the second pull request converts tranche 2
  but for `eikonal` and `ttfield`: in C `stack`, `histogram`,
  `quantile`, `correlate`, `psd`, `deco`, `dix`, `nmo`, `inmo`,
  `velan`, `pwd`, `pwsmooth`, `winselect` and `ftan`, and in python
  `backproject`, `pairasym`, `raytomo`, `refrhead` and `srclocate`.
- 2026-12-03 18:58 MST: `dip` moves from tranche 2 to tranche 3,
  since its float path stores each pass's slope field as float and
  reads it back in the next pass, so holding the field as double moves
  its float output. The second pull request converts it the tranche 3
  way, with a double branch beside its unchanged float path.
- 2026-12-03 18:58 MST: `ttfield` waited for the fixes of #227, which
  held its file; they are merged now, and `ttfield` is left for the
  next pull request.
- 2026-12-03 18:58 MST: `eikonal` is left for the next pull request:
  it forms its source spectrum through `tools/ftan/ftan_core.h`,
  which reads a double trace (`ftan_src_spectrum_x`) only from this
  pull request on.

Corrected on review of the third pull request:

- 2026-12-04 20:12 MST: the third pull request converts the rest of tranche 2,
  `eikonal` and `ttfield`, and the python tools `hypoloc` and
  `ddreloc`. `eikonal` computed in double already and narrowed only
  at the read and the store; `hitsout=`, a count, stays float.
  `ttfield` held no float between its read and its write, so its
  march is unchanged and only the edges read and write double.
- 2026-12-04 20:12 MST: `hypoloc` and `ddreloc` move from tranche 3 to tranche 2:
  they read their picks and fields in float64 and computed in
  float64, and only the write narrowed the locations, the residuals
  and `pairsout=` to float32. They did not wait for the Kilauea
  drafts after all, since their conversion leaves `hypocore.py` as it
  was.
- 2026-12-04 20:12 MST: the third pull request converts `beamsteer` and `dispersion`
  the tranche 3 way, each with a double branch beside its unchanged
  float path. `beamsteer` adds each panel value, narrowed, into a
  float panel, so under stack=y its windows are summed in float32.
  `dispersion` narrows each panel value to float and, under fnorm=y,
  divides the float panel in place by its float maximum.
- 2026-12-04 20:12 MST: `backproject` moves from tranche 2 to tranche 3 (ruled by
  Aaron Girard on 2026-12-04), since it narrows its envelopes to
  float32 before summing them in float64. The second pull request
  already converted it with a double branch beside its float path, so
  only the record changes.
- 2026-12-04 20:12 MST: what is left of #195: `slant` waits for #322 and `smooth`
  for #230, each of which changes the tool's file, and `rayleigh` for
  the Kilauea draft #120, which changes `rayleigh.py`. No tool of the
  third pull request was left unconverted, and none was found to have
  a reason to stay float32.

Corrected on review of the fourth pull request:

- 2026-12-13 21:49 MST: the fourth pull request converts the last three tools of
  the issue's list. `slant` and `smooth` go the tranche 3 way, each
  with a double branch beside its unchanged float path: `slant` sums
  each line, narrowed, into a float trace, the forward and `inv=y`
  alike, and `smooth` narrows its samples after each axis and each
  repeat and reads them back for the next.
- 2026-12-13 21:49 MST: `rayleigh` moves from tranche 3 to tranche 2: it read its
  model in float64 and computed in float64, and only the write
  narrowed the curves to float32. A double model now gives double
  curves; `kernelout=` was float64 already.
- 2026-12-13 21:49 MST: nine tools outside the issue's list of 44 pages refused
  double too. Seven of their pages say "Float data only" across a
  line break, which the count of the issue missed (`scale`, `taper`,
  `convolve`, `offgather`, `deburst`, `eventmask`, `pickpanel`), the
  page of `zerocross` gives the type in its input table alone, and
  `fft1` says "Float input only for the forward transform". The
  fourth pull request converts four of them, the ones the tutorial
  and passive chains use most: `scale` keeps float buffers for a float
  input and scales or normalizes a double one in double; `taper` and
  `offgather` go the tranche 3 way (`taper` narrows after each axis,
  so a corner of two tapered axes is multiplied again after a
  narrowing, and `offgather` sums, divides, fills and stacks float
  traces); `convolve` summed in double already, and since it takes
  two data inputs, a double data or filter makes the run double.
  `offgather` reads a double `recs=` as a table of coordinates whose
  type does not set the output's, as `beamsteer` does, and its
  `foldout=`, a count, stays float.
- 2026-12-13 21:49 MST: what is left of #195: no tool of the issue's list.
  `deburst`, `eventmask`, `pickpanel` and `zerocross` still refuse
  double. `fft1`'s forward transform writes `native_complex`, a pair of
  float32, and RSF here holds no complex double, so whether its
  forward takes double and writes complex float, or the format gains
  a complex double, is a choice we haven't clarified yet.
- 2026-12-13 22:20 MST: ruled by Aaron Girard on 2026-12-13 about 22:15 MST:
  `fft1` stays float32, with no code change, and its page says why:
  its forward writes complex float, and RSF holds no complex double,
  so a double input is refused. #195 closes with the fourth pull
  request, its own condition met. `deburst`, `eventmask`, `pickpanel`,
  `zerocross` and `fft1`, the tools still float-only, are left to
  #471.

Changed on the follow-up of #195, issue #471:

- 2026-12-13 23:42 MST (issue #471, decided on the maintainer's rules 2026-12-13):
  `deburst`, `eventmask` and `pickpanel` take double. `deburst` and
  `eventmask` go the tranche 3 way, each with a double branch beside
  its unchanged float path: `deburst`'s float path narrows the trace
  after each pass of `niter=` and reads it back for the next, and
  `eventmask` narrows its mask to float before the mask multiplies the
  samples; its `maskout=` follows the input's type, since the mask
  multiplies them. `pickpanel` is tranche 2: its guided maximum
  compares the panel's float values, which widen exactly, its ridge
  searches a double copy of the panel, and both narrow only where they
  store a pick. A double panel gives a double curve, `qout=`, `refout=`
  and `hwout=`; `gapout=`, a flag, stays float, as `foldout=` and
  `hitsout=` do. A float input of the three gives the same bytes as
  before.
- 2026-12-13 23:42 MST: `zerocross` is not converted, and whether it takes double is a
  choice we haven't clarified yet. Its `out=`, `curvesout=` and
  `gvelout=` are `native_complex`, a pair of float32, the case `fft1`
  was ruled on, and its arithmetic is the maintainer's program's
  binary32 by `docs/specs/crossing-heatmap-v1.md` D1 and D11, so the
  contract above (double in, double out, computed in double) cannot
  hold for it as it holds for the others. It is left on #471 for that
  ruling, with `fft1` ruled to stay float32.
- 2026-12-14 00:14 MST (issue #471, decided on the maintainer's rules 2026-12-13):
  `zerocross` takes double the way that holds for it: a double volume
  is narrowed to float as it is read, by the cast `dd type=float` uses,
  and one line on stderr says so, so its outputs are the bytes of `dd
  type=float` and `zerocross`, and its binary32 arithmetic (D1, D11)
  and complex float outputs are kept; its page says why, as `fft1`'s
  does. `fft1` stays float32, ruled. With this #471 closes: of its
  five tools only `fft1` still refuses double, and its page says why.

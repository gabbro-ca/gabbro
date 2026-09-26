# Fixing gabbro parallelisms: the WA DNR memory and parallelism work

Date: 2026-09-17. Repositories: `gabbro` (core) and `gabbro-passive`
(the ambient-noise siblings). This note records the memory-footprint
and parallelism work done after the WA DNR full run was cancelled,
what each change was, and how it was verified.

## Why

The WA DNR full run (144 stations, 1200 windows, 45001 frequencies,
three components) was launched on Wendian's g001 and cancelled on its
first day. A step buffered a 124 GB cube against a 120 GB task and was
killed. The memory audit at the full shape found that most of the
chain streamed, but five tools held their whole input or output:

| tool      | held at the full shape                                  |
|-----------|---------------------------------------------------------|
| xcorr cpu | 134 GB host accumulator, `9 x nm x nr x nfreq` complex  |
| xcorr cuda| 202 GB host (widened every device accumulator into one) |
| bandpass  | 124 GB (whole component cube)                            |
| transp    | 124 GB (input plus output, twice the cube)              |
| psd       | about 89 GB (whole input plus whole output)             |
| winselect | 62 GB (whole input)                                     |

The maintainer's ruling was that the out-of-memory was not
acceptable. The tools were reworked to run within the node's memory,
and two of them were then given a second pass for speed.

## The budget helper

A single helper was added to the core's cli layer,
`gbcli_mem_budget(args, prog)` in `src/cli/gbutil.c`. It returns the
bytes a tool may hold at once: `mem=` in gigabytes when the user gives
one, otherwise 70 percent of the tightest limit the process runs
under. It reads that limit from the cgroup's `memory.max` or
`memory.limit_in_bytes` (walking parent groups so a SLURM job's limit
on a parent is found), `SLURM_MEM_PER_NODE`, and the node's physical
memory, and never drops below 64 MB. Every tool below draws its
budget from this one helper.

## The tools

### xcorr: the masters in batches, the product alone on the host

The stack held a host accumulator of
`nblocks x masters x receivers x frequencies` in double complex, and
the cuda backend widened every device's float32 accumulator into it.
That is the 134 GB and 202 GB above.

The rework, following the maintainer's multi-GPU notes
(`~/xcorr_multigpu_notes.md`, strategy only; see Provenance):

- **The masters are the batch axis.** They are cut into contiguous
  batches sized to what the backend holds: on the cpu, `mem=` over one
  master's rows; on cuda, each device's free memory less a fifth of
  headroom and the window buffers, summed over the devices, with the
  balanced partition of spec sect. 7 capped by each device's share.
  Each batch is one pass over every window, so a second batch needs
  inputs that are files, and a pipe is refused before it is read.
- **No host buffer holds the stack.** A backend hands each finished
  row, one `(block, master)` over `nr x nfreq`, to the driver as it
  completes; the cuda backend copies one row off the card at a time.
  The driver keeps the product alone, in memory when a quarter of
  `mem=` holds it, else each trace written at its place in `out=` by
  seek as it arrives. The involution fill of spec sect. 4 is done on
  arrival, a conjugate in frequency being a reversal in lag, so there
  is no second pass over the product.
- **The RMS partials add** across batches and devices; the driver
  takes the root.

Anchor A9 was added: a `mem=` too small for one master cuts the
masters into batches of one and places the product by seek, and equals
the one-batch run bit for bit on every placing path (the shortcut's
fill, lags, a `masters=` subset, the RMS curve); a pipe on either side
is refused. The spec grew a memory addendum in sect. 7; `PROVENANCE.md`
records the notes as the design source with no CWP_CTEAM source opened.

### bandpass: one trace in memory at a time

Already fixed on another session's branch (`work-a`, commit `2fd1bbe`)
but unmerged when the run failed. It streams trace by trace, output
bit-identical to the buffered version from a file and a pipe. Merged
into core main as part of `21ae5eb`.

### transp: within mem=, then tiles over both axes

First pass: transp no longer holds the input plus the output. It
writes the output in order from groups of consecutive slices of the
lower swapped axis, sized by `mem=`. A group the size of the input is
one sequential read from a file or a pipe; a smaller group is read out
of order by seek from a file.

Second pass: for a small inner run under a large upper axis (`plane=12`
on a huge `n1`), the in-order path made each read one short run with a
seek between. When `out=` is a file, transp now tiles both swapped
axes: the tile height grows to make each read worth its seek and its
width shrinks to fit the budget, the output written in place, so both
sides move in pieces of about four megabytes. Long reads and pipe
outputs keep the in-order whole-column path.

### psd: streaming, then parallel

First pass: psd streams a trace at a time, from about 89 GB to a few
hundred kilobytes.

Second pass: it reads a block of a few traces per thread and transforms
them with OpenMP, a plan and a scratch row per thread, then writes the
block. The build finds OpenMP when the compiler has it (gcc, clang with
libomp) and is single-threaded without it, which is how Apple's clang
builds; `OPENMP=n` on the Makefile turns it off. The cmake build links
`OpenMP::OpenMP_C` when found.

### winselect: two passes over a file, then a spill for pipes

First pass: from a file, winselect ranks the windows in one pass and
copies the survivors by seek in a second, one window resident instead
of the whole 62 GB. A pipe was still read whole, the only way to see it
twice.

Second pass: a piped input larger than `mem=` now spills every window
to an anonymous scratch file under `GB_DATAPATH` on the ranking pass
and reads the survivors back on the copy pass, so a pipe of any size
runs in one window of memory. A file input is still read twice and
never held; the scratch file is unlinked at open, so it leaves nothing
behind.

## Verification

| check                                   | result                        |
|-----------------------------------------|-------------------------------|
| core reference suite (local)            | 579 checks, 0 failed          |
| core reference suite (Wendian, g003)    | 576 checks, 0 failed          |
| core test, examples, docs, wrappers, device, codegen | all green        |
| psd, 1.2 GB 50-trace cube, gcc-15       | 1.24 s at 1 thread, 0.31 s at 8, bit-identical |
| psd OpenMP on Wendian gcc               | `GOMP_parallel` linked        |
| transp in-memory vs out-of-core, 1.2 GB | byte-identical at every budget|
| transp tiles vs numpy                   | every plane of 3-d and 4-d cubes, each budget regime |
| winselect spilled pipe vs file          | same survivors, bit for bit, no file left |
| xcorr cpu anchors                       | 65 checks, 0 failed           |
| xcorr cuda anchors, two V100s (g002)    | 108 checks, 0 failed (A7 agreement, A9 batching) |
| hvsr H5 agreement gate on the card      | ran, passed                   |
| ellipticity anchors                     | 49 checks, 0 failed           |

All compute on Wendian ran under `srun` on the free GPU nodes
`g00[1234]`; only the builds and git operations touched the login
node. One GPU stress job for the xcorr batching at extreme scale was
cancelled by hand: its test shape had a multi-million-sample lag axis
whose outputs were tens of gigabytes each, heading toward an
out-of-memory with the cards idle, and it added nothing over the A7
and A9 gates that already passed.

## Commit map

Core (`gabbro`), all on `main`, not pushed to GitHub:

- `c4d5c0f` transp within mem=, out of order past it
- `d1817ae` psd one trace at a time
- `30236a5` winselect two passes over a file
- `a1ad541` merge of the three above
- `21ae5eb` merge of `work-a` (bandpass streaming, trust=stat, PLAN amendments, pickdisp minlam)
- `e2e954e` psd parallel traces
- `01b7b49` transp tiles over both axes
- `75474fb` winselect pipe spill
- `f4a2ff5` merge of the second pass
- tag `pin-2026-09-17` for the new `gbcli_mem_budget`

Passive (`gabbro-passive`), on `main`, not pushed:

- `0b6c1de` xcorr master batches
- `7f8ea5d` core pin bump to `pin-2026-09-17`
- `5354026` merge of `xcorr-batch`

## Provenance and cleanroom

The xcorr master-batching design came from the maintainer's prose
notes on the multi-GPU cross-correlation (`~/xcorr_multigpu_notes.md`).
Those notes name CWP_CTEAM files as the reference implementation; none
was opened. Only the parallelization strategy was used, and the code
is written against the spec and the existing backends. This is recorded
in `gabbro-passive/PROVENANCE.md` under the 2026-09-17 entry, and holds
to the standing cleanroom constraint: no m8r or CWP_CTEAM source is
read while working in these trees.

## What remains

- Push both repositories and the `pin-2026-09-17` tag, then pull on
  Wendian and relaunch the full run. The flow's `xcorr_gpus` defaults
  to one; at the full shape the correlator takes about four master
  batches on one V100, one on four cards.
- The m8r timing baseline still needs the maintainer's driver command,
  to be run as a black box on the same node.
- Tomography D7 (raytomo `rdamp` scaled by mean ray length) is ruled
  but not started.

## Timing test, 2026-09-17: the full run against the m8r deliverable

Both chains run black box on the full data on exclusive V100 nodes
(gabbro g002, m8r g004), every process under `/usr/bin/time`. Full
report and per-tool tables in `~/CODE/gabbro_wa_timing/` and
`/projects/cwp/WA_DNR/{gabbrotest,m8rtest}/`.

| | gabbro | m8r |
|---|---|---|
| to the SEG-Y and dispersion panels | 3 h 06 min, 117 of 119 tasks, 3 at a time | 1 h 08 min, 598 commands, serial |
| then | `picks` 6 h 31 min on one core, unfinished; job cancelled at 00:01 | done |
| decimate, per component | 55 to 62 min (about 70 % waiting on beegfs at 35 to 66 MB/s that hour) | 2:13 to 2:23, 16 threads, 26 GB |
| detrend, per component | 41 to 49 min, 38 min cpu on one core | 1:50 to 1:55, 19 min cpu over threads, 13 GB |
| correlator, nine blocks, four cards | 13:17, 16 GB per card | 12:13, 27 GB per card |
| peak process memory | 3 GB (transp 40 GB by its budget) | 26 GB |
| node memory, mean | 8.8 GB | 6.7 GB |

What it says: memory is solved and the correlator is even; the wall
is in the single-threaded streaming tools (bandpass, detrend, scale,
fft1, winselect, transp, all one core against the CWP tools' sixteen
OpenMP threads), in the flow's `cpus=8` cap that runs three tasks on
a 24-core node, and in the two-station picker, which at 10296 pairs
did not finish in six and a half hours. Also seen: the `eq` action
took 522 s for a seven-row catalog, and `transp` needed `mem=40` by
hand because its default is 70 % of the node for each of three
concurrent copies. The maintainer's 5 h memory of the m8r build is
not what it takes today: 68 min from raw inputs, all three phases.

Addendum 2026-09-18: the maintainer's own resubmission finished the
tier auto picker in 3 h 02 min (71 cpu-hours) and `raytomo` in
66 min; a `tier=1` rerun picked in 7 s and the two maps correlate
at 0.963 (10 m/s median difference). Both maps and a note are in
`gabbrotest/maps/`. The ridge picker is enough at the full stack;
`raytomo`'s L-curve sweep (an hour, one core) is now the last mile.

Addendum 2026-09-18, threading: on branches `omp-stream` the five
streaming tools run OpenMP over blocks of traces, the executor sets
`OMP_NUM_THREADS` from `Resources.cpus`, and the thread count leaves
the key (ADR 0018, proposed). The full chain re-timed on g002: to the
SEG-Y 107.5 min (was 185.7), to the map 167.7 min, all 119 outputs
hashing identically. Decimate 16 to 23 min per component (was 55 to
62), detrend 7 to 11 (was 41 to 49). Next long pole: the 60 GB passes
after detrend and the cache's content hash of each 60 GB output,
about 20 min of the critical path.

Addendum 2026-09-18 23:45 MDT, engine: on the same branch a packed
pipeline output is hashed as it is written (ADR 0019) and the local
pool defaults to the node's cores less two with `cpus=0` taking it
all (ADR 0020). Third full run on g002: to the SEG-Y 68.3 min, level
with the m8r build's 68; to the map 127.5 min; 119 of 119 outputs
identical. The tomography's hour on one core is the long pole.

Addendum 2026-09-20 16:50 MDT: the 72 by 72 tomography needs
`rdamp=10000` (fixed) where the L-curve picks 2400; the pair-by-pair
comparison of the full cube with the delivered ZZ9 gives NCC 0.54
median at zero shift for every pair, RR and TT tracking the
reference's rotation defect with azimuth (0.07 at 0 and 90 degrees,
0.40 at 45). Both in the comparison report's addendum 12.

Addendum 2026-09-23 17:30 MDT: gabbro-passive branch `xcorr-coherency`
adds `norm=coherency` (gate 144 checks on a V100). Under it gabbro's
array-median dispersion matches the delivered cube's within 0.5 to
2.4 per cent at every frequency; under deconvolution the two differ
by +11 to -7 per cent. The estimator, not either framework, sets the
dispersion at the 10 per cent level. Slurm-executor run in
`gabbrotest4`: 119 task jobs completed, 81 min to the picker.

Addendum 2026-09-24 12:20 MDT: synthetic estimator test on the real
geometry (synthtest/). Coherency recovers the true curve best (median
bias -0.2 per cent), deconvolution +2.7 (exact above 4 Hz), raw
cross-correlation +16. All estimators are fast below 2 Hz on a 5 km
aperture (pairs under two wavelengths) and all read a directional
source lobe as a fast axis perpendicular to the arrival direction;
the real data's north-south fast axis carries the same suspicion.
Flow bug: an empty earthquake catalog breaks winselect drop=.

# ADR 0045: A tool that could outgrow the node runs within a memory budget, `mem=` or 70 percent of the tightest limit, and the correlator batches its masters to fit

**Status:** accepted
**Date:** 2026-09-17
**Deciders:** aaronjgirard (that the out-of-memory was not acceptable); the design followed his multi-GPU notes
**Related:** `docs/design/wa-dnr-memory-parallelism.md` ("Why", "The
budget helper", "The tools"), `gabbro-passive/docs/specs/xcorr-v1.md`
sect. 7 (the memory addendum of 2026-09-17) and anchor A9,
ADR 0039

Updated 2026-12-03 15:12 MST

Backfilled on 2026-09-26 from `docs/design/wa-dnr-memory-parallelism.md`
and the memory addendum of `xcorr-v1.md` sect. 7.

## Context

The WA DNR full run (144 stations, 1200 windows, 45001 frequencies,
three components) was cancelled on its first day on Wendian: a step
buffered a 124 GB cube against a 120 GB task and was killed. The audit
at the full shape found most of the chain streaming, but five tools
holding their whole input or output: the correlator's cpu backend
(a 134 GB host accumulator) and cuda backend (202 GB, every device's
accumulator widened into one host buffer), `bandpass` (124 GB),
`transp` (124 GB), `psd` (about 89 GB), and `winselect` (62 GB).

## Decision

"The maintainer's ruling was that the out-of-memory was not
acceptable." The tools were reworked to run within the node's memory:

- **One budget helper.** `gbcli_mem_budget` returns the bytes a tool
  may hold at once: `mem=` in gigabytes when given, otherwise 70
  percent of the tightest limit the process runs under (the cgroup's
  `memory.max` or `memory.limit_in_bytes`, walking parent groups so a
  SLURM job's limit is found; `SLURM_MEM_PER_NODE`; physical memory),
  never below 64 MB. Every reworked tool draws from it.
- **The correlator.** Masters are the batch axis, cut into batches
  sized to what the backend holds; each batch is one pass over every
  window, so a second batch needs file inputs and a pipe is refused
  before it is read. No host buffer holds the stack: each finished
  row goes to the driver, which keeps the product in memory when a
  quarter of `mem=` holds it and otherwise places each trace in `out=`
  by seek. The RMS partials add across batches and devices.
- **The rest.** `bandpass` and `psd` stream a trace at a time,
  `transp` writes in order from groups sized by `mem=` (and tiles both
  swapped axes when `out=` is a file), and `winselect` reads a file
  twice, one window resident, and spills a pipe larger than `mem=` to
  an unlinked scratch file.

## Consequences

- A batched correlator run equals the one-batch run bit for bit on
  every placing path (anchor A9), since the master batches change no
  element's arithmetic.
- Large runs need file inputs and outputs where a pass is repeated or
  a trace is placed by seek; a pipe there is refused, not garbled.
- Repeated passes cost reading time: at the full shape one V100 takes
  about four master batches, four passes over 186 GB, and four cards
  take one.
- The budget defaults to a fraction of the tightest limit rather than
  to the node, so a tool inside a SLURM allocation or a cgroup sizes
  itself to what it was granted.

## Amendment, 2026-12-02 23:04 MST: a `mem=` past what a 64-bit count holds is no limit

`gbcli_mem_budget` turned `mem=` into bytes with a plain cast, which C
leaves undefined for a value an `int64_t` cannot hold: `mem=1e30`,
`mem=inf`, and anything from 8589934592 GB ($2^{63}$ bytes) up. arm64
saturated it; x86-64 gave `INT64_MIN`, which the tools took for the
helper's refusal and left at exit 1 without a word (the outside review
of 2026-12-01, issue #174). Such a budget is now no limit, `INT64_MAX`,
clamped and not refused, the value arm64 already gave. A `mem=` that is
not positive, `nan` included, is still refused in a sentence.

## Amendment, 2026-12-03 00:24 MST: a SLURM limit past what a 64-bit count holds reads as none

The amendment above left the helper's other conversion as it was.
Without `mem=`, `SLURM_MEM_PER_NODE`, or `SLURM_MEM_PER_CPU` times
`SLURM_CPUS_ON_NODE`, is megabytes turned into bytes by the same plain
cast, so a value from 8796093022208 MB ($2^{63}$ bytes) up, `inf`, or a
product past a double was undefined there too (the review of the fix,
issue #174). Such a SLURM value now reads as no SLURM limit, as `0` and
an unset variable do, and the cgroup's limit and physical memory govern,
or the 8 GB fallback when neither is known. It is not clamped to the
largest count, as `mem=` is: a clamped SLURM value would count as a
limit, and where nothing else is known it would raise the budget past
the fallback, which an unset variable never does. The cgroup reader
already reads its own huge values as none. Wherever the physical memory
is known, which is everywhere in practice, this is the budget both
architectures already reached, arm64 by saturating and x86-64 by a
negative count the helper passed over. The values are read with
`strtod`, which gives `inf` for a number past a double, where `atof` is
undefined.

## Amendment, 2026-12-03 15:12 MST: `smooth` holds its input once and draws from the budget

`smooth` held its input and a working copy of it, 8 bytes a sample, and
took no `mem=` (the outside review of 2026-12-01, issue #172). It now
smooths each line in place, so the input is held once, 4 bytes a
sample, with a scratch beside it of at most 40 bytes for each sample of
the widest `rect` plus 33 kilobytes. That sum is what it holds against
`gbcli_mem_budget`, and an input past the budget is refused in one
line, before it is read, as `ttfield` refuses a cube. It does not
stream: stating the memory was the smaller change, and a `rect` on an
upper axis needs every line of that axis at once. An input that ran in
memory before fits the default budget now: half of what it took then is
under 70 percent of the limit, and the scratch is small beside it for
any `rect` the earlier cost allowed.

# ADR 0019: A packed pipeline output is hashed as it is written

**Status:** accepted
**Date:** 2026-09-18 21:30 MDT (proposed), 2026-09-25 12:39 MDT (accepted)
**Deciders:** aaronjgirard
**Related:** PLAN.md sect. 6.4 (outputs are recorded, not guessed),
ADR 0011 and ADR 0012 (the worker and the step), ADR 0013 (where a
binary goes), ADR 0020 (the local budget), `tests/flow/test_pipeline.py`,
`tests/flow/test_slurm.py`, `docs/design/wa-dnr-reproduction.md`

Updated 2026-12-06 01:35 MST

## Context

After every task the engine read its whole output back to record
the content digest under the task key (`Cache.file_digest`, called
from `Flow._record`, from the sbatch worker, and from
`absorb_pending`). That is the invariant of PLAN sect. 6.4: a
result is recorded with the digest of what is on disk, so a stale
or corrupted output can never read as current. On the WA DNR chain
(three components, about 60 GB per intermediate, 119 tasks) the
read-back over the network filesystem cost three to four minutes
per output in the driver on one core, about twenty minutes of the
run's critical path, spent re-reading bytes the driver had just
watched go past.

A pipeline task's last stage writes its output to stdout, which the
engine redirected into the target file. A packed output (`pack=y`,
the engine's default layout, header and binary in one stream)
therefore passes entirely through that redirect. A split output
does not: the tool resolves the redirect to a path (ADR 0013) and
writes the binary itself into the `GB_DATAPATH` mirror. A plain
task's tool writes its own named output, and may seek in it
(`transp` tiling both axes, the correlator placing its product).

## Decision

- **The redirect becomes a copy loop.** For a pipeline task whose
  output is packed, the last stage's stdout is a pipe the driver
  drains (`proc.stream_digest`): each read is written to the target
  and fed to the same digest the cache uses (`cache.digester`,
  blake2b at 128 bits, one definition for both). The loop hands
  back the byte count and the digest; `ProcExecutor.run` returns
  `{'output_hash': digest}` and `Flow._record` records that instead
  of reading the file, seeding the stat fingerprint through
  `Cache.remember` so the next plan hits the stat tier exactly as
  it would after a read (on a filesystem that keeps whole seconds,
  once the output's time is two seconds old: see the amendment
  below).
- **The digest is what a read would compute.** `file_digest` of a
  packed file is `content_hash` of the file alone (no binary to
  fold in), and `content_hash` is the same blake2b over the same
  bytes. The two paths are interchangeable, and the pipeline suite
  holds them equal on every streamed output, at 80 KB and 16 MB.
- **What streams and what reads back.**

  | output | path |
  |---|---|
  | pipeline, packed (`f.run`, `f.map`; the default) | hashed as written |
  | pipeline, split (`pack=n`) | file redirect, read back |
  | a stage naming the target itself (`out=`, a side output at the target) | file redirect, read back |
  | a plain task with a registered binary (positional output; `transp`, `xcorr`, `pickdisp`, `raytomo`, `convert`) | read back |
  | an action task | read back |
  | a streamed file whose size is not the byte count, or that reads as a header naming a binary | read back |

  Any doubt reads back: the digest stands only when the file's size
  is exactly the bytes that passed through the loop and the file is
  self-contained (`rsf_binary` finds no `in=` to follow).
- **The workers agree.** The sbatch worker records the streamed
  digest in its pending record; the driver still re-verifies every
  pending record by reading the output when it absorbs it, which is
  its defence against a record it did not write and is unchanged.
  The srun step prints `gb-step hash=<digest>` as its last stdout
  line and the driver records it, as it does a local result.
- **A failure mid-stream discards the partial file**, exactly as a
  failing stage did behind a file redirect; a write that fails in
  the loop (disk full) kills the pipe and discards too.
- **The tool sees a pipe, not a file.** Packed bytes are identical
  either way (measured for `window` and `transp`, history line
  included). A last stage that could have seeked a file redirect
  now takes its stream path: `transp` keeps its output in order and
  reads `k * run` elements at a time, which is long for a swap
  whose inner run is a trace (the WA DNR `plane=23`), short for a
  small run under a large upper axis; the correlator places a
  product larger than a quarter of `mem=` only into `out=`, and
  says so. Where that matters, a plain task with a named output
  keeps the seek and reads back.

## Consequences

- Where file times have a fraction of a second, the driver never
  reads a packed pipeline output twice. On the chain above that was
  the twenty minutes; BeeGFS keeps whole seconds, and there they come
  back (amendment below).
- The loop is bounded by python's blake2b. Measured against a
  page-cached 4 GB fixture through `cat` on an Apple M-series core:
  `cat > file` 4.2 GB/s, the loop copying alone 3.6 to 3.9 GB/s,
  the loop copying and digesting 1.14 to 1.18 GB/s, blake2b alone
  on a buffer in memory 1.43 GB/s. A hashing thread beside the copy
  bought nothing (1.13 to 1.18 GB/s), so the loop stays
  single-threaded. The read buffer is one 1 MB `bytearray`
  allocated once (a fresh allocation per read cost a third of the
  copy throughput); the pipe is widened to it on linux, and a
  macos pipe hands back 64 KB reads regardless. A producer faster
  than about 1.2 GB/s is held to that; the filesystems these runs
  write to are slower. Each pipeline's loop runs on its own pool
  thread with the interpreter lock released in the read, the hash,
  and the write, so concurrent pipelines scale across cores, which
  is what the local budget's two spare cores are for (ADR 0020).
- `Cache.remember` is the one way a digest enters the fingerprint
  table without a read, and its caller vouches for the bytes; the
  pipeline suite checks that a streamed output corrupted afterwards
  (same size and mtime) is caught at `--verify=hash` and a truncated
  one by the stat tier, so the record is no weaker than a read.
- The pending record's `output_hash` field means the same thing
  whichever way it was taken; `gabbro.pending/1` is unchanged. A
  fingerprint carried in the record, so the driver could trust a
  worker's digest at the stat tier and skip its own read of a 60 GB
  sbatch output, is a possible follow-up and is not done here.

## Amended 2026-12-03 13:03 MST: whole-second file times (issue #221)

Ruled on #221, 2026-12-03 07:29 MST: on a filesystem that keeps
whole seconds, a rewrite in place at the same size in the second of
a file's time is a false-negative rebuild under ADR 0008. The
fingerprint `Cache.remember` takes in the second the copy loop wrote
the output would be kept through such a rewrite, so `remember` now
stores it without its time until the clock is two seconds past that
time (`cache.settled`), as `content_hash` does after a read;
adversarial a40 holds it. A time with a fraction of a second is
stored at once, and nothing changes where times have one. On a
filesystem that keeps whole seconds the read this ADR saves comes
back, and more than once: a task that reads the output in the same
run reads it (its time is less than two seconds old), and so does
every later look until the first one two seconds after that time,
which keeps the fingerprint. BeeGFS keeps whole seconds (the rocky9
leg of ci printed it for its temp root on wendian on 2026-12-03), so
on the chain above the twenty minutes come back on the critical path,
and the first `gb plan` after a run reads each output once more. How
to win them back without the false negative is something we haven't
clarified yet.

## Amended 2026-12-06 01:35 MST: the wait before a large read (issue #336)

The follow-up the ruling on #221 of 2026-12-03 21:26 MST asked for.
On a filesystem that keeps whole seconds, `Cache.content_hash` now
waits before it reads a file of 512 MiB or more (`SETTLE_BYTES` in
`python/gabbro/flow/cache.py`) whose time the clock has not passed by
two seconds: at most two seconds, after which it stats the file, reads
it, and keeps the fingerprint with its time (`cache.await_settled`).
Of the reads the amendment above counts, such an output keeps one:
the first look at it reads it, after the wait, which on the chain
above is the task that reads it in the same run, and no later look
does, so the first `gb plan` after a run reads nothing. An output
under 512 MiB is read as the amendment above says, since reading it
again costs less than the wait; the line is a constant, placed where
a read at 250 MB/s lasts as long as the longest wait.

`Cache.remember` does not wait, and still stores a fresh whole-second
fingerprint without its time. The digest it is handed was taken as
the file was written, before any wait could end, so a rewrite during
the wait, in the second of the file's time, would be kept under the
digest of the bytes it replaced: the false negative of #221. One read
of each output of that size is therefore what remains of the cost on
such a filesystem, on the critical path as before. The time rule is
unchanged (a time is kept only from a stat taken with the clock two
seconds past it, and the read follows that stat), adversarial a38 to
a40 pass as before, and `tests/flow/test_pipeline.py` counts the
reads.

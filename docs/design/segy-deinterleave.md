# De-interleaving a continuous multicomponent SEG-Y

**Status:** requirement recorded 2026-09-25 18:10 MDT from the Petrobras 4C
OBN stage run on wendian. No gabbro implementation yet; nothing below is a
commitment to a tool name. Updated 2026-11-30 12:17 MST.

## The requirement

gabbro needs to read an interleaved multicomponent continuous SEG-Y record
**once** and write a cube whose axes are time, block, component:

$$ n_1 = n_\mathrm{per} \thinspace n_s, \qquad n_2 = n_\mathrm{pad} / n_\mathrm{per},
   \qquad n_3 = n_\mathrm{comp} $$

with $n_s$ samples per trace, $n_\mathrm{per}$ windows per block and
$n_\mathrm{pad}$ windows after padding. The data this comes from:

- one file per receiver, one continuous record, traces arriving in repeating
  windows of $n_\mathrm{comp}$ traces, one trace per component per window.
- the component of a trace is named by a trace header word whose byte offset
  and id values are delivery specific. The 4C delivery in hand uses byte 205
  with 11=P, 12=Z, 13=X, 14=Y. A 3C delivery has not been checked, and a
  delivery that identifies components only by position in the window has to
  be assumed to exist.
- records of 8.3 to 117.7 days, 970 receivers, 66.8 TB of MAIN files, single
  files to 77 GB.
- sample formats: big-endian IEEE (format 5) and IBM (format 1).
- the useful downstream unit is a block of many windows (the stage used
  1800 s, so 225 windows of 8 s), and the tail must be zero padded to a whole
  number of blocks.
- a record can have to be cut into segments at timing discontinuities, so
  reading a window range (first window, count) out of one file is part of
  this requirement, not a separate windowing step afterwards.

## Why gbconvert as it stands does not cover it

`gbconvert from=segy to=rsf` produces samples on axis 1 and traces in file
order on axis 2, plus the trace header table. Reaching time x block x
component from there costs a second pass over a cube the size of the input:
one transpose, or $n_\mathrm{comp}$ strided passes.

Measured on this data set, one 77 GB receiver, BeeGFS at about 0.5 GB/s per
stream and 1.1 to 1.5 GB/s per node (observed rates, not derived):

| route | cost for one receiver |
|---|---|
| copy to a store, then four strided component passes | about 614 GB of i/o |
| copy, then an in-core transpose | 144 GB resident, two copies of the file |
| copy, then an out-of-core transpose | far slower, seeks per trace |
| one pass, de-interleaved on read | 77 GB read, 76 GB written |

Across 970 receivers on three nodes that is the difference between about
14 h and about 43 h. The one-pass route is not an optimization; it decides
whether the stage is runnable.

## What the implementation has to do

- read the input sequentially once, buffer per component, write each
  component slab at its own offset in a pre-sized sparse output. Never seek
  in the input, never spool it to disk.
- take a named seekable input file, as `gbconvert` does. A pipe cannot be
  the input.
- parameters: the tape, traces per window, windows per block, first window,
  window count, pad target, the component id header word with its id to
  letter map, the output component order, the read chunk size.
- refuse with the reason, never guess: a file whose size is not a whole
  number of windows, an id value absent from the map, a pad target that is
  not a multiple of the block length, a sample format not implemented.
- report progress and total runtime on stderr.
- record the component letters on the component axis so a later tool does
  not have to be told the order again.

Whether this is a mode of `gbconvert` or its own tool is a registry question
for whoever implements it. The requirement above does not decide it.

## Provenance

An m8r program doing this exists in the maintainer's own CWP_CTEAM tree
(`agirard/Msegysplitcomp.c`, exposed as `sfsegysplitcomp`). Two things about it
matter here:

- it is the maintainer's own original work, written against the SEG-Y
  standard. It is GPLv2 because it links `librsf`, not because it was
  derived from Madagascar source. A gabbro implementation of the same
  capability by the same author is therefore original work, not a
  derivation of Madagascar.
- nothing m8r-owned may travel into gabbro with it: no `librsf` or `sf_`
  API, no m8r selfdoc prose, no RSF-side assumptions beyond the format
  specification gabbro already implements independently.

This is a statement of what is true, not a legal opinion. The phase 7
per-file provenance audit should record this file explicitly with
`Provenance: original work.` rather than leave the reader to infer it, and
`CLEANROOM.md` sect. 6 applies if anything above turns out to be less
certain than it reads.

## Verification when it is built

Run the m8r program and the gabbro tool on the same real receiver and
compare the output binaries byte for byte. Running an installed binary on
data we own and observing its output is permitted fact-finding
(`CLEANROOM.md` sect. 2). The program has already been checked this way
against an independent two-pass route on a full 77 GB receiver, so the
reference is known good.

## Open questions

- the component id word and id values for a 3C delivery, unconfirmed.
- whether a positional mode (component by trace order within the window) is
  needed, and whether it is the same tool.
- whether the block length belongs in this tool at all, or whether it should
  write time x window x component and leave the blocking to the next tool.
  The stage blocked here because the decimation that followed wanted blocks.

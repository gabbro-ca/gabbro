# Phase 6 progress

The running record of where phase 6 stands, for whoever picks it
up next on whichever machine. `docs/phase-6-handoff.md` is the
brief and does not change; this file says which of its items are
done, what landed with each, and what is next. Newest entry
first. Update it in the same commit series as the work it records.

## 2026-09-08, mac (worktree d): the phase closes at its gate

Aaron reviewed and approved the gate, with the two addenda folded
in: the continuous vendor file's three rulings (sect. 7b of the
packet) and gbin answering for a chunkstore (sect. 7c, found by
him while reviewing). `docs/phase-6-review.md` sect. 8 records the
seven dispositions; the follow-ups carried into phase 7 are the
real-IBM spot-check, the Wendian battery when the cluster returns
from maintenance, pet-peeve 18 on his slurm findings, `--cas` on
its trigger, the rev 2 extras on a real file, and `plot3d` when
the PyVista material arrives. Phase 7 (the wave packages) is
entered; `docs/phase-7-handoff.md` is its prompt. This file's
phase 6 duty ends here.

## 2026-09-08, mac (worktree d): a continuous vendor file rules three times

Aaron supplied a real 1.9 GB continuous-recording line, and it
vetoed the spec harder than the USGS file had: revision gating of
the rev 2 fields, the reel block carried whole as `segy_binhdr=`
(which made reel loss impossible by construction and deleted
`strict=`), and a genuine byte-order bug in the float64 reel
fields that only nonzero vendor bytes could expose (a numpy
scalar's `astype('>f8')` is a silent no-op). The review packet's
sect. 7b records the run and the changes; the equivalence
criterion for a little-endian source is stated there too (the
writer emits the conforming big-endian rendition by spec). The
chunk-sizing guidance and the chunking-advisor ruling (advice to
a human, never a default to data) landed in the ChunkStore spec
the same day. The pattern of the phase holds: every real file so
far has improved the spec, which is the argument for testing on
Aaron's own open datasets going forward.

## 2026-09-07, mac (worktree d): the six items land, and real data rules on the spec

The whole handoff order landed in one session, one worktree
(gabbro-d, work-d), each item a commit series with its gate in ci
from the first commit:

1. **The spec first**: reel rows 28-44 and the conversion rules
   were written into `docs/specs/segy-v1.md` from the rev 1 and
   rev 2.0 documents before any reader code existed; both
   standards were fetched and read as published documents
   (PROVENANCE.md records the consultations).
2. **`gabbro.io.segy`**: rev 0/1 in full, the rev 2 reel
   extensions, thirteen format codes, the endian ladder, and the
   IBM single exact both ways. The independent references are
   struct.pack fixtures and a scalar packer written from the
   standard's own appendix; two of the suite's hand-computed
   expectations were wrong on the first run and the module was
   right, which is what an independent reference is for.
3. **`convert`**: one tool, the pair named, a C shim through a new
   shared python seam (`gbcli_exec_python`, then
   `gbcli_python_tool`) that the flow verbs now ride too.
4. **The SU audit**, done and recorded (release pinned, 385
   SEP-attributed files enumerated as reimplement-only, the
   restrictive tutorial LEGAL_STATEMENT confirmed in the tree,
   scancode deferred with its trigger stated), then
   **`gabbro.io.su`** from the spec alone, sharing the segy table
   machinery.
5. **`ChunkStore` on Zarr v3** (`docs/specs/chunkstore-v1.md`
   written first), the `Store` interface both backends answer to,
   the zarr pairs, and history carried through conversions
   (RsfFile grew a `history` property; conversions append their
   stamp instead of dropping provenance).
6. **`gabbro.plot`**: grey, wiggle, graph as library functions
   returning Axes, three registry tools over one python entry
   point, matplotlib an optional extra like zarr, Agg forced, no
   window ever.

The day's finding worth remembering: **the first real public file
overruled the spec.** A USGS chirp line (2010-012-FA, public
domain) carried vendor content in trace bytes 233-240, and the
88-row table refused it exactly as written. Rev 2.0 turned out to
define those bytes (the name tag) and to split rev 1's six-byte
energy direction into three shorts, so the table was reshaped to
92 rows, every byte of the 240 now has a row, and the refusal
class disappeared because nothing can be dropped by construction.
The three-point lesson: write the spec first, let real data veto
it, record the veto.

The exit ran on real data, twice: two USGS lines (77 MB and
27 MB) went segy to rsf to zarr to rsf to segy byte-identical,
and `gbwindow max1=0.05 | gbgrey clip=0.97` reproduced the
survey's published figure (OFR 2010-1178) qualitatively, which
also drove grey's one-signed color scale rule. The review packet
is `docs/phase-6-review.md`; what remains is Aaron's gate.

Still armed, per the handoff: pet-peeve 18 (waits on Aaron's
slurm findings), `--cas` (no flow needed it; the zarr work did
not either). Rev 2 additional trace headers and data trailers are
refused, not read, and stay on the spec's open items.

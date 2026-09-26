# ADR 0022: `f.shape` is in numpy order, reversed from `n1, n2, n3`, and `rsf_shape` keeps the file's order

**Status:** accepted
**Date:** 2026-07-09 (stated in the plan), 2026-08-25 (built in phase 1)
**Deciders:** not named; the convention is `PLAN.md` sect. 4.3's own, carried unchanged through the phase 1 gate
**Related:** `PLAN.md` sect. 4.1, 4.2, 4.3, 7.5.4 and 7.5.5,
ADR 0009, `docs/specs/rsf-v1.md`, `docs/specs/chunkstore-v1.md`,
`python/gabbro/io/rsf.py`

Updated 2026-09-26 08:21 MDT

Backfilled on 2026-09-26 from `PLAN.md` sect. 4.3 ("Axis ordering
is a footgun") and the module docstring of `python/gabbro/io/rsf.py`.
`PLAN.md` sect. 7.5.4 names this convention as one that must have an
ADR: "In two years somebody will ask why axis 1 is last in
`f.shape`, and the answer should be a file, not a person."

## Context

The file format numbers its axes from the fastest: axis 1 is
contiguous on disk, and a header states `n1`, `n2`, `n3` in that
order (`docs/specs/rsf-v1.md`). NumPy's default layout is the
opposite: the last axis of a C-ordered array varies fastest. A
python API over a memory-mapped binary has to pick one of the two
for `shape` and for indexing, and whichever it picks, a user who
assumes the other gets a transposed array rather than an error.

The C API had already taken the file's side: `gb_axis_get(f, i)`
takes a 1-based `i` in the file's order (`PLAN.md` sect. 4.2).

## Decision

`PLAN.md` sect. 4.3: "We therefore expose `f.shape` in NumPy order
(reversed relative to `n1,n2,n3`) and document this in three places,
and provide `f.rsf_shape` for the m8r ordering."

As built in phase 1 (`python/gabbro/io/rsf.py`, ADR 0009):

- `f.shape` is `(..., n2, n1)`. Axis 1 is the last numpy axis, and
  the memory map is a view in the layout numpy expects, with no
  copy and no transpose.
- `f.rsf_shape` is `(n1, n2, ...)`, the file's order.
- `f.axes` is in the file's order: `f.axes[0]` describes axis 1,
  whatever `shape` says.

The chunked store carries the same convention: the Zarr array's
shape is in storage order, so axis 1 is the last Zarr axis, while
its `axes` attribute lists axis 1 first (`docs/specs/chunkstore-v1.md`).

The reasoning on record is the plan's alone: numpy order is what
numpy users expect of a zero-copy view, and, in the plan's words,
"Get this wrong once and every downstream bug is a transpose." No
alternative (file order for `shape`, or a transposed view object) was
written down and compared.

## Consequences

- Python users index in numpy order and read axis metadata in file
  order, so on any file with more than one axis `f.shape[0]` and
  `f.axes[0]` describe different axes. `PLAN.md` sect. 7.5.5 calls
  axis ordering "the number one bug".
- The header, the C API, the command-line parameters (`n1=`, `f1=`,
  `axis=1`) and `f.axes` all count from the fast axis; only `shape`
  and numpy indexing count from the slow one.
- A library that takes the file's order sees a reversal, not a copy:
  `docs/design/pyvista-assessment.md` finds the on-disk binary
  already in the order VTK expects.
- `PLAN.md` sect. 7.5.5 and `docs/phase-8-handoff.md` sect. 2 require
  the guide to state the convention three times, in three places.
  This ADR records why; it is not one of the three.

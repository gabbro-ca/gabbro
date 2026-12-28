# ADR 0080: The family gains `gabbro-active`, for active-source processing

**Status:** accepted, amended by ADR 0082 (2026-12-21)
**Date:** 2026-12-19 (the maintainer's rulings of 2026-12-18 and
2026-12-19)
**Deciders:** aaronjgirard
**Related:** ADR 0002 (package naming), ADR 0014 (the sibling layout),
ADR 0016 (the family of seven), issue #520 (refraction statics),
`scripts/reserve_pypi_names.py`

Updated 2026-12-21 11:56 MST

## Context

Issue #520 asks for refraction statics on a 2-D land line: first
breaks picked, a model of the near surface from them, source and
receiver statics to a datum, and the statics applied. The maintainer's
leaning of 2026-12-16, recorded on #520, was a sibling for the steps
only active surveys need. The core's 1.0 promise is a passive and
continuous processing framework.

The first two steps were built in the core, where tools go today:
`fbpick` (the first breaks of a gather) and `delaytime` (a
refractor's delay times and velocity from head-wave picks). The rest
of #520 waited on where it goes.

## Decision

**The family is eight names.** ADR 0002's naming rule is unchanged;
only its list grows, as ADR 0016's did:

- Active-source processing, the near surface and statics:
  `gabbro-active`

**What goes where.** The core keeps the tools that serve passive and
active records alike:

- first-break picking (`fbpick`, which picks first arrivals in passive
  gathers too);
- a per-trace time shift from a table or a header, which also serves
  alignment and moveout stacks of passive data;
- `geometry`;
- the SEG-Y and SEG-D readers.

`gabbro-active` holds the steps only active surveys need:

- the delay-time model of a refractor (`delaytime`, which moves there
  as the sibling's first tool);
- the direct wave's velocity;
- the plus-minus check;
- source and receiver statics to a datum.

**The scope is small.** The maintainer's word: "gabbro-active needs
to work for a few things at least. but focus is passive." The sibling
holds #520's chain, end to end, and nothing ahead of need. The
family's focus stays passive.

**The layout is ADR 0014's**, as `gabbro-wave` was scaffolded: the
core pinned at a tag, and the core the tooling's single home. The
public repository `gabbro-ca/gabbro-active` is created on 2026-12-19,
on the maintainer's word. The PyPI name is the maintainer's to
reserve, by `scripts/reserve_pypi_names.py`, which now lists it.

## Consequences

- `delaytime` moves to `gabbro-active`. Until the sibling can build a
  tool, it stays in the core and is moved with its tests and docs
  unchanged.
- The release gates that cover every repository of the family (ADR
  0070, consequences) cover one more.
- `scripts/reserve_pypi_names.py` lists eight names.
- ADR 0016 is extended, not superseded.

# ADR 0005: Initial maintainers

**Status:** accepted
**Date:** 2026-07-23
**Deciders:** aaronjgirard, jshragge

## Context

`CONTRIBUTING.md` sect. 1b refers to "the initial maintainers" as
the set of contributors whose PRs merge under DCO alone while the
CLA is in draft (see `CLA/README.md`). `CLA/README.md` sect.
"Activation" also names a receiving party for CLA grants. Neither
document names the maintainers explicitly. This ADR does.

## Decision

The initial maintainers of gabbro are:

- **Aaron Girard** (`aaron.j.girard@gmail.com`, GitHub: `aaronjgirard`)
- **Jeffrey Shragge** (`jshragge@mines.edu`, Colorado School of Mines)

Both hold merge rights on `gabbro-ca/gabbro`. Either may act as the
receiving party for CLA signatures until a foundation, LLC, or trust
is formed (at which point a superseding ADR records the transfer).

## Consequences

- `CLA/README.md` "Activation" step 2 is satisfied by this ADR for
  the purposes of naming a party. It is not yet satisfied for
  purposes of accepting signed CLAs, because the CLA text remains
  DRAFT pending counsel review (step 1).
- `CONTRIBUTING.md` sect. 1b's "initial maintainers" refers to the
  two people named above.
- Adding or removing a maintainer requires a superseding ADR and a
  DCO-signed commit from every current maintainer.

## References

- `CONTRIBUTING.md` sect. 1b
- `CLA/README.md`
- `PLAN.md` sect. 11.7 (governance, deferred)

# Governance

Updated 2026-11-09 17:51 MST

gabbro is run by its maintainers. This file says who they are and how
a decision is made. ADR 0071 records the ruling that set it, and
`PLAN.md` sect. 11 item 7 is answered by it.

## The maintainers

- Aaron Girard (GitHub `aaronjgirard`)
- Jeffrey Shragge, Colorado School of Mines (GitHub `jshragge`)

Both hold merge rights (ADR 0005). This file governs every repository
of the `gabbro-ca` organisation.

## How a decision is made

- **A pull request.** A maintainer merges it once ci is green and
  every commit is signed off (`CONTRIBUTING.md` sect. 1 and 4).
- **A decision about what the project is**: the licences, a file
  format, the public surface of `docs/versioning.md`, the clean-room
  rules of `CLEANROOM.md`, a new repository, this file. The
  maintainers decide it together, and an ADR under `docs/adr/`
  records it: the date, who decided, and why.
- **A disagreement.** When the maintainers do not agree, Aaron Girard
  decides, and the ADR says so.
- **A proposal** can come from anyone: an issue, or a pull request
  that carries a draft ADR.

## Adding or removing a maintainer

Both maintainers agree. A superseding ADR records it, with a
signed-off commit from every current maintainer (ADR 0005).

## When this is reviewed

When three people outside the maintainers contribute regularly, the
maintainers review this model, a steering committee or a foundation
among the options (`PLAN.md` sect. 11 item 7). The review is an ADR
whichever way it goes.

## See also

`CONTRIBUTING.md` (how to contribute), `CLEANROOM.md` (binding on
every contribution), `SECURITY.md` (reporting a vulnerability),
`TRADEMARK.md` (the name and the artwork).

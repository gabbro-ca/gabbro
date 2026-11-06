# Contributor License Agreements (not adopted)

Updated 2026-11-06 13:59 MST

**Status: NOT ADOPTED.** Ruled 2026-11-06 by the maintainer: gabbro
asks for no CLA, and the DCO sign-off of `CONTRIBUTING.md` sect. 1a is
the only legal prerequisite for contribution (`CONTRIBUTING.md`
sect. 1b, ADR 0024, addendum). The drafts below are kept as the record
of what was considered; nothing in this directory is in force, and
the "Activation" steps will not be taken.

## Why a CLA in addition to DCO

The DCO (see `CONTRIBUTING.md` sect. 1a) certifies that a contributor
has the right to submit their work under the project's license. It is
sufficient for accepting contributions today.

A CLA does two things the DCO does not:

1. **Preserves the option to relicense.** If a future community
   decision, corporate sponsor, or foundation adoption requires the
   project to move to a different permissive license (Apache-2.0 ↔
   BSD-3-Clause ↔ MIT, say), relicensing without a CLA requires
   locating every past contributor and getting their explicit
   consent. A CLA collected at contribution time forecloses that
   coordination problem.

2. **Explicit patent grant with a defensive clause.** Apache-2.0
   already carries a patent grant; the CLA reiterates it and adds
   language covering the case where a contributor's employer holds
   the relevant IP.

## Two forms

- **`ICLA.md`**: for individual contributors. One signature per
  person, ever. Covers all present and future contributions.
- **`CCLA.md`**: for corporate contributors. One signature per
  corporation, plus a list of authorized employees (Schedule A).
  Employees signing an ICLA and their employer signing a CCLA is
  the standard belt-and-suspenders pattern.

## Provenance

These templates are lightly adapted from:

- The Apache Software Foundation Individual Contributor License
  Agreement, v2.2, at https://www.apache.org/licenses/icla.pdf
- The Apache Software Foundation Software Grant and Corporate
  Contributor License Agreement, v r190612, at
  https://www.apache.org/licenses/cla-corporate.pdf

Adaptations are limited to:

- Replacing "The Apache Software Foundation" and "the Foundation"
  with "the gabbro project" and its representative party.
- Replacing the ASF secretary contact and privacy policy link with
  project equivalents.
- Adding a "DRAFT" banner and this README.

The load-bearing legal paragraphs (definitions, copyright grant,
patent grant, representations, warranty disclaimer) are preserved
verbatim from the Apache templates.

## Activation

Before either agreement can be required of contributors:

1. Counsel review of the adapted text (PLAN.md sect. 11).
2. A named party to receive the grant. The project is currently
   maintained jointly by Aaron Girard and Jeffrey Shragge; a
   foundation, LLC, or trust may be formed later. The CLA text
   names "the gabbro project maintainers" and delegates the
   identity of the receiving party to `docs/adr/` at the time of
   signing.
3. A signing workflow. Options: CLA Assistant, EasyCLA, or a
   simple git-based flow where a signed PDF is committed to a
   private repo. Bot-mediated blocking of unsigned PRs is the
   norm.
4. An ADR that flips this README's status from DRAFT to IN FORCE
   and records the counsel review date, the receiving party, and
   the signing workflow.

Until all four happen, contributions from anyone other than the
initial maintainer are accepted under DCO only, and held in review
if the contribution touches load-bearing IP.

## Contact

Project maintainers (either address is a valid CLA contact until a
dedicated `cla@gabbro.ca` alias is set up):

- Aaron Girard: `aaron.j.girard@gmail.com`
- Jeffrey Shragge: `jshragge@mines.edu`

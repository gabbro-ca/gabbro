# The software paper, draft

Updated 2026-11-30 23:13 MST

This directory holds a draft of the project's software paper in the
form the Journal of Open Source Software (JOSS) asks for: `paper.md`
(Markdown with a YAML front matter) and `paper.bib` (BibTeX).
`docs/phase-8-handoff.md` sect. 2 asks for a paper draft, JOSS or a
*Geophysics* software note; this is the JOSS form. The maintainer is
drafting a *Seismica* report separately, outside this repository.

**Status: a draft for the maintainers** (the two named in ADR 0005).
It has not been submitted, built, or reviewed. Its body is 1750 words
counted with `split()` after the front matter (code block and display
equation included; 1713 without them), inside the 750 to 1750 words
JOSS asks for; rendered citations will add some. JOSS reviews software
in a public repository, so submission follows the public release.

## What it says, and where it comes from

The paper answers three questions: why an independent, clean-room
implementation; what the licensing constraint forces on the design;
and what reproducibility means for a processing flow. It draws only
on the repository's own documents: `PLAN.md` sect. 0 to 2, 4 to 6
and 8; `docs/m8r-differences.md`; ADRs 0001, 0004, 0005, 0006, 0008,
0009, 0014, 0015, 0017, 0019, 0021, 0022 and 0036;
`docs/specs/rsf-v1.md` and the provenance sidecar spec; the guide,
tutorials and `getting-started.md`; `examples/README.md`; the phase 7
and phase 8 records; the passive sibling's `README.md`, `tool.toml`
files and `xcorr-v1.md`. The other
package is described only through those documents and cited only by
its web address and the one bibliographic entry `PLAN.md` carries.

Every number in the paper, and where it was checked on 2026-09-26:

| number | source |
|---|---|
| 67 core tools | `ls tools` and `gb list`, both 67 |
| 136 tool examples | `[[example]]` count over `tools/*/tool.toml`; `scripts/test_examples.py --build build-make`: 136 run, 0 failed |
| ten example flows, each reproduced | `scripts/test_examples.py --build build-make --flows examples`: 10 run, 0 failed, every one through `gb repro` |
| 316 cross-check checks | `make crosscheck`: 316 checks, 0 failed (the optional third reader not loaded) |
| 28 perturbation, 32 adversarial scenarios | `make scenarios` and `make adversarial`, all pass |
| the `gb why` line | a run of the paper's flow in a scratch directory |
| 54 corpus files; six significant digits | `docs/specs/rsf-v1.md`; ADR 0006; `docs/phase-1-review.md` (54 of 54, on values) |
| more than 70 contributors, no CLA | `PLAN.md` sect. 1.1 |
| about 50 tasks, tens to low hundreds of GB; 200 GB | `PLAN.md` sect. 6.2 and 6.4 |
| four false-negative rebuilds before 1.0 | ADR 0008, "Reopened, 2026-09-25" |
| 144 nodes, 1200 windows, three 124 GB cubes, 119 tasks; identical digests; 118 of 119 under SLURM | `docs/phase-7-evidence.md` sect. 2; `docs/phase-7-review.md` |
| 119 of 119 reproduced in 60 s on the synthetic | `docs/phase-8-progress.md`, entry of 2026-09-26 08:38 MDT (recorded, not rerun here) |
| 72.8 and 29.8 percent; 46 frequencies; the synthetic's curve | `docs/design/critic-review-2026-09-26.md` sect. 6 |
| cycle slips above 2 Hz; pairs under 0.383 wavelengths read slow; the re-pick; 2.7 percent | ADR 0066; `docs/phase-8-progress.md`, entry of 2026-09-27 14:05 MDT |
| a DOI expected in October 2026 | `docs/phase-8-handoff.md` sect. 4; `docs/phase-7-review.md` |

## Placeholders and open decisions

- `date:` in the front matter. The ORCIDs are in (the maintainer,
  2026-09-26 11:51 MDT): Girard 0000-0002-1455-2514, Shragge
  0000-0002-1986-0399.
- The Acknowledgments section: funding, the WA DNR data
  acknowledgment, and whether the authorship offers of ADR 0036
  (`docs/design/authorship-offers.md`, written for the *Seismica*
  report) extend to this paper. O'Connell's work is cited here; Ahmed
  Ahmed's accepted offer concerns work the paper does not describe.
- The order is Girard first, Shragge second, for now (the maintainer,
  2026-09-26 11:51 MDT). A corresponding author is not yet named; Shragge's
  affiliation is ADR 0005's "Colorado School of Mines" and nothing
  more.
- Ahmed M. Ahmed is third and Daniel R. H. O'Connell fourth (the
  maintainer, 2026-11-30 23:06 MST): the authorship rulings of that day
  extend to this paper, and `CITATION.cff` names the same four.
  O'Connell's ORCID is in (0000-0001-6189-2274, the maintainer,
  2026-11-30 23:13 MST), and he is retired, which the front matter
  gives as his affiliation. Ahmed's ORCID is in (0009-0007-4462-8173,
  supplied by him on 2026-12-01, entered 2026-12-01 11:25 MST).
- `paper.bib` is the maintainer's (2026-09-26 11:57 MDT): every entry
  completed and checked against its publisher, DOI registry, standards
  body or upstream repository, `fomel2013`, `slurm` and `numpy`
  included. One entry stays marked UNVERIFIED in the file:
  `shragge2026`, whose report number, URL and file-name spelling are
  still to be confirmed.
- The framing. `PLAN.md` sect. 1.5 asks that user-facing text not
  call the project a rewrite of the other package; the paper names
  it as the package whose processing model this one keeps. The plan
  asked for counsel's review before the first public release; since
  its amendment of 2026-11-05 that review is not a gate on a release
  and may be sought beside development (noted 2026-12-01, issue #183).
- The WA DNR DOI, once it exists.
- The passive batch 2 fixes were on a branch awaiting the core tag
  when this was drafted; they have since merged, and passive `main` is
  green on the card (critic review sect. 6, noted 2026-09-26 11:51 MDT). The
  29.8 percent map bias was measured on the 64-window synthetic, and
  the paper's 2.7 percent (2026-09-27) on the same; the ci example
  runs 192 windows and claims its map from 0.5 to 5 Hz. Whether the
  paper quotes the one or the other is the maintainers' call.

## Building it

Nothing was built or installed for this draft, and no web page was
consulted, so what follows is the JOSS toolchain as its documentation
has described it, not rechecked; confirm it against the current
author guide. It can be run in two ways:

- the Open Journals draft action in GitHub Actions
  (`openjournals/openjournals-draft-action`, with `journal: joss` and
  `paper-path: docs/paper/paper.md`), which uploads the rendered PDF as a
  workflow artifact;
- the `openjournals/inara` Docker image, run from the repository root:

  ```sh
  docker run --rm --volume "$PWD/docs/paper:/data" --user "$(id -u):$(id -g)" \
      --env JOURNAL=joss openjournals/inara
  ```

  which writes `paper.pdf` beside `paper.md`.

During review, the editorial bot builds the same PDF on request. The
ORCID and date placeholders are not valid values and must be replaced
before a build is expected to pass.

## The policy gates

The paper must name the project, so it lives under `docs/`, which
`scripts/check_hardcoded_name.py` already allows for the same reason
(it was drafted as `paper/`, which the gate refused).
`scripts/check_no_m8r.py` passes, printing the paper's uses of the
other package's name as review notes, which do not fail. The `reuse`
tool is not installed in this environment, and `check_provenance.py`
does not examine Markdown or BibTeX.

# ADR 0073: The maintainer's own pickers come in under rule 4: `pickheatmap`, and `pickpanel method=ridge`

**Status:** accepted, as proposed
**Date:** 2026-11-15 (proposed), 2026-11-17 09:43 MST (accepted)
**Deciders:** aaronjgirard
**Supersedes:** ADR 0055 (`pickpanel` is the guided maximum),
for its exclusion of the maintainer's pickers; its Note 1
stands
**Related:** `docs/specs/surface-wave-v1.md` sect. 9 D3,
`docs/specs/crossing-heatmap-v1.md`, `docs/design/cwp-cteam-audit.md`
(rule 4, and the Kilauea_ambient section), `tools/pickpanel/tool.toml`

Updated 2026-11-17 09:43 MST

## Context

This ADR decides whether pickers the maintainer wrote himself may
enter gabbro without a publication. ADR 0055 (2026-09-24) kept
`pickpanel` to the guided maximum and left the tree's Q-score
Viterbi and cosine-kernel heatmap pickers out, on provenance: they
were unpublished, and the audit asked for "their own audit or their
own literature anchors". It named two routes to a second picker: the
maintainer publishes his, or a path search from published methods is
anchored. A day later, on 2026-09-25, the maintainer ruled that an
`M*.c` program he wrote himself is clean and may be read (the audit's
rule 4), and that one never published is put to gabbro as his. ADR
0055 predates that ruling, and its provenance constraint is the one
rule 4 answers.

On 2026-11-15 he asked for the pickers of the 2023 Kilauea work to be
in gabbro, and stated that `Mheatmap_dispersion.c` and
`Mbessel_disp.c` are his. Two of those pickers are the kind ADR 0055
left out:

1. the cosine-kernel heatmap picker of the delivered chain,
   `DELIVERABLES/src/Mheatmap_dispersion.c`;
2. the continuity-tracked ridge of the 2026-09-28 review,
   `REV1/c4_disp/c4_ridge.py`: a Viterbi path through the maxima of a
   dispersion image, the image-analysis picking of Yao, van der Hilst
   and de Hoop (2006) and of the practice Foti and others (2018)
   review.

## Decision

1. **Rule 4 covers the maintainer's pickers as it covers his other
   programs.** A picker he wrote himself enters with his statement,
   its source named in the provenance log and its port held to his
   numbers, as `ftan` and `eikonal` did. A publication is no longer
   the condition; an anchor is still cited where one exists.
2. **`pickheatmap`** is the heatmap picker, a tool of its own
   (`crossing-heatmap-v1.md`), since it reads zero-crossing dots and
   not a panel.
3. **`pickpanel method=ridge`** is the continuity-tracked ridge, next
   to the guided maximum (`method=guided`, the default, unchanged),
   since both turn a panel into a curve. It lands in its own change.
4. **Note 1 of ADR 0055 stands.** No picker has been compared with
   another on gabbro's panels. The maintainer's record bears on two
   of them, on one data set: the heatmap's per-pair picks followed
   its prior (`report/FINDINGS.md`, sect. 5.3 and 9.1), and the
   ridge replaced the row maxima and corridors of the array-wide
   beams, returning 981 to 1016 m/s on a 1000 m/s synthetic (sect.
   9.4). A user choosing a picker still has no general ranking.

## Consequences

- `pickpanel`'s description loses "the only picker here", and
  surface-wave D3 points here.
- The Q-score of `Mbessel_disp.c`'s curves comes in as
  `pickheatmap`'s seed. The Q-score Viterbi picker of the CWP_CTEAM
  tree is not part of this ADR, and it stays out until the
  maintainer asks for it.
- The dots producer, `Mbessel_disp.c`, comes in as `zerocross`. It
  carries a GPL v2 line, so its port waited for the maintainer's
  relicensing statement, given 2026-11-17 (the audit's Kilauea_ambient
  section); `pickheatmap` also reads the dots the program already
  made.
- `zerocross` reads ZR and RZ with $J_1$, which `pickdisp` defers:
  every crossing is matched to every zero, so the sign of $J_1$ never
  enters, the route ADR 0072 (decision 6) left to its own tool.
- On acceptance, ADR 0055's status reads "superseded by ADR 0073 for
  the maintainer's pickers", and its Note 1 is quoted here.

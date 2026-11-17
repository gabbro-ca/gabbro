# ADR 0055: `pickpanel` is the guided maximum, the one picker with a published anchor, and no quality judgment is implied

**Status:** superseded by ADR 0073 for the maintainer's pickers (2026-11-17); its Note 1 stands
**Date:** 2026-09-24
**Deciders:** aaronjgirard
**Related:** `docs/specs/surface-wave-v1.md` sect. 3, sect. 6 and
sect. 9 D3 (and D7), `tools/pickpanel/tool.toml`,
`docs/design/cwp-cteam-audit.md` ("Dispersion, ledger item 10"),
`PLAN.md` sect. 9 rule 1

Updated 2026-11-17 09:43 MST

Backfilled on 2026-09-26 from `docs/specs/surface-wave-v1.md` sect. 9
D3, "RULED 2026-09-24, the maintainer: stays pinned, with both notes
below", one of the eighteen D items ruled on 2026-09-24 and
2026-09-25.

## Context

The maintainer's tree carried several dispersion pickers: the
Q-score Viterbi and cosine-kernel heatmap pickers among them. They are
unpublished methods, and the audit said "the six pickers need their
own audit or their own literature anchors". v1 pinned the guided
maximum: per frequency, the panel's maximum restricted to a corridor
around the previous pick, walked outward from a start bin, ended where
the corridor maximum falls below `qmin=`. It is the picker of every
MASW practice, made automatic by the corridor, and claims no
optimality.

## Decision

Stays pinned, with two notes the ruling added.

**Note 1, why there is only one picker.** "This is a provenance
constraint, not a finding that the guided maximum is the best
available method. No pickers were compared." A path search would do
better where a maximum is weakest: at mode jumps, at crossing modes,
and at low-SNR frequencies where the maximum wanders. The note is also
in `tools/pickpanel/tool.toml`, so it reaches a user choosing a picker.

**Note 2, the route that does not wait on a paper.** A second picker
need not wait for the maintainer to publish his. A path-search picker
built from published methods, owing nothing to the tree, is legitimate
under `PLAN.md` sect. 9 rule 1; what it needs is an anchor identified
and pinned, which has not been done.

## Consequences

- One picker, chosen for provenance, not for quality; nobody should
  infer a comparison that was never made.
- Either route to a second picker is open: the maintainer publishes
  his, or a published path-search method is anchored and implemented.
- A guided maximum wanders on a weak panel, and `qmin=` is the
  parameter meant to stop it. Whether a fraction of the panel's global
  maximum is the right floor is surface-wave D7, raised on 2026-09-25
  and not decided.

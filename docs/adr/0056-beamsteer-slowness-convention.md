# ADR 0056: `beamsteer`'s slowness points along propagation on a Cartesian grid, and backazimuth is the plot's conversion

**Status:** accepted
**Date:** 2026-09-24
**Deciders:** aaronjgirard
**Related:** `docs/specs/surface-wave-v1.md` sect. 4 and sect. 9 D4
(and D6), `tools/beamsteer/tool.toml`, ADR 0054 (D2)

Updated 2026-09-26 08:21 MDT

Backfilled on 2026-09-26 from `docs/specs/surface-wave-v1.md` sect. 9
D4, "RULED 2026-09-24, the maintainer: stays pinned, with the
cross-reference below", one of the eighteen D items ruled on
2026-09-24 and 2026-09-25.

## Context

`beamsteer` computes the semblance of a window over a grid of
horizontal slowness $\vec p = (p_x, p_y)$. A slowness vector can point
the way the wave travels or the way it comes from, and the grid can be
Cartesian or polar. Cole's disc plots put apparent slowness on the
radius and azimuth around it. A flipped convention is "the silent bug
in array processing because a flipped plot looks entirely reasonable".

## Decision

Stays pinned: $\vec p$ points along propagation, the grid is
Cartesian ($p_x, p_y \in [-p_{\max}, p_{\max}]$, `np=` points a side),
and backazimuth, $\vec p$ reversed, is the plot's conversion. The 180
degree hazard is closed in `tools/beamsteer/tool.toml` by the defining
equation rather than by an adjective: a wave reaching receiver $j$ at
$t_0 + \vec p \cdot (\vec x_j - \vec x_0)$ peaks at $\vec p$.

The ruling adds a cross-reference to D2 "so that nobody tidies this":
`beamsteer` samples uniformly in slowness and `dispersion` uniformly in
velocity, opposite choices in neighbouring tools, and both are right.
`beamsteer` resolves a two-dimensional slowness vector, for which a
Cartesian slowness grid is the natural sampling and a polar one is
degenerate at the origin; `dispersion` produces a one-dimensional axis
that is picked and plotted in velocity.

## Consequences

- The polar picture (apparent velocity and backazimuth) is drawn by
  the plot layer, not computed by the tool.
- Harmonising the two tools' sampling would make one of them worse,
  and the spec says so at both items.
- The convention lives in the tool's description, not in the output
  header. Recording directional conventions in headers is
  surface-wave D6, raised on 2026-09-24 and not decided.

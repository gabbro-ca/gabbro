# ADR 0039: The correlator computes the upper triangle on the devices and fills the lower on the host, with masters balanced by pair count

**Status:** accepted
**Date:** 2026-09-14
**Deciders:** not named; the maintainer's directive of 2026-09-14 left the choice to the spec ("the spec picks one"), and the spec made it
**Related:** `gabbro-passive/docs/specs/xcorr-v1.md` sect. 1 (requirements 4 and 5), sect. 4, sect. 7 and sect. 11 ("Taken"),
`docs/phase-7-handoff.md` sect. 2 and 5,
`docs/design/cwp-cteam-audit.md` ("Target design, the maintainer's
directive of 2026-09-14"), ADR 0038, ADR 0045 (the memory addendum)

Updated 2026-11-30 12:17 MST

Backfilled on 2026-09-26 from `xcorr-v1.md` sect. 7, "The decision
the audit left open: how requirements 4 and 5 coexist".

## Context

The maintainer's target design for the correlator requires multi-GPU
throughout, unconditionally (requirement 4), and Hermitian symmetry
exploited wherever it is exact and only there (requirement 5). The
involution $C_{ij}(A, B) = (-1)^{h}\thinspace\overline{C_{ji}(B, A)}$ pairs
$(m, r)$ with $(r, m)$, and the tree's code demanded `ngpu=1` for its
symmetry shortcut because masters partitioned across devices put a
pair and its partner on different cards. The audit recorded two
candidates: partition by pair-block, or compute the upper triangle
per device and fill the lower on the host. The phase 7 handoff said
the spec picks one.

## Decision

The spec's decision: "upper triangle on the devices, involution fill
on the host, with masters assigned by balanced pair count." When `sym`
is active each device computes only the pairs $r \ge m$ for its
masters, and the host applies the involution while assembling the
output, at one conjugate and a sign per filled element in a pass the
assembly makes anyway. Masters are assigned by the summed row lengths
$n_r - m$, greedy, longest remaining row first, so the triangle does
not starve the device holding the tail.

Pair-block partitioning was rejected: it breaks the read-once
broadcast's simplicity for no gain, since the broadcast sends every
window to every device regardless, and it complicates the `masters=`
subset case.

## Consequences

- The shortcut and multi-GPU coexist; with `sym` inactive every row
  has equal length and the scheme reduces to plain master
  partitioning.
- The host fill adds no device memory and touches each output element
  once.
- The available saving is a factor of two overall, and only where the
  sect. 4 conditions hold (same file for both roles, the full master
  set, `norm=decon` off); `sym=y` silently does nothing otherwise.
- The memory addendum of 2026-09-17 kept this partition inside each
  master batch, capped by each device's share, and moved the fill to
  row arrival (ADR 0045).

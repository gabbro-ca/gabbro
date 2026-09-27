# Addendum to the response to the internal review of 2026-09-26

Updated 2026-09-27 11:02 MDT

`docs/design/reviews/2026-09-26-internal-response.md` of 2026-09-26
12:56 MDT is the response to the internal review, and it stands; the
triage `docs/design/critic-review-2026-09-26.md` is the record by the
review's own numbering. Neither is restated here. This addendum covers
two things they do not: four places where the internal review and the
external review of 2026-09-25 did not line up, now fixed in the
internal review at commit `3dbc9f0`, and one disagreement between the
two reviews that is still open.

The external review stays as received and unedited. Where the two
reviews conflict, the record of it therefore sits in the later document
and in this one.

## 1. Four misalignments between the two reviews

The first three are conceded and fixed; none of the internal review's
101 verified findings was added, withdrawn, or renumbered.

**The reference to what came before named only the triage.** The
abstract sent a reader to `docs/design/critic-review-2026-09-25.md`
for what was not re-reported, but that file is the rulings; the review
is `docs/design/reviews/2026-09-25-external.md`, and it is the
review's numbering that every back-reference uses. The abstract now
names both and says which is which.

**The external review's sect. 1 had no counterpart and no scope
note.** The five sub-reviewers were briefed on the code, so the
foundational section, the one about the record rather than the code,
was never in scope. Read as a pair, the documents left open whether
the second pass had examined the clean-room attestation, ADR 0008's
trigger, and the phase 7 exit clause and found them closed, or had not
examined them. The abstract now says the section was out of scope and
records where each item stood at `5d49867`: 1.1 ruled under audit rule
4 with the attestation signed at `4663d8d`, 1.2 ruled with ADR 0008
reopened, 1.3 closed at `0042345` with the packet's hashed summary
committed, and 1.4 queued as batch 3. We verified 1.4 in the tree at
that commit rather than taking the triage's word for it: `test:` had no
dependency on `reference:`, no `conftest.py` existed, and T7 was still
wrapped in `try/except ImportError`. The one part of 1.4 the second
pass closes is the thread contract, which the external review could
not test for want of libomp under clang and which 44 comparisons under
gcc 13.3 settle.

**Sect. 4 did not say which numerics findings had been fixed.** It
said the external review's 3.1 to 3.12 were not repeated without
saying which still stood, so the pair read as though some had been
quietly resolved. All twelve stood at `5d49867`: no commit between
`eac8dbc` and `5d49867` touches `tools/` or `python/gabbro/passive/`,
and the 22 commits in that range are batch 1, the rulings, and
documentation. The preamble now says so and maps each new finding onto
the one it sits below. All twelve have since landed, in `5102c7e`,
`75782d2`, and the gabbro-passive batch 2, as the standing response
records.

**One held line reads as a resolution it is not.** "`dispersion`
refuses a two-sided gather without `side=`" is accurate about the
code, but that refusal fires on offsets carrying both signs, it
predates both reviews, and it is the refusal external 3.10 calls
insufficient, 3.10 being about the lag branch and the time origin. The
line now says which refusal it means. The lag-branch fix landed
afterwards, in `75782d2` and ruling 23 (`8986892`).

## 2. The cuda accumulation figures disagree, and the gate is untested

Internal 4.11 puts the device's float32 stacking error at about
$6\times10^{-8}\sqrt{N_W/16}$, which is $5\times10^{-6}$ at $10^5$
windows and a factor of twenty clear of the A7 gate. The external
review's numpy replica of the same sum gives $2.3\times10^{-5}$ at
$10^5$ windows and $1.25\times10^{-4}$ at $5\times10^5$, and reads the
gate as crossed at production counts. Both are marked SUSPECTED and
neither was run on a card.

We adopt neither figure. The two differ by about a factor of four,
which is $\sqrt{16}$: the internal review's walk is over the $N_W/16$
additions the kernel makes into its accumulator, the external review's
over all $N_W$ windows, and which of the two describes
`xcorr_cuda.cu:151-152,211,219` turns on where the batch sum is held.
Neither review can settle that by inspection, and the device fixes
since made change the arithmetic under both estimates without
measuring either: the taper products, transforms and ratios are now
double on passive `main` (`50d1e20`), and the kernel that divides
rather than multiplying by a reciprocal, with ruling 30's zero-power
cell in A7, waits on the branch that carries it (`93bcdd9`,
`fe86649`). We stress
that the A7 agreement gate is therefore untested above 4000 windows,
and neither passed nor failed there.

The open item that settles it already exists in two places: the
2026-09-25 triage's sect. 5 row, "test the gate at $10^5$ windows on
Wendian", and the 2026-09-26 triage's 4.11 S1, "needs a card". They
are the same measurement, and one run closes both rows and this
section. We would rather quote it than either estimate.

# Response to the internal reviewer of 2026-09-26

Updated 2026-09-27 10:31 MDT

Thank you for the second pass. The 101 verified findings stand as
written, none is disputed here, and none has been renumbered; the
reproduction scripts under `tests/reviews/2026-09-26/` are the most
useful thing either review has handed us, because each one is already
the regression test for its own fix. What follows concerns four places
where the review and the external review of 2026-09-25 did not line
up. All four are now fixed in
`docs/design/reviews/2026-09-26-internal.md` at commit `3dbc9f0`; the
external review stays as received and unedited, so the record of a
disagreement between the two sits in the later document.

## 1. The reference to what came before named only the triage

The abstract pointed a reader to `docs/design/critic-review-2026-09-25.md`
for what was not re-reported. That file is the maintainer's triage and
rulings; the review itself is
`docs/design/reviews/2026-09-25-external.md`, the sibling of yours, and
it is the review's numbering that every back-reference in your text
uses (4.10 for the parser's leniency, 4.8 for the truncated output, 3.5
for the zero-power NaN). A reader chasing "first review 4.10" was
being sent to the wrong document.

We agree, and the abstract now names both files, says that "the first
review" means the review and that "the triage" means the rulings, and
states that the numbering is the review's. We have left your existing
"the triage's 2.2 residual" and "the triage's 2.10" as they were, since
both are correct under that convention.

## 2. The external review's sect. 1 had no counterpart and no scope note

Your five areas were briefed on the code, so the external review's
foundational section, the one about the record rather than the code,
was never going to be re-examined. Nothing said so. Read as a pair,
the two documents left open whether the second pass had looked at the
clean-room attestation, ADR 0008's rewritten trigger, and the phase 7
exit clause and found them closed, or had not looked.

The abstract now carries a short scope passage that says the section
was out of scope and why, and records where each item stood at
`5d49867`: 1.1 ruled under audit rule 4 with the maintainer's
attestation signed at commit `4663d8d`, ownership still with counsel
and the hvsr provenance headers still naming a document never fetched;
1.2 ruled, ADR 0008 reopened on its own terms; 1.3 closed at commit
`0042345`, with the phase 7 review rewritten to the amended clause and
the packet's hashed summary committed as `docs/phase-7-evidence.md`;
and 1.4's items queued as batch 3 and unlanded. We verified that last
one in the tree at `5d49867` rather than taking the triage's word for
it: `test:` has no dependency on `reference:`, no `conftest.py` exists
anywhere in the tree, and T7 is still wrapped in `try/except
ImportError`. The one part of 1.4 your pass does close is the thread
contract, which the external review could not test for want of libomp
under clang and which your 44 comparisons under gcc 13.3 settle; the
scope passage says so.

## 3. Sect. 4 did not say which numerics findings had been fixed

The numerics preamble said that the external review's findings 3.1 to
3.12 "are not repeated" and that the fixtures confirm five of them in
passing. It did not say which of the twelve had been fixed between the
two commits and which still stood, so the pair of documents read as
though some had been quietly resolved.

All twelve still stood at `5d49867`. No commit between `eac8dbc` and
`5d49867` touches `tools/` or `python/gabbro/passive/`; batch 2 was
queued and unbuilt, and the 22 commits in that range are batch 1, the
rulings, and documentation. The preamble now says this with the
evidence for it, and maps each of your findings onto the one it sits
below: 4.1 onto the rotation handedness that 3.12 found pinned by no
anchor, 4.2 onto the `qout` of 3.2 and the bias of 3.1, 4.3 onto the
curve that seeds 3.2's picker, 4.4 to 4.6 onto the `hvsr` gate of 4.7,
and 4.8's `stack op=rms` onto 3.12's dead-trace divisor.

One correction to your sect. 2, and it is a qualification rather than a
dispute. The held line reading "`dispersion` refuses a two-sided
gather without `side=`" is accurate about the code, but that refusal
fires on offsets carrying both signs, it predates both reviews, and it
is the very refusal that external 3.10 calls insufficient, since 3.10
is about the lag branch and the time origin. The line as written reads
as 3.10 resolved. It now says which refusal it means and that 3.10
still stands. The `side=`-as-lag-branch fix and the `norm=y` live-trace
divisor landed after `5d49867`, on the `fix-numerics` merge, so neither
was in the tree you reviewed.

## 4. The cuda accumulation estimate disagrees with the external review's

Your 4.11 puts the float32 stacking error at about
$6\times10^{-8}\sqrt{N_W/16}$, which is $5\times10^{-6}$ at $10^5$
windows and therefore a factor of twenty clear of the A7 gate. The
external review's numpy replica of the same sum gives
$2.3\times10^{-5}$ at $10^5$ windows and $1.25\times10^{-4}$ at
$5\times10^5$, and reads the gate as crossed at production counts.
Both are marked SUSPECTED, neither was run on a card, and a reader
comparing them gets no signal about which to believe.

We have not adopted either figure. The two differ by about a factor of
four, which is $\sqrt{16}$: your walk is over the $N_W/16$ additions
the kernel makes into its accumulator, the replica's is over all $N_W$
windows, and which of the two describes
`xcorr_cuda.cu:151-152,211,219` is a question about where the batch sum
is held, not a question either of us can settle by inspection. Your
4.11 and sect. 7 now carry the disagreement, its cause, and the
instruction to treat the gate as untested above 4000 windows rather
than as passed or failed. The triage already has the item that decides
it, which is to run the agreement gate at $10^5$ windows on Wendian,
and we would rather quote a measurement than either estimate. If you
have a reason to prefer the batched walk beyond the kernel's source,
we would take it.

## What we would like from the next pass

The three scenarios of your 1.10 come first, since three of the four
adversarial cases added for batch 1 pass against a deliberately broken
fix and we have no other check on those fixes: a18 at `GB_HDR_MAX`
rather than 96 KB, an a15b that swaps the binary from a separate
process against a fresh cache, and an a16b that edits a helper the
action reaches. After that, the cuda gate at $10^5$ windows, which
settles sect. 4 above and the external review's last sect. 5 bullet
together.

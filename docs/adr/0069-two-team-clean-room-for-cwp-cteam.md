# ADR 0069: `CWP_CTEAM` is read by a reader team that writes no code and reimplemented by a writer team that reads no tree

**Status:** accepted 2026-12-03, in part: the two-role protocol of the
Decision and the `CLEANROOM.md` amendment as written; the
institutional licence not adopted, each author's consent in its place
(the note under the date line). Proposed 2026-10-30 and ruled in
principle the same day ("make sure any agents or people who read that
code do not write anything").
**Date:** 2026-10-30
**Deciders:** aaronjgirard
**Related:** `CLEANROOM.md` sect. 1, 2 and 5; `PLAN.md` sect. 1, 3 and
8 (phase 11); ADR 0015 (the phase split), ADR 0017 (CC-BY as a
permitted source), ADR 0035 (file-by-file porting after audit),
ADR 0036 (authorship offers), ADR 0070 (phase 11 opens);
`docs/design/cwp-cteam-audit.md`; `docs/design/maintainer-attestation.md`

Updated 2026-12-03 14:56 MST

*Accepted 2026-12-03 14:56 MST, the maintainer's ruling of 2026-12-03 on
issue #65. Adopted as written: the two roles of the Decision, the
reviewer, the scope, and the `CLEANROOM.md` amendment, which is
applied with this acceptance. Not adopted: the paragraph
"Institutional licence" of the Decision, and with it part 2 of the
Context and the paragraph "On (2)". Original work of another author
in the `CWP_CTEAM` tree crosses only with that author's consent on
record, as ADR 0035 has it, and the consortium's 90 days are not
relied on. Where the Consequences say "under CWP's licence", read
"with its author's consent on record". The maintainer ruled the same
day that code of other authors comes in after the first public
release (ADR 0067, addendum of 2026-12-03).*

## Context

The clean room as written forbids reading Madagascar source at all
(`CLEANROOM.md` sect. 1), and the `CWP_CTEAM` audit extends the bar
to any file in that tree that declares itself a Madagascar derivative
or is a headerless program over `rsf.h` (audit rules 1 and 2). Under
those rules every phase 7 stream took the literature route, and the
wave and imaging half of the tree, 62 files that declare derivation
(`efdtri*`, `ewefd*`, `wem*`, `pwem*`, ETRI; `cwp_gpu` 30, `coren` 17,
`adesh` 11, `claude` 4), was left for phase 11 as "not importable:
reimplemented from the literature like everything else" (`PLAN.md`
sect. 8).

The maintainer's position of 2026-10-30 has three parts.

1. **The method.** Send one team to read the tree and write down its
   capabilities with no Madagascar information in the writing, then a
   second team, which has not seen the tree, to write the code. "Is
   that not a clean room?"
2. **The institution.** Everything in the `CWP_CTEAM` tree (not
   gabbro's own, which ADR 0067 speaks of) is sponsor-consortium
   funded and more than 90 days old, so under the Center for Wave
   Phenomena's consortium terms CWP may publish it under a licence of
   its choosing.
3. **The exposure.** "This isn't Photoshop to Photocraft": there is no
   commercial copying dispute here and the legal risk is slim.

What the record says about each.

On (1): yes. A specification wall between a team that reads and a
team that writes is the standard clean-room method, the one the
reimplementation cases `PLAN.md` sect. 1 rests on were built with.
`CLEANROOM.md` chose the stricter no-reading rule because, with one
person and agents working in one conversation, the wall could not be
shown to hold: whoever read would also write. Agents in separate
sessions change that. A reader session's context ends with the
session; a writer session is never handed the file; the record of
who read what is a log entry rather than a recollection. The wall is
enforceable by construction, which is more than most human clean
rooms can say.

On (2): the consortium terms settle the ownership and consent
question for the authors' own original work in the tree. ADR 0035's
consequence, "another author's directory needs that author's consent
on record", is replaced by CWP's licence for consortium-funded work.
They do not reach the parts of the tree that are Madagascar's: CWP
cannot relicense what it does not own, so a declared derivative is
still verdict C as code. The two-team protocol is exactly what makes
those files usable anyway: as something a reader learns from, not as
something a writer copies.

On (3): agreed as a statement about litigation. What the protocol
protects is something else, the truth of the `Apache-2.0` claim on
every file, which is the project's premise (`PLAN.md` sect. 0) and the
thing a university or a company checks before adopting. The protocol
keeps that claim true at the cost of one reading pass per program
family, and that pass is the capability inventory phase 11 needed in
any case.

The author of this ADR is not a lawyer. `PLAN.md` asks for counsel's
review of sect. 1, sect. 3 and `PROVENANCE.md` before the first public
release; this ADR and the amended `CLEANROOM.md` join that packet.
(Noted 2026-12-01 14:14 MST, issue #183: since the amendment of `PLAN.md`
of 2026-11-05 that review is not a gate on a release and may be sought
beside development; the packet is for when it is sought.)

## Decision

Two roles. No session, person or context ever holds both.

**Reader (the specification team).** May open any file in `CWP_CTEAM`
at the pinned commit, the declared derivatives included, and writes a
functional specification into `docs/specs/<name>.md`. The
specification states: the governing equations and the discretization
(scheme, order, staggering); the boundary treatment; the source and
receiver model; the I/O contract (axes, units, header keys); every
parameter's name, type, default and meaning, in our own words; the
known defects and limits; and the behaviours a test should check.
It contains no code; no pseudocode that follows the source's control
flow; no identifier other than the program's command-line parameter
names; no quoted comment or text; and no constant whose value has no
source in the literature or in the program's documented defaults.
Where the literature states the method, the specification cites the
literature and says so: the reading confirms what the group runs, it
does not replace the citation. The reader writes nothing under
`src/`, `python/`, `tools/` or any sibling's code tree, and commits
nothing but the specification and a `PROVENANCE.md` entry naming the
files read, the commit, the date and the session.

**Reviewer.** A third session, or the maintainer, checks the
specification before a writer sees it, with one question per
paragraph: could this have been written from the cited literature
plus the installed binary's behaviour? A paragraph that could not is
removed, or rewritten as a stated fact (a default, an axis
convention, a unit). The review is recorded at the head of the
specification, with its date.

**Writer (the implementation team).** Receives the specification, the
literature it cites, and black-box runs of installed binaries on data
we own (`CLEANROOM.md` sect. 2), and never the tree: no path under
`CWP_CTEAM` is mounted, attached, read or quoted in a writer session,
and a writer session that has seen the tree is closed and its work
discarded. The code carries `Provenance: original work.`, an
`Algorithm:` line citing the literature, and a `Spec:` line naming
the specification.

**Scope.** This ADR governs `CWP_CTEAM` only. Madagascar source proper
stays unread by everyone, every role included: `CLEANROOM.md` sect. 1
is unchanged. The 62 declared derivatives are read under the reader
role only, and a specification drawn from one anchors every method
statement in the literature.

**Institutional licence.** (Not adopted at the acceptance of
2026-12-03: each author's consent on record takes its place; see the
note under the date line.) CWP's right to publish consortium-funded
work more than 90 days old is recorded as the maintainer's ruling of
2026-10-30. It replaces per-author relicensing consent for original
work in the tree. The authorship offers (ADR 0036,
`docs/design/authorship-offers.md`) are a separate question and
remain owed.

**`CLEANROOM.md` amendment, applied on acceptance.** Sect. 2 gains
the bullet: "The maintainer's `CWP_CTEAM` tree, under the two-role
protocol of ADR 0069: read by a reader session that writes no code,
implemented by a writer session that reads no tree, with a reviewed
functional specification between them." Sect. 5 gains: "A reader
session records every file it opened in `PROVENANCE.md`; a session
that has opened the tree contributes no code to the repository."

## Consequences

- `docs/design/cwp-cteam-audit.md` re-pins at `3678185` (phase 11's
  step 0, ADR 0070) and its verdicts change meaning. A and B cross as
  code, under CWP's licence. C stops meaning "barred at any price"
  and means "read by a reader, written by a writer from the
  specification". ETRI is read the same way.
- `PLAN.md` sect. 8 phase 11's "reimplemented from the literature
  like everything else" gains the specification: literature, plus a
  reviewed account of what the group actually runs, which the papers
  do not give (parameter sets, geometry handling, boundary settings,
  output conventions).
- The literature route is still the first route. The reader role
  exists for what the literature does not say; the rule that every
  method statement cites the literature keeps it from growing into a
  translation service.
- Two risks, each with its control. A specification that paraphrases
  code is a derivative: the reviewer's question is the control, and
  the specification's provenance header makes the reading auditable
  after the fact. A writer session that is handed the tree by
  accident: the rule that such a session is closed and its work
  discarded, and the mount list of a writer session, which names no
  `CWP_CTEAM` path.
- Cost: one reader pass and one review per program family before a
  writer starts. The first two specifications written under this
  protocol go into the counsel packet as the worked examples.

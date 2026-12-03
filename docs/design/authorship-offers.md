# Authorship offers: the running list

**Status: live document.** Created 2026-09-14 at the maintainer's
direction. **Updated 2026-12-03 14:26 MST.** This is the record of every authorship offer the
Seismica software report owes, what each offer hinges on, and
where it stands. Update the status column here as offers are
sent and answered; the audit
(`docs/design/cwp-cteam-audit.md`, Authorship section) holds the
rules and their history, this document holds the state. Sending
the offers is the maintainer's to do.

## The rules, in brief

Full reasoning in the audit; the operative points:

1. **The trigger is access to unpublished work, not the header
   field** (ruling 2026-09-14). A `Provenance:` line naming an
   external author always triggers an offer; an `Algorithm:`
   line triggers one only where that author's unpublished code
   sits in the tree gabbro's maintainers hold, measured as "is
   their code in the tree", deliberately not "did anyone open
   it". Published literature at arm's length is citation only.
2. **Offers are opt-in; a declined offer becomes an
   acknowledgment.**
3. **Ordering:** direct committers first by lines added, then
   ported-from authors by the line count of the gabbro tools
   whose provenance names them.
4. **Timing (provisional, 2026-09-14):** an offer follows
   committed intent, so a tool with an accepted spec naming an
   upstream author counts at submission even if the port is
   unwritten. Expected to be reshaped by what the upstream
   authors say; revisit when the first offer comes back. **Ruled
   2026-11-30: an offer follows work that is done.** A tool that is
   not written brings no offer yet.

## Offers owed

*Ruled by the maintainer on 2026-11-30, the day before the first
public release (from 12:11 MST to 23:13 MST), and the table's
status column says so row by row. Ahmed M. Ahmed, who accepted on
2026-09-25, is the third author, after the two maintainers. Daniel
R. H. O'Connell, whose HVSR code the HVSR tool was built from, was
offered authorship and accepted on 2026-11-30, and is the fourth.
Pandey is acknowledged in the paper, for the interferometry work of
his thesis, and made no offer. No one else is made an offer now, since
the work their rows hinge on is not done: Young, Pels, Davis, Oren and
Powell, each taken up again when its tool is written. No offer is owed
and not sent.*

| person | what we hold | hinges on (tools) | hinges on (publications) | phase | status |
|---|---|---|---|---|---|
| Daniel O'Connell (Harvard, MIT, LANL per the Zenodo record) | the `hvsr/` port was written with his IDL workflow in hand; the only real `Provenance: derived from` in the tree | the HVSR tool (one core, two backends), `third_party/hvsr/MANIFEST.toml` | O'Connell (2026), Zenodo, doi:10.5281/zenodo.19929263, CC-BY-4.0; O'Connell and Girard (2026), *Seismica* 5(2), doi:10.26443/seismica.v5i2.3013, **published 2026-09-10** (was "submitted"; updated 2026-09-25 10:38 MDT) | 7 | **OFFERED AND ACCEPTED 2026-11-30.** Fourth author, after Ahmed M. Ahmed (ruled 2026-11-30; he gave the maintainer his word that day) |
| Cullen Young | `cullenyoung/`, five plane-wave encoding programs, read 2026-09-14 | the phase 11 encode and inject pair (plane-wave source/receiver encoding) | CWP-990 (MSc thesis, 2022); CWP-1036; *Energy & Fuels* (2022) | 11 | **no offer yet** (ruled 2026-11-30: the work is not done; taken up again when the tool is written) |
| Adesh Pandey | `adesh/`, his directory in the tree (barred, never opened) | the phase 7 dispersion transforms and pickers on the OBN routes | PhD thesis, CWP-1056 (its copyright page prints 2025; posted by CWP in April 2026); Pandey and others (2025), *GJI* 242(3) ggaf271; Pandey and others (2025), *GJI* 243(2) ggaf351 | 7 | **acknowledged, no offer** (ruled 2026-11-30, see the log) |
| Madeleine Pels | `MadeleineP/`, her directory in the tree (barred, never opened) | phase 11 ETRI and modal separation | Pels, Shragge and Girard (2026), *Geophysics* 91(4), KS99-KS115 | 11 | **no offer yet** (ruled 2026-11-30: the work is not done; taken up again when the tool is written) |
| Daniel Davis | `daniel/` and `ifdgfield/`, his I-FDG implementation in the tree | the I-FDG suite, deferred while in active development (ruling 2026-09-14) | Davis, Shragge, de Ridder, Girard and Pandey (2026), *GJI* 245(3), ggag146 | later (was 7) | **no offer yet** (ruled 2026-11-30: the work is not done; taken up again when the tool is written) |
| Can Oren | ETRI code in `adesh/ETRI/` and `cwp_gpu/` (barred at any price, the tree's one verdict C) | the phase 11 ETRI reimplementation from the literature | Shragge, Girard, Oren and Krahenbuhl (2024), *Geophysics* 89(4), KS119-KS128, doi:10.1190/geo2023-0569.1 | 11 | **no offer yet** (ruled 2026-11-30: the work is not done; taken up again when the tool is written) |
| Cameron Powell | `cameron/`, viscoelastic and elastic FD work (flagged, unread) | phase 11 viscoelastic modeling and its Double Absorbing Boundary (DAB) | Powell (2017), M.Phil. thesis (Master of Physics), School of Physics, The University of Western Australia, 82 pp., supervised by Shragge | 11 | **no offer yet** (ruled 2026-11-30: the work is not done; taken up again when the tool is written); citation pinned 2026-09-15; Shragge supervised, so the offer can route through him |
| Ahmed Ahmed | `m8r_specfem2d/`, his SPECFEM2D bridge, landed 2026-09-21 and **read** 2026-09-24 with his consent; the only upstream code in the tree we have actually opened | the phase 12 SPECFEM bridge; `rsf_io.py` also stands as the independent check on `docs/specs/rsf-v1.md` | Ahmed, Tsvankin and Liu (2026), *The Leading Edge* 45(9), 689 to 702, "Time-lapse seismic monitoring of elastic reservoir parameters and saturation using multitask and transfer learning" (supplied by the maintainer 2026-11-30; not yet checked against the publisher, and its DOI not yet entered. Its author says, 2026-12-01, that the paper did not use the bridge, so the bridge owes it no citation) | 12 (was 11) | **OFFERED AND ACCEPTED 2026-09-25.** The first offer of the eight to be both sent and answered. His relicensing consent was already given separately: Apache-2.0, in person, 2026-09-24. **Third author**, after the two maintainers (ruled 2026-11-30) |

## Conditional

| person(s) | condition | hinges on | status |
|---|---|---|---|
| The Garvey and others TLE authors (Garvey, Girard, Shragge, Yuan) | join O'Connell's offer only if the TLE paper's content is used in the HVSR tool | the bracketed placeholder citation in the `hvsr/` source, resolved when the paper (in press, *The Leading Edge*) appears | **waiting on the paper** |

## Citation only, confirmed

No offer is owed; ordinary scholarship. Confirmed 2026-09-14
against the adopted test (no unpublished code of theirs in the
tree): Sjoerd de Ridder (Leeds), Richard Krahenbuhl, Issa,
Lumley and Pevzner (2017). The same applies to every
arm's-length published source the provenance headers cite
(Claerbout, Cole, Draganov, Thomson, Konno and Ohmachi,
Nakamura, Magrini, Kastle, Greengard and Lee, Pinkall and
Polthier, Meyer, and so on).

The maintainer's own work (Girard 2019; Girard and Shragge
2020a,b; Girard, Shragge and Olofsson 2023; Girard and others
2024) triggers nothing, being his.

## Log

- 2026-09-14: document created; seven offers owed, one
  conditional, none sent.
- 2026-09-25: **Ahmed Ahmed offered and accepted**, the first of the
  eight to be sent and answered. Seven remain owed and unsent. His
  publications are still unpinned and are the one gap in his row.
- 2026-09-24: Ahmed Ahmed added, the eighth offer owed. His work
  postdated the audit's old pin and was invisible until the pin
  moved. He is the first upstream author to grant relicensing
  consent (Apache-2.0), and the first whose code the project has
  read rather than held unopened, both on 2026-09-24. Consent and
  the offer are separate questions, per rule 2 and the audit's
  sect. 1 rule 3: the grant does not discharge the offer. His
  publications are unpinned and are the one gap in the row.
- 2026-10-20 11:15 MDT: Nicholas Dorogy, the outside reviewer of 2026-10-15,
  is acknowledged in both paper drafts and owed no offer. He
  contributed a hands-on review and no code, and the rules name
  only direct committers (rule 3, by lines added) and upstream
  authors whose unpublished work the tree holds (rule 1). Should
  he commit code, he joins the roster by lines added, as any
  contributor does.
- 2026-11-30 12:11 MST: **the maintainer's rulings before the first public
  release.** Daniel O'Connell, Cullen Young and Adesh Pandey are
  acknowledged and made no offer. Ahmed M. Ahmed is the third author
  of the software and of the paper, after Aaron Girard and Jeffrey
  Shragge; `CITATION.cff` names the three. Madeleine Pels, Daniel
  Davis, Can Oren and Cameron Powell are made no offer now, since the
  phase 11 and I-FDG work their rows hinge on is not done; each row is
  taken up again when its tool is written. The provisional timing
  rule (rule 4) is thereby ruled the other way, and ADR 0036 carries
  the amendment. Nicholas Dorogy stays acknowledged, as the entry of
  2026-10-20 has it.
- 2026-11-30 23:05 MST: **Daniel R. H. O'Connell offered and accepted**, the
  second after Ahmed M. Ahmed. The maintainer's ruling: he is an
  author, since his HVSR code was used to build the HVSR tool, and he
  approved the same day, by word to the maintainer. He is the fourth
  author, and `CITATION.cff` names the four. This replaces the
  acknowledgment the entry before this one gave him. Young and Pandey
  stay acknowledged; Pandey for the interferometry work of his thesis,
  which the paper cites.
- 2026-11-30 23:13 MST: **Cullen Young is moved from acknowledged to no offer
  yet** (the maintainer's ruling). His work was conical-wave imaging
  for DAS VSP, and the plane-wave encoding programs of his directory;
  no tool of the release does either, and the encode and inject pair
  his row hinges on is phase 11 and not written. He joins Pels, Davis,
  Oren and Powell, taken up again when the tool is written. Also
  supplied by the maintainer the same evening: O'Connell's ORCID
  (0000-0001-6189-2274; he is retired), the number of Pandey's
  thesis (CWP-1056), and a first publication for Ahmed's row.
- 2026-12-01 11:25 MST: **Ahmed's answers of 2026-12-01**, passed on by the
  maintainer. His ORCID is 0009-0007-4462-8173, now in `CITATION.cff`
  and the paper's front matter. His paper in *The Leading Edge* did
  not use the SPECFEM port, so it is not cited for the bridge. He also
  says a bridge of his for SPECFEM3D is ready and under test by
  Jeffrey Shragge, and asks whether gabbro should include it: the
  maintainer's ruling, not yet made, and nothing of that bridge has
  been read.
- 2026-12-03 14:26 MST: **the entries from 2026-11-30 on reach main.**
  They were written on the branch of the release entry, which was
  held when the day of the release moved, so main kept calling
  O'Connell's offer owed and not sent after he had accepted. The
  maintainer on 2026-12-03, asked what the release waits on: some of
  the HVSR code was O'Connell's, "hence his authorship", and the
  record is to say so. Nothing else changes: the four authors are
  Girard, Shragge, Ahmed and O'Connell.

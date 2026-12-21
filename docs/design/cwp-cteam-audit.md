# CWP_CTEAM license and provenance audit

**Status:** open, started 2026-09-14. This is the audit the phase 7
handoff (sect. 2, "The CWP_CTEAM question") and
`docs/design/passive-suite.md` sect. 1 require. Nothing from
`~/CWP_CTEAM` crosses into gabbro until its row below is filled in
with a verdict. The tree is the maintainer's center's unpublished
code at `github.com/aaronjgirard/CWP_CTEAM`, 242 MB, 817 source
files.

**Updated 2026-12-20 11:31 MST.**

**The tree this audit describes is pinned at commit
`b355e4251475cbd7b4e3c1da8ce10082e70059f1`, branch `main`, dated
2026-12-03.** The pin moved there on 2026-12-20 in two steps (step 0
of phase 11, ADR 0070). A row written before that date was read at
the pin of its day and is as of that pin; the two sections at the end
of this document, "The re-pin at `3678185`" and "The re-pin at
`b355e42`", name every path of an earlier row that moved, and what
moved in it. The pin exists because the maintainer is
considering a cleanup pass over the tree, and a cleanup would
otherwise silently invalidate the rows. With the SHA pinned the
cleanup can happen whenever he likes and the audit stays
checkable.

**Pin history.** The audit was pinned at
`49992cfdbd7a664f8b51a5a06d72100c421990dd` (2026-08-27) from
2026-09-14 until 2026-09-24. Everything above that SHA in this
document was read at it, and moving the pin does not re-open any
row: the three commits between the two pins touch nothing any
existing row names. They are `1db9846` (2026-09-16, an empty
`ahmedahmed/test.txt`), `dc49f6d` (2026-09-21, the whole of
`m8r_specfem2d/`), and `6811150` (2026-09-21, a `.gitignore` line
for `.DS_Store`). The pin moved because the second of those is
real work by a new upstream author that the old pin made
invisible, which is the failure mode a pin is supposed to prevent
and, left alone, would have caused: the phase 12 modelling
question was asked on 2026-09-24 against an audit that could not
see the answer sitting in the tree. **Re-pin whenever an upstream
author lands work, not only when the maintainer cleans up.**

The audit was pinned at
`681115072a289b3cbff64eedd5e4ea1c96054786` (2026-09-21) from
2026-09-24 until 2026-12-20. The move to `3678185` is not like the
one before it: 46 commits and 244 paths lie between the two pins (31
added, 29 changed, 183 deleted, one renamed), and some of them are
files that earlier rows name. No verdict changes; the line counts of
those rows do, and the section at the end lists them. The tree went
from 1292 files to 1140, most of the difference being generated data
that stopped being tracked. On the day of the move the checkout of
`~/CWP_CTEAM` was already 13 commits past the new pin, at `b355e42`
(2026-12-03); what those commits added is named at the end of that
section.

The pin moved again the same day, to
`b355e4251475cbd7b4e3c1da8ce10082e70059f1`, on the maintainer's word:
13 commits and 41 paths (23 added, 18 changed), among them a whole
new directory, `e3dtopo/`. The last section of this document has its
rows. `b355e42` was the head of `main` at the remote on 2026-12-20.

Two rules govern the order of work, both from `passive-suite.md`
sect. 1:

1. The header grep over the whole tree runs first. A file it flags
   as a declared Madagascar derivative stays **unread** by any
   agent until an attestation for that file is on record. Reading
   a declared m8r derivative is reading m8r, and breaches
   `CLEANROOM.md` sect. 1.
2. **Amended 2026-09-14, after `cullenyoung/`: a file carrying no
   license text at all is flagged too**, on the same footing as a
   declared derivative, whenever it is an `M*.c` program that
   includes `rsf.h`. That is the exact shape of a Madagascar user
   program, and the original rule let it through because it keyed
   on what a header says rather than on what a file looks like.
   Absence of a header is absence of evidence, not a clean bill.
3. Consent and the authorship offer are separate questions asked
   in the same conversation, recorded per upstream author.
4. **Ruled 2026-09-25 by the maintainer: an `M*.c` program he wrote
   himself is clean and may be read.** Rule 2 flags the shape of a
   Madagascar user program; it does not make the maintainer's own
   programs against that API a derivative of the library, and
   reading them is reading his own work. One that was never
   published is owned by him and is put to gabbro; the projects and
   manuscripts that used it are cited only where necessary. This
   resolves the contradiction the external review of 2026-09-25
   named (sect. 1.1): the hvsr port's reading of `Mhvsr.c`,
   `Mhvsr_gpu.c` and `Mhvsr_env.c` (`gabbro-passive/docs/specs/hvsr-v1.md`)
   was permitted, and the `A, crosses` rows below stand. The rule
   covers the maintainer's own programs only; another author's
   `M*.c` is flagged as before. The ruling and the maintainer's
   attestation are in `docs/design/maintainer-attestation.md`.

## Open items, consolidated

Maintained as the single ledger so the state survives a lost
conversation. Last reconciled 2026-09-24; the BHP/Ocelot picking
work on Wendian was audited 2026-09-16 and Ahmed Ahmed's
`m8r_specfem2d/` bridge on 2026-09-24 (each its own section
below).

**Added 2026-12-20 10:36 MST, changed 2026-12-20 11:07 MST:** the re-pins at
`3678185` and at `b355e42` have the last two sections of this
document, with what they flag and what waits on the maintainer. They
change none of the items below.

**Every one of the seven work streams now has a route.** Settled:
`cullenyoung/` (phase 11), `hvsr/`, the xcorr line, the QC and
preprocessing chain, and the array methods. Anchored but with
per-file work remaining: dispersion. No longer an audit item at
all: ANT, which the maintainer is building new.

Every route is a literature route. **No code grant is required
from any institution, and no file carrying a Madagascar header
needs to be opened.** One code grant has nonetheless been given,
unasked and personally rather than institutionally: Ahmed Ahmed
consented on 2026-09-24 to his `m8r_specfem2d/` work being folded
in under Apache-2.0. It changes no route above; it opens the
eighth stream, phase 12's modelling bridge, described in the
`m8r_specfem2d/` section at the end of this document. One of its
files is held and two vendored SPECFEM decks are barred, and the
pin has moved to see any of it at all. The institutional questions that dominated
this audit on 2026-09-13 are all closed, and what remains is
citation hygiene plus one licensing constraint on the ANT work
(obspy is LGPL and barred).

**The maintainer's calls, one sitting:**

1. ~~The authorship rule, two gaps.~~ **RULED 2026-09-14**, see
   the Authorship section. (a) The offer trigger is access to
   unpublished work, not the header field: a `Provenance:` line
   always, an `Algorithm:` line only where we held that author's
   unpublished code. So Young is owed an offer, Issa and others
   are a citation. (b) The paper-timing conflict is settled
   **provisionally** in favour of offering on committed intent,
   and is expected to be reshaped by what the upstream authors
   say when they are asked.
2. ~~**ADR 0017**, accept or reject.~~ **ACCEPTED 2026-09-14.**
   CC-BY-4.0 is in `CLEANROOM.md` sect. 2 with its three
   qualifications, and `hvsr/` is unblocked: verdicts A stand.
3. ~~The `cullenyoung/` clean-room exposure call.~~ **RULED
   2026-09-14: no incident.** The sect. 1 order-of-work rule is
   tightened instead, so a headerless `M*.c` including `rsf.h` is
   now flagged like a declared derivative.
4. **The authorship offers, now a list rather than a question,
   and the list has its own document:
   `docs/design/authorship-offers.md`**, the running record of
   who is owed what, on what it hinges, and where each offer
   stands. Owed, on the adopted test: Daniel O'Connell (**offered
   and accepted 2026-11-30**, the fourth author; noted here
   2026-12-03 14:26 MST) (and
   whether the Garvey and others TLE authors join him), Cullen
   Young, Adesh Pandey, Madeleine Pels, Daniel Davis, Can Oren,
   Cameron Powell, and Ahmed Ahmed, whose offer was **sent and accepted 2026-09-25**, the first of the eight to close. Citation only, confirmed 2026-09-14: Sjoerd
   de Ridder, Richard Krahenbuhl, Issa and others. No consent is
   owed to any of them; the offers are. Sending them is the
   maintainer's to do; the state lives in that document from now
   on.
5. ~~The Pels and others (2026) citation.~~ **SUPPLIED and
   CLASSIFIED 2026-09-14.** Pels is time-reverse imaging, filed
   to phase 11; its dispersion content is modal separation
   feeding ETRI, and is a watch item because it may be
   unpublished active development. Davis and others (2026) is the
   real dispersion anchor. Both give phase 11 its literature
   route for rebuilding the barred ETRI capability.
6. ~~Did the modified ANT picker start from seislib's code or
   from Magrini's papers?~~ **RULED 2026-09-14: the papers, with
   seislib as a reference implementation.** Header is `original
   work.` with an `Algorithm:` line naming Magrini and others
   (2022) and Kastle and others (2016). No third-party manifest.
7. ~~Is any of the Lalor Lake, Manitoba ambient dataset open?~~
   **ANSWERED 2026-09-14, and the expected no was wrong: the raw
   traces are reported open.** The maintainer's finding: the
   data is public property generated under Canada's federally
   funded Targeted Geoscience Initiative, held by Natural
   Resources Canada under GEOSCAN (record
   NRCAN-GEOSCAN-1-293613). Two access routes: the full raw
   volumes by request through the GEOSCAN landing page (the
   continuous multi-channel data is multi-terabyte, so custodians
   arrange an SFTP/GridFTP transfer rather than a download link),
   and a cleaned, indexed HDF5 subset of Lalor profiles hosted by
   the Mila-IQIA Hardpicks repository on GitHub with AWS-hosted
   trace blocks. Two things to confirm on first contact, before
   any phase leans on it: that the GEOSCAN record's holdings
   include the 227-hour **continuous ambient** volume and not
   only the active-source 3-D survey (the Hardpicks subset looks
   active-source-shaped), and the record's exact license terms.
   If the ambient volume is there, the chapter 3 QC chain can be
   verified against the very data it was designed on, which is
   the strongest possible anchor. The standing test-data ruling
   applies unchanged: black-box in scratch, commit nothing. The
   small GSN pair remains the working candidate for the phase 8
   chain example regardless; nobody reproduces a multi-terabyte
   fetch as a tutorial.
8. **The `_cullen` suffix** and its 2014 UWA base. Phase 11, not
   urgent, needs Shragge as much as the maintainer.

**Waiting on the outside world, no action available:**

7. The bracketed placeholder citation in the HVSR source, resolved
   when Garvey and others (TLE, in press) appears.
8. ~~Volume and DOI for Girard, Shragge and Olofsson (2023).~~
   **PINNED 2026-09-14:** *Geophysics* 88(1), B21-B32,
   doi:10.1190/geo2021-0732.1.

**The remaining audit streams, both phase 7 critical path:**

8a. ~~Three unscanned directories.~~ **SCANNED 2026-09-14**,
    header grep only. `tugrul/` is empty. `jihyun/` is three tiny
    headerless `M*.c` files, flagged by the new rule, and its
    capability is already in gabbro's registry, so nothing is
    wanted. `cameron/` is Cameron Powell's viscoelastic and
    elastic FD work, flagged and held because it contains
    `Mewefd2d_cam.f90`, and it is phase 11. **Whole-tree
    directory coverage is now complete.** ~~One new ask:
    Powell's thesis citation, for the phase 11 viscoelastic
    anchor, and Powell joins the offer list.~~ **PINNED
    2026-09-15** on the maintainer's pointer: Powell (2017),
    the UWA M.Phil. thesis, supervised by Shragge. Full
    citation and the three confirmations in the `cameron/`
    section. Powell stays on the offer list; nothing in this
    stream is outstanding.
8b. ~~**`ifdgfield/` needs its own rows.**~~ **SCANNED and ROWED
    2026-09-14**, see the `ifdgfield/` section. No declared m8r
    derivation anywhere; three headerless `M*.c` flagged under the
    amended rule and bypassed; verdict for the whole directory is
    reimplement from Davis and others (2026). **Stream 10's
    per-file work is done, and with it the audit's whole-tree row
    coverage for phase 7.** The scope call is ruled: I-FDG is in
    active development and waits for a later phase, see that
    section's Open list.

9. ~~QC and preprocessing.~~ **CLOSED 2026-09-14** by the
   thesis chapter map below. All four workflow steps and all four
   QC outputs reimplement from Girard (2019) ch. 3, Girard and
   Shragge (2020), and Claerbout (2014). The UT Austin header
   hazard on `agirard/Mdeburst_omp.c` is bypassed rather than
   resolved: the file is never opened, so no attestation is
   needed.
10. **Dispersion extraction and picking.** Outside the thesis,
    but **anchored 2026-09-14** by Girard, Shragge and Olofsson
    (2023), Girard and others (2024) at Amendment, the Pandey
    thesis and its two 2025 GJI papers, and Davis and others
    (2026) for frequency-domain gradiometry. See the dispersion
    section. Remaining work is per-file rather than
    institutional, and neither `adesh/` nor `MadeleineP/` is ever
    opened. The I-FDG question is **RULED 2026-09-14: it is a new
    capability still in active development, deferred to a later
    phase**; Davis and others (2026) leaves phase 7's anchor set
    with it. See the `ifdgfield/` section's Open list.
11. ~~Array methods.~~ **CLOSED 2026-09-14.** Beamsteering is
    QC output 4 of the thesis workflow, plane-wave dip spectrum
    after Cole (1995). `agirard/Mbeamsteer_cpu.c` and its UT
    Austin 2008 notice are bypassed the same way.
12. ~~Tomography.~~ **No longer an audit item, 2026-09-14.**
    The maintainer is building the ANT now at `~/Dropbox/ANT/`,
    so `Msraytomofd` is not what gets ported. seislib, the
    upstream, is MIT and therefore already permitted with no
    amendment. What replaces this item is design scope: the
    prototype depends on **obspy, which is LGPL-3.0 and barred**,
    so every obspy call has to be replaced before anything
    crosses. See the ANT section.

    **Phase 7 audit standing as of 2026-09-14 close: every stream
    is settled or rowed, and every ruling asked of the maintainer
    is given** (ADR 0017 accepted; I-FDG deferred; Lalor Lake
    answered). What remains open is the maintainer's outbound
    work (the offers, `docs/design/authorship-offers.md`) and
    items waiting on the outside world (the Garvey TLE citation;
    the GEOSCAN confirmation). None of it blocks phase 7 code.
    The audit's gate, "nothing crosses until its row is filled
    in", is satisfied for everything phase 7 names.
13. ~~Read Girard (2019) and map its chapters onto the
    `passive-suite.md` sect. 2 inventory.~~ **DONE 2026-09-14**,
    see the chapter map below. It closed items 9 and 11 outright
    and confirmed that 10 and 12 are outside its scope.

**Closed 2026-09-14**, detail in the sections below: the papers
behind the CC+S panel and the RMS convergence curve; the UWA
grant; per-file attestation on the UWA notices; the `MexCorr`
mis-inventory; Mines ownership of `cullenyoung/`; and, as a
consequence of all of them, the Mines and UWA code grants are on
nobody's critical path today.

## The last three directories, scanned 2026-09-14

Header grep only, per sect. 1. No file body in any of the three has
been read.

### `tugrul/`: empty

One file, `tugrul/README`, whose entire contents are the word
"hello". The maintainer's account is confirmed: nothing was ever
pushed. **Closed, nothing to audit.**

### `jihyun/`: flagged and held, and nothing is wanted from it

Three small C programs plus a README and an m8r `SConstruct`:
`Mdelta.c` (63 lines), `MtempSum.c` (98), `Matan2.c` (98). The
header grep finds **no copyright, no GPL text, no author line and
no derivation claim**. The only marker in any of them is
`#include <rsf.h>`.

**That is the cullenyoung shape exactly, so the rule tightened
earlier today fires on its first real case: headerless `M*.c`
including `rsf.h` is flagged and stays unread.** The rule was
written hours before this directory was looked at, and it caught
it. Bodies unread pending attestation.

The practical point is that it does not matter. A delta generator,
a temporal sum and an `atan2` are covered by gabbro's existing
registry, which already ships `spike`, `stack` and `math`.
**Recommended verdict: nothing wanted, do not read.** The
maintainer's expectation that `jihyun/` holds nothing new is
consistent with the filenames and the line counts, and confirming
it further would cost a clean-room read for no gain.

### `cameron/`: flagged and held, phase 11, and one loose end closed

Twenty-two files, Cameron Powell: 18 Fortran 90, two C, one header,
one `SConstruct`. Viscoelastic and elastic finite-difference
modelling with Double Absorbing Boundaries, in 2-D and 3-D, in
both standard and fully staggered grid (`fsg`) variants at second
and fourth order (`O2`, `O4`).

Every `.f90` carries `! AUTHOR : CAMERON POWELL` and **nothing
else**: no copyright line, no GPL block, no declared derivation.
`Mviscoe2d_dabc_C.c` mentions the RSF library as its I/O, which
describes use of the API, not a derivation.

**Flagged and held, on the filenames alone.** The directory
contains `Mewefd2d_cam.f90` and `ewefd2d_utils.f90`, and `ewefd*`
is one of the five program families the first-pass scan identified
as declaring Madagascar derivation elsewhere in the tree. The
`_cam` suffix follows the same pattern as the `_cullen` suffix on
the two `cwp_gpu` files. A filename matching an m8r module, with an
author line and no provenance statement, is a stronger hazard
signal than `cullenyoung/` gave, not a weaker one. Bodies unread.

This is phase 11 regardless: elastic and viscoelastic FD modelling
is `gabbro-wave`, after 1.0. So nothing here is on the phase 7
path and the hold costs nothing now.

**One loose end closes.** The audit records that
`claude/VISCOE2D_DEV_NOTES_PHASEB.md` and
`claude/viscoe2d_gpu_mfd_dabc.cu` refer to "thesis Fig 4.7" and a
"thesis-optimal ndab=3" for the absorbing boundary work, noted at
the time as "a different thesis and a different person". **That
person is Cameron Powell, and the thesis is now in hand.**

> **Powell, C.B. (2017). *Modelling viscoelastic seismic wave
> propagation on high performance computing systems.* M.Phil.
> thesis (Master of Physics), School of Physics, The University
> of Western Australia, 82 pp.**
> Supervisor: Jeffrey Shragge. Supplied by the maintainer
> 2026-09-15, held at `~/CameronPowellThesis.pdf`.

Three confirmations that it is the right thesis, each against
something the audit had already recorded:

1. **Fig. 4.7 matches.** It is the four-panel order-and-width
   performance test of the boundary on the 2-D FSG, which is the
   figure the `claude/` notes cite.
2. **`ndab=3` matches, and is the thesis' headline result.** The
   abstract: an effective boundary "requires only a first-order
   approach, with a boundary layer three grid points in width",
   and increasing either order or width does not improve it. The
   same conclusion is restated for the 2-D and 3-D FSG.
3. **The NSG/FSG split matches the filenames.** The thesis
   formulates on both non-staggered and fully-staggered grids,
   which is the `fsg` variant pattern in this directory.

**Correction to this audit's earlier gloss.** `ndab` is *not* a
damping coefficient. It is the width, in grid points, of the
**Double Absorbing Boundary** (DAB), a boundary condition that
combines the ABC and the PML and avoids both the ABC's corner
problem and the PML's ad-hoc tuning. The thesis contributes a new
DAB formulation for viscoelastic wavefields on the NSG and the
FSG, plus an on-the-fly DFT for the frequency-domain response.
**The phase 11 spec must be written from that, not from the
"damping absorbing boundary" reading.**

So the phase 11 viscoelastic line has its literature anchor, and
`cameron/` stays flagged, held and unread: the route is
reimplementation from Powell (2017), not a port. Powell remains on
the authorship offer list, and Shragge supervised the thesis, so
the offer has an obvious route through gabbro's co-maintainer.

## Cleaning up the tree: do it after, not before

The maintainer raised on 2026-09-14 that `CWP_CTEAM` needs a
cleanup pass, and asked whether it should come before the porting
work. **Recommendation: no, and the ordering is not close.**

1. **Nothing in phase 7 is gated on it.** Every settled stream
   takes the literature route, so gabbro reimplements from papers
   and theses; it does not port files. The state of the tree does
   not affect a single phase 7 deliverable.
2. **Cleanup means reading, and some of the tree is barred.** A
   tidy-up pass naturally opens `cwp_gpu/`, `adesh/` and the other
   directories holding the 62 declared Madagascar derivatives. For
   anyone who also writes gabbro code, that is the clean room's
   central risk, and it is a risk taken for no gabbro benefit.
   ETRI in particular must stay unread by whoever reimplements its
   capability in phase 11.
3. **The audit already extracted what gabbro needs.** The
   capability inventories, the defect lists, and the consolidation
   targets (the xcorr ladder collapsing to one tool, HVSR's two
   copy-paste twins collapsing to one core with two backends) are
   recorded here. For the settled streams the tree has served its
   purpose.
4. **The SHA is pinned**, so a cleanup can no longer invalidate
   this document. That was the only real argument for sequencing
   them, and it is now handled.

The honest counter-argument: streams 10 (dispersion, including the
newly identified `ifdgfield/`) and the three unscanned directories
still want the tree in a legible state. That is inventory work,
not porting, and it wants the tree exactly as the audit describes
it rather than freshly reorganised. Which again says: audit first,
clean up after.

If the cleanup does happen first, the one thing that must survive
it is the ability to resolve the paths in this document. Re-pin the
SHA here afterwards and note the mapping.

## The first-pass scan

Run 2026-09-13/14, headers and license text only, no algorithm
bodies. It is the head start, not the audit.

- **403 files carry GPL text.** Not decisive on its own: these are
  `M*.c` Madagascar programs and the GPL block is the pasted
  program boilerplate.
- **62 files explicitly declare themselves derivatives of
  Madagascar modules** (`efdtri*`, `ewefd*`, `wem*`, `pwem*`,
  ETRI). This is decisive. By directory: `cwp_gpu` 30, `coren` 17,
  `adesh` 11, `claude` 4. Every one is an FD or migration kernel.
- **Zero xcorr files and zero HVSR files declare a derivation.**
  The contamination sits entirely in the wave and imaging half,
  which ADR 0015 moved to phase 11. The passive half, which phase
  7 needs, is the cleanest part of the tree.

Per-directory GPL-text counts: `cwp_gpu` 198, `jshragge` 67,
`claude` 39, `agirard` 26, `coren` 17, `utils` 16, `adesh` 12,
`yidan` 7, `kalmuteri` 7, `ifdgfield` 7, `bwitten` 3, `hsethi` 2,
`yikang` 1, `daniel` 1. `cullenyoung` does not appear: it has no
license text of any kind (see below).

**Coverage gap, found 2026-09-14, and closed the same day; see
"The last three directories" below.**
That table lists only directories that carry license text, so a
directory with no headers at all is invisible in it. `cullenyoung`
was the first case. A directory listing at the pinned commit shows
the tree actually holds 24 directories, and **three person
directories have never been named anywhere in this audit:
`cameron/`, `jihyun/`, and `tugrul/`.** Four more are
infrastructure rather than authorship (`cluster/`, `computing/`,
`deploy/`, `docs/`) and probably hold no portable code, but that is
an assumption, not a finding.

This is exactly the failure mode the sect. 1 rule was tightened
for. None of the three is known to be on a phase 7 path, so this
does not reopen any settled stream, but the audit cannot claim
whole-tree coverage until they are scanned. Filenames only until
the header grep has run over them.

### Clean-room hazard, do not read

`adesh/ETRI/` and the other ETRI files declare themselves "a
GPU-enabled version of the `efdtri3d` module from the Madagascar
software package", authors Can Oren, Robin M. Weiss, and Jeffrey
Shragge, copyright CSM 2019, GPL v2+. ETRI cannot be imported at
any price. Its capability is reimplemented from the literature in
phase 11. The imaging ruling of 2026-09-06 did not anticipate
this.

## Row format

One row per file, settled 2026-09-14:

| column | meaning |
|---|---|
| file | path relative to `~/CWP_CTEAM` |
| lines | source lines, excluding build files and binaries |
| header | what license or copyright text the file actually carries |
| derivation | any declared derivation from another program |
| attested author | who wrote it, on whose word, with the date |
| verdict | A cross as-is / B corrected header, code is ours / C barred, reimplement |
| provenance | the `CLEANROOM.md` sect. 3 line the ported file will carry |
| consent | relicensing consent and authorship offer, per upstream author |

Verdict C is not a judgment about the author. It means the file's
other parent is GPL, so no consent available to us can make it
importable.

## `cullenyoung/`

Scanned 2026-09-14. Five C programs, 1007 lines, one SConstruct,
four tracked m8r-linked binaries. Plane-wave (delayed-shot) source
and receiver encoding, with a source-grid injector: `MS2P.c` and
`MR2P.c` map 2-D shot and receiver gathers to single plane waves in
the frequency domain, `MS2P3D.c` and `MR2P3D.c` are the 3-D twins,
`Msourcegrid.c` injects source data onto an $(n_x, n_y, n_t, n_p)$
grid. The axes are a slowness axis $(o_p, d_p, n_p)$, an angle axis
$(o_\theta, d_\theta)$, and a reference velocity $v_0$.

**VERDICT, the maintainer's ruling of 2026-09-14: reimplement from
CWP-990.** No file in this directory is ported and no Mines code
grant is sought. The rows below record the capability each program
provides, so the phase 11 spec has an inventory to work from.

**Scope: phase 11, not phase 7.** Plane-wave encoding is migration
preprocessing. Nothing here feeds the passive suite: no
correlation, no dispersion, no HVSR, no tomography. If it is
ported it lands in `gabbro-image` or `gabbro-wave`, after 1.0.

**The scan found no license text at all.** No copyright line, no
GPL block, no author line, no derivation claim, in any of the five
files. This is not a clean bill of health. Every other directory
in the tree gave the scan something to work with; absence of a
header is absence of evidence, and these are `M<name>.c` files
calling `rsf.h`, the exact shape an m8r user program takes. The
git record does not help either: the only commits touching the
directory are the maintainer's bulk upload of 2026-02-11 and the
.gitignore pass of 2026-04-23. Cullen Young has never committed to
the repository.

The `SConstruct` is the old m8r user-directory boilerplate; its
comment still reads `cwd is RSFSRC/build/user/jeff`. It never
crosses regardless, since gabbro does not build tools with scons.

| file | lines | header | derivation | attested author | verdict | provenance | consent |
|---|---|---|---|---|---|---|---|
| `cullenyoung/MS2P.c` | 182 | none | none declared | Cullen Young, written as CWP work; verbally to the maintainer 2026-09-14 | **B/C, reimplement** | `original work.` + `Algorithm: Young (2022), CWP-990` | not needed on this route |
| `cullenyoung/MR2P.c` | 206 | none | none declared | as above | **B/C, reimplement** | `original work.` + `Algorithm: Young (2022), CWP-990` | not needed on this route |
| `cullenyoung/MS2P3D.c` | 195 | none | none declared | as above | **B/C, reimplement** | `original work.` + `Algorithm: Young (2022), CWP-990` | not needed on this route |
| `cullenyoung/MR2P3D.c` | 222 | none | none declared | as above | **B/C, reimplement** | `original work.` + `Algorithm: Young (2022), CWP-990` | not needed on this route |
| `cullenyoung/Msourcegrid.c` | 164 | none | none declared | as above | **B/C, reimplement** | `original work.` + `Algorithm: Young (2022), CWP-990` | not needed on this route |
| `cullenyoung/SConstruct` | 38 | none | m8r user-directory build boilerplate | n/a | does not cross | n/a | n/a |
| `cullenyoung/sf{S2P,R2P,S2P3D,R2P3D}` | n/a | n/a | compiled m8r-linked binaries | n/a | does not cross | n/a | n/a |

### Capability inventory, read 2026-09-14

All five read in full. They are original work against the m8r API,
not copied m8r programs: no self-doc block, no GPL header, and the
commented-out experiments and debug `sf_warning` calls throughout
are the texture of working code. The chain they implement is the
front end of a plane-wave RTM: encode the data over shots into
plane waves, build the matching encoded source on the FD grid, then
migrate.

**One operation, four programs.** `S2P` and `R2P` are not the
source and receiver sides. Both sum over the last (source) axis
under the same linear phase ramp; the only difference is whether
the receiver side carries one axis or two. The `3D` suffix means
the source positions arrive as explicit `soux/souy/souz` vectors
instead of a regular $\Delta s$ grid. So the four collapse to one
tool with two parameters: receiver rank, and delay model.

$$p = \frac{\sin\theta}{v_0}, \qquad \text{out}(\omega, r) =
\sum_s \text{in}(\omega, r, s)\thinspace e^{\thinspace i 2\pi\omega t_s}$$

| program | delay model | receiver rank | notes |
|---|---|---|---|
| `MS2P.c` | constant $v_0$ | 1 | velocity path present but commented out |
| `MR2P.c` | constant $v_0$ | 2 | same, the 2-axis receiver twin |
| `MS2P3D.c` | **velocity-corrected, live** | 1 | explicit source vectors; carries the output-buffer bug below |
| `MR2P3D.c` | **velocity-corrected, live** | 2 | the clean template for the 3-D delay |
| `Msourcegrid.c` | n/a | n/a | scatters the encoded source onto the FD grid, one slab per $p$ |

Only the `3D` pair runs the velocity-corrected delay
(`tx += xdt*vel[ref]/vel[local]`), which scales each shot's delay
by the ratio of a reference source velocity to the local one. The
2-D pair has that line commented out, so `vel=` there is a required
argument that does nothing and `rsx` is dead with it.

### Defects, not to be reproduced

Found by reading, recorded so the phase 11 spec starts clean. The
velocity-corrected delay in particular should be taken from CWP-990
rather than inferred from the code, since the code's version of it
carries three separate index errors.

1. **`MS2P3D.c` output buffer is sized wrong.** Allocated
   `sf_complexalloc2(nw,ns)` at line 103, then zeroed, filled, and
   written with `nr` (lines 122, 168, 129). A heap overflow
   whenever $n_r > n_s$. Its output axis 2 is also declared as the
   source axis `as` (line 92) rather than `ar`, so the header
   disagrees with the bytes unless $n_r = n_s$. `MR2P3D.c` gets
   both right and is the template.
2. **Velocity grid indices are transposed.** `vel` is
   `sf_floatalloc3(nz,nx,ny)`, so it subscripts `[iy][ix][iz]`, but
   both 3-D programs write `vel[isx][isy][isz]`. Silently harmless
   only when $n_x = n_y$.
3. **Source coordinates are converted with the wrong spacing.**
   `isx = soux[is]/ds` divides a physical coordinate by the *shot*
   spacing to index the *velocity grid*, and ignores the grid
   origin. Correct only when $\Delta s = \Delta x$ and $o_x = 0$.
4. **Off-by-one delay, and the source origin never enters.**
   `tx += xdt` fires before first use, so shot 0 receives
   $\Delta s\thinspace p$ rather than 0, and `os` is read and then unused.
   The encoded gather is referenced to an origin one shot spacing
   from the survey's.
5. **$v_0$ is unrecoverable from the output.** Axis 3 is written in
   degrees; the quantity that acted on the data is $p$; $v_0$
   appears in no header.
6. **`Msourcegrid.c` injects without bounds checks or rounding.**
   `sxx = (sx-ox)/dx` truncates toward zero, which both mis-rounds
   and misplaces negative coordinates, and nothing clamps the
   result, so a source outside the model writes out of bounds.
   Nearest-cell injection also costs up to $\Delta x/2$ of geometry
   error; the port should interpolate.
7. **The chain disagrees with itself about the velocity file.**
   `Msourcegrid.c` reads `Fvel` axes as $(x,y,z)$; the 3-D encoders
   read the same file as $(z,x,y)$. At least one is wrong, and the
   spec has to pick.
8. Minor: `vel`, `soux/souy/souz`, and `Msourcegrid`'s buffers are
   never freed; `vx` is named in every OpenMP `shared` clause and
   never assigned; `or` as a variable name blocks any C++ or CUDA
   compilation.

### What phase 11 builds

Two tools, not five programs, roughly 960 lines of C becoming a
fraction of that:

- **an encode tool**: sum over the source axis under the phase
  ramp, with receiver rank and delay model as parameters. Gate:
  exact tolerance against the numpy reference
  `out[p,r,w] = sum_s in[s,r,w]*exp(2j*pi*w*p*x_s)`, plus a
  synthetic with a known ray parameter peaking at the right angle.
- **an inject tool**: scatter the encoded source onto the model
  grid. Gate: a delta at a known coordinate lands in the right
  cell, including negative and off-grid coordinates, and an
  out-of-grid source is an error rather than a memory write.

Spec decisions to settle first, per the spec-before-code rule:
register the output to the survey origin, write $p$ on the axis and
carry $v_0$, pin the Fourier sign convention against gabbro's own
FFT, and take the velocity-corrected delay from CWP-990.

### The literature route, found 2026-09-14

Cullen Young's CWP work is **published and publicly hosted**, which
opens a path that needs no code grant from Mines at all:

- **CWP-990**, C. Young, MSc thesis, Spring 2022, "Reverse-time
  migration of a methane gas hydrate distributed acoustic sensing
  three-dimensional vertical seismic profile dataset". Public PDF
  at `wpfiles.mines.edu`.
- **CWP-1036**, C. Young, "Least-Squares Reverse Time Migration of
  Vertical Seismic Profile ...". Public PDF, same host.
- The peer-reviewed companion, "Advanced distributed acoustic
  sensing vertical seismic profile imaging of an Alaska North Slope
  gas hydrate field", *Energy & Fuels* (2022), also carried in the
  USGS publications record.

3-D VSP RTM on a DAS dataset is exactly the application these five
programs serve: `S2P`/`R2P` encode the plane-wave source and
receiver sides, `sourcegrid` injects the encoded sources into the
FD grid. The directory is, to all appearances, the codebase behind
CWP-990.

`CLEANROOM.md` sect. 2 permits published papers and theses as
sources. So the route for every file here is **reimplement from
CWP-990 and cite it**: `Provenance: original work.` with
`Algorithm: Young (2022), CWP-990`. No Mines code grant is needed,
the Apache-2.0 question does not arise, and the citation is durable
attribution in the source header itself.

One limit when the thesis is read: if it reproduces m8r-derived
code listings in an appendix, those listings are not a permitted
source and stay unread. The prose and the equations are.

**Consequence for the authorship rule.** The maintainer's rule of
2026-09-11 triggers an offer from a `Provenance:` line that names an
external upstream author. An `Algorithm:` citation names him but is
not that line, so on the rule as written the literature route drops
him from the offer. This is the second gap found in the same rule
in one session, alongside the phase-11 timing conflict below. Both
want one decision.

### Related files, same person, different directory

`cwp_gpu/Mwfld3dGPU_cullen.cu` and `cwp_gpu/wfld3dGPU_cullen.c`
carry his name in the filename and a **University of Western
Australia 2014** copyright, with no declared m8r derivation in the
header. 2014 predates his time at Mines, so the likely reading is
a UWA-era base (the maintainer and Shragge were both at UWA then)
that he later modified, which would put a third institution's
copyright on the base. These are FD wavefield kernels, phase 11,
and they sit in `cwp_gpu`, the directory holding 30 of the tree's
62 declared derivatives. Not scanned beyond the copyright line.

### Open, blocking a verdict

**Items 2 and 3 are moot as of 2026-09-14**: the verdict is
reimplement from CWP-990, so no file crosses and no Mines grant is
sought for this directory. Item 1 changed shape rather than
closing. Item 4 stands.

1. ~~Did he start from an existing m8r program?~~ **RULED
   2026-09-14: no incident, rule tightened.** All five files were
   read in full before this question had an answer, because they
   carry no header and the flag-and-hold rule keyed on headers.
   The maintainer's call is that this is not written up as a
   clean-room breach: nothing was ported, and the reading of the
   files (no self-doc block, no GPL header, live debug calls and
   commented-out experiments throughout) is that they are original
   work against the m8r API. What changes is the rule, not the
   record: sect. 1 above now flags a headerless `M*.c` that
   includes `rsf.h` exactly as it flags a declared derivative, so
   the gap cannot recur.

   *One note kept as a precaution, not a finding, and strike it if
   it is more caution than it is worth:* whoever writes the phase
   11 port from CWP-990 is best chosen from people who have not
   read these five files. It costs nothing while the port is
   years out, and it means the literature route is clean on its
   face rather than on an argument.
2. ~~Does Mines own it?~~ **ANSWERED 2026-09-14: yes**, the
   maintainer's word with Cullen present, he wrote it as CWP
   work. **Now moot for the port**: the literature route needs no
   grant. Recorded because it establishes that CWP work in this
   tree belongs to the Center, which is the standing answer for
   any directory that ever does take the grant route.
3. ~~A written record, and it is now an institutional one.~~
   **MOOT on the literature route.** Cullen's own written
   statement is still worth having, not for copyright but for
   attribution and the paper offer, which are his to speak to
   either way.
4. **What does the `_cullen` suffix mean** on
   `cwp_gpu/Mwfld3dGPU_cullen.cu` and `cwp_gpu/wfld3dGPU_cullen.c`,
   and whose 2014 UWA base is underneath. Phase 11, and the
   maintainer and Shragge are the ones who know. Not urgent; the
   files sit in `cwp_gpu`, which holds 30 of the tree's 62
   declared m8r derivatives and is barred territory until audited.

### The Mines grant is not currently on anyone's critical path

Worth stating plainly, because two separate sections arrived at it
independently. `cullenyoung/` goes to CWP-990. The xcorr line goes
to Girard (2019) and Girard and Shragge (2020). `hvsr/` is the
maintainer's own repo under a CC-BY upstream. **So no directory
audited so far requires a code grant from Colorado School of Mines
or from the University of Western Australia.** The CCLA being
DRAFT and unactivated therefore blocks nothing today.

That holds only as long as every route stays a literature route.
The moment a directory is worth porting directly rather than
reimplementing, the Mines conversation starts, and it has lead
time: CWP is a sponsored consortium, so the sponsor agreement and
Mines technology transfer sit in the path. Knowing the grant is
not needed is a result, not a reason to stop tracking it.

## Authorship

Three different questions, often collapsed into one. Recorded here
so the answer is the same every time it is asked.

1. **Copyright authorship of the original CWP code** is his (or
   his institution's) and nothing gabbro does changes it. The
   ported file names him in its `Provenance:` line whether or not
   he ever touches this repository.
2. **gabbro code authorship** follows commits. A port rewrites the
   m8r API layer against `libgb` line for line, so what crosses is
   the algorithm plus its provenance header, never a compilable
   copy. If someone else writes the port, he is a ported-from
   author, credited in the provenance line, not a committer. If he
   writes it himself, he is a direct committer and signs off each
   commit under the DCO.
3. **Paper authorship** on the Seismica software report follows
   the maintainer's rule of 2026-09-11: an authorship offer
   follows every provenance header naming an external upstream
   author, offers are opt-in, and a declined offer becomes an
   acknowledgment. Ordering is direct committers first by lines
   added, then ported-from authors by the line count of the gabbro
   tools whose provenance names them.

### RULING 2026-09-14: what triggers an offer

The gap was that the literature route emits an `Algorithm:` line
rather than a `Provenance:` line, so it named people and triggered
nothing. **The maintainer's ruling: the trigger is access to
unpublished work, not the name of the header field.**

| situation | offer |
|---|---|
| `Provenance:` line names an external author | yes |
| `Algorithm:` line, and we held that author's unpublished code | yes |
| `Algorithm:` line, published literature at arm's length | no, citation only |

The principle: the offer exists because someone's unpublished work
was available to us and shaped what we built. Citing published
literature is ordinary scholarship and carries no authorship
claim, however central the paper.

Applied to the live cases:

- **Cullen Young: offer.** The route is CWP-990, an `Algorithm:`
  line, but his code sits in the tree and was read. Middle row.
- **Issa, Lumley and Pevzner (2017): citation only.** Published
  GJI paper, no privileged access, and gabbro would otherwise owe
  an offer to Claerbout, Thomson, Konno and Ohmachi, and everyone
  else it cites.
- **Daniel O'Connell: offer**, unchanged. `hvsr/` carries a real
  `Provenance:` line. Top row. (Offered and accepted 2026-11-30: he
  is the fourth author, `docs/design/authorship-offers.md`. Noted
  here 2026-12-03 14:26 MST.)
- **The maintainer's own work** triggers nothing, being his.

The test for the middle row is factual: **is that author's
unpublished code in the tree gabbro's maintainers hold?** If yes,
an offer is owed even when nothing was copied and even when the
files are never opened.

The "never opened" clause was added 2026-09-14 when Pandey and
Pels made it bite. Measuring by whether anyone actually read the
files would deny an offer to exactly those authors whose
directories are too m8r-contaminated to open, which is backwards.
See the dispersion section.

### RULING 2026-09-14, provisional: the paper-timing conflict

This code is phase 11, after 1.0, and the Seismica report is
being drafted now. On the rule as written, an offer is triggered
by a provenance header that exists, so if no ported file names an
upstream author at submission time the report does not carry them.

**Provisional: the offer follows committed intent, not merged
code.** A tool with an accepted spec naming an upstream author
counts at submission, even where the port itself is unwritten.
The reason to prefer this is that the alternative defers people to
a second paper that may never be written.

Marked provisional on the maintainer's own qualification: this
will be reshaped by what the upstream authors themselves say when
asked, so it is not worth hardening now. Revisit when the first
offer comes back.

## `hvsr/`

Scanned and read 2026-09-14. Phase 7 critical path. Three source
files, 1624 lines, plus a README, two build files, and two
documents. **Zero GPL text, zero Madagascar derivation claims**,
confirming the first-pass scan. It is the best-documented directory
in the tree and the only one that states its own upstream.

**It is not really part of this tree.** `hvsr/` is a git submodule
pointing at `github.com/aaronjgirard/hvsr_DRHO`, a separate and
already public repository called `hvsr_DRHO`. Seven commits, the
maintainer the sole committer, first commit 2026-05-07. So the
consent question that shapes every other directory does not arise
here: the code is his, in his own repo.

### The upstream and its license

The README declares the derivation: a C/Madagascar port of Stage 1
of the IDL workflow released as O'Connell (2026), Zenodo,
doi:10.5281/zenodo.19929263, companion to O'Connell and Girard
(2026), *Seismica* 5(2), doi:10.26443/seismica.v5i2.3013,
**published 2026-09-10** (recorded as "submitted" until
2026-09-25 10:38 MDT), on which the maintainer is a
coauthor.

**The Zenodo record is CC-BY-4.0** (verified at the record,
2026-09-14; record title "HVSR code for 2023 Kilauea
Horizontal-Component Signal/Noise Assessment of a Large
Three-Component Nodal Array", author Daniel O'Connell, published
2026-04-30, v1). Attribution only, no copyleft, no share-alike.
The `.gitignore` excludes the downloaded `hvsr_code/` archive with
the note "cite, don't redistribute", and the archive is not on
disk, so nothing of O'Connell's is carried in the tree.

**Policy gap, needs a ruling.** `CLEANROOM.md` sect. 2 enumerates
the permitted permissive licenses as Apache-2.0, BSD, MIT, ISC,
Zlib, BSL, Unlicense, and CC0. **CC-BY-4.0 is not on that list.**
It is permissive and poses no copyleft problem, and CC-BY 4.0
permits licensing an adaptation under different terms so long as
attribution survives, so an Apache-2.0 gabbro tool derived from it
is sound. Two caveats belong in the ruling: Creative Commons
itself advises against CC licenses for software, and CC-BY 4.0
sect. 2(b)(2) states that patent and trademark rights are **not**
licensed. So the Apache-2.0 patent grant covering this code comes
from the gabbro contributor alone, never from the upstream author.
Recommend adding CC-BY-4.0 to sect. 2 with that caveat attached.

### The published band, for anyone reaching for this dataset

Noted 2026-09-25. The companion paper is an assessment of what the
2023 Kīlauea array can be used for, and it bounds one thing this
project will care about when that dataset is a test asset: **the
interferometry band is about 0.25 to 1.2 Hz**, on the best of its four
station subsets (1,099 stations). The limits are wind rocking the
surface-deployed nodes, which dominates the horizontals from 1 to 4 Hz,
and volcanic tremor at 1 to 5 Hz. The other three subsets reach 10 Hz
but for earthquake and active-source S-wave picking, not for
interferometry.

Do not confuse that with the WA DNR dispersion ceiling of about 5 Hz
measured on 2026-09-25 (`gabbro_wa_timing/figs/compare_disp.md`):
different array, different component, and a panel-coherence criterion
rather than an H/V one. Neither is a sampling limit.

### The derivation is thinner than the README says

The submodule's history shows the distinctive parts of O'Connell's
scheme were replaced after the initial port:

- `f167044` 2026-05-07, initial commit, the port.
- `7877a16` 2026-05-20, "Replace CC-AR weighting with STA/LTA +
  log-mean stack; add KO smoothing". This removes the
  cross-correlation amplitude-ratio weighting that the paper
  presents as its preferred method.
- `e28798d` 2026-05-20, adds the `combine=` switch.
- `fc8b012` 2026-05-07, adds `sfhvsr_env`, which has no O'Connell
  lineage at all.

What remains shared with the IDL workflow is the published method:
Thomson multitaper spectra, the Nakamura H/V ratio, log-mean
stacking. Because the lineage still passes through a port written
with the IDL in hand, the honest form is `derived from`, and CC-BY
costs nothing to comply with.

### Findings

1. **CC-BY attribution does not travel with the code.** O'Connell
   is named in `README.md` and `doc/`, and in **no source file**.
   If a `.c` file is distributed on its own, the attribution the
   license requires is absent. Fix at port time: the provenance
   header carries it.
2. **The algorithm citations in the source are incomplete.** The
   code implements DPSS/Slepian multitaper spectra, Konno-Ohmachi
   log-frequency smoothing, STA/LTA rejection, and the Nakamura
   ratio; the source header cites only Nakamura (1989) and a
   bracketed placeholder for Garvey, Girard, Shragge and Yuan
   (2026, in press, The Leading Edge). Thomson (1982) is cited in
   the README but not the source, and Konno and Ohmachi (1998) is
   cited nowhere. Gabbro requires an `Algorithm:` line, so these
   get filled in and the placeholder resolved.
3. **A third companion paper appears**, the Garvey and others TLE
   paper above, in press. If its content is used, its authors join
   the authorship-offer list alongside O'Connell.
4. **CPU and GPU are copy-paste twins.** `Mhvsr.c` (683 lines) and
   `Mhvsr_gpu.c` (682) differ by a 196-line diff, all of it in the
   main loop and the includes. Everything above it, the tridiagonal
   eigensolver, the DPSS generation, the median, the STA/LTA, the
   Konno-Ohmachi smoother, the combine formulas, is duplicated
   verbatim. The port collapses them into one core with two
   backends, which is also exactly the structure the phase 7
   cpu/gpu agreement gate needs.
5. `Mhvsr_gpu.c` is real CUDA (`cuda_runtime.h`, `cufft.h`,
   `cudaMalloc`, `cufftPlanMany`) carried in a `.c` file and
   compiled with nvcc. Irrelevant to gabbro, which does not build
   with scons, but it is why the tree's SConstruct template warns
   about the `[a-z]*.c` glob.

### Rows

| file | lines | header | derivation | verdict | provenance | consent |
|---|---|---|---|---|---|---|
| `hvsr/Mhvsr.c` | 683 | own header, refs, no license text | O'Connell (2026) IDL, CC-BY-4.0, via README | **A, crosses** | `derived from O'Connell (2026), CC-BY-4.0, see third_party/hvsr/MANIFEST.toml` | CC-BY satisfied by attribution; offer to O'Connell |
| `hvsr/Mhvsr_gpu.c` | 682 | as above | as above | **A, merges into the above** | as above | as above |
| `hvsr/Mhvsr_env.c` | 259 | own header, no license text | none; maintainer's own addition | **A, crosses** | `original work.` | n/a |
| `hvsr/doc/*.md`, `README.md` | n/a | n/a | describes the IDL pipeline | reference only | n/a | n/a |
| `hvsr/SConstruct*` | n/a | n/a | m8r build boilerplate | does not cross | n/a | n/a |

### Open

1. ~~The CC-BY-4.0 ruling above.~~ **ACCEPTED 2026-09-14 as ADR
   0017.** CC-BY-4.0 is admitted to `CLEANROOM.md` sect. 2 with
   three qualifications: no patent grant travels with it, so the
   Apache-2.0 patent grant comes from the gabbro contributor
   alone; attribution lives in the source header, not the README;
   and no other CC license is admitted.
2. The authorship offer to Daniel O'Connell (Harvard, MIT, LANL per
   the Zenodo record), and whether the Garvey and others authors
   join it. Relicensing consent is not needed, CC-BY already
   grants it; the offer is still owed. (Offered and accepted
   2026-11-30: he is the fourth author,
   `docs/design/authorship-offers.md`. Noted here 2026-12-03 14:26 MST.)
3. Resolve the bracketed placeholder citation once the TLE paper is
   out.
4. The verification anchor of `passive-suite.md` sect. 4 stands:
   cpu/gpu agreement, plus reproduction of a figure from the
   O'Connell and Girard workflow, with the maintainer supplying the
   data as a coauthor.

## The xcorr line

Scanned 2026-09-14, headers and purpose lines across all 65 files
that match `*xcorr*` or `*excorr*`, spanning `agirard/`, `claude/`,
`cwp_gpu/`, `jshragge/`, `utils/`, and `yidan/`. Phase 7 critical
path.

**No file in the line declares a Madagascar derivation.** The
keyword hits are all either internal (one variant derived from
another in the same ladder) or prose about the m8r API
("`sf_seek()` is void in Madagascar"). The first-pass finding
holds.

### CORRECTION, the maintainer's attestation of 2026-09-14

The two-institution reading below was **wrong on the facts**, and
the way it was wrong is the important part. His attestation:

- `jshragge/Mxcorr_rms_dev.c` (notice: UWA 2012) was written by
  Shragge **after** `agirard/Mxcorr_rms_dev.c` (notice: CSM 2019),
  at Mines. The notice inverts the actual order.
- `utils/MexCorr.c` and `MexCorr3D.c` (notice: UWA 2014) are not
  UWA work; they are old copies.
- The first cross-correlation program in the line is his, written
  **2018**.

**Standing consequence, and it generalizes past this line: the
copyright notices in this tree do not establish dates, ownership,
or order.** They are template boilerplate carried forward from
whatever file was copied to start the next one, exactly as the UT
Austin headers were. No row in this audit may cite a notice as
evidence of provenance. Dates and ownership come from attestation
only; the notice is recorded as an artifact to be corrected, never
as a finding. The per-directory GPL and copyright counts in the
first-pass scan above retain only descriptive value.

### One declaration that is not boilerplate

Three files, `cwp_gpu/Mxcorr_rms_gpu.cu`, its `_old` sibling, and
`cwp_gpu/xcorr_rms_gpu.c`, carry a deliberately typed line beneath
the copyright:

> Copyright (C) 2019 Colorado School of Mines
> **Adapted from Aaron Girard, University of Western Australia, 2016**

**Attested 2026-09-14:** this one is real, and it refers to **the
original CPU C code, not the GPU code**. So a genuine UWA-era
ancestor does sit at the head of the correlator lineage, and the
2019 Mines GPU files are adaptations of it. The 2018 date attested
for "the first cross-correlation program" and this 2016 date are
not in conflict once the CPU and GPU lines are kept apart.

This is the one place in the line where chain of title genuinely
runs through UWA. The literature route makes it moot for the port,
since nothing is copied, but it is recorded because it is the only
provenance statement in the line that was written deliberately
rather than inherited.

### The original two-institution reading, retained for the record

This is the headline, and it was not in the first-pass scan. The
line has **two copyright holders**:

| holder | years | files |
|---|---|---|
| **The University of Western Australia** | 2012, 2014 | `agirard/Mxcorr_dev.c`, `agirard/Mxcorr_rms_3d.c`, `jshragge/Mxcorr_rms_dev.c`, `utils/MexCorr.c`, `utils/MexCorr3D.c` |
| **Colorado School of Mines** | 2019, 2020, 2021, 2025, 2026 | the remaining ~58 files |

The UWA files are the **ancestors**. `jshragge/Mxcorr_rms_dev.c`
(UWA 2012) and `agirard/Mxcorr_rms_dev.c` (CSM 2019) carry the same
program description and differ by a 131-line diff, so the Mines
file is an evolution of the UWA one. A derivative needs the
permission of both parents, so **relicensing the Mines code
requires UWA's grant as well as Mines'.** The audit's open question
2 assumed one institution; it is two, in two countries, and the
harder one is upstream.

The mitigating reading, same as `passive-suite.md` limit 1: a
notice does not create ownership. A UWA notice on UWA-era work is
more plausible as a real claim than the UT Austin boilerplate was,
but the maintainer's attestation of 2026-09-11 is that he wrote
these from scratch during his PhD. That question is his and
Shragge's to answer per file.

**Recommended route, the same one that closed `cullenyoung/`:
reimplement from the literature.** Ambient-noise cross-correlation
is among the most thoroughly published methods in seismology, and
the maintainer and Shragge have published their own work on this
exact processing. Citing their own papers avoids both the UWA
grant and the Mines grant, and it is almost certainly faster than
either conversation. The open item is which of their papers
documents the CC+S panel and the RMS convergence curve; the
maintainer knows his own bibliography and should name them.

### The inventory in `passive-suite.md` sect. 2 is wrong in one place

`utils/MexCorr.c` and `utils/MexCorr3D.c` are listed there under
"Interferometry core, CPU cross-correlation". They are not. Both
declare "Correlate PS and wavefields with lags", take P and S
wavefield inputs, and correlate over lags in $x$, $z$, and $t$
around selected points. That is an **extended imaging condition**
for elastic imaging, not ambient-noise interferometry. They are
phase 11 work, and both are UWA 2014. Correct the scope map.

The real CPU ambient correlators are in `agirard/`:

| file | holder | lines | what it is |
|---|---|---|---|
| `agirard/Mxcorr_dev.c` | UWA 2012 | 98 | all-pairs trace correlation of a 2-D volume, FFT input required; the earliest ancestor |
| `agirard/Mxcorr_rms_3d.c` | UWA 2012 | 185 | CC+S panel and RMS convergence curve, ambient |
| `jshragge/Mxcorr_rms_dev.c` | UWA 2012 | - | same program, Shragge's copy |
| `agirard/Mxcorr_rms_dev.c` | CSM 2019 | 198 | the Mines-era evolution of the above |

Input is a complex cube on (frequency, receiver, window); output is
a CC+S panel on (lag-frequency, receiver, cross-receiver) plus a
1-D normalised RMS convergence vector against window count.

### The GPU ladder collapses to one tool

The version ladders are development history, as `passive-suite.md`
predicted. The family tree, from the files' own derivation notes:

- **`MxcorrRT_gpu_v7`** (claude, 1148 lines) is the **superset**:
  radial/transverse rotation, multi-GPU broadcast with masters
  partitioned across devices, double-buffered H2D, per-GPU IFFT,
  power-of-2 pad auto-rounding, and `pread` with
  `POSIX_FADV_DONTNEED` to keep a 150 GB input from saturating the
  page cache.
- **`Mxcorr3_gpu_v8`** is `MxcorrRT_gpu_v5` with the rotation and
  coordinate machinery stripped.
- **`Mxcorr3_gpu_auto`** is `Mxcorr3_gpu_v8` with the second input
  removed, so it self-correlates and can exploit Hermitian
  symmetry for roughly 2x.

So three programs are one algorithm with two switches: rotate or
not, and one input or two. `Mxcorr3_gpu_opt` is an older parallel
optimization branch, superseded. The component family
(`multicomp` 2020, `allcomp` 2026, `all4obncomp` 2026,
`allcomp_rms` 2026, `ellipticity` 2026) and the VRT family
(`MxcorrVRT_gpu` 2021, `_aaron` 2025) are variations on the same
core and should be surveyed the same way before any port.

### Post-processing, all CSM 2026

- `utils/Mxcorr_exclude.c` (176 lines), drop stations from a
  correlation cube and its coordinate file, keeping the two
  consistent. Header: **"Author: Jeffrey Shragge (with Claude)"**.
- `utils/Mxcorr_offset_gather.c` (535), master-indexed to
  common-offset reorganization of `Mxcorr_multicomp_gpu` output.
- `utils/Mxcorr_spatial_interp.c` (956), scattered receivers to a
  regular Easting/Northing grid for 3-D visualisation of
  `Mxcorr_allcomp_gpu` output.

### Findings

1. **Open question 3 is answered.** `claude/` is AI-assisted
   development work, confirmed by `utils/Mxcorr_exclude.c`'s
   "(with Claude)" byline and by the directory's commit history,
   which also carries viscoelastic and RTM work. It is not an
   xcorr directory and it is not a person. Machine-generated
   output is not copyrightable on its own and human-directed work
   is; the practical point for gabbro is disclosure, and it is
   already disclosed, which is the right habit.
2. **`yidan/`'s two xcorr files are byte-identical copies** of the
   `cwp_gpu` originals and carry the original authors' headers.
   Nothing of that author's is present, so no consent is owed to
   them for this line. One name off the list.
3. **`agirard/old/` is broken.** Its entries are absolute symlinks
   into `/u/st/by/agirard/code/CWP_CTEAM/...`, a cluster path that
   does not exist here, so `kernelxcorr.cu` and `Mxcorr_rms_gpu.cu`
   are dangling. Nothing to audit and nothing to port; they are
   tracked in git as symlinks.
4. **GPL boilerplate is inconsistent and therefore uninformative.**
   The older files carry the full six-line block; the newer
   `claude/` files carry one line; `claude/Mxcorr_ellipticity.cu`
   carries none at all while its copyright line reads
   "GPLv2+". None of this is decisive either way: the copyright
   holder may relicense its own work regardless of the notice it
   shipped under.

### Rows

Verdicts are held pending the maintainer's ruling on the
reimplement-versus-grant question, which now involves two
institutions.

| group | files | holder | verdict | note |
|---|---|---|---|---|
| CPU ambient correlators | 4 | UWA 2012, CSM 2019 | pending | two-institution lineage; reimplement recommended |
| `MexCorr`, `MexCorr3D` | 2 | UWA 2014 | **phase 11** | extended imaging condition, mis-inventoried as passive |
| GPU ladder, `RT`/`3`/`auto` | ~20 | CSM 2020-2026 | pending, **collapse to one tool** | `MxcorrRT_gpu_v7` is the superset |
| GPU component and VRT families | ~10 | CSM 2019-2026 | pending, survey before porting | |
| post-processing trio | 3 | CSM 2026 | pending | one AI-assisted, disclosed; `Mxcorr_offset_gather.c` ruled C on 2026-10-20 (below) |
| `yidan/` copies | 2 | CSM, originals' headers | duplicates, ignore | byte-identical to `cwp_gpu` |
| `agirard/old/` | 2 | n/a | broken symlinks, ignore | dangling cluster paths |

### Open

**All four closed 2026-09-14.** Kept for the record.

1. ~~Which published papers document the CC+S panel and the RMS
   convergence curve?~~ **ANSWERED.** Girard and Shragge (2020),
   *Geophysical Prospecting* 68(1):293-312, for the RMS
   convergence curve, with Girard (2019), the UWA thesis, as the
   fuller source. Pinned in the section below.
2. ~~The UWA grant.~~ **MOOT.** The literature route is taken, so
   nothing is copied and no grant is sought from either
   institution. The thesis is UWA-era and openly published, which
   is what retires this rather than any consent.
3. ~~Per-file attestation on the UWA notices.~~ **MOOT**, and
   superseded in general by the standing ruling above: no notice
   in this tree is evidence of anything. The one deliberate
   declaration (the 2016 CPU ancestor) is attested and recorded,
   and is not load-bearing for a port that copies nothing.
4. ~~Correct `passive-suite.md` sect. 2.~~ **DONE 2026-09-14.**
   `MexCorr` and `MexCorr3D` now sit outside the interferometry
   core with the reason attached.

### `Mxcorr_offset_gather.c` and `MdetrendSpline.c`, ruled 2026-10-20 13:27 MDT

The response to the outside review of 2026-10-15 (sect. 6) found no
row with a verdict for the two programs that the headers of
`tools/offgather/` and `tools/detrend/` name.
`utils/Mxcorr_offset_gather.c` is one of the post-processing trio
above; `utils/MdetrendSpline.c` sits beside it in `utils/` at the
pin and was missing from the inventory. Both are also in the `src/`
of the WA DNR Phase I deliverable, whose package licenses them
GPL-2.0-or-later as works derived from `librsf` (`PROVENANCE.md`,
the entry for the two tools).

| file | lines | header | derivation | attested author | verdict | provenance | consent |
|---|---|---|---|---|---|---|---|
| `utils/Mxcorr_offset_gather.c` | 535 | not read at the pin; the deliverable's package declares GPL-2.0-or-later | a program against the Madagascar API | Shragge and Girard, as `tools/offgather/`'s header attributes it; not attested in person | **C**, reimplemented as `tools/offgather/` | `original work.` | none owed: no code crossed |
| `utils/MdetrendSpline.c` | - | the same | the same | Shragge, as `tools/detrend/`'s header attributes it; not attested in person | **C**, reimplemented as `tools/detrend/` | `original work.` | the same |

The verdict is C for both, and it was carried out before it was
written down: neither body was ever read, and the tools were written
to `docs/specs/chain-tools-v1.md`, which took from the programs only
what they do and the parameters the deliverable ran them with. C is
the right letter because the package's GPL declaration bars the code
whatever its authors would grant (row format, above). What reached
gabbro is a description and a set of parameters, which carry no
copyright, so no grant or consent is needed for the tools; the credit
the designs are owed stays in each header's `Algorithm:` line. No
authorship offer arises: the designs are the maintainers' own (ADR
0005).

A record from Jeffrey Shragge is therefore not a condition of the
verdict. The one step it would still settle is the reading of
2026-09-17, when the deliverable's copies were opened for their
headers only: rule 4 clears a program the maintainer wrote himself,
and `MdetrendSpline.c` is attributed to Shragge alone. If he confirms
the two bylines and that both programs are his own work against the
API, the date goes in the attested-author column; the verdict stands
either way.

*Amended 2026-10-20 22:04 MDT: "neither body was ever read" above
is true of the sessions that wrote the spec and the tools, not of
the maintainer. He stated on 2026-10-20 that `MdetrendSpline.c` is
Shragge's alone and that he read it, as the attestation's sect. 1
records of all eleven WA DNR programs
(`docs/design/maintainer-attestation.md`, the addendum of 2026-10-20
22:04 MDT). The verdict stands: what `tools/detrend/` takes from the
program is the description and parameters the spec records, and C
answers for the code, which did not cross. Shragge's confirmation of
the byline is still the one step the paragraph above names.*

## The xcorr line, continued: the literature route and the target design

### The papers, pinned 2026-09-14

The maintainer named Girard and Shragge 2020a,b and Girard,
Shragge and Olofsson 2023. Checked against the tree and the
literature:

- **Girard, A.J. and Shragge, J. (2020). Automated processing
  strategies for ambient seismic data. *Geophysical Prospecting*
  68(1), 293-312. doi:10.1111/1365-2478.12794.** This is the RMS
  convergence curve. `agirard/Mxcorr_allcomp_rms_gpu.cu` cites it
  in-source with equation numbers ("eqs 8-9") and reproduces the
  formula, so the derivation is already anchored:

    $$C(c, N_W) = \frac{1}{N_W}\sqrt{\sum_{i,j,f}\Big|\sum_{n \le N_W} x_{i,n}\thinspace\overline{x_{j,n}}\Big|^2}$$

- **Girard, A.J. (2020). Direct migration of ambient seismic data.
  *Geophysical Prospecting* 68. doi:10.1111/1365-2478.12792.**
  Same volume, adjacent DOI.
- **Girard, Shragge and Olofsson (2023), *Geophysics*.** Taken on
  his word; pin the volume and DOI when the header is written.
- **Issa, N., Lumley, D. and Pevzner, R. (2017). *GJI* 209:1622**,
  credited in-source as the source of the noise-variance
  $\sim 1/\tau$ result the convergence curve rests on. An external
  upstream: it carries an `Algorithm:` citation and, per the
  2026-09-11 rule as extended, an authorship offer question.

**Resolved 2026-09-14:** *Geophysical Prospecting*, confirmed by
the maintainer. The 2019-versus-2020 wobble is only online-first
versus issue date, not a second paper.

**This closes the institutional question.** With the method
published in his own papers, the route for the whole xcorr line is
reimplement and cite: `original work.` with `Algorithm:` naming
Girard and Shragge (2020) and Issa and others (2017). Neither the
Mines grant nor the UWA grant is needed. The 2016 UWA declaration
above still wants his word, but it stops being load-bearing.

### Target design, the maintainer's directive of 2026-09-14

He specified what the ladder should collapse to. Mapped against
what already exists:

| requirement | nearest existing | lines |
|---|---|---|
| 1. one component (ZZ), single data input plus locations | `Mxcorr3_gpu_auto` (single input, Hermitian); coordinate handling from `Mxcorr_ellipticity` (`recs=` `[2,nr]`) | 661 |
| 2. three inputs, nine correlations, with rotation | `claude/Mxcorr_allcomp_gpu.cu`, exactly this: `in=N in2=E in3=Z`, outputs RR TT ZZ RT TR RZ ZR TZ ZT | 1357 |
| 3. four inputs, sixteen correlations (P,x,y,z) | `claude/Mxcorr_all4obncomp_gpu.cu`, exactly this: `in=N in2=E in3=Z in4=P`, sixteen outputs | 1498 |
| 4. multi-GPU throughout | the `MxcorrRT_gpu_v5+` architecture: masters partitioned across devices, each window read once and broadcast async, per-GPU IFFT, RMS summed on host | 1148 |
| 5. exploit Hermitian symmetry | `Mxcorr3_gpu_auto`'s `want_sym` | - |

So all five capabilities exist; none of them exist together. The
port is a consolidation, not new science.

**Requirements 4 and 5 currently contradict each other.**
`Mxcorr3_gpu_auto`'s own header states `want_sym=y` "requires
ngpu=1". The reason is structural: masters are partitioned across
GPUs, but symmetry pairs (master A, receiver B) with (master B,
receiver A), which can land on different devices. Two ways out,
and the choice belongs in the spec: partition by pair-block rather
than by master, or compute the upper triangle per GPU and fill the
lower by transpose-conjugate on the host after the reduction.
Making these two work together is the single most valuable thing
the reimplementation can do that the existing code does not.

**CORRECTION 2026-09-14, on the maintainer's challenge.** The
claim previously written here, that the nine blocks reduce to six
and the sixteen to ten, was **wrong arithmetic**, and his
observation that RT and TR differ in real data is correct and
expected. The accurate statement:

The relation $C_{ij}(A,B) = \overline{C_{ji}(B,A)}$ is exact for
the raw correlation, but **the station roles swap**. It does not
say $C_{RT} = C_{TR}$ at the same index. Comparing the RT volume
against the TR volume at a fixed (receiver, master) pair compares
two different physical quantities; in a layered isotropic medium
both are near zero, and in real data they differ through
Rayleigh-Love coupling, anisotropy, scattering, and anisotropy of
the noise field itself. That difference is signal, not a bug, and
any port that "fixes" it by symmetrizing destroys the measurement.

As a redundancy the relation is an **involution** pairing
$(i,j,A,B)$ with $(j,i,B,A)$, whose only fixed points are $i=j$
together with $A=B$. So the saving is a **factor of two overall**,
the same factor already available in the single-component case.
There is no additional multicomponent gain. The six and ten counts
would follow from $C_{ij}(A,B) = \overline{C_{ji}(A,B)}$, without
the station swap, which is not the relation.

**The existing code already has this right.**
`claude/Mxcorr_allcomp_gpu.cu` line 254 declares

    bool want_sym[NCOMP_MAX];    /* RR=0, TT=1, ZZ=2 are symmetric */

enabling symmetry on the diagonal blocks only. That is exactly the
set the involution maps to itself. The off-diagonal blocks are
related across blocks, RT to TR with the stations transposed,
which cannot be exploited inside one block and is therefore left
alone. The port should keep this behaviour, not extend it.

**Sign rule, if the cross-block relation is ever exploited.** The
rotation is per-pair: the file states
`theta = atan2(cy1-cy2, cx1-cx2) + dtheta for the pair (ir1, ir2)`,
so swapping receiver and master turns the azimuth by $180°$, giving
$R \to -R$ and $T \to -T$ while $Z$ and $P$ are unchanged. Hence

$$C_{ij}(A,B) = (-1)^{h}\thinspace\overline{C_{ji}(B,A)}, \qquad h = \text{#}\lbrace\text{horizontal components in } (i,j)\rbrace$$

So RR, TT, RT, TR, ZZ, PP, PZ, ZP carry $+$, and the mixed
horizontal-scalar blocks RZ, ZR, TZ, ZT, RP, PR, TP, PT carry
$-$. This is consistent with `want_sym` being set on RR, TT and ZZ,
all of which have even $h$.

**Amended 2026-09-14, found by the correlator's anchor A4 when
the relation was first exploited:** the $(-1)^h$ factor turns
with the pair azimuth, so it applies only across two distinct
stations. A station paired with itself has no direction to flip,
and every self-pair block obeys the plain conjugate relation with
$+$, mixed components included. The gabbro spec
(`gabbro-passive`, `docs/specs/xcorr-v1.md` sect. 4) carries the
exception.

**Deconvolution breaks the symmetry outright.** `want_decon` with a
water level `eps` divides by a magnitude that depends on which
trace plays the master role, and the file dispatches separate
`xcorr_hh_decon_batch`, `xcorr_zz_decon_batch`, `xcorr_hz_decon_batch`
and `xcorr_zh_decon_batch` kernels for exactly that reason.
Correlation is symmetric; deconvolution is not. So requirement 5 is
available only when `want_decon=n` **and** the two input sets are
the same file, which is narrower than the directive implies. The
spec must say so, and the cpu/gpu agreement gate must cover the
decon-on case where no symmetry shortcut exists.

**Recommended shape: one tool.** Component count $n \in \lbrace 1,3,4\rbrace$
inferred from the number of inputs, $n^2$ outputs, rotation
optional for $n \ge 3$, multi-GPU unconditional, Hermitian symmetry
used whenever the two input sets are the same file. That replaces
`auto`, `allcomp`, `all4obncomp`, `multicomp` and the whole v2-v8
ladder. The seven largest files in the line alone are about 8400
lines today, nearly all of it duplicated.

### Two capabilities outside the five

- `agirard/Mxcorr_allcomp_rms_gpu.cu` (1541 lines) is `allcomp`
  plus the RMS convergence diagnostic, and is the file carrying the
  paper citation. The diagnostic should be an option on the one
  tool, not a separate program.
- `claude/Mxcorr_ellipticity.cu` (543 lines) computes Rayleigh-wave
  ellipticity from ambient noise,
  $\alpha(f) = (-i\thinspace C_{ZR} + i\thinspace C_{RZ})/C_{ZZ}$, water-level
  regularized, entirely in the frequency domain with no inverse
  FFT, radial defined by per-pair azimuth. It consumes the
  nine-component output rather than competing with it. **In phase 7
  scope, ruled 2026-09-14.** It becomes a sixth requirement
  alongside the directive's five, and it is the one consumer that
  fixes the rotation convention, since its radial is defined by the
  per-pair azimuth in the general sense.

## Dispersion and ANT: the anchors, given 2026-09-14

The maintainer named the sources for the two streams the thesis
does not cover. Both change character as a result, and the ANT one
changes more than its ledger entry suggested.

### Dispersion, ledger item 10

Four anchors, three of them verified against the literature on
2026-09-14 and one not yet.

- **Girard, A.J., Shragge, J. and Olofsson, B. (2023). Low-frequency
  ambient ocean-bottom node surface-wave seismology: A Gulf of
  Mexico case history. *Geophysics* 88(1), B21-B32.
  doi:10.1190/geo2021-0732.1.** This also closes ledger item 8;
  the volume and DOI were the thing outstanding.
- **Girard, A.J., Shragge, J., Danilouchkine, M., Udengaard, C. and
  Gerritsen, S. (2024). Observations from the seafloor:
  ultra-low-frequency ambient ocean-bottom nodal seismology at the
  Amendment field. *Geophysical Journal International* 239(1),
  17-36. doi:10.1093/gji/ggae249.** The Amendment data set the
  maintainer referred to. Its dispersion methodology is
  phase-velocity-frequency (PVF) analysis, generated from
  processed virtual shot gathers to separate low-frequency surface
  waves from dispersive guided P-wave modes. That is the method
  behind the `Mdispersion` panel transforms.
- **Adesh Pandey**, PhD thesis at CWP, Colorado School of Mines,
  "Ocean Bottom Ambient Seismology for Low Frequency Elastic Model
  Building for Full Waveform Inversion Applications", plus
  Pandey and others (2025), "Ocean-bottom seismic interferometry
  in coupled acoustic-elastic media", *GJI* 242(3), ggaf271, and
  "First-order control factors for ocean-bottom ambient seismology
  interferometric observations", *GJI* 243(2), ggaf351. Pin the
  thesis number and the exact page ranges before the headers are
  written.
- **Davis, D., Shragge, J., de Ridder, S., Girard, A.J. and
  Pandey, A. (2026). Interferometric frequency-domain gradiometry.
  *Geophysical Journal International* 245(3), ggag146.
  doi:10.1093/gji/ggag146.** Supplied 2026-09-14 and verified.
  This is a dispersion anchor, and a different one from the rest:
  I-FDG takes spatial and temporal wavefield derivatives of a
  correlated ambient VSG volume to get surface-wave slowness
  ("sloth"), then inverts that to local frequency-dependent
  phase velocity. It is an alternative to two-station picking
  rather than a variant of it.

  **CORRECTED 2026-09-14 on the maintainer's pointer: it is
  implemented in the tree, in `ifdgfield/`**, which the earlier
  pass had not connected to the paper. The directory name decodes
  as I-FDG. It was previously invisible to this audit because the
  xcorr sweep matched on `*xcorr*` and the first-pass table listed
  it only as a GPL-text count of 7.

  What is there, filenames only, no contents read: `Mifdg.c`,
  `Mifdg_pseudospectral.c`, `Mlapcot.c` with `lapcot_core.{c,h}`,
  `Mvsgstack.c` with `vsgstack_core.c`, `Mgp_sloth_interp_poststack.c`
  with `gp_core.c` (the "sloth" of the paper),
  `Mpolydipfilter3d_{uniform,nonuniform}.c` with `polydip_core.{c,h}`,
  `gridded_nufft_core.c`, `ifdg_ratio.c`, three python pickers
  (`pick_boundary.py`, `picks_to_corridor.py`, `qc_corridor.py`),
  and a tracked static library `liblapcot_core.a` which does not
  cross, same as `cullenyoung/`'s tracked binaries.

  So the standing was wrong in a useful direction: I-FDG is **both**
  a capability absent from the `passive-suite.md` sect. 2 inventory
  **and** a directory with a reference implementation and a
  published paper. The literature route is available (Davis and
  others 2026), Davis is owed an offer either way, and
  `ifdgfield/` declares no Madagascar derivation in the first-pass
  scan, so it is not barred territory. It needs its own row set,
  which is the one genuinely unstarted piece of stream 10.

### Pels (2026) is time-reverse imaging, not dispersion

Named by the maintainer alongside the dispersion anchors, but the
paper is an imaging paper and the distinction matters for which
phase it lands in.

- **Pels, M., Shragge, J. and Girard, A.J. (2026). 3-D Elastic
  Time-Reverse Imaging of a Linear Void Anomaly. *Geophysics*
  91(4), July-August 2026, KS99-KS115.** Volume, issue and pages
  on the maintainer's word; the journal version is too recent for
  Crossref, which carries only the EarthArXiv preprint,
  doi:10.31223/x56r17. Pin the journal DOI when it appears.
- Its direct predecessor, found while verifying: **Shragge, J.,
  Girard, A.J., Oren, C. and Krahenbuhl, R. (2024). Elastic
  time-reverse imaging of backscattered surface-wave data.
  *Geophysics* 89(4), KS119-KS128. doi:10.1190/geo2023-0569.1.**

Time-reverse imaging is imaging, so under ADR 0015 both are phase
11, not phase 7. They do not anchor the `Mdispersion` family.

**CONFIRMED 2026-09-14.** The classification holds, and the
maintainer gave the reason the two subjects sat together in his
head: the Pels work uses dispersion in order to do **ETRI with
different modes**, so modal separation of surface waves is feeding
an imaging method. Dispersion in service of imaging, not
dispersion extraction as phase 7 means it.

**Watch item, not an anchor.** He notes that if the mode work is
not in the 2026 paper then it is active development, which means
unpublished, which means it is not a permitted source under
`CLEANROOM.md` sect. 2 and cannot anchor anything yet. Two
consequences: do not reach for it when the `Mdispersion` family is
specced, and revisit when it publishes, because modal separation
would be a genuine addition to the passive suite. It also settles
that Madeleine Pels is owed an authorship offer on any route.

**These two papers matter a great deal elsewhere, though.** The
audit's opening section records ETRI as barred at any price, with
its capability to be "reimplemented from the literature in phase
11". Can Oren is an ETRI author and a co-author of the 2024 paper;
Shragge and the maintainer are on both. **So the literature that
phase 11 needs in order to rebuild the barred ETRI capability now
has names and DOIs.** That is the most useful thing these two
citations do for the audit, and it closes the loop on the one
verdict C in the whole tree.

**Both Pandey and Pels have directories in the tree** (`adesh/`
and `MadeleineP/`), and `adesh/` holds 11 of the 62 declared
Madagascar derivatives including the barred ETRI code. So the
literature route is not merely preferable for them, it is the only
route: their directories cannot be opened at all. The published
work makes that costless.

The 2026 citations add three names to work through on the same
test. **Daniel Davis** has `daniel/` in the tree, so an offer is
owed. **Can Oren** has code in `adesh/ETRI/` and `cwp_gpu`, so an
offer is owed, and his is the one whose code gabbro is barred from
ever reading. **Sjoerd de Ridder** (Leeds) is **citation only, confirmed
2026-09-14 by the maintainer: no code of his is in the tree.**
**Richard Krahenbuhl** is likewise citation only if the 2024 paper
is cited at all. Both confirmations are the maintainer's word on
2026-09-14, and both are the adopted test returning the expected
answer rather than an exception to it.

### The offer rule meets its first hard case

The ruling of 2026-09-14 gives an offer where an `Algorithm:` line
stands in for an author's unpublished code. Pandey and Pels expose
an ambiguity in how that is measured, and it matters immediately:

- Read as **"we opened their files"**, neither gets an offer,
  because their directories are barred and never will be opened.
- Read as **"we had access to their code"**, both get an offer,
  because their code sits in the tree gabbro's maintainers hold.

The first reading produces the perverse result that the more
m8r-contaminated an author's directory is, the less likely they
are to be offered authorship, while Cullen Young is offered one
only because his files happened to be readable. **This document
takes the second reading**, which matches the wording the
maintainer selected ("code we had access to") and gives the
sensible answer. Flagged rather than buried, because it is a
change in the operative test.

### ANT, ledger item 12, and it is not an audit item any more

The maintainer is building the ANT now, outside `CWP_CTEAM`, at
`~/Dropbox/ANT/`. So `Msraytomofd` in the tree is not the thing to
port, and item 12 stops being a provenance question about center
code and becomes a design question about new work by a gabbro
author.

What the prototype is, from `~/Dropbox/ANT/Aaron/ANTExample.ipynb`
on 2026-09-14: a working two-station ANT chain whose picking
methodology is modelled on Magrini's, by way of **seislib**, then
modified by the maintainer.

- **seislib is MIT** (verified in the installed 1.1.4 metadata and
  at `github.com/fmagrini/seislib`). MIT is already on
  `CLEANROOM.md` sect. 2's permitted list, so reading it and
  deriving from it is permitted today, with no ADR and no
  amendment. This is the one upstream in the whole audit that
  required nothing.
- **Citations**: Magrini, F., Lauro, S., Kästle, E. and Boschi, L.
  (2022). Surface-wave tomography using SeisLib: a Python package
  for multiscale seismic imaging. *GJI* 231(2), 1011-1030.
  doi:10.1093/gji/ggac236. The two-station phase-velocity
  measurement underneath it is Kästle, E., Soomro, R., Weemstra,
  C., Boschi, L. and Meier, T. (2016), *GJI*; pin its volume and
  pages when the header is written.

**The obspy wall, and it is the real finding here.** The prototype
imports `seislib` and `obspy`. **obspy is LGPL-3.0** (verified in
the installed metadata) and is already barred as a gabbro
dependency. seislib itself declares obspy as a hard requirement.
So:

- The *method* ports cleanly. The *prototype* does not, and
  neither does seislib as a dependency.
- Every obspy call has to be replaced before any of this crosses:
  miniSEED and StationXML reading, and the `Stream`/`Trace`
  handling the notebook is built on. gabbro's own IO layer covers
  part of that, and the DASCore interop is the other candidate.
- This is real scope on the ANT work and it belongs in the spec
  before code is written, not after. It is also an argument for
  writing the gabbro ANT against gabbro's IO from the start rather
  than porting the notebook.

**RULED 2026-09-14: from Magrini's papers, with seislib as a
reference implementation.** So the header is the lighter of the
two:

    Provenance: original work.
    Algorithm:  Magrini, Lauro, Kastle and Boschi (2022),
                Geophysical Journal International 231(2):1011-1030,
                doi:10.1093/gji/ggac236;
                after Kastle, Soomro, Weemstra, Boschi and Meier
                (2016), Geophysical Journal International.

No `derived from` line, no `third_party/seislib/MANIFEST.toml`, no
attribution obligation to discharge. MIT would have permitted the
heavier route too; the papers route simply costs less.

The audit records the fact that seislib was read as a reference
implementation, even though MIT asks nothing in return and the
provenance header does not mention it. That is for completeness of
the record, not compliance: someone reading this later should not
have to rediscover that an MIT package sat open on the desk while
the picker was written.

### The open-data consequence

The prototype's example runs on **II.COCO and II.KAPI**, two
Global Seismographic Network stations, with miniSEED and
StationXML on disk. That is openly available data, which makes it
a far better candidate for the phase 8 reproducible ANT example
than Lalor Lake, and it partly retires the worry recorded under
ledger item 5. The standing test-data ruling asked for the
maintainer's own open datasets; this is one, already working.

## `ifdgfield/`

Scanned 2026-09-14 at the pinned commit, header grep only per
sect. 1: the first 60 to 130 lines of each file, comment blocks and
includes, no algorithm bodies. This closes ledger item 8b, the last
unstarted piece of stream 10. Twenty tracked source and build files
plus the static library `liblapcot_core.a`, about 8500 source
lines. It is Daniel Davis's I-FDG implementation, the reference
code behind Davis and others (2026), *GJI* 245(3), ggag146.

**No file declares a Madagascar derivation.** No `efdtri`, `ewefd`,
or `wem` lineage, no "adapted from", nothing. The recurring phrase
"Madagascar program:" describes use of the m8r API for I/O, the
same reading already applied to `Mviscoe2d_dabc_C.c`. The first-pass
finding holds: this directory is not barred territory.

**Three programs are flagged under the amended sect. 1 rule.**
`Mifdg.c` (485 lines), `Mifdg_pseudospectral.c` (453), and
`Mlapcot.c` (221) carry long descriptive headers but **no copyright
line and no license text**, and each is an `M*.c` including
`rsf.h`. Flagged and held: headers read, bodies unread. On the
literature route below they never need to be opened, the same
bypass that covered `Mdeburst_omp.c`.

What the headers describe, recorded because it is the capability
inventory the phase spec needs. The pipeline is five stages over a
correlated ambient ZZ virtual-shot-gather volume:

1. **Mode isolation** (`Mpolydipfilter3d_uniform.c` 603,
   `Mpolydipfilter3d_nonuniform.c` 807, `polydip_core.c` 590):
   annular passband $|k| \in [\omega/v_{max}, \omega/v_{min}]$ with
   raised-cosine tapers, per frequency; the nonuniform variant runs
   a Gaussian-gridding NUFFT (`gridded_nufft_core.c` 416, citing
   Greengard and Lee 2004) for scattered receivers, the uniform
   variant a plain 2-D FFT. The corridor $[v_{min}(f), v_{max}(f)]$
   comes from the pickers below.
2. **Cotangent Laplacian** (`Mlapcot.c`, `lapcot_core.c` 655):
   discrete Laplace-Beltrami on a Delaunay triangulation of node
   positions lifted by bathymetry, citing Pinkall and Polthier
   (1993) and Meyer and others (2003), with embedded and intrinsic
   metric variants.
3. **Sloth ratio** (`ifdg_ratio.c` 114):
   $s^2 = V^*\thinspace\nabla^2 V / [(i\omega)^2(|V|^2 + \epsilon|V|^2_{ref})]$
   with a median-scaled confidence mask. `Mifdg.c` fuses stages 2
   and 3; `Mifdg_pseudospectral.c` is a regular-grid reference twin
   that swaps the cotangent stencil for the exact spectral symbol
   $-|k|^2$, existing to isolate the stencil's truncation error.
4. **Virtual-shot stacking** (`Mvsgstack.c` 558, `vsgstack_core.c`
   353): masked, exclusion-radius-weighted mean over masters.
5. **GP interpolation** (`Mgp_sloth_interp_poststack.c` 889,
   `gp_core.c` 836): Matern 5/2 Gaussian-process regression of
   $\log|s^2|$ onto a regular grid, LAPACK Cholesky underneath,
   posterior variance carried through by the delta method.

Plus three python pickers: `pick_boundary.py` (686, interactive
dispersion boundary picking over panel grids),
`picks_to_corridor.py` (444, picked curves to vmin/vmax corridor
splines and master-region mapping), `qc_corridor.py` (145, corridor
overlay QC).

### Findings

1. **The notices are the familiar boilerplate.** Six core files
   plus `Mvsgstack.c` carry "Copyright (C) 2026 Colorado School of
   Mines" with the GPL v2+ block; `Mgp_sloth_interp_poststack.c`
   and the two polydip programs carry the copyright line without
   the GPL text; `pick_boundary.py` reads "Copyright (C) 2025.
   Released under GNU GPL v2+" with no holder named. Under the
   standing ruling of 2026-09-14 none of this establishes dates,
   ownership, or order; it is recorded as artifact.
2. **`lapcot_core.h` carries `Author: Jeffrey Shragge`.** So the
   directory is not single-author: at least the Laplacian core
   attributes to Shragge, consistent with his authorship on the
   paper. Attested authorship per file is not needed on the
   literature route; the paper's author list covers the offer
   question.
3. **Three programs include `fftw3.h`** (`Mifdg_pseudospectral.c`
   and both polydip programs). FFTW is banned in gabbro; the
   reimplementation uses gabbro's own FFT. The NUFFT core is
   self-contained Gaussian gridding over a standard FFT, so
   nothing else is needed.
4. `polydip_core.h` is marked "automatically generated. DO NOT
   EDIT!", and two headers the programs include (`ifdg_ratio.h`,
   `vsgstack_core.h`) are not in the tracked tree at the pinned
   commit. The build regenerates or supplies them; nothing to
   audit, noted so nobody goes looking.
5. `SConstruct` and `SConstruct_OLD` are m8r user-directory build
   files (`$RSFSRC/user/ifdgfield/`) and do not cross.
   `liblapcot_core.a` is a tracked build artifact and does not
   cross, same as `cullenyoung/`'s binaries.

### Rows

**Verdict for the whole directory: reimplement from the
literature**, Davis and others (2026) as the anchor, with the
operator citations (Pinkall and Polthier 1993; Meyer and others
2003; Greengard and Lee 2004) joining the `Algorithm:` line of
whichever tool carries each piece. Nothing crosses, so the GPL
boilerplate never has to be adjudicated and the three flagged
files stay unread. Davis's authorship offer stands on the adopted
test, his unpublished code being in the tree, and is already on
the ledger's offer list.

**RULED 2026-11-30, added 2026-11-30 12:15 MST: the mode
isolation cites Pels and others (2027).** The maintainer's word:
the f-k polydip tool uses the Pels manuscript, soon to be
submitted, Pels, Shragge and Girard (2027) with probably one to
three more authors, its title on 2026-11-30 12:16 MST
"Polynomial *f-k* Mode Separation". The three polydip rows below
therefore read
`Algorithm: Pels and others (2027)`; until this ruling they read
`Algorithm: Davis and others (2026)` through "as above".
`gridded_nufft_core.c`, the transform of the nonuniform variant,
follows them through its own "as above"; the ruling did not name
that row. Davis and others (2026) remains the anchor of the rest
of the directory. The tool is not specified before the paper is
out (issue #104).

| file | lines | header | derivation | verdict | provenance |
|---|---|---|---|---|---|
| `Mifdg.c` | 485 | none, **flagged** | none declared | reimplement | `original work.` + `Algorithm: Davis and others (2026)` |
| `Mifdg_pseudospectral.c` | 453 | none, **flagged** | none declared | reimplement | as above |
| `Mlapcot.c` | 221 | none, **flagged** | none declared | reimplement | as above, + Pinkall and Polthier (1993), Meyer and others (2003) |
| `lapcot_core.c`, `.h` | 745 | CSM 2026, GPL block; `.h` names Shragge | none declared | reimplement | as above |
| `ifdg_ratio.c` | 114 | CSM 2026, GPL block | none declared | reimplement | `Algorithm: Davis and others (2026)` |
| `Mpolydipfilter3d_uniform.c` | 603 | CSM 2026, no GPL text | none declared | reimplement | `Algorithm: Pels and others (2027)`, ruled 2026-11-30 |
| `Mpolydipfilter3d_nonuniform.c` | 807 | CSM 2026, no GPL text | none declared | reimplement | as above |
| `polydip_core.c`, `.h` | 720 | CSM 2026, GPL block; `.h` generated | none declared | reimplement | as above |
| `gridded_nufft_core.c` | 416 | CSM 2026, GPL block | none declared | reimplement | as above, + Greengard and Lee (2004) |
| `Mvsgstack.c`, `vsgstack_core.c` | 911 | CSM 2026, GPL block | none declared | reimplement | `Algorithm: Davis and others (2026)` |
| `Mgp_sloth_interp_poststack.c`, `gp_core.c` | 1725 | CSM 2026, no GPL text / GPL block | none declared | reimplement | as above; GP regression is textbook (Rasmussen and Williams 2006), cite it |
| `pick_boundary.py`, `picks_to_corridor.py`, `qc_corridor.py` | 1275 | GPL v2+ note on the first, none on the others | none declared | reimplement | picker design feeds the phase 7 picker spec |
| `SConstruct`, `SConstruct_OLD`, `liblapcot_core.a` | n/a | m8r build boilerplate, artifact | n/a | do not cross | n/a |

### Open

1. ~~The scope call, ledger item 10's note, now concrete.~~
   **RULED 2026-09-14: I-FDG waits.** The maintainer's word: the
   I-FDG line is still in active development, so it goes to a
   later phase, not phase 7. That is the same posture as the Pels
   modal-separation watch item, and for the same reason: a method
   still moving is a poor thing to freeze a spec against, and its
   unpublished end may not even be a permitted source yet. The
   audit route (reimplement from Davis and others 2026) is
   recorded above and keeps; slot the work when the line
   stabilizes, at the earliest alongside phase 11. Consequence
   for stream 10: Davis and others (2026) drops out of phase 7's
   working anchor set with it; the phase 7 dispersion tools rest
   on Girard, Shragge and Olofsson (2023), Girard and others
   (2024), and the Pandey line.
2. Consent is not owed on the literature route; Davis's offer is,
   and its timing now rides this deferral under the
   committed-intent rule. See
   `docs/design/authorship-offers.md`.

## The BHP/Ocelot picking work on Wendian, audited 2026-09-16

On the maintainer's pointer, `wendian.mines.edu:~/BHP` (5.3 GB, 4366
files) was inventoried over ssh: 43 notebooks, two copies of a
python RSF reader, 4289 pick figures, nine `.npz` checkpoints, and
a small SAC/miniSEED/StationXML test set. Nothing was copied off the
cluster; notebook cells were scanned for imports, defined functions,
and paths, and only the two readers' headers were read.

### What it is, and the lineage it fixes

The notebooks (`ANT/aaron/ANT_iterative_bhp_v3` through `v21`,
`Picks_to_Tomo_*`, `TOMO_bhp_*`, `tomo_testing_*`, February to
March 2026) are the two-station picking and tomography of the BHP
**Ocelot** ocean-bottom nodal survey, reading correlation volumes
from `/projects/cwp_bhp_ocelot/agirard/` and the geometry from
`/projects/cwp_bhp_ocelot/RAW/GEOM/`. Three facts settle the
provenance chain the tree's `agirard/Mpickdisp.c` sits at the end
of:

1. **seislib is used as a library, not copied.** Every notebook
   imports `seislib.an` and `seislib.tomography`; the picker is
   called through a thin wrapper (`_call_extract` forwards to
   `an.extract_dispcurve`); the only `inspect` use reads signatures
   and, commented out, prints source for reading. No notebook
   defines `extract_dispcurve`, `get_zero_crossings`, or
   `velocity_filter`.
2. **The bootstrap is the maintainer's.** The functions the
   notebooks define (`bootstrap_dispersion`, `refine_pair_from_bootstrap`,
   `make_xstep_schedule`, `build_refcurve_from_disp`, `blend_ref`,
   `auto_seed_refcurve`, `estimate_refcurve_from_crossings`,
   `refine_dispcurve_pair_adaptive`, and their helpers, 35 to 38
   notebooks each) are the preset and step-schedule sweeps around
   seislib's picker, original to this work.
3. **`agirard/Mpickdisp.c` then translated seislib into C.** Its
   header says so ("all three are re-implemented here in portable
   C"; "the bootstrap + iterative-refinement strategy mirrors the
   Python notebook exactly") and adds the tier-1 per-pair image and
   ridge follower that the notebooks do not have. The maintainer
   attested on 2026-09-16 that the C was written with a Claude tool
   from seislib. It links GSL and FFTW3 and reads through the
   Madagascar API, so it cannot cross as a file on three counts; it
   was opened, after the attestation, for its interface and its
   tier-1 design only.

So the chain is: Kästle (2016) and Magrini (2022) papers, seislib
(MIT, verified 1.1.4) as the library, the maintainer's notebooks
(original orchestration, on proprietary data), the tree's C
(a translation of MIT code plus original additions), and gabbro's
`pickdisp` (`docs/specs/two-station-v1.md`), which carries no line
of seislib or of the C and cites the papers with seislib recorded
as the reference implementation read. **Tier 1, as shipped, is
`original work` and its header is right.**

**Consequence for tier 2.** The v2 fallback is seislib's
kernel-density picker with the notebooks' sweeps on top. Two
honest routes, and the spec must name one before that code is
written: (a) reimplement from the papers with seislib read beside,
as the ANT ruling of 2026-09-14 chose, which is defensible only
where the papers actually describe the mechanics (the ellipse
kernels, the thresholds, and the restart rules are seislib's, not
the papers'); or (b) translate seislib, which MIT permits, under
the `derived from seislib (MIT), see third_party/seislib/MANIFEST.toml`
form with the licence file carried and NOTICE naming it. The
tree's C took route (b) without the paperwork; gabbro's v2 should
take (b) with it, since (a) would misdescribe a translation.
Recorded in the two-station spec as D1's provenance clause.

### The reader

`read_in_rsf.py` and `read_rsf.py` (the second adds complex
types) are the same file that sits in the maintainer's
`Dropbox/NEW_Dropbox/Thesis/Ch4/imgrms/` and `PxPy_2019/`: a
UWA-era python RSF reader ("User defined data types for Grid IO",
`View` and `Grid` classes), **written by the maintainer at UWA**
(attested 2026-09-16). It is used only to get correlation volumes
into the notebooks. Its body was not read, gabbro's own python
reader was written clean-room in phase 1 against the RSF spec, and
nothing here depends on it; it is noted so nobody later mistakes
it for a source. Being the maintainer's own, it could cross if a
use ever appeared; none is expected.

### The data

Every product in the directory derives from the Ocelot survey
(BHP; the `cwp_bhp_ocelot` project; the nodal test set under
`ANT_data_test/` and the Ocelot miniSEED beside the GSN example in
`~/Dropbox/ANT/Aaron/` are the same survey). **It is proprietary
and is not a gabbro test asset on any route**: the standing
test-data ruling (open datasets, black-box in scratch, commit
nothing) applies with the first clause failing, so not even
scratch. The open example for the two-station line remains the
II.COCO and II.KAPI GSN pair (T5 in the two-station spec, the ANT
notebook's own example). The Garvey and others TLE paper in press
is the Ocelot companion (the tree's `hvsr/` headers call it "the
Ocelot ambient-noise / HVSR companion paper"), which is why the
HVSR figure anchor H6 names the Kilauea data and not this.

### Rows

| file | lines | header | derivation | verdict | provenance if reimplemented | consent |
|---|---|---|---|---|---|---|
| `agirard/Mpickdisp.c` | 2839 | own header, no licence text; declares seislib and the notebook as sources; links GSL, FFTW3 | seislib (MIT) translated to C; maintainer's notebook schedule; original tier 1 | **B, reimplement** (done for tier 1 as `pickdisp`) | tier 1: `original work.` + Algorithm: Magrini (2022), Kastle (2016), the image after Girard (2026); tier 2: route (b) above | maintainer's own; seislib MIT |
| `agirard/Mzcdisp.c` | 446 | own header, no licence text; cites Kastle (2016) | header read only, 2026-09-16 | **B, reimplement** | as the zero-crossing part of `pickdisp` (`zcout=`), already shipped | maintainer's own |
| `agirard/Mbessel_disp.c` | 975 | own header, no licence text | header read only | **B, reimplement**, deferred: the SPAC/Bessel route needs its own spec | `original work.` + the Bessel/SPAC anchor when specced | maintainer's own |
| `agirard/Mbesselpick.c` | 699 | own header, no licence text | header read only | **B, reimplement**, deferred with the above | as above | maintainer's own |
| `~/BHP/read_in_rsf.py` (Wendian, not in the tree) | 380 | none | the maintainer's own, UWA era (attested 2026-09-16) | does not cross; unread; no use expected | `original work.` if ever ported | maintainer's own |

None of these four needs the flagged-file rule: each carries its
own header and none declares a Madagascar derivation. They read
through `rsf.h` as every program in the tree does, which the audit's
sect. 1 rule treats as a hazard only when the file is headerless.

## The keystone source: Girard (2019), UWA doctoral thesis

Found 2026-09-14 on the maintainer's pointer, and it is the most
useful single finding of the session.

> **Girard, A.J. (2019). *Automated processing and direct migration
> of ambient seismic data.* Doctoral thesis (PhD), The University of
> Western Australia, School of Earth and Oceans.
> doi:10.26182/5d1ad35f77f01.**
> Supervisors: Jeffrey Shragge, Mike Dentith, David Lumley.
> **Full text openly available.**

Why it matters, in order:

1. **It is openly published**, so it is a permitted source under
   `CLEANROOM.md` sect. 2 without qualification.
2. **It is the maintainer's own work**, so no relicensing consent
   and no authorship offer arise from citing it.
3. **It is UWA-era and covers exactly the period of the genuine UWA
   chain of title**, the 2016 CPU correlator that
   `cwp_gpu/Mxcorr_rms_gpu.cu` declares itself adapted from. The
   thesis therefore **moots the UWA institutional question
   entirely**: the method is published, so the port reimplements
   from the publication and nothing needs UWA's grant.
4. **It has a resolvable DOI**, so the `Algorithm:` line points
   somewhere real.
5. Its two substantive chapters became the Geophysical Prospecting
   2020 pair, and a thesis carries the full method detail that the
   papers cut. For a reimplementation that is the better source.

One pleasing confirmation of the citation chain: David Lumley
supervised the thesis, and the in-source citation in
`agirard/Mxcorr_allcomp_rms_gpu.cu` credits Issa, Lumley and
Pevzner (2017) for the noise-variance result the RMS convergence
curve rests on.

### The provenance line for the xcorr tools

    Provenance: original work.
    Algorithm:  Girard (2019), UWA PhD thesis,
                doi:10.26182/5d1ad35f77f01;
                Girard and Shragge (2020), Geophysical Prospecting
                68(1):293-312, doi:10.1111/1365-2478.12794;
                Girard (2020), Geophysical Prospecting 68,
                doi:10.1111/1365-2478.12792;
                after Issa, Lumley and Pevzner (2017), GJI 209:1622.

Add Girard, Shragge and Olofsson (2023), *Geophysics*, once its
volume and DOI are pinned.

### It probably covers more of phase 7 than the correlator

The thesis abstract names "a data processing workflow, quality
control measures, and an ambient direct migration approach". The
quality-control measures are very likely the same QC chain
`passive-suite.md` sect. 2 lists as phase 7's first work stream:
the window statistics and masking family (`Mmeanmask`,
`Mmedianmask`, `Mpercmask`, `Mrmsmute3`), the window selection and
compaction family (`Mselectdata`, `Mstripzeros`, `Mpsdsqueeze`),
and plausibly the `deburst` family, whose IRLS method already
traces to Claerbout's GEE by way of Girard and Shragge.

**Action before the QC tools are specified: read the thesis and map
its chapters onto the `passive-suite.md` sect. 2 inventory.** If it
covers the QC chain as well as the correlator, then one openly
published document, authored by the maintainer, is the literature
anchor for most of phase 7's CPU half, and the provenance question
for those tools closes in a single stroke rather than file by file.

Two incidental notes. The thesis's dataset is a 3-D ambient survey
near Lalor Lake, Manitoba, validated against a coincident
active-source 3-D survey; whether any of it is open bears on the
standing test-data ruling, and is worth asking. And the "direct
migration" half is imaging, so it belongs to phase 11 rather than
here.

### Chapter map, read 2026-09-14, and what it closes

The thesis is on disk at
`~/Dropbox/NEW_Dropbox/Thesis/Thesis_FINALdec21_2018.pdf`, 137
pages, submitted 21 December 2018 and awarded 2019. Two citation
notes: the PDF title page reads "Direction Migration", a typo, so
cite the UWA record's "Direct migration"; and the supervisor list
is Shragge (principal), Dentith (coordinating), Lumley.

Five chapters. Chapter 2 is Study 1 (direct migration, synthetic),
chapter 3 is Study 2 (automated processing), chapter 4 is Study 3
(Lalor Lake 3-D field test). **Chapter 3 is phase 7's QC chain and
it specifies the whole of it.** Chapters 2 and 4 are direct
migration, so phase 11.

Chapter 3 gives a four-step workflow with four QC outputs
(its Figure 3.2). Mapped onto `passive-suite.md` sect. 2:

| thesis | gabbro tools | method and source |
|---|---|---|
| Step 1, masking (3.5.1) | `Mmeanmask`, `Mmedianmask`, `Mpercmask` | stack the per-trace envelopes, take RMS of the stack, subtract, cosine-taper 150 samples at each end, build a clip function from the 20th and 30th percentiles; top 20% of energy to zero, bottom 70% untouched, 10% cosine ramp between. Applied multiplicatively per trace. |
| Step 2, window selection (3.5.1) | `Mrmsmute3`, `Mselectdata`, `Mstripzeros` | short- versus long-term average to rank windows, then a **global** RMS threshold (60% retained at Lalor Lake), deliberately not a per-hour threshold, so quiet hours may keep every window and noisy hours none. |
| Step 3, time debursting (3.5.2) | the `deburst` family | L1 IRLS debursting, Claerbout (2014). Envelope per trace, preservation threshold at 70% of window RMS; above it amplitudes are reduced to the threshold without clipping, below it untouched. |
| Step 4, frequency debursting (3.5.3) | the `deburst` family, frequency variant | eqs 3.10-3.12: split the trace FFT into magnitude and phase, run the same L1 IRLS deburst on the **magnitude only**, reconstruct with the original phase and inverse transform. Explicitly not notch filtering, and the reason is given. |
| QC 1, PSD plots (3.4.2) | `Mpsdsqueeze` and a PSD tool | 30 s tapered windows, zero overlap, 4096 samples at 8 ms. Used as the primary reconnaissance tool, after Draganov and others (2013). |
| QC 2, CC+S panels (3.4.2) | the xcorr line | already anchored above. |
| QC 3, RMS convergence (3.4.2) | the xcorr line's diagnostic | eq 3.9, stacking the correlation variance over $x_i$, $x_j$ and $\tau$. Already anchored via Girard and Shragge (2020). |
| QC 4, beamsteering (3.4.2) | `Mbeamsteer_cpu`, `Mbeamsteer_uwa` | plane-wave dip spectrum, stacked over slowness $p = [p_x, p_y]$ relative to a centre reference trace, converted to apparent velocity and backazimuth. Method credited to **Cole (1995)**, PhD thesis, Stanford. |

**This closes ledger items 9 and 11 on the literature route**, and
closes them better than an attestation would have. The QC chain
and the beamsteering both reimplement from published sources, so
`agirard/Mdeburst_omp.c` and `agirard/Mbeamsteer_cpu.c`, the two
files carrying UT Austin Madagascar copyright headers, **never
need to be opened at all.** The hazard that `passive-suite.md`
sect. 1 limit 1 has been carrying since 2026-09-10 is not resolved
so much as bypassed. No attestation is needed for files nobody
reads.

**Correction to `passive-suite.md` sect. 1.** It cites the deburst
source as "Claerbout's Geophysical Estimation by Example (GEE)".
The thesis cites **Claerbout, J.F. (2014), *Geophysical Image
Estimation by Example*, LULU Press**, which is a different and
later book than GEE. Corrected there.

### The provenance line for the QC tools

    Provenance: original work.
    Algorithm:  Girard (2019), UWA PhD thesis, ch. 3,
                doi:10.26182/5d1ad35f77f01;
                Girard and Shragge (2020), Geophysical Prospecting
                68(1):293-312, doi:10.1111/1365-2478.12794;
                after Claerbout (2014), Geophysical Image
                Estimation by Example, LULU Press.

The beamsteering tools carry Cole (1995), PhD thesis, Stanford
University, in place of the Claerbout line. The PSD tool carries
Draganov, Campman, Thorbecke and Verdel (2013), *JGR Solid Earth*
118:4345-4360, for the QC usage. *Amended 2026-10-20 13:26 MDT: `winselect`
carries the thesis and paper lines alone, since none of its code
follows Claerbout (`docs/specs/qc-chain-v1.md` sect. 9).*

### What the thesis does not cover

The negative result matters as much as the positive one. The
thesis is ambient processing plus direct migration. It contains
**no surface-wave dispersion extraction, no dispersion picking, no
HVSR, and no tomography.** So:

- **Ledger item 10 (dispersion) is not closed by this.** The
  `Mdispersion` family and the six pickers need their own audit or
  their own literature anchors, and the SPAC/Bessel route
  especially is somebody else's published method.
- **Ledger item 12 (tomography) is not closed by this.**
  `Msraytomofd` is straight-ray traveltime tomography with
  Laplacian-smoothed CGLS, standard and well published, but not
  from this thesis.
- `hvsr/` was already handled on its own CC-BY route.

`passive-suite.md` presents the ANT chain as one pipeline. Half of
it now has a single-document provenance anchor and half of it has
none. Those are the next two streams.

### Lalor Lake, and the standing test-data question

Chapters 3 and 4 use a 227-hour, >700 Gb ambient survey over the
Lalor Lake volcanogenic massive sulphide mine in Manitoba,
validated against a coincident active-source 3-D PSTM volume. The
noise sources are named in the thesis as mine blasts, mine
traffic, and on-site electrical generators, which is what makes it
the natural test case for the QC chain: every step in chapter 3
exists because of something in this data set.

That is also why it looked unlikely to be open. **The expectation
was wrong: see ledger item 7**, updated 2026-09-14. The raw
traces are reported open under Canada's Targeted Geoscience
Initiative through GEOSCAN, multi-terabyte and request-based,
with the continuous-versus-active-source scope of the record
still to confirm on first contact. The phase 8 reproducible
example still plans on a small open dataset (the GSN pair);
Lalor Lake's role, if the ambient volume is confirmed, is
verification of the QC chain against the data that shaped it.

### The other thesis, now identified and resolved

`claude/VISCOE2D_DEV_NOTES_PHASEB.md` and
`claude/viscoe2d_gpu_mfd_dabc.cu` refer to "thesis Fig 4.7" and a
"thesis-optimal ndab=3". This section formerly recorded that as a
different thesis by a different person, still owed a provenance row
when the viscoelastic code is audited. **Both halves are settled as
of 2026-09-15.** The thesis is Powell (2017) and the row is the
`cameron/` section above, which carries the citation, the three
confirmations, and the correction that `ndab` is the width in grid
points of the Double Absorbing Boundary, not a damping parameter.
It remains phase 11. Nothing further is owed here.

## `m8r_specfem2d/`, scanned 2026-09-24

Ahmed Ahmed's SPECFEM2D bridge, landed at `dc49f6d` on 2026-09-21,
three weeks after the old pin and therefore invisible to every
section above. Scanned 2026-09-24 when the maintainer asked where
phase 12's modelling engine would come from. 2,739 source lines
plus a 416-line reference `Par_file`. Also landed, at `1db9846`:
`ahmedahmed/test.txt`, empty, a placeholder like `tugrul/` and
nothing more.

The directory name is misleading. It is a bridge that writes a
SPECFEM deck, runs SPECFEM as a separate program, and converts the
SEM output back to RSF. It is not an m8r module and it is not
SPECFEM.

### No source was read

Sect. 1 rule 2 flags a headerless program that reads RSF on the
same footing as a declared derivative, and every file here is
headerless, so the scan stayed at metadata and import lines. What
follows is from `find`, `wc`, `git log`, and a grep of import
statements only.

### Findings

1. **No file imports the Madagascar Python API.** The `import
   rsf_io as R` that appears throughout is Ahmed's own local
   module `m8r/rsf_io.py`, not `rsf.api`. A first grep for
   `import rsf` matched it as a substring and briefly suggested
   otherwise; the per-file import listing corrects that.
2. **`m8r/rsf_io.py` (347 lines) is standalone RSF I/O.** It
   imports `io`, `os`, `re`, `sys` and numpy, nothing else. If its
   provenance holds up it is the cleanest artifact in the whole
   `CWP_CTEAM` tree: a dependency-free RSF reader and writer by a
   consenting author.
3. **The only Madagascar coupling in the package is
   `from rsf.proj import *`** in `SConstruct` and
   `example/SConstruct`. That is the GPL SCons layer, which gabbro
   replaces with its own flow engine, so those two files have no
   reason to cross.
4. **No file carries any licence or copyright text.** Zero hits
   for copyright, licence, GPL or SPDX across the package.
5. **The risk parent here is SPECFEM, not m8r.** SPECFEM is
   GPL-3.0, confirmed 2026-09-24 for `specfem2d`, `specfem3d` and
   `specfem3d_globe`. Nothing in this package can be linked
   against it, but nothing in this package tries to: it runs
   SPECFEM at arm's length as a separate process, which is the
   pattern the GPL permits and which `PLAN.md` sect. 1.4's
   reasoning already blesses.

### Ahmed's attestations, given in person 2026-09-24

Given to the maintainer with Ahmed present, and relayed the same
day:

- **Relicensing consent: granted.** Ahmed consents to his work
  being folded into gabbro under Apache-2.0. This is the first
  code grant the audit has obtained from any upstream author, and
  it is the only one the tree has needed so far.
- **`rsf_io.py`: written from the published RSF format
  description.** Asked and answered the same day: the ambiguous
  "from the template" of the first telling means the published
  format description, not m8r's I/O source and not a file in the
  tree. Verdict A, and Open 1 closes. The consequence is in
  "An independent RSF implementation" below.
- **`sem_deck.py`: unknown.** Ahmed does not recall what he wrote
  the deck writer against. **Ruled usable by the maintainer the
  same day**, and the scan that followed the ruling found the
  question was aimed at the wrong file. See below.

### An independent RSF implementation, and how to use it

`rsf_io.py` is now the only thing in reach that reads and writes
RSF, was written from the published format description rather
than from m8r, is 347 lines on stdlib and numpy alone, and comes
with its author's Apache-2.0 grant. That makes it a genuine
second opinion on `docs/specs/rsf-v1.md`, which PLAN sect. 4.1
derived empirically from a corpus precisely because no
independent implementation was available to check it against.
Two implementations written from the same published description
by different people, disagreeing, is the cheapest bug report the
spec will ever get.

**Use it as a differential test, not as a source for the spec
text.** The valuable question is behavioural: given the corpus,
do `gabbro.io.rsf` and `rsf_io.py` agree on every header field,
`data_format` variant, and byte of payload, and where they differ,
which one does a real `.rsf` file vindicate? That is a test, and
it belongs beside the round-trip suite.

**Done 2026-09-24.** `tests/io/crosscheck.py` gained a fourth
direction, `--rsf-io`, local-only for the same reason `--corpus`
is. Three implementations now read the same files: the C
`libgb`, our Python reader, and this one. Across the 20 generated
files and 86 real ones in four local corpora, **3,535 checks, no
disagreement** about shape, origin, spacing, label, unit, or a
byte of payload. Two differences did surface and neither is a
defect in the format's reading:

- **Ours distinguishes an absent `label2=` from `label2=""`**
  (`None` against `''`); the third reader collapses both to `''`
  and cannot express the difference. Ours is the stricter and the
  better reading, and it is what `rsf-v1.md` should keep. The
  comparison is made on content so the third reader is not asked
  for something it cannot say.
- **Our Python reader is lazy**, so `open()` parses the header and
  a missing binary only raises at `.array`. A corpus file pointing
  at a Wendian scratch path exposed it. Not a bug, but it means a
  cross-implementation check must materialise the payload before
  concluding anything, which the harness now does in both
  directions.

What must not happen is spec prose being rewritten to match
`rsf_io.py`'s comments or naming. Ahmed wrote it from a published
description we have not identified, which may be the Madagascar
documentation page (Open 1), and PLAN sect. 7.4 gate 10 exists to
stop m8r documentation phrasing entering `docs/` by exactly that
kind of indirection. The code may inform our tests freely; the
spec stays empirically derived.

### `sem_deck.py` is cleared, and the risk was never in it

645 lines that write SPECFEM `Par_file` decks, held on
2026-09-24 as verdict C provisional because Ahmed could not
recall what he wrote it against and SPECFEM is GPL-3.

**Maintainer's ruling, 2026-09-24: usable.** The scan run
immediately after that ruling supports it on the facts, which is
worth recording, because a verdict that rests only on an
instruction is a weak row for a document written to be read in
discovery.

**`sem_deck.py` embeds no SPECFEM text.** Its eight string
literals over 200 characters are its own module docstring (3,108
chars) and its own report and error strings. The code is Ahmed's
own logic: layer analysis, a resolution report, Voigt averaging,
wavelet resampling, and the geometry of the box. Nothing in it is
a deck.

**It patches, it does not generate.** Line 51 points `FLAT` at
`oracle/fs_flat`, described in its own comment as "the Par_file /
SOURCE templates every oracle patches". Line 522 reads
`oracle/fs_flat/SOURCE`, line 541 reads `oracle/fs_flat/Par_file`,
and `_setp` (line 78) substitutes a value for a named key in that
text. The deck that comes out is upstream's file with numbers
changed.

So the copied expressive text, if there is any, is **entirely in
the two `oracle/` files**, and the question the audit asked of
`sem_deck.py` was aimed at the wrong target. Clearing the writer
and barring the decks, which is where the rows stood an hour ago,
would have left a tool that cannot run: the writer has no template
of its own.

### The `oracle/` decks: replace them, do not vendor or drop them

`oracle/fs_flat/Par_file` is **211 comment lines against 125
parameter lines**, 63 percent expressive text by line count, and
`SOURCE` is the same shape at 57 lines. Parameter names and values
are the functional, interoperable part and raise nothing; the
comment blocks are the part a GPL-3 upstream owns, and `_setp`
copies every one of them into every deck the tool emits. Vendoring
them would put upstream's prose in our repository and in our
users' output directories.

Dropping them is not available either, for the reason above.

**The route is to author our own base decks.** A `Par_file` is
`key = value` lines; `_setp` keys on the names, not on anything
around them, so a base deck we write ourselves, from the
documented parameter list, with our own comments or none, works
unchanged. The exposure then lives in one 416-line data file that
we replace rather than tangled through 645 lines of logic, and it
disappears from the output as well. This is perhaps a day of work
and it is the whole of the licence problem on this stream.

Verdicts for the two files stay **C, do not cross**, now meaning
"replaced", not "abandoned".

### Rows

| file | lines | header | derivation | attested author | verdict | provenance | consent |
|---|---|---|---|---|---|---|---|
| `m8r_specfem2d/m8r/rsf_io.py` | 347 | none | the published RSF format description, attested 2026-09-24 | Ahmed Ahmed, 2026-09-24 | **A, crosses** | `original work.` | Apache-2.0 granted 2026-09-24 |
| `m8r_specfem2d/m8r/sem_deck.py` | 645 | none | none in the file; it patches the `oracle/` decks at runtime | Ahmed Ahmed, 2026-09-24 | **A, crosses** (maintainer's ruling 2026-09-24, and the scan agrees) | `original work.` | Apache-2.0 granted |
| `m8r_specfem2d/m8r/sem_io.py` | 179 | none | none found; local imports only | Ahmed Ahmed, 2026-09-24 | **A, crosses** | `original work.` | Apache-2.0 granted |
| `m8r_specfem2d/m8r/rsf_model.py` | 115 | none | none found; local imports only | Ahmed Ahmed, 2026-09-24 | **A, crosses** | `original work.` | Apache-2.0 granted |
| `m8r_specfem2d/m8r/Mspecfem2d.py` | 218 | none | none found; local imports only | Ahmed Ahmed, 2026-09-24 | **A, crosses** | `original work.` | Apache-2.0 granted |
| `m8r_specfem2d/m8r/Msem2rsf.py` | 61 | none | none found; local imports only | Ahmed Ahmed, 2026-09-24 | **A, crosses** | `original work.` | Apache-2.0 granted |
| `m8r_specfem2d/m8r/mfd_inputs.py` | 46 | none | none found; `math` only | Ahmed Ahmed, 2026-09-24 | **A, crosses** | `original work.` | Apache-2.0 granted |
| `m8r_specfem2d/selftest.py` | 703 | none | none found; local imports only | Ahmed Ahmed, 2026-09-24 | **A, crosses** | `original work.` | Apache-2.0 granted |
| `m8r_specfem2d/example/make_example.py` | 83 | none | none found | Ahmed Ahmed, 2026-09-24 | **A, crosses** | `original work.` | Apache-2.0 granted |
| `m8r_specfem2d/oracle/fs_flat/Par_file` | 416 (211 comment, 125 parameter) | none | a SPECFEM deck; upstream example is the candidate parent | unattested | **C, replace** | n/a; gabbro authors its own base deck | grant does not reach it |
| `m8r_specfem2d/oracle/fs_flat/SOURCE` | 57 | none | as above | unattested | **C, replace** | as above | as above |
| `m8r_specfem2d/SConstruct`, `example/SConstruct` | 140 | none | `from rsf.proj import *`, the m8r SCons layer | n/a | **does not cross** | n/a | n/a |
| `m8r_specfem2d/README.md`, `MANIFEST.md5` | n/a | none | n/a | n/a | reference only | n/a | n/a |
| `ahmedahmed/test.txt` | 0 | n/a | n/a | n/a | empty, like `tugrul/` | n/a | n/a |

`sem_deck.py` crossing is conditional on the base decks being
replaced first: it does not run without them, and with upstream's
it copies upstream's prose into every output. Every verdict A
above is a statement that the file may cross, not that it should. The bridge gabbro actually wants is narrower than
this package (see the ruling above), and phase 12 has not opened.

### Open

1. ~~Name the template.~~ **ANSWERED 2026-09-24: the published
   RSF format description**, and the file names it precisely a
   few lines further down. `rsf_io.py`'s own docstring cites
   "DM13, m8r/README.md": Madagascar's README, plus a second
   short-form citation to pin. **Verdict A is unchanged and the
   reasoning is PLAN sect. 1.2 and Appendix A**: a format is not
   copyrightable, program documentation describing one is not
   source, and implementing RSF from a description of RSF is the
   thing this project holds to be lawful or it has no premise.
   What the citation does change is the strength of the sect. 7.4
   gate 10 discipline recorded above. The third reader's
   understanding of the format traces to m8r's README, so its
   influence stops at our tests and never reaches
   `docs/specs/rsf-v1.md`, which stays empirically derived from
   the corpus. That is now a recorded constraint rather than a
   precaution.
2. ~~`sem_deck.py` stays held.~~ **RULED USABLE 2026-09-24 by the
   maintainer**, and the scan run after the ruling found no
   SPECFEM text in the file. Verdict A. What replaces it as an
   open item: **author `Par_file` and `SOURCE` base decks of our
   own**, from the documented parameter list, before the writer is
   used for anything. Until that exists, the writer has no
   template and the tool does not run.
3. ~~The authorship offer.~~ **OFFERED AND ACCEPTED 2026-09-25.**
   Added 2026-09-24 to
   `docs/design/authorship-offers.md`, on the 2026-09-14 trigger:
   we have held and now read his unpublished code. His
   relicensing consent, unlike everyone else's, is already given;
   the offer is still owed. His publication list is unpinned and
   is the one thing that row still needs.
4. **Phase 12's shape is not decided here.** This section records
   what exists and on what terms. The modelling-engine question,
   including whether gabbro calls SPECFEM at all, needs its own
   ADR, and the maintainer paused that work on 2026-09-24.
5. **The 3-D case is in progress** with Jeff and Ahmed and is not
   in the tree at this pin. It gets its own rows when it lands,
   under the re-pin rule at the top of this document.

## The Kilauea_ambient programs, 2026-11-15

Added 2026-11-15 12:24 MST. The maintainer asked on 2026-11-15 for
the pickers and locators of the 2023 Kilauea chain to be in gabbro.
They live in a tree outside CWP_CTEAM,
`github.com/aaronjgirard/Kilauea_ambient`, read at `f868090`
(2026-10-06). The headers were read first, by grep for author and
licence lines only, and nothing was opened past a header until its
row below had a verdict.

| file | header | read | verdict | crossing as | owner |
|---|---|---|---|---|---|
| `SRCTEST/src_asym.py`, `src_locate.py`, `backproject.py` | python, no licence text, no Madagascar API; the README and `RESULTS.md` name the maintainer | in full, 2026-11-15 | **A, port** (rule 4) | `pairasym`, `srclocate`, `backproject` (docs/specs/source-location-v1.md) | maintainer's own |
| `NEW_CODES/Mftan_disp.c`, `Meikonal_ant.c`, `ftan_core.h`, `METHODS.md` | "AUTHOR: Aaron J. Girard (Colorado School of Mines), September 2026"; `METHODS.md` is written as the implementation-independent description for gabbro | headers; `METHODS.md`; `Mftan_disp.c`, `Meikonal_ant.c` and `ftan_core.h` in full, 2026-11-15 | **A, port** (rule 4) | `ftan` and `eikonal` (docs/specs/ftan-eikonal-v1.md) | maintainer's own |
| `DELIVERABLES/src/Mheatmap_dispersion.c` | no author and no licence line | header only, until the statement below; then in full, 2026-11-15 | **A, port** (rule 4, on the statement) | `pickheatmap` (docs/specs/crossing-heatmap-v1.md) | maintainer's own, by his statement |
| `DELIVERABLES/src/Mbessel_disp.c` | "Author: generated for Madagascar project"; "kernel= / fold= generalisation: Aaron J. Girard, September 2026"; "License: GNU GPL v2 (Madagascar standard)" | header only until the statement below; then its kernel section and fold rule; then in full, 2026-11-15 | **A, port** (rule 4, on the statement), the GPL line flagged | its kernel names and its 1.5-wavelength advice in `pickdisp kernel=` (ADR 0072), no code carried; then `zerocross` (docs/specs/crossing-heatmap-v1.md sect. 9), a port, on the relicensing statement below | maintainer's own, by his statement |
| `REV1/c4_disp/c4_ridge.py` | python, no licence text, no Madagascar API; the code of the review of 2026-09-28 in the maintainer's repository, written to his brief (`REV1/BRIEF.md`) | in full, 2026-11-15 | **A, port** (rule 4) | `pickpanel method=ridge` (docs/specs/panel-ridge-v1.md) | maintainer's own |
| `REV3/r3_e2e/code/memsim.py`, `d1_xcorr.py`, `d1_models.py`, `d1_common.py`, `d1_metrics.py`, `d1_analytic_sim.py`, `d1_ideal_cube.py` (at `054f2ff`) | python with numpy and scipy, no licence text, no Madagascar API; written in the maintainer's analysis sessions of 2026-10-10 to 2026-10-12, logged in `REV3/r3_e2e/LOG.md` | in full, 2026-11-16 | **A, port** (rule 4) | `membrane`, `noisesrc`, `noisecorr`, `velbody`, `elevslice`, `recovery` (docs/specs/noise-synthetics-v1.md) | maintainer's own |

The maintainer's statement, 2026-11-15 11:53 MST: "Mbessel_disp.c and
Mheatmap_dispersion.c are mine." Rule 4 then clears both for reading.
`Mbessel_disp.c` still carries a GPL v2 line its own header adds as
"Madagascar standard"; as the author he may license his own program
again under Apache-2.0 (ADR 0067), and the pull request that ports
it asked him to say so in so many words before it merged. The audit
rows of `agirard/Mbessel_disp.c` and `agirard/Mbesselpick.c` above
(B, reimplement, deferred) describe the CWP_CTEAM copies and stand
as written; the Kilauea copy is the one the statement names.

The maintainer's relicensing statement, 2026-11-17, in the session
that landed the Kilauea pull requests: asked "Do you relicense
it under Apache-2.0?" of `DELIVERABLES/src/Mbessel_disp.c`, he
answered "Yes, relicense." From that statement the program is his
and licensed under Apache-2.0, its GPL v2 line notwithstanding, and
`zerocross` (#39) merged on it.

Added 2026-11-16 20:31 MST. The `REV3/r3_e2e/code/` row: the maintainer's
instruction of 2026-11-16 named the D1 scripts as his own code,
allowed in gabbro with a provenance header, so they were read in
full on that instruction rather than header first; a grep then found
no licence, author or copyright line in their first twelve lines and
no Madagascar API call. They read and write RSF headers as text,
which is the format (docs/specs/rsf-v1.md), not Madagascar code.

## The r3_reloc programs, 2026-11-16

Added 2026-11-16 20:47 MST. The maintainer asked on 2026-11-16 for the body-wave
location code of his Kilauea papers to be in gabbro. It lives outside
CWP_CTEAM, in `github.com/aaronjgirard/Kilauea_ambient` (`REV3/r3_reloc/code/`,
the working copy of 2026-11-16) and in his MTUQ project folder, which
is not under git. Every file below is python of his own: no licence
text, no Madagascar API, no other author named. A row of the
Kilauea_ambient section of the source-location pull request (#33)
would carry the same verdict; this section stands apart so the two
pull requests do not touch the same lines.

| file | header | read | verdict | crossing as | owner |
|---|---|---|---|---|---|
| `REV3/r3_reloc/code/tt_lib.py`, `make_tt.py`, `r3_reloc_par.json`, `test_eikonal.py`, `test_eikonal_pk.py` | python docstrings naming the REV3 stream, no author line, no licence text | in full, 2026-11-16 | **A, port** (rule 4) | `ttfield` (docs/specs/earthquake-location-v1.md) | maintainer's own |
| `REV3/r3_reloc/code/loc_lib.py`, `test_reloc.py` | the same | in full, 2026-11-16 | **A, port** (rule 4) | `hypoloc`, `ddreloc` | maintainer's own |
| MTUQ `code/reloc_multistart.py`, `reloc_multistart_par.json`, `reloc_ponly_par.json`, `make_tt_d.py`, `make_tt_d_par.json` | the same | in full, 2026-11-16 | **A, port** (rule 4) | `hypoloc zstarts=`; the Kilauea flow | maintainer's own |

`tt_lib.tt_field_pk` calls pykonal, which is GPL-3; nothing of it
crosses, and the tools do not call it. scikit-fmm, which the programs
call, is BSD-3; the tools do not call it either, and its source was
not read: how its marcher behaves was learned by running it.

## `sem3d_bridge`, read 2026-12-01 and 2026-12-02

Added 2026-12-02 10:16 MST. Ahmed M. Ahmed's SPECFEM3D survey helper,
the 3-D counterpart of his `m8r_specfem2d/` above. It is not in
CWP_CTEAM: he sent it to the maintainer as tarballs,
`sem3d_bridge_2026-11-29.tgz` (read on 2026-12-01 for the port's
plan) and `sem3d_bridge_2026-12-02.tgz` (sha256
`79ebd2238aa667ce989b5f729b646c971143a830109c0eddd19ebed0aff0d6c8`,
the version ported), which adds land topography, a C-PML, and a
`LICENSE` (the Apache-2.0 text) and `NOTICE` ("sem3d_bridge
(sfspecfem3d), Copyright 2026 Ahmed Ahmed") at its top. Its python
files carry no header of their own; the `NOTICE` says the licence
"applies to every file of the package except the two below", the
two SPECFEM3D templates. The maintainer ruled on 2026-12-02 at 09:40
MST (issue #194) that its RSF route joins the SPECFEM3D bridge as its
survey mode (ADR 0075, `docs/specs/specfem3d-bridge-v1.md` sect. 11).

| file | header | read | verdict | crossing as | owner |
|---|---|---|---|---|---|
| `bridge/sfspecfem3d.py`, `sem3_deck.py`, `sem3_io.py`, `selftest.py`, `example/make_model.py`, `example/run.sh`, `example/from_arrays.py` | none; the package's `LICENSE` and `NOTICE` (Apache-2.0) cover them | in full, 2026-12-01 and 2026-12-02 | **A, port** | `python/gabbro/bridge/specfem3d_survey.py`, `tests/bridge/test_specfem3d_survey.py`, `tests/bridge/data/make_sf3d_survey.py` | Ahmed M. Ahmed, by his statement |
| `bridge/rsf_io.py` | none; by `bridge/README.md` "verbatim from caewave2d v3 m8r/rsf_io.py", its author's earlier RSF reader | not opened | **does not cross** (`gabbro.io.rsf` replaces it) | n/a | the author's |
| `bridge/sem3_bridge.py` | none; the command of another wave code's input files | not opened | **does not cross** | n/a | the author's |
| `bridge/templates/Par_file`, `Mesh_Par_file`, `LICENSE-GPL-3.0.txt` | SPECFEM3D's own files, GPL-3.0-or-later, by the package's `NOTICE` | the two templates by their key lines only | **C, do not cross**: the caller's templates are patched instead | n/a | SPECFEM3D's authors |
| `build_specfem3d.sh` | none; a cluster build script | in full | **does not cross** | n/a | the author's |
| `LICENSE`, `NOTICE` | the Apache-2.0 text; the attribution | in full | **carried** byte for byte in `third_party/sem3d_bridge/` | n/a | the author's |
| `README.md`, `bridge/README.md`, `MANIFEST.md5` | none | in full | reference only | n/a | the author's |

His statement on Slack, 2026-12-02 08:32 MST, is quoted in
`third_party/sem3d_bridge/MANIFEST.toml`: the licence, that the two
templates are not his and are not to be carried, and "No other
SPECFEM3D text or code is in the package." Its `bridge/README.md`
says the facts it states of SPECFEM3D's behaviour were read from
SPECFEM3D's source at the commit its templates come from; facts are
not expression, the port carries none of SPECFEM3D's text, and its
statement covers the code. The package's own RSF reader stays
unopened: gabbro has its own reader, and the port has no use for it.

## The re-pin at `3678185`, scanned 2026-12-20

Added 2026-12-20 10:36 MST. Step 0 of phase 11 (ADR 0070), by a reader
session under ADR 0069, which writes no code. Headers and filenames
only: no file body was read, and no specification is written here.

**How.** The checkout of `~/CWP_CTEAM` was at `b355e42`, not at the
pin, so nothing was checked out. The list is
`git diff --name-status 6811150 3678185`. Each header was read with
`git show 3678185:<path>`: the leading comment block, and the
licence, author, derivation and RSF-include lines of the first 150
lines. `PROVENANCE.md` has the files and the lines the grep printed
from past a header.

### What ADR 0070 names, against what the tree shows

| ADR 0070 names | between the pins |
|---|---|
| `hsethi/`, 162 files | 162 **deletions** and no source touched: 141 `.rsf`, 6 `.rsf@`, 5 `.DS_Store`, 5 `.bin`, 3 `.vpl`, 2 `.mod`, generated data under `mfd/C` (159), `mfd/mamec` (2) and `mfd/python` (1). 259 files remain |
| `yikang/` | 7 deletions, the compiled `.mod` files of `fastRSF/`. 100 files remain |
| `yidan/` | 2 deletions (an editor swap file, `c/libyidan_deburst.a`) and a changed `SConstruct`. 32 files remain |
| the `jshragge/` modesep and vsgstack additions | nothing under `jshragge/` moved (130 files at both pins). They are jshragge's commits to `ifdgfield/`: modesep is three symbolic links to a path outside the repository, vsgstack is a change to two files that already have rows |
| the restored `cwp_gpu/kernelwfld3dgpu.cu` | added, 175 lines, no header of any kind |

None of `hsethi/`, `yikang/` and `yidan/` had rows (`yidan/` only its
two xcorr copies), so each was scanned whole at the new pin. Every
other path that moved was scanned too, since some belong to earlier
rows.

By directory, added / changed / deleted: `hsethi` 0/0/162;
`ifdgfield` 10/7/1 and one rename; `agirard` 5/5/2; `yikang` 0/0/7;
`utils` 2/4/0; `deploy` 5/1/0; `claude` 2/3/0; `cwp_gpu` 1/1/3;
`cullenyoung` 0/0/4; `docs` 2/2/0; the root 1/3/1; `coren` 1/2/0;
`yidan` 0/1/2; `.github` 2/0/0; `adesh` 0/0/1.

### `hsethi/`, 259 files

Two-dimensional mimetic finite differences on a Cartesian grid, by
the file and example names: acoustic (`awe`) and elastic (`ewe`)
programs, TTI variants, a coupled acoustic and elastic domain
(`cpld`), two generations of a perfectly matched layer, one program
named for a fully staggered grid, and a GPU twin of the acoustic
program. **No 3-D program and, by its names, no topography.**

| file | lines | header | derivation | attested author | verdict | provenance | consent |
|---|---|---|---|---|---|---|---|
| `hsethi/mfd/C/src/M*.c`, 15 programs (`Mawe_mfd2d_cart*` 4, `Mewe_mfd2d_cart*` 11), and `hsethi/mfd/C/Fig/Mcpld_a_e_mfd2d_fsg_cart.c` | 8314 and 313 | none: no copyright, licence or author line; each begins `#include <rsf.h>` | none declared | none; Harpreet Sethi's by the directory name alone | **flagged and held** (rule 2), bodies unread | none until a route is ruled | none on record; Sethi is not on the offer list |
| `hsethi/mfd/C/src/mfd2d_utils.c`, `pml.c`, `pml_new.c` and their `.h` | 5802 | none; `pml.c` names Komatitsch and Martin (2007) as its reference | none declared | none | **flagged and held** with the programs they serve | as above | as above |
| `hsethi/mfd/C/src/fdutil.c`, `omputil.c` and their `.h` | 1649 | none; the `.h` are marked generated | none declared; files of the same names stand headerless in `adesh/ETRI`, `claude`, `coren`, `cwp_gpu`, `jshragge` and `kalmuteri`, beside the declared derivatives | none | **flagged and held** on the filename family, as `cameron/` was | n/a | n/a |
| `hsethi/mfd/CUDA/src/Mawe_mfd2d_cart_gpu.cu`, `mfd2d_kernels.cu`, `error_check.cu` | 2555 | the program: "Authors: Harpreet Sethi", CSM 2020, GPL block; the other two none | none declared | the header names Harpreet Sethi; unattested | **flagged and held** with the C family whose twin it is; neither rule flags it on its own header | as above | as above |
| the 15 `SConstruct` files of `mfd/C/examples/` and `mfd/CUDA/examples/` | n/a | m8r build files | n/a | n/a | do not cross | n/a | n/a |
| `hsethi/mfd/mamec/`, 39 files | 7763 | its own `LICENSE`, the Mozilla Public License 2.0; its README is titled "Symmetry-preserving finite-difference discretizations of arbitrary order on structured curvilinear staggered grids" | a third-party package | not Sethi's | **vendored third party, named and left alone**; MPL-2.0 is not among the licences of `CLEANROOM.md` sect. 2 | n/a | n/a |
| `hsethi/mfd/lsode/opkda1.f`, `opkda2.f` | 11576 | ODEPACK's auxiliary routines by their names and prologue markers; no licence text | a third-party library | n/a | **vendored third party, named and left alone** | n/a | n/a |
| `hsethi/nvshmem_0.3.0/`, 174 files | n/a | NVIDIA Corporation, 2016 to 2019, under its own licence agreement | third party | n/a | **vendored third party, named and left alone**, as before | n/a | n/a |

### `yikang/`, 100 files

Not wave modelling. By its headers it is Colin A. Zelt's First
Arrival Seismic Tomography programs (3-D first-arrival traveltime
modelling, ray tracing and inversion), with a rewrite of three of
them onto the RSF library.

| file | lines | header | derivation | attested author | verdict | provenance | consent |
|---|---|---|---|---|---|---|---|
| `yikang/fastRSF/Mfdmodel.f90`, `Mray.f90`, `Minverse.f90` | 1888 | "Rewrite by Yikang Zheng, iggcas, at UWA 2016/02/15 using Madagascar, source code from Colin A. Zelt" (the first two); the third calls itself a rewrite of Zelt's programs and carries a GPL block with no copyright line | **declared**: a rewrite of a third-party package onto the RSF library | the headers name Yikang Zheng and Colin A. Zelt; unattested | **flagged and held**: the parent's licence is stated in no header | n/a | none on record; neither is on the offer list |
| the nine modules of `yikang/fastRSF/` (`fdmodelutils`, `fdutils`, `fdpar`, `inverseutils`, `invutils`, `invpara`, `raypar`, `rayutils`, `stenanddiff`, all `.f90`) | 7906 | the same rewrite line in two; none in the rest | as above | as above | **flagged and held** | n/a | as above |
| `yikang/fastRSF/*.f` (22) and `yikang/misc/*.f` (56) | 2401 and 8323 | "Written by Colin A. Zelt" in 60 of the 78, with version stamps of 1993 to 1998; no licence text in any | the third-party package itself | Colin A. Zelt, by the headers | **third party, named and left alone** | n/a | n/a |
| three readme files, four `SConstruct` files, `compile.sh`, `misc/README`, `misc/ray.par` | n/a | none | n/a | n/a | do not cross | n/a | n/a |

**Nothing here is wanted by phase 11.** Traveltime tomography is
ledger item 12, which stopped being an audit item on 2026-09-14.

### `yidan/`, 32 files

Not wave modelling: a deburst family and two xcorr copies.

| file | lines | header | derivation | attested author | verdict | provenance | consent |
|---|---|---|---|---|---|---|---|
| `yidan/deburst.c`, `icai1.c`, `Mdeburst_test.c`, and the generated `deburst.h`, `icai1.h` | 209 | "Copyright (C) 2004 University of Texas at Austin", GPL block | Madagascar's own files by their notice; byte for byte the files of the same names in `agirard/` | n/a | ~~treated as Madagascar source: unread by every role~~ **RULED 2026-12-20: the notice is a leftover; based on the maintainer's own files, may be brought in** | n/a | n/a |
| `yidan/Mdeburstnew.c` (byte for byte `deburstnew.c`), `Mdeburstnew1.c`, `Mdeburstnew2.c`, `Mdeburstnew4.c`, `deburstnew.h` | 1480 | no licence text in the first four; `Mdeburstnew4.c` has CSM 2025 and a GPL block under a one-line description of another program | **declared**: "original split files from ahay.org / Madagascar"; "kept as in original Madagascar deburst" | none named | **flagged and held** (rule 1) | n/a | n/a |
| `yidan/c/` (eight files) and the top-level `cgstep_new.c` (the same file), `cgstep_new.h`, `deburst_new.c`, `deburst_new.h` | 1067 | no licence text; "Thread-safe (OpenMP) variant of Claerbout CG step"; "Replaces RSF's icai1.c" | **declared**: rewrites of RSF library files | none named | **flagged and held** (rule 1) | n/a | n/a |
| `yidan/Mdeburstnew3.c`, `Mtdeb.c`, `Mfdeb.c`, `Mtfdeb.c` | 1125 | none | none declared in a header | none named | **flagged and held** (rule 2) | n/a | n/a |
| `yidan/MrotateXYZ2NEV.c` | 185 | CSM 2023, GPL block, under a one-line description of another program | none declared | none named | neither rule flags it; no verdict sought, nothing of it is wanted | n/a | n/a |
| `yidan/Mxcorr2_gpu.cu`, `kernelxcorr2.cu` | 850 | CSM 2020 and 2019, GPL block; Shragge and Girard | none declared | as the xcorr line's rows | the row of the xcorr line stands: byte for byte `cwp_gpu`'s, ignore | n/a | n/a |
| `yidan/SConstruct`, `yidan/c/SConstruct` | n/a | m8r build files | n/a | n/a | do not cross | n/a | n/a |

**Nothing here is wanted by phase 11.** The deburst capability was
closed on 2026-09-14 by the thesis route (ledger item 9).

### The additions to `ifdgfield/`

| file | lines | header | derivation | attested author | verdict | provenance | consent |
|---|---|---|---|---|---|---|---|
| `ifdgfield/Mmodesep3d.c`, `modesep_core.c`, `modesep_proc.c` | 0 | none: each is a symbolic link to `/u/eu/ar/jshragge/research/modesep3d/src/`, outside the repository | n/a | committed by jshragge, 2026-10-12 | **nothing to scan: the code is not in the tree** | n/a | n/a |
| `ifdgfield/Mswdisp.c` | 0 | a symbolic link to itself | n/a | committed by jshragge, 2026-10-03 | **nothing to scan** | n/a | n/a |
| `ifdgfield/Mfjdisp.cu`, `fjdisp_core.c` | 2060 | CSM 2026; a GPL block on the core, the copyright line alone on the program | none declared; the commit messages give `jshragge/fjdisp`, a repository of its own, as where it comes from | none named; committed by jshragge and by the maintainer | no verdict sought here: a dispersion program (ledger item 10), not phase 11 | n/a | n/a |
| `ifdgfield/lapcorr.c` | 290 | CSM 2026, GPL block | none declared | none named | reimplement, with the directory (I-FDG, deferred) | as the directory's rows | as the directory's |
| `ifdgfield/ridges_to_modes.py`, `tests/polydip_modes_gate.py` | 461 | none | none declared | none named; committed by Jeffrey Shragge | with the polydip rows (Pels and others 2027, issue #104) | as those rows | as those rows |
| `ifdgfield/SConstruct.py`; `SConstruct`, renamed `SConstruct_OLD2` | n/a | m8r build files | n/a | n/a | do not cross | n/a | n/a |

### `cwp_gpu/`, `coren/`, `claude/`

| file | lines | header | derivation | attested author | verdict | provenance | consent |
|---|---|---|---|---|---|---|---|
| `cwp_gpu/kernelwfld3dgpu.cu` | 175 | none: no comment block, no copyright, licence or author line, no RSF include | none declared | none; restored by the maintainer's commit `3df631d` of 2026-10-20 | **flagged and held**: a kernel of the directory that holds 30 of the declared derivatives, and no header is no clean bill | n/a | n/a |
| `coren/Mefdtrips3dgpu_fixed.cu` | 1638 | "Authors: Can Oren, Robin M. Weiss, and Jeffrey Shragge", CSM 2019, GPL block | **declared**: "a GPU-enabled version of the efdtri3d module from the Madagascar software package" | the header's three; added by the maintainer's commit `157fa7f` | **C**, flagged and held: one more declared derivative, ETRI | n/a | n/a |
| `claude/xcorr_frame.h`, `test_xcorr_frame.c` | 183 | none; the receiver-coordinate frames of the multi-component xcorr drivers, "no RSF, no CUDA" | none declared | none named; committed by Jeffrey Shragge (`0c860f8`) | no verdict sought here: the xcorr line, not phase 11 | n/a | n/a |

### `utils/` and `agirard/`

| file | lines | header | derivation | attested author | verdict | provenance | consent |
|---|---|---|---|---|---|---|---|
| `utils/Mattr_omp.c` | 332 | "Copyright (C) 2004 University of Texas at Austin", "Copyright (C) 2009 Colorado School of Mines", GPL block | by its notice and its own description, a changed copy of a Madagascar program | added by the maintainer's commit `cc069a1` | ~~flagged; treated as Madagascar source, unread by every role~~ **RULED 2026-12-20: the notice is a leftover; needs Jeffrey Shragge's consent** | n/a | n/a |
| `utils/Mtransp_tiled.c` (changed; it had no row) | 408 | "Based on sftransp, Copyright (C) 2004 University of Texas at Austin", GPL block | **declared** | none named | ~~flagged and held (rule 1), unread by every role~~ **RULED 2026-12-20: the notice is a leftover; needs Jeffrey Shragge's consent** | n/a | n/a |
| `utils/Mfkfftw.c` | 409 | "Copyright (C) 2025", no holder, GPL v2 or later | none declared; it calls itself a one-process replacement for a two-program pipeline, which states a function | added by the maintainer's commit `f4c275c` | neither rule flags it; nothing of it is wanted | n/a | n/a |
| `utils/Mfkpolydipfilter.c` (changed; it had no row) | 1178 | "Copyright (C) 2025", no holder, GPL v2 or later; "Variant of Mfkdipfilter.c" | a variant of another program of the tree | none named | with the polydip rows (issue #104) | as those rows | as those rows |
| `agirard/Msegysplitcomp.c` | 285 | CSM 2026, GPL block | none declared | the maintainer's, by directory and commit (`4506ed0`); rule 4 applies on his word | header only; no verdict sought | n/a | n/a |
| `agirard/Msraytomofd_freg_topo.c` and its `_DEM_HOWTO.md` | 1509 | a long description; no copyright or licence line in the first 150 lines | none declared in the header | the maintainer's, by directory and commit (`c28b21a`) | header only; tomography is not an audit item (ledger item 12) | n/a | n/a |
| `agirard/sraytomofd_multicomp_PLAN.md`, `xcorr_multigpu_notes.md` | 338 | notes | n/a | the maintainer's | reference only | n/a | n/a |

Infrastructure, none of which crosses: `.github/CODEOWNERS` and the
pull request template, `CONTRIBUTING.md`, `README.md`, `.gitignore`,
`install_into_m8r.sh`, six files of `deploy/`, four of `docs/`, and
the `SConstruct` of `agirard`, `coren`, `cwp_gpu`, `utils` and
`yidan`.

### Earlier rows whose files moved

No header line that the scan keys on changed in any of them, and no
verdict changes. Line counts, old to new:

| file | lines | the row |
|---|---|---|
| `ifdgfield/Mifdg.c` | 485 to 729 | flagged, reimplement |
| `ifdgfield/Mpolydipfilter3d_uniform.c` | 603 to 680 | reimplement (Pels and others 2027) |
| `ifdgfield/Mpolydipfilter3d_nonuniform.c` | 807 to 968 | as above |
| `ifdgfield/polydip_core.c`, `.h` | 720 to 1158 | as above |
| `ifdgfield/Mvsgstack.c`, `vsgstack_core.c` | 911 to 1241 | reimplement (Davis and others 2026) |
| `agirard/Mbessel_disp.c` | 975 to 1109 | the `CWP_CTEAM` copy, B, deferred |
| `agirard/Mheatmap_dispersion.c` | 717 to 764 | named in the Kilauea section, whose copy is the one ported |
| `agirard/Mxcorr_allcomp_rms_gpu.cu`, `kernelxcorr_allcomp_rms.cu` | 2454 to 2483 | the xcorr line |
| `claude/Mxcorr_allcomp_gpu.cu`, `kernelxcorr_allcomp.cu` | 2116 to 2202 | the xcorr line |
| `utils/Mxcorr_spatial_interp.c` | 956 to 980 | the xcorr line's post-processing |
| `claude/Mefdtrips3dgpu.cu` | 1888 to 1908 | C, among the declared derivatives |
| `coren/Mewefd2dgpu_strain.cu` | 898 to 958 | C, among the declared derivatives |

Tracked artifacts that rows name and that are gone at the new pin:
`cullenyoung/sf{S2P,R2P,S2P3D,R2P3D}`, `ifdgfield/liblapcot_core.a`.
Also gone, and named by no row: `adesh/lib/libzlog.a`,
`cwp_gpu/sfAWEOP2D`, `cwp_gpu/sfAWEOP3D`, two `.rsf` files of
`agirard/`, and two editor swap files.

### Findings

1. **One file joins the declared derivatives**,
   `coren/Mefdtrips3dgpu_fixed.cu`. A grep for the phrase "module
   from the Madagascar" lists 44 files at the old pin and 45 at the
   new one. The first-pass scan's 62 came from a wider pattern that
   this scan did not have and did not rerun, so the 62 is not
   restated.
2. **Some files carry Madagascar's own notice.** Files with the
   University of Texas at Austin notice at the new pin, names only:
   `agirard` 9, `yidan` 3, `utils` 2, `cwp_gpu` 2, `jshragge` 2,
   `kalmuteri` 1. A notice proves nothing by itself (the ruling of
   2026-09-14), but ADR 0069 lets a reader open a declared
   derivative and lets no one open Madagascar's source, so until
   the maintainer says what each is, a reader leaves them shut
   too. **RULED 2026-12-20: the notices are leftovers**; the last
   section of this document has his word on each directory.
3. **`hsethi/mfd` is the only modelling family the scan adds to the
   inventory**, and it is 2-D. Its C programs carry no header at all,
   which is the `cullenyoung/` shape, so rule 2 holds all sixteen.
4. **The modesep code is not in the tree.** What was committed is
   three links to its author's directory on the cluster.
5. Nothing that moved is a 3-D modelling program with a header to
   read: `kernelwfld3dgpu.cu` has none, and the one 3-D program
   added is the ETRI derivative.

### Waiting on the maintainer

1. **`hsethi/mfd`.** Whether it is wanted for item 5 of ADR 0070, and
   if so: Sethi's attestation for the headerless programs, his
   consent or the reader route of ADR 0069, an offer under the rule
   of 2026-09-14 (his unpublished code is in the tree we hold), and
   the paper to cite. The headers name no paper of his.
2. **`mamec/`**: the MPL-2.0 package inside `hsethi/mfd` stays
   vendored and unread unless he says otherwise.
3. ~~**modesep**: whether its source is to be committed, which would
   give it rows at the next pin.~~ **ANSWERED 2026-12-20: no**; see
   the next section.
4. ~~**The next pin.** See below.~~ **DONE 2026-12-20**; see the next
   section.

### Past the pin, not scanned

*Scanned later the same day (2026-12-20 11:07 MST): the next section has the
rows. What follows is as it was written.*

At `b355e42` (2026-12-03) the tree is 13 commits past `3678185`. By
name alone: a new directory `e3dtopo/` of 14 files (Jeffrey Shragge,
commit `46c48ff`), whose file names carry `tensor2d`, `tensor3d`,
`sbp84`, `fsg` and `sbpsat`; seven files added to `yidan/`; nine
paths of `m8r_specfem2d/` added or changed; and single changes in
`claude`, `cwp_gpu`, `kalmuteri`, `utils`, `docs` and the root. The
rule at the head of this document asks for a re-pin; ADR 0070 names
`3678185`, so this one stops there.

## The re-pin at `b355e42`, scanned 2026-12-20

Added 2026-12-20 11:07 MST. The maintainer's word of 2026-12-20: re-pin again
at the tree's head. `b355e42` (2026-12-03) was the head of `main` at
the remote that day. Same reader session, same method as the section
above: headers and filenames only, each read with
`git show b355e42:<path>`; no file body was read.

Between `3678185` and `b355e42`: 13 commits and 41 paths, 23 added,
18 changed, none deleted. The tree goes from 1140 files to 1163. By
directory, added / changed: `e3dtopo` 14/0; `m8r_specfem2d` 2/7;
`yidan` 7/1; `docs` 0/3; the root 0/3; `claude`, `cwp_gpu`,
`kalmuteri` and `utils` 0/1 each.

### `e3dtopo/`, 14 files, new

By its file names and the first lines of its headers: anisotropic
elastic propagators in 2-D and 3-D on a fully staggered grid, with
summation-by-parts operators, a free surface and optional topography,
on the GPU, and a driver that runs a whole shot survey across the
cards of a node. **The first 3-D modelling family the audit has
rows for whose headers say what it is.** Those headers hold the
method in detail. None of it is repeated here: it belongs in a
specification, reviewed before a writer sees it (ADR 0069).

| file | lines | header | derivation | attested author | verdict | provenance | consent |
|---|---|---|---|---|---|---|---|
| `e3dtopo/Mtensor3d_sbp84_fsg_sbpsat.cu` | 621 | a long description; no copyright line and no licence text | none declared | none named in the file; committed by Jeffrey Shragge (`46c48ff`, 2026-12-03) | **flagged and held** (rule 2: a program over `rsf.h` with no licence text), body unread | none until a route is ruled | none on record for this directory |
| `e3dtopo/Mtensor2d_sbp84_fsg_sbpsat_fast.cu`, `Mtensor2d_sbp84_survey_gpu.cu`, `Mtensor2d_sbp84_survey_gpu_fast.cu` | 1588 | as above | none declared | as above | **flagged and held** (rule 2), bodies unread | as above | as above |
| `e3dtopo/tensor3d_sbp84_fsg_sbpsat_kernels.cu`, `tensor3d_sbp84_fsg_sbpsat.cuh`, `tensor2d_sbp84_fsg_sbpsat_fast_kernels.cu`, `tensor2d_sbp84_fsg_sbpsat_fast.cuh` | 8123 | no licence text; "Author: J. Shragge + Claude" in three of the four | none declared; the 2-D kernels call themselves a fork of another file of their home repository | the headers name J. Shragge; unattested | **flagged and held** with the programs | as above | as above |
| `e3dtopo/material3d.h`, `sbp84_coeffs.h`, `sbp84_recgeom.h`, `e3d_build_sha.h` | 486 | no licence text; two are marked generated | none declared; the coefficient tables name a published operator pair (Mattsson and O'Reilly, 2018) as their source | none named | **flagged and held** with the programs | as above | as above |
| `e3dtopo/README.md`, `e3dtopo/SConstruct` | n/a | the README: an exported release of a repository of its own, E3DTOPO, at its commit `0cd6188` (v3d-1.0); the build file is the tree's template | n/a | n/a | reference only; do not cross | n/a | n/a |

### The additions to `yidan/`, 7 files

Dispersion and gather programs for ocean-bottom-node and
virtual-source data, 2393 lines, committed by yidanding28
(`b355e42`). Not wave modelling. `yidan/` now holds 39 files.

| file | lines | header | derivation | attested author | verdict | provenance | consent |
|---|---|---|---|---|---|---|---|
| `yidan/Mdispersion_bp_azim.c`, `Mdispersion_bp_irr.c` | 750 | a GPL block with no copyright line | **declared**: "adapted from Matlab code" of a 2018 paper | none named | **flagged and held**: a third party's code is the parent, under a licence no header states | n/a | n/a |
| `yidan/Mvsgdispcube.c`, `Mvsgdispselect.c`, `Mvsgrtheta.c` | 859 | none | the first names `Mdispersion_bp_irr.c` as where its kernel comes from | none named | **flagged and held** (rule 2) | n/a | n/a |
| `yidan/Mvsgsubset.c` | 436 | a GPL block with no copyright line | none declared; it says it is matched to the programs it replaces, which states a behaviour | none named | neither rule flags it; held with the family it belongs to | n/a | n/a |
| `yidan/Mobnfixmuten2.c` | 348 | "Copyright (c) Colorado School of Mines, 2026", no licence text | none declared | none named | neither rule flags it; no verdict sought | n/a | n/a |

**Nothing here is wanted by phase 11.** Dispersion is ledger item 10.

### `m8r_specfem2d/` and the rest

- `m8r_specfem2d/LICENSE` (the Apache-2.0 text) and `NOTICE`
  ("m8r_specfem2d, Copyright 2026 Ahmed Ahmed") are new. The rows of
  the `m8r_specfem2d/` section read "none" in the header column; the
  package now states its licence itself. Their verdicts stand.
- Four of its files with rows changed, old lines to new:
  `m8r/Mspecfem2d.py` 218 to 221, `m8r/rsf_model.py` 115 to 128,
  `m8r/sem_deck.py` 645 to 783, `selftest.py` 703 to 891. Also
  changed: its `README.md`, `MANIFEST.md5` and `SConstruct`.
- None of the rest crosses: `.gitignore`, `CONTRIBUTING.md`,
  `SConstruct.template`, three files of `docs/`,
  `utils/Mfkpolydipfilter.md`, and the `SConstruct` of `claude`,
  `cwp_gpu`, `kalmuteri` and `yidan`.

### Findings

1. **`e3dtopo/` is the group's 3-D engine and its topography line in
   one family**, and it is new since the last pin. No file of it
   declares a Madagascar derivation, and no file of it carries a
   licence. Its home is a repository of its own; the tree holds an
   exported release.
2. The counts of the section above do not move: 45 files with the
   phrase "module from the Madagascar", and the same 19 files with
   the University of Texas at Austin notice.

### The maintainer's word, 2026-12-20

- **The modesep source is not to be committed**: "I think no", since
  it is from the f-k polydip work that Madeleine Pels is writing.
  The three links therefore get no rows of their own; what they
  point at goes with the polydip rows (Pels and others 2027, issue
  #104). Later the same day: "just wait a bit".
- **The re-pin at the tree's head**: yes, and it is this section.

Added 2026-12-20 11:22 MST, his answers to this section and the one above:

- **Item 4 of ADR 0070 can go forward.** No specification of
  `e3dtopo/` was asked for.
- **RULED: the 19 files with the University of Texas at Austin
  notice.** "All those headers are just leftovers", poor hygiene in
  the group and not a sign of where a file comes from. Those under
  `agirard/` (9) and `cwp_gpu/` (2) he wrote himself, at UWA and at
  CSM, and they may be brought in. Those under `yidan/` (3) are
  based on his and may be brought in too. Those under `jshragge/`
  (2) and `utils/` (2) need Jeffrey Shragge's consent.
  `kalmuteri/Mpadnp2.c` he did not name.
  *Corrected 2026-12-20 11:31 MST: this entry first read that he had not decided what
  the notice means. That was the reader's misreading of his answer,
  which was the decision.*
- **`yikang/`** needs Jeffrey Shragge's consent as well.
- **`hsethi/mfd`**: he wrote to its author that day. No answer is
  on record yet.
- **`yidan/`**: already discussed with its author.

What the ruling changes in the rows of the section above, each
marked there: the three files of `yidan/` and the two of `utils/`
are no longer treated as Madagascar source. The ruling covers the
helper files `deburst.c` and `icai1.c` with the rest; the reader's
note that first stood here, which set them apart, is withdrawn.

### Waiting on the maintainer

1. **`e3dtopo/`**: ~~whether the 3-D engine or the topography engine of
   `gabbro-wave` is to behave as this family does.~~ **ANSWERED
   2026-12-20 for item 4**, which goes forward without a
   specification. For item 5, the topography line, it is not yet
   said. If it is to follow this family, this is the family a
   reader's specification is written of (ADR 0069): the papers its
   headers cite give the operators, not the group's conventions. Its
   author's consent is not on record.
2. **`hsethi/mfd`**: its author's answer.
3. ~~**The 19 files with the University of Texas at Austin notice**:
   what the notice means for them.~~ **RULED 2026-12-20**, above.
   Left: who answers for `kalmuteri/Mpadnp2.c`.
4. **Jeffrey Shragge's consent**, for the four files of `jshragge/`
   and `utils/` among the 19, and for `yikang/`.

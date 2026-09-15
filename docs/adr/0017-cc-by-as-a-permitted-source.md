# ADR 0017: CC-BY-4.0 joins the permitted sources, without a patent grant

**Status:** accepted
**Date:** 2026-09-14 (proposed and accepted)
**Deciders:** aaronjgirard
**Related:** `CLEANROOM.md` sect. 2 and sect. 3,
`docs/design/cwp-cteam-audit.md` (`hvsr/`),
`docs/design/passive-suite.md` sect. 1 limit 3

## Context

`CLEANROOM.md` sect. 2 enumerates the outside projects gabbro may
read: Apache-2.0, BSD, MIT, ISC, Zlib, BSL, Unlicense, CC0. The
list was written with software licenses in mind and CC-BY-4.0 is
not on it.

The CWP_CTEAM audit hit that gap on the phase 7 critical path.
`hvsr/` is a C/Madagascar port of stage 1 of the IDL workflow
released as O'Connell (2026), Zenodo,
doi:10.5281/zenodo.19929263. The Zenodo record was checked on
2026-09-14 and is **CC-BY-4.0**: attribution only, no copyleft, no
share-alike. Nothing of the upstream is vendored (the archive is
`.gitignore`d with the note "cite, don't redistribute"), but the
port was written with the IDL in hand, so the lineage is real and
the header has to say `derived from`.

On the list as written, the HVSR tool cannot be built. That is the
wrong answer for the wrong reason: CC-BY is more permissive than
several licenses already on the list.

## Decision

**CC-BY-4.0 is a permitted source.** `CLEANROOM.md` sect. 2 gains
it, with three qualifications carried in the same breath.

1. **No patent grant travels with it.** CC-BY-4.0 sect. 2(b)(2)
   states that patent and trademark rights are not licensed. Every
   other license on sect. 2's list except CC0 either grants patent
   rights (Apache-2.0) or is old enough to be silent. So the
   Apache-2.0 patent grant on a gabbro tool derived from a CC-BY
   work comes **from the gabbro contributor alone, never from the
   upstream author**. The contributor is warranting something the
   upstream did not.

2. **Attribution must travel in the source file, not the README.**
   CC-BY's one obligation is the one most easily lost when a file
   is distributed on its own. The `CLEANROOM.md` sect. 3
   provenance header is where it lives:
   `derived from <author> (<year>), CC-BY-4.0, see
   third_party/<name>/MANIFEST.toml`. A README credit does not
   discharge the license.

3. **It is a documents license used on software, and that is a
   defect, not a feature.** Creative Commons itself advises
   against CC licenses for software, because they address none of
   the source/object, patent, or warranty questions a software
   license exists to answer. CC-BY on code is accepted here
   because attribution is the whole of the obligation and gabbro
   can discharge it exactly. It does not follow that gabbro should
   ever *release* code under it; gabbro's own split (Apache-2.0
   for code, CC-BY-4.0 for docs) is unchanged.

**Other CC licenses are not admitted by this ADR.** CC-BY-SA is
copyleft and stays out. CC-BY-NC and CC-BY-ND are
non-free and stay out. CC0 is already on the list. Only the bare
attribution license is added.

## Consequences

- `hvsr/Mhvsr.c` and `hvsr/Mhvsr_gpu.c` take verdict A and cross,
  merged into one core with two backends, which is also the shape
  the phase 7 cpu/gpu agreement gate wants.
- A `third_party/hvsr/MANIFEST.toml` is required at port time, and
  the provenance header names Daniel O'Connell.
- **Consent is not the open question for `hvsr/`; the authorship
  offer is.** CC-BY already grants the relicensing permission, so
  nothing is owed upstream on that front. The offer that the
  2026-09-11 rule attaches to a `Provenance:` line naming an
  external author is still owed, and is unaffected by this ADR.
- The audit's row format gains a license that its verdict column
  can now return A on. No other directory in CWP_CTEAM is affected:
  `hvsr/` is the tree's only CC-BY upstream.

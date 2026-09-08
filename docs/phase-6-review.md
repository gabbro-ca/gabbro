# Phase 6 review packet

`PLAN.md` sect. 8 says the agent does not begin phase N+1 until
phase N's criterion is demonstrably met **and a human has
reviewed**. This is what there is to review, how to check each
claim yourself rather than take my word for it, and what I think
you should push back on.

Written 2026-09-07. The phase 6 work is the commits from `6c1bca2`
(the spec's conversion rules) through the tip carrying this packet,
all in one session on worktree d (branch work-d), merged to main
from the integration checkout. ci was green on both runners at the
mid-phase push (`bb0e8b8`); the tip's run is the one to watch when
this packet lands.

## 1. The claim

Phase 6 asked for formats and plotting in four deliverables, with
an exit in two halves. What stands:

| Exit condition | Claim | Check it with |
|---|---|---|
| round-trip a public SEG-Y dataset to RSF, to Zarr, and back, byte-identical trace binaries, no header loss | done on two USGS public-domain lines (77 MB and 27 MB), the whole files byte-identical, not just the trace binaries: text header, reel header, all 92 trace header rows, and samples | sect. 3.1 |
| plots reproduce a published figure qualitatively | `gbgrey` of the same USGS line against the survey's own published section (OFR 2010-1178): same seafloor, same reflector packages, same character | sect. 3.2 |
| `gabbro.io.segy` rev 1 + rev 2 | rev 0/1 read and written in full; rev 2 binary header extensions, format codes, endian constant read; additional trace headers and trailers refused by name (open item) | sect. 3.3 |
| `gabbro.io.su` | built from the spec alone after the audit; both byte orders; shares the segy table machinery | sect. 3.4 |
| `ChunkStore` on Zarr v3 + `gbconvert` | one Zarr array per cube (`docs/specs/chunkstore-v1.md`), the Store interface, one converter with eight named pairs | sect. 3.5 |
| `gabbro-plot` | `gabbro.plot` (grey, wiggle, graph) + three registry tools; matplotlib an optional extra, out of the core dependency set | sect. 3.2 |

## 2. Five minutes, if that is all you have

Read the 2026-09-07 entry of `docs/phase-6-progress.md`, then:

```sh
make test WERROR=1 && make segy plot examples checkdocs
./build-make/gb list | wc -l        # 56
./build-make/gb doc convert         # the pair grammar, end to end
make manual                         # the pdf, with the six new pages
```

and the real thing, on any public SEG-Y file you have (the packet
used `cmgds.marine.usgs.gov/data/2010_012_FA/2010_012_FA-l1f1.segy`):

```sh
gbconvert from=segy to=rsf line.segy line.rsf hdr=hdr.rsf text=t.txt pack=y
gbconvert from=rsf  to=zarr line.rsf line.zarr
gbconvert from=zarr to=rsf  line.zarr back.rsf pack=y
gbconvert from=rsf  to=segy back.rsf end.segy hdr=hdr.rsf text=t.txt
cmp line.segy end.segy              # byte-identical, or the phase failed
gbwindow max1=0.05 < line.rsf | gbgrey out=fig.png clip=0.97
```

## 3. The evidence, condition by condition

### 3.1 The round trip on public data

Two USGS chirp lines from survey 2010-012-FA (public domain,
published through Open-File Report 2010-1178) ran the four-leg
chain above; `cmp` found both end files byte-identical to their
originals, 77 MB in 2.3 seconds. "No header loss" is structural,
not tested-in: every byte of the 240-byte trace header has a table
row (sect. 5.1 below), every named reel field rides the cube as a
`segy_` key and returns to its bytes, and the text header
round-trips through its dump file. The same chain in miniature
runs in ci on every push (`tests/io/test_zarr.py`, the four-leg
check), beside the byte-level suites: `test_segy.py` (95 checks,
fixtures built by struct.pack and an IBM packer written
independently from the standard's appendix formula),
`test_su.py` (28), `test_convert.py` (42), `test_zarr.py` (45).

### 3.2 The published figure

The survey's own published section of line l1f1
(`pubs.usgs.gov/of/2010/1178/GIS_catalog/Seisimage/2010-012-FA/l1f1_stk.png`)
against `gbwindow max1=0.05 < line.rsf | gbgrey out=fig.png
clip=0.97`: the same seafloor topography (the rise near trace
5500), the same reflector packages at 15-30 ms, the same
one-signed white-background character. Comparing the two drove a
real rule: grey now scales zero-to-clip for one-signed data
(envelopes, chirp stacks) and symmetrically for signed data, and
the manual says so. The drawing itself is held by
`tests/plot/test_plot.py` (30 checks: extents, the inverted time
axis, the drawn array against the cube, a saved png dark at the
spike, every refusal).

### 3.3 SEG-Y and the spec

`docs/specs/segy-v1.md` is the normative document and was extended
before each piece of code: the reel rows and conversion rules from
the rev 1 and rev 2.0 standards (fetched and read; PROVENANCE.md
records both consultations), then the SU section, then the 92-row
reshaping of 2026-09-07 (sect. 5.1). The IBM single converts
through the excess-64 formula of rev 1 Appendix E: reads exact,
writes normalized round-half-even, round trip bit-identical for
every word the standard allows, irregular words counted and
reported. Two of the test suite's own hand-computed expectations
were wrong on the first run and the module was right.

### 3.4 SU, after the audit

The audit's next-steps are done and recorded in
`docs/design/su-license-audit.md` (release pinned by commit and
hash, the pre-R40 tutorial LEGAL_STATEMENT confirmed still in the
tree, 385 SEP-attributed files enumerated reimplement-only in
`docs/design/su-sep-files.txt`, scancode deferred with its trigger
stated), before any SU-shaped code existed. `gabbro.io.su` was
then written from our spec and the published format description
alone; the byte order is settled by which reading of `ns` lays the
file out in whole records, recorded as `su_endian=`, and honoured
on write.

### 3.5 The chunked store and the converter

`docs/specs/chunkstore-v1.md` (written first) maps one RSF file's
content onto one Zarr v3 array: axes as positional decimal strings
(never exponent form, ADR 0006), keys, and history under one
project-named attribute. `gabbro.io.store.Store` is the interface
of PLAN sect. 4.4, satisfied by RsfFile and ChunkStore; the
converter's sinks and sources are backend-neutral through it. The
eight pairs: rsf-segy, rsf-su, rsf-zarr, segy-zarr, each both
ways; the SEG-Y formats RSF refuses (8-byte floats, wide
integers) go to zarr with precision intact, exactly as the
refusal messages promise. zarr and matplotlib are optional extras
with dependency-policy entries; the core imports neither.

## 4. The numbers

56 tools in the registry (3 new plot tools, 1 converter); 240
checks across the five new suites; 105 examples run in ci; the
manual builds with the six new pages. ci runs the round-trip gate
from the first reader commit, on both platforms, with zarr and
matplotlib installed in the job so nothing skips.

## 5. Deliberate deviations, in the order you should care

1. **The public dataset is USGS, not Teapot or Stratton.** Both
   named mirrors are dead (403 on every s3 path tried); the exit's
   own wording is "a public SEG-Y dataset (e.g. ...)", and the
   USGS lines are public domain with a published figure of the
   very same data, which the plot half of the exit then used. The
   real lines are format 5 (IEEE); **no real format-1 (IBM) line
   was round-tripped**, the codec being held instead by the
   standard's worked words and bit-exact random round trips. If
   you have a real IBM line, the sect. 2 commands are the
   spot-check.
2. **The trace table is 92 rows, not the 88 first specified.**
   Real data vetoed the 88-row table mid-phase (content in bytes
   233-240 that rev 2.0 turns out to define), so rows 85-92 now
   follow rev 2.0's reading: the six-byte energy direction split
   into three shorts and the name-tag bytes carried verbatim.
   Every byte of the 240 has a row and nothing can be dropped by
   construction. A rev 1 writer's single six-byte sedir value
   reads as three shorts (bytes preserved exactly either way);
   that reading choice is the thing to overrule if you disagree.
3. **Rev 2 additional trace headers and data trailers are refused,
   not read**, by name, and sit on the spec's open items awaiting
   a real file that carries them.
4. **`gabbro-plot` is a subpackage, not a separate repository.**
   PLAN sect. 5.7's repo layout puts `plot/` inside the package as
   an optional extra, and the handoff's real demand (out of the
   core dependency set) is met: only `gabbro/plot/` imports
   matplotlib. Splitting the repo can happen whenever wanted; the
   seam is clean.
5. **Prose is dropped by default** (text header, extended textual
   records), per the standing spec rule of 2026-09-05; the
   byte-identical round trip therefore needs `text=` passed both
   ways, as sect. 2 shows. The trace and reel headers, by
   contrast, are carried without being asked.
6. **The SU audit's scancode step is deferred**, with its trigger
   stated (the first vendored file), because nothing was vendored
   and an unmanifested `third_party/su/SCAN.json` would trip the
   vendor-integrity gate.
7. **Item 7 stays armed**: pet-peeve 18 still waits on your slurm
   findings; `--cas` found no flow that needed it, the zarr work
   included.

## 6. Known debt, not blocking

Everything the phase 5 review's sect. 6 lists, plus: `convert`
requires named seekable files (no pipes; stated in the manual);
`chunk=` applies to the cube, not the header table; `make
examples` now needs numpy, zarr, and matplotlib for a full local
pass (each example skips nothing, so a missing extra fails
loudly); a text-header byte that decodes to a newline inside a
card would break the dump-then-supply identity (card-image
headers, the only kind seen, are unaffected); the plot tools spool
stdin to a scratch file before mapping it; `graph` has no
symbol/legend controls yet (the Axes return is the escape).

## 7. How to run the whole battery

The phase 5 handoff's sect. 3 list stands, with `make segy` and
`make plot` added and the registry counts at 56. From either
machine: the local battery, then push and watch ci from the mac.
The real-data chain of sect. 2 needs any public SEG-Y file and
about ten seconds.

## 7b. Addendum, 2026-09-08: a continuous vendor file rules three times

Before the gate closed, Aaron supplied a real continuous-recording
line (TGS, 1.9 GB, 16080 receiver traces of 30000 samples at 60 ms,
little-endian, declared rev 0, private vendor fields throughout the
reel header). Reading it forced three changes, each now in the spec
and the suites:

1. **Revision gating.** The file stores vendor bookkeeping exactly
   where rev 2 put its extended fields; a rev 2 field is now
   interpreted only when the file declares rev 2 (the endian magic
   excepted), and under rev 0/1 those bytes are carried, never
   believed. Before this, the reader computed geometry from vendor
   garbage and refused a perfectly regular file.
2. **The reel block is carried whole.** Vendor epochs live in the
   rowless reel ranges, so when those ranges hold content the raw
   400-byte block rides the cube as `segy_binhdr=` and the writer
   starts from it; reel loss became impossible by construction,
   the same rule the 92-row table set, and `strict=` was deleted
   because nothing is left for it to guard. The revision is also
   carried always (`segy_rmajor=`/`segy_rminor=`, zero included),
   so a rev 0 file no longer comes back stamped rev 1.
3. **A real byte-order bug.** The two float64 reel fields were
   written native-endian on every platform: a numpy scalar's
   `astype('>f8')` is a silent no-op, and every fixture had zeros
   there, which byte order cannot corrupt. The vendor's nonzero
   bytes exposed it; the write goes through `struct.pack('>d')`
   now and a subnormal-double fixture pins it.

The full chain (segy to rsf to zarr, `chunk=30000,64`, to rsf to
segy) then ran on the line: samples, all 92 rows, every named reel
field, the vendor reel bytes, the text header, and the rev 0 stamp
all identical on re-read. Byte-for-byte file identity is the wrong
test for this input and is not claimed: the source is
little-endian and the writer emits the conforming big-endian
rendition by spec. The file's `hdt=60` holds milliseconds in the
microsecond field (their format note versus their own arithmetic);
the conversion carries the lie faithfully by default, `d1=` is the
honest-axis escape, and overriding it loudly promotes the derived
interval to rev 2, as specified. Nothing from the file is
committed; the sect. 2 commands reproduce the run.

## 7c. Addendum, 2026-09-08: gbin answers for a store

Found by the reviewer while reviewing ("gbin works on a rsf but
not a zarr"): the chunkstore was visible only from python or by
reading `zarr.json` by hand. `gbin` now detects a store directory
and renders it through the launcher's python seam as a child, the
same report in the same columns plus the chunk grid, codecs, and
stored bytes; `--json` carries the keys and the history; mixed
listings of rsf files and stores work in argument order. Folded
into this gate by the reviewer's instruction.

## 8. The review

Aaron Girard reviewed and approved the gate on 2026-09-08, with
the sect. 7b and 7c addenda folded in ("fold it into phase6gate
and lets close up phase6"). The dispositions on sect. 5, in its
order:

1. **The USGS substitution**: accepted; the exit's own wording
   allows any public SEG-Y dataset, and the reviewer's direction
   going forward is stronger than the old names: test on his own
   open datasets, with a focus on continuous and ambient/passive
   data (the sect. 7b file was the first of these and improved
   the spec three times). **The real-IBM spot-check stays an open
   follow-up**, carried into the phase 7 handoff: the codec is
   held by the standard's worked words and bit-exact synthetic
   round trips; the sect. 2 commands are the check when a real
   format-1 line is at hand.
2. **The 92-row table** and rev 2.0's three-way reading of the
   energy direction: accepted (bytes are preserved verbatim under
   either reading).
3. **Rev 2 additional trace headers and data trailers refused**:
   accepted; they stay on the spec's open items awaiting a real
   file, now gated to files that actually declare rev 2
   (sect. 7b).
4. **`gabbro-plot` as a subpackage**: accepted; matplotlib stays
   an optional extra out of the core dependency set, and the
   repo split can happen whenever wanted. 3D via PyVista is
   deferred to around phase 7 (the reviewer has opened a line to
   the PyVista author; his read is that PyVista already has what
   is needed).
5. **Prose dropped by default**: accepted as the standing rule.
6. **scancode deferred** to the first vendored file: accepted.
7. **Item 7 stays armed**: pet-peeve 18 on the reviewer's slurm
   findings, `--cas` on a flow that needs it.

Also recorded at the gate: the Wendian battery run is a follow-up
for when the cluster returns from maintenance (ci's gcc/ubuntu job
covers the second toolchain; nothing in this phase's exit needs
SLURM), and the chunking-advisor ruling of 2026-09-08 stands
(advice printed to a human, never a default applied to data).

Phase 6 is gated. Phase 7 (the wave packages) is entered;
`docs/phase-7-handoff.md` is its prompt, and the next agent takes
it from there.

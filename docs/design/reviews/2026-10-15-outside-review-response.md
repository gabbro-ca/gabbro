# Response to the outside review of 2026-10-15

Updated 2026-10-20 22:13 MDT

Nicholas Dorogy reviewed both repositories by hand on 2026-10-15
(delivered to the maintainer as `gabbro-review-findings.md`,
off-repo), at gabbro `a4ef5ca` and gabbro-passive `f5bb07d`, the
sibling built against the core at `pin-2026-10-12`. He ran the README
quick start as written, `make`, `make test WERROR=1`, the full
`make check`, `make install` to a scratch prefix, the `shot_gather`
example end to end, the python install with its extras, an
error-message battery and every sibling target, on macOS 27 (Apple
silicon) in a fresh conda environment; then three read-only passes
over the python package, the sibling's C and CUDA tools, and the
citation records. He reported five must-fix findings (M1 to M5) and
twelve nice-to-have (N1 to N12). We thank him for it: every finding
below was checked against the trees as they stood before the fixes.

The work is on branch `review-2026-10-15` of both repositories, from
`main` (gabbro `b5ec491`, gabbro-passive `3f02497`; both had moved
past the reviewed commits, and every finding still held there). The
citations pass ran on gabbro's `review-2026-10-15-cite` and was merged
into `review-2026-10-15` (`01df9c3`). Nothing is merged to `main`
or pushed.

## 1. The result in one paragraph

All seventeen findings are closed. Fifteen are fixed as reported. N3
was right that the page could mislead and wrong that the message does
not exist: the flow engine prints it, word for word, at plan time
(`python/gabbro/flow/graph.py`, the `difflib` suggestion), which a
search of `src/` cannot see; the page now says which path prints
which message. N7 is fixed narrower than reported, because a binary
that is not there yet is meant to have no identity (sect. 4). The
maintainer's rulings of 2026-10-20 are applied (sect. 5). Several
things the work turned up lie outside the review and are listed for
a later pass (sect. 6).

## 2. The state of both trees

- **gabbro `review-2026-10-15`.** Sect. 7.
- **gabbro-passive `review-2026-10-15`.** Built with `WERROR=1`
  against the core at the pin (`ee6a3ae`) and against the core
  checkout given as `CORE=../gabbro`, the review's M1 setup. `make
  test` under the relative `CORE`: xcorr 197, ellipticity 57, hvsr 78
  (scipy present), arraybeam 142, ci contract 60 checks, 0 failed.
  `make examples` 9 run, 0 failed; `make fixtures` f18 to f20 pass;
  `make exampleflows` 4 flows, 0 failed, with the self-test proving
  the gate can fail. The policy steps of its ci (provenance, no m8r
  identifiers, uniform headers, project name, docs, third party,
  licences, commits) pass; `reuse lint` fails on one file the
  branch does not touch (sect. 6). Every edited C file compiles
  clean under `-Wsign-conversion -Werror` with clang and with gcc
  11. The cuda backends were built with `GB_WITH_CUDA=1 WERROR=1`
  for sm_70, sm_75 and sm_80 on Wendian's login node and run on g003
  with two V100s (job 2843228, `--require-cuda`): xcorr 295 checks
  (A7 ran), hvsr 86 (H5 on the card), arraybeam 154 (B8 and the new
  capon check on the card), 0 failed.

## 3. Point by point

The commit is on the named repository's `review-2026-10-15` branch;
"sibling" marks gabbro-passive. "Held by" names what fails if the
defect returns.

### 3.1 Must fix

| id | status | commit | what landed | held by |
|---|---|---|---|---|
| M1 | fixed | sibling `2b017cc` | the B1 harness resolves the core's `gbbeamsteer` path before running it from a temporary directory, and ci runs `make core-tools` before `make test`, so B1 runs in ci instead of skipping | `make test CORE=../gabbro` with the core built (it crashed before) |
| M2 | fixed | `3c57b77` | `Flow.add()` refuses a second task under a taken name, naming it and the output of the first, as `_declare` already did | `tests/reviews/2026-10-15/m02_add_duplicate_name.py` |
| M3 | fixed | sibling `9315ce5` | hvsr holds each horizontal to the vertical's `n1`, `n2`, `n3` and `d1`, as the spec promises; the refusal names the file and the axis | two refusal checks in `tests/test_hvsr.py` |
| M4 | fixed | sibling `a227388` | a capon factorization failure is counted apart from the `nmin` and no-pair zeros and reported on its own stderr line, on the cpu and the cuda backends; the panel stays zero, so no stored value changes; the source map's capon failures, zeroed before with no word, are reported too; the spec and the manual state it | constant traces (live, no energy in the band) with capon, on the cpu and, where a card is present, the card |
| M5 | fixed | `9e6699f`, `7bf3132` | sect. 5 records the ruling; `docs/design/pyvista-assessment.md` no longer says the absence of a Madagascar RSF to VTK program was confirmed from Madagascar's source repository, programs guide or mailing lists, nor names a file in that tree: each of the five places that made the claim now says we know of none and consulted none, and the design does not rest on it; its 36 em-dashes are rewritten and it carries an Updated line; `PROVENANCE.md` records the correction | the record |

### 3.2 Nice to have

| id | status | commit | what landed | held by |
|---|---|---|---|---|
| N1 | fixed | `47c28df` | the README quick start names a laptop datapath (`$HOME/gabbro-data`) beside `/scratch`; the tools create the directory themselves, so no `mkdir` step is needed | the page |
| N2 | documented | `47c28df` | getting started names a shell redirect as the one case where a refusal leaves a file, empty, and says a named output (`spikes.rsf` or `out=`) leaves nothing; both observed on the Mac | the page |
| N3 | clarified | `47c28df` | the quoted suggestion is the flow engine's, printed at plan time for a bare tuple; the page says so and quotes what the command line prints | the page |
| N4 | fixed | `47c28df` | getting started says `--help` prints the usage, then the reference | the page |
| N5 | fixed | `47c28df` | `docs/specs/rsf-v1.md` states that a `d<i>` or `o<i>` value that does not parse reads as its default in both readers, `gbin` shows the raw token, and a rewritten header carries the default | the spec |
| N6 | fixed | `8c8d928` | `sacct`, `squeue` and `scancel` go through the guard the submission path uses; `gb status` and `gb cancel` print one line naming the missing command and exit 2; a host without the commands still reads as nothing live when a run checks for queued jobs | `tests/reviews/2026-10-15/n06_slurm_verbs_unguarded.py` |
| N7 | fixed, narrower | `2ed75e3`, `c58afcf` | a binary that is there and cannot be read (an execute-only file, which still runs) is refused at plan time; a binary not there yet keeps its identity of nothing (sect. 4) | `tests/reviews/2026-10-15/n07_unhashable_binary_dropped.py`, adversarial a15b, `tests/flow/test_pipeline.py` |
| N8 | fixed | `a4d9285` | `LocalExecutor` and its export are removed; `DispatchExecutor` is the local pool | the flow suites |
| N9 | fixed | `09edab3`, `da262cd`, `693bf4d`, `8ec3524` | each tool's header, `tool.toml`, manual and `PROVENANCE.md` line cite the same sources: noise's header cites Steele, Lea and Flood (2014); offgather's cites Girard et al. (2024), keeps the maintainers' program by name, and `PROVENANCE.md` says what that program is and on what ground its design was taken; stretch cites Cohen (1993) for the log stretch; convolve, correlate, resamp, attr, stack, quantile and taper gained references; pickpanel and winselect, found drifting by the new gate, now agree; the per-tool list covers every tool and quotes every `Algorithm:` line; the README says a tool with no references implements no published method | `scripts/check_citations.py`, under `make check` and the policy job |
| N10 | fixed in part | `2d1d707`, `d0f805e` | the file-reading `datapath._in_value` is now `_read_in_value`, apart from `gabbro.header.in_value`; the typed wrappers' docstring says how strings are taken, in the generator and its output; the long files are not split (sect. 5) | `codegen.py --check` |
| N11 | fixed | sibling `de7600f` | hvsr says on stderr when it adjusts the STA and LTA counts past the documented saturation, with the counts asked for and the counts used; the spec states the rule; the saturation check still passes bit for bit | two notice checks in `tests/test_hvsr.py` |
| N12 | fixed | sibling `269458f`, `5531961`, `a227388` | xcorr refuses a given negative or `nan` `maxlag=` (an omitted one is still the full axis), and says when it caps the visible devices at 64, which the spec and the manual now state; hvsr's undefined fault-injection block and its stale casts are gone; the arraybeam spec says the zero peak row carries the subarray's live count, as the code and B5's reference do | three checks in `tests/test_xcorr.py`; B5 |

## 4. Where we differ from the review

- **N3.** The message exists. `window has no parameter 'j1x'; did you
  mean 'j1'` is what `gb plan` prints for a bare tuple, from the flow
  engine's parameter check; the command line's `window: no option
  named 'j1x'. try --help` is a different path. The page was accurate
  but easy to read as a claim about the command line, so it now names
  both.
- **N7.** A tool binary that does not exist when a task is decided
  has an identity of nothing by design (review 2026-09-26, 1.10): a
  binary another process builds while the flow runs gives a key that
  changes once it exists (adversarial a15b), and a run that reaches a
  missing binary fails at the spawn, naming the stage
  (`test_pipeline`). Refusing every unhashable binary, the first fix,
  broke both. What the review describes is the narrower case of a
  binary that exists and cannot be read: an execute-only file runs,
  yet a key without it would not see it replaced. Only that is
  refused.
- **N12, `maxlag=`.** Refused rather than noticed: the spec defines
  the lags as $[-\mathrm{maxlag}, +\mathrm{maxlag}]$, so a negative bound
  is not a request for the full axis, and no flow or page in either
  repository used one.
- **N12, the zero peak row.** The spec was corrected, not the code:
  the live count the row carries is what B5's numpy reference expects
  and what says why the panel is zero.

## 5. The maintainer's rulings of 2026-10-20

- **M5.** `docs/design/pyvista-assessment.md` is a web-research summary
  filed as a design document (`cdb671f`, 2026-09-08); no Madagascar
  source repository was opened, and the summary overstated its
  sources. The claim is dropped rather than re-verified, since the
  design does not need it.
- **M1.** Both halves: the harness resolves the path, and ci builds
  the core's tools first.
- **M4.** A distinct reported cause with the panel kept zero, not a
  hard refusal: one quiet band bin would otherwise end a whole run
  such as Kilauea's, and no delivered value changes.
- **N2.** Documented, not unlinked: a tool that writes to a redirect
  holds an open stream, not a path.
- **N3.** The page corrected, no new suggestion logic on the command
  line.
- **N8.** `LocalExecutor` deleted.
- **N9.** The optional gate built.
- **N10.** The name clash and the docstring fixed; the files over the
  ~300-line preference are not split, being a refactor of working
  code with no defect behind it.
- **The version `0.0.0`** is a release-time decision.
- **Authorship.** Nicholas Dorogy is acknowledged in both paper drafts
  and owed no authorship offer: he contributed a review and no code,
  and the roster rules name direct committers by lines added and
  upstream authors whose unpublished work the tree holds
  (`docs/design/authorship-offers.md`, log of 2026-10-20).

## 6. Open after this pass, for the next one

- `docs/design/pyvista-assessment.md` sect. 9 still quotes a sentence
  of Madagascar's own RSF format description and describes the
  internals of Madagascar's python interface, and its sect. 2 quotes
  the format's self-description; the web research drew these from
  Madagascar's documentation, which `CLEANROOM.md` sect. 1 bars from
  design documents. Left for a ruling, since M5 named the converter
  claim only.
- winselect's header and `tool.toml` now agree on Claerbout (2014),
  as `docs/specs/qc-chain-v1.md` sect. 9 asked, but no Claerbout
  method is visible in winselect's code; whether the header line
  should go instead is the maintainer's.
- The audit (`docs/design/cwp-cteam-audit.md`) has no row with a
  verdict for `Mxcorr_offset_gather.c` or `MdetrendSpline.c`, and the
  maintainer attestation is Aaron Girard's alone, so no record from
  Jeffrey Shragge covers the programs his headers name.
- `scripts/check_citations.py --root` on gabbro-passive finds every
  header citation in its `tool.toml` but fails because the sibling's
  `PROVENANCE.md` has no per-tool lines for arraybeam, ellipticity,
  hvsr and xcorr; the gate is not yet in the sibling's ci.
- gabbro-passive's `reuse lint` fails on `examples/kilauea_beams/ci.json`
  (from `db72d57`), which `REUSE.toml` does not cover; `main` fails
  the same way.
- attr's and stack's headers read `Provenance: implements RSF v1`
  while their manuals now cite a method; attr's variance is formed
  as a sum of squares less $n\bar{x}^2$, which loses precision when
  the mean is large against the spread (Chan, Golub and LeVeque,
  1983).
- arraybeam reports no stderr line for a source map zeroed for too
  few live receivers; this predates the branch.
- `PLAN.md`, ADR 0004, ADR 0020 and `docs/design/gpu-device-story.md`
  still name `LocalExecutor` as records of their day.
- The G6 row of `2026-10-10-outside-review-response.md` cites the
  hvsr fault-injection flag that `5531961` removed (sibling
  `32787e3` keeps it in history).

### Addendum 2026-10-20 13:33 MDT: the first six items, closed

Aaron Girard asked on 2026-10-20 for the first six items above to be
closed, the choice left to the agent where an item asked for a ruling.

| item | what was done | where |
|---|---|---|
| `pyvista-assessment.md` | the account of Madagascar's python interface, the mailing-list threads, and the quotations of Madagascar's format description (sect. 9) and of the format's self-description (sect. 2) are removed; the TL;DR and sect. 9 name `docs/specs/rsf-v1.md` as the exporter's source; `PROVENANCE.md` logs the second correction | `d7b4005` |
| winselect and Claerbout | ruled: the line goes from winselect, whose code ranks windows by RMS and follows nothing in Claerbout's chapter 6 (the hyperbolic penalty and soft clip are deburst's); the spec and the audit say why | `28e253b` |
| the audit and the two programs | ruled: both rows read C, reimplemented, and `MdetrendSpline.c`, missing from the inventory, is added; a description and parameters carry no copyright, so no grant or consent is owed, and a record from Jeffrey Shragge would settle only the header read of 2026-09-17, not the verdict | `810499d` |
| the sibling's per-tool lines | the four lines are in its `PROVENANCE.md`, and its ci runs `check_citations.py --root .` at the core pin | sibling `fef792b` |
| the sibling's `reuse lint` | `REUSE.toml` covers `examples/kilauea_beams/*.json`; the tree is compliant | sibling `d025b73` |
| attr's and stack's headers | both read `Provenance: original work.`, as their tool.toml banners already did | `c12e3d4` |
| attr's variance | Welford's (1962) one-pass update replaces the sum of squares less $n\bar{x}^2$; on 4000 values of $10^7 + (0, 1, 2, 3)$ the old form gave 0 and the new gives numpy's 1.2503 to $2.4 \times 10^{-12}$; the reference suite holds the case | `70e5e3a` |

The last three items (arraybeam's silent zeroed map, the records that
name `LocalExecutor`, and the G6 row of the 2026-10-10 response) stay
open.

### Addendum 2026-10-20 22:05 MDT: the last three items, closed

Aaron Girard asked on 2026-10-20 for the open items to be closed. The
last four rows were found while closing.

| item | what was done | where |
|---|---|---|
| arraybeam's zeroed source map | both backends count a group's source map written as zeros for too few live receivers or no entering pair, and stderr reports these maps on a line of their own; the spec and the `nmin=` doc state it, and a test holds it on the cpu and on a V100 (Wendian job 2860383, 158 checks, 0 failed) | sibling `5f872de` |
| the records that name `LocalExecutor` | `PLAN.md` sect. 6.5, ADR 0004's banner, ADR 0020 and `docs/design/gpu-device-story.md` carry a dated amendment naming `a4d9285` and the cli's `DispatchExecutor`; the bodies stay as records of their day | `1f524a9` |
| the G6 row of the 2026-10-10 response | the row says the forced-failure flag went in sibling `5531961` and stays in `32787e3`'s history | `1f524a9` |
| `pyvista-assessment.md` sect. 3 | the unsourced default `label1=Time`, `unit1=s` is replaced by `docs/specs/rsf-v1.md`, which gives no default, and the SEG-Y reader's labels; `PROVENANCE.md` logs the third correction | `4761de4` |
| the attestation and `MdetrendSpline.c` | sect. 1 counted all eleven WA DNR programs as the maintainer's own; he stated that `MdetrendSpline.c` is Jeffrey Shragge's alone and that he read it, and a dated addendum corrects sect. 1, the signed text untouched; the audit's ruling says its "never read" is the writing sessions', and the verdict C stands | `31c4448` |
| the phase 3 review and the phase 4 handoff | both name `LocalExecutor`; each carries a dated amendment like the records above (2026-10-20 22:13 MDT) | `1475f38` |
| arraybeam's progress line | a zeroed panel or source map left the loop before the line advanced, so a run with any never reached its total; both backends now count it, and the test holds it on the cpu and on a V100 (Wendian job 2865734, 160 checks, 0 failed) | sibling `d3db1a8` |

Nothing from sect. 6 stays open. Shragge's confirmation of the two
bylines remains optional, as the audit says.

## 7. The gate on the branch

On the Mac (Apple silicon, the `gabbro-workshop` environment: python
3.12, numpy 2.5.4, matplotlib 3.11.2; no zarr, hypothesis or GNU
`timeout`, whose suites skip out loud), after the merge of the
citations branch: `make WERROR=1` with no diagnostic, then `make -k
check`: C tests 4445 checks (dict 235, fmt 2801, hdr 62, file 694,
pocketfft 304, cli 349), tools_smoke 805, reference 706 (2 skipped),
fixtures 20, wrappers 29, device 80, examples 138 run (2 skipped for
zarr), crosscheck 343, plot 39, segy 109, su 35, convert 68, reviews
108 run (5 skipped, zarr and `timeout`), scenarios 28 of 28 twice,
real_tool 30, adversarial 38 of 38, flow_cli 208, pipeline 47,
resources 60, slurm 171, map 24, recovery 109, repro 169, bench PASS,
tutorials 389 checks, flow examples 10 run, citations 68 tools:
`check: every suite passed`. The first run, before the merge, failed
adversarial a15b and two pipeline checks on the first N7 fix, which
`c58afcf` narrowed (sect. 4). Every policy step of the ci passes
locally: project name, m8r identifiers, provenance (368 files), third
party, licences, version, history, build lists, codegen `--check` and
its self-test (the N10 docstring first failed it, being generated;
`d0f805e` moved the fix into the generator), docs (68 tools),
citations and its self-test, commits (signed off, none crediting an AI
assistant), and `reuse lint` 6.2.0.

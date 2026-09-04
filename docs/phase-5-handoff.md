# Phase 5 handoff

The prompt for whoever runs phase 5, human or agent: paste or read
this first. Written 2026-09-03 at the close of phase 4
(`docs/phase-4-review.md` sect. 8 is that gate's record), the full
battery green on the workstation and on Wendian at `ddb2ef2`,
sanitizers, corpus, parity, and the real queue included. Read
`PLAN.md` sect. 5 and sect. 8, then `CLEANROOM.md`, then the phase
4 review's sect. 8 and ADR 0006 as amended, before touching
anything; the rulings there are binding on the phase 5 work and
the number rules in sect. 4 below are the ones a tool author trips
on first.

## 1. Where things stand

Phases 0 through 4 are gated. What exists: `libgb` and the pure
python reader-writer pair held to each other by the crosscheck;
twenty-five Tier 1 tools generated from `tool.toml` through
`scripts/codegen.py`, each with an independent reference; the flow
engine with its local pool, pipelines-as-one-node, `f.map`,
`f.fetch`, `f.result`, and the SLURM ladder (sbatch arrays with
afterok, srun steps inside an allocation, `gb status`, `gb cancel`,
`gb resources suggest`, sacct scraped into the sidecars); the
binary layout rule of ADR 0013 with `gb orphans` and `gb lineage`
as the recovery kit; and a one-node slurm-wlm cluster in ci that
runs the real executors on every push.

The day the gate passed also settled three things a tool author
must know (`HISTORY.md`, 2026-09-03; `docs/design/pet-peeves.md`
rows 15 to 20):

- **gabbro never writes exponent notation.** Every numeric token,
  in a header, an `ascii_float` binary, a history line, or a
  display, is positional with the fewest digits that name the
  value: `0.0000001`, never `1e-07`. Reading either form is fine.
  An int parameter takes digits only. ADR 0006, amendment of
  2026-09-03.
- **One `gb run` at a time per flow.** `.gabbro/run.lock` names the
  holder; a second run or clean is refused.
- **A derived axis value is snapped** to 15 significant digits
  before it is stored (`gb_snap`), so `pad`, `window`, and
  `reverse` never write `0.12000000000000001`. A new tool that
  computes an origin or interval does the same.

Deferred into this phase by the gate: `--cas`, the content
addressed store of PLAN sect. 6.4, off the critical path; pet-peeve
18, a second `gb run --executor slurm` while the first batch is
still queued resubmits everything; pet-peeve 19, the reference's
own history line is dropped on the first gabbro write (marked
later, ask users before building). Multi-output tasks stay unbuilt
until the multicomp flow is ported.

## 2. The shape of the tool work

The phase is forty tools, each a small, separately reviewable
change. One tool is one commit series:

- `tools/<name>/tool.toml` holds everything a user reads:
  `summary`, `usage` lines (the prefix written `{gb}`), the prose
  `description`, one `[[input]]` per kind of input (count, format,
  what they must share), one `[[param]]` per parameter with `type`,
  `default`, and `doc`, at least one `[[example]]` with a command
  and the line it prints, and `references` for a published
  algorithm. `CONTRIBUTING.md` sect. 3 spells each out;
  `docs/specs/gabbro-tool-1.md` is the schema. Axis families
  (`rect1`..`rect9`) are nine blocks; the help folds them to one
  row. `tools/math/tool.toml` is the model for a tool with several
  kinds of input, `tools/window/tool.toml` for one that reshapes.
- `tools/<name>/main.c`: parse with `gbcli_parse`, open the input
  with `gb_open_read`, validate everything, then `gb_open_write`,
  `gbcli_stamp`, `gb_copy_meta`, set the axes that change, stream
  the data. Its help is `gbcli_usage(gb_tool_find("name"), a.help)`
  and nothing else: no prose lives in C. `tools/smooth/main.c` is
  the model for a float-only compute tool, `tools/window/main.c`
  for one that reshapes.
- `scripts/codegen.py` regenerates the registry (which is `--help`,
  `gb doc`, and `--describe`), the prototypes, both build systems'
  tool lists, the bash completion, the python wrappers, and
  `docs/tools/<name>.md`. Never edit those by hand; `--check` is the
  ci gate, `scripts/check_docs.py` fails a tool missing any field
  above, and `scripts/test_examples.py` (`make examples`) runs every
  example.
- A reference test: a function in `tests/tools/test_reference.py`
  against numpy or a closed form, exact where the tool moves values
  and rtol 1e-6 where float32 arithmetic is involved (PLAN sect.
  5.5), plus a few hand-checkable lines in
  `src/cli/tests/tools_smoke.sh` at sizes a reader can redo. Parity
  against an installed `sf*` binary is local-only and opt-in, never
  in ci and never a committed fixture.
- A line in `docs/m8r-differences.md` wherever the tool's grammar
  or behaviour differs from its counterpart, and a pet-peeve row
  when the difference is a refusal of something the reference
  quietly accepted.

Float-only is the convention for compute tools: say "run dd first"
rather than converting on the fly. Complex data exists
(`native_complex`, `gb_read_complex`, `gb_write_complex`) and the
FFT tools are its first real producers and consumers; `attr` and
`disfil` already handle it.

## 3. The verification battery

Run before claiming anything works. All local, a few minutes,
except the last block:

```sh
make test WERROR=1              # c suites + smoke
make asan                       # same, sanitized (workstation or ci)
make golden                     # gbin vs committed baselines
make reference                  # every compute tool vs numpy
make wrappers                   # the generated python wrappers
make examples                   # every manual example runs and prints what it says
make checkdocs                  # every tool documented: inputs, examples, params
make checkheaders               # every file's header present, months true to git
make realtool flowcli flowpipe flowmap flowres flowslurm flowrecover
make adversarial
python3 -B tests/flow/run_scenarios.py
python3 -B tests/flow/run_scenarios.py --jobs 2
python3 -B tests/flow/run_scenarios.py --engine mutant-never   # must fail
python3 -B tests/flow/run_scenarios.py --engine mutant-always  # must fail
python3 -B tests/flow/run_adversarial.py --engine mutant-never # must fail
python3 -B tests/flow/bench.py
python3 -B scripts/check_build_lists.py
python3 -B scripts/codegen.py --check
python3 -B scripts/check_provenance.py
python3 -B scripts/check_no_m8r.py
python3 -B scripts/check_hardcoded_name.py
GB_SLURM_PARTITION=geop GB_SLURM_ACCOUNT=2506251314 \
python3 -B tests/flow/test_slurm_real.py --build build-make \
    --workdir /beegfs/scratch/$USER/gb-real       # a real queue
make crosscheck CORPUS=~/dispersion_picker      # workstation-only
make corpus     CORPUS=~/dispersion_picker      # workstation-only
make properties                                 # needs hypothesis
cmake -B build && cmake --build build && ctest --test-dir build
python3 -B scripts/parity_in.py ~/dispersion_picker \
    --gbin "$PWD/build-make/gbin" --sfin ~/CODE/RSF4.2/bin/sfin
```

The parity criterion is `fields agree: 54`; byte identity is
reported, not required, since ADR 0006's amendment (phase 1 review
§8.6). The playground at `~/gabbro_tests` (its own repository,
`aaronjgirard/gabbro_tests`) is the user-experience battery:
`bash run_all.sh` ends in a novice table whose surprises are
findings, and its 04 scripts exercise the real queue.

Two machines, two toolchains: gcc 11 on Wendian, clang on the mac
with make 3.81 and bash 3.2. The first mac run after the phase 4
work found four portability slips in a row (a `#` inside
`$(shell)`, a `case` inside `$( )`, unrecorded executable bits, a
test writing a named output with no `GB_DATAPATH`). Run the battery
on both before a gate, and push and watch ci (`gh run watch` from
the mac; Wendian has no `gh`).

## 4. Rules this project enforces, learned the hard way

Everything in the phase 4 handoff's sect. 4 still binds (fold the
binary into every digest, tighten classification on structure
only, nothing non-deterministic in an output's bytes, `gb plan`
never writes a file, a user mistake costs time or a clear error and
never a stale result), and the phase 2 handoff's before it
(mutation-test every check, exact comparisons for parsed tokens,
`--describe` is a contract, `make test` needs only c99 and make,
generated files are never hand-edited, cleanroom, DCO sign-off, no
Claude attribution, the HISTORY.md hook). Phase 5 adds:

- **Numbers go through the formatter.** Anything a tool writes or
  prints goes through `gb_fmt_double` or `gb_fmt_float`, never
  `%g` or `%e`; a derived axis value goes through `gb_snap` first.
  `test_fmt` asserts no token carries an `e`; the smoke suite pins
  displays. A tool that prints `%g` is a regression.
- **An int is digits; a float reads anything.** The parser refuses
  `n1=1e2`; a float parameter takes `1e-3` and the header gets
  `0.001`. Do not add per-tool parsing that relaxes or duplicates
  this.
- **No FFTW, anywhere, ever.** PocketFFT (BSD-3) is the approved
  CPU FFT in `docs/design/dependency-policy.md`. It is vendored
  under `third_party/pocketfft/` with its upstream headers kept
  byte for byte and a `MANIFEST.toml` beside them (the form
  `scripts/check_provenance.py` exempts), an entry in
  `PROVENANCE.md`, and any gabbro file that wraps it carries the
  `Provenance: derived from ..., see third_party/pocketfft/MANIFEST.toml`
  header form of `CLEANROOM.md` sect. 3. The phase's exit condition
  is a ci gate that no linked library resolves to `libfftw3`,
  `libgsl`, or `libreadline` (PLAN sect. 7.4 item 4). Build that
  gate with the first FFT tool, not at the end.
- **Algorithms come from the literature, never from `sf*` source.**
  `CLEANROOM.md` sect. 3.1 is absolute: running an installed
  Madagascar binary on your own data to compare is fact-finding;
  reading its source, its selfdoc prose, or its SCons machinery is
  prohibited. NMO, Radon, plane-wave destruction, and Stolt all
  have published derivations (PLAN sect. 3.2 lists the permitted
  sources); cite the one used in the tool's `references`.
- **Refuse before writing.** A selection outside the input, a
  shape mismatch, a parameter that cannot be honoured, or an output
  that names an input is an error before the output exists, never
  a corrupt file after. The Tier 1 tools set the pattern; the
  novice table in the playground is where a lapse shows.
- **A tool without an executable example does not merge.** The
  example is the manual's proof: it makes its own input, prints a
  line, and ci runs it (`make examples`). A refusal makes a good
  second example (`refuses = true`). A tool's `[[input]]` blocks
  say what it reads; a user who has to guess the format or the
  count has found a bug in the manual.
- **Name nothing after a subcommand** (`plan why run clean status
  cancel resources lineage orphans list doc find`); codegen refuses
  and the check is mutation-tested.

## 5. Suggested order of work

1. **PocketFFT, vendored, and the link-map gate.** The single-file
   C form, its provenance and dependency-policy entries, and the ci
   step that fails on `libfftw3` in `nm` output. Benchmark it
   against the sizes in the risk register (PLAN sect. 10) while it
   is fresh; VkFFT and MKL are the fallbacks if it disappoints.
2. **`fft1`**, the first complex producer: real-to-complex along
   axis 1 with the inverse, the derived frequency axis snapped
   (`d1 = 1/(n1 d1)`), `o1` per the chosen convention, and
   `--describe` stating the sign and normalization. Its reference
   is `numpy.fft`. Then **`fft3`**.
3. **The time-domain family**, one commit each, each a numpy
   one-liner to check against: `taper`, `agc`, `gain`, `clip`,
   `threshold` (`soft`/`hard`), `mutter`, `resamp`, `stretch`,
   `ricker`/`wavelet`, `convolve`, `correlate`, `histogram`,
   `quantile`.
4. **The spectral family** on top of `fft1`: `bandpass`, `filter`,
   `envelope`/`hilbert`, `pef`/`deco` (deconvolution).
5. **Velocity and imaging**: `nmo`, `inmo`, `velan`/`vscan`, `dix`,
   `radon`/`slant`, `stolt`, `phaseshift`/`gazdag`,
   `kirchhoff`/`kirmig`. Each against a closed form (a hyperbola,
   a point diffractor) at sizes the smoke suite can hold.
6. **Dip**: `dip`, `pwd`, `pwsmooth`, from the published
   plane-wave destruction derivation.
7. **`--cas`** when a flow needs it, and **pet-peeve 18** (the
   submitter consults the queue state `gb status` already reads)
   when someone resubmits by accident; neither blocks a tool.

The exit condition is forty Tier 2 tools with independent
references and no FFTW in the link map, ci-enforced. The count is
the plan's; the gate will read the references harder than the
count.

Known debt, do not fix unprompted: per-tool `_params.h` typed
parsers stay deferred (no consumer yet); `gb orphans` calls a
beside-layout binary under the mirror root an orphan of a header at
`/`, accepted because nobody works there; pet-peeve 19 waits on
users; `gbattr`'s text summary stops at float32 digits by ruling,
`--json` carries the double, and swapping one helper reverses it.

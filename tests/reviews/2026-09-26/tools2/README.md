# Sub-review B2: core tools (second half), codegen, and the tool contract

Updated 2026-09-26 02:19 MDT

Worktree `<gabbro root>` at `origin/main`, built with
`make -j1` (gcc 13, OpenMP, zero warnings). No Madagascar source,
selfdoc, wiki or binary was consulted. Scratch edits for U15 and U16
were made in `tools/` and reverted with `git checkout -- .` and
`git clean -fd tools src docs/tools python completions`; `git status`
shows only the untracked `build.log` the build command wrote.

Scripts, all under `, each taking `--build <dir>` or
`--root <dir>` (defaults to the worktree) and exiting 1 while the
defect is present:

| script | what it sweeps |
|---|---|
| `sweep.py` | items 1 to 4 over the 34 tools: hostile headers (24 cases, file and pipe), broken pipes, output layouts, parameter boundaries; `--section`, `--tools` |
| `contract_audit.py` | item 6(a) to 6(f) over all 67 tool.toml files, every example run and probed |
| `codegen_scratch.py` | items 6(e), 6(g), 6(h) with scratch tools, reverted |
| `u01_*.py` to `u22_*.py` | one per finding below |

Counts: 22 VERIFIED (U1 to U22), 3 SUSPECTED (U23 to U25). Nothing
triaged in `docs/design/critic-review-2026-09-25.md` is repeated;
where a finding extends one (U9 extends 4.8, U10 extends 4.2, U11
extends 4.9) the extension is what is new.

## Findings

### U1. nmo, velan, resamp, stretch, slant: a nan or inf axis value in the header segfaults (VERIFIED)

`tools/nmo/main.c:222-229` (`p = (t - o)/d; k = (int)p; src[k]`),
`tools/velan/main.c:180-189`, `tools/resamp/main.c:168-178`,
`tools/stretch/main.c:63-74` (`interp`), `tools/slant/main.c:238-247`
and `:264-273`. Each guards `p > n1-1` and `p < 0` and lets a NaN
through both (every comparison with NaN is false), then converts it
with `(int)` (INT_MIN on x86) and indexes. The header value comes from
`o1`, `d1`, `o2` or `d2`, and `gbput o1=nan` writes it (4.10 noted the
parser accepts `nan`; this is where it lands). Script
`u01_nan_axis_crash.py`:

    nmo      o1=nan  SIGSEGV
    nmo      o2=nan  SIGSEGV
    velan    o1=inf  SIGSEGV
    resamp   o1=nan  SIGSEGV
    stretch  d1=inf  SIGSEGV
    slant    o2=nan  SIGSEGV

`d1=inf` reaches the same path through `0 * inf = nan` at the first
sample (`nmo/main.c:211`). Consequence: any upstream tool or foreign
header with a non-finite axis kills five tools with a signal instead
of a refusal, and the flow engine sees a crash where it expects a
message. Fix: refuse a non-finite `o` or `d` on the axes the tool
interpolates along, once, next to the `d1 > 0` checks each already has.

### U2. offgather, pickpanel, rotate, scale: an axis of length zero divides before the size guard (VERIFIED)

`tools/offgather/main.c:124` (`nblk = size / (nlag*nr*nm)`),
`tools/pickpanel/main.c:180` (`npan = total / (nk*nv)`),
`tools/rotate/main.c:92` (`gbcli_int(...) % n[ax]`),
`tools/scale/main.c:156,167` (`nblocks = size / block`). Each runs
before the `total <= 0` refusal the other whole-cube tools put first
(rotate's is at `:98`, six lines too late). Script
`u02_zero_axis_sigfpe.py`:

    offgather  n1,n2,n3=(0, 2, 2) recs=recs.rsf doff=100 SIGFPE   output left: False
    pickpanel  n1,n2,n3=(0, 3, 1)                        SIGFPE   output left: False
    rotate     n1,n2,n3=(0, 3, 1) rot1=1                 SIGFPE   output left: False
    rotate     n1,n2,n3=(3, 0, 1) rot1=1                 SIGFPE   output left: False
    scale      n1,n2,n3=(0, 3, 1) axis=1                 SIGFPE   output left: True

Consequence: an empty dataset (a legal header, `n1=0`) crashes four
tools, and scale has already created the output, so a 0-byte header
is left behind. Fix: move the `gb_size(in) <= 0` refusal above the
first division in each, before `gb_open_write` in scale.

### U3. winselect, stretch, slant, velan, resamp: a parameter at its boundary indexes memory (VERIFIED)

`tools/winselect/main.c:91-98` (`percentile`: `lo = (int)floor(pos)`
with `pos = nan`, then `sorted[lo]`), `tools/stretch/main.c:190-214`
(`power=1e300` makes `ds = (inf - inf)/n = nan`, then `interp`),
`tools/slant/main.c:230-243` (`p0=nan`), `tools/velan/main.c:178-186`
(`dv=inf`), `tools/velan/main.c:204-205` (`hi = i + rect - 1`
overflows int for `rect=2147483647`, goes negative, `pfx[hi + 1]`
reads below the array), `tools/resamp/main.c:114-120` (`o1=nan`
passes both range tests). All are values `gbcli_parse` accepts as
floats or ints. Script `u03_nan_param_crash.py`:

    winselect keep=nan       SIGSEGV
    stretch power=1e300      SIGSEGV
    slant p0=nan             SIGSEGV
    velan dv=inf             SIGSEGV
    velan rect=2147483647    SIGSEGV
    resamp o1=nan            SIGSEGV
    quantile pct=nan         rc=0     0:           nan

(`quantile pct=nan` wraps `data[INT64_MIN]` back onto `data[0]` and
writes `nan` with exit 0, silent rather than fatal.) Consequence: the
"every CLI value is type-checked before a tool runs" guarantee
(review sect. 8) stops at the type; a typed value the tool cannot use
reaches its arithmetic. Fix: `gbcli_float` callers that index with
the value refuse non-finite input (one `isfinite` in a shared helper
would cover all), and velan clamps `rect` to `n1`.

### U4. spike, math, pad: an output shape whose product overflows int64 is written, exit 0 (VERIFIED)

`tools/spike/main.c:187-188`, `tools/math/main.c:278-279`,
`tools/pad/main.c:167-168` multiply `n2..n9` (or `nout[2..9]`) into an
`int64_t` with no check; the library's `product()` (`file.c:322-336`)
refuses overflow on read but the writers never ask it. When the
product wraps to zero the trace loop runs zero times and `gb_close`
flushes the header; when it wraps positive the tool writes until the
disk is full (the parameter sweep's `H` cells for `n2=2147483647`).
Script `u04_shape_overflow.py`:

    spike  rc=0 output 348 bytes; gbattr: attr: binary '(inline)' holds 0 bytes, header declares -4
    math   rc=0 output 356 bytes; gbattr: attr: binary '(inline)' holds 0 bytes, header declares -4
    pad    rc=0 output 392 bytes; gbattr: attr: binary '(inline)' holds 0 bytes, header declares -4

(`gbspike n1=1 n2=65536 n3=65536 n4=65536 n5=65536`.) Consequence: a
generator can write a file no gabbro reader will open and report
success. Fix: compute the output shape with the same overflow-checked
product the reader uses (`gb_size` on the write handle after
`gb_axis_set`, or a shared `gb_shape_product`) and refuse before
`gb_open_write`.

### U5. window: squeeze drops an axis of length zero, the header declares elements it does not hold (VERIFIED)

`tools/window/main.c:209-233`: the squeeze emits axes with `n > 1`,
then axes with `n == 1`; an input axis with `n = 0` (a legal empty
dataset) matches neither and vanishes. Script `u05_window_zero_axis.py`:

    window rc=0; output header n1=2 n2=2 n3=2 declares 8 elements, binary holds 0 bytes

(input `n1=8 n2=0 n3=2`, `gbwindow f1=1 n1=2`.) Consequence: exit 0
with a header the reader refuses (`holds 0 bytes, header declares
32`). Fix: treat `n == 0` like `n == 1` in the squeeze (keep it, at
the back), or refuse an empty axis up front like the whole-cube tools.

### U6. stack over an empty axis writes uninitialised memory (VERIFIED)

`tools/stack/main.c:146-169`: with `na = 0` the accumulate loop never
runs, `acc[]` (`malloc`, `:138`) is never assigned, and `:173` divides
it by zero. Script `u06_stack_zero_axis.py`:

    stack axis=2 on n1=3 n2=0: rc=0; disfil prints: 0:           inf          inf          nan

Consequence: whatever the allocator hands out becomes the "mean" of
nothing, declared as one sample, exit 0. Fix: refuse `na == 0` (or
write zeros) before opening the output.

### U7. window: min= and max= are silently ignored on an axis with d = 0 (VERIFIED)

`src/cli/gbcli.c:367` and `:397`: `else if (in.d != 0.0)` guards the
coordinate branch, so on `d1=0` the bound is never consulted and the
whole axis is kept; the description promises "A window that selects
nothing ... is refused before the output exists". Script
`u07_window_minmax_d0.py`:

    window min1=5 on an axis with d1=0: rc=0, output n1=5
    window max1=-1 on an axis with d1=0: rc=0, output n1=5

Consequence: a coordinate window on a degenerate axis is a silent
no-op. Fix: refuse `min`/`max` on an axis with `d == 0` ("axis 1 has
no spacing to select by; use f1= and n1="). The same helper serves
`cut`.

### U8. smooth: a rect much wider than the axis never returns (VERIFIED)

`tools/smooth/main.c:37-44` (`reflect`) folds an overhanging index one
axis length at a time, so each of the `2r-1` lags of each sample costs
`O(r/n)`: `rect1=1000000` on five samples is about 1e12 steps. Script
`u08_smooth_rect_hang.py`:

    smooth rect1=1000000 on n1=5: timed out after 10 s

Consequence: a typo in `rect` is a hang, not a refusal, on any small
axis. Fix: `reflect` by modular arithmetic (period `2n`), or clamp
`rect` to `n` with a note, since a triangle wider than the axis is a
constant anyway.

### U9. A refusal after the output exists leaves it behind, on three routes (VERIFIED)

Nothing unlinks: `grep unlink src tools` finds only winselect's scratch
file (`tools/winselect/main.c:68`). Route 1: `gb_open_write` creates
the header file (`file.c:1218`) and the tool then refuses inside
`gb_copy_meta` (`gb_axis_set`, `file.c:257`, on a negative `n` that a
pipe cannot be guarded against): mask, math, noise, pad, scale, spray,
stack leave a 0-byte header. Route 2: "the input ended early" after
rows were written (math, pad, psd, spray, stack, transp, window in the
sweep's `trunc`/`emptybin`/`n70000^2` pipe columns). Route 3: a side
output that cannot be created is opened after the main output is
complete (`tools/pickpanel/main.c:255`, `winselect/main.c:421`,
`offgather/main.c:284,312`). Script `u09_partial_output_left.py`:

    mask n1<0              rc=1 output left: 0 bytes  mask: axis 1 has negative n -8
    stack n1<0             rc=1 output left: 0 bytes  stack: axis 1 has negative n -8
    pad trunc              rc=1 output left: 139 bytes  pad: the input ended early
    window trunc           rc=1 output left: 117 bytes  window: the input ended early
    pickpanel qout=""      rc=1 output left: 140 bytes  pickpanel: cannot create ''
    winselect keepout=""   rc=1 output left: 247 bytes  winselect: cannot create ''

4.8 covers a write failure; these are refusals. Consequence: the
promise of `getting-started.md` ("an error before any output exists")
holds for parameter errors and not for input errors, and a flow that
keys on exit status is fine but a shell user finds a plausible file.
Fix: `gb_close` on a handle whose owner reports failure unlinks the
header (and a split binary); a `gb_discard(f)` called from the `done:`
label when `rc != 0` is one line per tool. Route 3 also wants the side
paths checked (`fopen` then close, or simply non-empty) before the
main output opens.

### U10. put and scale read until zero: a short pipe is success, and every streaming tool writes more than it declares on a long one (VERIFIED)

Extends 4.2. `tools/put/main.c:185-195` and `tools/scale/main.c:138-148`
(axis=0) loop on `gb_read_floats`/`gb_read_raw` until zero and never
compare with `gb_size()`, so they join dd, cp, noise and mask. The
mirror case nobody named: when the stream holds more elements than
the header declares (an `esize=8 native_float` header over a doubled
binary, or extra bytes on a pipe), mask, noise, scale and put write
every element they read under the copied shape. Script
`u10_short_pipe_members.py`:

    put short    rc=0 output declares 64 elements, holds 16: LIES
    scale short  rc=0 output declares 64 elements, holds 16: LIES
    mask long    rc=0 output declares 16 elements, holds 64: LIES
    put long     rc=0 output declares 16 elements, holds 64: LIES
    scale long   rc=0 output declares 16 elements, holds 64: LIES

Consequence: exit 0 with a header the reader refuses. Fix: the
`clip` pattern (count elements against `gb_size()` and refuse both
short and long), or a library-level `gb_read_*` that knows the
declared count and returns an error past it.

### U11. Raw-copying tools emit a header whose esize disagrees with the bytes they copied (VERIFIED)

Extends 4.9 (C trusts `esize` over `data_format`). pad, put, reverse,
rotate, spray, transp and window move `gb_esize(in)` bytes per element
(`file.c:311-320`, the header's `esize`) but the output handle's
`esize` comes from the format (`gb_format_set`, `file.c:307`), so with
`esize=8 data_format="native_float"` over a 64*8-byte binary (which the
open guard accepts) the output holds 8 bytes per element under
`esize=4`, and with `esize=4 data_format="native_complex"` 4 bytes
under `esize=8`. Script `u11_esize_raw_copy.py`, 14 of 14 cases:

    esize=8 native_float     window   rc=0 output LIES about its size
    esize=4 native_complex   pad      rc=0 output LIES about its size
    esize=4 native_complex   transp   rc=0 output LIES about its size

Consequence: the "which side changes" ruling 4.9 awaits does not
have to wait for this: whichever wins, a copy must not carry a
different esize than it read. Fix: refuse at open when `esize` and
`gb_format_esize(fmt)` disagree (one line in `open_read_impl`, after
`:841`), which also closes the `gb_seek` route in U23.

### U12. The python header tokenizer is quadratic in the length of a prose line (VERIFIED)

`python/gabbro/io/rsf.py:80-86` (`_TOKEN`) and `:128-134`
(`parse_header`): `findall` restarts the key pattern at every
character of a line that never matches and backtracks over `\S+`, so
one long line costs `O(L^2)`. A 20 KB history line takes 3.7 s, a 1 MB
header (a thousand 1 KB lines, under `GB_HDR_MAX`) 10 s; the C reader
takes none. pickdisp, raytomo and wiggle (the sweep's `H` cells at
`hdr<max`) inherit it, and a C tool stamps any long `result=` or
`rows=` into one line. Script `u12_python_header_quadratic.py`:

    one prose line of   5000 chars: python rsf.open   0.24 s, C gbattr 0.00 s
    one prose line of  10000 chars: python rsf.open   0.97 s, C gbattr 0.00 s
    one prose line of  20000 chars: python rsf.open   3.72 s, C gbattr 0.00 s
    doubling the line multiplies the python time by 3.8: quadratic

Consequence: a header a C tool wrote in a millisecond can hold a
python tool (and the flow engine's header reads) for minutes. Fix:
anchor the scan to whitespace boundaries (`(?:^|\s)` before the key
and a possessive or atomic `\S+`), or tokenize by `split()` first and
match each token.

### U13. pickdisp and raytomo do not parse the `--key value` grammar the C front end accepts for them (VERIFIED)

`src/cli/gbcli.c:115-137` validates both grammars and
`gbcli_python_tool` (`:932-964`) execs the original argv; pickdisp's
`parse_args` (`python/gabbro/passive/pickdisp.py:61-77`) and
raytomo's (`raytomo.py:59-75`) bind only `key=value` and push anything
else as a positional file. `plot/cli.py:55-84` handles `--name value`,
so the three plot tools do. Script `u13_python_grammar.py`:

    pickdisp --fmin=1    rc=1 pickdisp: one correlation volume; got 2
    pickdisp --fmin 1    rc=1 pickdisp: one correlation volume; got 3
    raytomo --nx 2       rc=1 raytomo: one curve file; got 3
    window --n1 2        rc=0 ok

Consequence: a grammar `--help` advertises fails with a message about
file counts. Fix: share `plot/cli.py`'s `parse_args` (it needs only
the VALUE and BOOL sets, which `--describe` can supply) with the
passive tools.

### U14. `%g` in 28 messages of 11 tools, against the phase-5 rule; offgather prints its derived default at six digits (VERIFIED)

`docs/phase-5-handoff.md:166-169`: "Anything a tool writes or prints
goes through gb_fmt_double ... never %g or %e ... A tool that prints
%g is a regression." `tools/mutter/main.c:101`, `nmo:91,97,132,171`,
`offgather:165`, `pickpanel:136,141`, `psd:147`, `quantile:98`,
`resamp:78,116-117,129-130`, `threshold:93`, `velan:131`,
`wavelet:119,137,142-143,171-172`, `winselect:171,176,365-366`,
`src/cli/gbutil.c:210`. Script `u14_exponent_messages.py`:

    wavelet prints: wavelet: freq=1e+07 is at or past the Nyquist 1/(2 d1) = 5e+06
    offgather says: offgather: doff=123.457, the 10th percentile of the pair distances | header: d3=123.456787109375

Consequence: the offgather case is the one that costs something: the
default `doff` is "said on stderr" so it can be reused, and a user who
types the printed `doff=123.457` gets different bins from the run that
printed it. Fix: `gb_fmt_double` into a buffer in each message (the
project's own rule), and offgather prints the snapped value it stored.

### U15. codegen's reserved-name rule misses `lineage` and `orphans`, which the launcher dispatches as verbs (VERIFIED)

`scripts/codegen.py:100-101` (`RESERVED`, ten names);
`src/cli/main.c:123-125` (`flow_verbs`, including `lineage` and
`orphans`) and `:241-244` (verbs win before tool lookup). Script
`u15_codegen_reserved.py` (scratch tools, reverted):

    tool named lineage : launcher verb True  codegen ACCEPTS the name
    tool named orphans : launcher verb True  codegen ACCEPTS the name
    tool named status  : launcher verb True  codegen refuses the name

Consequence: a tool named `lineage` would build, appear in `gb list`,
and never run through `gb lineage`. Fix: derive `RESERVED` from
`main.c`'s table (or generate the table from one list), and let the
completion's verb list (`codegen.py:639`) come from the same place.

### U16. codegen checks nothing about a parameter's name or default (VERIFIED)

`scripts/codegen.py:80-92` (`load_params`) tests presence and the type
set only. A name the CLI grammar can never bind (`max-lag`;
`gbcli.c:150-156` admits `[A-Za-z_][A-Za-z0-9_]*`) is written into the
python wrapper (`:597-598`) and the completion; a name declared twice
is accepted (`gb_param_find` returns the first, the second is dead
help text); a default written as a toml number reaches `cstr`
(`:259`) as an int. Script `u16_codegen_param_names.py` (scratch,
reverted):

    name max-lag: codegen rc=0; wrapper compiles: False; SyntaxError: invalid syntax
    n1 declared twice: codegen ACCEPTS it
    default = 5 (a toml number): TRACEBACK: AttributeError: 'int' object has no attribute 'replace'

Consequence: `codegen --check` is green on a registry the CLI cannot
serve, and a broken wrapper is committed as generated. Fix: in
`load_params`, `re.fullmatch(r'[A-Za-z_]\w*', name)`, a duplicate
check, `isinstance(default, str)`, and a check that a default parses
as its type when it is not prose.

### U17. Six parameter docs hold a `|` and the generated markdown tables break (VERIFIED)

`scripts/codegen.py:495-497` writes each doc into a table cell
unescaped. Script `u17_docs_table_pipe.py`:

    docs/tools/mutter.md:37 has 6 cells: | `x0=` | float | 0 | the offset the line is centred on; the line uses |x - x0|
    docs/tools/threshold.md:31 has 6 cells: | `value=` | float | none | the threshold; |x| below it goes to zero. ...
    (also dip.md:43, dispersion.md:77, gain.md:34, quantile.md:34)

Consequence: the committed manuals render those rows with the doc
split across phantom columns. Fix: `doc.replace('|', '\\|')` in
`gen_doc_md` (and in the inputs table).

### U18. The example gate passes wrong commands today, not only in principle (VERIFIED)

Sect. 5 of the first review showed the echo trick; `contract_audit.py`
mutates each example's own first numeric parameter and 17 of 57 still
pass, because `test_examples.py:84-89` matches an unanchored substring
of a `disfil` line. The nmo example's expect is the untouched
zero-offset trace, so it passes with the velocity doubled; three
expects are one character (`'4'`, `'6'`); four examples (cp,
offgather, pickdisp, raytomo) put a `;` before a last command that is
not the tool, so the tool's own exit status is never checked. Script
`u18_example_gate.py`:

    nmo        PASSES the gate with: ... | gbnmo v=2 | gbdisfil
    mask       PASSES the gate with: gbspike n1=5 k1=3 mag=5 | gbmask min=2 | gbdisfil
    spike      PASSES the gate with: gbspike n1=6 k1=2 mag=3 | gbdisfil
    winselect  PASSES the gate with: ... | gbwinselect keep=51 | gbdisfil
    velan      PASSES the gate with: ... gbvelan v0=0.5 dv=0.5 nv=3 rect=1 | ...
    spike      PASSES the gate with: gbspike n1=14 | gbattr want=total
    cp         PASSES the gate with: gbspike n1=4 pack=y > a.rsf; gbcp a.rsf b.rsf; false; gbin b.rsf

Consequence: "every example runs in ci and prints what it says"
(`CONTRIBUTING.md` sect. 3) is true, and it is a weaker claim than it
reads: a regression in nmo's moveout would not fail its example. Fix:
match `expect` against whole lines (or `^...$` with the `disfil`
prefix), require the tool under test in the last pipeline (or
`set -o pipefail` under `bash -c`), and have `check_docs` refuse an
expect shorter than, say, eight characters.

### U19. The generated wrappers check names, not types, and refuse the universal options (VERIFIED)

`python/gabbro/tools/__init__.py:1-9` says each function "checks its
keyword arguments against the tool's declared parameters"; `_pack`
(`scripts/codegen.py:570-578`) converts bools and passes everything
else through, and the signatures carry only the tool's own params.
Script `u19_wrapper_types.py`:

    window(n1=1.5)   int       -> {'n1': 1.5}  passed through unchecked
    noise(rep='maybe') bool    -> {'rep': 'maybe'}  passed through unchecked
    noise(seed=True) int       -> {'seed': 'y'}  passed through unchecked
    window(pack=True)          TypeError: the wrapper does not know the universal option

Consequence: a plan-time typo in a value is caught at hour six by the
binary, which is what the wrappers exist to prevent, and `pack=` (the
one knob the flow engine is told every tool honours,
`gabbro-tool-1.md:49-50`) cannot be passed through them. Fix: generate
`int()`/`float()` coercion and a `y/n/True/False` bool check from the
toml type, and append the universal params to every signature.

### U20. pickdisp and raytomo stamp `pack:y` into the history line; the C tools do not (VERIFIED)

`src/cli/gbcli.c:600-606` skips input, output, out, pack and binary
("none of them is a parameter of the computation");
`python/gabbro/passive/pickdisp.py:98-108` and raytomo's `stamp` skip
only the first three. Script `u20_python_stamp_pack.py`:

    # pickdisp 0.0.0 recs:recs.rsf ref:ref.rsf fmin:1 fmax:6 vmin:500 vmax:2000 df:1 pack:y < c.rsf
    # spike 0.0.0 n1:401 n2:2 n3:2 nsp:1 k1:301 k2:2 k3:1 d1:0.01 o1:-2

Consequence: the same computation writes different header bytes by
layout, against the spec's "identical commands write identical
bytes" (`rsf-v1.md:302-305`). Fix: the same skip list in the python
`stamp`.

### U21. A third positional is silently ignored, and a parameter given twice binds the last with no word (VERIFIED)

`src/cli/gbcli.c:494-500`: output is positional 1, nothing reads or
counts positional 2. `src/libgb/dict.c:268-273`: a repeated key
replaces; `docs/specs/gabbro-tool-1.md` says nothing about repeats.
Script `u21_cli_grammar_gaps.py`:

    gbmask min=0 s.rsf o.rsf never_read.rsf: rc=0
    gbwindow n1=2 n1=3: rc=0 output n1=3

Consequence: `gbmask min=0 in.rsf out.rsf typo.rsf` and
`gbwindow n1=2 ... n1=3` both do something other than what was typed,
silently. Fix: refuse `npos > 2` in the single-input tools (a helper
`gbcli_expect_pos(a, n)`), and either refuse a repeated key in
`gbcli_parse` or state last-wins in the contract.

### U22. Sentences in five descriptions the code does not keep (VERIFIED)

Script `u22_parity.py`:

- stretch (`tool.toml` description, `main.c:261-278`): "A spectrum-less
  inverse ... needs rule=, power=, and n1= said again": only `n1=` is
  required; rule and power silently take `pow` and `2`.
- math (`main.c:325`): "x1..x9 the coordinates": `x5` on a 2-D frame
  is silently 0 (`gbmath result="x5+7"` prints 7 everywhere).
- threshold (`main.c:92-102`): "value=0 changes nothing under either
  mode and is refused": `value=nan` changes nothing and passes.
- scale (`main.c:90`): `rscale=` is "same as dscale"; given together,
  dscale wins with no word.
- psd (`main.c:146,205`): "A d1 of zero or less is refused": `d1=inf`
  passes and the output frequency axis is written with `d1=0`.

Also by reading, not scripted: mutter, nmo, pwd, pwsmooth, quantile,
sort, taper, threshold, velan, slant, resamp, stretch hold the whole
input (two to three copies for nmo, pwd, pwsmooth, velan) and none of
their descriptions says so, while `CONTRIBUTING.md` sect. 3 asks for
"what it holds in memory" and reverse and rotate do say it. The
`[[input]]` blocks match the code everywhere (counts and formats);
math's second input "float, the shape of the input" is enforced at
`main.c:225-242`. Consequence: small each; the stretch one is the
kind a user acts on. Fix: enforce or reword, one line each.

### U23. winselect's second pass seeks by the trusted esize and would copy the wrong windows (SUSPECTED)

`tools/winselect/main.c:399` (`gb_seek(in, idx*per, ...)`) and
`src/libgb/file.c:1585,1601` (`esize = gb_esize(f)`, the header's
value) with `gb_read_floats` reading 4 bytes per element: on a file
input whose header says `esize=8 data_format="native_float"` (which
the open guard accepts when the binary is `n*8` bytes) every seek
lands twice as far as the window it names. Not run: it needs the U11
header, and U11's fix (refuse the disagreement at open) removes it.
Fix: the same one line as U11.

### U24. check_docs.py claims a check its code lacks (SUSPECTED, by reading)

`scripts/check_docs.py:30-32`: "a description that still mentions the
reference package by name ... fails too"; `:79-83` tests only the
hardcoded cli prefix. Whether `check_no_m8r.py` covers `tools/` is a
separate gate; this file's own docstring is the claim. Fix: add the
regex or drop the sentence.

### U25. Unbounded requests hang or fill the disk rather than being refused (SUSPECTED, observed as timeouts, not analysed)

The parameter sweep's `H` cells: `spike n1..n9=2147483647`,
`spray n=2147483647`, `pad n2out=2147483647`, `wavelet n1=2147483647`,
`smooth repeat=2147483647`, `pickdisp pad=2147483647`, `nstep=2147483647`,
`mute=1e300`. Each is a legal request for 2^31 of something; none is
checked against `mem=` or anything else. Recorded, not claimed as a
defect; U4 is the case where the same request produces a wrong file.

## The sweep, tool by hostile case

`sweep.py --section hostile`; each cell is file then pipe. `.` exit 0
and the output consistent (header bytes equal the binary), `r` clean
refusal (nonzero, no output), `W` refused after the output existed,
`C` crash (signal), `H` hang (10 s), `S` exit 0 with an output whose
header lies. Inputs: `n1=8 n2=4 n3=2` float (offgather `n3=4`,
pickdisp and raytomo their examples' shapes); every case is the
canonical header with one change, both as `h.rsf` plus `h.rsf@` and
as a packed stream on stdin. The two generators (spike, wavelet) take
no input and are absent.

    tool           n1=0     n2=0     n1<0     d1<0     d1=0   o1=nan   o1=inf   d1=inf   es8flt es8flt2x   es4cpx  esize=0    nofmt   badfmt  hdr<max  hdr>max    trunc emptybin emptyhdr   inmiss n70000^2    5axis   o2=nan   d2=inf
    mask             ..       ..       rW       ..       ..       ..       ..       ..       r.       SS       rr       ..       ..       rr       ..       rr       rS       rS       rr       rr       rS       ..       ..       ..
    math             ..       ..       rW       ..       ..       ..       ..       ..       r.       ..       rr       ..       ..       rr       ..       rr       rW       rW       rr       rr       rW       ..       ..       ..
    mutter           rr       rr       rr       ..       ..       ..       ..       ..       r.       ..       rr       ..       ..       rr       ..       rr       rr       rr       rr       rr       rr       ..       ..       ..
    nmo              rr       rr       rr       rr       rr       CC       CC       CC       r.       ..       rr       ..       ..       rr       ..       rr       rr       rr       rr       rr       rr       ..       CC       CC
    noise            ..       ..       rW       ..       ..       ..       ..       ..       r.       SS       rr       ..       ..       rr       ..       rr       rS       rS       rr       rr       rS       ..       ..       ..
    offgather        CC       rr       rr       ..       ..       ..       ..       ..       r.       ..       rr       ..       ..       rr       ..       rr       rr       rr       rr       rr       rr       ..       ..       ..
    pad              ..       ..       rW       ..       ..       ..       ..       ..       rW       SS       SS       ..       ..       rr       ..       rr       rW       rW       rr       rr       rW       ..       ..       ..
    pickdisp         rr       rr       rr       rr       rr       rr       rr       rr       rr       rr       rr       rr       rr       rr       HH       HH       rr       rr       rr       rr       rr       rr       rr       rr
    pickpanel        CC       rr       rr       ..       ..       ..       ..       ..       r.       ..       rr       ..       ..       rr       ..       rr       rr       rr       rr       rr       rr       ..       rr       rr
    psd              rr       rr       rr       rr       rr       ..       ..       ..       r.       ..       rr       ..       ..       rr       ..       rr       rW       rW       rr       rr       rW       ..       ..       ..
    put              ..       ..       rr       ..       ..       ..       ..       ..       r.       SS       SS       ..       ..       rr       ..       rr       rS       rS       rr       rr       rS       ..       ..       ..
    pwd              rr       rr       rr       ..       ..       ..       ..       ..       r.       ..       rr       ..       ..       rr       ..       rr       rr       rr       rr       rr       rr       ..       ..       ..
    pwsmooth         rr       rr       rr       ..       ..       ..       ..       ..       r.       ..       rr       ..       ..       rr       ..       rr       rr       rr       rr       rr       rr       ..       ..       ..
    quantile         rr       rr       rr       ..       ..       ..       ..       ..       r.       ..       rr       ..       ..       rr       ..       rr       rr       rr       rr       rr       rr       ..       ..       ..
    raytomo          rr       rr       rr       ..       ..       ..       ..       ..       ..       ..       rr       ..       ..       rr       HH       HH       ..       rr       rr       rr       rr       ..       ..       ..
    resamp           rr       rr       rr       rr       rr       CC       CC       ..       r.       ..       rr       ..       ..       rr       ..       rr       rr       rr       rr       rr       rr       ..       ..       ..
    reverse          rr       rr       rr       ..       ..       ..       ..       ..       rr       SS       SS       ..       ..       rr       ..       rr       rr       rr       rr       rr       rr       ..       ..       ..
    rotate           CC       CC       rr       ..       ..       ..       ..       ..       rr       SS       SS       ..       ..       rr       ..       rr       rr       rr       rr       rr       rr       ..       ..       ..
    scale            ..       ..       rW       ..       ..       ..       ..       ..       r.       SS       rr       ..       ..       rr       ..       rr       rS       rS       rr       rr       rS       ..       ..       ..
    slant            rr       rr       rr       rr       rr       ..       ..       ..       r.       ..       rr       ..       ..       rr       ..       rr       rr       rr       rr       rr       rr       ..       CC       CC
    smooth           rr       rr       rr       ..       ..       ..       ..       ..       r.       ..       rr       ..       ..       rr       ..       rr       rr       rr       rr       rr       rr       ..       ..       ..
    sort             rr       rr       rr       ..       ..       ..       ..       ..       r.       ..       rr       ..       ..       rr       ..       rr       rr       rr       rr       rr       rr       ..       ..       ..
    spray            ..       ..       rW       ..       ..       ..       ..       ..       rW       SS       SS       ..       ..       rr       ..       rr       rW       rW       rr       rr       rW       ..       ..       ..
    stack            ..       ..       rW       ..       ..       ..       ..       ..       r.       ..       rr       ..       ..       rr       ..       rr       rW       rW       rr       rr       rW       ..       ..       ..
    stretch          rr       rr       rr       rr       rr       CC       CC       CC       r.       ..       rr       ..       ..       rr       ..       rr       rr       rr       rr       rr       rr       ..       ..       ..
    taper            rr       rr       rr       ..       ..       ..       ..       ..       r.       ..       rr       ..       ..       rr       ..       rr       rr       rr       rr       rr       rr       ..       ..       ..
    threshold        rr       rr       rr       ..       ..       ..       ..       ..       r.       ..       rr       ..       ..       rr       ..       rr       rr       rr       rr       rr       rr       ..       ..       ..
    transp           rr       rr       rr       ..       ..       ..       ..       ..       rW       SS       SS       ..       ..       rr       ..       rr       rW       rW       rr       rr       rr       ..       ..       ..
    velan            rr       rr       rr       rr       rr       CC       CC       CC       r.       ..       rr       ..       ..       rr       ..       rr       rr       rr       rr       rr       rr       ..       CC       CC
    wiggle           rr       rr       rr       rr       rr       rr       rr       rr       rr       rr       rr       rr       rr       rr       HH       HH       rr       rr       rr       rr       rr       rr       rr       rr
    window           rr       SS       rr       ..       ..       ..       ..       ..       rW       SS       SS       ..       ..       rr       ..       rr       rW       rW       rr       rr       rW       ..       ..       ..
    winselect        rr       rr       rr       ..       ..       ..       ..       ..       r.       ..       rr       ..       ..       rr       ..       rr       rr       rr       rr       rr       rr       rr       ..       ..
    

Reading the columns: `n1=0`/`n2=0` C cells are U2, the `.` cells write
a legitimately empty output except window (U5) and stack (`.` but U6);
`n1<0` pipe W is U9 route 1; `o1=nan`, `o1=inf`, `d1=inf`, `o2=nan`,
`d2=inf` C cells are U1 (the `.` cells there are tools that do not
use the axis, and mutter, which zeroes everything without a word);
`es8flt2x` and `es4cpx` S cells are U10 and U11; `hdr>max` is refused
by every C tool ("header declares no axes", the keys fall past the
cap) and `hdr<max` parsed in under a second by every C tool, the H
cells being U12; `trunc`/`emptybin`/`n70000^2` file columns are all
`r` (the open-time guard, well built), their pipe columns S (U10) or W
(U9 route 2); `esize=0`, `nofmt` and `5axis` are handled by every
tool; `inmiss` and `emptyhdr` are refused by all.

Broken pipes (`--section pipes`): every tool exits nonzero on a
downstream `head -c 100` (offgather and quantile finish before head
closes, their outputs being small); an upstream producer cut at 3000
bytes gives `r` for the whole-cube tools, `W` (a partial output left)
for math, pad, psd, spray, stack, transp, window, and `S` (exit 0, a
short output) for mask, noise, put, scale.

Layouts (`--section layouts`, 31 C tools plus both generators): pack=y
to a file, pack=n to a file under `GB_DATAPATH`, pack=y and pack=n to
stdout redirected to a file, `auto` with no `GB_DATAPATH` (a clean
refusal naming the variable), a split output read back, and an
existing target overwritten: all correct for all of them; pack=n
with no `GB_DATAPATH` refuses before anything exists.

Parameter boundaries (`--section params`, every declared param of
every tool against its default, 0, -1, 2147483647 or 1e300, 9, 1e2,
1.5, +5, ' 5', abc, '', and bools against yellow/nope/Y/1/0, plus a
repeated key and an undeclared one): every non-numeric or
wrong-typed value is refused before any output by every tool; the C
cells are U3, the W cells U9 (pad's `beg1=2147483647`, the 4.10
overflow, refuses after the output exists; empty side-output names),
the H cells U25. No toml carries a `constraint` key, so there was
nothing of that kind to check.

The contract audit (`contract_audit.py`) over all 67 tools found no
`[[param]]` that its main.c or python module never reads (6a), no
parameter read that the toml does not declare (6b; put and math are
open, and the three plot tools share one parser), and no numeric
default that differs from the C fallback where the toml gives a
number (6c; the toml "none"/"off" defaults are guarded by
`gbcli_has` everywhere except deburst `thresh=`, whose fallback 0.0
is refused two lines later). Every toml today has a multi-word doc on
every parameter (6e); `doc = "."` still passes `check_docs`
(`codegen_scratch.py`, the first review's point). `graph`, `grey` and
`wiggle` declare `out=`, which is also a universal option; harmless,
the tool's row wins in `gb_param_find`.

## Well built (one line each)

- The open-time size guard (`file.c:767-784`): every truncated,
  empty, or 32-bit-overflowing file input is refused by all 34 tools
  before any output exists, packed or split.
- The 1 MiB header cap: a header just under it parses in every C tool
  in well under a second and one byte over is a clean refusal, never a
  crash.
- The whole-cube tools (mutter, nmo, pwd, pwsmooth, quantile, resamp,
  reverse, slant, smooth, sort, stretch, taper, threshold, velan,
  pickpanel, winselect) refuse an empty input, a short pipe, and an
  axis parameter past the input's dimensionality before opening the
  output.
- `gbcli_parse`: every int, float and bool value is refused before the
  tool runs, an unknown key is refused in both grammars, and a bare
  parameter name given as a positional is caught with the right
  message; the layouts table is clean across all tools.
- math refuses an unbound name, `n1=` mixed with `input`, an unknown
  function, and non-ASCII, each with a message that names the token.
- put stays typed inside an open-parameter tool: `n1=abc`, `n1=0`, and
  the container keys are refused, and the element count is conserved.
- Derived axis values go through `gb_snap` wherever they are derived
  (psd, offgather, pad, window, reverse, stretch), so the phase-5 rule
  holds for headers even where it fails for messages (U14).
- winselect writes `rmsout=` before it can refuse, as documented, and
  refuses an axis beyond 3 with more than one index.
- nmo, pwd, pwsmooth check their side file's exact axes, not just its
  shape; offgather and pickdisp check `recs=` against the receiver
  count.
- All 136 examples pass as written; codegen refuses its ten reserved
  names, an unknown type, a bool without a default, a `[device]` table
  without cpu, and a sibling tool that shadows a core one.

## Could not assess

- The 4.6 float-to-int divergence on arm64: this host is x86-64, so
  U1 and U3 show the x86 outcome (INT_MIN) only.
- The python tools' numerics and their behaviour at 2^31 (U25): the
  parameter sweep thinned their value list to every other entry, and
  their hangs were not analysed past the timeout.
- `ascii_float` and `xdr_float` inputs to every tool: the hostile
  sweep used `native_float` headers only; the raw-copy tools' ascii
  branches were read, not run.
- The mirror layout under the user's home (`myhome`) and network
  filesystems: `GB_DATAPATH` was a scratch directory on local disk.
- OpenMP determinism of psd, scale and winselect: each ran once.
- wiggle's picture beyond its existence and non-empty size.
- Whether `esize` or `data_format` should win (4.9's pending ruling):
  U11 and U23 only show that a copy must not change the answer.

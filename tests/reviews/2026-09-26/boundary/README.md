# Second critical review, sub-reviewer D: the I/O boundary

Updated 2026-09-26 02:45 MDT

gabbro at `5d49867` (worktree `<gabbro root>`, branch `review-boundary`), gabbro-passive read only. No Madagascar source, selfdoc, wiki or binary consulted. Every VERIFIED finding has a script under ` that exits 1 while the defect is present and 0 once it is fixed (`--root`, `--build`, defaults to the worktree); the extended crosscheck is crosscheck_hostile.py` (61 cases, 22 disagree on this build). Nothing triaged in `docs/design/critic-review-2026-09-25.md` is repeated; where a finding extends a triaged one it says so.

Counts: 33 VERIFIED, 3 SUSPECTED.

---

## 1. Formats

### F1. The default SEG-Y write is IBM float and rounds fresh float32 data silently; the spec's table calls code 1 exact
VERIFIED. `python/gabbro/io/segy.py:763` (`fmt = 1` when the cube has no `segy_format=`), `segy.py:191-210` (`ieee_to_ibm` rounds to 24 fraction bits after hex alignment), `docs/specs/segy-v1.md:306` ("exact both ways"), `docs/m8r-differences.md:323-326`. Script f01_ibm_default_lossy.py`.

    default write is format 1; 2314 of 4000 float32 samples changed; stderr said so: False
    (of 100000 random float32, 57636 change on ieee->ibm->ieee, max rel err 4.77e-07)

Consequence: `gbconvert from=rsf to=segy` on any float cube that did not come from SEG-Y loses up to three low mantissa bits per sample with exit 0 and no message, while the spec table and the m8r-differences page say the format is exact. Fix: default a fresh float write to code 5 (IEEE, exact), keep code 1 only when `segy_format=1` was read or `format=1` is asked for, and change the table cell to "exact for normalized IBM words; IEEE to IBM rounds, say so on stderr".

### F2. `hdr=` naming the output cube overwrites the cube, exit 0
VERIFIED. `python/gabbro/io/convert.py:175-233` (the table is written after the cube to whatever `hdr=` names), `convert.py:574` (only `src == dst` is refused). Script f02_hdr_clobbers_cube.py`.

    exit 0; out.rsf now holds (92, 3) native_int (the cube was (8, 3) native_float)

Consequence: a typo (`hdr=line.rsf line.sgy line.rsf`) silently replaces the data with its header table. Fix: refuse when `hdr=` resolves to the input or the output path, in `main` beside the existing same-file check.

### F3. `rsf -> su` writes `dt=0` silently for `d1 >= 0.032768 s`; the file cannot be read back
VERIFIED. `convert.py:510-512` (`dt if 0 <= dt < 0x8000 else 0`), `segy.py:727` (`_minimal_headers`, the same clamp), `convert.py:465-472` (`su_to_rsf` then refuses "states no sample interval"). Script f03_su_dt_silent_zero.py`.

    d1=0.04 s wrote trace dt=0 with exit 0 and stderr ''
    SU file with dt=40000 (unsigned, as SU declares it): rc=1 convert: dt40k.su states no sample interval anywhere

Consequence: 40 ms passive data converts to an SU file with no sample interval, and an SU file written by SU itself with `dt=40000` (SU's published header declares `unsigned short dt`) is refused with a message that says the file states nothing. Sibling of the triaged ns sign: the reel's `hdt=40000` is likewise read as -25536 and refused. Fix: decode `dt`, `ns`, `hdt`, `hns` as unsigned (the ns fix alone leaves this), and refuse a `d1` that does not fit rather than writing 0.

### F4. `hdr=none` drops sub-millisecond `o1` silently
VERIFIED. `convert.py:361` and `:510` (`delrt = int(round(o1 * 1e3))`), `segy.py:719-730` (`tscal` never set). Script f04_o1_submillisecond_lost.py`.

    o1=0.0004 -> delrt=0 tscal=0 -> o1 reads back as 0.0; stderr ''
    (delrt=1234 tscal=-10 -> o1=0.1234 -> back(hdr=none) delrt=123 tscal=0)

Consequence: the time origin is rounded to whole milliseconds on every minimal-header write, against the phase 6 rule of a refusal or a recorded decision. Fix: carry the precision through `tscal` (-10, -100, -1000 as needed), or refuse an origin `delrt` cannot represent.

### F5. `rsf -> segy` accepts `d1 <= 0`, writes a rev 2 file its own reader refuses, with a wrong message
VERIFIED. `convert.py:346-357` (the `else` branch takes every value that is not `0 < h < 0x8000`, including 0 and negatives, and prints "does not fit the two-byte microsecond field"). Script f05_d1_nonpositive_unreadable.py`.

    d1=-0.002: write rc=0 (convert: d1=-0.002 s does not fit the two-byte microsecond f); read back rc=1 (states no sample interval)

Consequence: a file that nothing can read is produced with exit 0. Fix: refuse `d1 <= 0` before writing; the message should name the sign.

### F6. The reader never "says which order it settled on"
VERIFIED. `docs/specs/segy-v1.md:290-296` ("backed by `hns`/`hdt`, and the reader says which order it settled on"), `segy.py:478-509` (`_settle_endian`: no message, no `hns`/`hdt` backing; `convert.py` prints the order only under `verbose=y`). Script f06_endian_notice_absent.py`.

    little-endian file, no constant: rc=0, stderr='', order stated: False

Consequence: a byte-order guess that matters (every rev 0/1 file without the constant) leaves no trace in the run. Fix: one stderr line in `_segy_to_store` when the constant was absent, and drop "backed by hns/hdt" from the spec or implement it.

### F7. A missing zarr chunk reads as zeros, exit 0
VERIFIED. `python/gabbro/io/zarr_store.py:104-110` (open, never `nchunks_initialized`), `docs/specs/chunkstore-v1.md:51` ("values bit for bit"). Script f07_zarr_missing_chunk_silent.py`.

    one of 9 chunk files deleted: convert rc=0, stderr='', 12 samples now zero (0 before)

Consequence: a partial copy of a store, or an object-store loss, converts to an RSF file of the right shape with zeros where the chunk was. Fix: refuse in `ChunkStore.__init__` when `nchunks_initialized < nchunks` (zarr 3.1.6 exposes both), naming the chunk.

### F8. A zarr group, or an attribute value that is not a string, ends in a traceback
VERIFIED. `zarr_store.py:103-106` (only `FileNotFoundError` caught), `convert.py:579-584` (four exception types caught), `rsf.py:308,467` (`_fmt(list)` raises `TypeError`). Script f08_zarr_foreign_traceback.py`.

    grp.zarr: rc=1 traceback=True last line: zarr.errors.NodeTypeValidationError: ... Expected 'array'. Got 'group'.
    lst.zarr: rc=1 traceback=True last line: TypeError: float() argument must be a string or a real number, not 'list'

Consequence: a foreign store produces a python traceback rather than the named refusal the converter promises. Fix: catch `zarr.errors.*` in `ChunkStore.__init__` and refuse a non-string key value by name in `_cube_sink`.

### F9. One NaN sample collapses the plot scale
VERIFIED. `python/gabbro/plot/__init__.py:100-106` (`np.quantile` over NaN is NaN, so `c` falls back to 1.0) and `:121` (`arr.min() < 0` is False with NaN, so the one-signed scale is chosen). Script f09_plot_nan_clip.py`.

    data amplitude 1e-6 with one NaN: clim=(0.0, 1.0)

Consequence: a single dead sample makes `gbgrey` draw a blank image and `gbwiggle` flat traces, silently. Fix: `np.nanquantile`, `np.nanmin`, `np.nanmax`, and a stderr count of the NaNs ignored.

### F10. The SU byte-order tie beyond ns=2048
VERIFIED (extends triaged 4.3 with the list asked for). `python/gabbro/io/su.py:93-107`. Script f10_su_endian_tie_list.py`.

    big-endian ns misread for every trace count on a little host:
    2048->8 3840->15 5890->535 6400->25 7680->30 10240->40 10752->42 11010->555
    18436->1096 23040->90 23808->93 28160->110 30720->120 31764->5244 32002->637
    ns=3840 big-endian, 3 traces, no endian= given: read as little=True ns=15 ntraces=156

Fifteen sample counts collide for every trace count, and 576 collide for some count at or below 64 (ns=1024 for multiples of 16, ns=512 of 31, ns=256 of 61, ns=768 of 7). Fix (the triaged "second signal"): prefer the reading under which `ns` in trace 2 equals trace 1 and `tracl` is monotone, or refuse the tie unless `endian=` is given.

---

## 2. The two RSF readers on hostile headers

Script crosscheck_hostile.py --build <dir>`. "both refuse" counts as agreement. C = `gbin --json` then `gbattr want=mean`; py = `rsf.open` then `.array`.

| hostile header | C (libgb) | python (rsf.py) | verdict |
|---|---|---|---|
| `n1 = 3` with spaces | (3,2) | (3,2) | agree |
| `n1=5` then `n1=3` | 3 (last wins) | 3 | agree |
| `N1=3`, no `n1` (n2=2 present) | n1 defaults 1, guard refuses 24 != 8 | reads (1,2), 8 of 24 bytes | DIFFER, F11 |
| `n1="3"`, `n1='3'` | 3 | 3 | agree |
| `n1=3.0`, `0x3`, `3e0`, `inf` | n1 silently 1, guard refuses | bare ValueError | both refuse (triaged 4.9 class) |
| `n1=+3` | 3 | 3 | agree |
| `n1=-0` | n=0, guard refuses 24 != 0 | reads (0,2), mean nan | DIFFER, F11 |
| `n1=-3` | not an axis, guard refuses | array ValueError | both refuse |
| tabs between tokens | ok | ok | agree |
| CRLF | ok | ok | agree |
| `label1=` then newline | no binding | no binding | agree |
| `label1= n2=2` same line | label1="n2=2", n2 lost, guard refuses | label1="n2=2", reads 12 of 24 bytes | DIFFER, F11 (same parse, one-sided guard) |
| `label1="a\nb"` (literal escape) | `a\nb` | `a\nb` | agree |
| `n1=3<NUL>9` | 3 (strlen) | ValueError | DIFFER, F12 |
| `label1="a<NUL>b"` | `a` | `a\x00b` | DIFFER, F12 |
| `label1="a<CR>b"`, `<VT>`, `<FF>`, `<FS>`, `<GS>`, `<RS>` | whole label | `"a` (line split) | DIFFER, F13 |
| `label1="a<SEP>b"` (0c0c04 inside a value) | header cut at SEP, guard refuses | header cut, reads 31 garbage bytes, mean 1.1e-33 | DIFFER, F11 (writer side is triaged 4.5) |
| key of 300 chars, then keys | ignored (256 cap) | bound | both read the same shape |
| `esize=4` + `native_double` | unsupported | unsupported | agree |
| `esize=8/2` + `native_float`, `esize=1` + `xdr_float` | trusts esize, guard refuses | ignores esize (rsf.py:182 stores, never uses) | DIFFER, triaged 4.9 (ruling pending); note the review's description is reversed on this build |
| esize absent, `esize=abc`, `esize=-4` | format's size | format's size | agree |
| `data_format="NATIVE_FLOAT"` | unsupported | unsupported | agree |
| data_format unquoted | ok | ok | agree |
| data_format absent | native_float | native_float | agree |
| `ascii_float`, 6 tokens | reads, `esize=0` reported | reads, esize 4 | reporting only (tools/in/main.c:135 deliberate) |
| `ascii_float`, 4 of 6 tokens | reads, mean over 4, exit 0 | refuses "holds 4, declares 6" | DIFFER, F16 |
| `xdr_int`, `native_short`, `native_long`, `native_double` | unsupported | unsupported | agree |
| `native_complex esize=8` | reads | reads | agree |
| `# n1=99` comment-like line | binds n1=99 | binds n1=99 | agree (both, per spec: prose with tokens parses) |
| a history line of another program (`otherprog: n1=99 f1=1 < x.rsf`) | tokens bind | tokens bind | agree (triaged 4.9) |
| UTF-8 label | bytes kept | `"Ã` | DIFFER, triaged 4.9 |
| latin-1 label `"\xc5"` | `--json` is not UTF-8 | `Å` | DIFFER, F17 |
| header without final newline (packed and split) | ok | ok | agree |
| header that is only the separator | no axes | no axes | agree |
| separator without the blank line | ok | ok | agree |
| a second separator inside the data | ok | ok | agree |
| 1 MiB header exactly, 1 MiB + 100, 2 MiB (packed and split) | "no in= key" / "no axes" | reads | DIFFER, F14 |
| `in="my dir/x.rsf@"` | ok | ok | agree |
| `in=` twice, bad then good | last wins | last wins | agree |
| `in=` twice, good then bad | refuses | FileNotFoundError | both refuse |
| split, binary 20 of 24 bytes | refuses | refuses | agree |
| split, binary 32 of 24 bytes | refuses | reads | DIFFER, F11 |

### F11. python's binary size guard is one-sided
VERIFIED. `rsf.py:267-271` (`if have < want`), `src/libgb/file.c:767-783` (`if (have != want)`, the comment: "must hold exactly the bytes the header declares"). Five hostile rows above; the separator-in-label row shows python reading 31 bytes of header text as samples. Script f11_py_size_guard_one_sided.py`.

    header declares 12 bytes over a 24-byte binary: python reads [1.0, 2.0, 3.0]; C refuses (holds 24 bytes, header declares 12)

Which side: python should change. `docs/specs/rsf-v1.md:24-25` records "Every declared shape matched the on-disk binary size to the byte" and the C guard states the rule; a longer binary means a header that describes some other file. Fix: `have != want` in `_load`, same message.

### F12. A NUL byte truncates a value in C and is kept in python
VERIFIED. `src/libgb/dict.c:34-44` (`dup_str` copies with `strlen`, so `parse_line`'s exact-length token is cut at the NUL), `rsf.py:129-133` (the byte survives, then `int('3\x00')` raises a bare ValueError). Script f12_nul_in_header.py`.

    n1=3<NUL>9: C says n1=3; python says ValueError: invalid literal for int() with base 10:

Which side: both should refuse by name; the C reading is an accident of C strings. The spec (`rsf-v1.md:64-67`, "a bare token containing no whitespace") makes `3<NUL>9` one token that is not an integer. Fix: reject a header containing a NUL in `gb_hdr_parse` and in `parse_header`.

### F13. python splits header lines on seven characters the C reader does not
VERIFIED (extends triaged 4.9's NEL note; different line, different fix). `rsf.py:128` (`str.splitlines`: `\r`, `\x0b`, `\x0c`, `\x1c`, `\x1d`, `\x1e`, `\x85`, ` `), `src/libgb/hdr.c:144-152` (`\n` only). Script f13_py_splitlines.py`.

    label1="a<ch>b" disagreements: b'\r': C 'a\rb' py '"a'; b'\x0b': ...; b'\x0c': ...; b'\x1c': ...; b'\x1d': ...; b'\x1e': ...

Which side: python. `rsf-v1.md:64-66` defines a value as a quoted string and the C grammar keeps the quoted body whole; a form feed is exactly the byte the separator is made of and is plausible in prose. Fix: `text.split('\n')` in `parse_header` and in `history`.

### F14. The 1 MiB header cap exists on one side only, and C misreports it
VERIFIED. `src/libgb/hdr.h:41` (`GB_HDR_MAX`), `file.c:647` (the buffer stops growing and the separator search stops), `file.c:844,871` (the error then names a missing key), `rsf.py:67` (`HEADER_MAX` defined, never used). Script f14_header_cap.py`.

    1024 KiB header: C refuses (in: header has no in= key); python reads (3, 2)

Which side: python should enforce the same cap (the flow engine's `HDR_MAX = 1 << 20` was set "matching GB_HDR_MAX" in the 2.4 fix, so a third reader already assumes it), and C should say "header exceeds 1 MiB" instead of "no in= key". The cap is inclusive: a header of exactly 1 MiB is refused too.

### F15. python's header regex is quadratic on a long word
VERIFIED. `rsf.py:80-86` (`([A-Za-z_][A-Za-z0-9_]*)[ \t]*=`: at every position inside a word the greedy key backtracks to the start of the word before `=` fails). Script f15_py_regex_quadratic.py`.

    one prose word of 8000 chars: 0.593 s; 16000 chars: 2.409 s; ratio 4.1
    (40000 chars: 16.7 s; a 1 MiB prose token would take hours)

Consequence: a header the spec allows (1 MiB) can hang every python consumer, `gb plan` included, on one long token in a history line. The C parser is linear. Fix: a possessive quantifier (`[A-Za-z0-9_]*+`, python 3.11) or a lookbehind `(?<![A-Za-z0-9_])` on the key.

### F16. A short `ascii_float` body is success to the C tools
VERIFIED (a named-file variant of triaged 4.2, which covers pipes). `file.c:772` (`binary_bytes_guard` skips ascii by design), `tools/attr`, `tools/dd`, `tools/cp` (read until zero). Script f16_ascii_short_body.py`.

    6 declared, 4 present: gbdd rc=0 (''); gbattr rc=0 total=4
    (gbclip on the same input: "the input ended early", rc 1)

Consequence: `gbdd` writes a full-size header over a short binary and `gbattr` reports statistics over four of six elements, both exit 0; `gbin` then calls the output intact. Fix: count elements in the ascii reader and refuse at close when fewer than `gb_size()` arrived, the pattern `clip` already uses.

### F17. `gbin --json` is not JSON for a non-UTF-8 label
VERIFIED. `tools/in/main.c:170-185` (`json_str` passes bytes at or above 0x80 through unescaped). Script f17_gbin_json_latin1.py`.

    label1="\xc5" (latin-1): gbin --json rc=0, output UnicodeDecodeError: 'utf-8' codec can't decode byte 0xc5

Consequence: any consumer that parses the document (crosscheck.py does `json.loads`) fails on a file whose label was written by a latin-1 tool. Fix: emit `\u00xx` for bytes above 0x7f that are not valid UTF-8 sequences, or decode as latin-1 and re-encode.

Writers: the C and python writers emit the same key order, the same quoting and escapes, the same `in=` forms (packed `stdin`, mirror absolute path, beside `<name>@`), and each reads the other's output; the only token that differs is the triaged >2^53 case (1.5e300).

---

## 3. The CLI

Held: all 67 `--describe` documents parse and conform to `gabbro-tool-1.md` (fields, `inputs[].count` vocabulary, `params[].type`, `pack` among universals); all 67 tools with a tty on stdin and no arguments print usage on stderr and exit 1 (the PLAN 7.5.1 promise); `gb`, `gb --help`, `gb <tool> --help`, `gb<tool> --help`, `--version` in both spellings; bare `=`, `n1=` (refused by type), `a=b=c` (value `b=c`), a value with spaces, `-5` and `-x.rsf` as positionals; output to a directory, to a missing parent, and equal to the input (four spellings) all refused before anything is written; a 100 kB value, a 100 kB option name (refused), 10000 `put` keys; GB_DATAPATH relative, empty and a file refused, with spaces accepted, the scratch caution printed, a nonexistent root created silently (by design, plan_mirror); Madagascar's `DATAPATH` ignored; stale `GB_BIN`/`GB_PREFIX` in the environment overridden by the launcher; a bogus `GB_PYTHON` named in the error.

### F18. A link named after a tool that does not exist becomes the launcher silently
VERIFIED. `src/cli/main.c:205-212` (argv[0] dispatch: no tool of that name, so the verb dispatch runs on argv[1]). Script f18_symlink_unknown_tool.py`.

    gbnosuchtool n1=5: rc=1 stderr="gb: no tool named 'n1=5'. try `gb list`."

Consequence: a stale link left by a removed or renamed tool (a `make install` into an old prefix never removes links) reports the wrong thing. Fix: when argv[0] carries the prefix and names no tool, say "no tool named 'nosuchtool'" and exit.

### F19. There is no `--` terminator
VERIFIED. `src/cli/gbcli.c:53-56,115-133` (`--x` is always an option; `--` alone is a positional file). Script f19_no_double_dash_terminator.py`.

    gbin -- --odd.rsf: rc=1 stderr="in: no option named 'odd.rsf'. try --help"

Consequence: a file whose name starts with two dashes cannot be named on any tool (single-dash names work). Fix: treat a bare `--` as the end of options, the posix convention the `--n1 400` grammar invokes.

---

## 4. Documentation claims versus the tree

Nothing listed in the first review's sect. 5 is repeated. Every command in `docs/getting-started.md`, `README.md` and `docs/m8r-differences.md` was run; the shown outputs match (the `gb why` chain text, the `j1x` did-you-mean, the "less 2 for the driver" budget line, the snapped window origin, the `put` refusals, the `n1 = 10` refusal, `gbcat` with `-`, `gbattr --json`, the modulefile path and contents, the sidecar fields of `gabbro-prov-1.md`, the 67 rows of `docs/tools/index.md`, the stock-python claim for every verb with numpy hidden, 28 scenarios and 18 adversarial cases as ci.yml says).

| document, sentence | contradicting file:line | finding |
|---|---|---|
| `docs/getting-started.md:25-28` "`make install PREFIX=... # or cmake --install build --prefix ...` That places `gb` and the links in `$PREFIX/bin`" | `CMakeLists.txt:107-116` installs `gb`, the python tree, the completion and the modulefile, no tool links; `Makefile:369` makes the 67 links | F20 |
| `docs/specs/segy-v1.md:306` code 1 "exact both ways"; `docs/m8r-differences.md:323-326` "IBM floats round trip byte for byte" (true for IBM words, silent about the default write) | `segy.py:191-210,763` | F1 |
| `docs/specs/segy-v1.md:290-296` "backed by `hns`/`hdt`, and the reader says which order it settled on" | `segy.py:478-509` neither | F6 |
| `docs/specs/chunkstore-v1.md:51` "values bit for bit" | `zarr_store.py:104` never checks chunk presence | F7 |
| `CONTRIBUTING.md:87-88` "Full text will live in `CLA/ICLA.md` and `CLA/CCLA.md` once drafted"; `README.md:106-108` "A CLA ... will follow" | `CLA/ICLA.md`, `CLA/CCLA.md` exist; `CLA/README.md:1-7` "DRAFT. Not yet in force" | F33 |
| `docs/adr/0006-rsf-output-compatibility.md:97-100` "A parity test ... `@pytest.mark.parity`, local-only" | no such marker anywhere; the parity check is `scripts/parity_in.py` | F34 |
| `docs/adr/0014-phase-7-repos.md:50-51,59-61` "One pin per sibling versions the library and the gates that police it together; ... a sibling cannot silently run stale gates" | `gabbro-passive/.github/workflows/ci.yml:63-67,93-109`: four of eight gates run; `meta/CORE_PIN` is a movable tag | F24, F25 |
| `docs/specs/rsf-v1.md:320-322` known gaps "Non-ASCII UTF-8 in string values" and "Binary size edge cases" are open, and the readers diverge exactly there | F11, F13, F14 | (a gap, not a claim) |
| `scripts/check_hardcoded_name.py:42` allowlists `CHANGELOG.md` | no such file in the tree | (nit) |

### F33. The CLA text is drafted but two documents say it is not
VERIFIED. Script d04_cla_drafted_claim.py`.

    CLA/ICLA.md and CLA/CCLA.md exist: True; CONTRIBUTING.md still says "once drafted": True

Fix: "drafted, pending counsel review" in both places, pointing at `CLA/README.md`.

### F34. ADR 0006 names a pytest marker the tree does not carry
VERIFIED. Script d05_parity_marker_claim.py`.

    ADR names @pytest.mark.parity: True; files carrying the marker: none

Fix: amend the consequence to name `scripts/parity_in.py` and `tests/io/golden.py`.

---

## 5. Packaging

From a clean venv: `pip install <worktree>` resolves setuptools 84.0.0 and builds; `pip wheel` produces `gabbro-0.0.0-py3-none-any.whl` (33 files: every `.py` under `python/gabbro` including `tools/__init__.py` and `passive/seislib_pick.py`, `dist-info/licenses/LICENSE` and `NOTICE`, no binary, no tools, no `entry_points.txt`, so the wheel installs no command; `python -m gabbro.flow.cli` works and `find_tool` fails without `GB_BIN` or a `gb` on PATH, as documented). `python -m build --wheel` with setuptools 75.1.0 fails at `get_requires_for_build_wheel` (the triaged PEP 639 contradiction, confirmed). The sdist carries `LICENSE`, `NOTICE`, `README.md`, `pyproject.toml` and the package: no `CLAUDE.md`. `make install PREFIX=` lays down `bin/gb` plus 67 links, `lib/gabbro/python`, `share/bash-completion/completions/gb`, `share/modulefiles/gabbro/0.0.0` (the rendered modulefile is well-formed Tcl by inspection; no `tclsh` or environment-modules here to load it); the installed `gb` finds its python with an empty environment and `gb run` completes a two-task flow from the installed tree with `env -i PATH=<prefix>/bin`. `gb --version`, the modulefile directory, the wheel metadata, `pyproject.toml`, `gbcli.h` and `CMakeLists.txt` all say 0.0.0.

### F20. `cmake --install` lays down no tool links, so `gb run` from that prefix cannot run a flow
VERIFIED. `CMakeLists.txt:107-116` (no link rule), `python/gabbro/flow/proc.py:266-282` (`find_tool` looks for `gbspike` in `GB_BIN` then PATH), `docs/getting-started.md:25-28`. Script d01_cmake_install_no_links.py` (configures and builds with cmake, two to three minutes).

    cmake --install bin/ holds 1 entries (gb); tool links: 0
    flow.py: no binary found for tool 'spike': looked for gbspike in $GB_BIN and on PATH

The cmake install also ships `include/gb/*.h` and `lib/libgb.a`, which `make install` does not; the two installs the documentation calls equivalent differ in both directions. Fix: an `install(CODE ...)` that creates the links (or a generated list from `tools.cmake`), and either add the headers and archive to `make install` or drop them from cmake.

### F21. Three unrelated version sources, nothing checks they agree
VERIFIED as a gap (they agree today by coincidence). `CMakeLists.txt:51` (`project(... VERSION 0.0.0)`), `src/cli/gbcli.h:44` (`GB_VERSION`), `pyproject.toml` (`version = "0.0.0"`); `Makefile:113` reads gbcli.h, the modulefile and the stamp follow it, the wheel follows pyproject. Script p03_version_sources_agree.py` (exits 1 when any two differ).

    CMakeLists.txt=0.0.0 src/cli/gbcli.h=0.0.0 pyproject.toml=0.0.0

Fix: one source (gbcli.h or `meta/project.toml`) that the other two read, and a policy-gate step running this script.

---

## 6. ci

Read: `.github/workflows/ci.yml` (550 lines), `release-gate.yml`, `gabbro-passive/.github/workflows/ci.yml`, the passive `Makefile`. Steps whose failure would not turn a run red, or that print without asserting:

| step | why |
|---|---|
| `ci.yml:380-398` mutant-never and mutant-always | any nonzero exit is "ok: rejected" (F22) |
| `ci.yml:212-218` fft benchmark, `:371-376` planning budget | print to the step summary only (documented as such) |
| `ci.yml:484-497` slurm daemon logs `|| true` | diagnostics on failure, fine |
| `ci.yml:323-328` "the launcher works under both builds" | runs `--version` and `list` only; no tool |
| `ci.yml:524-527` dco on `pull_request` only | triaged |
| `ci.yml:32-34` `paths-ignore: docs/**, *.md` | skips ci for a hand edit to a generated manual (F23) |
| `ci.yml:436,507`, passive `:119` jobs pinned to one runner | a runner outage leaves the job queued, neither red nor green (SUSPECTED, C9) |
| `ci.yml:221,243,252,286` `python3 -m pip install` with no venv | persists in the runner's user site (F26) |
| `ci.yml:170` `continue-on-error: ${{ matrix.soft }}` | every leg false today; fine |
| `ci.yml:72-74`, `:205-206` gate then self-test, self-test then gate | either order reddens the job; fine |

Build directories: `actions/checkout@v5` runs `git clean -ffdx` before fetching (its default `clean: true`), and `build/`, `build-*/`, `cmake-build*/` are in `.gitignore`, so a build tree never survives a run on a self-hosted runner; a stale binary cannot be tested against (the `test_examples.py`-after-touch case is moot: every python gate runs after `make test` in the same job). The fixed `/tmp/mn`, `/tmp/ma`, `/tmp/adv-mn`, `/tmp/flow-scenarios` workdirs are triaged (2.10); `scenarios.py:81` `rmtree`s each case, so two runner processes on one machine would clobber each other rather than share stale state.

### F22. The mutant self-tests accept any failure as a rejection
VERIFIED. `ci.yml:380-398` (`if python3 ... --engine mutant-never ...; then fail; fi; echo ok`), contrast `:403-417`, which additionally greps the log for `^  pass` lines. Script c01_mutant_step_any_failure.py` (runs the step's shell logic with a misspelled engine name).

    --engine mutant-nevr (typo): step rc=0, prints 'ok: rejected.'; the log says ["no adapter named 'mutant-nevr'"]

Consequence: a renamed adapter, a syntax error in `run_scenarios.py`, a wrong working directory or a missing module all print "ok: rejected" and the suite's ability to fail is no longer tested. Fix: require the log's own summary line (a nonzero count of failed scenarios) as the adversarial step does, or a dedicated exit code for "mutant rejected".

### F23. A docs-only push skips ci although `codegen --check` would refuse it
VERIFIED. `ci.yml:32-34`, `scripts/codegen.py --check` covers `docs/tools/*.md` (a hand edit is STALE). Script c02_docs_only_push_skips_codegen_check.py` (clones, edits `docs/tools/window.md`, runs the check).

    hand edit to docs/tools/window.md: codegen --check rc=1 (STALE docs/tools/window.md); ci paths-ignore docs/**: True

Consequence: the generated manuals can drift on main with a green history, exactly the "silent fork" the check exists for. Fix: exclude `docs/tools/**` from `paths-ignore`, or run `codegen --check` in a docs-only job.

### F24. The passive ci runs four of the core's eight gates
SUSPECTED (reading; the workflow cannot be run here). Passive `ci.yml:63-67` (provenance, no_m8r) and `Makefile:167-168,192-193` (`codegen --check`, `test_examples`); absent: `stamp_headers.py --check`, `check_hardcoded_name.py`, `check_docs.py` (has no `--root`), `check_third_party.py` (triaged). `docs/adr/0014-phase-7-repos.md:50-51`. Script c03_passive_gates_missing.py`.

    passive ci and Makefile name 4 of 8 core gates; missing: ['check_third_party.py', 'stamp_headers.py', 'check_hardcoded_name.py', 'check_docs.py']

Fix: `--root` on `check_docs.py`, then four more steps in the policy-gates job.

### F25. The core pin is a movable tag and the resolved sha is never recorded
SUSPECTED (reading). `gabbro-passive/meta/CORE_PIN` = `pin-2026-09-23` (an annotated tag in the core); passive `ci.yml:51-61,75-89,123-134` resolve it at run time through `actions/checkout` with `secrets.CORE_READ_TOKEN || github.token`. Script c04_core_pin_is_movable.py`.

    CORE_PIN='pin-2026-09-23' (a name that can move); resolved sha recorded in ci: False

A moved tag changes which gates and which libgb the sibling is held to with no diff in the sibling; a missing `CORE_READ_TOKEN` falls back to `github.token`, which cannot read a private repository, so that failure is loud (the checkout step errors), not silent. The examples job builds the core at the same checkout (`make core-tools`), so it cannot pass against a different core than the gates ran on. Fix: pin a sha (or a tag plus its sha), and print `git -C build-core rev-parse HEAD` in every job.

### F26. Bare `pip install` into the runner's own python
SUSPECTED (runner state not reachable). `ci.yml:220-221,242-243,251-252,285-286`. Script c05_pip_into_runner_site.py`.

    4 bare pip installs, venv mentioned: False

Consequence: on the rocky9 login node and the mac these land in the user site and persist, so "the core works without zarr / matplotlib" is never exercised in ci, and a job can pass on a package a previous run left behind rather than the one it installed. Fix: `python3 -m venv .ci && . .ci/bin/activate` as the job's first step.

C9 (no script): the `slurm`, `sanitizers` and passive `agreement` jobs are pinned to `ubuntu24`; with the runner offline they stay queued, and unless every job is a required check the merge button does not notice.

Release gate: `release-gate.yml` runs on `v*` tags only and checks `test ! -e CLAUDE.md`; `CLAUDE.md` is not in the wheel, the sdist, or either install tree (verified), so the gate covers the only artefact that could carry it, the tagged tree itself.

---

## 7. The gates

For each gate: an input that should fail and does not, or should pass and does not. Scratch inputs only; none entered the tree.

### F27. `check_no_m8r.py`: what the twelve regexes miss and what they flag
VERIFIED. `scripts/check_no_m8r.py:43-56`. Script g01_no_m8r_blind_spots.py`.

    missed: ['sfgetint', 'rsf_input', 'SF_GETPAR', 'sfin_like', 'SConstruct', 'madagascar']; false positives: ['sf' + '_ratio']

An identifier without the underscore, any other case, any `rsf_` prefix, the build-system and project names all pass; our own identifier `sf` + `_ratio` would be flagged. Fix: case-insensitive `\bsf[a-z_]*\b` minus an allowlist of our own identifiers, plus `rsf_`, `madagascar`, `SConstruct`, `m8r` as review flags.

### F28. `check_provenance.py` reads the first `Provenance:` line and no other
VERIFIED. `scripts/check_provenance.py:58,101` (`prov_re.search`, first match). Script g02_provenance_second_line.py`.

    second Provenance line "copied from a gpl program": gate rc=0 (ok: 1 source files carry a valid SPDX and Provenance header.)

Fix: `finditer` and hold every `Provenance:` line in the head to the three forms; refuse more than one.

### F29. `check_third_party.py` names the upstream by substring
VERIFIED. `scripts/check_third_party.py:128`. Script g03_third_party_notice_substring.py`.

    NOTICE "prevendor" for upstream "vend": gate rc=0

The other mutations (a manifest naming a file that does not exist, a hash mismatch, a manifest without hashes, an unlisted file) are all caught by name. Fix: a word-boundary match, or require the manifest's `url` or `copyright` in NOTICE as well.

### F30. `check_docs.py` flags ordinary words that begin with the prefix
VERIFIED. `scripts/check_docs.py:48` (`(?<![A-Za-z{}])gb[a-z]+`). Script g04_check_docs_gbps.py`.

    description "throughput in gbps": check_docs rc=1 (FAIL tools/probe/tool.toml: the cli prefix is spelled out instead of {gb} in 'throughput in gbps.')

"gbps", "gbit", "gbyte" in any description fail the build; the verb form `gb window` passes. Fix: match the prefix followed by a known tool name (the toml directory names are at hand).

### F31. `stamp_headers.py` truncates a derived purpose at an abbreviation
VERIFIED. `scripts/stamp_headers.py:95-97` (`first_sentence` cuts at the first `.` followed by whitespace). Script g05_stamp_purpose_truncation.py`.

    stamped purpose line: '# the coverage gate, PLAN.md sect.'

Also observed in the scratch clone: a rename with light edits keeps its written month (`--follow -M90%`), a rename with heavier edits is stamped as written this month and `--check` then demands the wrong restamp; a CRLF file is invisible to the check (`read_text` normalises it); a forged plausible month, a hand-edited generated file (`codegen --check`) and a new headerless file are all caught. Fix: cut at a sentence end that is not preceded by a known abbreviation, or take the whole first line.

`check_hardcoded_name.py`: `\bgabbro\b` case-insensitive; a name inside a longer identifier (`gabbro_authors`) passes by construction; its allowlist names `CHANGELOG.md`, which does not exist. `check_link_map.py`: a library reached by `dlopen` of a string is invisible to `nm -u` and `ldd`; design limit, no fix proposed. `test_examples.py`: never rebuilds and never checks that `expect` is anchored (triaged); nothing new.

---

## Well built (one line each)

- Every one of the 67 `--describe` documents is valid JSON and conforms to `gabbro-tool-1.md`.
- Every one of the 67 tools honours the tty promise: usage on stderr, exit 1, nothing on stdout.
- Output equal to input is refused in all four spellings; a directory or a missing parent as output is refused before anything is written.
- The C and python RSF writers agree byte for byte on key order, quoting, escapes and every `in=` form, and each reads the other.
- 38 of 61 hostile headers agree between the two readers, including every quoting, spacing and `in=` variant.
- The SEG-Y round trip is byte-identical with every reel field nonzero, every one of the 92 rows at its field limits, and both rev 1 and rev 2 layouts; formats 2 to 16 read exactly; the refused formats go to zarr and come back identical.
- `ntraces` mismatch, `maxtrh`, data trailers, a varying `ns`, a truncated extended header and an `ntext=-1` without EndText are all refused by name.
- IBM words outside float32 range are refused, dirty zeros and unnormalized words are counted and reported.
- EBCDIC detection handles the card marker, the space-led header and NUL padding; a character with no EBCDIC or latin-1 form is refused.
- SU round-trips byte-identically in both byte orders with a full table; an empty file and a trailing partial trace are refused.
- Zarr round-trips every RSF element type with keys and history, chunks that do not divide the axis, 16 concurrent readers, a bare foreign array; float64, int16 and bool toward RSF, and a non-zarr path as destination, are refused by name.
- The three drawings survive a 1-sample axis, all-NaN data, `d1 < 0`, `d1 = 0` and `o1 != 0`, label axes from the header's label and unit, and refuse cleanly without matplotlib.
- The launcher overrides stale `GB_BIN` and `GB_PREFIX`, refuses a relative `GB_DATAPATH`, ignores Madagascar's `DATAPATH`, and names a bogus `GB_PYTHON`.
- `make install` matches its documentation; the installed `gb` finds its python with an empty environment; the flow verbs need no numpy.
- The wheel and sdist carry `LICENSE` and `NOTICE` and never `CLAUDE.md`.
- `actions/checkout`'s default clean removes every ignored build directory, so a stale binary cannot survive between runs.
- `check_third_party.py` catches a missing file, a hash mismatch, a hashless manifest and an unlisted file; `codegen --check` catches a hand-edited generated file; `stamp_headers --check` catches a forged month.
- The provenance sidecar carries every field `gabbro-prov-1.md` names.

## Could not assess

- The self-hosted runners' state (user-site packages, PATH, a system `gb`, whether two runner processes share a machine): no access; F26 and C9 are reasoning from the workflow text.
- The passive workflow's behaviour with `CORE_READ_TOKEN` absent, and a moved `pin-*` tag: no way to run GitHub Actions here.
- Big-endian hosts: the SU and SEG-Y readers were exercised on a little-endian machine only.
- The rendered modulefile under a real `module` command: no environment-modules or `tclsh` installed; syntax by inspection.
- SEG-Y rev 2 additional trace headers and data trailers: refused by design, no real file to test against.
- Reading the samples of a file over 4 GB: the 4.3 GB sparse file's 7.2 million trace headers decoded in 45 s; the data path was not read at that size.
- The setuptools range that builds: 84.0.0 builds, 75.1.0 fails (confirming the triaged item); intermediate versions not tried.

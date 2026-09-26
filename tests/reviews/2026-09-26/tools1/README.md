# Sub-review B1: core tools add .. interleave, and OpenMP determinism

Updated 2026-09-26 02:15 MDT (worktree <gabbro root> at 5d49867, gcc 13.3,
OpenMP, x86-64, 4 cores, python 3.11 with numpy 2.4.6 and scipy 1.17.1).

Scope: the 33 tools add agc attr bandpass beamsteer cat clip convert
convolve correlate cp cut dd deburst deco detrend dip disfil dispersion
dix envelope eventmask fft1 fft3 filter gain graph grey headermath
histogram in inmo interleave, plus every tool with an omp pragma
(bandpass, detrend, fft1, psd, scale, winselect). Nothing triaged in
docs/design/critic-review-2026-09-25.md is repeated here; where a
finding is a new instance of a triaged class it says so and adds only
the consequence that is new. Reproduction scripts live in , each
taking --build <dir> and exiting 1 while the defect is present. All
paths below are relative to the worktree unless they start with .

Counts: 11 VERIFIED (T1 to T11), 2 SUSPECTED (T12, T13).

## Findings

### T1. histogram crashes on a NaN sample, and on min=nan or max=nan. VERIFIED

tools/histogram/main.c:144-146. A NaN passes the drop test
`v < lo || v > hi` (both false), `k = (int)((v - lo) / width)` is
undefined and lands at INT_MIN on x86-64, and `cnt[k]++` writes about
8 GB below the bin array. min=nan or max=nan makes width NaN and every
element take that path. Script: t01_histogram_nan.py.

    DEFECT  histogram NaN sample, explicit range: rc=-11 stderr=''
    DEFECT  histogram NaN sample, data range: rc=-11 stderr=''
    DEFECT  histogram min=nan on clean data: rc=-11 stderr=''

Consequence: one NaN anywhere in a cube (which `xcorr norm=decon`
writes at a zero-power bin, review 3.5) turns the QC histogram into a
segmentation fault, and it is an out-of-bounds write, not a read.
Fix: `if (!(v >= lo && v <= hi)) { dropped++; continue; }` (false for
NaN), and refuse a non-finite min= or max= up front.

### T2. inmo and nmo crash on a header whose o1 is nan. VERIFIED

tools/inmo/main.c:125 (`ax1.o < 0.0` is false for nan), :213 (the
monotone check `tmap[i] <= tmap[i - 1]` never fires on NaN), :242
(`k = (int)p` with p NaN, INT_MIN, then `src[k]`); tools/nmo/main.c:131
and :228 have the same three lines. Script: t02_inmo_o1_nan.py.

    DEFECT  inmo v=1 on o1=nan: rc=-11 stderr=''
    DEFECT  nmo v=1 on o1=nan: rc=-11 stderr=''

Consequence: `gbwindow` on a d1=inf input yields o1=nan (review 4.10),
and the next moveout tool in the chain segfaults instead of naming
the axis; dix on the same header refuses (with a wrong message,
"falls too fast"). This is the 4.6 conversion class with a
memory-safety consequence. Fix: `if (!(ax1.o >= 0.0) || !isfinite(ax1.o))`
refuse, and refuse a non-finite d1 alongside.

### T3. agc, dip and eventmask crash on a window half-width near INT_MAX, and agc's "wider than its axis is refused" is bypassed. VERIFIED

tools/agc/main.c:132 (`2 * rect[ax] - 1 > n[ax]` overflows and goes
negative), :46 (`hi = i + r - 1` overflows in box_line, then
`pfx[hi + 1]`); tools/dip/main.c:51 (same box_line, no refusal at all);
tools/eventmask/main.c:203 (`2 * len > n1`), :209 (`2 * rect - 1`),
:280 (`stk[n1 - 1 - i]` with i running to len), :107. gbcli_parse
accepts any int32, so INT_MAX arrives as typed. Script:
t03_rect_overflow.py.

    DEFECT  agc rect1=2147483647: rc=-11 stderr=''
    DEFECT  dip rect1=2147483647: rc=-11 stderr=''
    DEFECT  eventmask len=2147483647: rc=-11 stderr=''
    DEFECT  eventmask len=0 rect=2147483647: rc=-11 stderr=''
    DEFECT  agc rect1=1500000000 on n1=8: rc=0 stderr='' (the toml promises a refusal for a window wider than its axis)

Consequence: a typo in rect= is a segfault, and a merely large rect
(1500000000 on an axis of 8) is accepted and silently clipped to the
whole axis, so the tool.toml sentence "a window wider than its axis
is refused" is false for every rect above about 1.07e9. Fix: compare
`(int64_t)2 * rect - 1 > n` (agc, eventmask, dip), and refuse
rect > (n + 1) / 2 before any arithmetic.

### T4. deburst and eventmask crash on pct=nan (and ramp=nan). VERIFIED

tools/deburst/main.c:295 (`pct <= 0.0 || pct >= 100.0`, false for
nan) and :62 (`lo = (int)floor(pos)` with pos NaN, then `scratch[lo]`);
tools/eventmask/main.c:163 and :63 (the copy of percentile). Script:
t04_pct_nan.py.

    DEFECT  deburst domain=time pct=nan: rc=-11 stderr=''
    DEFECT  deburst domain=freq pct=nan: rc=-11 stderr=''
    DEFECT  eventmask pct=nan: rc=-11 stderr=''
    DEFECT  eventmask ramp=nan: rc=-11 stderr=''

Consequence: review 4.10 recorded that floats accept nan at the
parser; these are the two tools where the parser's leniency reaches
an array index. Fix: write the range check as
`if (!(pct > 0.0 && pct < 100.0))` so NaN fails it, in both files.

### T5. A secondary output named the same as the input truncates the input with exit 0: detrend trendout=, eventmask maskout=. VERIFIED

src/cli/gbcli.c:517 gbcli_output (the "a tool cannot read and
overwrite one file" guard) covers -o, out= and the positional only.
tools/detrend/main.c:590 and tools/eventmask/main.c:324 call
gb_open_write on the raw parameter, so fopen("wb") truncates the
input while the tool reads it (detrend streams, so a larger input is
destroyed before it is read; eventmask has read it all, so the output
is right and the input is gone). The same file as the primary output
is accepted too, and two handles then write one header in turn.
The same shape is in tools/winselect/main.c:328,421,
tools/offgather/main.c:284,312 and tools/pickpanel/main.c:255 (other
sub-reviewers' tools). Script: t05_secondary_output_clobber.py.

    DEFECT  detrend trendout=<input>: rc=0 input 482 -> 752 bytes stderr=''
    DEFECT  eventmask maskout=<input>: rc=0 input 482 -> 772 bytes stderr=''
    DEFECT  detrend trendout=<output>: rc=0 stderr='' (two handles on one file, accepted)

Also trendout='' and maskout='' (an empty string) fail with "cannot
create ''" after the primary output was opened, leaving it empty
(item 4, cells W). Consequence: a user who types the input name into
trendout= loses the input silently; the flow engine sees exit 0.
Fix: a gbcli_output_named(a, key) helper that runs the same_file check
against every input and the primary output, used by all seven sites.

### T6. attr want=max and want=min print %g, exponent form, against the rule the file states for itself. VERIFIED

tools/attr/main.c:246-250: `printf("%g\n", s->vmax)` (and re_at_max_re,
vmin, re_at_min_re), while every other statistic goes through
gb_fmt_float, and the comment at :164-169 says "every number this
tool prints goes through the header formatter, positional, never an
exponent". Script: t06_attr_percent_g.py.

    DEFECT  attr want=max on a spike of 1234567: printed '1.23457e+06', the formatter would print '1234567'
    DEFECT  attr want=max on a spike of 0.00001234: printed '1.234e-05', the formatter would print '0.00001234'
    DEFECT  attr want=min on a spike of -1234567: printed '-1.23457e+06', the formatter would print '-1234567'

Consequence: `attr want=max` is the bare-statistic path "for a
script" (tool.toml), and it is the one path that hands the script six
digits in a form the project's own parsers were built to avoid.
Fix: `num(b1, s->vmax)` at the four sites. Lesser, same rule: %g on
stderr in 22 tools and in src/cli/gbutil.c:210 (`mem=%g`), listed by
`grep -n '%g' tools/*/main.c`: bandpass, beamsteer, convolve,
correlate, deburst, deco, detrend, dip, dispersion, dix, eventmask,
filter, histogram, inmo, mutter, nmo, offgather, pickpanel, psd,
quantile, resamp, threshold, velan, wavelet, winselect. Refusal
messages then echo `d1=1e-05` for a header the tool itself would
write as 0.00001. Fix: gb_fmt_double into a stack buffer.

### T7. A streaming tool whose input ends early exits 1 and leaves a partial output; a negative n on a pipe leaves an empty one. VERIFIED

add, bandpass, cat, cut, detrend, fft1, fft3, headermath, interleave
open the output, write blocks, then say "the input ended early" and
return 1 with a truncated packed file (or a split header whose
binary is short) still on disk: tools/add/main.c:133,162,
tools/cat/main.c:130,194, tools/headermath/main.c:130,174 and the
block loops of bandpass, cut, detrend, fft1, fft3, interleave. add,
cat, cp, dd and headermath also open the output before gb_copy_meta
refuses a negative n (tools/cp/main.c:73,80; tools/dd/main.c:205,213),
so an empty header is left. Script: t07_partial_output.py.

    DEFECT  add on a half-delivered pipe: rc=1, output left 65640 bytes, stderr='add: input 1 ended early'
    DEFECT  bandpass on a half-delivered pipe: rc=1, output left 64116 bytes, stderr='bandpass: the input ended early'
    DEFECT  cat on a half-delivered pipe: rc=1, output left 120111 bytes, stderr='cat: input 1 ended early'
    DEFECT  cut on a half-delivered pipe: rc=1, output left 120114 bytes, stderr='cut: the input ended early'
    DEFECT  detrend on a half-delivered pipe: rc=1, output left 64124 bytes, stderr='detrend: the input ended early'
    DEFECT  fft1 on a half-delivered pipe: rc=1, output left 160 bytes, stderr='fft1: the input ended early'
    DEFECT  headermath on a half-delivered pipe: rc=1, output left 237 bytes, stderr='headermath: the input ended early'
    DEFECT  cp on n1=-20 over a pipe: rc=1, output left=True, stderr='cp: axis 1 has negative n -20'

This is the read-side twin of review 4.8 (write failure leaves a
well-formed truncated output) and the exit status is right, so the
flow engine is safe; a user re-running by hand, or a Makefile keyed
on the file's existence, picks up a truncated output that `in`
reports as intact when packed (4.8's "present by construction").
Fix: on any failure after gb_open_write, unlink the header and its
planned binary before returning (a gb_discard(f) in libgb), and copy
the metadata before opening the output.

### T8. in prints "-1 elements -4 bytes" and exits 0 on a negative or overflowing shape from a pipe; attr and disfil accept the same header. VERIFIED

tools/in/main.c:165 prints gb_size() as a count; src/libgb/file.c
product() returns -1 for a negative n or an int64 overflow;
check_binary (:292) returns 0 for an inline binary. attr and disfil
read to EOF and report on whatever arrived. On a file the size guard
catches it; on a pipe nothing does. Script:
t08_in_negative_shape.py.

    DEFECT  in on n1=-20 n2=6 over a pipe: rc=0 printed '-1 elements -4 bytes'
    DEFECT  attr want=total on n1=-20 n2=6 over a pipe: rc=0 printed '120'
    DEFECT  in on n1..n5=70000 over a pipe: rc=0 printed '-1 elements -4 bytes'
    DEFECT  attr want=total on n1..n5=70000 over a pipe: rc=0 printed '120'

Consequence: the inspection tools are the ones a user reaches for on
a suspect header, and they answer with exit 0 and a negative count.
Fix: gb_open_read and gb_open_header refuse a negative n or an
overflowing product with "axis 1 has n=-20", the rule gb_axis_set
already applies on the write side (file.c:258).

### T9. The writer never checks GB_HDR_MAX: an input one byte under the cap gains one stamp line and its output is unreadable, exit 0. VERIFIED

src/libgb/file.c:1262-1270 re-emits every inherited history line and
the writer's own stamp with no length accounting; :647 is the
reader's cap (slurp_header stops at 1 MB and gb_hdr_parse binds what
lies inside). Because the writer emits in= last, the cut lands on
in= and every reader refuses the output, so the misread is a refusal
rather than a wrong shape; but the tool that wrote it exited 0.
Script: t09_header_cap.py.

    DEFECT  clip on a 1048575-byte header: rc=0, its output is 1049193 bytes and in says 'in: header declares no axes' (rc=1)

Consequence: a header can be driven past the cap by history alone
(13106 stamp lines of 80 bytes here; an inherited m8r history of
long command lines, or put= of long strings, gets there sooner), and
the tool that crosses it reports success; every downstream tool then
fails on an input that `gb why` will say is up to date. Fix:
gb_flush_header sizes the header it is about to emit and refuses
past GB_HDR_MAX with a message naming the history length; or the
reader refuses a header it had to truncate instead of parsing the
prefix. A packed stream whose text ends within 4 bytes of the cap is
also refused ("no binary separator") because the separator straddles
the cap; same fix.

### T10. Twelve per-trace or per-element tools hold the whole cube and their descriptions do not say so. VERIFIED

agc (data, ss, cnt: 20 bytes per element, tools/agc/main.c:154-156),
clip (:125), convolve (:140-142), correlate (:150), deburst (:339),
deco (:192-193), dip (:170-171), dix (:111), envelope (:102),
eventmask (:222-223), filter (:206), gain (:106), histogram (:94),
inmo (:188), dispersion (:190), beamsteer (:193): each mallocs gb_size() floats
(or more) and reads the cube before the first output byte, where
bandpass, detrend, fft1, fft3, psd, scale, cut, add, cat, headermath
stream blocks. CONTRIBUTING.md sect. 3 asks the description for "what
it holds in memory"; none of the twelve says. Scripts:
t10_whole_cube_memory.py (8 GB declared under a 4 GB
address-space cap) and mem_probe.py (resident set after 3 s on
a 2.5 GB declared pipe).

    DEFECT  agc        8 GB declared under a 4 GB cap: rc=1 'agc: out of memory'; toml mentions memory: False
    DEFECT  clip       8 GB declared under a 4 GB cap: rc=1 'clip: out of memory'; toml mentions memory: False
    DEFECT  gain       8 GB declared under a 4 GB cap: rc=1 'gain: out of memory'; toml mentions memory: False
            bandpass   8 GB declared under a 4 GB cap: rc=ran on '' (streams)
            cut        8 GB declared under a 4 GB cap: rc=0 '' (streams)

    pass B, 2.5 GB declared, killed after 3 s (mem_probe.py):
    clip 761 MB, deburst 804 MB, deco 1233 MB, dix 838 MB, envelope 1179 MB,
    eventmask 1548 MB, filter 2130 MB, gain 2135 MB, histogram 2387 MB,
    inmo 2130 MB (buffering); bandpass 160 MB, detrend 156 MB, fft1 217 MB,
    fft3 79 MB, psd 194 MB, scale 64 MB, add/cat/cut/headermath 3 to 7 MB.

Consequence: in the QC chain (eventmask, deburst, then bandpass and
detrend) the first two tools need the node to hold a day of the
array twice over (eventmask: data plus masks; deburst: data plus
scratch) while the two that follow stream; clip and gain, which are
per-element, need it once. Fix: the bandpass block pattern for the
per-trace tools (eventmask per window), a streaming pass for clip
and gain, and a sentence in each description meanwhile.

### T11. Sentences in tool.toml the code does not honour. VERIFIED

Script: t11_toml_parity.py.

    DEFECT  deburst on n1=1: rc=1 'deburst: axis 1 needs at least two samples'; the toml says "Any length of axis 1 is accepted"
    DEFECT  beamsteer ref=-3 on two receivers: rc=0 '' (accepted as the centroid, no message)
    DEFECT  disfil count=-1 number=0: rc=0, printed 5 lines
    DEFECT  gain tpow=nan: rc=0, output '0:             0            1          nan          nan'
    DEFECT  dip p0=nan: rc=0, output '0:           nan          nan          nan          nan          nan'

- deburst tool.toml "Any length of axis 1 is accepted" versus
  tools/deburst/main.c:328 (`nin < 2` refused).
- beamsteer tool.toml "ref= the reference receiver's index, 0-based"
  versus main.c:104 (`ref = gbcli_has ? gbcli_int : -1`) and :220
  (`if (ref >= 0)`): any negative ref is silently the centroid.
- disfil tool.toml "count= 0 means all", "number= values per line"
  versus main.c:128-131: a negative count is silently all, a
  non-positive number silently 1.
- gain tool.toml "tpow=0 epow=0 gpow=1 changes nothing and is
  refused" and dip "p0=3 starts outside |p| <= pmax=2" (a refusal
  example): tpow=nan and p0=nan pass those checks (main.c gain:74,
  dip:127 `fabs(p0) > pmax`) and write all-NaN outputs with exit 0.
- agc tool.toml "a window wider than its axis is refused": false
  above rect 1.07e9 (T3).
- attr main.c:164-169 comment versus :246-250 (T6).
- detrend tool.toml mem= "each thread holds three double copies of a
  trace" versus main.c:508-511: type=gauss holds 3 nin plus 4 nfft
  doubles with nfft >= 2 nin, eleven copies. SUSPECTED, read only.
- cut tool.toml min1= "lowest coordinate to zero": min1=nan is
  accepted and zeroes the whole axis (gbcli_axis_window
  `(int)ceil(nan)`, review 4.6 class), exit 0 (item 4 cell p).

Fix: the sentences or the checks, one each; `!(x > 0)` forms for the
NaN cases.

### T12. cat and interleave compute the grown axis in int. SUSPECTED

tools/cat/main.c:119 sums `nsum` in int64 and :152 stores
`(int)nsum`; tools/interleave/main.c:130 `oax.n = na * nin` in int.
Two inputs of n2 = 1.5e9 along axis=2 give nsum = 3e9: the cast
wraps to -1294967296 and gb_axis_set refuses after the output is
open (T7 shape), and for sums past 2^32 it wraps positive, so the
header declares a small n2 over a binary of every plane, exit 0.
Not run (12 GB of inputs); the arithmetic is on the cited lines.
Fix: refuse `nsum > INT_MAX` (and `(int64_t)na * nin`) before
gb_axis_set.

### T13. graph, grey and convert read what the C reader refuses. SUSPECTED (python side, outside this sub-review)

Item 1, file column: graph and grey return exit 0 with a picture on
esize=8 with native_float and on a 1048577-byte header, and convert
from=rsf to=su writes a .su on esize=8 and on d1=-0.004; the C tools
refuse the first two (size guard, cap). This is the 4.9 reader
divergence class with a new pair of tools; recorded for the python
sub-reviewer, not reproduced beyond the sweep cells.

## Coverage tables (sweep.py --items 1,2,3,4)

Legend: o refused cleanly (nonzero, stderr, no output), p accepted
and the output reads back, z accepted with a zero-element output,
S exit 0 with a missing or unreadable output, W nonzero with an
output file left, C crashed (signal), H hung (10 s), - not run.
Column heads are the first six letters of: base n1_zero n2_zero
n1_neg d1_neg d1_zero o1_nan o1_inf d1_inf esize8_float esize4_cplx
esize0 no_format bad_format hdr_1mb_under hdr_1mb_over trunc_bin
empty_bin empty_hdr missing_in overflow32 five_axis. The file column
passes the case as a named split file; the pipe column feeds the
packed stream on stdin. Outputs are pack=y through -o. fft3 gets the
complex rendering of every case; convert takes no pipe.


== item 1: hostile headers, file
              base n1_zer n2_zer n1_neg d1_neg d1_zer o1_nan o1_inf d1_inf esize8 esize4 esize0 no_for bad_fo hdr_1m hdr_1m trunc_ empty_ empty_ missin overfl five_a
add              p      z      z      o      p      p      p      p      p      o      o      p      p      o      S      S      o      o      o      o      o      p
agc              p      o      o      o      p      p      p      p      p      o      o      p      p      o      S      S      o      o      o      o      o      p
attr             p      o      o      o      p      p      p      p      p      o      o      p      p      o      p      p      o      o      o      o      o      p
bandpass         p      o      o      o      o      o      p      p      o      o      o      p      p      o      S      S      o      o      o      o      o      p
beamsteer        p      o      o      o      o      o      p      p      o      o      o      p      p      o      S      S      o      o      o      o      o      o
cat              p      z      z      o      p      p      p      p      p      o      o      p      p      o      S      S      o      o      o      o      o      p
clip             p      o      o      o      p      p      p      p      p      o      o      p      p      o      S      S      o      o      o      o      o      p
convert          p      o      o      o      p      p      o      o      o      p      o      p      p      o      p      p      o      o      o      o      o      p
convolve         p      o      o      o      o      o      p      p      o      o      o      p      p      o      S      S      o      o      o      o      o      p
correlate        p      o      o      o      o      o      p      p      o      o      o      p      p      o      S      S      o      o      o      o      o      p
cp               p      z      z      o      p      p      p      p      p      o      o      p      p      o      S      S      o      o      o      o      o      p
cut              p      o      z      o      p      p      p      p      p      o      o      p      p      o      S      S      o      o      o      o      o      p
dd               p      z      z      o      p      p      p      p      p      o      o      p      p      o      S      S      o      o      o      o      o      p
deburst          p      o      o      o      p      p      p      p      p      o      o      p      p      o      S      S      o      o      o      o      o      p
deco             p      o      o      o      p      p      p      p      p      o      o      p      p      o      S      S      o      o      o      o      o      p
detrend          p      o      z      o      o      o      p      p      o      o      o      p      p      o      S      S      o      o      o      o      o      p
dip              p      o      o      o      p      p      p      p      p      o      o      p      p      o      S      S      o      o      o      o      o      p
disfil           p      z      z      o      p      p      p      p      p      o      o      p      p      o      p      p      o      o      o      o      o      p
dispersion       p      o      o      o      o      o      p      p      o      o      o      p      p      o      S      S      o      o      o      o      o      o
dix              p      o      o      o      o      o      o      o      o      o      o      p      p      o      S      S      o      o      o      o      o      p
envelope         p      o      o      o      p      p      p      p      p      o      o      p      p      o      S      S      o      o      o      o      o      p
eventmask        p      o      o      o      p      p      p      p      p      o      o      p      p      o      S      S      o      o      o      o      o      p
fft1             p      o      o      o      o      o      p      p      p      o      o      p      p      o      S      S      o      o      o      o      o      p
fft3             p      o      o      o      p      p      p      p      p      o      o      p      o      o      S      S      o      o      o      o      o      p
filter           p      o      o      o      o      o      p      p      o      o      o      p      p      o      S      S      o      o      o      o      o      p
gain             p      o      o      o      p      p      p      p      p      o      o      p      p      o      S      S      o      o      o      o      o      p
graph            p      o      o      o      p      p      p      p      p      p      p      p      p      o      p      p      o      o      o      o      o      o
grey             p      o      o      o      p      p      o      o      o      p      o      p      p      o      p      p      o      o      o      o      o      o
headermath       p      p      z      o      p      p      p      p      p      o      o      p      p      o      S      S      o      o      o      o      o      p
histogram        p      o      o      o      p      p      p      p      p      o      o      p      p      o      p      p      o      o      o      o      o      p
in               p      p      p      o      p      p      p      p      p      o      o      p      p      o      p      p      o      o      o      o      o      p
inmo             p      o      o      o      o      o      C      o      o      o      o      p      p      o      S      S      o      o      o      o      o      p
interleave       p      o      o      o      p      p      p      p      p      o      o      p      p      o      S      S      o      o      o      o      o      o

== item 1: hostile headers, pipe
              base n1_zer n2_zer n1_neg d1_neg d1_zer o1_nan o1_inf d1_inf esize8 esize4 esize0 no_for bad_fo hdr_1m hdr_1m trunc_ empty_ empty_ missin overfl five_a
add              p      z      z      W      p      p      p      p      p      p      o      p      p      o      S      o      W      W      o      o      W      p
agc              p      o      o      o      p      p      p      p      p      p      o      p      p      o      S      o      o      o      o      o      o      p
attr             p      o      o      p      p      p      p      p      p      p      p      p      p      o      p      o      p      o      o      o      p      p
bandpass         p      o      o      o      o      o      p      p      o      p      o      p      p      o      S      o      W      W      o      o      W      p
beamsteer        p      o      o      o      o      o      p      p      o      p      o      p      p      o      S      o      o      o      o      o      o      o
cat              p      z      z      W      p      p      p      p      p      W      p      p      p      o      S      o      W      W      o      o      W      p
clip             p      o      o      o      p      p      p      p      p      p      o      p      p      o      S      o      o      o      o      o      o      p
convert          -      -      -      -      -      -      -      -      -      -      -      -      -      -      -      -      -      -      -      -      -      -
convolve         p      o      o      o      o      o      p      p      o      p      o      p      p      o      S      o      o      o      o      o      o      p
correlate        p      o      o      o      o      o      p      p      o      p      o      p      p      o      S      o      o      o      o      o      o      p
cp               p      z      z      W      p      p      p      p      p      p      p      p      p      o      S      o      p      p      o      o      p      p
cut              p      o      z      o      p      p      p      p      p      p      o      p      p      o      S      o      W      W      o      o      W      p
dd               p      z      z      W      p      p      p      p      p      p      p      p      p      o      S      o      p      p      o      o      p      p
deburst          p      o      o      o      p      p      p      p      p      p      o      p      p      o      S      o      o      o      o      o      o      p
deco             p      o      o      o      p      p      p      p      p      p      o      p      p      o      S      o      o      o      o      o      o      p
detrend          p      o      z      o      o      o      p      p      o      p      o      p      p      o      S      o      W      W      o      o      W      p
dip              p      o      o      o      p      p      p      p      p      p      o      p      p      o      S      o      o      o      o      o      o      p
disfil           p      z      z      p      p      p      p      p      p      p      p      p      p      o      p      o      p      z      o      o      p      p
dispersion       p      o      o      o      o      o      p      p      o      p      o      p      p      o      S      o      o      o      o      o      o      o
dix              p      o      o      o      o      o      o      o      o      p      o      p      p      o      S      o      o      o      o      o      o      p
envelope         p      o      o      o      p      p      p      p      p      p      o      p      p      o      S      o      o      o      o      o      o      p
eventmask        p      o      o      o      p      p      p      p      p      p      o      p      p      o      S      o      o      o      o      o      o      p
fft1             p      o      o      o      o      o      p      p      p      p      o      p      p      o      S      o      W      W      o      o      W      p
fft3             p      o      o      o      p      p      p      p      p      o      p      p      o      o      S      o      W      W      o      o      o      p
filter           p      o      o      o      o      o      p      p      o      p      o      p      p      o      S      o      o      o      o      o      o      p
gain             p      o      o      o      p      p      p      p      p      p      o      p      p      o      S      o      o      o      o      o      o      p
graph            p      o      o      o      p      p      p      p      p      p      p      p      p      o      p      p      o      o      o      o      o      o
grey             p      o      o      o      p      p      o      o      o      p      o      p      p      o      p      p      o      o      o      o      o      o
headermath       p      p      z      W      p      p      p      p      p      p      o      p      p      o      S      o      W      W      o      o      W      p
histogram        p      o      o      o      p      p      p      p      p      p      o      p      p      o      p      o      o      o      o      o      o      p
in               p      p      p      p      p      p      p      p      p      p      p      p      p      o      p      o      p      p      o      o      p      p
inmo             p      o      o      o      o      o      C      o      o      p      o      p      p      o      S      o      o      o      o      o      o      p
interleave       p      o      o      o      p      p      p      p      p      W      o      p      p      o      S      o      W      W      o      o      o      o

== item 2: early pipes (close = consumer closes; die = producer dies)
           close die
add            o   W
agc            o   o
attr           -   -
bandpass       o   W
beamsteer      o   o
cat            o   W
clip           o   o
convert        -   -
convolve       o   o
correlate      p   o
cp             o   p
cut            o   W
dd             o   p
deburst        o   o
deco           o   o
detrend        o   W
dip            o   o
disfil         -   -
dispersion     o   o
dix            o   o
envelope       o   o
eventmask      o   o
fft1           o   W
fft3           o   W
filter         o   o
gain           o   o
graph          -   -
grey           -   -
headermath     p   W
histogram      p   o
in             -   -
inmo           o   o
interleave     o   W

Reading the tables: every refusal on a file input is clean (no W in
the file column). The pipe column's W cells are T7 (streaming tools
on trunc_bin, empty_bin, overflow32, and the negative n), the S cells
in hdr_1mb_under/over are T9, the C cells are T2, and the p cells for
cp and dd on trunc_bin/overflow32 are review 4.2. esize8_float on a
pipe is accepted by every float tool (4.9 class: data_format wins on
a pipe, esize wins on a file). o1_nan, o1_inf, d1_neg and d1_zero are
propagated by most tools with exit 0 (the p cells); those that
derive an axis from d1 refuse it (bandpass, fft1, detrend,
dispersion, beamsteer, convolve, correlate, filter, dix). item 2:
close is a consumer that quits after 100 bytes (p there means the
whole output fit the 64 KB pipe buffer), die is a producer that stops
after half the binary (W is T7, p for cp and dd is 4.2).

== item 3: layouts
           pack_y_file pack_n_file pack_n_nodp pack_y_stdout pack_n_stdout auto_nodp_file split_readback moved_hdr overwrite
add                  p           p           o             p             p              o              p         p         p
agc                  p           p           o             p             p              o              p         p         p
bandpass             p           p           o             p             p              o              p         p         p
beamsteer            p           p           o             p             p              o              p         p         p
cat                  p           p           o             p             p              o              p         p         p
clip                 p           p           o             p             p              o              p         p         p
convolve             p           p           o             p             p              o              p         p         p
correlate            p           p           o             p             p              o              p         p         p
cp                   p           p           o             p             p              o              p         p         p
cut                  p           p           o             p             p              o              p         p         p
dd                   p           p           o             p             p              o              p         p         p
deburst              p           p           o             p             p              o              p         p         p
deco                 p           p           o             p             p              o              p         p         p
detrend              p           p           o             p             p              o              p         p         p
dip                  p           p           o             p             p              o              p         p         p
dispersion           p           p           o             p             p              o              p         p         p
dix                  p           p           o             p             p              o              p         p         p
envelope             p           p           o             p             p              o              p         p         p
eventmask            p           p           o             p             p              o              p         p         p
fft1                 p           p           o             p             p              o              p         p         p
fft3                 p           p           o             p             p              o              p         p         p
filter               p           p           o             p             p              o              p         p         p
gain                 p           p           o             p             p              o              p         p         p
headermath           p           p           o             p             p              o              p         p         p
histogram            p           p           o             p             p              o              p         p         p
inmo                 p           p           o             p             p              o              p         p         p
interleave           p           p           o             p             p              o              p         p         p

Layouts: pack=y and pack=n to a file, pack=y and pack=n to a
redirected stdout, the split output read back by name and after the
header was copied elsewhere (in= is absolute), and an existing target
overwritten without a word, all as documented; pack=n without
GB_DATAPATH and the default layout without it are refused before any
output exists. Nothing new here.

== item 4: parameter boundaries (only cells that are not o or p)
add           17 runs  
agc          122 runs  rect1='2147483647':C rect2='2147483647':C
attr          15 runs  
bandpass      49 runs  
beamsteer     75 runs  
cat           12 runs  
clip          37 runs  
convolve       1 runs  
correlate     12 runs  
cp             1 runs  
cut          532 runs  
dd            16 runs  
deburst       92 runs  
deco          46 runs  
detrend       94 runs  trendout='':W
dip           63 runs  rect1='2147483647':C rect2='2147483647':C niter='2147483647':H
disfil        24 runs  
dispersion   101 runs  
dix           10 runs  
envelope      10 runs  
eventmask     56 runs  pct='nan':C ramp='nan':C len='2147483647':C rect='2147483647':C maskout='':W
fft1          36 runs  
fft3          57 runs  
filter        11 runs  
gain          40 runs  
graph         49 runs  
grey          67 runs  
headermath     6 runs  
histogram     37 runs  n1='2147483647':H min='nan':C max='nan':C
in            10 runs  
inmo          18 runs  
interleave    13 runs

Boundaries: every declared parameter took its default, 0, -1,
2147483647, 2147483648, 1e2, 1.5, +5, " 5", abc and "" (ints), the
same plus 1e308, 1e400, inf and nan (floats), yellow, nope, Y, 1, 0,
abc and "" (bools), a repeat, and an undeclared name. The parser
refuses 2147483648, 1e2, 1.5, abc and "" for ints, abc and "" for
floats, "" and abc for bools, and every undeclared name, all before
any output; +5, " 5", yellow, nope and 1e400/inf/nan are accepted
(review 4.10). A repeated parameter takes the last value silently
(all tools). The C and H cells are T1, T3 and T4 (dip niter=INT_MAX
and histogram n1=INT_MAX are honest long runs, not defects); the W
cells are T5. Float values accepted with exit 0 that the toml would
lead a reader to expect refused: agc level=nan, clip clip=nan (a
no-op), gain tpow/epow/gpow=nan, dip p0=nan, detrend
smooth/conv/taper=nan, cut min1/max1=nan (whole axis), histogram
max=inf (writes d1=inf), dispersion fmin=nan, beamsteer fmin=nan.

## OpenMP determinism (omp_determinism.py), ADR 0018

Input 64 x 37 x 5 floats with NaN every 97th sample, +Inf and -Inf,
denormals 1e-40 and -1e-41, and 1e38, at OMP_NUM_THREADS unset, 1, 3,
7, 16, 7 with OMP_SCHEDULE=dynamic,1, and 16 with OMP_DYNAMIC=true,
both pack layouts, header (less in=) plus binary compared byte for
byte:

same  bandpass fhi=60              pack=y: 47590 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  bandpass fhi=60              pack=n: 47574 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  bandpass flo=5 fhi=40        pack=y: 47596 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  bandpass flo=5 fhi=40        pack=n: 47580 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  detrend spline               pack=y: 47592 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  detrend spline               pack=n: 47576 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  detrend gauss npass=2        pack=y: 47613 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  detrend gauss npass=2        pack=n: 47597 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  detrend mem=0.0001           pack=y: 47603 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  detrend mem=0.0001           pack=n: 47587 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  fft1                         pack=y: 49116 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  fft1                         pack=n: 49100 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  fft1 n1=100 opt=y            pack=y: 75766 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  fft1 n1=100 opt=y            pack=n: 75750 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  fft1 inv=y                   pack=y: 47719 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  fft1 inv=y                   pack=n: 47703 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  psd                          pack=y: 24659 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  psd                          pack=n: 24643 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  psd taper=none               pack=y: 24670 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  psd taper=none               pack=n: 24654 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  scale axis=1                 pack=y: 47587 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  scale axis=1                 pack=n: 47571 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  scale axis=2                 pack=y: 47587 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  scale axis=2                 pack=n: 47571 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  scale dscale=2               pack=y: 47589 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  scale dscale=2               pack=n: 47573 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  winselect keep=50            pack=y: 47595 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  winselect keep=50            pack=n: 47579 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  winselect stat=stalta lta=3  pack=y: 38141 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  winselect stat=stalta lta=3  pack=n: 38125 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  winselect keep=50 nan        pack=y: refused identically everywhere: ['winselect: no window has rms at or below nan; the quietest is nan']
same  winselect keep=50 nan        pack=n: refused identically everywhere: ['winselect: no window has rms at or below nan; the quietest is nan']
same  attr json=y (control)        pack=y: 137 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  attr json=y (control)        pack=n: 137 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  histogram n1=33 (control)    pack=y: 388 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
same  histogram n1=33 (control)    pack=n: 372 bytes identical at unset, 1, 3, 7, 16, 7 dynamic, 16 dyn
result: byte identical everywhere

Every threaded tool is byte identical across the sweep, in both
layouts, with non-finite and denormal data and a trace count that no
thread count divides. The winselect row on the NaN input refuses
identically at every thread count ("no
window has rms at or below nan; the quietest is nan", a %g message,
T6). No threaded tool carries a cross-thread reduction: each
parallel region is a static loop over independent traces or blocks
with a per-thread plan and scratch (bandpass main.c:242, detrend
:610, fft1 :380,:409, psd :233, scale :193, winselect :294), and the
thread count enters only the block size, so the contract holds by
construction; attr and histogram, the reduction-bearing tools, are
not threaded.

## Memory probe (mem_probe.py)


== pass A 8GB cap4: declared 1000000x2000 floats, RLIMIT_AS 4.0 GB, 6.0 s
add         rc=0       peak_rss=       3 MB  finished 
agc         rc=1       peak_rss=       0 MB  refused  agc: out of memory
attr        rc=killed  peak_rss=       3 MB  streams  
bandpass    rc=killed  peak_rss=     160 MB  streams  
cat         rc=0       peak_rss=       3 MB  finished 
clip        rc=1       peak_rss=       0 MB  refused  clip: out of memory
cp          rc=killed  peak_rss=       3 MB  streams  
cut         rc=0       peak_rss=       7 MB  finished 
dd          rc=killed  peak_rss=       3 MB  streams  
deburst     rc=1       peak_rss=       0 MB  refused  deburst: out of memory
deco        rc=1       peak_rss=       0 MB  refused  deco: out of memory
detrend     rc=killed  peak_rss=     156 MB  streams  
dip         rc=1       peak_rss=       0 MB  refused  dip: out of memory
disfil      rc=killed  peak_rss=       3 MB  streams  
dispersion  rc=1       peak_rss=       0 MB  refused  dispersion: out of memory
dix         rc=1       peak_rss=       0 MB  refused  dix: out of memory
envelope    rc=1       peak_rss=       0 MB  refused  envelope: out of memory
eventmask   rc=1       peak_rss=       0 MB  refused  eventmask: out of memory
fft1        rc=killed  peak_rss=     217 MB  streams  
fft3        rc=killed  peak_rss=      79 MB  streams  
filter      rc=1       peak_rss=       0 MB  refused  filter: out of memory
gain        rc=1       peak_rss=       0 MB  refused  gain: out of memory
headermath  rc=0       peak_rss=       7 MB  finished 
histogram   rc=1       peak_rss=       0 MB  refused  histogram: out of memory
in          rc=0       peak_rss=       0 MB  finished 
inmo        rc=1       peak_rss=       0 MB  refused  inmo: out of memory
psd         rc=killed  peak_rss=     194 MB  streams  
scale       rc=killed  peak_rss=      64 MB  streams  

== pass B 2.5GB cap6: declared 1000000x625 floats, RLIMIT_AS 6.0 GB, 3.0 s
add         rc=0       peak_rss=       3 MB  finished 
agc         rc=1       peak_rss=       0 MB  refused  agc: out of memory
attr        rc=killed  peak_rss=       3 MB  streams  
bandpass    rc=killed  peak_rss=     160 MB  streams  
cat         rc=0       peak_rss=       3 MB  finished 
clip        rc=killed  peak_rss=     761 MB  buffers  
cp          rc=killed  peak_rss=       3 MB  streams  
cut         rc=0       peak_rss=       7 MB  finished 
dd          rc=killed  peak_rss=       3 MB  streams  
deburst     rc=killed  peak_rss=     804 MB  buffers  
deco        rc=killed  peak_rss=    1233 MB  buffers  
detrend     rc=killed  peak_rss=     156 MB  streams  
dip         rc=1       peak_rss=       0 MB  refused  dip: out of memory
disfil      rc=killed  peak_rss=       3 MB  streams  
dispersion  rc=1       peak_rss=       0 MB  refused  dispersion: out of memory
dix         rc=killed  peak_rss=     838 MB  buffers  
envelope    rc=killed  peak_rss=    1179 MB  buffers  
eventmask   rc=killed  peak_rss=    1548 MB  buffers  
fft1        rc=killed  peak_rss=     217 MB  streams  
fft3        rc=killed  peak_rss=      79 MB  streams  
filter      rc=killed  peak_rss=    2130 MB  buffers  
gain        rc=killed  peak_rss=    2135 MB  buffers  
headermath  rc=0       peak_rss=       7 MB  finished 
histogram   rc=killed  peak_rss=    2387 MB  buffers  
in          rc=0       peak_rss=       0 MB  finished 
inmo        rc=killed  peak_rss=    2130 MB  buffers  
psd         rc=killed  peak_rss=     194 MB  streams  
scale       rc=0       peak_rss=      64 MB  finished

## Well built

- The measurable-binary guard (file.c:767): every truncated, empty,
  oversized, esize-inconsistent or overflowing shape on a named file
  is refused by all 33 tools before an output exists; the file
  column of item 1 has no W, S or C.
- The parser: unknown parameters, `n1 = 10` with spaces, ints given
  as 1.5, 1e2, 2147483648 or abc, and empty bools are refused with
  one line before any output; refusals never leave a file.
- OpenMP: the same bytes at 1, 3, 7, 16 threads, unset, dynamic
  schedule and OMP_DYNAMIC, both layouts, with NaN, Inf and denormals
  (above).
- The primary-output same-file guard refuses `clip a.rsf a.rsf`
  before opening anything.
- Layouts: pack=n on a pipe and no GB_DATAPATH are refused before
  output; a split output reads back by name and after the header
  moves; the mirror path is invertible as ADR 0013 says.
- bandpass, detrend, fft1, fft3, psd, scale stream blocks and
  add, cat, cut, headermath, cp, dd move an 8 GB pipe in a few MB.
- The reader's cap lands on in= for every gabbro-written file, so a
  header past 1 MB is a refusal, never a wrong shape (T9 is the
  writer's side).
- fft1's round trip restores the typed axis through the fft1_ keys;
  every derived axis in the 33 goes through gb_snap (fft1, fft3,
  psd, correlate, dispersion, beamsteer, histogram).
- deco refuses a singular solve by trace number and keeps a dead
  trace dead; dix refuses a negative squared interval velocity by
  sample; dispersion refuses a two-sided gather without side=.
- The hostile headers d1=0, d1<0, esize=0, no data_format are read
  consistently by all 33 (propagated, or refused where an axis is
  derived), and a five-axis input is handled by every tool that does
  not assume three (beamsteer, dispersion and interleave refuse it by
  name).

## Could not assess

- convert, graph, grey beyond their CLI face (python, T13 recorded
  for the python sub-review).
- T12 at the sizes that trigger it (12 GB of inputs).
- arm64 behaviour of the (int) conversions in T1, T2, T4 (x86-64
  only here; review 4.6 says the two differ).
- CUDA and SLURM paths; `make test` was not run (review only).
- The maintainer's ruling on esize versus data_format (review 4.9):
  the esize8_float and esize4_cplx columns are recorded, not judged.

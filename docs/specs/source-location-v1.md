# Source location from correlation lags: spec, v1

Updated 2026-12-06 01:25 MST

**Changed 2026-12-05 23:26 MST, issue #270, ruled by the maintainer on
2026-12-05: the only block of a volume is read when `block=` is not
given.** `xcorr` of one component names its one block `self`, and the
default ZZ refused that volume, the simplest chain there is. With no
`block=`, `pairasym` and `backproject` now read the only block of a
volume of one block and one name, whatever the name. Several blocks
with no ZZ are refused as before, in a line that now ends with the
values to give. The refusal of issue #368 stays, and a `block=` that
is given behaves as before (sect. 2; ADR 0072, the amendment of
2026-12-05). S3 and S6 hold it.

**Changed 2026-12-04 00:11 MST, issue #368: a list that no longer matches its
blocks is refused.**
A rotated volume names its blocks in `xcorr_blocks=`, and item 5 of
ADR 0072 held a block given by name to its kernel. Two ways around
it read a block with a kernel its name rules out, or another block,
at exit 0: `block=0`, which the list names RR, was read with
`kernel=j0`; and a volume windowed on axis 4 kept every name over
one block, so the default ZZ, or any name, resolved to its index in
the old list and read another block. The maintainer ruled on
2026-12-03 to refuse both before 1.0.0 (ADR 0072, the amendment of
2026-12-04). `pairasym` and `backproject` read the block
through `pickdisp`'s rule and have no kernel, so for them the
change is the second: a volume whose list holds another count of
names than it has blocks is refused in one line that names the
file and both counts (sect. 2). S3 and S6 hold it.

**Changed 2026-12-03 23:19 MST, issue #271: D14 no longer reaches
`pickdisp`'s `ref=`.** D14 kept a `recs=` of one axis and an even
count readable as pairs, and `pickdisp` took the same rule for `ref=`
because it reads both by one function. `pickpanel` writes its curve
on one axis, a velocity per frequency bin, and the pickdisp manual
pointed to it for the reference, so a rising curve of an even count
was read as (velocity, velocity) points at exit 0. The maintainer's
ruling of 2026-12-03: `ref=` must have $n_1 = 2$, as in `ftan` and
`eikonal`, and one axis is refused in a line that names the file and
its count. `recs=` keeps D14 as ruled. D14 has the amendment and S15
the test.

**Changed 2026-12-03 14:18 MST, issue #195: a double volume gives double
output.** `pairasym` read a double volume and wrote its table as
float32, so float64 work was narrowed at its write. It now writes
`native_double` when the volume is double, computed in double
throughout as before; a float or int volume gives the float table,
the same to the byte. `recs=` is a table of the stations and does
not decide the type (sect. 2). S22 is the test, and S17's double
case now expects double. `srclocate` does the same for a double
table, its cost map, `vout=` and `bestout=` (2026-12-03 14:26 MST); S23 is its
test.
`backproject` does the same for a double volume, its maps and
`peakout=`, and holds the kept envelopes in double for it, in
float32 for a float volume as before (2026-12-03 14:39 MST); S24 is its test.
Sect. 2 now gives `bestout=` and `peakout=` the type of their input
where it said float only (2026-12-03 17:54 MST).

**Changed 2026-12-02 15:00 MST, issue #135: `backproject_vels=` holds the
velocities as given.** The key was written with python's `g` format,
six significant digits, so `vels=1234.5678,666.66667,1000` gave maps
whose key said "1234.57,666.667,1000". The maintainer's ruling of
2026-12-02: a velocity is written as before wherever the six digits
read back as it, and with every digit it needs otherwise, so that no
key that held its velocities exactly moves (sect. 2). D20 has the
cases and S21 is the test.

**Changed 2026-12-02 14:57 MST, issue #133: `srclocate` checks its table on
both sides.** The table was read with one check, that no master is
negative: a receiver of $-1$ passed and python took it as the last
station, an index that was NaN was cast to an integer the platform
chose (0 on arm64), one NaN peak lag among the pairs fitted made every
cost NaN and the grid's first node was named the best source at exit
0, and a table of no rows ended in a python traceback. The
maintainer's ruling of 2026-12-02 refuses the NaN peak lag and checks
an index before the cast. Now a row whose master or receiver is not a
station of `recs=` is refused, both sides alike, in one line that
names the row; an index that is not finite is refused before the
cast; a NaN peak lag of a pair fitted is refused; and a table of no
rows is refused in one line (sect. 2). A sound table gives what it
gave, to the bit. D19 has the cases and S20 is the test.

**Changed 2026-12-02 14:54 MST, issue #132: a negative `seed=` is refused where
a subset is drawn.** `seed=` was not checked. With every pair used it
was not read and the tools ran; once `nsub=` was below the number of
pairs it reached numpy's `default_rng`, which takes no negative seed,
and the run ended in a python traceback. The maintainer's ruling of
2026-12-02: a negative seed is refused in one line where the tool
draws with it, and where no draw is made it is not used and not
refused, as before (sect. 3 items 6 and 7). Nothing a seed of zero or
more gives moves. D18 has the cases and S19 is the test.

**Changed 2026-12-02 14:51 MST, issue #131: a velocity, grid step or margin
that is not finite is refused.** The checks of these parameters were
comparisons, which NaN passes, and an infinity passed them too:
`backproject` with `vels=nan` or `vels=inf` and `srclocate` with
`vmax=inf` wrote maps and a best source that meant nothing at exit 0,
and a NaN `dx=`, `dy=` or `margin=`, or `margin=inf`, ended in a
python traceback. The maintainer's ruling of 2026-12-02: each of
`vels=`, `vmin=`, `vmax=`, `dx=`, `dy=` and `margin=` that is not
finite is refused in one line that names it, while `dmax=inf` and
`pairasym`'s `vhi=inf`, which give right answers, keep working
(sect. 2). Finite values are checked as before. D17 has the cases and
S18 is the test.

**Changed 2026-12-02 14:47 MST, issue #130: complex data is refused.** The
manuals said "Float data only." and the tools read whatever format
they were given as numbers: a complex volume was measured on its real
part, its imaginary part dropped with numpy's `ComplexWarning` as the
only notice, at exit 0, and a complex `recs=` or table the same. The
maintainer's ruling of 2026-12-02: a complex volume, `recs=` or table
is refused in one line that names the file, int and double files keep
being read as numbers, since they give right answers, and the manuals
say "real data (float, double or int); complex is refused" (sect. 2).
No real file moves. D16 has the cases and S17 is the test.

**Changed 2026-12-02 14:42 MST, issue #127: a station that is not at a finite
place.** A coordinate of `recs=` that was NaN or infinite reached the
grid builder of `srclocate` and `backproject`, which ended in a python
traceback from `np.arange`, and `pairasym` lost that station's pairs:
for a NaN in silence, since a NaN distance fails `dmin=`, and for an
infinity under the count of pairs whose window holds no lag. The
maintainer's ruling of 2026-12-02: `srclocate` and `backproject`
refuse such a station in one line that names it, and `pairasym` drops
its pairs and counts them on a line of their own (sect. 3, the pairs).
A table whose coordinates are all finite gives what it gave, to the
bit. D15 has the cases and S16 is the test.

**Changed 2026-12-02 14:39 MST, issue #124: a `recs=` of two axes must have
$n_1 = 2$.** The three tools read `recs=` as a flat list of $x$, $y$
pairs whatever its axes, so a station table of $n_1 = 3$ ($x$, $y$,
depth) was read across its columns: `srclocate` fitted a source to the
scrambled coordinates at exit 0, `pairasym` ended in a python traceback
where the count of values was odd, and took a table of $n_1 = 3$,
$n_2 = 4$ as six stations. The maintainer's ruling of 2026-12-02: a
table of two axes or more must have $n_1 = 2$, else it is refused in
one line that names the file and its $n_1$; one axis of an even count
is read as pairs in order, as before (sect. 2). `pickdisp` takes the
same rule for its `recs=` and `ref=`. Every table that was read before
and has $n_1 = 2$, or one axis, is read as before, to the bit. D14 has
the cases and S15 is the test.

**Changed 2026-12-01 14:33 MST, issue #137: `srclocate`'s summary says how many pairs
are one-sided and how many of them are fitted.** When `nsub=` made the
tool fit a subset, its last line on stderr gave the size of the subset
as the number of one-sided pairs: "4 one-sided pairs of 15" where 15
are one-sided and 4 are fitted. With a subset drawn the line now reads
"4 pairs fitted of 15 one-sided, of 15", as `backproject` says "3 pairs
of 5 that pass, of 15". With no subset drawn the line is the same to
the byte as before, and so is every file the tool writes in either
case (sect. 3 item 6). D13 has the case and S14 is the test.

**Changed 2026-12-01 14:27 MST, issue #136: a band that holds no frequency of the
transform is refused.** With `flo=` and `fhi=` between two frequencies
of the transform, or below its first, $W$ of sect. 3 item 1 is zero at
every frequency and the band-passed trace is zeros. `pairasym` wrote a
table of zero asymmetries, ratios and energies and exited 0;
`backproject` said that no pair passes and advised a lower `smin=`,
and with `smin=0` wrote maps of zeros. Both now say in one line that
the band holds no frequency of the transform and how far apart its
frequencies are, and stop (sect. 3 item 1). A band that holds one
frequency or more is measured as before, to the bit. D12 has the
cases and S13 is the test.

**Changed 2026-12-01 14:24 MST, issue #128: a file that cannot be read or written is
refused in one line.** A volume, a `recs=` or a table that does not
exist, a folder given as a file, and an output whose folder cannot be
made each ended in a python traceback of 17 to 20 lines, since the
three tools caught their own refusals and not the system's. They now
say it as they say every other refusal, the tool's name and the
system's own sentence, which names the file, with exit status 1, as
`hypoloc` and `ddreloc` do since #86. `srclocate` given `-` as its
table says what it says of a table that is not named. Nothing a
readable file gives moves. D11 has the cases and S12 is the test.

**Changed 2026-12-01 01:56 MST, issue #134: `backproject` drops a pair of
stations at one point and counts it.** The lag a point source gives
such a pair is zero at every node, for every velocity and sign, so the
pair says nothing of the source. `pairasym` dropped and counted it;
`backproject` stacked it, which added the same constant to every node
of every map and lowered every ratio of a peak to its map's median,
and with every station at one point it wrote a flat map and exited 0.
The maintainer's ruling of 2026-12-01 01:33 MST: `backproject` drops
the pair and counts it on stderr, as `pairasym` does (sect. 3, the
pairs). With no pair left it says so and stops. D10 has the
measurements and S11 is the test.

**Changed 2026-12-01 01:55 MST, issue #125: a pair whose two windows do not
hold the same lags of the volume is dropped and counted.** A pair was
dropped only when both of its windows were outside the volume, and
the energy of a window the volume holds less of was summed over what
there was. On a lag axis cut shorter on one side (lags of -1 to 20 s)
exactly symmetric arrivals were written with asymmetries of +0.64 to
+1.00 and high ratios, nothing was counted, and `srclocate` fitted
the ten pairs as one-sided. The maintainer's ruling of 2026-12-01
01:33 MST: such a pair is dropped and counted on stderr, the lag axis
is not refused, and a pair whose windows are cut alike on both sides
is measured as before. Since the two windows are mirrors (#126), they
hold the same lags of the volume exactly when they hold the same
number of its samples, and that is the test (sect. 3 item 3). D9 has
the measurements and S10 is the test.

**Changed 2026-12-01 01:51 MST, issue #126: the two windows are mirrors sample
for sample.** The windows were tested on the lags as floats, each side
for itself, and `o1 + d1 * l` is not odd about zero to the last bit: an
edge $d/v_\mathrm{lo}$ or $d/v_\mathrm{hi}$ that fell on a sample was
kept on one side and dropped on the other, so on a regular array with
round velocities an exactly even correlation was written with $E_+$
unlike $E_-$ and an asymmetry of up to 0.16. The windows are now ranges
of samples about the sample, or the half sample, nearest zero lag, each
the mirror of the other, with an edge on a sample kept on both sides
(sect. 3 item 3). Where no edge is within $10^{-9}$ of a sample every
output is the same to the bit, and no output of S1 to S8 or of the
manuals' examples moves. D8 has the construction, the tolerance, what
is done where zero lag is not on a sample, and the measurements; S9 is
the test.

**Changed 2026-12-01 01:46 MST, issue #123: no quotient has a floor under its
divisor.** The sum $E_+ + E_-$ under the asymmetry, the noise under the
signal-to-noise ratio and the root mean square `backproject` divides an
envelope by were each held to at least $10^{-30}$, an absolute number
in the unit of the volume or of its square. A one-sided pair of a
volume with amplitudes near $10^{-17}$ was written with an asymmetry
of 0.006 where its own two energies give 0.9999, and `srclocate` then
found no one-sided pair in the table; near $10^{-30}$ the ratio had
fallen as well and `backproject` kept no pair. Each quotient is now
taken as it is, and is zero where its divisor is zero (sect. 3 items 3,
4, 7 and 8), so no result of the three tools depends on the unit of the
volume. Where no divisor was under the floor every output is the same
to the bit. D7 has the measurements and S8 is the test.

**Status: accepted 2026-11-17, every default and flagged item as proposed.** Written by the agent on the maintainer's
instruction of 2026-11-15 ("Those tools need to be in gabbro. Do
that now"), after it listed the noise-source locators of the 2023
Kilauea work. The spec lands in the same draft pull requests as the
three tools it specifies, so the approval ADR 0068 asks for before
any code is given in the maintainer's review of those requests
rather than before them; sect. 8 lists what that review rules on.

## 1. Three tools, and where they land

The 2023 Kilauea chain located a persistent noise source from the
correlations themselves, in three steps the maintainer wrote as
scripts (`Kilauea_ambient/SRCTEST/`, read in full on 2026-11-15 at
`f868090`): the causal against acausal energy of every pair
(`src_asym.py`), a point source fitted to the peak lags of the
one-sided pairs (`src_locate.py`), and the correlation envelopes
stacked on a source grid (`backproject.py`). They put the 1.2 to
2 Hz source 250 m from the centroid of the 2018 collapse footprint
(`SRCTEST/RESULTS.md`). This spec makes them three tools:

- `pairasym`: per pair, the energy of the band-passed envelope on
  each side of zero lag inside a velocity window, their asymmetry,
  the lag of the largest envelope peak, the apparent velocity, and
  a signal-to-noise ratio.
- `srclocate`: a point source and a velocity fitted by grid search
  to the peak lags of the one-sided pairs `pairasym` wrote.
- `backproject`: the normalised envelopes of every pair that passes
  a signal-to-noise gate, read at the lag a source at each grid
  point would produce, averaged, per velocity.

All three land in the core as python-seam tools (numpy only), CPU,
no GPU twin. ADR 0046 admits the seam for a translation whose value
is in staying close to its source, which these are: the source is
three numpy scripts whose numbers are on record, and the tools keep
their arithmetic (sect. 3) so that a run on the Kilauea cube can be
held against `RESULTS.md`. ADR 0014 and 0015 put single-purpose CPU
programs in the core registry. A GPU `backproject` is a later
question (sect. 5).

## 2. Interface

**The correlation volume** (`pairasym`, `backproject`): what
`xcorr domain=time` writes, lag on axis 1 ($o_1 < 0$, $d_1 > 0$),
receivers on axis 2, masters on axis 3, blocks on axis 4, every
station a master ($n_3 = n_2$), `block=` by the name in
`xcorr_blocks=` or by index, and with no `block=` `ZZ` where the
list names it, the only block of a volume of one block whatever its
name (`xcorr` names the block of one component `self`), or block 0
where the header has no list: `pickdisp`'s reading,
unchanged, which refuses a list with another count of names than
the volume has blocks, as a window of axis 4 leaves (issue #368),
and, with no `block=`, several blocks with no `ZZ`, in a line that
ends with the values to give (issue #270). `recs=`: real, $n_1 = 2$ ($x$, $y$ in metres),
$n_2$ = receivers; a table of two axes or more with another $n_1$ is
refused, and one axis of an even count is read as $x$, $y$ pairs in
order, trailing axes of one sample not counted (D14). Pairs are
$(m, r)$ with $r > m$, in that order, as `pickdisp` writes them.
Every input of the three tools, the volume, `recs=` and the table, is
real data (float, double or int), read as numbers; a complex one is
refused in one line that names the file, or stdin (D16).

**`pairasym`**: `flo=`, `fhi=` (Hz) and `vlo=`, `vhi=` (m/s) must be
given; `taper=` (0.1), `dmin=` (0), `dmax=` (no limit), `guard=`
(2 s), `nnoise=` (10). Output: float, double when the volume is
double (issue #195; `recs=` does not decide), $n_1 = 9$ (master, receiver,
distance in m, asymmetry, peak lag in s, apparent velocity in m/s,
signal-to-noise ratio, causal energy, acausal energy), $n_2$ = kept
pairs.

**`srclocate`**: the input is `pairasym`'s output; `recs=` must be
given, and so must `dx=` (m), `vmin=`, `vmax=` (m/s). `dy=` (`dx=`),
`margin=` (0 m), `nv=` (17), `amin=` (0.5), `smin=` (3), `nsub=`
(40000), `seed=` (1), `sign=` (`1`; `-1`, `both`), `refx=`, `refy=`
(off). Output: the cost map, float, double when the table is double
(issue #195; `recs=` does not decide, nor does it for `vout=` and
`bestout=`), $n_1$ = $x$, $n_2$ = $y$ at the
grid nodes, the median absolute lag residual in s. `vout=`: the
signed velocity of each node's minimum, the map's axes.
`bestout=`: float, double when the table is double, $n_1 = 8$ ($x$,
$y$, velocity, sign, residual,
diffuse residual, reference residual, pairs used). The table must
hold a row; the master and the receiver of every row must be finite
and name stations of `recs=`, and the peak lag of every pair fitted
must be a number. A table that breaks one of these is refused in one
line that names the row (D19).

**`backproject`**: `flo=`, `fhi=`, `vlo=`, `vels=` (a comma list in
m/s) and `dx=` must be given; `taper=`, `dmin=`, `dmax=`, `guard=`,
`nnoise=` as `pairasym`; `smin=` (3), `nsub=` (400000), `seed=` (2),
`dy=`, `margin=`, `sign=` (`1`; `-1`, `both`). Output: float, double
when the volume is double (issue #195; neither `recs=` nor `vels=`
decides, nor for `peakout=`),
$n_1$ = $x$, $n_2$ = $y$, $n_3$ = velocity (an index axis, the
values in the header key `backproject_vels=`, each with six
significant digits where they read back as the velocity given, and
with every digit it needs otherwise, D20), $n_4$ = sign (one or two,
$+1$ first), the mean normalised envelope. `peakout=`:
float, double when the volume is double, $n_1 = 6$ (velocity, sign,
$x$, $y$, peak, peak over the
map's median), one column per map.

The two grid tools share one grid: nodes at
$x_{\min} -$ `margin=` $+ i\thinspace$`dx=` while below
$x_{\max} +$ `margin=`, the same in $y$, with $x_{\min}$ and
$x_{\max}$ the extent of `recs=` (the scripts' `np.arange`).
The grid's `dx=`, `dy=` and `margin=`, `srclocate`'s `vmin=` and
`vmax=` and every velocity of `backproject`'s `vels=` must be finite
numbers; one that is not is refused in one line that names it. An
infinite `dmax=`, or `pairasym`'s `vhi=`, is a right answer and is
taken (D17).

## 3. Definitions, pinned

Per pair $(m, r)$ at distance $d = \lVert x_r - x_m \rVert$ with
$d_{\min} \le d \le d_{\max}$ and $d > 0$, the trace $c(\tau_l)$,
$\tau_l = o_1 + l\thinspace d_1$, $l = 0, \dots, n_1 - 1$; a pair of
stations at one point, $d = 0$, is dropped and counted on stderr by
`pairasym` and by `backproject` (D10). A station of `recs=` whose
$x$ or $y$ is not finite has no distance: `pairasym` drops its pairs
and counts them on their own line, and `srclocate` and `backproject`,
whose grid spans the stations, refuse it in one line that names it
(D15):

1. **The band.** $N$ is the smallest power of two not below
   $2 n_1$. $u = \mathrm{irfft}(\mathrm{rfft}(c, N)\thinspace W)$ truncated
   to $n_1$ samples, with $W(f)$ one on $[f_\mathrm{lo}, f_\mathrm{hi}]$,
   $\tfrac12(1 - \cos(\pi (f - a)/(f_\mathrm{lo} - a)))$ on
   $[a, f_\mathrm{lo})$ with $a = f_\mathrm{lo}(1 - \epsilon)$,
   $\tfrac12(1 + \cos(\pi (f - f_\mathrm{hi})/(b - f_\mathrm{hi})))$ on
   $(f_\mathrm{hi}, b]$ with $b = f_\mathrm{hi}(1 + \epsilon)$, and
   zero elsewhere; $\epsilon$ is `taper=`. The frequencies of the
   transform are $k/(N d_1)$, $k = 0, \dots, N/2$; a band for which
   $W$ is zero at every one of them leaves nothing to measure, and
   `pairasym` and `backproject` refuse it in one line (D12).
2. **The envelope.** $U = \mathrm{fft}(u, N)$; bins $1$ to
   $N/2 - 1$ doubled, bins above $N/2$ zeroed;
   $e = \lvert \mathrm{ifft}(U) \rvert$ truncated to $n_1$.
3. **The windows** (`pairasym`). Lags are counted in samples from
   $l_0 = m/2$, $m = \operatorname{rint}(-2\thinspace o_1/d_1)$: the
   sample, or the half sample, nearest zero lag, and zero lag itself
   when that is on a sample or half-way between two. With
   $k_\mathrm{lo} = d/(v_\mathrm{hi}\thinspace d_1)$ and
   $k_\mathrm{hi} = d/(v_\mathrm{lo}\thinspace d_1)$,
   $W_+ = \lbrace l : k_\mathrm{lo} - 10^{-9} \le l - l_0 \le k_\mathrm{hi} + 10^{-9}\rbrace$
   and $W_-$ is its mirror
   $\lbrace l : k_\mathrm{lo} - 10^{-9} \le l_0 - l \le k_\mathrm{hi} + 10^{-9}\rbrace$,
   sample $l$ of the one against sample $m - l$ of the other. These
   are the lags $d/v_\mathrm{hi} \le \pm\tau_l \le d/v_\mathrm{lo}$,
   an edge that falls on a sample kept on both sides, whatever the
   rounding of $o_1 + l\thinspace d_1$ (D8).
   $E_\pm = \sum_{W_\pm} e_l^2$, the asymmetry
   $a = (E_+ - E_-)/(E_+ + E_-)$, zero when both are zero. The peak
   $l^* = \arg\max_{W_+ \cup W_-} e_l$, the first on a tie; the peak
   lag $\tau^\ast = \tau_{l^\ast}$; the apparent velocity
   $d/\max(\lvert\tau^\ast\rvert, d_1)$. Of each window the volume
   holds the samples with $0 \le l < n_1$, $n_+$ of $W_+$ and $n_-$ of
   $W_-$. A pair is measured when the two windows hold the same lags
   of the volume, which, the windows being mirrors, is when
   $n_+ = n_- > 0$; a pair with $n_+ = n_- = 0$ and a pair with
   $n_+ \ne n_-$ are dropped and counted on stderr, each kind on its
   own line (D9).
4. **The signal-to-noise ratio.** The noise samples
   $F = \lbrace l : \lvert\tau_l\rvert > d/v_\mathrm{lo} + g\rbrace$, $g$ the
   `guard=`; when $\lvert F\rvert \ge$ `nnoise=`,
   $\mathrm{snr} = e_{l^\ast} / \sqrt{\operatorname{mean}\nolimits_F\thinspace u_l^2}$,
   zero when that mean is zero; else 0.
   `backproject` takes its peak over
   $\lbrace l : \lvert\tau_l\rvert \le d/v_\mathrm{lo}\rbrace$ instead of
   $W_\pm$, and keeps a pair whose ratio is at least `smin=`.
5. **The lag convention.** `xcorr` puts energy arriving at the
   master later at positive lag. A source at $s$ heard at speed $v$
   therefore puts pair $(m, r)$'s arrival at
   $\hat\tau = \sigma\thinspace(\lVert s - x_m\rVert - \lVert s - x_r\rVert)/v$
   with $\sigma = +1$; `sign=-1` takes $\sigma = -1$ for a volume of
   the opposite convention, and `sign=both` scans both, as the
   scripts did (D1).
6. **The point-source fit** (`srclocate`). The one-sided pairs are
   those with $\mathrm{snr} \ge$ `smin=` and
   $\lvert a\rvert \ge$ `amin=`; when there are more than `nsub=`,
   `nsub=` of them are drawn without replacement by numpy's
   `default_rng(seed)`, and the summary on stderr gives both counts,
   the pairs fitted and the one-sided pairs they are drawn from (D13).
   The generator takes a seed of zero or more: a negative `seed=` is
   refused in one line when a draw is made, and is not used, nor
   refused, when none is (D18).
   The velocities are `nv=` values evenly from
   `vmin=` to `vmax=`. At each node, the cost is the minimum over
   $(\sigma, v)$ of $\operatorname{median}\nolimits_k \lvert \tau_k^* - \hat\tau_k\rvert$;
   the best is the first minimum in the order ($y$, $x$, $\sigma$
   with $+1$ first, $v$ ascending), the scripts' loop order. The
   diffuse residual is
   $\min_v \operatorname{median}\nolimits_k \lvert\thinspace\lvert\tau_k^*\rvert - d_k/v\rvert$.
   With `refx=`, `refy=`, the reference residual is the cost at the
   node nearest the reference point, and stderr reports the share
   of one-sided pairs whose $\mathrm{sign}(a)$ equals
   $\sigma\thinspace\mathrm{sign}(\lVert x_\mathrm{ref} - x_m\rVert - \lVert x_\mathrm{ref} - x_r\rVert)$
   (0.5 is no directionality).
7. **The back-projection** (`backproject`). Each kept envelope is
   divided by its root mean square over
   $\lbrace l : \lvert\tau_l\rvert \le d/v_\mathrm{lo}\rbrace$, and is
   zero at every lag when that is zero; when more than `nsub=` pairs
   pass, `nsub=` are drawn as in item 6. At each node,
   velocity and sign, the map is the mean over the pairs of the
   normalised envelope at sample $\mathrm{rint}((\hat\tau - o_1)/d_1)$,
   a sample outside the volume contributing zero (D3). `peakout=`
   gives each map's first maximum and the ratio of that maximum to
   the map's median.
8. **The unit of the volume.** The asymmetry, the ratio and the
   normalised envelope are quotients of two quantities of one trace.
   Each is taken with no floor under its divisor, so every result of
   the three tools is the same at every scale of the volume, the two
   energies apart, which carry the unit squared (D7).

## 4. Verification, the plan this spec is

Numpy constructions from sect. 3, `rtol=1e-5` unless said:

- **S1, one-sided arrivals**: three stations on a line, a
  band-limited wavelet at $+d/800$ s on every pair: `pairasym`
  gives an asymmetry above 0.99, a peak lag within one sample of
  $d/800$, an apparent velocity within one sample's worth of 800,
  and the whole table equals a numpy evaluation of items 1 to 4.
- **S2, symmetric arrivals**: the same wavelet at $\pm d/800$: the
  asymmetry is within $10^{-3}$ of zero.
- **S3, the gates**: a pair outside `dmin=`/`dmax=` is absent; a
  window wholly beyond the volume drops its pair and stderr counts
  it; fewer than `nnoise=` noise samples give a ratio of 0;
  `block=` by name and by index read the same block; $n_3 \ne n_2$
  refuses.
- **S4, exact recovery** (`srclocate`): stations scattered over a
  box, a source on a grid node and a velocity in the scan, the
  table written with $\tau^* = \hat\tau$ exactly: the best node is
  the source's, the velocity the source's, the residual zero to
  float32 rounding, and the diffuse residual positive. The same
  lags negated under `sign=-1`, and under `sign=both`, return the
  same node with $\sigma = -1$.
- **S5, the cost map** equals a numpy brute force of item 6 on a
  noisy table, and `nsub=` with `seed=` draws the scripts' subset.
- **S6, the back-projection** (`backproject`): wavelets placed at
  $\hat\tau$ of a source on a grid node: the map of the source's
  velocity peaks at that node, and the maps equal a numpy
  evaluation of item 7.
- **S7, real data**: the Kilauea `owills` ZZ cube at 1.2 to 2 Hz,
  black-box on Wendian, against `SRCTEST/RESULTS.md` (best source
  250 m from the footprint centroid). Real data holds the veto.
- **S8, the unit of the volume** (#123): wavelets at the lags of a
  source on a grid node, every sample of the volume a multiple of
  $2^{-20}$ and none zero, so that a power of two scales it exactly
  in float32. At $2^{-100}$ and $2^{100}$ times the volume,
  `pairasym`'s asymmetries, peak lags, apparent velocities and
  ratios, `srclocate`'s cost map on that table and `backproject`'s
  maps are those of the volume itself to the bit; at $2^{-30}$ and
  $2^{30}$ the two energies are the volume's times $4^{-30}$ and
  $4^{30}$ to the bit.
- **S9, mirrored windows** (#126): four stations 400 m apart on a
  line, a lag step of 0.05 s and the window of 500 to 2000 m/s, so
  that every edge is on a sample, and traces exactly even about zero
  lag, with zero lag on a sample and half-way between two: `pairasym`
  writes $E_+$ equal to $E_-$ and an asymmetry within $10^{-12}$ of
  zero, and its table equals the numpy evaluation of item 3 with both
  edge samples in each window (at 400 m, samples 4 to 16 from zero
  lag).
- **S10, a lag axis cut shorter on one side** (#125): the wavelets
  of S2 on pairs of 600, 1900 and 2500 m, the lags below $-1.5$ s cut
  away, and then those above 1.5 s: the pair at 600 m alone is in the
  table, with an asymmetry within $10^{-3}$ of zero, stderr counts
  two pairs whose two windows do not hold the same lags of the
  volume, and the table equals the numpy evaluation of item 3. Cut
  alike on both sides ($-1.5$ to 1.5 s), the three pairs are measured
  and none is counted.
- **S11, two stations at one point** (#134): the stations and the
  wavelets of S6 with a ninth station at the place of the first:
  `backproject` counts one pair of stations at one point on stderr
  and its maps are those of `dmin=1` to the bit; with every station at
  one point it stops, saying on stderr that the 28 pairs are dropped
  and that there is no pair to stack.
- **S12, a file that cannot be read or written** (#128): for each of
  the three tools a volume, a table or a `recs=` that does not exist,
  for `srclocate` a folder as `recs=` and `-` as its table, and for
  `pairasym` an output under a plain file: one line on stderr, in the
  tool's name, that names the file, an exit status that is not zero,
  and no traceback. The same calls with their files in place run.
- **S13, a band that holds no frequency of the transform** (#136):
  four stations, lags of $-20$ to 20 s every 0.01 s, so that $N$ is
  8192 and the frequencies are 0.0122 Hz apart. The bands of 0.001 to
  0.002 Hz, and of 1 to 1.0001 Hz with `taper=0.00001`, for which the
  numpy $W$ of item 1 is zero at every frequency: `pairasym`, and
  `backproject` with `smin=` at its default and at 0, stop with one
  line that names the band and write no file. The band of 1.0005 to
  1.0015 Hz with the same taper, which holds the one frequency
  $82/(N d_1)$, is measured and stacked.
- **S14, the counts of the summary** (#137): six stations and a table
  of 15 pairs, every one of them one-sided, with the lags of a source
  on a grid node. With `nsub=4` the summary on stderr reads "4 pairs
  fitted of 15 one-sided, of 15" and column 8 of `bestout=` is 4; with
  `nsub=` at its default it reads "15 one-sided pairs of 15", as
  before, and column 8 is 15.
- **S15, the shape of `recs=`** (#124): six stations and the wavelets
  and table of a source on a grid node. A `recs=` of $n_1 = 3$ ($x$,
  $y$, depth) and one of eleven values on one axis are refused by each
  of the three tools in one line that names the file, and the first
  names $n_1 = 3$; `pairasym` refuses $n_1 = 3$, $n_2 = 4$, twelve
  values that were read as six stations. The same coordinates as one
  axis of twelve values, and as $n_1 = 12$, $n_2 = 1$, give each
  tool's output of the table of $n_1 = 2$ to the bit. `pickdisp`
  refuses a `recs=` and a `ref=` of $n_1 = 3$ in a line that names the
  file and $n_1$, reads `recs=` on one axis to the curve of the
  table, to the bit, and refuses `ref=` on one axis of an even count
  and no unit in a line that names the file and its count (#271; with
  `unit1=Hz` it is a curve on its frequency axis, #358,
  docs/specs/two-station-v1.md T4).
- **S16, a station that is not at a finite place** (#127): the
  stations, wavelets and table of S15 with $x$ of station 2 NaN, then
  $+\infty$, and its $y$ $-\infty$. `pairasym` counts the five pairs of
  station 2 as dropped on a line of their own and writes the other ten
  as the rows of the sound table, to the bit; `srclocate` and
  `backproject` each refuse the table in one line that names station
  2.
- **S17, real data** (#130): the stations, wavelets and table of S15.
  A complex volume, from a file and on stdin, a complex `recs=` and,
  for `srclocate`, a complex table are each refused in one line that
  names the file, or stdin, and no output is written. Double and int
  files holding the values of the float ones (the volume made whole
  numbers for the int file) give the float ones' outputs, to the bit:
  the volume and `recs=` of `pairasym` and `backproject`, and the
  `recs=` and the double table of `srclocate`. Since issue #195 a
  double volume gives `pairasym` a double table, and a double table
  gives `srclocate` a double cost map, whose narrowing to float is
  the float one's to the bit; `backproject`'s double maps, whose
  envelopes are not narrowed, are its float ones to float32
  rounding.
- **S18, parameters that are not finite** (#131): the stations,
  wavelets and table of S15. `srclocate` with `dx=nan`, `dy=nan`,
  `dx=inf`, `margin=nan`, `margin=inf`, `vmin=nan`, `vmax=inf` and
  `vmax=nan`, and `backproject` with `dx=nan`, `dy=inf`, `margin=nan`,
  `margin=inf`, `vels=nan`, `vels=inf`, `vels=1000,nan` and
  `vels=-inf,1000`, are each refused in one line that names the
  parameter and the value. `pairasym` with `vhi=inf` writes the table
  of `vhi=1e300`, and `dmax=inf` gives `pairasym`'s and
  `backproject`'s outputs at the default, to the bit.
- **S19, a negative `seed=`** (#132): the stations, wavelets and table
  of S15. With `nsub=3`, so that a subset is drawn, `seed=-1` is
  refused by `srclocate` and by `backproject` in one line that names
  it; with every pair used, `seed=-1` gives the outputs and stderr of
  the default seed, to the bit; `seed=0` draws.
- **S20, `srclocate`'s table** (#133): the stations and table of S15.
  A receiver of $-1$, a master of $-1$, a receiver of 6, a master
  that is NaN, a receiver that is infinite, and a NaN peak lag of a
  one-sided pair are each refused in one line that names the row, and
  no cost map is written; a table of no rows is refused in one line
  that names it. A NaN peak lag in a pair below `amin=` is not read:
  the map is that of the same table with the lag a number, to the bit.
- **S21, the key `backproject_vels=`** (#135): the stations and
  wavelets of S15. `vels=1234.5678,666.66667,1000` writes that key to
  the last digit, and `vels=1000,2000.0000000001,3333.3333333333335`
  the same; `vels=750,1e3,1250.5,0.5e4` writes
  "750,1000,1250.5,5000", as before. Each key reads back as the
  velocities given.
- **S22, double through** (#195): the stations and volume of S1, the
  volume written as `native_double`, its values ones float32 cannot
  hold. `pairasym` writes `native_double`, and its table equals the
  numpy evaluation of sect. 3 in float64 to a relative $10^{-12}$. A
  float volume with a double `recs=` writes the S1 table, float, to
  the bit [control].
- **S23, double through for `srclocate`** (#195): the stations of S4
  as a double `recs=` and a double table of their lags plus noise,
  every pair one-sided, the lags ones float32 cannot hold. The cost
  map, `vout=` and `bestout=` are `native_double`, the cost map
  equals the brute force of sect. 3 item 6 in float64 to a relative
  $10^{-12}$, and so does the best residual. The float table of S5
  with its stations in a double `recs=` writes the S5 map, float, to
  the bit [control].
- **S24, double through for `backproject`** (#195): the volume of S6
  as `native_double`, its values ones float32 cannot hold, and its
  stations as a double `recs=`. The maps and `peakout=` are
  `native_double`, and the maps equal the numpy evaluation of sect. 3
  item 7 in float64 to a relative $10^{-12}$. The float volume of S6
  with its stations in a double `recs=` writes the S6 maps, float,
  to the bit [control].

## 5. Out of scope, on purpose

The parts of the scripts that belong to Kilauea: the pit-crossing
grouping (`DEM_merged` pair flags), the collapse footprint read from
a GeoTIFF, the table of apparent velocity against the angle to the
caldera, and the figures. A GPU backend for `backproject`, whose
cost is nodes times maps times pairs; the scripts ran it on CPU.
Locating earthquakes from their own records, as distinct from
sources heard in correlations: a separate spec, since the travel
times, the picks or envelopes, and the origin time are new.

## 6. Provenance

    Provenance: original work.
    Algorithm:  after Girard (2026), Kilauea_ambient SRCTEST scripts
                src_asym.py, src_locate.py and backproject.py, a
                maintainer's program; the causal and acausal energy
                after Stehly, Campillo and Shapiro (2006), Journal of
                Geophysical Research 111:B10306,
                doi:10.1029/2005JB004237; the source grid search
                after Shapiro, Ritzwoller and Bensen (2006),
                Geophysical Research Letters 33:L18310,
                doi:10.1029/2006GL027010.

each tool's file naming the parts it carries. The scripts are the
maintainer's own (audit rule 4; the Kilauea_ambient README), python,
no Madagascar API, no licence text; they were read in full.

## 7. Papers

- Ballmer, S., Wolfe, C. J., Okubo, P. G., Haney, M. M. and
  Thurber, C. H. (2013). Ambient seismic noise interferometry in
  Hawai'i reveals long-range observability of volcanic tremor.
  GJI 194(1), 512-523, doi:10.1093/gji/ggt112.
- Bensen, G. D. and others (2007). Processing seismic ambient noise
  data to obtain reliable broad-band surface wave dispersion
  measurements. GJI 169, 1239-1260.
- Shapiro, N. M., Ritzwoller, M. H. and Bensen, G. D. (2006).
  Source location of the 26 sec microseism from cross-correlations
  of ambient seismic noise. GRL 33, L18310.
- Stehly, L., Campillo, M. and Shapiro, N. M. (2006). A study of
  the seismic noise from its long-range correlation properties.
  JGR 111, B10306.

## 8. Decisions taken here, and what is flagged

- **D1, the sign.** The scripts scanned both signs because the
  convention of the Madagascar cube was never pinned. `xcorr`'s is
  (sect. 3 item 5), so `sign=1` is the default and `both` stays
  available for volumes from elsewhere. Flagged: whether `both`
  should be the default for parity with the Kilauea runs.
- **D2, the pair order.** Receiver above master, `pickdisp`'s order;
  the scripts took receiver below master. With every station a
  master the two are the same pairs reversed in time, so each
  pair's asymmetry and lag change sign and nothing downstream does.
- **D3, a lag outside the volume.** The script clipped the index to
  the volume's ends, reading the edge sample; the tool counts it as
  zero, so a source whose lags leave the volume is not credited
  with the edge envelope. A recorded departure (ADR 0025).
- **D4, the band filter.** The scripts' cosine-tapered window on
  the transform, not `bandpass`'s Butterworth: S7 holds the tools to
  numbers made with it.
- **D5, an unmeasurable ratio.** `src_asym.py` wrote NaN and
  `backproject.py` zero; both tools write zero, and both scripts
  then rejected the pair, which zero still does under any positive
  `smin=`.
- **D6, the scripts' constants** (the 2 s guard, the 10 noise
  samples, the 0.1 taper, the subset seeds 1 and 2) are parameters
  with the scripts' values as defaults; the scale-dependent ones
  (band, velocities, grid step) have no default, as in `pickdisp`.
- **D7, no floor under a divisor** (#123, 2026-12-01 01:46 MST). The
  scripts guarded their three divisions with $10^{-30}$ and the tools
  kept the guard. It is an absolute number where the divisor carries
  the unit of the volume (the noise, the root mean square) or its
  square ($E_+ + E_-$), so it made the result depend on the unit: on a
  volume of seven stations with a planted source and noise a hundredth
  of the signal, an asymmetry was wrong by two thirds of its size at
  $10^{-16}$ times the volume and by all of it from $10^{-20}$ down,
  `srclocate` found no one-sided pair from $10^{-17}$ down, and at
  $10^{-30}$ `backproject` kept no pair. The guard is gone. A divisor
  is zero only for a trace that is zero over the lags it is taken
  from, which after the band pass is a trace of zeros: its asymmetry
  is zero as item 3 always said, its ratio is zero, D5's value for a
  ratio that cannot be measured, and its envelope is stacked as zeros.
  Measured on that volume, its samples made multiples of $2^{-20}$ so that a
  power of two scales it exactly: at $2^k$ for
  $k = -100, -60, -20, 20, 60, 100$ the table's first seven columns,
  `srclocate`'s cost map, best fit and velocities, and `backproject`'s
  maps and peaks are the same to the bit as at $k = 0$, and the
  energies are those of $k = 0$ times $4^k$ to the bit where float32
  holds them; at $10^k$ for
  $k = -30, -27, -20, -17, -16, -10, 10, 18, 20, 30$, which float32
  rounds, they agree within $3.7 \times 10^{-7}$ of their size. On
  every input of S1 to S6 and of the manuals' examples the outputs are
  the same to the bit as before the change. The two energies carry the
  unit squared and are written as float32 holds them: they leave its
  range near $10^{18}$ and near $10^{-22}$ times a unit amplitude, and
  are then infinite or rounded towards zero. Nothing reads them back;
  the asymmetry is taken from them before they are rounded.
- **D8, the windows in samples** (#126, 2026-12-01 01:51 MST). The
  windows were tested on the lags as floats, `o1 + d1 * l` against
  $d/v_\mathrm{hi}$ and $d/v_\mathrm{lo}$, each side for itself. That
  sum is not odd about zero lag to the last bit (with $d_1 = 0.05$ s
  the sample at $+0.8$ s is 0.8000000000000007 and the one at $-0.8$ s
  is $-0.7999999999999989$), so an edge on a sample was kept on one
  side and dropped on the other, or dropped on both. On seven stations
  of a 100 m grid with the window of 500 to 2000 m/s and exactly even
  traces, 4 to 8 of the 21 pairs had $E_+$ unlike $E_-$ at five lag
  steps of six (0.004, 0.008, 0.01, 0.025 and 0.05 s), with
  asymmetries up to 0.156; at the sixth, 0.1 s, the two windows were
  mirrors but without the edge samples the inequality keeps. Now the
  windows are ranges of samples about $l_0$ and each is the other's
  mirror by construction. The same six cases give $E_+$ equal to $E_-$
  in the table for every pair and asymmetries within
  $4.2 \times 10^{-16}$ of zero, the rounding of the transform; 4 to
  8 rows of the 21 move, an energy by 2 to 46 per cent at the five
  steps and by up to 113 per cent at 0.1 s, where a window is a few
  samples long.
  **The tolerance.** An edge within $10^{-9}$ of a sample is on it.
  That has to cover the rounding of $d/(v\thinspace d_1)$, measured at
  most $2.3 \times 10^{-10}$ of a sample over 132087 edges that are on
  a sample exactly (steps of 0.001 to 1 s, velocities of 50 to
  7000 m/s, distances float32 holds, up to sample $2 \times 10^6$),
  and to stay far below the distance any other edge keeps from a
  sample. Where no edge is that near a sample nothing changes: 24 of
  24 tables on irregular arrays (coordinates to 0.1 m, six lag axes,
  bands and velocities drawn at random) are the same to the bit as
  before, and so is every output of S1 to S8 and of the manuals'
  examples; S1's edges are on samples, and there the float test
  happened to give the exact sets.
  **Where zero lag is not on a sample.** Half-way between two samples
  the axis is as symmetric as with zero lag on a sample: $l_0$ is a
  half number and the rest is the same (36 of 36 rows of an irregular
  array the same to the bit as before). Anywhere else no sample has a
  mirror. The windows are then taken about $l_0$, at most a quarter of
  a sample from zero lag: each holds the same number of samples, and
  the lags of its interval moved by at most that quarter sample, one
  way on one side and the other way on the other. Measured on nine
  stations with a step of 0.01 s and zero lag 0.25, 0.1 and 0.4 of a
  sample off, against the float test: 31, 17 and 16 of 36 rows move,
  an energy by up to 2.2 per cent and the asymmetry of a one-sided
  pair by up to 0.0024; for arrivals symmetric about zero lag the
  largest asymmetry goes from 0.0114 to 0.0005, from 0.0114 to 0.0008,
  and stays 0.0006. The float test let the two windows of such an axis
  differ by a sample; the peak lag is the true lag of its sample
  throughout. The axis is not refused.
  **Not changed.** The noise samples of item 4 and `backproject`'s
  $\lvert\tau_l\rvert \le d/v_\mathrm{lo}$ are still tested on the
  float lags: an edge sample more or less there moves a mean over many
  samples, not a comparison of two windows.
- **D9, a window the volume holds less of than its mirror** (#125,
  2026-12-01 01:55 MST; ruled by the maintainer 2026-12-01 01:33 MST).
  Item 3 dropped a pair when $W_+ \cup W_-$ held no sample, which is what
  the tool did, while S3 spoke of a window beyond the volume; the
  energy of a window that the volume holds a part of, or none of,
  was the sum over that part. What the volume does not hold is not
  known, and it is not zero. The ruling: a pair whose two windows do
  not hold the same lags of the volume is dropped and counted on
  stderr; the lag axis is not refused; a pair whose windows are cut
  alike on both sides is measured as before. In samples: $W_+$ and
  $W_-$ are mirrors and both start at the same distance from $l_0$,
  so the parts the volume holds are mirrors exactly when they are as
  long, $n_+ = n_-$. Measured on the five stations and the symmetric
  arrivals of the issue's script, ten pairs, the window of 500 to
  2000 m/s. Lags of -20 to 20 s: ten rows, asymmetries within
  $10^{-3}$ of zero, the same to the bit as before. Lags of -1 to
  20 s, and of -20 to 1 s: before, ten rows with asymmetries of
  0.64 to 1.00 in size, and `srclocate` fitted all ten as one-sided;
  now ten pairs are counted as dropped and the tool says it has no
  pair. Lags of -2 to 4 s: before, ten rows, seven of them with
  asymmetries of 0.25 to 1.00; now the three pairs whose windows end
  within 2 s are written, the same to the bit as before, and seven
  are counted. Cut alike, lags of -3 to 3 s and of -1.5 to 1.5 s: ten
  rows, the same to the bit as before; a window that reaches past
  both ends alike is still measured on what the volume holds, as
  ruled, and its ratio is zero where too few noise samples remain.
  One sample short on one side (-20 to 19.99 s): ten rows, the same
  to the bit, since no window reaches the end; a window that did
  would lose its pair. The rule is in samples of the mirrored windows
  and so needs no tolerance of its own. `backproject` does not read
  $W_\pm$: its lags outside the volume count zero, as D3 says.
- **D10, two stations at one point** (#134, 2026-12-01 01:56 MST; ruled by the
  maintainer 2026-12-01 01:33 MST). The scripts had no such pair, and
  the two tools parted: `pairasym` dropped and counted it, having no
  window to measure at $d = 0$, and `backproject` kept it. Its
  predicted lag
  $\sigma\thinspace(\lVert s - x_m\rVert - \lVert s - x_r\rVert)/v$
  is zero for every $s$, $v$ and $\sigma$, and its window
  $\lvert\tau_l\rvert \le 0$ is the one sample at zero lag, so the
  envelope read there is its own root mean square: the pair added
  exactly one to the sum at every node. On the six stations of the
  issue's script, the sixth at the place of the first: before, 15
  pairs stacked, the extra one adding 0.999998 to 1.000002 at each of
  110 nodes and the peak 3.187 times the median where `dmin=1` gave
  3.327; now 14 pairs, one counted as dropped, and the maps of
  `dmin=1`. With every station at one point: before, exit 0 and a map
  of ones; now 15 pairs counted and "no pair to stack". The ruling:
  `backproject` drops the pair and counts it as `pairasym` does, by
  the same test, $d \le 0$, and with the same line. Whether the pair
  was kept before also hung on a lag sample being zero to the bit:
  on lags from -10.04 s every 0.01 s the sample nearest zero is
  $1.8 \times 10^{-15}$ s, the window held nothing and the pair
  failed the gate, 14 pairs of 15 stacked; 1788 of 8000 such axes
  tried (steps of 0.004 to 0.1 s) have no sample that is zero to the
  bit. That is gone with the pair. Where no two stations are at one
  point nothing changes: every output of S1 to S10 and of the
  manuals' examples is the same to the bit.
- **D11, a file that cannot be read or written** (#128, 2026-12-01 14:24 MST).
  The tools raise their own error for what they refuse and caught
  that one alone; the reader and the writer raise the system's error
  for a file that is not there, a folder in a file's place, or a
  folder that cannot be made, and it reached the user as a traceback.
  Both are now caught and printed in one line in the tool's name, the
  system's sentence naming the file, with exit status 1. On the nine
  cases of the issue's script: before, nine tracebacks; now nine
  lines such as "pairasym: [Errno 2] No such file or directory:
  'absent.rsf'". `srclocate` reads its table whole from a named file,
  and `-` in its place is refused with the line a missing table gets,
  "one pairasym table, named: the input is read whole". No file that
  was read or written before is treated otherwise.
- **D12, a band that holds no frequency of the transform** (#136,
  2026-12-01 14:27 MST). The window of item 1 is evaluated at the
  frequencies of the transform alone, $k/(N d_1)$. A band narrower
  than their spacing can lie between two of them, flanks and all, and
  one below $1/(N d_1)$ lies under the first that is not zero: $W$ is
  then zero everywhere, every band-passed trace is zeros, and by D7 a
  trace of zeros has an asymmetry and a ratio of zero. On the four
  stations of the issue's script ($N = 8192$, $d_1 = 0.01$ s): before,
  `pairasym` wrote six rows of zeros at exit 0, `backproject` stopped
  with "no pair passes snr >= 3 among 6: lower smin=", and with
  `smin=0` wrote a map of zeros at exit 0; now each stops with "the
  band flo=0.001 to fhi=0.002 Hz, taper=0.1, holds no frequency of the
  transform, which has one every 0.012207 Hz: there is nothing to
  measure". The test is that $W$ is zero at every frequency, so the
  refusal takes no tolerance and a band that holds a single frequency,
  on its flat or on a flank, is measured as before. `fhi=` at or above
  the Nyquist frequency is refused as it was.
- **D13, the counts of `srclocate`'s summary** (#137, 2026-12-01 14:33 MST).
  The summary printed the number of pairs after the draw of `nsub=`
  under the name of the one-sided pairs. On the issue's table, 15
  pairs, all one-sided, with `nsub=4`: before, "4 one-sided pairs of
  15"; now "4 pairs fitted of 15 one-sided, of 15". The sign test's
  line and column 8 of `bestout=` counted rightly and are not changed.
  Where no subset is drawn the two counts are one number and the line
  keeps its old words, so that nothing a run without a draw prints
  moves; of the runs of S1 to S11 one draws a subset, S5's, and its
  summary is the one line of stderr that changes.
- **D14, the shape of `recs=`** (#124, 2026-12-02 14:39 MST; ruled by
  the maintainer 2026-12-02 14:18 MST). The reader took the values of
  `recs=` in file order, two at a time, and looked at no axis. On the
  six stations of the issue's script, written as $n_1 = 3$ ($x$, $y$,
  depth, the form `ttfield` and `hypoloc` take): before, `srclocate`
  put the source at (2000, 2500) m and 1400 m/s with a residual of
  0.446 s at exit 0, where the table of $n_1 = 2$ gives the planted
  (3000, 2500) m and 1000 m/s; `pairasym` on five such stations, 15
  values, ended in a python traceback; and $n_1 = 3$, $n_2 = 4$, twelve
  values, passed for six stations at exit 0. Now each is refused in one
  line, "recs=recs3.rsf has n1=3, where a table of two axes takes
  n1 = 2, one pair per column". The ruling keeps one axis readable: a
  list of an even count is $x_0, y_0, x_1, y_1, \dots$, as it was read
  before, and an odd count, which ended in a traceback, is refused in
  one line. Axes are counted as the file has them less any trailing
  axes of one sample, so $n_1 = 12$, $n_2 = 1$ is one axis, as it is
  to every reader of the format, while $n_1 = 1$, $n_2 = 12$ is a
  table and is refused. `pickdisp` reads `recs=` and `ref=` by the same
  function. **Amended 2026-12-03 23:19 MST** (#271; ruled by the
  maintainer 2026-12-03): the one-axis reading is for `recs=` alone.
  The ruling of 2026-12-02 was made on station tables; it reached
  `ref=` through the shared function, and `pickpanel`'s curve, one
  axis of one velocity per frequency bin, was then read as pairs
  without a word. `pickdisp` now refuses a `ref=` that is not
  $n_1 = 2$, as `ftan` and `eikonal` do. **Amended 2026-12-06 01:25 MST**
  (#358): a `ref=` of one axis whose `unit1` is `Hz` is no list of
  pairs but a curve on its frequency axis, and the three tools now
  read it as that curve (docs/specs/two-station-v1.md D9); one axis
  with another unit or none is refused as this amendment has it, in
  a line that says what to add, and `recs=` keeps D14 as ruled.
  Nothing that was read before and keeps being read moves:
  the outputs of S1 to S14, of the four tools' manual examples, of the
  closed review scripts that run them and of 53 further runs on
  tables of $n_1 = 2$ and of one axis are the same to the byte, and so
  is their stderr.
- **D15, a station that is not at a finite place** (#127, 2026-12-02
  14:42 MST; ruled by the maintainer 2026-12-02 14:16 MST). The values
  of `recs=` were not looked at. On the six stations of the issue's
  script with $x$ of station 2 NaN: before, `pairasym` wrote ten of the
  15 pairs at exit 0 and said nothing of the other five, which left in
  `pair_list` since a NaN distance is not at least `dmin=`;
  `srclocate` and `backproject` ended in a python traceback, "arange:
  cannot compute length". With $x = +\infty$, `pairasym` counted the
  five under "whose window holds no lag of the volume", and the two
  grid tools ended in "Maximum allowed size exceeded". Now `pairasym`
  says "5 pair(s) of station 2, whose coordinates are not finite,
  dropped", for NaN and for an infinity alike, and the other kinds of
  drop no longer count them; the ten rows it writes are those it wrote
  before, to the bit. `srclocate` and `backproject` say "station 2 of
  recs=recs_bad.rsf is at (nan, 3500), not a finite place", and how
  many more stations are not, since the grid of sect. 2 runs over the
  stations' extent. The test is $x$ and $y$ finite, before any
  distance is taken. Where every coordinate is finite nothing moves:
  the outputs and stderr of S1 to S14, of the manuals' examples, of
  the closed review scripts and of the 53 runs of D14 are the same to
  the byte.
- **D16, complex data** (#130, 2026-12-02 14:47 MST; ruled by the
  maintainer 2026-12-02 14:16 MST). The tools took the array of each
  file and cast it to float64 without a look at `data_format=`. On the
  four stations of the issue's script, whose complex volume holds the
  planted source in its real part and a ten times stronger field of
  another source in its imaginary part: before, `pairasym` wrote the
  table of the real part alone, bit for bit, at exit 0, with numpy's
  `ComplexWarning` on stderr, and `backproject` stacked the real part
  and named 1000 m/s the sharpest map. Now each says "c_complex.rsf
  holds complex data; the tool reads real data (float, double or
  int)", the same for a volume on stdin under the name stdin, for a
  complex `recs=` under its `recs=` name, and for `srclocate`'s
  table. The test is the format, before any value is read. The ruling
  keeps int and double files: they are read as numbers, as before,
  and the manuals' "Float data only." is now "Real data (float, double
  or int); complex is refused.", their input's format "float, double
  or int" and `recs=` "real". Every real file is read as before: the
  outputs and stderr of S1 to S14, of the manuals' examples, of the
  closed review scripts and of the 53 runs of D14, which hold double
  and int volumes and `recs=` and a double table, are the same to the
  byte.
- **D17, parameters that are not finite** (#131, 2026-12-02 14:51 MST;
  ruled by the maintainer 2026-12-02 14:16 MST). Each check was a
  comparison, `vels <= 0`, `0 < vmin <= vmax`, `dx <= 0`,
  `margin < 0`, false for NaN and passed by an infinity of the right
  sign. On the four stations of the issue's scripts: before,
  `backproject` with `vels=nan` named "nan m/s" the sharpest map, peak
  at the grid's first node, and wrote `backproject_vels=nan`; with
  `vels=inf` it did the same for "inf m/s"; `srclocate` with
  `vmax=inf` scanned the velocities `np.linspace` gives, NaN and then
  infinities, and named the grid's first node the best source at "nan
  m/s" with a residual of infinity, its cost map holding no finite
  value; a NaN `dx=`, `dy=` or
  `margin=` ended in "arange: cannot compute length" and `margin=inf`
  in "Maximum allowed size exceeded", both python tracebacks. Now each
  is refused in one line, "srclocate: vmax=inf is not a finite number",
  "backproject: vels=1000,nan holds nan, which is not a finite
  velocity". The ruling refuses by parameter, since infinity is a
  right answer elsewhere: `dmax=inf` is the default of both tools, and
  `pairasym`'s `vhi=inf` opens its window at zero lag, as `vhi=1e300`
  does. The test, `np.isfinite`, runs before the tools' own checks, so
  a finite value meets them as before: the outputs and stderr of S1 to
  S14, of the manuals' examples, of the closed review scripts and of
  the 53 runs of D14, `vhi=inf` and `dmax=inf` among them, are the
  same to the byte.
- **D18, a negative `seed=`** (#132, 2026-12-02 14:54 MST; ruled by the
  maintainer 2026-12-02 14:16 MST). The seed reaches `default_rng`
  only on the branch that draws a subset. On the six stations of the
  issue's script: before, `srclocate` and `backproject` with
  `seed=-1` ran at exit 0 with every pair used and ended in a python
  traceback, "expected non-negative integer", with `nsub=3`. The issue
  asked for `seed=-1` refused whatever the number of pairs; the ruling
  refuses it only where a draw is made, since with no draw the seed is
  not used and the run is right. Now with `nsub=3` each says
  "seed=-1 is negative, where the draw of 3 pairs of 15 takes a seed
  of zero or more" (of 5, for `backproject`, the pairs that pass its
  gate), and with no draw nothing changes. The manuals' `seed=` says
  "zero or more; used only when a subset is drawn". The test is made
  just before the draw, so a seed of zero or more meets it as before:
  the outputs and stderr of S1 to S14, of the manuals' examples, of
  the closed review scripts and of the 53 runs of D14, `seed=-1` with
  no draw and `seed=0` with one among them, are the same to the byte.
- **D19, `srclocate`'s table** (#133, 2026-12-02 14:57 MST; ruled by
  the maintainer 2026-12-02 14:16 MST). The table was checked for a
  negative master and for an index past the last station, and for
  nothing else. On the six stations and exact table of the issue's
  script: before, a receiver of $-1$ in row 0 ran at exit 0 as the
  sound table did, python reading it as the last station; a NaN peak
  lag in row 3 made every cost NaN, and the tool named the grid's
  first node, (-1000, -1000) m at 500 m/s, the best source with a
  residual of infinity at exit 0; and a table of no rows ended in a
  python traceback, "zero-size array to reduction operation minimum".
  Now the receiver gets the line the master got, with the row and the
  values, "the table names stations beyond the 6 of recs=: row 0 has
  master 0 and receiver -1"; the NaN lag gets "the peak lag of row 3
  of tab_nan.rsf, a one-sided pair, is not a number", since the cost
  of sect. 3 item 6 is a median over the pairs fitted and has no value
  at any node then; and the empty table gets "tab_empty.rsf holds no
  pair". An index that is not finite is refused before it is cast to
  an integer, whose value for a NaN depends on the platform (0 on
  arm64), "row 4 of t.rsf names master nan and receiver 5, which are
  not both station indices". The range is checked on the integers, as
  before, so a finite index the tool took before it takes now, and a
  NaN lag in a pair that is not fitted is not read, as before. A
  sound table meets the checks as before: the outputs and stderr of S1
  to S14, of the manuals' examples, of the closed review scripts and of
  the 53 runs of D14 are the same to the byte.
- **D20, the key `backproject_vels=`** (#135, 2026-12-02 15:00 MST;
  ruled by the maintainer 2026-12-02 14:16 MST). The velocities of
  `vels=` are axis 3 of the maps as an index, and the key is where
  their values are; it was written `f'{v:g}'`. On the issue's script,
  `vels=1234.5678,666.66667,1000`: before, the key was
  "1234.57,666.667,1000" while the history line of the same header
  held the velocities as given; now it is "1234.5678,666.66667,1000".
  Each velocity is written `f'{v:g}'` where that reads back as $v$ and
  `repr(float(v))`, the shortest text that reads back as $v$, where it
  does not, so a key of velocities that six digits hold is what it
  was: S6's "800,1000,1200" and "750,1000,1250.5,5000" from
  `vels=750,1e3,1250.5,0.5e4` are unchanged, and so are the outputs
  and stderr of S1 to S14, of the manuals' examples, of the closed
  review scripts and of the 53 runs of D14, to the byte. The lines on
  stderr are not changed: they keep `g` for velocities and
  coordinates.

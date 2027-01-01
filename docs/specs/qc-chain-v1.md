# The ambient QC chain: spec, v1

Updated 2026-12-29 23:10 MST

**Status: spec, written 2026-09-16, before any code**, per the
spec-before-code rule: this document is the verification plan the
four tools are held to, and real data holds the veto.
**2026-09-16, later the same day: the four tools are built, Q1 to
Q5 are green in the reference suite, and the real-data anchor Q6
waits on the dataset.**

**Changed 2026-12-04 00:08 MST, issue #366: `eventmask` and `winselect` refuse
the windows `segment` writes until they are put last.** `segment
len= hop=`, the route this spec gives for overlapping windows (the
table of the three senses below, D6), writes its windows on a new
axis 2 labelled `Window` and shifts the receivers up to axis 3. Both
tools read receivers on axis 2 and windows last (sect. 2), so that
output went through with the two swapped, at exit 0: `winselect
keep=60` ranked and dropped receivers, `eventmask` stacked each
receiver's windows into one mask, and a segmented single trace,
(time, Window), was one window of many receivers. Both now refuse an
input whose axis 2 is labelled `Window`, exactly as `segment` writes
it, and the refusal says to run `transp plane=23` first. The table
row, sect. 2 and D9 name that step; `deburst` and `psd` work trace
by trace and need no change. Every input without that label gives
the same bytes as before.

**Change of 2026-09-26 11:08 MDT, D8 settled: the code's hard step is the
anchor.** Ruling 12 of the 2026-09-26 triage
(`docs/design/critic-review-2026-09-26.md` sect. 9a, on the first
review's 3.8): "the code's behaviour (a hard step at the RMS
crossing) is the anchor; the spec's "exactly zero" ends sentence
goes". Q1's sentence that an event-dominated window's ends are
exactly zero is struck (sect. 7), and D8 records what the anchor is
(sect. 10). The note below that the tool has not been rebuilt is
stale: `eventmask` has clipped the excess at zero since 01974bb
(2026-09-25 11:05 MDT).

**Change of 2026-09-24 21:58 MDT, D8 ruled.** `eventmask` now
clips the excess at zero before tapering, $S_1^{+} = \max(S_1, 0)$,
and steps 5 to 7 of sect. 3 use $S_1^{+}$. The ends of the window
are now left untouched in every window rather than only in quiet
ones. The tool has **not** been rebuilt; spec and code disagree
until it is.

**Note of 2026-09-24 21:04 MDT: three senses of "window".** D6
below says there is no windowing tool in v1, and that sentence has
been read as though it said the chain cannot crop. It does not.
Three distinct operations in this chain wear the same English
word, and only the middle one is D6's subject:

| sense | what it does | how | cost |
|---|---|---|---|
| **crop** | keep a sub-range of an axis: a time range, a set of stations, every `j`th sample | the `window` tool, `f`/`n`/`j`/`min`/`max` per axis | writes the subset |
| **segment** | cut a continuous record into analysis windows | `put`, a relabelling: contiguous windows are already adjacent in the file, so `n1=ntd*nw` becomes `n1=ntd, n2=nw` and no byte moves; `segment len= hop=` for overlapping ones (D6, amended 2026-10-16), then `transp plane=23`, since segment writes the windows on axis 2 and the chain reads them last (D9, issue #366) | none; the overlap's duplicates |
| **select** | keep or drop whole windows on a QC verdict | `winselect` | writes the kept subset |

The first sense is a core tool and the chain leans on it
constantly. **D6 concerns only the second.** Segmenting into
*disjoint* windows is free because `put` never resizes ("the
n1..n9 that come out must multiply to the element count that went
in"), which is also the boundary of the technique: **overlapping
windows duplicate samples, so the output is larger than the input
and no header edit can express them at any speed.** Overlap is
therefore the condition under which D6 is a real question rather
than a naming one.

**Corrections of 2026-09-16, from building the tools the same
day.** Recorded inline at their sections, dated, in the tradition
the segy and correlator specs set:

1. *The time-domain pass is one pass* (sect. 5): the drafted
   iteration to $\max a \le R(1 + \texttt{tol})$ chases a fixed
   point that need not exist. A sample's envelope is held above
   $R$ by its neighbours' Hilbert leakage, and gaining that sample
   changes nothing; on Q3's fixture the maximum envelope after 200
   passes sits 7 percent above $R$ with 37 samples still above it.
   `niter=` defaults to 1 and Q3 asserts what one pass does
   sample by sample.
2. *The taper's consequence in an event-dominated window*
   (sect. 3, D8): tapering the excess brings the ends to zero
   excess, and when the event dominates the stack's RMS the 80th
   percentile of the excess is negative, so the ends are masked
   with the event. A quiet window's ends survive. Q1 asserts both.
3. *`winselect` compacts axis 3 only* (sect. 4, D7): an axis
   beyond 3 with more than one index is refused rather than
   flattened, since a compacted flat index has no honest header.
4. *Memory*: all four hold the input in memory, as the core's
   other tools do; the drafted streaming sentences are gone.

**The maintainer's rulings of 2026-09-16 on sect. 10**, applied
the same day: D1 and D5 confirmed as pinned; D2, D3 and D4 became
options, each with its own anchor in Q2 to Q4 (`stat=stalta` on
`winselect`; `clip=hard|soft` on `deburst`; `back=global|local`
with `rect=` and `ratio=` on `deburst domain=freq`). D6, D7 and D8
were explained rather than changed and stay open for a ruling.

Sources: the
core's `docs/design/cwp-cteam-audit.md` ("The keystone source:
Girard (2019)", its chapter map and the provenance line for the QC
tools), `docs/design/passive-suite.md` sect. 2 and 4, and the
phase 7 handoff, sect. 6 item 3. The method is reimplemented from
the published descriptions named in sect. 9; no file of
`~/CWP_CTEAM` was opened for it, and the flagged `deburst` sources
stay unread.

Each sentence of the published method that admits more than one
mechanical reading is pinned here to one reading, and every such
pin is listed in sect. 10 for the maintainer, who wrote the method,
to confirm or correct in a dated correction the way the correlator
spec records its own.

## 1. Four tools, and where they land

The thesis's chapter 3 gives a four-step processing workflow and a
first QC output that reads the data before and after every step.
The four steps map onto three registry tools and the QC output onto
a fourth, all CPU, all in the core through `tool.toml` and codegen
like the 56 before them (ADR 0015; the handoff's landing rule). No
GPU twin is planned for any of them: each is one pass over a window
at memory bandwidth, and the phase's GPU budget belongs to the
correlator.

| step (thesis) | tool | what it does |
|---|---|---|
| 1, masking (3.5.1) | `eventmask` | zero the loudest fraction of each window's time samples, judged by the stacked trace envelope, with a cosine ramp |
| 2, window selection (3.5.1) | `winselect` | drop the windows whose RMS sits above a global threshold, compacting the survivors |
| 3, time debursting (3.5.2) | `deburst domain=time` | bring every trace's envelope down to a preservation threshold, without clipping samples |
| 4, frequency debursting (3.5.3) | `deburst domain=freq` | the same operator on each trace's Fourier magnitude, phase kept |
| QC 1, PSD (3.4.2) | `psd` | the one-sided power spectral density of every trace |

The three other QC outputs of the chapter (CC+S panels, RMS
convergence, beamsteering) are the correlator's and the
beamsteering tool's, anchored elsewhere.

Names: the registry names describe the operation, not the m8r
program of the audited tree, and the tree's `Mmeanmask`,
`Mmedianmask`, `Mpercmask`, `Mrmsmute3`, `Mselectdata`,
`Mstripzeros`, and `Mpsdsqueeze` collapse into the four above (the
all-zero-window removal of `Mpsdsqueeze` is what `winselect`'s
compaction already does, and the "blanked" PSD panel of the thesis
is the flow's to draw from `keepout=`).

## 2. The data these tools see

All four read the **windowed volume**: float32, `n1` = time
samples within a window, `n2` = receivers, `n3` = windows, the
layout the correlator's spec takes as its input before the forward
FFT (`xcorr-v1.md` sect. 2), so this chain feeds that tool with no
reshaping in between. A 2-D input (`n3` = 1) is one window. Extra
trailing axes are allowed and are treated as more windows
(sect. 10, D7): the window axis is the last axis of the input, and
"everything below it" is one window's samples.

The chain does not window continuous data. A continuous cube
(`n1` = all samples, `n2` = receivers) becomes the windowed volume
with two existing tools, `put n1=4096 n2=<nwin> n3=<nrec>` after
`window` has trimmed the remainder, then `transp plane=23`; an
overlap-aware windowing tool is out of scope for v1 (sect. 10, D6)
and the chain-as-flow (handoff item 6) decides whether one is
needed. The thesis's window is 4096 samples at 8 ms, about 30 s,
zero overlap; nothing here depends on that length or on
`n1` being a power of two.

*Amended 2026-12-04 00:08 MST, issue #366.* Overlapping windows come from
`segment len= hop=` (D6, amended 2026-10-16), which writes them on a
new axis 2 labelled `Window` and shifts the receivers up to axis 3:
(time, Window, receivers), or (time, Window) for a single trace.
`transp plane=23` turns that into the windowed volume, (time,
receivers, windows), and a single trace into (time, 1, windows), one
receiver and every window. `eventmask` and `winselect` refuse an
input whose axis 2 is labelled `Window` and say so (D9).
`deburst` and `psd` act on each trace along axis 1 alone, so the
order of the axes above it does not change what they compute, and
they take `segment`'s output as it is.

Every tool refuses non-float input ("run dd first"), validates
every parameter before opening the output, and stamps the output
per `gabbro.prov/1`. Axis labels and units are copied through
except where the tool changes an axis (`psd`, sect. 6;
`winselect`, sect. 4).

*Changed 2026-12-13 23:41 MST (issue #471, decided on the maintainer's rules
2026-12-13): `eventmask` and `deburst` take float64 (`native_double`)
as well as float32, as `psd` and `winselect` do since issue #195 (the
order in `docs/adr/0032-zarr-v3-chunkstore.md`), so the float32 of
this section and its refusal of non-float input read "float or
double" for all four. A double input is enveloped, masked or gained
in double and written as double, and `eventmask`'s `maskout=` follows
the input's type, since the mask multiplies the samples; a float
input gives the same bytes as before, its mask, and `deburst`'s trace
after each pass, narrowed to float as they always were.*

## 3. `eventmask`, step 1

Per window (each index of the window axis), with $x_j(t)$ the
trace of receiver $j$ and $n_2$ receivers:

1. $e_j(t) = |x_j + i\thinspace\mathcal{H}x_j|$, the envelope of each
   trace, computed exactly as the `envelope` tool computes it
   (the trace's own discrete transform, circular in time).
2. $S(t) = \frac{1}{n_2}\sum_j e_j(t)$, the stacked envelope
   (a mean, so $S$ carries the data's amplitude units).
3. $s = \sqrt{\frac{1}{n_1}\sum_t S(t)^2}$, the RMS of the stack,
   and $S_1(t) = S(t) - s$, the excess of the stack over its own
   RMS. Where the thesis says the RMS "defines the time (or times)
   with the highest energy levels", it is this excess that locates
   them.
4. Positive part, then taper (**changed 2026-09-24, D8**). The
   excess is clipped at zero first, $S_1^{+}(t) = \max(S_1(t), 0)$,
   and the first and last `len=` samples of $S_1^{+}$ (default
   150) are then multiplied by the raised cosine the `taper` tool
   uses, $w(i) = \sin^2\negthinspace\big(\pi (i+1) / (2(L+1))\big)$, so the
   excess falls to nothing at the window ends and the mask leaves
   the ends untouched in **every** window, quiet or
   event-dominated (the thesis's "forestall introduction of edge
   artefacts", which the unclipped form defeated in exactly the
   windows it was written for: D8 and correction 2). Steps 5 to 7
   use $S_1^{+}$ from here. A window shorter than $2L$ is
   refused.
5. Optional smoothing: `rect=` box-smooths $S_1$ along $t$ with
   the `smooth` tool's clipped box (default 1, none); the thesis
   calls the curve "smoothed" without saying how (D5).
6. Two order statistics of $S_1^{+}$ over the window's $n_1$ samples,
   with `quantile`'s linear interpolation between order
   statistics: $P_{\mathrm{lo}}$ at the $(100 - p - r)$-th
   percentile and $P_{\mathrm{hi}}$ at the $(100 - p)$-th, where
   `pct=`$p$ (default 20) is the fraction of the window's samples
   zeroed and `ramp=`$r$ (default 10) the fraction ramped. The
   defaults are the thesis's "top 20% of energy is set to zero,
   the bottom 70% is left untouched, and the intervening 10% has
   a cosine taper applied" (D1: its "20th and 30th percentiles"
   are read as counted from the top).
7. The mask

    $$m(t) = \left\lbrace\matrix{1 & S_1^{+}(t) \le P_{\mathrm{lo}} \cr \tfrac{1}{2}\big(1 + \cos\pi\thinspace\frac{S_1^{+}(t) - P_{\mathrm{lo}}}{P_{\mathrm{hi}} - P_{\mathrm{lo}}}\big) & P_{\mathrm{lo}} < S_1^{+}(t) < P_{\mathrm{hi}} \cr 0 & S_1^{+}(t) \ge P_{\mathrm{hi}}}\right.$$

    and, when $P_{\mathrm{hi}} = P_{\mathrm{lo}}$ (a window whose
    excess is flat over the ramp, a dead window for one), the ramp
    collapses to a step at that value.
8. Output: $x_j(t)\thinspace m(t)$ for every trace of the window. The mask
   itself goes to `maskout=` when asked, float, `n1` = samples,
   `n2` = windows, one trace per window, so a QC panel can show
   what was removed.

*Correction 2, 2026-09-16.* Step 4 brings the ends of $S_1$ to
zero excess, which is above $P_{\mathrm{hi}}$ whenever the event
dominates $s$ (then most of the window sits below its own RMS and
$P_{\mathrm{hi}} < 0$): such a window loses its ends along with
the event. A quiet window has $P_{\mathrm{lo}} > 0$ and keeps
them. Recorded as D8, with the alternative that would keep the
ends in every window. **D8 ruled 2026-09-24: the alternative is
taken**, and step 4 above now carries it.

Parameters: `pct` (float, 20, refused outside $0 < p < 100$),
`ramp` (float, 10, refused if negative or if $p + r \ge 100$),
`len` (int, 150, refused if negative or if $2L > n_1$), `rect`
(int, 1), `maskout` (file, none). `pct=0` is refused rather than
producing an identity pass.

Memory: the volume, as the core's other tools hold their input
(correction 4).

## 4. `winselect`, step 2

Per window $k$, $\rho_k = \sqrt{\frac{1}{N}\sum x^2}$ over every
sample below the window axis ($N = n_1 n_2$ in the canonical
layout). Selection is by one **global** threshold on $\rho$, per
the thesis's deliberate choice against a per-hour quota ("some
hours have no remaining windows"):

- `keep=`$K$ (float, default 60): the windows with
  $\rho_k \le P_K(\rho)$, the $K$-th percentile of the window RMS
  values over this input (linear interpolation, as `quantile`),
  survive. Ties at the percentile survive. $K$ is refused outside
  $0 < K \le 100$.
- `thresh=`$T$ (float, amplitude units): the windows with
  $\rho_k \le T$ survive; overrides `keep=` when given. This is
  how a threshold found on one hour is applied unchanged to the
  rest of a survey, which the thesis reports doing and which a
  per-file `keep=` cannot express; the flow computes $T$ from the
  `rmsout=` of one hour with `quantile`.

- `stat=` (`rms`, default, or `stalta`; ruling of 2026-09-16 on
  D2): `stalta` ranks each window by
  $\rho_k / \overline{\rho}_k$, where $\overline{\rho}_k$ is the
  mean of $\rho$ over the `lta=` windows from
  $k - \lfloor(\texttt{lta} - 1)/2\rfloor$ to
  $k + \lfloor \texttt{lta}/2 \rfloor$ (default 120, about an hour
  of 30 s windows), clipped at the ends of the volume: centred for
  an odd `lta=`, one more window after than before for an even one
  (stated exactly 2026-09-26 08:53 MDT, the first review's 3.12; it read
  "centred"); a window is then judged against its own hour rather
  than the whole input, and `keep=` and `thresh=` apply to that
  ratio. This is the thesis's "short- versus long-term average"
  made operative, with the window's own RMS as the short term.
  `rmsout=` writes the statistic the selection used.
  *Added 2026-12-29 23:10 MST, on the maintainer's instruction of 2026-12-29
  ("fix the five noticed issues").* $\overline{\rho}_k$ is the
  mean of the finite $\rho$ of the box, $m$ of them, summed in
  window order and divided by $m$. A double input's $\rho$ can be
  finite and near the largest double, and the sum then passed it:
  the mean was inf and the window's ratio 0, so a window of finite
  $\rho$ ranked quietest. A sum that is inf is taken again as
  $b\,(\sum \rho/b)/m$, $b$ the largest finite $\rho$ of the box,
  each quotient summed in window order; every other box gives the
  bytes it gave. A float input's $\rho$ is at most about
  $3.4 \times 10^{38}$, so its sum never passes the range of double.

Output: the surviving windows in their original order, compacted
along the window axis, so $n_3$ becomes the survivor count and the
axis keeps its `o3`, `d3`, label and unit (the header cannot say
the spacing is no longer uniform; `keepout=` does). `keepout=` is
an int file, `n1` = survivor count, the original 0-based window
indices. `rmsout=` is a file of the input's type, float for a
float input and double for a double one, `n1` = window count,
$\rho_k$ in input order, written whether or not any window survives. A run
that keeps nothing is refused after `rmsout=` is written, so the
diagnostic is never lost to the refusal. The short-term over
long-term average ranking the thesis mentions is not part of the
selection in v1 (D2). *Amended 2026-09-26 11:13 MDT: stale since
2026-09-16, when the maintainer's ruling on D2 added it as
`stat=stalta` (the item above; sect. 10 D2, ADR 0042); `stat=rms`,
the default, is the selection this sentence describes. Found by the
ADR backfill of 2026-09-26 (`docs/adr/backfill-2026-09-26.md`).*
*Amended 2026-12-03 14:24 MST: `winselect` takes float64
(`native_double`) as well as float32 (issue #195, the order in
`docs/adr/0032-zarr-v3-chunkstore.md`), so sect. 2's float32 and its
refusal of non-float input read "float or double" for this tool. A
double input is ranked, held, spilled and copied as double and its
kept windows are written as double; `rmsout=` follows the input's
type, since* $\rho_k$ *is a statistic of the samples, and `keepout=`
and `drop=` stay int, since they hold indices. A float input gives
the same bytes as before.*

Memory: the volume (correction 4). *Correction 3, 2026-09-16*: the
windows are axis 3 and only axis 3; an axis beyond it with more
than one index is refused with the advice to `put` or `transp`
first, since compacting a flattened index leaves axes 3 and 4
saying something false.

## 5. `deburst`, steps 3 and 4

One operator, two domains, per trace along axis 1, every trace of
every window independently. The published method is Claerbout's
(2014) hyperbolic penalty, whose derivative he names the soft clip:
$h'(q) = q / \sqrt{1 + q^2}$ with $q = r / R$, the $\ell_2$ line
$h' = q$ for small $|q|$ and the $\ell_1$ constant $\pm 1$ for
large; the "70%" of the thesis is his own rule of thumb for the
threshold ("choose $R_d$ around the 70th percentile of the fitting
residual", GIEE sect. 6.2). The thesis states the operator's
effect: amplitudes above the preservation threshold are "reduced
to the selected value without clipping", those below are
"unaffected". v1 pins the operator that has exactly that effect
(D3), applied to a nonnegative amplitude series $a$ and returned
as a gain on the trace so that no sample is ever clipped:

$$g = \min\negthinspace\big(1,\thinspace R / a\big), \qquad (g = 1 \text{ where } a = 0),$$

so $a\thinspace g = \min(a, R)$: exactly $R$ above the threshold, exactly
$a$ below. That is `clip=hard`, the default. `clip=soft` (ruling
of 2026-09-16 on D3) uses Claerbout's soft clip itself,

$$g = \frac{1}{\sqrt{1 + (a/R)^2}},$$

so $a\thinspace g = a / \sqrt{1 + (a/R)^2}$: $0.71\thinspace R$ at $a = R$,
approaching $R$ from below as $a$ grows, and a little below $a$
under the threshold (4 percent at $a = 0.3R$, 11 percent at
$0.5R$). Hard is the thesis's sentence taken literally; soft is
the penalty function the thesis cites. The two differ only near
$R$; a burst ten times $R$ comes out at $R$ under hard and
$0.995\thinspace R$ under soft. Soft is one pass by construction and
ignores `niter=`.

**`domain=time`.** $a(t) = |x + i\thinspace\mathcal{H}x|$, the envelope
(as `envelope`). $R$ is the `pct=`-th percentile of $a$ over the
trace (default 70), or `thresh=` in amplitude units when given
(overrides `pct=`). $x \leftarrow x\thinspace g$, one pass. A trace whose envelope is nowhere
above $R$ passes through bit-identical. `niter=` (default 1)
repeats the pass on its own output with $R$ held from the first,
stopping early once $\max_t a(t) \le R\thinspace(1 + \texttt{tol})$
(`tol=` default $10^{-3}$).

*Correction 1, 2026-09-16.* The draft iterated by default until
the envelope sat within `tol=` of $R$, reading that as the
"iteratively" of the thesis. It does not get there: the envelope
of a gained trace is not the gained envelope, and a sample whose
envelope is held above $R$ by its neighbours' Hilbert leakage is
not lowered by gaining it. On Q3's fixture the maximum envelope
falls from 11.9 to 2.08 in one pass and stalls near 1.62 against
$R = 1.51$, with 37 samples above $R$ after 200 passes. One pass
is the operator the thesis describes sample by sample; further
passes are a choice, and `--help` says so.

**`domain=freq`.** $X = \mathcal{F}x$ (real-to-complex, `n1/2+1`
bins), $a(f) = |X(f)|$, the thesis's eq 3.10; $R$ is the
`pct=`-th percentile of $a$ over all bins, or `thresh=`;
$X_D = X\thinspace g$, which is $a\thinspace g\thinspace e^{i\Phi}$ with the phase $\Phi$ of
eq 3.11 untouched by construction, and $x_D = \mathcal{F}^{-1}X_D$
(eq 3.12), real because the half spectrum is. One pass is exact
in this domain and `niter=` is ignored with a note in `--help`.
The threshold is global over the trace's spectrum under
`back=global`, the default (D4). `back=local` (ruling of
2026-09-16) replaces the one $R$ by a threshold per bin,
$R_k = \texttt{ratio} \times \mathrm{median}(a_{k-r+1..k+r-1})$
with `rect=`$r$ (clipped at the ends of the spectrum, `ratio=`
default 3), so a coloured spectrum is judged against its own
neighbourhood and only peaks standing above it come down;
`pct=` and `thresh=` are unused, `rect=` must be given, and
`back=local` in the time domain is refused.

Parameters: `domain` (enum `time|freq`, no default: it must be
said), `pct` (float, 70, refused outside $0 < p < 100$), `thresh`
(float, none), `clip` (enum `hard|soft`, hard), `back` (enum
`global|local`, global), `rect` (int, none, required by local),
`ratio` (float, 3, positive), `niter` (int, 1, refused below 1),
`tol` (float, $10^{-3}$, refused if negative). Any `n1` is accepted; the
transform is PocketFFT's, never FFTW (the phase's standing ban).

Memory: one trace's length of workspace; streamed trace by trace.

## 6. `psd`, QC 1

Per trace along axis 1, $N = n_1$, $\Delta t = d_1$:

$$
P_k = \frac{2\thinspace\Delta t}{N\thinspace U}\thinspace|X_k|^2, \quad
X_k = \sum_{n=0}^{N-1} w_n x_n e^{-2\pi i k n / N}, \quad
U = \frac{1}{N}\sum_n w_n^2,
$$

for $0 < k < N/2$, and without the factor 2 at $k = 0$ and at the
Nyquist bin when $N$ is even: the one-sided periodogram of a
tapered window, in $(\text{amplitude})^2$/Hz, so that
$\sum_k P_k\thinspace\Delta f$ equals the mean square of $w x / \sqrt{U}$
over the window (Parseval). The taper $w$ is `taper=hann`, the
full-length raised cosine $w_n = \sin^2(\pi (n+1)/(N+1))$ (the
`taper` tool's weight with both ends' lengths meeting at the
middle), or `taper=none` ($w = 1$, $U = 1$). The thesis's
"tapered window" with the 30 s length and zero overlap is the
flow's choice of window, not this tool's: `psd` never overlaps or
segments, one input window gives one spectrum.

Output: float, axis 1 becomes frequency with `n1` = $N/2 + 1$,
`o1` = 0, `d1` = $1 / (N \Delta t)$, label `Frequency`, unit `Hz`
(`1/<unit of axis 1>` when axis 1 carries a unit other than `s`);
every other axis is copied. A `d1` of zero or less is refused. No
`db=` in v1: `math result="10*log10(input)"` is one tool away, and
the floor a decibel panel needs is the plot's decision.

## 7. Verification, the plan this spec is

Tolerances follow PLAN sect. 5.5 and the standing rules: exact
where a tool moves values without arithmetic (`winselect`'s
survivors, `deburst`'s untouched samples), `rtol=1e-6` where
float32 data meets float64 accumulation in both the tool and the
reference. Every reference is an independent numpy construction
written from sect. 3 to 6, never a second implementation's output;
each is a function in `tests/tools/test_reference.py`, with
hand-checkable lines in `src/cli/tests/tools_smoke.sh` and at least
one executable example per tool, all in ci with the first tool
commit (build the gate first).

- **Q1, `eventmask`**: Gaussian noise (fixed seed) on 16 receivers
  in two windows, one with a coherent event of known onset across
  every trace. Against the numpy construction of sect. 3
  elementwise at `rtol=1e-6`, the mask likewise; the event's
  samples are exactly zero; the count of zeroed samples is `pct`
  percent of $n_1$ within one in both windows (the quiet window
  masks its loudest 20 percent all the same: the method's own
  behaviour, pinned so nobody "fixes" it); `pct=0` and
  `pct+ramp=100` refuse.
  *Amended 2026-09-26 11:08 MDT, ruling 12 of the 2026-09-26 triage: "the
  code's behaviour (a hard step at the RMS crossing) is the anchor;
  the spec's "exactly zero" ends sentence goes". Struck from this
  item: "the quiet window's first and last samples are exactly one
  and the event-dominated window's are exactly zero (correction 2)",
  which described v1's literal taper and contradicted D8 once it was
  ruled. The anchor is the code: in the event-dominated window fewer
  than `pct` + `ramp` percent of the samples exceed the stack's RMS,
  so both percentiles of* $S_1^{+}$ *are zero and the mask is a hard
  step at the RMS crossing, every sample above it zeroed and none
  ramped, and its ends, clipped to no excess, stay at one as the
  quiet window's do. `test_eventmask` asserts that step and those
  ends; the count of `pct` percent above holds for the quiet window
  only, the event-dominated one zeroing what lies above the RMS.*
- **Q2, `winselect`**: windows scaled to prescribed RMS values;
  `keep=60` keeps exactly the survivors numpy's percentile rule
  names, including a deliberate tie at the threshold; survivors are
  bit-identical to the input's windows (exact); `keepout=` and
  `rmsout=` equal the numpy indices and RMS (exact, `rtol=1e-6`);
  `thresh=` reproduces `keep=` when handed the same percentile;
  `stat=stalta lta=3` keeps the windows a numpy running mean
  names and writes the ratio to `rmsout=`; keeping nothing refuses
  after `rmsout=` exists.
- **Q3, `deburst domain=time`**: a band-limited noise trace plus
  a spike burst of ten times the noise RMS. At `niter=1` and
  `niter=5`, against the numpy iteration of sect. 5 at
  `rtol=1e-6`; every sample whose envelope exceeded $R$ is
  $x\thinspace R/a$ to `rtol=1e-6` and every sample below $R$ at every
  pass is exact; the burst's envelope after one pass sits within
  one percent of $R$; a trace entirely below $R$ is bit-identical;
  the same trace through `thresh=` at the percentile value matches
  `pct=` exactly (correction 1 replaced the drafted
  maximum-envelope assertion); `clip=soft` equals
  $x / \sqrt{1 + (a/R)^2}$ at `rtol=1e-6` and touches every
  sample.
- **Q4, `deburst domain=freq`**: broadband noise plus a strong
  sinusoid at a bin-centered frequency. The sinusoid's bin falls to
  exactly $R$ in magnitude; every bin's phase is preserved to
  $10^{-6}$ radians where the magnitude exceeds $10^{-6}$ of the
  maximum; bins below $R$ are unchanged; the output is real to
  float32 exactness; against the numpy construction at
  `rtol=1e-6`; odd and even $n_1$ both; `back=local rect=5
  ratio=3` equals the numpy running-median construction, brings
  the tone to three times its neighbourhood, and leaves nine in
  ten bins alone; a missing `rect=` and `back=local` in the time
  domain refuse.
- **Q5, `psd`**: a sinusoid of amplitude $A$ at a bin-centered
  frequency under `taper=none` gives $P\thinspace\Delta f = A^2/2$ at
  that bin and zero elsewhere (to `rtol=1e-6` of the peak);
  white noise of variance $\sigma^2$ under `taper=hann` integrates
  to $\sigma^2$ within the fixture's own sampling error, and the
  Parseval identity of sect. 6 holds to `rtol=1e-6` on any trace;
  against a numpy periodogram written from the formula at
  `rtol=1e-6`; the output axis is checked field by field; odd
  $n_1$ has no Nyquist bin.
- **Q6, the figure**: the thesis's PSD-before-and-after panels
  (its Figures 3.3 and 3.4) reproduced on one of the maintainer's
  open continuous datasets, black-box in scratch, committed nowhere
  (the standing test-data ruling), with the four steps in the order
  of sect. 1 under the flow engine. Real data holds the veto over
  every pin in sect. 10. This anchor waits on the dataset
  (`passive-suite.md` sect. 4, "the chain"), and its run is the
  phase 8 example's first draft.

## 8. Out of scope, on purpose

- Windowing continuous data with overlap, and reading a many-file
  continuous archive: the flow's, and a later tool if the flow
  shows the need (D6).
- STA/LTA ranking, per-hour quotas, time-varying thresholds: the
  thesis names the first as a prioritisation and argues against the
  second; the third is the flow's, through `thresh=` (D2).
  *Amended 2026-09-26 11:13 MDT: the first is no longer out of
  scope; D2's ruling of 2026-09-16 added it as `winselect
  stat=stalta` (sect. 4, ADR 0042). The other two stand. Found by
  the ADR backfill of 2026-09-26 (`docs/adr/backfill-2026-09-26.md`).*
- Notch filtering: the thesis's stated alternative to step 4, and
  its stated reason not to.
- Plotting, decibel scaling, and the blanked PSD panel: the plot
  extra's, from `keepout=`.
- GPU backends: none planned (sect. 1).

## 9. Provenance

Each of `eventmask`, `winselect`, and `deburst` carries, verbatim
from the audit:

    Provenance: original work.
    Algorithm:  Girard (2019), UWA PhD thesis, ch. 3,
                doi:10.26182/5d1ad35f77f01;
                Girard and Shragge (2020), Geophysical Prospecting
                68(1):293-312, doi:10.1111/1365-2478.12794;
                after Claerbout (2014), Geophysical Image
                Estimation by Example, LULU Press.

`psd` carries the same thesis and paper lines with, in place of
the Claerbout line, Draganov, Campman, Thorbecke and Verdel (2013),
JGR Solid Earth 118:4345-4360, for the QC usage. The `references`
lists in the four `tool.toml` files hold the same citations in the
registry's format. No authorship offer arises: the method's authors
are the maintainers.

*Amended 2026-10-20 13:26 MDT: `winselect` no longer carries the Claerbout
line, in its headers or its `references`. Its code ranks windows
by RMS, against a percentile or an STA/LTA ratio (sect. 4), and
follows nothing in Claerbout's chapter 6, whose hyperbolic penalty
and soft clip are `deburst`'s (sect. 5); the line came with the
audit's block for the three tools. `eventmask` and `deburst` keep
it. Found by the response to the outside review of 2026-10-15
(`docs/design/reviews/2026-10-15-outside-review-response.md`,
sect. 6).*

## 10. Decisions taken here, and what is flagged

Flagged for the maintainer, who wrote the method. Each is pinned
so the code can be written and tested now; a correction lands as a
dated note at the top of this spec, the correlator's tradition.

- **D1, the percentiles counted from the top.** The thesis's "20th
  and 30th percentiles" define a mask whose "top 20% ... is set to
  zero" and "intervening 10% has a cosine taper": v1 reads them as
  the 80th and 70th percentiles from the bottom, and parameterises
  by the zeroed fraction `pct=` and the ramped fraction `ramp=`.
- **D2, selection by window RMS alone.** The short-term over
  long-term average "to prioritise high-energy windows for
  removal" is not applied; the operative criterion in both texts is
  the global RMS threshold, and v1 implements only that.
  *Ruled 2026-09-16*: `stat=stalta` added (sect. 4), the window's
  RMS over the mean RMS of its `lta=` neighbours.
- **D3, the deburst operator is the envelope clip, one pass.** The
  clause "reduced to the selected value without clipping, while
  those with lower amplitudes are unaffected" is taken literally:
  gain $\min(1, R/a)$, so the envelope becomes $\min(a, R)$ and the
  waveform under it keeps its shape. The alternative reading is
  Claerbout's soft clip on the envelope,
  $g = 1 / \sqrt{1 + (a/R)^2}$, which also touches amplitudes
  below $R$ (by 4 percent at $a = 0.3R$) and never quite reaches
  $R$ above it. If the original code applied the soft clip, v1
  changes one line and Q3's reference with it. *Ruled
  2026-09-16*: both, as `clip=hard|soft` (sect. 5).
- **D4, the frequency threshold is global per trace.** $R$ is a
  percentile of the whole magnitude spectrum, as in the time
  domain. On a strongly coloured spectrum that reaches low
  frequencies before monochromatic peaks; a local background
  (running median over a bandwidth) would not. Figure 3.9 of the
  thesis shows one threshold across 10 to 15 Hz and decides
  nothing wider. *Ruled 2026-09-16*: both, as `back=global|local`
  (sect. 5).
- **D5, the stack's smoothing.** "Scaled smoothed enveloped stack"
  names a smoothing the text does not specify; v1 exposes `rect=`
  with a default of none.
- **D6, no windowing tool in v1. RULED 2026-09-24, the maintainer:
  stays pinned, no trigger fired.** `put` and `transp` build the
  windowed volume from a continuous cube; overlap and many-file
  archives wait for the flow to show what they need. The WA DNR
  flow ran end to end without one, and the Kilauea array, whose
  61-minute windows advance 60 minutes, does not force one either:
  those windows arrive already cut, so gabbro consumes them and
  the duplicated minute comes off with a `window f1=` crop placed
  after the per-window filtering, not at ingest. The trigger fires
  only if gabbro must *produce* overlapping windows from a
  continuous record, which nothing in hand asks for.
  *Amended 2026-10-16 02:20 MDT: the trigger fired. The Kilauea
  array beams (gabbro-passive `docs/design/kilauea-arraybeam-inputs.md`)
  form the cross-spectral matrix over 40 s segments every 20 s of
  each hour, overlapping windows gabbro must produce from a record
  it holds, and the two-cut tiling that document's sect. 9 used as
  the stand-in (two disjoint `put` cuts offset by the hop, joined
  with `cat`) is what `segment len= hop=` replaces: one trace in,
  its segments out on a new axis 2, from a file or a pipe
  (`docs/tools/segment.md`).*
- **D7, the window axis. RULED 2026-09-24, the maintainer: stays
  as pinned.** The asymmetry follows from what each tool does to
  the axis. `eventmask` acts on each window independently and
  renumbers nothing, so trailing indices are irrelevant to it and
  generality is free; `winselect` compacts, which is well defined
  along one axis only, and a two-dimensional window-by-component
  index space has no unambiguous compaction. The WA DNR flow ran
  the three components as separate 3-D volumes, decided the
  selection on Z and applied the drop list to N and E, which
  keeps the components consistent by construction and is a better
  answer than a 4-D layout would have given. `eventmask` treats
  every index beyond axis 2 as a window, so a 4-D volume with components on axis 4
  masks $n_3 n_4$ windows; `winselect` selects along axis 3 alone
  and refuses a populated axis beyond it (correction 3). A
  component-aware layout is the correlator's concern, not this
  chain's, and the flow transposes if it must.
- **D8, what the taper is applied to** (correction 2). **RULED
  2026-09-24, the maintainer: take the alternative.** v1 tapered
  the excess $S_1$, the literal reading, so the ends rested at
  zero excess: kept in a quiet window, masked in an
  event-dominated one along with the event that `winselect` then
  removes anyway. From this ruling the taper is applied to the
  positive part $S_1^{+} = \max(S_1, 0)$ and the percentiles are
  of that; the quiet-window count of zeroed samples does not
  change at all and the event-dominated window's becomes
  "everything above the RMS".

  The ruling turns on coupling rather than fidelity. The literal
  form is harmless only *because* `winselect` runs afterwards
  with a threshold that catches the affected windows, which is an
  implicit dependency between two otherwise independent tools; it
  breaks silently if the threshold is loosened, if `winselect` is
  skipped, or if `eventmask` is used alone. A tool must be right
  standing by itself. The cost, recorded honestly: this departs
  from the thesis's literal wording, on the argument that the
  thesis asks the taper to prevent edge artefacts and the literal
  form produces them.

  **The code has not been changed.** `eventmask` still implements
  the literal form, so the tool and this spec disagree until it
  is updated and Q-anchor coverage is added for an
  event-dominated window's ends.
  One line in the tool and in Q1's reference if chosen.

  **Settled 2026-09-26 11:08 MDT (ruling 12 of the 2026-09-26 triage, on
  the first review's 3.8):** "the code's behaviour (a hard step at
  the RMS crossing) is the anchor; the spec's "exactly zero" ends
  sentence goes". The paragraph above, "The code has not been
  changed", is stale: `eventmask` clips the excess at zero before
  the taper since 01974bb (2026-09-25 11:05 MDT), and Q1's reference
  test covers an event-dominated window's ends. What the clip does
  where the tool matters most was not spelled out when D8 was ruled:
  in a window where fewer than `pct` + `ramp` percent of the samples
  exceed the stack's RMS, the ordinary case for a compact event that
  dominates it, both percentiles of $S_1^{+}$ are zero and step 7's
  ramp collapses to a hard step at the RMS crossing, so `pct=` and
  `ramp=` set nothing there and what is zeroed is everything above
  the RMS (the first review's 3.8: a 3 percent event zeroed 0.089 of
  its window and ramped none, where a broad one zeroed 0.200 and
  ramped 0.100). That behaviour is the anchor. Q1's sentence that
  the event-dominated window's ends are exactly zero is struck
  (sect. 7).
- **D9, the window axis `segment` writes** (2026-12-04 00:08 MST, issue #366,
  ruled by the maintainer on 2026-12-03: fixed before 1.0.0 as a
  refusal). `segment` puts its windows on axis 2, next to the time
  axis they were cut from, and this chain reads them last; neither layout is wrong, but the chain read the first as the
  second without a word. `eventmask` and `winselect` refuse an input
  whose axis 2 carries the label `Window`, matched exactly as
  `segment` writes it: case is not folded and no other label is
  read as a window axis, so the test refuses what `segment` writes
  and leaves every other header, including
  this chain's own volumes with `Window` on axis 3, untouched. The
  refusal names the file, or stdin, and says to run `transp
  plane=23` first. A label the user typed in another case is the
  user's own header and is not second-guessed. `eventmask`'s own
  `maskout=` puts one trace per window on axis 2 and labels that
  axis `Window` when the input's window axis carries that label or
  the input is 2-D; both tools refuse it too, and rightly: read as a
  volume it was one window of many receivers. Transposing inside
  the tools was not taken: a refusal changes no output silently,
  and the flow keeps one visible step.
- **The mask is a mean over receivers, not a sum**, so `maskout=`
  and `thresh=`-style parameters stay in the data's units.
- **A quiet window still loses its loudest `pct` percent** under
  `eventmask`; that is the published method's behaviour and Q1
  pins it so it is not "fixed" by accident.

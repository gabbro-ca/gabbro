# The continuity-tracked ridge of a panel: spec, v1

Updated 2026-12-29 23:08 MST

**Status: accepted 2026-11-17, every default and flagged item as proposed.** Written by the agent on the maintainer's
instruction of 2026-11-15 ("Those tools need to be in gabbro. Do
that now"), after it listed the pickers of the 2023 Kilauea work.
It specifies `pickpanel method=ridge` (sect. 3), which lands in its
own draft pull request with this spec, under ADR 0073.
Sect. 7 lists what the review rules on.

## 1. What is ported, and where it lands

This section states what is ported and why it lands where it does.
The review of 2026-09-28 replaced the row maxima and the corridors
of the Kilauea beams with a picker of the maintainer's,
`Kilauea_ambient/REV1/c4_disp/c4_ridge.py` (read in full on
2026-11-15 at `f868090`): a path through the local maxima of a
dispersion image found by dynamic programming (Viterbi 1967), as in
the image-analysis pickers of Yao, van der Hilst and de Hoop (2006)
and of the practice Foti and others (2018) review, with no corridor,
no reference curve and no forward model (`report/FINDINGS.md` sect.
9.4 and Figure 9.5). On the 1000 m/s synthetic cube of the review it
returned 981 to 1016 m/s, median 996 m/s.

It lands as a second method of `pickpanel`, `method=ridge`, rather
than a tool of its own: both turn a panel into a curve, they share
the input, the output and `qout=`, and a user choosing between them
reads one page. It is C, since `pickpanel` is. The guided maximum
(`method=guided`) is the default and unchanged. The file is the
maintainer's own python, with no licence text and no Madagascar API,
so rule 4 covers it as it covered `SRCTEST/` (the audit's
Kilauea_ambient section).

## 2. Interface

This section states what changes in `pickpanel`'s interface.

The input, the output and `qout=` are as before: a panel with
frequency on axis 1 and phase velocity on axis 2, every index beyond
another panel; one velocity per frequency bin out, zero outside the
curve; the panel value at each pick. `vmin=` and `vmax=` bound the
states as they bound the guided search, and `f0=` names the bin the
seed is taken in. New: `method=`; the ridge's parameters `lam=`,
`dlmax=`, `ngap=`, `gpen=`, `bias=`, `bfac=`, `bmin=`, `cfac=`,
`prom=`, `edge=` and `hwmax=`, with the program's defaults (6, 0.2,
2, 0.3, 0.5, 3, 0.02, 3, 0.05, 3 and 0.9); `ridge=1|2`; `hwout=`, the
half-width at half height at each pick; `gapout=`, 1 at a bridged
bin. A parameter of the other method is refused rather than ignored
(D3).

## 3. The ridge, pinned

This section pins one panel's ridge. Let $B_{k,i} \ge 0$ be the
panel at bin $k$ and velocity $c_i$, $\tilde B_{k,i}$ its value over
the bin's maximum, $m_k$ the bin's median, both of the bin's finite
samples (item 7), and $\ell_i = \ln c_i$.

1. **The states** of bin $k$ are the interior local maxima ($B_{k,i} \ge$
   both neighbours, $B_{k,i} > 0$), at least `edge=` samples
   from either end of the axis and inside `vmin=` to `vmax=` and $c > 0$,
   with $B_{k,i} \ge$ `cfac=` $m_k$, a prominence over the higher
   of the two flanking minima of at least `prom=` $B_{k,i}$, and a
   half-width at half height of at most `hwmax=` $c_i$. The
   half-width is half the velocity span over which the bin stays at
   or above half the state's value.
2. **The seed** is the strongest state of the panel, or of the bin
   of `f0=` when it is given, the first in bin and velocity order on
   a tie.
3. **The path**, each way from the seed, by dynamic programming over
   the states. A state at $\Delta n = g$ bins from its predecessor,
   $1 \le g \le$ `ngap=` $+ 1$, scores the predecessor's score less
   `lam=` $(\Delta\ell)^2/g$ and `gpen=` $(g - 1)$, plus $\tilde B -$
   `bias=`, a link with $|\Delta\ell| >$ `dlmax=` $g$ being refused.
   The seed scores zero. Each way, the path is walked back from the
   best-scoring state past the seed, when one scores above zero.
4. **The ends.** Outward from the seed, a bin is good when the path
   holds a state there with $B \ge \max(\text{bfac=}\thinspace m_k, \text{bmin=})$.
   More than `ngap=` bins in a row that are not good
   end the ridge after the last good bin; a shorter run is bridged.
5. **The curve.** A bin on the path takes its state's velocity; a
   bridged bin off it takes the velocity interpolated in $\ln c$
   between its neighbouring path bins, and $B$, `hwout=` and
   `qout=` there at the nearest finite velocity sample, the lower
   on a tie (item 7). `gapout=` is 1 at every bridged bin, on the
   path or not.
6. **The second ridge** (`ridge=2`) is the same search with the bins
   of the first left without states, so it is seeded at the strongest
   state outside them; `f0=` seeds the first only.
7. **A sample that is not finite** (nan, inf or -inf). *Added
   2026-12-28 21:27 MST, issue #717, on the maintainer's instruction of
   2026-12-28 ("fix winselect, pickpanel, and the panel ridge spec").*
   It is left out of its bin: out of the bin's median $m_k$ and
   maximum, which are of the bin's finite samples ($m_k$ is nan in a
   bin with none, which then has no state); it is never a state or the
   seed; and where a state is compared with its neighbours (item 1),
   and where its prominence and half-width are walked, it is passed
   over, each step taking the nearest finite sample past it. Under
   `method=guided` it is never a bin's maximum. Under either method
   stderr counts such samples and names the first in file order, in
   one line:

       pickpanel: 1 panel sample is not finite and was left out (bin 2, velocity index 40, of panel 0)
       pickpanel: 4 panel samples are not finite and were left out (the first at bin 3, velocity index 0, of panel 0)

   *Added 2026-12-29 23:08 MST, on the maintainer's instruction of 2026-12-29
   ("fix the five noticed issues").* A bridged bin off the path
   reads $B$, `qout=` and `hwout=` at the nearest finite velocity
   sample to its interpolated velocity (item 5). It read the
   nearest sample whatever that held, so a nan or an inf there was
   written to `qout=`, and a lone one gave `hwout=` 0. A
   bridged bin with no finite sample writes nan to `qout=` and
   `hwout=`; its velocity is the interpolated one and `gapout=` is
   1, as at any bridged bin.

## 4. Out of scope, on purpose

The beams the review built (`c4_beams.py`), which are panels made
elsewhere (`dispersion` makes one kind); the review's tables and
figures; a ridge per velocity band rather than per bin range, which
the program does not do.

*Added 2026-12-18 17:02 MST, issue #537, decided on the maintainer's rules.* The
cleaning of a picked ridge is a tool of its own, `pickclean`, not
options of `pickpanel`: it reads any curve of axis-1 frequency (from
either picker, or from outside gabbro) and so serves more than this
ridge, the picker stays one step, and the rules that are judgement
(a flat run, the air wave, normal dispersion, the running median, a
jump) stay visible as a second call in the flow. Its rules, their
order and its refusals are its manual's (`docs/tools/pickclean.md`).
The array's own limits (`dx=`, `aperture=`) are given as parameters:
`dispersion` writes neither to the panel's header, and a curve from
outside gabbro has no such header either.

## 5. Verification, the plan this spec is

A numpy evaluation of sect. 3 written from this spec
(`tests/tools/test_reference.py`, `test_pickpanel_ridge`), on
synthetic panels: a fundamental $700 + 600\thinspace e^{-1.5 f}$ m/s of width
8 percent with a mode 1.6 times faster above 1 Hz, weaker at the
band's ends, and uniform noise of 0.02 to 0.17.

- **R1**: on six panels the curve, `hwout=` and `qout=` are the
  reference's to $10^{-3}$, $10^{-3}$ and $10^{-6}$, and `gapout=`
  exactly.
- **R2**: with the fundamental below 1.2 Hz and a mode 2.2 times
  faster above 1.4 Hz, which no step under `dlmax=` joins to it,
  `ridge=2` is the reference's second ridge, above 1.4 Hz, over 15
  bins or more.
- **R3**: the first ridge is the stronger mode, below 1.25 Hz, and
  `f0=2` seeds it in the other mode's band instead.
- **R4**: a ridge at 1000 m/s is picked within one sample at every
  bin, its half-width within one sample of $w\sqrt{\ln 2}$, and the
  bytes repeat.
- **R5**: a panel of noise alone holds no ridge, and stderr says so.
- **R6**: the refusals: `corr=` under `method=ridge`, `lam=` under
  `method=guided`, `ridge=3`, `dlmax=0`, an unknown method.

By hand, the maintainer's `c4_ridge.py` was run for this spec on
eight panels of the R1 kind: the same bins, the picks within
$3 \times 10^{-5}$ m/s (the output's binary32), `qout=` and `gapout=`
exactly, `hwout=` within $10^{-13}$; and `ridge=2` against its
`track_two`, the same.

Not run here: the Kilauea beams of Figure 9.5, which need Wendian.

## 6. Provenance

    Provenance: original work.
    Algorithm:  method=ridge after Girard (2026), Kilauea_ambient
                REV1/c4_disp/c4_ridge.py, a maintainer's program; the
                path by dynamic programming after Viterbi (1967), IEEE
                Transactions on Information Theory 13(2):260-269,
                doi:10.1109/TIT.1967.1054010; image-analysis picking as
                in Yao, van der Hilst and de Hoop (2006), Geophysical
                Journal International 166(2):732-744,
                doi:10.1111/j.1365-246X.2006.03028.x, and as reviewed by
                Foti and others (2018), Bulletin of Earthquake
                Engineering 16:2367-2420, doi:10.1007/s10518-017-0206-7.

The line is added to `pickpanel`'s headers beside the guided
maximum's. `c4_ridge.py` was read in full, with `report/FINDINGS.md`
sect. 9.4 and the captions of Figure 9.5 for what it was run on.

## 7. Decisions taken here, and what is flagged

- **D1, a method of `pickpanel`.** Not a tool of its own (sect. 1).
- **D2, a velocity axis.** The program ran on beams sampled
  uniformly in slowness; `pickpanel` reads `dispersion`'s panels,
  uniform in velocity (surface-wave D2). Every step of sect. 3 is
  written in $c$ and $\ln c$, so it runs unchanged on either; the
  states are sampled differently, a ridge at the slow end of a
  velocity axis spanning fewer samples than on a slowness one, and at
  the fast end more. Flagged with surface-wave D2.
- **D3, the other method's parameters are refused.** `corr=` and
  `qmin=` mean nothing to the ridge, and the ridge's eleven mean
  nothing to the guided maximum; a parameter given to the wrong
  method is a mistake worth saying.
- **D4, `f0=` seeds the ridge's bin.** The program could force a
  seed sample; the tool names the bin, as `f0=` does for the guided
  maximum, and takes the strongest state there. A bin without one
  leaves the panel without a ridge, which stderr counts.
- **D5, `bmin=` in the panel's units.** The program's 0.02 was set
  for its beams, drawn on a scale of 0 to 0.24. On a coherence panel of
  `dispersion norm=y` it is a fiftieth of the largest value possible;
  on an unnormalised panel it may mean nothing. Flagged: whether it
  should be a fraction of the panel's maximum, as `qmin=` is.
- **D6, the median of a bin in double**, as numpy takes it; the panel
  is read in binary32 and the search runs in double. *Changed 2026-12-13 23:41 MST
  (issue #471, decided on the maintainer's rules 2026-12-13): a double
  panel is read in double, and the curve, `qout=` and `hwout=` are
  written as double; a binary32 panel is read and written as before.*
  *Changed 2026-12-28 21:27 MST (issue #717): the median is of the bin's finite
  samples, numpy's median of those, where numpy's of the whole bin is
  nan when the bin holds a nan (sect. 3 item 7).*

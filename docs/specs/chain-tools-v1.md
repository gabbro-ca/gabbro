# The three tools the WA DNR chain still needed, and the chain's layout: spec, v1

**Status: spec, written 2026-09-17, before any code**, per the
spec-before-code rule; real data holds the veto, and this time the
real data is named: the WA DNR Phase I raw cubes, which the
maintainer as PI cleared on 2026-09-17 for a scratch reproduction on
Wendian (`docs/design/wa-dnr-reproduction.md`, D1). Sources: that
assessment; the headers of the deliverable's `MdetrendSpline.c`,
`Mtbal_omp.c`, and `Mxcorr_offset_gather.c` (maintainers' programs;
headers read for their interfaces, bodies unread, the package's own
GPL declaration keeping them shut); the QC chain spec for
`winselect`; the correlator spec for the volume `offgather` reads.

## 1. Three tools

| tool | what | replaces in the deliverable |
|---|---|---|
| `detrend` | remove a slow trend from each trace: a natural cubic spline through Gaussian-prefiltered knots, or a Gaussian running mean, in passes | `sfdetrendSpline` (`trend=spline`, knots 120 s, prefilter 60 s, 3 passes, `conv=1e-6`) |
| `winselect drop=` | a list of window indices excluded before the RMS gate | `make_eq_mask.py` + `sfmath` + `sfselectdata2_opt` |
| `offgather` | the correlation volume reorganized from master-indexed to receiver-indexed common-offset gathers with fold, gap interpolation, a fold floor, and a stack over receivers | `sfxcorr_offset_gather` + `sfstack` |

The balance stage (`sftbal_omp`, every trace to one RMS) is
`scale rscale=1 axis=1`, already in the core. The anti-alias
decimation is `bandpass fhi=` then `window j1=`; a one-tool
`decimate` is a convenience for later.

## 2. `detrend`

Per trace along axis 1 ($n$ samples at $\Delta t$), `type=spline`
(default) or `type=gauss`, `npass=` passes (default 1) each on the
residual of the last, stopping early when the pass's trend RMS over
the data RMS falls below `conv=` (default $10^{-4}$, 0 never stops
early); `taper=` seconds of cosine at both ends of the trace first
(default 0); `subtract=y` writes the residual, `subtract=n` the
trend; `trendout=` writes the trend beside the residual.

- **spline**: knots at $t_k = k \cdot$ `knot=` seconds (required),
  the first at the trace's start, the last at its end (the final
  interval shorter); the knot value is the Gaussian-weighted mean
  of the residual around $t_k$ with standard deviation `smooth=`
  seconds (default `knot`/2; 0 takes the sample at the knot),
  weights truncated at three standard deviations and normalized
  over the samples present, so the ends are not biased by zeros;
  the trend is the natural cubic spline through the knots (second
  derivative zero at both ends, the tridiagonal system in the
  knots' second derivatives), evaluated at every sample.
- **gauss**: the trend is the Gaussian running mean of the residual
  with standard deviation `smooth=` seconds (required for this
  type), truncated at three standard deviations and normalized over
  the samples present.

A trace shorter than two knots is refused. The tool works along
axis 1 only: the flow reshapes a `[samples][windows][stations]`
cube with `put` so each station's hourly windows are one
continuous trace (they are contiguous in that layout), detrends,
and reshapes back, which is what the deliverable's program did in
memory.

## 3. `winselect drop=`

`drop=` names an int file (any shape; every value a 0-based window
index on axis 3) of windows to exclude. They are excluded before
the RMS statistic is ranked and are never survivors, so `keep=`
applies to the windows that remain; `rmsout=` still writes every
window in input order; `keepout=` never lists a dropped window. An
index outside the axis is refused. The earthquake mask itself (a
catalog and a magnitude-distance rule) is the flow's small python
step, as in the deliverable, and stays outside the tool.

## 4. `offgather`

Input: the time-domain correlation volume as `xcorr domain=time`
writes it: `n1` = lag, `n2` = receivers, `n3` = masters, `n4` =
blocks (any number, each gathered alike), with `recs=` (`n1 = 2`,
x and y in metres, `n2` = receivers) and `n3 = n2` required (every
station a master, as `pickdisp` v1). Pinned as the deliverable's
program defines it:

1. **Bins**: the offset of pair $(m, r)$ is the Euclidean distance;
   `doff=` (metres) is the bin width, default the 10th percentile
   of the nonzero pair distances, said on stderr; `maxoff=` the
   largest offset kept, default the largest distance; a pair falls
   in bin $\mathrm{round}(d / \texttt{doff})$ and is discarded
   beyond `maxoff=`; the bins are $0 \ldots \lfloor \texttt{maxoff}
   / \texttt{doff} \rfloor$.
2. **The gather**: for every receiver $r$ and bin $b$, the mean of
   the traces of the masters $m$ whose pair falls in $b$; the fold
   is their count. Output `n1` = lag (copied), `n2` = receivers,
   `n3` = offset bins (`o3 = 0`, `d3 =` `doff`, label `Offset`,
   unit `m`), `n4` = blocks copied. `foldout=`: float, `n1` =
   receivers, `n2` = bins.
3. **Fold floor**: `minfold=` (default 1): a stacked trace with a
   smaller fold is zeroed and its fold set to zero.
4. **Gap interpolation**: `maxgap=` (default 0, none): along the
   offset axis of each receiver, a run of at most `maxgap` empty
   bins between two filled ones is filled by linear interpolation
   between its neighbours; runs at either end are never filled;
   interpolated traces keep fold zero, so `foldout=` tells them
   apart.
5. **`norm=y`**: every trace of the gather divided by its own RMS
   after the steps above (off by default: amplitude versus offset
   is information).
6. **`stackout=`**: the gather summed over receivers, `n1` = lag,
   `n2` = bins, `n3` = blocks, each bin divided by the count of
   receivers with a nonzero fold there (the deliverable's `*9off`
   panels), zeros where none.

## 5. Verification

Numpy constructions from sect. 2 to 4, `rtol=1e-6`:

- **C1, `detrend spline`**: a band-limited signal (2 to 10 Hz) plus a
  slow trend (a cubic plus a 0.01 Hz sinusoid): the residual equals
  the numpy construction (the same knots, weights, and natural
  spline) to `rtol=1e-6`; the trend energy below 0.02 Hz drops by
  at least 20 dB and the signal between 2 and 10 Hz is kept to
  1 percent in RMS; `trendout=` plus the residual equals the input
  exactly; `npass=3` on the residual equals three single passes;
  a trace under two knots refuses.
- **C2, `detrend gauss`**: the residual equals input minus the
  numpy Gaussian running mean, edge-normalized, to `rtol=1e-6`.
- **C3, `winselect drop=`**: on Q2's fixture with two windows
  dropped, the survivors equal the numpy selection on the remaining
  windows, `keepout=` omits the dropped, `rmsout=` still has every
  window, an index outside the axis refuses.
- **C4, `offgather`**: a random volume on a random geometry against
  the numpy construction: bins, means, and fold exact; `minfold=2`
  zeroes the singles; a gap of two bins is filled linearly and one
  of three is not under `maxgap=2`; `norm=y` gives unit RMS where
  nonzero; `stackout=` equals the fold-aware mean over receivers;
  `n3 != n2` refuses.
- **C5, the deliverable**: the WA DNR run, stage by stage against
  the package's products (`docs/design/wa-dnr-reproduction.md`
  sect. 4), in scratch on Wendian.

## 6. Provenance

`detrend` and `offgather`: `original work.` `detrend` cites de
Boor (1978), *A Practical Guide to Splines*, for the natural cubic
spline, and the multi-pass residual scheme after Shragge (2026),
`MdetrendSpline`, a maintainer's program; `offgather` cites Shragge
and Girard (2026), `Mxcorr_offset_gather`, the maintainers' own
design. `winselect` keeps its header. No offer arises.

## 7. The chain's layout, decided here

The raw cubes are `[3000 samples][72000 windows][144 stations]` at
50 Hz, 60-second windows, packed. The flow:

1. `window j1=2` after `bandpass fhi=10` (25 Hz), then `put` to
   `[90000][1200][144]` hourly windows (a relabel: 60 one-minute
   windows are one hour, contiguous), the deliverable's reshape.
2. `put n1=108000000 n2=144`, `detrend type=spline knot=120
   smooth=60 npass=3 conv=1e-6`, `put` back: the detrend sees each
   station whole.
3. `transp plane=23` to `[time][stations][windows]`, the QC chain's
   layout, once per component. This is the expensive step the
   correlator spec left to the flow (its D6 and D7); three 124 GB
   transposes on BeeGFS, done once.
4. `winselect keep=95 drop=eq.rsf` with the earthquake mask from the
   flow's python step over the bundled catalogs; `scale rscale=1
   axis=1` for the balance; `psd` for the spectrograms.
5. `fft1` per component, `xcorr rotate=y decon=y eps=1e-4
   domain=time maxlag=60 recs=`, nine blocks.
6. `offgather doff=50 maxoff=6500 maxgap=3 minfold=1 stackout=`,
   `reverse` and `add` for the symmetrized panels, `bandpass` and
   `window` for the eight narrow bands, `dispersion` on the stacks,
   `convert to=segy` for the export.

The first run is a subset (a few stations, a day of windows) to
find the convention differences between the deliverable's programs
and gabbro's; the full run follows under the slurm executor.

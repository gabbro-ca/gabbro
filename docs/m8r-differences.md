# Where the tools differ from their Madagascar counterparts

Updated 2026-12-14 15:41 MST

For anyone porting a pipeline. Each entry is a deliberate decision,
recorded here so nothing surprises silently; the reasoning behind
each, and the ruling on it, is ADR 0025
(`docs/adr/0025-reference-departures-recorded.md`). Everything not
listed here follows the behavior the reference binaries show,
verified black-box during development.

## Grammar and defaults

- **Standard input joins `cat`, `add`, and `interleave` only where a
  `-` names it.** The reference binaries pull stdin in automatically
  whenever it is not a terminal, which makes a forgotten redirect a
  silent extra input. Ported calls need the `-` added:
  `... | gbcat axis=2 - b.rsf`. A call left without it runs on its
  named files alone, and what was piped in is not read: the output
  and the exit status are those of the named files, and when a pipe
  or a file is on the standard input the tool says so in one line on
  stderr (`cat: the standard input is a pipe and no - names it, so it
  is not read`). It says nothing for `/dev/null`, a terminal or a
  closed standard input.
- **`reverse` flips axis 1 by default** (`which=1`); the reference
  default is axis 2. Say `which=` explicitly when porting.
- **`stack` takes one `op=` enum**, `op=mean|sum|rms|min|max|prod|median`,
  in place of the `norm=/rms=/min=/max=/prod=` flag family. The
  default is the same mean over axis 2.
- **`scale` refuses `dscale=` and `axis=` together**; the reference
  applies one and ignores the other.
- **A `cat`-created axis gets `d=1 o=0`** where the reference leaves
  the keys unset.
- **`sort` gained `absolute=n`** for a signed sort; the default
  matches the reference, sorted magnitudes.
- **`spike` and `add` cap their comma lists** at `nsp=` and the
  input count rather than silently ignoring extras; a list shorter
  than that repeats its last entry, as the reference does.
- **`math` takes `result=` for the expression** (`expr=` is the
  traditional synonym), so its destination takes all five forms
  like every other tool, `-o`/`--output` included; `output=` here
  is the destination, as it is everywhere else. A ported `sfmath`
  call needs the one-word edit.

- **`taper` is the end-taper tool** (the counterpart spells it
  `costaper` with `nw<k>=`): `len<k>=` samples per end, the shape an
  explicit `type=hann|linear`, and `beg=`/`end=` choose the ends. No
  sample is multiplied by zero, and a taper longer than the axis is
  refused rather than folded.
- **`agc` defines its edges and its silences**: the rms window is
  `smooth`'s `rect<k>=` grammar, all named axes multiplying into one
  box, the box clips at the ends of each axis (no mirror, no repeat),
  a silent window gives 0 rather than inf or nan, and `level=` names
  the rms the output is scaled to. A window of one sample and a
  window wider than its axis are both refused.
- **`gain` is the t-power family alone**: `tpow=`, `epow=`, `gpow=`
  along axis 1; clipping, windows, and normalization live in `clip`,
  `agc`, and `scale`. A nonzero `tpow` gains a sample at t <= 0 to
  zero, never to inf or nan, and a call that changes nothing is
  refused.
- **`clip` is one tool for both ranges**: `clip=c` is the symmetric
  [-c, c], `lower=`/`upper=` the asymmetric or one-sided cases, and
  the two grammars do not mix in one call (the counterpart splits
  these across `clip` and `clip2`). An empty range and a call that
  names no bound are refused.
- **`threshold` takes `value=` and `mode=hard|soft`**: hard keeps a
  sample exactly at the threshold, soft is Donoho's shrinkage. A
  missing, negative, or zero `value=` is refused rather than passing
  the data through unchanged.
- **`mutter` is the linear mute only**: t(x) = t0 + slope |x - x0|,
  `v0=` the same line as a velocity (one spelling per call),
  `inner=y` for the late side, `tlen=` a linear taper in time. The
  hyperbolic option waits for `nmo`. A mute that names no line and
  an input without an offset axis are refused.
- **`resamp` is linear interpolation on an explicit grid**: `d1=`
  (required), `o1=`, `n1=`, all inside the input's span; a grid that
  reaches outside is refused, never extrapolated. No antialias
  filter is applied before decimation yet; the manual says so, and
  the spectral family will provide the lowpass.
- **`stretch` is one tool for the coordinate stretches** (the
  counterpart spreads them over the `*stretch` family): `rule=pow`
  with `power=` covers t^2 and its relatives, `rule=log` the log
  stretch, and the forward records the axis and rule as `stretch_`
  keys so `inv=y` restores the grid as typed, the same bookkeeping
  contract as `fft1`. An inverse whose parameters contradict the
  recorded ones is refused.
- **`wavelet` folds the wavelet generators into one tool**:
  `type=ricker` with `freq=`, `type=ormsby` with `f=f1,f2,f3,f4`,
  peak `mag=` at `t0=` (the middle of the axis unless said). A peak
  or corner frequency at or past the Nyquist of `d1=` is refused
  rather than silently aliased, and each type refuses the other's
  frequency parameter.
- **`convolve` reads its lags from the filter's own axis**: the
  second input's `o1` is the first tap's lag (a causal filter starts
  at 0, a zero-phase one at a negative origin) and must be on the
  data's grid; the interval must match exactly; the output stays on
  the input's grid with transient (zero) edges. There is no lag= or
  mode= parameter to disagree with the file.
- **`correlate` writes a true lag axis**: 2 maxlag + 1 samples with
  o1 = oa - ob - maxlag d, origins included, so the
  autocorrelation peaks at lag zero and a shifted copy peaks at its
  shift. The second input is one trace or the first's shape
  exactly; anything between is refused, as is a maxlag past any
  overlap.
- **`histogram` is numpy.histogram on disk**: n1= equal bins over
  [min=, max=] (the data's extremes unless said), each bin
  [edge, next) with the top one closed, int counts on a bin-centre
  axis. Values outside an explicit range are dropped with a tally
  on stderr; a constant input with no explicit range is refused.
- **`quantile` takes `pct=` as a list** and writes one float per
  requested percentile, numpy.percentile's linear interpolation
  between order statistics; `abs=y` ranks |x| for finding a clip.
  There is no pclip-of-the-output shortcut; pipe the value where it
  is needed.
- **`bandpass` is zero phase, always**: the Butterworth amplitude
  response scales the trace's own spectrum, so no event moves;
  there is no minimum-phase option. `flo=`/`fhi=` are corners at
  1/sqrt(2), `nlo=`/`nhi=` the orders, and a call with no corner,
  a corner at or past Nyquist, or an empty band is refused.
- **`filter` is the piecewise-linear amplitude response**: `f=` and
  `a=` matched breakpoint lists, flat beyond the ends, zero phase.
  Mismatched lists, unsorted or past-Nyquist frequencies, negative
  amplitudes, and a response that is one constant everywhere (that
  is `scale`) are refused.
- **`envelope` and the quadrature share one tool** (`hilbert=y`):
  the analytic signal is built by the exact FFT weights, zero lag,
  so there is no filter-length or reference-point parameter to
  tune, and the quadrature of a cosine is the sine to machine
  precision.
- **`deco` is the pef/deco pair in one tool**: the prediction-error
  filter is designed and applied in the same run (`nf=`, `gap=`,
  `eps=`, `ensemble=y`), and the filter itself is not written out;
  a `pef` that saves its filter can come when a consumer exists.
  A dead trace stays dead, a singular solve is refused with the
  advice to raise `eps=`, and a filter needing more lags than the
  trace holds is refused before anything runs.

- **`nmo` takes its velocity one way per call**: one `v=` for the
  gather or `vel=`, a single trace on the input's exact time axis
  (same n1, d1, o1); a mismatched velocity axis is refused rather
  than resampled. `str=` is the stretch mute as a plain ratio of
  input to output time, 0 means none, and a time axis starting
  before zero is refused.

- **`inmo` shares `nmo`'s velocity grammar exactly** and inverts
  the moveout map on the trace's own grid; nmo then inmo is close,
  not bit-exact, since both directions interpolate. A velocity that
  rises from zero time makes the map
  $t(t_0) = \sqrt{t_0^2 + x^2 / v(t_0)^2}$ fall before it rises, at
  each offset past a small one. The map is then inverted from its
  turn on (the last sample of its minimum), and the input samples
  before the turn, the folded corner, are zeroed and counted: one
  line on stderr gives their number, the offsets that fold, and the
  zero-offset time the fold reaches at its deepest. That corner is
  the far, shallow one that `nmo str=` usually mutes, so a gather
  that `nmo` corrected with a `vel=` is put back with it from each
  offset's earliest moveout time on. A map that rises everywhere is
  inverted as before, with nothing on stderr. A velocity that jumps
  upward at depth (interval velocities, picks held constant between
  knots) makes the map turn back past its minimum at each jump, at
  the far offsets: each band of samples before the jump, whose
  moveout times deeper samples reach again, is zeroed the same way
  and counted on a second line on stderr, and the map is inverted
  between the kept samples on either side, interpolated in moveout
  time. The samples zeroed are the ones `nmo` wrote twice, so nmo
  then inmo returns the gather over the whole range of moveout
  times; an event lying flat in a band does not come out of inmo.
  *Changed 2026-12-13 21:45 MST (issue #440, ruled by the maintainer
  2026-12-13): a map that turns back past its minimum was refused,
  the offset and the time in the message.*
  *Amended 2026-12-06 13:45 MST (issue #259, ruled 2026-12-06 about
  12:45 MST): the fold at the start of the map is zeroed and
  counted. Before, a velocity whose moveout is non-monotone at any
  offset was refused "rather than folded", which took every
  velocity that rises from zero time. Zeroing the corner is a mute,
  not a fold: each output time still reads one input time, and no
  two input times are summed into it.*

- **`velan` writes semblance and nothing else**: Neidell and
  Taner's ratio over a `rect=` window with agc's clipped edges, a
  window with no energy scoring 0 rather than nan. `v0=`, `dv=`,
  `nv=` lay out the velocity axis explicitly and all must be given;
  the panel's axis 2 carries "Velocity" with the unit composed from
  the offset and time units when both are known.

- **`dix` refuses instead of clamping**: an rms profile whose Dix
  difference goes negative is refused by trace and sample, never
  squashed into a plausible-looking section; `inv=y` is the exact
  discrete inverse, so `dix inv=y` then `dix` round-trips.

- **`slant` is the stack and its exact adjoint**, never a silent
  approximate inverse: inv=y spreads with the stack's own weights
  (the pair passes a dot-product test in the reference suite), the
  rho filter is left to the frequency tools, and the forward
  records the offset axis as `slant_` keys under the fft1
  bookkeeping contract, contradictions refused.

- **`pwd` speaks grid slope**: the dip is time samples per trace
  (one `p=` or a `dip=` file of the input's exact shape and axes,
  one spelling per call), the shift the three-point all-pass filter
  of Fomel (2002) in its implicit form, split at the nearest whole
  sample (since 2026-12-14, after the review of #474: split at the
  sample below, it changed form at every whole slope) and divided by $N(f) = \sqrt{1 - f^2/12 + f^4/12}$ so
  that white noise passes with one power at every slope, and the
  last trace of a panel is written as zero rather than wrapped or
  dropped.
  *Changed 2026-12-14 00:19 MST (issue #474, decided on the maintainer's rules
  2026-12-13): the shift was a one-sided three-point Lagrange
  prediction, whose noise power was least at* $|p| = 1/\sqrt{2}$ *and
  drew `dip`'s noisy estimates there.*

- **`dip` is one Gauss-Newton loop, stated plainly**: the update
  is smoothed over `rect1=`/`rect2=` boxes with agc's clipped
  edges, stepped by at most one sample per trace per pass, clipped
  to `pmax=`, and the slope field itself is then averaged over a
  triangle of the same half-widths, so the estimate is a smooth
  field and stays bounded: on clean data more passes leave it
  where it is; on noisy data a small box can end by alternating
  between two nearby fields, where a larger one settles. The loop
  starts at `p0=`, which must lie inside the cap; the output is
  grid slope, samples per trace, exactly what `pwd` and
  `pwsmooth` read. The iteration is deterministic, and an
  independent numpy rendition reproduces it where the loop
  settles; where it alternates, the last digits depend on
  rounding (fused multiply-adds).
  *Amended 2026-12-03 21:29 MST (issue #250): the slope field is
  averaged each pass. Before, only the update was averaged, over a
  box, whose response is negative at some wavelengths; the error
  at those wavelengths grew by about 1.2 a pass, and on a clean
  plane wave the estimate was at the cap by 50 passes.*
  *Amended 2026-12-05 21:24 MST (issue #250, on review): on the noisy plane
  wave of the issue, the default `rect1=5 rect2=1` ends by
  alternating between two fields that differ by up to about a
  sample per trace at a few samples, while `rect1=10 rect2=5`
  settles. Before, the same data spread to the cap.*
  *Changed 2026-12-14 00:19 MST (issue #474, decided on the maintainer's rules
  2026-12-13): the residual is `pwd`'s all-pass destructor, so noise
  draws the estimate to no slope; on the same data the default now
  alternates by up to about half a sample per trace, and the median
  of `rect1=10 rect2=5` is 0.4955 against the truth's 0.5 (0.6557
  with the one-sided read).*

- **`pwsmooth` moves the traces with pwd's shift**: each neighbour
  is moved to the output trace one trace a step, each step by the
  slope of the pair it crosses, with the all-pass shift `pwd`
  destroys with, in its explicit form (a tridiagonal solve, split
  at the nearest whole sample). A walk from each sample, a step
  from trace j to j+1 adding trace j's slope at the walked position
  and the step back subtracting it, decides which reads count: the
  triangle renormalizes where the panel edge clips it and where the
  walk leaves a trace's first or last sample (a read past either
  end is dropped, issue #476), so a constant stays constant and a
  plane wave at its own dip passes through unchanged. The slope
  grammar is `pwd`'s exactly.
  *Changed 2026-12-14 00:19 MST (issues #474 and #479, decided on the
  maintainer's rules 2026-12-13): the visited traces were read with
  a three-point Lagrange shift centred on the nearest sample, which
  differed from `pwd`'s read above half a sample per trace.*

## Parameters with another name

The parameters of the reference programs that a ported call meets under
another name here, or not at all. Checked on 2026-12-03 against the
`--help` of the Madagascar 4.2 programs (names and defaults only; the
read is logged in `PROVENANCE.md`). A parameter that has the same name
on both sides is left out, unless its meaning differs.

| program | there | here |
|---|---|---|
| `bandpass` | `nplo=`, `nphi=` (default 6 each) | `nlo=`, `nhi=` (default 4 each) |
| `bandpass` | `phase=y`, minimum phase | none: the filter is zero phase |
| `nmo`, `inmo` | `velocity=` a file | `vel=` a file, or `v=` one velocity |
| `nmo`, `inmo` | `half=y` (the default): axis 2 is half offset | none: axis 2 is the full offset |
| `nmo`, `inmo` | `offset=` a file of offsets | `x=` a file of one offset per trace, the name in all five offset tools and `dispersion` (issue 285) |
| `mutter` | `slope0=` | `slope=`, or `v0=` as a velocity |
| `mutter` | `tp=`, `slopep=` (the end of the taper) | `tlen=`, the taper's length in time |
| `mutter` | `half=`, `hyper=` | none |
| `mutter` | `offset=` a file of offsets | `x=`, as in `nmo` (issue 285) |
| `headermath` | `output=` the expression | `expr=`; `output=` here names the output file, as on every tool |
| `headermath` | `key=`, `segy=` | none: the output is one value per trace |
| `math` | `output=` the expression, `type=complex` | `result=` (or `expr=`); real data only |
| `dd` | `format=`, `line=` (text output) | `form=ascii`, and `gbdisfil number=` for the layout |
| `dd` | `ibm=y` | none: `gbconvert` reads and writes IBM floats |
| `disfil` | `col=` | `number=` |
| `envelope` | `hilb=y` | `hilbert=y`; there is no `phase=` |
| `fft1` | `sym=y`, symmetric scaling | `norm=ortho` |
| `slant` | `adj=y` makes the tau-p panel | the default makes it; `inv=y` goes back to offset |
| `sort` | `ascmode=y` | `order=asc` |
| `histogram` | `o1=`, `d1=` of the bins | `min=`, `max=` and `n1=` |
| `quantile` | `pclip=` one percentage | `pct=`, a list of percentages |
| `scale`, `threshold` | `pclip=` | none: read the value with `gbquantile` and pass it |
| `grey`, `wiggle`, `graph` | `pclip=99` | `clip=0.99`, a fraction |
| `grey`, `wiggle` | `clip=` an amplitude | none: `clip=` here is the fraction above |
| `grey`, `graph` | `color=` | `cmap=`, a matplotlib name (`grey` only) |
| `grey`, `wiggle`, `graph` | `scalebar=`, `allpos=`, `bias=`, `minval=`, `maxval=`, `transp=`, `yreverse=`, `xreverse=`, `title=` and the rest of the frame | `title=` alone; the rest is matplotlib through `gabbro.plot` (`docs/guide/looking-at-data.md`) |
| `add` | `abs=`, `log=`, `sqrt=`, `exp=` | none: `gbmath` |
| `cat` | `order=`, `space=` | none |
| `spike` | `l#=`, `p#=` (plane spikes) | none: `gbmath` |
| `window` | `d#=` | none: `j#=` |
| `dix` | `rect#=`, `niter=`, `weight=` | none: the inversion is direct |
| `pwsmooth` | `ns=` | `rect=` |

## Strictness the reference lacks

- **A value must parse as its declared type.** `n1=10.5`, `n1=abc`,
  and `n1=2147483648` are refused at parse time, naming the value;
  the reference quietly takes a default. `n1 = 10` with spaces is
  refused with the spelling that works.
- **An integer parameter takes digits only.** `n1=1e2` and
  `n1=100.0` are refused; an int is an int. A float parameter takes
  an integer literal or an exponent (`d1=1`, `d1=1e-3`) and the
  header gets the value in positional form (`d1=0.001`).
- **An output that is also an input is refused**, by every tool and by
  the flow engine at declaration, before anything is opened or
  truncated; a file a parameter names is an input too (the manual
  marks the parameter `file in`: `nmo vel=`, `eikonal recs=`,
  `velbody coord=`; or `math` binds it to a name), and a
  side output a parameter names, marked `file out` (`trendout=`,
  `residout=`), may be neither an input nor the output, nor the file
  of another side output of the call. Three parameters of `convert`
  are read by one direction of a conversion and written by the
  other, and are marked neither: `hdr=`, which `convert` holds to a
  rule of its own, and `text=` and `xtext=`, which it does not
  compare.

- **`put` never resizes**: the axes it writes must multiply to the
  element count the binary holds, and the keys that describe the
  binary itself (`in=`, `esize=`, `data_format=`) are refused; `dd`
  changes those.
- **Selections are validated before anything is written.** A
  `window`, `cut`, or `pad` that reaches outside the input, selects
  nothing, or names an axis the input lacks is refused with nothing
  left behind, where the reference tool can exit nonzero after
  writing a corrupt header.
- **An input with more axes than the frame is a refused mismatch**
  in `cat`, `add`, `interleave`, and `math`, never silently
  truncated.
- **Most compute tools are float-only** and say "run dd first"
  rather than converting on the fly.
- **The arithmetic tools take real data only.** `math`, `add` and
  `scale` refuse a complex file, as every tool that takes real data
  does. To complex data the refusal does not say "run dd first": it
  says that complex data is not taken and that `gbdd type=float`
  would keep only the real part. `gbdd` itself says in one line on
  stderr when it drops an imaginary part. In place of arithmetic on
  a spectrum, `gbpsd` gives a power spectrum and `gbcorrelate` stands
  in for a conjugate product, each from the real traces;
  `gbfft1 inv=y` takes a spectrum back to traces; and in python the
  array is complex and numpy does the rest
  (`docs/guide/python-cookbook.md`).

## Numerics

- **`noise` never matches `sfnoise` sample for sample.** Matching it
  would mean reimplementing its generator from source, which the
  cleanroom forbids. gabbro's generator (splitmix64 and the polar
  method, documented in `tools/noise/main.c`) is deterministic from
  `seed=`, defaulting to `seed=0` rather than time-of-day: the same
  command always makes the same bytes, and the statistics are held
  to mathematics in ci. Port by re-generating noise, not by
  comparing it.
- **Arithmetic accumulates in double** everywhere before writing
  float, so low-order bits can differ from a reference pipeline that
  accumulated in float. Comparisons belong at `rtol=1e-6`, per
  PLAN sect. 5.5.

## Where the binary goes

- **Pipes pack.** A tool writing to a pipe puts the binary inline
  after the header, `in="stdin"`. The reference writes the binary
  of every pipe stage to `DATAPATH` under an invented name
  (`sfwindow349tgiuj5g`), which nothing ever removes; that is the
  orphan problem, and packing is the fix. A shell redirect is a
  named output here, not a pipe.
- **`GB_DATAPATH`, not `DATAPATH`.** Our tools never read
  `DATAPATH`. `GB_DATAPATH` is a scratch root of our own for split
  outputs (`/scratch/$USER/gabbro`), and under it the layout mirrors
  the header's own location (`myhome/<rest>/<name>@`, or `<real
  absolute dir>/<name>@`, where a top-level `myhome`, `myhome_` and so
  on takes one underscore more), so a binary names its header, never
  collides, and inverts exactly: `gb orphans` walks the root and
  lists what is stale. No random names.
- **A named output with nothing set is refused**, naming
  `GB_DATAPATH` and `pack=y`, rather than quietly writing beside
  the header. `binary=beside` forces that layout and warns.
- **`pack=y` on every tool** writes one self-contained file; the
  reference needs `datapath=stdin` for the same thing.
- **Reading is unchanged.** Both readers follow `in=`, so every
  layout above, and every file the reference writes, reads back on
  both sides.

## Header cosmetics

- **The history line is deterministic and lexically inert.** The
  reference opens each header with a command line carrying a
  timestamp, hostname, and cwd, whose `key=value` tokens parse and
  are overridden by later bindings. Our tools stamp
  `# <tool> <version> <params> < <inputs>` instead: no clock, no
  host, no cwd, every `=` rendered as `:` so nothing in the line
  binds a key, and rerunning the same command writes the same
  bytes. See `docs/specs/rsf-v1.md`, the history-line section.
- **Header numerics are written as shortest round-trip decimals,
  never in exponent form** (ADR 0006, amended 2026-09-03). The
  reference's `%g` writes a UTM origin as `5.12346e+05` and a fine
  interval as `1e-07`, six digits and an exponent; we write
  `512345.67` and `0.0000001`, every digit present, in headers and
  in `ascii_float` binaries. Reading either form is fine.
- **The displays show every digit too.** `gbin` prints an axis value
  as the header holds it, `gbattr` a statistic to float32 digits (the
  full double in `--json`), `gbdisfil` a float with the fewest digits that name it,
  all positional; the reference's `sfin`, `sfattr`, and `sfdisfil`
  show six digits and an exponent. A column may stretch for a very
  small or very large value; that is rare and was ruled worth it.
- **A derived origin carries no arithmetic noise.** `pad`, `window`,
  and `reverse` snap the origin they compute to 15 significant
  digits, so `0.2 - 20 * 0.004` is stored as `0.12`, not
  `0.12000000000000001`; what was typed is stored as typed. Where the
  origin cancels (`window min1=0` on an axis from `o1=-2` by
  `d1=0.01`), it is also rounded at the power of ten at or above
  $3\varepsilon$ of the larger operand ($\varepsilon$ the double's
  machine epsilon), twice what the operands as stored can differ from
  the numbers typed, so it is stored as `0`, not as a residue near
  $10^{-17}$ that
  `dispersion` would take for a start before zero; and an axis the
  tool does not change keeps its `o` and `d` exactly as read, all
  seventeen digits of a float widened to a double included.
  *Amended 2026-12-03 21:10 MST: issues #268 and #294; before, every axis went
  through the snap and a cancelled origin kept the residue.*
- `transp` moves each axis whole, label and unit included, where the
  reference can drop a label; `window --squeeze` moves length-1 axes
  behind the others rather than leaving them in place.
- **`fft1` pads nothing unless asked, and its inverse gives back the
  axis it started from.** The reference rounds a trace up to a
  composite length by default (13 samples become 16, and the
  spectrum says so only through its `d1`); ours transforms the
  length it was given, and `opt=y` or `n1=` asks for the padding.
  The forward transform records the origin, interval, label, and
  unit it replaced as `fft1_` keys, so `fft1 inv=y` restores
  `o1=0.5` and `d1=0.004` as typed where the reference returns
  `o1=0` and `d1=0.00400001`; the inverse also knows an odd length
  was odd. `sym=y` there is `norm=ortho` here, with `norm=forward`
  as the third choice; the names are numpy's and the reference test
  is `numpy.fft`.
- **`fft3` likewise transforms the length it is given** (the
  reference rounds 8 up to 16 by default), centres the axis unless
  `shift=n`, and records the axis it replaced under `fft3_ax<k>_`
  keys so `inv=y` restores it as typed; padding asks for `n=` or
  `opt=y`, and the inverse keeps the transformed length rather than
  cutting back to the original (run `window`). `axis=` chooses the
  axis, 2 by default as there.

## Formats and plotting (phase 6)

- **One `convert` tool, the pair named**, in place of the
  `segyread`/`segywrite`/`suread`/`suwrite` family:
  `gbconvert from=segy to=rsf line.sgy line.rsf hdr=hdr.rsf`. There
  is no guessing from extensions and no reading a format the call
  did not name; the pairs join rsf with segy, su, and zarr, and
  segy with zarr. The conversion rules are normative in
  `docs/specs/segy-v1.md` and `docs/specs/chunkstore-v1.md`, and
  `docs/guide/formats.md` walks a read with its header table, says
  what is not read, and what to do then.
- **`hdr=` is demanded when reading traces**: the counterpart's
  `tfile=` is optional and the headers quietly vanish without it;
  here dropping them is spelled `hdr=none`. The table is 92 rows to
  the counterpart's 91 (the spec's compatibility note: rows 1-71
  line up, the tail is carried by name, never by row number).
- **The binary reel header rides the cube as `segy_<name>=` keys**
  and is placed back on its bytes on write, so a round trip loses
  no named field by default; the 3,200-byte textual header is
  prose, dropped unless `text=` names a dump file (the standing
  spec rule), where the counterpart re-emits its own.
- **The endianness ladder is stated**: the rev 2 constant, then a
  format code that only reads sensibly one way, then big, with
  `endian=` to force; the counterpart's `endian=` guessing is
  version-dependent folklore.
- **IBM floats round trip byte for byte** for every word the
  standard allows, and the reader counts and reports the words it
  had to correct (dirty zeros, unnormalized fractions) instead of
  fixing them silently. The other direction is not exact, so a
  float cube that did not come from SEG-Y is written as code 5
  (IEEE) by default and loses nothing; code 1 is written only for a
  cube read as code 1 or under `format=1`, and then a value no IBM
  word holds is rounded to IBM's 24 fraction bits after hex
  alignment.
- **`grey`, `wiggle`, and `graph` write picture files directly**
  (`out=fig.png`, `.pdf`, `.svg`); there is no vplot, no `sfpen`,
  and no window, ever (PLAN sect. 5.7). A call with no named
  picture is refused: the picture is the product. The library side
  (`gabbro.plot`) returns matplotlib Axes for everything beyond
  the three defaults.
- **The chunked store has no counterpart**: `to=zarr` carries one
  cube with its axes, keys, and history into a Zarr v3 array
  (chunked, compressed, object-store-ready), and the SEG-Y sample
  formats RSF cannot hold (the 8-byte integers) convert there
  losslessly instead of being refused outright. An 8-byte float is
  no longer among them: it converts to RSF as `native_double`, exact
  both ways (`docs/specs/segy-v1.md`).

## The flow engine replaces SConstruct

`rsf.proj` is GPL and was rewritten from scratch regardless of
fit; what replaces it is a python API, not an SCons dialect
(PLAN sect. 6). The moving parts map one to one:

| there | here |
|---|---|
| a build file with magic globals | `flow.py` defining `build(f)`, importable and testable |
| a build rule whose command is a pipe of two programs | `f.run('out.rsf', inputs=[...], pipeline=[('window', dict(n1=400)), ('smooth', dict(rect1=3))])` |
| `scons` | `gb run` (`--jobs N` for `scons -jN`) |
| a build run inside a batch script, or spread over the nodes of a cluster | `gb run --executor slurm` submits one job per task, each waiting on its producers, and exits; `gb run --executor srun` runs the tasks as steps of the allocation it is started in (`docs/tutorials/03-same-flow-on-slurm.md`, `docs/guide/resources-and-executors.md`) |
| `scons -n` | `gb plan` (`--tree`, `--boxy`, `--dot` draw the DAG), or `gb run --dry-run`, the same list with the command of each task that would run under its line |
| guessing why something rebuilt | `gb why <target>` names the parameter and the stage |
| `scons -c` | `gb clean` (`--orphans` for outputs a renamed target left behind) |
| nothing stops two `scons` runs in one directory | a second `gb run` on one flow is refused, naming the one that holds it (`.gabbro/run.lock`) |
| MD5 of every file, every run (the SCons signature model) | stat-tiered BLAKE2 content digests in `.gabbro/cache.db`, computed only when the stat fingerprint misses; `--verify hash` rehashes everything |
| a rule that fetches raw data | `f.fetch(...)`: raw data ingested trusted, hashed once and never rehashed until `--verify=hash` (built in phase 4 with `f.map`) |
| a result figure, drawn by vplot | `f.result(...)` collects targets (phase 4); pictures come from `gbgrey`/`gbwiggle`/`gbgraph` writing png, pdf, or svg (phase 6). vplot stays dead |
| one rule per shot, made in a loop | `f.map(...)`: one task per element, each with its own key and output, and one job array under SLURM (`docs/tutorials/03-same-flow-on-slurm.md`) |
| a rule whose command is a python function of our own | `f.add(Task(..., tool='py', action=fn))` (`docs/guide/python-cookbook.md`) |
| a rule with two targets | a task has one output. A second file is written through the parameter that names it (`gbconvert hdr=`, `gbwinselect keepout=`), and a later task that reads it lists it and the first task's output (`docs/guide/formats.md`, "The same read inside a flow") |
| one target brought up to date and nothing else | `gb run out.rsf` (or `gb run --targets out.rsf`): the task that makes it and everything upstream of it, and nothing else. `gb run --dry-run out.rsf` says which tasks that is, and `gb why out.rsf` what the target waits for |
| a rebuild forced whatever the signatures say | `gb run --force out.rsf` runs that task again, as `gb clean --targets out.rsf` and then `gb run out.rsf` would, and what it reads only where that is out of date; `gb run --force` alone runs every task again. The task's result is recorded under the key it had, so where it comes out the same the tasks that read it stay up to date |
| a parameter given on the command line of the build | no counterpart: the numbers are in the flow file, which the examples keep in one dictionary at its top. Editing one runs again exactly the tasks that use it, and `gb why` names it |
| the commands printed as they run | `gb run --verbose` prints each task's command line as the task starts, and `gb run --dry-run` prints them without running; typed by hand, each writes what its task writes. After the run, every output's sidecar (`out.rsf.prov.json`) records each stage with every parameter, the header's history lines say the same, and `gb lineage out.rsf` walks back through them |
| the message of a command that failed | the run stops with one line that names the task, the stage, and what the tool said; under SLURM each job's output is in `.gabbro/logs/<task>/` |
| several plots composed into one figure, side by side or one over another | one python function drawing on matplotlib axes (`docs/guide/looking-at-data.md`); there are no movies |

*Amended 2026-09-26 10:44 MDT: the left column names the other package's
constructs in words and quotes none of its build-file syntax, the
rule the migration guide keeps (the maintainer, 2026-09-26).
Amended again 2026-12-03 by the maintainer: a page may show a build
file beside its `flow.py`, written for the page and copied from no
file of the other package; `migrating/build-file-to-flow.md` does.*

A pipeline string there is a `pipeline=[...]` list here, still one
DAG node, still one shell pipe, intermediates still never on disk.
Parameters are validated against each tool's declared interface at
plan time, so a typo dies with a did-you-mean before anything runs.
`docs/getting-started.md` sect. "A first flow" is the worked
example.

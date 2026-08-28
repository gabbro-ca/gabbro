# Where the tools differ from their Madagascar counterparts

For anyone porting a pipeline. Each entry is a deliberate decision,
recorded here so nothing surprises silently; the reasoning behind
each is in `docs/phase-2-review.md` sect. 5 and the review that
ruled on it. Everything not listed here follows the behavior the
reference binaries show, verified black-box during development.

## Grammar and defaults

- **Standard input joins `cat`, `add`, and `interleave` only where a
  `-` names it.** The reference binaries pull stdin in automatically
  whenever it is not a terminal, which makes a forgotten redirect a
  silent extra input. Ported calls need the `-` added:
  `... | gbcat axis=2 - b.rsf`.
- **`reverse` flips axis 1 by default** (`which=1`); the reference
  default is axis 2. Say `which=` explicitly when porting.
- **`stack` takes one `op=` enum**, `op=mean|sum|rms|min|max|prod`,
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
- **`math` cannot take `-o`/`--output` as its destination**, since
  `output=` is the expression there, the traditional spelling
  (`expr=` says the same). The destination is `out=`, a positional,
  or the redirect; every other tool takes all five forms.

## Strictness the reference lacks

- **`put` never resizes**: the axes it writes must multiply to the
  element count the payload holds, and the keys that describe the
  payload itself (`in=`, `esize=`, `data_format=`) are refused; `dd`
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

## Header cosmetics

- Headers carry no history line, no timestamp, no hostname; numerics
  are written as shortest round-trip decimals (ADR 0006).
- `transp` moves each axis whole, label and unit included, where the
  reference can drop a label; `window --squeeze` moves length-1 axes
  behind the others rather than leaving them in place.

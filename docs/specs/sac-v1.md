# SAC binary time series: spec, v1

Updated 2026-12-05 18:06 MST

**Status: accepted 2026-11-17, every default and flagged item as proposed**, with the bridges of
`docs/specs/specfem3d-bridge-v1.md`, which need it to hand Green's
functions to an MTUQ client without ObsPy. Written from the published
description of the SAC binary file format (the data file format
chapter of the SAC user manual, IRIS), as the session's author knew
it, and checked on 2026-11-16 against the files `mt_sf3d_collect.py`
wrote, read as data: `gabbro.io.sac` reads two of them (a moment and a
force Green's function of model D) to the same samples, `b`, `delta`
and component name as ObsPy 1.4.2 reading them as a black box, and
ObsPy reads a file `gabbro.io.sac` wrote to the same samples, `b` and
`delta`. No SAC, ObsPy or other reader's source was consulted.

**Changed 2026-12-01: header version 7 is read and written with its
footer.** The reader took `nvhdr` 7 for a version and then refused
every such file by its size, since a version 7 file ends in a footer.
The footer is as the same chapter of the manual gives it, read on
2026-12-01: "22 double-precision (64-bit) floating point variables"
"following the data section(s)", in the order of sect. 2. It was not
checked against a file SAC itself wrote: none was at hand.

**Changed 2026-12-01 10:48 MST (issue #146): the writer holds the header to its
samples.** `write` computed `npts`, `e`, `depmin`, `depmax` and
`depmen` and then let a key of the same name replace them, so
`npts=7` with five samples wrote a file the reader refuses, and
`e=99` a header whose last time is not that of its last sample. A
key that disagrees with the samples is now refused, and so is a
header version or a file type the module does not write (sect. 3).

**Changed 2026-12-02 23:01 MST (issue #192): a computed value given as
`None` is computed.** `write(npts=None)` ended in a `TypeError`, and
so did `e`, `depmin`, `depmax` or `depmen` given as `None`, from a
conversion to a number. Such a key is now left out, so `npts=None` is
the length of the data and the file is the one written without the
key (sect. 3).

**Changed 2026-12-02 23:52 MST (issue #192): a value that is no
number is refused in the writer's sentence.** `npts`, `nvhdr`,
`iftype` or `leven` given as a NaN, an infinity or text that `int`
does not take, and `e` (or `depmin`, `depmax` or `depmen`, when there
are samples) given as text that `float` does not take, ended in
python's `ValueError` or `OverflowError` from the conversion, naming
no key; each is refused in the sentence of sect. 3. With no samples
`depmin`, `depmax` and `depmen` are not computed, so not checked, and
text `float` does not take still ended in python's `ValueError`, as for
any float key the writer did not compute (corrected 2026-12-03 00:57
MST), until issue #216 (the next note). Sect. 3 said "`npts` agrees when it is
equal", but the writer takes `npts` as `int` takes it, so 5.9 agrees
with five samples; sect. 3 now says what the writer does, and nothing
written before is refused.

**Changed 2026-12-03 10:54 MST (issue #216): any other key given as `None`,
or as a value its word cannot hold.** `b`, `evla`, `nzyear` or any
other float or integer key the writer neither computes nor checks,
given as `None`, ended in python's `TypeError`, and `delta` in
numpy's; a text key given as `None`, `kstnm` among them, wrote the
text `None`. Text `float` or `int` does not take, a NaN or an infinity
for an integer word, a finite number beyond the range of its four-byte
word (the computed `e` among them, from `b` and `delta` that fit
theirs) and text that is not ASCII ended in python's `ValueError`,
`OverflowError`, `struct.error` or `UnicodeEncodeError`, naming no
key. Such a key given as `None` is now taken as not given, a text key
left unset; `delta`, which has no default, given as `None` or as text
`float` does not take, is refused as no positive sample interval;
every other such value is refused in one sentence naming the key, `e`
naming `b` and `delta` as well, no file written (sect. 3). Text that
reads as a number is written as that number, as it always was, and
`delta` given so, which numpy refused, is now taken as that number
like every float key; no other file written before is refused or
changed. A NaN or an infinity for a float word the writer neither
computes nor checks is written as given, as before: the issue leaves
whether to refuse it to the maintainer (corrected 2026-12-03 11:28
MST: "finite", `e` and this sentence added).

**Changed 2026-12-03 21:42 MST (issue #216, ruled by the maintainer
2026-12-03 21:26 MST): a NaN or an infinity for a float key the
writer neither computes nor checks.** `b=nan` wrote a header whose
`b` and `e` were NaN, and `stla=nan` one whose `stla` was NaN, in the
footer of header version 7 as well. `b` given as a NaN or an
infinity is now refused in one sentence naming it, before a file is
written, since the time axis cannot work with it and `e` is computed
from it. For every other float key the writer neither computes nor
checks, a NaN or an infinity is written as SAC's unset value
$-12345.0$, so the file is the one written without the key (sect. 3).
A finite value is written as given, and no file written before from
finite values changes.

**Changed 2026-12-05 18:06 MST (issue #287, ruled by the maintainer on
2026-12-05): a float word of the header reads as the shortest decimal
that names it.** `read` returned each four-byte float word as
python's `float` of it, the float widened, so a file of header version
6 written with `delta=0.01, b=0.1` read back `delta=0.009999999776482582`,
`b=0.10000000149011612` and `e=0.5899999737739563`, where the version
7 file of the same trace read 0.01, 0.1 and 0.59 from its footer. An
RSF axis made from the version 6 values was on a grid no tool's file
is on: `gbadd` and `gbcat` refused it beside `d1=0.01 o1=0.1`. Each
float word is now returned as the shortest decimal that names its
four-byte float, the rule ADR 0006 gives the RSF writer for its own
numbers (sect. 3), so the two versions read alike. That decimal packs
to the same word, so a value read writes back as the word it came
from, and every file the module's tests and the bridge tests write is
the same to the byte as before. A header as read also writes back the
bytes of a file `write` made from decimal `b` and `delta`: before, a
version 6 trace of 100000 samples at `delta=0.01` came back with
another `e`, which the writer computed from `b` and `delta` widened.
The footer's doubles, an unset word, a NaN and an infinity read as
before.

## 1. Scope

`gabbro.io.sac` reads and writes the evenly sampled time series and
nothing else: header type `iftype` = 1 (ITIME), `leven` = 1, one
channel per file, four-byte floats. Spectral, unevenly sampled and
XY files are refused on read and never written.

## 2. Layout

A file is a 632-byte header followed by `npts` samples, and under
header version 7 by a footer of 22 eight-byte floats. Every word of
the header and the samples is four bytes in one byte order, the
writer's, and the footer is in the same order; the reader settles the
order by the header version `nvhdr` (integer word 6), which must read
6 or 7.

| bytes | words | content |
|:--|:--|:--|
| 0 to 279 | 70 floats | `delta` 0, `depmin` 1, `depmax` 2, `scale` 3, `b` 5, `e` 6, `o` 7, `a` 8, `stla` 31, `stlo` 32, `stel` 33, `stdp` 34, `evla` 35, `evlo` 36, `evel` 37, `evdp` 38, `mag` 39, `dist` 50, `az` 51, `baz` 52, `gcarc` 53, `depmen` 56, `cmpaz` 57, `cmpinc` 58 |
| 280 to 439 | 40 integers | `nzyear` 0, `nzjday` 1, `nzhour` 2, `nzmin` 3, `nzsec` 4, `nzmsec` 5, `nvhdr` 6, `npts` 9, `iftype` 15, `idep` 16, `iztype` 17, `leven` 35, `lpspol` 36, `lovrok` 37, `lcalda` 38 |
| 440 to 631 | 192 bytes of text | `kstnm` 0 (8 bytes), `kevnm` 8 (16), `khole` 24, `ko` 32, `ka` 40, ten `kt0` to `kt9` 48 to 127, `kf` 128, three `kuser` 136 to 159, `kcmpnm` 160, `knetwk` 168, `kdatrd` 176, `kinst` 184 (8 bytes each) |
| 632 on | `npts` floats | the samples |
| $632 + 4\thinspace n_{\rm pts}$ on, version 7 only | 22 doubles | `delta` 0, `b` 1, `e` 2, `o` 3, `a` 4, `t0` to `t9` 5 to 14, `f` 15, `evlo` 16, `evla` 17, `stlo` 18, `stla` 19, `sb` 20, `sdelta` 21 |

Word numbers count from 0 within their block; text offsets are bytes
within the text block. The words and fields not named are carried as
unset by the writer and ignored by the reader.

## 3. Values

- An unset float is $-12345.0$, an unset integer $-12345$, an unset
  text field `-12345` padded with spaces. The reader omits unset
  values from the header it returns.
- Text is ASCII, padded with spaces to its width; a value wider than
  its field is refused by the writer.
- `b` is the time of the first sample and `e` of the last, in
  seconds; the writer computes `e = b + (npts - 1) delta`, `npts`, and
  `depmin`, `depmax` and `depmen`, and sets `nvhdr` 6, `iftype` 1,
  `leven` 1 and `iztype` 9.
- **Computed values given as keys.** The five computed values are
  what the file holds. One of them passed to `write` as `None` is
  computed, as if it were not given: `npts=None` is the length of the
  data. One passed as anything else is
  accepted when it agrees with the computation and refused when it
  does not, in one sentence naming the key, the value given and the
  value computed. `npts` agrees when python's `int` of it is the
  number of samples, so 5.0, 5.9 and the text `'5'` agree with five;
  a value `int` does not take (a NaN, an infinity, text such as
  `'5.0'`) agrees with no count, and one `float` does not take with
  no float. The floats agree to
  single precision, so that a header as `read` returns it goes back
  into `write`: with $\epsilon = 2^{-23}$, `e` within
  $4\thinspace\epsilon\thinspace(\lvert b\rvert + (n_{\rm pts} - 1)\thinspace\Delta)$,
  the rounding of `b`, `delta` and `e` to four bytes; `depmin` and
  `depmax` within $4\thinspace\epsilon$ times the largest sample
  magnitude; `depmen` within $\max(4, n_{\rm pts})\thinspace\epsilon$
  times it, the rounding a mean of $n_{\rm pts}$ four-byte floats can
  carry whatever the order of its sum. `nvhdr` may be given as 6 or 7,
  `iftype` as 1 and `leven` as 1, as `int` takes them; any other value,
  a NaN among them, is refused the same
  way, since the module writes the evenly sampled time series and
  nothing else (sect. 1). With no samples `depmin`, `depmax` and
  `depmen` are not computed, so not checked: they stay as given, like
  a key the writer does not compute, or unset.
- **Other keys given as `None`, and values no word can hold.** A key
  the writer neither computes nor checks, passed to `write` as `None`,
  is taken as not given, as a computed value is: the file is the one
  written without it, `b` 0, `iztype` 9 and the other words unset, so
  `kstnm=None` leaves the station name unset, not the text `None`.
  `nvhdr`, `iftype` and `leven`, which the writer checks, are refused
  as `None` like any value but theirs, a key the writer does not name
  is refused as `None` as with any value, and `delta`, which has no
  default, is refused as `None` like any value that is not a positive
  number. A value its word cannot hold is refused in one sentence
  naming the key, before a file is written: for a float word a value
  `float` does not take or a finite number too large for a four-byte
  float (one that rounds to an infinity, above about
  $3.4 \times 10^{38}$ in magnitude); for an integer word a value
  `int` does not take (a NaN, an infinity, text such as `'5.0'`) or
  one beyond the range of a four-byte integer; for a text field text
  that is not ASCII. `e`, which the writer computes, is refused so
  when `b` and `delta` fit their words and
  $b + (n_{\rm pts} - 1)\thinspace\Delta$ does not, in a sentence that
  names `b`, `delta` and `npts` as well. The value given is named on
  one line, an array's repr joined, so the refusal stays one sentence.
  Text that reads as a number is written as that number, so
  `stla='19.5'` writes the file `stla=19.5` writes.
- **A NaN or an infinity for a float key.** `b` given as a NaN or an
  infinity is refused in one sentence naming it, before a file is
  written: the time axis cannot work with it, and `e` is computed
  from it. For every other float key the writer neither computes nor
  checks (`stla`, `evdp` or `baz`, and `depmin`, `depmax` and
  `depmen` when there are no samples), a NaN or an infinity is
  written as the unset value $-12345.0$, which is how SAC says a value
  is not known, in the header and in the footer of header version 7;
  the file is the one written without the key, and the reader omits
  the value. A finite value is written as given. A computed value
  given as a NaN agrees with no computation and is refused as above,
  and `delta` given as one is no positive sample interval.
- **Float words as read.** `read` returns each float word of the
  header that is set as the shortest decimal that names its four-byte
  float, the rule ADR 0006 gives the RSF writer for its own numbers:
  the fewest significant digits, nine at most, whose decimal packs to
  the same four bytes. The word that holds 0.01 reads 0.01, not
  0.009999999776482582, the float widened to python's double, so a
  header version 6 file reads as the version 7 file of the same trace,
  and its values go into an RSF axis as they come. Each value read
  packs to the word it was read from, so `write` given a header as
  read writes those words again. A NaN or an infinity is returned as
  it is, and an unset word is omitted as above.
- The reader refuses a file whose size is not $632 + 4\thinspace n_{\rm pts}$,
  or under header version 7 that or $808 + 4\thinspace n_{\rm pts}$: a
  version 7 header with no footer is read as it was before the footer
  was.
- **The footer.** A footer value that is set replaces the header's
  single-precision value of the same name in what the reader returns,
  for the names of the float block above (`delta`, `b`, `e`, `o`, `a`,
  `evlo`, `evla`, `stlo`, `stla`); an unset one ($-12345.0$) leaves
  the header's; the other footer words are ignored. The manual does
  not say which of the two a reader should take: the footer is taken
  because it is the same value at twice the precision. `write` with
  `nvhdr=7` writes the footer from the values it was given, the words
  it does not name unset.
- `evdp` is in km, as the manual has it (kilometers, with the note
  that it was meters before); `stel`, `stdp` and `evel` are in m. The
  module carries the values as given and converts nothing.

## 4. Tests

`tests/bridge/test_bridge.py`: files built by `struct.pack` alone are
read in both byte orders; written files read back sample for sample in
both orders, with the text fields and the computed values; a
truncated file, a file with no version, a zero interval and an
over-long text value are refused. Header version 7: a file built by
`struct.pack` alone is read in both byte orders, its footer's values
returned in double precision and its unset ones left to the header; a
file written with `nvhdr=7` reads back; a footer cut short and a
footer after a version 6 header are refused. Computed values given as
keys: each of the five refused when it disagrees with the samples,
and `nvhdr` 5, `iftype` 2 and `leven` 0 refused, no file left behind;
the five as computed accepted, the file the same to the byte as
without them; each of the five given as `None`, with five samples and
with none, the file the same to the byte as without it; `npts` as a
NaN, an infinity of either sign and text, `nvhdr` as a NaN, `iftype`
as an infinity and `leven` as text refused in that sentence, no file
left behind; `npts` as 5.0, 5.9 and a numpy integer 5 with five
samples accepted, the file the same to the byte as without it; a
header as read, of either version, written back. Other keys: each
float, integer and text key the writer neither computes nor checks,
given as `None`, the file the same to the byte as without it, with the
control that the station name written as the text `None` is another
file; `delta` as `None` and as text, and a value no word can hold
(text, a NaN, an infinity, a number beyond its four-byte word, text
that is not ASCII, and text for `depmin` with no samples), refused in
one sentence naming the key, no file left behind; text that reads as a
number, and numbers at the edge of a word's range, written as those
numbers, and `delta` as `'0.5'` the file `delta=0.5` writes. `nvhdr`,
`iftype` and `leven` given as `None`, and a key the writer does not
name given as `None` or as text, refused naming the key, no file left
behind; `e` beyond its word, from `b` and `delta` that fit theirs,
refused naming `b` and `delta`; an array of two dimensions for
`delta`, `b`, `stla` and `nzyear` refused in a sentence on one line.
A NaN or an infinity of either sign for `b`, as a python float and as
a numpy scalar, refused in one sentence naming it, no file left
behind; a NaN or an infinity for each float key the writer neither
computes nor checks, with five samples and with none, in header
versions 6 and 7, the file the same to the byte as without the key,
with the control that 19.25 is written as given and reads back.
Float words as read (#287): a version 6 file written with
`delta=0.01` and `b=0.1` reads 0.01, 0.1 and `e` 0.59, its header
that of the version 7 file but for `nvhdr`, in both byte orders, with
the control that each of those words widened is another number; every
named float word of 41 files built by `struct.pack` alone, random
words of every exponent and the edges (the largest float, the
smallest subnormal, a signed zero), reads as numpy's shortest repr of
its four-byte float and packs back to its word, a NaN and an infinity
as they are and $-12345$ unset; a header as read writes back the
bytes of its file, both versions and both byte orders, at 50 and
100000 samples; and an RSF axis made from the values read takes
`gbadd` and `gbcat` beside the tools' `d1=0.01 o1=0.1`, a version 6
file as a version 7 one (said and skipped where no build is found).
The control of the footer reads the same header without it: `delta`
0.1 as the footer has it, `b` and `evlo` to single precision.

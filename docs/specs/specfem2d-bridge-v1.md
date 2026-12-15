# The SPECFEM2D bridge: spec, v1

Updated 2026-12-14 00:11 MST

**Status: accepted 2026-11-17, every default and flagged item as proposed.** Written in an agentic session at Ahmed M. Ahmed's
instruction, porting his `m8r_specfem2d` package (CWP_CTEAM `826b28a`,
Apache-2.0) into gabbro as `gabbro.bridge.specfem2d`, beside the
SPECFEM3D bridge of ADR 0075, whose conventions it follows.
It lands in the draft pull request with the code it specifies
(`python/gabbro/bridge/specfem2d.py`); sect. 9 lists what the
maintainer's review rules on.

## 1. What the bridge is

SPECFEM2D (GPL-3.0), the 2-D spectral-element solver, is run at arm's
length from the user's own build, never linked, vendored, bundled or
imported (`docs/design/dependency-policy.md`). gabbro writes the deck
it reads, runs its two programs as separate processes, and reads its
seismograms back as RSF. The bridge is numpy only.

The method is Ahmed M. Ahmed's (`m8r_specfem2d`): the deck builder
(`sem_deck.py`), the output reader (`sem_io.py`), the model readers
(`rsf_model.py`) and the stiffness helpers (`mfd_inputs.py`), ported
onto gabbro's RSF I/O, under his Apache-2.0 grant, whose LICENSE and
NOTICE travel in `third_party/m8r_specfem2d/` (the "derived from"
form of `CLEANROOM.md` sect. 3). Three things of the package do not
come along: its own RSF reader and writer (`gabbro.io.rsf` replaces
it), its SCons files (they import Madagascar's SCons layer), and its
two `oracle/fs_flat/` decks, which are SPECFEM2D's own text (the
audit's verdict C): the user's own templates are patched instead
(sect. 3).

## 2. The inputs

| input | convention |
|:--|:--|
| `vp`, `vs`, `rho` | 2-D RSF, $n_1 = x$, $n_2 = z$, one field per file, every field on the same grid ($n$, $o$, $d$ equal). Depth is positive down, $o_2 = 0$ at the sea surface, and the model starts there. A file labelled $(z, x)$ is transposed on read; `axes='zx'` says so for an unlabelled file, and labels contradicting `axes` are refused. An unlabelled file read without `axes` is taken as $n_1 = x$, $n_2 = z$ with a warning, one `warning, axes:` line per file on stderr (its `log`), naming the file, the order taken and the two ways to say otherwise: label its axes, or pass `axes`. |
| units | SI: m, m/s, $\text{kg/m}^3$, s, and degrees for `theta`. An axis or field unit in km, km/s, g/cc, $\text{g/cm}^3$, ft or ms is refused. An unlabelled `vp` is taken as m/s unless its largest value, or the largest `rho`, is under 100. |
| water | $v_s = 0$ and homogeneous, above a single-valued sea floor: water below solid is refused. |
| `interfaces` | $n_1 = x$ samples, $n_2$ = horizons top-down, values depth [m]; horizon 1 is the sea floor. These are the mesher's curves. Without them the sea floor is the first $v_s > 0$ sample of each column and the solid is one layer. Written in double: a four-byte horizon moves by about $10^{-6}$ m. |
| `eps`, `delta`, `theta` | Thomsen's $\epsilon$ and $\delta$ (Thomsen, 1986) and the symmetry axis's tilt [deg], positive for a bed deepening with $x$ (in the solver's frame, $z$ up, where the bridge writes the Bond rotation by `theta`; a code whose $z$ points down holds the same medium rotated by $-$`theta`, $c_{15}$ and $c_{35}$ negated); each constant within a layer, with `vp`, `vs` and `rho`. The solver takes anisotropy per material only, so gridded anisotropy is refused, not approximated. |
| layer kinds | per layer: everything constant is a homogeneous material (isotropic, or anisotropic through the Voigt entries below); `vp`, `vs`, `rho` varying with zero anisotropy is tomographic (every such layer shares the one tomography file the solver allows); anything else is refused. |
| `sou`, `rec` | $n_1 = 2$ ($x$, depth), $n_2$ = points. More than one source writes one sub-deck per shot, `shot0000/`, `shot0001/`, ... |
| `wav` | $n_1 = n_t$, $d_1 = \Delta t$, $o_1 = 0$: injected verbatim (`time_function_type` 8, `factor` 1), resampled by FFT interpolation to the solver's step. Without it, `Settings.fpeak`, `nt` and `dt` select the solver's own Ricker (`time_function_type` 1, `factor` $10^9$). |

**Changed 2026-12-13 21:32 MST (issue #375, ruled by the maintainer
2026-12-13).** An unlabelled file read without `axes` was taken as
$n_1 = x$, $n_2 = z$ with a note in the log only, so a model stored
depth fastest ($n_1 = z$, the usual layout on disk) was read with $x$
and $z$ swapped and passed every later check when its swapped shape
was plausible. The rule is kept, and the note is now the warning
above; with labels, or with `axes` given, there is no warning. Nothing
that builds changes: the files under `DATA/` of every deck of
`tests/bridge/test_specfem2d.py` are the same to the byte.

Each path may also be an `(array, axes)` pair, the array in numpy
order and the axes `(o, d, n[, label, unit])`, axis 1 first, as the
SPECFEM3D bridge takes them. The array's shape is the axes' $n$ in
reverse order (axes of length 1 aside) when two or more of them are
longer than 1, and it is refused otherwise; a flat array, one axis
longer than 1, is read in order, $n_1$ fastest, when its size is the
product of the $n$, and refused otherwise. A transposed array whose
$n_1$ equals its $n_2$ has the right shape, and no check can see it.

The anisotropic stiffnesses are the 2-D P-SV Voigt entries of a VTI
medium,

$$ c_{33} = \rho v_{p}^2, \quad c_{55} = \rho v_{s}^2, \quad
   c_{11} = c_{33}(1 + 2\epsilon), \quad
   c_{13} = \sqrt{2\delta\thinspace c_{33}(c_{33} - c_{55}) + (c_{33} - c_{55})^2} - c_{55}, $$

rotated by `theta` about the out-of-plane axis with the Bond (1943)
matrix.

## 3. The deck

`write_deck(root, vp, vs, rho, sou, rec, settings, par_template,
source_template, eps=, delta=, theta=, interfaces=, wav=, axes=)`
writes `DATA/Par_file`, `SOURCE`, `STATIONS`, `interfaces.dat`,
`tomo_file.xyz` (when a layer is tomographic), `stf.txt` (with `wav`)
and `deck.json` in each deck folder. No CPU is spent: the deck is
there to read before anything runs.

**The box.** $x$ from $-p$ to $L + p$, with the solver's pad
$p = 2\lceil \text{pad} / h_x\rceil h_x$ (`Settings.pad_sem` overrides
it). The outer half of the pad is the C-PML; the inner half tapers
every anisotropic layer's $\epsilon$ and $\delta$ to zero in eight
column bands, because the solver's C-PML takes an anisotropic element
as isotropic. The free surface is on top; the box's bottom is flat at
`zbot` (default the model's last depth), and a slab of as many element
rows of height $h_x$ as the C-PML is thick lies under it, so the
bottom absorbing layer is flat and as thick as the sides. The solver's
$z$ is up: $z_{\rm sem} = Z_{\rm top} - \text{depth}$, with
$Z_{\rm top}$ the box bottom plus the slab.

**The mesh.** The internal mesher's curves are the sea floor and the
horizons, held constant into the pads at the curves' own $x$
sampling, plus the flat bottom, the slab's top and the surface;
`Settings.rows` gives the element rows per layer, water first, or
rows are chosen as below. The mesher spreads a
layer's $n$ rows over its thickness $t$ at every $x$, so between
interfaces with relief its elements run from
$h_z^{\rm lo} = t_{\min} / n$ tall at its thinnest point to
$h_z^{\rm hi} = t_{\max} / n$ at its thickest (the bottom layer's
thickness is measured down to `zbot`); $t_{\min}$ and $t_{\max}$
are measured on those curves, at their own samples and in the pads,
not at the grid's columns, and `deck.json` records them as each
layer's `thick_min` and `thick_max`; rows chosen for it are about
one per $h_x$ of $t_{\max}$, square elements where it is thickest.
Where those rows would be refused (sect. 4: an element far flatter
than wide where the layer is thinnest, or too many solver steps per
output sample) and one per $h_x$ of $t_{\min}$ would not, the deck
is built with the latter, the rows chosen before 2026-12-02, and a
warning names both and the refusal.

**Changed 2026-12-11 15:46 MST (issue #212).** $t_{\min}$ and
$t_{\max}$ were measured on the curves interpolated to the grid's
columns, while `interfaces.dat` holds them at their own samples. A
horizon sampled every 5 m on a 20 m grid, rising 200 m between two
columns, left the sediment's elements 6.67 m tall there while
`deck.json` said 20 m, and the step set on 20 m gave them a Courant
number of 0.871 against the 0.5 it is set by. They are now measured on
the mesher's curves, so the step is set on the shortest element the
mesh has and the resolution judged on its tallest; that deck gets
other rows when they are left out, and another `DT`. Where the curves
are sampled at the grid's columns, as in every deck of the suite and
the worked example, the measure and every file under `DATA/` are
unchanged.

**The materials.** The water, the tomography material when a layer is
tomographic, the homogeneous layers top-down, then, for each
anisotropic layer, its isotropic twin for the C-PML and the taper
bands. The tomography file is the model grid, extended constant into
the pads (and down to the box bottom when the bottom layer is
tomographic), with every node outside the tomographic layers given
the nearest tomographic sample of its column, so the solver's
interpolation never mixes water or a homogeneous layer into a
tomographic element. Its depth range is that of the tomographic
layers on the mesher's curves, at their own samples and in the pads,
as for the thickness above, with ten rows of the grid more above and
below.

**Changed 2026-12-13 23:33 MST (issue #464, decided on the
maintainer's rules 2026-12-13).** The depth range was taken on the
curves at the grid's columns. A tomographic basement whose top,
sampled every 5 m on the 20 m grid, rose 280 m between two columns
reached 80 m above the top of the file's grid, without a word. The
range is now taken on the mesher's curves, so the file covers every
element of a tomographic layer; the nodes it adds take the nearest
tomographic sample of their column, as every node outside the layers
does. Where the curves are sampled at the grid's columns, as in every
deck of the suite and the worked example, every file under `DATA/`
is unchanged.

**The time step.** The Courant rule per layer,
$\Delta t_C = 0.5\thinspace g\thinspace\min(h_x, h_z^{\rm lo}) / v_{\max}$ with
$g = (1 - \sqrt{3/7})/2$, the smallest GLL spacing per element size
for five GLL points (Komatitsch and Tromp, 1999), on the layer's
smallest element height; then the solver's
step is $\Delta t / m$, $m = \lceil \Delta t / \Delta t_C \rceil$,
with $m$ solver steps per output sample, so the seismograms land
exactly on $\Delta t$. `USER_T0` is $1.5 / f_{\rm peak}$, so $t = 0$
of the output is the source time function's first sample.

**The templates.** `Par_file` and `SOURCE` are never written from
nothing: the user's own, from their installation, are patched key by
key, and the material and region rows that follow `nbmodels` and
`nbregions` are replaced in place, by the SPECFEM3D bridge's
`patch_keys` and `replace_block`: a key not found exactly once is
refused, naming it, so a template of another version fails loudly.
`SOURCE` gets `xs`, `zs`, `f0`, `factor`, `source_type`,
`time_function_type` (and `name_of_source_file` with `wav`).
`Par_file` gets `title`, `SIMULATION_TYPE`, `NPROC` (1), `P_SV`,
`NSTEP`, `DT`, `time_stepping_scheme`, `MODEL`, `NSOURCES`,
`initialfield`, `seismotype` (2,4: velocity and pressure),
`NTSTEP_BETWEEN_OUTPUT_SEISMOS`, `NTSTEP_BETWEEN_OUTPUT_SAMPLE`,
`USER_T0`, the three seismogram format keys (binary single only),
`use_existing_STATIONS` (true, so the receiver sets of the template
are not read), the absorbing keys, `TOMOGRAPHY_FILE`,
`read_external_mesh`, `interfacesfile`, `xmin`, `xmax`, `nx`, the four
`absorb*` keys, and the output keys; `Settings.par` adds or overrides
any other.

**`deck.json`** records the box, the layers and their materials, the
time axis, the source, the receivers, the checks, the settings, every
input path, and this spec's path. It is RFC 8259 json: a float that is
not finite, such as an infinite check limit (`msub_refuse = inf`,
so that a check never binds), is recorded as the text `"inf"`,
`"-inf"` or `"nan"`, and the bridge reads that text back as the float.
It is written with `allow_nan=False`, so no bare `NaN` or `Infinity`
can be written.

**Changed 2026-12-11 21:23 MST (issue #458, ruled by the maintainer
2026-12-11).** An infinite limit was recorded as `Infinity`, and a
NaN `pml_elems` without a C-PML as `NaN`, neither of which is json: a
strict reader refused the file. Each is now recorded as its text. An
infinite limit is accepted as before, and a NaN limit is still refused
(sect. 4, issue #213). The files under `DATA/` are unchanged, and so
is the `deck.json` of a deck whose floats are all finite.

## 4. The checks

Refusals: an input not SI or not in the axis order its labels say;
grids that differ; a depth axis that does not start at 0 or
decreases; no water at all (no sample above the sea floor: the
bridge builds marine models, and a land model is refused in one
sentence, issue #147 of 2026-12-01); water that is not homogeneous,
or below solid; gridded
anisotropy; interfaces that cross, or do not span the model; a layer
with no thickness at some column, or at a sample of the mesher's
curves (between the columns, or in the pads), its top and bottom
meeting there (a layer that pinches out cannot hold its element rows;
the sentence names the layer and the first such x; issue #190, where
it ended in a ZeroDivisionError, changed 2026-12-01 14:11 MST); the
gridded sea floor more than a depth step from the sea-floor curve; a
flat bottom above the deepest interface; `hx` not dividing the model's
length; a C-PML that does not fit the pad; `rows` of the wrong length;
an anisotropic bottom layer with a C-PML; a source or receiver outside
the box; a wavelet whose length disagrees with `nt`.

Every check of this section is made before any file is written: a
refused deck writes nothing, and a folder that held a deck holds it
still, its files and its `deck.json` in agreement. With more than one
source every shot is checked before the first is written. A deck that
builds into a folder that holds a deck (`DATA/Par_file`) removes the
files of the bridge's own set (`Par_file`, `SOURCE`, `STATIONS`,
`interfaces.dat`, `tomo_file.xyz`, `stf.txt`) that it does not write,
so `DATA/` matches its `deck.json`; it never removes any other file,
and a folder that holds no deck keeps a file of those names.

**Changed 2026-12-11 15:46 MST (issue #211).** `interfaces.dat` and
`tomo_file.xyz` were written before the resolution and receiver
checks, and `STATIONS` before the source check: a deck refused at one
of them left those files in `DATA/` with no `Par_file`, `SOURCE` or
`deck.json`, and a refused rebuild of a folder that held a deck
replaced them under that deck's `deck.json`, `Par_file` and `SOURCE`
(receivers moved to 150 m under a `deck.json` that put them at 100 m).
With two shots, a refusal of the second left the first written. Each
now writes nothing. A deck that builds writes the same files as
before, byte for byte.

**Changed 2026-12-11 21:25 MST (issue #459, ruled by the maintainer
2026-12-11).** A deck rebuilt into a folder that held one left the
earlier deck's `tomo_file.xyz` (a tomographic deck rebuilt with
homogeneous layers) or `stf.txt` (a deck of `wav` rebuilt with the
solver's Ricker) in `DATA/`, under a `deck.json` that records neither.
Those are now removed, as above. A refused build or rebuild still
writes and removes nothing, and a deck built into a fresh folder
writes the same files as before.

A value that is not finite (a NaN or an infinity) in a model field,
in the interfaces, in a source or receiver coordinate or in the
wavelet, or in the origin or sampling of an axis whose coordinates
are used (a model's $x$ and depth, the interfaces' $x$, the wavelet's
time), is refused where the input is read, in one sentence that
names the file, how many of its values are not finite and where the
first one is: its indices, counted from 0, with its $x$ and depth for
a model sample, its $x$ for a horizon, and its time for a wavelet
sample.

**Changed 2026-12-01 10:40 MST (issue #144).** Such a value was not
checked for: the checks of this section are comparisons, and a
comparison is false for a NaN. One NaN in `vp` turned a homogeneous
basement into a tomographic layer and was written into
`tomo_file.xyz`, as was an infinite `vs`; a NaN receiver depth was
written into `STATIONS`, and one NaN wavelet sample made every line
of `stf.txt` a NaN, each without a warning. An infinite `vp` stopped
the build at a division by zero, and a NaN in `eps`, `delta`, `theta`
or a horizon was refused by a check made for something else (as
gridded anisotropy, or as water with $v_s$ not 0 for the sea floor).
Each is now refused as above. An input holding only finite values is
read as before.

A `Settings` value that cannot work is refused in one sentence that
names it, before any file of the deck is written: `nt` not finite or
under 2; `dt`, `fpeak`, `hx` or `courant` not finite or not above
zero; `pad_sem` not finite or negative, and `pad` the same when
`pad_sem` is not given (with or without a C-PML; beside `pad_sem`,
which sets the box, `pad` is not read and only has to be finite);
`zbot` not finite; `pml_elems` (under a C-PML) or an entry of `rows`
not a whole number, and `pml_elems` negative; `nt` not a whole
number; `seismos_every` a NaN or not a whole number (an infinite one
writes once, at the end); a NaN in `pml_elems` even without a C-PML,
where it is not read; a value of `par` that reads as a number and is
not finite, a float or text (`nan`, `inf`, `-inf` in any case, a
Fortran literal past a double), since it is written into `Par_file`
as given; a `factor` that reads
as a number, a float or a Fortran literal, and is not finite (`nan`,
`inf`, `1.d999`), since it is written into `SOURCE` as given, and a
`factor` that is a flag (`True` or `False`, python's or numpy's); a check limit (`ppw_warn`, `ppw_refuse`, `aspect_warn`,
`aspect_refuse`, `msub_warn`, `msub_refuse`) that is a NaN; and a
wavelet whose $d_1$ is not finite or not above zero, since it becomes
`dt`. The six limits are only compared, so any other number works (an
infinite one never binds); `seismos_every` is clamped to the solver
steps per output sample, and only a fraction of it is refused.

A number of `Settings` given as text, as a json file or a shell gives
it (`'20'`, `'2.5'`, `'1e-3'`, `'inf'`), an entry of `rows` among them,
is read as the number it spells, as python reads it, everywhere in the
bridge: the deck is the deck of the number, and `deck.json` records
the number. Text that spells no number is refused as above, naming
it, and text that spells a NaN is refused as a NaN. `factor`,
`title` and the values of `par` are text by design and are written as
given, but for a `factor` or a value of `par` that is not finite,
refused as above. A
flag of `Settings` (`pml`, `resolution`) given as text is read as the
flag it spells, `true`, `yes`, `on` or `1` as True and `false`, `no`,
`off` or `0` as False, in any case and with spaces around it, and
`deck.json` records the flag; any other text, the empty among it, is
refused in one sentence naming it.

**Changed 2026-12-13 23:38 MST (issue #465, decided on the
maintainer's rules 2026-12-13).** `hx`, `dt` and `nt` given as text
built, with `deck.json` recording the text, while `ppw_refuse`,
`msub_warn`, `pad`, `seismos_every`, `courant` and the other limits
given as text ended in a python `TypeError`, `nt = '900.0'` and a row
`'15.0'` in a `ValueError`, and `nt` and `dt` as text were refused as
disagreeing with a wavelet's axis of those numbers. Each now builds
the deck of its number, every file under `DATA/` the same; `'nan'`
given for `pml_elems` without a C-PML, which built, is refused as the
NaN it spells. A deck given numbers is unchanged. The SPECFEM3D
bridge refuses a number given as text where it computes with it (its
spec, sect. 4).

**Changed 2026-12-13 23:59 MST (after issue #465, decided on the
maintainer's rules 2026-12-13).** A flag given as text was read by
python's truth: any text but the empty was True, so `pml = 'false'`
built a C-PML deck and `resolution = 'no'` enforced the refusal
limits, with `deck.json` recording the text, while an empty `pml`
built Stacey. Each is now read as above, and other text, the empty
among it, is refused. A deck given True or False is unchanged.

**Changed 2026-12-13 23:41 MST (issue #467).** `factor` was not
tested: a NaN, as a float or as the text `nan`, built and wrote
`factor = nan` into `SOURCE`, a file the solver reads, as a NaN in
`par` went into `Par_file` before issue #461. A `factor` that is not
finite is refused as above, naming it, before any file is written.
A finite one, and text that reads as no number, are written as
before.

A `factor` not given (`None`, or blank text) takes the default of
sect. 3 ($10^9$ for the solver's Ricker, 1 for `wav`); any other but a
flag is written into `SOURCE` as given, zero among them, and a
`factor` that reads as zero (`0`, `0.0`, `0.d0`) warns in one line on
stderr that the source then has zero amplitude, so every seismogram
is zero.

**Changed 2026-12-13 23:56 MST (after issue #467, decided on the
maintainer's rules 2026-12-13).** A `factor` of zero given as a
number (`0`, `0.0`) was taken as not given and replaced by the
default, $10^9$ for the solver's Ricker, without a word. It is now
written as zero, with the warning; a zero given as a literal
(`0.d0`), always written as zero, now warns too. A deck given any
other `factor`, or none, is unchanged.

**Changed 2026-12-14 00:11 MST (after issue #467, decided on the
maintainer's rules 2026-12-13).** With the default taken only for a
`factor` not given, a `factor` of `True` or `False` (python's or
numpy's) was written into `SOURCE` as that text, where `False` had
given the default and `True` had always been written so. A flag is
refused as above, naming it, before any file is written.

**Changed 2026-12-14 00:02 MST (after issue #461, decided on the
maintainer's rules 2026-12-13).** A value of `par` given as the text
`nan`, `NaN`, `inf` or `-inf` was written into `Par_file` as that
text, as was a float infinity, while a float NaN was refused (issue
#461). Each is refused as above, naming the key, before any file is
written, and the sentence says whether it is a NaN or an infinity.
Any other value of `par` is written as before.

**Changed 2026-12-12 07:41 MST (issue #461, ruled by the maintainer
2026-12-12).** Three NaNs still built: `pml_elems` without a C-PML,
recorded in `deck.json` as `"nan"`; `seismos_every`, which acted as an
infinity; and a value of `par`, written into `Par_file` as `nan`. Each
is refused as above, naming it, before any file is written. A deck
built without a NaN is unchanged.

**Changed 2026-12-11 15:46 MST (issue #213, ruled by the maintainer
2026-12-03 04:33 MST).** The six limits were not tested, and a
comparison is false for a NaN: a deck the default `ppw_refuse` refuses
built with `ppw_refuse` a NaN, one the default `ppw_warn` warns about
built without a word with `ppw_warn` a NaN, and the same for the
`msub` limits, while `deck.json` recorded `NaN`, which is not json. A
NaN limit is refused as above, naming it. No deck that built with
numbers for its limits changes.

**Changed 2026-12-11 15:46 MST (issue #214).** `seismos_every` is a
count of solver steps, written into `NTSTEP_BETWEEN_OUTPUT_SEISMOS`,
an integer key: a whole one given as a float (`500.0`, or numpy's
`float64(500.0)`) was written `500.0`. It is written as the integer
`500`, as `pml_elems` is. A fraction is still cut by the clamp to a
multiple of the solver steps per output sample (`500.5` gives `500`),
now written as an integer too. A deck given an integer, or the
default, is unchanged.

**Changed 2026-12-11 21:21 MST (issue #457, ruled by the maintainer
2026-12-11).** A fractional `seismos_every` (`500.5`) was cut by the
clamp without a word and written `500`. It is refused as above,
naming it, before any file is written. A whole one given as a float
is still written as an integer, and a deck given an integer, or the
default, is unchanged.

**Changed 2026-12-01 10:48 MST (issue #149).** These ended in an
error of python's own or in a wrong file: `hx = 0`, a zero or
infinite `courant` and a wavelet with $d_1 = 0$ and no `fpeak` in a
ZeroDivisionError; a NaN `dt`, `hx`, `pad`, `pad_sem`, `nt`,
`courant`, `zbot`, `pml_elems` or entry of `rows` in a ValueError,
and an infinite `dt`, `pad`, `nt` or `zbot` in an OverflowError, each
from a conversion to an integer; a NaN `fpeak` was written into
`SOURCE` and `USER_T0`, a `courant` of $-0.01$ gave a negative
`NSTEP` and `DT`, and a NaN `zbot` under `rows` given by hand was
written into `interfaces.dat` before the source was refused as
outside the box. A negative `hx` or `pad` under a C-PML was refused
as a C-PML that does not fit the pad, and a `dt`, `fpeak` or `nt` too
small by one sentence for the three; each now has the sentence of its
own value. No value that built a correct deck is refused: without a
C-PML a negative `pad` builds a box inside the model, as it did.

**Changed 2026-12-02 21:44 MST (Aaron Girard's review of m8r_specfem2d pull
request 8, the package this bridge derives from).** Five holes, closed
here as its author closed them in that package (CWP_CTEAM pull request
11, merged into its main on 2026-12-02):

- Rows left out were taken where each layer is thinnest, while the
  guard judges it on its tallest elements (#140), so most models with
  relief were refused: a sea floor from 60 m to 600 m at `hx` 20 got 3
  rows of water and a refusal at 1.20 points. They are now about one
  per `hx` of the layer's largest thickness (sect. 3): that deck gets
  30 rows and builds. A deck that gave `rows` by hand is unchanged; one
  that left them out over relief gets more rows (the worked example:
  13, 16, 18 become 17, 20, 18). The cost: more rows over the same
  thinnest point give shorter elements there, so a shorter `DT` and
  more solver steps per output sample. A deck near `msub_refuse` can
  now be refused: that model at 2 Hz and `dt` 0.025 s built with 44
  steps per sample and is refused at 218; at `dt` 0.008 s it builds
  with 70, not 14. `rows` given by hand keeps the old rows. *Added
  2026-12-06 21:18 MST (Aaron Girard's review of gabbro pull request
  209):* such a deck keeps building. Where the new rows would be
  refused and the old ones would not, the old ones are used, with a
  warning: that model at 2 Hz and `dt` 0.025 s builds with 3 and 20
  rows and 44 steps per sample, and 5 m to 300 m of water at `hx`
  20, 1 Hz and `dt` 0.002 s, whose 15 new rows of water are 60:1
  at the shallow end, builds with 1 row and its 15:1 warning, each
  the deck it was.
- Without a C-PML a negative `pad` (or `pad_sem`) built a box inside
  the model: $-200$ m on a model 0 to 1200 m built $x$ 400 to 800. It
  is refused, so the sentence that ends the paragraph above no longer
  holds. Beside `pad_sem`, which sets the box, `pad` is not read: a
  negative one there builds the box of `pad_sem`, as it did
  (corrected 2026-12-06 21:18 MST, Aaron Girard's review of gabbro pull
  request 209: it was refused too).
- `nt`, `rows` and `pml_elems` could be fractions: `nt = 500.5` was
  cut to 500 without a word and `rows` to whole numbers, and a
  fractional `pml_elems` ended in an internal error. Each is refused.
- An axis whose origin or sampling is not finite was not checked: a
  NaN $o_1$ in the interfaces ended in a ValueError, and one in a model
  field was refused as water with $v_s \ne 0$. Each is refused where
  it is read, naming the input and the axis; so is a NaN $o_1$ in the
  wavelet, which passed the check that $o_1$ is 0. An `(array, axes)`
  pair whose array has another shape than its axes ended in a
  ValueError, or, when only the order of its axes differed, was
  reshaped into a scrambled model, which built or was refused for
  another reason. An array with two or more axes longer than 1 whose
  shape is not its axes', and a flat array whose size is not theirs,
  are refused in one sentence; a flat array of the right size is
  read as it was, and a transposed array whose $n_1$ equals its $n_2$
  cannot be seen (sect. 2). A whole `pml_elems`
  given as a float (10.0) was written as `10.0`; it is written as an
  integer.
- The sub-step refusal named the layer with the worst aspect, not the
  one whose Courant step binds `DT`; it names that layer, with its
  Courant length and $v_{\max}$. The warning for too few points per
  wavelength said to refine `hx` when a flat layer's
  elements were taller than wide; it now says to give the layer more
  rows whenever an element's height, not its width, is the coarser.

A layer with no thickness at a sample of the mesher's own curves (the
pads included, between the grid's columns) is refused as one with no
thickness at a column is. The sign of `theta` is unchanged: the
sentence of sect. 2 names its frame.

**Resolution and cost, per layer.** The two element heights of a
layer (sect. 3) go to different checks: the Courant rule takes the
smallest, $h_z^{\rm lo}$, and the resolution the largest,
$h_z^{\rm hi}$, because the layer's tallest elements are the ones
that sample a wavelength most coarsely. With $N = 5$ GLL points per
element edge, the coarser element dimension
$h = \max(h_x, h_z^{\rm hi})$, and $v_{\min}$ the layer's $v_p$ in
the fluid and its smallest $v_s$ in a solid:

$$ n_\lambda = \frac{(N - 1)\thinspace\lambda_{\min}}{h}, \qquad
   \lambda_{\min} = \frac{v_{\min}}{2.5\thinspace f_{\rm peak}}, $$

the GLL points per minimum wavelength at the Ricker's shoulder, with
the element aspect ratio $\max(h_x, h_z) / \min(h_x, h_z)$, the
worse of $h_z = h_z^{\rm lo}$ and $h_z = h_z^{\rm hi}$, and the
solver steps per output sample $m$. Below `ppw_warn` (5) warns, below
`ppw_refuse` (2.5) refuses, naming the layer; so does an aspect ratio
past `aspect_warn` (8) and `aspect_refuse` (40), and $m$ past
`msub_warn` (40) and `msub_refuse` (200). `Settings(resolution=False)`
reports the refusals as warnings and builds the same files under
`DATA/` byte for byte (`deck.json` records the guard's verdict, so it
differs). The Courant rule guards stability; these guard a deck that runs
cleanly and quietly disagrees with whatever it is compared against.
The limits are the usual five-point rules of thumb, not measurements
of the solver, and `deck.json` prints every number: per layer `hz`
($h_z^{\rm lo}$), `hz_max` ($h_z^{\rm hi}$), `h_eff` ($h$), `ppw`
($n_\lambda$) and `aspect`.

**Changed 2026-12-01 10:36 MST (issue #140).** The resolution and the
aspect ratio were taken on $h_z^{\rm lo}$ alone, so a layer with
relief passed the guard on its thinnest elements while its tallest
were under-resolved: three rows of water over a sea floor deepening
from 60 m to 600 m were reported at 12 points and built without a
warning, with 200 m elements holding 1.2. They are now taken as
above, and that deck is refused, naming the water. The limits, the
Courant step and every file under `DATA/` are unchanged; a layer of
one thickness is reported with the numbers it had; `hz_max` is new in
`deck.json`. One sentence changes with them: elements past
`aspect_refuse` because they are tall are refused as far taller than
wide, where the sentence said the layer was far thinner than an
element.

## 5. The run

`Install.resolve()` takes `SPECFEM2D_BIN` (the folder of `xmeshfem2D`
and `xspecfem2D`) and `SPECFEM_LAUNCH` (the words before a program,
such as `mpirun -np 1`; none runs a serial build directly), and
refuses, before anything runs, a missing folder, a missing program,
or a launcher that is neither an executable path nor on `PATH`.
`run_deck(root, install)` runs the two programs in each deck folder
(each shot's), logs to `OUTPUT_FILES/mesh.log` and `solver.log`, and
writes `OUTPUT_FILES/done` when the solver exits 0 and its log holds
its closing line; a deck with `done` is not run again.

## 6. The import

`import_run(root, out=, reccoord=, layout=, p=, vx=, vz=, ztop=, t0=)`
reads every shot of a run and writes:

| layout | file | axes |
|:--|:--|:--|
| `rct` (default) | `out` | $n_1$ receiver, $n_2$ component (`comps` names those recorded among `p`, `vx`, `vz`), $n_3$ `t` [s], $n_4$ shot |
| `trs` | `p`, `vx`, `vz` | $n_1$ `t` [s], $n_2$ receiver, $n_3$ shot |

- `vz` is positive down, the solver's sign flipped, to match the
  depth axis.
- $t = 0$ is the source time function's first sample: the solver's
  $t_0$ is added back, so the time axis is exactly $k\thinspace\Delta t$. A
  solver sample $k$ is the field at step $1 + km$, file time
  $k\thinspace m\thinspace\delta t - t_0$, with $t_0$ the `USER_T0` when positive, else
  $1.2 / f_0$ of the source ($2 / f_0$ for types 5 and 11, 0 for type
  10) plus `tshift`. `t0=` sets another origin.
- `reccoord` is the receivers used, $n_1 = 2$ ($x$, depth),
  $n_2$ = receivers, in the gather's order.
- The header carries `comps`, `vz`, `depth`, `sem_t0`, `sem_DT`,
  `sem_sample` and this spec's path.

Seismograms are read from the binary files (double, then single),
else the ASCII ones; a binary of the wrong size is refused. **An
existing run**, one this bridge did not write, is imported the same
way given `ztop`, the solver $z$ of the free surface, since it has no
`deck.json`.

## 7. Two traps

1. **The Ricker's sign.** The solver's own Ricker (type 1) is minus
   the textbook Ricker, at `factor` $10^9$; `wav` injects a wavelet
   verbatim at `factor` 1, so a textbook Ricker through `wav` gives
   the opposite polarity of the same `fpeak` run, and `factor` $-10^9$
   reproduces it (measured in sect. 8). Check polarity before
   comparing codes.
2. **Anisotropy is per material.** A smoothly varying $\epsilon$ or
   $\delta$ is refused rather than averaged into a material: split
   the model with `interfaces`, or set the anisotropy to zero and let
   the layer be tomographic.

## 8. Tests, the stored run and the worked example

`tests/bridge/test_specfem2d.py` (`make bridge`) needs no solver: the
stiffness helpers against closed forms, with a perturbation the
checks must catch; a three-layer marine deck from stand-in templates
written for the suite (`tests/bridge/data/sf2d_templates`), file by
file; the refusals of sect. 4, each a one-thing-wrong copy of that
deck, and a template missing a key or holding one twice; a value
that is not finite in each model field, the interfaces, the source,
the receivers and the wavelet, refused naming the file and the place,
with the control that the same sample set to its own value builds the
same deck; an infinite limit, and a NaN `pml_elems` without a C-PML,
recorded in `deck.json` as text that strict json reads and the bridge
reads back as the float; `Settings` values that cannot work, a NaN check limit
among them and a fractional `seismos_every`, each refused naming the value, and a whole `pml_elems`
or `seismos_every` given as a float written as an integer, with the controls that values at the edge of what
works build; the
resolution guard's warning, refusal, override and its byte-identical
`DATA/` on a good deck; a sea floor with relief, refused on its tallest elements
while its shortest set the time step, with the control that the same
rows over a flat sea floor build; the rows left out, one per `hx`
of each layer's largest thickness, and the old rows kept, with a
warning and the deck they build by hand, where the new ones would
be refused (60:1 elements; 218 steps per sample), with the control
that a deck refused under both rules is refused with the new rows;
an axis whose origin or sampling is not finite in a model field,
the interfaces and the wavelet, refused naming the axis, with the
control that one on the receivers' index axis builds; an `(array,
axes)` pair whose shape is not its axes', refused, with the controls
that well-shaped pairs are read and that a flat `vp`, receivers and
horizons of the right size build the 2-D pairs' deck byte for byte;
a negative `pad` or `pad_sem` refused, with the control that a
negative `pad` beside `pad_sem` builds the box of `pad_sem`; a
layer that pinches out between the grid's columns; a horizon
sampled more finely than the grid, its layers' element heights and
Courant numbers taken on the mesher's curves, with the control that
the same horizons flat build the elements of the grid's sampling; a
deck refused
for its resolution, a receiver, its source or its second shot's
source writing nothing in a fresh folder and leaving a deck already
there as it was, with the control that the deck builds its
tomography file; a tomographic deck and a deck of `wav` rebuilt as
the homogeneous Ricker deck, whose `DATA/` then holds that deck's
files and a file not of the bridge's set, with a refused rebuild
removing nothing and a folder with no deck keeping its own `stf.txt`;
the sub-step
refusal naming the layer whose Courant step binds `DT`, and the
warning's cure, rows or `hx`; a $(z, x)$ model building the same
deck, with the control
that the same bytes unlabelled do not; `wav`; two shots; the
installation refused three ways; a run through stand-in programs and
a failing one; synthetic seismograms imported sample for sample in
both layouts, `vz` flipped and the receivers in order; a foreign run
refused without `ztop` and equal with it; the stored run; and the
worked example's deck. The suite is m8r_specfem2d's `selftest.py`,
check for check, on gabbro's I/O; three mutations of the module (`vz`
unflipped, another $t_0$ rule, anisotropy dropped) each fail it.

**The stored run** (`tests/bridge/data/sf2d_run`, written by
`tests/bridge/data/make_sf2d_run.py`) is a real SPECFEM2D run of a
clean geometry: water at 1500 m/s, 600 m deep, the source and four
receivers at 300 m depth, 480 samples of 1 ms, so the direct wave is
isolated. Only the solver's ASCII pressure seismograms are kept (text,
so no byte can spell what the no-m8r gate looks for; each line's
trailing blanks stripped, every number as written), with `STATIONS`
and the `Par_file` and `SOURCE` reduced to the key lines the import
reads, 100 KB in all. Its import holds to the geometry: the
cross-correlation moveout equals $\Delta r / c$ within
$3.3 \times 10^{-4}$ s (0.33 samples), the fitted water speed is
1499.25 m/s ($-0.05$ per cent), and the arrivals sit a constant
$7.5$ ms after $t_0 + r/c$ (the 2-D Green's function), with the
control that the same run read with $t_0 = 0$ fails.

**The real-run leg** runs when `SPECFEM2D_BIN` and `SPECFEM2D_DATA`
(the folder of the installation's `Par_file` and `SOURCE`) are set:
a run whose import is the solver's pressure bitwise, the same
kinematics, the polarity of sect. 7 (a textbook Ricker through `wav`
with `factor` $-10^9$ against the `fpeak` run: relative $L_2$ under
0.02, the opposite sign over 1), and two shots in one gather.

**The worked example** (`tests/bridge/example_specfem2d.py`, the
package's own example): 2.4 km by 1.0 km, water over a VTI sediment
($\epsilon$ 0.10, $\delta$ 0.05) with 40 m of sea-floor relief over an
isotropic basement, a 10 Hz source and 80 receivers. The suite writes
its deck from the stand-in templates and holds its box, its time axis
and its resolution. The sea floor runs from 260 m to 340 m. Since
2026-12-02 21:44 MST the rows left out are 17, 20 and 18 (sized where each layer
is thickest), so the water's elements are 15.3 m to 20 m tall and the
sediment's 15.5 m to 19.5 m: 12 GLL points per minimum wavelength in
the water and 6.00 in the sediment, and the deck is written without a
warning. Before, the rows were 13, 16 and 18: 20 m to 26.2 m and
19.4 m to 24.4 m, 9.18 and 4.92 points, and one warning naming the
sediment.

**Run here.** 2026-11-16, SPECFEM2D 8.1.0 (`abf3196`, built serially
with gfortran in a folder outside the repository, its own `DATA/Par_file` and
`DATA/SOURCE` the templates): the suite's real-run leg, 84 checks, 0
failed; the worked example, 200 by 67 = 13,400 elements, 4,000
solver steps of 0.5 ms (two per output sample), 6.00 GLL points per
minimum wavelength in the sediment as the guard then counted them, at
the layer's thinnest point (4.92 at its thickest since issue #140,
for the same files under `DATA/` byte for byte; since the rows above
changed, the example's deck is no longer that deck), the eight taper
materials read by
the mesher as anisotropic, 98 s on one core, and a gather of 80
receivers, three components and 2,000 samples, every value finite.
The element and step counts are those m8r_specfem2d's README gives for
the same example.

## 9. For the maintainer's review

1. The placement: `gabbro.bridge.specfem2d`, a python API beside
   `specfem3d`, not registry tools, as ADR 0075 decides for the 3-D
   bridge; sect. 9 item 4 of `specfem3d-bridge-v1.md` asks the same
   question of both.
2. `SPECFEM2D_BIN`, not `SPECFEM_BIN`: one environment can hold both
   installations, and the 3-D suite's `SPECFEM_BIN` would otherwise
   run the 2-D leg against the wrong programs. `SPECFEM_LAUNCH` is
   shared. m8r_specfem2d also ran the binaries from `PATH` when no
   folder was set; the bridge, as the 3-D one, asks for the folder.
3. What the port changed of the package's behaviour, each because the
   templates are now the user's: `NPROC`, `MODEL`, `NSOURCES`,
   `P_SV`, `SIMULATION_TYPE`, `initialfield` and `read_external_mesh`
   are set rather than left to the template; `nrec` is no longer set
   (the stock template holds one per receiver set, and
   `use_existing_STATIONS` makes them unread); the three
   electromagnetic-attenuation keys the package added for 2024 and
   2025 versions are not added (a template of that version holds
   them); the deck's `run.sh` is gone (`run_deck` runs the programs).
4. The limits of sect. 4 and their defaults, which are the package's
   and differ from the 3-D bridge's (2.5 against 3 points to refuse).
5. The worked example's place: `tests/bridge/`, because
   `examples/` holds flows that ci runs and reproduces bit for bit,
   and this one needs a solver.
6. The stored run is the solver's output on our own inputs, which
   `CLEANROOM.md` sect. 2 admits (program output); none of the
   installation's text is in it.

## References

- Bond, W. L., 1943, The mathematics of the physical properties of
  crystals: Bell System Technical Journal, 22(1), 1-72.
- Komatitsch, D., and Tromp, J., 1999, Introduction to the spectral
  element method for three-dimensional seismic wave propagation:
  Geophysical Journal International, 139(3), 806-822,
  doi:10.1046/j.1365-246x.1999.00967.x.
- Thomsen, L., 1986, Weak elastic anisotropy: Geophysics, 51(10),
  1954-1966, doi:10.1190/1.1442051.

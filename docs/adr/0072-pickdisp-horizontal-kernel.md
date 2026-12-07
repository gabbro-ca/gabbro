# ADR 0072: Two-station picking reads RR and TT with the $J_0 - J_2$ kernel; ZR and RZ wait for their sign

**Status:** accepted, as proposed; amended 2026-12-04 (issue #368, below)
and 2026-12-05 (issue #270, below)
**Date:** 2026-11-15 (proposed), 2026-11-17 09:43 MST (accepted)
**Deciders:** aaronjgirard
**Supersedes:** ADR 0060 (two-station picking uses the vertical-component branches only)
**Related:** `docs/specs/two-station-v1.md` sect. 3 item 7, sect. 3b
and D5, `docs/specs/surface-wave-v1.md` D6,
`gabbro-passive/docs/specs/xcorr-v1.md` sect. 3 (rotation) and
sect. 8 (the mixed components), `third_party/seislib/MANIFEST.toml`,
`docs/specs/ftan-eikonal-v1.md`

Updated 2026-12-05 23:26 MST

## Context

This ADR decides which horizontal correlation blocks `pickdisp` can
read, and with which kernel. ADR 0060 pinned two-station picking to
the vertical ($J_0$) branches until each horizontal form had its own
anchor, and its note 1 predicted the trigger. The trigger has fired.
On 2026-11-15 the maintainer asked for the pickers of the 2023
Kilauea work to be in gabbro. His `NEW_CODES/METHODS.md` enumerates
the nine components, and his `Mbessel_disp.c` reads RR and TT with
$J_0 - J_2$ and ZR and RZ with $J_1$ on the odd fold (his program,
by his statement of 2026-11-15; the audit's Kilauea_ambient section).
ADR 0060 asked for three things before any of this: an anchor for
each form, no form taken on recollection, and an answer to note 2,
which tied Love from TT to the handedness of T.

**The anchors.** We hold each form to two sources and a test.

1. *The forms follow from plane waves averaged over azimuth* (Aki
   1957). Take a wave from azimuth $\theta$ to the pair's line and
   $x = kr$. The phase difference across the pair is
   $x\cos\theta$, and ZZ averages $\cos(x\cos\theta)$ to $J_0(x)$. A
   horizontal component along the line sees in-line motion (radial
   Rayleigh) as $\cos\theta$ at each station, so RR's Rayleigh part
   averages $\cos^2\theta \cos(x\cos\theta)$ to
   $\tfrac12(J_0 - J_2)$. It sees motion across the propagation
   direction (Love) as $\sin\theta$, so RR's Love part is
   $\tfrac12(J_0 + J_2) = J_1(x)/x$. TT is the other way about: Love
   gives $J_0 - J_2$ and Rayleigh $J_0 + J_2$. The tests
   (`pickdisp` K1) evaluate the three averages by quadrature, so
   none of these forms is taken on recollection.
2. *seislib*, whose picker tier 2 translates, carries $J_0 - J_2$
   "for Love and radially-polarized Rayleigh waves" under its
   `horizontal_polarization` flag, citing Kastle and others (2016).
   It sets the flag for every component but Z. The September 2026
   translation dropped that branch (its `get_zero_crossings` read
   "vertical polarization only"), so restoring it adds nothing that
   the cited line does not already hold.
3. *ZR and RZ*: `xcorr-v1.md` sect. 8 pins the mixed components as
   gabbro reads them. In an isotropic field, ZR relative to ZZ is
   $-i\eta\thinspace J_1(kD)/J_0(kD)$, with $\eta$ the H/V ratio, and
   prograde motion flips the sign. Haney, Mikesell, van Wijk and
   Nakahara (2012, GJI 191(1):189-206,
   doi:10.1111/j.1365-246X.2012.05597.x) is the published form. We
   checked the citation on 2026-11-15; its equations could not be
   opened from that session.

**Note 2, answered for RR and TT.** A product of two horizontals is
unchanged when both turn: $T \to -T$ at both stations leaves TT as
it is. Swapping the stations, which turns R and T by 180 degrees at
both, leaves RR and TT as they are too. RR and TT therefore do not
depend on the handedness of T or on which station is the master.
ZR and RZ do depend on the direction of R, which `xcorr` pins
(master to receiver, sect. 3), and on the sense of the motion, which
nothing pins.

## Decision

1. `pickdisp` takes `kernel=`: `j0` (the default) for ZZ, and `dj1`
   for RR and TT, $J_0 - J_2 = 2J_1'$. The names are those of the
   maintainer's program.
2. **Tier 1 reads `dj1` unchanged.** $2J_1'(x)$ has $J_0$'s
   far-field phase,
   $\sqrt{2/\pi x}\thinspace\cos(x - \pi/4 + 7/8x)$ against $J_0$'s
   $\cos(x - \pi/4 - 1/8x)$. Both forms were checked numerically to
   $2 \times 10^{-4}$ for $x \ge 20$. The ridge's miss therefore
   grows from $c/8x^2$ to $7c/8x^2$: about 3 m/s at the K4 pair's
   lowest frequency, inside the image's sample.
3. **Tier 2 matches the crossings to the zeros of $J_0 - J_2$**, as
   seislib does under `horizontal_polarization`. The translation
   finds those zeros to $2 \times 10^{-8}$. seislib interpolates them
   linearly on a grid of five points a zero, which is good to
   $2 \times 10^{-3}$ and moves with `cmin` and the band. This is a
   recorded departure.
4. **The other wave type** adds $J_0 + J_2$, which falls as
   $(kr)^{-3/2}$ against $(kr)^{-1/2}$. That is a tenth of the
   signal at 1.5 wavelengths, the distance the maintainer's program
   advises. `minlam=1.5` keeps the nearer pairs from tier 1, and
   stderr says so whenever `kernel=dj1` runs with `minlam=` below
   1.5. The default stays as it is.
5. **A block named in `xcorr_blocks=` must match its kernel.** ZZ
   goes with `j0`, and RR and TT with `dj1`. ZR and RZ are refused.
   RT, TR, ZT and TZ are refused too, since they vanish in a diffuse
   field. A block given by index, `xcorr`'s single-component `self`,
   or an unrotated block stays the user's to match, as before. The
   curves' header records `pickdisp_kernel=`, in the spirit of
   surface-wave D6. Amended 2026-12-04 for a block given by index
   that the list names, and for a list that no longer matches its
   blocks (issue #368): see the amendment below. Amended 2026-12-05
   for the block read when `block=` is not given (issue #270): see
   the second amendment below.
6. **ZR and RZ wait.** The sign of their $J_1$ follows the
   Rayleigh wave's sense of motion. Tier 1's far-field phase and
   tier 2's crossing directions both need that sign. Over a strong
   impedance contrast the fundamental mode can turn prograde in a
   band near its H/V peak, and there a fixed sign puts the picks
   half a cycle off, which looks plausible rather than failing. The
   maintainer's program avoids the question by matching every
   crossing to every zero and choosing the branch afterwards. That
   is another picker, and it would come as its own tool or tier
   under its own ADR.

## Consequences

- Love from TT and radial Rayleigh from RR become measurable with
  either tier. RR's Love part and TT's Rayleigh part are the
  near-field caveat of item 4, not an error in the kernel.
- `pickdisp` refuses volumes it used to read silently: a named block
  other than ZZ under the default kernel (RR, for instance, was read
  with $J_0$, which ADR 0060 forbade in substance). This is a
  changed behaviour, stated in the changelog.
- No code of `Mbessel_disp.c` is carried, only its kernel names and
  its 1.5-wavelength advice. The GPL v2 line in its header therefore
  does not reach this change, and the relicensing question stays
  with a port of that program, if one comes.
- On acceptance, ADR 0060's status reads "superseded by ADR 0072",
  and `two-station-v1.md` D5 points here.

## Amendment, 2026-12-04 00:11 MST: a block by index, and a list that no longer matches its blocks

**Ruled** by the maintainer on 2026-12-03: fix before 1.0.0, as a
refusal (issue #368).

**New evidence.** A read-only pass over the readers on 2026-12-03,
then a reproduction on a volume built in `xcorr`'s block order with
its header keys, showed two ways around item 5:

1. *By index.* On a rotated volume, `block=0` is the block
   `xcorr_blocks=` names RR. `pickdisp` read it with the default
   `kernel=j0` at exit 0, while `block=RR` was refused. `block=1`
   (RT) and `block=2` (RZ) were read the same way. `zerocross` read
   `block=0` with `j0` and `block=1` (RT) at exit 0.
2. *After a window of axis 4.* `window n4=1 f4=<b>` copies the
   header, so the result carries every name over one block. The
   default ZZ, or a name given with `block=`, then resolved to its
   index in the old list. On a `ZZ,RR` volume windowed to RR, the
   default read the RR data as ZZ with $J_0$. On the nine blocks
   windowed to ZZ, `block=RR` read the ZZ data in `pickdisp`,
   `zerocross`, `ftan`, `eikonal`, `pairasym` and `backproject`, all
   at exit 0. No reader checked that the list had one name per block.

When item 5 was written, a block given by index was taken to be a
block the header does not name. On a rotated volume it is named,
and the name is in the header the reader already holds.

**Amendment.**

- Where `xcorr_blocks=` names the block that a numeric `block=`
  picks, the name decides the kernel exactly as if it had been
  given. `pickdisp` refuses a kernel that does not match it, and
  refuses ZR, RZ, RT, TR, ZT and TZ by index as it does by name;
  `zerocross` takes the name's kernel when `kernel=` is not given,
  refuses another one, and refuses RT, TR, ZT and TZ by index
  (crossing-heatmap D14). The refusal names both, for example
  "block 0 (RR) reads with kernel=dj1, not kernel=j0".
- Every reader that selects a block (`pickdisp`, `zerocross`,
  `ftan`, `eikonal`, `pairasym`, `backproject`) refuses a volume
  whose `xcorr_blocks=` holds another count of names than it has
  blocks, in one line that names the file and both counts and says
  the list no longer matches, as after a window of axis 4.
- An index stays the user's to match where the header gives the
  block no name in the map: `xcorr`'s single-component `self`, an
  unrotated block (NN, NE and the rest), or a volume with no
  `xcorr_blocks=`. These read as before, with the same bytes.

**Checked before refusing.** No flow, test or example in the
repository windows axis 4 of a correlation volume ahead of a reader
(2026-12-04: the one window of axis 4 is a `ttfield` smoke check).
In `gabbro-passive`, the wa_dnr flow windows axis 4 only to export
each block as SEG-Y, and its `pickdisp` reads the whole volume with
`block=ZZ`.

**Consequences.** Volumes that were read silently with the wrong
kernel or the wrong block are now refused, or, in `zerocross` with
no `kernel=`, read with the kernel of the block's name: a changed
behaviour, stated in the changelog. The tests are `pickdisp` K5 and K6, `zerocross`
Z10, and a check in the groups of `pairasym` (S3), `backproject`
(S6), `ftan` (F1) and `eikonal` (E1).

## Amendment, 2026-12-05 23:26 MST: the block read when `block=` is not given

**Ruled** by the maintainer on 2026-12-05 22:43 MST: read the only
block when `block=` is not given, and name the choices when the
volume has several blocks and none is ZZ; both guards of the
amendment above stay (issue #270).

**New evidence.** `xcorr` of one component, the first usage line of
its manual, writes one block and names it `self`. Every reader took
ZZ when `block=` was not given and the header named its blocks, so
`ftan`, `pickdisp`, `zerocross`, `eikonal`, `pairasym` and
`backproject` each refused the simplest passive chain with
"block=ZZ is not among self" (the new-user trial of 2026-12-03). A
volume of one block leaves nothing to choose, so the refusal stopped
input that cannot be misread.

**Amendment.**

- When `block=` is not given and `xcorr_blocks=` holds one name over
  one block, every reader takes that block, whatever its name. A
  volume whose list names ZZ reads ZZ, and a volume with no list
  reads block 0, both as before.
- The block read this way meets the kernel of its name exactly as if
  the name had been given. `pickdisp` refuses a lone RR or TT under
  `kernel=j0` and reads it under `kernel=dj1` with no `block=`, and
  `zerocross` takes `dj1` for it when `kernel=` is not given. `self`
  and an unrotated name stay the user's to match.
- When `block=` is not given and the volume has several blocks, none
  of them ZZ, the refusal ends with the values to give: the names in
  the list, or an index from 0 to the last block.
- A list whose count of names is not the count of blocks is refused
  first, as the amendment above has it, so a window of axis 4 that
  kept every name over one block is refused for the default block
  as before.
- A `block=` that is given reads, or is refused, as before; that
  includes `block=ZZ` on a volume whose only block is `self`.

**Consequences.** No volume that was read reads differently: what
changes at exit 0 is a volume that was refused. `pickdisp`'s
"kernel=dj1 reads RR or TT: name the block with block=" now applies
where the default block is ZZ, since a lone RR or TT block needs no
`block=`. The tests are a check on an `xcorr_blocks=self` volume in
the groups of `pickdisp` (K6), `zerocross` (Z10), `pairasym` (S3),
`backproject` (S6), `ftan` (F1) and `eikonal` (E1), a lone RR block
in K6 and Z10, and an example in `ftan`'s manual.

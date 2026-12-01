# ADR 0072: Two-station picking reads RR and TT with the $J_0 - J_2$ kernel; ZR and RZ wait for their sign

**Status:** accepted, as proposed
**Date:** 2026-11-15 (proposed), 2026-11-17 09:43 MST (accepted)
**Deciders:** aaronjgirard
**Supersedes:** ADR 0060 (two-station picking uses the vertical-component branches only)
**Related:** `docs/specs/two-station-v1.md` sect. 3 item 7, sect. 3b
and D5, `docs/specs/surface-wave-v1.md` D6,
`gabbro-passive/docs/specs/xcorr-v1.md` sect. 3 (rotation) and
sect. 8 (the mixed components), `third_party/seislib/MANIFEST.toml`,
`docs/specs/ftan-eikonal-v1.md`

Updated 2026-11-30 12:17 MST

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
   surface-wave D6.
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

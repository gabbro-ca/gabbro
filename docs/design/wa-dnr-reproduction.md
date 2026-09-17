# Reproducing the WA DNR Phase I deliverable with gabbro

**Status: assessment, 2026-09-16**, on the maintainer's pointer to
`wendian.mines.edu:/projects/cwp/WA_DNR/DELIVERABLES`. Read over ssh:
the package's markdown (`README.md`, `pipeline/README.md`,
`DATA_MANIFEST.md`, `LICENSE.md`, `INSTALL_madagascar.md`), `par.txt`,
the driver shell script, the directory tree, and the command histories
in the RSF headers, which record every program and the order it ran
in. **Not read**: the `SConstruct` and the eleven `src/*.c` programs,
which the package itself licenses GPL-2.0-or-later as works derived
from Madagascar's `librsf`; the clean room keeps them shut, and the
recipe does not need them.

## 1. What the deliverable is

The passive (ambient-noise) products of the Washington DNR Horse
Heaven Hills three-component nodal experiment, Phase I: 144 nodes,
UTM 11N, about 5.5 km aperture, 1200 one-hour windows at 25 Hz after
decimation (window 0 at 2025-08-17 00:00 UTC), and from them:

- nine-component virtual-shot gathers (RR through ZZ, deconvolution
  correlation, lag $\pm 60$ s) exported as SEG-Y, the contractual
  data deliverable;
- absolute-offset gathers per component, symmetrized and stacked,
  broadband and in eight narrow bands (`*_off*`, `nb_*`);
- phase-velocity dispersion panels per component (`disp9_*`, `p9_*`);
- QC spectrograms over the recording time (`spec_*`);
- 3-D wavefield interpolations for movies (`*3D`, `*_wf`);
- the report, the beamer deck, and 45 EPS panels.

Everything ran under Madagascar from one `SConstruct` and one
`par.txt`; the custom programs are the tree's (`utils/`, `agirard/`,
`claude/`), rebuilt single-BLAS.

## 2. The pipeline, stage by stage, and what gabbro has

From the headers (every product carries the chain below) and the
pipeline README's table:

| stage | the deliverable ran | gabbro today | gap |
|---|---|---|---|
| 0 | `sfsegyread`, hourly windowing (`window`, `put`, `pad`, `cat`), 50 to 25 Hz anti-alias decimation (`sfaadecimate`) | `convert from=segy`, `window`, `put`, `pad`, `cat`, `bandpass` then `window j1=2` | a `decimate` tool (anti-alias filter and subsample in one) would be tidier; not blocking |
| 1 | multi-pass spline detrend (`sfdetrendSpline`: knot spacing 120 s, 60 s Gaussian pre-smooth, 3 passes, 0.05 Hz corner) | nothing | **`detrend`**: spline or polynomial trend removal per trace; standard, no provenance question |
| 2 | window RMS and percentile mask (`sfwindow_rms`, `sfpercmask`, top 5 percent rejected), earthquake mask from catalogs (`make_eq_mask.py`: $m = M_w - 1.66\log_{10}\Delta - 3.3 > 0$, three coda windows), applied by `sfselectdata2_opt` | `winselect keep=95` (the QC chain, spec `qc-chain-v1.md`) | **`winselect drop=`**: a file of window indices to drop, so the earthquake mask (a small python step on the catalogs) joins the RMS gate; then `keepout=` carries the survivors for the blanked-panel figures |
| 3 | temporal balance (`sftbal_omp`) | `agc` (running-RMS normalization) | confirm `tbal`'s definition against the report; likely `agc` with a long window |
| 4 | apply the mask | `winselect` | none |
| 5 | nine-component deconvolution correlation on the GPU (`sfxcorr_allcomp_gpu`, `maxlag=60`, `eps=1e-4`, `want_decon=y`) | `xcorr rotate=y decon=y eps=1e-4 domain=time maxlag=60` in `gabbro-passive`, cpu and cuda, A1 to A7 green | none in method; **scale is the test**: 144 stations, 1200 windows, 3 components is the correlator's window-streaming shape, and the roofline baseline says it is disk-bound |
| 6 | absolute-offset gathers (`sfxcorr_offset_gather`: 50 m bins to 6500 m, gaps of up to three bins interpolated, fold at least one), symmetrize (`reverse`, `math`), band panels (`bandpass`, `window`, `stack`) | `reverse`, `add`, `math`, `bandpass`, `window`, `stack` | **`offgather`**: bin the master by receiver volume into absolute-offset traces with fold, the audit's "correlation post-processing" family (CSM 2026, a maintainer's); one core tool |
| 7 | phase-velocity panels (`sfdispersion_bp_CL`, after `pad`, `fft1`, `window`) | `dispersion` (the phase-shift transform, `surface-wave-v1.md`) on the offset gather | confirm the `_CL` variant's transform against the report; the spec's Park (1998) form is the standard one |
| 8 | 3-D wavefield interpolation for movies (`sfxcorr_spatial_interp`) | nothing | **`spatinterp`**, figure-only; last |
| QC | spectrograms (`window`, `spectra`, `smooth`) | `psd` | none |
| export | SEG-Y with the documented unsigned-int16 `dt` and the rev 1 time scalar (`make_segy_headers.py`, `sfsegywrite`) | `convert to=segy` writes rev 1; the `dt = 40000` microsecond trap needs the writer to emit it as the unsigned value the report documents | check `segy-v1.md` for the unsigned `dt` case; a small writer change if not |
| figures | vplot | `gabbro.plot` (`grey`, `graph`, `wiggle`) | the 45 panels are a plot script, phase 8's kind of work |

So the chain is four core tools short (`detrend`, `winselect drop=`,
`offgather`, and the figure-only `spatinterp`), one writer check, and
the flow that strings them together under the engine, which is
handoff item 6 in any case. Nothing in the method is missing; every
custom program of the deliverable has a literature-route twin
already or is a small, provenance-free utility.

## 3. The data

`LICENSE.md` sect. 2: the virtual-shot gathers are data, not
software, provided to WA DNR and project partners under the Phase I
agreement; redistribution beyond the contracted parties is to be
confirmed with the principal investigator, who is the maintainer.
The raw cubes (124 GB per component on BeeGFS) are not in the
package. So:

- **As a reproduction in scratch**, black-box, committing nothing:
  permitted today by the standing test-data ruling, if the
  maintainer says so as PI. This would be the phase 7 exit's real
  run (ADR 0015: the chain end to end on continuous data, the
  correlator at scale) and the strongest possible test of the
  passive line, on a dataset that is the maintainer's own project.
- **As phase 8's open reproducible example**: only if WA DNR agrees
  to release the data or a subset; the II.COCO and II.KAPI GSN pair
  remains the open example until then.

The package's own software is GPL and Madagascar-derived; nothing
of it crosses, and gabbro's reproduction is a fresh flow calling
gabbro tools, which is the point of the exercise.

## 4. What "reproduce" would mean, concretely

1. Land `detrend`, `winselect drop=`, and `offgather` in the core
   (specs first, small).
2. Write the flow: read the SEG-Y, window hourly, decimate, detrend,
   QC (`eventmask` is the thesis's step; the deliverable used the
   RMS gate and the earthquake mask instead, both available),
   balance, correlate with `xcorr` at `maxlag=60 decon=y rotate=y`,
   gather by offset, symmetrize, band panels, `dispersion`, `psd`,
   export SEG-Y, draw the panels.
3. Run it on Wendian against the raw cubes, in scratch, and compare
   product by product with the deliverable's files, which are the
   reference: the gathers to a stated tolerance (decon and rotation
   conventions are where a sign or a factor would show), the panels
   by eye and by correlation. The correlator's A8 anchor, the QC
   chain's Q6, the surface-wave S4, and the flow itself all close
   on this run.
4. Record the run in the phase 7 review packet with hashes and
   commands, as phase 6 did, without committing data.

Cost, honestly: the three tools are a day; the flow and the first
end-to-end run on 144 stations by 1200 windows are the real work,
dominated by the correlator's disk-bound streaming shape and by
finding the convention differences between the deliverable's
programs and gabbro's. Two to four sessions on the cluster.

## 5. Decisions for the maintainer

- **D1**: permission, as PI, to run the raw cubes through gabbro in
  scratch on Wendian for the phase 7 exit.
- **D2**: whether to ask WA DNR about an open subset for phase 8.
- **D3**: the order: the three tools and the flow now, or after the
  remaining open rulings on the passive specs.

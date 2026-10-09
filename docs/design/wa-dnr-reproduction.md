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

*Settled 2026-10-09 15:25 MDT by the maintainer, as principal investigator: the
data will be public as soon as its links are up.*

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

## 6. The first run, 2026-09-17: a subset on Wendian

D1 granted; the three tools landed (`detrend`, `offgather`,
`winselect drop=`, core 67 tools); the flow written
(`gabbro-passive/examples/wa_dnr/`, sect. 4 item 2, every stage
through the SEG-Y export and on to the velocity map). The subset:
stations 1001 to 1012 (the first twelve), hourly windows 100 to 123
(a day that holds the Drake Passage teleseism, window 122), the
raw 50 Hz cubes of the deliverable's `inputs/` read in place, run
on g001 with one V100 through `gb run --jobs 4` inside an `srun`
allocation, in `/beegfs/scratch/agirard/wa_dnr_subset`, nothing
committed.

| item | result |
|---|---|
| tasks | 115, all ran; a rerun is a no-op |
| wall | 9 min 41 s (user 1 min 16 s, sys 2 min 39 s: the run is disk-bound, reading twelve stations by 24 windows out of 124 GB cubes three times) |
| first `gb plan` | about 15 min before it, once per work directory: the engine fingerprints the three raw binaries behind the headers (373 GB at 400 MB/s); the phase 7 plan review's D-hash |
| correlator | `xcorr rotate=y decon=y eps=1e-4 domain=time maxlag=60` on the card, nine blocks, no fallback notice |
| earthquake list | window 122 and its three coda windows dropped by `eq_windows`, then `winselect keep=95` on Z, the survivors applied to N and E |

**Against the deliverable's `ZZ9.rsf`** (144 stations, 1125 windows),
the same twelve stations, 132 ordered pairs, normalised
cross-correlation of the lag traces:

| comparison | median NCC |
|---|---|
| same pair, same lag sign | 0.145 (quartiles 0.108 and 0.207; best pairs 0.47, 0.36, 0.35) |
| same pair, lag reversed | 0.036 |
| stations swapped | 0.038 |
| best-lag shift | 0.00 s for every pair |

So the lag sign (positive lag: energy arriving at the master later),
the master and receiver roles, and the time origin agree with the
deliverable's programs; 24 windows against 1125 is where the 0.15
comes from (the stack's noise falls as the square root of the
window count), not a convention. The axes agree exactly: lags
$-60$ to $60$ s at 0.04 s (n1 = 3001), stations from 1001, offset
bins 131 at 50 m from 0 (`off9` against `ZZ9off`). The amplitude
scale differs by a constant of order $10^{-6}$ (ours smaller):
the balance (`scale axis=1`, unit peak per trace, against the
deliverable's `tbal`) and the deconvolution's normalisation are
where it sits; a constant, to be pinned with the full run. (Pinned
by the full run: 3.1e-5 with a factor-two spread across pairs, job
1996478 of 2026-09-20; `docs/phase-7-evidence.md` sect. 4. Noted
2026-09-25.)

What the flow found on the way, each now a decision in its spec:
the engine's named-input rule (core, landed); the two-byte SEG-Y
fields (README of the example); the tomography weight's units
(tomography D7); the minimum pair distance in wavelengths and the
fallback picker's cost (two-station D7).

**The last mile, the same day.** `pickpanel` on the broadband ZZ
panel, `pickdisp` on the ZZ block (`dmin=1000`, `tier=auto`: the
ridge alone kept no pair on 24 windows, the fallback kept 41 of 66),
`raytomo` under the L-curve swept from $10^2$ to $10^7$: 1 min 37 s
for the four tasks, and a map. The first twelve stations sit nearly
on a line (the grid's cells are 174 m by 17 m), so the map is a
profile, but the chain is closed on real data:

| frequency | pairs picked | pick median | map median over hit cells | weight chosen |
|---|---:|---:|---:|---:|
| 0.51 Hz | 38 | 1371 m/s | 1373 m/s | 3560 |
| 1.01 Hz | 38 | 1324 m/s | 1309 m/s | 2400 |
| 1.51 Hz | 30 | 1472 m/s | 1522 m/s | 1610 |
| 2.01 Hz and above | 8 to 9 | 2400 to 2800 m/s | tracks the picks | 2400 to 3560 |

Below 1.5 Hz the picks are dense and the map follows them; above
2 Hz eight pairs at 2400 to 2800 m/s on 24 windows are not to be
read as a velocity, and the full run decides. Two more findings on
the way: the python-seam tools ignored the launcher's `pack=y`
(fixed in the core the same hour), and `tier=1` alone is not enough
on a day of windows.

Next: the full run under the slurm executor with the correlator at
its streaming shape, the amplitude constant pinned against
`ZZ9.rsf` pair by pair, and the map on the whole array.

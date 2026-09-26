# Phase 7 evidence: the hashed summary of the review packet

Updated 2026-09-25 20:40 MDT

`PLAN.md` sect. 8's phase 7 exit says the run is "recorded in the
review packet with hashes and commands and committed nowhere". The
packet stays off-repo (it carries the maintainer's scratch paths, per
-run notes and 226 MB of comparison cubes), but a reviewer must be
able to check the closure without it. This file is that check: the
runs, the output digests, the comparison numbers, the commands, and
a manifest of every packet file with its digest, so that the packet
a reader is handed can be shown to be the one the phase closed on.
Ordered by the maintainer on 2026-09-25 after the external review's
finding 1.3 (`docs/design/critic-review-2026-09-25.md`).

Digests are blake2b at 128 bits, the engine's own (`gabbro.flow.cache.digester`),
unless a row says sha256.

## 1. The packet

`~/CODE/gabbro_wa_timing/` on the maintainer's Mac, 53 files, 227 MB,
last written 2026-09-25 10:58 MDT. Its own review is
`phase-7-review.md` there (424 lines; sect. 1 to 8 written 2026-09-20
to 2026-09-24, sect. 9 the closure addendum of 2026-09-25 10:57 MDT,
sect. 10 the sign-off of 2026-09-25 12:39 MDT). The run directories
it describes are on Wendian under `/projects/cwp/WA_DNR/` and
`/beegfs/scratch/agirard/`.

## 2. The runs

Flow `gabbro-passive/examples/wa_dnr/flow.py` at passive `a5a123f`,
with `trust='stat'` on the three raw fetches and `mem=40` on the
transpose; config `full.json` (`cpus 7`, `xcorr_gpus 4`,
`pick.tier 1`, tomography 24 by 24 under the L-curve). Inputs read
in place from the deliverable's `inputs/` (`N.rsf`, `E.rsf`, `Z.rsf`,
three 124 GB cubes, 144 stations by 1200 hourly windows at 50 Hz;
`coords.rsf`; `teleseisms.csv`). 119 tasks.

| job | node | window (MDT) | what | outcome |
|---|---|---|---|---|
| 1925111 | g002 | 09-17 14:23 to 09-18 00:01 | first full run, tier auto picker | 117 of 119, cancelled with the picker at 6 h 31 min |
| 1936490 | g001 | 09-18 00:07 to 04:15 | tier auto picker and map | completed |
| 1940900 | g001 | 09-18 06:53 to 07:51 | tier 1 picker and map | completed |
| 1943889 | g002 | 09-18 14:06 to 16:54 | full run, threaded tools | 119 of 119 |
| 1946958 | g002 | 09-18 21:27 to 23:35 | full run, threaded tools, hash while writing, default pool | 119 of 119 |
| 1954956 | g001 | 09-19 08:28 to 09:28 | map on 72 by 72 under the L-curve | completed |
| 1996414 | g001 | 09-20 16:30 to 16:42 | roughness-weight sweep on 72 by 72 | completed |
| 1996478 | g001 | 09-20 16:42 to 16:43 | pair-by-pair comparison with the delivered cubes | completed |
| 2076536 | shared | 09-23 | the same DAG under the slurm executor (`gabbrotest4`; task jobs 2076537 to 2076655, absorb 2076665) | 118 of 119 outputs identical to the third run, the map differing by grid only |

The three full runs (1925111 as far as it went, 1943889, 1946958)
produced identical content digests for every output, recorded in
each output's `.prov.json`:

| output | digest | tool | wall |
|---|---|---|---:|
| `c9.rsf`, nine blocks, 144 by 144 by 3001 | `1d072bdcba39cdcc734eba619ad7c3b7` | xcorr, four V100s | 917.6 s |
| `curves.rsf`, 4121 pairs by 46 frequencies | `0f47dd62852de5a1e89c588d5c2ab922` | pickdisp tier 1 | 59.3 s |
| `maps/tier1_72x72_rdamp1e4/map.rsf` | sha256 `d251e9da1ef0dfe5...` (as the packet records it) | raytomo, rdamp=10000 | 120 s |

## 3. The other two clauses

- **CPU and GPU agreement:** `gabbro-passive` `make agreement`,
  anchors A1 to A7 of `xcorr-v1.md` plus A9 (master batching bit for
  bit against the one-batch run), 108 checks on two V100s (g002),
  0 failed; 144 checks with `norm=coherency` on branch
  `xcorr-coherency` `2e4184a`, merged as passive `487408f`.
- **Roofline:** `gabbro-passive/docs/roofline/xcorr-v100-2026-09-15.md`
  and `xcorr-rtx4000-2026-09-15.md`, from `benchmarks/xcorr_roofline.py`
  under Nsight Compute: 70 per cent of the measured memory roofline
  at three shapes on both cards; target and reading in `xcorr-v1.md`
  sect. 6. These two are in the repositories, not the packet.

## 4. The comparison against the delivered cubes

Job 1996478, `compare_cubes.py` (manifest below), 20,592 ordered
pairs, negative lags, the reference's positive lags shifted by one
sample:

| block | against | NCC median (quartiles) | best shift at 0 | amplitude gabbro over m8r | roles swapped |
|---|---|---|---:|---|---:|
| ZZ | ZZ9 | 0.543 (0.425, 0.662) | 100 % | 3.1e-5 (2.2e-5, 4.7e-5) | 0.051 |
| RR | RR9 | 0.240 (0.107, 0.380) | 79 % | 3.6e-5 | 0.016 |
| TT | TT9 | 0.246 (0.108, 0.393) | 80 % | 3.5e-5 | 0.022 |
| ZR | RZ9 | -0.011 (-0.299, 0.289) | 44 % | 2.9e-5 | 0.001 |
| ZT | TZ9, sign flipped | -0.008 (-0.294, 0.287) | 45 % | 3.1e-5 | 0.000 |

**The amplitude constant is pinned at 3.1e-5 (gabbro over the
deliverable) with a factor-two spread across pairs**, from the full
run; the subset run of 2026-09-17 had it as "of order 1e-6, to be
pinned with the full run" (`wa-dnr-reproduction.md` sect. 6), and
the full run moved it. It sits in the balance (`scale axis=1`
against the deliverable's `tbal`) and the deconvolution's
normalisation. The 0.54 median on ZZ is the estimator (deconvolution
against cross-coherency) and the window selection; the best pairs
reach 0.98. RR and TT follow the reference's rotation defect by
azimuth (0.06 to 0.08 for east-west and north-south pairs, 0.38 to
0.42 near 45 and 135 degrees).

The product-level comparison (2026-09-23) and the synthetic with a
known dispersive curve (2026-09-24) are in the packet's sect. 3.4
and in `gabbro-passive/docs/specs/xcorr-v1.md` sect. 11.

## 5. Timing

| | gabbro, third run | m8r deliverable's build |
|---|---|---|
| to the SEG-Y and dispersion panels | 68.3 min | 68 min (job 1925112, g004, `scons -j 1`, sixteen threads) |
| whole chain to the map | 127.5 min (24 by 24, L-curve) | no map |
| correlator, nine blocks, four V100s | 15:18 | 12:13 |
| peak process memory | transpose 40 GB by budget, detrend 28 GB, else under 3 GB | decimation 25.8 GB |

## 6. The commands

```
## the chain, on an exclusive geop node (sallocgp), from a fresh directory
export PATH=$HOME/gabbro-omp/build-make:$HOME/gabbro-passive/build-cuda:$PATH
export GB_PYTHONPATH=$HOME/gabbro-omp/python PYTHONPATH=$HOME/gabbro-omp/python
export WA_DNR_ROOT=/projects/cwp/WA_DNR/DELIVERABLES/inputs WA_DNR_CONFIG=$PWD/full.json GB_DATAPATH=$PWD/datapath
gb plan
gb run --gpus 4
gb plan            # 0 of 119 would run

## the comparison and the weight sweep
python3 compare_cubes.py <run dir> /projects/cwp/WA_DNR/DELIVERABLES <out dir>
gbraytomo pairs=pairs.rsf nx=72 ny=72 epsmode=fixed rdamp=10000 minrays=4 hitsout=hits.rsf out=map.rsf pack=y < curves.rsf

## the reference build, as delivered
cd /projects/cwp/WA_DNR/m8rtest && scons -j 1
```

## 7. Manifest of the packet, 2026-09-25 20:40 MDT

Taken on the maintainer's Mac with `hashlib.blake2b(digest_size=16)`
over each file's bytes; `.DS_Store` excluded. A reader handed the
packet recomputes these and compares.

| digest | bytes | file |
|---|---:|---|
| `eb53197da338035a3fa7655e1abefb1a` | 714 | `build_negsym_gb.py` |
| `26fdd71cd65be659a86885599d4dcd96` | 1,484 | `build_tests.py` |
| `e63d12e7c6413f703e6157540fdbbdc9` | 2,348 | `coh.sbatch` |
| `9c5486460c7afc609e2a21167a47ba24` | 6,677 | `compare_cubes.py` |
| `032397ad98afc6d9a43b1a7d8d8f9374` | 5,332 | `compare_disp.py` |
| `d0ab1a214440ef68deac0220c7ade2e4` | 2,676 | `compare_picks.py` |
| `7d9a443e76d4d01256f104d5f432cba8` | 1,899 | `compare_whiten.py` |
| `1b8cbe97f5d3a6ea0e210d919a64698a` | 720,909 | `data/gb_disp_ZZ_bb.rsf` |
| `62ea61376f5bf546600ede59fd84a8da` | 1,572,812 | `data/gb_sym9_bb_ZZ.rsf` |
| `8896a01bff21ffbda482677985bfa0dc` | 106,392 | `data/hits_auto.rsf` |
| `5145b261794583f15420b3646ccca3ad` | 954,244 | `data/hits_t1_72_r1e4.rsf` |
| `196fb861a0b1db79d9fbdce449a65eac` | 954,285 | `data/hits_t1_72.rsf` |
| `705a86c3e4532755c84ef10b800ee720` | 106,392 | `data/hits_t1.rsf` |
| `a65191d11d5a0499848e11f6c74b7fa7` | 1,968,485 | `data/m8r_disp_ZZ_bb_packed.rsf` |
| `bf31e8d13f6676bcb596957880fe5289` | 7,723 | `data/m8r_disp_ZZ_bb.rsf` |
| `6643ee8a2237d88ce22a37b41b71924a` | 226,443,787 | `data/m8r_ZZ_bb_offSym.rsf` |
| `8cc4bbe1fc844f60086f84d3048867ab` | 106,392 | `data/map_auto.rsf` |
| `1e8269c42bb59b592f649bca28799fa5` | 954,244 | `data/map_t1_72_r1e4.rsf` |
| `0cf40c3128f7e2b9de26f59a2bb3e544` | 954,285 | `data/map_t1_72.rsf` |
| `ced6fc94749d5503780564181ea82f18` | 106,392 | `data/map_t1.rsf` |
| `8796fc4f28531c7cd4edd7ec6441f804` | 1,957 | `dispersion_tests.py` |
| `a2666e2061363031be0f36f4f1b7795e` | 8,909 | `figs/compare_disp.md` |
| `95bc5c122f8a049d8461d9a99fd3ee11` | 2,389 | `figs/compare.md` |
| `f489c78645220c8ba9e2af85da36e154` | 908,146 | `figs/fig_compare_disp.png` |
| `752a8c96fb07ab885b362bfd1259846b` | 356,717 | `figs/fig_compare.png` |
| `b5d42612ee44a6f42dbba3c7f8607d7c` | 465,797 | `figs/fig_disp_ZZ.png` |
| `57262e09c56091578a43e9b668294772` | 230,227 | `figs/fig_gather_ZZ.png` |
| `7ebf741bd5a85b2a3d381a13da9c93d0` | 56,568 | `figs/fig_maps_1p5Hz.png` |
| `748c069de43bd73e8f42a66f4e0d3613` | 219,134 | `figs/fig_maps_72_freqs_r1e4.png` |
| `fc88e8c80d949b64b2d74214ea4c9013` | 218,391 | `figs/fig_maps_72_freqs.png` |
| `a550a7ae3292df40cef91782b05f1d97` | 226,432 | `figs/fig_maps_pair_6f.png` |
| `3de72fe5c48aa674058e1c3cf49d7ebb` | 122,154 | `figs/fig_synth.png` |
| `fac502f129aec88ec0dbba5d07d8c10b` | 6,584 | `make_dispersive.py` |
| `49b0c00e16605cbaafda2f1671d166b3` | 7,855 | `make_figs.py` |
| `bc58cdaca994332f30d5c475d1fb6199` | 3,907 | `maps_README.md` |
| `07512aa70ab5a82f5b4bb3204a332806` | 3,355 | `minlam.sbatch` |
| `86a9a63b3df4eddbe146ecb32e76404e` | 22,132 | `phase-7-review.md` |
| `4274dfaffc8c93561f7d5d0a5651e873` | 1,712 | `picks.sbatch` |
| `9128b640ae7ccc688154b263647ace35` | 1,756 | `real_minlam.md` |
| `65f115ba6e7ad70c3e0eec83e2e6af12` | 6,961 | `report_tools.py` |
| `841735996ada1d7402a37986e1f00cba` | 3,139 | `score_sweep.py` |
| `76e70620f124c2f1737da45eb85bfc0a` | 2,280 | `synth_eval.md` |
| `f4a6cee2a0d0e4323650263a9f03432a` | 4,182 | `synth_eval.py` |
| `f9bce1fba71d4465142e8cdd7d6fe132` | 4,592 | `synth_minlam.md` |
| `6fd64a6388a1712ee09ffbb1fb4e52a9` | 2,194 | `synth.sbatch` |
| `25f0594e544c095883db810506790aef` | 1,645 | `tests.sbatch` |
| `369b707566a7ce64fcea83cc7a2e6d28` | 1,503 | `tests2.sbatch` |
| `18530744ea5dd2a22dea5d2741fccca8` | 23,629 | `TIMING_gabbro_vs_m8r_2026-09-17.md` |
| `8801549256235fdb56fb94836ad6ab53` | 4,259 | `TIMING_gabbro.md` |
| `58dcb6d7892a02e9418dab090e3a5392` | 3,198 | `TIMING_gabbro2.md` |
| `e8b3af5e6fb0c59200f1f67ffcd00650` | 3,227 | `TIMING_gabbro3.md` |
| `a9c142e582233fcc9e4e53669f5aca43` | 7,889 | `TIMING_m8r.md` |

## 8. What this file does not carry

The raw cubes, the run directories, and the per-run `.prov.json`
sidecars are on Wendian; the comparison cubes are in the packet. The
WA DNR data is the maintainer's project data, public with a DOI in
October 2026 and not redistributed here.

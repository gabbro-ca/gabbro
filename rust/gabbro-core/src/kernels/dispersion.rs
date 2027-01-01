// dispersion: a gather to a frequency by phase-velocity panel, the
// phase-shift transform.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/dispersion/main.c. Algorithm: Park, Miller
// and Xia (1998), SEG Expanded Abstracts 1377-1380.

use std::f64::consts::PI;
use std::num::NonZeroUsize;

use rayon::prelude::*;

use crate::axis::{Axis, snap};
use crate::kernels::fft::{Complex, RealFft, half_len};
use crate::token;
use crate::{Positive, Real, Result, bail};

/// Which offsets of a gather whose offsets carry both signs are imaged.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Branch {
    /// both branches, by |x|
    Fold,
    /// the positive offsets
    Causal,
    /// the negative offsets
    Acausal,
}

impl Branch {
    /// The names, as the C tool's offsets= has them.
    pub const NAMES: [&str; 3] = ["fold", "causal", "acausal"];

    fn name(self) -> &'static str {
        Self::NAMES[self as usize]
    }
}

impl std::str::FromStr for Branch {
    type Err = crate::Error;

    fn from_str(s: &str) -> Result<Branch> {
        Ok(match s {
            "fold" => Branch::Fold,
            "causal" => Branch::Causal,
            "acausal" => Branch::Acausal,
            _ => bail!("--offsets={s} is not fold, causal, or acausal"),
        })
    }
}

/// A phase-shift transform as asked for: `nv` phase velocities from
/// `vmin` to `vmax`, the band from `fmin` to `fmax` (Nyquist when None),
/// a transform `pad` samples long (n1 when None), the branch of a
/// two-sided gather to image, each trace's spectrum divided by its
/// magnitude (`norm`), and each frequency of the panel divided by its
/// largest value (`fnorm`).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Dispersion {
    pub vmin: f64,
    pub vmax: f64,
    pub nv: NonZeroUsize,
    pub fmin: f64,
    pub fmax: Option<f64>,
    pub pad: Option<NonZeroUsize>,
    pub offsets: Option<Branch>,
    pub norm: bool,
    pub fnorm: bool,
}

/// The bins a transform keeps: `nk` from bin `kmin` of a transform
/// `nfft` long, `df` apart.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Band {
    pub nfft: usize,
    pub kmin: usize,
    pub nk: usize,
    pub df: f64,
}

/// The traces one row of offsets keeps, in order, and the magnitude of
/// each one's offset.
#[derive(Debug, Clone, PartialEq)]
pub struct Row {
    pub keep: Vec<usize>,
    pub ax: Vec<f64>,
}

impl Dispersion {
    /// The checks before any input, in the C tool's order: finite
    /// velocities and --fmin, 0 < vmin < vmax, at least two velocities,
    /// and a --fmin at or above zero.
    pub fn check(&self) -> Result<()> {
        for (key, v) in [
            ("vmin", self.vmin),
            ("vmax", self.vmax),
            ("fmin", self.fmin),
        ] {
            if !v.is_finite() {
                bail!("--{key}={} is not finite", token::double(v));
            }
        }
        if self.vmin <= 0.0 || self.vmax <= self.vmin {
            bail!(
                "need 0 < --vmin={} < --vmax={}",
                token::double(self.vmin),
                token::double(self.vmax)
            );
        }
        if self.nv.get() < 2 {
            bail!("--nv={} must be at least 2", self.nv);
        }
        if self.fmin < 0.0 {
            bail!("--fmin={} must not be negative", token::double(self.fmin));
        }
        Ok(())
    }

    /// The velocity step.
    fn dv(&self) -> f64 {
        (self.vmax - self.vmin) / (self.nv.get() - 1) as f64
    }

    /// The bins kept of a trace of `n1` samples `d1` apart. Refuses a
    /// --pad shorter than the trace, a --fmax that is not finite or is
    /// below --fmin, and a band that holds no bin.
    pub fn band(&self, n1: usize, d1: Positive) -> Result<Band> {
        let d1 = d1.get();
        let nfft = self.pad.map_or(n1, NonZeroUsize::get);
        if nfft < n1 {
            bail!("--pad={nfft} is shorter than n1={n1}");
        }
        let df = 1.0 / (nfft as f64 * d1);
        let fmax = self.fmax.unwrap_or(0.5 / d1);
        if !fmax.is_finite() {
            bail!("--fmax={} is not finite", token::double(fmax));
        }
        if fmax < self.fmin {
            bail!(
                "--fmax={} is below --fmin={}",
                token::double(fmax),
                token::double(self.fmin)
            );
        }
        // the first bin at or above fmin to the last at or below fmax, a
        // hair of slack each way for an edge on a bin's own frequency;
        // both are whole numbers here, kmin at or above zero
        let kmin = (self.fmin / df - 1e-9).ceil().max(0.0);
        let kmax = (fmax / df + 1e-9).floor().min((half_len(nfft) - 1) as f64);
        if kmax < kmin {
            bail!("no frequency bin lies between --fmin and --fmax");
        }
        let (kmin, kmax) = (kmin as usize, kmax as usize);
        Ok(Band {
            nfft,
            kmin,
            nk: kmax - kmin + 1,
            df,
        })
    }

    /// The traces each row of offsets keeps (`xs` holds the rows, `n2`
    /// offsets each, one row for every gather or a row per gather):
    /// those with an offset, a nan leaving its trace out, and of a row
    /// whose offsets carry both signs, the branch --offsets names.
    /// Refuses an infinite offset, a two-sided row with no --offsets,
    /// a row that keeps fewer than two traces, and two kept traces at
    /// one offset.
    pub fn rows(&self, xs: &[f64], n2: usize) -> Result<Offsets> {
        let nrows = xs.len() / n2;
        let at = |r: usize| {
            if nrows == 1 {
                String::new()
            } else {
                format!("gather {r}: ")
            }
        };
        for (r, row) in xs.chunks_exact(n2).enumerate() {
            if let Some(j) = row.iter().position(|x| x.is_infinite()) {
                bail!(
                    "{}--x gives trace {j} an infinite offset; a nan offset leaves a trace out",
                    at(r)
                );
            }
        }
        let sided: Vec<bool> = xs
            .chunks_exact(n2)
            .map(|row| row.iter().any(|&x| x > 0.0) && row.iter().any(|&x| x < 0.0))
            .collect();
        if self.offsets.is_none()
            && let Some(r) = sided.iter().position(|&s| s)
        {
            bail!(
                "{}the offsets carry both signs, so --offsets must be given: fold images both branches by |x|, \
                 causal keeps the positive offsets, acausal the negative",
                at(r)
            );
        }
        let mut rows = Vec::with_capacity(nrows);
        for (r, (row, &sided)) in xs.chunks_exact(n2).zip(&sided).enumerate() {
            // offsets enter by magnitude: a wave arrives at |x|/c on
            // either side
            let branch = self.offsets.filter(|&b| sided && b != Branch::Fold);
            let (keep, ax): (Vec<usize>, Vec<f64>) = row
                .iter()
                .enumerate()
                .filter(|&(_, &x)| match branch {
                    _ if x.is_nan() => false,
                    Some(Branch::Causal) => x > 0.0,
                    Some(Branch::Acausal) => x < 0.0,
                    _ => true,
                })
                .map(|(j, &x)| (j, x.abs()))
                .unzip();
            let kept = keep.len();
            if kept < 2 {
                let s = if kept == 1 { "" } else { "s" };
                match branch {
                    Some(b) => bail!(
                        "{}--offsets={} leaves {kept} trace{s}; the transform needs at least two",
                        at(r),
                        b.name()
                    ),
                    None => bail!(
                        "{}--x leaves {kept} trace{s} with an offset, a nan leaving its trace out; the transform \
                         needs at least two",
                        at(r)
                    ),
                }
            }
            // two traces at one offset: of the traces sorted by offset and
            // then by place, each that ties the one before it pairs with the
            // first of its offset, and the pair named is the one whose first
            // trace comes first
            let mut order: Vec<usize> = (0..kept).collect();
            order.sort_by(|&a, &b| ax[a].total_cmp(&ax[b]).then(a.cmp(&b)));
            let tie = order
                .chunk_by(|&a, &b| ax[a] == ax[b])
                .filter(|run| run.len() > 1)
                .map(|run| (run[0], run[1]))
                .min();
            if let Some((a, b)) = tie {
                bail!(
                    "{}traces {} and {} are at the same offset {}",
                    at(r),
                    keep[a],
                    keep[b],
                    token::double(ax[a])
                );
            }
            rows.push(Row { keep, ax });
        }
        Ok(match <[Row; 1]>::try_from(rows) {
            Ok([row]) => Offsets::All(row),
            Err(rows) => Offsets::PerGather(rows),
        })
    }

    /// Axis 2 of a panel: the velocities, in the offsets' unit over the
    /// time unit when both are named.
    pub fn axis(&self, xunit: Option<&str>, tunit: Option<&str>) -> Axis {
        let unit = match (xunit, tunit) {
            (Some(x), Some(t)) if !x.is_empty() && !t.is_empty() => Some(format!("{x}/{t}")),
            _ => None,
        };
        Axis {
            n: self.nv.get(),
            d: snap(self.dv()),
            o: self.vmin,
            label: Some("Velocity".into()),
            unit,
        }
    }

    /// The transform fitted to gathers of `n1` samples `d1` apart by `n2`
    /// traces, the band `band` and the traces each gather keeps.
    pub fn plan(
        &self,
        n1: usize,
        d1: Positive,
        n2: usize,
        band: Band,
        offsets: Offsets,
    ) -> Transform {
        Transform {
            fft: RealFft::new(band.nfft),
            n1,
            d1: d1.get(),
            n2,
            band,
            offsets,
            d: *self,
        }
    }

    /// Bytes the transform holds past its input and output, `threads`
    /// gathers at once each with `nkeep` traces kept: per gather its
    /// panel in double, its band spectra and live counts, and a trace's
    /// transform rows, and the plan they share (in f64, so a size past
    /// any machine's is still a number to refuse).
    pub fn working_bytes(&self, band: Band, nkeep: usize, threads: usize) -> f64 {
        let (nk, nv, nfft) = (band.nk as f64, self.nv.get() as f64, band.nfft as f64);
        let c = size_of::<Complex<f64>>() as f64;
        let bins = half_len(band.nfft) as f64;
        let each = nk * nv * 8.0 + nk * nkeep as f64 * c + nk * 8.0 + nfft * 8.0 + 2.0 * bins * c;
        threads as f64 * each + 2.0 * nfft * c
    }
}

/// Axis 1 of a panel: the band's frequencies, in Hz for a time axis in
/// seconds, 1/unit for another unit, and none for none.
pub fn frequency_axis(band: Band, tunit: Option<&str>) -> Axis {
    Axis {
        n: band.nk,
        d: snap(band.df),
        o: snap(band.kmin as f64 * band.df),
        label: Some("Frequency".into()),
        unit: match tunit {
            None | Some("") => None,
            Some("s") => Some("Hz".into()),
            Some(u) => Some(format!("1/{u}")),
        },
    }
}

/// The traces a transform keeps: one row for every gather, or a row per
/// gather.
#[derive(Debug, Clone, PartialEq)]
pub enum Offsets {
    All(Row),
    PerGather(Vec<Row>),
}

impl Offsets {
    /// The row of gather `g`.
    fn of(&self, g: usize) -> &Row {
        match self {
            Offsets::All(row) => row,
            Offsets::PerGather(rows) => &rows[g],
        }
    }

    /// The most traces any row keeps.
    pub fn widest(&self) -> usize {
        match self {
            Offsets::All(row) => row.keep.len(),
            Offsets::PerGather(rows) => rows.iter().map(|r| r.keep.len()).max().unwrap_or(0),
        }
    }
}

/// A phase-shift transform fitted to its gathers.
pub struct Transform {
    fft: RealFft,
    n1: usize,
    d1: f64,
    n2: usize,
    band: Band,
    offsets: Offsets,
    d: Dispersion,
}

impl Transform {
    /// Samples in a panel (nk frequencies by nv velocities); the step
    /// checked that it and every gather's together can be counted.
    fn panel(&self) -> usize {
        self.band.nk * self.d.nv.get()
    }

    /// The panel of each gather of `data`, gathers in parallel, and the
    /// fewest traces live at any frequency of any gather (n2 for no
    /// gather, which loses none). Each panel is its gather's alone, so
    /// the bytes do not depend on the thread count.
    pub fn panels<T: Real>(&self, data: &[T]) -> (Vec<T>, usize) {
        assert!(
            data.len().is_multiple_of(self.n1 * self.n2),
            "a partial gather"
        );
        let ng = data.len() / (self.n1 * self.n2);
        let mut out = vec![T::zero(); ng * self.panel()];
        let fewest = data
            .par_chunks_exact(self.n1 * self.n2)
            .zip(out.par_chunks_exact_mut(self.panel()))
            .enumerate()
            .map(|(g, (gather, panel))| self.one(gather, self.offsets.of(g), panel))
            .min()
            .unwrap_or(self.n2);
        (out, fewest)
    }

    /// The panel of one gather into `out`, and the fewest traces of the
    /// row live at any of its frequencies. A trace is live at a frequency
    /// where its spectrum is not zero; the sum there is divided by that
    /// count under either --norm, since a dead trace adds nothing to it.
    fn one<T: Real>(&self, gather: &[T], row: &Row, out: &mut [T]) -> usize {
        let Band { kmin, nk, df, .. } = self.band;
        let nkeep = row.keep.len();
        assert_eq!(gather.len(), self.n1 * self.n2, "a partial gather");
        assert_eq!(out.len(), self.panel(), "a panel of another size");
        let traces: Vec<&[T]> = gather.chunks_exact(self.n1).collect();
        // the band spectra frequency by frequency, the kept traces along
        // each, so a frequency's sum reads one row
        let mut spec = vec![Complex::new(0.0, 0.0); nk * nkeep];
        let mut live = vec![0usize; nk];
        let mut w = self.fft.scratch();
        for (i, &j) in row.keep.iter().enumerate() {
            self.fft.load(&mut w, traces[j]);
            self.fft.forward(&mut w);
            for ((at, &z), l) in spec
                .chunks_exact_mut(nkeep)
                .zip(&w.spec[kmin..kmin + nk])
                .zip(&mut live)
            {
                // the spectrum in data units times time (the transform
                // scaled by d1), which --norm divides out
                let mag = z.norm();
                *l += usize::from(mag > 0.0);
                at[i] = match (self.d.norm, mag > 0.0) {
                    (false, _) => z * self.d1,
                    (true, true) => z / mag,
                    (true, false) => Complex::new(0.0, 0.0),
                };
            }
        }
        // for each velocity the moveout undone and the traces summed
        let mut panel = vec![0.0f64; self.panel()];
        let dv = self.d.dv();
        panel
            .par_chunks_exact_mut(nk)
            .enumerate()
            .for_each(|(iv, prow)| {
                let c = self.d.vmin + iv as f64 * dv;
                for (k, ((p, at), &cnt)) in prow
                    .iter_mut()
                    .zip(spec.chunks_exact(nkeep))
                    .zip(&live)
                    .enumerate()
                {
                    let w = 2.0 * PI * (kmin + k) as f64 * df;
                    let sum =
                        at.iter()
                            .zip(&row.ax)
                            .fold(Complex::new(0.0, 0.0), |acc, (&s, &x)| {
                                let (sn, cs) = (w * x / c).sin_cos();
                                acc + s * Complex::new(cs, sn)
                            });
                    *p = if cnt > 0 {
                        sum.norm() / cnt as f64
                    } else {
                        0.0
                    };
                }
            });
        if self.d.fnorm {
            let mut top = vec![0.0f64; nk];
            for prow in panel.chunks_exact(nk) {
                top.iter_mut().zip(prow).for_each(|(t, &v)| *t = t.max(v));
            }
            for prow in panel.chunks_exact_mut(nk) {
                prow.iter_mut()
                    .zip(&top)
                    .filter(|(_, t)| **t > 0.0)
                    .for_each(|(v, t)| *v /= t);
            }
        }
        for (o, &v) in out.iter_mut().zip(&panel) {
            *o = T::of_f64(v);
        }
        live.into_iter()
            .min()
            .expect("a band holds at least one bin")
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::positive::pos;

    fn disp(vmin: f64, vmax: f64, nv: usize) -> Dispersion {
        Dispersion {
            vmin,
            vmax,
            nv: NonZeroUsize::new(nv).unwrap(),
            fmin: 0.0,
            fmax: None,
            pad: None,
            offsets: None,
            norm: true,
            fnorm: false,
        }
    }

    #[test]
    fn two_spikes_one_sample_apart_align_at_their_velocity() {
        // the tool.toml example: n1=8, unit offsets 0 and 1, spikes at
        // samples 0 and 1, one bin at 0.125
        let d = Dispersion {
            fmin: 0.125,
            fmax: Some(0.125),
            ..disp(1.0, 2.0, 2)
        };
        let band = d.band(8, pos(1.0)).unwrap();
        assert_eq!((band.kmin, band.nk), (1, 1));
        let rows = d.rows(&[0.0, 1.0], 2).unwrap();
        let t = d.plan(8, pos(1.0), 2, band, rows);
        let mut g = vec![0.0f32; 16];
        g[0] = 1.0;
        g[9] = 1.0;
        let (p, live) = t.panels(&g);
        assert_eq!(live, 2);
        assert_eq!(p, vec![1.0, 0.980_785_25]);
    }

    #[test]
    fn a_gather_per_row_and_a_row_for_all_give_the_same_panels() {
        let d = Dispersion {
            fmin: 0.125,
            fmax: Some(0.125),
            ..disp(1.0, 2.0, 2)
        };
        let band = d.band(8, pos(1.0)).unwrap();
        let mut g = vec![0.0f64; 32];
        g[0] = 1.0;
        g[9] = 1.0;
        g[16] = 1.0;
        g[25] = 1.0;
        // the second gather at twice the offsets aligns at c = 2
        let per = d
            .plan(
                8,
                pos(1.0),
                2,
                band,
                d.rows(&[0.0, 1.0, 0.0, 2.0], 2).unwrap(),
            )
            .panels(&g)
            .0;
        assert!(
            (per[0] - 1.0).abs() < 1e-12 && (per[3] - 1.0).abs() < 1e-12,
            "{per:?}"
        );
        let all = d
            .plan(8, pos(1.0), 2, band, d.rows(&[0.0, 1.0], 2).unwrap())
            .panels(&g)
            .0;
        assert_eq!(all[..2], per[..2]);
    }

    #[test]
    fn a_dead_trace_is_not_counted() {
        let d = disp(1.0, 2.0, 3);
        let band = d.band(16, pos(1.0)).unwrap();
        let t = d.plan(16, pos(1.0), 3, band, d.rows(&[0.0, 1.0, 2.0], 3).unwrap());
        let mut g = vec![0.0f64; 48];
        g[0] = 1.0;
        g[17] = 1.0;
        let (p, live) = t.panels(&g);
        assert_eq!(live, 2);
        assert!(p.iter().all(|&v| v <= 1.0 + 1e-12));
    }

    #[test]
    fn the_branches() {
        let x = [-2.0, -1.0, 1.0, 3.0];
        let msg = |d: Dispersion, x: &[f64]| d.rows(x, x.len()).unwrap_err().to_string();
        assert!(
            msg(disp(1.0, 2.0, 2), &x).contains("carry both signs, so --offsets must be given")
        );
        let fold = Dispersion {
            offsets: Some(Branch::Fold),
            ..disp(1.0, 2.0, 2)
        };
        assert!(msg(fold, &x).contains("traces 1 and 2 are at the same offset 1"));
        // the pair whose first trace comes first, as C names it
        assert!(
            msg(fold, &[3.0, 1.0, 2.0, -1.0, -3.0])
                .contains("traces 0 and 4 are at the same offset 3")
        );
        let causal = Dispersion {
            offsets: Some(Branch::Causal),
            ..disp(1.0, 2.0, 2)
        };
        assert_eq!(
            causal.rows(&x, 4).unwrap(),
            Offsets::All(Row {
                keep: vec![2, 3],
                ax: vec![1.0, 3.0]
            })
        );
        let acausal = Dispersion {
            offsets: Some(Branch::Acausal),
            ..disp(1.0, 2.0, 2)
        };
        assert!(msg(acausal, &[-2.0, 1.0, 3.0]).contains("--offsets=acausal leaves 1 trace;"));
        assert_eq!(
            acausal.rows(&[-2.0, 1.0, 3.0, -1.0], 4).unwrap().of(0).keep,
            vec![0, 3]
        );
        // a one-sided row asks no question and a nan leaves its trace out
        assert_eq!(
            disp(1.0, 2.0, 2)
                .rows(&[f64::NAN, 1.0, 2.0], 3)
                .unwrap()
                .of(0)
                .keep,
            vec![1, 2]
        );
        assert!(
            msg(disp(1.0, 2.0, 2), &[f64::NAN, 1.0]).contains("--x leaves 1 trace with an offset")
        );
        let two = disp(1.0, 2.0, 2)
            .rows(&[0.0, 1.0, 0.0, f64::INFINITY], 2)
            .unwrap_err()
            .to_string();
        assert!(
            two.contains("gather 1: --x gives trace 1 an infinite offset"),
            "{two}"
        );
    }

    #[test]
    fn refusals() {
        let msg = |d: Dispersion| d.check().unwrap_err().to_string();
        assert!(msg(disp(2.0, 1.0, 2)).contains("need 0 < --vmin=2 < --vmax=1"));
        assert!(msg(disp(0.0, 1.0, 2)).contains("need 0 <"));
        assert!(msg(disp(1.0, 2.0, 1)).contains("--nv=1 must be at least 2"));
        assert!(msg(disp(f64::NAN, 2.0, 2)).contains("--vmin=nan is not finite"));
        assert!(
            msg(Dispersion {
                fmin: -1.0,
                ..disp(1.0, 2.0, 2)
            })
            .contains("--fmin=-1 must not be negative")
        );
        let band = |d: Dispersion| d.band(8, pos(1.0)).unwrap_err().to_string();
        assert!(
            band(Dispersion {
                pad: NonZeroUsize::new(4),
                ..disp(1.0, 2.0, 2)
            })
            .contains("--pad=4 is shorter")
        );
        assert!(
            band(Dispersion {
                fmin: 0.3,
                fmax: Some(0.2),
                ..disp(1.0, 2.0, 2)
            })
            .contains("is below --fmin")
        );
        assert!(
            band(Dispersion {
                fmin: 0.13,
                fmax: Some(0.2),
                ..disp(1.0, 2.0, 2)
            })
            .contains("no frequency bin")
        );
        assert!(
            band(Dispersion {
                fmax: Some(f64::INFINITY),
                ..disp(1.0, 2.0, 2)
            })
            .contains("not finite")
        );
    }
}

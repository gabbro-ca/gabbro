// beamsteer: the plane-wave dip spectrum of a window, semblance over a
// grid of horizontal slowness.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/beamsteer/main.c. Algorithm: Cole (1995),
// PhD thesis, Stanford University (SEP-86); semblance after Neidell and
// Taner (1971), Geophysics 36:482-497.

use std::f64::consts::PI;
use std::num::NonZeroUsize;

use multiversion::multiversion;
use rayon::prelude::*;

use crate::axis::{Axis, snap};
use crate::kernels::fft::{Complex, RealFft, half_len};
use crate::token;
use crate::{Positive, Real, Result, bail};

/// The refusal of a missing --pmax.
pub const PMAX: &str = "--pmax must be given and positive, the slowness half-width in s/m";

/// `beam[k] += band[k] z step^k`, the phasor turned a bin at a time, each
/// product fused into its sum (`mul_add`, rounded once), so the bits are
/// the same on every cpu (a free function, for multiversion, which takes
/// an FMA where the cpu has one: without it `mul_add` is a libm call).
#[multiversion(targets = "simd")]
fn steer(beam: &mut [Complex<f64>], band: &[Complex<f64>], z: Complex<f64>, step: Complex<f64>) {
    steer_plain(beam, band, z, step)
}

/// The body of [`steer`]: called outside it, as its test does, it is
/// compiled for the baseline target, with no FMA on x86-64.
#[inline(always)]
fn steer_plain(
    beam: &mut [Complex<f64>],
    band: &[Complex<f64>],
    mut z: Complex<f64>,
    step: Complex<f64>,
) {
    for (b, &s) in beam.iter_mut().zip(band) {
        b.re = (-s.im).mul_add(z.im, s.re.mul_add(z.re, b.re));
        b.im = s.im.mul_add(z.re, s.re.mul_add(z.im, b.im));
        z = Complex::new(
            z.re.mul_add(step.re, -(z.im * step.im)),
            z.re.mul_add(step.im, z.im * step.re),
        );
    }
}

/// A beam steer as asked for: the grid's half-width `pmax` in s/m and its
/// `np` points per slowness axis (odd, so zero is on it), the band from
/// `fmin` to `fmax` in Hz (Nyquist when `fmax` is None), and the receiver
/// the delays are measured from (the centroid when `reference` is None).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Beamsteer {
    pub pmax: Positive,
    pub np: NonZeroUsize,
    pub fmin: f64,
    pub fmax: Option<f64>,
    pub reference: Option<usize>,
}

impl Beamsteer {
    /// The checks before any input, in the C tool's order: a finite
    /// --fmin, an odd --np of at least 3 and a --fmin at or above zero
    /// (--pmax is positive by its type).
    pub fn check(&self) -> Result<()> {
        if !self.fmin.is_finite() {
            bail!("--fmin={} is not finite", token::double(self.fmin));
        }
        let np = self.np.get();
        if np < 3 || np.is_multiple_of(2) {
            bail!("--np={np} must be odd and at least 3, so the grid has a center");
        }
        if np
            .checked_mul(np)
            .and_then(|n| n.checked_mul(size_of::<f64>()))
            .is_none()
        {
            bail!("--np={np} makes a grid of more points than memory can address");
        }
        if self.fmin < 0.0 {
            bail!("--fmin={} must not be negative", token::double(self.fmin));
        }
        Ok(())
    }

    /// The grid's spacing.
    fn dp(&self) -> f64 {
        2.0 * self.pmax.get() / (self.np.get() - 1) as f64
    }

    /// Axes 1 and 2 of a panel: the slowness grid, px or py.
    pub fn axis(&self) -> Axis {
        Axis {
            n: self.np.get(),
            d: snap(self.dp()),
            o: -self.pmax.get(),
            label: Some("Slowness".into()),
            unit: Some("s/m".into()),
        }
    }

    /// The beam steer fitted to windows of `n1` samples `d1` apart and to
    /// the receivers at `xy` (x and y of each, `n2` of them). Refuses a
    /// --ref past the receivers, a non-finite --fmax, a band that holds
    /// no bin of the window's transform and a coordinate that is not
    /// finite. Wants `n1 >= 2` and `n2 >= 2`.
    pub fn plan(&self, n1: usize, d1: Positive, xy: &[[f64; 2]]) -> Result<Steer> {
        let d1 = d1.get();
        let n2 = xy.len();
        if let Some(r) = self.reference
            && r >= n2
        {
            bail!("--ref={r} names a receiver the input lacks ({n2})");
        }
        let df = 1.0 / (n1 as f64 * d1);
        let fmax = self.fmax.unwrap_or(0.5 / d1);
        if !fmax.is_finite() {
            bail!("--fmax={} is not finite", token::double(fmax));
        }
        // the bins from the first at or above fmin to the last at or below
        // fmax, a hair of slack each way for an edge that is a bin's own
        // frequency; both are whole numbers here, kmin at or above zero
        let kmin = (self.fmin / df - 1e-9).ceil().max(0.0);
        let kmax = (fmax / df + 1e-9).floor().min((half_len(n1) - 1) as f64);
        if kmax < kmin {
            bail!("no frequency bin lies between --fmin and --fmax");
        }
        for (j, p) in xy.iter().enumerate() {
            if let Some(&v) = p.iter().find(|v| !v.is_finite()) {
                bail!(
                    "--recs holds {} for receiver {j}, not a coordinate",
                    token::double(v)
                );
            }
        }
        let (kmin, kmax) = (kmin as usize, kmax as usize);
        let (x0, y0) = match self.reference {
            Some(r) => (xy[r][0], xy[r][1]),
            None => {
                let (sx, sy) = xy
                    .iter()
                    .fold((0.0, 0.0), |(sx, sy), &[x, y]| (sx + x, sy + y));
                (sx / n2 as f64, sy / n2 as f64)
            }
        };
        let rel = xy.iter().map(|&[x, y]| (x - x0, y - y0)).collect();
        Ok(Steer {
            fft: RealFft::new(n1),
            kmin,
            nk: kmax - kmin + 1,
            df,
            rel,
            np: self.np.get(),
            pmax: self.pmax.get(),
            dp: self.dp(),
        })
    }
}

/// A beam steer fitted to its windows: the transform of a trace, the
/// band's first bin and its count, the bin spacing in Hz, each receiver
/// relative to the reference point, and the slowness grid.
pub struct Steer {
    fft: RealFft,
    kmin: usize,
    nk: usize,
    df: f64,
    rel: Vec<(f64, f64)>,
    np: usize,
    pmax: f64,
    dp: f64,
}

impl Steer {
    /// Samples in a window (n1 by n2).
    pub fn window(&self) -> usize {
        self.fft.len() * self.rel.len()
    }

    /// Samples in a panel (np by np).
    pub fn panel(&self) -> usize {
        self.np * self.np
    }

    /// Bytes a window's steer holds past the window and its panel: the
    /// band spectra of its receivers, its panel in double, and each of
    /// `threads` threads' beam and transform rows (the plans are not
    /// counted, a few rows of n1 shared by all).
    pub fn bytes(&self, threads: usize) -> usize {
        let c = size_of::<Complex<f64>>();
        let n1 = self.fft.len();
        let rows = self.nk * c + n1 * 8 + 2 * half_len(n1) * c;
        (self.rel.len() * self.nk * c)
            .saturating_add(self.panel() * 8)
            .saturating_add(threads.saturating_mul(rows))
    }

    /// The semblance panel of the window `win` (n1 samples of each
    /// receiver, receiver after receiver) added into `out` (np by np, px
    /// along axis 1). Each receiver's band is phase-shifted by the delay
    /// `p . (x_j - x_0)` of every grid point, exact for a fractional
    /// delay, and summed into the beam; the panel is the beam's energy
    /// over n2 squared times the mean receiver energy, one for a noise-free
    /// plane wave at its own slowness. A window with no energy adds
    /// nothing. Sums are double. `spec` holds the band spectra, n2 by nk.
    fn add_panel<T: Real>(&self, win: &[T], spec: &mut [Complex<f64>], out: &mut [f64]) {
        let (n1, nk, kmin) = (self.fft.len(), self.nk, self.kmin);
        let n2 = self.rel.len() as f64;
        spec.par_chunks_mut(nk)
            .zip(win.par_chunks(n1))
            .for_each_init(
                || self.fft.scratch(),
                |w, (band, trace)| {
                    self.fft.load(w, trace);
                    self.fft.forward(w);
                    band.copy_from_slice(&w.spec[kmin..kmin + nk]);
                },
            );
        let energy = spec.iter().map(|z| z.norm_sqr()).sum::<f64>() / n2;
        // a dead window adds nothing, and so does one whose energy is nan
        if energy.is_nan() || energy <= 0.0 {
            return;
        }
        out.par_chunks_mut(self.np).enumerate().for_each_init(
            || vec![Complex::<f64>::new(0.0, 0.0); nk],
            |beam, (iy, row)| {
                let py = -self.pmax + iy as f64 * self.dp;
                for (ix, o) in row.iter_mut().enumerate() {
                    let px = -self.pmax + ix as f64 * self.dp;
                    beam.fill(Complex::new(0.0, 0.0));
                    for (band, &(dx, dy)) in spec.chunks_exact(nk).zip(&self.rel) {
                        // the phasor at the band's first bin and its step
                        // per bin, so no sine runs inside the bin loop
                        let tau = px * dx + py * dy;
                        let z = Complex::from_polar(1.0, 2.0 * PI * kmin as f64 * self.df * tau);
                        let step = Complex::from_polar(1.0, 2.0 * PI * self.df * tau);
                        steer(beam, band, z, step);
                    }
                    *o += beam.iter().map(|b| b.norm_sqr()).sum::<f64>() / (n2 * n2) / energy;
                }
            },
        );
    }

    /// The panel of each window of `data` (windows one after another),
    /// each rounded once to the data's type.
    pub fn panels<T: Real>(&self, data: &[T]) -> Vec<T> {
        assert!(data.len().is_multiple_of(self.window()), "a partial window");
        let mut out = Vec::with_capacity(data.len() / self.window() * self.panel());
        let mut p = vec![0.0; self.panel()];
        let mut spec = vec![Complex::new(0.0, 0.0); self.rel.len() * self.nk];
        for win in data.chunks_exact(self.window()) {
            p.fill(0.0);
            self.add_panel(win, &mut spec, &mut p);
            out.extend(p.iter().map(|&v| T::of_f64(v)));
        }
        out
    }

    /// The panels of every window of `data` summed into one, in double,
    /// and rounded once to the data's type.
    pub fn stacked<T: Real>(&self, data: &[T]) -> Vec<T> {
        assert!(data.len().is_multiple_of(self.window()), "a partial window");
        let mut p = vec![0.0; self.panel()];
        let mut spec = vec![Complex::new(0.0, 0.0); self.rel.len() * self.nk];
        for win in data.chunks_exact(self.window()) {
            self.add_panel(win, &mut spec, &mut p);
        }
        p.into_iter().map(T::of_f64).collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::positive::pos;

    fn steer(pmax: f64, np: usize) -> Beamsteer {
        Beamsteer {
            pmax: pos(pmax),
            np: NonZeroUsize::new(np).unwrap(),
            fmin: 0.0,
            fmax: None,
            reference: None,
        }
    }

    /// A Ricker wavelet of peak frequency `f` centered at `t0`, `n` samples
    /// `dt` apart, delayed by `tau`.
    fn ricker(n: usize, dt: f64, f: f64, t0: f64, tau: f64) -> Vec<f64> {
        (0..n)
            .map(|i| {
                let a = (PI * f * (i as f64 * dt - t0 - tau)).powi(2);
                (1.0 - 2.0 * a) * (-a).exp()
            })
            .collect()
    }

    #[test]
    fn two_receivers_firing_together_score_one_along_px_zero() {
        // the tool.toml example: receivers at x = 0 and 100, a spike at the
        // first sample of both
        let b = steer(0.01, 3);
        let s = b.plan(2, pos(1.0), &[[0.0, 0.0], [100.0, 0.0]]).unwrap();
        let p = s.panels(&[1.0f32, 0.0, 1.0, 0.0]);
        assert_eq!(p, vec![0.5, 1.0, 0.5, 0.5, 1.0, 0.5, 0.5, 1.0, 0.5]);
    }

    #[test]
    fn a_plane_wave_peaks_at_its_own_slowness() {
        // five receivers in a cross, a Ricker reaching each at p . x with p
        // on the grid: the panel is one there and less everywhere else
        let (n1, dt) = (256, 0.004);
        let xy = [
            [0.0, 0.0],
            [200.0, 0.0],
            [-200.0, 0.0],
            [0.0, 200.0],
            [0.0, -200.0],
        ];
        let (px, py) = (4e-4, -2e-4);
        let win: Vec<f64> = xy
            .iter()
            .flat_map(|&[x, y]| ricker(n1, dt, 20.0, 0.4, px * x + py * y))
            .collect();
        let b = steer(1e-3, 11);
        let s = b.plan(n1, pos(dt), &xy).unwrap();
        let p = s.panels(&win);
        let at = |p_: f64| ((p_ + 1e-3) / 2e-4).round() as usize;
        let peak = at(py) * 11 + at(px);
        assert!((p[peak] - 1.0).abs() < 1e-3, "{}", p[peak]);
        let (best, _) = p
            .iter()
            .enumerate()
            .fold((0, 0.0), |m, (i, &v)| if v > m.1 { (i, v) } else { m });
        assert_eq!(best, peak);
    }

    #[test]
    fn the_reference_drops_out_of_the_semblance() {
        let (n1, dt) = (64, 0.004);
        let xy = [[0.0, 0.0], [150.0, 20.0], [-40.0, 90.0]];
        let win: Vec<f64> = xy
            .iter()
            .flat_map(|&[x, _]| ricker(n1, dt, 25.0, 0.1, 3e-4 * x))
            .collect();
        let a = steer(1e-3, 5).plan(n1, pos(dt), &xy).unwrap().panels(&win);
        let b = Beamsteer {
            reference: Some(2),
            ..steer(1e-3, 5)
        }
        .plan(n1, pos(dt), &xy)
        .unwrap()
        .panels(&win);
        for (x, y) in a.iter().zip(&b) {
            assert!((x - y).abs() < 1e-12, "{x} {y}");
        }
    }

    #[test]
    fn stacking_sums_the_panels_and_a_dead_window_adds_nothing() {
        let (n1, dt) = (32, 0.01);
        let xy = [[0.0, 0.0], [50.0, 0.0]];
        let mut data: Vec<f32> = xy
            .iter()
            .flat_map(|_| ricker(n1, dt, 10.0, 0.1, 0.0))
            .map(|v| v as f32)
            .collect();
        data.extend(vec![0.0f32; 2 * n1]);
        let s = steer(1e-3, 3).plan(n1, pos(dt), &xy).unwrap();
        let each = s.panels(&data);
        assert!(each[9..].iter().all(|&v| v == 0.0));
        assert_eq!(s.stacked(&data), each[..9].to_vec());
    }

    #[test]
    fn the_beam_sum_fuses_each_product_into_its_sum() {
        // receivers off both axes and a band of many bins
        let (n1, dt) = (64, 0.004);
        let xy = [[0.0, 0.0], [150.0, 20.0], [-40.0, 90.0], [70.0, -110.0]];
        let win: Vec<f64> = xy
            .iter()
            .flat_map(|&[x, y]| ricker(n1, dt, 25.0, 0.1, 3e-4 * x - 1e-4 * y))
            .collect();
        let s = steer(1e-3, 5).plan(n1, pos(dt), &xy).unwrap();
        let got = s.panels(&win);
        // the same sum written out, each product fused into its sum
        let mut spec = vec![Complex::new(0.0, 0.0); s.rel.len() * s.nk];
        let mut w = s.fft.scratch();
        for (band, trace) in spec.chunks_mut(s.nk).zip(win.chunks(n1)) {
            s.fft.load(&mut w, trace);
            s.fft.forward(&mut w);
            band.copy_from_slice(&w.spec[s.kmin..s.kmin + s.nk]);
        }
        let n2 = xy.len() as f64;
        let energy = spec.iter().map(|z| z.norm_sqr()).sum::<f64>() / n2;
        let mut want = Vec::with_capacity(s.panel());
        for iy in 0..s.np {
            let py = -s.pmax + iy as f64 * s.dp;
            for ix in 0..s.np {
                let px = -s.pmax + ix as f64 * s.dp;
                let mut beam = vec![Complex::new(0.0, 0.0); s.nk];
                for (band, &(dx, dy)) in spec.chunks_exact(s.nk).zip(&s.rel) {
                    let tau = px * dx + py * dy;
                    let mut z = Complex::from_polar(1.0, 2.0 * PI * s.kmin as f64 * s.df * tau);
                    let step = Complex::from_polar(1.0, 2.0 * PI * s.df * tau);
                    for (b, &v) in beam.iter_mut().zip(band) {
                        b.re = (-v.im).mul_add(z.im, v.re.mul_add(z.re, b.re));
                        b.im = v.im.mul_add(z.re, v.re.mul_add(z.im, b.im));
                        z = Complex::new(
                            z.re.mul_add(step.re, -(z.im * step.im)),
                            z.re.mul_add(step.im, z.im * step.re),
                        );
                    }
                }
                want.push(beam.iter().map(|b| b.norm_sqr()).sum::<f64>() / (n2 * n2) / energy);
            }
        }
        assert_eq!(got, want);
    }

    #[test]
    fn refusals() {
        let msg = |b: Beamsteer| b.check().unwrap_err().to_string();
        assert!(msg(steer(1.0, 4)).contains("--np=4 must be odd"));
        assert!(msg(steer(1.0, 1)).contains("--np=1 must be odd"));
        assert!(msg(steer(1.0, (1 << 33) + 1)).contains("more points than memory"));
        assert!(
            msg(Beamsteer {
                fmin: -1.0,
                ..steer(1.0, 3)
            })
            .contains("--fmin=-1 must not be negative")
        );
        let plan = |b: Beamsteer, xy: &[[f64; 2]]| {
            b.plan(8, pos(0.5), xy)
                .err()
                .map(|e| e.to_string())
                .unwrap_or_default()
        };
        let two = [[0.0, 0.0], [1.0, 0.0]];
        assert!(
            plan(
                Beamsteer {
                    reference: Some(2),
                    ..steer(1.0, 3)
                },
                &two
            )
            .contains("--ref=2 names a receiver")
        );
        // bins are 0.25 Hz apart up to 1 Hz
        assert!(
            plan(
                Beamsteer {
                    fmin: 1.1,
                    ..steer(1.0, 3)
                },
                &two
            )
            .contains("no frequency bin")
        );
        assert!(
            plan(
                Beamsteer {
                    fmin: 0.3,
                    fmax: Some(0.4),
                    ..steer(1.0, 3)
                },
                &two
            )
            .contains("no frequency bin")
        );
        assert!(
            plan(
                Beamsteer {
                    fmax: Some(-1.0),
                    ..steer(1.0, 3)
                },
                &two
            )
            .contains("no frequency bin")
        );
        assert!(
            plan(
                Beamsteer {
                    fmax: Some(f64::NAN),
                    ..steer(1.0, 3)
                },
                &two
            )
            .contains("--fmax=nan is not finite")
        );
        assert!(
            plan(steer(1.0, 3), &[[0.0, 0.0], [f64::NAN, 0.0]])
                .contains("--recs holds nan for receiver 1")
        );
        // an edge on a bin's own frequency keeps the bin
        assert!(
            Beamsteer {
                fmin: 0.25,
                fmax: Some(0.25),
                ..steer(1.0, 3)
            }
            .plan(8, pos(0.5), &two)
            .is_ok()
        );
    }

    /// The clone the cpu picks gives the bits of the same code built for
    /// the baseline (with the libm's fma on x86-64), on awkward lengths.
    #[test]
    fn the_dispatched_kernel_is_the_plain_ones_bits() {
        use crate::lanes::testing::{assert_same, awkward, lengths};
        let flat = |v: &[Complex<f64>]| v.iter().flat_map(|c| [c.re, c.im]).collect::<Vec<_>>();
        for n in lengths() {
            for nonfinite in [false, true] {
                let what = format!("n {n} nonfinite {nonfinite}");
                let (re, im) = (awkward(n, 41, nonfinite), awkward(n, 42, false));
                let band: Vec<Complex<f64>> = re
                    .iter()
                    .zip(&im)
                    .map(|(&r, &i)| Complex::new(r, i))
                    .collect();
                let start: Vec<Complex<f64>> = awkward(n, 43, false)
                    .iter()
                    .map(|&r| Complex::new(r, -r))
                    .collect();
                let z = Complex::cis(0.3);
                let step = Complex::cis(0.01).conj();
                let (mut a, mut b) = (start.clone(), start);
                super::steer(&mut a, &band, z, step);
                steer_plain(&mut b, &band, z, step);
                assert_same(&flat(&b), &flat(&a), &what);
            }
        }
    }
}

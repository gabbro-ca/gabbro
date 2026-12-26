// psd: the one-sided power spectral density of every trace.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/psd/main.c, with realfft in place of the
// vendored pocketfft.

//! Each trace of n samples at interval d is tapered, transformed, and its
//! bins squared under Welch's scale, 2 d / (n U) with U the taper's mean
//! square, so the density integrates over frequency to the tapered
//! trace's mean square (Parseval). The zero bin, and for an even n the
//! Nyquist bin, are their own mirror and carry no factor 2. The trace of
//! n samples gives n/2 + 1 densities, from 0 at the interval 1/(n d).
//!
//! The arithmetic is the C tool's, in f64 whatever the samples, and the
//! densities are rounded back to the sample type once. Only the transform
//! differs (realfft for pocketfft), so results agree with the C tool to
//! rounding, not bit for bit.

use std::f64::consts::PI;

use rayon::prelude::*;

use crate::kernels::fft::{RealFft, RealScratch, half_len};
use crate::{Real, Result, bail};

/// The taper each trace is multiplied by before its transform.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Taper {
    /// sin^2(pi (i + 1) / (n + 1)), zero just past both ends
    #[default]
    Hann,
    /// every sample weighed 1, the periodogram
    None,
}

impl Taper {
    /// The names, as `--taper` takes them.
    pub const NAMES: [&str; 2] = ["hann", "none"];
}

impl std::str::FromStr for Taper {
    type Err = crate::Error;

    fn from_str(s: &str) -> Result<Taper> {
        Ok(match s {
            "hann" => Taper::Hann,
            "none" => Taper::None,
            _ => bail!("--taper={s} is not hann or none"),
        })
    }
}

/// The density settled for one trace length and interval: the taper, the
/// scale, and the transform, built once and applied to any number of
/// traces.
pub struct PsdPlan {
    n1: usize,
    w: Vec<f64>,
    scale: f64,
    fft: RealFft,
}

impl PsdPlan {
    /// Settle the density of traces of `n1` samples at interval `d1`
    /// under `taper`. Refuses an empty axis and an interval that is not
    /// finite and positive. A one-sample trace is taken: its one bin is
    /// the zero frequency, and its density d1 x^2.
    pub fn new(n1: usize, d1: f64, taper: Taper) -> Result<PsdPlan> {
        if n1 == 0 {
            bail!("axis 1 is empty, so there is no trace to transform");
        }
        if !(d1.is_finite() && d1 > 0.0) {
            bail!(
                "d1={} must be finite and positive to give a frequency axis",
                crate::token::double(d1)
            );
        }
        let w: Vec<f64> = match taper {
            Taper::Hann => (0..n1)
                .map(|i| (PI * (i + 1) as f64 / (n1 + 1) as f64).sin().powi(2))
                .collect(),
            Taper::None => vec![1.0; n1],
        };
        // Welch's normalisation, by the taper's mean square
        let u = w.iter().map(|x| x * x).sum::<f64>() / n1 as f64;
        let scale = 2.0 * d1 / (n1 as f64 * u);
        Ok(PsdPlan {
            n1,
            w,
            scale,
            fft: RealFft::new(n1),
        })
    }

    /// The samples a trace has.
    pub fn n1(&self) -> usize {
        self.n1
    }

    /// The densities a trace gives, n1/2 + 1.
    pub fn bins(&self) -> usize {
        half_len(self.n1)
    }

    fn trace<T: Real>(&self, t: &[T], out: &mut [T], s: &mut RealScratch) {
        for ((h, &x), &w) in s.real.iter_mut().zip(t).zip(&self.w) {
            *h = w * x.as_();
        }
        self.fft.forward(s);
        let nyquist = self.n1.is_multiple_of(2).then_some(self.n1 / 2);
        for (k, (o, c)) in out.iter_mut().zip(&s.spec).enumerate() {
            // the zero and Nyquist bins are their own mirror
            let half = if k == 0 || Some(k) == nyquist {
                0.5
            } else {
                1.0
            };
            *o = T::of_f64(half * self.scale * c.norm_sqr());
        }
    }

    /// The densities of every trace of `data` (a whole number of
    /// n1-sample traces, axis 1 fastest) into `out`, [`bins`](Self::bins)
    /// a trace, traces in parallel. Each trace is computed alone, so the
    /// result does not depend on the threads.
    pub fn apply<T: Real>(&self, data: &[T], out: &mut [T]) -> Result<()> {
        let nf = self.bins();
        if !data.len().is_multiple_of(self.n1) || out.len() != data.len() / self.n1 * nf {
            bail!(
                "{} samples into {} densities are not whole traces of {} and {nf}",
                data.len(),
                out.len(),
                self.n1
            );
        }
        data.par_chunks(self.n1)
            .zip(out.par_chunks_mut(nf))
            .for_each_init(|| self.fft.scratch(), |s, (t, o)| self.trace(t, o, s));
        Ok(())
    }
}

/// The densities of `data`, traces of `n1` samples at interval `d1` laid
/// end to end (axis 1 fastest): see [`PsdPlan`].
pub fn psd<T: Real>(data: &[T], n1: usize, d1: f64, taper: Taper) -> Result<Vec<T>> {
    let plan = PsdPlan::new(n1, d1, taper)?;
    let mut out = vec![T::of_f64(0.0); data.len() / n1 * plan.bins()];
    plan.apply(data, &mut out)?;
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_bin_tone_puts_its_power_over_df_at_its_bin_and_nothing_else() {
        let (n, d) = (64usize, 0.01);
        let x: Vec<f64> = (0..n)
            .map(|i| 3.0 * (2.0 * PI * 5.0 * i as f64 / n as f64).cos())
            .collect();
        let p = psd(&x, n, d, Taper::None).unwrap();
        let df = 1.0 / (n as f64 * d);
        assert!((p[5] * df - 4.5).abs() < 1e-12, "{}", p[5] * df);
        assert!(p.iter().enumerate().all(|(k, &v)| k == 5 || v < 1e-20));
        assert_eq!(p.len(), n / 2 + 1);
    }

    #[test]
    fn parseval_holds_for_even_and_odd_lengths_and_either_taper() {
        for n in [64usize, 63] {
            for taper in [Taper::None, Taper::Hann] {
                let d = 0.004;
                let x: Vec<f32> = (0..n).map(|i| ((i * 7919) % 23) as f32 - 11.0).collect();
                let plan = PsdPlan::new(n, d, taper).unwrap();
                let mut p = vec![0f32; plan.bins()];
                plan.apply(&x, &mut p).unwrap();
                let total: f64 = p.iter().map(|&v| v as f64).sum::<f64>() / (n as f64 * d);
                let u = plan.w.iter().map(|w| w * w).sum::<f64>() / n as f64;
                let msq = x
                    .iter()
                    .zip(&plan.w)
                    .map(|(&v, w)| (w * v as f64).powi(2))
                    .sum::<f64>()
                    / n as f64
                    / u;
                assert!(
                    (total - msq).abs() < 1e-5 * msq,
                    "n={n} {taper:?}: {total} vs {msq}"
                );
            }
        }
    }

    #[test]
    fn traces_are_computed_alone() {
        let n = 33;
        let x: Vec<f64> = (0..4 * n).map(|i| ((i * 31) % 17) as f64).collect();
        let all = psd(&x, n, 0.002, Taper::Hann).unwrap();
        let one = psd(&x[2 * n..3 * n], n, 0.002, Taper::Hann).unwrap();
        assert_eq!(&all[2 * one.len()..3 * one.len()], &one[..]);
    }

    #[test]
    fn a_one_sample_trace_is_its_zero_bin() {
        assert_eq!(
            psd(&[3.0f64, -2.0], 1, 0.5, Taper::Hann).unwrap(),
            [4.5, 2.0]
        );
    }

    #[test]
    fn refusals() {
        assert!(PsdPlan::new(0, 0.01, Taper::Hann).is_err());
        let e = PsdPlan::new(8, f64::INFINITY, Taper::Hann)
            .err()
            .unwrap()
            .to_string();
        assert!(e.contains("d1=inf must be finite and positive"), "{e}");
        assert!(
            "tukey"
                .parse::<Taper>()
                .unwrap_err()
                .to_string()
                .contains("--taper=tukey is not hann or none")
        );
    }
}

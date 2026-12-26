// bandpass: zero-phase Butterworth bandpass along axis 1.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/bandpass/main.c, with realfft in place of
// the vendored pocketfft.

//! Each trace's discrete spectrum is scaled by a Butterworth amplitude
//! response and transformed back, so the filter is zero phase. A low
//! corner `flo` cuts below itself, |H| = 1/sqrt(1 + (flo/f)^(2 nlo)),
//! taking f=0 to zero; a high corner `fhi` cuts above itself, |H| =
//! 1/sqrt(1 + (f/fhi)^(2 nhi)). Either alone is a high- or low-pass, both
//! a bandpass. `Design::Band` is instead the analog Butterworth band-pass
//! of one order n (`nlo`), the order-n low-pass carried to the band by
//! s -> (s^2 + w0^2)/(s B): |H| = 1/sqrt(1 + x^(2 n)), x = (f^2 - flo
//! fhi)/(f (fhi - flo)), zero at f=0, which needs both corners. `passes`
//! raises the response to that power. Without `pad` the product is a
//! circular convolution (the
//! trace's end wraps onto its start); with `pad` each trace is zero-padded
//! to a fast length at least n1 plus the filter's effective length and
//! trimmed back, which makes it the linear convolution.
//!
//! A one-sample trace is filtered too, where the C tool refused anything
//! under two samples: its spectrum is the one bin at f=0, so without
//! `pad` it comes out scaled by the response there, |H(0)|^passes (zero
//! under a low cut or the band design, unchanged under a high cut alone),
//! and with `pad` by the zero lag of the filter's impulse response, the
//! linear convolution at its one sample.
//!
//! The kernel is generic over the sample type (`f32` or `f64`); the
//! arithmetic is the C tool's, in f64 whatever the samples: the response,
//! the padded length, the 1/nfft scale after the inverse transform, then
//! the rounding back to the sample type. Only the FFT differs (realfft for
//! pocketfft), so f32 results agree with the C tool to rounding, not bit
//! for bit.

use std::num::NonZeroUsize;

use std::f64::consts::PI;

use crate::kernels::fft::{SCRATCH_ROWS, ZeroPhase, padded_len};
use crate::{Real, Result, bail, mem};

/// How the two corners make one response.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Design {
    /// the low cut and the high cut in series, each of its own order
    #[default]
    Cascade,
    /// the analog Butterworth band-pass of one order, `nlo`, carried from
    /// the low-pass by s -> (s^2 + w0^2)/(s B); both corners given
    Band,
}

impl Design {
    /// The names, as `--design` takes them.
    pub const NAMES: [&str; 2] = ["cascade", "band"];
}

impl std::str::FromStr for Design {
    type Err = crate::Error;

    fn from_str(s: &str) -> Result<Design> {
        Ok(match s {
            "cascade" => Design::Cascade,
            "band" => Design::Band,
            _ => bail!("design={s} is not cascade or band"),
        })
    }
}

/// The filter asked for. A corner that is None passes everything on its
/// side; at least one must be given.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Bandpass {
    /// Low corner, in cycles per axis-1 unit: cut below it.
    pub flo: Option<f64>,
    /// High corner, in cycles per axis-1 unit: cut above it.
    pub fhi: Option<f64>,
    /// Order of the low cut (the C default is 4).
    pub nlo: NonZeroUsize,
    /// Order of the high cut (the C default is 4).
    pub nhi: NonZeroUsize,
    /// Zero-pad for the linear convolution instead of the circular one.
    pub pad: bool,
    /// The cascade of two cuts, or the band of one order (`nlo`; the
    /// caller settles it from what was given, `nhi` is not read).
    pub design: Design,
    /// How many times the response is applied, |H|^passes.
    pub passes: NonZeroUsize,
}

impl Default for Bandpass {
    fn default() -> Self {
        Bandpass {
            flo: None,
            fhi: None,
            nlo: Self::ORDER,
            nhi: Self::ORDER,
            pad: false,
            design: Design::Cascade,
            passes: NonZeroUsize::MIN,
        }
    }
}

impl Bandpass {
    /// The order of either cut when none is given.
    pub const ORDER: NonZeroUsize = NonZeroUsize::new(4).unwrap();

    /// The checks that need no data: a corner given, corners positive,
    /// and a band that is not empty (an order is at least 1 by its type).
    pub fn validate(&self) -> Result<()> {
        if self.flo.is_none() && self.fhi.is_none() {
            bail!("no flo or fhi names a corner");
        }
        if let Some(f) = self.flo
            && (f.is_nan() || f <= 0.0)
        {
            bail!("flo must be a positive frequency");
        }
        if let Some(f) = self.fhi
            && (f.is_nan() || f <= 0.0)
        {
            bail!("fhi must be a positive frequency");
        }
        if let (Some(lo), Some(hi)) = (self.flo, self.fhi)
            && lo >= hi
        {
            bail!("flo={lo} is at or above fhi={hi}, an empty band");
        }
        if self.design == Design::Band && (self.flo.is_none() || self.fhi.is_none()) {
            bail!("--design=band needs both corners, --flo and --fhi");
        }
        Ok(())
    }
}

/// The amplitude response at frequency f raised to `passes`: the cuts
/// given multiplied (validate makes a given corner positive), or the
/// band of order `nlo`, zero at f=0.
fn response(f: f64, p: &Bandpass) -> f64 {
    let mut h = 1.0;
    match (p.design, p.flo, p.fhi) {
        (Design::Band, Some(flo), Some(fhi)) => {
            if f.is_nan() || f <= 0.0 {
                return 0.0;
            }
            let x = (f * f - flo * fhi) / (f * (fhi - flo));
            h = 1.0 / (1.0 + x.powf(2.0 * p.nlo.get() as f64)).sqrt();
        }
        _ => {
            if let Some(flo) = p.flo {
                h *= if f > 0.0 {
                    1.0 / (1.0 + (flo / f).powf(2.0 * p.nlo.get() as f64)).sqrt()
                } else {
                    0.0
                };
            }
            if let Some(fhi) = p.fhi {
                h *= 1.0 / (1.0 + (f / fhi).powf(2.0 * p.nhi.get() as f64)).sqrt();
            }
        }
    }
    if p.passes.get() == 1 {
        h
    } else {
        h.powf(p.passes.get() as f64)
    }
}

/// The band design's slowest decay, in cycles per unit: the smallest
/// |real part| of its poles. The order-n low-pass poles q = exp(i th),
/// th = pi/2 + pi (2k+1)/(2n), go to s = (q b +- sqrt(q^2 b^2 - 4
/// f0^2))/2, with b = fhi - flo and f0^2 = flo fhi.
fn band_rate(flo: f64, fhi: f64, n: usize) -> f64 {
    let (b, f02) = (fhi - flo, flo * fhi);
    let mut rate = f64::INFINITY;
    for k in 0..n {
        let th = PI / 2.0 + PI * (2 * k + 1) as f64 / (2.0 * n as f64);
        let wr = b * b * (2.0 * th).cos() - 4.0 * f02;
        let wi = b * b * (2.0 * th).sin();
        let sr = ((wr.hypot(wi) + wr) / 2.0).sqrt();
        for sg in [-1.0, 1.0] {
            let re = ((b * th.cos() + sg * sr) / 2.0).abs();
            if re < rate {
                rate = re;
            }
        }
    }
    rate
}

/// The samples past which the impulse response falls below a millionth:
/// the slowest corner's envelope exp(-2 pi fc sin(pi/(2 n)) t) (the band
/// design: its slowest pole, [`band_rate`]; `passes` changes the power,
/// not the poles), and at least the trace when the response goes as
/// |f|^m at zero with m = nlo passes odd, a kink whose tail is a power of
/// t.
fn effective_len(p: &Bandpass, d: f64, n: usize) -> f64 {
    let mut rate = f64::INFINITY;
    let band = p.design == Design::Band;
    match (band, p.flo, p.fhi) {
        (true, Some(flo), Some(fhi)) => rate = band_rate(flo, fhi, p.nlo.get()),
        _ => {
            if let Some(flo) = p.flo {
                rate = flo * (PI / (2.0 * p.nlo.get() as f64)).sin();
            }
            if let Some(fhi) = p.fhi
                && fhi * (PI / (2.0 * p.nhi.get() as f64)).sin() < rate
            {
                rate = fhi * (PI / (2.0 * p.nhi.get() as f64)).sin();
            }
        }
    }
    let mut len = ((1e6f64).ln() / (2.0 * PI * rate * d)).ceil();
    let odd = !(p.nlo.get() as u128 * p.passes.get() as u128).is_multiple_of(2);
    if (band || p.flo.is_some()) && odd && len < n as f64 {
        len = n as f64;
    }
    len
}

/// What shortens the padded transform among the options: the corner whose
/// envelope decays slowest sets its length ([`effective_len`], a tie
/// going to the low one), so that corner farther from zero or its order
/// lower; under the band design, its poles, so a wider band or a lower
/// order.
fn shorter(p: &Bandpass) -> &'static str {
    let rate = |f: f64, n: NonZeroUsize| f * (PI / (2.0 * n.get() as f64)).sin();
    match (p.design, p.flo, p.fhi) {
        (Design::Band, ..) => "widen the band or lower its order",
        (_, Some(lo), Some(hi)) if rate(hi, p.nhi) < rate(lo, p.nlo) => {
            "raise --fhi or lower --nhi"
        }
        (_, Some(_), _) => "raise --flo or lower --nlo",
        _ => "raise --fhi or lower --nhi",
    }
}

/// A filter settled for one trace length and interval: the response on
/// the transform's bins and the transforms, built once and applied to
/// any number of traces.
pub struct BandpassPlan(ZeroPhase);

impl BandpassPlan {
    /// Settle `params` for traces of `n1` samples at interval `d1`.
    /// Refuses an empty axis 1 (one sample is a trace, see the module
    /// docs), a non-positive d1, a corner at or past the Nyquist 1/(2
    /// d1), and a padded transform whose buffers, every worker's scratch
    /// and the plans, do not fit `budget` bytes ([`padded_len`]), before
    /// any of them is allocated.
    pub fn new(n1: usize, d1: f64, params: &Bandpass, budget: u64) -> Result<BandpassPlan> {
        params.validate()?;
        if n1 == 0 {
            bail!("axis 1 is empty, so there is no trace to filter");
        }
        if !(d1.is_finite() && d1 > 0.0) {
            bail!("axis 1 has no finite, positive sampling interval (d1); put d1= first");
        }
        let nyq = 1.0 / (2.0 * d1);
        if [params.flo, params.fhi]
            .into_iter()
            .flatten()
            .any(|f| f >= nyq)
        {
            bail!("a corner at or past the Nyquist 1/(2 d1) = {nyq} cuts nothing");
        }
        let mut nfft = n1;
        if params.pad {
            // a transform past the budget is refused here, not by a failed
            // allocation later
            let len = effective_len(params, d1, n1);
            nfft = padded_len(n1 as f64 + len, SCRATCH_ROWS, budget, shorter(params))?;
        }
        Ok(BandpassPlan(ZeroPhase::new(n1, nfft, d1, |f| {
            response(f, params)
        })))
    }

    /// The transform length: n1, or the padded length.
    pub fn nfft(&self) -> usize {
        self.0.nfft()
    }

    /// Filter every trace of `data` (a whole number of n1-sample traces,
    /// axis 1 fastest) in place, traces in parallel.
    pub fn apply<T: Real>(&self, data: &mut [T]) -> Result<()> {
        self.0.apply(data)
    }
}

/// Filter `data`, traces of `n1` samples at interval `d1` laid end to end
/// (axis 1 fastest), along axis 1 in place. See the module
/// docs for the filter; the refusals are [`Bandpass::validate`]'s and
/// [`BandpassPlan::new`]'s, a padded transform held to the node's
/// default budget.
pub fn bandpass<T: Real>(data: &mut [T], n1: usize, d1: f64, params: &Bandpass) -> Result<()> {
    BandpassPlan::new(n1, d1, params, mem::default_budget())?.apply(data)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::kernels::fft::good_size;

    const GIB: u64 = 1 << 30;

    #[test]
    fn cosine_at_the_high_corner() {
        // the tool's own example: cos(2 pi x/4), n1=8, fhi=0.25 halves its power
        let mut x: Vec<f32> = (0..8)
            .map(|i| (2.0 * PI * i as f64 / 4.0).cos() as f32)
            .collect();
        bandpass(
            &mut x,
            8,
            1.0,
            &Bandpass {
                fhi: Some(0.25),
                ..Default::default()
            },
        )
        .unwrap();
        let r = std::f32::consts::FRAC_1_SQRT_2;
        for (i, want) in [r, 0.0, -r, 0.0, r, 0.0, -r, 0.0].iter().enumerate() {
            assert!((x[i] - want).abs() < 1e-6, "sample {i}: {} vs {want}", x[i]);
        }
    }

    #[test]
    fn highpass_removes_the_mean_and_pad_trims() {
        let n1 = 37;
        let mut x = vec![3.0f32; 2 * n1];
        let p = Bandpass {
            flo: Some(0.05),
            pad: true,
            ..Default::default()
        };
        let plan = BandpassPlan::new(n1, 1.0, &p, GIB).unwrap();
        assert!(plan.nfft() >= n1 && good_size(plan.nfft()) == plan.nfft());
        plan.apply(&mut x).unwrap();
        assert_eq!(x.len(), 2 * n1);
        // circular: a constant has nothing but f=0, which flo removes
        let mut y = vec![3.0f32; n1];
        bandpass(
            &mut y,
            n1,
            1.0,
            &Bandpass {
                flo: Some(0.05),
                ..Default::default()
            },
        )
        .unwrap();
        assert!(y.iter().all(|v| v.abs() < 1e-5));
    }

    #[test]
    fn f64_agrees_with_f32() {
        let n1 = 101;
        let x: Vec<f64> = (0..3 * n1)
            .map(|i| ((i * 7919) % 97) as f64 / 97.0 - 0.5)
            .collect();
        let p = Bandpass {
            flo: Some(0.05),
            fhi: Some(0.3),
            pad: true,
            ..Default::default()
        };
        let mut d = x.clone();
        bandpass(&mut d, n1, 1.0, &p).unwrap();
        let mut s: Vec<f32> = x.iter().map(|&v| v as f32).collect();
        bandpass(&mut s, n1, 1.0, &p).unwrap();
        for (a, b) in d.iter().zip(&s) {
            assert!((a - *b as f64).abs() < 1e-6);
        }
    }

    #[test]
    fn a_one_sample_trace_is_scaled_by_the_response_at_zero() {
        // its spectrum is the bin at f=0: a high cut alone passes it, a low
        // cut and the band design take it to zero, passes raise |H(0)|
        let one = |p: Bandpass| {
            let mut x = vec![2.5f32, -4.0, 0.75];
            bandpass(&mut x, 1, 0.004, &p).unwrap();
            x
        };
        assert_eq!(
            one(Bandpass {
                fhi: Some(40.0),
                ..Default::default()
            }),
            [2.5, -4.0, 0.75]
        );
        assert_eq!(
            one(Bandpass {
                fhi: Some(40.0),
                passes: NonZeroUsize::new(3).unwrap(),
                ..Default::default()
            }),
            [2.5, -4.0, 0.75]
        );
        assert_eq!(
            one(Bandpass {
                flo: Some(5.0),
                fhi: Some(40.0),
                ..Default::default()
            }),
            [0.0; 3]
        );
        assert_eq!(
            one(Bandpass {
                flo: Some(5.0),
                fhi: Some(40.0),
                design: Design::Band,
                ..Default::default()
            }),
            [0.0; 3]
        );
    }

    #[test]
    fn a_one_sample_trace_padded_takes_the_impulse_response_at_zero_lag() {
        // the linear convolution at the one sample: x times h[0], the mean of
        // the response over every bin of the padded transform, both halves
        let p = Bandpass {
            fhi: Some(40.0),
            pad: true,
            ..Default::default()
        };
        let plan = BandpassPlan::new(1, 0.004, &p, GIB).unwrap();
        let n = plan.nfft();
        assert!(n > 1, "the pad reaches past the one sample");
        let whole: f64 = (0..n).map(|k| plan.0.response()[k.min(n - k)]).sum();
        let h0 = whole / n as f64;
        let mut x = vec![2.0f64, -3.0];
        plan.apply(&mut x).unwrap();
        for (got, want) in x.iter().zip([2.0 * h0, -3.0 * h0]) {
            assert!((got - want).abs() < 1e-12, "{got} vs {want}");
        }
        // which is 2 d1 times the area of |H| from 0 to the Nyquist
        let m = 100_000;
        let df = 125.0 / m as f64;
        let area: f64 = (0..=m)
            .map(|k| {
                let w = if k == 0 || k == m { 0.5 } else { 1.0 };
                w * df / (1.0 + (k as f64 * df / 40.0).powi(8)).sqrt()
            })
            .sum();
        assert!(
            (h0 - 2.0 * 0.004 * area).abs() < 1e-3,
            "h0={h0}, 2 d1 area={}",
            2.0 * 0.004 * area
        );
    }

    #[test]
    fn a_padded_transform_past_the_budget_is_refused_naming_what_shortens_it() {
        let err = |p: Bandpass, budget: u64| {
            BandpassPlan::new(1000, 0.004, &p, budget)
                .err()
                .map(|e| e.to_string())
                .unwrap_or_default()
        };
        // flo=1e-11 at d1=0.004 asks the trace and 1.4e14 samples more
        let e = err(
            Bandpass {
                flo: Some(1e-11),
                pad: true,
                ..Default::default()
            },
            GIB,
        );
        assert!(e.starts_with("--pad needs a transform of 143643976371303 samples (the trace and the filter's effective length), about "), "{e}");
        assert!(e.ends_with(" GB budget; raise --flo or lower --nlo, give a larger --mem (gigabytes), or leave out --pad"), "{e}");
        // the slow corner is the one named, and under the band design its width
        let e = err(
            Bandpass {
                flo: Some(1e-9),
                fhi: Some(1e-8),
                pad: true,
                nhi: NonZeroUsize::new(100).unwrap(),
                ..Default::default()
            },
            GIB,
        );
        assert!(e.contains("; raise --fhi or lower --nhi, "), "{e}");
        let e = err(
            Bandpass {
                flo: Some(10.0),
                fhi: Some(10.0 + 1e-6),
                pad: true,
                design: Design::Band,
                ..Default::default()
            },
            GIB,
        );
        assert!(e.contains("; widen the band or lower its order, "), "{e}");
        // flo=5 pads to a few hundred samples: within a megabyte, not a kilobyte
        let p = Bandpass {
            flo: Some(5.0),
            pad: true,
            ..Default::default()
        };
        assert!(BandpassPlan::new(1000, 0.004, &p, 1 << 20).is_ok());
        assert!(err(p, 1 << 10).contains(" GB budget; raise --flo or lower --nlo, "));
    }

    #[test]
    fn refusals() {
        let p = |flo, fhi| Bandpass {
            flo,
            fhi,
            ..Default::default()
        };
        assert!(p(None, None).validate().is_err());
        assert!(p(Some(-1.0), None).validate().is_err());
        assert!(p(Some(0.3), Some(0.2)).validate().is_err());
        assert!(BandpassPlan::new(8, 1.0, &p(None, Some(0.5)), GIB).is_err()); // Nyquist
        let e = BandpassPlan::new(0, 1.0, &p(None, Some(0.2)), GIB)
            .err()
            .map(|e| e.to_string());
        assert_eq!(
            e.as_deref(),
            Some("axis 1 is empty, so there is no trace to filter")
        );
        assert!(BandpassPlan::new(8, 0.0, &p(None, Some(0.2)), GIB).is_err());
        assert_eq!(good_size(13), 14);
        assert_eq!(good_size(17), 18);
    }
}

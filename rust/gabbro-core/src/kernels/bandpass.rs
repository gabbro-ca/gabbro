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
//! a bandpass. Without `pad` the product is a circular convolution (the
//! trace's end wraps onto its start); with `pad` each trace is zero-padded
//! to a fast length at least n1 plus the filter's effective length and
//! trimmed back, which makes it the linear convolution.
//!
//! The kernel is generic over the sample type (`f32` or `f64`); the
//! arithmetic is the C tool's, in f64 whatever the samples: the response,
//! the padded length, the 1/nfft scale after the inverse transform, then
//! the rounding back to the sample type. Only the FFT differs (realfft for
//! pocketfft), so f32 results agree with the C tool to rounding, not bit
//! for bit.

use std::f64::consts::PI;
use std::sync::Arc;

use rayon::prelude::*;
use realfft::num_complex::Complex;
use realfft::{ComplexToReal, RealFftPlanner, RealToComplex};

use crate::fmt::fmt_double;
use crate::{bail, Real, Result};

/// The filter asked for. A corner that is None passes everything on its
/// side; at least one must be given.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Bandpass {
    /// Low corner, in cycles per axis-1 unit: cut below it.
    pub flo: Option<f64>,
    /// High corner, in cycles per axis-1 unit: cut above it.
    pub fhi: Option<f64>,
    /// Order of the low cut, at least 1 (the C default is 4).
    pub nlo: u32,
    /// Order of the high cut, at least 1 (the C default is 4).
    pub nhi: u32,
    /// Zero-pad for the linear convolution instead of the circular one.
    pub pad: bool,
}

impl Default for Bandpass {
    fn default() -> Self {
        Bandpass { flo: None, fhi: None, nlo: 4, nhi: 4, pad: false }
    }
}

impl Bandpass {
    /// The checks that need no data: a corner given, corners positive,
    /// orders at least 1, and a band that is not empty.
    pub fn validate(&self) -> Result<()> {
        if self.flo.is_none() && self.fhi.is_none() {
            bail!("no flo or fhi names a corner");
        }
        if let Some(f) = self.flo {
            if f.is_nan() || f <= 0.0 {
                bail!("flo must be a positive frequency");
            }
        }
        if let Some(f) = self.fhi {
            if f.is_nan() || f <= 0.0 {
                bail!("fhi must be a positive frequency");
            }
        }
        if self.nlo < 1 || self.nhi < 1 {
            bail!("nlo and nhi are orders; at least 1");
        }
        if let (Some(lo), Some(hi)) = (self.flo, self.fhi) {
            if lo >= hi {
                bail!("flo={} is at or above fhi={}, an empty band", fmt_double(lo), fmt_double(hi));
            }
        }
        Ok(())
    }

    // the C tool's convention: a corner not given is 0.0
    fn lo(&self) -> f64 {
        self.flo.unwrap_or(0.0)
    }

    fn hi(&self) -> f64 {
        self.fhi.unwrap_or(0.0)
    }
}

/// The amplitude response at frequency f, both cuts multiplied.
fn response(f: f64, flo: f64, fhi: f64, nlo: u32, nhi: u32) -> f64 {
    let mut h = 1.0;
    if flo > 0.0 {
        h *= if f > 0.0 { 1.0 / (1.0 + (flo / f).powf(2.0 * nlo as f64)).sqrt() } else { 0.0 };
    }
    if fhi > 0.0 {
        h *= 1.0 / (1.0 + (f / fhi).powf(2.0 * nhi as f64)).sqrt();
    }
    h
}

/// The next length at or above n with no prime factor beyond 11.
fn good_size(mut n: usize) -> usize {
    loop {
        let mut m = n;
        for p in [2, 3, 5, 7, 11] {
            while m % p == 0 {
                m /= p;
            }
        }
        if m == 1 {
            return n;
        }
        n += 1;
    }
}

/// The samples past which the impulse response falls below a millionth:
/// the slowest corner's envelope exp(-2 pi fc sin(pi/(2 n)) t), and at
/// least the trace for an odd low-cut order, whose tail is a power of t.
fn effective_len(p: &Bandpass, d: f64, n: usize) -> f64 {
    let (flo, fhi) = (p.lo(), p.hi());
    let mut rate = f64::INFINITY;
    if flo > 0.0 {
        rate = flo * (PI / (2.0 * p.nlo as f64)).sin();
    }
    if fhi > 0.0 && fhi * (PI / (2.0 * p.nhi as f64)).sin() < rate {
        rate = fhi * (PI / (2.0 * p.nhi as f64)).sin();
    }
    let mut len = ((1e6f64).ln() / (2.0 * PI * rate * d)).ceil();
    if flo > 0.0 && p.nlo % 2 != 0 && len < n as f64 {
        len = n as f64;
    }
    len
}

/// A filter settled for one trace length and interval: the response on
/// the transform's bins and the transforms, built once and applied to
/// any number of traces.
pub struct BandpassPlan {
    n1: usize,
    nfft: usize,
    h: Vec<f64>,
    fwd: Arc<dyn RealToComplex<f64>>,
    inv: Arc<dyn ComplexToReal<f64>>,
}

/// One thread's scratch: the padded trace, its spectrum, and the FFT's.
struct Scratch {
    x: Vec<f64>,
    c: Vec<Complex<f64>>,
    s: Vec<Complex<f64>>,
}

impl BandpassPlan {
    /// Settle `params` for traces of `n1` samples at interval `d1`.
    /// Refuses what the C tool refuses: fewer than two samples, a
    /// non-positive d1, a corner at or past the Nyquist 1/(2 d1), and a
    /// padded length past what a C int counts.
    pub fn new(n1: usize, d1: f64, params: &Bandpass) -> Result<BandpassPlan> {
        params.validate()?;
        if n1 < 2 {
            bail!("axis 1 needs at least two samples to filter");
        }
        if d1.is_nan() || d1 <= 0.0 {
            bail!("axis 1 has no positive sampling interval (d1); put d1= first");
        }
        let nyq = 1.0 / (2.0 * d1);
        if params.lo() >= nyq || params.hi() >= nyq {
            bail!("a corner at or past the Nyquist 1/(2 d1) = {} cuts nothing", fmt_double(nyq));
        }
        let mut nfft = n1;
        if params.pad {
            let len = effective_len(params, d1, n1);
            let cap = (i32::MAX / 2) as f64 - n1 as f64;
            if len.is_nan() || len > cap {
                bail!("pad needs a transform of {} samples, more than an int counts", fmt_double(len + n1 as f64));
            }
            nfft = good_size(n1 + len as usize);
        }
        let h = (0..nfft / 2 + 1)
            .map(|k| response(k as f64 / (nfft as f64 * d1), params.lo(), params.hi(), params.nlo, params.nhi))
            .collect();
        let mut planner = RealFftPlanner::<f64>::new();
        let fwd = planner.plan_fft_forward(nfft);
        let inv = planner.plan_fft_inverse(nfft);
        Ok(BandpassPlan { n1, nfft, h, fwd, inv })
    }

    /// The transform length: n1, or the padded length.
    pub fn nfft(&self) -> usize {
        self.nfft
    }

    fn scratch(&self) -> Scratch {
        let s = self.fwd.get_scratch_len().max(self.inv.get_scratch_len());
        Scratch {
            x: vec![0.0; self.nfft],
            c: vec![Complex::new(0.0, 0.0); self.nfft / 2 + 1],
            s: vec![Complex::new(0.0, 0.0); s],
        }
    }

    fn trace<T: Real>(&self, t: &mut [T], w: &mut Scratch) {
        let n1 = self.n1;
        for (x, &v) in w.x[..n1].iter_mut().zip(t.iter()) {
            *x = Real::to_f64(v);
        }
        w.x[n1..].fill(0.0);
        // lengths are the plan's own, so neither transform can fail
        self.fwd.process_with_scratch(&mut w.x, &mut w.c, &mut w.s).expect("forward transform");
        for (c, &h) in w.c.iter_mut().zip(&self.h) {
            *c = Complex::new(c.re * h, c.im * h);
        }
        // the half-complex form has no imaginary part at 0 or Nyquist
        w.c[0].im = 0.0;
        if self.nfft % 2 == 0 {
            w.c[self.nfft / 2].im = 0.0;
        }
        self.inv.process_with_scratch(&mut w.c, &mut w.x, &mut w.s).expect("inverse transform");
        let scale = 1.0 / self.nfft as f64;
        for (v, &x) in t.iter_mut().zip(&w.x[..n1]) {
            *v = <T as Real>::from_f64(x * scale);
        }
    }

    /// Filter every trace of `data` (a whole number of n1-sample traces,
    /// axis 1 fastest) in place, traces in parallel. Each trace is
    /// computed alone, so the result does not depend on the threads.
    pub fn apply<T: Real>(&self, data: &mut [T]) -> Result<()> {
        if data.len() % self.n1 != 0 {
            bail!("{} samples are not a whole number of traces of {}", data.len(), self.n1);
        }
        data.par_chunks_mut(self.n1).for_each_init(|| self.scratch(), |w, t| self.trace(t, w));
        Ok(())
    }
}

/// Filter `data`, traces of `n1` samples at interval `d1` laid end to end
/// (RSF order, axis 1 fastest), along axis 1 in place. See the module
/// docs for the filter; the refusals are [`Bandpass::validate`]'s and
/// [`BandpassPlan::new`]'s.
pub fn bandpass<T: Real>(data: &mut [T], n1: usize, d1: f64, params: &Bandpass) -> Result<()> {
    BandpassPlan::new(n1, d1, params)?.apply(data)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn cosine_at_the_high_corner() {
        // the tool's own example: cos(2 pi x/4), n1=8, fhi=0.25 halves its power
        let mut x: Vec<f32> = (0..8).map(|i| (2.0 * PI * i as f64 / 4.0).cos() as f32).collect();
        bandpass(&mut x, 8, 1.0, &Bandpass { fhi: Some(0.25), ..Default::default() }).unwrap();
        let r = std::f32::consts::FRAC_1_SQRT_2;
        for (i, want) in [r, 0.0, -r, 0.0, r, 0.0, -r, 0.0].iter().enumerate() {
            assert!((x[i] - want).abs() < 1e-6, "sample {i}: {} vs {want}", x[i]);
        }
    }

    #[test]
    fn highpass_removes_the_mean_and_pad_trims() {
        let n1 = 37;
        let mut x = vec![3.0f32; 2 * n1];
        let p = Bandpass { flo: Some(0.05), pad: true, ..Default::default() };
        let plan = BandpassPlan::new(n1, 1.0, &p).unwrap();
        assert!(plan.nfft() >= n1 && good_size(plan.nfft()) == plan.nfft());
        plan.apply(&mut x).unwrap();
        assert_eq!(x.len(), 2 * n1);
        // circular: a constant has nothing but f=0, which flo removes
        let mut y = vec![3.0f32; n1];
        bandpass(&mut y, n1, 1.0, &Bandpass { flo: Some(0.05), ..Default::default() }).unwrap();
        assert!(y.iter().all(|v| v.abs() < 1e-5));
    }

    #[test]
    fn f64_agrees_with_f32() {
        let n1 = 101;
        let x: Vec<f64> = (0..3 * n1).map(|i| ((i * 7919) % 97) as f64 / 97.0 - 0.5).collect();
        let p = Bandpass { flo: Some(0.05), fhi: Some(0.3), pad: true, ..Default::default() };
        let mut d = x.clone();
        bandpass(&mut d, n1, 1.0, &p).unwrap();
        let mut s: Vec<f32> = x.iter().map(|&v| v as f32).collect();
        bandpass(&mut s, n1, 1.0, &p).unwrap();
        for (a, b) in d.iter().zip(&s) {
            assert!((a - *b as f64).abs() < 1e-6);
        }
    }

    #[test]
    fn refusals() {
        let p = |flo, fhi| Bandpass { flo, fhi, ..Default::default() };
        assert!(p(None, None).validate().is_err());
        assert!(p(Some(-1.0), None).validate().is_err());
        assert!(p(Some(0.3), Some(0.2)).validate().is_err());
        assert!(Bandpass { nlo: 0, ..p(Some(0.1), None) }.validate().is_err());
        assert!(BandpassPlan::new(8, 1.0, &p(None, Some(0.5))).is_err()); // Nyquist
        assert!(BandpassPlan::new(1, 1.0, &p(None, Some(0.2))).is_err());
        assert!(BandpassPlan::new(8, 0.0, &p(None, Some(0.2))).is_err());
        assert_eq!(good_size(13), 14);
        assert_eq!(good_size(17), 18);
    }
}

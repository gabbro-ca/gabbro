// filter: shape the spectrum with a piecewise-linear amplitude response.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/filter/main.c, with realfft in place of the
// vendored pocketfft.

//! Each trace's discrete spectrum is scaled by an amplitude response
//! drawn as straight lines between breakpoints (f_k, a_k), flat beyond
//! the first and the last, and transformed back, so the filter is zero
//! phase. Without `pad` the product is a circular convolution (the
//! trace's end wraps onto its start); with `pad` each trace is
//! zero-padded to a fast length past the filter's effective length and
//! trimmed back, which makes it the linear convolution.
//!
//! The arithmetic is the C tool's, in f64 whatever the samples: the
//! response on the bins, the 1/nfft scale after the inverse transform,
//! then the rounding back to the sample type. Only the transform differs,
//! so without `pad` results agree with the C tool to rounding, not bit for
//! bit. With `pad` the padded length differs too (realfft's fast even
//! lengths for pocketfft's), which samples the response on another grid:
//! the two agree only to the padding's residue (about 1e-3 of the peak).

use rayon::prelude::*;

use crate::kernels::fft::{padded_len, Complex, RealFft, RealScratch, SCRATCH_ROWS};
use crate::token;
use crate::{bail, Real, Result};

/// A piecewise-linear amplitude response: breakpoint frequencies, strictly
/// ascending from 0 or above, and their amplitudes, none negative and not
/// all the same.
#[derive(Debug, Clone, PartialEq)]
pub struct Response {
    f: Vec<f64>,
    a: Vec<f64>,
}

impl Response {
    /// The response through `(f[k], a[k])`, refused as the C tool refuses
    /// it: lists of different lengths, fewer than two breakpoints, a
    /// negative or out-of-order frequency, a negative amplitude, and one
    /// amplitude everywhere (a plain scale). A nan or an infinity in
    /// either list is refused too, which C let through.
    pub fn new(f: Vec<f64>, a: Vec<f64>) -> Result<Response> {
        if f.len() != a.len() {
            bail!("--f holds {} breakpoints and --a holds {}; one amplitude per frequency", f.len(), a.len());
        }
        if f.len() < 2 {
            bail!("one breakpoint is a constant; give at least two");
        }
        for (key, v) in [("f", &f), ("a", &a)] {
            if let Some(x) = v.iter().find(|x| !x.is_finite()) {
                bail!("--{key} holds {}, not a number a response can take", token::double(*x));
            }
        }
        if f[0] < 0.0 {
            bail!("a breakpoint frequency must not be negative");
        }
        if f.windows(2).any(|w| w[1] <= w[0]) {
            bail!("--f must ascend strictly");
        }
        if a.iter().any(|&x| x < 0.0) {
            bail!("a breakpoint amplitude must not be negative");
        }
        if a.iter().all(|&x| x == a[0]) {
            bail!("every amplitude is the same, a plain scale; scale does that without a transform");
        }
        Ok(Response { f, a })
    }

    /// The highest breakpoint frequency.
    pub fn top(&self) -> f64 {
        self.f[self.f.len() - 1]
    }

    /// The response at frequency `x`: the straight line between the
    /// breakpoints around it, flat beyond the ends.
    pub fn at(&self, x: f64) -> f64 {
        let (f, a) = (&self.f, &self.a);
        let last = f.len() - 1;
        if x <= f[0] {
            return a[0];
        }
        if x >= f[last] {
            return a[last];
        }
        // the first breakpoint at or past x; x is inside, so 1..=last
        let k = f.partition_point(|&p| p < x);
        a[k - 1] + (a[k] - a[k - 1]) * (x - f[k - 1]) / (f[k] - f[k - 1])
    }

    /// The samples past the trace a padded transform reaches: a
    /// piecewise-linear response has no exponential decay, and each break
    /// leaves a tail falling as 1/t^2 on the time scale of the narrowest
    /// interval, 1/df. Sixteen of those, and never less than the trace
    /// (`n` samples at interval `d`), puts the wrap past where that tail
    /// matters.
    fn effective_len(&self, d: f64, n: usize) -> f64 {
        let dfmin = self.f.windows(2).map(|w| w[1] - w[0]).fold(f64::INFINITY, f64::min);
        (16.0 / (dfmin * d)).ceil().max(n as f64)
    }
}

/// A filter settled for one trace length and interval: the response on
/// the transform's bins and the transforms, built once and applied to
/// any number of traces.
pub struct FilterPlan {
    n1: usize,
    h: Vec<f64>,
    fft: RealFft,
}

impl FilterPlan {
    /// Settle `resp` for traces of `n1` samples at interval `d1`, zero
    /// padded past the filter's effective length when `pad`. Refuses an
    /// empty axis, a non-positive d1, a breakpoint past the Nyquist
    /// 1/(2 d1), and a padded transform whose buffers, every worker's
    /// scratch and the plans, do not fit `budget` bytes ([`padded_len`]),
    /// before any of them is allocated. A one-sample trace is taken:
    /// unpadded its one bin is the zero frequency, so it comes out scaled
    /// by the response there; padded it is the zero lag of the filter's
    /// impulse response, the linear convolution at its one sample.
    pub fn new(n1: usize, d1: f64, resp: &Response, pad: bool, budget: u64) -> Result<FilterPlan> {
        if n1 == 0 {
            bail!("axis 1 is empty, so there is no trace to filter");
        }
        if d1.is_nan() || d1 <= 0.0 {
            bail!("axis 1 has no positive sampling interval (d1); put d1= first");
        }
        let nyq = 1.0 / (2.0 * d1);
        if resp.top() > nyq {
            bail!(
                "--f={} is past the Nyquist 1/(2 d1) = {}, a frequency the data cannot hold",
                token::double(resp.top()),
                token::double(nyq)
            );
        }
        let mut nfft = n1;
        if pad {
            // a transform whose buffers, every worker's scratch and the
            // plans, do not fit the budget is refused here, not by a failed
            // allocation later
            let len = resp.effective_len(d1, n1);
            nfft = padded_len(n1 as f64 + len, SCRATCH_ROWS, budget, "widen the narrowest interval between breakpoints")?;
        }
        let h = (0..nfft / 2 + 1).map(|k| resp.at(k as f64 / (nfft as f64 * d1))).collect();
        Ok(FilterPlan { n1, h, fft: RealFft::new(nfft) })
    }

    /// The transform length: n1, or the padded length.
    pub fn nfft(&self) -> usize {
        self.fft.len()
    }

    fn trace<T: Real>(&self, t: &mut [T], w: &mut RealScratch) {
        self.fft.load(w, t);
        self.fft.forward(w);
        for (c, &h) in w.spec.iter_mut().zip(&self.h) {
            *c = Complex::new(c.re * h, c.im * h);
        }
        // the inverse drops the imaginary parts at 0 and Nyquist
        self.fft.inverse(w);
        let scale = 1.0 / self.nfft() as f64;
        for (v, &x) in t.iter_mut().zip(&w.real[..self.n1]) {
            *v = T::of_f64(x * scale);
        }
    }

    /// Filter every trace of `data` (a whole number of n1-sample traces,
    /// axis 1 fastest) in place, traces in parallel. Each trace is
    /// computed alone, so the result does not depend on the threads.
    pub fn apply<T: Real>(&self, data: &mut [T]) -> Result<()> {
        if !data.len().is_multiple_of(self.n1) {
            bail!("{} samples are not a whole number of traces of {}", data.len(), self.n1);
        }
        data.par_chunks_mut(self.n1).for_each_init(|| self.fft.scratch(), |w, t| self.trace(t, w));
        Ok(())
    }
}

/// Filter `data`, traces of `n1` samples at interval `d1` laid end to end
/// (axis 1 fastest), along axis 1 in place: see [`FilterPlan`], a padded
/// transform held to the node's default budget.
pub fn filter<T: Real>(data: &mut [T], n1: usize, d1: f64, resp: &Response, pad: bool) -> Result<()> {
    FilterPlan::new(n1, d1, resp, pad, crate::mem::default_budget())?.apply(data)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn resp(f: &[f64], a: &[f64]) -> Response {
        Response::new(f.to_vec(), a.to_vec()).unwrap()
    }

    fn refused(f: &[f64], a: &[f64]) -> String {
        Response::new(f.to_vec(), a.to_vec()).unwrap_err().to_string()
    }

    #[test]
    fn the_response_is_straight_between_breakpoints_and_flat_beyond() {
        let r = resp(&[5.0, 10.0, 40.0, 50.0], &[0.0, 1.0, 1.0, 0.0]);
        for (x, want) in [(0.0, 0.0), (5.0, 0.0), (7.5, 0.5), (10.0, 1.0), (25.0, 1.0), (45.0, 0.5), (50.0, 0.0), (99.0, 0.0)] {
            assert_eq!(r.at(x), want, "at {x}");
        }
    }

    #[test]
    fn a_bin_tone_comes_out_at_the_response() {
        let (n, d) = (64usize, 0.004);
        let r = resp(&[5.0, 10.0, 40.0, 50.0], &[0.0, 1.0, 1.0, 0.0]);
        for k in [1usize, 2, 3, 8, 10] {
            let f = k as f64 / (n as f64 * d);
            let x: Vec<f64> = (0..n).map(|i| (2.0 * std::f64::consts::PI * f * i as f64 * d).cos()).collect();
            let mut y = x.clone();
            filter(&mut y, n, d, &r, false).unwrap();
            for (a, b) in y.iter().zip(&x) {
                assert!((a - r.at(f) * b).abs() < 1e-12, "bin {k}");
            }
        }
    }

    #[test]
    fn traces_are_filtered_alone_and_pad_trims_back() {
        let r = resp(&[0.0, 100.0], &[1.0, 0.0]);
        let n1 = 37;
        let x: Vec<f32> = (0..3 * n1).map(|i| ((i * 7919) % 31) as f32 - 15.0).collect();
        let mut all = x.clone();
        filter(&mut all, n1, 0.004, &r, true).unwrap();
        let mut one = x[n1..2 * n1].to_vec();
        filter(&mut one, n1, 0.004, &r, true).unwrap();
        assert_eq!(&all[n1..2 * n1], &one[..]);
        let plan = FilterPlan::new(n1, 0.004, &r, true, 1 << 30).unwrap();
        assert!(plan.nfft() >= 2 * n1 && crate::kernels::fft::good_size(plan.nfft()) == plan.nfft());
    }

    #[test]
    fn a_one_sample_trace_is_scaled_by_the_zero_frequency_response() {
        let r = resp(&[0.0, 10.0], &[0.5, 1.0]);
        let mut v = [4.0f64, -2.0];
        filter(&mut v, 1, 0.004, &r, false).unwrap();
        assert_eq!(v, [2.0, -1.0]);
    }

    #[test]
    fn refusals() {
        assert!(refused(&[1.0, 2.0], &[1.0]).contains("--f holds 2 breakpoints and --a holds 1"));
        assert!(refused(&[1.0], &[1.0]).contains("at least two"));
        assert!(refused(&[-1.0, 2.0], &[0.0, 1.0]).contains("frequency must not be negative"));
        assert!(refused(&[2.0, 2.0], &[0.0, 1.0]).contains("ascend strictly"));
        assert!(refused(&[1.0, 2.0], &[0.0, -1.0]).contains("amplitude must not be negative"));
        assert!(refused(&[1.0, 2.0], &[3.0, 3.0]).contains("a plain scale"));
        assert!(refused(&[1.0, f64::NAN], &[0.0, 1.0]).contains("--f holds nan"));
        let r = resp(&[0.0, 200.0], &[1.0, 0.0]);
        let e = FilterPlan::new(64, 0.004, &r, false, 1 << 30).err().unwrap().to_string();
        assert!(e.contains("--f=200 is past the Nyquist 1/(2 d1) = 125"), "{e}");
        assert!(FilterPlan::new(0, 0.004, &resp(&[0.0, 1.0], &[1.0, 0.0]), false, 1 << 30).is_err());
        assert!(FilterPlan::new(8, 0.0, &resp(&[0.0, 1.0], &[1.0, 0.0]), false, 1 << 30).is_err());
        // a narrow interval pads to more than the budget holds, refused
        // before anything is allocated (C refused past an int)
        let narrow = resp(&[10.0, 10.000001], &[1.0, 0.0]);
        let e = FilterPlan::new(1000, 0.001, &narrow, true, 1 << 30).err().unwrap().to_string();
        assert!(e.starts_with("--pad needs a transform of") && e.contains("widen the narrowest interval"), "{e}");
        assert!(FilterPlan::new(1000, 0.001, &narrow, false, 1 << 30).is_ok());
    }

    #[test]
    fn a_padded_one_sample_trace_is_the_impulse_responses_zero_lag() {
        // the spike n1=1 mag=4 | filter --f=0,10 --a=0.5,1 --pad of the review:
        // not the zero-frequency scale (2), the linear convolution at lag 0
        let r = resp(&[0.0, 10.0], &[0.5, 1.0]);
        let mut v = [4.0f64];
        filter(&mut v, 1, 0.004, &r, true).unwrap();
        assert!((v[0] - 2.0).abs() > 1.0, "{v:?}");
    }
}

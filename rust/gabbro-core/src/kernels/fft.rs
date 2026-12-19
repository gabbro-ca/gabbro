// fft: the transforms the FFT tools share, real and complex, in f64.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work, over the realfft and rustfft crates in place
// of the vendored PocketFFT.

//! A plan is made once for one length and shared by every thread
//! (`Sync`); each thread works in a [`RealScratch`] or [`ComplexScratch`]
//! of its own, which rayon's `for_each_init` makes once a thread. Every
//! transform is in f64 whatever the samples are: a tool widens its
//! samples into the scratch, transforms, and narrows the result back,
//! as the C tools do. Nothing is scaled here: the forward transform is
//! `X[f] = sum_t x[t] exp(-2 pi i f t / n)`, as numpy.fft, and the inverse
//! its unscaled adjoint, so a round trip multiplies by `n`.

use std::sync::Arc;

pub use realfft::num_complex::Complex;
use realfft::{ComplexToReal, RealFftPlanner, RealToComplex};
use rustfft::{Fft, FftPlanner};

use crate::Real;

/// The next even length at or above `n` with no prime factor beyond 31 (1
/// stays 1). Those lengths transform about as fast as powers of two with
/// realfft, where any other even length is about 3x slower and an odd one
/// slower again.
pub fn good_size(n: usize) -> usize {
    if n <= 1 {
        return 1;
    }
    let mut n = n + n % 2;
    loop {
        let mut m = n;
        for p in [2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31] {
            while m.is_multiple_of(p) {
                m /= p;
            }
        }
        if m == 1 {
            return n;
        }
        n += 2;
    }
}

/// The bins of a half spectrum of a real length `n`.
pub fn half_len(n: usize) -> usize {
    n / 2 + 1
}

/// The real transform of one length, both ways.
pub struct RealFft {
    n: usize,
    r2c: Arc<dyn RealToComplex<f64>>,
    c2r: Arc<dyn ComplexToReal<f64>>,
}

/// One thread's rows for a [`RealFft`]: `real` (`n` samples) and its half
/// spectrum `spec` (`n/2+1` bins), and the transforms' own scratch.
pub struct RealScratch {
    pub real: Vec<f64>,
    pub spec: Vec<Complex<f64>>,
    work: Vec<Complex<f64>>,
}

impl RealFft {
    pub fn new(n: usize) -> RealFft {
        assert!(n >= 1, "a transform has at least one sample");
        let mut planner = RealFftPlanner::<f64>::new();
        RealFft { n, r2c: planner.plan_fft_forward(n), c2r: planner.plan_fft_inverse(n) }
    }

    /// The real length.
    pub fn len(&self) -> usize {
        self.n
    }

    pub fn is_empty(&self) -> bool {
        false
    }

    /// The bins of its half spectrum.
    pub fn bins(&self) -> usize {
        half_len(self.n)
    }

    /// A thread's rows, zeroed.
    pub fn scratch(&self) -> RealScratch {
        RealScratch {
            real: vec![0.0; self.n],
            spec: vec![Complex::new(0.0, 0.0); self.bins()],
            work: vec![Complex::new(0.0, 0.0); self.r2c.get_scratch_len().max(self.c2r.get_scratch_len())],
        }
    }

    /// `src` widened into `w.real`, zero-padded to the length. Wants
    /// `src.len() <= n`.
    pub fn load<T: Real>(&self, w: &mut RealScratch, src: &[T]) {
        assert!(src.len() <= self.n, "a transform pads, it never cuts");
        for (h, &x) in w.real.iter_mut().zip(src) {
            *h = x.as_();
        }
        w.real[src.len()..].fill(0.0);
    }

    /// `w.real` to its half spectrum in `w.spec`. `w.real` is left as
    /// working space.
    pub fn forward(&self, w: &mut RealScratch) {
        self.r2c
            .process_with_scratch(&mut w.real, &mut w.spec, &mut w.work)
            .expect("buffers sized by the plan");
    }

    /// The half spectrum `w.spec` back to `n` real samples in `w.real`,
    /// unscaled. The imaginary parts of the zero bin and (for an even
    /// length) the Nyquist bin are dropped first, since a real trace has
    /// none. `w.spec` is left as working space.
    pub fn inverse(&self, w: &mut RealScratch) {
        w.spec[0].im = 0.0;
        if self.n.is_multiple_of(2) {
            w.spec[self.n / 2].im = 0.0;
        }
        self.c2r
            .process_with_scratch(&mut w.spec, &mut w.real, &mut w.work)
            .expect("buffers sized by the plan, edge bins real");
    }
}

/// The complex transform of one length, both ways.
pub struct ComplexFft {
    n: usize,
    fwd: Arc<dyn Fft<f64>>,
    inv: Arc<dyn Fft<f64>>,
}

/// One thread's rows for a [`ComplexFft`]: the `n` values transformed in
/// place, and the transforms' own scratch.
pub struct ComplexScratch {
    pub data: Vec<Complex<f64>>,
    work: Vec<Complex<f64>>,
}

impl ComplexFft {
    pub fn new(n: usize) -> ComplexFft {
        assert!(n >= 1, "a transform has at least one sample");
        let mut planner = FftPlanner::<f64>::new();
        ComplexFft { n, fwd: planner.plan_fft_forward(n), inv: planner.plan_fft_inverse(n) }
    }

    pub fn len(&self) -> usize {
        self.n
    }

    pub fn is_empty(&self) -> bool {
        false
    }

    /// A thread's rows, zeroed.
    pub fn scratch(&self) -> ComplexScratch {
        let work = self.fwd.get_inplace_scratch_len().max(self.inv.get_inplace_scratch_len());
        ComplexScratch { data: vec![Complex::new(0.0, 0.0); self.n], work: vec![Complex::new(0.0, 0.0); work] }
    }

    /// `w.data` to its transform, in place.
    pub fn forward(&self, w: &mut ComplexScratch) {
        self.fwd.process_with_scratch(&mut w.data, &mut w.work);
    }

    /// `w.data` to its inverse transform, in place and unscaled.
    pub fn inverse(&self, w: &mut ComplexScratch) {
        self.inv.process_with_scratch(&mut w.data, &mut w.work);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sizes() {
        assert_eq!(good_size(0), 1);
        assert_eq!(good_size(1), 1);
        assert_eq!(good_size(37), 38);
        assert_eq!(good_size(1000), 1000);
        assert_eq!(good_size(1009), 1012);
        assert_eq!(half_len(8), 5);
        assert_eq!(half_len(7), 4);
    }

    #[test]
    fn real_round_trip_multiplies_by_the_length() {
        for n in [1, 2, 7, 8, 30] {
            let f = RealFft::new(n);
            let mut w = f.scratch();
            let x: Vec<f32> = (0..n).map(|i| (i as f32 * 0.7).sin() + 0.25).collect();
            f.load(&mut w, &x);
            f.forward(&mut w);
            assert!((w.spec[0].re - x.iter().map(|&v| v as f64).sum::<f64>()).abs() < 1e-9, "the zero bin is the sum");
            f.inverse(&mut w);
            for (a, &b) in w.real.iter().zip(&x) {
                assert!((a / n as f64 - b as f64).abs() < 1e-6, "n={n}");
            }
        }
    }

    #[test]
    fn load_pads_with_zeros() {
        let f = RealFft::new(6);
        let mut w = f.scratch();
        w.real.fill(9.0);
        f.load(&mut w, &[1.0f64, 2.0]);
        assert_eq!(w.real, vec![1.0, 2.0, 0.0, 0.0, 0.0, 0.0]);
    }

    #[test]
    fn complex_forward_matches_the_sum_and_round_trips() {
        let n = 12;
        let f = ComplexFft::new(n);
        let mut w = f.scratch();
        let x: Vec<Complex<f64>> = (0..n).map(|i| Complex::new(i as f64, (i * i) as f64 * 0.1)).collect();
        w.data.copy_from_slice(&x);
        f.forward(&mut w);
        let k = 3;
        let direct: Complex<f64> = x
            .iter()
            .enumerate()
            .map(|(t, v)| v * Complex::from_polar(1.0, -2.0 * std::f64::consts::PI * (k * t) as f64 / n as f64))
            .sum();
        assert!((w.data[k] - direct).norm() < 1e-9, "the negative exponent forward");
        f.inverse(&mut w);
        for (a, b) in w.data.iter().zip(&x) {
            assert!((a / n as f64 - b).norm() < 1e-12);
        }
    }
}

// fft1: the real-to-complex fourier transform along axis 1, and its inverse.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/fft1/main.c; the transform is the realfft crate
// in place of the vendored PocketFFT.

//! Traces are contiguous slices in RSF order, axis 1 fastest: trace `t`
//! of a real input is `input[t * n1..(t + 1) * n1]`, and of a half
//! spectrum `spec[t * nc..(t + 1) * nc]` with `nc = nfft / 2 + 1`.
//!
//! The kernels are generic over the sample type `T: Real` (f32 or f64).
//! A complex sample is `Complex<T>`, `#[repr(C)]` `{re, im}`: for f32
//! that is native_complex on disk (interleaved f32 pairs), for f64 it is
//! numpy's complex128. RSF has no double complex format, so the CLI
//! writes a spectrum of f64 input as native_complex (each f64 bin
//! rounded once to f32) and its inverse always reads native_complex and
//! writes f32.
//!
//! As in the C tool, every transform is done in f64 whatever `T` is:
//! samples are widened, transformed, multiplied by the scale of
//! [`scale`], and only then narrowed to `T`. For `T = f32` this is the
//! C tool's arithmetic, step for step. The sign is the negative exponent
//! forward, X[f] = sum_t x[t] exp(-2 pi i f t / n), as numpy.fft.

use std::sync::Arc;

use rayon::prelude::*;
pub use realfft::num_complex::Complex;
use realfft::{ComplexToReal, RealFftPlanner, RealToComplex};

use crate::{bail, Real, Result};

/// Which direction carries the 1/n, in numpy's names.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Norm {
    /// forward unscaled, inverse divided by n
    #[default]
    Backward,
    /// both directions scaled by 1/sqrt(n)
    Ortho,
    /// forward divided by n, inverse unscaled
    Forward,
}

impl Norm {
    pub fn parse(s: &str) -> Result<Norm> {
        Ok(match s {
            "backward" => Norm::Backward,
            "ortho" => Norm::Ortho,
            "forward" => Norm::Forward,
            _ => bail!("norm={s} is not backward, ortho, or forward"),
        })
    }
}

/// The factor applied after a transform of length `nfft` in direction
/// `inverse` under `norm`.
pub fn scale(norm: Norm, inverse: bool, nfft: usize) -> f64 {
    match norm {
        Norm::Ortho => 1.0 / (nfft as f64).sqrt(),
        Norm::Forward => {
            if inverse {
                1.0
            } else {
                1.0 / nfft as f64
            }
        }
        Norm::Backward => {
            if inverse {
                1.0 / nfft as f64
            } else {
                1.0
            }
        }
    }
}

/// The next length at or above `n` with no prime factor beyond 11.
pub fn good_size(n: usize) -> usize {
    let mut n = n.max(1);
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

/// The bins of a half spectrum of a real length `nfft`.
pub fn half_len(nfft: usize) -> usize {
    nfft / 2 + 1
}

/// Both plans of one length, made once and shared by every thread.
pub struct Fft1Plan {
    nfft: usize,
    r2c: Arc<dyn RealToComplex<f64>>,
    c2r: Arc<dyn ComplexToReal<f64>>,
}

/// One thread's working rows.
struct Scratch {
    real: Vec<f64>,
    spec: Vec<Complex<f64>>,
    work: Vec<Complex<f64>>,
}

impl Fft1Plan {
    pub fn new(nfft: usize) -> Fft1Plan {
        assert!(nfft >= 1, "a transform has at least one sample");
        let mut planner = RealFftPlanner::<f64>::new();
        Fft1Plan { nfft, r2c: planner.plan_fft_forward(nfft), c2r: planner.plan_fft_inverse(nfft) }
    }

    pub fn nfft(&self) -> usize {
        self.nfft
    }

    /// Traces per block for a streaming caller with `n1`-sample real
    /// traces and `ntr` in all: a few megabytes, at least a few traces
    /// per thread, never more than there are.
    pub fn block_traces(&self, n1: usize, ntr: usize) -> usize {
        let row = self.nfft.max(n1).max(half_len(self.nfft));
        ((1usize << 22) / row).max(4 * rayon::current_num_threads()).min(ntr)
    }

    fn scratch(&self) -> Scratch {
        Scratch {
            real: vec![0.0; self.nfft],
            spec: vec![Complex::new(0.0, 0.0); half_len(self.nfft)],
            work: vec![Complex::new(0.0, 0.0); self.r2c.get_scratch_len().max(self.c2r.get_scratch_len())],
        }
    }

    /// Forward, in parallel over traces: each `n1`-sample trace of
    /// `input` is zero-padded to `nfft` and its half spectrum written to
    /// the matching `nfft/2+1` bins of `out`. Wants `n1 <= nfft`.
    pub fn forward_into<T: Real>(&self, input: &[T], n1: usize, out: &mut [Complex<T>], norm: Norm) {
        let (nfft, nc) = (self.nfft, half_len(self.nfft));
        assert!(n1 >= 1 && n1 <= nfft, "fft1 pads, it never cuts");
        assert_eq!(input.len() % n1, 0);
        assert_eq!(out.len(), input.len() / n1 * nc);
        let s = scale(norm, false, nfft);
        input.par_chunks(n1).zip(out.par_chunks_mut(nc)).for_each_init(
            || self.scratch(),
            |w, (src, dst)| {
                for (h, &x) in w.real.iter_mut().zip(src) {
                    *h = Real::to_f64(x);
                }
                w.real[n1..].fill(0.0);
                self.r2c
                    .process_with_scratch(&mut w.real, &mut w.spec, &mut w.work)
                    .expect("buffers sized by the plan");
                for (o, c) in dst.iter_mut().zip(&w.spec) {
                    *o = Complex::new(<T as Real>::from_f64(c.re * s), <T as Real>::from_f64(c.im * s));
                }
            },
        );
    }

    /// Inverse, in parallel over traces: each `nfft/2+1`-bin half
    /// spectrum of `input` becomes `nfft` real samples of `out`. The
    /// imaginary parts of the zero bin and (for even `nfft`) the Nyquist
    /// bin are ignored, since a real trace has none.
    pub fn inverse_into<T: Real>(&self, input: &[Complex<T>], out: &mut [T], norm: Norm) {
        let (nfft, nc) = (self.nfft, half_len(self.nfft));
        assert_eq!(input.len() % nc, 0);
        assert_eq!(out.len(), input.len() / nc * nfft);
        let s = scale(norm, true, nfft);
        input.par_chunks(nc).zip(out.par_chunks_mut(nfft)).for_each_init(
            || self.scratch(),
            |w, (src, dst)| {
                for (c, x) in w.spec.iter_mut().zip(src) {
                    *c = Complex::new(Real::to_f64(x.re), Real::to_f64(x.im));
                }
                w.spec[0].im = 0.0;
                if nfft % 2 == 0 {
                    w.spec[nc - 1].im = 0.0;
                }
                self.c2r
                    .process_with_scratch(&mut w.spec, &mut w.real, &mut w.work)
                    .expect("buffers sized by the plan, edge bins real");
                for (o, &h) in dst.iter_mut().zip(&w.real) {
                    *o = <T as Real>::from_f64(h * s);
                }
            },
        );
    }
}

/// The half spectra of `ntraces` real traces of `n1` samples, each
/// zero-padded to `nfft` (`n1 <= nfft`): `ntraces * (nfft/2+1)` bins.
pub fn fft1_forward<T: Real>(input: &[T], n1: usize, ntraces: usize, nfft: usize, norm: Norm) -> Vec<Complex<T>> {
    assert_eq!(input.len(), n1 * ntraces);
    let mut out = vec![Complex::new(T::zero(), T::zero()); ntraces * half_len(nfft)];
    if ntraces > 0 {
        Fft1Plan::new(nfft).forward_into(input, n1, &mut out, norm);
    }
    out
}

/// The real traces of length `nfft` whose half spectra are `input`,
/// `ntraces` of `nfft/2+1` bins each: `ntraces * nfft` samples.
pub fn fft1_inverse<T: Real>(input: &[Complex<T>], ntraces: usize, nfft: usize, norm: Norm) -> Vec<T> {
    assert_eq!(input.len(), ntraces * half_len(nfft));
    let mut out = vec![T::zero(); ntraces * nfft];
    if ntraces > 0 {
        Fft1Plan::new(nfft).inverse_into(input, &mut out, norm);
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sizes() {
        assert_eq!(good_size(13), 14);
        assert_eq!(good_size(1), 1);
        assert_eq!(good_size(17), 18);
        assert_eq!(good_size(2 * 13), 27);
        assert_eq!(half_len(8), 5);
        assert_eq!(half_len(7), 4);
    }

    #[test]
    fn spike_and_constant() {
        // a constant has its whole spectrum in the zero bin
        let s = fft1_forward(&[1.0f32; 8], 8, 1, 8, Norm::Backward);
        assert_eq!(s[0], Complex::new(8.0, 0.0));
        assert!(s[1..].iter().all(|c| c.re.abs() < 1e-6 && c.im.abs() < 1e-6));
        // a delayed spike: X[f] = exp(-2 pi i f k / n), the negative exponent
        let mut x = vec![0.0f32; 6];
        x[1] = 1.0;
        let s = fft1_forward(&x, 6, 1, 6, Norm::Backward);
        let w = -2.0 * std::f64::consts::PI / 6.0;
        for (f, c) in s.iter().enumerate() {
            assert!((c.re as f64 - (w * f as f64).cos()).abs() < 1e-6);
            assert!((c.im as f64 - (w * f as f64).sin()).abs() < 1e-6);
        }
    }

    #[test]
    fn round_trips_every_norm_and_length() {
        for nfft in [1usize, 2, 3, 7, 8, 13, 64] {
            for norm in [Norm::Backward, Norm::Ortho, Norm::Forward] {
                let ntr = 3;
                let x: Vec<f32> = (0..nfft * ntr).map(|i| ((i * 7919) % 101) as f32 / 10.0 - 5.0).collect();
                let s = fft1_forward(&x, nfft, ntr, nfft, norm);
                let y = fft1_inverse(&s, ntr, nfft, norm);
                for (a, b) in x.iter().zip(&y) {
                    assert!((a - b).abs() < 1e-5, "nfft={nfft} {norm:?}: {a} vs {b}");
                }
            }
        }
    }

    #[test]
    fn padding() {
        // n1=3 padded to 8 is the transform of the zero-extended trace
        let a = fft1_forward(&[1.0f32, 2.0, 3.0], 3, 1, 8, Norm::Ortho);
        let b = fft1_forward(&[1.0f32, 2.0, 3.0, 0.0, 0.0, 0.0, 0.0, 0.0], 8, 1, 8, Norm::Ortho);
        assert_eq!(a, b);
    }

    #[test]
    fn double_precision() {
        // f64 in, complex128 out, and back: a round trip to f64 precision
        let x64: Vec<f64> = (0..30).map(|i| (i as f64 * 0.37).sin() + 1e-9 * i as f64).collect();
        let x32: Vec<f32> = x64.iter().map(|&v| v as f32).collect();
        let s64 = fft1_forward(&x64, 10, 3, 10, Norm::Backward);
        let s32 = fft1_forward(&x32, 10, 3, 10, Norm::Backward);
        assert_eq!(s64.len(), s32.len());
        let y = fft1_inverse(&s64, 3, 10, Norm::Backward);
        for (a, b) in x64.iter().zip(&y) {
            assert!((a - b).abs() < 1e-14, "{a} vs {b}");
        }
        // the round trip through f32 cannot hold the 1e-9 ramp
        let y32 = fft1_inverse(&s32, 3, 10, Norm::Backward);
        assert!(x64.iter().zip(&y32).any(|(a, &b)| (a - b as f64).abs() > 1e-10));
    }
}

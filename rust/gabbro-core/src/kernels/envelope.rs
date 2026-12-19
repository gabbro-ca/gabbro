// envelope: the envelope of each trace, or its Hilbert quadrature.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/envelope/main.c; the transform is
// kernels::fft's.

//! The analytic signal of each trace along axis 1, from its own discrete
//! transform: the spectrum's positive frequencies doubled, the negative
//! ones zeroed, the zero bin (and the Nyquist bin of an even length) kept,
//! and the inverse transform `x + i H(x)`. The output is its modulus, the
//! envelope, or with `hilbert` its imaginary part, the quadrature trace.
//! The construction is circular in time. Every trace is transformed in
//! f64 whatever the samples are, and only the result narrowed back, as
//! in the C tool.

use rayon::prelude::*;

use crate::kernels::fft::{Complex, ComplexFft, ComplexScratch};
use crate::{bail, Real, Result};

/// The analytic signal settled for one trace length, applied to any
/// number of traces.
pub struct EnvelopePlan {
    fft: ComplexFft,
    hilbert: bool,
}

impl EnvelopePlan {
    /// For traces of `n1` samples: the envelope, or with `hilbert` the
    /// quadrature trace. Refuses a trace of fewer than two samples, as the
    /// C tool does.
    pub fn new(n1: usize, hilbert: bool) -> Result<EnvelopePlan> {
        if n1 < 2 {
            bail!("axis 1 needs at least two samples for an analytic signal");
        }
        Ok(EnvelopePlan { fft: ComplexFft::new(n1), hilbert })
    }

    fn trace<T: Real>(&self, t: &mut [T], w: &mut ComplexScratch) {
        let n = self.fft.len();
        for (c, &x) in w.data.iter_mut().zip(t.iter()) {
            *c = Complex::new(x.as_(), 0.0);
        }
        self.fft.forward(w);
        // the analytic weights: keep bin 0 (and the Nyquist bin of an even
        // length), double 0 < k < n/2, zero the rest
        for (k, c) in w.data.iter_mut().enumerate().skip(1) {
            if 2 * k < n {
                *c *= 2.0;
            } else if 2 * k > n {
                *c = Complex::new(0.0, 0.0);
            }
        }
        self.fft.inverse(w);
        let s = 1.0 / n as f64;
        for (v, c) in t.iter_mut().zip(&w.data) {
            let (re, im) = (c.re * s, c.im * s);
            *v = T::of_f64(if self.hilbert { im } else { (re * re + im * im).sqrt() });
        }
    }

    /// Every trace of `data` (a whole number of `n1`-sample traces, axis 1
    /// fastest) replaced in place, traces in parallel. Each trace is
    /// computed alone, so the result does not depend on the threads.
    pub fn apply<T: Real>(&self, data: &mut [T]) -> Result<()> {
        let n1 = self.fft.len();
        if !data.len().is_multiple_of(n1) {
            bail!("{} samples are not a whole number of traces of {n1}", data.len());
        }
        data.par_chunks_mut(n1).for_each_init(|| self.fft.scratch(), |w, t| self.trace(t, w));
        Ok(())
    }
}

/// The envelope (or with `hilbert` the quadrature) of every `n1`-sample
/// trace of `data`, in place.
pub fn envelope<T: Real>(data: &mut [T], n1: usize, hilbert: bool) -> Result<()> {
    EnvelopePlan::new(n1, hilbert)?.apply(data)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::f64::consts::PI;

    #[test]
    fn a_cosine_of_whole_cycles_has_envelope_one_and_quadrature_the_sine() {
        for n in [8usize, 9, 64, 63] {
            let cycles = 2.0;
            let x: Vec<f64> = (0..n).map(|i| (2.0 * PI * cycles * i as f64 / n as f64).cos()).collect();
            let mut e = x.clone();
            envelope(&mut e, n, false).unwrap();
            assert!(e.iter().all(|v| (v - 1.0).abs() < 1e-12), "n={n}: {e:?}");
            let mut h = x.clone();
            envelope(&mut h, n, true).unwrap();
            for (i, v) in h.iter().enumerate() {
                let want = (2.0 * PI * cycles * i as f64 / n as f64).sin();
                assert!((v - want).abs() < 1e-12, "n={n} i={i}: {v} vs {want}");
            }
        }
    }

    #[test]
    fn float_traces_are_transformed_alone() {
        let n = 16;
        let one: Vec<f32> = (0..n).map(|i| ((i * 7 % 5) as f32) - 2.0).collect();
        let mut two = [one.clone(), one.iter().map(|v| v * 3.0).collect()].concat();
        let mut single = one.clone();
        envelope(&mut single, n, false).unwrap();
        envelope(&mut two, n, false).unwrap();
        assert_eq!(&two[..n], &single[..]);
        for (a, b) in two[n..].iter().zip(&single) {
            assert!((a - 3.0 * b).abs() < 1e-5);
        }
    }

    #[test]
    fn short_traces_are_refused() {
        let Err(e) = EnvelopePlan::new(1, false) else { panic!("a one-sample trace should be refused") };
        assert!(e.to_string().contains("at least two samples"), "{e}");
        let mut v = vec![0.0f32; 5];
        assert!(envelope(&mut v, 2, false).is_err(), "5 samples are not whole traces of 2");
    }
}

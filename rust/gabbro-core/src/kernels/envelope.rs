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
use crate::{Real, Result, bail};

/// Which part of the analytic signal `x + i H(x)` a trace becomes.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Output {
    /// Its modulus `|x + i H(x)|`, the instantaneous amplitude.
    Envelope,
    /// Its imaginary part `H(x)`, the trace turned ninety degrees.
    Quadrature,
}

/// The analytic signal settled for one trace length, applied to any
/// number of traces.
pub struct EnvelopePlan {
    fft: ComplexFft,
    output: Output,
}

impl EnvelopePlan {
    /// For traces of `n1` samples, writing `output`. A one-sample trace is its own analytic signal
    /// (envelope `|x|`, quadrature 0), where the C tool refused it; only an
    /// empty axis is refused.
    pub fn new(n1: usize, output: Output) -> Result<EnvelopePlan> {
        if n1 == 0 {
            bail!("axis 1 is empty, so there is no trace to transform");
        }
        Ok(EnvelopePlan {
            fft: ComplexFft::new(n1),
            output,
        })
    }

    fn trace<T: Real>(&self, t: &mut [T], w: &mut ComplexScratch) {
        analytic(&self.fft, w, t);
        let s = 1.0 / self.fft.len() as f64;
        for (v, c) in t.iter_mut().zip(&w.data) {
            *v = T::of_f64(match self.output {
                // hypot, so a double sample above about 1e154 doesn't overflow
                // on the way to its modulus (float samples never could, squared
                // in f64 as C squares them)
                Output::Envelope => (c * s).norm(),
                Output::Quadrature => c.im * s,
            });
        }
    }

    /// Every trace of `data` (a whole number of `n1`-sample traces, axis 1
    /// fastest) replaced in place, traces in parallel. Each trace is
    /// computed alone, so the result does not depend on the threads.
    pub fn apply<T: Real>(&self, data: &mut [T]) -> Result<()> {
        let n1 = self.fft.len();
        if !data.len().is_multiple_of(n1) {
            bail!(
                "{} samples are not a whole number of traces of {n1}",
                data.len()
            );
        }
        data.par_chunks_exact_mut(n1)
            .for_each_init(|| self.fft.scratch(), |w, t| self.trace(t, w));
        Ok(())
    }
}

/// The analytic signal of the trace `t` in `w.data`, times the length
/// (the inverse is unscaled): bin 0 (and the Nyquist bin n/2 of an even
/// length) kept, the positive frequencies doubled, the negative ones
/// zeroed. `fft` is of the trace's length.
fn analytic<T: Real>(fft: &ComplexFft, w: &mut ComplexScratch, t: &[T]) {
    let n = fft.len();
    assert_eq!(t.len(), n, "a trace of another length than its fft");
    for (c, &x) in w.data.iter_mut().zip(t) {
        *c = Complex::new(x.as_(), 0.0);
    }
    fft.forward(w);
    w.data[1..n.div_ceil(2)].iter_mut().for_each(|c| *c *= 2.0);
    w.data[n / 2 + 1..].fill(Complex::new(0.0, 0.0));
    fft.inverse(w);
}

/// The envelope of the trace `t` into `env`, in double: the modulus of
/// its analytic signal.
///
/// # Panics
///
/// If `t` is not of the fft's length, or `env` not of the trace's.
pub fn envelope_into<T: Real>(fft: &ComplexFft, w: &mut ComplexScratch, t: &[T], env: &mut [f64]) {
    assert_eq!(
        env.len(),
        t.len(),
        "an envelope of another length than its trace"
    );
    analytic(fft, w, t);
    let s = 1.0 / fft.len() as f64;
    for (e, c) in env.iter_mut().zip(&w.data) {
        *e = (c * s).norm();
    }
}

/// Every `n1`-sample trace of `data` replaced by `output` of its analytic
/// signal, in place.
pub fn envelope<T: Real>(data: &mut [T], n1: usize, output: Output) -> Result<()> {
    EnvelopePlan::new(n1, output)?.apply(data)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::f64::consts::PI;

    #[test]
    fn a_cosine_of_whole_cycles_has_envelope_one_and_quadrature_the_sine() {
        for n in [8usize, 9, 64, 63] {
            let cycles = 2.0;
            let x: Vec<f64> = (0..n)
                .map(|i| (2.0 * PI * cycles * i as f64 / n as f64).cos())
                .collect();
            let mut e = x.clone();
            envelope(&mut e, n, Output::Envelope).unwrap();
            assert!(e.iter().all(|v| (v - 1.0).abs() < 1e-12), "n={n}: {e:?}");
            let mut h = x.clone();
            envelope(&mut h, n, Output::Quadrature).unwrap();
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
        envelope(&mut single, n, Output::Envelope).unwrap();
        envelope(&mut two, n, Output::Envelope).unwrap();
        assert_eq!(&two[..n], &single[..]);
        for (a, b) in two[n..].iter().zip(&single) {
            assert!((a - 3.0 * b).abs() < 1e-5);
        }
    }

    #[test]
    fn a_one_sample_trace_is_its_own_analytic_signal() {
        let mut e = vec![-3.0f64, 0.5, 2.0];
        envelope(&mut e, 1, Output::Envelope).unwrap();
        assert_eq!(e, vec![3.0, 0.5, 2.0]);
        let mut h = vec![-3.0f64, 0.5, 2.0];
        envelope(&mut h, 1, Output::Quadrature).unwrap();
        assert_eq!(h, vec![0.0, 0.0, 0.0]);
    }

    #[test]
    fn an_empty_axis_and_partial_traces_are_refused() {
        let Err(e) = EnvelopePlan::new(0, Output::Envelope) else {
            panic!("an empty axis should be refused")
        };
        assert!(e.to_string().contains("axis 1 is empty"), "{e}");
        let mut v = vec![0.0f32; 5];
        assert!(
            envelope(&mut v, 2, Output::Envelope).is_err(),
            "5 samples are not whole traces of 2"
        );
    }

    #[test]
    fn a_huge_trace_has_a_finite_envelope() {
        let n = 8;
        let x: Vec<f64> = (0..n)
            .map(|i| 1e300 * (2.0 * PI * i as f64 / 4.0).cos())
            .collect();
        let mut e = x.clone();
        envelope(&mut e, n, Output::Envelope).unwrap();
        assert!(
            e.iter()
                .all(|v| v.is_finite() && (v / 1e300 - 1.0).abs() < 1e-12),
            "{e:?}"
        );
    }

    #[test]
    #[should_panic(expected = "its fft")]
    fn a_trace_shorter_than_its_fft_is_a_bug() {
        let fft = ComplexFft::new(8);
        let mut w = fft.scratch();
        let mut env = vec![0.0; 7];
        envelope_into(&fft, &mut w, &[1.0f64; 7], &mut env);
    }
}

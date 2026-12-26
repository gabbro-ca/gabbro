// pwd: plane-wave destruction, the residual a local plane wave cannot
// leave.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/pwd/main.c.

use rayon::prelude::*;

use crate::kernels::plane::{resid, Slope, SlopeTrace};
use crate::Real;

/// The destructor over panels of `n1` samples (at least 3) by `n2` traces
/// (at least 2), along `slope`.
#[derive(Debug, Clone, PartialEq)]
pub struct Pwd {
    pub n1: usize,
    pub n2: usize,
    pub slope: Slope,
}

impl Pwd {
    /// The residual of each trace of `x` against the one before it, at
    /// every sample, into the place of the left one in `out`; the last
    /// trace of each panel has no right neighbour and is zero. The sums are
    /// double for either type, and a float output takes each value
    /// narrowed once.
    pub fn apply<T: Real, U: Real>(&self, x: &[T], out: &mut [U]) {
        let (n1, n2) = (self.n1, self.n2);
        debug_assert_eq!(x.len() % (n1 * n2), 0, "whole panels");
        out.par_chunks_mut(n1).enumerate().for_each(|(t, o)| {
            if t % n2 == n2 - 1 {
                o.fill(U::zero());
                return;
            }
            // not the panel's last trace, so the one after it is there; a
            // loop for each kind of slope keeps the match out of the samples
            let (left, right) = x[t * n1..][..2 * n1].split_at(n1);
            match self.slope.trace(t * n1, n1) {
                SlopeTrace::Const(p) => {
                    for (i, oi) in o.iter_mut().enumerate() {
                        *oi = U::of_f64(resid(left, right, i, p));
                    }
                }
                SlopeTrace::Field(row) => {
                    for (i, (oi, &s)) in o.iter_mut().zip(row).enumerate() {
                        *oi = U::of_f64(resid(left, right, i, s));
                    }
                }
            }
        });
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_ramp_at_its_own_slope_is_destroyed_and_the_last_trace_is_zero() {
        let (n1, n2) = (6, 3);
        let x: Vec<f32> = (0..2 * n2).flat_map(|j| (0..n1).map(move |i| i as f32 - 0.5 * (j % n2) as f32)).collect();
        let k = Pwd { n1, n2, slope: Slope::Const(0.5) };
        let mut out = vec![1.0f32; x.len()];
        k.apply(&x, &mut out);
        assert!(out.iter().all(|v| v.abs() < 1e-6), "{out:?}");
    }

    #[test]
    fn a_field_reads_its_own_sample_and_a_double_output_keeps_double() {
        let (n1, n2) = (5, 2);
        let x: Vec<f64> = (0..n2).flat_map(|j| (0..n1).map(move |i| (i * i) as f64 + j as f64)).collect();
        let field: Vec<f64> = (0..n1 * n2).map(|k| 0.1 * k as f64).collect();
        let k = Pwd { n1, n2, slope: Slope::Field(field.clone()) };
        let mut out = vec![0.0f64; x.len()];
        k.apply(&x, &mut out);
        for i in 0..n1 {
            assert_eq!(out[i], resid(&x[..n1], &x[n1..2 * n1], i, field[i]));
            assert_eq!(out[n1 + i], 0.0);
        }
    }
}

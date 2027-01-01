// pwd: plane-wave destruction, the residual a local plane wave cannot
// leave.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/pwd/main.c.

use rayon::prelude::*;

use crate::Real;
use crate::kernels::plane::{Slope, SlopeTrace, resid};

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
    ///
    /// # Panics
    ///
    /// If `x` holds a partial panel, or `out` is not of its length.
    pub fn apply<T: Real, U: Real>(&self, x: &[T], out: &mut [U]) {
        let (n1, n2) = (self.n1, self.n2);
        assert!(x.len().is_multiple_of(n1 * n2), "a partial panel");
        assert_eq!(
            out.len(),
            x.len(),
            "an output of another length than the input"
        );
        out.par_chunks_exact_mut(n1).enumerate().for_each(|(t, o)| {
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
    use crate::lanes::testing::{digest, noise};

    #[test]
    fn a_ramp_at_its_own_slope_is_destroyed_and_the_last_trace_is_zero() {
        let (n1, n2) = (6, 3);
        let x: Vec<f32> = (0..2 * n2)
            .flat_map(|j| (0..n1).map(move |i| i as f32 - 0.5 * (j % n2) as f32))
            .collect();
        let k = Pwd {
            n1,
            n2,
            slope: Slope::Const(0.5),
        };
        let mut out = vec![1.0f32; x.len()];
        k.apply(&x, &mut out);
        assert!(out.iter().all(|v| v.abs() < 1e-6), "{out:?}");
    }

    #[test]
    fn a_field_reads_its_own_sample_and_a_double_output_keeps_double() {
        let (n1, n2) = (5, 2);
        let x: Vec<f64> = (0..n2)
            .flat_map(|j| (0..n1).map(move |i| (i * i) as f64 + j as f64))
            .collect();
        let field: Vec<f64> = (0..n1 * n2).map(|k| 0.1 * k as f64).collect();
        let k = Pwd {
            n1,
            n2,
            slope: Slope::Field(field.clone()),
        };
        let mut out = vec![0.0f64; x.len()];
        k.apply(&x, &mut out);
        for i in 0..n1 {
            assert_eq!(out[i], resid(&x[..n1], &x[n1..2 * n1], i, field[i]));
            assert_eq!(out[n1 + i], 0.0);
        }
    }

    #[test]
    fn the_output_bytes_are_pinned() {
        // the kernel adds, multiplies, divides and takes a square root, each
        // rounded as IEEE 754 defines it and none fused, so its bytes are
        // the same on every cpu. the digests are the bytes the kernel wrote
        // before its traces were walked as slices (#698), taken on macOS
        // arm64 and held on every ci leg: the least panel the tool takes
        // (3 samples by 2 traces) and a volume of three panels, float and
        // double. a nan the kernel makes has the cpu's bits (the one NaN is
        // the output stage's, not the kernel's), so no output may hold one.
        // the slopes: one inside a sample, one that puts every tap off the
        // trace, and a field
        let mut got = Vec::new();
        for (n1, n2, np) in [(3, 2, 2), (41, 6, 3)] {
            let x = noise(n1 * n2 * np, 31);
            let xf: Vec<f32> = x.iter().map(|&v| v as f32).collect();
            let field: Vec<f64> = noise(x.len(), 32).iter().map(|&v| 1.75 * v).collect();
            for slope in [
                Slope::Const(0.35),
                Slope::Const(-((n1 - 1) as f64)),
                Slope::Field(field),
            ] {
                let k = Pwd { n1, n2, slope };
                let (mut d, mut f) = (vec![0.0f64; x.len()], vec![0.0f32; x.len()]);
                k.apply(&x, &mut d);
                k.apply(&xf, &mut f);
                assert!(
                    d.iter().all(|v| v.is_finite()) && f.iter().all(|v| v.is_finite()),
                    "{n1} by {n2}: {:?}",
                    k.slope
                );
                got.extend([digest(&d), digest(&f)]);
            }
        }
        let want: [u64; 12] = [
            0x1743b27c72504d13,
            0xa24575a7678a9164,
            0xfaa6fc45df38cb7d,
            0x916d04c6785d29d1,
            0x7acd41136d524e02,
            0x6a7c3cb70e2818cc,
            0x1dc83a3df2dc0b93,
            0x385a5739f2084c07,
            0x3d2726a51d831fa2,
            0x1eca6157fa1387fa,
            0x90e1a29dd96a987a,
            0x13d9288394c13c9a,
        ];
        assert_eq!(got, want, "{got:#x?}");
    }
}

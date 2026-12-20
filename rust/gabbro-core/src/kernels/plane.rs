// plane: the plane-wave read of a trace that pwd and pwsmooth share, the
// three-point all-pass shift of Fomel (2002) and its destructor.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/pwd/plane.h (pw_coef, pw_tap, pw_norm,
// pw_resid).

//! A slope s, in time samples per trace, splits into the whole sample n
//! nearest it and a fraction f = s - n, |f| <= 1/2. Z^n is a whole-sample
//! shift and Z^f the ratio B_f(Z) / B_f(1/Z), with the three weights
//! B_f(Z) = b_-1 / Z + b_0 + b_1 Z. A sample off either end of a trace is
//! read on the quadratic through the three samples at that end. All
//! arithmetic is double, whatever the samples' type, in the C header's
//! order.

use crate::Real;

/// The slope of every sample of a cube, in time samples per trace: one
/// for all of them (`--p`), or one a sample (`--dip`), widened to double.
#[derive(Debug, Clone, PartialEq)]
pub enum Slope {
    Const(f64),
    Field(Vec<f64>),
}

impl Slope {
    /// The slope at sample `k` of the cube.
    pub fn at(&self, k: usize) -> f64 {
        match self {
            Slope::Const(p) => *p,
            Slope::Field(v) => v[k],
        }
    }
}

/// The weights b_-1, b_0, b_1 of B_f at the fraction `f`.
pub fn coef(f: f64) -> [f64; 3] {
    [(1.0 - f) * (2.0 - f) / 12.0, (2.0 - f) * (2.0 + f) / 6.0, (1.0 + f) * (2.0 + f) / 12.0]
}

/// Sample `m` of the trace of `n1` (at least 3) that starts at sample `at`
/// of `x`, widened; off either end, the quadratic through the three
/// samples at that end.
pub fn tap<T: Real>(x: &[T], at: usize, n1: usize, m: i64) -> f64 {
    let v = |k: usize| -> f64 { x[k].as_() };
    if m >= 0 && m < n1 as i64 {
        return v(at + m as usize);
    }
    let (u, a, b, c) = if m < 0 {
        (m as f64, v(at), v(at + 1), v(at + 2))
    } else {
        let e = at + n1 - 1;
        ((n1 as i64 - 1 - m) as f64, v(e), v(e - 1), v(e - 2))
    };
    0.5 * (u - 1.0) * (u - 2.0) * a - u * (u - 2.0) * b + 0.5 * u * (u - 1.0) * c
}

/// N(f) = sqrt(1 - f^2/12 + f^4/12): the destructor's residual divided by
/// it passes white noise with one power at every slope.
pub fn norm(f: f64) -> f64 {
    let f2 = f * f;
    (1.0 - f2 / 12.0 + f2 * f2 / 12.0).sqrt()
}

/// The destructor's residual at sample `i` of the pair whose left trace
/// starts at sample `left` of `x` and right trace at `right`, for the
/// slope `s`: [B_f(1/Z) right - B_f(Z) Z^n left] / N(f), the sum over k =
/// -1, 0, 1 of b_k (right(i+k) - left(i-n-k)), divided by N(f).
pub fn resid<T: Real>(x: &[T], left: usize, right: usize, n1: usize, i: usize, s: f64) -> f64 {
    let fl = (s + 0.5).floor();
    let f = s - fl;
    let n = fl as i64;
    let b = coef(f);
    let mut d = [0.0; 3];
    for (k, d) in (-1i64..=1).zip(d.iter_mut()) {
        *d = tap(x, right, n1, i as i64 + k) - tap(x, left, n1, i as i64 - n - k);
    }
    let rho = b[0] * d[0] + b[1] * d[1] + b[2] * d[2];
    rho / norm(f)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_weights_sum_to_one_and_match_a_whole_shift() {
        for f in [-0.5, -0.2, 0.0, 0.3, 0.5] {
            let b = coef(f);
            assert!((b[0] + b[1] + b[2] - 1.0).abs() < 1e-15);
        }
        assert_eq!(coef(0.0), [1.0 / 6.0, 4.0 / 6.0, 1.0 / 6.0]);
    }

    #[test]
    fn a_quadratic_reads_exactly_off_either_end() {
        let x: Vec<f64> = (0..5).map(|i| (i * i) as f64 - 2.0 * i as f64).collect();
        for m in -3i64..8 {
            let want = (m * m - 2 * m) as f64;
            assert!((tap(&x, 0, 5, m) - want).abs() < 1e-12, "m={m}");
        }
    }

    #[test]
    fn a_ramp_leaves_its_slope_error_over_the_norm() {
        // two traces of the ramp i - 0.6 j: the residual at s is (s - 0.6) / N(f)
        let n1 = 12;
        let x: Vec<f32> = (0..2).flat_map(|j| (0..n1).map(move |i| i as f32 - 0.6 * j as f32)).collect();
        for s in [0.25, 0.6, -0.4, 1.3] {
            let f = s - (s + 0.5f64).floor();
            for i in 0..n1 {
                let r = resid(&x, 0, n1, n1, i, s);
                assert!((r - (s - 0.6) / norm(f)).abs() < 1e-6, "s={s} i={i} r={r}");
            }
        }
    }
}

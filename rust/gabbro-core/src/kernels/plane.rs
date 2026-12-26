// plane: the plane-wave read of a trace that pwd and pwsmooth share, the
// three-point all-pass shift of Fomel (2002) and its destructor.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/pwd/plane.h (pw_coef, pw_tap, pw_norm,
// pw_resid, pw_move) and of the planned move of tools/pwsmooth/main.c
// (pw_plan, pw_apply).

//! A slope s, in time samples per trace, splits into the whole sample n
//! nearest it and a fraction f = s - n, |f| <= 1/2. Z^n is a whole-sample
//! shift and Z^f the ratio B_f(Z) / B_f(1/Z), with the three weights
//! B_f(Z) = b_-1 / Z + b_0 + b_1 Z. A sample off either end of a trace is
//! read on the quadratic through the three samples at that end. pwd
//! destroys with the implicit form of the shift, both traces filtered;
//! pwsmooth moves a trace with the explicit form, a tridiagonal solve.
//! All arithmetic is double, whatever the samples' type, in the C
//! header's order.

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
    [
        (1.0 - f) * (2.0 - f) / 12.0,
        (2.0 - f) * (2.0 + f) / 6.0,
        (1.0 + f) * (2.0 + f) / 12.0,
    ]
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

/// [`resid`] and its derivative in the slope `s`, for dip's Gauss-Newton
/// step: the weights' derivatives in f, (2f - 3)/12, -f/3 and (2f + 3)/12,
/// and N(f)'s, (f^3/3 - f/6)/(2 N(f)), as pw_coef and pw_norm give them.
pub fn resid_d<T: Real>(
    x: &[T],
    left: usize,
    right: usize,
    n1: usize,
    i: usize,
    s: f64,
) -> (f64, f64) {
    let fl = (s + 0.5).floor();
    let f = s - fl;
    let n = fl as i64;
    let b = coef(f);
    let db = [(2.0 * f - 3.0) / 12.0, -f / 3.0, (2.0 * f + 3.0) / 12.0];
    let mut d = [0.0; 3];
    for (k, d) in (-1i64..=1).zip(d.iter_mut()) {
        *d = tap(x, right, n1, i as i64 + k) - tap(x, left, n1, i as i64 - n - k);
    }
    let rho = b[0] * d[0] + b[1] * d[1] + b[2] * d[2];
    let nn = norm(f);
    let f2 = f * f;
    let dn = (f2 * f / 3.0 - f / 6.0) / (2.0 * nn);
    let dr = (db[0] * d[0] + db[1] * d[1] + db[2] * d[2] - rho * dn / nn) / nn;
    (rho / nn, dr)
}

/// The first and last rows of a move, which would reach past the trace:
/// x at c - f, the three-point Lagrange weights at u = -f on the samples
/// `xm`, `x0` and `xp` at c-1, c and c+1.
fn lagrange(f: f64, xm: f64, x0: f64, xp: f64) -> f64 {
    0.5 * f * (f + 1.0) * xm + (1.0 - f) * (1.0 + f) * x0 + 0.5 * f * (f - 1.0) * xp
}

/// The trace `x` of n1 (at least 3) moved along the slopes `sig`, one a
/// sample, into `y`: y(i) reads x at i - sig(i), by the explicit form of
/// the shift, the tridiagonal system sum over k of b_k(f_i) y(i+k) = sum
/// over k of b_k(f_i) x(i-n_i-k), n_i the whole sample nearest sig(i) and
/// f_i the rest, its first and last rows the three-point Lagrange read,
/// solved by the Thomas algorithm. `wk` is work of 4 n1.
pub fn move_trace(x: &[f64], sig: &[f64], y: &mut [f64], wk: &mut [f64]) {
    let n1 = x.len();
    let (lo, rest) = wk[..4 * n1].split_at_mut(n1);
    let (di, rest) = rest.split_at_mut(n1);
    let (up, rh) = rest.split_at_mut(n1);
    for i in 0..n1 {
        let nf = (sig[i] + 0.5).floor();
        let f = sig[i] - nf;
        let c = i as i64 - nf as i64;
        let (xm, x0, xp) = (tap(x, 0, n1, c - 1), tap(x, 0, n1, c), tap(x, 0, n1, c + 1));
        if i == 0 || i == n1 - 1 {
            (lo[i], di[i], up[i]) = (0.0, 1.0, 0.0);
            rh[i] = lagrange(f, xm, x0, xp);
            continue;
        }
        let b = coef(f);
        (lo[i], di[i], up[i]) = (b[0], b[1], b[2]);
        rh[i] = b[0] * xp + b[1] * x0 + b[2] * xm;
    }
    up[0] /= di[0];
    rh[0] /= di[0];
    for i in 1..n1 {
        let p = di[i] - lo[i] * up[i - 1];
        up[i] /= p;
        rh[i] = (rh[i] - lo[i] * rh[i - 1]) / p;
    }
    y[n1 - 1] = rh[n1 - 1];
    for i in (0..n1 - 1).rev() {
        y[i] = rh[i] - up[i] * y[i + 1];
    }
}

/// The move of `move_trace` for one slope at every sample, as a constant
/// --p gives: the rows of the system and their elimination depend on the
/// slope alone, so they are made once, and each trace then pays only its
/// right-hand side and the two sweeps. The operations are move_trace's,
/// in its order, so a trace is moved to the same bits.
#[derive(Debug, Clone, PartialEq)]
pub struct Plan {
    lo: Vec<f64>,
    up: Vec<f64>,
    piv: Vec<f64>,
    nf: f64,
    f: f64,
    b: [f64; 3],
}

impl Plan {
    /// The plan of the slope `s` on traces of `n1` (at least 3).
    pub fn new(s: f64, n1: usize) -> Plan {
        let nf = (s + 0.5).floor();
        let f = s - nf;
        let b = coef(f);
        let edge = |i: usize| i == 0 || i == n1 - 1;
        let lo: Vec<f64> = (0..n1).map(|i| if edge(i) { 0.0 } else { b[0] }).collect();
        let mut piv: Vec<f64> = (0..n1).map(|i| if edge(i) { 1.0 } else { b[1] }).collect();
        let mut up: Vec<f64> = (0..n1).map(|i| if edge(i) { 0.0 } else { b[2] }).collect();
        up[0] /= piv[0];
        for i in 1..n1 {
            let p = piv[i] - lo[i] * up[i - 1];
            up[i] /= p;
            piv[i] = p;
        }
        Plan {
            lo,
            up,
            piv,
            nf,
            f,
            b,
        }
    }

    /// The trace `x` moved into `y`; `rh` is work of n1.
    pub fn apply(&self, x: &[f64], y: &mut [f64], rh: &mut [f64]) {
        let n1 = x.len();
        let [b0, b1, b2] = self.b;
        for (i, r) in rh[..n1].iter_mut().enumerate() {
            let c = i as i64 - self.nf as i64;
            let (xm, x0, xp) = (tap(x, 0, n1, c - 1), tap(x, 0, n1, c), tap(x, 0, n1, c + 1));
            *r = if i == 0 || i == n1 - 1 {
                lagrange(self.f, xm, x0, xp)
            } else {
                b0 * xp + b1 * x0 + b2 * xm
            };
        }
        rh[0] /= self.piv[0];
        let mut pr = rh[0];
        for ((r, &lo), &piv) in rh[1..n1]
            .iter_mut()
            .zip(&self.lo[1..n1])
            .zip(&self.piv[1..n1])
        {
            pr = (*r - lo * pr) / piv;
            *r = pr;
        }
        y[n1 - 1] = pr;
        for i in (0..n1 - 1).rev() {
            pr = rh[i] - self.up[i] * pr;
            y[i] = pr;
        }
    }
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
        let x: Vec<f32> = (0..2)
            .flat_map(|j| (0..n1).map(move |i| i as f32 - 0.6 * j as f32))
            .collect();
        for s in [0.25, 0.6, -0.4, 1.3] {
            let f = s - (s + 0.5f64).floor();
            for i in 0..n1 {
                let r = resid(&x, 0, n1, n1, i, s);
                assert!((r - (s - 0.6) / norm(f)).abs() < 1e-6, "s={s} i={i} r={r}");
            }
        }
    }

    #[test]
    fn a_move_reads_a_quadratic_at_its_slope_and_a_plan_gives_the_same_bits() {
        // y(i) = x(i - s): the move of a quadratic is that quadratic shifted
        let n1 = 16;
        let x: Vec<f64> = (0..n1)
            .map(|i| 0.01 * (i * i) as f64 + 0.3 * i as f64)
            .collect();
        let mut wk = vec![0.0; 4 * n1];
        let mut rh = vec![0.0; n1];
        for s in [0.0, 0.3, -0.5, 0.5, 1.2, -2.75] {
            let sig = vec![s; n1];
            let mut y = vec![0.0; n1];
            move_trace(&x, &sig, &mut y, &mut wk);
            for (i, yi) in y.iter().enumerate() {
                let u = i as f64 - s;
                assert!((yi - (0.01 * u * u + 0.3 * u)).abs() < 1e-9, "s={s} i={i}");
            }
            let mut z = vec![0.0; n1];
            Plan::new(s, n1).apply(&x, &mut z, &mut rh);
            assert_eq!(y, z, "s={s}");
        }
    }
}

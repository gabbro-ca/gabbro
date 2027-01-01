// slant: the slant stack of a gather to the tau-p domain, and its exact
// adjoint back to offset.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/slant/main.c; a float gather's lines are
// summed in double, where C sums them into float.

//! A line t = tau + p x crosses trace x at i + p x / d1 samples from
//! sample i; the value there is shared between the two samples around
//! it by linear weights, and a trace is zero past either end, the sample
//! just beyond each end included, so a line that leaves a trace less
//! than one sample outside still takes the end sample by its weight.
//! Every product and sum is a separate rounding, as the C tool keeps
//! them (no multiply and add fused). The lines are summed in double
//! whatever the type, a gather's panel at a time, and each sum is
//! rounded to the type once, so a float panel is the double one
//! narrowed.

use multiversion::multiversion;

use crate::{Positive, Real};

/// Whether the line from sample `i`, shifted by `sh` samples, crosses
/// the trace less than one sample outside it: -1 < i + sh < n1.
fn near_trace(i: i64, sh: f64, n1: i64) -> bool {
    let q = i as f64 + sh;
    q > -1.0 && q < n1 as f64
}

/// The samples i, from the first up to the second, that a line of shift
/// `sh` crosses near a trace of `n1` samples: one run, since i + sh
/// grows with i, found from a guess that the test itself moves to the
/// run's edges. The stack and its adjoint both ask here.
pub fn reach(sh: f64, n1: usize) -> (usize, usize) {
    let (n, nf) = (n1 as i64, n1 as f64);
    // the guess: the edge truncated, zero when it is not past zero (nan
    // included), n1 when it is not before n1
    let guess = |v: f64| {
        if v > 0.0 {
            if v < nf { v as i64 } else { n }
        } else {
            0
        }
    };
    let (mut i0, mut i1) = (guess(-1.0 - sh), guess(nf - sh));
    while i0 > 0 && near_trace(i0 - 1, sh, n) {
        i0 -= 1;
    }
    while i0 < n && !near_trace(i0, sh, n) {
        i0 += 1;
    }
    i1 = i1.max(i0);
    while i1 < n && near_trace(i1, sh, n) {
        i1 += 1;
    }
    while i1 > i0 && !near_trace(i1 - 1, sh, n) {
        i1 -= 1;
    }
    (i0 as usize, i1 as usize)
}

/// Where a line crosses at `q` samples: the sample at or before it,
/// from -1 to n1 - 1, as an index into a trace with a zero ahead of it
/// (0 to n1), and the fraction past it.
fn crossing(q: f64) -> (usize, f64) {
    let m = if q < 0.0 { -1 } else { q as i64 };
    ((m + 1) as usize, q - m as f64)
}

/// The slant stack of one gather: `d` holds a trace of `n1` samples for
/// each offset of `x`, and `out` (a trace for each slope of `p`, written
/// over) takes at sample i of slope k the sum over the traces of each one
/// read at i + p_k x_j / d1 samples.
///
/// # Panics
///
/// If `d` is not a trace for each offset, or `out` a trace for each slope.
#[multiversion(targets = "simd")]
pub fn forward<T: Real>(d: &[T], x: &[f64], p: &[f64], n1: usize, d1: Positive, out: &mut [T]) {
    forward_plain(d, x, p, n1, d1, out)
}

/// The body of [`forward`]: called outside it, as its test does, it is
/// compiled for the baseline target, with no FMA on x86-64.
#[inline(always)]
fn forward_plain<T: Real>(d: &[T], x: &[f64], p: &[f64], n1: usize, d1: Positive, out: &mut [T]) {
    assert_eq!(
        d.len(),
        x.len() * n1,
        "a gather of another count of traces than offsets"
    );
    assert_eq!(
        out.len(),
        p.len() * n1,
        "a panel of another count of traces than slopes"
    );
    let d1 = d1.get();
    let w = n1 + 2;
    // each trace in double with a zero at each end
    let mut pad = vec![0.0f64; x.len() * w];
    for (tr, src) in pad.chunks_exact_mut(w).zip(d.chunks_exact(n1)) {
        for (a, b) in tr[1..=n1].iter_mut().zip(src) {
            *a = b.as_();
        }
    }
    // one slope's sums in double
    let mut acc = vec![0.0f64; n1];
    for (dst, &pk) in out.chunks_exact_mut(n1).zip(p) {
        acc.fill(0.0);
        for (tr, &xj) in pad.chunks_exact(w).zip(x) {
            let sh = pk * xj / d1;
            let (lo, hi) = reach(sh, n1);
            for (i, a) in acc.iter_mut().enumerate().take(hi).skip(lo) {
                let (m, f) = crossing(i as f64 + sh);
                *a += (1.0 - f) * tr[m] + f * tr[m + 1];
            }
        }
        for (o, &a) in dst.iter_mut().zip(&acc) {
            *o = T::of_f64(a);
        }
    }
}

/// The adjoint of [`forward`]: `m` holds a trace of `n1` samples for
/// each slope of `p`, and `out` gets a trace for each offset of `x`,
/// each panel value spread back along its line to the two samples
/// around it by the weights the stack reads with.
///
/// # Panics
///
/// If `m` is not a trace for each slope, or `out` a trace for each offset.
pub fn adjoint<T: Real>(m: &[T], p: &[f64], x: &[f64], n1: usize, d1: Positive, out: &mut [T]) {
    assert_eq!(
        m.len(),
        p.len() * n1,
        "a panel of another count of traces than slopes"
    );
    assert_eq!(
        out.len(),
        x.len() * n1,
        "a gather of another count of traces than offsets"
    );
    let d1 = d1.get();
    let w = n1 + 2;
    // each output trace in double with a sample beyond each end, dropped
    // after
    let mut acc = vec![0.0f64; x.len() * w];
    for (src, &pk) in m.chunks_exact(n1).zip(p) {
        for (dst, &xj) in acc.chunks_exact_mut(w).zip(x) {
            let sh = pk * xj / d1;
            let (lo, hi) = reach(sh, n1);
            for (i, s) in src.iter().enumerate().take(hi).skip(lo) {
                let (k, f) = crossing(i as f64 + sh);
                let v: f64 = s.as_();
                dst[k] += (1.0 - f) * v;
                dst[k + 1] += f * v;
            }
        }
    }
    for (o, a) in out.chunks_exact_mut(n1).zip(acc.chunks_exact(w)) {
        for (o, &a) in o.iter_mut().zip(&a[1..=n1]) {
            *o = T::of_f64(a);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::positive::pos;

    #[test]
    fn a_line_reaches_a_sample_past_either_end() {
        assert_eq!(reach(0.0, 5), (0, 5));
        // shifted by 2: i + 2 < 5 holds for i < 3
        assert_eq!(reach(2.0, 5), (0, 3));
        // shifted by 2.5: i + 2.5 < 5 for i < 2.5, so up to 3 (i = 2 at 4.5)
        assert_eq!(reach(2.5, 5), (0, 3));
        // shifted back by 1.5: i - 1.5 > -1 for i > 0.5
        assert_eq!(reach(-1.5, 5), (1, 5));
        // exactly one sample out is no crossing
        assert_eq!(reach(-1.0, 5), (1, 5));
        assert_eq!(reach(5.0, 5), (5, 5));
        assert_eq!(reach(f64::INFINITY, 5).0, reach(f64::INFINITY, 5).1);
        assert_eq!(reach(f64::NEG_INFINITY, 5).0, reach(f64::NEG_INFINITY, 5).1);
    }

    #[test]
    fn a_linear_event_stacks_at_its_slope() {
        // three traces at x = 0, 1, 2 with a spike at sample 2 + x: slope 1
        let mut d = vec![0.0f32; 18];
        for j in 0..3 {
            d[j * 6 + 2 + j] = 1.0;
        }
        let mut out = vec![0.0f32; 12];
        forward(&d, &[0.0, 1.0, 2.0], &[0.0, 1.0], 6, pos(1.0), &mut out);
        assert_eq!(out[6 + 2], 3.0);
        assert_eq!(&out[..6], &[0.0, 0.0, 1.0, 1.0, 1.0, 0.0]);
    }

    #[test]
    fn the_adjoint_passes_the_dot_product_test() {
        let (n1, x, p) = (7, [0.0, 0.7, 1.9, 3.1], [-0.6, 0.0, 0.45]);
        let d: Vec<f64> = (0..n1 * x.len())
            .map(|k| ((k * 37 % 11) as f64 - 5.0) / 3.0)
            .collect();
        let m: Vec<f64> = (0..n1 * p.len())
            .map(|k| ((k * 13 % 7) as f64 - 3.0) / 2.0)
            .collect();
        let (mut fd, mut am) = (vec![0.0; m.len()], vec![0.0; d.len()]);
        forward(&d, &x, &p, n1, pos(0.5), &mut fd);
        adjoint(&m, &p, &x, n1, pos(0.5), &mut am);
        let lhs: f64 = fd.iter().zip(&m).map(|(a, b)| a * b).sum();
        let rhs: f64 = d.iter().zip(&am).map(|(a, b)| a * b).sum();
        assert!(
            (lhs - rhs).abs() <= 1e-12 * lhs.abs().max(1.0),
            "{lhs} vs {rhs}"
        );
    }

    #[test]
    fn a_float_panel_sums_its_lines_in_double_and_rounds_once() {
        // half a sample along: each line's value is the mean of two
        // samples in double, and the two lines add in double
        let d = [0.1f32, 0.7, 0.3, 0.2, 0.9, 0.4];
        let mut out = [0.0f32; 3];
        forward(&d, &[1.0, 1.0], &[0.5], 3, pos(1.0), &mut out);
        let line = |a: f32, b: f32| 0.5 * a as f64 + 0.5 * b as f64;
        assert_eq!(out[0], (0.0 + line(0.1, 0.7) + line(0.2, 0.9)) as f32);
        // a loud trace and 64 of ones: at slope 0 the ones add to the
        // loud one in double (100000064, a float), where adding each to a
        // float sum kept 1e8; and the adjoint the same way, 64 slopes of
        // ones into one offset beside a loud slope
        let n1 = 4;
        let mut d = vec![1.0f32; 65 * n1];
        d[..n1].fill(1e8);
        let x: Vec<f64> = (0..65).map(|j| j as f64).collect();
        let mut out = vec![0.0f32; n1];
        forward(&d, &x, &[0.0], n1, pos(1.0), &mut out);
        assert_eq!(out, vec![100000064.0f32; n1]);
        let p = vec![0.0; 65];
        let mut out = vec![0.0f32; n1];
        adjoint(&d, &p, &[0.0], n1, pos(1.0), &mut out);
        assert_eq!(out, vec![100000064.0f32; n1]);
        // and either way a float panel is the double one narrowed
        let d: Vec<f32> = (0..7 * 4)
            .map(|k| ((k * 37 % 11) as f32 - 5.0) / 3.0 + if k % 9 == 0 { 3e7 } else { 0.0 })
            .collect();
        let dd: Vec<f64> = d.iter().map(|&v| v as f64).collect();
        let (xs, ps) = ([0.0, 0.7, 1.9, 3.1], [-0.6, 0.0, 0.45]);
        let (mut f, mut g) = (vec![0.0f32; 21], vec![0.0f64; 21]);
        forward(&d, &xs, &ps, 7, pos(0.5), &mut f);
        forward(&dd, &xs, &ps, 7, pos(0.5), &mut g);
        assert!(f.iter().zip(&g).all(|(&a, &b)| a == b as f32), "{f:?}");
        let (mut f, mut g) = (vec![0.0f32; 28], vec![0.0f64; 28]);
        adjoint(&d[..21], &ps, &xs, 7, pos(0.5), &mut f);
        adjoint(&dd[..21], &ps, &xs, 7, pos(0.5), &mut g);
        assert!(f.iter().zip(&g).all(|(&a, &b)| a == b as f32), "{f:?}");
    }

    /// The clone the cpu picks gives the bits of the same code built for
    /// the baseline (with the libm's fma on x86-64), on awkward lengths.
    #[test]
    fn the_dispatched_kernel_is_the_plain_ones_bits() {
        use crate::lanes::testing::{assert_same, awkward, lengths};
        let x = [-300.0, -10.0, 0.0, 250.0];
        let p = [-0.002, 0.0, 0.0013];
        let d1 = crate::positive::pos(0.004);
        for n1 in lengths().into_iter().filter(|&n| n > 0) {
            for nonfinite in [false, true] {
                let what = format!("n1 {n1} nonfinite {nonfinite}");
                let d = awkward(n1 * x.len(), 51, nonfinite);
                let len = n1 * p.len();
                let (mut o, mut q) = (vec![0.0f64; len], vec![0.0f64; len]);
                forward(&d, &x, &p, n1, d1, &mut o);
                forward_plain(&d, &x, &p, n1, d1, &mut q);
                assert_same(&q, &o, &format!("f64 {what}"));
                let df: Vec<f32> = d.iter().map(|&v| v as f32).collect();
                let (mut o, mut q) = (vec![0.0f32; len], vec![0.0f32; len]);
                forward(&df, &x, &p, n1, d1, &mut o);
                forward_plain(&df, &x, &p, n1, d1, &mut q);
                assert_same(&q, &o, &format!("f32 {what}"));
            }
        }
    }
}

// convolve: each trace convolved with a one-trace filter along axis 1,
// on the input's grid.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/convolve/main.c; each sample sums only the
// taps that meet the trace, where C tests every tap.

//! out(i) = sum over k of f(k) x(i - lag - k), where `lag` is the first
//! tap's lag in samples: the transient convention, zero where the sum
//! needs a sample outside the trace, and nothing trimmed. The sums are
//! in double whatever the type.

use multiversion::multiversion;

use crate::token;
use crate::{Positive, Real, Result, bail, lanes::dot};

/// The first tap's lag in whole samples, from the filter's `o` and the
/// data's `d`, refused when not finite or off the grid. On the grid is
/// within a millionth of a sample of a whole number, or within 2 epsilon
/// of the quotient where that is more. A lag past any overlap of a trace
/// of `n` samples and a filter of `nf` taps gives every sum zero, and is
/// moved to that edge, which gives the same zeros.
pub fn first_lag(o: f64, d: Positive, n: usize, nf: usize) -> Result<i64> {
    let d = d.get();
    if !o.is_finite() {
        bail!("the filter's o1={} is not finite", token::double(o));
    }
    let lag = o / d;
    let whole = lag.round();
    if lag.is_finite() && (lag - whole).abs() > 1e-6f64.max(2.0 * f64::EPSILON * lag.abs()) {
        bail!(
            "the filter's o1={} is not on the data's grid of d1={}",
            token::double(o),
            token::double(d)
        );
    }
    let (n, far) = (n as f64, n as f64 + nf as f64);
    Ok(whole.clamp(-far, n) as i64)
}

/// The filter's taps reversed, in double: the form [`trace`] takes.
pub fn reversed<T: Real>(f: &[T]) -> Vec<f64> {
    f.iter().rev().map(|x| x.as_()).collect()
}

/// `out` = the trace `x` convolved with the filter whose taps reversed
/// are `fr`, its first tap at `lag` samples.
#[multiversion(targets = "simd")]
pub fn trace<T: Real, U: Real>(x: &[T], fr: &[f64], lag: i64, out: &mut [U]) {
    trace_plain(x, fr, lag, out)
}

/// The body of [`trace`]: called outside it, as its test does, it is
/// compiled for the baseline target, with no FMA on x86-64.
#[inline(always)]
fn trace_plain<T: Real, U: Real>(x: &[T], fr: &[f64], lag: i64, out: &mut [U]) {
    let (n, nf) = (x.len() as i64, fr.len() as i64);
    for (i, o) in out.iter_mut().enumerate() {
        // tap m of fr meets sample base + m
        let base = i as i64 - lag - (nf - 1);
        let lo = (-base).max(0);
        let hi = nf.min(n - base);
        if hi <= lo {
            *o = U::zero();
            continue;
        }
        let (f, x) = (
            &fr[lo as usize..hi as usize],
            &x[(base + lo) as usize..(base + hi) as usize],
        );
        *o = U::of_f64(dot(f, x));
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lanes::testing::{default_lanes, digest, noise};
    use crate::positive::pos;

    /// The sum as C writes it: every tap, each tested against the trace.
    fn by_definition(x: &[f64], f: &[f64], lag: i64) -> Vec<f64> {
        let n = x.len() as i64;
        (0..n)
            .map(|i| {
                (0..f.len() as i64)
                    .filter_map(|k| {
                        let j = i - lag - k;
                        (0..n).contains(&j).then(|| f[k as usize] * x[j as usize])
                    })
                    .sum()
            })
            .collect()
    }

    #[test]
    fn every_lag_is_the_sum_by_definition() {
        // small integers, so every sum is exact, in lanes or not; 17 and up
        // reach the lanes and their fold
        for (n, nf) in [
            (9, 1),
            (9, 3),
            (9, 9),
            (9, 12),
            (50, 17),
            (50, 33),
            (50, 40),
        ] {
            let x: Vec<f64> = (0..n).map(|k| ((k * 37) % 11) as f64 - 5.0).collect();
            let f: Vec<f64> = (0..nf).map(|k| ((k * 13) % 7) as f64 - 3.0).collect();
            for lag in -60..12 {
                let mut got = vec![0.0f64; x.len()];
                trace(&x, &reversed(&f), lag, &mut got);
                assert_eq!(got, by_definition(&x, &f, lag), "nf {nf} lag {lag}");
            }
        }
    }

    #[test]
    fn the_first_lag_is_on_the_grid_or_refused() {
        assert_eq!(first_lag(-0.008, pos(0.004), 100, 5).unwrap(), -2);
        assert_eq!(first_lag(0.0, pos(1.0), 100, 5).unwrap(), 0);
        assert_eq!(first_lag(1e300, pos(1.0), 100, 5).unwrap(), 100);
        assert_eq!(first_lag(-1e300, pos(1.0), 100, 5).unwrap(), -105);
        assert_eq!(first_lag(1.0, pos(1e-320), 100, 5).unwrap(), 100);
        let e = |r: Result<i64>| r.unwrap_err().to_string();
        assert_eq!(
            e(first_lag(0.5, pos(1.0), 5, 2)),
            "the filter's o1=0.5 is not on the data's grid of d1=1"
        );
        assert!(e(first_lag(f64::INFINITY, pos(1.0), 5, 2)).contains("is not finite"));
    }

    #[test]
    fn the_output_bytes_are_pinned() {
        // stability across cpus (the sums by definition are the test above):
        // taken on macOS arm64, held on every ci leg
        if !default_lanes() {
            return;
        }
        let x = noise(1500, 21);
        let f = noise(77, 22);
        let xf: Vec<f32> = x.iter().map(|&v| v as f32).collect();
        let fr = reversed(&f);
        let (mut a, mut b) = (vec![0.0f64; x.len()], vec![0.0f32; x.len()]);
        trace(&x, &fr, -38, &mut a);
        trace(&xf, &fr, 5, &mut b);
        let got = [digest(&a), digest(&b)];
        assert_eq!(got, [0xe65cfe3c5011ed09, 0x66e2e2962319eac5], "{got:#x?}");
    }

    /// The clone the cpu picks gives the bits of the same code built for
    /// the baseline (with the libm's fma on x86-64), on awkward lengths.
    #[test]
    fn the_dispatched_kernel_is_the_plain_ones_bits() {
        use crate::lanes::testing::{assert_same, awkward, lengths};
        for n in lengths() {
            for nf in [1, 5, 40] {
                for nonfinite in [false, true] {
                    let (x, fr) = (awkward(n, 31, nonfinite), awkward(nf, 32, false));
                    let xf: Vec<f32> = x.iter().map(|&v| v as f32).collect();
                    for lag in [-3, 0, 2] {
                        let what = format!("n {n} nf {nf} lag {lag} nonfinite {nonfinite}");
                        let len = n + nf + 2;
                        let (mut o, mut p) = (vec![0.0f64; len], vec![0.0f64; len]);
                        trace(&x, &fr, lag, &mut o);
                        trace_plain(&x, &fr, lag, &mut p);
                        assert_same(&p, &o, &format!("f64 {what}"));
                        let (mut o, mut p) = (vec![0.0f32; len], vec![0.0f32; len]);
                        trace(&xf, &fr, lag, &mut o);
                        trace_plain(&xf, &fr, lag, &mut p);
                        assert_same(&p, &o, &format!("f32 {what}"));
                    }
                }
            }
        }
    }
}

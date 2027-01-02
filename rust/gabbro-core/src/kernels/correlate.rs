// correlate: the cross-correlation of two traces along axis 1, over a
// window of lags.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/correlate/main.c; each lag sums only where
// the two traces overlap, where C tests every sample of the shorter.

//! c(l) = sum over i of a(i + l) b(i), for the lags l from `min` to
//! `max`: numpy's `correlate(a, b, 'full')` at those lags. The sums are
//! in double whatever the type, each over the samples where the two
//! traces overlap at that lag, so a lag past any overlap is zero.

use multiversion::multiversion;

use crate::{Real, Result, bail, lanes::dot};

/// The window of lags of two traces of `na` and `nb` samples: `max`
/// defaults to the longer length less one, every lag at which the two
/// overlap, and `min` to `-max`.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Lags {
    min: i64,
    max: i64,
}

impl Lags {
    /// The lags asked for, refused when past any overlap of the two
    /// lengths or when `min` is above `max`; a negative `max` is taken
    /// only when `min` is given too.
    pub fn new(na: usize, nb: usize, max: Option<i64>, min: Option<i64>) -> Result<Lags> {
        let longest = na.max(nb) as i64 - 1;
        let max_lag = max.unwrap_or(longest);
        if min.is_none() && max_lag < 0 {
            bail!("--maxlag={max_lag} must not be negative");
        }
        let min_lag = min.unwrap_or_else(|| -max_lag);
        if max_lag > longest {
            bail!("--maxlag={max_lag} is past any overlap of {na} and {nb} samples");
        }
        if min_lag < -longest {
            bail!("--minlag={min_lag} is past any overlap of {na} and {nb} samples");
        }
        if min_lag > max_lag {
            bail!(
                "--minlag={min_lag} is above --maxlag={max_lag}; the lags run from --minlag to --maxlag"
            );
        }
        Ok(Lags {
            min: min_lag,
            max: max_lag,
        })
    }

    /// The first lag.
    pub fn min(&self) -> i64 {
        self.min
    }

    /// The last lag.
    pub fn max(&self) -> i64 {
        self.max
    }

    /// How many lags the window holds.
    pub fn len(&self) -> usize {
        (self.max - self.min + 1) as usize
    }

    /// Whether the window holds no lags (never, once made).
    pub fn is_empty(&self) -> bool {
        self.max < self.min
    }
}

/// `out[k]` = c(`min` + k) of the traces `a` and `b`, summed in double.
#[multiversion(targets = "simd")]
pub fn lags<T: Real, U: Real, V: Real>(a: &[T], b: &[U], min: i64, out: &mut [V]) {
    lags_plain(a, b, min, out)
}

/// The body of [`lags`]: called outside it, as its test does, it is
/// compiled for the baseline target, with no FMA on x86-64.
#[inline(always)]
fn lags_plain<T: Real, U: Real, V: Real>(a: &[T], b: &[U], min: i64, out: &mut [V]) {
    let (na, nb) = (a.len() as i64, b.len() as i64);
    for (k, c) in out.iter_mut().enumerate() {
        let l = min + k as i64;
        // the i with 0 <= i < nb and 0 <= i + l < na
        let lo = (-l).max(0);
        let hi = nb.min(na - l);
        if hi <= lo {
            *c = V::zero();
            continue;
        }
        let (a, b) = (
            &a[(lo + l) as usize..(hi + l) as usize],
            &b[lo as usize..hi as usize],
        );
        *c = V::of_f64(dot(a, b));
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lanes::testing::{default_lanes, digest, noise};

    /// numpy.correlate(a, b, 'full') by its definition, the lags from
    /// -(nb - 1) to na - 1.
    fn full(a: &[f64], b: &[f64]) -> Vec<f64> {
        let (na, nb) = (a.len() as i64, b.len() as i64);
        (-(nb - 1)..na)
            .map(|l| {
                (0..nb)
                    .filter(|&i| (0..na).contains(&(i + l)))
                    .map(|i| a[(i + l) as usize] * b[i as usize])
                    .sum()
            })
            .collect()
    }

    #[test]
    fn every_window_of_lags_is_the_full_correlation_sliced_and_zero_past_it() {
        // small integers, so every sum is exact, in lanes or not; 17 and up
        // reach the lanes and their fold
        for (na, nb) in [
            (7, 1),
            (7, 3),
            (7, 7),
            (7, 10),
            (50, 17),
            (50, 33),
            (40, 45),
        ] {
            let a: Vec<f64> = (0..na).map(|k| ((k * 37) % 11) as f64 - 5.0).collect();
            let b: Vec<f64> = (0..nb).map(|k| ((k * 13) % 7) as f64 - 3.0).collect();
            let want = full(&a, &b);
            let w = Lags::new(a.len(), nb, None, None).unwrap();
            let mut got = vec![0.0f64; w.len()];
            lags(&a, &b, w.min, &mut got);
            for (k, g) in got.iter().enumerate() {
                let l = w.min + k as i64;
                let at = l + nb as i64 - 1;
                let x = if (0..want.len() as i64).contains(&at) {
                    want[at as usize]
                } else {
                    0.0
                };
                assert_eq!(*g, x, "nb {nb} lag {l}");
            }
        }
    }

    #[test]
    fn the_window_defaults_to_every_overlap_and_refuses_past_it() {
        assert_eq!(
            Lags::new(5, 3, None, None).unwrap(),
            Lags { min: -4, max: 4 }
        );
        assert_eq!(
            Lags::new(5, 3, Some(2), None).unwrap(),
            Lags { min: -2, max: 2 }
        );
        assert_eq!(
            Lags::new(5, 3, Some(-3), Some(-4)).unwrap(),
            Lags { min: -4, max: -3 }
        );
        let e = |r: Result<Lags>| r.unwrap_err().to_string();
        assert_eq!(
            e(Lags::new(5, 3, Some(-1), None)),
            "--maxlag=-1 must not be negative"
        );
        assert_eq!(
            e(Lags::new(5, 3, Some(i64::MIN), Some(0))),
            "--minlag=0 is above --maxlag=-9223372036854775808; the lags run from --minlag to --maxlag"
        );
        assert_eq!(
            e(Lags::new(5, 3, Some(5), None)),
            "--maxlag=5 is past any overlap of 5 and 3 samples"
        );
        assert_eq!(
            e(Lags::new(5, 3, None, Some(-5))),
            "--minlag=-5 is past any overlap of 5 and 3 samples"
        );
        assert_eq!(
            e(Lags::new(5, 3, Some(1), Some(2))),
            "--minlag=2 is above --maxlag=1; the lags run from --minlag to --maxlag"
        );
    }

    #[test]
    fn the_output_bytes_are_pinned() {
        // stability across cpus (the sums by definition are the test above):
        // taken on macOS arm64, held on every ci leg
        if !default_lanes() {
            return;
        }
        let a = noise(1500, 31);
        let b = noise(203, 32);
        let af: Vec<f32> = a.iter().map(|&v| v as f32).collect();
        let (mut c, mut d) = (vec![0.0f64; 401], vec![0.0f32; 401]);
        lags(&a, &b, -200, &mut c);
        lags(&af, &b, -150, &mut d);
        let got = [digest(&c), digest(&d)];
        assert_eq!(got, [0x492c2ff065b05eb6, 0x044b754f4aacf237], "{got:#x?}");
    }

    /// The clone the cpu picks gives the bits of the same code built for
    /// the baseline (with the libm's fma on x86-64), on awkward lengths.
    #[test]
    fn the_dispatched_kernel_is_the_plain_ones_bits() {
        use crate::lanes::testing::{assert_same, awkward, lengths};
        for n in lengths() {
            for m in [1, 5, 40] {
                for nonfinite in [false, true] {
                    let what = format!("n {n} m {m} nonfinite {nonfinite}");
                    let (a, b) = (awkward(n, 21, nonfinite), awkward(m, 22, false));
                    let min = -(m as i64) - 1;
                    let len = n + m + 2;
                    let (mut c, mut d) = (vec![0.0f64; len], vec![0.0f64; len]);
                    lags(&a, &b, min, &mut c);
                    lags_plain(&a, &b, min, &mut d);
                    assert_same(&d, &c, &format!("f64 {what}"));
                    let af: Vec<f32> = a.iter().map(|&v| v as f32).collect();
                    let (mut c, mut d) = (vec![0.0f32; len], vec![0.0f32; len]);
                    lags(&af, &b, min, &mut c);
                    lags_plain(&af, &b, min, &mut d);
                    assert_same(&d, &c, &format!("f32 {what}"));
                }
            }
        }
    }
}

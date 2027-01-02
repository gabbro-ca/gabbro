// deco: predictive deconvolution by a Wiener prediction-error filter along
// axis 1, per trace or one for the whole ensemble.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/deco/main.c (its Levinson recursion, after
// Robinson and Treitel, 1980).

use rayon::prelude::*;

use multiversion::multiversion;

use crate::lanes::dot;
use crate::{Real, Result, bail};

/// The symmetric Toeplitz system `sum_k p[k] r[|j-k|] = g[j]`, j = 0..n-1,
/// solved into `p` by the Levinson recursion, with `a` and `tmp` work
/// arrays of n. None when a step degenerates (the system is singular).
fn levinson(r: &[f64], g: &[f64], p: &mut [f64], a: &mut [f64], tmp: &mut [f64]) -> Option<()> {
    let n = p.len();
    let mut alpha = r[0];
    if alpha.is_nan() || alpha <= 0.0 {
        return None;
    }
    a[0] = 1.0;
    p[0] = g[0] / alpha;
    for m in 1..n {
        // r[m - j] for j in 0..m is r[1..=m] backwards
        let mut e = 0.0;
        for (&aj, &rj) in a[..m].iter().zip(r[1..=m].iter().rev()) {
            e += aj * rj;
        }
        let k = -e / alpha;
        // a[j] + k a[m - j], with a[m] and a[-1] zero; the zero terms stay
        // written out, so a NaN or a signed zero rounds as it did
        tmp[0] = a[0] + k * 0.0;
        for (t, (&aj, &am)) in tmp[1..m]
            .iter_mut()
            .zip(a[1..m].iter().zip(a[1..m].iter().rev()))
        {
            *t = aj + k * am;
        }
        tmp[m] = 0.0 + k * a[0];
        a[..=m].copy_from_slice(&tmp[..=m]);
        alpha *= 1.0 - k * k;
        if alpha.is_nan() || alpha <= 0.0 {
            return None;
        }
        let mut nu = g[m];
        for (&pj, &rj) in p[..m].iter().zip(r[1..=m].iter().rev()) {
            nu -= pj * rj;
        }
        let q = nu / alpha;
        for (pj, &am) in p[..m].iter_mut().zip(a[1..=m].iter().rev()) {
            *pj += q * am;
        }
        p[m] = 0.0 + q * a[0];
    }
    Some(())
}

/// The lags 0..r.len() of one trace's autocorrelation, added into `r`,
/// each lag a [`dot`] in its fixed order.
#[multiversion(targets = "simd")]
fn autocorr<T: Real>(x: &[T], r: &mut [f64]) {
    autocorr_plain(x, r)
}

/// The body of [`autocorr`]: called outside it, as its test does, it is
/// compiled for the baseline target, with no FMA on x86-64.
#[inline(always)]
fn autocorr_plain<T: Real>(x: &[T], r: &mut [f64]) {
    for (j, r) in r.iter_mut().enumerate() {
        let tail = x.get(j..).unwrap_or_default();
        *r += dot(&x[..tail.len()], tail);
    }
}

/// The prediction error of the trace `y` (a copy of it in `x`, in
/// double) under the filter `p` at a prediction distance of `gap`,
/// causal, zeros before the trace starts, a float sample narrowed once.
/// `prev` is `p` reversed, so the taps line up with the samples they
/// reach, oldest first, for a [`dot`].
#[multiversion(targets = "simd")]
fn apply_trace<T: Real>(y: &mut [T], x: &mut Vec<f64>, prev: &[f64], gap: usize) {
    apply_trace_plain(y, x, prev, gap)
}

/// The body of [`apply_trace`]: called outside it, as its test does, it is
/// compiled for the baseline target, with no FMA on x86-64.
#[inline(always)]
fn apply_trace_plain<T: Real>(y: &mut [T], x: &mut Vec<f64>, prev: &[f64], gap: usize) {
    x.clear();
    x.extend(y.iter().map(|&v| -> f64 { v.as_() }));
    let nf = prev.len();
    for (t, y) in y.iter_mut().enumerate() {
        // the taps k that reach back to a sample, x[t - gap - k]
        let end = (t + 1).saturating_sub(gap);
        let taps = end.min(nf);
        *y = T::of_f64(x[t] - dot(&prev[nf - taps..], &x[end - taps..end]));
    }
}

/// A prediction-error filter of `nf` taps at a prediction distance of
/// `gap` samples, its zero lag raised by the fraction `eps`.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Deco {
    pub nf: usize,
    pub gap: usize,
    pub eps: f64,
}

/// The scratch of one filter's design and use.
#[derive(Default)]
struct Work {
    r: Vec<f64>,
    a: Vec<f64>,
    tmp: Vec<f64>,
    x: Vec<f64>,
}

impl Deco {
    fn nlag(&self) -> usize {
        self.nf + self.gap
    }

    /// The filter of the autocorrelation `r` (lags 0..nf+gap) into `p`:
    /// zero when the zero lag is not positive, else the Levinson solve
    /// with the zero lag raised by eps. None when that is singular.
    fn design(
        &self,
        r: &mut [f64],
        p: &mut [f64],
        a: &mut Vec<f64>,
        tmp: &mut Vec<f64>,
    ) -> Option<()> {
        if r[0] > 0.0 {
            r[0] *= 1.0 + self.eps;
            a.resize(self.nf, 0.0);
            tmp.resize(self.nf, 0.0);
            levinson(r, &r[self.gap..], p, a, tmp)
        } else {
            p.fill(0.0);
            Some(())
        }
    }

    /// Each trace of `v` (of `n1` samples) deconvolved by its own filter,
    /// in place; `first` is the index of its first trace among all the
    /// input's, for the refusal of a singular one.
    pub fn traces<T: Real>(&self, v: &mut [T], n1: usize, first: usize) -> Result<()> {
        let bad = v
            .par_chunks_mut(n1)
            .enumerate()
            .map_init(
                || (Work::default(), vec![0.0f64; self.nf]),
                |(w, p), (k, y)| {
                    w.r.clear();
                    w.r.resize(self.nlag(), 0.0);
                    autocorr(y, &mut w.r);
                    self.design(&mut w.r, p, &mut w.a, &mut w.tmp).ok_or(k)?;
                    p.reverse();
                    apply_trace(y, &mut w.x, p, self.gap);
                    Ok(())
                },
            )
            .filter_map(|r: std::result::Result<(), usize>| r.err())
            .min();
        if let Some(k) = bad {
            bail!(
                "the normal equations are singular on trace {}; raise --eps",
                first + k + 1
            );
        }
        Ok(())
    }

    /// One filter from the autocorrelation summed over every trace of `v`
    /// (in trace order), applied to each, in place.
    pub fn ensemble<T: Real>(&self, v: &mut [T], n1: usize) -> Result<()> {
        let mut w = Work {
            r: vec![0.0; self.nlag()],
            ..Work::default()
        };
        for x in v.chunks_exact(n1) {
            autocorr(x, &mut w.r);
        }
        let mut p = vec![0.0f64; self.nf];
        if self
            .design(&mut w.r, &mut p, &mut w.a, &mut w.tmp)
            .is_none()
        {
            bail!("the normal equations are singular; raise --eps");
        }
        p.reverse();
        v.par_chunks_mut(n1)
            .for_each_init(Vec::new, |x, y| apply_trace(y, x, &p, self.gap));
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lanes::testing::{default_lanes, digest, noise};

    #[test]
    fn a_one_tap_filter_on_the_wavelet_1_half() {
        // p = r1/r0 = 0.5/1.25 = 0.4, and the output x - 0.4 x shifted
        let mut v = [1.0f32, 0.5, 0.0, 0.0];
        Deco {
            nf: 1,
            gap: 1,
            eps: 0.0,
        }
        .traces(&mut v, 4, 0)
        .unwrap();
        assert_eq!(v, [1.0, 0.1, -0.2, 0.0]);
    }

    #[test]
    fn levinson_solves_the_toeplitz_system() {
        let r = [4.0, 1.5, -0.7, 0.3, 0.1];
        let g = [0.9, -0.2, 0.4, 0.05];
        let (mut p, mut a, mut t) = ([0.0; 4], [0.0; 4], [0.0; 4]);
        levinson(&r, &g, &mut p, &mut a, &mut t).unwrap();
        for (j, &gj) in g.iter().enumerate() {
            let s: f64 = (0..4).map(|k| p[k] * r[j.abs_diff(k)]).sum();
            assert!((s - gj).abs() < 1e-14, "row {j}: {s} vs {gj}");
        }
        assert!(levinson(&[0.0, 1.0], &[1.0], &mut [0.0], &mut [0.0], &mut [0.0]).is_none());
    }

    #[test]
    fn a_silent_trace_passes_and_a_singular_one_is_named() {
        let mut v = [0.0f64; 8];
        Deco {
            nf: 2,
            gap: 1,
            eps: 0.0,
        }
        .traces(&mut v, 4, 0)
        .unwrap();
        assert_eq!(v, [0.0; 8]);
        // an infinite sample leaves the recursion nothing finite to divide
        let mut v = [0.0f64, 0.0, 0.0, 0.0, 1.0, f64::INFINITY, 1.0, 1.0];
        let e = Deco {
            nf: 2,
            gap: 1,
            eps: 0.0,
        }
        .traces(&mut v, 4, 6)
        .unwrap_err();
        assert_eq!(
            e.message(),
            "the normal equations are singular on trace 8; raise --eps"
        );
    }

    #[test]
    fn the_filter_reaches_back_only_to_samples_of_the_trace() {
        for n1 in [0, 1, 2, 7, 3 * crate::lanes::LANES + 1] {
            for gap in [0, 1, 3] {
                for nf in [1, 3, 9, 2 * crate::lanes::LANES + 3] {
                    let p: Vec<f64> = (0..nf).map(|k| 0.5 - 0.1 * k as f64).collect();
                    let x: Vec<f64> = (0..n1).map(|t| ((t * 37) % 11) as f64 - 5.0).collect();
                    let want: Vec<f64> = (0..n1)
                        .map(|t| {
                            let mut acc = x[t];
                            for (k, &pk) in p.iter().enumerate() {
                                if let Some(j) = t.checked_sub(gap + k) {
                                    acc -= pk * x[j];
                                }
                            }
                            acc
                        })
                        .collect();
                    let mut got = x.clone();
                    let prev: Vec<f64> = p.iter().rev().copied().collect();
                    apply_trace(&mut got, &mut Vec::new(), &prev, gap);
                    for (g, w) in got.iter().zip(&want) {
                        assert!(
                            (g - w).abs() <= 1e-12 * w.abs().max(1.0),
                            "n1 {n1} gap {gap} nf {nf}: {got:?} {want:?}"
                        );
                    }
                }
            }
        }
    }

    #[test]
    fn the_ensemble_filter_is_the_summed_one() {
        let x: Vec<f64> = (0..40)
            .map(|k| ((k * 7919) % 101) as f64 * 0.1 - 5.0)
            .collect();
        let d = Deco {
            nf: 3,
            gap: 2,
            eps: 0.01,
        };
        let mut e = x.clone();
        d.ensemble(&mut e, 10).unwrap();
        // the same filter by hand
        let mut r = vec![0.0; 5];
        for tr in x.chunks(10) {
            autocorr(tr, &mut r);
        }
        let (mut p, mut a, mut t) = (vec![0.0; 3], Vec::new(), Vec::new());
        d.design(&mut r, &mut p, &mut a, &mut t).unwrap();
        p.reverse();
        let mut want = x.clone();
        for tr in want.chunks_mut(10) {
            apply_trace(tr, &mut Vec::new(), &p, d.gap);
        }
        assert_eq!(e, want);
    }

    #[test]
    fn the_output_bytes_are_pinned() {
        // a run long enough to fill the lanes and leave a tail; the
        // digests were taken on macOS arm64 and every ci leg holds them
        // (#646). A build with other lanes writes other bytes, as its
        // version says.
        if !default_lanes() {
            return;
        }
        let (n1, ntr) = (517, 12);
        let x = noise(n1 * ntr, 12345);
        let xf: Vec<f32> = x.iter().map(|&v| v as f32).collect();
        let d = Deco {
            nf: 37,
            gap: 3,
            eps: 0.01,
        };
        let (mut a, mut b, mut c, mut e) = (x.clone(), xf.clone(), x.clone(), xf.clone());
        d.traces(&mut a, n1, 0).unwrap();
        d.traces(&mut b, n1, 0).unwrap();
        d.ensemble(&mut c, n1).unwrap();
        d.ensemble(&mut e, n1).unwrap();
        let got = [digest(&a), digest(&b), digest(&c), digest(&e)];
        assert_eq!(
            got,
            [
                0x311bce1da1e49346,
                0x4535ca458d78de36,
                0x784af0aa28b1a898,
                0xddad11b247e645ff
            ],
            "{got:#x?}"
        );
    }

    /// The clone the cpu picks gives the bits of the same code built for
    /// the baseline (with the libm's fma on x86-64), on awkward lengths.
    #[test]
    fn the_dispatched_kernels_are_the_plain_ones_bits() {
        use crate::lanes::testing::{assert_same, awkward, lengths};
        for n in lengths() {
            for nonfinite in [false, true] {
                let x = awkward(n, 11, nonfinite);
                let xf: Vec<f32> = x.iter().map(|&v| v as f32).collect();
                for nf in [1, 3, 18] {
                    let what = format!("n {n} nf {nf} nonfinite {nonfinite}");
                    // a nan reaches nearly every lag of the autocorrelation,
                    // and a nan matches any nan, so it takes finite traces
                    if !nonfinite {
                        let (mut r, mut q) = (vec![0.0; nf], vec![0.0; nf]);
                        autocorr(&x, &mut r);
                        autocorr_plain(&x, &mut q);
                        assert_same(&q, &r, &format!("autocorr f64 {what}"));
                        let (mut r, mut q) = (vec![0.0; nf], vec![0.0; nf]);
                        autocorr(&xf, &mut r);
                        autocorr_plain(&xf, &mut q);
                        assert_same(&q, &r, &format!("autocorr f32 {what}"));
                    }
                    let prev = awkward(nf, 12, false);
                    for gap in [1, 3] {
                        let (mut y, mut z) = (x.clone(), x.clone());
                        apply_trace(&mut y, &mut Vec::new(), &prev, gap);
                        apply_trace_plain(&mut z, &mut Vec::new(), &prev, gap);
                        assert_same(&z, &y, &format!("apply_trace f64 {what} gap {gap}"));
                        let (mut y, mut z) = (xf.clone(), xf.clone());
                        apply_trace(&mut y, &mut Vec::new(), &prev, gap);
                        apply_trace_plain(&mut z, &mut Vec::new(), &prev, gap);
                        assert_same(&z, &y, &format!("apply_trace f32 {what} gap {gap}"));
                    }
                }
            }
        }
    }
}

// dip: the local slope of every sample of each panel, by smoothed
// Gauss-Newton passes on the plane-wave destructor's residual.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/dip/main.c, and of pw_taps_on in
// tools/pwd/plane.h; the rest of the read it shares with pwd
// (pw_coef, pw_tap, pw_norm, pw_resid) is kernels::plane's. The slope
// field stays double through the passes, where C stores a float one as
// float after each.

use rayon::prelude::*;

use crate::Real;
use crate::kernels::plane::resid_d;

/// Whether every tap of the residual at sample `i` under slope `s` is
/// on the trace.
fn taps_on(n1: usize, i: usize, s: f64) -> bool {
    let n = (s + 0.5).floor() as i64;
    let (i, n1) = (i as i64, n1 as i64);
    i >= 1 && i <= n1 - 2 && i - n > 0 && i - n < n1 - 1
}

/// One line of clipped box sums of half-width `r - 1`, each from sums
/// within blocks of the box's width 2r-1: the suffix of the block
/// holding the box's first sample plus the prefix of the next, or one
/// of the two where the box is clipped at the line's end. Every sum adds
/// the samples of its own box and no others. `pre` and `suf` hold n.
pub(crate) fn box_line(
    v: &mut [f64],
    base: usize,
    stride: usize,
    n: usize,
    r: usize,
    pre: &mut [f64],
    suf: &mut [f64],
) {
    let w = 2 * r - 1;
    for b in (0..n).step_by(w) {
        let e = (b + w).min(n);
        let mut s = 0.0;
        for k in b..e {
            s += v[base + k * stride];
            pre[k] = s;
        }
        s = 0.0;
        for k in (b..e).rev() {
            s += v[base + k * stride];
            suf[k] = s;
        }
    }
    for k in 0..n {
        let lo = (k + 1).saturating_sub(r);
        let hi = (k + r - 1).min(n - 1);
        v[base + k * stride] = if lo / w != hi / w {
            suf[lo] + pre[hi]
        } else if lo.is_multiple_of(w) {
            pre[hi]
        } else {
            suf[lo]
        };
    }
}

/// One line of clipped triangle sums, weights r-|k| over lags
/// -(r-1)..r-1 with the samples off the line dropped: the r boxes of r
/// samples ending at i..i+r-1, summed, by two prefix sums. `pfx` holds
/// n+1 and `cum` n+r.
fn tri_line(
    v: &mut [f64],
    base: usize,
    stride: usize,
    n: usize,
    r: usize,
    pfx: &mut [f64],
    cum: &mut [f64],
) {
    pfx[0] = 0.0;
    for i in 0..n {
        pfx[i + 1] = pfx[i] + v[base + i * stride];
    }
    cum[0] = 0.0;
    for m in 0..n + r - 1 {
        let hi = m.min(n - 1);
        let lo = (m + 1).saturating_sub(r);
        cum[m + 1] = cum[m] + (pfx[hi + 1] - pfx[lo]);
    }
    for i in 0..n {
        v[base + i * stride] = cum[i + r] - cum[i];
    }
}

/// The weight [`tri_line`] gives a constant at `i` of a line of `n`: r^2
/// less the lags off either end.
fn tri_wsum(i: usize, n: usize, r: usize) -> f64 {
    let a = r as i64 - 1 - i as i64;
    let b = i as i64 + r as i64 - n as i64;
    let mut s = r as f64 * r as f64;
    if a > 0 {
        s -= 0.5 * a as f64 * (a + 1) as f64;
    }
    if b > 0 {
        s -= 0.5 * b as f64 * (b + 1) as f64;
    }
    s
}

/// The line said when `n` samples of the input (traces of `n1`) are not
/// finite, the first sample `first` of the input: how many, and where the
/// first is (sample and trace, from 0).
pub fn nonfinite_line(n: usize, first: usize, n1: usize) -> String {
    let (at, tr) = (first % n1.max(1), first / n1.max(1));
    match n {
        1 => format!(
            "1 input sample is not finite, at sample {at} of trace {tr}; the residuals that read it are left out of the update"
        ),
        n => format!(
            "{n} input samples are not finite, the first at sample {at} of trace {tr}; the residuals that read them are left out of the update"
        ),
    }
}

/// The slope estimate over panels of `n1` samples by `n2` traces: boxes
/// and triangles of half-widths `rect1 - 1` and `rect2 - 1`, `niter`
/// passes from the slope `p0`, the estimate held to |p| <= `pmax`.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Dip {
    n1: usize,
    n2: usize,
    rect1: usize,
    rect2: usize,
    niter: usize,
    p0: f64,
    pmax: f64,
    /// a box too short to always hold a residual whose taps are on the
    /// trace steps on the ones off it when it holds none
    fb: bool,
}

/// The scratch of one panel.
#[derive(Default)]
struct Work {
    /// the slope field, double whatever the input
    sl: Vec<f64>,
    num: Vec<f64>,
    den: Vec<f64>,
    nfb: Vec<f64>,
    dfb: Vec<f64>,
    a: Vec<f64>,
    b: Vec<f64>,
}

impl Dip {
    /// The estimate for panels of `n1` by `n2` (n1 at least 3, n2 at
    /// least 2, boxes no wider than the panel, |p0| within n1-1 and
    /// pmax); `pmax` is held to n1-1, past which a slope reads nothing.
    pub fn new(
        n1: usize,
        n2: usize,
        rect1: usize,
        rect2: usize,
        niter: usize,
        p0: f64,
        pmax: f64,
    ) -> Dip {
        let pmax = pmax.min((n1 - 1) as f64);
        let fb = (rect1 as f64) < (pmax + 0.5).floor() + 2.0;
        Dip {
            n1,
            n2,
            rect1,
            rect2,
            niter,
            p0,
            pmax,
            fb,
        }
    }

    /// Box-smooth (or with `tri` triangle-smooth) an n1 by w panel of
    /// `v` in place, along axis 1 and then across.
    fn smooth2(&self, v: &mut [f64], tri: bool, a: &mut [f64], b: &mut [f64]) {
        let (n1, w) = (self.n1, self.n2 - 1);
        let line = |v: &mut [f64], base, stride, n, r, a: &mut [f64], b: &mut [f64]| {
            if tri {
                tri_line(v, base, stride, n, r, a, b)
            } else {
                box_line(v, base, stride, n, r, a, b)
            }
        };
        if self.rect1 > 1 {
            for l in 0..w {
                line(v, l * n1, 1, n1, self.rect1, a, b);
            }
        }
        if self.rect2 > 1 {
            for l in 0..n1 {
                line(v, l, n1, w, self.rect2, a, b);
            }
        }
    }

    /// The slope field of one panel `x` into `s`: in double through every
    /// pass, and rounded to `T` once at the end.
    fn panel<T: Real>(&self, x: &[T], s: &mut [T], wk: &mut Work) {
        let (n1, w) = (self.n1, self.n2 - 1);
        let len = n1 * w;
        for v in [&mut wk.num, &mut wk.den, &mut wk.nfb, &mut wk.dfb] {
            v.clear();
            v.resize(len, 0.0);
        }
        let m = n1.max(self.n2) + 1;
        wk.a.resize(m, 0.0);
        wk.b.resize(2 * m, 0.0);
        wk.sl.clear();
        wk.sl.resize(len, self.p0);
        for _ in 0..self.niter {
            // the residual and its slope derivative per sample: the update
            // is the smoothed gauss-newton step. a residual that reads a
            // sample that is not finite is left out; so is one whose taps
            // fall off the trace, unless its box holds no other
            for j in 0..w {
                let (left, right) = (j * n1, j * n1 + n1);
                for i in 0..n1 {
                    let k = j * n1 + i;
                    let sv = wk.sl[k];
                    let (r, g) = resid_d(x, left, right, n1, i, sv);
                    let (nm, dn) = (-r * g, g * g);
                    let ok = nm.is_finite() && dn.is_finite();
                    let on = taps_on(n1, i, sv);
                    wk.num[k] = if ok && on { nm } else { 0.0 };
                    wk.den[k] = if ok && on { dn } else { 0.0 };
                    if self.fb {
                        wk.nfb[k] = if ok && !on { nm } else { 0.0 };
                        wk.dfb[k] = if ok && !on { dn } else { 0.0 };
                    }
                }
            }
            let Work {
                sl,
                num,
                den,
                nfb,
                dfb,
                a,
                b,
            } = wk;
            self.smooth2(num, false, a, b);
            self.smooth2(den, false, a, b);
            if self.fb {
                self.smooth2(nfb, false, a, b);
                self.smooth2(dfb, false, a, b);
            }
            for k in 0..len {
                let (mut d, mut nm) = (den[k], num[k]);
                if self.fb && (d.is_nan() || d <= 0.0) {
                    (d, nm) = (dfb[k], nfb[k]);
                }
                let ds = if d > 0.0 && d.is_finite() && nm.is_finite() {
                    nm / d
                } else {
                    0.0
                };
                let sk = sl[k] + ds.clamp(-1.0, 1.0);
                num[k] = sk.clamp(-self.pmax, self.pmax);
            }
            // the slope field itself, averaged over a triangle of the same
            // half-widths, so the passes converge
            self.smooth2(num, true, a, b);
            for j in 0..w {
                for i in 0..n1 {
                    let k = j * n1 + i;
                    sl[k] = num[k] / (tri_wsum(i, n1, self.rect1) * tri_wsum(j, w, self.rect2));
                }
            }
        }
        for (s, &v) in s.iter_mut().zip(&wk.sl) {
            *s = T::of_f64(v);
        }
        // the last trace has no residual of its own
        let (head, last) = s.split_at_mut(w * n1);
        last.copy_from_slice(&head[(w - 1) * n1..]);
    }

    /// The slope field of every panel of `x`, of the same type.
    pub fn field<T: Real>(&self, x: &[T]) -> Vec<T> {
        let size = self.n1 * self.n2;
        let mut s = vec![T::zero(); x.len()];
        s.par_chunks_mut(size)
            .zip(x.par_chunks(size))
            .for_each_init(Work::default, |wk, (s, x)| self.panel(x, s, wk));
        s
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_ramp_dipping_half_a_sample_reads_one_half() {
        // the manual's ramp: one pass gives the exact answer, and more keep it
        let ramp: Vec<f32> = (0..3)
            .flat_map(|j| (0..4).map(move |i| i as f32 - 0.5 * j as f32))
            .collect();
        for niter in [1, 100] {
            let s = Dip::new(4, 3, 2, 1, niter, 0.0, 2.0).field(&ramp);
            assert!(s.iter().all(|&v| v == 0.5), "{niter}: {s:?}");
        }
        // rect1=1 steps on the ends' own residuals
        let ramp: Vec<f32> = (0..3)
            .flat_map(|j| (0..8).map(move |i| i as f32 - 0.5 * j as f32))
            .collect();
        let s = Dip::new(8, 3, 1, 1, 5, 0.0, 2.0).field(&ramp);
        assert!(s.iter().all(|&v| v == 0.5), "{s:?}");
    }

    #[test]
    fn a_float_panel_is_the_double_one_rounded_once() {
        // the slope stays double through the passes, so a float input's
        // field is its double twin's narrowed once, bit for bit
        let (n1, n2) = (50, 12);
        let x: Vec<f32> = (0..n2)
            .flat_map(|j| {
                (0..n1).map(move |i| {
                    ((0.3 * (i as f64 - 0.7 * j as f64)).sin()
                        + 0.2 * (0.11 * (i * j) as f64).cos()) as f32
                })
            })
            .collect();
        let xd: Vec<f64> = x.iter().map(|&v| v as f64).collect();
        for (rect1, rect2, niter, p0) in [(3, 2, 5, 0.0), (5, 1, 8, 0.1), (2, 3, 3, -0.3)] {
            let d = Dip::new(n1, n2, rect1, rect2, niter, p0, 2.0);
            let (sf, sd) = (d.field(&x), d.field(&xd));
            for (k, (&f, &v)) in sf.iter().zip(&sd).enumerate() {
                assert_eq!(
                    f.to_bits(),
                    (v as f32).to_bits(),
                    "rect {rect1} {rect2} niter {niter} at {k}: {f} vs {v}"
                );
            }
        }
    }

    #[test]
    fn the_box_sums_are_clipped_and_local() {
        for (n, r) in [(10, 3), (7, 4), (12, 2), (5, 1)] {
            if r == 1 {
                continue;
            }
            let x: Vec<f64> = (0..n)
                .map(|k| ((k * 37) % 11) as f64 - 5.0 + if k == 3 { 1e12 } else { 0.0 })
                .collect();
            let mut v = x.clone();
            let (mut a, mut b) = (vec![0.0; n], vec![0.0; n]);
            box_line(&mut v, 0, 1, n, r, &mut a, &mut b);
            for (k, &got) in v.iter().enumerate() {
                let (lo, hi) = ((k + 1).saturating_sub(r), (k + r - 1).min(n - 1));
                let want: f64 = x[lo..=hi].iter().sum();
                assert_eq!(got, want, "n {n} r {r} k {k}");
            }
        }
    }

    #[test]
    fn the_triangle_weights_a_constant_as_tri_wsum_says() {
        for (n, r) in [(9, 3), (5, 3), (12, 5)] {
            let mut v = vec![1.0; n];
            let (mut a, mut b) = (vec![0.0; n + 1], vec![0.0; n + r]);
            tri_line(&mut v, 0, 1, n, r, &mut a, &mut b);
            for (i, &x) in v.iter().enumerate() {
                assert_eq!(x, tri_wsum(i, n, r), "n {n} r {r} i {i}");
            }
        }
    }

    #[test]
    fn the_note_counts_and_places_the_first() {
        assert_eq!(
            nonfinite_line(2, 3, 2),
            "2 input samples are not finite, the first at sample 1 of trace 1; the residuals that read them are left out of the update"
        );
    }
}

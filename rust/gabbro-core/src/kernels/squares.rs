// Sums of squares that neither overflow nor underflow on their way: each
// term scaled into one of three parts by its size.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work, after Blue (1978), with the thresholds of
// Anderson (2017); moved here from attr so agc and velan share it.

/// 2^-511 and 2^486: the square of a term below the first is subnormal
/// or zero, and squares of terms past the second can overflow once added.
const TSML: f64 = f64::from_bits((1023 - 511) << 52);
const TBIG: f64 = f64::from_bits((1023 + 486) << 52);
/// 2^537 and 2^-538, what a term below TSML and one past TBIG are
/// multiplied by before they are squared.
const SSML: f64 = f64::from_bits((1023 + 537) << 52);
const SBIG: f64 = f64::from_bits((1023 - 538) << 52);

/// A sum of squares (or of products a b of terms of one size) that
/// neither overflows nor underflows on its way: a term past 2^486 is
/// scaled down and one below 2^-511 up before it is squared, each into
/// its own sum, and the middle ones go in as they are, so a sum of
/// middle terms alone is the plain one to the bit.
#[derive(Debug, Clone, Copy, PartialEq, Default)]
pub(crate) struct Squares {
    sml: f64,
    med: f64,
    big: f64,
}

impl Squares {
    /// Add `a b`, `b` no larger than `a` in size (a square, or Welford's
    /// two deviations).
    pub(crate) fn add(&mut self, a: f64, b: f64) {
        let m = a.abs();
        if m > TBIG {
            self.big += (a * SBIG) * (b * SBIG);
        } else if m < TSML {
            self.sml += (a * SSML) * (b * SSML);
        } else {
            self.med += a * b;
        }
    }

    /// The sum as `(c, s)`, the sum being c^2 s, with s of a size that
    /// neither overflows nor underflows wherever the sum's root does not
    /// (see [`parts`]).
    pub(crate) fn parts(&self) -> (f64, f64) {
        parts(self.sml, self.med, self.big)
    }

    /// sqrt(sum / k)
    pub(crate) fn root(&self, k: f64) -> f64 {
        let (c, s) = self.parts();
        c * (s / k).sqrt()
    }

    /// sum / k
    pub(crate) fn over(&self, k: f64) -> f64 {
        let (c, s) = self.parts();
        c * (c * (s / k))
    }
}

/// A sum of squares kept in three parts, `sml` and `big` scaled as
/// [`Squares`] scales them, as `(c, s)`, the sum being c^2 s, with s of
/// a size that neither overflows nor underflows wherever the sum's root
/// does not.
/// The small sum is lost below the rounding of a big one; against a
/// middle one the two roots add as hi^2 (1 + (lo/hi)^2). A nan in
/// any part (Welford's inf - inf) makes the sum nan.
pub(crate) fn parts(sml: f64, med: f64, big: f64) -> (f64, f64) {
    let has_med = med > 0.0 || med.is_nan();
    if big.is_nan() || sml.is_nan() {
        (1.0, f64::NAN)
    } else if big > 0.0 {
        (
            1.0 / SBIG,
            if has_med {
                big + (med * SBIG) * SBIG
            } else {
                big
            },
        )
    } else if sml > 0.0 && has_med {
        let (a, b) = (med.sqrt(), sml.sqrt() / SSML);
        let (lo, hi) = if a < b { (a, b) } else { (b, a) };
        (1.0, hi * hi * (1.0 + (lo / hi) * (lo / hi)))
    } else if sml > 0.0 {
        (1.0 / SSML, sml)
    } else {
        (1.0, med)
    }
}

/// Whether the square of `x` adds as it is: `x` in the middle part, zero
/// or nan. Sums of these squares alone are the three parts' sums to the
/// bit, the small and big parts being zero.
#[inline]
pub(crate) fn middle(x: f64) -> bool {
    x.is_nan() || x == 0.0 || (TSML..=TBIG).contains(&x.abs())
}

/// The part of three, small, middle or big (0, 1 or 2), that the square
/// of `x` goes in, and the square scaled for that part: a sum of these
/// per part is a [`Squares`] whose parts can be summed apart (over boxes,
/// say) and joined by [`parts`]. A nan goes in the middle.
#[inline]
pub(crate) fn square(x: f64) -> (usize, f64) {
    let m = x.abs();
    if m > TBIG {
        (2, (x * SBIG) * (x * SBIG))
    } else if m < TSML {
        (0, (x * SSML) * (x * SSML))
    } else {
        (1, x * x)
    }
}

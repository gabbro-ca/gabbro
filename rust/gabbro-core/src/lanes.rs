// lanes: a dot product summed in a fixed order, the same bytes on every cpu.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

//! A hot sum written as one running total is one long chain of adds, so
//! it neither vectorizes nor hides the add's latency, and letting the
//! compiler reorder it (`algebraic_add` and its kin) makes its last bits
//! follow the cpu and the build. [`dot`] keeps [`LANES`] running sums
//! instead: product k goes to sum `k % LANES`, each product is fused into
//! its sum (`mul_add`, rounded once, as IEEE 754 defines it), the sums
//! are folded pairwise in a fixed order, and the tail past the last whole
//! group is fused into the total in order. Every step is defined to the
//! bit, so a vector unit of any width, or none, gives the same bytes.
//!
//! The same bytes, that is, for finite samples. IEEE 754 leaves the sign
//! and the payload of a NaN that an operation makes or hands on to the
//! cpu and the libm, so a sum that meets a NaN or an infinity can hold
//! other NaN bits on another machine, which the output stage writes as
//! the one NaN ([`crate::io::one_nan`]). And a sum of one term
//! keeps its product's sign where the product underflows: -0 for a
//! negative one, where `0.0 + product` gave +0.
//!
//! The count is fixed when the core is built (`GABBRO_SUM_LANES`, 16 by
//! default; see `build.rs`), since it is part of the result. Sixteen
//! sums hide a fused multiply-add's latency on the cpus measured on #646
//! (four cycles on two ports on x86-64).
//!
//! `mul_add` is one instruction only where the target has an FMA. On
//! any other it is a call to the libm's `fma`, the same bits but over ten
//! times slower, so a caller of [`dot`] in a hot loop is itself under
//! `#[multiversion(targets = "simd")]`, which compiles it again for the
//! targets that have one and picks among them when it runs.

use crate::Real;

include!(concat!(env!("OUT_DIR"), "/lanes.rs"));

/// The dot product of `a` and `b`, each sample widened to double, in the
/// fixed order of the module's doc. Call it from a function under
/// `#[multiversion(targets = "simd")]`: elsewhere a baseline x86-64 build
/// calls the libm's `fma` for every product.
///
/// # Panics
///
/// If `a` and `b` differ in length: a caller cuts both to the samples
/// that meet, so a mismatch is a bug in its bounds.
#[inline(always)]
pub(crate) fn dot<A: Real, B: Real>(a: &[A], b: &[B]) -> f64 {
    assert_eq!(a.len(), b.len(), "a dot product of slices of two lengths");
    let mut acc = [0.0f64; LANES];
    let (ac, at) = a.as_chunks::<LANES>();
    let (bc, bt) = b.as_chunks::<LANES>();
    for (ca, cb) in ac.iter().zip(bc) {
        for k in 0..LANES {
            let (x, y): (f64, f64) = (ca[k].as_(), cb[k].as_());
            acc[k] = x.mul_add(y, acc[k]);
        }
    }
    let mut width = LANES;
    while width > 1 {
        width /= 2;
        for k in 0..width {
            acc[k] += acc[k + width];
        }
    }
    let mut s = acc[0];
    for (x, y) in at.iter().zip(bt) {
        let (x, y): (f64, f64) = (x.as_(), y.as_());
        s = x.mul_add(y, s);
    }
    s
}

/// What the kernels' tests of fixed-order sums share: noise of a fixed
/// seed, and a digest of an output's bytes to pin on every ci leg.
#[cfg(test)]
pub(crate) mod testing {
    /// `n` samples in [-1, 1) from a linear congruential generator.
    pub(crate) fn noise(n: usize, seed: u64) -> Vec<f64> {
        let mut s = seed;
        (0..n)
            .map(|_| {
                s = s
                    .wrapping_mul(6364136223846793005)
                    .wrapping_add(1442695040888963407);
                (s >> 11) as f64 / (1u64 << 53) as f64 * 2.0 - 1.0
            })
            .collect()
    }

    /// FNV-1a over the bytes of `v`.
    pub(crate) fn digest<T: bytemuck::Pod>(v: &[T]) -> u64 {
        bytemuck::cast_slice::<T, u8>(v)
            .iter()
            .fold(0xcbf29ce484222325, |h, &b| {
                (h ^ b as u64).wrapping_mul(0x100000001b3)
            })
    }

    /// The lengths a sum over lanes splits awkwardly at: none, one, a lane
    /// short or over a group, and a tail after whole groups.
    pub(crate) fn lengths() -> [usize; 7] {
        use super::LANES;
        [0, 1, LANES - 1, LANES, LANES + 1, 3 * LANES + 5, 257]
    }

    /// `n` samples of [`noise`] with the values a sum handles apart from
    /// the rest spread evenly over them (each in a place of its own when
    /// `n` is at least their number): signed zeros, subnormals and large
    /// values (whose products overflow), and with `nonfinite` an infinity
    /// of each sign and a nan too.
    pub(crate) fn awkward(n: usize, seed: u64, nonfinite: bool) -> Vec<f64> {
        let mut v = noise(n, seed);
        let mut put = vec![0.0, -0.0, 5e-324, -2.2e-308, 1e200, -3e170];
        if nonfinite {
            put.extend([f64::INFINITY, f64::NEG_INFINITY, f64::NAN]);
        }
        let m = put.len();
        for (k, x) in put.into_iter().enumerate() {
            if let Some(s) = v.get_mut(k * n / m) {
                *s = x;
            }
        }
        v
    }

    /// The bits of `want` in `got`, a nan matching any nan: IEEE 754 leaves
    /// the sign and the payload of a nan an operation makes to the cpu.
    #[track_caller]
    pub(crate) fn assert_same<T: crate::Real>(want: &[T], got: &[T], what: &str) {
        assert_eq!(want.len(), got.len(), "{what}");
        for (i, (&w, &g)) in want.iter().zip(got).enumerate() {
            let (w, g): (f64, f64) = (w.as_(), g.as_());
            assert!(
                w.to_bits() == g.to_bits() || (w.is_nan() && g.is_nan()),
                "{what}: sample {i} is {g:e} ({:#x}), plain {w:e} ({:#x})",
                g.to_bits(),
                w.to_bits()
            );
        }
    }

    /// Whether this build's lanes are the default, which the pinned
    /// digests were taken with (a build of other lanes writes other bytes,
    /// as its version says), saying so on stderr when not.
    pub(crate) fn default_lanes() -> bool {
        let ok = super::LANES == super::DEFAULT_LANES;
        if !ok {
            eprintln!(
                "skipped: the digests are a build of {} lanes",
                super::DEFAULT_LANES
            );
        }
        ok
    }
}

#[cfg(test)]
mod tests {
    use super::testing::noise;
    use super::*;
    use multiversion::multiversion;

    /// The same sum under multiversion, which takes an FMA where the cpu
    /// has one, against the plain call, which on a target without one
    /// (baseline x86-64) calls the libm's fma. On aarch64 both are the
    /// instruction.
    #[multiversion(targets = "simd")]
    fn dot_dispatched(a: &[f64], b: &[f64]) -> f64 {
        dot(a, b)
    }

    /// The rounding error of `a * b`, exactly, by Dekker's product, which
    /// needs no fma: what a correctly rounded `fma(a, b, -(a * b))` gives.
    fn product_error(a: f64, b: f64) -> f64 {
        fn split(x: f64) -> (f64, f64) {
            let c = 134217729.0 * x; // 2^27 + 1
            let hi = c - (c - x);
            (hi, x - hi)
        }
        let p = a * b;
        let ((ah, al), (bh, bl)) = (split(a), split(b));
        ((ah * bh - p) + ah * bl + al * bh) + al * bl
    }

    #[test]
    fn the_libm_fma_rounds_once() {
        // a * b - p is exactly representable, so a correctly rounded fma
        // gives it to the bit, where a multiply and an add give 0
        let (a, b) = (noise(10_000, 1), noise(10_000, 2));
        for (&x, &y) in a.iter().zip(&b) {
            let p = x * y;
            assert_eq!(
                std::hint::black_box(x).mul_add(y, -p).to_bits(),
                product_error(x, y).to_bits(),
                "{x:e} {y:e}"
            );
        }
        let (x, y) = (1.0 + 2f64.powi(-30), 1.0 - 2f64.powi(-30));
        assert_eq!(std::hint::black_box(x).mul_add(y, -1.0), -(2f64.powi(-60)));
        assert_eq!(x * y - 1.0, 0.0);
        // a subnormal result, and what nan and inf do
        assert_eq!(
            std::hint::black_box(2f64.powi(-600)).mul_add(2f64.powi(-470), 0.0),
            f64::from_bits(16)
        ); // 2^-1070
        assert!(
            std::hint::black_box(f64::INFINITY)
                .mul_add(0.0, 1.0)
                .is_nan()
        );
        assert_eq!(
            std::hint::black_box(f64::INFINITY).mul_add(1.0, 1.0),
            f64::INFINITY
        );
    }

    /// A plain multiply and add, compiled again for every target of the
    /// kernels' hot loops, the ones with an FMA among them.
    #[multiversion(targets = "simd")]
    fn plain(x: f64, y: f64, c: f64) -> f64 {
        x * y + c
    }

    #[test]
    fn a_plain_multiply_and_add_is_not_fused_where_the_target_has_an_fma() {
        // only mul_add fuses: velan's and slant's sums and deco's
        // `x[t] - dot(..)` are in clones that have an FMA, and deco's
        // recursion is plain code, which has one on arm64. their bytes
        // are the same on every cpu because a product written with * is
        // rounded on its own there. the operands come through black_box
        // and the dispatcher, so nothing is folded when the test is
        // compiled
        use std::hint::black_box;
        let (x, y) = (1.0 + 2f64.powi(-30), 1.0 - 2f64.powi(-30));
        // x y is 1 - 2^-60, which rounds to 1: 0 unfused, -2^-60 fused
        assert_eq!(plain(black_box(x), black_box(y), black_box(-1.0)), 0.0);
        // x y - round(x y) is 0 unfused and the product's error fused
        let (a, b) = (noise(10_000, 8), noise(10_000, 9));
        let mut inexact = 0;
        for (&x, &y) in a.iter().zip(&b) {
            let p = x * y;
            inexact += usize::from(product_error(x, y) != 0.0);
            assert_eq!(
                plain(black_box(x), black_box(y), black_box(-p)),
                0.0,
                "{x:e} {y:e}"
            );
        }
        assert!(
            inexact > 9_000,
            "the pairs must be ones a fused product would show on: {inexact}"
        );
    }

    #[test]
    fn the_version_names_the_lanes_exactly_when_they_are_not_the_default() {
        // a build of other lanes writes other last bits, and --version,
        // every history line and the python module say which by this
        let v = crate::VERSION;
        assert_eq!(
            v.ends_with(&format!("+lanes{LANES}")),
            LANES != DEFAULT_LANES,
            "{v}"
        );
        assert_eq!(v.contains("+lanes"), LANES != DEFAULT_LANES, "{v}");
        assert!(v.starts_with(env!("CARGO_PKG_VERSION")), "{v}");
    }

    #[test]
    fn the_dispatched_sum_is_the_plain_ones_bits() {
        for n in [0, 1, LANES - 1, LANES, LANES + 1, 3 * LANES + 5, 10_000] {
            let (a, b) = (noise(n, 3), noise(n, 4));
            assert_eq!(
                dot(&a, &b).to_bits(),
                dot_dispatched(&a, &b).to_bits(),
                "n {n}"
            );
        }
    }

    #[test]
    fn a_sum_follows_its_fixed_order() {
        // the lanes, folded pairwise, then the tail fused in order
        let n = 2 * LANES + 3;
        let (a, b) = (noise(n, 5), noise(n, 6));
        let mut acc = [0.0f64; LANES];
        for k in 0..2 * LANES {
            acc[k % LANES] = a[k].mul_add(b[k], acc[k % LANES]);
        }
        let mut w = LANES;
        while w > 1 {
            w /= 2;
            for k in 0..w {
                acc[k] += acc[k + w];
            }
        }
        let mut s = acc[0];
        for k in 2 * LANES..n {
            s = a[k].mul_add(b[k], s);
        }
        assert_eq!(dot(&a, &b).to_bits(), s.to_bits());
    }

    #[test]
    #[should_panic(expected = "two lengths")]
    fn slices_of_two_lengths_are_a_bug() {
        let a = noise(9, 8);
        dot(&a, &a[1..]);
    }

    #[test]
    fn a_float_sample_widens_exactly() {
        let a: Vec<f32> = noise(100, 7).iter().map(|&v| v as f32).collect();
        let w: Vec<f64> = a.iter().map(|&v| v as f64).collect();
        assert_eq!(dot(&a, &a).to_bits(), dot(&w, &w).to_bits());
    }
}

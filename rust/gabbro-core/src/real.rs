// the sample types a kernel is generic over: f32 and f64.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use bytemuck::Pod;
use num_traits::{AsPrimitive, Float};
use realfft::FftNum;

/// A real sample type a kernel is generic over.
///
/// A bundle of num-traits bounds (plus `FftNum` for the FFT kernels and
/// `Pod` for byte views), implemented for every type that meets them, so
/// `f32` and `f64` both qualify. Where the C tool computes in double
/// internally for float data, a kernel widens with `x.as_()` and narrows
/// with [`Real::of_f64`].
pub trait Real: Float + FftNum + Pod + Default + AsPrimitive<f64> {
    /// `v` as this type: a plain `as` cast, which rounds once and
    /// saturates to +-inf.
    fn of_f64(v: f64) -> Self;

    /// `self + o`. With the `algebraic` feature the compiler may
    /// reorder it with the operations around it and fuse a multiply
    /// into it (`algebraic_add`), so a hot loop can vectorize and use
    /// fused multiply-adds, at the cost of the last bits depending on
    /// the target; without it, plain `+`.
    fn fadd(self, o: Self) -> Self;
    /// `self - o`, as [`Real::fadd`].
    fn fsub(self, o: Self) -> Self;
    /// `self * o`, as [`Real::fadd`].
    fn fmul(self, o: Self) -> Self;
}

macro_rules! real {
    ($t:ty) => {
        impl Real for $t {
            fn of_f64(v: f64) -> $t {
                v as $t
            }

            #[inline(always)]
            fn fadd(self, o: $t) -> $t {
                if cfg!(feature = "algebraic") {
                    self.algebraic_add(o)
                } else {
                    self + o
                }
            }

            #[inline(always)]
            fn fsub(self, o: $t) -> $t {
                if cfg!(feature = "algebraic") {
                    self.algebraic_sub(o)
                } else {
                    self - o
                }
            }

            #[inline(always)]
            fn fmul(self, o: $t) -> $t {
                if cfg!(feature = "algebraic") {
                    self.algebraic_mul(o)
                } else {
                    self * o
                }
            }
        }
    };
}

real!(f32);
real!(f64);

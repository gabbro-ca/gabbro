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
}

macro_rules! real {
    ($t:ty) => {
        impl Real for $t {
            fn of_f64(v: f64) -> $t {
                v as $t
            }
        }
    };
}

real!(f32);
real!(f64);

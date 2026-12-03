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
/// Only a name for a bundle of num-traits bounds (plus `FftNum` for the
/// FFT kernels and `Pod` for byte views), implemented for every type that
/// meets them, so `f32` and `f64` both qualify. Where the C tool computes
/// in double internally for float data, a kernel widens with `x.as_()`
/// and narrows with `T::from_f64(v).unwrap()`, which for floats is a
/// plain `as` cast that never fails (num-traits saturates to +-inf).
pub trait Real: Float + FftNum + Pod + Default + AsPrimitive<f64> {}

impl<T: Float + FftNum + Pod + Default + AsPrimitive<f64>> Real for T {}

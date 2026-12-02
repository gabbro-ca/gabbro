// the sample types a kernel is generic over: f32 and f64.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use bytemuck::Pod;
use num_traits::{AsPrimitive, Float};
use realfft::FftNum;

use crate::Format;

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

/// A sample type RSF can store: a [`Real`] with its native format.
pub trait Sample: Real {
    /// The RSF format of this type in host byte order.
    const FORMAT: Format;
}

impl Sample for f32 {
    const FORMAT: Format = Format::NativeFloat;
}

impl Sample for f64 {
    const FORMAT: Format = Format::NativeDouble;
}

/// The precision a real-valued RSF file holds, for dispatching a tool.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Precision {
    Single,
    Double,
}

impl Precision {
    /// The precision of a real format, or None for anything else.
    pub fn of(f: Format) -> Option<Precision> {
        match f {
            Format::NativeFloat | Format::XdrFloat => Some(Precision::Single),
            Format::NativeDouble => Some(Precision::Double),
            _ => None,
        }
    }
}

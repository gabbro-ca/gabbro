// the sample types a kernel is generic over: f32 and f64.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use std::fmt::Debug;

use realfft::FftNum;

use crate::Format;

/// A real sample type: `f32` or `f64`.
///
/// Kernels are written once over `T: Real`. Where the C tool computes in
/// double internally for float data (as fft1 does), a kernel converts
/// with `to_f64`/`from_f64` and stays bit-identical to C for `T = f32`;
/// where the C tool computes in float, a kernel uses `T` arithmetic.
pub trait Real: num_traits::Float + FftNum + Default + Debug + Send + Sync + 'static {
    /// The RSF format of this type in host byte order.
    const FORMAT: Format;
    /// Bytes per sample.
    const SIZE: usize;

    fn to_f64(self) -> f64;
    fn from_f64(v: f64) -> Self;
    fn read_ne(b: &[u8]) -> Self;
    fn read_be(b: &[u8]) -> Self;
    fn write_ne(self, out: &mut Vec<u8>);
    fn write_be(self, out: &mut Vec<u8>);
}

impl Real for f32 {
    const FORMAT: Format = Format::NativeFloat;
    const SIZE: usize = 4;

    #[inline]
    fn to_f64(self) -> f64 {
        self as f64
    }
    #[inline]
    fn from_f64(v: f64) -> Self {
        v as f32
    }
    #[inline]
    fn read_ne(b: &[u8]) -> Self {
        f32::from_ne_bytes(b.try_into().unwrap())
    }
    #[inline]
    fn read_be(b: &[u8]) -> Self {
        f32::from_be_bytes(b.try_into().unwrap())
    }
    #[inline]
    fn write_ne(self, out: &mut Vec<u8>) {
        out.extend_from_slice(&self.to_ne_bytes())
    }
    #[inline]
    fn write_be(self, out: &mut Vec<u8>) {
        out.extend_from_slice(&self.to_be_bytes())
    }
}

impl Real for f64 {
    const FORMAT: Format = Format::NativeDouble;
    const SIZE: usize = 8;

    #[inline]
    fn to_f64(self) -> f64 {
        self
    }
    #[inline]
    fn from_f64(v: f64) -> Self {
        v
    }
    #[inline]
    fn read_ne(b: &[u8]) -> Self {
        f64::from_ne_bytes(b.try_into().unwrap())
    }
    #[inline]
    fn read_be(b: &[u8]) -> Self {
        f64::from_be_bytes(b.try_into().unwrap())
    }
    #[inline]
    fn write_ne(self, out: &mut Vec<u8>) {
        out.extend_from_slice(&self.to_ne_bytes())
    }
    #[inline]
    fn write_be(self, out: &mut Vec<u8>) {
        out.extend_from_slice(&self.to_be_bytes())
    }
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

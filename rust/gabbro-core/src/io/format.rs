// the element formats a header can name, the sample types RSF stores,
// and samples to and from bytes in a format.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of the format tables in src/libgb/file.c.

use std::borrow::Cow;


use crate::{bail, Result};
use crate::real::Real;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Format {
    NativeFloat,
    NativeComplex,
    NativeInt,
    NativeUchar,
    AsciiFloat,
    XdrFloat,
    NativeDouble,
    NativeShort,
    /// Double complex: no RSF format (C has none), so an RSF writer narrows
    /// it to native_complex; zarr, arrow and numpy hold it as is.
    NativeDoubleComplex,
}

impl Format {
    pub fn name(self) -> &'static str {
        match self {
            Format::NativeFloat => "native_float",
            Format::NativeComplex => "native_complex",
            Format::NativeInt => "native_int",
            Format::NativeUchar => "native_uchar",
            Format::AsciiFloat => "ascii_float",
            Format::XdrFloat => "xdr_float",
            Format::NativeDouble => "native_double",
            Format::NativeShort => "native_short",
            Format::NativeDoubleComplex => "native_double_complex",
        }
    }

    pub fn parse(name: &str) -> Result<Format> {
        Ok(match name {
            "native_float" => Format::NativeFloat,
            "native_complex" => Format::NativeComplex,
            "native_int" => Format::NativeInt,
            "native_uchar" => Format::NativeUchar,
            "ascii_float" => Format::AsciiFloat,
            "xdr_float" => Format::XdrFloat,
            "native_double" => Format::NativeDouble,
            "native_short" => Format::NativeShort,
            _ => bail!("unsupported data_format '{name}'"),
        })
    }

    /// Bytes per element on disk (ascii is held to the 4 of a float).
    pub fn esize(self) -> usize {
        match self {
            Format::NativeUchar => 1,
            Format::NativeShort => 2,
            Format::NativeComplex | Format::NativeDouble => 8,
            Format::NativeDoubleComplex => 16,
            _ => 4,
        }
    }

    /// Float samples a kernel can work on: native or big-endian.
    pub fn is_float(self) -> bool {
        matches!(self, Format::NativeFloat | Format::XdrFloat)
    }
}

/// A sample type RSF can store: a [`Real`] with its native format.
pub trait Sample: Real {
    /// The RSF format of this type in host byte order.
    const FORMAT: Format;
    /// The sample with its bytes in the other order.
    fn swapped(self) -> Self;
}

impl Sample for f32 {
    const FORMAT: Format = Format::NativeFloat;
    fn swapped(self) -> Self {
        f32::from_bits(self.to_bits().swap_bytes())
    }
}

impl Sample for f64 {
    const FORMAT: Format = Format::NativeDouble;
    fn swapped(self) -> Self {
        f64::from_bits(self.to_bits().swap_bytes())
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

/// Reverse each sample's bytes: big-endian (xdr) to native, or back, on a
/// little-endian host. A big-endian host already has xdr's order.
pub(crate) fn swap_bytes<T: Sample>(data: &mut [T]) {
    if cfg!(target_endian = "little") {
        // a whole-word swap per sample, one instruction each and open to
        // vectorizing (a reversal of each sample's bytes as a chunk would
        // need its size as a constant, which a generic T cannot give)
        data.iter_mut().for_each(|x| *x = x.swapped());
    }
}

/// Samples from bytes in `fmt` (native, or big-endian for xdr): borrowed
/// in place when native and aligned, else copied once.
pub fn decode<T: Sample>(bytes: &[u8], fmt: Format) -> Cow<'_, [T]> {
    if fmt == T::FORMAT
        && let Ok(s) = bytemuck::try_cast_slice(bytes) {
            return Cow::Borrowed(s);
        }
    let mut v = vec![T::zero(); bytes.len() / size_of::<T>()];
    let n = size_of_val(v.as_slice());
    bytemuck::cast_slice_mut(&mut v).copy_from_slice(&bytes[..n]);
    if fmt != T::FORMAT {
        swap_bytes(&mut v);
    }
    Cow::Owned(v)
}

/// Bytes in `fmt` from samples: borrowed when `fmt` is native.
pub fn encode<T: Sample>(data: &[T], fmt: Format) -> Cow<'_, [u8]> {
    if fmt == T::FORMAT {
        return Cow::Borrowed(bytemuck::cast_slice(data));
    }
    // one copy, its samples' bytes reversed in place (xdr on a
    // little-endian host; a big-endian host already has its order)
    let mut bytes = bytemuck::cast_slice::<T, u8>(data).to_vec();
    if cfg!(target_endian = "little") {
        let n = size_of::<T>(); // generic, so not a const for as_chunks
        bytes.chunks_exact_mut(n).for_each(<[u8]>::reverse);
    }
    Cow::Owned(bytes)
}


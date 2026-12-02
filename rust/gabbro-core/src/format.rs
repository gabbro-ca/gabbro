// the element formats a header can name, and the axis description.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of the format tables in src/libgb/file.c.

use crate::{bail, Result};

/// The most axes a header describes.
pub const MAX_DIM: usize = 9;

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
            _ => 4,
        }
    }

    /// Float samples a kernel can work on: native or big-endian.
    pub fn is_float(self) -> bool {
        matches!(self, Format::NativeFloat | Format::XdrFloat)
    }
}

/// One axis: sample count, interval, origin, and optional label and unit.
#[derive(Debug, Clone, PartialEq)]
pub struct Axis {
    pub n: i32,
    pub d: f64,
    pub o: f64,
    pub label: Option<String>,
    pub unit: Option<String>,
}

impl Axis {
    pub fn new(n: i32, d: f64, o: f64) -> Self {
        Axis { n, d, o, label: None, unit: None }
    }
}

impl Default for Axis {
    fn default() -> Self {
        Axis::new(1, 1.0, 0.0)
    }
}

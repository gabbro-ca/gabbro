// the element types a cube's samples can have, in memory and in every
// container: what a pipeline carries and what a store, a stream or a numpy
// array holds. How a container spells them on disk (RSF's data_format, its
// xdr and ascii encodings) is that container's business.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

/// An element type, held in host byte order. `C32` and `C64` are complex
/// numbers of two `f32` or two `f64` (numpy's complex64 and complex128).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum Dtype {
    I8,
    I16,
    I32,
    I64,
    U8,
    U16,
    U32,
    U64,
    F32,
    F64,
    C32,
    C64,
}

impl Dtype {
    pub const ALL: [Dtype; 12] = [
        Dtype::I8,
        Dtype::I16,
        Dtype::I32,
        Dtype::I64,
        Dtype::U8,
        Dtype::U16,
        Dtype::U32,
        Dtype::U64,
        Dtype::F32,
        Dtype::F64,
        Dtype::C32,
        Dtype::C64,
    ];

    /// The numpy (and Zarr) name: int8 ... uint64, float32, float64,
    /// complex64, complex128.
    pub fn name(self) -> &'static str {
        match self {
            Dtype::I8 => "int8",
            Dtype::I16 => "int16",
            Dtype::I32 => "int32",
            Dtype::I64 => "int64",
            Dtype::U8 => "uint8",
            Dtype::U16 => "uint16",
            Dtype::U32 => "uint32",
            Dtype::U64 => "uint64",
            Dtype::F32 => "float32",
            Dtype::F64 => "float64",
            Dtype::C32 => "complex64",
            Dtype::C64 => "complex128",
        }
    }

    /// The type a numpy (or Zarr) name gives, if any.
    pub fn from_name(name: &str) -> Option<Dtype> {
        Dtype::ALL.into_iter().find(|d| d.name() == name)
    }

    /// Bytes per element.
    pub fn size(self) -> usize {
        match self {
            Dtype::I8 | Dtype::U8 => 1,
            Dtype::I16 | Dtype::U16 => 2,
            Dtype::I32 | Dtype::U32 | Dtype::F32 => 4,
            Dtype::I64 | Dtype::U64 | Dtype::F64 | Dtype::C32 => 8,
            Dtype::C64 => 16,
        }
    }

    pub fn is_complex(self) -> bool {
        matches!(self, Dtype::C32 | Dtype::C64)
    }
}

impl std::fmt::Display for Dtype {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(self.name())
    }
}

/// The precision of real samples, for dispatching a kernel.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Precision {
    Single,
    Double,
}

impl Precision {
    /// The precision of a real type, or None for anything else.
    pub fn of(d: Dtype) -> Option<Precision> {
        match d {
            Dtype::F32 => Some(Precision::Single),
            Dtype::F64 => Some(Precision::Double),
            _ => None,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn names_go_both_ways() {
        for d in Dtype::ALL {
            assert_eq!(Dtype::from_name(d.name()), Some(d));
        }
        assert_eq!(Dtype::from_name("native_float"), None);
        assert_eq!(Dtype::C32.size(), 8);
    }
}

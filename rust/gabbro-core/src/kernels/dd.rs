// dd: samples converted from one element type to another.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/dd/main.c.

use bytemuck::Pod;
use num_complex::Complex;

use crate::io::{Block, Dtype};

/// The element types dd names, by RSF's names for them.
pub const TYPES: [(&str, Dtype); 6] = [
    ("float", Dtype::F32),
    ("complex", Dtype::C32),
    ("int", Dtype::I32),
    ("uchar", Dtype::U8),
    ("double", Dtype::F64),
    ("short", Dtype::I16),
];

/// The type dd calls `name`.
pub fn type_named(name: &str) -> Option<Dtype> {
    TYPES.iter().find(|(n, _)| *n == name).map(|&(_, d)| d)
}

/// dd's name for `dtype`, or the numpy name of a type dd has none for.
pub fn type_name(dtype: Dtype) -> &'static str {
    TYPES
        .iter()
        .find(|&&(_, d)| d == dtype)
        .map_or(dtype.name(), |(n, _)| n)
}

/// The samples of `b`, of type `from`, as `to`. Every value passes
/// through a complex double, so one rule covers every pair of types and a
/// type a double holds passes exactly (all but 64-bit integers past 2^53,
/// which round). A real sample gains a zero imaginary part, and a complex
/// one made real keeps only its real part. Narrowing to an integer
/// truncates toward zero and saturates at the type's limits, and nan
/// becomes 0, as Rust's `as` has it. A block already of `to` is handed back.
pub fn convert(b: Block, from: Dtype, to: Dtype) -> Block {
    if from == to {
        return b;
    }
    let bytes = b.bytes();
    match from {
        Dtype::I8 => to_type::<i8>(bytes, to),
        Dtype::I16 => to_type::<i16>(bytes, to),
        Dtype::I32 => to_type::<i32>(bytes, to),
        Dtype::I64 => to_type::<i64>(bytes, to),
        Dtype::U8 => to_type::<u8>(bytes, to),
        Dtype::U16 => to_type::<u16>(bytes, to),
        Dtype::U32 => to_type::<u32>(bytes, to),
        Dtype::U64 => to_type::<u64>(bytes, to),
        Dtype::F32 => to_type::<f32>(bytes, to),
        Dtype::F64 => to_type::<f64>(bytes, to),
        Dtype::C32 => to_type::<Complex<f32>>(bytes, to),
        Dtype::C64 => to_type::<Complex<f64>>(bytes, to),
    }
}

/// Samples of `S` in host-order `bytes` as `to`.
fn to_type<S: Sample>(bytes: &[u8], to: Dtype) -> Block {
    match to {
        Dtype::I8 => map::<S, i8>(bytes),
        Dtype::I16 => map::<S, i16>(bytes),
        Dtype::I32 => map::<S, i32>(bytes),
        Dtype::I64 => map::<S, i64>(bytes),
        Dtype::U8 => map::<S, u8>(bytes),
        Dtype::U16 => map::<S, u16>(bytes),
        Dtype::U32 => map::<S, u32>(bytes),
        Dtype::U64 => map::<S, u64>(bytes),
        Dtype::F32 => map::<S, f32>(bytes),
        Dtype::F64 => map::<S, f64>(bytes),
        Dtype::C32 => map::<S, Complex<f32>>(bytes),
        Dtype::C64 => map::<S, Complex<f64>>(bytes),
    }
}

/// Samples of `S` in host-order `bytes` as `D`, in one pass. The bytes of
/// a raw block need not be aligned for `S`, so each sample is read whole.
#[allow(
    clippy::chunks_exact_to_as_chunks,
    reason = "the chunk is a type parameter's size, which as_chunks can't take"
)]
fn map<S: Sample, D: Sample>(bytes: &[u8]) -> Block {
    let v = bytes
        .chunks_exact(size_of::<S>())
        .map(|c| D::from_c64(bytemuck::pod_read_unaligned::<S>(c).to_c64()));
    D::block(v.collect())
}

/// An element type, as dd converts it: to and from a complex double.
trait Sample: Pod {
    fn to_c64(self) -> Complex<f64>;
    fn from_c64(z: Complex<f64>) -> Self;
    /// Samples of this type as a block.
    fn block(v: Vec<Self>) -> Block;
}

/// The integers, held as raw blocks.
macro_rules! integer {
    ($($t:ty),*) => {$(
        impl Sample for $t {
            fn to_c64(self) -> Complex<f64> {
                Complex::new(self as f64, 0.0)
            }
            fn from_c64(z: Complex<f64>) -> Self {
                z.re as $t
            }
            fn block(v: Vec<Self>) -> Block {
                Block::Raw { esize: size_of::<$t>(), bytes: bytemuck::cast_slice(&v).to_vec() }
            }
        }
    )*};
}
integer!(i8, i16, i32, i64, u8, u16, u32, u64);

impl Sample for f32 {
    fn to_c64(self) -> Complex<f64> {
        Complex::new(self.into(), 0.0)
    }
    fn from_c64(z: Complex<f64>) -> Self {
        z.re as f32
    }
    fn block(v: Vec<Self>) -> Block {
        Block::F32(v)
    }
}

impl Sample for f64 {
    fn to_c64(self) -> Complex<f64> {
        Complex::new(self, 0.0)
    }
    fn from_c64(z: Complex<f64>) -> Self {
        z.re
    }
    fn block(v: Vec<Self>) -> Block {
        Block::F64(v)
    }
}

impl Sample for Complex<f32> {
    fn to_c64(self) -> Complex<f64> {
        Complex::new(self.re.into(), self.im.into())
    }
    fn from_c64(z: Complex<f64>) -> Self {
        Complex::new(z.re as f32, z.im as f32)
    }
    fn block(v: Vec<Self>) -> Block {
        Block::C32(v)
    }
}

impl Sample for Complex<f64> {
    fn to_c64(self) -> Complex<f64> {
        self
    }
    fn from_c64(z: Complex<f64>) -> Self {
        z
    }
    fn block(v: Vec<Self>) -> Block {
        Block::C64(v)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn raw_of<T: Pod>(v: &[T]) -> Block {
        Block::Raw {
            esize: size_of::<T>(),
            bytes: bytemuck::cast_slice(v).to_vec(),
        }
    }

    #[test]
    fn narrowing_truncates_saturates_and_zeroes_nan() {
        let b = Block::F32(vec![2.7, -2.7, 1e10, -1e10, f32::NAN, 300.0, -1.0]);
        assert_eq!(
            convert(b.clone(), Dtype::F32, Dtype::I32),
            raw_of(&[2i32, -2, i32::MAX, i32::MIN, 0, 300, -1])
        );
        assert_eq!(
            convert(b.clone(), Dtype::F32, Dtype::I16),
            raw_of(&[2i16, -2, i16::MAX, i16::MIN, 0, 300, -1])
        );
        assert_eq!(
            convert(b.clone(), Dtype::F32, Dtype::U8),
            raw_of(&[2u8, 0, 255, 0, 0, 255, 0])
        );
    }

    #[test]
    fn complex_keeps_the_real_part_and_reals_gain_a_zero_one() {
        let z = Block::C32(vec![Complex::new(1.5, -2.0), Complex::new(-3.0, 4.0)]);
        assert_eq!(
            convert(z.clone(), Dtype::C32, Dtype::F64),
            Block::F64(vec![1.5, -3.0])
        );
        let i = raw_of(&[7i16, -8]);
        assert_eq!(
            convert(i.clone(), Dtype::I16, Dtype::C32),
            Block::C32(vec![Complex::new(7.0, 0.0), Complex::new(-8.0, 0.0)])
        );
    }

    #[test]
    fn int_to_double_and_back_is_exact() {
        let i = raw_of(&[i32::MIN, -1, 0, 1, i32::MAX]);
        let d = convert(i.clone(), Dtype::I32, Dtype::F64);
        assert_eq!(
            d,
            Block::F64(vec![i32::MIN as f64, -1.0, 0.0, 1.0, i32::MAX as f64])
        );
        assert_eq!(convert(d.clone(), Dtype::F64, Dtype::I32), i);
    }
}

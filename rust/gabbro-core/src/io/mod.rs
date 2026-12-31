// everything about files: the element types and samples, the standard
// streams, and reading and writing RSF (rsf/), Zarr stores and Arrow
// streams. the kernels and the model (Axis, Meta) never depend on this
// module.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

pub mod any;
pub mod arrow;
pub mod block;
pub mod dtype;
pub mod rsf;
pub mod stream;
pub mod zarr;

use crate::Result;
use crate::meta::Meta;

/// Where samples come from: a file or pipe, a store, or bytes in memory.
pub trait Source {
    /// Fill `buf` with the next bytes, or fail if they run out.
    fn read(&mut self, buf: &mut [u8]) -> Result<()>;

    /// After the last read: fail if the input has more than was read, or
    /// did not end the way a finished writer ends it.
    fn end(&mut self) -> Result<()> {
        Ok(())
    }
}

/// How an output writes a NaN (ADR 0083, amended for issue #707): a tool
/// that computes samples writes every one as the one pattern, quiet, sign
/// clear and no payload, since the sign and payload of a NaN an operation
/// makes are the cpu's; a tool that only moves samples keeps each as it
/// came.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Nans {
    #[default]
    One,
    Kept,
}

/// The one NaN of a float: quiet, sign clear, no payload.
pub const NAN32: u32 = 0x7FC0_0000;
/// The one NaN of a double.
pub const NAN64: u64 = 0x7FF8_0000_0000_0000;

/// Every NaN in `bytes`, samples of `dtype` in host order, written as the
/// one pattern (each part of a complex sample alike). Other types hold no
/// NaN and are left as they are. Every sample is written back, a NaN or
/// not, so the loop is a select rather than a conditional store, and the
/// test is `is_nan`: baseline x86-64 left a select on the masked unsigned
/// compare scalar, and has no 64-bit integer compare at all. A compare
/// leaves its operand's bits alone, and a sample that isn't a NaN is
/// written back as the integer read, so its bits never pass through a
/// float register.
pub fn one_nan(dtype: Dtype, bytes: &mut [u8]) {
    debug_assert_eq!(bytes.len() % dtype.size(), 0, "a part of a sample");
    match dtype {
        Dtype::F32 | Dtype::C32 => {
            for c in bytes.as_chunks_mut::<4>().0 {
                let b = u32::from_ne_bytes(*c);
                *c = if f32::from_bits(b).is_nan() { NAN32 } else { b }.to_ne_bytes();
            }
        }
        Dtype::F64 | Dtype::C64 => {
            for c in bytes.as_chunks_mut::<8>().0 {
                let b = u64::from_ne_bytes(*c);
                *c = if f64::from_bits(b).is_nan() { NAN64 } else { b }.to_ne_bytes();
            }
        }
        _ => {}
    }
}

/// Where samples go: an RSF file or pipe, a store, or memory.
pub trait Sink {
    /// How the samples' NaNs are written; [`Nans::One`] unless the caller
    /// says the samples were only moved. A sink that writes its samples
    /// as given (an RSF or store writer used on its own) ignores it.
    fn nans(&mut self, nans: Nans) {
        let _ = nans;
    }

    /// The output's header, before any samples, which are `dtype` in host
    /// order. A sink that can't hold `dtype` refuses it here.
    fn start(&mut self, m: &Meta, dtype: Dtype) -> Result<()>;
    fn write(&mut self, bytes: &[u8]) -> Result<()>;

    /// Write a block of samples. A sink that can keep the block's memory
    /// (an arrow stream) takes it whole; the rest write its bytes.
    fn write_block(&mut self, b: Block) -> Result<()> {
        self.write(b.bytes())
    }
}

pub use any::{Container, Reader, Writer};
pub use block::Block;
pub use dtype::{Dtype, Precision};
pub use rsf::{Encoding, Layout, RsfIn, RsfOut, default_scratch};

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_nan_becomes_the_one_and_nothing_else_moves() {
        let f = [
            0x7FC0_0001u32,
            0xFFC0_0000,
            0x7F80_0001,
            0xFF80_0000,
            0x8000_0000,
            1,
        ];
        let mut b: Vec<u8> = f.iter().flat_map(|x| x.to_ne_bytes()).collect();
        one_nan(Dtype::C32, &mut b);
        let got: Vec<u32> = b
            .as_chunks::<4>()
            .0
            .iter()
            .map(|&c| u32::from_ne_bytes(c))
            .collect();
        assert_eq!(got, [NAN32, NAN32, NAN32, 0xFF80_0000, 0x8000_0000, 1]);
        let d = [
            0xFFF0_0000_0000_0001u64,
            0x7FF0_0000_0000_0000,
            0x7FF8_0000_0000_0000,
        ];
        let mut b: Vec<u8> = d.iter().flat_map(|x| x.to_ne_bytes()).collect();
        one_nan(Dtype::F64, &mut b);
        let got: Vec<u64> = b
            .as_chunks::<8>()
            .0
            .iter()
            .map(|&c| u64::from_ne_bytes(c))
            .collect();
        assert_eq!(got, [NAN64, 0x7FF0_0000_0000_0000, NAN64]);
        // long enough for the vector loop and its leftover, with NaNs,
        // infinities, zeros and subnormals at both ends and in between
        let keep32 = [
            0x3F80_0000u32,
            0x8000_0000,
            0x0000_0001,
            0x807F_FFFF,
            0x7F80_0000,
            0xFF80_0000,
        ];
        let nan32 = [0x7FC0_0001u32, 0xFF80_0001, 0x7F80_0001, 0xFFFF_FFFF];
        let f: Vec<u32> = (0..37)
            .map(|i| {
                if i % 3 == 0 {
                    nan32[i % 4]
                } else {
                    keep32[i % 6]
                }
            })
            .collect();
        let mut b: Vec<u8> = f.iter().flat_map(|x| x.to_ne_bytes()).collect();
        one_nan(Dtype::F32, &mut b);
        for (&x, c) in f.iter().zip(b.as_chunks::<4>().0) {
            let want = if f32::from_bits(x).is_nan() { NAN32 } else { x };
            assert_eq!(u32::from_ne_bytes(*c), want, "{x:#x}");
        }
        let keep64 = [
            0x3FF0_0000_0000_0000u64,
            0x8000_0000_0000_0000,
            0x0000_0000_0000_0001,
            0x800F_FFFF_FFFF_FFFF,
            0x7FF0_0000_0000_0000,
            0xFFF0_0000_0000_0000,
        ];
        let nan64 = [
            0x7FF8_0000_0000_0001u64,
            0xFFF0_0000_0000_0001,
            0x7FF0_0000_0000_0001,
            0xFFFF_FFFF_FFFF_FFFF,
        ];
        let d: Vec<u64> = (0..37)
            .map(|i| {
                if i % 3 == 0 {
                    nan64[i % 4]
                } else {
                    keep64[i % 6]
                }
            })
            .collect();
        let mut b: Vec<u8> = d.iter().flat_map(|x| x.to_ne_bytes()).collect();
        one_nan(Dtype::F64, &mut b);
        for (&x, c) in d.iter().zip(b.as_chunks::<8>().0) {
            let want = if f64::from_bits(x).is_nan() { NAN64 } else { x };
            assert_eq!(u64::from_ne_bytes(*c), want, "{x:#x}");
        }
        // integers hold no nan
        let mut b = 0xFFFF_FFFFu32.to_ne_bytes();
        one_nan(Dtype::I32, &mut b);
        assert_eq!(b, 0xFFFF_FFFFu32.to_ne_bytes());
    }
}

// samples in memory, in the type their format holds: what a pipeline
// carries between its steps and hands to a sink.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use std::borrow::Cow;

use num_complex::Complex;

use super::format::{decode, encode, swap_bytes, Format};
use super::Source;
use crate::{bail, Result};

/// Samples in the type a format holds: float for native and xdr float
/// (held native), double, float complex, double complex, or raw elements of any other
/// format (which only the steps that move samples take).
#[derive(Debug, Clone, PartialEq)]
pub enum Block {
    F32(Vec<f32>),
    F64(Vec<f64>),
    C32(Vec<Complex<f32>>),
    C64(Vec<Complex<f64>>),
    Raw { esize: usize, bytes: Vec<u8> },
}

impl Block {
    /// An empty block of the type `fmt` holds.
    pub fn empty(fmt: Format) -> Block {
        match fmt {
            Format::NativeFloat | Format::XdrFloat => Block::F32(Vec::new()),
            Format::NativeDouble => Block::F64(Vec::new()),
            Format::NativeComplex => Block::C32(Vec::new()),
            Format::NativeDoubleComplex => Block::C64(Vec::new()),
            f => Block::Raw { esize: f.esize(), bytes: Vec::new() },
        }
    }

    /// Samples from bytes in `fmt`.
    pub fn decode(fmt: Format, bytes: &[u8]) -> Block {
        match fmt {
            Format::NativeFloat | Format::XdrFloat => Block::F32(decode::<f32>(bytes, fmt).into_owned()),
            Format::NativeDouble => Block::F64(decode::<f64>(bytes, fmt).into_owned()),
            Format::NativeComplex => Block::C32(collect(bytes)),
            Format::NativeDoubleComplex => Block::C64(collect(bytes)),
            f => Block::Raw { esize: f.esize(), bytes: bytes.to_vec() },
        }
    }

    /// `n` samples of `fmt` read from `src` straight into the block.
    pub(crate) fn read(src: &mut dyn Source, fmt: Format, n: usize) -> Result<Block> {
        let mut b = Block::empty(fmt);
        match &mut b {
            Block::F32(v) => {
                v.resize(n, 0.0);
                src.read(bytemuck::cast_slice_mut(v))?;
                if fmt == Format::XdrFloat {
                    swap_bytes(v);
                }
            }
            Block::F64(v) => {
                v.resize(n, 0.0);
                src.read(bytemuck::cast_slice_mut(v))?;
            }
            Block::C32(v) => {
                v.resize(n, Complex::new(0.0, 0.0));
                src.read(bytemuck::cast_slice_mut(v))?;
            }
            Block::C64(v) => {
                v.resize(n, Complex::new(0.0, 0.0));
                src.read(bytemuck::cast_slice_mut(v))?;
            }
            Block::Raw { esize, bytes } => {
                bytes.resize(n * *esize, 0);
                src.read(bytes)?;
            }
        }
        Ok(b)
    }

    /// The bytes in `fmt` (xdr swapped back to big-endian).
    pub fn encode(&self, fmt: Format) -> Cow<'_, [u8]> {
        match self {
            Block::F32(v) => encode(v, fmt),
            Block::F64(v) => encode(v, fmt),
            Block::C32(v) => Cow::Borrowed(bytemuck::cast_slice(v)),
            // narrowed for RSF, which has no double complex: each part rounded once
            Block::C64(v) if fmt == Format::NativeComplex => {
                let narrow: Vec<Complex<f32>> = v.iter().map(|c| Complex::new(c.re as f32, c.im as f32)).collect();
                Cow::Owned(bytemuck::cast_slice(&narrow).to_vec())
            }
            Block::C64(v) => Cow::Borrowed(bytemuck::cast_slice(v)),
            Block::Raw { bytes, .. } => Cow::Borrowed(bytes),
        }
    }

    /// The samples' bytes in host order.
    pub fn bytes(&self) -> &[u8] {
        match self {
            Block::F32(v) => bytemuck::cast_slice(v),
            Block::F64(v) => bytemuck::cast_slice(v),
            Block::C32(v) => bytemuck::cast_slice(v),
            Block::C64(v) => bytemuck::cast_slice(v),
            Block::Raw { bytes, .. } => bytes,
        }
    }

    /// The samples' bytes in host order, to write into.
    pub fn bytes_mut(&mut self) -> &mut [u8] {
        match self {
            Block::F32(v) => bytemuck::cast_slice_mut(v),
            Block::F64(v) => bytemuck::cast_slice_mut(v),
            Block::C32(v) => bytemuck::cast_slice_mut(v),
            Block::C64(v) => bytemuck::cast_slice_mut(v),
            Block::Raw { bytes, .. } => bytes,
        }
    }

    /// A block of this one's type and length, all zeros.
    pub fn zeroed_like(&self) -> Block {
        match self {
            Block::F32(v) => Block::F32(vec![0.0; v.len()]),
            Block::F64(v) => Block::F64(vec![0.0; v.len()]),
            Block::C32(v) => Block::C32(vec![Complex::new(0.0, 0.0); v.len()]),
            Block::C64(v) => Block::C64(vec![Complex::new(0.0, 0.0); v.len()]),
            Block::Raw { esize, bytes } => Block::Raw { esize: *esize, bytes: vec![0; bytes.len()] },
        }
    }

    /// Bytes per sample.
    pub fn esize(&self) -> usize {
        match self {
            Block::F32(_) => 4,
            Block::F64(_) | Block::C32(_) => 8,
            Block::C64(_) => 16,
            Block::Raw { esize, .. } => *esize,
        }
    }

    /// The number of samples.
    pub fn len(&self) -> usize {
        self.bytes().len() / self.esize()
    }

    pub fn is_empty(&self) -> bool {
        self.len() == 0
    }

    /// Move `other`'s samples onto the end of this block.
    pub(crate) fn append(&mut self, other: Block) -> Result<()> {
        match (self, other) {
            (Block::F32(a), Block::F32(b)) => a.extend(b),
            (Block::F64(a), Block::F64(b)) => a.extend(b),
            (Block::C32(a), Block::C32(b)) => a.extend(b),
            (Block::C64(a), Block::C64(b)) => a.extend(b),
            (Block::Raw { bytes: a, .. }, Block::Raw { bytes: b, .. }) => a.extend(b),
            _ => bail!("a step changed its sample type mid-stream"),
        }
        Ok(())
    }

    /// A copy of `n` samples from sample `at` (fewer at the end).
    pub(crate) fn slice(&self, at: usize, n: usize) -> Block {
        fn part<T: Clone>(v: &[T], at: usize, n: usize) -> Vec<T> {
            v.iter().skip(at).take(n).cloned().collect()
        }
        match self {
            Block::F32(v) => Block::F32(part(v, at, n)),
            Block::F64(v) => Block::F64(part(v, at, n)),
            Block::C32(v) => Block::C32(part(v, at, n)),
            Block::C64(v) => Block::C64(part(v, at, n)),
            Block::Raw { esize, bytes } => Block::Raw { esize: *esize, bytes: part(bytes, at * esize, n * esize) },
        }
    }
}

/// Host-order bytes as samples of `T`, copied (the bytes need not be
/// aligned for `T`).
fn collect<T: bytemuck::Pod>(bytes: &[u8]) -> Vec<T> {
    let n = bytes.len() / size_of::<T>();
    let mut v = vec![T::zeroed(); n];
    bytemuck::cast_slice_mut(&mut v).copy_from_slice(&bytes[..n * size_of::<T>()]);
    v
}


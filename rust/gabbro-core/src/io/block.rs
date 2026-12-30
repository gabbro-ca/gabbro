// samples in memory, in their element type: what a pipeline
// carries between its steps and hands to a sink.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use num_complex::Complex;

use super::Source;
use super::dtype::Dtype;
use crate::{Result, bail};

/// Samples of a type, in host order: float, double, float complex, double
/// complex, or raw elements of any other type (which only the steps that
/// move samples take).
#[derive(Debug, Clone, PartialEq)]
pub enum Block {
    F32(Vec<f32>),
    F64(Vec<f64>),
    C32(Vec<Complex<f32>>),
    C64(Vec<Complex<f64>>),
    Raw { esize: usize, bytes: Vec<u8> },
}

impl Block {
    /// An empty block of `dtype`.
    pub fn empty(dtype: Dtype) -> Block {
        match dtype {
            Dtype::F32 => Block::F32(Vec::new()),
            Dtype::F64 => Block::F64(Vec::new()),
            Dtype::C32 => Block::C32(Vec::new()),
            Dtype::C64 => Block::C64(Vec::new()),
            d => Block::Raw {
                esize: d.size(),
                bytes: Vec::new(),
            },
        }
    }

    /// Samples of `dtype` from host-order bytes.
    pub fn decode(dtype: Dtype, bytes: &[u8]) -> Block {
        match dtype {
            Dtype::F32 => Block::F32(collect(bytes)),
            Dtype::F64 => Block::F64(collect(bytes)),
            Dtype::C32 => Block::C32(collect(bytes)),
            Dtype::C64 => Block::C64(collect(bytes)),
            d => Block::Raw {
                esize: d.size(),
                bytes: bytes.to_vec(),
            },
        }
    }

    /// `n` samples of `dtype` read from `src` straight into the block.
    pub(crate) fn read(src: &mut dyn Source, dtype: Dtype, n: usize) -> Result<Block> {
        let mut b = Block::empty(dtype);
        match &mut b {
            Block::F32(v) => v.resize(n, 0.0),
            Block::F64(v) => v.resize(n, 0.0),
            Block::C32(v) => v.resize(n, Complex::new(0.0, 0.0)),
            Block::C64(v) => v.resize(n, Complex::new(0.0, 0.0)),
            Block::Raw { esize, bytes } => bytes.resize(n * *esize, 0),
        }
        src.read(b.bytes_mut())?;
        Ok(b)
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

    /// Every NaN written as the one pattern ([`super::one_nan`]); a raw
    /// block, of integers, holds none.
    pub fn one_nan(&mut self) {
        let dtype = match self {
            Block::F32(_) => Dtype::F32,
            Block::F64(_) => Dtype::F64,
            Block::C32(_) => Dtype::C32,
            Block::C64(_) => Dtype::C64,
            Block::Raw { .. } => return,
        };
        super::one_nan(dtype, self.bytes_mut());
    }

    /// A block of this one's type and length, all zeros.
    pub fn zeroed_like(&self) -> Block {
        match self {
            Block::F32(v) => Block::F32(vec![0.0; v.len()]),
            Block::F64(v) => Block::F64(vec![0.0; v.len()]),
            Block::C32(v) => Block::C32(vec![Complex::new(0.0, 0.0); v.len()]),
            Block::C64(v) => Block::C64(vec![Complex::new(0.0, 0.0); v.len()]),
            Block::Raw { esize, bytes } => Block::Raw {
                esize: *esize,
                bytes: vec![0; bytes.len()],
            },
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

    /// The samples from `at` on, moved to a new block, leaving the first
    /// `at` here (the tail is copied, the head stays where it is).
    pub(crate) fn split_off(&mut self, at: usize) -> Block {
        match self {
            Block::F32(v) => Block::F32(v.split_off(at)),
            Block::F64(v) => Block::F64(v.split_off(at)),
            Block::C32(v) => Block::C32(v.split_off(at)),
            Block::C64(v) => Block::C64(v.split_off(at)),
            Block::Raw { esize, bytes } => Block::Raw {
                esize: *esize,
                bytes: bytes.split_off(at * *esize),
            },
        }
    }

    /// `other` onto the end of this block, moved in whole when this one is
    /// empty.
    pub(crate) fn extend(&mut self, other: Block) -> Result<()> {
        if self.is_empty() {
            *self = other;
            return Ok(());
        }
        self.append(other)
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
            Block::Raw { esize, bytes } => Block::Raw {
                esize: *esize,
                bytes: part(bytes, at * esize, n * esize),
            },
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

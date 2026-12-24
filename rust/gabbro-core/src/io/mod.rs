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

use crate::meta::Meta;
use crate::Result;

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

/// Where samples go: an RSF file or pipe, a store, or memory.
pub trait Sink {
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

pub use dtype::{Dtype, Precision};
pub use any::{Container, Reader, Writer};
pub use block::Block;
pub use rsf::{default_scratch, Encoding, Layout, RsfIn, RsfOut};

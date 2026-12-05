// everything about files: the element formats and samples, the standard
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
pub mod format;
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
    /// The output's header, before any samples. Returns the format the
    /// sink takes the samples in: `fmt`, or a native equivalent (a store
    /// holds an xdr float as a native one).
    fn start(&mut self, m: &Meta, fmt: Format) -> Result<Format>;
    fn write(&mut self, bytes: &[u8]) -> Result<()>;

    /// Write a block of samples, in `fmt` (what `start` returned). A sink
    /// that can keep the block's memory (an arrow stream) takes it whole;
    /// the rest write its bytes.
    fn write_block(&mut self, b: Block, fmt: Format) -> Result<()> {
        self.write(&b.encode(fmt))
    }
}

pub use format::{decode, encode, Format, Precision, Sample};
pub use any::{Container, Reader, Writer};
pub use block::Block;
pub use rsf::{Layout, RsfIn, RsfOut};

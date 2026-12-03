// everything about files: the element formats and samples, the header
// grammar and the Header, the standard streams, where binaries go under
// GB_DATAPATH, and reading and writing RSF. the kernels and the model
// (Axis, Meta) never depend on this module.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

pub mod any;
pub mod datapath;
pub mod format;
pub mod grammar;
pub mod header;
pub mod read;
pub mod stream;
pub mod write;
pub mod zarr;

use crate::meta::Meta;
use crate::Result;

/// Where samples come from: a file or pipe, a store, or bytes in memory.
pub trait Source {
    /// Fill `buf` with the next bytes, or fail if they run out.
    fn read(&mut self, buf: &mut [u8]) -> Result<()>;
}

/// Where samples go: an RSF file or pipe, a store, or memory.
pub trait Sink {
    /// The output's header, before any samples. Returns the format the
    /// sink takes the samples in: `fmt`, or a native equivalent (a store
    /// holds an xdr float as a native one).
    fn start(&mut self, m: &Meta, fmt: Format) -> Result<Format>;
    fn write(&mut self, bytes: &[u8]) -> Result<()>;
}

pub use format::{decode, encode, Format, Precision, Sample};
pub use header::{is_reserved, Header};
pub use any::{Reader, Writer};
pub use read::Input;
pub use write::{Layout, Output};

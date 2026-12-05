// RSF: the header text grammar and the Header, where binaries go under
// GB_DATAPATH, and reading and writing RSF files and pipes.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

mod datapath;
pub mod grammar;
mod header;
mod read;
mod write;

pub use header::{is_reserved, Header};
pub use read::RsfIn;
pub use write::{Layout, RsfOut};

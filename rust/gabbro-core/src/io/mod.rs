// everything about files: the element formats and samples, the header
// grammar and the Header, the standard streams, where binaries go under
// GB_DATAPATH, and reading and writing RSF. the kernels and the model
// (Axis, Meta) never depend on this module.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

pub mod datapath;
pub mod format;
pub mod grammar;
pub mod header;
pub mod read;
pub mod stream;
pub mod write;

pub use format::{decode, encode, Format, Precision, Sample};
pub use header::{is_reserved, Header};
pub use read::Input;
pub use write::{Layout, Output};

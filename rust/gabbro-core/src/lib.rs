// gabbro-core: RSF I/O and seismic processing kernels, as a library.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

//! The core of the Rust spike. Kernels are plain functions over slices in
//! RSF order (axis 1 fastest), so the command-line tools and the Python
//! bindings call the same code; `rsf` reads and writes the files.

pub mod error;
pub mod fmt;
pub mod format;
pub mod header;
pub mod kernels;
pub mod meta;
pub mod mem;
pub mod real;
pub mod rsf;

pub use error::{Error, Result};
pub use format::{Axis, Format, MAX_DIM};
pub use real::{Precision, Real, Sample};
pub use meta::Meta;
pub use rsf::{Header, Input, Layout, Output};

/// The version stamped into history lines.
pub const VERSION: &str = env!("CARGO_PKG_VERSION");

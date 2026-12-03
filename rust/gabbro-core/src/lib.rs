// gabbro-core: RSF I/O and seismic processing kernels, as a library.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

//! The core of the Rust spike, in layers that only depend downward:
//!
//! * the model: an [`Axis`] and a hypercube's [`Meta`] (axes, free keys,
//!   history), with no knowledge of any file format;
//! * the kernels (`kernels`): plain functions over slices in RSF order
//!   (axis 1 fastest), plus each tool's rule from one `Meta` to the next;
//! * `io`: RSF files, their headers, the standard streams and GB_DATAPATH;
//! * `pipeline`: a chain of tools run in one pass, fusing the steps that
//!   work on whole traces (it is the one layer that uses both of the above).
//!
//! The command-line tools and the Python bindings call the same code.

pub mod axis;
pub mod error;
pub mod fmt;
pub mod io;
pub mod kernels;
pub mod mem;
pub mod meta;
pub mod pipeline;
pub mod real;

pub use axis::{Axis, MAX_DIM};
pub use error::{Error, ErrorKind, Result};
pub use io::{Format, Header, Input, Layout, Output, Precision, Sample};
pub use meta::{Kv, Meta};
pub use real::Real;

/// The version stamped into history lines.
pub const VERSION: &str = env!("CARGO_PKG_VERSION");

// gabbro-core: RSF I/O and seismic processing kernels, as a library.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

//! The core of the Rust spike, in layers that only depend downward:
//!
//! * the model: an [`Axis`] and a hypercube's [`Meta`] (axes, free keys,
//!   history), with no knowledge of any file format;
//! * the kernels (`kernels`): plain functions over slices with axis 1
//!   fastest, plus each tool's rule from one `Meta` to the next;
//! * `io`: RSF files, Zarr stores and Arrow streams, the element types,
//!   the standard streams and where a split RSF binary goes;
//! * `pipeline`: a chain of tools run in one pass, fusing the steps that
//!   work on whole traces (it is the one layer that uses both of the above).
//!
//! The command-line tools and the Python bindings call the same code.

pub mod axis;
pub mod error;
pub mod expr;
pub mod io;
pub mod kernels;
pub mod lanes;
pub mod mem;
pub mod meta;
pub mod pipeline;
pub mod positive;
pub mod real;
pub mod token;

pub use axis::Axis;
pub use error::{Error, ErrorKind, Result};
pub use io::{Dtype, Encoding, Layout, Precision, RsfIn, RsfOut, default_scratch};
pub use meta::{Kv, MAX_AXES, Meta, Value};
pub use positive::Positive;
pub use real::Real;

/// The version stamped into history lines and `--version`: the crate's,
/// with `+lanes<n>` when the build changed the lanes of the fixed-order
/// sums (`GABBRO_SUM_LANES`, see [`lanes`]), whose last bits it changes.
pub const VERSION: &str = env!("GABBRO_VERSION");

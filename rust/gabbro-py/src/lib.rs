// python bindings over gabbro-core: the same kernels as the gb tools, called
// in process on numpy arrays (memmaps included), and the same header rules
// through a Cube that wraps the core's Meta.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

//! Axis numbering follows RSF, as the tools do: axis 1 is the fastest
//! (numpy's last) axis, so `rect={1: 5}` smooths along `a.shape[-1]`.
//! Per-axis arguments take `{axis: value}` or a sequence by axis, as the
//! CLI takes `--rect 1=5`.
//!
//! Every function takes a plain array or a cube. A plain array gives back
//! a plain array. A `Cube`, an RSF file object (`gabbro.io.rsf.RsfFile`)
//! or a path gives back a `Cube` whose axes and keys come from the same
//! core function the `gb` tool uses for its header (`fft1::forward_meta`,
//! `window::window_meta`, ...), plus a history line for the call.
//!
//! A native, C-contiguous, aligned float32 or float64 array (a memmap
//! included) is used in place. Anything else (a big-endian `xdr_float`
//! memmap, a misaligned packed one, a strided or Fortran-ordered view, ints,
//! a list) is converted once with `np.require` first.

mod arrays;
mod pipeline;
mod cube;
mod io;
mod tools;

use gabbro_core::VERSION;
use pyo3::exceptions::{PyMemoryError, PyOSError, PyValueError};
use pyo3::prelude::*;

use crate::pipeline::chain;
use crate::cube::{Cube, PyAxis};
use crate::io::open;
use crate::tools::{bandpass, fft1, ifft1, smooth, transp, window};

/// A core error as the python exception for its kind: a refused input or
/// request is ValueError, a failed file or stream OSError, memory that
/// could not be had MemoryError.
pub(crate) fn err(e: gabbro_core::Error) -> PyErr {
    use gabbro_core::ErrorKind;
    let msg = e.message().to_string();
    match e.kind() {
        ErrorKind::Invalid => PyValueError::new_err(msg),
        ErrorKind::Io => PyOSError::new_err(msg),
        ErrorKind::OutOfMemory => PyMemoryError::new_err(msg),
    }
}

/// RSF counts (axis 1 first) of a numpy shape.
pub(crate) fn rsf_shape(shape: &[usize]) -> Vec<usize> {
    shape.iter().rev().copied().collect()
}

#[pymodule]
fn _gabbro_rs(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("__version__", VERSION)?;
    m.add_class::<PyAxis>()?;
    m.add_class::<Cube>()?;
    m.add_function(wrap_pyfunction!(open, m)?)?;
    m.add_function(wrap_pyfunction!(window, m)?)?;
    m.add_function(wrap_pyfunction!(smooth, m)?)?;
    m.add_function(wrap_pyfunction!(bandpass, m)?)?;
    m.add_function(wrap_pyfunction!(fft1, m)?)?;
    m.add_function(wrap_pyfunction!(ifft1, m)?)?;
    m.add_function(wrap_pyfunction!(transp, m)?)?;
    m.add_function(wrap_pyfunction!(chain, m)?)?;
    Ok(())
}

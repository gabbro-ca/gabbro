// numpy arrays to and from the bytes a pipeline carries: an array's bytes
// in C order, and an array over a pipeline's result.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use numpy::{
    PyArray, PyArrayDescr, PyReadonlyArrayDyn, PyUntypedArray, PyUntypedArrayMethods, dtype,
};
use pyo3::prelude::*;

/// numpy's `require(a, dtype, ["C", "A"])`: `a` itself when it is already
/// a native, C-contiguous, aligned array of the dtype (or of any dtype, for
/// `None`), else a converted copy.
pub(crate) fn require<'py>(
    py: Python<'py>,
    a: &Bound<'py, PyAny>,
    dt: Option<Bound<'py, PyAny>>,
) -> PyResult<Bound<'py, PyAny>> {
    py.import("numpy")?
        .call_method1("require", (a, dt, ["C", "A"]))
}

/// The files `a`'s memory is mapped from: an `np.memmap`, or a view of
/// one (found down the `.base` chain), which an output must not
/// overwrite while `a` still reads it.
pub(crate) fn mapped_files(a: &Bound<'_, PyAny>) -> PyResult<Vec<std::path::PathBuf>> {
    let mut out = Vec::new();
    let mut cur = Some(a.clone());
    // a base chain is short; the bound only guards against a cycle
    for _ in 0..64 {
        let Some(x) = cur else { break };
        if let Ok(f) = x.getattr("filename")
            && !f.is_none()
            && let Ok(p) = f.extract()
        {
            out.push(p);
        }
        cur = x.getattr("base").ok().filter(|b| !b.is_none());
    }
    Ok(out)
}

/// The bytes, dtype and shape of `a` (any dtype) as a C-contiguous array.
pub(crate) type RawBytes<'py> = (
    PyReadonlyArrayDyn<'py, u8>,
    Bound<'py, PyArrayDescr>,
    Vec<usize>,
);

pub(crate) fn raw_bytes<'py>(py: Python<'py>, a: &Bound<'py, PyAny>) -> PyResult<RawBytes<'py>> {
    let arr = match a.cast::<PyUntypedArray>() {
        Ok(x) if x.is_c_contiguous() && x.is_aligned() => a.clone(),
        _ => require(py, a, None)?,
    };
    let x = arr.cast::<PyUntypedArray>()?;
    let (dt, shape) = (x.dtype(), x.shape().to_vec());
    let bytes = arr
        .call_method1("view", (dtype::<u8>(py),))?
        .call_method1("reshape", (-1,))?;
    Ok((bytes.extract()?, dt, shape))
}

pub(crate) fn from_bytes<'py>(
    py: Python<'py>,
    data: Vec<u8>,
    dtype: &Bound<'py, PyArrayDescr>,
    shape: Vec<usize>,
) -> PyResult<Bound<'py, PyAny>> {
    let flat = PyArray::from_vec(py, data).into_any();
    flat.call_method1("view", (dtype,))?
        .call_method1("reshape", (shape,))
}

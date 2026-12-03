// borrowing numpy arrays for a kernel: in place when C-contiguous,
// aligned and native, else converted once; and the keyword helpers.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.


use gabbro_core::{Real, MAX_DIM};
use numpy::{
    dtype, BorrowError, Element, PyArray, PyArrayDescr, PyArrayDescrMethods, PyArrayDyn, PyArrayMethods,
    PyReadonlyArrayDyn, PyReadwriteArrayDyn, PyUntypedArray, PyUntypedArrayMethods,
};
use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyDict;

use crate::err;

/// A real array in the precision its kernel runs at.
pub(crate) enum Arr<'py> {
    F32(PyReadonlyArrayDyn<'py, f32>),
    F64(PyReadonlyArrayDyn<'py, f64>),
}

/// numpy's `require(a, dtype, ["C", "A"])`: `a` itself when it is already
/// a native, C-contiguous, aligned array of the dtype (or of any dtype, for
/// `None`), else a converted copy.
pub(crate) fn require<'py>(py: Python<'py>, a: &Bound<'py, PyAny>, dt: Option<Bound<'py, PyAny>>) -> PyResult<Bound<'py, PyAny>> {
    py.import("numpy")?.call_method1("require", (a, dt, ["C", "A"]))
}

/// `a` as a C-contiguous, aligned array of `T`: in place when it already is
/// one, so a kernel can take it as a slice in RSF order. `as_slice` alone
/// is not enough, since it also accepts a Fortran-ordered array.
pub(crate) fn c_array<'py, T: Element>(py: Python<'py>, a: &Bound<'py, PyAny>) -> PyResult<PyReadonlyArrayDyn<'py, T>> {
    if let Ok(x) = a.cast::<PyArrayDyn<T>>()
        && x.is_c_contiguous()
        && x.is_aligned()
    {
        return Ok(x.try_readonly()?);
    }
    require(py, a, Some(dtype::<T>(py).into_any()))?.extract()
}

/// Whether an input should run in double: a float64 array, or a Python
/// sequence (its floats are doubles). Other floats and ints run in float.
pub(crate) fn wide(a: &Bound<'_, PyAny>, complex: bool) -> PyResult<bool> {
    let Ok(x) = a.cast::<PyUntypedArray>() else { return Ok(true) };
    let dt = x.dtype();
    match (dt.kind(), complex) {
        (b'f', false) => Ok(dt.itemsize() == 8),
        (b'i' | b'u', false) => Ok(false),
        (b'c', true) => Ok(dt.itemsize() == 16),
        (b'f' | b'i' | b'u', true) => Ok(dt.itemsize() == 8),
        _ => Err(PyTypeError::new_err(format!(
            "{} data only, not dtype {dt}",
            if complex { "complex" } else { "real (float or double)" }
        ))),
    }
}

pub(crate) fn real_array<'py>(py: Python<'py>, a: &Bound<'py, PyAny>) -> PyResult<Arr<'py>> {
    Ok(if wide(a, false)? { Arr::F64(c_array(py, a)?) } else { Arr::F32(c_array(py, a)?) })
}

pub(crate) fn kw<'py, T>(kwargs: Option<&Bound<'py, PyDict>>, key: &str) -> PyResult<Option<T>>
where
    T: for<'a> FromPyObject<'a, 'py>,
{
    match kwargs.map(|k| k.get_item(key)).transpose()?.flatten() {
        Some(v) if !v.is_none() => Ok(Some(v.extract().map_err(Into::into)?)),
        _ => Ok(None),
    }
}

/// Refuse a keyword that is not one of `stems` followed by an axis number,
/// nor one of `plain`.
pub(crate) fn check_keys(name: &str, kwargs: Option<&Bound<'_, PyDict>>, stems: &[&str], plain: &[&str]) -> PyResult<()> {
    let Some(k) = kwargs else { return Ok(()) };
    for key in k.keys() {
        let key: String = key.extract()?;
        let axis_key = stems.iter().any(|s| {
            key.strip_prefix(s)
                .and_then(|r| r.parse::<usize>().ok())
                .map(|i| (1..=MAX_DIM).contains(&i))
                .unwrap_or(false)
        });
        if !axis_key && !plain.contains(&key.as_str()) {
            return Err(PyTypeError::new_err(format!("{name}() got an unexpected keyword '{key}'")));
        }
    }
    Ok(())
}

/// A new array of `shape` (numpy order) holding `data`.
pub(crate) fn new_array<'py, T: Element>(py: Python<'py>, data: Vec<T>, shape: Vec<usize>) -> PyResult<Bound<'py, PyAny>> {
    Ok(PyArray::from_vec(py, data).reshape(shape)?.into_any())
}

/// Run an in-place kernel on a copy of `a`, or on `out` when given.
pub(crate) fn in_place<'py, T: Real + Element>(
    py: Python<'py>,
    a: PyReadonlyArrayDyn<'py, T>,
    out: Option<&Bound<'py, PyAny>>,
    kernel: impl FnOnce(&mut [T]) -> gabbro_core::Result<()> + Send,
) -> PyResult<Bound<'py, PyAny>> {
    let src = a.as_slice()?;
    match out {
        None => {
            let mut data = src.to_vec();
            py.detach(|| kernel(&mut data)).map_err(err)?;
            new_array(py, data, a.shape().to_vec())
        }
        Some(o) => {
            let bad = || PyTypeError::new_err("out= must be a writeable, C-contiguous, aligned array of the input's dtype");
            let o_arr = o.cast::<PyArrayDyn<T>>().map_err(|_| bad())?;
            if !(o_arr.is_c_contiguous() && o_arr.is_aligned()) {
                return Err(bad());
            }
            let mut w: PyReadwriteArrayDyn<'py, T> = o_arr.try_readwrite().map_err(|e| match e {
                BorrowError::NotWriteable => bad(),
                _ => PyValueError::new_err("out= shares memory with the input; give a separate array"),
            })?;
            if w.shape() != a.shape() {
                return Err(PyValueError::new_err("out= must have the input's shape"));
            }
            let dst = w.as_slice_mut()?;
            dst.copy_from_slice(src);
            py.detach(|| kernel(dst)).map_err(err)?;
            Ok(o.clone())
        }
    }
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
pub(crate) type RawBytes<'py> = (PyReadonlyArrayDyn<'py, u8>, Bound<'py, PyArrayDescr>, Vec<usize>);

pub(crate) fn raw_bytes<'py>(py: Python<'py>, a: &Bound<'py, PyAny>) -> PyResult<RawBytes<'py>> {
    let arr = match a.cast::<PyUntypedArray>() {
        Ok(x) if x.is_c_contiguous() && x.is_aligned() => a.clone(),
        _ => require(py, a, None)?,
    };
    let x = arr.cast::<PyUntypedArray>()?;
    let (dt, shape) = (x.dtype(), x.shape().to_vec());
    let bytes = arr.call_method1("view", (dtype::<u8>(py),))?.call_method1("reshape", (-1,))?;
    Ok((bytes.extract()?, dt, shape))
}

pub(crate) fn from_bytes<'py>(
    py: Python<'py>,
    data: Vec<u8>,
    dtype: &Bound<'py, PyArrayDescr>,
    shape: Vec<usize>,
) -> PyResult<Bound<'py, PyAny>> {
    let flat = PyArray::from_vec(py, data).into_any();
    flat.call_method1("view", (dtype,))?.call_method1("reshape", (shape,))
}


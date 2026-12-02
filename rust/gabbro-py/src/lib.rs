// python bindings over gabbro-core: the same kernels as the gb tools, called
// in process on numpy arrays (memmaps included), without a copy where the
// layout allows and with the GIL released while a kernel runs.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

//! Axis numbering follows RSF, as the tools do: axis 1 is the fastest
//! (numpy's last) axis, so `rect1=` smooths along `a.shape[-1]`.
//!
//! A native, C-contiguous, aligned float32 or float64 array (a memmap
//! included) is used in place. Anything else (a big-endian `xdr_float`
//! memmap, a misaligned packed one, a strided or Fortran-ordered view, ints,
//! a list) is converted once with `np.require` first.

use gabbro_core::kernels::bandpass::Bandpass;
use std::path::Path;

use gabbro_core::fmt::{fmt_double, parse_double, parse_int64};
use gabbro_core::kernels::fft1::{
    forward_axis, good_size, half_len, inverse_axis, inverse_len, Complex, Norm, Replaced, KEY_D, KEY_LABEL, KEY_N,
    KEY_O, KEY_UNIT,
};
use gabbro_core::kernels::window::{axis_window, squeeze as squeeze_axes, window_axes, window_bytes, AxisSel, Win};
use gabbro_core::kernels::{bandpass as bp, fft1 as ft, smooth as sm, transp as tr};
use gabbro_core::{Axis, Format, Input, Layout, Output, Real, MAX_DIM};
use numpy::{
    BorrowError, dtype, Element, PyArray, PyArrayDescr, PyArrayDescrMethods, PyArrayDyn, PyArrayMethods, PyReadonlyArrayDyn, PyReadwriteArrayDyn,
    PyUntypedArray, PyUntypedArrayMethods,
};
use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyDict;

fn err(e: gabbro_core::Error) -> PyErr {
    PyValueError::new_err(e.0)
}

/// RSF counts (axis 1 first) of a numpy shape.
fn rsf_shape(shape: &[usize]) -> Vec<usize> {
    shape.iter().rev().copied().collect()
}

/// An axis as Python sees it: (n, d, o, label, unit).
type AxisTuple = (i32, f64, f64, Option<String>, Option<String>);

/// An axis from any object with `n`, `d`, `o`, `label` and `unit`
/// attributes (`gabbro.io.rsf.Axis`, `gabbro_rs.Axis`, a namedtuple).
fn axis_from(ob: &Bound<'_, PyAny>) -> PyResult<Axis> {
    let s = |name: &str| -> PyResult<Option<String>> {
        let v = ob.getattr(name)?;
        if v.is_none() { Ok(None) } else { Ok(Some(v.str()?.to_string())) }
    };
    Ok(Axis {
        n: ob.getattr("n")?.extract()?,
        d: ob.getattr("d")?.extract()?,
        o: ob.getattr("o")?.extract()?,
        label: s("label")?,
        unit: s("unit")?,
    })
}

fn axis_to(a: &Axis) -> AxisTuple {
    (a.n, a.d, a.o, a.label.clone(), a.unit.clone())
}

/// Axes given for an array: as many as it has dimensions, each as long as
/// the matching one (RSF order, axis 1 first).
fn axes_for(given: &[Bound<'_, PyAny>], rshape: &[usize]) -> PyResult<Vec<Axis>> {
    let axes: Vec<Axis> = given.iter().map(axis_from).collect::<PyResult<_>>()?;
    let counts: Vec<usize> = axes.iter().map(|a| a.n.max(0) as usize).collect();
    if counts != rshape {
        return Err(PyValueError::new_err(format!(
            "the axes count {counts:?} (axis 1 first) but the array has {rshape:?}"
        )));
    }
    Ok(axes)
}

/// A real array in the precision its kernel runs at.
enum Arr<'py> {
    F32(PyReadonlyArrayDyn<'py, f32>),
    F64(PyReadonlyArrayDyn<'py, f64>),
}

/// numpy's `require(a, dtype, ["C", "A"])`: `a` itself when it is already
/// a native, C-contiguous, aligned array of the dtype (or of any dtype, for
/// `None`), else a converted copy.
fn require<'py>(py: Python<'py>, a: &Bound<'py, PyAny>, dt: Option<Bound<'py, PyAny>>) -> PyResult<Bound<'py, PyAny>> {
    py.import("numpy")?.call_method1("require", (a, dt, ["C", "A"]))
}

/// `a` as a C-contiguous, aligned array of `T`: in place when it already is
/// one, so a kernel can take it as a slice in RSF order. `as_slice` alone
/// is not enough, since it also accepts a Fortran-ordered array.
fn c_array<'py, T: Element>(py: Python<'py>, a: &Bound<'py, PyAny>) -> PyResult<PyReadonlyArrayDyn<'py, T>> {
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
fn wide(a: &Bound<'_, PyAny>, complex: bool) -> PyResult<bool> {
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

fn real_array<'py>(py: Python<'py>, a: &Bound<'py, PyAny>) -> PyResult<Arr<'py>> {
    Ok(if wide(a, false)? { Arr::F64(c_array(py, a)?) } else { Arr::F32(c_array(py, a)?) })
}

fn kw<'py, T>(kwargs: Option<&Bound<'py, PyDict>>, key: &str) -> PyResult<Option<T>>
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
fn check_keys(name: &str, kwargs: Option<&Bound<'_, PyDict>>, stems: &[&str], plain: &[&str]) -> PyResult<()> {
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
fn new_array<'py, T: Element>(py: Python<'py>, data: Vec<T>, shape: Vec<usize>) -> PyResult<Bound<'py, PyAny>> {
    Ok(PyArray::from_vec(py, data).reshape(shape)?.into_any())
}

/// Run an in-place kernel on a copy of `a`, or on `out` when given.
fn in_place<'py, T: Real + Element>(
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

/// window(a, *, axes=None, squeeze=True, f1=None, j1=None, n1=None, min1=None, max1=None, d1=1.0, o1=0.0, ...)
///
/// Keep a regular subset of every axis, as `gb window` does, and return
/// the result with its axes (RSF order). Coordinates for min/max come from
/// `axes` when given, else from d<i>/o<i> (defaults 1 and 0). With
/// squeeze, length-1 axes move behind the others, as the tool does. Any
/// dtype.
#[pyfunction]
#[pyo3(signature = (a, *, axes=None, squeeze=true, **kwargs))]
fn window<'py>(
    py: Python<'py>,
    a: &Bound<'py, PyAny>,
    axes: Option<Vec<Bound<'py, PyAny>>>,
    squeeze: bool,
    kwargs: Option<&Bound<'py, PyDict>>,
) -> PyResult<(Bound<'py, PyAny>, Vec<AxisTuple>)> {
    check_keys("window", kwargs, &["f", "j", "n", "min", "max", "d", "o"], &[])?;
    let (bytes, dtype, shape) = raw_bytes(py, a)?;
    let rshape = rsf_shape(&shape);
    let given = axes.map(|g| axes_for(&g, &rshape)).transpose()?;
    let mut iaxes = Vec::with_capacity(rshape.len());
    let mut wins: Vec<Win> = Vec::with_capacity(rshape.len());
    for (i, &n) in rshape.iter().enumerate() {
        let ax = i + 1;
        let (d, o) = (kw::<f64>(kwargs, &format!("d{ax}"))?, kw::<f64>(kwargs, &format!("o{ax}"))?);
        let axis = match &given {
            Some(_) if d.is_some() || o.is_some() => {
                return Err(PyValueError::new_err(format!("d{ax}/o{ax} come from the axes when they're given")));
            }
            Some(g) => g[i].clone(),
            None => Axis::new(n as i32, d.unwrap_or(1.0), o.unwrap_or(0.0)),
        };
        let sel = AxisSel {
            f: kw(kwargs, &format!("f{ax}"))?,
            j: kw(kwargs, &format!("j{ax}"))?,
            n: kw(kwargs, &format!("n{ax}"))?,
            min: kw(kwargs, &format!("min{ax}"))?,
            max: kw(kwargs, &format!("max{ax}"))?,
        };
        wins.push(axis_window(ax, &axis, &sel).map_err(err)?);
        iaxes.push(axis);
    }
    for ax in rshape.len() + 1..=MAX_DIM {
        for k in ["f", "j", "n", "min", "max"] {
            if kw::<f64>(kwargs, &format!("{k}{ax}"))?.is_some() {
                return Err(PyValueError::new_err(format!("axis {ax} outside the input's {}", rshape.len())));
            }
        }
    }
    let esize = dtype.itemsize();
    let src = bytes.as_slice()?;
    let out = py.detach(|| window_bytes(src, esize, &rshape, &wins, None));
    let mut oax = window_axes(&iaxes, &wins);
    if squeeze {
        oax = squeeze_axes(oax);
    }
    let oshape: Vec<usize> = oax.iter().rev().map(|a| a.n as usize).collect();
    Ok((from_bytes(py, out, &dtype, oshape)?, oax.iter().map(axis_to).collect()))
}

/// fft1_axis(axis, nfft) -> (axis, keys)
///
/// Axis 1 of `fft1`'s half spectrum of a trace axis padded to nfft, and
/// the header keys it records so the inverse gives the axis back, as
/// `gb fft1` writes them.
#[pyfunction]
fn fft1_axis(axis: &Bound<'_, PyAny>, nfft: usize) -> PyResult<(AxisTuple, Vec<(String, String)>)> {
    let (out, rec) = forward_axis(&axis_from(axis)?, nfft).map_err(err)?;
    let mut keys = vec![
        (KEY_N.to_string(), nfft.to_string()),
        (KEY_O.to_string(), fmt_double(rec.o.unwrap_or(0.0))),
        (KEY_D.to_string(), fmt_double(rec.d.unwrap_or(1.0))),
    ];
    if let Some(l) = rec.label {
        keys.push((KEY_LABEL.to_string(), l));
    }
    if let Some(u) = rec.unit {
        keys.push((KEY_UNIT.to_string(), u));
    }
    Ok((axis_to(&out), keys))
}

/// fft_size(n) -> int
///
/// The smallest length at least n whose prime factors are 2, 3, 5, 7 and
/// 11: what `fft1`'s opt rounds up to.
#[pyfunction]
fn fft_size(n: usize) -> usize {
    good_size(n)
}

/// ifft1_axis(axis, nc, n1, keys) -> (nfft, axis)
///
/// The real length and axis 1 that `fft1`'s inverse restores from a
/// spectrum axis of nc bins: n1 when given, else what the forward recorded
/// in `keys`, else derived, as `gb fft1 --inv` does.
#[pyfunction]
#[pyo3(signature = (axis, nc, n1=None, keys=None))]
fn ifft1_axis(
    axis: &Bound<'_, PyAny>,
    nc: usize,
    n1: Option<i64>,
    keys: Option<Vec<(String, String)>>,
) -> PyResult<(usize, AxisTuple)> {
    let keys = keys.unwrap_or_default();
    let get = |k: &str| keys.iter().rev().find(|(key, _)| key == k).map(|(_, v)| v.as_str());
    let rec = Replaced {
        n: get(KEY_N).and_then(parse_int64),
        o: get(KEY_O).and_then(parse_double),
        d: get(KEY_D).and_then(parse_double),
        label: get(KEY_LABEL).map(str::to_string),
        unit: get(KEY_UNIT).map(str::to_string),
    };
    let nfft = inverse_len(nc, n1, &rec).map_err(err)?;
    Ok((nfft, axis_to(&inverse_axis(&axis_from(axis)?, nfft, &rec))))
}

/// read_rsf(path) -> dict
///
/// An RSF header read by the core, as `gb` reads it: `axes` (RSF order),
/// the free `keys`, the `history` lines, the `data_format`, and `binary`,
/// the (file, offset) to map the samples from.
#[pyfunction]
fn read_rsf<'py>(py: Python<'py>, path: std::path::PathBuf) -> PyResult<Bound<'py, PyDict>> {
    let inp = Input::open(Some(&path)).map_err(err)?;
    let h = &inp.header;
    let d = PyDict::new(py);
    d.set_item("axes", h.axes().iter().map(axis_to).collect::<Vec<_>>())?;
    d.set_item("keys", h.keys().map(|(k, v)| (k.to_string(), v.to_string())).collect::<Vec<_>>())?;
    d.set_item("history", h.history.clone())?;
    d.set_item("data_format", h.format.name())?;
    d.set_item("binary", inp.binary.clone())?;
    Ok(d)
}

/// The RSF format numpy's `dtype` is written as.
fn format_of(dt: &Bound<'_, PyArrayDescr>) -> PyResult<Format> {
    let native = dt.is_native_byteorder() != Some(false);
    Ok(match (dt.kind(), dt.itemsize(), native) {
        (b'f', 4, true) => Format::NativeFloat,
        (b'f', 4, false) if dt.byteorder() == b'>' => Format::XdrFloat,
        (b'f', 8, true) => Format::NativeDouble,
        (b'c', 8, true) => Format::NativeComplex,
        (b'i', 4, true) => Format::NativeInt,
        (b'i', 2, true) => Format::NativeShort,
        (b'u', 1, _) => Format::NativeUchar,
        _ => return Err(PyTypeError::new_err(format!("RSF has no format for dtype {dt}"))),
    })
}

/// write_rsf(path, a, axes, keys=(), history=(), pack=False, beside=False)
///
/// Write `a` as an RSF file with the core's writer, so it lands where a
/// `gb` tool would put it (under GB_DATAPATH, packed, or beside) and its
/// header reads the same. `axes` are in RSF order; `keys` are the free
/// header keys and `history` the "# " lines, kept in order.
#[pyfunction]
#[pyo3(signature = (path, a, axes, keys=None, history=None, pack=false, beside=false))]
#[allow(clippy::too_many_arguments)]
fn write_rsf<'py>(
    py: Python<'py>,
    path: std::path::PathBuf,
    a: &Bound<'py, PyAny>,
    axes: Vec<Bound<'py, PyAny>>,
    keys: Option<Vec<(String, String)>>,
    history: Option<Vec<String>>,
    pack: bool,
    beside: bool,
) -> PyResult<()> {
    let (bytes, dtype, shape) = raw_bytes(py, a)?;
    let axes = axes_for(&axes, &rsf_shape(&shape))?;
    let layout = match (pack, beside) {
        (true, true) => return Err(PyValueError::new_err("pack and beside are two different layouts; pick one")),
        (true, false) => Layout::Packed,
        (false, true) => Layout::Beside,
        (false, false) => Layout::Auto,
    };
    let mut out = Output::create(Some(Path::new(&path)), layout).map_err(err)?;
    out.header.set_format(format_of(&dtype)?);
    for (i, ax) in axes.iter().enumerate() {
        out.header.set_axis(i + 1, ax).map_err(err)?;
    }
    for (k, v) in keys.unwrap_or_default() {
        out.header.put_string(&k, &v).map_err(err)?;
    }
    out.header.history = history.unwrap_or_default();
    out.write(bytes.as_slice()?).map_err(err)?;
    out.finish().map_err(err)
}

/// smooth(a, *, rect1=1, ..., rect9=1, repeat=1, out=None)
///
/// Triangle smoothing of radius rect<i> along each axis, `repeat` times,
/// as `gb smooth` does. float32 or float64; the result keeps the dtype.
#[pyfunction]
#[pyo3(signature = (a, *, repeat=1, out=None, **kwargs))]
fn smooth<'py>(
    py: Python<'py>,
    a: &Bound<'py, PyAny>,
    repeat: usize,
    out: Option<&Bound<'py, PyAny>>,
    kwargs: Option<&Bound<'py, PyDict>>,
) -> PyResult<Bound<'py, PyAny>> {
    check_keys("smooth", kwargs, &["rect"], &[])?;
    let arr = real_array(py, a)?;
    let ndim = match &arr {
        Arr::F32(x) => x.ndim(),
        Arr::F64(x) => x.ndim(),
    };
    let mut rect = vec![1usize; ndim];
    for (i, r) in rect.iter_mut().enumerate() {
        if let Some(v) = kw::<usize>(kwargs, &format!("rect{}", i + 1))? {
            *r = v;
        }
    }
    for ax in ndim + 1..=MAX_DIM {
        if kw::<usize>(kwargs, &format!("rect{ax}"))?.is_some_and(|r| r > 1) {
            return Err(PyValueError::new_err(format!("axis {ax} outside the input's {ndim}")));
        }
    }
    match arr {
        Arr::F32(x) => {
            let shape = rsf_shape(x.shape());
            in_place(py, x, out, |d| sm::smooth(d, &shape, &rect, repeat))
        }
        Arr::F64(x) => {
            let shape = rsf_shape(x.shape());
            in_place(py, x, out, |d| sm::smooth(d, &shape, &rect, repeat))
        }
    }
}

/// bandpass(a, d1, *, flo=None, fhi=None, nlo=4, nhi=4, pad=False, out=None)
///
/// Butterworth band-pass along axis 1 (numpy's last), with sampling
/// interval d1, as `gb bandpass` does. float32 or float64.
#[pyfunction]
#[pyo3(signature = (a, d1, *, flo=None, fhi=None, nlo=4, nhi=4, pad=false, out=None))]
#[allow(clippy::too_many_arguments)]
fn bandpass<'py>(
    py: Python<'py>,
    a: &Bound<'py, PyAny>,
    d1: f64,
    flo: Option<f64>,
    fhi: Option<f64>,
    nlo: u32,
    nhi: u32,
    pad: bool,
    out: Option<&Bound<'py, PyAny>>,
) -> PyResult<Bound<'py, PyAny>> {
    let params = Bandpass { flo, fhi, nlo, nhi, pad };
    match real_array(py, a)? {
        Arr::F32(x) => {
            let n1 = *x.shape().last().unwrap_or(&1);
            in_place(py, x, out, |d| bp::bandpass(d, n1, d1, &params))
        }
        Arr::F64(x) => {
            let n1 = *x.shape().last().unwrap_or(&1);
            in_place(py, x, out, |d| bp::bandpass(d, n1, d1, &params))
        }
    }
}

fn forward<'py, T: Real + Element>(
    py: Python<'py>,
    x: PyReadonlyArrayDyn<'py, T>,
    n1: Option<usize>,
    opt: bool,
    norm: Norm,
) -> PyResult<Bound<'py, PyAny>>
where
    Complex<T>: Element,
{
    let shape = x.shape().to_vec();
    let nin = *shape.last().unwrap_or(&1);
    let mut nfft = n1.unwrap_or(nin);
    if nfft < nin {
        return Err(PyValueError::new_err(format!("n1={nfft} is shorter than the input's {nin}: fft1 pads, it never cuts")));
    }
    if opt {
        nfft = good_size(nfft);
    }
    let ntr = x.len().checked_div(nin).unwrap_or(0);
    let src = x.as_slice()?;
    let spec = py.detach(|| ft::fft1_forward(src, nin, ntr, nfft, norm));
    let mut oshape = shape;
    if let Some(l) = oshape.last_mut() {
        *l = half_len(nfft);
    }
    new_array(py, spec, oshape)
}

/// fft1(a, *, norm="backward", n1=None, opt=False)
///
/// The half spectrum of every trace along axis 1 (numpy's last), padded to
/// n1 (rounded up to a 2,3,5,7,11-smooth length with opt=True), as
/// `gb fft1` does. float32 gives complex64, float64 gives complex128.
#[pyfunction]
#[pyo3(signature = (a, *, norm="backward", n1=None, opt=false))]
fn fft1<'py>(
    py: Python<'py>,
    a: &Bound<'py, PyAny>,
    norm: &str,
    n1: Option<usize>,
    opt: bool,
) -> PyResult<Bound<'py, PyAny>> {
    let norm = Norm::parse(norm).map_err(err)?;
    match real_array(py, a)? {
        Arr::F32(x) => forward(py, x, n1, opt, norm),
        Arr::F64(x) => forward(py, x, n1, opt, norm),
    }
}

fn inverse<'py, T: Real + Element>(
    py: Python<'py>,
    x: PyReadonlyArrayDyn<'py, Complex<T>>,
    n1: Option<usize>,
    norm: Norm,
) -> PyResult<Bound<'py, PyAny>>
where
    Complex<T>: Element,
{
    let shape = x.shape().to_vec();
    let nc = *shape.last().unwrap_or(&1);
    let nfft = n1.unwrap_or(2 * nc.saturating_sub(1).max(1));
    if nfft / 2 + 1 != nc {
        return Err(PyValueError::new_err(format!(
            "a real length of {nfft} does not match a half spectrum of {nc} bins"
        )));
    }
    let ntr = x.len().checked_div(nc).unwrap_or(0);
    let src = x.as_slice()?;
    let out = py.detach(|| ft::fft1_inverse(src, ntr, nfft, norm));
    let mut oshape = shape;
    if let Some(l) = oshape.last_mut() {
        *l = nfft;
    }
    new_array(py, out, oshape)
}

/// ifft1(spec, *, n1=None, norm="backward")
///
/// The real traces whose half spectra are `spec` (complex64 or complex128),
/// of length n1 (default 2*(bins-1)), as `gb fft1 --inv` does.
#[pyfunction]
#[pyo3(signature = (spec, *, n1=None, norm="backward"))]
fn ifft1<'py>(py: Python<'py>, spec: &Bound<'py, PyAny>, n1: Option<usize>, norm: &str) -> PyResult<Bound<'py, PyAny>> {
    let norm = Norm::parse(norm).map_err(err)?;
    if wide(spec, true)? {
        inverse::<f64>(py, c_array(py, spec)?, n1, norm)
    } else {
        inverse::<f32>(py, c_array(py, spec)?, n1, norm)
    }
}

/// The bytes, dtype and shape of `a` (any dtype) as a C-contiguous array.
type RawBytes<'py> = (PyReadonlyArrayDyn<'py, u8>, Bound<'py, PyArrayDescr>, Vec<usize>);

fn raw_bytes<'py>(py: Python<'py>, a: &Bound<'py, PyAny>) -> PyResult<RawBytes<'py>> {
    let arr = match a.cast::<PyUntypedArray>() {
        Ok(x) if x.is_c_contiguous() && x.is_aligned() => a.clone(),
        _ => require(py, a, None)?,
    };
    let x = arr.cast::<PyUntypedArray>()?;
    let (dt, shape) = (x.dtype(), x.shape().to_vec());
    let bytes = arr.call_method1("view", (dtype::<u8>(py),))?.call_method1("reshape", (-1,))?;
    Ok((bytes.extract()?, dt, shape))
}

fn from_bytes<'py>(py: Python<'py>, data: Vec<u8>, dtype: &Bound<'py, PyArrayDescr>, shape: Vec<usize>) -> PyResult<Bound<'py, PyAny>> {
    let flat = PyArray::from_vec(py, data).into_any();
    flat.call_method1("view", (dtype,))?.call_method1("reshape", (shape,))
}

/// transp(a, plane=12)
///
/// Swap two axes, named as two RSF digits (12 swaps numpy's last two), as
/// `gb transp` does; an axis past the array's last counts as length 1.
/// Any dtype; the result is a new C-contiguous array.
#[pyfunction]
#[pyo3(signature = (a, plane=12))]
fn transp<'py>(py: Python<'py>, a: &Bound<'py, PyAny>, plane: usize) -> PyResult<Bound<'py, PyAny>> {
    let (pa, pb) = (plane / 10, plane % 10);
    if !(1..=MAX_DIM).contains(&pa) || !(1..=MAX_DIM).contains(&pb) || pa == pb {
        return Err(PyValueError::new_err(format!("plane={plane} must name two different axes, 1 to {MAX_DIM}")));
    }
    let (bytes, dtype, shape) = raw_bytes(py, a)?;
    let mut rshape = rsf_shape(&shape);
    while rshape.len() < pa.max(pb) {
        rshape.push(1);
    }
    let esize = dtype.itemsize();
    let src = bytes.as_slice()?;
    let out = py.detach(|| tr::transp(src, esize, &rshape, pa, pb));
    rshape.swap(pa - 1, pb - 1);
    from_bytes(py, out, &dtype, rshape.into_iter().rev().collect())
}

#[pymodule]
fn _gabbro_rs(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("__version__", gabbro_core::VERSION)?;
    m.add_function(wrap_pyfunction!(window, m)?)?;
    m.add_function(wrap_pyfunction!(smooth, m)?)?;
    m.add_function(wrap_pyfunction!(bandpass, m)?)?;
    m.add_function(wrap_pyfunction!(fft1, m)?)?;
    m.add_function(wrap_pyfunction!(ifft1, m)?)?;
    m.add_function(wrap_pyfunction!(transp, m)?)?;
    m.add_function(wrap_pyfunction!(fft1_axis, m)?)?;
    m.add_function(wrap_pyfunction!(fft_size, m)?)?;
    m.add_function(wrap_pyfunction!(ifft1_axis, m)?)?;
    m.add_function(wrap_pyfunction!(read_rsf, m)?)?;
    m.add_function(wrap_pyfunction!(write_rsf, m)?)?;
    Ok(())
}

// python bindings over gabbro-core: the same kernels as the gb tools, called
// in process on numpy arrays (memmaps included), and the same header rules
// through a Cube that wraps the core's Meta.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

//! Axis numbering follows RSF, as the tools do: axis 1 is the fastest
//! (numpy's last) axis, so `rect1=` smooths along `a.shape[-1]`.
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

use std::path::PathBuf;

use gabbro_core::fmt::{fmt_double, parse_double};
use gabbro_core::header::{value_ok, Kv};
use gabbro_core::kernels::bandpass::Bandpass;
use gabbro_core::kernels::fft1::{forward_meta, good_size, half_len, inverse_meta, Complex, Norm};
use gabbro_core::kernels::transp::transp_meta;
use gabbro_core::kernels::window::{window_bytes, window_meta, AxisSel};
use gabbro_core::kernels::{bandpass as bp, fft1 as ft, smooth as sm, transp as tr};
use gabbro_core::rsf::is_reserved;
use gabbro_core::{Axis, Format, Input, Layout, Meta, Output, Real, MAX_DIM, VERSION};
use numpy::{
    dtype, BorrowError, Element, PyArray, PyArray1, PyArrayDescr, PyArrayDescrMethods, PyArrayDyn, PyArrayMethods,
    PyReadonlyArrayDyn, PyReadwriteArrayDyn, PyUntypedArray, PyUntypedArrayMethods,
};
use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyString, PyTuple, PyType};

fn err(e: gabbro_core::Error) -> PyErr {
    PyValueError::new_err(e.0)
}

/// RSF counts (axis 1 first) of a numpy shape.
fn rsf_shape(shape: &[usize]) -> Vec<usize> {
    shape.iter().rev().copied().collect()
}

// ---- Axis and Cube ---------------------------------------------------------

/// Axis(n, d=1.0, o=0.0, label=None, unit=None)
///
/// One axis: n samples from o in steps of d, with an optional label and
/// unit. Immutable; the core's `Axis`.
#[pyclass(name = "Axis", module = "gabbro_rs", frozen, eq)]
#[derive(Clone, PartialEq)]
struct PyAxis(Axis);

#[pymethods]
impl PyAxis {
    #[new]
    #[pyo3(signature = (n, d=1.0, o=0.0, label=None, unit=None))]
    fn new(n: i32, d: f64, o: f64, label: Option<String>, unit: Option<String>) -> PyResult<Self> {
        if n < 0 {
            return Err(PyValueError::new_err(format!("an axis holds zero or more samples, not {n}")));
        }
        Ok(PyAxis(Axis { n, d, o, label, unit }))
    }

    #[getter]
    fn n(&self) -> i32 {
        self.0.n
    }
    #[getter]
    fn d(&self) -> f64 {
        self.0.d
    }
    #[getter]
    fn o(&self) -> f64 {
        self.0.o
    }
    #[getter]
    fn label(&self) -> Option<String> {
        self.0.label.clone()
    }
    #[getter]
    fn unit(&self) -> Option<String> {
        self.0.unit.clone()
    }

    /// The sample coordinates, o + d * arange(n).
    fn coords<'py>(&self, py: Python<'py>) -> Bound<'py, PyArray1<f64>> {
        let a = &self.0;
        PyArray1::from_vec(py, (0..a.n.max(0)).map(|i| a.o + a.d * i as f64).collect())
    }

    fn __repr__(&self, py: Python<'_>) -> PyResult<String> {
        // label and unit as python writes a str (or None)
        let s = |v: &Option<String>| -> PyResult<String> {
            match v {
                Some(x) => Ok(PyString::new(py, x).repr()?.to_string()),
                None => Ok("None".into()),
            }
        };
        let a = &self.0;
        Ok(format!("Axis(n={}, d={}, o={}, label={}, unit={})", a.n, fmt_double(a.d), fmt_double(a.o), s(&a.label)?, s(&a.unit)?))
    }

    fn __reduce__<'py>(slf: &Bound<'py, Self>) -> PyResult<(Bound<'py, PyType>, Bound<'py, PyTuple>)> {
        let a = &slf.get().0;
        let args = (a.n, a.d, a.o, a.label.clone(), a.unit.clone()).into_pyobject(slf.py())?;
        Ok((slf.get_type(), args))
    }
}

/// An axis from a gabbro_rs.Axis or any object with `n`, `d`, `o`, `label`
/// and `unit` attributes (`gabbro.io.rsf.Axis`, a namedtuple).
fn axis_from(ob: &Bound<'_, PyAny>) -> PyResult<Axis> {
    if let Ok(a) = ob.cast::<PyAxis>() {
        return Ok(a.get().0.clone());
    }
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

/// Free header keys from a dict (or pairs). A value that reads as a number
/// is written bare and anything else quoted, as the tools write them.
fn keys_from(ob: Option<&Bound<'_, PyAny>>) -> PyResult<Vec<Kv>> {
    let Some(ob) = ob else { return Ok(Vec::new()) };
    let pairs: Vec<(String, Bound<'_, PyAny>)> = match ob.cast::<PyDict>() {
        Ok(d) => d.iter().map(|(k, v)| Ok((k.extract()?, v))).collect::<PyResult<_>>()?,
        Err(_) => ob.try_iter()?.map(|kv| kv?.extract()).collect::<PyResult<_>>()?,
    };
    let mut m = Meta::default();
    for (k, v) in pairs {
        if is_reserved(&k) {
            return Err(PyValueError::new_err(format!("'{k}' is set by the axes and the data, not as a key")));
        }
        let v = v.str()?.to_string();
        let quoted = parse_double(&v).is_none();
        m.set(&k, &v, quoted).map_err(err)?;
    }
    Ok(m.keys)
}

/// The shape of a numpy array, RSF order.
fn counts_of(data: &Bound<'_, PyAny>) -> PyResult<Vec<usize>> {
    Ok(rsf_shape(data.cast::<PyUntypedArray>()?.shape()))
}

/// Cube(data, axes=None, keys=None, history=None)
///
/// An array with what its header says: the axes (RSF order, axis 1 first,
/// numpy's last), the free keys and the history lines. What a `gb` tool
/// reads and writes, held in memory or memory-mapped. Axes default to unit
/// ones (d=1, o=0). The core's `Meta` and a numpy array; `keys` and
/// `history` return copies, and `replace` makes a changed cube.
#[pyclass(name = "Cube", module = "gabbro_rs", subclass)]
struct Cube {
    data: Py<PyAny>,
    meta: Meta,
}

impl Cube {
    fn make(data: &Bound<'_, PyAny>, meta: Meta) -> PyResult<Cube> {
        let data = data.py().import("numpy")?.call_method1("asanyarray", (data,))?;
        meta.check_counts(&counts_of(&data)?).map_err(err)?;
        Ok(Cube { data: data.unbind(), meta })
    }
}

#[pymethods]
impl Cube {
    #[new]
    #[pyo3(signature = (data, axes=None, keys=None, history=None))]
    fn new(
        data: &Bound<'_, PyAny>,
        axes: Option<Vec<Bound<'_, PyAny>>>,
        keys: Option<&Bound<'_, PyAny>>,
        history: Option<Vec<String>>,
    ) -> PyResult<Self> {
        let arr = data.py().import("numpy")?.call_method1("asanyarray", (data,))?;
        let axes = match axes {
            Some(a) => a.iter().map(axis_from).collect::<PyResult<_>>()?,
            None => Meta::of_shape(&counts_of(&arr)?).axes,
        };
        let history = history.unwrap_or_default();
        if let Some(h) = history.iter().find(|h| !value_ok(h)) {
            return Err(PyValueError::new_err(format!("a history line is one line: {h:?}")));
        }
        Cube::make(&arr, Meta { axes, keys: keys_from(keys)?, history })
    }

    #[getter]
    fn data(&self, py: Python<'_>) -> Py<PyAny> {
        self.data.clone_ref(py)
    }

    #[getter]
    fn axes<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyTuple>> {
        PyTuple::new(py, self.meta.axes.iter().map(|a| PyAxis(a.clone())))
    }

    #[getter]
    fn keys<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
        let d = PyDict::new(py);
        for kv in &self.meta.keys {
            d.set_item(&kv.key, &kv.val)?;
        }
        Ok(d)
    }

    #[getter]
    fn history(&self) -> Vec<String> {
        self.meta.history.clone()
    }

    #[getter]
    fn shape<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        self.data.bind(py).getattr("shape")
    }

    #[getter]
    fn ndim<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        self.data.bind(py).getattr("ndim")
    }

    #[getter]
    fn dtype<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyAny>> {
        self.data.bind(py).getattr("dtype")
    }

    #[pyo3(signature = (dtype=None, copy=None))]
    fn __array__<'py>(
        &self,
        py: Python<'py>,
        dtype: Option<Bound<'py, PyAny>>,
        copy: Option<bool>,
    ) -> PyResult<Bound<'py, PyAny>> {
        let np = py.import("numpy")?;
        let kw = PyDict::new(py);
        kw.set_item("dtype", dtype)?;
        if copy == Some(true) {
            kw.set_item("copy", true)?;
            np.call_method("array", (self.data.bind(py),), Some(&kw))
        } else {
            np.call_method("asarray", (self.data.bind(py),), Some(&kw))
        }
    }

    fn __repr__(&self, py: Python<'_>) -> PyResult<String> {
        let ax: Vec<String> =
            self.meta.axes.iter().map(|a| format!("{}[{}]", a.label.as_deref().unwrap_or("?"), a.n)).collect();
        Ok(format!("<Cube {} axes=({})>", self.data.bind(py).getattr("dtype")?, ax.join(", ")))
    }

    /// A cube with some parts replaced and the rest kept.
    #[pyo3(signature = (*, data=None, axes=None, keys=None, history=None))]
    fn replace(
        &self,
        py: Python<'_>,
        data: Option<&Bound<'_, PyAny>>,
        axes: Option<Vec<Bound<'_, PyAny>>>,
        keys: Option<&Bound<'_, PyAny>>,
        history: Option<Vec<String>>,
    ) -> PyResult<Cube> {
        let meta = Meta {
            axes: match axes {
                Some(a) => a.iter().map(axis_from).collect::<PyResult<_>>()?,
                None => self.meta.axes.clone(),
            },
            keys: if keys.is_some() { keys_from(keys)? } else { self.meta.keys.clone() },
            history: history.unwrap_or_else(|| self.meta.history.clone()),
        };
        Cube::make(data.unwrap_or(self.data.bind(py)), meta)
    }

    /// write(path, *, pack=False, beside=False)
    ///
    /// Write the cube as an RSF file with the `gb` tools' writer, so the
    /// binary lands where a tool's would (under GB_DATAPATH, packed, or
    /// beside) and the header reads the same. RSF has no double complex, so
    /// complex128 is written as native_complex, each value rounded once, as
    /// `gb fft1` does.
    #[pyo3(signature = (path, *, pack=false, beside=false))]
    fn write(&self, py: Python<'_>, path: PathBuf, pack: bool, beside: bool) -> PyResult<()> {
        let mut data = self.data.bind(py).clone();
        if data.getattr("dtype")?.eq("complex128")? {
            data = data.call_method1("astype", ("complex64",))?;
        }
        let (bytes, dt, _) = raw_bytes(py, &data)?;
        let layout = match (pack, beside) {
            (true, true) => return Err(PyValueError::new_err("pack and beside are two different layouts; pick one")),
            (true, false) => Layout::Packed,
            (false, true) => Layout::Beside,
            (false, false) => Layout::Auto,
        };
        let mut out = Output::create(Some(&path), layout).map_err(err)?;
        out.header.set_format(format_of(&dt)?);
        self.meta.apply(&mut out.header).map_err(err)?;
        out.write(bytes.as_slice()?).map_err(err)?;
        out.finish().map_err(err)
    }

    fn __reduce__<'py>(slf: &Bound<'py, Self>) -> PyResult<(Bound<'py, PyType>, Bound<'py, PyTuple>)> {
        let py = slf.py();
        let c = slf.borrow();
        let args = (c.data.clone_ref(py), c.axes(py)?, c.keys(py)?, c.history()).into_pyobject(py)?;
        Ok((slf.get_type(), args))
    }
}

/// The numpy dtype an RSF format maps as.
fn dtype_of(f: Format) -> PyResult<&'static str> {
    Ok(match f {
        Format::NativeFloat => "=f4",
        Format::XdrFloat => ">f4",
        Format::NativeDouble => "=f8",
        Format::NativeComplex => "=c8",
        Format::NativeInt => "=i4",
        Format::NativeShort => "=i2",
        Format::NativeUchar => "u1",
        Format::AsciiFloat => return Err(PyValueError::new_err("ascii_float has no fixed width to map")),
    })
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

/// open(path) -> Cube
///
/// An RSF file read by the core, as `gb` reads it, its samples
/// memory-mapped (read-only) where they lie.
#[pyfunction]
fn open(py: Python<'_>, path: PathBuf) -> PyResult<Cube> {
    let inp = Input::open(Some(&path)).map_err(err)?;
    let meta = Meta::of(&inp.header);
    let shape: Vec<usize> = meta.counts().into_iter().rev().collect();
    let np = py.import("numpy")?;
    let dt = dtype_of(inp.header.format)?;
    let data = match &inp.binary {
        Some((file, off)) if shape.iter().all(|&n| n > 0) => {
            let kw = PyDict::new(py);
            kw.set_item("dtype", dt)?;
            kw.set_item("mode", "r")?;
            kw.set_item("offset", off)?;
            kw.set_item("shape", shape)?;
            np.call_method("memmap", (file,), Some(&kw))?
        }
        _ => np.call_method1("empty", (shape, dt))?,
    };
    Cube::make(&data, meta)
}

/// `x` as a cube's data and header when it carries axes (a Cube, an RSF
/// file object, a path), else None for a plain array.
fn to_cube<'py>(py: Python<'py>, x: &Bound<'py, PyAny>) -> PyResult<Option<(Bound<'py, PyAny>, Meta)>> {
    if let Ok(c) = x.cast::<Cube>() {
        let c = c.borrow();
        return Ok(Some((c.data.bind(py).clone(), c.meta.clone())));
    }
    if x.is_instance_of::<PyString>() || x.hasattr("__fspath__")? {
        let c = open(py, x.extract()?)?;
        return Ok(Some((c.data.bind(py).clone(), c.meta)));
    }
    if x.hasattr("axes")? && x.hasattr("__array__")? && x.cast::<PyUntypedArray>().is_err() {
        // gabbro.io.rsf.RsfFile: its axes, header and history
        let axes = x.getattr("axes")?.try_iter()?.map(|a| axis_from(&a?)).collect::<PyResult<_>>()?;
        let mut keys = Vec::new();
        if let Ok(h) = x.getattr("header") && let Ok(d) = h.cast::<PyDict>() {
            for (k, v) in d.iter() {
                let k: String = k.extract()?;
                if !is_reserved(&k) {
                    keys.push(Kv { key: k, val: v.str()?.to_string(), quoted: true });
                }
            }
        }
        let mut history = x.getattr("history").ok();
        if let Some(h) = &history && h.is_callable() {
            history = Some(h.call0()?);
        }
        let history = history.map(|h| h.extract::<Vec<String>>()).transpose()?.unwrap_or_default();
        let data = py.import("numpy")?.call_method1("asarray", (x,))?;
        return Ok(Some((data, Meta { axes, keys, history })));
    }
    Ok(None)
}

/// A parameter as the `gb` history line writes it.
fn param(v: &Bound<'_, PyAny>) -> PyResult<String> {
    let s = if let Ok(b) = v.extract::<bool>() {
        (if b { "y" } else { "n" }).to_string()
    } else if let Ok(i) = v.extract::<i64>() {
        i.to_string()
    } else if let Ok(f) = v.extract::<f64>() {
        fmt_double(f)
    } else {
        v.str()?.to_string()
    };
    Ok(s.replace('=', ":").replace(['\n', '\r', '\t', '\x0c'], " "))
}

/// The cube a call made: `data` with `meta` and a history line in the form
/// `gb` writes ("# tool version key:value ..."), marked as from python.
fn finish<'py>(
    py: Python<'py>,
    data: Bound<'py, PyAny>,
    mut meta: Meta,
    tool: &str,
    params: &[(&str, Option<String>)],
) -> PyResult<Bound<'py, PyAny>> {
    let mut line = format!("# {tool} {VERSION} (python)");
    for (k, v) in params {
        if let Some(v) = v {
            line.push_str(&format!(" {k}:{v}"));
        }
    }
    meta.history.push(line);
    Ok(Bound::new(py, Cube::make(&data, meta)?)?.into_any())
}

/// The given keyword arguments as history parameters, in call order.
fn kw_params(kwargs: Option<&Bound<'_, PyDict>>) -> PyResult<Vec<(String, Option<String>)>> {
    let Some(k) = kwargs else { return Ok(Vec::new()) };
    k.iter().filter(|(_, v)| !v.is_none()).map(|(k, v)| Ok((k.extract()?, Some(param(&v)?)))).collect()
}

fn as_refs(p: &[(String, Option<String>)]) -> Vec<(&str, Option<String>)> {
    p.iter().map(|(k, v)| (k.as_str(), v.clone())).collect()
}

// ---- arrays ------------------------------------------------------------------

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

fn from_bytes<'py>(
    py: Python<'py>,
    data: Vec<u8>,
    dtype: &Bound<'py, PyArrayDescr>,
    shape: Vec<usize>,
) -> PyResult<Bound<'py, PyAny>> {
    let flat = PyArray::from_vec(py, data).into_any();
    flat.call_method1("view", (dtype,))?.call_method1("reshape", (shape,))
}

// ---- the tools ---------------------------------------------------------------

/// window(a, *, squeeze=True, f1=None, j1=None, n1=None, min1=None, max1=None, ...)
///
/// Keep a regular subset of every axis, as `gb window` does: f<i>, j<i> and
/// n<i> pick samples (first, stride, count), min<i>/max<i> pick by
/// coordinate. On a cube the coordinates are its axes', and the result's
/// axes start and step where the window does; a plain array takes d<i>/o<i>
/// (defaults 1 and 0). With squeeze, length-1 axes move behind the others,
/// as the tool moves them. Any dtype.
#[pyfunction]
#[pyo3(signature = (a, *, squeeze=true, **kwargs))]
fn window<'py>(
    py: Python<'py>,
    a: &Bound<'py, PyAny>,
    squeeze: bool,
    kwargs: Option<&Bound<'py, PyDict>>,
) -> PyResult<Bound<'py, PyAny>> {
    check_keys("window", kwargs, &["f", "j", "n", "min", "max", "d", "o"], &[])?;
    let cube = to_cube(py, a)?;
    let src = cube.as_ref().map(|(d, _)| d.clone()).unwrap_or_else(|| a.clone());
    let (bytes, dtype, shape) = raw_bytes(py, &src)?;
    let rshape = rsf_shape(&shape);
    let meta = match &cube {
        Some((_, m)) => {
            for ax in 1..=MAX_DIM {
                if kw::<f64>(kwargs, &format!("d{ax}"))?.is_some() || kw::<f64>(kwargs, &format!("o{ax}"))?.is_some() {
                    return Err(PyValueError::new_err(format!("d{ax}/o{ax} come from the cube's axes")));
                }
            }
            m.clone()
        }
        None => {
            let mut m = Meta::of_shape(&rshape);
            for (i, ax) in m.axes.iter_mut().enumerate() {
                ax.d = kw(kwargs, &format!("d{}", i + 1))?.unwrap_or(1.0);
                ax.o = kw(kwargs, &format!("o{}", i + 1))?.unwrap_or(0.0);
            }
            m
        }
    };
    let sels = (1..=MAX_DIM)
        .map(|ax| {
            Ok(AxisSel {
                f: kw(kwargs, &format!("f{ax}"))?,
                j: kw(kwargs, &format!("j{ax}"))?,
                n: kw(kwargs, &format!("n{ax}"))?,
                min: kw(kwargs, &format!("min{ax}"))?,
                max: kw(kwargs, &format!("max{ax}"))?,
            })
        })
        .collect::<PyResult<Vec<_>>>()?;
    let (wins, ometa) = window_meta(&meta, &sels, None, squeeze).map_err(err)?;
    let esize = dtype.itemsize();
    let src = bytes.as_slice()?;
    let out = py.detach(|| window_bytes(src, esize, &rshape, &wins, None));
    let data = from_bytes(py, out, &dtype, ometa.counts().into_iter().rev().collect())?;
    match cube {
        None => Ok(data),
        Some(_) => {
            let mut p = kw_params(kwargs)?;
            if !squeeze {
                p.push(("no-squeeze".into(), Some("y".into())));
            }
            finish(py, data, ometa, "window", &as_refs(&p))
        }
    }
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
    let cube = to_cube(py, a)?;
    let src = cube.as_ref().map(|(d, _)| d.clone()).unwrap_or_else(|| a.clone());
    let arr = real_array(py, &src)?;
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
    let data = match arr {
        Arr::F32(x) => {
            let shape = rsf_shape(x.shape());
            in_place(py, x, out, |d| sm::smooth(d, &shape, &rect, repeat))?
        }
        Arr::F64(x) => {
            let shape = rsf_shape(x.shape());
            in_place(py, x, out, |d| sm::smooth(d, &shape, &rect, repeat))?
        }
    };
    match cube {
        None => Ok(data),
        Some((_, m)) => {
            let mut p = kw_params(kwargs)?;
            if repeat != 1 {
                p.push(("repeat".into(), Some(repeat.to_string())));
            }
            finish(py, data, m, "smooth", &as_refs(&p))
        }
    }
}

/// bandpass(a, d1=None, *, flo=None, fhi=None, nlo=4, nhi=4, pad=False, out=None)
///
/// Zero-phase Butterworth bandpass along axis 1 (numpy's last), as `gb
/// bandpass` does. On a cube the sampling interval is its axis 1's d; a
/// plain array needs d1. float32 or float64.
#[pyfunction]
#[pyo3(signature = (a, d1=None, *, flo=None, fhi=None, nlo=4, nhi=4, pad=false, out=None))]
#[allow(clippy::too_many_arguments)]
fn bandpass<'py>(
    py: Python<'py>,
    a: &Bound<'py, PyAny>,
    d1: Option<f64>,
    flo: Option<f64>,
    fhi: Option<f64>,
    nlo: u32,
    nhi: u32,
    pad: bool,
    out: Option<&Bound<'py, PyAny>>,
) -> PyResult<Bound<'py, PyAny>> {
    let cube = to_cube(py, a)?;
    let d1 = match (&cube, d1) {
        (Some(_), Some(_)) => return Err(PyTypeError::new_err("d1 comes from the cube's axis 1; set it there instead")),
        (Some((_, m)), None) => m.axes.first().map(|a| a.d).unwrap_or(1.0),
        (None, Some(d)) => d,
        (None, None) => {
            return Err(PyTypeError::new_err("bandpass() of a plain array needs d1, the sampling interval of axis 1"));
        }
    };
    let params = Bandpass { flo, fhi, nlo, nhi, pad };
    let src = cube.as_ref().map(|(d, _)| d.clone()).unwrap_or_else(|| a.clone());
    let data = match real_array(py, &src)? {
        Arr::F32(x) => {
            let n1 = *x.shape().last().unwrap_or(&1);
            in_place(py, x, out, |d| bp::bandpass(d, n1, d1, &params))?
        }
        Arr::F64(x) => {
            let n1 = *x.shape().last().unwrap_or(&1);
            in_place(py, x, out, |d| bp::bandpass(d, n1, d1, &params))?
        }
    };
    match cube {
        None => Ok(data),
        Some((_, m)) => {
            let p = [
                ("flo", flo.map(fmt_double)),
                ("fhi", fhi.map(fmt_double)),
                ("nlo", (nlo != 4).then(|| nlo.to_string())),
                ("nhi", (nhi != 4).then(|| nhi.to_string())),
                ("pad", pad.then(|| "y".to_string())),
            ];
            finish(py, data, m, "bandpass", &p)
        }
    }
}

fn forward<'py, T: Real + Element>(
    py: Python<'py>,
    x: PyReadonlyArrayDyn<'py, T>,
    nfft: usize,
    norm: Norm,
) -> PyResult<Bound<'py, PyAny>>
where
    Complex<T>: Element,
{
    let shape = x.shape().to_vec();
    let nin = *shape.last().unwrap_or(&1);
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
/// n1 (rounded up to a 2,3,5,7,11-smooth length with opt=True), as `gb
/// fft1` does. On a cube, axis 1 becomes Frequency from 0 in steps of
/// 1/(nfft d1), and the axis it replaced is recorded in the keys so ifft1
/// gives it back. float32 gives complex64, float64 gives complex128.
#[pyfunction]
#[pyo3(signature = (a, *, norm="backward", n1=None, opt=false))]
fn fft1<'py>(
    py: Python<'py>,
    a: &Bound<'py, PyAny>,
    norm: &str,
    n1: Option<usize>,
    opt: bool,
) -> PyResult<Bound<'py, PyAny>> {
    let nrm = Norm::parse(norm).map_err(err)?;
    let cube = to_cube(py, a)?;
    let src = cube.as_ref().map(|(d, _)| d.clone()).unwrap_or_else(|| a.clone());
    let arr = real_array(py, &src)?;
    let nin = match &arr {
        Arr::F32(x) => x.shape().last().copied(),
        Arr::F64(x) => x.shape().last().copied(),
    }
    .unwrap_or(1);
    let mut nfft = n1.unwrap_or(nin);
    if nfft < nin {
        return Err(PyValueError::new_err(format!("n1={nfft} is shorter than the input's {nin}: fft1 pads, it never cuts")));
    }
    if opt {
        nfft = good_size(nfft);
    }
    // the header first, so an axis without a positive d1 is refused before the work
    let ometa = cube.as_ref().map(|(_, m)| forward_meta(m, nfft)).transpose().map_err(err)?;
    let data = match arr {
        Arr::F32(x) => forward(py, x, nfft, nrm)?,
        Arr::F64(x) => forward(py, x, nfft, nrm)?,
    };
    match ometa {
        None => Ok(data),
        Some(m) => {
            let p = [
                ("norm", (norm != "backward").then(|| norm.to_string())),
                ("n1", n1.map(|n| n.to_string())),
                ("opt", opt.then(|| "y".to_string())),
            ];
            finish(py, data, m, "fft1", &p)
        }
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
/// as `gb fft1 --inv` does. On a cube the length and axis 1 come back from
/// what fft1 recorded (n1 overrides the length) and the fft1_ keys go; a
/// plain spectrum is restored to n1 (default 2*(bins-1)).
#[pyfunction]
#[pyo3(signature = (spec, *, n1=None, norm="backward"))]
fn ifft1<'py>(py: Python<'py>, spec: &Bound<'py, PyAny>, n1: Option<usize>, norm: &str) -> PyResult<Bound<'py, PyAny>> {
    let nrm = Norm::parse(norm).map_err(err)?;
    let cube = to_cube(py, spec)?;
    let (nfft, ometa) = match &cube {
        Some((_, m)) => {
            let (nfft, om) = inverse_meta(m, n1.map(|n| n as i64)).map_err(err)?;
            (Some(nfft), Some(om))
        }
        None => (n1, None),
    };
    let src = cube.as_ref().map(|(d, _)| d.clone()).unwrap_or_else(|| spec.clone());
    let data = if wide(&src, true)? {
        inverse::<f64>(py, c_array(py, &src)?, nfft, nrm)?
    } else {
        inverse::<f32>(py, c_array(py, &src)?, nfft, nrm)?
    };
    match ometa {
        None => Ok(data),
        Some(m) => {
            let p = [
                ("inv", Some("y".to_string())),
                ("n1", n1.map(|n| n.to_string())),
                ("norm", (norm != "backward").then(|| norm.to_string())),
            ];
            finish(py, data, m, "fft1", &p)
        }
    }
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
    if !(1..=MAX_DIM).contains(&pa) || !(1..=MAX_DIM).contains(&pb) || pa == pb || plane > 99 {
        return Err(PyValueError::new_err(format!("plane={plane} must name two different axes, 1 to {MAX_DIM}")));
    }
    let (pa, pb) = (pa.min(pb), pa.max(pb));
    let cube = to_cube(py, a)?;
    let src = cube.as_ref().map(|(d, _)| d.clone()).unwrap_or_else(|| a.clone());
    let (bytes, dtype, shape) = raw_bytes(py, &src)?;
    let mut rshape = rsf_shape(&shape);
    while rshape.len() < pb {
        rshape.push(1);
    }
    let esize = dtype.itemsize();
    let src = bytes.as_slice()?;
    let out = py.detach(|| tr::transp(src, esize, &rshape, pa, pb));
    rshape.swap(pa - 1, pb - 1);
    let data = from_bytes(py, out, &dtype, rshape.into_iter().rev().collect())?;
    match cube {
        None => Ok(data),
        Some((_, m)) => finish(py, data, transp_meta(&m, pa, pb), "transp", &[("plane", Some(plane.to_string()))]),
    }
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
    Ok(())
}

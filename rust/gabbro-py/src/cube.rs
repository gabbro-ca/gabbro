// the Cube and Axis classes: the core's Meta and Axis with a numpy array,
// and turning a call's input into a cube (a Cube, an RSF file object, a
// path) and its result back into one with a history line.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use std::path::{Path, PathBuf};

use gabbro_core::io::rsf::{free_keys, is_reserved};
use gabbro_core::io::zarr::{attribute_json, chunk_shape, meta_of_json};
use gabbro_core::meta::history_line_ok;
use gabbro_core::pipeline::Pipeline;
use gabbro_core::pipeline::steps::{self, Bind, MathArgs, Streamed};
use gabbro_core::{Axis, Kv, Meta, Value};
use numpy::{PyArray1, PyUntypedArray};
use pyo3::exceptions::{PyImportError, PyTypeError, PyUserWarning, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyComplex, PyDict, PyFloat, PyInt, PyList, PyString, PyTuple, PyType};

use crate::io::{dtype_from, open, write_rsf};
use crate::{counts_of_shape, err};

/// Axis(n, d=1.0, o=0.0, label=None, unit=None)
///
/// One axis: n samples from o in steps of d, with an optional label and
/// unit. Immutable; the core's `Axis`.
#[pyclass(name = "Axis", module = "gabbro_rs", frozen, eq)]
#[derive(Clone, PartialEq)]
pub(crate) struct PyAxis(Axis);

#[pymethods]
impl PyAxis {
    #[new]
    #[pyo3(signature = (n, d=1.0, o=0.0, label=None, unit=None))]
    fn new(n: i64, d: f64, o: f64, label: Option<String>, unit: Option<String>) -> PyResult<Self> {
        let n = usize::try_from(n).map_err(|_| {
            PyValueError::new_err(format!("an axis holds 0 or more samples, not {n}"))
        })?;
        Ok(PyAxis(Axis {
            n,
            d,
            o,
            label,
            unit,
        }))
    }

    #[getter]
    fn n(&self) -> usize {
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
        PyArray1::from_vec(py, (0..a.n).map(|i| a.o + a.d * i as f64).collect())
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
        Ok(format!(
            "Axis(n={}, d={}, o={}, label={}, unit={})",
            a.n,
            a.d,
            a.o,
            s(&a.label)?,
            s(&a.unit)?
        ))
    }

    fn __reduce__<'py>(
        slf: &Bound<'py, Self>,
    ) -> PyResult<(Bound<'py, PyType>, Bound<'py, PyTuple>)> {
        let a = &slf.get().0;
        let args = (a.n, a.d, a.o, a.label.clone(), a.unit.clone()).into_pyobject(slf.py())?;
        Ok((slf.get_type(), args))
    }
}

/// An axis from a gabbro_rs.Axis or any object with `n`, `d`, `o`, `label`
/// and `unit` attributes (`gabbro.io.rsf.Axis`, a namedtuple).
pub(crate) fn axis_from(ob: &Bound<'_, PyAny>) -> PyResult<Axis> {
    if let Ok(a) = ob.cast::<PyAxis>() {
        return Ok(a.get().0.clone());
    }
    let s = |name: &str| -> PyResult<Option<String>> {
        let v = ob.getattr(name)?;
        if v.is_none() {
            Ok(None)
        } else {
            Ok(Some(v.str()?.to_string()))
        }
    };
    Ok(Axis {
        n: ob.getattr("n")?.extract()?,
        d: ob.getattr("d")?.extract()?,
        o: ob.getattr("o")?.extract()?,
        label: s("label")?,
        unit: s("unit")?,
    })
}

/// A key's value from python: an int (or numpy integer) or a float (or
/// anything with `__float__`) as that number, anything else (a bool
/// included) as its str().
fn value_from(v: &Bound<'_, PyAny>) -> PyResult<Value> {
    if v.is_instance_of::<PyBool>() {
        return Ok(Value::Str(v.str()?.to_string()));
    }
    if v.is_instance_of::<PyInt>() || v.hasattr("__index__")? {
        return Ok(Value::Int(v.extract()?));
    }
    if v.is_instance_of::<PyFloat>() || v.hasattr("__float__")? {
        return Ok(Value::Float(v.extract()?));
    }
    Ok(Value::Str(v.str()?.to_string()))
}

/// Free header keys from a dict (or pairs), each an int, a float or text.
pub(crate) fn keys_from(ob: Option<&Bound<'_, PyAny>>) -> PyResult<Vec<Kv>> {
    let Some(ob) = ob else { return Ok(Vec::new()) };
    let pairs: Vec<(String, Bound<'_, PyAny>)> = match ob.cast::<PyDict>() {
        Ok(d) => d
            .iter()
            .map(|(k, v)| Ok((k.extract()?, v)))
            .collect::<PyResult<_>>()?,
        Err(_) => ob
            .try_iter()?
            .map(|kv| kv?.extract())
            .collect::<PyResult<_>>()?,
    };
    let mut m = Meta::default();
    for (k, v) in pairs {
        m.set(&k, value_from(&v)?).map_err(err)?;
    }
    Ok(m.keys)
}

/// The counts of an array-like's axes (its `shape` reversed), axis 1 first.
pub(crate) fn counts_of(data: &Bound<'_, PyAny>) -> PyResult<Vec<usize>> {
    Ok(counts_of_shape(
        &data.getattr("shape")?.extract::<Vec<usize>>()?,
    ))
}

/// Whether `ob` can be a cube's storage as it is: anything with a `shape`,
/// a `dtype` and indexing (numpy, a `zarr.Array`, h5py, dask). A list or
/// a tuple is an array's contents instead.
pub(crate) fn is_storage(ob: &Bound<'_, PyAny>) -> PyResult<bool> {
    if ob.is_instance_of::<PyList>() || ob.is_instance_of::<PyTuple>() {
        return Ok(false);
    }
    if !(ob.hasattr("shape")? && ob.hasattr("dtype")? && ob.hasattr("__getitem__")?) {
        return Ok(false);
    }
    // a dtype numpy reads (a torch tensor's isn't), else it is converted
    Ok(ob
        .py()
        .import("numpy")?
        .call_method1("dtype", (ob.getattr("dtype")?,))
        .is_ok())
}

/// `ob` as storage: itself when it is one, else `np.asanyarray(ob)`.
fn storage<'py>(ob: &Bound<'py, PyAny>) -> PyResult<Bound<'py, PyAny>> {
    if is_storage(ob)? {
        Ok(ob.clone())
    } else {
        ob.py().import("numpy")?.call_method1("asanyarray", (ob,))
    }
}

/// zarr-python, or the ImportError saying how to get it.
/// zarr-python 2 counts as missing: its API and store layout are older.
pub(crate) fn zarr(py: Python<'_>) -> PyResult<Bound<'_, PyModule>> {
    let missing = || {
        PyImportError::new_err("a cube on disk needs zarr-python 3: pip install gabbro-rs[zarr]")
    };
    let z = py.import("zarr").map_err(|e| {
        if e.is_instance_of::<PyImportError>(py) {
            missing()
        } else {
            e
        }
    })?;
    let version: String = z
        .getattr("__version__")
        .and_then(|v| v.extract())
        .unwrap_or_default();
    match version
        .split('.')
        .next()
        .and_then(|m| m.parse::<u32>().ok())
    {
        Some(major) if major >= 3 => Ok(z),
        _ => Err(missing()),
    }
}

/// The header a store's "gabbro" attribute gives (a `zarr.Array`, or
/// anything with an `attrs` mapping holding one), or None. `name` names it
/// in messages.
pub(crate) fn header_of(
    py: Python<'_>,
    storage: &Bound<'_, PyAny>,
    name: &Path,
) -> PyResult<Option<Meta>> {
    let Ok(attrs) = storage.getattr("attrs") else {
        return Ok(None);
    };
    if !attrs
        .call_method1("__contains__", ("gabbro",))
        .and_then(|b| b.extract::<bool>())
        .unwrap_or(false)
    {
        return Ok(None);
    }
    let all = PyDict::new(py);
    all.set_item("gabbro", attrs.get_item("gabbro")?)?;
    let text: String = py
        .import("json")?
        .call_method1("dumps", (all,))?
        .extract()?;
    let shape: Vec<u64> = storage.getattr("shape")?.extract()?;
    meta_of_json(name, &shape, &text).map(Some).map_err(err)
}

/// The "gabbro" attribute for `meta`, as a python object to store.
fn attribute_of<'py>(py: Python<'py>, meta: &Meta) -> PyResult<Bound<'py, PyAny>> {
    py.import("json")?
        .call_method1("loads", (attribute_json(meta),))
}

fn check_history(history: &[String]) -> PyResult<()> {
    match history.iter().find(|h| !history_line_ok(h)) {
        Some(h) => Err(PyValueError::new_err(format!(
            "a history line is one line: {h:?}"
        ))),
        None => Ok(()),
    }
}

/// Axes from `Axis` objects, axis-like ones, or counts (a count `n` is
/// `Axis(n)`).
fn axes_from(items: &[Bound<'_, PyAny>]) -> PyResult<Vec<Axis>> {
    items
        .iter()
        .map(|a| match a.extract::<i64>() {
            Ok(n) if a.cast::<PyAxis>().is_err() => Ok(PyAxis::new(n, 1.0, 0.0, None, None)?.0),
            _ => axis_from(a),
        })
        .collect()
}

/// What `Cube.zeros`, `empty` and `full` make: numpy storage, or with
/// `path` a new zarr store in the layout gb writes.
#[allow(clippy::too_many_arguments, reason = "the python call's keywords")]
fn shortcut(
    py: Python<'_>,
    how: &str,
    axes: Vec<Bound<'_, PyAny>>,
    fill: Option<Bound<'_, PyAny>>,
    dtype: Option<Bound<'_, PyAny>>,
    keys: Option<&Bound<'_, PyAny>>,
    history: Option<Vec<String>>,
    path: Option<PathBuf>,
) -> PyResult<Cube> {
    let history = history.unwrap_or_default();
    check_history(&history)?;
    let meta = Meta {
        axes: axes_from(&axes)?,
        keys: keys_from(keys)?,
        history,
    };
    let shape: Vec<usize> = meta.counts().into_iter().rev().collect();
    let np = py.import("numpy")?;
    let dt = match dtype {
        Some(d) => np.call_method1("dtype", (d,))?,
        None => np.call_method1("dtype", ("f4",))?,
    };
    let Some(path) = path else {
        let data = match &fill {
            Some(f) => np.call_method1("full", (shape, f, dt))?,
            None => np.call_method1(how, (shape, dt))?,
        };
        return Cube::make(&data, meta);
    };
    if path
        .extension()
        .is_some_and(|e| e == "rsf" || e == "arrows" || e == "arrow")
    {
        return Err(PyValueError::new_err(format!(
            "{}: a cube on disk is a zarr store; name it something other than .rsf or .arrows",
            path.display()
        )));
    }
    if meta.axes.is_empty() {
        return Err(PyValueError::new_err("a store needs at least one axis"));
    }
    // a type gb can read back, so the store works with every tool
    dtype_from(dt.cast()?)?;
    let zarr = zarr(py)?;
    if path.exists() {
        return Err(PyValueError::new_err(format!(
            "{} exists; a new store is never written over something",
            path.display()
        )));
    }
    let shape64: Vec<u64> = shape.iter().map(|&n| n as u64).collect();
    let attrs = PyDict::new(py);
    attrs.set_item("gabbro", attribute_of(py, &meta)?)?;
    let kw = PyDict::new(py);
    kw.set_item("store", path.to_string_lossy())?;
    kw.set_item("shape", &shape)?;
    kw.set_item(
        "chunks",
        chunk_shape(&shape64, dt.getattr("itemsize")?.extract()?),
    )?;
    kw.set_item("dtype", &dt)?;
    match fill {
        Some(f) => kw.set_item("fill_value", f)?,
        None => kw.set_item("fill_value", 0)?,
    }
    kw.set_item("compressors", py.None())?;
    kw.set_item("zarr_format", 3)?;
    kw.set_item("attributes", attrs)?;
    kw.set_item("overwrite", false)?;
    let arr = zarr.call_method("create_array", (), Some(&kw))?;
    Cube::make(&arr, meta)
}

/// Cube(data, axes=None, keys=None, history=None)
///
/// An array with what its header says: the axes (axis 1 first,
/// numpy's last), the free keys and the history lines. What a `gb` tool
/// reads and writes, held in memory or memory-mapped. Axes default to unit
/// ones (d=1, o=0). The core's `Meta` and a numpy array; `keys` and
/// `history` return copies, and `replace` makes a changed cube.
#[pyclass(name = "Cube", module = "gabbro_rs", subclass)]
pub(crate) struct Cube {
    data: Py<PyAny>,
    meta: Meta,
}

impl Cube {
    pub(crate) fn make(data: &Bound<'_, PyAny>, meta: Meta) -> PyResult<Cube> {
        let data = storage(data)?;
        meta.check_counts(&counts_of(&data)?).map_err(err)?;
        Ok(Cube {
            data: data.unbind(),
            meta,
        })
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
        let py = data.py();
        let arr = storage(data)?;
        // a zarr array brings its header, unless the call gives one
        let name = arr
            .getattr("store")
            .and_then(|s| s.str())
            .map(|s| s.to_string())
            .unwrap_or_else(|_| "the array".into());
        let base = header_of(py, &arr, Path::new(&name))?;
        let axes = match (axes, &base) {
            (Some(a), _) => a.iter().map(axis_from).collect::<PyResult<_>>()?,
            (None, Some(m)) => m.axes.clone(),
            (None, None) => Meta::of_shape(&counts_of(&arr)?).axes,
        };
        let keys = match (keys, &base) {
            (None, Some(m)) => m.keys.clone(),
            (k, _) => keys_from(k)?,
        };
        let history = history
            .or_else(|| base.map(|m| m.history))
            .unwrap_or_default();
        check_history(&history)?;
        Cube::make(
            &arr,
            Meta {
                axes,
                keys,
                history,
            },
        )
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
            match &kv.val {
                Value::Int(i) => d.set_item(&kv.key, i)?,
                Value::Float(f) => d.set_item(&kv.key, f)?,
                Value::Str(t) | Value::Bare(t) => d.set_item(&kv.key, t)?,
            }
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
    fn ndim(&self, py: Python<'_>) -> PyResult<usize> {
        self.data.bind(py).getattr("shape")?.len()
    }

    /// zeros(axes, dtype="f4", *, keys=None, history=None, path=None)
    ///
    /// A cube of zeros over `axes` (`Axis` objects or counts, axis 1
    /// first). In memory by default; with `path`, a new zarr store there
    /// (zarr-python), laid out as `gb` writes one, where a chunk never
    /// written takes no space and reads as zero.
    #[classmethod]
    #[pyo3(signature = (axes, dtype=None, *, keys=None, history=None, path=None))]
    fn zeros(
        _cls: &Bound<'_, PyType>,
        py: Python<'_>,
        axes: Vec<Bound<'_, PyAny>>,
        dtype: Option<Bound<'_, PyAny>>,
        keys: Option<&Bound<'_, PyAny>>,
        history: Option<Vec<String>>,
        path: Option<PathBuf>,
    ) -> PyResult<Cube> {
        shortcut(py, "zeros", axes, None, dtype, keys, history, path)
    }

    /// empty(axes, dtype="f4", *, keys=None, history=None, path=None)
    ///
    /// As `zeros`, without setting the samples in memory (a store reads
    /// zeros until written).
    #[classmethod]
    #[pyo3(signature = (axes, dtype=None, *, keys=None, history=None, path=None))]
    fn empty(
        _cls: &Bound<'_, PyType>,
        py: Python<'_>,
        axes: Vec<Bound<'_, PyAny>>,
        dtype: Option<Bound<'_, PyAny>>,
        keys: Option<&Bound<'_, PyAny>>,
        history: Option<Vec<String>>,
        path: Option<PathBuf>,
    ) -> PyResult<Cube> {
        shortcut(py, "empty", axes, None, dtype, keys, history, path)
    }

    /// full(axes, fill, dtype="f4", *, keys=None, history=None, path=None)
    ///
    /// As `zeros`, every sample `fill` (a store's fill value).
    #[classmethod]
    #[pyo3(signature = (axes, fill, dtype=None, *, keys=None, history=None, path=None))]
    #[allow(clippy::too_many_arguments, reason = "the python call's keywords")]
    fn full(
        _cls: &Bound<'_, PyType>,
        py: Python<'_>,
        axes: Vec<Bound<'_, PyAny>>,
        fill: Bound<'_, PyAny>,
        dtype: Option<Bound<'_, PyAny>>,
        keys: Option<&Bound<'_, PyAny>>,
        history: Option<Vec<String>>,
        path: Option<PathBuf>,
    ) -> PyResult<Cube> {
        shortcut(py, "full", axes, Some(fill), dtype, keys, history, path)
    }

    /// Write the cube's axes, keys and history to its store's "gabbro"
    /// attribute: for a cube over a writable zarr store, whose samples are
    /// already on disk.
    fn save_header(&self, py: Python<'_>) -> PyResult<()> {
        let data = self.data.bind(py);
        let writable = data.hasattr("attrs")?
            && data
                .getattr("read_only")
                .and_then(|r| r.extract::<bool>())
                .is_ok_and(|r| !r);
        if !writable {
            return Err(PyTypeError::new_err(
                "only a cube backed by a writable zarr store keeps its header on disk",
            ));
        }
        let new = PyDict::new(py);
        new.set_item("gabbro", attribute_of(py, &self.meta)?)?;
        data.getattr("attrs")?.call_method1("update", (new,))?;
        Ok(())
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
        let ax: Vec<String> = self
            .meta
            .axes
            .iter()
            .map(|a| format!("{}[{}]", a.label.as_deref().unwrap_or("?"), a.n))
            .collect();
        Ok(format!(
            "<Cube {} axes=({})>",
            self.data.bind(py).getattr("dtype")?,
            ax.join(", ")
        ))
    }

    /// A cube with some parts replaced and the rest kept. `keys` gives
    /// the whole new set; a str in it that is the text of a bare token
    /// this cube holds under that key stays that bare token, so the keys
    /// of `c.keys` handed back with one added are written as they were.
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
            keys: if keys.is_some() {
                own_bare(keys_from(keys)?, &self.meta)
            } else {
                self.meta.keys.clone()
            },
            history: history.unwrap_or_else(|| self.meta.history.clone()),
        };
        Cube::make(data.unwrap_or(self.data.bind(py)), meta)
    }

    /// write(path, *, reldatapath=None, absdatapath=None)
    ///
    /// Write the cube as an RSF file with the `gb` tools' writer, so the
    /// binary goes where a tool's would and the header reads the same:
    /// packed unless asked, reldatapath= a directory relative to the header
    /// (True for beside it), or absdatapath= a directory to mirror the
    /// header's under (True for gabbro/rsf in the user's cache directory). RSF has no data_format for
    /// complex128, int64, int8 or the unsigned types past uint8, so a cube
    /// of one of those is refused: write it to a zarr store instead.
    #[pyo3(signature = (path, *, reldatapath=None, absdatapath=None))]
    fn write(
        &self,
        py: Python<'_>,
        path: PathBuf,
        reldatapath: Option<&Bound<'_, PyAny>>,
        absdatapath: Option<&Bound<'_, PyAny>>,
    ) -> PyResult<()> {
        write_rsf(
            py,
            self.data.bind(py),
            &self.meta,
            &path,
            crate::pipeline::layout(reldatapath, absdatapath)?,
        )
    }

    /// Above numpy's arrays, so `ndarray + cube` is the cube's `__radd__`
    /// (a new cube) rather than numpy's sum of two arrays.
    #[classattr]
    fn __array_priority__() -> f64 {
        20.0
    }

    /// cube + other: see [`binop`].
    fn __add__<'py>(
        slf: &Bound<'py, Self>,
        other: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        binop(slf, other, '+', false)
    }

    /// other + cube: see [`binop`].
    fn __radd__<'py>(
        slf: &Bound<'py, Self>,
        other: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        binop(slf, other, '+', true)
    }

    /// cube - other: see [`binop`].
    fn __sub__<'py>(
        slf: &Bound<'py, Self>,
        other: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        binop(slf, other, '-', false)
    }

    /// other - cube: see [`binop`].
    fn __rsub__<'py>(
        slf: &Bound<'py, Self>,
        other: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        binop(slf, other, '-', true)
    }

    /// cube * other: see [`binop`].
    fn __mul__<'py>(
        slf: &Bound<'py, Self>,
        other: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        binop(slf, other, '*', false)
    }

    /// other * cube: see [`binop`].
    fn __rmul__<'py>(
        slf: &Bound<'py, Self>,
        other: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        binop(slf, other, '*', true)
    }

    /// cube / other: see [`binop`].
    fn __truediv__<'py>(
        slf: &Bound<'py, Self>,
        other: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        binop(slf, other, '/', false)
    }

    /// other / cube: see [`binop`].
    fn __rtruediv__<'py>(
        slf: &Bound<'py, Self>,
        other: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        binop(slf, other, '/', true)
    }

    /// cube ** other: see [`binop`].
    fn __pow__<'py>(
        slf: &Bound<'py, Self>,
        other: &Bound<'py, PyAny>,
        modulo: Option<&Bound<'py, PyAny>>,
    ) -> PyResult<Bound<'py, PyAny>> {
        if modulo.is_some() {
            return Ok(slf.py().NotImplemented().into_bound(slf.py()));
        }
        binop(slf, other, '^', false)
    }

    /// other ** cube: see [`binop`].
    fn __rpow__<'py>(
        slf: &Bound<'py, Self>,
        other: &Bound<'py, PyAny>,
        modulo: Option<&Bound<'py, PyAny>>,
    ) -> PyResult<Bound<'py, PyAny>> {
        if modulo.is_some() {
            return Ok(slf.py().NotImplemented().into_bound(slf.py()));
        }
        binop(slf, other, '^', true)
    }

    /// -cube: each sample negated, through `math --result=-input`.
    fn __neg__<'py>(slf: &Bound<'py, Self>) -> PyResult<Bound<'py, PyAny>> {
        math_of(slf, "-input")
    }

    /// abs(cube): [`Cube.abs`].
    fn __abs__<'py>(slf: &Bound<'py, Self>) -> PyResult<Bound<'py, PyAny>> {
        math_of(slf, "abs(input)")
    }

    /// abs() -> Cube
    ///
    /// A new cube of the modulus of each sample, real for a complex cube (also `abs(cube)`): `math --result=abs(input)`, in double,
    /// rounded once to the cube's precision.
    fn abs<'py>(slf: &Bound<'py, Self>) -> PyResult<Bound<'py, PyAny>> {
        math_of(slf, "abs(input)")
    }

    /// re() -> Cube
    ///
    /// A new cube of the real part of each sample, the sample itself for a real cube: `math --result=re(input)`, in double,
    /// rounded once to the cube's precision.
    fn re<'py>(slf: &Bound<'py, Self>) -> PyResult<Bound<'py, PyAny>> {
        math_of(slf, "re(input)")
    }

    /// im() -> Cube
    ///
    /// A new cube of the imaginary part of each sample, zero for a real cube: `math --result=im(input)`, in double,
    /// rounded once to the cube's precision.
    fn im<'py>(slf: &Bound<'py, Self>) -> PyResult<Bound<'py, PyAny>> {
        math_of(slf, "im(input)")
    }

    /// arg() -> Cube
    ///
    /// A new cube of the angle of each sample in `[-pi, pi]`, real; 0 or pi for a real cube: `math --result=arg(input)`, in double,
    /// rounded once to the cube's precision.
    fn arg<'py>(slf: &Bound<'py, Self>) -> PyResult<Bound<'py, PyAny>> {
        math_of(slf, "arg(input)")
    }

    /// conj() -> Cube
    ///
    /// A new cube of the conjugate of each sample, the sample itself for a real cube: `math --result=conj(input)`, in double,
    /// rounded once to the cube's precision.
    fn conj<'py>(slf: &Bound<'py, Self>) -> PyResult<Bound<'py, PyAny>> {
        math_of(slf, "conj(input)")
    }

    /// sqrt() -> Cube
    ///
    /// A new cube of the square root of each sample, the principal one for a complex cube (NaN for a negative real sample): `math --result=sqrt(input)`, in double,
    /// rounded once to the cube's precision.
    fn sqrt<'py>(slf: &Bound<'py, Self>) -> PyResult<Bound<'py, PyAny>> {
        math_of(slf, "sqrt(input)")
    }

    /// exp() -> Cube
    ///
    /// A new cube of e to the power of each sample: `math --result=exp(input)`, in double,
    /// rounded once to the cube's precision.
    fn exp<'py>(slf: &Bound<'py, Self>) -> PyResult<Bound<'py, PyAny>> {
        math_of(slf, "exp(input)")
    }

    /// log() -> Cube
    ///
    /// A new cube of the natural log of each sample, the principal one for a complex cube (NaN for a negative real sample): `math --result=log(input)`, in double,
    /// rounded once to the cube's precision.
    fn log<'py>(slf: &Bound<'py, Self>) -> PyResult<Bound<'py, PyAny>> {
        math_of(slf, "log(input)")
    }

    /// log10() -> Cube
    ///
    /// A new cube of the base-10 log of each sample, the principal one for a complex cube: `math --result=log10(input)`, in double,
    /// rounded once to the cube's precision.
    fn log10<'py>(slf: &Bound<'py, Self>) -> PyResult<Bound<'py, PyAny>> {
        math_of(slf, "log10(input)")
    }

    /// sin() -> Cube
    ///
    /// A new cube of the sine of each sample: `math --result=sin(input)`, in double,
    /// rounded once to the cube's precision.
    fn sin<'py>(slf: &Bound<'py, Self>) -> PyResult<Bound<'py, PyAny>> {
        math_of(slf, "sin(input)")
    }

    /// cos() -> Cube
    ///
    /// A new cube of the cosine of each sample: `math --result=cos(input)`, in double,
    /// rounded once to the cube's precision.
    fn cos<'py>(slf: &Bound<'py, Self>) -> PyResult<Bound<'py, PyAny>> {
        math_of(slf, "cos(input)")
    }

    /// tan() -> Cube
    ///
    /// A new cube of the tangent of each sample: `math --result=tan(input)`, in double,
    /// rounded once to the cube's precision.
    fn tan<'py>(slf: &Bound<'py, Self>) -> PyResult<Bound<'py, PyAny>> {
        math_of(slf, "tan(input)")
    }

    /// asin() -> Cube
    ///
    /// A new cube of the arcsine of each sample, the principal one for a complex cube: `math --result=asin(input)`, in double,
    /// rounded once to the cube's precision.
    fn asin<'py>(slf: &Bound<'py, Self>) -> PyResult<Bound<'py, PyAny>> {
        math_of(slf, "asin(input)")
    }

    /// acos() -> Cube
    ///
    /// A new cube of the arccosine of each sample, the principal one for a complex cube: `math --result=acos(input)`, in double,
    /// rounded once to the cube's precision.
    fn acos<'py>(slf: &Bound<'py, Self>) -> PyResult<Bound<'py, PyAny>> {
        math_of(slf, "acos(input)")
    }

    /// atan() -> Cube
    ///
    /// A new cube of the arctangent of each sample, the principal one for a complex cube: `math --result=atan(input)`, in double,
    /// rounded once to the cube's precision.
    fn atan<'py>(slf: &Bound<'py, Self>) -> PyResult<Bound<'py, PyAny>> {
        math_of(slf, "atan(input)")
    }

    /// sinh() -> Cube
    ///
    /// A new cube of the hyperbolic sine of each sample: `math --result=sinh(input)`, in double,
    /// rounded once to the cube's precision.
    fn sinh<'py>(slf: &Bound<'py, Self>) -> PyResult<Bound<'py, PyAny>> {
        math_of(slf, "sinh(input)")
    }

    /// cosh() -> Cube
    ///
    /// A new cube of the hyperbolic cosine of each sample: `math --result=cosh(input)`, in double,
    /// rounded once to the cube's precision.
    fn cosh<'py>(slf: &Bound<'py, Self>) -> PyResult<Bound<'py, PyAny>> {
        math_of(slf, "cosh(input)")
    }

    /// tanh() -> Cube
    ///
    /// A new cube of the hyperbolic tangent of each sample: `math --result=tanh(input)`, in double,
    /// rounded once to the cube's precision.
    fn tanh<'py>(slf: &Bound<'py, Self>) -> PyResult<Bound<'py, PyAny>> {
        math_of(slf, "tanh(input)")
    }

    /// floor() -> Cube
    ///
    /// A new cube of the largest integer not above each sample; a complex cube is refused: `math --result=floor(input)`, in double,
    /// rounded once to the cube's precision.
    fn floor<'py>(slf: &Bound<'py, Self>) -> PyResult<Bound<'py, PyAny>> {
        math_of(slf, "floor(input)")
    }

    /// ceil() -> Cube
    ///
    /// A new cube of the smallest integer not below each sample; a complex cube is refused: `math --result=ceil(input)`, in double,
    /// rounded once to the cube's precision.
    fn ceil<'py>(slf: &Bound<'py, Self>) -> PyResult<Bound<'py, PyAny>> {
        math_of(slf, "ceil(input)")
    }

    /// The cube as pickle and copy rebuild it: the constructor's
    /// arguments, then the names of the keys that are bare tokens, which
    /// the `keys` dict holds as str like any text (None when there are
    /// none, and `__setstate__` is then not called).
    fn __reduce__<'py>(slf: &Bound<'py, Self>) -> PyResult<Bound<'py, PyTuple>> {
        let py = slf.py();
        let c = slf.borrow();
        let args =
            (c.data.clone_ref(py), c.axes(py)?, c.keys(py)?, c.history()).into_pyobject(py)?;
        let bare: Vec<String> = c
            .meta
            .keys
            .iter()
            .filter(|kv| matches!(kv.val, Value::Bare(_)))
            .map(|kv| kv.key.clone())
            .collect();
        (slf.get_type(), args, (!bare.is_empty()).then_some(bare)).into_pyobject(py)
    }

    /// The second half of `__reduce__`: the keys named are bare tokens
    /// again. One that is not text, or not there, is left as it is.
    fn __setstate__(&mut self, bare: Vec<String>) {
        for kv in self
            .meta
            .keys
            .iter_mut()
            .filter(|kv| bare.contains(&kv.key))
        {
            if let Value::Str(s) = &kv.val {
                kv.val = Value::Bare(s.clone());
            }
        }
    }
}

/// Whether a cube's samples are single precision (float32 or complex64).
fn single_of(data: &Bound<'_, PyAny>) -> PyResult<bool> {
    let dt = data.getattr("dtype")?.str()?.to_string();
    Ok(dt == "float32" || dt == "complex64")
}

/// `cube op other` (or `other op cube`, `reflected`) through `gb math`,
/// as a new cube with the cube's header, each operation in double and
/// rounded once to the output (the cube operators). A real number is
/// written into the expression. Anything else is a cube over the cube's
/// axes, taken lazily: another cube as it is, or any array with a shape
/// and a dtype (numpy, a zarr array, dask), streamed beside the cube a
/// slab at a time, never loaded whole. A numpy array (or a complex
/// number) broadcasts to the cube's shape as numpy would, and an int or
/// bool array is read as float of the cube's precision. What is no array
/// of numbers gives NotImplemented, so Python raises its TypeError. A
/// Python number that is no literal (complex, inf, nan) takes the cube's
/// precision, as numpy's rule for Python scalars has it.
fn binop<'py>(
    slf: &Bound<'py, Cube>,
    other: &Bound<'py, PyAny>,
    op: char,
    reflected: bool,
) -> PyResult<Bound<'py, PyAny>> {
    let py = slf.py();
    let order = |b: &str| {
        if reflected {
            format!("{b}{op}input")
        } else {
            format!("input{op}{b}")
        }
    };
    if (other.is_instance_of::<PyInt>() || other.is_instance_of::<PyFloat>())
        && !other.is_instance_of::<PyBool>()
        && let Ok(v) = other.extract::<f64>()
        && v.is_finite()
    {
        // the shortest token that reads back as v
        return math_of(slf, &order(&format!("({v:?})")));
    }
    let np = py.import("numpy")?;
    let (cube_data, cube_meta) = {
        let c = slf.borrow();
        (c.data.bind(py).clone(), c.meta.clone())
    };
    let (mut data, meta) = match other.cast::<Cube>() {
        Ok(o) => {
            let o = o.borrow();
            (o.data.bind(py).clone(), o.meta.clone())
        }
        Err(_) => {
            let arraylike = other.hasattr("shape")? && other.hasattr("dtype")?;
            let data = if arraylike {
                other.clone()
            } else if other.is_instance_of::<PyComplex>()
                || (other.is_instance_of::<PyFloat>() && !other.is_instance_of::<PyBool>())
            {
                // a Python number takes the cube's precision, as numpy gives
                // it (NEP 50): a float cube times 1j is complex64
                let complex = other.is_instance_of::<PyComplex>();
                let dt = match (complex, single_of(&cube_data)?) {
                    (true, true) => "complex64",
                    (true, false) => "complex128",
                    (false, true) => "float32",
                    (false, false) => "float64",
                };
                np.call_method1("asarray", (other, dt))?
            } else {
                match np.call_method1("asarray", (other,)) {
                    Ok(a) => a,
                    Err(_) => return Ok(py.NotImplemented().into_bound(py)),
                }
            };
            (data, cube_meta.clone())
        }
    };
    let kind: String = np
        .call_method1("dtype", (data.getattr("dtype")?,))?
        .getattr("kind")?
        .extract()?;
    if !"biufc".contains(kind.as_str()) || kind.is_empty() {
        return Ok(py.NotImplemented().into_bound(py));
    }
    let shape = cube_data.getattr("shape")?;
    if data.cast::<PyUntypedArray>().is_ok() && !data.getattr("shape")?.eq(&shape)? {
        // a view: nothing is copied
        data = np.call_method1("broadcast_to", (&data, &shape))?;
    }
    meta.check_counts(&counts_of(&data)?).map_err(err)?;
    let single = single_of(&cube_data)?;
    let itemsize: usize = np
        .call_method1("dtype", (data.getattr("dtype")?,))?
        .getattr("itemsize")?
        .extract()?;
    let convert = match kind.as_str() {
        "b" | "i" | "u" => Some(if single { "float32" } else { "float64" }),
        "f" if itemsize < 4 => Some("float32"),
        _ => None,
    };
    let convert = convert.map(|c| pyo3::types::PyString::new(py, c).into_any());
    let s = crate::slabs::source_as(py, &data, &meta.counts(), convert.as_ref())?;
    let named = s
        .store
        .as_ref()
        .map_or_else(|| "array".to_string(), |p| p.display().to_string());
    let bound = Streamed::new(meta, s.dtype, s.store.into_iter().collect(), s.source);
    let expr = order("b");
    let words = [
        "math".to_string(),
        format!("--result={expr}"),
        format!("--bind=b={named}"),
    ];
    let parse = |input: Option<PathBuf>| -> PyResult<Pipeline> {
        let tool = gabbro_cli::tools::find("math").expect("math is a tool");
        let m = tool
            .cli()
            .try_get_matches_from(&words)
            .map_err(|e| PyValueError::new_err(e.to_string()))?;
        let step = steps::math(MathArgs {
            expr: expr.clone(),
            bind: vec![("b".to_string(), Bind::Source(bound.clone()))],
            grid: false,
        })
        .map_err(err)?;
        let mut p = Pipeline::new();
        p.name_steps();
        p.push("math", step, gabbro_cli::cli::stamp("math", &m, &[input]));
        Ok(p)
    };
    crate::pipeline::run_built(py, slf.as_any(), &parse)
}

/// `expr` of a cube through `gb math`, as a new cube in memory: the
/// single-cube methods (`Cube.abs`, `Cube.sqrt`, ...). A store-backed
/// cube is read a chunk at a time.
fn math_of<'py>(slf: &Bound<'py, Cube>, expr: &str) -> PyResult<Bound<'py, PyAny>> {
    let py = slf.py();
    let options = PyDict::new(py);
    options.set_item("result", expr)?;
    crate::pipeline::run_tool(
        py,
        "math",
        slf.as_any(),
        None,
        None,
        None,
        None,
        None,
        Some(&options),
    )
}

/// `keys` as a caller gave them, with this cube's own bare tokens kept: a
/// str that is the text of a bare token `own` holds under the same key is
/// that token, not text to quote. Python has one str for both, so this is
/// how a key that was not changed goes on being written as it came.
fn own_bare(mut keys: Vec<Kv>, own: &Meta) -> Vec<Kv> {
    for kv in &mut keys {
        if let (Value::Str(new), Some(old @ Value::Bare(was))) = (&kv.val, own.get(&kv.key))
            && new == was
        {
            kv.val = old.clone();
        }
    }
    keys
}

/// The free keys of a file object (a `gabbro.io.rsf` file, or one shaped
/// like it). Its `header` holds every value as text, a bare 42 and a
/// quoted "42" alike; what tells them apart is the header text the object
/// parsed, which it carries as `_text`. The keys are typed from that
/// text, as a reader types them, so the object gives the keys its file
/// gave when it was read: nothing is read from its path, and what is
/// there when the call is made (the file rewritten, moved or gone, or
/// another of that name in another directory) changes nothing. A key
/// whose text in `header` is not the text the object read, one set on it
/// since, is the text the object gives. An object that carries no header
/// text gives every key as text, the same on every call, and the caller
/// is told so once a call, in a warning on the caller's line that names
/// the file.
fn object_keys(x: &Bound<'_, PyAny>, header: &Bound<'_, PyDict>) -> PyResult<Vec<Kv>> {
    let text = x
        .getattr("_text")
        .ok()
        .and_then(|t| t.extract::<String>().ok());
    let read = text.and_then(|t| free_keys(t.as_bytes()).ok());
    let mut keys = Vec::new();
    for (k, v) in header.iter() {
        let k: String = k.extract()?;
        if !is_reserved(&k) {
            let text = v.str()?.to_string();
            let own = read
                .iter()
                .flatten()
                .find(|kv| kv.key == k && kv.val.to_string() == text);
            let val = own.map_or(Value::Str(text), |kv| kv.val.clone());
            keys.push(Kv { key: k, val });
        }
    }
    if read.is_none() && !keys.is_empty() {
        let name = match x.getattr("path") {
            Ok(p) => p.str()?.to_string(),
            Err(_) => format!("a {} object", x.get_type().name()?),
        };
        let said = format!(
            "{name}: this file object carries no header text (its _text), so nothing says which of its keys were \
             bare and which were in quotes; each is taken as text and is written in quotes. Pass the file's path \
             instead to keep every key as its header spells it."
        );
        let said =
            std::ffi::CString::new(said).map_err(|e| PyValueError::new_err(e.to_string()))?;
        // the python frame that called in is the caller's own line
        // (gabbro_rs.chain) or the package's wrapper of a tool
        // (gabbro_rs.fft1 and the rest), one frame below the caller's: the
        // warning is put on the caller's line either way
        let py = x.py();
        let wrapped = py
            .import("sys")
            .and_then(|sys| sys.call_method1("_getframe", (0,)))
            .and_then(|frame| frame.getattr("f_globals"))
            .and_then(|globals| globals.get_item("__name__"))
            .and_then(|name| name.extract::<String>())
            .is_ok_and(|name| name == "gabbro_rs");
        PyErr::warn(
            py,
            &py.get_type::<PyUserWarning>(),
            &said,
            if wrapped { 2 } else { 1 },
        )?;
    }
    Ok(keys)
}

/// `x` as a cube's data and header when it carries axes (a Cube, an RSF
/// file object, a path), else None for a plain array.
pub(crate) fn to_cube<'py>(
    py: Python<'py>,
    x: &Bound<'py, PyAny>,
) -> PyResult<Option<(Bound<'py, PyAny>, Meta)>> {
    if let Ok(c) = x.cast::<Cube>() {
        let c = c.borrow();
        return Ok(Some((c.data.bind(py).clone(), c.meta.clone())));
    }
    if x.is_instance_of::<PyString>() || x.hasattr("__fspath__")? {
        let c = open(py, x.extract()?, false)?;
        return Ok(Some((c.data.bind(py).clone(), c.meta)));
    }
    if x.hasattr("axes")? && x.hasattr("__array__")? && x.cast::<PyUntypedArray>().is_err() {
        // gabbro.io.rsf.RsfFile: its axes, header and history
        let axes = x
            .getattr("axes")?
            .try_iter()?
            .map(|a| axis_from(&a?))
            .collect::<PyResult<_>>()?;
        let keys = match x.getattr("header") {
            Ok(h) => match h.cast::<PyDict>() {
                Ok(d) => object_keys(x, d)?,
                Err(_) => Vec::new(),
            },
            Err(_) => Vec::new(),
        };
        let mut history = x.getattr("history").ok();
        if let Some(h) = &history
            && h.is_callable()
        {
            history = Some(h.call0()?);
        }
        let history = history
            .map(|h| h.extract::<Vec<String>>())
            .transpose()?
            .unwrap_or_default();
        let data = py.import("numpy")?.call_method1("asarray", (x,))?;
        return Ok(Some((
            data,
            Meta {
                axes,
                keys,
                history,
            },
        )));
    }
    Ok(None)
}

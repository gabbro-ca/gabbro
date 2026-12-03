// the Cube and Axis classes: the core's Meta and Axis with a numpy array,
// and turning a call's input into a cube (a Cube, an RSF file object, a
// path) and its result back into one with a history line.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use std::path::PathBuf;

use gabbro_core::fmt::{fmt_double, parse_double};
use gabbro_core::io::grammar::value_ok;
use gabbro_core::io::is_reserved;
use gabbro_core::{Axis, Kv, Meta, VERSION};
use numpy::{PyArray1, PyUntypedArray, PyUntypedArrayMethods};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyString, PyTuple, PyType};

use crate::io::{open, write_rsf};
use crate::{err, rsf_shape};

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
        // as many samples as a header's count holds, none negative
        let n = usize::try_from(n)
            .ok()
            .filter(|&n| n <= i32::MAX as usize)
            .ok_or_else(|| PyValueError::new_err(format!("an axis holds 0 to {} samples, not {n}", i32::MAX)))?;
        Ok(PyAxis(Axis { n, d, o, label, unit }))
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
pub(crate) fn axis_from(ob: &Bound<'_, PyAny>) -> PyResult<Axis> {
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
pub(crate) fn keys_from(ob: Option<&Bound<'_, PyAny>>) -> PyResult<Vec<Kv>> {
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
pub(crate) fn counts_of(data: &Bound<'_, PyAny>) -> PyResult<Vec<usize>> {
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
pub(crate) struct Cube {
    data: Py<PyAny>,
    meta: Meta,
}

impl Cube {
    pub(crate) fn make(data: &Bound<'_, PyAny>, meta: Meta) -> PyResult<Cube> {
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
            None => Meta::of_shape(&counts_of(&arr)?).map_err(err)?.axes,
        };
        let history = history.unwrap_or_default();
        if let Some(h) = history.iter().find(|h| !value_ok(h)) {
            return Err(PyValueError::new_err(format!("a history line is one line: {h:?}")));
        }
        Cube::make(&arr, Meta { axes, keys: keys_from(keys)?, history, beyond: Vec::new() })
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
            beyond: self.meta.beyond.clone(),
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
        write_rsf(py, self.data.bind(py), &self.meta, &path, pack, beside)
    }

    fn __reduce__<'py>(slf: &Bound<'py, Self>) -> PyResult<(Bound<'py, PyType>, Bound<'py, PyTuple>)> {
        let py = slf.py();
        let c = slf.borrow();
        let args = (c.data.clone_ref(py), c.axes(py)?, c.keys(py)?, c.history()).into_pyobject(py)?;
        Ok((slf.get_type(), args))
    }
}

/// `x` as a cube's data and header when it carries axes (a Cube, an RSF
/// file object, a path), else None for a plain array.
pub(crate) fn to_cube<'py>(py: Python<'py>, x: &Bound<'py, PyAny>) -> PyResult<Option<(Bound<'py, PyAny>, Meta)>> {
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
        return Ok(Some((data, Meta { axes, keys, history, beyond: Vec::new() })));
    }
    Ok(None)
}

/// A parameter as the `gb` history line writes it.
pub(crate) fn param(v: &Bound<'_, PyAny>) -> PyResult<String> {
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
pub(crate) fn finish<'py>(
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
    // a tool's output never carries the stray axis keys its input had
    meta.beyond.clear();
    Ok(Bound::new(py, Cube::make(&data, meta)?)?.into_any())
}

/// The given keyword arguments as history parameters, in call order.
pub(crate) fn kw_params(kwargs: Option<&Bound<'_, PyDict>>) -> PyResult<Vec<(String, Option<String>)>> {
    let Some(k) = kwargs else { return Ok(Vec::new()) };
    k.iter().filter(|(_, v)| !v.is_none()).map(|(k, v)| Ok((k.extract()?, Some(param(&v)?)))).collect()
}

pub(crate) fn as_refs(p: &[(String, Option<String>)]) -> Vec<(&str, Option<String>)> {
    p.iter().map(|(k, v)| (k.as_str(), v.clone())).collect()
}


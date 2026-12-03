// one python function per tool, each taking a plain array or a cube and
// calling the same core functions the gb tool does.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.


use gabbro_core::fmt::fmt_double;
use gabbro_core::kernels::bandpass::Bandpass;
use gabbro_core::kernels::fft1::{forward_meta, good_size, half_len, inverse_meta, Complex, Norm};
use gabbro_core::kernels::transp::{parse_plane, transp_meta};
use gabbro_core::kernels::window::{window_bytes, window_meta, AxisSel};
use gabbro_core::kernels::{bandpass as bp, fft1 as ft, smooth as sm, transp as tr};
use gabbro_core::{Meta, Real, MAX_DIM};
use numpy::{Element, PyArrayDescrMethods, PyReadonlyArrayDyn, PyUntypedArrayMethods};
use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyDict;

use crate::arrays::{c_array, from_bytes, in_place, new_array, raw_bytes, real_array, wide, Arr};
use crate::cube::{as_refs, finish, to_cube};
use crate::{err, rsf_shape};

/// A per-axis argument: a mapping `{axis: value}` with axes counted from
/// 1 in the gb tools' order (axis 1 is numpy's last), as the CLI's `--n
/// 1=256`, or a sequence in that order with None leaving an axis alone.
/// One entry per axis.
fn per_axis<'py, T>(name: &str, v: Option<&Bound<'py, PyAny>>) -> PyResult<Vec<Option<T>>>
where
    T: for<'a> FromPyObject<'a, 'py>,
{
    let mut out: Vec<Option<T>> = (0..MAX_DIM).map(|_| None).collect();
    let Some(v) = v.filter(|v| !v.is_none()) else { return Ok(out) };
    let mut set = |ax: usize, x: Bound<'py, PyAny>| -> PyResult<()> {
        if !(1..=MAX_DIM).contains(&ax) {
            return Err(PyValueError::new_err(format!("{name}: axis {ax} is not one of 1 to {MAX_DIM}")));
        }
        if !x.is_none() {
            out[ax - 1] = Some(x.extract().map_err(Into::into)?);
        }
        Ok(())
    };
    if let Ok(d) = v.cast::<PyDict>() {
        for (k, x) in d.iter() {
            let ax = k.extract::<usize>().map_err(|_| PyTypeError::new_err(format!("{name} takes axis numbers as keys")))?;
            set(ax, x)?;
        }
    } else {
        let items = v.try_iter().map_err(|_| PyTypeError::new_err(format!("{name} takes {{axis: value}} or a sequence by axis")))?;
        for (i, x) in items.enumerate() {
            set(i + 1, x?)?;
        }
    }
    Ok(out)
}

/// A per-axis argument as its history parameter, `axis:value,...` as the
/// CLI stamps `--n 1=256`, or None when no axis is set.
fn axis_param<T>(name: &str, v: &[Option<T>], show: impl Fn(&T) -> String) -> Option<(String, Option<String>)> {
    let set: Vec<String> = v.iter().enumerate().filter_map(|(i, x)| x.as_ref().map(|x| format!("{}:{}", i + 1, show(x)))).collect();
    (!set.is_empty()).then(|| (name.to_string(), Some(set.join(","))))
}

/// window(a, *, n=None, f=None, j=None, min=None, max=None, d=None, o=None, squeeze=True)
///
/// Keep a regular subset of every axis, as `gb window` does: f, j and n
/// pick samples (first, stride, count), min/max pick by coordinate. Each
/// takes `{axis: value}` (axes from 1, axis 1 numpy's last) or a sequence
/// by axis. On a cube the coordinates are its axes', and the result's axes
/// start and step where the window does; a plain array takes d and o the
/// same way (defaults 1 and 0). With squeeze, length-1 axes move behind
/// the others, as the tool moves them. Any dtype.
#[pyfunction]
#[pyo3(signature = (a, *, n=None, f=None, j=None, min=None, max=None, d=None, o=None, squeeze=true))]
#[allow(clippy::too_many_arguments, reason = "the tool's options, each keyword-only")]
pub(crate) fn window<'py>(
    py: Python<'py>,
    a: &Bound<'py, PyAny>,
    n: Option<&Bound<'py, PyAny>>,
    f: Option<&Bound<'py, PyAny>>,
    j: Option<&Bound<'py, PyAny>>,
    min: Option<&Bound<'py, PyAny>>,
    max: Option<&Bound<'py, PyAny>>,
    d: Option<&Bound<'py, PyAny>>,
    o: Option<&Bound<'py, PyAny>>,
    squeeze: bool,
) -> PyResult<Bound<'py, PyAny>> {
    let (n, f, j) = (per_axis::<i64>("n", n)?, per_axis::<i64>("f", f)?, per_axis::<i64>("j", j)?);
    let (min, max) = (per_axis::<f64>("min", min)?, per_axis::<f64>("max", max)?);
    let (d, o) = (per_axis::<f64>("d", d)?, per_axis::<f64>("o", o)?);
    let cube = to_cube(py, a)?;
    let src = cube.as_ref().map(|(c, _)| c.clone()).unwrap_or_else(|| a.clone());
    let (bytes, dtype, shape) = raw_bytes(py, &src)?;
    let rshape = rsf_shape(&shape);
    let meta = match &cube {
        Some((_, m)) => {
            if d.iter().chain(&o).any(Option::is_some) {
                return Err(PyValueError::new_err("d and o come from the cube's axes"));
            }
            m.clone()
        }
        None => {
            let mut m = Meta::of_shape(&rshape).map_err(err)?;
            for (k, ax) in m.axes.iter_mut().enumerate() {
                ax.d = d[k].unwrap_or(1.0);
                ax.o = o[k].unwrap_or(0.0);
            }
            m
        }
    };
    let sels: Vec<AxisSel> = (0..MAX_DIM).map(|k| AxisSel { f: f[k], j: j[k], n: n[k], min: min[k], max: max[k] }).collect();
    let (wins, ometa) = window_meta(&meta, &sels, None, squeeze).map_err(err)?;
    let esize = dtype.itemsize();
    let src = bytes.as_slice()?;
    let out = py.detach(|| window_bytes(src, esize, &rshape, &wins, None));
    let data = from_bytes(py, out, &dtype, ometa.counts().into_iter().rev().collect())?;
    match cube {
        None => Ok(data),
        Some(_) => {
            let int = |v: &i64| v.to_string();
            let mut p: Vec<_> = [axis_param("n", &n, int), axis_param("f", &f, int), axis_param("j", &j, int)]
                .into_iter()
                .chain([axis_param("min", &min, |v| fmt_double(*v)), axis_param("max", &max, |v| fmt_double(*v))])
                .flatten()
                .collect();
            if !squeeze {
                p.push(("no-squeeze".into(), Some("y".into())));
            }
            finish(py, data, ometa, "window", &as_refs(&p))
        }
    }
}

/// smooth(a, *, rect=None, repeat=1, out=None)
///
/// Triangle smoothing along each axis, `repeat` times, as `gb smooth`
/// does: `rect` is the half-width plus one per axis, as `{axis: r}` (axes
/// from 1, axis 1 numpy's last) or a sequence by axis, 1 leaving an axis
/// alone. float32 or float64; the result keeps the dtype.
#[pyfunction]
#[pyo3(signature = (a, *, rect=None, repeat=1, out=None))]
pub(crate) fn smooth<'py>(
    py: Python<'py>,
    a: &Bound<'py, PyAny>,
    rect: Option<&Bound<'py, PyAny>>,
    repeat: usize,
    out: Option<&Bound<'py, PyAny>>,
) -> PyResult<Bound<'py, PyAny>> {
    let given = per_axis::<usize>("rect", rect)?;
    let cube = to_cube(py, a)?;
    let src = cube.as_ref().map(|(d, _)| d.clone()).unwrap_or_else(|| a.clone());
    let arr = real_array(py, &src)?;
    let ndim = match &arr {
        Arr::F32(x) => x.ndim(),
        Arr::F64(x) => x.ndim(),
    };
    if let Some(ax) = (ndim + 1..=MAX_DIM).find(|&ax| given[ax - 1].is_some_and(|r| r > 1)) {
        return Err(PyValueError::new_err(format!("axis {ax} outside the input's {ndim}")));
    }
    let rect: Vec<usize> = given[..ndim].iter().map(|r| r.unwrap_or(1)).collect();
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
            let mut p: Vec<_> = axis_param("rect", &given, usize::to_string).into_iter().collect();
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
pub(crate) fn bandpass<'py>(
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

pub(crate) fn forward<'py, T: Real + Element>(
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
pub(crate) fn fft1<'py>(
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

pub(crate) fn inverse<'py, T: Real + Element>(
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
pub(crate) fn ifft1<'py>(py: Python<'py>, spec: &Bound<'py, PyAny>, n1: Option<usize>, norm: &str) -> PyResult<Bound<'py, PyAny>> {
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
pub(crate) fn transp<'py>(py: Python<'py>, a: &Bound<'py, PyAny>, plane: usize) -> PyResult<Bound<'py, PyAny>> {
    let (pa, pb) = parse_plane(plane as i64).map_err(err)?;
    let cube = to_cube(py, a)?;
    let src = cube.as_ref().map(|(d, _)| d.clone()).unwrap_or_else(|| a.clone());
    let (bytes, dtype, shape) = raw_bytes(py, &src)?;
    let mut rshape = rsf_shape(&shape);
    rshape.resize(rshape.len().max(pb), 1);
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


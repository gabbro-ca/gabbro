// files: open an RSF file into a Cube, and the numpy dtype of each RSF
// format (and back).
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use std::path::{Path, PathBuf};

use gabbro_core::io::{Reader, Sink, Source, Writer};
use gabbro_core::{Format, Layout, Meta};
use numpy::{PyArrayDescr, PyArrayDescrMethods, PyUntypedArray};
use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyDict;

use crate::arrays::{mapped_files, raw_bytes};
use crate::cube::Cube;
use crate::slabs::{source_of, stream};
use crate::err;

/// The numpy dtype an RSF format maps as.
pub(crate) fn dtype_of(f: Format) -> PyResult<&'static str> {
    Ok(match f {
        Format::NativeFloat => "=f4",
        Format::XdrFloat => ">f4",
        Format::NativeDouble => "=f8",
        Format::NativeComplex => "=c8",
        Format::NativeDoubleComplex => "=c16",
        Format::NativeInt => "=i4",
        Format::NativeShort => "=i2",
        Format::NativeUchar => "u1",
        Format::AsciiFloat => return Err(PyValueError::new_err("ascii_float has no fixed width to map")),
    })
}

/// The RSF format numpy's `dtype` is written as.
pub(crate) fn format_of(dt: &Bound<'_, PyArrayDescr>) -> PyResult<Format> {
    let native = dt.is_native_byteorder() != Some(false);
    Ok(match (dt.kind(), dt.itemsize(), native) {
        (b'f', 4, true) => Format::NativeFloat,
        (b'f', 4, false) if dt.byteorder() == b'>' => Format::XdrFloat,
        (b'f', 8, true) => Format::NativeDouble,
        (b'c', 8, true) => Format::NativeComplex,
        (b'c', 16, true) => Format::NativeDoubleComplex,
        (b'i', 4, true) => Format::NativeInt,
        (b'i', 2, true) => Format::NativeShort,
        (b'u', 1, _) => Format::NativeUchar,
        _ => return Err(PyTypeError::new_err(format!("no gabbro sample type for dtype {dt}: float32 or 64, complex64 or 128, int32, int16 or uint8"))),
    })
}

/// open(path) -> Cube
///
/// An RSF file, a zarr store or an arrow stream (`.arrows`) read by the
/// core, as `gb` reads it: an RSF file's samples memory-mapped (read-only)
/// where they lie, the others' read into memory.
#[pyfunction]
#[pyo3(signature = (path, *, writable=false))]
pub(crate) fn open(py: Python<'_>, path: PathBuf, writable: bool) -> PyResult<Cube> {
    // a store is zarr-python's, read lazily (or read whole, without it)
    if path.join("zarr.json").is_file() {
        match crate::cube::zarr(py) {
            Ok(z) => {
                let kw = PyDict::new(py);
                kw.set_item("mode", if writable { "r+" } else { "r" })?;
                let arr = z.call_method("open_array", (path.to_string_lossy(),), Some(&kw))?;
                let meta = crate::cube::header_of(py, &arr, &path)?;
                let meta = match meta {
                    Some(m) => m,
                    None => Meta::of_shape(&crate::cube::counts_of(&arr)?).map_err(err)?,
                };
                return Cube::make(&arr, meta);
            }
            Err(e) if writable => return Err(e),
            Err(_) => {}
        }
    }
    let mut opened = Reader::open(Some(&path)).map_err(err)?;
    if writable {
        return Err(PyValueError::new_err(format!("{}: only a zarr store opens writable", path.display())));
    }
    let meta = opened.meta();
    let shape: Vec<usize> = meta.counts().into_iter().rev().collect();
    let np = py.import("numpy")?;
    let dt = dtype_of(opened.format())?;
    let fmt = opened.format();
    let inp = match &mut opened {
        Reader::Rsf(i) => i,
        other => {
            let n: usize = shape.iter().product::<usize>() * fmt.esize();
            let mut buf = vec![0u8; n];
            match other {
                Reader::Zarr(z) => py.detach(|| z.read(&mut buf)),
                Reader::Arrow(a) => py.detach(|| a.read(&mut buf).and_then(|()| a.end())),
                Reader::Rsf(_) => unreachable!("matched above"),
            }
            .map_err(err)?;
            let flat = np.call_method1("frombuffer", (pyo3::types::PyBytes::new(py, &buf), dt))?;
            return Cube::make(&flat.call_method1("reshape", (shape,))?, meta);
        }
    };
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

/// Write `data` with the header `meta` through the `gb` tools' writer
/// (`Cube.write`): a zarr store, an arrow stream for a `.arrows` name, or
/// RSF for a `.rsf` name. The writer says which format it takes: RSF has
/// no double complex, so complex128 is narrowed to native_complex there
/// (each value rounded once, as `gb fft1` writes it), and a store or a
/// stream takes big-endian floats native.
pub(crate) fn write_rsf(
    py: Python<'_>,
    data: &Bound<'_, PyAny>,
    meta: &Meta,
    path: &Path,
    pack: bool,
    beside: bool,
) -> PyResult<()> {
    let layout = match (pack, beside) {
        (true, true) => return Err(PyValueError::new_err("pack and beside are two different layouts; pick one")),
        (true, false) => Layout::Packed,
        (false, true) => Layout::Beside,
        (false, false) => Layout::Auto,
    };
    if data.cast::<PyUntypedArray>().is_err() {
        // not numpy: streamed a slab at a time, never over the store it is read from
        let mut s = source_of(py, data, &meta.counts())?;
        let inputs: Vec<PathBuf> = s.store.iter().cloned().collect();
        return py
            .detach(|| -> gabbro_core::Result<()> {
                let mut out = Writer::create(Some(path), layout, &inputs)?;
                stream(&mut s, meta, &mut out)?;
                out.finish()
            })
            .map_err(err);
    }
    let mapped = mapped_files(data)?;
    let mut data = data.clone();
    // never over the file the data is mapped from (a cube from open(), written back)
    let mut out = Writer::create(Some(path), layout, &mapped).map_err(err)?;
    let fmt = format_of(data.getattr("dtype")?.cast::<PyArrayDescr>()?)?;
    let want = out.start(meta, fmt).map_err(err)?;
    if want != fmt {
        data = data.call_method1("astype", (dtype_of(want)?,))?;
    }
    let (bytes, _, _) = raw_bytes(py, &data)?;
    out.write(bytes.as_slice()?).map_err(err)?;
    out.finish().map_err(err)
}

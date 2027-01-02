// samples of a cube that isn't numpy, for the pipeline: a zarr store in a
// directory is read by the core itself, and any other array-like a slab of
// whole rows of its slowest axis at a time, through its own indexing.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use std::path::PathBuf;

use gabbro_core::io::zarr::ZarrIn;
use gabbro_core::io::{Block, Sink, Source};
use gabbro_core::{Dtype, Error, Meta, Result};
use numpy::PyArrayDescr;
use pyo3::prelude::*;
use pyo3::types::PySlice;

use crate::arrays::{raw_bytes, require};
use crate::io::dtype_from;

/// Bytes a slab aims for: whole rows of the slowest axis, as a store's
/// chunks are cut.
const SLAB_BYTES: usize = 8 << 20;

/// The directory of a `zarr.Array` whose store is a local one (zarr-python's
/// `LocalStore`), which the core can read itself. None for anything else,
/// or when finding it fails. zarr is never imported here: an array of it
/// exists only once it is.
pub(crate) fn local_store(storage: &Bound<'_, PyAny>) -> Option<PathBuf> {
    let find = || -> PyResult<Option<PathBuf>> {
        let py = storage.py();
        let zarr = py
            .import("sys")?
            .getattr("modules")?
            .call_method1("get", ("zarr",))?;
        if zarr.is_none() || !storage.is_instance(&zarr.getattr("Array")?)? {
            return Ok(None);
        }
        let store = storage.getattr("store")?;
        if !store.is_instance(&zarr.getattr("storage")?.getattr("LocalStore")?)? {
            return Ok(None);
        }
        let root = py
            .import("pathlib")?
            .getattr("Path")?
            .call1((store.getattr("root")?,))?
            .call_method0("resolve")?;
        let dir: PathBuf = root
            .call_method1("__truediv__", (storage.getattr("path")?,))?
            .extract()?;
        Ok(dir.join("zarr.json").is_file().then_some(dir))
    };
    find().ok().flatten()
}

/// An array-like read in slabs of whole rows of its slowest axis
/// (`obj[i:i + k]`), each converted to native C order.
pub(crate) struct Slabs {
    obj: Py<PyAny>,
    /// The native dtype the samples are read as.
    dtype: Py<PyAny>,
    /// Rows of the slowest axis, read so far, and per slab.
    rows: usize,
    next: usize,
    per: usize,
    row_bytes: usize,
    buf: Vec<u8>,
    at: usize,
}

impl Slabs {
    fn new(storage: &Bound<'_, PyAny>, dtype: &Bound<'_, PyAny>, esize: usize) -> PyResult<Slabs> {
        let shape: Vec<usize> = storage.getattr("shape")?.extract()?;
        let row_bytes = shape.iter().skip(1).product::<usize>() * esize;
        Ok(Slabs {
            obj: storage.clone().unbind(),
            dtype: dtype.clone().unbind(),
            rows: shape.first().copied().unwrap_or(1),
            next: 0,
            per: (SLAB_BYTES / row_bytes.max(1)).max(1),
            row_bytes,
            buf: Vec::new(),
            at: 0,
        })
    }

    fn fill(&mut self) -> Result<()> {
        if self.next >= self.rows {
            return Err(Error::new("the array ended early"));
        }
        let k = self.per.min(self.rows - self.next);
        let (from, to) = (self.next, self.next + k);
        self.buf = Python::attach(|py| -> PyResult<Vec<u8>> {
            let slab =
                self.obj
                    .bind(py)
                    .get_item(PySlice::new(py, from as isize, to as isize, 1))?;
            let slab = py.import("numpy")?.call_method1("asarray", (slab,))?;
            let slab = require(py, &slab, Some(self.dtype.bind(py).clone()))?;
            let (bytes, _, _) = raw_bytes(py, &slab)?;
            Ok(bytes.as_slice()?.to_vec())
        })
        .map_err(|e| Error::io(format!("reading rows {from} to {to} of the array: {e}")))?;
        if self.buf.len() != k * self.row_bytes {
            return Err(Error::new(format!(
                "rows {from} to {to} of the array are not the shape it says"
            )));
        }
        (self.next, self.at) = (to, 0);
        Ok(())
    }
}

impl Source for Slabs {
    fn read(&mut self, mut out: &mut [u8]) -> Result<()> {
        while !out.is_empty() {
            if self.at == self.buf.len() {
                self.fill()?;
            }
            let k = out.len().min(self.buf.len() - self.at);
            out[..k].copy_from_slice(&self.buf[self.at..self.at + k]);
            self.at += k;
            out = &mut out[k..];
        }
        Ok(())
    }
}

/// Samples of storage that isn't numpy, a source for the pipeline: the
/// core's own reader for a local zarr store (whose directory is then the
/// one input an output must not overwrite), else slabs through python.
pub(crate) struct Samples {
    pub source: Box<dyn Source + Send>,
    pub dtype: Dtype,
    pub store: Option<PathBuf>,
}

pub(crate) fn source_of(
    py: Python<'_>,
    storage: &Bound<'_, PyAny>,
    counts: &[usize],
) -> PyResult<Samples> {
    source_as(py, storage, counts, None)
}

/// [`source_of`], the samples converted to the numpy dtype `convert` a
/// slab at a time when it is given (an int array a cube's operator reads
/// as float), in which case a store is read through python too.
pub(crate) fn source_as(
    py: Python<'_>,
    storage: &Bound<'_, PyAny>,
    counts: &[usize],
    convert: Option<&Bound<'_, PyAny>>,
) -> PyResult<Samples> {
    let store = local_store(storage);
    if let Some(dir) = store.as_ref().filter(|_| convert.is_none()) {
        match py.detach(|| ZarrIn::open(dir)) {
            // the cube's counts are the store's (the cube's own axes may
            // differ in anything else)
            Ok(z) if z.meta.counts() == counts => {
                let dtype = z.dtype;
                return Ok(Samples {
                    source: Box::new(z),
                    dtype,
                    store,
                });
            }
            Ok(_) => {}
            // a compressed store no read of fits in memory is refused as
            // gb refuses it, a MemoryError that says to rewrite the store:
            // zarr-python would read it, but would decode each row of
            // chunks again for every slab
            Err(e) if e.kind() == gabbro_core::ErrorKind::OutOfMemory => return Err(crate::err(e)),
            // a codec the core wasn't built with is read through zarr-python
            // instead, but a gb run that died is still refused
            Err(_) => {
                crate::cube::header_of(py, storage, dir)?;
            }
        }
    }
    // read in slabs, the store (if any) still guarded from being written over
    let np = py.import("numpy")?;
    let dt = match convert {
        Some(c) => np.call_method1("dtype", (c,))?,
        None => np.call_method1("dtype", (storage.getattr("dtype")?,))?,
    }
    .call_method1("newbyteorder", ("=",))?;
    let dtype = dtype_from(dt.cast::<PyArrayDescr>()?)?;
    Ok(Samples {
        source: Box::new(Slabs::new(storage, &dt, dtype.size())?),
        dtype,
        store,
    })
}

/// Write every sample of `s` into `sink` with the header `meta`, a slab at
/// a time.
pub(crate) fn stream(s: &mut Samples, meta: &Meta, sink: &mut dyn Sink) -> Result<()> {
    sink.start(meta, s.dtype)?;
    let counts = meta.counts();
    let row: usize = counts.iter().rev().skip(1).product::<usize>() * s.dtype.size();
    let rows = counts.last().copied().unwrap_or(0);
    let per = (SLAB_BYTES / row.max(1)).max(1);
    let mut done = 0;
    while done < rows {
        let k = per.min(rows - done);
        let mut buf = vec![0u8; k * row];
        s.source.read(&mut buf)?;
        sink.write_block(Block::decode(s.dtype, &buf))?;
        done += k;
    }
    s.source.end()
}

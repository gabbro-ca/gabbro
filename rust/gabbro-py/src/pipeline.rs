// chain(): several tools as one pipeline, in process, over a cube, an
// array or a file, with the gb tools' own option parsers.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use std::path::PathBuf;

use gabbro_core::pipeline::{run_files, Bytes, Collect, Pipeline};
use gabbro_core::{Input, Layout, Meta, Output, Result};
use numpy::{PyArrayDescr, PyUntypedArray, PyUntypedArrayMethods};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyString;

use crate::arrays::{from_bytes, mapped_files, raw_bytes};
use gabbro_cli::cli::input_files;
use crate::cube::{to_cube, Cube};
use crate::io::{dtype_of, format_of};
use crate::{err, rsf_shape};

/// The words of `gb chain`: each step a string in the tool's own options
/// ("bandpass --flo 5 --fhi 60", split as a shell would) or a list of
/// words, with ':' between steps.
fn words(py: Python<'_>, steps: &[Bound<'_, PyAny>]) -> PyResult<Vec<String>> {
    if steps.is_empty() {
        return Err(PyValueError::new_err("chain() needs at least one step"));
    }
    let shlex = py.import("shlex")?;
    let mut out = Vec::new();
    for (i, s) in steps.iter().enumerate() {
        if i > 0 {
            out.push(":".to_string());
        }
        let w: Vec<String> = if s.is_instance_of::<PyString>() { shlex.call_method1("split", (s,))?.extract()? } else { s.extract()? };
        out.extend(w);
    }
    Ok(out)
}

fn layout(pack: bool, beside: bool) -> PyResult<Layout> {
    Ok(match (pack, beside) {
        (true, true) => return Err(PyValueError::new_err("pack and beside are two different layouts; pick one")),
        (true, false) => Layout::Packed,
        (false, true) => Layout::Beside,
        (false, false) => Layout::Auto,
    })
}

/// chain(src, *steps, out=None, pack=False, beside=False)
///
/// Run several tools as one pipeline, as `gb chain` does: each step is a
/// tool and its options in the tool's own command-line form, e.g.
/// `chain("shots.rsf", "bandpass --flo 5 --fhi 60", "window --n1 256",
/// "fft1")`. Steps that work on whole traces are fused, a block of
/// traces at a time, so no intermediate exists whole. `src` is a path (read
/// by the core, never through numpy), a cube or a plain array. With `out`
/// the result is written there (as `gb` would place it) and None returned;
/// otherwise it comes back as a cube (or a plain array, for one), in the
/// formats the tools would have written. The GIL is released throughout.
#[pyfunction]
#[pyo3(signature = (src, *steps, out=None, pack=false, beside=false))]
pub(crate) fn chain<'py>(
    py: Python<'py>,
    src: &Bound<'py, PyAny>,
    steps: Vec<Bound<'py, PyAny>>,
    out: Option<PathBuf>,
    pack: bool,
    beside: bool,
) -> PyResult<Bound<'py, PyAny>> {
    // the history names the input file the chain reads, or a pipe ("-")
    // for samples handed over from python
    let path: Option<PathBuf> =
        if src.is_instance_of::<PyString>() || src.hasattr("__fspath__")? { Some(src.extract()?) } else { None };
    let p: Pipeline = gabbro_cli::tools::chain::parse(&words(py, &steps)?, &[path]).map_err(err)?;
    let layout = layout(pack, beside)?;

    // a path: the core reads it, mapped or streamed, as gb would
    if src.is_instance_of::<PyString>() || src.hasattr("__fspath__")? {
        let path: PathBuf = src.extract()?;
        let result = py.detach(|| -> Result<Collect> {
            let mut inp = Input::open(Some(&path))?;
            match &out {
                Some(o) => {
                    // every refusal before the output exists, and never the input itself
                    p.header(&inp.header.meta(), inp.header.format)?;
                    let mut sink = Output::create_guarded(Some(o), layout, &input_files(&inp))?;
                    run_files(&p, &mut inp, &mut sink)?;
                    sink.finish()?;
                    Ok(Collect::default())
                }
                None => {
                    let mut sink = Collect::default();
                    run_files(&p, &mut inp, &mut sink)?;
                    Ok(sink)
                }
            }
        });
        let collected = result.map_err(err)?;
        return if out.is_some() { Ok(py.None().into_bound(py)) } else { finish(py, collected, true) };
    }

    // a cube or a plain array: its samples as bytes in its format
    let cube = to_cube(py, src)?;
    let is_cube = cube.is_some();
    let (data, meta) = match cube {
        Some((d, m)) => (d, m),
        None => {
            let d = py.import("numpy")?.call_method1("asarray", (src,))?;
            let counts = rsf_shape(d.cast::<PyUntypedArray>()?.shape());
            (d, Meta::of_shape(&counts).map_err(err)?)
        }
    };
    let mapped = mapped_files(&data)?;
    let (bytes, dt, _) = raw_bytes(py, &data)?;
    let fmt = format_of(&dt)?;
    let src_bytes = bytes.as_slice()?;
    let result = py.detach(|| -> Result<Collect> {
        let mut source = Bytes::new(src_bytes);
        match &out {
            Some(o) => {
                // every refusal before the output exists, and never a file the data is mapped from
                p.header(&meta, fmt)?;
                let mut sink = Output::create_guarded(Some(o), layout, &mapped)?;
                p.run(&meta, fmt, &mut source, &mut sink)?;
                sink.finish()?;
                Ok(Collect::default())
            }
            None => {
                let mut sink = Collect::default();
                p.run(&meta, fmt, &mut source, &mut sink)?;
                Ok(sink)
            }
        }
    });
    let collected = result.map_err(err)?;
    if out.is_some() { Ok(py.None().into_bound(py)) } else { finish(py, collected, is_cube) }
}

/// What a pipeline collected, as a numpy array in the output's format, in
/// a cube with its header (or bare, for a plain array's chain).
fn finish(py: Python<'_>, c: Collect, as_cube: bool) -> PyResult<Bound<'_, PyAny>> {
    let fmt = c.format.ok_or_else(|| PyValueError::new_err("the chain made no output"))?;
    let dt = PyArrayDescr::new(py, dtype_of(fmt)?)?;
    let shape: Vec<usize> = c.meta.counts().into_iter().rev().collect();
    let data = from_bytes(py, c.bytes, &dt, shape)?;
    if !as_cube {
        return Ok(data);
    }
    Ok(Bound::new(py, Cube::make(&data, c.meta)?)?.into_any())
}

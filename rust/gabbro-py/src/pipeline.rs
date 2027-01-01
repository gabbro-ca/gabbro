// chain(): several tools as one pipeline, in process, over a cube, an
// array or a file, with the gb tools' own option parsers.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use std::path::PathBuf;

use clap::ArgAction;
use gabbro_cli::tools::{TOOLS, Tool, find};
use gabbro_core::io::{Reader, Writer};
use gabbro_core::pipeline::{Bytes, Collect, Pipeline, run_files};
use gabbro_core::{Layout, Meta, Result};
use numpy::{PyArrayDescr, PyArrayDescrMethods, PyUntypedArray};
use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyBytes, PyDict, PyString};

use crate::arrays::{from_bytes, mapped_files, raw_bytes};
use crate::cube::{Cube, counts_of, is_storage, to_cube};
use crate::err;
use crate::io::{dtype_from, numpy_dtype};
use crate::slabs::source_of;

/// The words of `gb chain`: each step a string in the tool's own options
/// ("bandpass --flo=5 --fhi=60", split as a shell would) or a list of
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
        let w: Vec<String> = if s.is_instance_of::<PyString>() {
            shlex.call_method1("split", (s,))?.extract()?
        } else {
            s.extract()?
        };
        out.extend(w);
    }
    Ok(out)
}

/// Where an RSF output's binary goes, from the python keywords, as the
/// tools' --rsf-reldatapath and --rsf-absdatapath say it: `reldatapath` is
/// a directory relative to the header (True for beside it), and
/// `absdatapath` a directory to mirror the header's under (True for
/// gabbro/rsf in the user's cache directory). Neither is packed.
pub(crate) fn layout(
    reldatapath: Option<&Bound<'_, PyAny>>,
    absdatapath: Option<&Bound<'_, PyAny>>,
) -> PyResult<Layout> {
    // None and False ask for nothing, True for the default directory
    let dir = |v: Option<&Bound<'_, PyAny>>, what: &str| -> PyResult<Option<Option<PathBuf>>> {
        let Some(v) = v.filter(|v| !v.is_none()) else {
            return Ok(None);
        };
        if let Ok(b) = v.cast::<PyBool>() {
            return Ok(b.is_true().then_some(None));
        }
        if v.is_instance_of::<PyString>() || v.hasattr("__fspath__")? {
            return Ok(Some(Some(v.extract()?)));
        }
        Err(PyTypeError::new_err(format!(
            "{what} is a directory (a str or os.PathLike) or True"
        )))
    };
    Ok(
        match (
            dir(reldatapath, "reldatapath")?,
            dir(absdatapath, "absdatapath")?,
        ) {
            (Some(_), Some(_)) => {
                return Err(PyValueError::new_err(
                    "reldatapath and absdatapath put the binary in two different places; give one",
                ));
            }
            (Some(d), None) => Layout::Relative(d.unwrap_or_else(|| PathBuf::from("."))),
            (None, Some(root)) => Layout::Absolute(root),
            (None, None) => Layout::Auto,
        },
    )
}

/// chain(src, *steps, out=None, reldatapath=None, absdatapath=None)
///
/// Run several tools as one pipeline, as `gb chain` does: each step is a
/// tool and its options in the tool's own command-line form, e.g.
/// `chain("shots.rsf", "bandpass --flo=5 --fhi=60", "window --n=1=256",
/// "fft1")`. Steps that work on whole traces are fused, a block of
/// traces at a time, so no intermediate exists whole. `src` is a path (read
/// by the core, never through numpy), a cube or a plain array. With `out`
/// the result is written there (as `gb` would place it) and None returned;
/// otherwise it comes back as a cube (or a plain array, for one), in the
/// formats the tools would have written. The GIL is released throughout.
#[pyfunction]
#[pyo3(signature = (src, *steps, out=None, reldatapath=None, absdatapath=None))]
pub(crate) fn chain<'py>(
    py: Python<'py>,
    src: &Bound<'py, PyAny>,
    steps: Vec<Bound<'py, PyAny>>,
    out: Option<&Bound<'py, PyAny>>,
    reldatapath: Option<&Bound<'py, PyAny>>,
    absdatapath: Option<&Bound<'py, PyAny>>,
) -> PyResult<Bound<'py, PyAny>> {
    let words = words(py, &steps)?;
    run(
        py,
        src,
        &|input| parse_words(&words, input),
        out_path(out)?,
        layout(reldatapath, absdatapath)?,
        None,
        None,
    )
}

/// run_tool(name, src, /, *, out=None, reldatapath=None, absdatapath=None, d=None, o=None, **options)
///
/// One tool, its options given as keywords and turned into the tool's own
/// command-line words, parsed by the tool's clap parser and run through
/// the same pipeline `gb` runs: `flo=5` is `--flo=5`, `pad=True` is
/// `--pad`, a per-axis `n={1: 256}` (or `n=(256,)`) is `--n=1=256`, and a
/// list is a comma list. `d` and `o` give a plain array's axes, the same
/// way per axis (defaults 1 and 0). gabbro_rs.window and the rest are this.
#[pyfunction]
#[pyo3(signature = (name, src, /, *, out=None, reldatapath=None, absdatapath=None, d=None, o=None, **options))]
#[allow(clippy::too_many_arguments, reason = "the python call's keywords")]
pub(crate) fn run_tool<'py>(
    py: Python<'py>,
    name: &str,
    src: &Bound<'py, PyAny>,
    out: Option<&Bound<'py, PyAny>>,
    reldatapath: Option<&Bound<'py, PyAny>>,
    absdatapath: Option<&Bound<'py, PyAny>>,
    d: Option<&Bound<'py, PyAny>>,
    o: Option<&Bound<'py, PyAny>>,
    options: Option<&Bound<'py, PyDict>>,
) -> PyResult<Bound<'py, PyAny>> {
    let words = tool_words(name, options)?;
    let axes = |what: &str, v: Option<&Bound<'py, PyAny>>| -> PyResult<Vec<(usize, f64)>> {
        v.map(|v| {
            axis_items(what, v)?
                .into_iter()
                .map(|(ax, x)| Ok((ax, x.extract::<f64>()?)))
                .collect()
        })
        .transpose()
        .map(Option::unwrap_or_default)
    };
    let (d, o) = (axes("d", d)?, axes("o", o)?);
    run(
        py,
        src,
        &|input| parse_words(&words, input),
        out_path(out)?,
        layout(reldatapath, absdatapath)?,
        Some(&d),
        Some(&o),
    )
}

/// `out` is where to write the result, so a path (a str or os.PathLike).
/// A cube or an array there is refused by name: the result comes back as
/// one when `out` is left out, and nothing is written into an existing one.
fn out_path(out: Option<&Bound<'_, PyAny>>) -> PyResult<Option<PathBuf>> {
    let Some(out) = out else { return Ok(None) };
    if out.is_none() {
        return Ok(None);
    }
    if out.is_instance_of::<PyString>() || out.hasattr("__fspath__")? {
        return Ok(Some(out.extract()?));
    }
    let kind = out.get_type().qualname()?.to_string();
    let a = if kind.starts_with(['a', 'e', 'i', 'o', 'u', 'A', 'E', 'I', 'O', 'U'])
        || kind == "ndarray"
    {
        "an"
    } else {
        "a"
    };
    Err(PyTypeError::new_err(format!(
        "out is the path to write to, not {a} {kind} (leave it unset and the result comes back as a cube, or as an array for an array)"
    )))
}

/// The tools `run_tool` takes: every tool that can be a pipeline step.
#[pyfunction]
pub(crate) fn tool_names() -> Vec<&'static str> {
    TOOLS
        .iter()
        .filter(|t| t.step.is_some())
        .map(|t| t.name)
        .collect()
}

/// A tool's help, as `gb <name> --help` prints it.
#[pyfunction]
pub(crate) fn tool_help(name: &str) -> PyResult<String> {
    let tool = step_tool(name)?;
    Ok(tool.cli().render_long_help().to_string())
}

fn step_tool(name: &str) -> PyResult<&'static Tool> {
    find(name)
        .filter(|t| t.step.is_some())
        .ok_or_else(|| PyValueError::new_err(format!("no tool named '{name}'")))
}

/// The options python handles itself (the files, and the output's place
/// and layout), which a tool's keywords may not name.
const ROUTING: &[&str] = &["files", "out", "pack", "binary", "verbose"];

/// A per-axis value's items: `{axis: value}`, or a sequence by axis from
/// 1 with None leaving an axis alone.
fn axis_items<'py>(key: &str, v: &Bound<'py, PyAny>) -> PyResult<Vec<(usize, Bound<'py, PyAny>)>> {
    if let Ok(dict) = v.cast::<PyDict>() {
        return dict
            .iter()
            .map(|(k, x)| {
                Ok((
                    k.extract::<usize>().map_err(|_| {
                        PyTypeError::new_err(format!("{key} takes axis numbers as keys"))
                    })?,
                    x,
                ))
            })
            .filter(|r| r.as_ref().map_or(true, |(_, x)| !x.is_none()))
            .collect();
    }
    if v.is_instance_of::<PyString>() || v.try_iter().is_err() {
        return Err(PyTypeError::new_err(format!(
            "{key} is per axis: {{axis: value}} or a sequence by axis"
        )));
    }
    let mut out = Vec::new();
    for (i, x) in v.try_iter()?.enumerate() {
        let x = x?;
        if !x.is_none() {
            out.push((i + 1, x));
        }
    }
    Ok(out)
}

/// One value as a command-line word: an int as written, a float as the
/// shortest token that reads back, a string or a path as is.
fn word(key: &str, v: &Bound<'_, PyAny>) -> PyResult<String> {
    if v.is_instance_of::<PyBool>() {
        return Err(PyTypeError::new_err(format!(
            "{key} takes a value, not True or False"
        )));
    }
    if let Ok(i) = v.extract::<i64>() {
        return Ok(i.to_string());
    }
    if let Ok(f) = v.extract::<f64>() {
        return Ok(f.to_string());
    }
    if let Ok(s) = v.extract::<String>() {
        return Ok(s);
    }
    if v.hasattr("__fspath__")? {
        let p: std::path::PathBuf = v.extract()?;
        return p
            .into_os_string()
            .into_string()
            .map_err(|_| PyValueError::new_err(format!("{key}: the path is not valid UTF-8")));
    }
    Err(PyTypeError::new_err(format!(
        "{key} takes a number, a string or a path, not {}",
        v.get_type().name()?
    )))
}

/// The tool's command-line words for these keywords, each found among the
/// tool's own clap arguments (an underscore standing for a hyphen, and a
/// trailing one dropped, as `with_` for `--with`, which Python reserves).
fn tool_words(name: &str, options: Option<&Bound<'_, PyDict>>) -> PyResult<Vec<String>> {
    let cmd = step_tool(name)?.cli();
    let mut w = vec![name.to_string()];
    let Some(options) = options else { return Ok(w) };
    for (k, v) in options.iter() {
        let key: String = k.extract()?;
        if v.is_none() {
            continue;
        }
        let dashed = key.strip_suffix('_').unwrap_or(&key).replace('_', "-");
        let arg = cmd
            .get_arguments()
            .find(|a| a.get_id() == key.as_str() || a.get_id() == dashed.as_str())
            .filter(|a| a.get_long().is_some() && !ROUTING.contains(&a.get_id().as_str()))
            .ok_or_else(|| {
                PyTypeError::new_err(format!("{name}() got an unexpected keyword '{key}'"))
            })?;
        let long = format!("--{}", arg.get_long().unwrap_or_default());
        let per_axis = arg
            .get_value_names()
            .is_some_and(|n| n.iter().any(|s| s.as_str().starts_with("AXIS=")));
        let per_name = arg
            .get_value_names()
            .is_some_and(|n| n.iter().any(|s| s.as_str().starts_with("NAME=")));
        if matches!(arg.get_action(), ArgAction::SetTrue) {
            let on: bool = v
                .extract()
                .map_err(|_| PyTypeError::new_err(format!("{key} is a flag: True or False")))?;
            if on {
                w.push(long);
            }
        } else if per_axis {
            for (ax, x) in axis_items(&key, &v)? {
                w.push(format!("{long}={ax}={}", word(&key, &x)?));
            }
        } else if per_name {
            // math's bind={"y": "y.rsf"}: a file for each name
            let dict = v.cast::<PyDict>().map_err(|_| {
                PyTypeError::new_err(format!("{key} takes a dict of names to files"))
            })?;
            for (k, x) in dict.iter() {
                let name: String = k
                    .extract()
                    .map_err(|_| PyTypeError::new_err(format!("{key} takes names as keys")))?;
                w.push(format!("{long}={name}={}", word(&key, &x)?));
            }
        } else if !v.is_instance_of::<PyString>()
            && !v.is_instance_of::<PyBytes>()
            && !v.is_instance_of::<PyDict>()
            && v.try_iter().is_ok()
        {
            // any sequence of values, a list, a tuple or a numpy array, as
            // one comma-separated word, or a word each for an option given
            // once per value (combine's --with)
            let items: Vec<String> = v
                .try_iter()?
                .map(|x| word(&key, &x?))
                .collect::<PyResult<_>>()?;
            if matches!(arg.get_action(), ArgAction::Append) && arg.get_value_delimiter().is_none()
            {
                w.extend(items.iter().map(|x| format!("{long}={x}")));
            } else {
                w.push(format!("{long}={}", items.join(",")));
            }
        } else {
            w.push(format!("{long}={}", word(&key, &v)?));
        }
    }
    Ok(w)
}

/// The pipeline `words` describe, its history naming `input`.
fn parse_words(words: &[String], input: Option<PathBuf>) -> PyResult<Pipeline> {
    gabbro_cli::tools::chain::parse(words, &[input]).map_err(err)
}

/// The pipeline `parse` makes run over `src` into a new cube or array:
/// what the cube's operators do with a step they build themselves.
pub(crate) fn run_built<'py>(
    py: Python<'py>,
    src: &Bound<'py, PyAny>,
    parse: &dyn Fn(Option<PathBuf>) -> PyResult<Pipeline>,
) -> PyResult<Bound<'py, PyAny>> {
    run(py, src, parse, None, Layout::Auto, None, None)
}

/// Run the pipeline `parse` makes over `src` (given the input the history
/// names): what chain() and every tool function do. `d` and `o` set a
/// plain array's axes.
#[allow(clippy::too_many_arguments, reason = "the python call's keywords")]
fn run<'py>(
    py: Python<'py>,
    src: &Bound<'py, PyAny>,
    parse: &dyn Fn(Option<PathBuf>) -> PyResult<Pipeline>,
    out: Option<PathBuf>,
    layout: Layout,
    d: Option<&[(usize, f64)]>,
    o: Option<&[(usize, f64)]>,
) -> PyResult<Bound<'py, PyAny>> {
    let axes_given = d.is_some_and(|v| !v.is_empty()) || o.is_some_and(|v| !v.is_empty());
    // the history names the input file the chain reads, or a pipe ("-")
    // for samples handed over from python
    let path: Option<PathBuf> = if src.is_instance_of::<PyString>() || src.hasattr("__fspath__")? {
        Some(src.extract()?)
    } else {
        None
    };
    let p = parse(path)?;

    // a path: the core reads it, mapped or streamed, as gb would
    if src.is_instance_of::<PyString>() || src.hasattr("__fspath__")? {
        if axes_given {
            return Err(PyValueError::new_err("d and o come from the file's axes"));
        }
        let path: PathBuf = src.extract()?;
        let result = py.detach(|| -> Result<Collect> {
            let mut inp = Reader::open(Some(&path))?;
            match &out {
                Some(o) => {
                    // every refusal before the output exists, and never the input itself
                    let plan = p.plan(&inp.meta(), inp.dtype())?;
                    let held: Vec<PathBuf> = inp.files().into_iter().chain(plan.reads()).collect();
                    let mut sink =
                        Writer::create(Some(o), plan.meta(), plan.dtype(), layout, &held)?;
                    run_files(plan, &mut inp, &mut sink)?;
                    sink.finish()?;
                    Ok(Collect::default())
                }
                None => {
                    let mut sink = Collect::default();
                    let plan = p.plan(&inp.meta(), inp.dtype())?;
                    run_files(plan, &mut inp, &mut sink)?;
                    Ok(sink)
                }
            }
        });
        let collected = result.map_err(err)?;
        return if out.is_some() {
            Ok(py.None().into_bound(py))
        } else {
            finish(py, collected, true)
        };
    }

    // a cube or a plain array: its samples as bytes in its format
    let cube = to_cube(py, src)?;
    let is_cube = cube.is_some();
    let (data, meta) = match cube {
        Some(_) if axes_given => {
            return Err(PyValueError::new_err("d and o come from the cube's axes"));
        }
        Some((data, m)) => (data, m),
        None => {
            let data = if is_storage(src)? {
                src.clone()
            } else {
                py.import("numpy")?.call_method1("asarray", (src,))?
            };
            let counts = counts_of(&data)?;
            let mut m = Meta::of_shape(&counts);
            for (&(ax, v), what) in d
                .unwrap_or_default()
                .iter()
                .map(|p| (p, "d"))
                .chain(o.unwrap_or_default().iter().map(|p| (p, "o")))
            {
                let Some(a) = ax.checked_sub(1).and_then(|i| m.axes.get_mut(i)) else {
                    return Err(PyValueError::new_err(format!(
                        "{what}: axis {ax} is not one of the array's {}",
                        counts.len()
                    )));
                };
                if what == "d" { a.d = v } else { a.o = v }
            }
            (data, m)
        }
    };
    if data.cast::<PyUntypedArray>().is_err() {
        // not numpy: a local zarr store read by the core, anything else in
        // slabs through its own indexing, so it is never loaded whole
        let mut s = source_of(py, &data, &meta.counts())?;
        // the history names the store read, as for a path, or a pipe
        let p = if s.store.is_some() {
            parse(s.store.clone())?
        } else {
            p
        };
        let inputs: Vec<PathBuf> = s.store.iter().cloned().collect();
        let result = py.detach(|| -> Result<Collect> {
            match &out {
                Some(o) => {
                    let plan = p.plan(&meta, s.dtype)?;
                    let held: Vec<PathBuf> = inputs.iter().cloned().chain(plan.reads()).collect();
                    let mut sink =
                        Writer::create(Some(o), plan.meta(), plan.dtype(), layout, &held)?;
                    plan.run(&mut *s.source, &mut sink)?;
                    s.source.end()?;
                    sink.finish()?;
                    Ok(Collect::default())
                }
                None => {
                    let mut sink = Collect::default();
                    p.run(&meta, s.dtype, &mut *s.source, &mut sink)?;
                    s.source.end()?;
                    Ok(sink)
                }
            }
        });
        let collected = result.map_err(err)?;
        return if out.is_some() {
            Ok(py.None().into_bound(py))
        } else {
            finish(py, collected, is_cube)
        };
    }
    let mapped = mapped_files(&data)?;
    // samples in the other byte order are converted to this one, so a
    // result is always in native order
    let dt = data.getattr("dtype")?;
    let data = if dt.cast::<PyArrayDescr>()?.is_native_byteorder() == Some(false) {
        data.call_method1("astype", (dt.call_method1("newbyteorder", ("=",))?,))?
    } else {
        data
    };
    let (bytes, dt, _) = raw_bytes(py, &data)?;
    let dtype = dtype_from(&dt)?;
    let src_bytes = bytes.as_slice()?;
    let result = py.detach(|| -> Result<Collect> {
        let mut source = Bytes::new(src_bytes);
        match &out {
            Some(o) => {
                // every refusal before the output exists, and never a file the data is mapped from
                let plan = p.plan(&meta, dtype)?;
                let held: Vec<PathBuf> = mapped.iter().cloned().chain(plan.reads()).collect();
                let mut sink = Writer::create(Some(o), plan.meta(), plan.dtype(), layout, &held)?;
                plan.run(&mut source, &mut sink)?;
                sink.finish()?;
                Ok(Collect::default())
            }
            None => {
                let mut sink = Collect::default();
                p.run(&meta, dtype, &mut source, &mut sink)?;
                Ok(sink)
            }
        }
    });
    let collected = result.map_err(err)?;
    if out.is_some() {
        Ok(py.None().into_bound(py))
    } else {
        finish(py, collected, is_cube)
    }
}

/// What a pipeline collected, as a numpy array of the output's type, in
/// a cube with its header (or bare, for a plain array's chain).
fn finish(py: Python<'_>, c: Collect, as_cube: bool) -> PyResult<Bound<'_, PyAny>> {
    let dtype = c
        .dtype
        .ok_or_else(|| PyValueError::new_err("the chain made no output"))?;
    let dt = PyArrayDescr::new(py, numpy_dtype(dtype))?;
    let shape: Vec<usize> = c.meta.counts().into_iter().rev().collect();
    let data = from_bytes(py, c.bytes, &dt, shape)?;
    if !as_cube {
        return Ok(data);
    }
    Ok(Bound::new(py, Cube::make(&data, c.meta)?)?.into_any())
}

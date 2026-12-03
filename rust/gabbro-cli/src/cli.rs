// what every tool shares: where its files are, how its output is laid out,
// and the history line it stamps.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work, after gbcli_input, gbcli_output and gbcli_stamp
// in src/cli/gbcli.c.

use std::path::{Path, PathBuf};

use clap::parser::ValueSource;
use clap::{ArgMatches, FromArgMatches};
use gabbro_core::fmt::fmt_double;
use gabbro_core::io::{Reader, Writer};
use gabbro_core::pipeline::{self, Pipeline, Step};
use gabbro_core::{bail, Error, Layout, Result, MAX_DIM, VERSION};

/// Arguments that route files or place bytes, never stamped.
const ROUTING: &[&str] = &["files", "out", "pack", "binary", "verbose"];

/// The options every tool takes (flattened into each tool's arguments).
#[derive(clap::Args, Debug, Clone, Default)]
pub struct Common {
    /// the input, then the output; '-' or absent means stdin and stdout
    #[arg(value_name = "FILE")]
    pub files: Vec<PathBuf>,
    /// write to this file instead of the last positional or stdout
    #[arg(short, long, value_name = "FILE")]
    pub out: Option<PathBuf>,
    /// one self-contained file: header, then the binary inline
    #[arg(long)]
    pub pack: bool,
    /// beside: put the binary next to the header as <name>@
    #[arg(long, value_parser = ["beside"])]
    pub binary: Option<String>,
    /// say more
    #[arg(short, long)]
    pub verbose: bool,
}

impl Common {
    pub fn layout(&self) -> Layout {
        if self.binary.is_some() {
            Layout::Beside
        } else if self.pack {
            Layout::Packed
        } else {
            Layout::Auto
        }
    }

    /// `n` inputs and the output: the positionals in order, `--out`
    /// taking the output's place. None stands for stdin or stdout.
    pub fn files(&self, n: usize) -> Result<(Vec<Option<PathBuf>>, Option<PathBuf>)> {
        let pos = &self.files;
        let max = if self.out.is_some() { n } else { n + 1 };
        if pos.len() > max {
            bail!("expected at most {max} files, got {}", pos.len());
        }
        let mut inputs: Vec<Option<PathBuf>> = (0..n).map(|i| pos.get(i).and_then(|p| dash(p))).collect();
        if n > 1 && pos.len() < n {
            bail!("expected {n} inputs, got {}", pos.len());
        }
        if n == 1 && pos.is_empty() {
            inputs = vec![None];
        }
        let output = match &self.out {
            Some(o) => dash(o),
            None => pos.get(n).and_then(|p| dash(p)),
        };
        if let Some(o) = &output
            && inputs.iter().flatten().any(|i| same_file(i, o))
        {
            bail!(
                "output '{}' is also an input; a tool cannot read and overwrite one file. write to another \
                 name, then mv",
                o.display()
            );
        }
        Ok((inputs, output))
    }
}

/// A tool's typed arguments from its matches (which the history stamp
/// also reads, for the order the options were given in).
pub fn parse<T: FromArgMatches>(m: &ArgMatches) -> Result<T> {
    T::from_arg_matches(m).map_err(|e| Error::new(e.to_string()))
}

/// A per-axis value, `AXIS=VALUE` with AXIS counted from 1 (window's
/// `--n 1=256`, smooth's `--rect 2=5`): clap's value parser for it.
pub fn axis_value<T: std::str::FromStr>(s: &str) -> std::result::Result<(usize, T), String> {
    let (ax, v) = s.split_once('=').ok_or_else(|| format!("'{s}' is not AXIS=VALUE (e.g. 1=256)"))?;
    let ax: usize = ax.trim().parse().map_err(|_| format!("'{ax}' is not an axis number"))?;
    if !(1..=MAX_DIM).contains(&ax) {
        return Err(format!("axis {ax} is not one of 1 to {MAX_DIM}"));
    }
    let v = v.trim().parse().map_err(|_| format!("'{v}' is not a value for axis {ax}"))?;
    Ok((ax, v))
}

/// Per-axis values as one entry per axis (None where not given),
/// refusing an axis given twice for the same option.
pub fn by_axis<T: Copy>(name: &str, given: &[(usize, T)]) -> Result<Vec<Option<T>>> {
    let mut out = vec![None; MAX_DIM];
    for &(ax, v) in given {
        if out[ax - 1].replace(v).is_some() {
            bail!("--{name} names axis {ax} twice");
        }
    }
    Ok(out)
}

fn dash(p: &Path) -> Option<PathBuf> {
    (p != Path::new("-")).then(|| p.to_path_buf())
}

fn same_file(a: &Path, b: &Path) -> bool {
    a == b
        || match (std::fs::canonicalize(a), std::fs::canonicalize(b)) {
            (Ok(x), Ok(y)) => x == y,
            _ => false,
        }
}

/// The history line: "# <tool> <version> <key>:<value> ... < <inputs>",
/// parameters in the order given, floats as the header carries them, and
/// nothing from a clock or the environment.
pub fn stamp(tool: &str, m: &ArgMatches, inputs: &[Option<PathBuf>]) -> String {
    let sane = |s: &str| s.replace('=', ":").replace(['\n', '\r', '\t', '\x0c'], " ");
    let mut given: Vec<(usize, String)> = m
        .ids()
        .filter(|id| !ROUTING.contains(&id.as_str()))
        .filter(|id| m.value_source(id.as_str()) == Some(ValueSource::CommandLine))
        .filter_map(|id| {
            let id = id.as_str();
            let at = m.index_of(id)?;
            let val = if let Ok(Some(v)) = m.try_get_one::<f64>(id) {
                fmt_double(*v)
            } else if let Ok(Some(v)) = m.try_get_one::<bool>(id) {
                (if *v { "y" } else { "n" }).to_string()
            } else {
                m.get_raw(id)?.map(|v| v.to_string_lossy().into_owned()).collect::<Vec<_>>().join(",")
            };
            Some((at, format!("{}:{}", sane(id), sane(&val))))
        })
        .collect();
    given.sort();
    let mut s = format!("# {tool} {VERSION}");
    for (_, kv) in given {
        s.push(' ');
        s.push_str(&kv);
    }
    if !inputs.is_empty() {
        s.push_str(" <");
        for i in inputs {
            s.push(' ');
            s.push_str(&i.as_ref().map(|p| sane(&p.to_string_lossy())).unwrap_or_else(|| "-".into()));
        }
    }
    s
}

/// Bytes a tool may hold from --mem in gigabytes, if given.
pub fn mem_bytes(mem: Option<f64>) -> Result<Option<u64>> {
    match mem {
        Some(gb) if gb.is_nan() || gb <= 0.0 => bail!("--mem {} must be positive, in gigabytes", fmt_double(gb)),
        Some(gb) => Ok(Some((gb * 1073741824.0) as u64)),
        None => Ok(None),
    }
}

/// Run `pipeline` from this call's input to its output: every step is
/// started (and every refusal made) before the output exists. `mem` is
/// --mem, for the tools that hold a whole cube (smooth, chain).
pub fn run_pipeline(tool: &str, common: &Common, mem: Option<f64>, mut pipeline: Pipeline) -> Result<()> {
    let (inputs, output) = common.files(1)?;
    if let Some(bytes) = mem_bytes(mem)? {
        pipeline.budget(bytes);
    }
    let mut inp = Reader::open(inputs[0].as_deref())?;
    pipeline.header(&inp.meta(), inp.format())?;
    let mut out = Writer::create(output.as_deref(), common.layout(), &inp.files())?;
    if let Some(note) = out.note() {
        eprintln!("gb {tool}: {note}");
    }
    pipeline::run_files(&pipeline, &mut inp, &mut out)?;
    out.finish()
}

/// Run one tool as a pipeline of one step, stamped as the tool.
pub fn run_step(tool: &str, m: &ArgMatches, common: &Common, mem: Option<f64>, step: Step) -> Result<()> {
    let (inputs, _) = common.files(1)?;
    let mut p = Pipeline::new();
    p.push(tool, step, stamp(tool, m, &inputs));
    run_pipeline(tool, common, mem, p)
}

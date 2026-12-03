// what every tool shares: where its files are, how its output is laid out,
// and the history line it stamps.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work, after gbcli_input, gbcli_output and gbcli_stamp
// in src/cli/gbcli.c.

use std::path::{Path, PathBuf};

use clap::parser::ValueSource;
use clap::{value_parser, Arg, ArgAction, ArgMatches, Command};
use gabbro_core::fmt::fmt_double;
use gabbro_core::pipeline::{self, Pipeline, Step};
use gabbro_core::{bail, Input, Layout, Output, Result, VERSION};

/// Arguments that route files or place bytes, never stamped.
const ROUTING: &[&str] = &["files", "out", "pack", "binary", "verbose"];

/// The options every tool takes, added to `cmd`.
pub fn common(cmd: Command, inputs: &str) -> Command {
    cmd.arg(
        Arg::new("files")
            .value_name("FILE")
            .num_args(0..)
            .value_parser(value_parser!(PathBuf))
            .help(format!("{inputs}, then the output; '-' or absent means stdin and stdout")),
    )
    .arg(
        Arg::new("out")
            .short('o')
            .long("out")
            .value_name("FILE")
            .value_parser(value_parser!(PathBuf))
            .help("write to this file instead of the last positional or stdout"),
    )
    .arg(
        Arg::new("pack")
            .long("pack")
            .action(ArgAction::SetTrue)
            .help("one self-contained file: header, then the binary inline"),
    )
    .arg(
        Arg::new("binary")
            .long("binary")
            .value_parser(["beside"])
            .help("beside: put the binary next to the header as <name>@"),
    )
    .arg(Arg::new("verbose").short('v').long("verbose").action(ArgAction::SetTrue).help("say more"))
    .allow_negative_numbers(true)
}

/// An int option `--name`.
pub fn int(name: &'static str, help: impl Into<String>) -> Arg {
    Arg::new(name).long(name).value_parser(value_parser!(i64)).help(help.into())
}

/// A float option `--name`.
pub fn float(name: &'static str, help: impl Into<String>) -> Arg {
    Arg::new(name).long(name).value_parser(value_parser!(f64)).help(help.into())
}

/// A flag `--name`.
pub fn flag(name: &'static str, help: impl Into<String>) -> Arg {
    Arg::new(name).long(name).action(ArgAction::SetTrue).help(help.into())
}

pub fn layout(m: &ArgMatches) -> Layout {
    if m.get_one::<String>("binary").is_some() {
        Layout::Beside
    } else if m.get_flag("pack") {
        Layout::Packed
    } else {
        Layout::Auto
    }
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

/// `n` inputs and the output: the positionals in order, `--out` taking
/// the output's place. None stands for stdin or stdout.
pub fn files(m: &ArgMatches, n: usize) -> Result<(Vec<Option<PathBuf>>, Option<PathBuf>)> {
    let pos: Vec<PathBuf> = m.get_many::<PathBuf>("files").map(|v| v.cloned().collect()).unwrap_or_default();
    let out_flag = m.get_one::<PathBuf>("out").cloned();
    let max = if out_flag.is_some() { n } else { n + 1 };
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
    let output = match out_flag {
        Some(o) => dash(&o),
        None => pos.get(n).and_then(|p| dash(p)),
    };
    if let Some(o) = &output
        && inputs.iter().flatten().any(|i| same_file(i, o)) {
            bail!(
                "output '{}' is also an input; a tool cannot read and overwrite one file. write to another \
                 name, then mv",
                o.display()
            );
        }
    Ok((inputs, output))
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

/// Create the output, print any placement note, and stamp it.
pub fn create_output(tool: &str, m: &ArgMatches, inputs: &[Option<PathBuf>], output: Option<&Path>) -> Result<Output> {
    let mut out = Output::create(output, layout(m))?;
    if let Some(note) = &out.note {
        eprintln!("gb {tool}: {note}");
    }
    out.set_stamp(&stamp(tool, m, inputs))?;
    Ok(out)
}

/// Run `pipeline` from this call's input to its output: every step is
/// started (and every refusal made) before the output exists.
pub fn run_pipeline(tool: &str, m: &ArgMatches, mut pipeline: Pipeline) -> Result<()> {
    let (inputs, output) = files(m, 1)?;
    // --mem, for the tools that hold a whole cube (smooth, chain)
    if let Some(&gb) = m.try_get_one::<f64>("mem").ok().flatten() {
        if gb.is_nan() || gb <= 0.0 {
            bail!("--mem {} must be positive, in gigabytes", fmt_double(gb));
        }
        pipeline.budget((gb * 1073741824.0) as u64);
    }
    let mut inp = Input::open(inputs[0].as_deref())?;
    pipeline.header(&inp.header.meta(), inp.header.format)?;
    let mut out = Output::create_guarded(output.as_deref(), layout(m), &input_files(&inp))?;
    if let Some(note) = &out.note {
        eprintln!("gb {tool}: {note}");
    }
    pipeline::run_files(&mut pipeline, &mut inp, &mut out)?;
    out.finish()
}

/// The files an opened input reads: its header (when it has a name) and
/// its binary, which an output must not overwrite.
pub fn input_files(inp: &Input) -> Vec<PathBuf> {
    inp.path.iter().cloned().chain(inp.binary.iter().map(|(p, _)| p.clone())).collect()
}

/// Run one tool as a pipeline of one step, stamped as the tool.
pub fn run_step(tool: &str, m: &ArgMatches, step: Step) -> Result<()> {
    let (inputs, _) = files(m, 1)?;
    let mut p = Pipeline::new();
    p.push(tool, step, stamp(tool, m, &inputs));
    run_pipeline(tool, m, p)
}

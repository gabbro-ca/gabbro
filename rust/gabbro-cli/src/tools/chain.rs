// gb chain: several tools run as one pipeline, in one process, fusing the
// steps that work on whole traces.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use clap::{Arg, ArgMatches, Command};
use gabbro_core::pipeline::{Pipeline, Step};
use gabbro_core::{bail, Error, Result};

use crate::cli;
use crate::tools::find;

pub fn command() -> Command {
    let cmd = Command::new("chain")
        .about("Run several tools as one pipeline, in one process")
        .long_about(
            "gb chain in.rsf out.rsf -- bandpass --flo 5 --fhi 60 : window --n1 256 : fft1 does what the three \
             tools piped together do, in one pass: each block of traces is read once and goes through every \
             step that works on whole traces (bandpass, fft1, window, smooth along axis 1) before it is \
             written, so no intermediate file or pipe exists. A step that needs the whole cube (transp, smooth \
             along a slower axis) holds what reaches it in memory. Each step takes the tool's own options and \
             adds its history line; the files are the chain's, not the steps'.",
        );
    // the steps come after the files, as the last positional (after --)
    let cmd = cmd.arg(cli::float(
        "mem",
        "gigabytes a step that needs the whole cube may hold [default: 70 percent of the tightest of the \
         cgroup, SLURM, and node limits]",
    ));
    cli::common(cmd, "the input").arg(
        Arg::new("steps")
            .num_args(1..)
            .last(true)
            .required(true)
            .allow_hyphen_values(true)
            .value_name("TOOL OPTIONS : TOOL OPTIONS ..."),
    )
}

/// The steps of a chain, from tool names and their options separated by
/// `:` tokens, each parsed by the tool's own command.
pub fn parse<S: AsRef<str>>(words: &[S]) -> Result<Pipeline> {
    let mut p = Pipeline::new();
    p.name_steps();
    let words: Vec<&str> = words.iter().map(AsRef::as_ref).collect();
    for seg in words.split(|w| *w == ":") {
        let Some(&name) = seg.first() else { bail!("an empty step (two ':' in a row, or one at an end)") };
        let tool = find(name).ok_or_else(|| Error::new(format!("no tool named '{name}'")))?;
        let Some(step_of) = tool.step else { bail!("{name} cannot be a step") };
        let m = (tool.command)().try_get_matches_from(seg).map_err(|e| Error::new(format!("{name}: {e}")))?;
        for routing in ["files", "out"] {
            if m.contains_id(routing) && m.value_source(routing) == Some(clap::parser::ValueSource::CommandLine) {
                bail!("{name}: the files are the chain's, given before the --, not a step's");
            }
        }
        let step: Step = step_of(&m).map_err(|e| Error::new(format!("{name}: {e}")))?;
        p.push(name, step, cli::stamp(name, &m, &[]));
    }
    Ok(p)
}

pub fn run(m: &ArgMatches) -> Result<()> {
    let words: Vec<String> = m.get_many::<String>("steps").map(|v| v.cloned().collect()).unwrap_or_default();
    cli::run_pipeline("chain", m, parse(&words)?)
}

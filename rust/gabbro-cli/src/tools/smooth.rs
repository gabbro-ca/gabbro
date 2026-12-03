// gb smooth: triangle smoothing along any set of axes.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/smooth/main.c.

use clap::{ArgMatches, Command};
use gabbro_core::pipeline::{steps, Step};
use gabbro_core::{bail, Result, MAX_DIM};

use crate::cli;

fn rect_id(ax: usize) -> &'static str {
    Box::leak(format!("rect{ax}").into_boxed_str())
}

pub fn command() -> Command {
    let mut cmd = Command::new("smooth").about("Triangle smoothing along any set of axes").long_about(
        "--rectK=r averages axis K with the weights (r-|lag|)/r^2 over lags -(r-1)..r-1, one axis at a \
         time. The edges mirror, so a constant stays exactly constant. The whole input is held in memory, \
         and a working copy beside it. Float or double data; run dd first for anything else.",
    );
    for ax in 1..=MAX_DIM {
        cmd = cmd.arg(
            cli::int(
                rect_id(ax),
                format!("triangle half-width plus one on axis {ax}, in samples; 1 leaves the axis alone [default: 1]"),
            )
            .hide(ax > 3),
        );
    }
    let cmd = cmd.arg(cli::int("repeat", "apply the whole smoothing this many times [default: 1]")).arg(cli::float(
        "mem",
        "gigabytes to hold when smoothing along a slower axis needs the whole input [default: 70 percent of the \
         tightest of the cgroup, SLURM, and node limits]",
    ));
    cli::common(cmd, "the input")
}

/// An int parameter the C tool holds in an int: positive and at most
/// i32::MAX.
fn positive(m: &ArgMatches, key: &str) -> Result<Option<usize>> {
    match m.get_one::<i64>(key).copied() {
        None => Ok(None),
        Some(v) if v > i32::MAX as i64 => bail!("{key}={v} is not an integer (or is out of range)"),
        Some(v) if v < 1 => bail!("{key}={v} must be positive"),
        Some(v) => Ok(Some(v as usize)),
    }
}

pub fn step(m: &ArgMatches) -> Result<Step> {
    let mut rect = Vec::with_capacity(MAX_DIM);
    for ax in 1..=MAX_DIM {
        rect.push(positive(m, rect_id(ax))?);
    }
    let repeat = positive(m, "repeat")?.unwrap_or(1);
    Ok(steps::smooth_step(rect, repeat))
}

/// Along axis 1 alone the traces stream through a block at a time; along
/// a slower axis the whole input is held in memory, and a working copy.
/// The output keeps the input's format (xdr stays xdr).
pub fn run(m: &ArgMatches) -> Result<()> {
    cli::run_step("smooth", m, step(m)?)
}

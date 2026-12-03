// gb smooth: triangle smoothing along any set of axes.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/smooth/main.c.

use clap::ArgMatches;
use gabbro_core::pipeline::{steps, Step};
use gabbro_core::{bail, Result};

use crate::cli;

/// Triangle smoothing along any set of axes
#[derive(clap::Parser)]
#[command(
    name = "smooth",
    allow_negative_numbers = true,
    long_about = "--rect K=r averages axis K with the weights (r-|lag|)/r^2 over lags -(r-1)..r-1, one axis at a \
                  time, and repeats for more axes (--rect 1=5 --rect 2=3). The edges mirror, so a constant stays \
                  exactly constant. The whole input is held in memory, and a working copy beside it. Float or \
                  double data; run dd first for anything else."
)]
pub struct Args {
    /// triangle half-width plus one on an axis, in samples; 1 (the default) leaves the axis alone
    #[arg(long, value_name = "AXIS=R", value_parser = cli::axis_value::<i64>)]
    pub rect: Vec<(usize, i64)>,
    /// apply the whole smoothing this many times [default: 1]
    #[arg(long)]
    pub repeat: Option<i64>,
    /// gigabytes to hold when smoothing along a slower axis needs the whole input [default: 70 percent of the
    /// tightest of the cgroup, SLURM, and node limits]
    #[arg(long)]
    pub mem: Option<f64>,
    #[command(flatten)]
    pub common: cli::Common,
}

/// An int parameter the C tool holds in an int: positive and at most
/// i32::MAX.
fn positive(key: &str, v: Option<i64>) -> Result<Option<usize>> {
    match v {
        None => Ok(None),
        Some(v) if v > i32::MAX as i64 => bail!("{key}={v} is not an integer (or is out of range)"),
        Some(v) if v < 1 => bail!("{key}={v} must be positive"),
        Some(v) => Ok(Some(v as usize)),
    }
}

pub fn step(m: &ArgMatches) -> Result<Step> {
    let a: Args = cli::parse(m)?;
    let rect = cli::by_axis("rect", &a.rect)?
        .into_iter()
        .enumerate()
        .map(|(k, v)| positive(&format!("--rect {}", k + 1), v))
        .collect::<Result<Vec<_>>>()?;
    let repeat = positive("--repeat", a.repeat)?.unwrap_or(1);
    Ok(steps::smooth_step(rect, repeat))
}

/// Along axis 1 alone the traces stream through a block at a time; along
/// a slower axis the whole input is held in memory, and a working copy.
/// The output keeps the input's format (xdr stays xdr).
pub fn run(m: &ArgMatches) -> Result<()> {
    let a: Args = cli::parse(m)?;
    cli::run_step("smooth", m, &a.common, a.mem, step(m)?)
}

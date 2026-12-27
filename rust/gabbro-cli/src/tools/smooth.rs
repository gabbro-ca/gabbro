// gb smooth: triangle smoothing along any set of axes.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/smooth/main.c.

use std::num::NonZeroUsize;

use gabbro_core::Result;
use gabbro_core::pipeline::{Step, steps};

use crate::cli;
use crate::tools::ToolArgs;

/// Triangle smoothing along any set of axes
#[derive(clap::Parser)]
#[command(
    name = "smooth",
    allow_negative_numbers = true,
    long_about = "--rect K=r averages axis K with the weights (r-|lag|)/r^2 over lags -(r-1)..r-1, one axis at a \
                  time, and repeats for more axes (--rect=1=5 --rect=2=3). The edges mirror, so a constant stays \
                  exactly constant. The whole input is held in memory, and a working copy beside it. Float or \
                  double data."
)]
pub struct Args {
    /// triangle half-width plus one on an axis, in samples; 1 (the default) leaves the axis alone
    #[arg(long, value_name = "AXIS=R", value_parser = cli::axis_count)]
    pub rect: Vec<(usize, NonZeroUsize)>,
    /// apply the whole smoothing this many times [default: 1]
    #[arg(long, value_parser = cli::count)]
    pub repeat: Option<NonZeroUsize>,
    /// gigabytes to hold when smoothing along a slower axis needs the whole input; a read of a compressed
    /// zarr input, a row of chunks, is held to it too [default: 70 percent of the tightest of the cgroup,
    /// SLURM, and node limits]
    #[arg(long)]
    pub mem: Option<f64>,
    #[command(flatten)]
    pub common: cli::Common,
}

/// Along axis 1 alone the traces stream through a block at a time; along
/// a slower axis the whole input is held in memory, and a working copy.
/// The output keeps the input's type.
impl ToolArgs for Args {
    const NAME: &'static str = "smooth";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn mem(&self) -> Option<f64> {
        self.mem
    }

    fn step(&self) -> Result<Step> {
        let rect = cli::by_axis("rect", &self.rect)?;
        Ok(steps::smooth_step(
            rect,
            self.repeat.unwrap_or(NonZeroUsize::MIN),
        ))
    }
}

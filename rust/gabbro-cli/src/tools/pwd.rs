// gb pwd: plane-wave destruction, the residual a local plane wave cannot
// leave.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/pwd/main.c.

use std::path::PathBuf;

use clap::ArgMatches;
use gabbro_core::pipeline::Step;
use gabbro_core::pipeline::steps::{self, SlopeBy};
use gabbro_core::{Result, bail};

use crate::cli;
use crate::tools::ToolArgs;

/// Plane-wave destruction: the residual a local plane wave cannot leave
#[derive(clap::Parser)]
#[command(
    name = "pwd",
    allow_negative_numbers = true,
    long_about = "Each trace is compared with its left neighbour shifted along the local dip, and the output is \
                  what the shift cannot explain: a clean local plane wave leaves nothing, and whatever cuts \
                  across the dips remains. The dip is a grid slope in time samples per trace, one --p for the \
                  whole panel or --dip, a file of the input's exact shape and axes (n, d and o of every axis, the \
                  panels' too); one of the two must be given and both at once are refused. The shift is the \
                  three-point all-pass filter of Fomel (2002): the slope s splits into the whole sample n nearest \
                  it and a fraction f, |f| <= 1/2, Z^n is a whole-sample shift, and Z^f is the ratio B_f(Z) / \
                  B_f(1/Z) with B_f(Z) = b_-1 / Z + b_0 + b_1 Z, b_-1 = (1-f)(2-f)/12, b_0 = (2-f)(2+f)/6, b_1 = \
                  (1+f)(2+f)/12, exact at every whole slope and, inside the trace, through quartics. The \
                  destructor is its implicit form, B_f(1/Z) on the right trace less B_f(Z) Z^n on the left, \
                  divided by N(f) = sqrt(1 - f^2/12 + f^4/12) so that white noise passes it with one power at \
                  every slope. The residual is continuous in the slope but at half slopes, where n changes. A \
                  sample past either end of a trace is read on the quadratic through the three samples at that \
                  end, so a dipping ramp leaves exactly (s - p)/N(f), edges included, and nothing at its own \
                  slope; those reads pass more noise, the more the steeper. A slope past n1-1 samples per trace \
                  steps past the whole trace and reads nothing of it, so --p past that bound is refused, and so \
                  is a --dip holding such a slope or one that is not finite, named by sample and trace when its \
                  panel is reached (a named output is then removed, and what went to stdout stays sent). The last \
                  trace of each panel has no right neighbour to predict and is written as zero. Axes beyond the \
                  second index panels. One panel is held in memory at a time, with its output and \
                  the same panel of any --dip, which is read in step with the input. Float or double data; run dd first for anything else. The output is double when the \
                  input or --dip is double, a float one promoted, and float when both are float."
)]
pub struct Args {
    #[command(flatten)]
    pub slope: Slope,
    #[command(flatten)]
    pub common: cli::Common,
}

/// The slope of pwd and pwsmooth: --p or --dip, and clap refuses a call
/// that gives both or neither.
#[derive(clap::Args, Debug, Clone)]
#[group(id = "slope", required = true, multiple = false)]
pub struct Slope {
    /// one grid slope for the whole panel, in time samples per trace; nan, inf, or a slope past n1-1 is refused
    #[arg(long)]
    pub p: Option<f64>,
    /// a dip file: grid slope per sample, the input's exact shape and axes (n, d and o of every axis)
    #[arg(long, value_name = "FILE")]
    pub dip: Option<PathBuf>,
}

impl Slope {
    /// The one slope given, as the step takes it.
    pub fn by(&self) -> Result<SlopeBy> {
        match (self.p, &self.dip) {
            (Some(p), None) => Ok(SlopeBy::P(p)),
            (None, Some(dip)) => Ok(SlopeBy::Dip(dip.clone())),
            // the slope group refuses these as the command line is read
            (Some(_), Some(_)) => bail!("--p and --dip say the slope twice; use one"),
            (None, None) => bail!("no --p or --dip names the slope"),
        }
    }
}

/// A panel at a time, --dip read in step; an output that is the --dip
/// file is refused before anything is read.
impl ToolArgs for Args {
    const NAME: &'static str = "pwd";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        steps::pwd(self.slope.by()?)
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        cli::run_sided(
            Self::NAME,
            m,
            &self.common,
            &[self.slope.dip.as_deref()],
            |_| self.step(),
        )
    }
}

// gb dix: interval velocity from rms velocity, and back.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/dix/main.c.

use gabbro_core::pipeline::{steps, Step};
use gabbro_core::Result;

use crate::cli;
use crate::tools::ToolArgs;

/// Interval velocity from rms velocity, and back
#[derive(clap::Parser)]
#[command(
    name = "dix",
    allow_negative_numbers = true,
    long_about = "Dix's inversion along axis 1: with w(t) = t vrms(t)^2, the interval velocity over each sample \
                  step is vint = sqrt(dw / dt), and the first sample keeps its rms value. --inv is the exact \
                  discrete inverse, accumulating w from interval velocities, so dix --inv then dix returns the \
                  profile it was given. Every input velocity must be positive, the time axis must start at or \
                  after zero, and an rms profile that falls fast enough to make a squared interval velocity \
                  negative is refused by name of the sample, never clamped into something that looks \
                  plausible. Each trace of a multi-trace input is treated on its own. Float or double data; run \
                  dd first for anything else. The arithmetic is double either way, and the output keeps the \
                  input's type. The traces stream through a block at a time."
)]
pub struct Args {
    /// inverse: interval velocity in, rms velocity out
    #[arg(long)]
    pub inv: bool,
    #[command(flatten)]
    pub common: cli::Common,
}

/// Trace by trace, a block at a time; the output keeps the input's type.
impl ToolArgs for Args {
    const NAME: &'static str = "dix";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        Ok(steps::dix(self.inv))
    }
}

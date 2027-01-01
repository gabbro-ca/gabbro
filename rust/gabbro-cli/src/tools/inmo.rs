// gb inmo: inverse normal moveout, the hyperbolas put back.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/inmo/main.c.

use std::path::{Path, PathBuf};

use clap::ArgMatches;
use gabbro_core::Result;
use gabbro_core::kernels::quantile::Notes;
use gabbro_core::pipeline::Step;
use gabbro_core::pipeline::steps::{self, MoveoutArgs};

use crate::cli;
use crate::tools::ToolArgs;

/// Inverse normal moveout: put the hyperbolas back
#[derive(clap::Parser)]
#[command(
    name = "inmo",
    allow_negative_numbers = true,
    long_about = "The inverse of nmo under the same velocity: an event lying flat at t0 comes out on its \
                  hyperbola t = sqrt(t0^2 + (x / v(t0))^2). For each output time the corrected time is found by \
                  inverting that map on the trace's own grid, and the input is interpolated linearly there; \
                  before the earliest moveout time and past the end the output is zero. The velocity is nmo's: \
                  one --v or --vel, a file of a single trace on the input's exact time axis, one of them and not \
                  both. A velocity that rises from zero time makes the map fall before it rises at the far \
                  offsets: the map is inverted from its turn (the last sample of its minimum) on, and the input \
                  samples before the turn, the folded corner, are zeroed; an offset whose map never rises again \
                  is zero throughout. A velocity that jumps upward at depth makes the map turn back past its \
                  minimum: each band of samples just before the jump is zeroed in the same way, and the map is \
                  inverted between the samples kept on either side of it, interpolated in moveout time. One line \
                  on stderr counts the samples of the corner and names the deepest turn, and another those of the \
                  bands and the longest band. nmo then inmo is close, not bit-exact: both directions interpolate. \
                  The time axis must start at or after zero. When axis 2 is still the trace number of a SEG-Y or \
                  SU read (label2=\"Trace\", no unit2), a line on stderr says so and o2 and d2 are taken for the \
                  offsets as they are. --x gives one offset per trace in place of o2 + j d2, from a float or \
                  double file of n2 values, for every gather of the input; a file of another count, or one that \
                  holds a nan or inf, is refused. Float or double data, the gather and --vel alike; run dd first \
                  for anything else. The inversion is double either way; the output is double when the gather or \
                  --vel is, and float when both are float. One gather (the first two axes) \
                  is held in memory at a time, with its output."
)]
pub struct Args {
    /// one rms velocity for the whole gather, in offset units per time unit
    #[arg(long)]
    pub v: Option<f64>,
    /// a velocity file: one trace of rms velocity on the input's exact time axis
    #[arg(long, value_name = "FILE")]
    pub vel: Option<String>,
    /// a float or double file of one offset per trace, in place of o2 + j d2; a count other than n2 is refused
    #[arg(long, value_name = "FILE")]
    pub x: Option<PathBuf>,
    #[command(flatten)]
    pub common: cli::Common,
}

impl Args {
    fn args(&self) -> MoveoutArgs {
        MoveoutArgs {
            v: self.v,
            vel: self.vel.clone(),
            x: self.x.clone(),
            stretch: 0.0,
        }
    }
}

/// A gather at a time; what it has to say of the moveout is said once the
/// output is written.
impl ToolArgs for Args {
    const NAME: &'static str = "inmo";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        steps::inmo(self.args(), Notes::default())
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        let sides = [self.vel.as_deref().map(Path::new), self.x.as_deref()];
        cli::run_sided(Self::NAME, m, &self.common, &sides, |notes| {
            steps::inmo(self.args(), notes)
        })
    }
}

// gb nmo: normal moveout correction of a CMP gather.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/nmo/main.c.

use std::path::{Path, PathBuf};

use clap::ArgMatches;
use gabbro_core::kernels::quantile::Notes;
use gabbro_core::pipeline::steps::{self, MoveoutArgs};
use gabbro_core::pipeline::Step;
use gabbro_core::Result;

use crate::cli;
use crate::tools::quantile::run_noted;
use crate::tools::ToolArgs;

/// Normal moveout correction of a CMP gather
#[derive(clap::Parser)]
#[command(
    name = "nmo",
    allow_negative_numbers = true,
    long_about = "Each sample of the output is read from its hyperbola: at zero-offset time t0 and offset x (the \
                  axis-2 coordinate), the input is interpolated linearly at t = sqrt(t0^2 + (x / v)^2), so an \
                  event with that moveout comes out flat at t0. The velocity is one --v for the whole gather or \
                  --vel, a file of a single trace of rms velocity on the input's exact time axis (same n1, d1 and \
                  o1); one of the two must be given, and both at once are refused. v is in offset units per time \
                  unit. Where the hyperbola reaches past the end of the trace the output is zero. --str adds the \
                  stretch mute: a sample whose input time exceeds str times its output time is zeroed; str must \
                  be above 1, and 0 (the default) mutes nothing. The time axis must start at or after zero, the \
                  offset axis must exist, and every velocity must be positive. A velocity that jumps upward at \
                  depth makes the moveout map turn back past its minimum, and one that rises from zero time folds \
                  it at the near times of the far offsets: the output then holds some input times twice, and one \
                  line on stderr for each counts them, less those the mute or the end of the trace zeroes. When \
                  axis 2 is still the trace number of a SEG-Y or SU read (label2=\"Trace\", no unit2), a line on \
                  stderr says so and o2 and d2 are taken for the offsets as they are. --x gives one offset per \
                  trace in place of o2 + j d2, from a float or double file of n2 values, for every gather of the \
                  input; a file of another count, or one that holds a nan or inf, is refused. Float or double \
                  data, the gather and --vel alike; run dd first for anything else. The moveout is double either \
                  way; the output is double when the gather or --vel is, and float when both are float. One gather \
                  (the first two axes) is held in memory at a time, with its output; several at once when they are \
                  small, to keep every thread busy."
)]
pub struct Args {
    /// one rms velocity for the whole gather, in offset units per time unit
    #[arg(long)]
    pub v: Option<f64>,
    /// a velocity file: one trace of rms velocity on the input's exact time axis
    #[arg(long, value_name = "FILE")]
    pub vel: Option<String>,
    /// stretch mute: zero a sample whose input time exceeds str times its output time; above 1, or 0 for none
    /// [default: 0]
    #[arg(long = "str", id = "str")]
    pub stretch: Option<f64>,
    /// a float or double file of one offset per trace, in place of o2 + j d2; a count other than n2 is refused
    #[arg(long, value_name = "FILE")]
    pub x: Option<PathBuf>,
    #[command(flatten)]
    pub common: cli::Common,
}

impl Args {
    fn args(&self) -> MoveoutArgs {
        MoveoutArgs { v: self.v, vel: self.vel.clone(), x: self.x.clone(), stretch: self.stretch.unwrap_or(0.0) }
    }
}

/// Run `step` (made with the notes it says) as `tool`, a gather at a
/// time: a file a side option reads is refused as the output before
/// anything is read, and the lines the step says of the data come once
/// the output is written.
pub(crate) fn run_sided(
    tool: &str,
    m: &ArgMatches,
    common: &cli::Common,
    sides: &[Option<&Path>],
    step: impl FnOnce(Notes) -> Result<Step>,
) -> Result<()> {
    let (_, output) = common.files(1)?;
    cli::side_clash(output.as_deref(), sides)?;
    let notes = Notes::default();
    let step = step(notes.clone())?;
    run_noted(tool, m, common, step, &notes, sides)
}

/// A gather at a time; what it has to say of the moveout is said once the
/// output is written.
impl ToolArgs for Args {
    const NAME: &'static str = "nmo";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        steps::nmo(self.args(), Notes::default())
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        let sides = [self.vel.as_deref().map(Path::new), self.x.as_deref()];
        run_sided(Self::NAME, m, &self.common, &sides, |notes| steps::nmo(self.args(), notes))
    }
}

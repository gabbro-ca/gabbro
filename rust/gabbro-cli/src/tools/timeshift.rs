// gb timeshift: shift each trace in time by its own amount, read from a
// table.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/timeshift/main.c.

use std::path::PathBuf;

use clap::ArgMatches;
use clap::builder::{PossibleValuesParser, TypedValueParser};
use gabbro_core::kernels::quantile::Notes;
use gabbro_core::kernels::timeshift::Interp;
use gabbro_core::pipeline::Step;
use gabbro_core::pipeline::steps::{self, TimeshiftArgs};
use gabbro_core::{Result, bail};

use crate::cli;
use crate::tools::ToolArgs;

/// Shift each trace in time by its own amount, read from a table
#[derive(clap::Parser)]
#[command(
    name = "timeshift",
    allow_negative_numbers = true,
    long_about = "Each trace moves along axis 1 by its own shift s, read from --shifts, one value for each trace of \
                  the input in the input's order (any shape whose size is the number of traces), in axis-1 units \
                  times --scale: what lies at time t in the input lies at t + s in the output, so a positive shift \
                  delays the trace. Samples moved in from beyond a trace's ends are zero, and samples moved past \
                  them are dropped. The traces keep their axes. A shift of a whole number of samples moves the \
                  samples exactly: to within 1e-9 of a sample, and for a float table four of float's units in the \
                  last place of the shift more, since a float holds 0.008 as 0.00800000038. Any other shift is \
                  interpolated by --interp: fft (the default) pads the trace with 32 zeros at each end and to a \
                  length the transform takes fast and multiplies its spectrum by exp(-i 2 pi f s), the shift \
                  theorem, so a trace whose band is below Nyquist and which is zero at its ends is shifted \
                  exactly; linear interpolates between the two samples around each output time, with zero beyond \
                  the ends. A shift that is not finite is refused naming the trace, and so is a table whose size \
                  is not the number of traces, before anything is written. The table is held in memory, and the \
                  input streams through a block of traces at a time. Float or double data; run dd first for \
                  anything else. The arithmetic is double either way, and the output keeps the input's type."
)]
pub struct Args {
    /// the shifts, one for each trace in the input's order, float or double, in axis-1 units times --scale
    #[arg(long, value_name = "FILE")]
    pub shifts: Option<PathBuf>,
    /// the factor every shift is multiplied by: 0.001 for a table in milliseconds, -1 to take a shift off
    #[arg(long, default_value_t = 1.0)]
    pub scale: f64,
    /// how a shift of part of a sample is made: fft by the shift theorem, linear between neighbouring samples
    #[arg(long, default_value = "fft", value_parser = PossibleValuesParser::new(Interp::NAMES).try_map(|s| s.parse::<Interp>()))]
    pub interp: Interp,
    #[command(flatten)]
    pub common: cli::Common,
}

impl Args {
    fn step_with(&self, notes: Notes) -> Result<Step> {
        let Some(shifts) = &self.shifts else {
            bail!("no --shifts names the table of shifts, one for each trace");
        };
        steps::timeshift(
            TimeshiftArgs {
                shifts: shifts.clone(),
                scale: self.scale,
                interp: self.interp,
            },
            notes,
        )
    }
}

impl ToolArgs for Args {
    const NAME: &'static str = "timeshift";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        self.step_with(Notes::default())
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        let (_, output) = self.common.files(1)?;
        cli::side_clash(output.as_deref(), &[self.shifts.as_deref()])?;
        let notes = Notes::default();
        let step = self.step_with(notes.clone())?;
        cli::run_noted(
            Self::NAME,
            m,
            &self.common,
            step,
            &notes,
            &[self.shifts.as_deref()],
        )
    }
}

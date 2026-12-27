// gb dip: the local slope of a panel, by plane-wave destruction.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/dip/main.c.

use std::num::NonZeroUsize;

use clap::ArgMatches;
use gabbro_core::kernels::quantile::Notes;
use gabbro_core::pipeline::{Step, steps};
use gabbro_core::{Positive, Result};

use crate::cli;
use crate::tools::ToolArgs;

/// The local slope of every sample, in time samples per trace
#[derive(clap::Parser)]
#[command(
    name = "dip",
    allow_negative_numbers = true,
    long_about = "Each panel of axes 1 and 2 gets the slope at every sample with which trace j, shifted, best \
                  predicts trace j+1: --niter Gauss-Newton passes from --p0 on the residual of the three-point \
                  plane-wave destructor (the read pwd shares), each step the ratio of box sums of half-widths \
                  --rect1 - 1 along axis 1 and --rect2 - 1 across traces, held within one sample per pass and \
                  to |p| <= --pmax, the field then averaged over a triangle of the same half-widths. A residual \
                  that reads a sample that is not finite is left out of the update, and said once; so is one \
                  whose taps fall off the trace, unless its box holds no other. The last trace takes the slope \
                  of the one before. Float or double data; run dd first for anything else. The sums and the \
                  slope field are double through every pass, and the output keeps the input's type. One panel is held in memory at a time, and its slope field \
                  beside it."
)]
pub struct Args {
    /// smoothing half-width plus one on the time axis, of the update's box and the slope's triangle
    /// [default: 5]
    #[arg(long, value_parser = cli::count)]
    pub rect1: Option<NonZeroUsize>,
    /// smoothing half-width plus one across traces, of the update's box and the slope's triangle [default: 1]
    #[arg(long, value_parser = cli::count)]
    pub rect2: Option<NonZeroUsize>,
    /// Gauss-Newton passes [default: 5]
    #[arg(long, value_parser = cli::count)]
    pub niter: Option<NonZeroUsize>,
    /// starting slope, in time samples per trace; past n1-1 it is refused [default: 0]
    #[arg(long)]
    pub p0: Option<f64>,
    /// the estimate is clipped to |p| <= pmax, in time samples per trace, and never past n1-1; must be positive
    /// [default: 2]
    #[arg(long, value_parser = cli::positive)]
    pub pmax: Option<Positive>,
    #[command(flatten)]
    pub common: cli::Common,
}

/// --pmax when not given.
const PMAX: Positive = Positive::new(2.0).unwrap();

/// --rect1 and --niter when not given.
const FIVE: NonZeroUsize = NonZeroUsize::new(5).unwrap();

impl Args {
    fn step_with(&self, notes: Notes) -> Result<Step> {
        steps::dip(
            self.rect1.unwrap_or(FIVE),
            self.rect2.unwrap_or(NonZeroUsize::MIN),
            self.niter.unwrap_or(FIVE),
            self.p0.unwrap_or(0.0),
            self.pmax.unwrap_or(PMAX),
            notes,
        )
    }
}

/// A panel at a time; gb dip says how many input samples are not finite
/// once the output is written.
impl ToolArgs for Args {
    const NAME: &'static str = "dip";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        self.step_with(Notes::default())
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        let notes = Notes::default();
        cli::run_noted(
            Self::NAME,
            m,
            &self.common,
            self.step_with(notes.clone())?,
            &notes,
            &[],
        )
    }
}

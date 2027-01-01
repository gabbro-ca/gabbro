// gb resamp: resample axis 1 onto a new grid by linear interpolation.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/resamp/main.c.

use std::num::NonZeroUsize;

use clap::ArgMatches;
use gabbro_core::kernels::quantile::Notes;
use gabbro_core::kernels::resamp::Resamp;
use gabbro_core::pipeline::{Step, steps};
use gabbro_core::{Positive, Result, bail};

use crate::cli;
use crate::tools::ToolArgs;

/// Resample axis 1 onto a new grid by linear interpolation
#[derive(clap::Parser)]
#[command(
    name = "resamp",
    allow_negative_numbers = true,
    long_about = "The output grid is --o1 (the input's origin unless said), stepped by --d1, for --n1 samples \
                  (as many as fit inside the input's span unless said); each output value is linearly \
                  interpolated between the two input samples around it. The grid must lie inside the input: \
                  resamp interpolates, it never extrapolates, and a grid that reaches outside is refused before \
                  anything is written. A one-sample trace spans the one point o1, so its grid is that point \
                  (one sample, at the input's o1) and the sample is copied; a second sample would extrapolate.\n\n\
                  Interpolation is not protection: sampling coarser than the data's bandwidth aliases. Nothing \
                  here filters first, and whenever the output samples coarser than the input stderr says so and \
                  names the remedy: run bandpass --fhi at or below the new Nyquist, 1/(2 d1), before \
                  resampling. The traces stream through a block at a time. Float or double data; run dd first \
                  for anything else. The interpolation is double either way, and the output keeps the input's \
                  type."
)]
pub struct Args {
    /// the output sampling interval, in axis-1 units; must be given and positive
    #[arg(long, value_parser = cli::positive)]
    pub d1: Option<Positive>,
    /// the output origin, in axis-1 units; must lie inside the input's span [default: the input's o1]
    #[arg(long)]
    pub o1: Option<f64>,
    /// the output sample count; the last sample must lie inside the input's span [default: as many as fit]
    #[arg(long, value_parser = cli::count)]
    pub n1: Option<NonZeroUsize>,
    #[command(flatten)]
    pub common: cli::Common,
}

impl Args {
    fn resamp(&self) -> Result<Resamp> {
        let Some(d1) = self.d1 else {
            bail!("no --d1 names the output sampling")
        };
        Ok(Resamp {
            d1,
            o1: self.o1,
            n1: self.n1,
        })
    }
}

/// Trace by trace, a block at a time; a grid coarser than the input is
/// said before the output exists.
impl ToolArgs for Args {
    const NAME: &'static str = "resamp";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        steps::resamp(self.resamp()?, Notes::default())
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        let notes = Notes::default();
        cli::run_noted(
            Self::NAME,
            m,
            &self.common,
            steps::resamp(self.resamp()?, notes.clone())?,
            &notes,
            &[],
        )
    }
}

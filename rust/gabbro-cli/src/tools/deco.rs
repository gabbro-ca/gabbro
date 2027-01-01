// gb deco: predictive deconvolution by a Wiener prediction-error filter.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/deco/main.c.

use std::num::NonZeroUsize;

use gabbro_core::Result;
use gabbro_core::pipeline::{Step, steps};

use crate::cli;
use crate::tools::ToolArgs;

/// Predictive deconvolution by a Wiener prediction-error filter along axis 1
#[derive(clap::Parser)]
#[command(
    name = "deco",
    allow_negative_numbers = true,
    long_about = "Each trace's autocorrelation, its zero lag raised by the fraction --eps, gives the normal \
                  equations of a filter of --nf taps that predicts the trace --gap samples ahead, solved by the \
                  Levinson recursion; the output is the prediction error, x(t) less the prediction from \
                  x(t-gap) back, causal, with zeros before the trace starts. --gap=1 is spiking deconvolution. \
                  --ensemble designs one filter from the autocorrelation summed over every trace and applies \
                  it to each. A trace of zeros passes through as zeros, and a singular system is refused by \
                  trace. Float or double data; run dd first for anything else. The sums are double either way, \
                  and the output keeps the input's type. Per trace the traces stream through a block at a \
                  time; --ensemble holds the whole input."
)]
pub struct Args {
    /// prediction filter taps; must be given and positive
    #[arg(long, value_parser = cli::count)]
    pub nf: Option<NonZeroUsize>,
    /// prediction distance in samples; 1 is spiking deconvolution [default: 1]
    #[arg(long, value_parser = cli::count)]
    pub gap: Option<NonZeroUsize>,
    /// prewhitening: this fraction of the zero lag is added to it; 0 turns it off [default: 0.001]
    #[arg(long)]
    pub eps: Option<f64>,
    /// design one filter from the summed autocorrelation of every trace
    #[arg(long)]
    pub ensemble: bool,
    #[command(flatten)]
    pub common: cli::Common,
}

/// Per trace, a block at a time; with --ensemble the whole cube at once.
/// The output keeps the input's type.
impl ToolArgs for Args {
    const NAME: &'static str = "deco";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        steps::deco(
            self.nf,
            self.gap.unwrap_or(NonZeroUsize::MIN),
            self.eps.unwrap_or(0.001),
            self.ensemble,
        )
    }
}

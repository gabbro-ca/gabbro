// gb threshold: zero the small values, hard or soft.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/threshold/main.c.

use clap::builder::{PossibleValuesParser, TypedValueParser};
use gabbro_core::kernels::threshold::{Mode, Threshold};
use gabbro_core::pipeline::{Step, steps};
use gabbro_core::{Result, bail};

use crate::cli;
use crate::tools::ToolArgs;

/// Zero the small values, hard or soft
#[derive(clap::Parser)]
#[command(
    name = "threshold",
    allow_negative_numbers = true,
    long_about = "--mode=hard zeroes every value with |x| below --value and keeps the rest as they are; a sample \
                  exactly at the threshold is kept. --mode=soft also shrinks what is kept toward zero by the \
                  threshold, out = sgn(x) (|x| - value), which is the estimator of Donoho's de-noising. --value \
                  must be given, finite, and not negative; --value=0 changes nothing under either mode and is \
                  refused, and so is a nan or inf value. Float or double data; run dd first for anything else. \
                  The output keeps the input's type, and a double input is held to the threshold as given. The \
                  input streams through a block at a time, so it may be larger than memory."
)]
pub struct Args {
    /// the threshold, in data units; |x| below it goes to zero. must be given and positive
    #[arg(long)]
    pub value: Option<f64>,
    /// hard leaves the values it keeps as they are; soft shrinks them by the threshold
    #[arg(long, default_value = "hard",
          value_parser = PossibleValuesParser::new(Mode::NAMES).try_map(|s| s.parse::<Mode>()))]
    pub mode: Mode,
    #[command(flatten)]
    pub common: cli::Common,
}

/// Trace by trace, a block at a time; the output keeps the input's type.
impl ToolArgs for Args {
    const NAME: &'static str = "threshold";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        let Some(value) = self.value else {
            bail!("no --value says where to threshold")
        };
        steps::threshold(Threshold {
            value,
            mode: self.mode,
        })
    }
}

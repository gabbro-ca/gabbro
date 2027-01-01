// gb mask: one where a value is inside the bounds, zero outside.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/mask/main.c.

use gabbro_core::Result;
use gabbro_core::kernels::mask::Mask;
use gabbro_core::pipeline::{Step, steps};

use crate::cli;
use crate::tools::ToolArgs;

/// One where a value is inside the bounds, zero outside
#[derive(clap::Parser)]
#[command(
    name = "mask",
    allow_negative_numbers = true,
    long_about = "The output is int data, one per element inside the bounds and zero per element outside; at \
                  least one bound must be given. Float or double data; run dd first for anything else. A bound is \
                  compared in the input's own type: on float data it is rounded to float first, so --max=0.1 \
                  keeps a sample written as 0.1, and double data is masked at its own precision. The input \
                  streams block by block; nothing is held whole."
)]
pub struct Args {
    /// lowest value inside, inclusive, in data units
    #[arg(long)]
    pub min: Option<f64>,
    /// highest value inside, inclusive, in data units
    #[arg(long)]
    pub max: Option<f64>,
    #[command(flatten)]
    pub common: cli::Common,
}

/// Trace by trace, a block at a time; the output is int32.
impl ToolArgs for Args {
    const NAME: &'static str = "mask";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        steps::mask(Mask {
            min: self.min,
            max: self.max,
        })
    }
}

// gb sort: sort the values of a file.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/sort/main.c.

use clap::builder::{PossibleValuesParser, TypedValueParser};
use gabbro_core::kernels::sort::Order;
use gabbro_core::pipeline::{steps, Step};
use gabbro_core::Result;

use crate::cli;
use crate::tools::ToolArgs;

/// Sort the values of a file
#[derive(clap::Parser)]
#[command(
    name = "sort",
    allow_negative_numbers = true,
    long_about = "The whole file sorts as one sequence and refills the same shape, which is what picking a \
                  threshold or a quantile wants. A NaN goes last in either order, after every number, with or \
                  without --no-absolute. Float or double data, and the output keeps the input's type; run dd \
                  first for anything else. The whole input is held in memory."
)]
pub struct Args {
    /// desc or asc
    #[arg(long, default_value = "desc",
          value_parser = PossibleValuesParser::new(Order::NAMES).try_map(|s| s.parse::<Order>()))]
    pub order: Order,
    /// keep the signed values; without it the magnitudes are sorted and written
    #[arg(id = "no-absolute", long = "no-absolute")]
    pub no_absolute: bool,
    #[command(flatten)]
    pub common: cli::Common,
}

/// The whole cube at once; the output keeps the input's type and shape.
impl ToolArgs for Args {
    const NAME: &'static str = "sort";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        Ok(steps::sort_step(self.order, !self.no_absolute))
    }
}

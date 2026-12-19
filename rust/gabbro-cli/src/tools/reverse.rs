// gb reverse: reverse one or more axes.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/reverse/main.c.

use gabbro_core::pipeline::{steps, Step};
use gabbro_core::Result;

use crate::cli;
use crate::tools::ToolArgs;

/// Reverse one or more axes
#[derive(clap::Parser)]
#[command(
    name = "reverse",
    allow_negative_numbers = true,
    long_about = "A flipped axis keeps its coordinates: d becomes -d and o moves to the far end, unless \
                  --no-opt leaves d and o alone. On a header table, the names key1=, key2=, ... follow their rows \
                  when axis 1 is flipped, whatever --no-opt says. Any element type. Axis 1 alone flips trace by \
                  trace; flipping any other axis holds the input in memory."
)]
pub struct Args {
    /// bitmask of axes to reverse: 1 is axis 1, 2 is axis 2, 3 is both, and so on [default: 1]
    #[arg(long)]
    pub which: Option<usize>,
    /// leave d and o alone, so the coordinates do not follow the flip
    #[arg(id = "no-opt", long = "no-opt")]
    pub no_opt: bool,
    #[command(flatten)]
    pub common: cli::Common,
}

/// Trace by trace when only axis 1 flips, else the whole cube; the output
/// keeps the input's type.
impl ToolArgs for Args {
    const NAME: &'static str = "reverse";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        Ok(steps::reverse(self.which.unwrap_or(1), !self.no_opt))
    }
}

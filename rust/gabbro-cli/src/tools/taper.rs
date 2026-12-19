// gb taper: taper the ends of chosen axes with a raised cosine or a ramp.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/taper/main.c.

use clap::builder::{PossibleValuesParser, TypedValueParser};
use gabbro_core::kernels::taper::Shape;
use gabbro_core::pipeline::{steps, Step};
use gabbro_core::Result;

use crate::cli;
use crate::tools::ToolArgs;

/// Taper the ends of chosen axes with a raised cosine or a ramp
#[derive(clap::Parser)]
#[command(
    name = "taper",
    allow_negative_numbers = true,
    long_about = "--len K=L multiplies the first and last L samples of axis K by a window that rises from the \
                  ends: with u = (i + 1)/(L + 1) for the sample i in from an end (0-based), the weight is \
                  sin^2(pi u / 2) for hann and u for linear, so the end sample is not zeroed and the taper \
                  reaches 1 just past it. It repeats for more axes (--len=1=10 --len=2=3), the weights \
                  multiplying where they overlap, as at a corner or in a taper longer than half its axis. \
                  --no-beg or --no-end tapers one end only. Float or double data; run dd first for anything \
                  else. The output keeps the input's type: a double input is tapered in double, and a float one \
                  rounded to float after each factor. The traces stream through a block at a time."
)]
pub struct Args {
    /// the shape of the taper
    #[arg(id = "type", long = "type", default_value = "hann",
          value_parser = PossibleValuesParser::new(Shape::NAMES).try_map(|s| s.parse::<Shape>()))]
    pub shape: Shape,
    /// leave the near end of every tapered axis alone
    #[arg(id = "no-beg", long = "no-beg")]
    pub no_beg: bool,
    /// leave the far end of every tapered axis alone
    #[arg(id = "no-end", long = "no-end")]
    pub no_end: bool,
    /// samples tapered at each end of an axis; 0 leaves the axis alone
    #[arg(long, value_name = "AXIS=L", value_parser = cli::axis_value::<i64>)]
    pub len: Vec<(usize, i64)>,
    #[command(flatten)]
    pub common: cli::Common,
}

/// Trace by trace, a block at a time; the output keeps the input's type.
impl ToolArgs for Args {
    const NAME: &'static str = "taper";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        let lens = cli::by_axis("len", &self.len)?;
        steps::taper(self.shape, lens, !self.no_beg, !self.no_end)
    }
}

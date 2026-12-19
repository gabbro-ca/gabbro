// gb noise: add random noise, or replace the data with it.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/noise/main.c.

use clap::builder::{PossibleValuesParser, TypedValueParser};
use gabbro_core::kernels::noise::{Kind, Noise};
use gabbro_core::pipeline::{steps, Step};
use gabbro_core::{bail, Result};

use crate::cli;
use crate::tools::ToolArgs;

/// Add random noise, or replace the data with it
#[derive(clap::Parser)]
#[command(
    name = "noise",
    allow_negative_numbers = true,
    long_about = "Deterministic by construction: runs repeat exactly, and reproducing an experiment needs only the \
                  seed. No --seed means --seed=0, every time, never the clock: two runs without a seed are \
                  identical, so give each realisation its own (--seed=1, --seed=2, ...). The generator is \
                  splitmix64, the 64-bit form of the splittable generator of Steele, Lea and Flood (2014), and \
                  the normal variates come from Marsaglia's polar method (Marsaglia and Bray, 1964). Float or \
                  double data; run dd first for anything else. The noise is drawn in double either way, and the \
                  output keeps the input's type: a double input takes the draws whole, a float one takes them \
                  narrowed to float, so one seed gives the same noise to both. The input streams block by block; \
                  nothing is held whole."
)]
pub struct Args {
    /// random seed; the same seed always makes the same noise, and with no --seed given it is 0 every run: two
    /// runs without a seed are identical, so give each realisation its own seed [default: 0]
    #[arg(long)]
    pub seed: Option<i32>,
    /// normal or uniform
    #[arg(long = "type", id = "type", value_name = "TYPE", default_value = "normal",
          value_parser = PossibleValuesParser::new(Kind::NAMES).try_map(|s| s.parse::<Kind>()))]
    pub kind: Kind,
    /// variance of the normal noise, in squared data units [default: 1]
    #[arg(long)]
    pub var: Option<f64>,
    /// half-width of the uniform noise, in data units [default: 1]
    #[arg(long)]
    pub range: Option<f64>,
    /// mean of the noise, in data units [default: 0]
    #[arg(long)]
    pub mean: Option<f64>,
    /// replace the data instead of adding to it
    #[arg(long)]
    pub rep: bool,
    #[command(flatten)]
    pub common: cli::Common,
}

/// Trace by trace, a block at a time, the generator carried across
/// blocks; the output keeps the input's type.
impl ToolArgs for Args {
    const NAME: &'static str = "noise";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        if self.kind == Kind::Normal && self.range.is_some() {
            bail!("--range belongs to --type=uniform");
        }
        if self.kind == Kind::Uniform && self.var.is_some() {
            bail!("--var belongs to --type=normal");
        }
        steps::noise(Noise {
            kind: self.kind,
            seed: i64::from(self.seed.unwrap_or(0)),
            var: self.var.unwrap_or(1.0),
            range: self.range.unwrap_or(1.0),
            mean: self.mean.unwrap_or(0.0),
            rep: self.rep,
        })
    }
}

// gb gain: programmed gain along axis 1: t-power, exponential, and
// amplitude power.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/gain/main.c.

use gabbro_core::kernels::gain::Gain;
use gabbro_core::pipeline::{steps, Step};
use gabbro_core::Result;

use crate::cli;
use crate::tools::ToolArgs;

/// Programmed gain along axis 1: t-power, exponential, and amplitude power
#[derive(clap::Parser)]
#[command(
    name = "gain",
    allow_negative_numbers = true,
    long_about = "Each sample is multiplied by t^tpow and exp(epow * t), with t the axis-1 coordinate o1 + i d1, \
                  and the result is then raised to gpow with its sign kept: out = sgn(v) |v|^gpow. --tpow=2 is \
                  the usual spherical-divergence correction, --gpow=0.5 compresses the loud and raises the quiet. \
                  Where t is zero or negative, a nonzero tpow gains the sample to zero rather than to inf or nan. \
                  A call with --tpow=0 --epow=0 --gpow=1 changes nothing and is refused, and so is an exponent \
                  that is nan or inf. The input streams through a block at a time, beside one trace's factors, \
                  so it may be larger than memory. Float or double data; run dd first for anything else. The \
                  arithmetic is double either way, and the output keeps the input's type: double in, double out."
)]
pub struct Args {
    /// multiply by t^tpow; samples at t <= 0 go to zero when tpow is nonzero [default: 0]
    #[arg(long)]
    pub tpow: Option<f64>,
    /// multiply by exp(epow * t) [default: 0]
    #[arg(long)]
    pub epow: Option<f64>,
    /// raise to this power with the sign kept: out = sgn(v) |v|^gpow; 0 stays 0 [default: 1]
    #[arg(long)]
    pub gpow: Option<f64>,
    #[command(flatten)]
    pub common: cli::Common,
}

/// Trace by trace, a block at a time; the output keeps the input's type.
impl ToolArgs for Args {
    const NAME: &'static str = "gain";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        let d = Gain::default();
        steps::gain(Gain {
            tpow: self.tpow.unwrap_or(d.tpow),
            epow: self.epow.unwrap_or(d.epow),
            gpow: self.gpow.unwrap_or(d.gpow),
        })
    }
}

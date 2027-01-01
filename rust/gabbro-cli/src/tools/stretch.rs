// gb stretch: resample axis 1 onto a stretched coordinate, and back.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/stretch/main.c.

use std::num::NonZeroUsize;

use clap::builder::{PossibleValuesParser, TypedValueParser};
use gabbro_core::kernels::stretch::{Rule, StretchArgs};
use gabbro_core::pipeline::{Step, steps};
use gabbro_core::{Positive, Result};

use crate::cli;
use crate::tools::ToolArgs;

/// Resample axis 1 onto a stretched coordinate, s = t^p or log t, and back
#[derive(clap::Parser)]
#[command(
    name = "stretch",
    allow_negative_numbers = true,
    long_about = "Each trace is resampled by linear interpolation onto a regular grid of s = t^power (--rule=pow, \
                  power 2 by default) or s = log t (--rule=log), from the mapped first sample to the mapped \
                  last in --n1 samples (the input's count by default); the origin and interval are snapped to \
                  15 significant digits. Axis 1 is labelled t^power or log(t) and loses its unit. The forward \
                  records the rule, the power, and the axis it replaced as stretch_ keys, and --inv reads them \
                  to restore that grid as typed; given again they must agree, and a file with no stretch_ keys \
                  needs --n1 for the count to restore. A log stretch needs an axis that starts after zero, a \
                  power one an axis at or after zero. A one-sample trace lies at one point, so it stretches to one \
                  sample, itself, at the mapped point, with the mapped width of its own d1 as the interval, and \
                  back the same way; more samples than one over one point have no interval and are refused, as \
                  is --n1=1 for a longer trace, since one sample cannot hold both ends of the stretched axis. \
                  Float or double data; run dd first for anything else. The \
                  interpolation is double, and the output keeps the input's type. The traces stream through a \
                  block at a time."
)]
pub struct Args {
    /// pow (s = t^power) or log (s = log t) [default: pow]
    #[arg(long, value_parser = PossibleValuesParser::new(Rule::NAMES).try_map(|s| s.parse::<Rule>()))]
    pub rule: Option<Rule>,
    /// the exponent of --rule=pow; must be positive [default: 2]
    #[arg(long, value_parser = cli::positive)]
    pub power: Option<Positive>,
    /// forward: output samples across the stretched axis; inverse: the count to restore when the header does
    /// not say [default: the input's n1]
    #[arg(long, value_parser = cli::count)]
    pub n1: Option<NonZeroUsize>,
    /// inverse: back from the stretched coordinate to the recorded grid
    #[arg(long)]
    pub inv: bool,
    #[command(flatten)]
    pub common: cli::Common,
}

/// Trace by trace, a block at a time; the output keeps the input's type.
impl ToolArgs for Args {
    const NAME: &'static str = "stretch";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        steps::stretch(StretchArgs {
            rule: self.rule,
            power: self.power,
            n1: self.n1,
            inverse: self.inv,
        })
    }
}

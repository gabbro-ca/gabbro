// gb stack: collapse an axis to one sample.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/stack/main.c.

use clap::builder::{PossibleValuesParser, TypedValueParser};
use gabbro_core::kernels::stack::{Op, Stack};
use gabbro_core::pipeline::{steps, Step};
use gabbro_core::Result;

use crate::cli;
use crate::tools::ToolArgs;

/// Collapse an axis to one sample
#[derive(clap::Parser)]
#[command(
    name = "stack",
    allow_negative_numbers = true,
    long_about = "The axis stays in the header with one sample on it. The row names key1=, key2=, ... of a \
                  header table name the rows of axis 1, so a stack along axis 1 drops them, and a stack along \
                  another axis keeps them. Arithmetic runs in double. Float or double data, and the output keeps \
                  the input's type; run dd first for anything else. The traces stream through in order and only \
                  the places below the stacked axis are held, except under --op=median, which holds every sample \
                  along the axis there, in the input's type; an even count takes the mean of the middle two, \
                  and a nan among them gives nan, as the mean would. min and max give nan too when any sample \
                  along the axis is nan. argmax and argmin give the coordinate along the axis (o plus the index \
                  times d) of the largest or least value, the first of equal ones, and nan as max and min do.\n\n\
                  --count=live takes, for mean, rms and median, only the samples that are not exactly zero, and \
                  divides by their number, the fold at that sample, so a dead trace or a muted stretch does not \
                  pull the stack toward zero; a sample with no live input is written as 0. It is refused with \
                  the other ops, which divide by nothing."
)]
pub struct Args {
    /// axis to collapse [default: 2]
    #[arg(long)]
    pub axis: Option<usize>,
    /// mean, sum, rms, min, max, prod, median, or argmax and argmin: the coordinate along the axis of the
    /// largest or least value, the first of equal ones [default: mean]
    #[arg(long, value_parser = PossibleValuesParser::new(Op::NAMES).try_map(|s| s.parse::<Op>()))]
    pub op: Option<Op>,
    /// which samples mean, rms, and median take: all, or live, the samples that are not exactly zero,
    /// dividing by the fold at each sample [default: all]
    #[arg(long, value_enum)]
    pub count: Option<Count>,
    #[command(flatten)]
    pub common: cli::Common,
}

/// Which samples `--count` takes.
#[derive(clap::ValueEnum, Debug, Clone, Copy, PartialEq, Eq)]
pub enum Count {
    /// every sample
    All,
    /// the samples that are not exactly zero
    Live,
}

/// The traces stream through in order; the output keeps the input's type.
impl ToolArgs for Args {
    const NAME: &'static str = "stack";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        let op = self.op.unwrap_or(Op::Mean);
        let live = self.count == Some(Count::Live);
        steps::stack(Stack { op, live }, self.axis.unwrap_or(2))
    }
}

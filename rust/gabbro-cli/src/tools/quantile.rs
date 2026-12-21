// gb quantile: percentiles of the whole input, one value per request.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/quantile/main.c.

use std::path::Path;

use clap::ArgMatches;
use gabbro_core::io::Reader;
use gabbro_core::kernels::quantile::{Notes, Quantile};
use gabbro_core::pipeline::{self, steps, Pipeline, Step};
use gabbro_core::Result;

use crate::cli;
use crate::tools::ToolArgs;

/// Percentiles of the whole input, one value per request
#[derive(clap::Parser)]
#[command(
    name = "quantile",
    allow_negative_numbers = true,
    long_about = "The whole input, every axis flattened, is sorted and read at the requested percentiles: --pct \
                  is a comma list from 0 to 100, and the value between two order statistics is linearly \
                  interpolated, as numpy.percentile does by default. --abs takes the percentiles of |x| instead, \
                  which is how a clip for the loudest one percent is found. The output is one value per \
                  requested percentile on a bare index axis, in the input's type; a double input is held, sorted \
                  and interpolated in double, in numpy's form, so a run of tied values gives the tied value \
                  exactly. A value that is nan or inf is not an order statistic: every such value is left out \
                  before the sort, how many is said on stderr, and the percentiles are those of the finite \
                  values. A percentile outside 0 to 100 (nan included) is refused, and so is an input with no \
                  finite value. The whole input is held in memory, in its own type. Float or double data; run dd \
                  first for anything else."
)]
pub struct Args {
    /// percentiles to read, comma-separated, each from 0 to 100 [default: 50]
    #[arg(long)]
    pub pct: Option<String>,
    /// take the percentiles of |x| instead of x
    #[arg(long)]
    pub abs: bool,
    #[command(flatten)]
    pub common: cli::Common,
}

impl Args {
    fn quantile(&self) -> Result<Quantile> {
        Quantile::parse(self.pct.as_deref().unwrap_or("50"), self.abs)
    }
}

/// Run `step` as `tool` from this call's input to its output, as a
/// pipeline of one, and say under the tool's name what the step notes:
/// what it notes as it starts (on the input's header) before the output
/// exists, and what it notes on the data once it has run, refused or not.
/// `sides` are the files the step reads beside its input, which the
/// output may not overwrite.
pub(crate) fn run_noted(
    tool: &str,
    m: &ArgMatches,
    common: &cli::Common,
    step: Step,
    notes: &Notes,
    sides: &[Option<&Path>],
) -> Result<()> {
    let say = || {
        for line in notes.take() {
            eprintln!("{tool}: {line}");
        }
    };
    let (inputs, output) = common.files(1)?;
    let mut inp = Reader::open(inputs[0].as_deref())?;
    for note in inp.notes() {
        eprintln!("{tool}: {note}");
    }
    let mut p = Pipeline::new();
    p.push(tool, step, cli::stamp(tool, m, &inputs));
    let plan = p.plan(&inp.meta(), inp.dtype());
    say();
    let plan = plan?;
    let mut files = inp.files();
    files.extend(cli::side_files(sides));
    let mut out = common.writer(output.as_deref(), plan.meta(), plan.dtype(), &files)?;
    if let Some(note) = out.note() {
        eprintln!("{tool}: {note}");
    }
    let done = pipeline::run_files(plan, &mut inp, &mut out);
    say();
    done?;
    out.finish()
}

/// The whole input at once, sorted in place; the values left out are
/// said once it has run.
impl ToolArgs for Args {
    const NAME: &'static str = "quantile";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        Ok(steps::quantile(self.quantile()?, Notes::default()))
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        let notes = Notes::default();
        run_noted(Self::NAME, m, &self.common, steps::quantile(self.quantile()?, notes.clone()), &notes, &[])
    }
}

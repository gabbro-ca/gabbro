// gb spray: replicate data along a new axis.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/spray/main.c.

use std::num::NonZeroUsize;

use clap::ArgMatches;
use gabbro_core::io::Reader;
use gabbro_core::kernels::spray::Spray;
use gabbro_core::pipeline::{self, Pipeline, Step, steps};
use gabbro_core::{Axis, Result, bail};

use crate::cli;
use crate::tools::ToolArgs;

/// Replicate data along a new axis
#[derive(clap::Parser)]
#[command(
    name = "spray",
    allow_negative_numbers = true,
    long_about = "Every value is copied --n times along a new axis, placed at --axis: the axes from there up \
                  move up by one, and epoch<i>, coord<i>, and the axis coord_<name>_axis names move with them; \
                  one naming an axis past the last moves up too, so it names no axis of the output either. \
                  Along axis 1 the rows of a header table move to axis 2, each repeated n times, so their names \
                  key1=, key2=, ... are dropped, and one line on stderr says so. Any element type; the samples \
                  below the new axis are held until the last of them is read, then written n times, so a new \
                  last axis holds the whole input."
)]
pub struct Args {
    /// where the new axis goes; the ones above shift up [default: 2]
    #[arg(long)]
    pub axis: Option<usize>,
    /// length of the new axis, required
    #[arg(long, value_parser = cli::count)]
    pub n: Option<NonZeroUsize>,
    /// sampling interval of the new axis [default: 1]
    #[arg(long)]
    pub d: Option<f64>,
    /// origin of the new axis [default: 0]
    #[arg(id = "origin", long = "o", value_name = "O")]
    pub o: Option<f64>,
    /// label of the new axis
    #[arg(long)]
    pub label: Option<String>,
    /// unit of the new axis
    #[arg(long)]
    pub unit: Option<String>,
    #[command(flatten)]
    pub common: cli::Common,
}

impl Args {
    fn spray(&self) -> Result<Spray> {
        let Some(n) = self.n else {
            bail!("--n must be a positive count")
        };
        let new = Axis {
            n: n.get(),
            d: self.d.unwrap_or(1.0),
            o: self.o.unwrap_or(0.0),
            label: self.label.clone(),
            unit: self.unit.clone(),
        };
        Ok(Spray {
            axis: self.axis.unwrap_or(2),
            new,
        })
    }
}

/// A pipeline of one step, as every tool, but run here so that the one
/// line about a header table's row names is said once the input's
/// header is read.
impl ToolArgs for Args {
    const NAME: &'static str = "spray";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        Ok(steps::spray(self.spray()?))
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        let s = self.spray()?;
        let (inputs, output) = self.common.files(1)?;
        let mut inp = Reader::open(inputs[0].as_deref())?;
        for note in inp.notes() {
            eprintln!("spray: {note}");
        }
        let mut p = Pipeline::new();
        p.push(
            Self::NAME,
            steps::spray(s.clone()),
            cli::stamp(Self::NAME, m, &inputs),
        );
        let plan = p.plan(&inp.meta(), inp.dtype())?;
        let mut out =
            self.common
                .writer(output.as_deref(), plan.meta(), plan.dtype(), &inp.files())?;
        if let Some(note) = out.note() {
            eprintln!("spray: {note}");
        }
        if s.drops_rows(&inp.meta()) {
            eprintln!(
                "spray: --axis=1 moves the rows of the header table to axis 2, so their names key1=, key2=, ... are dropped"
            );
        }
        pipeline::run_files(plan, &mut inp, &mut out)?;
        out.finish()
    }
}

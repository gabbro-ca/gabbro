// gb histogram: count every value of the input into bins.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/histogram/main.c.

use std::num::NonZeroUsize;

use clap::ArgMatches;
use gabbro_core::io::{Reader, Sink, Source};
use gabbro_core::kernels::histogram::Histogram;
use gabbro_core::kernels::quantile::Notes;
use gabbro_core::pipeline::{Step, steps};
use gabbro_core::{Dtype, Result};

use crate::cli;
use crate::tools::ToolArgs;

/// Count every value of the input into bins
#[derive(clap::Parser)]
#[command(
    name = "histogram",
    allow_negative_numbers = true,
    long_about = "The whole input, every axis flattened, is counted into --n1 bins of equal width across \
                  [--min, --max], which default to the data's own extremes. The bins follow numpy.histogram: \
                  each spans [edge, next edge) and the last is closed, so the maximum is counted in the top \
                  bin. With an explicit range, values outside it are dropped from the count, and stderr says \
                  how many. The output is one axis of --n1 int counts whose coordinates are the bin centres. A \
                  nan value is dropped from the count, and how many is said on stderr; an input of nothing but \
                  nan is refused. A range with min at or above max is refused, and so is a nan or inf --min or \
                  --max, a range too wide for its width to be finite, and a constant input with no explicit \
                  range. The whole input is held in memory, in its own type. Float or double data; run dd \
                  first for anything else. A double input is binned at its own precision, and its bin centres \
                  are written at full double precision; a float input's to fifteen significant figures. As a \
                  step of gb chain, which has to know the output's header before the data arrives, the bins \
                  need --min and --max."
)]
pub struct Args {
    /// how many bins [default: 101]
    #[arg(long, value_parser = cli::count)]
    pub n1: Option<NonZeroUsize>,
    /// left edge of the first bin, in data units; values below it are dropped [default: the data's minimum]
    #[arg(long)]
    pub min: Option<f64>,
    /// right edge of the last bin, in data units, which is closed; values above it are dropped [default: the
    /// data's maximum]
    #[arg(long)]
    pub max: Option<f64>,
    #[command(flatten)]
    pub common: cli::Common,
}

impl Args {
    fn histogram(&self) -> Histogram {
        Histogram {
            nbin: self.n1.unwrap_or(NonZeroUsize::new(101).unwrap()),
            min: self.min,
            max: self.max,
        }
    }
}

/// The whole input is read before the output exists, since the bins
/// span the data's own extremes unless told; the values dropped are said
/// once counted.
impl ToolArgs for Args {
    const NAME: &'static str = "histogram";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        Ok(steps::histogram(self.histogram(), Notes::default()))
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        let h = self.histogram();
        let (inputs, output) = self.common.files(1)?;
        // the counts are int whatever the input holds, so what the output's
        // options cannot give is refused before the input opens
        self.common.check_output(output.as_deref(), Dtype::I32)?;
        let mut inp = Reader::open(inputs[0].as_deref())?;
        for note in inp.notes() {
            eprintln!("histogram: {note}");
        }
        let notes = Notes::default();
        let (meta, dtype) = (inp.meta(), inp.dtype());
        let counted = steps::histogram_of(&h, &meta, dtype, &mut inp, &notes);
        for line in notes.take() {
            eprintln!("histogram: {line}");
        }
        let (mut meta, counts) = counted?;
        inp.end()?;
        meta.history.push(cli::stamp(Self::NAME, m, &inputs));
        let mut out = self
            .common
            .writer(output.as_deref(), &meta, Dtype::I32, &inp.files())?;
        if let Some(note) = out.note() {
            eprintln!("histogram: {note}");
        }
        out.start(&meta, Dtype::I32)?;
        out.write_block(counts)?;
        out.finish()
    }
}

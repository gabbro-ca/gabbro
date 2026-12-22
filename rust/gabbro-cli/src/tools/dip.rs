// gb dip: the local slope of a panel, by plane-wave destruction.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/dip/main.c.

use std::num::NonZeroUsize;

use clap::ArgMatches;
use gabbro_core::io::{Block, Reader, Sink, Source};
use gabbro_core::kernels::dip::nonfinite_note;
use gabbro_core::pipeline::{steps, Run, Started, Step};
use gabbro_core::{bail, Dtype, Result};

use crate::cli;
use crate::tools::ToolArgs;

/// The local slope of every sample, in time samples per trace
#[derive(clap::Parser)]
#[command(
    name = "dip",
    allow_negative_numbers = true,
    long_about = "Each panel of axes 1 and 2 gets the slope at every sample with which trace j, shifted, best \
                  predicts trace j+1: --niter Gauss-Newton passes from --p0 on the residual of the three-point \
                  plane-wave destructor (the read pwd shares), each step the ratio of box sums of half-widths \
                  --rect1 - 1 along axis 1 and --rect2 - 1 across traces, held within one sample per pass and \
                  to |p| <= --pmax, the field then averaged over a triangle of the same half-widths. A residual \
                  that reads a sample that is not finite is left out of the update, and said once; so is one \
                  whose taps fall off the trace, unless its box holds no other. The last trace takes the slope \
                  of the one before. Float or double data; run dd first for anything else. The sums and the \
                  slope field are double through every pass, and the output keeps the input's type. The whole input is held in memory, and its slope field \
                  beside it."
)]
pub struct Args {
    /// smoothing half-width plus one on the time axis, of the update's box and the slope's triangle
    /// [default: 5]
    #[arg(long, value_parser = cli::count)]
    pub rect1: Option<NonZeroUsize>,
    /// smoothing half-width plus one across traces, of the update's box and the slope's triangle [default: 1]
    #[arg(long, value_parser = cli::count)]
    pub rect2: Option<NonZeroUsize>,
    /// Gauss-Newton passes [default: 5]
    #[arg(long, value_parser = cli::count)]
    pub niter: Option<NonZeroUsize>,
    /// starting slope, in time samples per trace; past n1-1 it is refused [default: 0]
    #[arg(long)]
    pub p0: Option<f64>,
    /// the estimate is clipped to |p| <= pmax, in time samples per trace, and never past n1-1; must be positive
    /// [default: 2]
    #[arg(long)]
    pub pmax: Option<f64>,
    #[command(flatten)]
    pub common: cli::Common,
}

/// --rect1 and --niter when not given.
const FIVE: NonZeroUsize = NonZeroUsize::new(5).unwrap();

/// The whole input at once, as the C tool holds it; gb dip says how many
/// input samples are not finite before it writes.
impl ToolArgs for Args {
    const NAME: &'static str = "dip";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        steps::dip(
            self.rect1.unwrap_or(FIVE),
            self.rect2.unwrap_or(NonZeroUsize::MIN),
            self.niter.unwrap_or(FIVE),
            self.p0.unwrap_or(0.0),
            self.pmax.unwrap_or(2.0),
        )
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        let step = self.step()?;
        let (inputs, output) = self.common.files(1)?;
        let mut inp = Reader::open(inputs[0].as_deref())?;
        for note in inp.notes() {
            eprintln!("dip: {note}");
        }
        let (meta, dtype) = (inp.meta(), inp.dtype());
        let Started { meta: mut out_meta, dtype: out_type, run } = step.start(&meta, dtype)?;
        let Run::Whole(run) = run else { bail!("dip runs on the whole input") };
        let n = meta.counts().iter().product::<usize>();
        let mut b = match dtype {
            Dtype::F32 => Block::F32(vec![0.0; n]),
            _ => Block::F64(vec![0.0; n]),
        };
        inp.read(b.bytes_mut())?;
        let files = inp.files();
        inp.end()?;
        let n1 = meta.axes[0].n;
        let note = match &b {
            Block::F32(v) => nonfinite_note(v, n1),
            Block::F64(v) => nonfinite_note(v, n1),
            _ => None,
        };
        if let Some(note) = note {
            eprintln!("dip: {note}");
        }
        let field = run.run(b)?;
        out_meta.history.push(cli::stamp(Self::NAME, m, &inputs));
        let mut out = self.common.writer(output.as_deref(), &out_meta, out_type, &files)?;
        if let Some(note) = out.note() {
            eprintln!("dip: {note}");
        }
        out.start(&out_meta, out_type)?;
        out.write_block(field)?;
        out.finish()
    }
}

// gb scale: multiply by a constant, or normalize blockwise.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/scale/main.c.

use std::num::NonZeroUsize;

use clap::ArgMatches;
use gabbro_core::io::{Block, Reader, Sink, Source};
use gabbro_core::kernels::scale::Scale;
use gabbro_core::pipeline::steps::{self, ScaleRun};
use gabbro_core::pipeline::Step;
use gabbro_core::{bail, Result};

use crate::cli;
use crate::tools::ToolArgs;

/// Bytes of input a normalization holds at once, whole blocks of it
/// (one block when a block alone is larger).
const HOLD_BYTES: usize = 64 << 20;

/// Multiply by a constant, or normalize blockwise
#[derive(clap::Parser)]
#[command(
    name = "scale",
    allow_negative_numbers = true,
    long_about = "One or the other: a constant and a normalization together are refused, and so are --dscale and \
                  --rscale together, which name one parameter. An all-zero block stays zero. Float or double \
                  data; run dd first for anything else. The output keeps the input's type, and a double input is \
                  scaled or normalized in double. A constant streams block by block; a normalization holds a few \
                  blocks at a time, never the whole input."
)]
pub struct Args {
    /// multiply every value by this [default: 1]
    #[arg(long)]
    pub dscale: Option<f64>,
    /// same as dscale, in the older spelling [default: 1]
    #[arg(long)]
    pub rscale: Option<f64>,
    /// normalize instead of scaling: the input is cut into blocks, each spanning axes 1 through axis, and every
    /// block is divided by its own largest magnitude (--axis=1 normalizes each trace, --axis=2 each panel); 0
    /// normalizes nothing [default: 0]
    #[arg(long)]
    pub axis: Option<usize>,
    #[command(flatten)]
    pub common: cli::Common,
}

impl Args {
    /// What the options ask for, or the refusal of two that do not mix.
    fn op(&self) -> Result<Scale> {
        if self.dscale.is_some() && self.rscale.is_some() {
            bail!("--dscale and --rscale name one parameter; give one");
        }
        let factor = self.dscale.or(self.rscale);
        match NonZeroUsize::new(self.axis.unwrap_or(0)) {
            Some(_) if factor.is_some() => bail!("a constant and a normalization together; pick one"),
            Some(axis) => Ok(Scale::Normalize(axis)),
            None => Ok(Scale::Factor(factor.unwrap_or(1.0))),
        }
    }
}

/// A constant, or a normalization of each trace, streams trace by trace;
/// a normalization of blocks of several traces reads a few whole blocks
/// at a time. The output keeps the input's type.
impl ToolArgs for Args {
    const NAME: &'static str = "scale";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        Ok(steps::scale(self.op()?))
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        let op = self.op()?;
        let axis = match op {
            Scale::Normalize(axis) if axis.get() > 1 => axis,
            _ => return cli::run_step(Self::NAME, m, &self.common, None, steps::scale(op)),
        };

        let (inputs, output) = self.common.files(1)?;
        let mut inp = Reader::open(inputs[0].as_deref())?;
        for note in inp.notes() {
            eprintln!("scale: {note}");
        }
        let (meta, dtype) = (inp.meta(), inp.dtype());
        // every refusal the step makes, before the output exists
        let mut out_meta = steps::scale(op).start(&meta, dtype)?.meta;
        let block = steps::scale_block(&meta, axis);
        let nblocks = meta.counts().iter().product::<usize>() / block;
        let per = (HOLD_BYTES / (block * dtype.size())).clamp(1, nblocks.max(1));

        out_meta.history.push(cli::stamp(Self::NAME, m, &inputs));
        let mut out = self.common.writer(output.as_deref(), &out_meta, dtype, &inp.files())?;
        if let Some(note) = out.note() {
            eprintln!("scale: {note}");
        }
        out.start(&out_meta, dtype)?;
        let mut buf = vec![0u8; per * block * dtype.size()];
        for done in (0..nblocks).step_by(per) {
            let bytes = &mut buf[..per.min(nblocks - done) * block * dtype.size()];
            inp.read(bytes)?;
            out.write_block(Block::decode(dtype, bytes).apply_real("scale", &ScaleRun::Normalize(block))?)?;
        }
        inp.end()?;
        out.finish()
    }
}

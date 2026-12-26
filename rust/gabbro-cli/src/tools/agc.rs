// gb agc: automatic gain control, each sample over the rms of its box.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/agc/main.c.

use std::num::NonZeroUsize;

use clap::ArgMatches;
use gabbro_core::io::{Block, Reader, Sink, Source};
use gabbro_core::pipeline::{Step, steps};
use gabbro_core::{Dtype, Result};

use crate::cli;
use crate::tools::ToolArgs;

/// Automatic gain control: each sample over the rms of a box around it
#[derive(clap::Parser)]
#[command(
    name = "agc",
    allow_negative_numbers = true,
    long_about = "Every sample is multiplied by --level over the rms of the samples in a box around it: within \
                  r-1 samples on each axis given --rect K=r, the box clipped at the ends of the axis, so an edge \
                  sample's rms is over the samples there are. A box of only zeros gives zero. At least one \
                  --rect must be 2 or more, and none may make a box wider than its axis. The sums are double \
                  whatever the input. Float or double data; run dd first for anything else. The output keeps the \
                  input's type. With a box on axis 1 alone the traces stream through a block at a time; with \
                  one on a slower axis the input streams a slab (the axes below it) at a time, 3r slabs held."
)]
pub struct Args {
    /// the rms the output is scaled to, in data units [default: 1]
    #[arg(long)]
    pub level: Option<f64>,
    /// window half-width plus one on an axis, in samples; 1 (the default) leaves the axis out
    #[arg(long, value_name = "AXIS=R", value_parser = cli::axis_count)]
    pub rect: Vec<(usize, NonZeroUsize)>,
    #[command(flatten)]
    pub common: cli::Common,
}

impl Args {
    fn rect(&self) -> Result<Vec<Option<NonZeroUsize>>> {
        cli::by_axis("rect", &self.rect)
    }
}

/// With a box on axis 1 alone, trace by trace a block at a time. With one
/// on a slower axis the step (for a chain) needs the whole cube, and gb
/// agc itself streams a slab at a time, as the C tool does.
impl ToolArgs for Args {
    const NAME: &'static str = "agc";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        Ok(steps::agc(self.rect()?, self.level.unwrap_or(1.0)))
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        let rect = self.rect()?;
        if rect.iter().skip(1).all(|r| r.is_none_or(|r| r.get() == 1)) {
            return cli::run_step(Self::NAME, m, &self.common, None, self.step()?);
        }
        let (inputs, output) = self.common.files(1)?;
        let mut inp = Reader::open(inputs[0].as_deref())?;
        for note in inp.notes() {
            eprintln!("agc: {note}");
        }
        let (meta, dtype) = (inp.meta(), inp.dtype());
        let agc = steps::agc_kernel(&rect, self.level.unwrap_or(1.0), &meta, dtype)?;
        let Some(agc) = agc.filter(|a| !a.along_1()) else {
            // the box on axis 1 after all (a --rect of 1 on a slower axis),
            // or an input of no samples: the step streams it
            return cli::run_step_on(Self::NAME, m, &self.common, None, self.step()?, inp);
        };
        let mut out_meta = meta.clone();
        out_meta.history.push(cli::stamp(Self::NAME, m, &inputs));
        let mut out = self
            .common
            .writer(output.as_deref(), &out_meta, dtype, &inp.files())?;
        if let Some(note) = out.note() {
            eprintln!("agc: {note}");
        }
        out.start(&out_meta, dtype)?;
        let mut buf = Block::decode(dtype, &vec![0u8; agc.slab() * dtype.size()]);
        agc.slide(
            dtype,
            |x| {
                inp.read(buf.bytes_mut())?;
                match &buf {
                    Block::F32(v) => x.iter_mut().zip(v).for_each(|(a, &b)| *a = b as f64),
                    Block::F64(v) => x.copy_from_slice(v),
                    _ => unreachable!("agc_kernel takes float or double alone"),
                }
                Ok(())
            },
            |x| match dtype {
                Dtype::F32 => out.write_block(Block::F32(x.iter().map(|&a| a as f32).collect())),
                _ => out.write_block(Block::F64(x.to_vec())),
            },
        )?;
        inp.end()?;
        out.finish()
    }
}

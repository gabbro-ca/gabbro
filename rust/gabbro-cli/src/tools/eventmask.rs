// gb eventmask: each window's loudest stretch of time multiplied away.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/eventmask/main.c.

use clap::ArgMatches;
use gabbro_core::kernels::eventmask::EventMask;
use gabbro_core::pipeline::steps::{self, MaskOut};
use gabbro_core::pipeline::{Step, side};
use gabbro_core::{Dtype, Meta, Result, bail};
use std::num::NonZeroUsize;
use std::path::PathBuf;

use crate::cli;
use crate::tools::ToolArgs;

/// Mask each window's loudest stretch of time, from the stack of its envelopes
#[derive(clap::Parser)]
#[command(
    name = "eventmask",
    allow_negative_numbers = true,
    long_about = "Step 1 of the ambient QC chain (docs/specs/qc-chain-v1.md). The input is a windowed volume: \
                  axis 1 time, axis 2 receivers, and every index of the axes beyond one window. Per window, the \
                  envelope of every trace (as envelope computes it) is stacked into one mean trace, the stack's \
                  own rms is subtracted and the negative part dropped, the first and last --len samples are \
                  tapered by the raised cosine taper uses, and --rect box-smooths it (1 leaves it alone). The --pct \
                  percent of the window's samples with the largest excess are multiplied by zero, the --ramp \
                  percent below them by a cosine falling from one to zero, and the rest by one; the two levels \
                  are percentiles of the excess, linearly interpolated as quantile does. The same mask multiplies \
                  every trace of the window, and --maskout writes the masks, one trace a window, once the output \
                  is done. A quiet window loses its loudest --pct percent like any other, as the published method \
                  does.\n\n\
                  A window shorter than twice --len, or than the box, is refused, and so is an input whose axis 2 \
                  is labeled Window, as segment writes it, since its windows lie where the receivers belong; \
                  transp --plane=23 puts them last. A few windows are held at a time. Float or double data, \
                  worked in double, and the output keeps the input's type; a float window's mask is narrowed to \
                  float before it multiplies, and --maskout is written in the input's type."
)]
pub struct Args {
    /// percent of each window's samples, the loudest, multiplied by zero
    #[arg(long, default_value_t = 20.0)]
    pub pct: f64,
    /// percent below them ramped from one down to zero
    #[arg(long, default_value_t = 10.0)]
    pub ramp: f64,
    /// samples tapered at each end of the stacked excess
    #[arg(long, default_value_t = 150)]
    pub len: usize,
    /// half-width plus one of the box smoothing the excess; 1 leaves it alone
    #[arg(long, default_value = "1", value_parser = cli::count)]
    pub rect: NonZeroUsize,
    /// write the masks here, one trace a window
    #[arg(long)]
    pub maskout: Option<PathBuf>,
    #[command(flatten)]
    pub common: cli::Common,
}

impl Args {
    fn op(&self) -> EventMask {
        EventMask {
            pct: self.pct,
            ramp: self.ramp,
            len: self.len,
            rect: self.rect,
        }
    }
}

impl ToolArgs for Args {
    const NAME: &'static str = "eventmask";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    /// The step alone, as a chain or python runs it, has nowhere to write
    /// the masks to.
    fn step(&self) -> Result<Step> {
        if self.maskout.is_some() {
            bail!("--maskout is written by gb eventmask itself, not by a step of a chain");
        }
        steps::eventmask(self.op(), None)
    }

    /// --maskout is made as the run starts, so a name that can't be
    /// written is refused before the output is, and finished after the
    /// output; a run that fails leaves neither.
    fn run(&self, m: &ArgMatches) -> Result<()> {
        let Some(path) = self.maskout.clone() else {
            return cli::run_step(
                Self::NAME,
                m,
                &self.common,
                None,
                steps::eventmask(self.op(), None)?,
            );
        };
        cli::side_outputs(&self.common, &[], &[("maskout", Some(&path))])?;
        let (inputs, _) = self.common.files(1)?;
        let stamp = cli::stamp(Self::NAME, m, &inputs);
        let files: Vec<PathBuf> = inputs.into_iter().flatten().collect();
        let layout = self.common.layout();
        let form = self.common.form();
        let at = path.clone();
        // as every side output: a store or an arrow stream takes neither
        // the datapath nor the form the call gives its RSF output
        let masks = MaskOut::new(move |meta: &Meta, dtype: Dtype| {
            let meta = Meta {
                history: vec![stamp.clone()],
                ..meta.clone()
            };
            side::writer(&at, &meta, dtype, layout.clone(), form, &files)
        });
        cli::run_step(
            Self::NAME,
            m,
            &self.common,
            None,
            steps::eventmask(self.op(), Some(masks.clone()))?,
        )?;
        let Some(file) = masks.take() else {
            return Ok(());
        };
        let note = file.note().map(str::to_string);
        file.finish()?;
        if let Some(note) = note {
            eprintln!("{}: {note}", Self::NAME);
        }
        Ok(())
    }
}

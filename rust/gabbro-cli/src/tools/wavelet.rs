// gb wavelet: generate a Ricker or Ormsby wavelet trace.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/wavelet/main.c.

use std::num::NonZeroUsize;

use clap::ArgMatches;
use clap::builder::{PossibleValuesParser, TypedValueParser};
use gabbro_core::io::{Block, Sink};
use gabbro_core::kernels::wavelet::{Kind, Wavelet};
use gabbro_core::pipeline::Step;
use gabbro_core::{Dtype, Positive, Result, bail};

use crate::cli;
use crate::tools::ToolArgs;

/// Generate a Ricker or Ormsby wavelet trace
#[derive(clap::Parser)]
#[command(
    name = "wavelet",
    allow_negative_numbers = true,
    long_about = "One float trace of --n1 samples at --d1 from --o1, holding a wavelet whose peak of --mag is at \
                  --t0 (the middle of the axis unless said). --type=ricker is (1 - 2 a) exp(-a) with a = (pi \
                  freq (t-t0))^2 and --freq the peak frequency; --type=ormsby is the sinc^2 trapezoid of the four \
                  corner frequencies --f=f1,f2,f3,f4, scaled so the peak is --mag. The frequencies must fit the \
                  trace: --freq (or f4) at or past the Nyquist 1/(2 d1) is refused, as is an --f list that is not \
                  strictly ascending from zero or more. Each sample is computed in double and written as float; \
                  the trace is built in memory and written whole."
)]
pub struct Args {
    /// samples in the trace; must be given
    #[arg(long, value_parser = cli::count)]
    pub n1: Option<NonZeroUsize>,
    /// sampling interval in seconds [default: 0.004]
    #[arg(long, value_parser = cli::positive)]
    pub d1: Option<Positive>,
    /// origin of the time axis, in seconds [default: 0]
    #[arg(long)]
    pub o1: Option<f64>,
    /// where the peak is, in seconds [default: the middle of the axis]
    #[arg(long)]
    pub t0: Option<f64>,
    /// ricker or ormsby [default: ricker]
    #[arg(long = "type", id = "type",
          value_parser = PossibleValuesParser::new(Kind::NAMES).try_map(|s| s.parse::<Kind>()))]
    pub kind: Option<Kind>,
    /// ricker peak frequency in Hz; must be below the Nyquist 1/(2 d1) [default: 25]
    #[arg(long, value_parser = cli::positive)]
    pub freq: Option<Positive>,
    /// ormsby corner frequencies f1,f2,f3,f4, comma-separated, strictly ascending, f4 below Nyquist
    #[arg(long, value_name = "F1,F2,F3,F4")]
    pub f: Option<String>,
    /// the peak amplitude [default: 1]
    #[arg(long)]
    pub mag: Option<f64>,
    #[command(flatten)]
    pub common: cli::Common,
}

/// The trace in memory, written whole; no input is read.
impl ToolArgs for Args {
    const NAME: &'static str = "wavelet";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        bail!("wavelet makes a trace from nothing and reads no input, so it is no step of a chain")
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        let w = Wavelet {
            kind: self.kind,
            n1: self.n1,
            d1: self.d1,
            o1: self.o1,
            t0: self.t0,
            mag: self.mag,
            freq: self.freq,
            f: self.f.clone(),
        };
        let plan = w.plan()?;
        let data = plan.samples();
        let (_, output) = self.common.files(0)?;
        let mut meta = plan.meta();
        meta.history.push(cli::stamp(Self::NAME, m, &[]));
        let mut out = self
            .common
            .writer(output.as_deref(), &meta, Dtype::F32, &[])?;
        if let Some(note) = out.note() {
            eprintln!("wavelet: {note}");
        }
        out.start(&meta, Dtype::F32)?;
        out.write_block(Block::F32(data))?;
        out.finish()
    }
}

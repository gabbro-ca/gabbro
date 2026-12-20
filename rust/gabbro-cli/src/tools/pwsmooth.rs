// gb pwsmooth: triangle smoothing along the local dip.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/pwsmooth/main.c.

use std::path::PathBuf;

use clap::ArgMatches;
use gabbro_core::kernels::quantile::Notes;
use gabbro_core::pipeline::steps::{self, SlopeArgs};
use gabbro_core::pipeline::Step;
use gabbro_core::Result;

use crate::cli;
use crate::tools::nmo::run_whole;
use crate::tools::ToolArgs;

/// Triangle smoothing along the local dip
#[derive(clap::Parser)]
#[command(
    name = "pwsmooth",
    allow_negative_numbers = true,
    long_about = "Each sample is replaced by a triangle-weighted average of its neighbours along the local plane, \
                  --rect=r reaching r-1 traces to each side: each neighbour is moved to the output trace one \
                  trace a step, each step by the slope of the pair of traces it crosses, with the all-pass shift \
                  pwd and dip destroy with (Fomel 2002), here in its explicit form, a tridiagonal solve a step. \
                  pwsmooth and pwd split a slope alike, at the nearest whole sample, so a trace is moved by the \
                  very shift pwd destroys with, at every slope. The solve's first and last rows, which would \
                  reach past the trace, read it with the three-point Lagrange weights instead. Structure is kept \
                  and what cuts across it blurs. An input sample that is not finite stays where it is: the moves \
                  read it as 0, and it and every output whose walk reads it, the three samples about the walked \
                  position, are written nan, said on one stderr line. The slope grammar is pwd's: grid slope in \
                  time samples per trace, one --p or a --dip file of the input's exact shape and axes, n, d and o \
                  of every axis (dip as the tool of that name writes); one of the two must be given and both at \
                  once are refused. A walk from each sample decides which neighbours are read: a step right adds \
                  the slope of the trace it leaves, at the walked position, and a step left subtracts that of the \
                  trace it lands on, the pairing pwd destroys. At the panel's sides the window clips and the \
                  weights renormalize, and so at the first and last samples: a read the walk takes past either \
                  end of a trace is dropped and the weights renormalize, so a constant stays constant. A plane \
                  wave at the given dip passes through unchanged wherever the data is a quadratic along the walk. \
                  A slope past n1-1 samples per trace steps past the whole trace, so --p past that bound is \
                  refused, and so is a --dip holding such a slope or one that is not finite, named by sample and \
                  trace. Axes beyond the second index panels. The whole input is held in memory, with the output \
                  and any --dip field beside it, and four panels of double work for each panel smoothed at once. \
                  Float or double data; run dd first for anything else. The output is double when the input or \
                  --dip is double, a float one promoted, and float when both are float."
)]
pub struct Args {
    /// triangle half-width plus one across traces; 1 changes nothing and is refused [default: 3]
    #[arg(long)]
    pub rect: Option<i32>,
    /// one grid slope for the whole panel, in time samples per trace; nan, inf, or a slope past n1-1 is refused
    #[arg(long)]
    pub p: Option<f64>,
    /// a dip file: grid slope per sample, the input's exact shape and axes (n, d and o of every axis)
    #[arg(long, value_name = "FILE")]
    pub dip: Option<PathBuf>,
    #[command(flatten)]
    pub common: cli::Common,
}

impl Args {
    fn step_with(&self, notes: Notes) -> Result<Step> {
        let args = SlopeArgs { p: self.p, dip: self.dip.clone() };
        steps::pwsmooth(args, self.rect.unwrap_or(3).into(), notes)
    }
}

/// The whole input at once, as the C tool holds it; the input's samples
/// that are not finite are said before the output is written, and an
/// output that is the --dip file is refused where C refuses it.
impl ToolArgs for Args {
    const NAME: &'static str = "pwsmooth";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        self.step_with(Notes::default())
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        run_whole(Self::NAME, m, &self.common, &[self.dip.as_deref()], |notes| self.step_with(notes))
    }
}

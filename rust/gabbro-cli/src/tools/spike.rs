// gb spike: generate a hypercube of spikes on a zero background.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/spike/main.c.

use clap::ArgMatches;
use gabbro_core::io::{Block, Sink};
use gabbro_core::kernels::spike::Spike;
use gabbro_core::pipeline::Step;
use gabbro_core::{Dtype, Positive, Result, bail};

use crate::cli;
use crate::tools::ToolArgs;

/// Generate a hypercube of spikes on a zero background
#[derive(clap::Parser)]
#[command(
    name = "spike",
    allow_negative_numbers = true,
    long_about = "Each axis option takes AXIS=VALUE, axes counted from 1: --n=1=100 --n=2=3 is a cube of three \
                  traces of 100 samples. The highest axis given an --n is the last, and an axis below it not given \
                  has one sample. --nsp spikes are placed, spike s at sample k of each axis (counted from 1) and of \
                  magnitude mag, from the comma-separated --k=AXIS=k,k,.. and --mag=m,m,..; a list shorter than \
                  --nsp repeats its last entry, and a k of 0, the default, covers the whole axis, so plain \
                  --n=1=100 is one hundred ones. Coincident spikes add. One float trace is generated at a time; \
                  nothing is held whole."
)]
pub struct Args {
    /// samples on an axis; --n=1= is required, and the rest default to 1
    #[arg(long, value_name = "AXIS=N", value_parser = cli::axis_value::<i64>)]
    pub n: Vec<(usize, i64)>,
    /// sampling interval on an axis, positive [default: 0.004 on axis 1, 0.1 on the others]
    #[arg(long, value_name = "AXIS=D", value_parser = cli::axis_positive)]
    pub d: Vec<(usize, Positive)>,
    /// origin of an axis [default: 0]
    #[arg(id = "origin", long = "o", value_name = "AXIS=O", value_parser = cli::axis_value::<f64>)]
    pub o: Vec<(usize, f64)>,
    /// label of an axis [default: Time on axis 1, Distance on the others]
    #[arg(long, value_name = "AXIS=TEXT", value_parser = cli::axis_value::<String>)]
    pub label: Vec<(usize, String)>,
    /// unit of an axis [default: s on axis 1, km on the others]
    #[arg(long, value_name = "AXIS=TEXT", value_parser = cli::axis_value::<String>)]
    pub unit: Vec<(usize, String)>,
    /// each spike's sample on an axis, counted from 1, comma-separated; 0 covers the axis [default: 0]
    #[arg(long, value_name = "AXIS=K,K,..", value_parser = cli::axis_value::<String>)]
    pub k: Vec<(usize, String)>,
    /// the number of spikes; 0 makes a cube of zeros [default: 1]
    #[arg(long)]
    pub nsp: Option<usize>,
    /// each spike's magnitude, comma-separated [default: 1]
    #[arg(long, value_name = "M,M,..")]
    pub mag: Option<String>,
    #[command(flatten)]
    pub common: cli::Common,
}

/// Per-axis text values as one entry per axis (None where not given).
fn texts(name: &str, given: &[(usize, String)]) -> Result<Vec<Option<String>>> {
    let at: Vec<(usize, usize)> = given
        .iter()
        .enumerate()
        .map(|(i, (ax, _))| (*ax, i))
        .collect();
    Ok(cli::by_axis(name, &at)?
        .into_iter()
        .map(|i| i.map(|i| given[i].1.clone()))
        .collect())
}

/// One trace at a time, into a file or a pipe; no input is read.
impl ToolArgs for Args {
    const NAME: &'static str = "spike";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        bail!("spike makes a cube from nothing and reads no input, so it is no step of a chain")
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        let spike = Spike {
            n: cli::by_axis("n", &self.n)?,
            d: cli::by_axis("d", &self.d)?,
            o: cli::by_axis("o", &self.o)?,
            label: texts("label", &self.label)?,
            unit: texts("unit", &self.unit)?,
            k: texts("k", &self.k)?,
            nsp: self.nsp,
            mag: self.mag.clone(),
        };
        let plan = spike.plan()?;
        let (_, output) = self.common.files(0)?;
        let mut meta = plan.meta.clone();
        meta.history.push(cli::stamp(Self::NAME, m, &[]));
        let mut out = self
            .common
            .writer(output.as_deref(), &meta, Dtype::F32, &[])?;
        if let Some(note) = out.note() {
            eprintln!("spike: {note}");
        }
        out.start(&meta, Dtype::F32)?;
        for t in 0..plan.traces() {
            let mut trace = vec![0f32; meta.axes[0].n];
            plan.trace(t, &mut trace);
            out.write_block(Block::F32(trace))?;
        }
        out.finish()
    }
}

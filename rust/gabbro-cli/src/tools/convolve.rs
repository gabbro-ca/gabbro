// gb convolve: convolve each trace with a filter along axis 1.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/convolve/main.c.

use std::path::PathBuf;

use clap::ArgMatches;
use gabbro_core::pipeline::steps::{self, ConvolveArgs};
use gabbro_core::pipeline::{Pipeline, Step};
use gabbro_core::{Result, bail};

use crate::cli;
use crate::tools::ToolArgs;

/// Convolve each trace with a filter along axis 1
#[derive(clap::Parser)]
#[command(
    name = "convolve",
    long_about = "Each trace of the input is convolved with the one-trace filter: out(t) = sum over taps of \
                  flt(tau) in(t - tau). The filter is the second positional file, as in gb convolve in.rsf \
                  flt.rsf out.rsf, or --filter=FILE, which a step of gb chain or a call from python must use; \
                  beside --filter the output is named by --out or goes to standard output, and a second file is \
                  refused. \
                  The filter's own axis says where its taps are: its o1 is the lag of the first tap and must be \
                  on the data's grid (a multiple of the data's d1), so a filter made with o1=0 is causal and one \
                  centred with a negative o1 is zero phase. The output stays on the input's grid; what the sum \
                  needs outside the input is zero (the transient convention), and nothing is trimmed. The filter \
                  must share the data's d1 exactly and hold a single trace. The filter is held in memory, and the \
                  input streams through a block of traces at a time. Float or double data and filter; run dd \
                  first for anything else. The sums are double either way; the output is double when either \
                  input is, the float one widened exactly, and float when both are float."
)]
pub struct Args {
    /// the filter, in place of the second positional file
    #[arg(long, value_name = "FILE")]
    pub filter: Option<PathBuf>,
    #[command(flatten)]
    pub common: cli::Common,
}

impl ToolArgs for Args {
    const NAME: &'static str = "convolve";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        let Some(filter) = &self.filter else {
            bail!("as a step convolve needs its filter named by --filter=FILE");
        };
        if filter.as_os_str() == "-" {
            bail!(
                "as a step convolve reads its filter from a file, since standard input may be the data"
            );
        }
        steps::convolve(ConvolveArgs {
            filter: filter.clone(),
        })
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        let (common, filter, inputs) = cli::second_input(
            &self.common,
            "filter",
            self.filter.as_deref(),
            "two inputs: the data and the filter",
        )?;
        let (_, output) = common.files(1)?;
        cli::side_clash(output.as_deref(), &[Some(filter.as_path())])?;
        let mut p = Pipeline::new();
        p.push(
            Self::NAME,
            steps::convolve(ConvolveArgs { filter })?,
            cli::stamp(Self::NAME, m, &inputs),
        );
        cli::run_pipeline(Self::NAME, &common, None, p)
    }
}

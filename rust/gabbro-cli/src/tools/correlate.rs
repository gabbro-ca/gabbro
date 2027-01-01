// gb correlate: cross-correlate traces along axis 1 onto a lag axis.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/correlate/main.c.

use std::path::PathBuf;

use clap::ArgMatches;
use gabbro_core::pipeline::steps::{self, CorrelateArgs};
use gabbro_core::pipeline::{Pipeline, Step};
use gabbro_core::{Result, bail};

use crate::cli;
use crate::tools::ToolArgs;

/// Cross-correlate traces along axis 1 onto a lag axis
#[derive(clap::Parser)]
#[command(
    name = "correlate",
    allow_negative_numbers = true,
    long_about = "c(l) = sum over t of a(t + l) b(t), trace by trace along axis 1: the second input is either one \
                  trace, correlated against every trace of the first, or as many traces as the first with every \
                  axis but axis 1 the same, correlated pairwise; the two lengths along axis 1 may differ. The \
                  second input is the second positional file, as in gb correlate a.rsf b.rsf out.rsf, or \
                  --with=FILE, which a step of gb chain or a call from python must use; beside --with the output \
                  is named by --out or goes to standard output, and a second file is refused. Axis 1 becomes lag, from \
                  --minlag to --maxlag, maxlag - minlag + 1 samples at the data's interval, so that o1 = oa - ob \
                  + minlag d: the axis carries the true time lag, origins included, and the autocorrelation of a \
                  file with itself peaks at lag zero. --maxlag is in samples and is the longer length less one \
                  unless said, every lag at which the two lengths overlap, and --minlag is -maxlag unless said, \
                  so the lags are centred; one past any overlap is refused, and so is a --minlag above --maxlag. \
                  The intervals must match exactly. The second input is held whole in memory, and the first \
                  streams through a block of traces at a time. Float or double data; run dd first for anything \
                  else. The sums are double either way; two float inputs give a float output, and a double \
                  input, or one of each, gives a double output, the float one widened exactly."
)]
pub struct Args {
    /// the last lag, in samples [default: the longer length less one]
    #[arg(long)]
    pub maxlag: Option<i64>,
    /// the first lag, in samples [default: -maxlag]
    #[arg(long)]
    pub minlag: Option<i64>,
    /// the second input, in place of the second positional file
    #[arg(long, value_name = "FILE")]
    pub with: Option<PathBuf>,
    #[command(flatten)]
    pub common: cli::Common,
}

impl Args {
    fn args(&self, with: PathBuf) -> CorrelateArgs {
        CorrelateArgs {
            with,
            maxlag: self.maxlag,
            minlag: self.minlag,
        }
    }
}

impl ToolArgs for Args {
    const NAME: &'static str = "correlate";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        let Some(with) = &self.with else {
            bail!("as a step correlate needs its second input named by --with=FILE");
        };
        if with.as_os_str() == "-" {
            bail!(
                "as a step correlate reads its second input from a file, since standard input may be the first"
            );
        }
        steps::correlate(self.args(with.clone()))
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        let (common, with, inputs) = cli::second_input(
            &self.common,
            "with",
            self.with.as_deref(),
            "two inputs to correlate",
        )?;
        let (_, output) = common.files(1)?;
        cli::side_clash(output.as_deref(), &[Some(with.as_path())])?;
        let mut p = Pipeline::new();
        p.push(
            Self::NAME,
            steps::correlate(self.args(with))?,
            cli::stamp(Self::NAME, m, &inputs),
        );
        cli::run_pipeline(Self::NAME, &common, None, p)
    }
}

// gb slant: slant stack to the tau-p domain, and its adjoint back.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/slant/main.c.

use std::num::NonZeroUsize;
use std::path::PathBuf;

use clap::ArgMatches;
use gabbro_core::kernels::quantile::Notes;
use gabbro_core::pipeline::Step;
use gabbro_core::pipeline::steps::{self, SlantArgs};
use gabbro_core::{Positive, Result};

use crate::cli;
use crate::tools::ToolArgs;

/// Slant stack to the tau-p domain, and its adjoint back
#[derive(clap::Parser)]
#[command(
    name = "slant",
    allow_negative_numbers = true,
    long_about = "The forward sums each gather along lines t = tau + p x, offset x on axis 2, and axis 2 becomes \
                  the slope axis --p0, --dp, --np (all three needed, in time per offset unit): a linear event \
                  maps to a point at its intercept and slope. Values off the grid are shared between the two \
                  neighbouring time samples by linear weights, and what the sum needs outside the data is zero, \
                  the sample just past either end of a trace included: a line that leaves a trace less than one \
                  sample outside still takes the end sample by its weight, so the panel moves with the slope no \
                  more than its lines do.\n\n\
                  --inv is the exact adjoint, spreading each tau-p value back along its line with the same \
                  weights, so the pair passes a dot-product test; it is not the inverse, whose rho filter lives \
                  in the frequency domain (run slant --inv, then bandpass, when an approximate inverse is \
                  wanted). The forward records the offset axis it replaced as slant_ keys and --inv restores it \
                  as typed, or takes --x0, --dx and --nx when the keys are absent; a contradiction is refused. \
                  One panel (the first two axes) is held in memory at a time, and its output beside it. Float or double data, and the \
                  output keeps the input's type: the lines are summed in double either way, and a float output \
                  rounds each sum once. Run dd first for anything else.\n\n\
                  When axis 2 of the forward's input is still the trace number of a SEG-Y or SU read \
                  (label2=\"Trace\" and no unit2), the tool says so in one line on stderr and runs on it as it \
                  is, o2 and d2 taken for the offsets; put o2= d2= label2=Offset unit2= sets the offsets first, \
                  or --x gives them, and then nothing is said.\n\n\
                  Offsets that are not a regular spread come from --x, a float or double file of one offset per \
                  trace. In the forward it holds n2 of them and replaces o2 + j d2 for every gather; the slope \
                  unit is then unit1 over unit1 of --x, the slant_ keys still record axis 2 as typed, and \
                  slant_x the file named. Under --inv it replaces x0 + j dx, the offset of output trace j, and \
                  holds as many offsets as the restored axis has traces; that axis is still laid out by the \
                  slant_ keys or --x0, --dx and --nx. An adjoint run without --x on a panel whose forward took \
                  one says so in one line on stderr. A file that holds other than that count of offsets is \
                  refused, and so is one that holds a nan or inf."
)]
pub struct Args {
    /// first slope, in time per offset unit; forward only
    #[arg(long)]
    pub p0: Option<f64>,
    /// slope step, in time per offset unit; forward only
    #[arg(long, value_parser = cli::positive)]
    pub dp: Option<Positive>,
    /// how many slopes; forward only
    #[arg(long, value_parser = cli::count)]
    pub np: Option<NonZeroUsize>,
    /// the adjoint: spread the tau-p panel back to offset
    #[arg(long)]
    pub inv: bool,
    /// --inv: offset origin to restore, in offset units, when the header does not say [default: the recorded
    /// slant_o2]
    #[arg(long)]
    pub x0: Option<f64>,
    /// --inv: offset interval to restore, in offset units, when the header does not say [default: the
    /// recorded slant_d2]
    #[arg(long)]
    pub dx: Option<f64>,
    /// --inv: offset count to restore when the header does not say [default: the recorded slant_n2]
    #[arg(long, value_parser = cli::count)]
    pub nx: Option<NonZeroUsize>,
    /// a float or double file of one offset per trace: the forward's input traces in place of o2 + j d2, or
    /// under --inv the output traces in place of x0 + j dx; a count other than the traces' is refused
    #[arg(long, value_name = "FILE")]
    pub x: Option<PathBuf>,
    #[command(flatten)]
    pub common: cli::Common,
}

impl Args {
    fn slant(&self) -> SlantArgs {
        SlantArgs {
            inv: self.inv,
            p0: self.p0,
            dp: self.dp,
            np: self.np,
            x0: self.x0,
            dx: self.dx,
            nx: self.nx,
            x: self.x.clone(),
        }
    }
}

/// A panel at a time; the side file is read once the input is open, and
/// what the tool notes is said once the output is written.
impl ToolArgs for Args {
    const NAME: &'static str = "slant";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        steps::slant(self.slant(), Notes::default())
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        let (_, output) = self.common.files(1)?;
        cli::side_clash(output.as_deref(), &[self.x.as_deref()])?;
        let notes = Notes::default();
        cli::run_noted(
            Self::NAME,
            m,
            &self.common,
            steps::slant(self.slant(), notes.clone())?,
            &notes,
            &[self.x.as_deref()],
        )
    }
}

// gb filter: shape the spectrum with a piecewise-linear amplitude response.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/filter/main.c.

use gabbro_core::kernels::filter::Response;
use gabbro_core::pipeline::{steps, Step};
use gabbro_core::{bail, Result};

use crate::cli;
use crate::tools::ToolArgs;

/// Shape the spectrum with a piecewise-linear amplitude response
#[derive(clap::Parser)]
#[command(
    name = "filter",
    allow_negative_numbers = true,
    long_about = "Each trace's spectrum is scaled by an amplitude response drawn as straight lines between the \
                  breakpoints --f=f1,f2,.. and --a=a1,a2,.., one amplitude per frequency, and transformed back, so \
                  the filter is zero phase and moves no event. The response is flat beyond the first and the last \
                  breakpoint: --f=5,10,40,50 --a=0,1,1,0 is a trapezoid bandpass, --f=20,30,40 --a=1,0,1 a notch. \
                  The frequencies ascend strictly from 0 or above, in cycles per axis-1 unit, the last at or below \
                  the Nyquist 1/(2 d1), and the amplitudes are 0 or above; one amplitude everywhere is a plain \
                  scale, which scale does without a transform, and is refused. Without --pad the product is a \
                  circular convolution and the trace's end wraps onto its start; --pad zero-pads each trace past \
                  the filter's effective length (16 times the reciprocal of its narrowest interval, and never less \
                  than the trace) and trims back, the linear convolution. Traces stream through block by block. \
                  Float or double data; the output keeps the input's format."
)]
pub struct Args {
    /// breakpoint frequencies, comma-separated, strictly ascending, in cycles per axis-1 unit
    #[arg(long, value_name = "F,F,..", value_delimiter = ',', action = clap::ArgAction::Set)]
    pub f: Vec<f64>,
    /// the amplitude at each breakpoint, comma-separated
    #[arg(long, value_name = "A,A,..", value_delimiter = ',', action = clap::ArgAction::Set)]
    pub a: Vec<f64>,
    /// zero-pad each trace past the filter's effective length and trim back: the linear convolution
    #[arg(long)]
    pub pad: bool,
    #[command(flatten)]
    pub common: cli::Common,
}

/// Traces stream through block by block; the output keeps the input's
/// type (double stays double).
impl ToolArgs for Args {
    const NAME: &'static str = "filter";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        if self.f.is_empty() || self.a.is_empty() {
            bail!("--f and --a name the breakpoints; both are needed");
        }
        Ok(steps::filter(Response::new(self.f.clone(), self.a.clone())?, self.pad))
    }
}

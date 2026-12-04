// gb bandpass: zero-phase Butterworth bandpass along axis 1.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/bandpass/main.c.

use clap::ArgMatches;
use gabbro_core::kernels::bandpass::Bandpass;
use gabbro_core::pipeline::{steps, Step};
use gabbro_core::{bail, Result};

use crate::cli;

/// Zero-phase Butterworth bandpass along axis 1
#[derive(clap::Parser)]
#[command(
    name = "bandpass",
    allow_negative_numbers = true,
    long_about = "Each trace's spectrum is scaled by a Butterworth amplitude response and transformed back, so \
                  the filter is zero phase and moves no event. --flo cuts below itself, |H| = 1/sqrt(1 + \
                  (flo/f)^(2 nlo)), taking f=0 to zero; --fhi cuts above itself, |H| = 1/sqrt(1 + (f/fhi)^(2 \
                  nhi)); either alone is a high-pass or low-pass, both are a bandpass, and a corner sits where \
                  the response is 1/sqrt(2). A call with neither corner, a corner at or past the Nyquist \
                  1/(2 d1), or flo at or above fhi is refused. Without --pad the product is a circular \
                  convolution and the trace's end wraps onto its start; --pad zero-pads each trace to a fast \
                  length at least n1 plus the filter's effective length and trims back, the linear \
                  convolution. Traces stream through block by block. Float or double data; the output keeps the input's format."
)]
pub struct Args {
    /// low corner, in cycles per axis-1 unit: cut below it
    #[arg(long)]
    pub flo: Option<f64>,
    /// high corner, in cycles per axis-1 unit: cut above it; below the Nyquist 1/(2 d1)
    #[arg(long)]
    pub fhi: Option<f64>,
    /// order of the low cut; steeper is closer to a wall [default: 4]
    #[arg(long, value_parser = cli::count(1))]
    pub nlo: Option<usize>,
    /// order of the high cut [default: 4]
    #[arg(long, value_parser = cli::count(1))]
    pub nhi: Option<usize>,
    /// zero-pad each trace past the filter's effective length and trim back: the linear convolution
    #[arg(long)]
    pub pad: bool,
    #[command(flatten)]
    pub common: cli::Common,
}

fn order(v: Option<usize>) -> Result<usize> {
    match v {
        None => Ok(4),
        Some(v) if (1..=i32::MAX as usize).contains(&v) => Ok(v),
        Some(_) => bail!("--nlo and --nhi are orders; at least 1"),
    }
}

/// The step this call makes; the filter's own checks happen here, before
/// any input is opened.
pub fn step(m: &ArgMatches) -> Result<Step> {
    let a: Args = cli::parse(m)?;
    steps::bandpass(Bandpass { flo: a.flo, fhi: a.fhi, nlo: order(a.nlo)?, nhi: order(a.nhi)?, pad: a.pad })
}

/// Traces stream through block by block; the output keeps the input's
/// format (xdr stays xdr, double stays double).
pub fn run(m: &ArgMatches) -> Result<()> {
    let a: Args = cli::parse(m)?;
    cli::run_step("bandpass", m, &a.common, None, step(m)?)
}

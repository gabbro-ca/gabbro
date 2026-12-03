// gb bandpass: zero-phase Butterworth bandpass along axis 1.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/bandpass/main.c.

use clap::{ArgMatches, Command};
use gabbro_core::kernels::bandpass::Bandpass;
use gabbro_core::pipeline::{steps, Step};
use gabbro_core::{bail, Result};

use crate::cli;

pub fn command() -> Command {
    let cmd = Command::new("bandpass")
        .about("Zero-phase Butterworth bandpass along axis 1")
        .long_about(
            "Each trace's spectrum is scaled by a Butterworth amplitude response and transformed back, so \
             the filter is zero phase and moves no event. --flo cuts below itself, |H| = 1/sqrt(1 + \
             (flo/f)^(2 nlo)), taking f=0 to zero; --fhi cuts above itself, |H| = 1/sqrt(1 + (f/fhi)^(2 \
             nhi)); either alone is a high-pass or low-pass, both are a bandpass, and a corner sits where \
             the response is 1/sqrt(2). A call with neither corner, a corner at or past the Nyquist \
             1/(2 d1), or flo at or above fhi is refused. Without --pad the product is a circular \
             convolution and the trace's end wraps onto its start; --pad zero-pads each trace to a fast \
             length at least n1 plus the filter's effective length and trims back, the linear \
             convolution. Traces stream through block by block. Float or double data; the output keeps the input's format.",
        )
        .arg(cli::float("flo", "low corner, in cycles per axis-1 unit: cut below it"))
        .arg(cli::float("fhi", "high corner, in cycles per axis-1 unit: cut above it; below the Nyquist 1/(2 d1)"))
        .arg(cli::int("nlo", "order of the low cut; steeper is closer to a wall [default: 4]"))
        .arg(cli::int("nhi", "order of the high cut [default: 4]"))
        .arg(cli::flag(
            "pad",
            "zero-pad each trace past the filter's effective length and trim back: the linear convolution",
        ));
    cli::common(cmd, "the input")
}

fn order(m: &ArgMatches, name: &str) -> Result<u32> {
    match m.get_one::<i64>(name) {
        None => Ok(4),
        Some(&v) => match u32::try_from(v) {
            Ok(v) if v >= 1 && v <= i32::MAX as u32 => Ok(v),
            _ => bail!("--nlo and --nhi are orders; at least 1"),
        },
    }
}

/// The step this call makes; the filter's own checks happen here, before
/// any input is opened.
pub fn step(m: &ArgMatches) -> Result<Step> {
    steps::bandpass(Bandpass {
        flo: m.get_one::<f64>("flo").copied(),
        fhi: m.get_one::<f64>("fhi").copied(),
        nlo: order(m, "nlo")?,
        nhi: order(m, "nhi")?,
        pad: m.get_flag("pad"),
    })
}

/// Traces stream through block by block; the output keeps the input's
/// format (xdr stays xdr, double stays double).
pub fn run(m: &ArgMatches) -> Result<()> {
    cli::run_step("bandpass", m, step(m)?)
}

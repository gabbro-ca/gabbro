// gb bandpass: zero-phase Butterworth bandpass along axis 1.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/bandpass/main.c.

use std::num::NonZeroUsize;

use clap::builder::{PossibleValuesParser, TypedValueParser};
use gabbro_core::kernels::bandpass::{Bandpass, Design};
use gabbro_core::pipeline::{Step, steps};
use gabbro_core::{Positive, Result, bail};

use crate::cli;
use crate::tools::ToolArgs;

/// Zero-phase Butterworth bandpass along axis 1
#[derive(clap::Parser)]
#[command(
    name = "bandpass",
    allow_negative_numbers = true,
    long_about = "Each trace's spectrum is scaled by a Butterworth amplitude response and transformed back, so \
                  the filter is zero phase and moves no event. --flo cuts below itself, |H| = 1/sqrt(1 + \
                  (flo/f)^(2 nlo)), taking f=0 to zero; --fhi cuts above itself, |H| = 1/sqrt(1 + (f/fhi)^(2 \
                  nhi)); either alone is a high-pass or low-pass, both are a bandpass, and a corner sits where \
                  the response is 1/sqrt(2). --design=band is instead the analog Butterworth band-pass of one \
                  order, the order-n low-pass carried to the band by s -> (s^2 + w0^2)/(s B): |H| = 1/sqrt(1 + \
                  x^(2 n)), x = (f^2 - flo fhi)/(f (fhi - flo)), which needs both corners and takes its order from \
                  --nlo or --nhi (two different orders are refused). --passes=N applies the response N times, \
                  |H|^N; 2 is a recursive filter run forward and backward. A call with neither corner, a corner at or past the Nyquist \
                  1/(2 d1), or flo at or above fhi is refused. Without --pad the product is a circular \
                  convolution and the trace's end wraps onto its start; --pad zero-pads each trace to a fast \
                  length at least n1 plus the filter's effective length and trims back, the linear \
                  convolution. That transform is held to --mem: one whose buffers (two rows of its length in \
                  doubles for each thread, and three and a half more for the plans and the response) do not fit \
                  is refused before anything is written, naming its length, the memory it needs, and what \
                  shortens it. A one-sample trace is filtered too: its spectrum is the one bin at f=0, so it comes \
                  out scaled by |H(0)|^passes (zero under --flo or --design=band, unchanged under --fhi alone), and \
                  with --pad by the zero lag of the filter's impulse response. Traces stream through block by \
                  block. Float or double data; the output keeps the input's format."
)]
pub struct Args {
    /// low corner, in cycles per axis-1 unit: cut below it
    #[arg(long, value_parser = cli::positive)]
    pub flo: Option<Positive>,
    /// high corner, in cycles per axis-1 unit: cut above it; below the Nyquist 1/(2 d1)
    #[arg(long, value_parser = cli::positive)]
    pub fhi: Option<Positive>,
    /// order of the low cut; steeper is closer to a wall [default: 4]
    #[arg(long, value_parser = cli::count)]
    pub nlo: Option<NonZeroUsize>,
    /// order of the high cut [default: 4]
    #[arg(long, value_parser = cli::count)]
    pub nhi: Option<NonZeroUsize>,
    /// zero-pad each trace past the filter's effective length and trim back: the linear convolution
    #[arg(long)]
    pub pad: bool,
    /// cascade: the low cut and the high cut in series; band: the analog Butterworth band-pass of one order,
    /// carried from the low-pass by s -> (s^2 + w0^2)/(s B), which needs both corners
    #[arg(long, default_value = "cascade",
          value_parser = PossibleValuesParser::new(Design::NAMES).try_map(|s| s.parse::<Design>()))]
    pub design: Design,
    /// how many times the response is applied, |H|^passes; 2 is a recursive filter run forward and backward,
    /// its corners at one half [default: 1]
    #[arg(long, value_parser = cli::count)]
    pub passes: Option<NonZeroUsize>,
    /// gigabytes --pad's transform may hold, every thread's rows and the plans together; a read of a compressed
    /// zarr input, a row of chunks, is held to it too [default: 70 percent of the tightest of the cgroup,
    /// SLURM, and node limits]
    #[arg(long)]
    pub mem: Option<f64>,
    #[command(flatten)]
    pub common: cli::Common,
}

/// Traces stream through block by block; the output keeps the input's
/// type (double stays double).
impl ToolArgs for Args {
    const NAME: &'static str = "bandpass";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn mem(&self) -> Option<f64> {
        self.mem
    }

    fn step(&self) -> Result<Step> {
        let (mut nlo, mut nhi) = (
            self.nlo.unwrap_or(Bandpass::ORDER),
            self.nhi.unwrap_or(Bandpass::ORDER),
        );
        // the band design has one order, from whichever of the two is given
        if self.design == Design::Band {
            match (self.nlo, self.nhi) {
                (Some(lo), Some(hi)) if lo != hi => {
                    bail!(
                        "--design=band has one order: give --nlo and --nhi the same, or one of them"
                    )
                }
                (None, Some(hi)) => nlo = hi,
                _ => {}
            }
            nhi = nlo;
        }
        let passes = self.passes.unwrap_or(NonZeroUsize::MIN);
        steps::bandpass(Bandpass {
            flo: self.flo,
            fhi: self.fhi,
            nlo,
            nhi,
            pad: self.pad,
            design: self.design,
            passes,
        })
    }
}

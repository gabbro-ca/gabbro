// gb fft1: the real-to-complex fourier transform along axis 1, and its inverse.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/fft1/main.c.

use clap::builder::{PossibleValuesParser, TypedValueParser};
use std::num::NonZeroUsize;

use gabbro_core::Result;
use gabbro_core::kernels::fft1::Norm;
use gabbro_core::pipeline::Step;
use gabbro_core::pipeline::steps::{self, Fft1};

use crate::cli;
use crate::tools::ToolArgs;

/// Fourier transform along axis 1: real in, complex half spectrum out, and back
#[derive(clap::Parser)]
#[command(
    name = "fft1",
    allow_negative_numbers = true,
    long_about = "Forward, a real trace of n samples becomes the n/2+1 complex values of its non-negative \
                  frequencies, X[f] = sum over t of x[t] exp(-2 pi i f t / n), the sign numpy.fft uses. Axis 1 \
                  becomes frequency: o1=0, d1=1/(n d1), label1=\"Frequency\", and unit1 \"Hz\" when the input's \
                  unit was \"s\" (otherwise \"1/<unit>\", or none). Every other axis is untouched. The forward \
                  records the length it used, and the origin, interval, label and unit it replaced, as fft1_ \
                  keys in the header.\n\n\
                  --n1 zero-pads each trace to that length first (it never cuts: run window for that), and \
                  --opt rounds the length up to the next even one with no prime factor beyond 31.\n\n\
                  --inv takes a half spectrum back to a real trace of the recorded length (or --n1, or twice \
                  the spectrum's length less two when the file says nothing), restoring the recorded axis. The \
                  imaginary parts of the zero and Nyquist bins are ignored.\n\n\
                  --norm names which direction carries the 1/n, as in numpy: backward (the default) divides \
                  the inverse, ortho scales both by 1/sqrt(n), forward divides the forward. The transform is \
                  done in double precision, a block of traces at a time."
)]
pub struct Args {
    /// inverse: complex half spectrum in, real trace out
    #[arg(long)]
    pub inv: bool,
    /// which direction carries the 1/n, as in numpy
    #[arg(long, default_value = "backward",
          value_parser = PossibleValuesParser::new(Norm::NAMES).try_map(|s| s.parse::<Norm>()))]
    pub norm: Norm,
    /// forward: zero-pad each trace to this length; inverse: the real length to restore when the header
    /// does not say
    #[arg(long, value_parser = cli::count)]
    pub n1: Option<NonZeroUsize>,
    /// forward: round the length up to the next even one with no prime factor beyond 31
    #[arg(long)]
    pub opt: bool,
    /// gigabytes the transforms' buffers may hold, each thread's (a transform too long for every thread's
    /// runs on fewer); a read of a compressed zarr input, a row of chunks, is held to it too [default: 70
    /// percent of the tightest of the cgroup, SLURM, and node limits]
    #[arg(long)]
    pub mem: Option<f64>,
    #[command(flatten)]
    pub common: cli::Common,
}

/// A block of traces at a time, so memory is a few megabytes, not the
/// file. A double input's spectrum is complex128, which RSF refuses (it
/// has no double complex), so it goes to a store or an arrow stream.
impl ToolArgs for Args {
    const NAME: &'static str = "fft1";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn mem(&self) -> Option<f64> {
        self.mem
    }

    fn step(&self) -> Result<Step> {
        if self.inv && self.opt {
            eprintln!("fft1: --opt means nothing on the inverse; ignored");
        }
        let dir = if self.inv {
            Fft1::Inverse { n1: self.n1 }
        } else {
            Fft1::Forward {
                n1: self.n1,
                opt: self.opt,
            }
        };
        Ok(steps::fft1(dir, self.norm))
    }
}

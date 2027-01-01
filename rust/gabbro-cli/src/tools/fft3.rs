// gb fft3: the complex fourier transform along one axis, its zero
// frequency in the middle, and back.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/fft3/main.c.

use clap::builder::{PossibleValuesParser, TypedValueParser};
use std::num::NonZeroUsize;

use gabbro_core::kernels::fft::Norm;
use gabbro_core::kernels::fft3::{Dir, Fft3};
use gabbro_core::pipeline::{Step, steps};
use gabbro_core::{Result, bail};

use crate::cli;
use crate::tools::ToolArgs;

/// Fourier transform along one axis of complex data, zero frequency in the middle, and back
#[derive(clap::Parser)]
#[command(
    name = "fft3",
    allow_negative_numbers = true,
    long_about = "The complex transform along one axis, axis 2 unless --axis says: every line along it becomes \
                  X[k] = sum over j of x[j] exp(-2 pi i k j / n), the sign numpy.fft uses. The zero frequency \
                  is in the middle of the output axis, so it runs from -1/(2 d) up: o=-floor(n/2)/(n d), \
                  d=1/(n d); --no-shift leaves the bins in transform order with o=0. The axis is labeled \
                  Frequency with unit Hz when it was time (unit \"s\", or a label starting with Time), \
                  Wavenumber with unit 1/<unit> otherwise. Every other axis is untouched. The forward records \
                  the origin, interval, label, unit and shift it replaced as fft3_ax<axis>_ keys in the \
                  header.\n\n\
                  --n zero-pads the axis to that length first (it never cuts: run window for that), and --opt \
                  rounds the length up to the next one with no prime factor beyond 31.\n\n\
                  --inv takes the spectrum back, restoring the recorded axis as it was typed, centred or not \
                  as the forward recorded (a --no-shift that says otherwise is refused); without a record it \
                  derives d=1/(n d) and sets o=0. The length stays what was transformed, padding included.\n\n\
                  --norm names which direction carries the 1/n, as in numpy: backward (the default) divides \
                  the inverse, ortho scales both by 1/sqrt(n), forward divides the forward, and a round trip \
                  is an identity under each.\n\n\
                  Complex samples only, complex64 or complex128, and the output keeps the input's type; run \
                  dd first for real data, or fft1 for a real-to-complex transform along axis 1 (fft1 then fft3 \
                  is the f-k transform). Along axis 1 the traces stream a block at a time; along another axis \
                  whole slabs of the axes up to it (panels for axis 2), as many at once as --mem allows, \
                  transformed in double precision."
)]
pub struct Args {
    /// the axis to transform [default: 2]
    #[arg(long)]
    pub axis: Option<usize>,
    /// inverse: spectrum in, data out, the recorded axis restored
    #[arg(long)]
    pub inv: bool,
    /// which direction carries the 1/n, as in numpy
    #[arg(long, default_value = "backward",
          value_parser = PossibleValuesParser::new(Norm::NAMES).try_map(|s| s.parse::<Norm>()))]
    pub norm: Norm,
    /// forward: zero-pad the axis to this length before transforming [default: the axis's length]
    #[arg(long, value_parser = cli::count)]
    pub n: Option<NonZeroUsize>,
    /// forward: round the transform length up to the next one with no prime factor beyond 31
    #[arg(long)]
    pub opt: bool,
    /// leave the zero frequency first, the bins in transform order (the inverse reads the recorded
    /// choice)
    #[arg(id = "no-shift", long = "no-shift")]
    pub no_shift: bool,
    /// gigabytes the transform may hold: the slabs along a slower axis, and each thread's line and scratch (a
    /// line too long for every thread's runs on fewer); a read of a compressed zarr input, a row of chunks,
    /// is held to it too [default: 70 percent of the tightest of the cgroup, SLURM, and node limits]
    #[arg(long)]
    pub mem: Option<f64>,
    #[command(flatten)]
    pub common: cli::Common,
}

/// Along axis 1 a block of traces at a time; along another axis whole
/// slabs of the axes up to it, so the memory is slabs, not the file.
impl ToolArgs for Args {
    const NAME: &'static str = "fft3";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn mem(&self) -> Option<f64> {
        self.mem
    }

    fn step(&self) -> Result<Step> {
        let dir = if self.inv {
            if self.n.is_some() || self.opt {
                bail!(
                    "--n and --opt mean nothing on the inverse; the length stays what was transformed"
                );
            }
            Dir::Inverse
        } else {
            Dir::Forward {
                n: self.n,
                opt: self.opt,
            }
        };
        let shift = self.no_shift.then_some(false);
        Ok(steps::fft3(Fft3 {
            axis: self.axis.unwrap_or(2),
            dir,
            norm: self.norm,
            shift,
        }))
    }
}

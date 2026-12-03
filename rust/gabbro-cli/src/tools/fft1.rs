// gb fft1: the real-to-complex fourier transform along axis 1, and its inverse.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/fft1/main.c.

use clap::{Arg, ArgMatches, Command};
use gabbro_core::kernels::fft1::Norm;
use gabbro_core::pipeline::steps::{self, Fft1};
use gabbro_core::pipeline::Step;
use gabbro_core::Result;

use crate::cli;


pub fn command() -> Command {
    let cmd = Command::new("fft1")
        .about("Fourier transform along axis 1: real in, complex half spectrum out, and back")
        .long_about(
            "Forward, a real trace of n samples becomes the n/2+1 complex values of its non-negative \
             frequencies, X[f] = sum over t of x[t] exp(-2 pi i f t / n), the sign numpy.fft uses. Axis 1 \
             becomes frequency: o1=0, d1=1/(n d1), label1=\"Frequency\", and unit1 \"Hz\" when the input's \
             unit was \"s\" (otherwise \"1/<unit>\", or none). Every other axis is untouched. The forward \
             records the length it used, and the origin, interval, label and unit it replaced, as fft1_ \
             keys in the header.\n\n\
             --n1 zero-pads each trace to that length first (it never cuts: run window for that), and \
             --opt rounds the length up to the next one whose prime factors are 2, 3, 5, 7 and 11.\n\n\
             --inv takes a half spectrum back to a real trace of the recorded length (or --n1, or twice \
             the spectrum's length less two when the file says nothing), restoring the recorded axis. The \
             imaginary parts of the zero and Nyquist bins are ignored.\n\n\
             --norm names which direction carries the 1/n, as in numpy: backward (the default) divides \
             the inverse, ortho scales both by 1/sqrt(n), forward divides the forward. The transform is \
             done in double precision, a block of traces at a time.",
        )
        .arg(cli::flag("inv", "inverse: complex half spectrum in, real trace out"))
        .arg(
            Arg::new("norm")
                .long("norm")
                .value_parser(["backward", "ortho", "forward"])
                .default_value("backward")
                .help("which direction carries the 1/n, as in numpy"),
        )
        .arg(cli::int(
            "n1",
            "forward: zero-pad each trace to this length; inverse: the real length to restore when the header \
             does not say",
        ))
        .arg(cli::flag("opt", "forward: round the length up to the next one whose prime factors are 2, 3, 5, 7, 11"));
    cli::common(cmd, "the input")
}

pub fn step(m: &ArgMatches) -> Result<Step> {
    let inverse = m.get_flag("inv");
    let opt = m.get_flag("opt");
    if inverse && opt {
        eprintln!("gb fft1: --opt means nothing on the inverse; ignored");
    }
    let norm = Norm::parse(m.get_one::<String>("norm").map(String::as_str).unwrap_or("backward"))?;
    let n1 = m.get_one::<i64>("n1").copied();
    let dir = if inverse { Fft1::Inverse { n1 } } else { Fft1::Forward { n1, opt } };
    Ok(steps::fft1(dir, norm))
}

/// A block of traces at a time, so memory is a few megabytes, not the
/// file. The spectrum goes out as native_complex, each f64 bin rounded
/// once to f32 (RSF has no double complex); the inverse writes float.
pub fn run(m: &ArgMatches) -> Result<()> {
    cli::run_step("fft1", m, step(m)?)
}

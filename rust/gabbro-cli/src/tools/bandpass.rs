// gb bandpass: zero-phase Butterworth bandpass along axis 1.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/bandpass/main.c.

use clap::{ArgMatches, Command};
use gabbro_core::kernels::bandpass::{Bandpass, BandpassPlan};
use gabbro_core::{bail, Format, Input, Output, Precision, Real, Result};

use crate::cli;

/// Bytes of input held at a time: the input may be larger than memory.
const BLOCK_BYTES: usize = 64 << 20;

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

pub fn run(m: &ArgMatches) -> Result<()> {
    let params = Bandpass {
        flo: m.get_one::<f64>("flo").copied(),
        fhi: m.get_one::<f64>("fhi").copied(),
        nlo: order(m, "nlo")?,
        nhi: order(m, "nhi")?,
        pad: m.get_flag("pad"),
    };
    params.validate()?;

    let (inputs, output) = cli::files(m, 1)?;
    let mut inp = Input::open(inputs[0].as_deref())?;
    let precision = match Precision::of(inp.header.format) {
        Some(p) => p,
        None => bail!("real data only (float or double); run dd first (a complex spectrum already has fft1's axis to window)"),
    };
    if inp.header.ndim() < 1 {
        bail!("axis 1 needs at least two samples to filter");
    }
    let ax1 = inp.header.axis(1);
    let n1 = ax1.n.max(0) as usize;
    // settles every refusal on the axis before the output exists
    let plan = BandpassPlan::new(n1, ax1.d, &params)?;
    let total = inp.header.size().unwrap_or(0) as usize;
    if total == 0 {
        bail!("the input holds nothing to filter");
    }

    // copy_meta keeps the input's format: xdr stays xdr, double stays double
    let mut out = cli::create_output("bandpass", m, &inputs, output.as_deref())?;
    out.header.copy_meta(&inp.header, None)?;
    match precision {
        Precision::Single => stream::<f32>(&mut inp, &mut out, &plan, n1, total)?,
        Precision::Double => stream::<f64>(&mut inp, &mut out, &plan, n1, total)?,
    }
    out.finish()
}

/// Filter the input block by block, a whole number of traces at a time.
fn stream<T: Real>(inp: &mut Input, out: &mut Output, plan: &BandpassPlan, n1: usize, total: usize) -> Result<()> {
    let fmt = inp.header.format;
    let read: fn(&[u8]) -> T = if fmt == Format::XdrFloat { T::read_be } else { T::read_ne };
    let ntr = total / n1;
    let nblk = (BLOCK_BYTES / (T::SIZE * n1)).clamp(1, ntr);
    let mut raw = vec![0u8; nblk * n1 * T::SIZE];
    let mut data = vec![T::default(); nblk * n1];
    let mut tr = 0;
    while tr < ntr {
        let nb = nblk.min(ntr - tr);
        let (bytes, block) = (&mut raw[..nb * n1 * T::SIZE], &mut data[..nb * n1]);
        inp.read_exact(bytes)?;
        for (v, b) in block.iter_mut().zip(bytes.chunks_exact(T::SIZE)) {
            *v = read(b);
        }
        plan.apply(block)?;
        out.write_reals(block)?;
        tr += nb;
    }
    Ok(())
}

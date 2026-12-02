// gb smooth: triangle smoothing along any set of axes.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/smooth/main.c.

use std::path::{Path, PathBuf};

use clap::{ArgMatches, Command};
use gabbro_core::kernels::smooth::smooth;
use gabbro_core::{bail, Input, Precision, Result, Sample, MAX_DIM};

use crate::cli;

fn rect_id(ax: usize) -> &'static str {
    Box::leak(format!("rect{ax}").into_boxed_str())
}

pub fn command() -> Command {
    let mut cmd = Command::new("smooth").about("Triangle smoothing along any set of axes").long_about(
        "--rectK=r averages axis K with the weights (r-|lag|)/r^2 over lags -(r-1)..r-1, one axis at a \
         time. The edges mirror, so a constant stays exactly constant. The whole input is held in memory, \
         and a working copy beside it. Float or double data; run dd first for anything else.",
    );
    for ax in 1..=MAX_DIM {
        cmd = cmd.arg(
            cli::int(
                rect_id(ax),
                format!("triangle half-width plus one on axis {ax}, in samples; 1 leaves the axis alone [default: 1]"),
            )
            .hide(ax > 3),
        );
    }
    let cmd = cmd.arg(cli::int("repeat", "apply the whole smoothing this many times [default: 1]"));
    cli::common(cmd, "the input")
}

/// An int parameter the C tool holds in an int: positive and at most
/// i32::MAX.
fn positive(m: &ArgMatches, key: &str) -> Result<Option<usize>> {
    match m.get_one::<i64>(key).copied() {
        None => Ok(None),
        Some(v) if v > i32::MAX as i64 => bail!("{key}={v} is not an integer (or is out of range)"),
        Some(v) if v < 1 => bail!("{key}={v} must be positive"),
        Some(v) => Ok(Some(v as usize)),
    }
}

pub fn run(m: &ArgMatches) -> Result<()> {
    let (inputs, output) = cli::files(m, 1)?;
    let mut inp = Input::open(inputs[0].as_deref())?;
    let Some(precision) = Precision::of(inp.header.format) else {
        bail!("real data only; run dd first");
    };
    let shape = inp.header.shape();
    let nd = shape.len();
    for ax in nd + 1..=MAX_DIM {
        if m.get_one::<i64>(rect_id(ax)).is_some() {
            bail!("axis {ax} outside the input's {nd}");
        }
    }
    let mut rect = Vec::with_capacity(nd);
    for ax in 1..=nd {
        rect.push(positive(m, rect_id(ax))?.unwrap_or(1));
    }
    let repeat = positive(m, "repeat")?.unwrap_or(1);
    if inp.header.size().unwrap_or(0) <= 0 {
        bail!("the input holds nothing to smooth");
    }

    match precision {
        Precision::Single => apply::<f32>(m, &inputs, output.as_deref(), &mut inp, &shape, &rect, repeat),
        Precision::Double => apply::<f64>(m, &inputs, output.as_deref(), &mut inp, &shape, &rect, repeat),
    }
}

/// Read, smooth, and write in the input's precision; the output keeps
/// the input's format (xdr stays xdr).
fn apply<T: Sample>(
    m: &ArgMatches,
    inputs: &[Option<PathBuf>],
    output: Option<&Path>,
    inp: &mut Input,
    shape: &[usize],
    rect: &[usize],
    repeat: usize,
) -> Result<()> {
    let mut data = inp.reals::<T>()?;
    smooth(&mut data, shape, rect, repeat)?;

    let mut out = cli::create_output("smooth", m, inputs, output)?;
    out.header.copy_meta(&inp.header, None)?;
    out.write_reals(&data)?;
    out.finish()
}

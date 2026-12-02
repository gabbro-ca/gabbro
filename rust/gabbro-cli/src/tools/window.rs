// gb window: keep a regular subset of every axis.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/window/main.c.

use clap::{Arg, ArgMatches, Command};
use gabbro_core::kernels::window::{axis_window, squeeze, window_axes, window_bytes, AxisSel};
use gabbro_core::{bail, Input, Result, MAX_DIM};

use crate::cli;

pub fn command() -> Command {
    let mut cmd = Command::new("window")
        .about("Keep a window of each axis: first sample, stride, and count, or a coordinate range")
        .long_about(
            "Each output axis starts at o+f*d and is sampled at j*d. An explicit f or n wins over min or \
             max. A window that selects nothing, or reaches outside the input, is refused before the \
             output exists. --rows keeps axis-1 rows of a header table by the names key1=, key2=, ... give \
             them, renamed key1..keym in the output.",
        );
    for ax in 1..=MAX_DIM {
        let id = |s: &str| -> &'static str { Box::leak(format!("{s}{ax}").into_boxed_str()) };
        cmd = cmd
            .arg(cli::int(id("n"), format!("samples to keep on axis {ax}")).hide(ax > 3))
            .arg(cli::int(id("f"), format!("first sample on axis {ax}, 0-based; negative counts from the end")).hide(ax > 3))
            .arg(cli::int(id("j"), format!("stride on axis {ax}")).hide(ax > 3))
            .arg(cli::float(id("min"), format!("smallest coordinate to keep on axis {ax}")).hide(ax > 3))
            .arg(cli::float(id("max"), format!("largest coordinate to keep on axis {ax}")).hide(ax > 3));
    }
    let cmd = cmd
        .arg(
            Arg::new("rows")
                .long("rows")
                .value_delimiter(',')
                .help("axis-1 rows to keep by name, in the order given (needs key1=..keyN=)"),
        )
        .arg(cli::flag("no-squeeze", "keep length-1 axes where they are"));
    cli::common(cmd, "the input")
}

fn sel(m: &ArgMatches, ax: usize) -> AxisSel {
    let i = |k: &str| m.get_one::<i64>(&format!("{k}{ax}")).copied();
    let f = |k: &str| m.get_one::<f64>(&format!("{k}{ax}")).copied();
    AxisSel { f: i("f"), j: i("j"), n: i("n"), min: f("min"), max: f("max") }
}

pub fn run(m: &ArgMatches) -> Result<()> {
    let (inputs, output) = cli::files(m, 1)?;
    let mut inp = Input::open(inputs[0].as_deref())?;
    let axes = inp.header.axes();
    let nd = axes.len();
    for ax in nd + 1..=MAX_DIM {
        if !sel(m, ax).is_empty() {
            bail!("axis {ax} outside the input's {nd}");
        }
    }

    // --rows gathers named rows of axis 1 instead of a regular window
    let names: Option<Vec<String>> = m.get_many::<String>("rows").map(|v| v.cloned().collect());
    let rows: Option<Vec<usize>> = match &names {
        None => None,
        Some(names) => {
            if !sel(m, 1).is_empty() {
                bail!("--rows replaces the window options on axis 1");
            }
            let mut idx = Vec::new();
            for name in names {
                let k = (1..=axes[0].n as usize)
                    .find(|k| inp.header.get(&format!("key{k}")) == Some(name.as_str()))
                    .ok_or_else(|| {
                        gabbro_core::Error::new(format!(
                            "--rows names \"{name}\" but no key1=..key{}= holds it",
                            axes[0].n
                        ))
                    })?;
                idx.push(k - 1);
            }
            if idx.is_empty() {
                bail!("--rows names nothing");
            }
            Some(idx)
        }
    };

    let mut wins = Vec::with_capacity(nd);
    for (i, a) in axes.iter().enumerate() {
        wins.push(axis_window(i + 1, a, &sel(m, i + 1))?);
    }
    if let Some(r) = &rows {
        wins[0] = gabbro_core::kernels::window::Win { f: r[0], j: 1, n: r.len() };
    }
    let mut oax = window_axes(&axes, &wins);
    if !m.get_flag("no-squeeze") {
        oax = squeeze(oax);
    }

    let mut out = cli::create_output("window", m, &inputs, output.as_deref())?;
    match &names {
        Some(names) => {
            out.header.copy_meta(&inp.header, Some("key"))?;
            for (i, name) in names.iter().enumerate() {
                out.header.put_string(&format!("key{}", i + 1), name)?;
            }
        }
        None => out.header.copy_meta(&inp.header, None)?,
    }
    for (i, a) in oax.iter().enumerate() {
        out.header.set_axis(i + 1, a)?;
    }

    let esize = inp.header.esize();
    let nin = inp.header.shape();
    let bytes = inp.bytes()?;
    let result = window_bytes(&bytes, esize, &nin, &wins, rows.as_deref());
    out.write(&result)?;
    out.finish()
}

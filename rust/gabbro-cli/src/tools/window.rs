// gb window: keep a regular subset of every axis.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/window/main.c.

use clap::{Arg, ArgMatches, Command};
use gabbro_core::kernels::window::{window_bytes, window_meta, AxisSel};
use gabbro_core::{bail, Input, Meta, Result, MAX_DIM};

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
    let meta = Meta::of(&inp.header);
    let axes = &meta.axes;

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
            Some(idx)
        }
    };

    let sels: Vec<AxisSel> = (1..=MAX_DIM).map(|ax| sel(m, ax)).collect();
    let (wins, mut ometa) = window_meta(&meta, &sels, rows.as_deref(), !m.get_flag("no-squeeze"))?;
    if let Some(names) = &names {
        ometa.remove_prefix("key");
        for (i, name) in names.iter().enumerate() {
            ometa.set_str(&format!("key{}", i + 1), name)?;
        }
    }

    let mut out = cli::create_output("window", m, &inputs, output.as_deref())?;
    out.header.set_format(inp.header.format);
    ometa.apply(&mut out.header)?;

    let esize = inp.header.esize();
    let nin = inp.header.shape();
    let bytes = inp.bytes()?;
    let result = window_bytes(&bytes, esize, &nin, &wins, rows.as_deref());
    out.write(&result)?;
    out.finish()
}

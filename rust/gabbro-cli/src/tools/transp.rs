// gb transp: swap two axes of a hypercube.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/transp/main.c and gbcli_mem_budget in
// src/cli/gbutil.c.

use clap::{ArgMatches, Command};
use gabbro_core::io::{Reader, Sink, Source, Writer};
use gabbro_core::fmt::fmt_double;
use gabbro_core::kernels::transp::{parse_plane, transp_chunked, transp_meta, Plan};
use gabbro_core::pipeline::{steps, Step};
use gabbro_core::{bail, Result};

use crate::cli;

/// The most output held at once, whatever the budget allows.
const CHUNK_MAX: usize = 64 << 20;

pub fn command() -> Command {
    let cmd = Command::new("transp")
        .about("Swap two axes of a hypercube")
        .long_about(
            "The axes trade places whole: n, d, o, label, and unit move together. Naming an axis past the \
             input's last treats it as length one, so --plane 13 on a 2-D file makes a 3-D one. An RSF file \
             input is memory-mapped and the output written in order, in pieces within --mem. Anything else \
             (a pipe, a zarr store, an arrow stream) is read in order, one slab of the axes up to the higher \
             swapped one at a time, and refused when that slab does not fit --mem.",
        )
        .arg(cli::int("plane", "the two axes to swap, as two digits, e.g. 13 [default: 12]"))
        .arg(cli::float(
            "mem",
            "gigabytes the tool may hold at once [default: 70 percent of the tightest of the cgroup, SLURM, \
             and node limits]",
        ));
    cli::common(cmd, "the input")
}

/// Bytes the tool may hold: --mem in gigabytes, else 70 percent of the
/// tightest known limit, never under 64 MiB.
fn mem_budget(m: &ArgMatches) -> Result<u64> {
    if let Some(&gb) = m.get_one::<f64>("mem") {
        if gb.is_nan() || gb <= 0.0 {
            bail!("mem={} must be positive, in gigabytes", fmt_double(gb));
        }
        return Ok((gb * 1073741824.0) as u64);
    }
    Ok(gabbro_core::mem::default_budget())
}

/// The step for a chain: the whole cube in memory (gb transp itself
/// streams a file through within --mem instead).
pub fn step(m: &ArgMatches) -> Result<Step> {
    let (a, b) = parse_plane(m.get_one::<i64>("plane").copied().unwrap_or(12))?;
    steps::transp_step(a, b)
}

pub fn run(m: &ArgMatches) -> Result<()> {
    let (pa, pb) = parse_plane(m.get_one::<i64>("plane").copied().unwrap_or(12))?;
    let budget = mem_budget(m)?;

    let (inputs, output) = cli::files(m, 1)?;
    let mut inp = Reader::open(inputs[0].as_deref())?;
    let (meta, fmt) = (inp.meta(), inp.format());
    // an axis named past the input's last is read as the header gave it
    // (a stray d3= without n3= still counts), or as a unit axis
    let mut shape = meta.counts();
    shape.extend((shape.len()..pb).map(|k| meta.beyond.get(k - meta.axes.len()).map_or(1, |a| a.n)));
    let esize = fmt.esize();
    if shape.iter().product::<usize>() == 0 || esize == 0 {
        bail!("the input holds nothing to move");
    }

    // an RSF file is mapped and read out of order; anything else (a pipe,
    // a store, an arrow stream) is read in order, one outer slab (every
    // axis up to b) at a time, which must fit the budget
    let mapped = matches!(&inp, Reader::Rsf(i) if i.mapped().is_some());
    let plan = Plan::new(&shape, pa, pb);
    let slab = (plan.run * plan.na * plan.mid * plan.nb) as u128 * esize as u128;
    if !mapped && slab > budget as u128 {
        bail!("the input does not fit mem= and is read in order; name a file (an RSF file is mapped and read out of order)");
    }
    // the output piece: within the budget (less the slab), capped
    let room = if mapped { budget as u128 } else { budget as u128 - slab };
    let chunk = room.min(CHUNK_MAX as u128).max(1) as usize;

    let mut out = Writer::create(output.as_deref(), cli::layout(m), &inp.files())?;
    if let Some(note) = out.note() {
        eprintln!("gb transp: {note}");
    }
    let mut out_meta = transp_meta(&meta, pa, pb);
    out_meta.history.push(cli::stamp("transp", m, &inputs));
    // the writer may take the samples in another byte order (a store or a
    // stream holds xdr floats native); transp moves whole elements, so
    // each piece is swapped on the way out
    let swap = out.start(&out_meta, fmt)? != fmt;
    let mut emit = |c: &[u8]| -> Result<()> {
        if !swap {
            return out.write(c);
        }
        let mut v = c.to_vec();
        v.chunks_exact_mut(esize).for_each(<[u8]>::reverse);
        out.write(&v)
    };

    let sub = [plan.run, plan.na, plan.mid, plan.nb];
    match &mut inp {
        Reader::Rsf(i) if mapped => transp_chunked(i.mapped().unwrap_or_default(), esize, &shape, pa, pb, chunk, &mut emit)?,
        _ => {
            let mut buf = vec![0u8; slab as usize];
            for _ in 0..plan.outer {
                inp.read(&mut buf)?;
                transp_chunked(&buf, esize, &sub, 2, 4, chunk, &mut emit)?;
            }
        }
    }
    out.finish()
}

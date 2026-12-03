// gb transp: swap two axes of a hypercube.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/transp/main.c and gbcli_mem_budget in
// src/cli/gbutil.c.

use clap::{ArgMatches, Command};
use gabbro_core::fmt::fmt_double;
use gabbro_core::kernels::transp::{transp_chunked, transp_meta, Plan};
use gabbro_core::pipeline::{steps, Step};
use gabbro_core::{bail, Input, Result, MAX_DIM};

use crate::cli;

/// The most output held at once, whatever the budget allows.
const CHUNK_MAX: usize = 64 << 20;

pub fn command() -> Command {
    let cmd = Command::new("transp")
        .about("Swap two axes of a hypercube")
        .long_about(
            "The axes trade places whole: n, d, o, label, and unit move together. Naming an axis past the \
             input's last treats it as length one, so --plane 13 on a 2-D file makes a 3-D one. A file input \
             is memory-mapped and the output written in order, in pieces within --mem. A pipe is read one \
             slab of the axes up to the higher swapped one at a time, and refused when that slab does not \
             fit --mem.",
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
    let plane = m.get_one::<i64>("plane").copied().unwrap_or(12);
    if !(10..=99).contains(&plane) {
        bail!("plane={plane} is not two distinct axes");
    }
    steps::transp_step((plane / 10) as usize, (plane % 10) as usize)
}

pub fn run(m: &ArgMatches) -> Result<()> {
    let plane = m.get_one::<i64>("plane").copied().unwrap_or(12);
    let (pa, pb) = (plane / 10, plane % 10);
    let max = MAX_DIM as i64;
    if pa < 1 || pa > max || pb < 1 || pb > max || pa == pb || plane > 99 {
        bail!("plane={plane} is not two distinct axes");
    }
    let (pa, pb) = (pa.min(pb) as usize, pa.max(pb) as usize);
    let budget = mem_budget(m)?;

    let (inputs, output) = cli::files(m, 1)?;
    let mut inp = Input::open(inputs[0].as_deref())?;
    // an axis named past the input's last is read from the header as C
    // reads it (a stray d3= without n3= still counts), then swapped
    let mut meta = inp.header.meta();
    while meta.axes.len() < pb {
        meta.axes.push(inp.header.axis(meta.axes.len() + 1));
    }
    let shape = meta.counts();
    let esize = inp.header.esize();
    if inp.header.size().unwrap_or(0) <= 0 || esize == 0 {
        bail!("the input holds nothing to move");
    }

    // a pipe is moved one outer slab (every axis up to b) at a time, as C
    // does when that fits; past the budget only a file will do
    let plan = Plan::new(&shape, pa, pb);
    let slab = (plan.run * plan.na * plan.mid * plan.nb) as u128 * esize as u128;
    if inp.mapped().is_none() && slab > budget as u128 {
        bail!("the input does not fit mem= and a pipe cannot be read out of order; name a file");
    }
    // the output piece: within the budget (less the pipe's slab), capped
    let room = if inp.mapped().is_some() { budget as u128 } else { budget as u128 - slab };
    let chunk = room.min(CHUNK_MAX as u128).max(1) as usize;

    let mut out = cli::create_output("transp", m, &inputs, output.as_deref())?;
    out.header.set_format(inp.header.format);
    out.header.set_meta(&transp_meta(&meta, pa, pb))?;

    let sub = [plan.run, plan.na, plan.mid, plan.nb];
    match inp.mapped() {
        Some(src) => transp_chunked(src, esize, &shape, pa, pb, chunk, |c| out.write(c))?,
        None => {
            let mut buf = vec![0u8; slab as usize];
            for _ in 0..plan.outer {
                inp.read_exact(&mut buf)?;
                transp_chunked(&buf, esize, &sub, 2, 4, chunk, |c| out.write(c))?;
            }
        }
    }
    out.finish()
}

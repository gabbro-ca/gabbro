// gb transp: swap two axes of a hypercube.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/transp/main.c and gbcli_mem_budget in
// src/cli/gbutil.c.

use clap::ArgMatches;
use gabbro_core::io::{Nans, Reader, Sink, Source};
use gabbro_core::kernels::transp::{Plan, Plane, transp_meta};
use gabbro_core::pipeline::{Step, steps};
use gabbro_core::{Result, bail};

use crate::cli;
use crate::tools::ToolArgs;

/// The most output held at once, whatever the budget allows.
const CHUNK_MAX: usize = 64 << 20;

/// Swap two axes of a hypercube
#[derive(clap::Parser)]
#[command(
    name = "transp",
    allow_negative_numbers = true,
    long_about = "The axes trade places whole: n, d, o, label, and unit move together. Naming an axis past the \
                  input's last treats it as length one, so --plane=13 on a 2-D file makes a 3-D one. An RSF file \
                  input is memory-mapped and the output written in order, in pieces within --mem. Anything else \
                  (a pipe, a zarr store, an arrow stream) is read in order, one slab of the axes up to the higher \
                  swapped one at a time, and refused when that slab does not fit --mem."
)]
pub struct Args {
    /// the two axes to swap, as two digits (13) or two numbers (1,12) [default: 12]
    #[arg(long, value_parser = |s: &str| s.parse::<Plane>().map_err(|e| e.to_string()))]
    pub plane: Option<Plane>,
    /// gigabytes the tool may hold at once; a read of a compressed zarr input, a row of chunks, is held to it
    /// too [default: 70 percent of the tightest of the cgroup, SLURM, and node limits]
    #[arg(long)]
    pub mem: Option<f64>,
    #[command(flatten)]
    pub common: cli::Common,
}

/// Bytes the tool may hold: --mem in gigabytes, else 70 percent of the
/// tightest known limit, never under 64 MiB.
fn mem_budget(mem: Option<f64>) -> Result<u64> {
    if let Some(gb) = mem {
        if gb.is_nan() || gb <= 0.0 {
            bail!("mem={gb} must be positive, in gigabytes");
        }
        return Ok((gb * 1073741824.0) as u64);
    }
    Ok(gabbro_core::mem::default_budget())
}

/// The step for a chain is the whole cube in memory; gb transp itself
/// streams a file through within --mem instead.
impl ToolArgs for Args {
    const NAME: &'static str = "transp";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn mem(&self) -> Option<f64> {
        self.mem
    }

    fn step(&self) -> Result<Step> {
        Ok(steps::transp_step(self.plane.unwrap_or_default()))
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        let plane = self.plane.unwrap_or_default();
        let budget = mem_budget(self.mem)?;

        let (inputs, output) = self.common.files(1)?;
        let mut inp = Reader::open_within(inputs[0].as_deref(), Some(budget))?;
        for note in inp.notes() {
            eprintln!("transp: {note}");
        }
        let (meta, dtype) = (inp.meta(), inp.dtype());
        // an axis named past the input's last is a unit one
        let mut shape = meta.counts();
        shape.resize(shape.len().max(plane.hi()), 1);
        let esize = dtype.size();
        if shape.iter().product::<usize>() == 0 {
            // no samples to move: the step writes the swapped header alone
            return cli::run_step_on(Self::NAME, m, &self.common, self.mem, self.step()?, inp);
        }

        // an RSF file of native samples is mapped and read out of order;
        // anything else (a pipe, a store, an arrow stream, xdr) is read in
        // order, one outer slab (every axis up to b) at a time, which must fit
        // the budget
        let mapped = matches!(&inp, Reader::Rsf(i) if i.mapped().is_some());
        let plan = Plan::new(&shape, plane);
        let slab = (plan.run * plan.na * plan.mid * plan.nb) as u128 * esize as u128;
        if !mapped && slab > budget as u128 {
            bail!(
                "the input does not fit mem= and is read in order; name a file (an RSF file of native samples is mapped and read out of order)"
            );
        }
        // the output piece: within the budget (less the slab), capped
        let room = if mapped {
            budget as u128
        } else {
            budget as u128 - slab
        };
        let chunk = room.min(CHUNK_MAX as u128).max(1) as usize;

        let mut out_meta = transp_meta(&meta, plane);
        out_meta.history.push(cli::stamp(Self::NAME, m, &inputs));
        let mut out = self
            .common
            .writer(output.as_deref(), &out_meta, dtype, &inp.files())?;
        if let Some(note) = out.note() {
            eprintln!("transp: {note}");
        }
        // samples moved, not computed: each NaN keeps its bits
        out.nans(Nans::Kept);
        out.start(&out_meta, dtype)?;
        let mut emit = |c: &[u8]| out.write(c);

        let sub = [plan.run, plan.na, plan.mid, plan.nb];
        match &mut inp {
            Reader::Rsf(i) if mapped => {
                plan.transpose_chunked(i.mapped().unwrap_or_default(), esize, chunk, &mut emit)?
            }
            _ => {
                let mut buf = vec![0u8; slab as usize];
                for _ in 0..plan.outer {
                    inp.read(&mut buf)?;
                    Plan::new(&sub, Plane::new(2, 4)?)
                        .transpose_chunked(&buf, esize, chunk, &mut emit)?;
                }
            }
        }
        inp.end()?;
        out.finish()
    }
}

// gb velan: semblance velocity analysis of a CMP gather.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/velan/main.c.

use std::path::{Path, PathBuf};

use clap::ArgMatches;
use gabbro_core::io::Reader;
use gabbro_core::kernels::quantile::Notes;
use gabbro_core::kernels::velan::Velan;
use gabbro_core::pipeline::{self, steps, Pipeline, Step};
use gabbro_core::{bail, Result};

use crate::cli;
use crate::tools::ToolArgs;

/// Semblance velocity analysis of a CMP gather
#[derive(clap::Parser)]
#[command(
    name = "velan",
    allow_negative_numbers = true,
    long_about = "For each trial velocity the gather is moveout-corrected as nmo would, and axis 2 becomes \
                  velocity: the panel holds the semblance of Neidell and Taner, the squared stack over the \
                  energy, summed across offset and over a window of 2 rect - 1 samples around each time \
                  (clipped at the ends, agc's convention). A flat event scores one at its own velocity and less \
                  elsewhere; a window with no energy scores zero, not nan. --v0, --dv and --nv lay out the \
                  velocity axis and must all be given, positive; --rect is 5 unless said. The gather's grammar \
                  is nmo's: time on axis 1 starting at or after zero, offset on axis 2; a third axis means one \
                  panel per gather. The whole gather is held in memory, and the panel beside it. Float or \
                  double data; run dd first for anything else. The stack, the energy and their sums are double \
                  either way, and the panel keeps the gather's type: double in, double out. With a double \
                  gather each window is summed from its own samples alone, so a quiet window late in a \
                  decaying trace keeps double accuracy; a float gather's window sums are differences of running \
                  sums over the whole trace and lose accuracy there.\n\n\
                  When axis 2 is still the trace number of a SEG-Y or SU read (label2=\"Trace\" and no unit2), \
                  the tool says so in one line on stderr and runs on it as it is, o2 and d2 taken for the \
                  offsets; put o2= d2= label2=Offset unit2= sets the offsets first, or --x gives them, and then \
                  nothing is said.\n\n\
                  Offsets that are not a regular spread come from --x, a float or double file of one offset per \
                  trace, n2 of them in trace order: they replace o2 + j d2 for every gather of the input, and o2 \
                  and d2 are then not read. The panel's velocity unit is then unit1 of --x over unit1, in place \
                  of unit2 over unit1. A file that holds other than n2 offsets is refused, naming both counts, \
                  and so is one that holds a nan or inf."
)]
pub struct Args {
    /// first trial velocity, in offset units per time unit; must be given and positive
    #[arg(long)]
    pub v0: Option<f64>,
    /// trial velocity step, in offset units per time unit; must be given and positive
    #[arg(long)]
    pub dv: Option<f64>,
    /// how many trial velocities; must be given and positive
    #[arg(long)]
    pub nv: Option<i32>,
    /// semblance window half-width plus one on the time axis [default: 5]
    #[arg(long)]
    pub rect: Option<i32>,
    /// a float or double file of one offset per trace, in place of o2 + j d2; a count other than n2 is refused
    #[arg(long, value_name = "FILE")]
    pub x: Option<PathBuf>,
    #[command(flatten)]
    pub common: cli::Common,
}

impl Args {
    fn step_with(&self, notes: Notes) -> Result<Step> {
        let (Some(v0), Some(dv), Some(nv)) = (self.v0, self.dv, self.nv) else {
            bail!("--v0, --dv, and --nv lay out the velocity axis; all three are needed")
        };
        let v = Velan { v0, dv, nv: nv.into(), rect: self.rect.unwrap_or(5).into() };
        steps::velan(v, self.x.clone(), notes)
    }

    /// Refuses an output that is the file --x names (or a link to it), in
    /// the sentence of an output that is also an input.
    fn output_is_not_x(&self, output: Option<&Path>) -> Result<()> {
        let (Some(o), Some(x)) = (output, self.x.as_deref()) else { return Ok(()) };
        let same = o == x
            || matches!((std::fs::canonicalize(o), std::fs::canonicalize(x)), (Ok(a), Ok(b)) if a == b);
        if same {
            bail!(
                "output '{}' is also an input; a tool cannot read and overwrite one file. write to another name, \
                 then mv",
                o.display()
            );
        }
        Ok(())
    }
}

/// The whole input at once, as the C tool holds it; a trace-number axis 2
/// taken for offsets is said once the input is read. An output that is
/// the --x file is refused as C refuses it: before anything else when
/// --out or -o names it, and once the input's checks are made when it is
/// named by position.
impl ToolArgs for Args {
    const NAME: &'static str = "velan";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        self.step_with(Notes::default())
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        let (inputs, output) = self.common.files(1)?;
        if self.common.out.is_some() || self.common.o.is_some() {
            self.output_is_not_x(output.as_deref())?;
        }
        let notes = Notes::default();
        let step = self.step_with(notes.clone())?;
        let mut inp = Reader::open(inputs[0].as_deref())?;
        for note in inp.notes() {
            eprintln!("velan: {note}");
        }
        let mut p = Pipeline::new();
        p.push(Self::NAME, step, cli::stamp(Self::NAME, m, &inputs));
        let plan = p.plan(&inp.meta(), inp.dtype())?;
        self.output_is_not_x(output.as_deref())?;
        let mut out = self.common.writer(output.as_deref(), plan.meta(), plan.dtype(), &inp.files())?;
        if let Some(note) = out.note() {
            eprintln!("velan: {note}");
        }
        let done = pipeline::run_files(plan, &mut inp, &mut out);
        for line in notes.take() {
            eprintln!("velan: {line}");
        }
        done?;
        out.finish()
    }
}

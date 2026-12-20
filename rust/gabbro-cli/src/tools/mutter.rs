// gb mutter: mute above or below a linear time-offset line, or a time
// given per trace.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/mutter/main.c.

use std::path::{Path, PathBuf};

use clap::ArgMatches;
use gabbro_core::kernels::mutter::{Taper, Weight};
use gabbro_core::kernels::quantile::Notes;
use gabbro_core::kernels::spike::num;
use gabbro_core::pipeline::steps::{self, MuteBy};
use gabbro_core::pipeline::Step;
use gabbro_core::{bail, Result};

use crate::cli;
use crate::tools::quantile::run_noted;
use crate::tools::ToolArgs;

/// Mute above or below a linear time-offset line, or a time given per trace
#[derive(clap::Parser)]
#[command(
    name = "mutter",
    allow_negative_numbers = true,
    long_about = "The mute line is t(x) = t0 + slope |x - x0|, with t the axis-1 coordinate and x the axis-2 \
                  coordinate; --v0 is the same line said as a velocity, slope = 1/v0, and the two spellings do \
                  not mix. The default zeroes every sample before the line (an outer mute; a sample exactly on \
                  it is kept), --inner zeroes every sample after it. --tlen widens the cut into a taper over \
                  that much of the time axis, from zero on the line to one tlen past it, linear unless --taper \
                  says otherwise. A call that names no line (neither --t0, --slope, nor --v0) is refused, as is \
                  an input without an axis 2 to carry offsets, and so is a --t0, --x0, --slope, --v0, or --tlen \
                  that is nan or inf. The traces stream through a block at a time. Float or double data; run dd \
                  first for anything else. The weights are double either way, and the output keeps the input's \
                  type.\n\n\
                  When axis 2 is still the trace number of a SEG-Y or SU read (label2=\"Trace\" and no unit2), \
                  the tool says so in one line on stderr and runs on it as it is, o2 and d2 taken for the \
                  offsets; put o2= d2= label2=Offset unit2= sets the offsets first, or --x gives them, and then \
                  nothing is said.\n\n\
                  Offsets that are not a regular spread come from --x, a float or double file of one offset per \
                  trace, n2 of them in trace order: they replace o2 + j d2 for every gather of the input. --x0 \
                  is still an offset, the centre of the line. A file that holds other than n2 offsets is \
                  refused, and so is one that holds a nan or inf.\n\n\
                  A mute that follows picks is no line: --tmute names a float or double file of one mute time \
                  per trace, in axis-1 units, which takes the place of the line for that trace. It holds a time \
                  for every trace of the input (n2 n3 ...), or n2 of them, used again for every gather; any \
                  other count is refused, as is a nan or inf time. It does not mix with the line: --t0, \
                  --slope, --v0, --x0 or --x beside it is refused. --taper=cosine shapes the taper as \
                  0.5 (1 - cos(pi u)), u running from zero on the line to one tlen past it, where the default \
                  --taper=linear is u itself."
)]
pub struct Args {
    /// the mute time at x = x0, in axis-1 units [default: 0]
    #[arg(long)]
    pub t0: Option<f64>,
    /// the line's slope in time per offset unit; --v0 says the same as a velocity [default: 0]
    #[arg(long)]
    pub slope: Option<f64>,
    /// the line's slope as a velocity, slope = 1/v0; not with --slope
    #[arg(long)]
    pub v0: Option<f64>,
    /// the offset the line is centred on, in axis-2 units; the line uses |x - x0| [default: 0]
    #[arg(long)]
    pub x0: Option<f64>,
    /// taper length past the line, in axis-1 units, shaped by --taper; 0 cuts sharp [default: 0]
    #[arg(long)]
    pub tlen: Option<f64>,
    /// zero after the line instead of before it
    #[arg(long)]
    pub inner: bool,
    /// a float or double file of one offset per trace, in place of o2 + j d2; a count other than n2 is
    /// refused
    #[arg(long, value_name = "FILE")]
    pub x: Option<PathBuf>,
    /// a float or double file of one mute time per trace, in axis-1 units, in place of the line: every
    /// trace's time (n2 n3 ...), or n2 used for every gather
    #[arg(long, value_name = "FILE")]
    pub tmute: Option<PathBuf>,
    /// the shape of the --tlen taper: linear rises as u, cosine as 0.5 (1 - cos(pi u)) [default: linear]
    #[arg(long, value_parser = ["linear", "cosine"])]
    pub taper: Option<String>,
    #[command(flatten)]
    pub common: cli::Common,
}

/// Whether two names are one file: the same name, or one file once
/// links and dots are resolved.
fn same_file(a: &Path, b: &Path) -> bool {
    a == b
        || match (std::fs::canonicalize(a), std::fs::canonicalize(b)) {
            (Ok(x), Ok(y)) => x == y,
            _ => false,
        }
}

/// The refusal of an output that is a file a side option reads
/// (`--x=a.rsf --out=a.rsf`), made before anything is opened, in the
/// sentence of an output that is an input, as the C front end makes it
/// for a parameter whose tool.toml says file = "in".
pub(crate) fn side_clash(common: &cli::Common, sides: &[Option<&Path>]) -> Result<()> {
    let (_, output) = common.files(1)?;
    if let Some(o) = &output
        && sides.iter().flatten().any(|s| same_file(s, o))
    {
        bail!(
            "output '{}' is also an input; a tool cannot read and overwrite one file. write to another name, \
             then mv",
            o.display()
        );
    }
    Ok(())
}

/// A value the mute computes with: nan or inf is refused.
fn finite(key: &str, v: f64) -> Result<f64> {
    if !v.is_finite() {
        bail!("--{key}={} is not finite", num(v));
    }
    Ok(v)
}

impl Args {
    /// The mute these options say, checked in the C tool's order; a
    /// --taper that shapes nothing is said on stderr.
    fn mute(&self) -> Result<(MuteBy, Weight)> {
        let line = self.t0.is_some() || self.slope.is_some() || self.v0.is_some();
        if self.tmute.is_some() && (line || self.x0.is_some() || self.x.is_some()) {
            bail!(
                "a mute time file and a mute line do not mix; give --tmute alone, or --t0, --slope, --v0, --x0, \
                 --x without it"
            );
        }
        if self.v0.is_some() && self.slope.is_some() {
            bail!("--slope and --v0 say the same line twice; use one");
        }
        if self.tmute.is_none() && !line {
            bail!("no --t0, --slope, or --v0 names a mute line");
        }
        let t0 = finite("t0", self.t0.unwrap_or(0.0))?;
        let x0 = finite("x0", self.x0.unwrap_or(0.0))?;
        let tlen = finite("tlen", self.tlen.unwrap_or(0.0))?;
        let slope = match self.v0 {
            Some(v0) => {
                if finite("v0", v0)? == 0.0 {
                    bail!("--v0=0 is not a velocity");
                }
                1.0 / v0
            }
            None => finite("slope", self.slope.unwrap_or(0.0))?,
        };
        if tlen < 0.0 {
            bail!("--tlen={} must not be negative", num(tlen));
        }
        let taper = if self.taper.as_deref() == Some("cosine") { Taper::Cosine } else { Taper::Linear };
        if let Some(name) = &self.taper
            && tlen == 0.0
        {
            eprintln!("mutter: --taper={name} shapes nothing without --tlen; the cut is sharp");
        }
        let by = match &self.tmute {
            Some(p) => MuteBy::Times(p.clone()),
            None => MuteBy::Line { t0, slope, x0, x: self.x.clone() },
        };
        Ok((by, Weight { tlen, inner: self.inner, taper }))
    }
}

/// Trace by trace, a block at a time; the side files are read whole
/// once the input is open, and a trace-number axis 2 is said before the
/// output exists.
impl ToolArgs for Args {
    const NAME: &'static str = "mutter";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        let (by, w) = self.mute()?;
        Ok(steps::mutter(by, w, Notes::default()))
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        side_clash(&self.common, &[self.x.as_deref(), self.tmute.as_deref()])?;
        let (by, w) = self.mute()?;
        let notes = Notes::default();
        run_noted(Self::NAME, m, &self.common, steps::mutter(by, w, notes.clone()), &notes)
    }
}

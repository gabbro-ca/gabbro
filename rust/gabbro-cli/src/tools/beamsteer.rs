// gb beamsteer: the plane-wave dip spectrum of each window, semblance over
// a slowness grid.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/beamsteer/main.c.

use std::num::NonZeroUsize;
use std::path::PathBuf;

use clap::ArgMatches;
use gabbro_core::kernels::beamsteer::{Beamsteer, PMAX};
use gabbro_core::pipeline::{Step, steps};
use gabbro_core::{Positive, Result, bail};

use crate::cli;
use crate::tools::ToolArgs;

/// The plane-wave dip spectrum of each window: semblance over a slowness grid
#[derive(clap::Parser)]
#[command(
    name = "beamsteer",
    allow_negative_numbers = true,
    long_about = "Beam steering after Cole (1995). The input is a windowed volume, time on axis 1, receivers on \
                  axis 2, windows on axis 3, and --recs holds the receiver coordinates: float or double, n1 = 2 \
                  (x then y, in meters), n2 = receivers. For every point of a square grid of horizontal slowness \
                  p = (px, py), each from -pmax to pmax over --np points (odd, so the grid has a center at zero), \
                  the beam undoes the plane-wave delay p . (x_j - x_0) of every receiver in the frequency domain, \
                  exact for fractional delays, and sums the traces. The panel is the beam's energy over the mean \
                  trace energy, the semblance, one for a noise-free plane wave at its own slowness and less \
                  elsewhere, summed over the bins from --fmin to --fmax. x_0 is the receivers' centroid, or --ref \
                  names one (0-based); either way it drops out of the semblance. p points along propagation: a \
                  wave that reaches receiver j at t0 + p . (x_j - x_0) peaks at p, and its backazimuth is p \
                  reversed. The header records it as beamsteer_slowness=propagation. Output: px on axis 1, py on \
                  axis 2, in s/m, one panel per window on axis 3, or --stack sums the panels into one. Each \
                  window's own circular transform is used; taper first when wrap matters. A window at a time is \
                  held, or the whole input under --stack. Float or double data, and the output keeps the input's \
                  type; the sums are double either way, --stack's too, and each panel is rounded once. --recs is \
                  a table of coordinates, so its type does not set the output's, and one that holds a nan or an \
                  infinity is refused. Run dd first for anything else."
)]
pub struct Args {
    /// receiver coordinates: float or double, n1 = 2 (x, y in meters), n2 = receivers; must be given
    #[arg(long, value_name = "FILE")]
    pub recs: Option<PathBuf>,
    /// the grid's half-width in slowness, s/m; must be given and positive
    #[arg(long, value_parser = cli::positive)]
    pub pmax: Option<Positive>,
    /// grid points per slowness axis; odd, at least 3 [default: 51]
    #[arg(long, value_parser = cli::count)]
    pub np: Option<NonZeroUsize>,
    /// the lowest frequency summed, Hz [default: 0]
    #[arg(long)]
    pub fmin: Option<f64>,
    /// the highest frequency summed, Hz [default: Nyquist]
    #[arg(long)]
    pub fmax: Option<f64>,
    /// the reference receiver's index, 0-based [default: the centroid]; the panel does not depend on it
    #[arg(id = "ref", long = "ref", value_name = "INDEX", value_parser = index)]
    pub reference: Option<usize>,
    /// sum the panels over the windows into one
    #[arg(long)]
    pub stack: bool,
    #[command(flatten)]
    pub common: cli::Common,
}

/// clap's value parser for --ref: an index from zero, a negative one
/// refused with the way to ask for the centroid.
fn index(s: &str) -> std::result::Result<usize, String> {
    let n: i128 = s
        .trim()
        .parse()
        .map_err(|_| format!("'{s}' is not an index"))?;
    if n < 0 {
        return Err(format!("{n} is negative; leave out --ref for the centroid"));
    }
    usize::try_from(n).map_err(|_| format!("{n} is past any receiver"))
}

/// Grid points per slowness axis when --np is not given.
const NP: NonZeroUsize = NonZeroUsize::new(51).unwrap();

impl Args {
    fn steer(&self) -> Result<(Beamsteer, PathBuf)> {
        let Some(recs) = self.recs.clone() else {
            bail!("--recs must be given, the receiver coordinates")
        };
        let Some(pmax) = self.pmax else {
            bail!("{PMAX}")
        };
        let b = Beamsteer {
            pmax,
            np: self.np.unwrap_or(NP),
            fmin: self.fmin.unwrap_or(0.0),
            fmax: self.fmax,
            reference: self.reference,
        };
        Ok((b, recs))
    }
}

/// A window at a time, or with --stack the whole input; an output that is
/// the --recs file is refused before anything is read.
impl ToolArgs for Args {
    const NAME: &'static str = "beamsteer";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        let (b, recs) = self.steer()?;
        steps::beamsteer(b, recs, self.stack)
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        cli::run_sided(Self::NAME, m, &self.common, &[self.recs.as_deref()], |_| {
            self.step()
        })
    }
}

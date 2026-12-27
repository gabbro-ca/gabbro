// gb dispersion: a gather to a frequency by phase-velocity panel, the
// phase-shift transform.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/dispersion/main.c.

use std::num::NonZeroUsize;
use std::path::PathBuf;

use clap::ArgMatches;
use clap::builder::{PossibleValuesParser, TypedValueParser};
use gabbro_core::kernels::dispersion::{Branch, Dispersion};
use gabbro_core::kernels::quantile::Notes;
use gabbro_core::pipeline::{Step, steps};
use gabbro_core::{Result, bail};

use crate::cli;
use crate::tools::ToolArgs;

/// A gather to a frequency by phase-velocity panel, the phase-shift transform
#[derive(clap::Parser)]
#[command(
    name = "dispersion",
    allow_negative_numbers = true,
    long_about = "The phase-shift transform of Park, Miller and Xia (1998). The input is a shot or virtual-shot \
                  gather, time on axis 1 from the source (a gather whose axis 1 starts before zero is refused, \
                  since a two-sided lag gather's acausal lags would be taken for arrivals: window --min=1=0 first) \
                  and traces at offsets on axis 2. The offsets are o2 + j d2, or --x gives them, a float or double \
                  file of one offset per trace, so an irregular gather needs no resampling. A volume (gathers on \
                  axis 3 and up) gives a panel per gather, in parallel, each the one its gather gives alone; --x \
                  then holds a row per gather or one for all, and a nan offset leaves its trace out. Each trace is \
                  transformed along time, its spectrum divided by its magnitude (--no-norm keeps the amplitudes), \
                  multiplied by exp(+i w |x| / c) for every trial phase velocity c, and the traces summed; the \
                  panel is the magnitude of that sum over the count of traces live at that frequency (whose \
                  spectrum is not zero there), one in [0, 1] where a mode travels at c. The fewest live at any \
                  frequency of any gather is written to the header as dispersion_live=, and the norms as \
                  dispersion_norm= and dispersion_fnorm=. Offsets enter by magnitude; where they carry both signs, \
                  --offsets says which to image: fold both branches by |x|, causal the positive offsets, acausal \
                  the negative. The velocity axis runs from --vmin to --vmax in --nv steps, uniform in velocity; \
                  the frequency axis keeps the transform's bins from --fmin to --fmax, and --pad zero-pads the \
                  transform for a finer one. --fnorm divides each frequency row by its maximum, for display; pick \
                  from the panel without it. Fewer than two traces, two traces at one offset, an empty band, or a \
                  missing --vmin, --vmax or --nv is refused. Without --x an axis 2 that carries no unit is still \
                  read as the offsets, and one line on stderr says so. The whole input is held, since the header's \
                  live count is over every gather. Float or double data; the panel is computed and --fnorm divided \
                  in double, rounded once to the gather's type. Run dd first for anything else."
)]
pub struct Args {
    /// the lowest phase velocity of the panel, in offset units per time unit; must be given
    #[arg(long)]
    pub vmin: Option<f64>,
    /// the highest phase velocity; must be given and exceed --vmin
    #[arg(long)]
    pub vmax: Option<f64>,
    /// phase velocities from --vmin to --vmax, uniform in velocity; must be given, at least 2
    #[arg(long, value_parser = cli::count)]
    pub nv: Option<NonZeroUsize>,
    /// the lowest frequency kept, in cycles per time unit [default: 0]
    #[arg(long)]
    pub fmin: Option<f64>,
    /// the highest frequency kept, in cycles per time unit [default: Nyquist]
    #[arg(long)]
    pub fmax: Option<f64>,
    /// a float or double file of one offset per trace, in place of o2 and d2; for a volume a row per gather or one row for every gather; a nan offset leaves its trace out
    #[arg(long, value_name = "FILE")]
    pub x: Option<PathBuf>,
    /// which branch of a two-sided gather to image; required when the offsets carry both signs
    #[arg(long, value_parser = PossibleValuesParser::new(Branch::NAMES).try_map(|s| s.parse::<Branch>()))]
    pub offsets: Option<Branch>,
    /// keep each trace's amplitudes rather than dividing its spectrum by its magnitude
    #[arg(id = "no-norm", long = "no-norm")]
    pub no_norm: bool,
    /// divide each frequency row of the panel by its maximum, for display
    #[arg(long)]
    pub fnorm: bool,
    /// transform length; longer than n1 zero-pads for a finer frequency axis [default: n1]
    #[arg(long, value_parser = cli::count)]
    pub pad: Option<NonZeroUsize>,
    #[command(flatten)]
    pub common: cli::Common,
}

impl Args {
    fn step_with(&self, notes: Notes) -> Result<Step> {
        let (Some(vmin), Some(vmax)) = (self.vmin, self.vmax) else {
            bail!("--vmin and --vmax must be given")
        };
        let Some(nv) = self.nv else {
            bail!("--nv must be given, the count of phase velocities")
        };
        let d = Dispersion {
            vmin,
            vmax,
            nv,
            fmin: self.fmin.unwrap_or(0.0),
            fmax: self.fmax,
            pad: self.pad,
            offsets: self.offsets,
            norm: !self.no_norm,
            fnorm: self.fnorm,
        };
        steps::dispersion(d, self.x.clone(), notes)
    }
}

/// The whole input at once; an axis 2 read as the offsets for want of a
/// unit is said once the output is written, and an output that is the
/// --x file is refused before anything is read.
impl ToolArgs for Args {
    const NAME: &'static str = "dispersion";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        self.step_with(Notes::default())
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        cli::run_sided(Self::NAME, m, &self.common, &[self.x.as_deref()], |notes| {
            self.step_with(notes)
        })
    }
}

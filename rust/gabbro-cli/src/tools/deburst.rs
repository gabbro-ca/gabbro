// gb deburst: each trace's envelope, or its spectral magnitude, brought
// down to a threshold.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/deburst/main.c.

use std::num::NonZeroUsize;

use clap::builder::{PossibleValuesParser, TypedValueParser};
use gabbro_core::kernels::deburst::{Back, Clip, Deburst, Domain, Level};
use gabbro_core::pipeline::{Step, steps};
use gabbro_core::{Result, bail};

use crate::cli;
use crate::tools::ToolArgs;

/// Bring each trace's envelope, or its spectral magnitude, down to a threshold
#[derive(clap::Parser)]
#[command(
    name = "deburst",
    allow_negative_numbers = true,
    long_about = "Steps 3 and 4 of the ambient QC chain (docs/specs/qc-chain-v1.md): one operator on a \
                  nonnegative amplitude a of every trace along axis 1, against a threshold R. --clip=hard gains \
                  it by min(1, R/a), so above R it becomes exactly R and below it is untouched; --clip=soft gains \
                  it by 1/sqrt(1 + (a/R)^2), Claerbout's soft clip, which bends through 0.71 R at a = R and \
                  touches amplitudes below R a little (4 percent at 0.3 R). Either way the waveform under the \
                  amplitude keeps its shape. R is the --pct percentile of the trace's own amplitude, linearly \
                  interpolated as quantile does, or --thresh in amplitude units.\n\n\
                  --domain=time takes the amplitude as the envelope (as envelope computes it) and gains the \
                  samples. --niter repeats the pass on its own output with R held from the first, stopping once \
                  the envelope's maximum is within --tol of R; the envelope of a gained trace is not the gained \
                  envelope, so the passes chase a fixed point that need not exist, and the default is one. A soft \
                  clip makes one pass, since its gain is below one at every sample.\n\n\
                  --domain=freq takes the amplitude as the magnitude of the trace's half spectrum, gains each bin \
                  and transforms back with the phase untouched, in one pass. --back=local replaces the one R by a \
                  threshold per bin, --ratio times the running median of the magnitude over the 2 rect - 1 bins \
                  around it (the box clipped at the ends of the spectrum), so a colored spectrum is judged \
                  against its own neighborhood.\n\n\
                  An option the chosen domain or threshold does not use is refused. Traces stream through a \
                  block at a time. Float or double data, worked in double, and the output keeps the input's type; \
                  a float trace is narrowed to float after each pass."
)]
pub struct Args {
    /// time gains the envelope, freq the spectral magnitude
    #[arg(long, value_enum)]
    pub domain: Option<Amplitude>,
    /// percentile of each trace's amplitude that sets its threshold [default: 70]
    #[arg(long)]
    pub pct: Option<f64>,
    /// the threshold in amplitude units, in place of --pct
    #[arg(long)]
    pub thresh: Option<f64>,
    /// hard brings amplitudes above R to exactly R; soft is 1/sqrt(1+(a/R)^2)
    #[arg(long, default_value = "hard",
          value_parser = PossibleValuesParser::new(Clip::NAMES).try_map(|s| s.parse::<Clip>()))]
    pub clip: Clip,
    /// --domain=freq: global is one threshold a trace, local one a bin from the running median [default: global]
    #[arg(long, value_enum)]
    pub back: Option<Background>,
    /// --back=local: the running median's half-width plus one, in bins
    #[arg(long, value_parser = cli::count)]
    pub rect: Option<NonZeroUsize>,
    /// --back=local: the threshold is this many times the running median [default: 3]
    #[arg(long)]
    pub ratio: Option<f64>,
    /// --domain=time, --clip=hard: passes, each on the last one's output [default: 1]
    #[arg(long, value_parser = cli::count)]
    pub niter: Option<NonZeroUsize>,
    /// --domain=time, --clip=hard: stop once the envelope's maximum is within this fraction of R [default: 1e-3]
    #[arg(long)]
    pub tol: Option<f64>,
    #[command(flatten)]
    pub common: cli::Common,
}

/// What the amplitude is.
#[derive(Debug, Clone, Copy, PartialEq, Eq, clap::ValueEnum)]
pub enum Amplitude {
    Time,
    Freq,
}

/// What a spectrum's bins are held against.
#[derive(Debug, Clone, Copy, PartialEq, Eq, clap::ValueEnum)]
pub enum Background {
    Global,
    Local,
}

impl Args {
    /// The one threshold of a trace.
    fn level(&self) -> Result<Level> {
        match (self.pct, self.thresh) {
            (Some(_), Some(_)) => bail!("--pct and --thresh each set the threshold; give one"),
            (_, Some(r)) => Ok(Level::Value(r)),
            (p, None) => Ok(Level::Percentile(p.unwrap_or(70.0))),
        }
    }

    /// The domain and what it takes, an option it would not use refused.
    fn domain(&self) -> Result<Domain> {
        let Some(domain) = self.domain else {
            bail!("--domain must be time or freq")
        };
        let local = self.back == Some(Background::Local);
        if !local {
            for (key, given) in [
                ("rect", self.rect.is_some()),
                ("ratio", self.ratio.is_some()),
            ] {
                if given {
                    bail!(
                        "--{key} sets the running median of --domain=freq --back=local, and the threshold here is one a trace"
                    );
                }
            }
        }
        match domain {
            Amplitude::Time => {
                if self.back.is_some() {
                    bail!("--back is --domain=freq's; the time domain has one threshold a trace");
                }
                if self.clip == Clip::Soft {
                    for (key, given) in
                        [("niter", self.niter.is_some()), ("tol", self.tol.is_some())]
                    {
                        if given {
                            bail!(
                                "--clip=soft makes one pass, since its gain is below one at every sample; --{key} is for --clip=hard"
                            );
                        }
                    }
                }
                let (niter, tol) = (
                    self.niter.unwrap_or(NonZeroUsize::MIN),
                    self.tol.unwrap_or(1e-3),
                );
                Ok(Domain::Time {
                    level: self.level()?,
                    niter,
                    tol,
                })
            }
            Amplitude::Freq => {
                for (key, given) in [("niter", self.niter.is_some()), ("tol", self.tol.is_some())] {
                    if given {
                        bail!("--{key} is --domain=time's; one pass is exact in frequency");
                    }
                }
                if !local {
                    return Ok(Domain::Freq(Back::Global(self.level()?)));
                }
                for (key, given) in [
                    ("pct", self.pct.is_some()),
                    ("thresh", self.thresh.is_some()),
                ] {
                    if given {
                        bail!(
                            "--{key} sets one threshold a trace, which --back=local replaces by one a bin"
                        );
                    }
                }
                let Some(rect) = self.rect else {
                    bail!(
                        "--back=local needs --rect, the running median's half-width plus one in bins"
                    );
                };
                Ok(Domain::Freq(Back::Local {
                    rect,
                    ratio: self.ratio.unwrap_or(3.0),
                }))
            }
        }
    }
}

impl ToolArgs for Args {
    const NAME: &'static str = "deburst";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        steps::deburst(Deburst {
            domain: self.domain()?,
            clip: self.clip,
        })
    }
}

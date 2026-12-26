// gb matchfilter: the Wiener matching filter that takes one gather to
// another, a source wavelet from recorded and modelled traces.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/matchfilter/main.c.

use std::path::{Path, PathBuf};

use clap::ArgMatches;
use gabbro_core::io::Block;
use gabbro_core::io::dtype::Dtype;
use gabbro_core::kernels::matchfilter::Params;
use gabbro_core::pipeline::steps::{self, MatchfilterArgs, Spectrum};
use gabbro_core::pipeline::{Pipeline, Step};
use gabbro_core::{Result, bail};

use crate::cli;
use crate::tools::ToolArgs;

/// The Wiener matching filter that takes one gather to another
#[derive(clap::Parser)]
#[command(
    name = "matchfilter",
    allow_negative_numbers = true,
    long_about = "The one filter w that takes every trace of the modelled gather --green to the matching trace of \
                  the input, a recorded gather, in the least-squares sense with damping: in frequency, W(f) = sum_i \
                  conj(G_i) D_i / (sum_i |G_i|^2 + eps <sum_i |G_i|^2>), the sums over the trace pairs and <> the \
                  mean over the frequencies from --fmin to --fmax (default the whole spectrum), so --eps is a \
                  fraction of the green's functions' power in the band where they are trusted. With the green's \
                  functions of a band-limited impulse, w is the source wavelet the recorded traces carry. --norm \
                  divides each trace of both gathers by its own L2 norm first, which takes out source strength and \
                  each receiver's coupling; a pair with a trace of no samples is left out. Both gathers have time \
                  on axis 1 and the same samples (n1, d1, o1) and traces; each trace is padded with zeros to --nfft \
                  samples before the transform, by default a fast length (even, no prime factor beyond 31) at or \
                  above twice the trace's, and never under twice it less one, so lags up to the trace's length \
                  either way do not wrap. The output is w at the lags from --tmin to --tmax (default the whole of \
                  that range), time on axis 1 as a lag (o1 at --tmin, positive when the input is later than \
                  --green), one trace; a cosine of --taper seconds tapers each end. --specout writes W, complex, \
                  frequency from 0 at the padded transform's step; a step of gb chain or a call from python gives \
                  the filter only. Both gathers stream through a block of traces at a time. Float or double data; \
                  the output keeps the input's type."
)]
pub struct Args {
    /// the modelled gather the filter takes to the input, its samples and traces
    #[arg(long, value_name = "FILE")]
    pub green: Option<PathBuf>,
    /// the damping, a fraction of the mean power of the green's functions from --fmin to --fmax
    #[arg(long, default_value_t = 0.01)]
    pub eps: f64,
    /// the lowest frequency of the band whose mean power --eps scales
    #[arg(long, default_value_t = 0.0)]
    pub fmin: f64,
    /// the highest frequency of that band [default: the last frequency]
    #[arg(long)]
    pub fmax: Option<f64>,
    /// the first lag written, seconds [default: minus the trace's length]
    #[arg(long)]
    pub tmin: Option<f64>,
    /// the last lag written, seconds [default: the trace's length]
    #[arg(long)]
    pub tmax: Option<f64>,
    /// the length of the cosine taper at each end of the lags written, seconds
    #[arg(long, default_value_t = 0.0)]
    pub taper: f64,
    /// the padded length of the transform, at least 2 n1 - 1 [default: a fast length at or above 2 n1]
    #[arg(long)]
    pub nfft: Option<usize>,
    /// divide each trace of both gathers by its L2 norm first
    #[arg(long)]
    pub norm: bool,
    /// where to write W, complex, frequency from 0
    #[arg(long, value_name = "FILE")]
    pub specout: Option<PathBuf>,
    #[command(flatten)]
    pub common: cli::Common,
}

impl Args {
    fn green(&self) -> Result<&Path> {
        match &self.green {
            Some(g) => Ok(g),
            None => bail!(
                "--green must name the modelled gather, the one the filter takes to the input"
            ),
        }
    }

    fn step_with(&self, spectrum: Spectrum) -> Result<Step> {
        let green = self.green()?;
        let params = Params {
            eps: self.eps,
            fmin: self.fmin,
            fmax: self.fmax,
            tmin: self.tmin,
            tmax: self.tmax,
            taper: self.taper,
            nfft: self.nfft,
            norm: self.norm,
        };
        steps::matchfilter(
            MatchfilterArgs {
                green: green.to_path_buf(),
                params,
            },
            spectrum,
        )
    }
}

impl ToolArgs for Args {
    const NAME: &'static str = "matchfilter";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        if self.specout.is_some() {
            bail!("as a step matchfilter writes no --specout; run it as a tool for W");
        }
        self.step_with(Spectrum::default())
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        let green = Some(self.green()?);
        let (inputs, output) = self.common.files(1)?;
        cli::side_clash(output.as_deref(), &[green])?;
        cli::side_outputs(
            &self.common,
            &[green],
            &[("specout", self.specout.as_deref())],
        )?;
        cli::side_form(&self.common, "specout", self.specout.as_deref(), Dtype::C32)?;
        let spectrum = Spectrum::default();
        let stamp = cli::stamp(Self::NAME, m, &inputs);
        let mut p = Pipeline::new();
        p.push(Self::NAME, self.step_with(spectrum.clone())?, stamp.clone());
        cli::run_pipeline(Self::NAME, &self.common, None, p)?;
        if let Some(path) = &self.specout {
            let Some((mut meta, w)) = spectrum.take() else {
                bail!("the run made no W to write as --specout");
            };
            meta.history.push(stamp);
            let mut files: Vec<PathBuf> = inputs.into_iter().flatten().collect();
            files.extend(cli::side_files(&[green]));
            cli::write_side(
                Self::NAME,
                &self.common,
                path,
                &meta,
                Dtype::C32,
                Block::C32(w),
                &files,
            )?;
        }
        Ok(())
    }
}

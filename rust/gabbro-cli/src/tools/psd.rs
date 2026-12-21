// gb psd: the one-sided power spectral density of every trace.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/psd/main.c.

use clap::builder::{PossibleValuesParser, TypedValueParser};
use gabbro_core::kernels::psd::Taper;
use gabbro_core::pipeline::{steps, Step};
use gabbro_core::Result;

use crate::cli;
use crate::tools::ToolArgs;

/// The one-sided power spectral density of every trace
#[derive(clap::Parser)]
#[command(
    name = "psd",
    long_about = "Each trace of n samples at interval d1 is tapered, transformed, and its bins squared under \
                  Welch's scale, 2 d1 / (n U) with U the taper's mean square, so the density integrates over \
                  frequency to the tapered trace's mean square (Parseval), and a tone of amplitude A at a bin \
                  puts A^2/2 over 1/(n d1) there. The zero bin, and the Nyquist bin of an even n, are their own \
                  mirror and carry no factor 2. --taper=hann (the default) weighs sample i by sin^2(pi (i + 1) / \
                  (n + 1)); --taper=none is the plain periodogram. Axis 1 becomes frequency: n/2 + 1 densities \
                  from 0 at the interval 1/(n d1), in Hz for an axis in s and 1/unit for any other unit, so d1 \
                  must be finite and positive. One trace is one spectrum, with no averaging over segments. \
                  Traces stream through block by block. Float or double data; the output keeps the input's \
                  format."
)]
pub struct Args {
    /// the taper each trace is weighed by before its transform: hann, or none for the plain periodogram
    #[arg(long, default_value = "hann",
          value_parser = PossibleValuesParser::new(Taper::NAMES).try_map(|s| s.parse::<Taper>()))]
    pub taper: Taper,
    #[command(flatten)]
    pub common: cli::Common,
}

/// Traces stream through block by block; the output keeps the input's
/// type (double stays double).
impl ToolArgs for Args {
    const NAME: &'static str = "psd";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        Ok(steps::psd(self.taper))
    }
}

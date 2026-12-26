// gb envelope: the envelope of each trace, or its Hilbert quadrature.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/envelope/main.c.

use gabbro_core::Result;
use gabbro_core::kernels::envelope::Output;
use gabbro_core::pipeline::{Step, steps};

use crate::cli;
use crate::tools::ToolArgs;

/// The envelope of each trace, or its Hilbert quadrature
#[derive(clap::Parser)]
#[command(
    name = "envelope",
    allow_negative_numbers = true,
    long_about = "The analytic signal of each trace along axis 1 is built in the frequency domain: the \
                  spectrum's positive frequencies are doubled, the negative ones zeroed, the zero and Nyquist \
                  bins kept as they are, and the inverse transform gives x + i H(x). The default output is the \
                  envelope, |x + i H(x)|, the instantaneous amplitude of Taner's complex trace analysis; \
                  --hilbert writes the quadrature trace H(x) instead, the input rotated ninety degrees in phase \
                  with no lag and no filter length to choose. The construction is the trace's own discrete \
                  transform, circular in time; taper first when edge wrap matters. Traces stream through block \
                  by block. Float or double data; the transform is double either way, and the output keeps the \
                  input's type."
)]
pub struct Args {
    /// write the quadrature trace H(x) instead of the envelope
    #[arg(long)]
    pub hilbert: bool,
    #[command(flatten)]
    pub common: cli::Common,
}

impl ToolArgs for Args {
    const NAME: &'static str = "envelope";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        steps::envelope(if self.hilbert {
            Output::Quadrature
        } else {
            Output::Envelope
        })
    }
}

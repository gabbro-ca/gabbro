// gb clip: clip amplitudes to a symmetric or one-sided range.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/clip/main.c.

use gabbro_core::kernels::clip::Clip;
use gabbro_core::pipeline::{Step, steps};
use gabbro_core::{Result, bail};

use crate::cli;
use crate::tools::ToolArgs;

/// Clip amplitudes to a symmetric or one-sided range
#[derive(clap::Parser)]
#[command(
    name = "clip",
    allow_negative_numbers = true,
    long_about = "--clip=c replaces every value below -c with -c and above c with c. --lower and --upper do the \
                  same one side at a time, for an asymmetric range or a one-sided one; either alone leaves the \
                  other side untouched. One grammar per call: --clip with --lower or --upper is refused, as is a \
                  lower above the upper, and a call with neither. Float or double data; run dd first for \
                  anything else. The output keeps the input's type, and a double input is clipped at the bounds \
                  as given. The input streams through a block at a time, so it may be larger than memory."
)]
pub struct Args {
    /// the symmetric bound, in data units: values outside [-clip, clip] are replaced by it
    #[arg(long)]
    pub clip: Option<f64>,
    /// replace every value below this with it, in data units
    #[arg(long)]
    pub lower: Option<f64>,
    /// replace every value above this with it, in data units
    #[arg(long)]
    pub upper: Option<f64>,
    #[command(flatten)]
    pub common: cli::Common,
}

/// Trace by trace, a block at a time; the output keeps the input's type.
impl ToolArgs for Args {
    const NAME: &'static str = "clip";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        let c = match (self.clip, self.lower, self.upper) {
            (Some(_), Some(_), _) | (Some(_), _, Some(_)) => {
                bail!("--clip and --lower/--upper are two grammars; use one")
            }
            (None, None, None) => bail!("no --clip, --lower, or --upper says where to clip"),
            (Some(c), None, None) => {
                if c < 0.0 {
                    bail!("--clip must not be negative; --lower/--upper take a signed range");
                }
                Clip {
                    lower: Some(-c),
                    upper: Some(c),
                }
            }
            (None, lower, upper) => Clip { lower, upper },
        };
        steps::clip(c)
    }
}

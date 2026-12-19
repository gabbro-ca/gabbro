// gb rotate: rotate axes cyclically.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/rotate/main.c.

use gabbro_core::pipeline::{steps, Step};
use gabbro_core::Result;

use crate::cli;
use crate::tools::ToolArgs;

/// Rotate axes cyclically
#[derive(clap::Parser)]
#[command(
    name = "rotate",
    allow_negative_numbers = true,
    long_about = "--rot takes AXIS=K, axes counted from 1, and repeats for more axes: --rot=1=10 --rot=2=-1 turns \
                  every trace forward by ten samples and the traces back by one. What falls off one end comes \
                  back on the other. The axes and the other keys do not change; on a header table, the names \
                  key1=, key2=, ... follow their rows when axis 1 rotates. Any element type; the whole input is \
                  held in memory, and the output beside it."
)]
pub struct Args {
    /// samples to rotate an axis by; negative rotates the other way
    #[arg(long, value_name = "AXIS=K", value_parser = cli::axis_value::<i64>)]
    pub rot: Vec<(usize, i64)>,
    #[command(flatten)]
    pub common: cli::Common,
}

/// The whole cube at once.
impl ToolArgs for Args {
    const NAME: &'static str = "rotate";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        Ok(steps::rotate(cli::by_axis("rot", &self.rot)?))
    }
}

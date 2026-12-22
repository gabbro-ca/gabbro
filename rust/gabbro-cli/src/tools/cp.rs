// gb cp: copy a file, header and binary.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/cp/main.c.

use gabbro_core::pipeline::{steps, Step};
use gabbro_core::Result;

use crate::cli;
use crate::tools::ToolArgs;

/// Copy a file, header and binary
#[derive(clap::Parser)]
#[command(
    name = "cp",
    long_about = "The samples are copied as they are and the header is rewritten, so the copy states its own \
                  binary location rather than pointing at the original's. Any element type. The input streams \
                  through a block at a time; nothing is held whole."
)]
pub struct Args {
    #[command(flatten)]
    pub common: cli::Common,
}

/// A block of traces at a time, whatever their type.
impl ToolArgs for Args {
    const NAME: &'static str = "cp";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        Ok(steps::cp())
    }
}

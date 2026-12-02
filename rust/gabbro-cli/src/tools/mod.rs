// the registry: every tool's clap command and its entry point.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use clap::{ArgMatches, Command};
use gabbro_core::Result;

pub mod bandpass;
pub mod fft1;
pub mod smooth;
pub mod transp;
pub mod window;

pub struct Tool {
    pub name: &'static str,
    pub command: fn() -> Command,
    pub run: fn(&ArgMatches) -> Result<()>,
}

pub const TOOLS: &[Tool] = &[
    Tool { name: "bandpass", command: bandpass::command, run: bandpass::run },
    Tool { name: "fft1", command: fft1::command, run: fft1::run },
    Tool { name: "smooth", command: smooth::command, run: smooth::run },
    Tool { name: "transp", command: transp::command, run: transp::run },
    Tool { name: "window", command: window::command, run: window::run },
];

// the registry: every tool's clap command and its entry point.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use clap::{ArgMatches, Command, CommandFactory};
use gabbro_core::pipeline::Step;
use gabbro_core::Result;

pub mod bandpass;
pub mod chain;
pub mod fft1;
pub mod smooth;
pub mod transp;
pub mod window;

pub struct Tool {
    pub name: &'static str,
    pub command: fn() -> Command,
    pub run: fn(&ArgMatches) -> Result<()>,
    /// The tool as a pipeline step, for `gb chain` and the python bindings.
    pub step: Option<fn(&ArgMatches) -> Result<Step>>,
}

/// The tool registered as `name`.
pub fn find(name: &str) -> Option<&'static Tool> {
    TOOLS.iter().find(|t| t.name == name)
}

pub const TOOLS: &[Tool] = &[
    Tool { name: "chain", command: chain::Args::command, run: chain::run, step: None },
    Tool { name: "bandpass", command: bandpass::Args::command, run: bandpass::run, step: Some(bandpass::step) },
    Tool { name: "fft1", command: fft1::Args::command, run: fft1::run, step: Some(fft1::step) },
    Tool { name: "smooth", command: smooth::Args::command, run: smooth::run, step: Some(smooth::step) },
    Tool { name: "transp", command: transp::Args::command, run: transp::run, step: Some(transp::step) },
    Tool { name: "window", command: window::Args::command, run: window::run, step: Some(window::step) },
];

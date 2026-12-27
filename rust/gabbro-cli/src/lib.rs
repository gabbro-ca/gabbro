// the gabbro tools as a library: their clap commands, their steps and the
// chain parser, shared by the gabbro and gb binaries and the python
// bindings.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use clap::Command;

pub mod cli;
pub mod tools;

/// The command line of both binaries, `gabbro` and its short name `gb`.
/// clap takes the program name in its usage lines from how it was called,
/// so `gb window --help` says `gb window` and `gabbro window --help` says
/// `gabbro window`.
pub fn main() {
    let cmd = Command::new("gabbro")
        .version(gabbro_core::VERSION)
        .about("Multidimensional seismic data processing on RSF files (rust spike)")
        .subcommand_required(true)
        .arg_required_else_help(true)
        .subcommands(tools::TOOLS.iter().map(|t| t.cli()));
    let m = cmd.get_matches();
    let (name, sub) = m.subcommand().expect("subcommand_required");
    let tool = tools::TOOLS
        .iter()
        .find(|t| t.name == name)
        .expect("registered");
    if let Err(e) = (tool.run)(sub) {
        eprintln!("{name}: {e}");
        std::process::exit(1);
    }
}

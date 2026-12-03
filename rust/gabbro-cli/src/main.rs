// gb: the command-line tools of the rust spike, one subcommand per tool.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use clap::Command;
use gabbro_cli::tools;

fn main() {
    let cmd = Command::new("gb")
        .version(gabbro_core::VERSION)
        .about("Multidimensional seismic data processing on RSF files (rust spike)")
        .subcommand_required(true)
        .arg_required_else_help(true)
        .subcommands(tools::TOOLS.iter().map(|t| (t.command)()));
    let m = cmd.get_matches();
    let (name, sub) = m.subcommand().expect("subcommand_required");
    let tool = tools::TOOLS.iter().find(|t| t.name == name).expect("registered");
    if let Err(e) = (tool.run)(sub) {
        eprintln!("gb {name}: {e}");
        std::process::exit(1);
    }
}

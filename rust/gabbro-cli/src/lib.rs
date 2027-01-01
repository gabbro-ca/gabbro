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
    let m = cmd.try_get_matches().unwrap_or_else(|e| refuse(&e));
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

/// Help and the version are shown as clap shows them. Any other refusal of
/// clap's is one line that names the tool, at status 1, as the tool's own
/// refusals are: `resamp: invalid value '0' for '--d1=<D1>': 0 is not a
/// finite number above zero`. Without a tool's name (an unknown one, or
/// none) the line names the program as it was called (without
/// an `.exe`).
fn refuse(e: &clap::Error) -> ! {
    if cli::shows_text(e) {
        e.exit();
    }
    let args: Vec<_> = std::env::args_os().take(2).collect();
    let program = || {
        args.first()
            .and_then(|a| std::path::Path::new(a).file_stem())
            .map_or("gabbro".into(), |a| a.to_string_lossy().into_owned())
    };
    let tool = args
        .get(1)
        .and_then(|a| a.to_str())
        .filter(|a| tools::find(a).is_some());
    let line = cli::clap_line(e);
    match tool {
        Some(t) => eprintln!("{t}: {line}; {} {t} --help lists what it takes", program()),
        None => eprintln!("{0}: {line}; {0} --help lists the tools", program()),
    }
    std::process::exit(1);
}

// gb put: set header keys, leaving the binary alone.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/put/main.c and gbcli_stamp in src/cli/gbcli.c.

use std::path::PathBuf;

use clap::{ArgMatches, Args as _, Command, CommandFactory, FromArgMatches};
use gabbro_core::io::{Nans, Reader, Sink, Source};
use gabbro_core::kernels::put::{Put, stamp_value};
use gabbro_core::pipeline::{Step, steps};
use gabbro_core::{Result, VERSION, bail};

use crate::cli;
use crate::tools::ToolArgs;

/// Bytes moved at a time.
const CHUNK: usize = 1 << 20;

/// What clap parses: every word as given, since the keys are any the
/// caller names.
#[derive(clap::Parser)]
#[command(
    name = "put",
    long_about = "--KEY=VALUE binds any header key: a number stays a number and anything else is written as \
                  text. A number is kept as typed, as a bare token, when the header's own token for it would not \
                  spell every digit typed (--t0=1362117600.123456789 where a double gives 1362117600.1234567), as \
                  an integer with leading zeros (007) or past int64 is; such a token is a string to a zarr store \
                  and to Python. A key is letters, digits and underscores, not starting with a digit; any other name is \
                  refused. The samples pass through untouched, so put can reshape and relabel but never \
                  resize: the --n<k> that come out (k up to 64) must multiply to the element count that went \
                  in. A --d<k> or --o<k> that is not a number is refused, and so is a value with a newline, a \
                  double quote, or a backslash before another or at its end (the reference RSF reader honours no \
                  escape). What \
                  the output's format can't hold is refused when it is made: an RSF header keeps --in, --esize \
                  and --data_format for its binary (dd changes those), holds at most 9 axes, and reads a key of \
                  256 bytes or more as prose, while a zarr store takes any of them. The words that are not keys are the \
                  input and the output and the options every tool takes (--out, -o, --format, \
                  --rsf-reldatapath, --rsf-absdatapath, --verbose). The input streams through a block at a time; \
                  nothing is held whole."
)]
struct Words {
    /// --KEY=VALUE header keys, the input and the output, and the options every tool takes
    #[arg(
        value_name = "--KEY=VALUE | FILE",
        trailing_var_arg = true,
        allow_hyphen_values = true
    )]
    words: Vec<String>,
}

/// Set header keys, leaving the binary alone
pub struct Args {
    pub put: Put,
    pub common: cli::Common,
}

/// The options every tool takes, parsed alone from the words that are
/// not keys.
fn routing() -> Command {
    cli::Common::augment_args(Command::new("put").no_binary_name(true)).mut_args(|a| {
        if a.get_long().is_some() && a.get_action().takes_values() {
            a.require_equals(true)
        } else {
            a
        }
    })
}

impl CommandFactory for Args {
    fn command() -> Command {
        Words::command()
    }

    fn command_for_update() -> Command {
        Words::command_for_update()
    }
}

impl FromArgMatches for Args {
    /// The words split into the keys (any long option the options every
    /// tool takes do not name) and the rest, which clap parses as those
    /// options and the files.
    fn from_arg_matches(m: &ArgMatches) -> std::result::Result<Self, clap::Error> {
        let words = Words::from_arg_matches(m)?.words;
        let cmd = routing();
        let longs: Vec<String> = cmd
            .get_arguments()
            .filter_map(|a| a.get_long().map(str::to_string))
            .collect();
        let (mut keys, mut rest) = (Vec::new(), Vec::new());
        let mut it = words.into_iter();
        while let Some(w) = it.next() {
            if w == "--" {
                rest.push(w);
                rest.extend(it.by_ref());
                break;
            }
            match w.strip_prefix("--") {
                Some(opt) => {
                    let (name, val) = match opt.split_once('=') {
                        Some((k, v)) => (k, Some(v.to_string())),
                        None => (opt, None),
                    };
                    if longs.iter().any(|l| l == name) {
                        rest.push(w);
                    } else {
                        keys.push((name.to_string(), val));
                    }
                }
                None => {
                    // -o takes the next word as its value, as everywhere
                    let next = w == "-o";
                    rest.push(w);
                    if next {
                        rest.extend(it.next());
                    }
                }
            }
        }
        let common = cli::Common::from_arg_matches(&cmd.try_get_matches_from(rest)?)?;
        Ok(Args {
            put: Put { keys },
            common,
        })
    }

    fn update_from_arg_matches(&mut self, m: &ArgMatches) -> std::result::Result<(), clap::Error> {
        *self = Self::from_arg_matches(m)?;
        Ok(())
    }
}

/// The history line: the keys in the order given, a number that is not
/// an integer as the header writes it.
fn stamp(put: &Put, inputs: &[Option<PathBuf>]) -> String {
    let sane = |s: &str| s.replace('=', ":").replace(['\n', '\r', '\t', '\x0c'], " ");
    let mut s = format!("# put {VERSION}");
    for (k, v) in &put.keys {
        s.push_str(&format!(
            " {}:{}",
            sane(k),
            sane(&stamp_value(k, v.as_deref().unwrap_or_default()))
        ));
    }
    s.push_str(" <");
    for i in inputs {
        s.push(' ');
        s.push_str(
            &i.as_ref()
                .map(|p| sane(&p.to_string_lossy()))
                .unwrap_or_else(|| "-".into()),
        );
    }
    s
}

/// The samples are copied in pieces, as bytes; the header is the input's
/// with the keys bound.
impl ToolArgs for Args {
    const NAME: &'static str = "put";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        let c = &self.common;
        if !c.files.is_empty() || c.out.is_some() || c.o.is_some() || c.format.is_some() {
            bail!("the files and the output are the chain's");
        }
        steps::put(self.put.clone())
    }

    fn run(&self, _m: &ArgMatches) -> Result<()> {
        steps::put_check(&self.put)?;
        let (inputs, output) = self.common.files(1)?;
        let mut inp = Reader::open(inputs[0].as_deref())?;
        for note in inp.notes() {
            eprintln!("put: {note}");
        }
        let (meta, dtype) = (inp.meta(), inp.dtype());
        let mut out_meta = self.put.apply(&meta)?;
        out_meta.history.push(stamp(&self.put, &inputs));
        let mut out = self
            .common
            .writer(output.as_deref(), &out_meta, dtype, &inp.files())?;
        if let Some(note) = out.note() {
            eprintln!("put: {note}");
        }
        // samples moved, not computed: each NaN keeps its bits
        out.nans(Nans::Kept);
        out.start(&out_meta, dtype)?;
        let mut left = meta.counts().iter().product::<usize>() * dtype.size();
        let mut buf = vec![0u8; CHUNK.min(left)];
        while left > 0 {
            let n = buf.len().min(left);
            inp.read(&mut buf[..n])?;
            out.write(&buf[..n])?;
            left -= n;
        }
        inp.end()?;
        out.finish()
    }
}

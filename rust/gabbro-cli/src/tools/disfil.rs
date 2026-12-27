// gb disfil: print element values with their indices.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/disfil/main.c, and gbcli_report_output and
// gbcli_report_begin in src/cli/gbcli.c.

use std::fs::File;
use std::io::{self, BufWriter, Write};
use std::num::NonZeroUsize;
use std::path::{Path, PathBuf};

use clap::ArgMatches;
use gabbro_core::io::{Reader, Source};
use gabbro_core::kernels::disfil::{Listing, Sample};
use gabbro_core::pipeline::Step;
use gabbro_core::{Dtype, Error, Result, bail};

use crate::cli;
use crate::tools::ToolArgs;

/// Elements a read takes at a time.
const CHUNK: usize = 4096;

/// Print element values with their indices
#[derive(clap::Parser)]
#[command(
    name = "disfil",
    allow_negative_numbers = true,
    long_about = "Values are printed in storage order, axis 1 varying fastest, each line led by the index of its \
                  first element: a float as the fewest digits that name it, never an exponent, an integer as an \
                  integer, and a complex value as (re,im). --count stops the listing after that many elements, \
                  and without it every element is listed; a --count or a --number below one is refused. The \
                  input streams through a block at a time; nothing is held whole. The listing is text on the \
                  standard output, or in the file --out (-o) names. It is of one file: a second is refused."
)]
pub struct Args {
    /// values per line, at least one [default: 5 for real data, 3 for complex]
    #[arg(long, value_parser = cli::count)]
    pub number: Option<NonZeroUsize>,
    /// stop after this many elements, at least one [default: every element]
    #[arg(long, value_parser = count)]
    pub count: Option<NonZeroUsize>,
    #[command(flatten)]
    pub common: cli::Common,
}

/// --count: a count, as cli::count reads one, whose refusal says how to
/// ask for every element (C's count=0).
fn count(s: &str) -> std::result::Result<NonZeroUsize, String> {
    cli::count(s).map_err(|e| format!("{e}, or left out to list every element"))
}

/// Each sample of `bytes` (host order, of `dtype`), in order.
pub(crate) fn samples(dtype: Dtype, bytes: &[u8], mut f: impl FnMut(Sample)) {
    for b in bytes.chunks_exact(dtype.size()) {
        let w4 = || <[u8; 4]>::try_from(&b[..4]).unwrap_or_default();
        let w8 = || <[u8; 8]>::try_from(&b[..8]).unwrap_or_default();
        f(match dtype {
            Dtype::F32 => Sample::F32(f32::from_ne_bytes(w4())),
            Dtype::F64 => Sample::F64(f64::from_ne_bytes(w8())),
            Dtype::C32 => Sample::C32(
                f32::from_ne_bytes(w4()),
                f32::from_ne_bytes(b[4..8].try_into().unwrap_or_default()),
            ),
            Dtype::C64 => Sample::C64(
                f64::from_ne_bytes(w8()),
                f64::from_ne_bytes(b[8..16].try_into().unwrap_or_default()),
            ),
            Dtype::I8 => Sample::Int((b[0] as i8).into()),
            Dtype::U8 => Sample::Int(b[0].into()),
            Dtype::I16 => Sample::Int(i16::from_ne_bytes([b[0], b[1]]).into()),
            Dtype::U16 => Sample::Int(u16::from_ne_bytes([b[0], b[1]]).into()),
            Dtype::I32 => Sample::Int(i32::from_ne_bytes(w4()).into()),
            Dtype::U32 => Sample::Int(u32::from_ne_bytes(w4()).into()),
            Dtype::I64 => Sample::Int(i64::from_ne_bytes(w8()).into()),
            Dtype::U64 => Sample::Int(u64::from_ne_bytes(w8()).into()),
        });
    }
}

/// The same file, by name or after resolving links.
fn same_file(a: &Path, b: &Path) -> bool {
    a == b
        || match (std::fs::canonicalize(a), std::fs::canonicalize(b)) {
            (Ok(x), Ok(y)) => x == y,
            _ => false,
        }
}

/// Whether `p` is the regular file on the standard input.
#[cfg(unix)]
fn is_stdin(p: &Path) -> bool {
    use std::os::fd::AsFd;
    use std::os::unix::fs::MetadataExt;
    let Ok(fd) = io::stdin().as_fd().try_clone_to_owned() else {
        return false;
    };
    match (File::from(fd).metadata(), std::fs::metadata(p)) {
        (Ok(i), Ok(f)) => i.is_file() && i.dev() == f.dev() && i.ino() == f.ino(),
        _ => false,
    }
}

#[cfg(not(unix))]
fn is_stdin(_p: &Path) -> bool {
    false
}

/// The inputs and the file of a report (attr, disfil, in): every
/// positional is an input ('-' or none the standard input), and --out
/// (-o) names the report's file ('-' or none the standard output),
/// refused when it is also an input. With `one`, a second input is
/// refused: a report is of one file. Nothing is created here.
pub(crate) fn report_files(
    common: &cli::Common,
    one: bool,
) -> Result<(Vec<Option<PathBuf>>, Option<PathBuf>)> {
    let inputs: Vec<Option<PathBuf>> = match common.files.as_slice() {
        [] => vec![None],
        files => files
            .iter()
            .map(|p| (p != Path::new("-")).then(|| p.clone()))
            .collect(),
    };
    if one && inputs.len() > 1 {
        bail!(
            "expected one input, got {}: a report is of one file, and --out names where it is written",
            inputs.len()
        );
    }
    let out = common
        .out
        .as_ref()
        .or(common.o.as_ref())
        .filter(|p| *p != Path::new("-"))
        .cloned();
    if let Some(o) = &out
        && (inputs.iter().flatten().any(|i| same_file(i, o)) || is_stdin(o))
    {
        bail!(
            "output '{}' is also an input; a tool cannot read and overwrite one file. write to another name, then mv",
            o.display()
        );
    }
    Ok((inputs, out))
}

/// Where a report goes: the file named, created now (once the input is
/// open, so a refusal leaves none), or the standard output.
pub(crate) fn report_begin(out: Option<&Path>) -> Result<Box<dyn Write>> {
    Ok(match out {
        Some(p) => {
            let f = File::create(p)
                .map_err(|e| Error::io(format!("cannot create '{}': {e}", p.display())))?;
            Box::new(BufWriter::new(f))
        }
        None => Box::new(BufWriter::new(io::stdout())),
    })
}

/// A block of elements at a time, as text.
impl ToolArgs for Args {
    const NAME: &'static str = "disfil";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        bail!("disfil prints the values as text, so it is no step of a chain")
    }

    fn run(&self, _m: &ArgMatches) -> Result<()> {
        let (inputs, out) = report_files(&self.common, true)?;
        let mut inp = Reader::open(inputs[0].as_deref())?;
        for note in inp.notes() {
            eprintln!("disfil: {note}");
        }
        let dtype = inp.dtype();
        let number = self.number.map_or(
            Listing::default_per_line(dtype.is_complex()),
            NonZeroUsize::get,
        );
        let size = inp.meta().counts().iter().product::<usize>();
        let mut left = self.count.map_or(size, |c| c.get().min(size));
        let whole = left == size;
        let mut w = report_begin(out.as_deref())?;
        let mut list = Listing::new(number);
        let esize = dtype.size();
        let mut buf = vec![0u8; CHUNK.min(left) * esize];
        let mut text = String::new();
        let mut ended = None;
        while left > 0 {
            let n = CHUNK.min(left);
            if let Err(e) = inp.read(&mut buf[..n * esize]) {
                ended = Some(e);
                break;
            }
            text.clear();
            samples(dtype, &buf[..n * esize], |v| list.push(v, &mut text));
            w.write_all(text.as_bytes())?;
            left -= n;
        }
        text.clear();
        list.finish(&mut text);
        w.write_all(text.as_bytes())?;
        w.flush()?;
        if let Some(e) = ended {
            return Err(e);
        }
        if whole { inp.end() } else { Ok(()) }
    }
}

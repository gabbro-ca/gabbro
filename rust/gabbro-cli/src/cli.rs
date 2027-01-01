// what every tool shares: where its files are, how its output is laid out,
// and the history line it stamps.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work, after gbcli_input, gbcli_output, gbcli_output_named,
// same_file and gbcli_stamp in src/cli/gbcli.c.

use std::fmt::Write as _;
use std::num::NonZeroUsize;
use std::path::{Path, PathBuf};

use clap::builder::{PossibleValuesParser, TypedValueParser};
use clap::parser::ValueSource;
use clap::{ArgMatches, FromArgMatches};
use gabbro_core::io::{Container, Reader, Writer};
use gabbro_core::kernels::quantile::Notes;
use gabbro_core::pipeline::{self, Pipeline, Step};
use gabbro_core::{Dtype, Encoding, Error, Layout, Meta, Positive, Result, VERSION, bail, token};

/// Arguments that route files or place bytes, never stamped.
const ROUTING: &[&str] = &[
    "files",
    "out",
    "o",
    "format",
    "rsf_reldatapath",
    "rsf_absdatapath",
    "rsf_form",
    "verbose",
];

/// What an output is written as (`--format`).
#[derive(clap::ValueEnum, Debug, Clone, Copy, PartialEq, Eq)]
pub enum OutFormat {
    /// a Zarr v3 store (a directory)
    Zarr,
    /// an Arrow IPC stream
    Arrow,
    /// an RSF header and its binary
    Rsf,
}

/// The forms `--rsf-form` names.
const FORMS: [Encoding; 3] = [Encoding::Native, Encoding::Xdr, Encoding::Ascii];

/// The options every tool takes (flattened into each tool's arguments).
#[derive(clap::Args, Debug, Clone, Default)]
pub struct Common {
    /// the input, then the output; '-' or absent means stdin and stdout
    #[arg(value_name = "FILE")]
    pub files: Vec<PathBuf>,
    /// write to this file instead of the last positional or stdout
    #[arg(long, value_name = "FILE", help_heading = "Output")]
    pub out: Option<PathBuf>,
    /// --out=FILE, as -o FILE (the one option whose value may follow as the
    /// next word, as -o has it everywhere)
    #[arg(
        short = 'o',
        value_name = "FILE",
        conflicts_with = "out",
        help_heading = "Output"
    )]
    pub o: Option<PathBuf>,
    /// the output's format, whatever its name says (the only way to pick
    /// one for '-'). Without it: a store, unless the name ends in .rsf or
    /// .arrows, and on stdout an arrow stream
    #[arg(long, value_enum, value_name = "FORMAT", help_heading = "Output")]
    pub format: Option<OutFormat>,
    /// an RSF output's samples in a file of their own at DIR/<name>@, DIR
    /// relative to the header (beside it when no DIR is given), and in= that
    /// relative path, so the two move together. Without this or
    /// --rsf-absdatapath an RSF output is packed: the samples follow the
    /// header in the same file
    #[arg(long, value_name = "DIR", num_args = 0..=1, require_equals = true, default_missing_value = ".",
          conflicts_with = "rsf_absdatapath", help_heading = "Output")]
    pub rsf_reldatapath: Option<PathBuf>,
    /// an RSF output's samples in a file of their own under DIR, in a mirror
    /// of the header's directory, and in= its absolute path. Without a DIR:
    /// gabbro/rsf in the user's cache directory
    #[arg(long, value_name = "DIR", num_args = 0..=1, require_equals = true, help_heading = "Output")]
    pub rsf_absdatapath: Option<Option<PathBuf>>,
    /// how an RSF output spells its samples: native (the host's byte
    /// order), xdr (big-endian) or ascii (text, eight numbers to a line).
    /// xdr and ascii hold float samples only
    #[arg(long, value_name = "FORM", help_heading = "Output", value_parser = PossibleValuesParser::new(FORMS.map(Encoding::name))
          .try_map(|s| FORMS.into_iter().find(|f| f.name() == s).ok_or("no such form")))]
    pub rsf_form: Option<Encoding>,
    /// say more
    #[arg(short, long)]
    pub verbose: bool,
}

impl Common {
    pub fn layout(&self) -> Layout {
        match (&self.rsf_reldatapath, &self.rsf_absdatapath) {
            (Some(dir), _) => Layout::Relative(dir.clone()),
            (None, Some(root)) => Layout::Absolute(root.clone()),
            (None, None) => Layout::Auto,
        }
    }

    /// How an RSF output spells its samples: `--rsf-form`'s, native unless said.
    pub fn form(&self) -> Encoding {
        self.rsf_form.unwrap_or(Encoding::Native)
    }

    /// The container `--format` names, if any.
    pub fn container(&self) -> Option<Container> {
        self.format.map(|f| match f {
            OutFormat::Zarr => Container::Zarr,
            OutFormat::Arrow => Container::Arrow,
            OutFormat::Rsf => Container::Rsf,
        })
    }

    /// The output `path` (stdout for None) for a cube `meta` describes
    /// with samples of `dtype`, as these options say.
    pub fn writer(
        &self,
        path: Option<&Path>,
        meta: &Meta,
        dtype: Dtype,
        inputs: &[PathBuf],
    ) -> Result<Writer> {
        Writer::create_as(
            path,
            meta,
            dtype,
            self.container(),
            self.layout(),
            self.form(),
            inputs,
        )
    }

    /// What [`Common::writer`] would refuse of these options alone for an
    /// output of `dtype` samples at `path`, with nothing made
    /// ([`Writer::check_as`]): a tool that makes its output once its input
    /// is read asks this first, so the refusal costs no read.
    pub fn check_output(&self, path: Option<&Path>, dtype: Dtype) -> Result<()> {
        Writer::check_as(path, dtype, self.container(), &self.layout(), self.form())
    }

    /// `n` inputs and the output: the positionals in order, `--out`
    /// taking the output's place. None stands for stdin or stdout.
    pub fn files(&self, n: usize) -> Result<(Vec<Option<PathBuf>>, Option<PathBuf>)> {
        let pos = &self.files;
        let out = self.out.as_ref().or(self.o.as_ref());
        let max = if out.is_some() { n } else { n + 1 };
        if pos.len() > max {
            let read = if n == 1 {
                "one input is read".to_string()
            } else {
                format!("{n} inputs are read")
            };
            let why = if out.is_some() {
                format!(
                    "the output is named by --out (or -o), so every file is an input, and {read}"
                )
            } else {
                format!("{read} and one output written")
            };
            bail!("'{}' is one file too many: {why}", pos[max].display());
        }
        let mut inputs: Vec<Option<PathBuf>> =
            (0..n).map(|i| pos.get(i).and_then(|p| dash(p))).collect();
        if n > 1 && pos.len() < n {
            bail!("expected {n} inputs, got {}", pos.len());
        }
        if n == 1 && pos.is_empty() {
            inputs = vec![None];
        }
        let output = match out {
            Some(o) => dash(o),
            None => pos.get(n).and_then(|p| dash(p)),
        };
        if let Some(o) = &output
            && inputs.iter().flatten().any(|i| one_file(i, o))
        {
            bail!(
                "output '{}' is also an input; a tool cannot read and overwrite one file. write to another \
                 name, then mv",
                o.display()
            );
        }
        Ok((inputs, output))
    }
}

/// A tool's typed arguments from its matches (which the history stamp
/// also reads, for the order the options were given in).
pub fn parse<T: FromArgMatches>(m: &ArgMatches) -> Result<T> {
    T::from_arg_matches(m).map_err(|e| Error::new(clap_line(&e)))
}

/// Whether clap's "error" is text to show (help, the version), not a
/// refusal.
pub fn shows_text(e: &clap::Error) -> bool {
    use clap::error::ErrorKind::{
        DisplayHelp, DisplayHelpOnMissingArgumentOrSubcommand, DisplayVersion,
    };
    matches!(
        e.kind(),
        DisplayHelp | DisplayHelpOnMissingArgumentOrSubcommand | DisplayVersion
    )
}

/// A refusal of clap's as one line, the way a tool's own refusal reads:
/// clap's message without its `error: `, its usage line and its pointer
/// to `--help`, a continuation line (a missing argument of several) after
/// a blank, and a tip in parentheses (`unrecognized subcommand 'nosie'
/// (a similar subcommand exists: 'noise')`). A value is left as it was
/// given. Help and the version come back whole.
pub fn clap_line(e: &clap::Error) -> String {
    let text = e.render().to_string();
    if shows_text(e) {
        return text.trim_end().to_string();
    }
    let mut line = String::new();
    let mut tips = String::new();
    for l in text.lines() {
        if l.starts_with("Usage:") || l.starts_with("For more information") {
            break;
        }
        if let Some(tip) = l.trim_start().strip_prefix("tip: ") {
            write!(tips, " ({tip})").expect("a String takes a write");
        } else if let Some(head) = l.strip_prefix("error: ") {
            line.push_str(head);
        } else if !l.trim().is_empty() {
            write!(line, " {}", l.trim_start()).expect("a String takes a write");
        }
    }
    line + &tips
}

/// A per-axis value, `AXIS=VALUE` with AXIS counted from 1 (window's
/// `--n=1=256`, smooth's `--rect=2=5`): clap's value parser for it.
pub fn axis_value<T: std::str::FromStr>(s: &str) -> std::result::Result<(usize, T), String> {
    let (ax, v) = s
        .split_once('=')
        .ok_or_else(|| format!("'{s}' is not AXIS=VALUE (e.g. 1=256)"))?;
    let ax: usize = ax
        .trim()
        .parse()
        .map_err(|_| format!("'{ax}' is not an axis number"))?;
    if ax == 0 {
        return Err("axes count from 1".to_string());
    }
    if ax > gabbro_core::meta::MAX_AXES {
        return Err(format!(
            "axis {ax} is past the {} axes a cube may have",
            gabbro_core::meta::MAX_AXES
        ));
    }
    let v = v
        .trim()
        .parse()
        .map_err(|_| format!("'{v}' is not a value for axis {ax}"))?;
    Ok((ax, v))
}

/// The second input of a tool that reads two (convolve's filter,
/// correlate's second traces): `--key=FILE`, as a step of a chain or a
/// call from python names it, or else the second positional, as the C
/// tools take it (`-` for standard input, when the first is a file),
/// refused with `missing` when there is none. The options
/// come back with that positional taken out, so the rest are the input
/// and the output as for any tool, with the second input and the inputs
/// the history line records. Beside `--key=FILE` a second positional is
/// refused: C reads it as the second input, so taken as the output here
/// it would be a file the caller means to read, written over. The output
/// is then named by `--out` or `-o`, or goes to standard output.
pub fn second_input(
    common: &Common,
    key: &str,
    named: Option<&Path>,
    missing: &str,
) -> Result<(Common, PathBuf, Vec<Option<PathBuf>>)> {
    let mut rest = common.clone();
    let second = match named {
        Some(p) => {
            if let Some(extra) = rest.files.get(1) {
                bail!(
                    "'{}' is one file too many: --{key} names the second input, so one input is read, and the output \
                     is named by --out (or -o) or goes to standard output. without --{key} a second file is read as \
                     the second input, so it is not taken as the output here",
                    extra.display()
                );
            }
            p.to_path_buf()
        }
        None if rest.files.len() < 2 => bail!("{missing}"),
        None => rest.files.remove(1),
    };
    let (mut inputs, _) = rest.files(1)?;
    if inputs[0].is_none() && dash(&second).is_none() {
        bail!("both inputs are standard input; name one of them");
    }
    if named.is_none() {
        inputs.push(dash(&second));
    }
    Ok((rest, second, inputs))
}

/// The files the side inputs `sides` read (an RSF header and its binary,
/// or a store), which no output may overwrite: the reader's own list, so
/// a header's binary elsewhere is held as the input's is. A file that
/// does not open is held by its name, and its own read says why.
pub fn side_files(sides: &[Option<&Path>]) -> Vec<PathBuf> {
    sides
        .iter()
        .flatten()
        .flat_map(|p| {
            // a file or a store is opened for the files it is made of; a
            // named pipe or the file on standard input is held by its name,
            // since an open would wait for a writer or take its reader's bytes
            let opens = std::fs::metadata(p).is_ok_and(|m| m.is_file() || m.is_dir())
                && !gabbro_core::pipeline::side::names_stdin(p);
            opens
                .then(|| Reader::open(Some(p)).ok().map(|r| r.files()))
                .flatten()
                .unwrap_or_else(|| vec![p.to_path_buf()])
        })
        .collect()
}

/// A file a side option reads is no output, as a positional input is
/// not: refused in the sentence of the input's own rule, which the
/// options every tool takes give when the file is named as an input.
pub fn side_clash(output: Option<&Path>, sides: &[Option<&Path>]) -> Result<()> {
    let Some(out) = output else { return Ok(()) };
    for side in sides.iter().flatten() {
        let probe = Common {
            files: vec![side.to_path_buf()],
            out: Some(out.to_path_buf()),
            ..Default::default()
        };
        probe.files(1)?;
    }
    Ok(())
}

/// The files a tool's side options write (winselect's --keepout and
/// --rmsout), held to the rule of gbcli_output_named and check_files in
/// src/cli/gbcli.c before anything is opened: none may be a file the call
/// names by position (an input or the output), the output --out or -o
/// names, the file on standard input, or a file a side option reads
/// (`ins`), and no two may be one file, where the later of the two in
/// `outs`, the tool's own order of its options, is the one named. Each is
/// refused in C's sentence, naming the option; a name that is empty names
/// no file and is refused too.
pub fn side_outputs(
    common: &Common,
    ins: &[Option<&Path>],
    outs: &[(&str, Option<&Path>)],
) -> Result<()> {
    let named: Vec<&Path> = common
        .files
        .iter()
        .chain(&common.out)
        .chain(&common.o)
        .map(PathBuf::as_path)
        .collect();
    // the output goes to standard output, so a file stdout is redirected to is the output too
    let to_stdout = matches!(common.files(1), Ok((_, None)));
    for (k, &(key, path)) in outs.iter().enumerate() {
        let Some(v) = path else { continue };
        if v.as_os_str().is_empty() {
            bail!("--{key} names no file");
        }
        let clash = named.iter().any(|f| one_file(f, v))
            || gabbro_core::pipeline::side::names_stdin(v)
            || (to_stdout && gabbro_core::pipeline::side::names_stdout(v))
            || ins.iter().flatten().any(|f| one_file(f, v))
            || outs[..k]
                .iter()
                .filter_map(|&(_, w)| w)
                .any(|w| one_file(w, v));
        if clash {
            bail!(
                "--{key}='{}' is also an input or the output; a tool cannot read and overwrite one file, or write one \
                 file twice. write to another name, then mv",
                v.display()
            );
        }
    }
    Ok(())
}

/// A side output of `dtype` samples held to this call's --rsf-form before
/// any work ([`side::check_form`](gabbro_core::pipeline::side::check_form)):
/// one an RSF file cannot spell in that form is refused naming its
/// option `key`, where its writer would refuse it once the run is done.
pub fn side_form(common: &Common, key: &str, path: Option<&Path>, dtype: Dtype) -> Result<()> {
    path.map_or(Ok(()), |p| {
        gabbro_core::pipeline::side::check_form(key, p, dtype, common.form())
    })
}

/// Write a side output whole ([`side::write`](gabbro_core::pipeline::side::write)),
/// its RSF samples placed as this call's --rsf-reldatapath or
/// --rsf-absdatapath places the output's, and say under the tool's name
/// where they went when the writer says so. `inputs` are the files the
/// run reads.
pub fn write_side(
    tool: &str,
    common: &Common,
    path: &Path,
    meta: &Meta,
    dtype: Dtype,
    block: gabbro_core::io::Block,
    inputs: &[PathBuf],
) -> Result<()> {
    if let Some(note) = gabbro_core::pipeline::side::write(
        path,
        meta,
        dtype,
        block,
        common.layout(),
        common.form(),
        inputs,
    )? {
        eprintln!("{tool}: {note}");
    }
    Ok(())
}

/// Whether `a` and `b` are one file, by the rule of same_file in
/// src/cli/gbcli.c: one name; one file once links are resolved, or one
/// regular file by device and inode (a hard link, or a name the file
/// system finds without regard to case); and, of two names neither of
/// which is there yet, one name in one directory, or names alike but for
/// the case of their ASCII letters in a directory that looks names up
/// without regard to case (as macOS formats its disks). The device and
/// inode are unix's: on Windows a hard link under another name is not
/// found to be the file, since stable Rust has no file identity there.
pub fn one_file(a: &Path, b: &Path) -> bool {
    if a == b {
        return true;
    }
    if let (Ok(x), Ok(y)) = (std::fs::canonicalize(a), std::fs::canonicalize(b)) {
        if x == y {
            return true;
        }
        return match (std::fs::metadata(&x), std::fs::metadata(&y)) {
            (Ok(m), Ok(n)) => m.is_file() && n.is_file() && one_inode(&m, &n) == Some(true),
            _ => false,
        };
    }
    // a link to a file not there yet names the file it will make
    let (a, b) = (&follow(a), &follow(b));
    if a == b {
        return true;
    }
    if a.symlink_metadata().is_ok() || b.symlink_metadata().is_ok() {
        return false;
    }
    let (Some((da, na)), Some((db, nb))) = (split_name(a), split_name(b)) else {
        return false;
    };
    if na.is_empty() || !na.eq_ignore_ascii_case(nb) {
        return false;
    }
    let one_dir = match (std::fs::canonicalize(&da), std::fs::canonicalize(&db)) {
        (Ok(x), Ok(y)) if x == y => true,
        (Ok(x), Ok(y)) => match (std::fs::metadata(x), std::fs::metadata(y)) {
            (Ok(m), Ok(n)) => one_inode(&m, &n) == Some(true),
            _ => false,
        },
        _ => false,
    };
    one_dir && (na == nb || folds_case(&da))
}

/// `p` with its symbolic links followed as far as they go, each target
/// taken from the link's own directory when it is relative: for a link
/// that does not resolve, the name of the file a write through it makes.
/// A loop of links stops after 40, as the system's own lookup does.
fn follow(p: &Path) -> PathBuf {
    let mut p = p.to_path_buf();
    for _ in 0..40 {
        let Ok(t) = std::fs::read_link(&p) else { break };
        p = match p.parent() {
            Some(d) if t.is_relative() => d.join(t),
            _ => t,
        };
    }
    p
}

/// The directory a name is in (`.` for a bare name) and its last part,
/// as C's split_path takes them; None for a name that ends in a slash or
/// has no last part.
fn split_name(p: &Path) -> Option<(PathBuf, &std::ffi::OsStr)> {
    if p.as_os_str()
        .to_string_lossy()
        .ends_with(std::path::is_separator)
    {
        return None;
    }
    let name = p.file_name()?;
    let dir = match p.parent() {
        Some(d) if !d.as_os_str().is_empty() => d.to_path_buf(),
        _ => PathBuf::from("."),
    };
    Some((dir, name))
}

/// Whether two files are one by device and inode; None where the system
/// gives neither (off unix), and nothing is said.
fn one_inode(a: &std::fs::Metadata, b: &std::fs::Metadata) -> Option<bool> {
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        Some(a.dev() == b.dev() && a.ino() == b.ino())
    }
    #[cfg(not(unix))]
    {
        let _ = (a, b);
        None
    }
}

/// Whether the directory `dir` looks names up without regard to case:
/// asked of the first of its entries (up to 256) whose name has an ASCII
/// letter, and when none has, of `dir` by its own name in its parent.
/// Nothing is written to find out, and false when nothing tells (C's
/// folds_case).
fn folds_case(dir: &Path) -> bool {
    if let Ok(entries) = std::fs::read_dir(dir) {
        for e in entries.take(256).flatten() {
            if let Some(f) = folds_by(dir, &e.file_name()) {
                return f;
            }
        }
    }
    let Ok(r) = std::fs::canonicalize(dir) else {
        return false;
    };
    match (r.parent(), r.file_name()) {
        (Some(p), Some(n)) => folds_by(p, n) == Some(true),
        _ => false,
    }
}

/// Whether the entry `name` of `dir` is found by its name with the case
/// of its ASCII letters swapped, as one file; None when that cannot tell
/// (a name with no such letter, or one that is not there). Off unix a
/// swapped name that is found is taken for the same entry.
fn folds_by(dir: &Path, name: &std::ffi::OsStr) -> Option<bool> {
    let name = name.to_str()?;
    let swapped: String = name
        .chars()
        .map(|c| {
            if c.is_ascii_lowercase() {
                c.to_ascii_uppercase()
            } else {
                c.to_ascii_lowercase()
            }
        })
        .collect();
    if swapped == name {
        return None;
    }
    let a = std::fs::symlink_metadata(dir.join(name)).ok()?;
    match std::fs::symlink_metadata(dir.join(&swapped)) {
        Ok(b) => Some(one_inode(&a, &b).unwrap_or(true)),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Some(false),
        Err(_) => None,
    }
}

/// clap's value parser for a count, which is at least 1: the type says so
/// from here on, so nothing past the command line checks for a zero.
pub fn count(s: &str) -> std::result::Result<NonZeroUsize, String> {
    let n: i128 = s
        .trim()
        .parse()
        .map_err(|_| format!("'{s}' is not a count"))?;
    usize::try_from(n)
        .ok()
        .and_then(NonZeroUsize::new)
        .ok_or_else(|| format!("{n} is not a count; it must be at least 1"))
}

/// A value that is finite and above zero (an interval, a frequency, a
/// velocity): clap's value parser, as [`count`] is for a count.
pub fn positive(s: &str) -> std::result::Result<Positive, String> {
    let v: f64 = s
        .trim()
        .parse()
        .map_err(|_| format!("'{s}' is not a number"))?;
    Positive::new(v)
        .ok_or_else(|| format!("{} is not a finite number above zero", token::double(v)))
}

/// A per-axis positive value, `AXIS=V` (spike's `--d=1=0.004`): clap's
/// value parser.
pub fn axis_positive(s: &str) -> std::result::Result<(usize, Positive), String> {
    let (ax, v) = axis_value::<String>(s)?;
    Ok((ax, positive(&v).map_err(|e| format!("{e} (axis {ax})"))?))
}

/// A per-axis count, `AXIS=N` (window's `--n=1=256`): clap's value parser.
pub fn axis_count(s: &str) -> std::result::Result<(usize, NonZeroUsize), String> {
    let (ax, v) = axis_value::<String>(s)?;
    Ok((ax, count(&v).map_err(|e| format!("{e} (axis {ax})"))?))
}

/// Per-axis values as one entry per axis (None where not given),
/// refusing an axis given twice for the same option.
pub fn by_axis<T: Copy>(name: &str, given: &[(usize, T)]) -> Result<Vec<Option<T>>> {
    let mut out = vec![None; given.iter().map(|&(ax, _)| ax).max().unwrap_or(0)];
    for &(ax, v) in given {
        if out[ax - 1].replace(v).is_some() {
            bail!("--{name} names axis {ax} twice");
        }
    }
    Ok(out)
}

fn dash(p: &Path) -> Option<PathBuf> {
    (p != Path::new("-")).then(|| p.to_path_buf())
}

/// The history line: "# <tool> <version> <key>:<value> ... < <inputs>",
/// parameters in the order given, each by its option's long name (so
/// `--key=value` types it back), floats as the header carries them, and
/// nothing from a clock or the environment.
pub fn stamp(tool: &str, m: &ArgMatches, inputs: &[Option<PathBuf>]) -> String {
    let sane = |s: &str| s.replace('=', ":").replace(['\n', '\r', '\t', '\x0c'], " ");
    let longs: Vec<(String, String)> = crate::tools::find(tool)
        .map(|t| {
            t.cli()
                .get_arguments()
                .filter_map(|a| Some((a.get_id().to_string(), a.get_long()?.to_string())))
                .collect()
        })
        .unwrap_or_default();
    let name = |id: &str| {
        longs
            .iter()
            .find(|(i, _)| i == id)
            .map_or(id.to_string(), |(_, l)| l.clone())
    };
    let mut given: Vec<(usize, String)> = m
        .ids()
        .filter(|id| !ROUTING.contains(&id.as_str()))
        .filter(|id| m.value_source(id.as_str()) == Some(ValueSource::CommandLine))
        .filter_map(|id| {
            let id = id.as_str();
            let at = m.index_of(id)?;
            let val = if let Ok(Some(vs)) = m.try_get_many::<f64>(id) {
                vs.map(f64::to_string).collect::<Vec<_>>().join(",")
            } else if let Ok(Some(vs)) = m.try_get_many::<Positive>(id) {
                // a float still, whatever its type promises: the same token
                vs.map(Positive::to_string).collect::<Vec<_>>().join(",")
            } else if let Ok(Some(v)) = m.try_get_one::<bool>(id) {
                (if *v { "y" } else { "n" }).to_string()
            } else {
                m.get_raw(id)?
                    .map(|v| v.to_string_lossy().into_owned())
                    .collect::<Vec<_>>()
                    .join(",")
            };
            Some((at, format!("{}:{}", sane(&name(id)), sane(&val))))
        })
        .collect();
    given.sort();
    let mut s = format!("# {tool} {VERSION}");
    for (_, kv) in given {
        s.push(' ');
        s.push_str(&kv);
    }
    if !inputs.is_empty() {
        s.push_str(" <");
        for i in inputs {
            s.push(' ');
            s.push_str(
                &i.as_ref()
                    .map(|p| sane(&p.to_string_lossy()))
                    .unwrap_or_else(|| "-".into()),
            );
        }
    }
    s
}

/// Bytes a tool may hold from --mem in gigabytes, if given.
pub fn mem_bytes(mem: Option<f64>) -> Result<Option<u64>> {
    match mem {
        Some(gb) if gb.is_nan() || gb <= 0.0 => bail!("--mem={gb} must be positive, in gigabytes"),
        Some(gb) => Ok(Some((gb * 1073741824.0) as u64)),
        None => Ok(None),
    }
}

/// Run `pipeline` from this call's input to its output: every step is
/// started (and every refusal made) before the output exists. `mem` is
/// --mem, for the tools that hold a whole cube (smooth, chain), and what
/// a compressed store's reads are held to as the input opens.
pub fn run_pipeline(
    tool: &str,
    common: &Common,
    mem: Option<f64>,
    pipeline: Pipeline,
) -> Result<()> {
    let (inputs, _) = common.files(1)?;
    let inp = Reader::open_within(inputs[0].as_deref(), mem_bytes(mem)?)?;
    // said by the step that read it, which in a chain is the first
    let reader = pipeline.first_name().unwrap_or(tool);
    for note in inp.notes() {
        eprintln!("{reader}: {note}");
    }
    run_pipeline_on(tool, common, mem, pipeline, inp)
}

/// [`run_pipeline`] on an input the tool has opened already (and said its
/// notes of): a tool that looks at the header before it picks its own
/// run hands over the reader, since stdin cannot be read a second time.
pub fn run_pipeline_on(
    tool: &str,
    common: &Common,
    mem: Option<f64>,
    pipeline: Pipeline,
    inp: Reader,
) -> Result<()> {
    run_held(tool, common, mem, pipeline, inp, None, &[])
}

/// Run `step` as `tool` from this call's input to its output, as a
/// pipeline of one, and say under the tool's name what the step notes:
/// what it notes as it starts (on the input's header) before the output
/// exists, and what it notes on the data once it has run, refused or not.
/// `sides` are the files the step reads beside its input, which the
/// output may not overwrite.
pub fn run_noted(
    tool: &str,
    m: &ArgMatches,
    common: &Common,
    step: Step,
    notes: &Notes,
    sides: &[Option<&Path>],
) -> Result<()> {
    let (inputs, _) = common.files(1)?;
    let inp = Reader::open(inputs[0].as_deref())?;
    for note in inp.notes() {
        eprintln!("{tool}: {note}");
    }
    let mut p = Pipeline::new();
    p.push(tool, step, stamp(tool, m, &inputs));
    run_held(tool, common, None, p, inp, Some(notes), sides)
}

/// [`run_noted`] with `step` made from the notes it says, after a file a
/// side option reads is refused as the output, before anything is read.
pub fn run_sided(
    tool: &str,
    m: &ArgMatches,
    common: &Common,
    sides: &[Option<&Path>],
    step: impl FnOnce(Notes) -> Result<Step>,
) -> Result<()> {
    let (_, output) = common.files(1)?;
    side_clash(output.as_deref(), sides)?;
    let notes = Notes::default();
    let step = step(notes.clone())?;
    run_noted(tool, m, common, step, &notes, sides)
}

/// The one run of a planned pipeline from `inp` to this call's output:
/// every step is started (and every refusal made) before the output
/// exists, and the output never names the input, a file a step reads as
/// it runs (pwd's --dip), or one of `sides`. What `notes` holds is said
/// once the steps have started and again once they have run.
fn run_held(
    tool: &str,
    common: &Common,
    mem: Option<f64>,
    mut pipeline: Pipeline,
    mut inp: Reader,
    notes: Option<&Notes>,
    sides: &[Option<&Path>],
) -> Result<()> {
    let say = || {
        for line in notes.map(Notes::take).unwrap_or_default() {
            eprintln!("{tool}: {line}");
        }
    };
    let (_, output) = common.files(1)?;
    if let Some(bytes) = mem_bytes(mem)? {
        pipeline.budget(bytes);
    }
    let plan = pipeline.plan(&inp.meta(), inp.dtype());
    say();
    let plan = plan?;
    let held: Vec<PathBuf> = inp
        .files()
        .into_iter()
        .chain(plan.reads())
        .chain(side_files(sides))
        .collect();
    let mut out = common.writer(output.as_deref(), plan.meta(), plan.dtype(), &held)?;
    if let Some(note) = out.note() {
        eprintln!("{tool}: {note}");
    }
    let done = pipeline::run_files(plan, &mut inp, &mut out);
    say();
    done?;
    out.finish()
}

/// Run one tool as a pipeline of one step, stamped as the tool.
pub fn run_step(
    tool: &str,
    m: &ArgMatches,
    common: &Common,
    mem: Option<f64>,
    step: Step,
) -> Result<()> {
    let (inputs, _) = common.files(1)?;
    let mut p = Pipeline::new();
    p.push(tool, step, stamp(tool, m, &inputs));
    run_pipeline(tool, common, mem, p)
}

/// [`run_step`] on an input the tool has opened already.
pub fn run_step_on(
    tool: &str,
    m: &ArgMatches,
    common: &Common,
    mem: Option<f64>,
    step: Step,
    inp: Reader,
) -> Result<()> {
    let (inputs, _) = common.files(1)?;
    let mut p = Pipeline::new();
    p.push(tool, step, stamp(tool, m, &inputs));
    run_pipeline_on(tool, common, mem, p, inp)
}

#[cfg(test)]
mod axis_tests {
    use super::*;

    #[test]
    fn an_axis_past_the_cap_is_refused_before_anything_is_sized_by_it() {
        assert_eq!(axis_value::<String>("64=x").unwrap().0, 64);
        let e = axis_value::<String>("99999999999=x").unwrap_err();
        assert!(e.contains("past the 64 axes"), "{e}");
    }

    #[test]
    fn a_positive_value_is_finite_and_above_zero() {
        assert_eq!(positive(" 0.004").map(Positive::get), Ok(0.004));
        assert_eq!(positive("1e-300").map(Positive::get), Ok(1e-300));
        for bad in ["0", "-0", "-1", "nan", "inf", "-inf", "1e999"] {
            let e = positive(bad).unwrap_err();
            assert!(
                e.ends_with("is not a finite number above zero"),
                "{bad}: {e}"
            );
        }
        assert_eq!(positive("x").unwrap_err(), "'x' is not a number");
        assert_eq!(
            axis_positive("2=0.1").map(|(ax, d)| (ax, d.get())),
            Ok((2, 0.1))
        );
        assert_eq!(
            axis_positive("2=0").unwrap_err(),
            "0 is not a finite number above zero (axis 2)"
        );
    }

    #[test]
    fn a_value_that_is_not_positive_is_refused_by_the_parser() {
        let cmd = crate::tools::find("resamp").unwrap().cli();
        let e = cmd.try_get_matches_from(["resamp", "--d1=0"]).unwrap_err();
        assert_eq!(e.kind(), clap::error::ErrorKind::ValueValidation, "{e}");
        assert!(
            e.to_string()
                .contains("0 is not a finite number above zero"),
            "{e}"
        );
    }
}

#[cfg(test)]
mod stamp_tests {
    use super::*;
    use clap::FromArgMatches;

    #[test]
    fn a_list_of_numbers_is_stamped_whole_and_given_once() {
        let cmd = <crate::tools::filter::Args as clap::CommandFactory>::command();
        let m = cmd
            .clone()
            .try_get_matches_from(["filter", "--f=0,0.25", "--a=1,0", "--pad"])
            .unwrap();
        crate::tools::filter::Args::from_arg_matches(&m).unwrap();
        assert_eq!(
            stamp("filter", &m, &[None]),
            format!("# filter {VERSION} f:0,0.25 a:1,0 pad:y < -")
        );
        let e = cmd
            .try_get_matches_from(["filter", "--f=0", "--f=0.5", "--a=1,0"])
            .unwrap_err();
        assert_eq!(e.kind(), clap::error::ErrorKind::ArgumentConflict, "{e}");
    }

    #[test]
    fn a_positive_is_stamped_as_the_header_carries_a_number() {
        let stamped = |tool: &str, words: &[&str]| {
            let cmd = crate::tools::find(tool).unwrap().cli();
            let m = cmd
                .try_get_matches_from(std::iter::once(tool).chain(words.iter().copied()))
                .unwrap();
            stamp(tool, &m, &[None])
        };
        assert_eq!(
            stamped("bandpass", &["--flo=1e-3", "--fhi=5.0"]),
            format!("# bandpass {VERSION} flo:0.001 fhi:5 < -")
        );
        assert_eq!(
            stamped("bandpass", &["--fhi=5e1"]),
            format!("# bandpass {VERSION} fhi:50 < -")
        );
        // the parser trims a blank, and the line's pairs are parted by blanks
        assert_eq!(
            stamped("bandpass", &["--flo= 5"]),
            format!("# bandpass {VERSION} flo:5 < -")
        );
        assert_eq!(
            stamped("resamp", &["--d1=2e-3"]),
            format!("# resamp {VERSION} d1:0.002 < -")
        );
        assert_eq!(
            stamped("velan", &["--v0=1.50", "--dv=.1", "--nv=30"]),
            format!("# velan {VERSION} v0:1.5 dv:0.1 nv:30 < -")
        );
    }
}

#[cfg(test)]
mod side_output_tests {
    use super::*;

    fn common(files: &[&Path], out: Option<&Path>) -> Common {
        Common {
            files: files.iter().map(|p| p.to_path_buf()).collect(),
            out: out.map(Path::to_path_buf),
            ..Default::default()
        }
    }

    #[test]
    fn one_file_follows_c_for_files_there_and_names_not_there_yet() {
        let dir = std::env::temp_dir().join(format!("gb-one-file-{}", std::process::id()));
        std::fs::create_dir_all(dir.join("new")).unwrap();
        let x = dir.join("x.rsf");
        std::fs::write(&x, b"x").unwrap();
        std::fs::hard_link(&x, dir.join("hard.rsf")).unwrap();
        // a hard link is found by device and inode, which unix alone gives
        assert_eq!(one_file(&x, &dir.join("hard.rsf")), cfg!(unix));
        assert!(one_file(&x, &dir.join("new/../x.rsf")));
        assert!(one_file(&dir.join("o.rsf"), &dir.join("new/../o.rsf")));
        assert!(!one_file(&dir.join("o.rsf"), &dir.join("p.rsf")));
        assert!(!one_file(&dir.join("o.rsf"), &dir.join("new/o.rsf")));
        assert!(!one_file(&x, &dir.join("o.rsf")));
        // alike but for case: one file exactly where the directory folds case
        let folds = dir.join("X.RSF").exists();
        assert_eq!(one_file(&dir.join("c.rsf"), &dir.join("C.rsf")), folds);
        assert_eq!(
            one_file(&dir.join("new/c.rsf"), &dir.join("new/C.rsf")),
            folds
        );
        // a link to a file not there yet names that file
        #[cfg(unix)]
        {
            std::os::unix::fs::symlink("m.rsf", dir.join("lk.rsf")).unwrap();
            assert!(one_file(&dir.join("m.rsf"), &dir.join("lk.rsf")));
            assert!(!one_file(&dir.join("n.rsf"), &dir.join("lk.rsf")));
        }
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn the_output_is_held_to_the_inputs_by_the_whole_same_file_rule() {
        let dir = std::env::temp_dir().join(format!("gb-files-one-file-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let x = dir.join("x.rsf");
        std::fs::write(&x, b"x").unwrap();
        std::fs::hard_link(&x, dir.join("hard.rsf")).unwrap();
        let refused = |c: Common| c.files(1).err().map(|e| e.to_string()).unwrap_or_default();
        // a hard link is the input by device and inode, which unix alone gives
        let e = refused(common(&[&x, &dir.join("hard.rsf")], None));
        assert_eq!(
            e.starts_with("output '") && e.contains("is also an input"),
            cfg!(unix),
            "{e}"
        );
        let e = refused(common(&[&x], Some(&dir.join("hard.rsf"))));
        assert_eq!(e.contains("is also an input"), cfg!(unix), "{e}");
        // alike but for case: the input exactly where the directory folds case
        let folds = dir.join("X.RSF").exists();
        assert_eq!(
            refused(common(&[&x, &dir.join("X.rsf")], None)).contains("is also an input"),
            folds
        );
        // a link to a file not there yet names that file
        #[cfg(unix)]
        {
            std::os::unix::fs::symlink("y.rsf", dir.join("lk.rsf")).unwrap();
            assert!(
                refused(common(&[&dir.join("y.rsf"), &dir.join("lk.rsf")], None))
                    .contains("is also an input")
            );
        }
        assert!(common(&[&x, &dir.join("o.rsf")], None).files(1).is_ok());
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn a_side_output_is_refused_in_c_sentence_naming_the_option() {
        let dir = std::env::temp_dir().join(format!("gb-side-outputs-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let (inp, out, d, s) = (
            dir.join("in.rsf"),
            dir.join("out.rsf"),
            dir.join("d.rsf"),
            dir.join("s.rsf"),
        );
        std::fs::write(&inp, b"x").unwrap();
        std::fs::write(&d, b"x").unwrap();
        let said = |v: &Path, key: &str| {
            format!(
                "--{key}='{}' is also an input or the output; a tool cannot read and overwrite one file, or write \
                 one file twice. write to another name, then mv",
                v.display()
            )
        };
        let by_pos = common(&[&inp, &out], None);
        let by_out = common(&[&inp], Some(&out));
        let cases: [(&Common, [Option<&Path>; 2], &Path, &str); 6] = [
            (&by_pos, [Some(&inp), None], &inp, "keepout"),
            (&by_pos, [Some(&out), None], &out, "keepout"),
            (&by_out, [None, Some(&out)], &out, "rmsout"),
            (&by_out, [Some(&d), None], &d, "keepout"),
            (&by_out, [Some(&s), Some(&s)], &s, "rmsout"),
            (&by_out, [None, Some(&d)], &d, "rmsout"),
        ];
        for (c, [k, r], v, key) in cases {
            let e = side_outputs(c, &[Some(&d)], &[("keepout", k), ("rmsout", r)])
                .unwrap_err()
                .to_string();
            assert_eq!(e, said(v, key));
        }
        assert!(
            side_outputs(
                &by_out,
                &[Some(&d)],
                &[("keepout", Some(&s)), ("rmsout", None)]
            )
            .is_ok()
        );
        let e = side_outputs(&by_out, &[], &[("keepout", Some(Path::new("")))])
            .unwrap_err()
            .to_string();
        assert_eq!(e, "--keepout names no file");
        std::fs::remove_dir_all(&dir).unwrap();
    }
}

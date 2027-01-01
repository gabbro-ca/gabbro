// gb in: report the shape, format, and size of a file.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/in/main.c, and the header-only open of
// open_read_impl and gb_binary_bytes in src/libgb/file.c.

use std::fs::{self, File};
use std::io::{self, Read, Seek, Write};
use std::path::{Path, PathBuf};

use clap::ArgMatches;
use gabbro_core::io::any::{Reader, reads_store};
use gabbro_core::io::arrow::MAGIC;
use gabbro_core::io::rsf::{Dict, Encoding, HDR_MAX, Header, SEP, parse};
use gabbro_core::kernels::r#in::{AxisTokens, Report};
use gabbro_core::pipeline::Step;
use gabbro_core::{Dtype, Error, Meta, Result, bail, token};

use crate::cli;
use crate::tools::ToolArgs;
use crate::tools::disfil::{report_begin, report_files};

/// Report the shape, format, and size of a file
#[derive(clap::Parser)]
#[command(
    name = "in",
    long_about = "Every file named is reported on, in order; with none, the header on the standard input. The \
                  report gives the binary's location, the element type and form, each axis as its header states \
                  it (? for a d or o the header does not state), the free keys after the axes (a number bare, \
                  anything else quoted, each at its last binding), and the element and byte counts. --json gives \
                  one object a file, with the free keys under \"keys\" and the history lines under \"history\". \
                  Only the header is read; the binary is measured, never loaded, and one that is missing or not \
                  the size the header declares is said after the report, with exit status 1. A header on a pipe \
                  is followed by reading the rest of the pipe, dropped, before the exit, so the \
                  program writing it finishes instead of being stopped by SIGPIPE or a broken pipe, and a pipeline \
                  under pipefail keeps its status of 0. A zarr store or an \
                  arrow file is described from its metadata, its type by its numpy name, its form zarr or arrow, \
                  and its bytes the samples' uncompressed size. The report is text on the standard output, or in \
                  the file --out (-o) names."
)]
pub struct Args {
    /// emit one json object per file instead of the text report
    #[arg(long)]
    pub json: bool,
    #[command(flatten)]
    pub common: cli::Common,
}

/// A header read alone: its text, whether a binary follows it in the
/// same stream, where that binary starts, and the size of the file
/// holding it when that is a regular file.
struct HeaderText {
    text: Vec<u8>,
    packed: bool,
    offset: u64,
    file_len: Option<u64>,
}

/// Header text from `r` up to the binary separator or the end; of an
/// arrow stream, only the bytes read when its marker shows, so it is
/// refused by name at any length, not by the header's cap.
fn read_header(r: &mut dyn Read) -> Result<(Vec<u8>, bool)> {
    let mut buf = Vec::with_capacity(8192);
    let mut chunk = vec![0u8; 65536];
    loop {
        let got = r.read(&mut chunk)?;
        if got == 0 {
            return Ok((buf, false));
        }
        let from = buf.len().saturating_sub(SEP.len() - 1);
        buf.extend_from_slice(&chunk[..got]);
        if buf.starts_with(&MAGIC) {
            return Ok((buf, false));
        }
        if let Some(at) = buf[from..].windows(SEP.len()).position(|w| w == SEP) {
            buf.truncate(from + at);
            if buf.len() > HDR_MAX {
                bail!("header exceeds 1 MiB, the cap, before any binary separator");
            }
            return Ok((buf, true));
        }
        if buf.len() > HDR_MAX {
            bail!("header exceeds 1 MiB, the cap, before any binary separator");
        }
    }
}

/// The standard input as a file, where the platform gives one.
#[cfg(unix)]
fn stdin_file() -> Option<File> {
    use std::os::fd::AsFd;
    io::stdin()
        .as_fd()
        .try_clone_to_owned()
        .ok()
        .map(File::from)
}

#[cfg(windows)]
fn stdin_file() -> Option<File> {
    use std::os::windows::io::AsHandle;
    io::stdin()
        .as_handle()
        .try_clone_to_owned()
        .ok()
        .map(File::from)
}

#[cfg(not(any(unix, windows)))]
fn stdin_file() -> Option<File> {
    None
}

/// Whether `f` is a pipe or a socket.
#[cfg(unix)]
fn is_pipe(f: &File) -> bool {
    use std::os::unix::fs::FileTypeExt;
    f.metadata().is_ok_and(|m| {
        let ft = m.file_type();
        ft.is_fifo() || ft.is_socket()
    })
}

/// What kind of object `f` is, by kernel32's GetFileType, a system
/// library of every windows target: 1 a disk file, 2 a console or
/// another character device, 3 a pipe or a socket.
#[cfg(windows)]
fn windows_type(f: &File) -> u32 {
    use std::os::windows::io::AsRawHandle;
    #[link(name = "kernel32")]
    unsafe extern "system" {
        fn GetFileType(handle: *mut std::ffi::c_void) -> u32;
    }
    // SAFETY: the handle is f's own and open for the call; GetFileType
    // only reads what kind of object it names
    unsafe { GetFileType(f.as_raw_handle()) }
}

/// Whether `f` is a pipe or a socket.
#[cfg(windows)]
fn is_pipe(f: &File) -> bool {
    windows_type(f) == 3
}

/// Whether `f` is a regular file, whose length is the bytes it holds:
/// windows says a pipe is a file too, so there it must be a disk file.
fn is_regular(f: &File) -> bool {
    #[cfg(windows)]
    if windows_type(f) != 1 {
        return false;
    }
    f.metadata().is_ok_and(|m| m.is_file())
}

/// The rest of a pipe on the standard input, read and dropped before the
/// exit: the report needs only the header, and a program still writing
/// the binary was stopped by SIGPIPE or a broken pipe when this exited,
/// which a shell's pipefail made the pipeline's status (issue #583). A
/// file or a terminal on the standard input is left alone, as C's
/// drain_pipe leaves it.
#[cfg(any(unix, windows))]
fn drain_pipe() {
    let Some(mut f) = stdin_file() else { return };
    if !is_pipe(&f) {
        return;
    }
    let mut buf = vec![0u8; 65536];
    loop {
        match f.read(&mut buf) {
            Ok(0) => break,
            Ok(_) => {}
            Err(e) if e.kind() == io::ErrorKind::Interrupted => {}
            Err(_) => break,
        }
    }
}

#[cfg(not(any(unix, windows)))]
fn drain_pipe() {}

/// The header of `path` (the standard input for None), read alone.
fn open_text(path: Option<&Path>) -> Result<HeaderText> {
    let file = match path {
        Some(p) => Some(
            File::open(p).map_err(|e| Error::io(format!("cannot open '{}': {e}", p.display())))?,
        ),
        None => stdin_file(),
    };
    let Some(mut f) = file else {
        let (text, packed) = read_header(&mut io::stdin().lock())?;
        return Ok(HeaderText {
            text,
            packed,
            offset: 0,
            file_len: None,
        });
    };
    let regular = is_regular(&f);
    let start = if regular { f.stream_position()? } else { 0 };
    let (text, packed) = read_header(&mut f)?;
    let file_len = if regular {
        Some(f.metadata()?.len())
    } else {
        None
    };
    let offset = start + text.len() as u64 + SEP.len() as u64;
    Ok(HeaderText {
        text,
        packed,
        offset,
        file_len,
    })
}

/// The data_format of a header, and the type and form it names.
fn format_names(dtype: Dtype, enc: Encoding) -> (&'static str, &'static str, &'static str) {
    let kind = match dtype {
        Dtype::C32 => "complex",
        Dtype::I32 => "int",
        Dtype::U8 => "uchar",
        Dtype::F64 => "double",
        Dtype::I16 => "short",
        _ => "float",
    };
    match enc {
        Encoding::Ascii => ("ascii_float", kind, "ascii"),
        Encoding::Xdr => ("xdr_float", kind, "xdr"),
        Encoding::Native => {
            let name = match dtype {
                Dtype::C32 => "native_complex",
                Dtype::I32 => "native_int",
                Dtype::U8 => "native_uchar",
                Dtype::F64 => "native_double",
                Dtype::I16 => "native_short",
                _ => "native_float",
            };
            (name, kind, "native")
        }
    }
}

/// What the binary `p` names is, when it can never be read as one: a
/// directory always, and a device or a named pipe when the header
/// declares samples of a width (`sized`), since neither has a size to
/// hold to the header.
fn misfit(p: &Path, sized: bool) -> Option<&'static str> {
    let ft = fs::metadata(p).ok()?.file_type();
    if ft.is_dir() {
        return Some("a directory");
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::FileTypeExt;
        if sized && (ft.is_char_device() || ft.is_block_device()) {
            return Some("a device");
        }
        if sized && ft.is_fifo() {
            return Some("a named pipe");
        }
    }
    #[cfg(not(unix))]
    let _ = sized;
    None
}

/// One file described: the report, and what is wrong with its binary,
/// said after it.
struct Described {
    report: Report,
    problem: Option<String>,
}

/// Describe the header of `path` (the standard input for None) without
/// reading its binary: refused when the header cannot be read, and the
/// binary measured against what the header declares.
fn describe(path: Option<&Path>) -> Result<Described> {
    let name = path.map_or("in".to_string(), |p| p.display().to_string());
    let src = path.map_or("stdin".to_string(), |p| p.display().to_string());
    let h = open_text(path)?;
    if h.text.starts_with(&MAGIC) {
        bail!(
            "'{src}' is an arrow stream, which gb in describes by its file name, not on the standard input"
        );
    }
    if let Some(nul) = h.text.iter().position(|&c| c == 0) {
        bail!("header holds a NUL byte at offset {nul}");
    }
    let mut dict = Dict::new();
    let history = parse(&mut dict, &h.text)?;
    let header = Header::read(&h.text)?;
    if header.ndim() == 0 {
        if h.text.is_empty() && !h.packed {
            bail!(
                "'{src}' is empty (0 bytes); an output redirected onto its input is the usual cause"
            );
        }
        bail!("'{src}' is not an RSF header (no n1= line)");
    }
    for note in header.number_notes(&src) {
        eprintln!("in: {note}");
    }
    let ascii = header.encoding == Encoding::Ascii;
    let elements = header.size().unwrap_or(0);
    let esize = header.esize();
    let bytes = if ascii {
        None
    } else {
        elements.checked_mul(esize as i64)
    };

    // where the binary is, and how many bytes it holds
    let (pay, have): (Option<PathBuf>, Option<u64>) = if h.packed {
        (None, h.file_len.map(|len| len.saturating_sub(h.offset)))
    } else {
        let Some(in_val) = dict.get("in") else {
            bail!("header has no in= key")
        };
        if in_val == "stdin" {
            bail!("in=stdin but the stream holds no binary separator");
        }
        let v = Path::new(in_val);
        let bin = match path.and_then(Path::parent) {
            Some(dir) if v.is_relative() && !dir.as_os_str().is_empty() => dir.join(v),
            _ => v.to_path_buf(),
        };
        let have = fs::metadata(&bin).ok().map(|m| m.len());
        (Some(bin), have)
    };
    let problem = match (&pay, have) {
        (None, None) => None,
        (Some(p), None) => Some(format!("{name}: cannot read binary '{}'", p.display())),
        (pay, Some(have)) => {
            let kind = pay
                .as_deref()
                .and_then(|p| misfit(p, !ascii && elements != 0));
            let where_ = pay
                .as_ref()
                .map_or("the packed binary".to_string(), |p| p.display().to_string());
            match (kind, bytes) {
                (Some(kind), _) => Some(format!("{name}: in= names {kind}, not a file ({where_})")),
                (None, Some(want)) if !ascii && have != want as u64 => Some(format!(
                    "{name}: {where_} holds {have} bytes, header declares {want}"
                )),
                _ => None,
            }
        }
    };

    let (data_format, kind, form) = format_names(header.dtype, header.encoding);
    let token = |stem: &str, i: usize| dict.get(&format!("{stem}{i}")).map(str::to_string);
    let axes = (1..=header.ndim())
        .map(|i| AxisTokens {
            n: header.axes[i - 1].n,
            d: token("d", i),
            o: token("o", i),
            label: token("label", i),
            unit: token("unit", i),
        })
        .collect();
    let keys = dict
        .iter()
        .filter(|b| !gabbro_core::io::rsf::is_reserved(&b.key))
        .map(|b| (b.key.clone(), b.val.clone()))
        .collect();
    let report = Report {
        name,
        in_val: dict.get("in").map(str::to_string),
        data_format: Some(data_format.into()),
        kind: kind.into(),
        form: form.into(),
        esize: if ascii { 0 } else { esize },
        elements,
        bytes,
        axes,
        keys,
        history,
    };
    Ok(Described { report, problem })
}

/// Whether `p` is a zarr store or an arrow file, which `describe_meta`
/// reports on: an RSF header is described from its own text.
fn not_rsf(p: &Path) -> bool {
    if reads_store(p) {
        return true;
    }
    // only a regular file is read twice: a pipe's first bytes would be
    // gone before its header is, and an arrow stream on one is refused
    // by name when the header is read
    let mut head = Vec::with_capacity(4);
    p.is_file()
        && File::open(p).is_ok_and(|f| f.take(4).read_to_end(&mut head).is_ok())
        && head == MAGIC
}

/// Describe a zarr store or an arrow file `p` from the header it opens
/// with: every axis states its d and o, there is no in=, and the bytes
/// are the samples' own, uncompressed.
fn describe_meta(p: &Path) -> Result<Described> {
    // no sample is read, so no read of a store is held to any budget
    let r = Reader::open_within(Some(p), Some(u64::MAX))?;
    let (m, dtype): (Meta, Dtype) = (r.meta(), r.dtype());
    let form = if matches!(r, Reader::Zarr(_)) {
        "zarr"
    } else {
        "arrow"
    };
    let Some(elements) = m
        .counts()
        .iter()
        .try_fold(1i64, |acc, &n| acc.checked_mul(i64::try_from(n).ok()?))
    else {
        bail!("'{}' holds more elements than an int64 counts", p.display());
    };
    let report = Report {
        name: p.display().to_string(),
        in_val: None,
        data_format: None,
        kind: dtype.name().into(),
        form: form.into(),
        esize: dtype.size(),
        elements,
        bytes: elements.checked_mul(dtype.size() as i64),
        axes: m
            .axes
            .iter()
            .map(|a| AxisTokens {
                n: a.n,
                d: Some(token::double(a.d)),
                o: Some(token::double(a.o)),
                label: a.label.clone(),
                unit: a.unit.clone(),
            })
            .collect(),
        keys: m
            .keys
            .iter()
            .map(|kv| (kv.key.clone(), kv.val.to_string()))
            .collect(),
        history: m.history.clone(),
    };
    Ok(Described {
        report,
        problem: None,
    })
}

/// Each file in turn; one that cannot be read is said and the rest go on.
impl ToolArgs for Args {
    const NAME: &'static str = "in";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        bail!("in prints a report, so it is no step of a chain")
    }

    fn run(&self, _m: &ArgMatches) -> Result<()> {
        let (inputs, mut out) = report_files(&self.common, false)?;
        let mut w: Option<Box<dyn Write>> = None;
        let mut failed = false;
        for input in &inputs {
            let described = match input.as_deref() {
                Some(p) if not_rsf(p) => describe_meta(p),
                path => describe(path),
            };
            let d = match described {
                Ok(d) => d,
                Err(e) => {
                    eprintln!("in: {e}");
                    failed = true;
                    continue;
                }
            };
            // the report's file is made once a header has been read, so a
            // call whose every input fails leaves none
            if w.is_none() {
                match report_begin(out.take().as_deref()) {
                    Ok(b) => w = Some(b),
                    Err(e) => {
                        eprintln!("in: {e}");
                        failed = true;
                        continue;
                    }
                }
            }
            let text = if self.json {
                d.report.json("gabbro.in/1")
            } else {
                d.report.text()
            };
            if let Some(w) = w.as_mut() {
                w.write_all(text.as_bytes())?;
                w.flush()?;
            }
            if let Some(problem) = d.problem {
                eprintln!("in: {problem}");
                failed = true;
            }
            if input.is_none() {
                drain_pipe();
            }
        }
        if failed {
            std::process::exit(1);
        }
        Ok(())
    }
}

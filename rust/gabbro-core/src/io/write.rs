// writing an RSF file: where the binary goes (packed, split under
// GB_DATAPATH, or beside), the header written lazily, and cleanup when a
// tool fails before it finishes.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of src/libgb/file.c; implements ADR 0013.

use std::fs::{self, File};
use std::io::{self, BufWriter, Write};
use std::path::{Path, PathBuf};

use same_file::Handle;

use crate::io::datapath::mirror_rel;
use crate::io::grammar::{self, HDR_MAX, SEP};
use crate::io::header::Header;
use crate::io::stream::{home_dir, is_stdin, resolve, stream_path, Std};
use crate::{bail, Error, Result};

/// Where a named output's binary goes (ADR 0013).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Layout {
    /// Split under GB_DATAPATH for a named output, packed for a pipe.
    Auto,
    /// One self-contained file: header, separator, binary.
    Packed,
    /// Always split; a pipe is refused.
    Split,
    /// `<header>@` beside the header.
    Beside,
}

/// Where an output's samples go.
enum Binary {
    /// After the header and the separator, in the same stream (`in="stdin"`).
    Packed,
    /// A file of its own, named by `in=` as `in_val`. Under GB_DATAPATH it
    /// sits in a mirror of the header's directory below `mirror_root`,
    /// whose emptied directories a discarded output removes again.
    File { path: PathBuf, in_val: String, mirror_root: Option<PathBuf> },
}

/// A file an output writes, and whether it was there before: one it
/// made is removed if the output is discarded, one it overwrote is emptied.
struct Target {
    path: PathBuf,
    made: bool,
}

type Stream = BufWriter<Box<dyn Write>>;

/// How far the writer has got.
enum Stage {
    /// Nothing written yet: the header goes to this stream first.
    Header(Stream),
    /// The header is out. Samples go to `bin`, or after the header in its
    /// own stream when packed.
    Samples { hdr: Stream, bin: Option<Stream> },
    /// Finished, or discarded.
    Done,
}

/// An RSF file open for writing. Set the header, then write the binary;
/// the header goes out on the first write. Dropped without `finish`, it
/// removes what it made, so a failed run leaves nothing plausible behind.
pub struct Output {
    pub header: Header,
    stamp: Option<String>,
    /// The header's file, unless it is a pipe.
    hdr_file: Option<Target>,
    binary: Binary,
    /// The binary's file once the header is out (a split output only).
    bin_file: Option<Target>,
    stage: Stage,
    /// A caution about where the output landed, for the tool to print.
    pub note: Option<String>,
}

fn mkdir_parents(p: &Path) -> Result<()> {
    if let Some(dir) = p.parent() {
        fs::create_dir_all(dir).map_err(|e| Error::io(format!("cannot create directory '{}': {e}", dir.display())))?;
    }
    Ok(())
}

fn stream(w: impl Write + 'static) -> Stream {
    BufWriter::with_capacity(1 << 20, Box::new(w))
}

impl Output {
    /// Plan `path`'s binary (or stdout's, when None) by `layout` and
    /// create the header file.
    pub fn create(path: Option<&Path>, layout: Layout) -> Result<Output> {
        Self::create_guarded(path, layout, &[])
    }

    /// [`Output::create`], refusing first an output whose header or binary
    /// is one of `inputs` (a tool cannot read a file and overwrite it; a
    /// mapped input would be cut from under its reader). Every check is
    /// made before the output exists, so a refusal leaves nothing to
    /// clean up and touches no file.
    pub fn create_guarded(path: Option<&Path>, layout: Layout, inputs: &[PathBuf]) -> Result<Output> {
        let mut note = None;
        let (hdr_file, binary, hdr): (Option<Target>, Binary, Stream) = match path {
            None => match Handle::stdout().ok().as_ref().and_then(|h| stream_path(Std::Out, h)) {
                // stdout redirected to a file: placed by that file's name
                Some(r) => {
                    if is_stdin(&r) {
                        bail!(
                            "standard output is redirected onto '{}', the file on standard input, which the \
                             shell emptied before the tool ran; write to another name, then mv",
                            r.display()
                        );
                    }
                    let binary = if layout == Layout::Packed { Binary::Packed } else { plan_binary(&r, layout, &mut note)? };
                    refuse(&r, &binary, inputs)?;
                    (Some(Target { path: r, made: true }), binary, stream(io::stdout()))
                }
                None => {
                    if layout == Layout::Split {
                        bail!("pack=n: a pipe has no name to place a binary by; name the output, or drop pack=n");
                    }
                    (None, Binary::Packed, stream(io::stdout()))
                }
            },
            Some(p) => {
                if is_stdin(p) {
                    bail!(
                        "'{}' is the file on standard input; a tool cannot read and overwrite one file. \
                         write to another name, then mv",
                        p.display()
                    );
                }
                let meta = fs::metadata(p).ok();
                let special = meta.as_ref().is_some_and(|m| !m.is_file());
                let binary =
                    if layout == Layout::Packed || special { Binary::Packed } else { plan_binary(p, layout, &mut note)? };
                refuse(p, &binary, inputs)?;
                let f = File::create(p).map_err(|e| Error::io(format!("cannot create '{}': {e}", p.display())))?;
                (Some(Target { path: p.to_path_buf(), made: meta.is_none() }), binary, stream(f))
            }
        };
        Ok(Output { header: Header::default(), stamp: None, hdr_file, binary, bin_file: None, stage: Stage::Header(hdr), note })
    }

    /// This writer's own history line, emitted after the inherited ones.
    pub fn set_stamp(&mut self, line: &str) -> Result<()> {
        if !grammar::value_ok(line) {
            bail!("a history line is one line, without the binary separator");
        }
        self.stamp = Some(line.to_string());
        Ok(())
    }

    /// Write the header, if it is not out yet, and open the binary.
    fn start_samples(&mut self) -> Result<()> {
        let Stage::Header(hdr) = &mut self.stage else { return Ok(()) };
        let in_val = match &self.binary {
            Binary::Packed => "stdin",
            Binary::File { in_val, .. } => in_val,
        };
        self.header.dict.set("in", in_val, true);
        if self.header.ndim() == 0 {
            bail!("no axes set");
        }
        let packed = matches!(self.binary, Binary::Packed);
        let mut text = self.header.compose(self.stamp.as_deref());
        if text.len() + if packed { 1 + SEP.len() } else { 1 } > HDR_MAX {
            bail!("header would be {} bytes, past the 1 MiB cap", text.len());
        }
        if packed {
            text.push(b'\n');
            text.extend_from_slice(SEP);
        }
        hdr.write_all(&text).map_err(|e| Error::io(format!("cannot write header: {e}")))?;
        let bin = match &self.binary {
            Binary::Packed => None,
            Binary::File { path, .. } => {
                hdr.flush().map_err(|e| Error::io(format!("cannot write header: {e}")))?;
                self.bin_file = Some(Target { path: path.clone(), made: !path.exists() });
                let f = File::create(path)
                    .map_err(|e| Error::io(format!("cannot create binary '{}': {e}", path.display())))?;
                Some(stream(f))
            }
        };
        // everything that can fail is done; the header stream moves on
        if let Stage::Header(hdr) = std::mem::replace(&mut self.stage, Stage::Done) {
            self.stage = Stage::Samples { hdr, bin };
        }
        Ok(())
    }

    /// Write raw binary bytes, emitting the header first if it is not out.
    pub fn write(&mut self, bytes: &[u8]) -> Result<()> {
        self.start_samples()?;
        let Stage::Samples { hdr, bin } = &mut self.stage else { bail!("the output is closed") };
        bin.as_mut().unwrap_or(hdr).write_all(bytes).map_err(|e| Error::io(format!("cannot write binary: {e}")))
    }

    /// Flush and close; the output is kept.
    pub fn finish(mut self) -> Result<()> {
        self.start_samples()?;
        if let Stage::Samples { hdr, bin } = &mut self.stage {
            for w in bin.iter_mut().chain([hdr]) {
                w.flush().map_err(|e| Error::io(format!("cannot flush output: {e}")))?;
            }
        }
        self.stage = Stage::Done;
        Ok(())
    }

    /// Close the streams and remove (or empty) what this output wrote,
    /// and the mirror directories it made empty.
    fn discard(&mut self) {
        fn remove(t: &Target) {
            let Ok(m) = fs::symlink_metadata(&t.path) else { return };
            let ft = m.file_type();
            if !(ft.is_file() || ft.is_symlink()) {
                return;
            }
            if t.made && fs::remove_file(&t.path).is_ok() {
                return;
            }
            let _ = fs::OpenOptions::new().write(true).open(&t.path).and_then(|f| f.set_len(0));
        }
        self.stage = Stage::Done;
        if let Some(t) = &self.hdr_file {
            remove(t);
        }
        if let Binary::File { path, mirror_root, .. } = &self.binary {
            // a binary planned but not yet opened was there before, if at all
            remove(self.bin_file.as_ref().unwrap_or(&Target { path: path.clone(), made: false }));
            if let Some(root) = mirror_root {
                let mut dir = path.parent();
                while let Some(d) = dir {
                    if d == root.as_path() || !d.starts_with(root) || fs::remove_dir(d).is_err() {
                        break;
                    }
                    dir = d.parent();
                }
            }
        }
    }
}

impl super::Sink for Output {
    fn start(&mut self, m: &crate::meta::Meta, fmt: crate::io::Format) -> Result<crate::io::Format> {
        // RSF has no double complex: it is written as native_complex, each
        // part rounded once, as gb fft1 writes a double input's spectrum
        let fmt = if fmt == crate::io::Format::NativeDoubleComplex { crate::io::Format::NativeComplex } else { fmt };
        self.header.set_format(fmt);
        self.header.set_meta(m)?;
        Ok(fmt)
    }

    fn write(&mut self, bytes: &[u8]) -> Result<()> {
        Output::write(self, bytes)
    }
}

impl Drop for Output {
    fn drop(&mut self) {
        if !matches!(self.stage, Stage::Done) {
            self.discard();
        }
    }
}

/// Refuse when the header at `target`, or the binary planned for it, is
/// the same file as one of `inputs`.
fn refuse(target: &Path, binary: &Binary, inputs: &[PathBuf]) -> Result<()> {
    let bin = match binary {
        Binary::Packed => None,
        Binary::File { path, .. } => Some(path.as_path()),
    };
    for t in [Some(target), bin].into_iter().flatten() {
        if inputs.iter().any(|i| same_file::is_same_file(i, t).unwrap_or(false)) {
            bail!("'{}' is also an input; a tool cannot read and overwrite one file. write to another name, then mv", t.display());
        }
    }
    Ok(())
}

/// Where `path`'s binary goes by `layout`: beside it, or in the
/// GB_DATAPATH mirror of its directory (made here), with a note when the
/// header itself is under GB_DATAPATH.
fn plan_binary(path: &Path, layout: Layout, note: &mut Option<String>) -> Result<Binary> {
    let base = path.file_name().map(|b| b.to_string_lossy().into_owned()).unwrap_or_default();
    if layout == Layout::Beside {
        let mut bin = path.as_os_str().to_owned();
        bin.push("@");
        return Ok(Binary::File { path: PathBuf::from(bin), in_val: format!("{base}@"), mirror_root: None });
    }
    let root = std::env::var("GB_DATAPATH").unwrap_or_default();
    if root.is_empty() {
        bail!(
            "no GB_DATAPATH for the binary: set GB_DATAPATH to a scratch directory, or --pack for one \
             self-contained file (--binary beside puts it beside '{}')",
            path.display()
        );
    }
    if !Path::new(&root).is_absolute() {
        bail!("GB_DATAPATH must be an absolute path, not '{root}'");
    }
    fs::create_dir_all(&root).map_err(|e| Error::io(format!("cannot create directory '{root}': {e}")))?;
    let rroot = resolve(Path::new(&root)).map_err(|e| Error::io(format!("cannot resolve GB_DATAPATH '{root}': {e}")))?;
    let dir = match path.parent() {
        Some(d) if !d.as_os_str().is_empty() => d.to_path_buf(),
        _ => std::env::current_dir()?,
    };
    let rdir = resolve(&dir)
        .map_err(|e| Error::io(format!("cannot resolve directory '{}' of '{}': {e}", dir.display(), path.display())))?;
    if rdir.starts_with(&rroot) {
        *note = Some(format!(
            "note: '{}' is under GB_DATAPATH, where binaries live and work does not; keep headers and scripts in \
             a backed-up directory",
            path.display()
        ));
    }
    let rhome = home_dir().and_then(|h| resolve(&h).ok());
    let mut bin = rroot.join(mirror_rel(&rdir, rhome.as_deref())).join(&base).into_os_string();
    bin.push("@");
    let bin = PathBuf::from(bin);
    mkdir_parents(&bin)?;
    Ok(Binary::File { in_val: bin.to_string_lossy().into_owned(), path: bin, mirror_root: Some(rroot) })
}

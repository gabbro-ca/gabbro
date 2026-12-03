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
use crate::io::format::{Sample, encode, fits};
use crate::io::grammar::{self, HDR_MAX, SEP};
use crate::io::header::Header;
use crate::io::stream::{Std, stream_path, is_stdin, resolve, home_dir};
use crate::{bail, Error, Result};

// ---- writing -------------------------------------------------------------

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

/// An RSF file open for writing. Set the header, then write the binary;
/// the header goes out on the first write. Dropped without `finish`, it
/// removes what it made, so a failed run leaves nothing plausible behind.
pub struct Output {
    pub header: Header,
    stamp: Option<String>,
    hdr_path: Option<PathBuf>,
    hdr_made: bool,
    bin_path: Option<PathBuf>,
    bin_made: bool,
    mirror_root: Option<PathBuf>,
    in_val: String,
    inlined: bool,
    hdr: Option<BufWriter<Box<dyn Write>>>,
    bin: Option<BufWriter<Box<dyn Write>>>,
    flushed: bool,
    finished: bool,
    /// A caution about where the output landed, for the tool to print.
    pub note: Option<String>,
}

fn mkdir_parents(p: &Path) -> Result<()> {
    if let Some(dir) = p.parent() {
        fs::create_dir_all(dir).map_err(|e| Error::new(format!("cannot create directory '{}': {e}", dir.display())))?;
    }
    Ok(())
}

impl Output {
    /// Plan `path`'s binary (or stdout's, when None) by `layout` and
    /// create the header file.
    pub fn create(path: Option<&Path>, layout: Layout) -> Result<Output> {
        Self::create_guarded(path, layout, &[])
    }

    /// [`Output::create`], refusing first, before any file is opened or
    /// emptied, an output whose header or binary is one of `inputs` (a
    /// tool cannot read a file and overwrite it; a mapped input would be
    /// cut from under its reader).
    pub fn create_guarded(path: Option<&Path>, layout: Layout, inputs: &[PathBuf]) -> Result<Output> {
        let mut out = Output {
            header: Header::default(),
            stamp: None,
            hdr_path: None,
            hdr_made: false,
            bin_path: None,
            bin_made: false,
            mirror_root: None,
            in_val: String::new(),
            inlined: false,
            hdr: None,
            bin: None,
            flushed: false,
            // disarmed until create succeeds: a refusal inside create
            // happens before any file is opened, and dropping the half-built
            // output must not clean up (empty) a path it only planned
            finished: true,
            note: None,
        };
        match path {
            None => {
                let redir = Handle::stdout().ok().as_ref().and_then(|h| stream_path(Std::Out, h));
                out.hdr = Some(BufWriter::with_capacity(1 << 20, Box::new(io::stdout())));
                if let Some(r) = redir {
                    if is_stdin(&r) {
                        bail!(
                            "standard output is redirected onto '{}', the file on standard input, which the \
                             shell emptied before the tool ran; write to another name, then mv",
                            r.display()
                        );
                    }
                    out.hdr_path = Some(r.clone());
                    out.hdr_made = true;
                    if layout != Layout::Packed {
                        out.plan_binary(&r, layout)?;
                        out.refuse(&r, inputs)?;
                        out.finished = false;
                        return Ok(out);
                    }
                }
                if layout == Layout::Split {
                    bail!("pack=n: a pipe has no name to place a binary by; name the output, or drop pack=n");
                }
                out.plan_packed();
            }
            Some(p) => {
                if is_stdin(p) {
                    bail!(
                        "'{}' is the file on standard input; a tool cannot read and overwrite one file. \
                         write to another name, then mv",
                        p.display()
                    );
                }
                let meta = fs::metadata(p).ok();
                out.hdr_made = meta.is_none();
                let special = meta.as_ref().map(|m| !m.is_file()).unwrap_or(false);
                if layout == Layout::Packed || special {
                    out.plan_packed();
                } else {
                    out.plan_binary(p, layout)?;
                }
                out.refuse(p, inputs)?;
                out.hdr_path = Some(p.to_path_buf());
                let f = File::create(p).map_err(|e| Error::new(format!("cannot create '{}': {e}", p.display())))?;
                out.hdr = Some(BufWriter::with_capacity(1 << 20, Box::new(f)));
            }
        }
        out.finished = false;
        Ok(out)
    }

    fn plan_packed(&mut self) {
        self.inlined = true;
        self.in_val = "stdin".into();
    }

    /// Refuse when the header at `target`, or the binary planned for it,
    /// is the same file as one of `inputs`.
    fn refuse(&self, target: &Path, inputs: &[PathBuf]) -> Result<()> {
        for t in [Some(target), self.bin_path.as_deref()].into_iter().flatten() {
            if inputs.iter().any(|i| same_file::is_same_file(i, t).unwrap_or(false)) {
                bail!(
                    "'{}' is also an input; a tool cannot read and overwrite one file. write to another name, then mv",
                    t.display()
                );
            }
        }
        Ok(())
    }

    fn plan_binary(&mut self, path: &Path, layout: Layout) -> Result<()> {
        let base = path.file_name().map(|b| b.to_string_lossy().into_owned()).unwrap_or_default();
        if layout == Layout::Beside {
            let mut bin = path.as_os_str().to_owned();
            bin.push("@");
            self.bin_path = Some(PathBuf::from(bin));
            self.in_val = format!("{base}@");
            return Ok(());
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
        fs::create_dir_all(&root).map_err(|e| Error::new(format!("cannot create directory '{root}': {e}")))?;
        let rroot = resolve(Path::new(&root)).map_err(|e| Error::new(format!("cannot resolve GB_DATAPATH '{root}': {e}")))?;
        let dir = match path.parent() {
            Some(d) if !d.as_os_str().is_empty() => d.to_path_buf(),
            _ => std::env::current_dir()?,
        };
        let rdir = resolve(&dir).map_err(|e| {
            Error::new(format!("cannot resolve directory '{}' of '{}': {e}", dir.display(), path.display()))
        })?;
        if rdir.starts_with(&rroot) {
            self.note = Some(format!(
                "note: '{}' is under GB_DATAPATH, where binaries live and work does not; keep headers and \
                 scripts in a backed-up directory",
                path.display()
            ));
        }
        let rhome = home_dir().and_then(|h| resolve(&h).ok());
        let mut bin = rroot.join(mirror_rel(&rdir, rhome.as_deref())).join(&base).into_os_string();
        bin.push("@");
        let bin = PathBuf::from(bin);
        mkdir_parents(&bin)?;
        self.in_val = bin.to_string_lossy().into_owned();
        self.bin_path = Some(bin);
        self.mirror_root = Some(rroot);
        Ok(())
    }

    /// This writer's own history line, emitted after the inherited ones.
    pub fn set_stamp(&mut self, line: &str) -> Result<()> {
        if !grammar::value_ok(line) {
            bail!("a history line is one line, without the binary separator");
        }
        self.stamp = Some(line.to_string());
        Ok(())
    }

    fn flush_header(&mut self) -> Result<()> {
        if self.flushed {
            return Ok(());
        }
        let in_val = self.in_val.clone();
        self.header.dict.set("in", &in_val, true);
        if self.header.ndim() == 0 {
            bail!("no axes set");
        }
        let mut text = self.header.compose(self.stamp.as_deref());
        if text.len() + if self.inlined { 1 + SEP.len() } else { 1 } > HDR_MAX {
            bail!("header would be {} bytes, past the 1 MiB cap", text.len());
        }
        if self.inlined {
            text.push(b'\n');
            text.extend_from_slice(SEP);
        }
        let hdr = self.hdr.as_mut().expect("header stream");
        hdr.write_all(&text).map_err(|e| Error::new(format!("cannot write header: {e}")))?;
        self.flushed = true;
        if !self.inlined {
            hdr.flush().map_err(|e| Error::new(format!("cannot write header: {e}")))?;
            let bp = self.bin_path.clone().expect("planned binary");
            self.bin_made = !bp.exists();
            let f = File::create(&bp).map_err(|e| Error::new(format!("cannot create binary '{}': {e}", bp.display())))?;
            self.bin = Some(BufWriter::with_capacity(1 << 20, Box::new(f)));
        }
        Ok(())
    }

    /// Write raw binary bytes, emitting the header first if it is not out.
    pub fn write(&mut self, bytes: &[u8]) -> Result<()> {
        self.flush_header()?;
        let w = if self.inlined { self.hdr.as_mut() } else { self.bin.as_mut() };
        w.expect("binary stream")
            .write_all(bytes)
            .map_err(|e| Error::new(format!("cannot write binary: {e}")))
    }

    /// Write samples of type `T` in the output's format, which must hold
    /// them (set it with `header.set_format(T::FORMAT)` or keep an xdr one).
    pub fn write_reals<T: Sample>(&mut self, data: &[T]) -> Result<()> {
        let fmt = self.header.format;
        if !fits::<T>(fmt) {
            bail!("data_format is {}; cannot write {} samples", fmt.name(), T::FORMAT.name());
        }
        if fmt == T::FORMAT {
            return self.write(bytemuck::cast_slice(data));
        }
        for chunk in data.chunks(1 << 16) {
            self.write(&encode(chunk, fmt))?;
        }
        Ok(())
    }

    /// Write floats in the output's format.
    pub fn write_f32(&mut self, data: &[f32]) -> Result<()> {
        if !self.header.format.is_float() {
            bail!("data_format is {}; convert explicitly", self.header.format.name());
        }
        self.write_reals(data)
    }

    /// Flush and close; the output is kept.
    pub fn finish(mut self) -> Result<()> {
        self.flush_header()?;
        for w in [self.bin.as_mut(), self.hdr.as_mut()].into_iter().flatten() {
            w.flush().map_err(|e| Error::new(format!("cannot flush output: {e}")))?;
        }
        self.finished = true;
        Ok(())
    }

    fn discard(&mut self) {
        fn remove(p: &Path, made: bool) {
            let Ok(m) = fs::symlink_metadata(p) else { return };
            let ft = m.file_type();
            if !(ft.is_file() || ft.is_symlink()) {
                return;
            }
            if made && fs::remove_file(p).is_ok() {
                return;
            }
            let _ = fs::OpenOptions::new().write(true).open(p).and_then(|f| f.set_len(0));
        }
        self.hdr = None;
        self.bin = None;
        if let Some(p) = &self.hdr_path {
            remove(p, self.hdr_made);
        }
        if let Some(b) = &self.bin_path {
            remove(b, self.bin_made);
            if let Some(root) = &self.mirror_root {
                let mut dir = b.parent();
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

impl Drop for Output {
    fn drop(&mut self) {
        if !self.finished {
            self.discard();
        }
    }
}


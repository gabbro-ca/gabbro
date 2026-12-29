// an input or output that is RSF, a Zarr store or an Arrow stream, picked
// by name or by the caller (and on stdin by what arrives), so a tool reads
// and writes them all the same way.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use std::fs::File;
use std::io::{self, BufWriter, Read, Seek, SeekFrom};
use std::path::{Path, PathBuf};

use same_file::Handle;

use super::arrow::{ArrowIn, ArrowOut, MAGIC};
use super::rsf::{Encoding, check_encoding, check_writable};
use super::stream::{Std, refuse_terminal, same_file, std_is_file, stream_path};
use super::zarr::{ZarrIn, ZarrOut};
use super::{Block, Dtype, Layout, Nans, RsfIn, RsfOut, Sink, Source, one_nan};
use crate::meta::Meta;
use crate::{Error, Result, bail};

/// Whether a named output is written as a store: any name but `.rsf` or
/// an arrow stream's, unless it is an existing file (an old RSF header
/// without the extension, or a device such as /dev/null), which keeps
/// its format.
pub fn writes_store(path: &Path) -> bool {
    path.extension().is_none_or(|e| e != "rsf")
        && !is_stream_name(path)
        && (!path.exists() || path.is_dir())
}

/// Whether a named input is a store (a directory with a zarr.json).
pub fn reads_store(path: &Path) -> bool {
    path.join("zarr.json").is_file()
}

/// A name an arrow stream is written to: `.arrows` (the stream format's
/// registered extension) or `.arrow`.
fn is_stream_name(path: &Path) -> bool {
    path.extension()
        .is_some_and(|e| e == "arrows" || e == "arrow")
}

/// What an output is written as, when the caller says so rather than
/// leaving it to the output's name.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Container {
    Zarr,
    Arrow,
    Rsf,
}

impl Container {
    fn what(self) -> &'static str {
        match self {
            Container::Zarr => "a zarr store",
            Container::Arrow => "an arrow stream",
            Container::Rsf => "RSF",
        }
    }
}

/// An opened input.
#[allow(clippy::large_enum_variant, reason = "one per tool run")]
pub enum Reader {
    Rsf(RsfIn),
    Zarr(ZarrIn),
    Arrow(ArrowIn),
}

impl Reader {
    /// Open `path` (stdin for None): a store when it is one, an arrow
    /// stream when it starts as one, else RSF.
    pub fn open(path: Option<&Path>) -> Result<Reader> {
        match path {
            Some(p) if reads_store(p) => Ok(Reader::Zarr(ZarrIn::open(p)?)),
            Some(p) => {
                // opened once, as stdin is: a named pipe gives its bytes
                // once, so the first bytes are read again by a seek on a
                // regular file and handed on otherwise
                let mut f = File::open(p)
                    .map_err(|e| Error::io(format!("cannot open '{}': {e}", p.display())))?;
                let mut head = Vec::with_capacity(4);
                let _ = (&f).take(4).read_to_end(&mut head);
                let arrow = head == MAGIC;
                if f.metadata().is_ok_and(|m| m.is_file()) {
                    f.seek(SeekFrom::Start(0))?;
                    head.clear();
                }
                if arrow {
                    let r: Box<dyn Read + Send> =
                        Box::new(io::Cursor::new(head).chain(io::BufReader::new(f)));
                    let mut a = ArrowIn::new(r, &p.display().to_string())?;
                    a.path = Some(p.to_path_buf());
                    return Ok(Reader::Arrow(a));
                }
                Ok(Reader::Rsf(RsfIn::open_after(Some((p, f)), head)?))
            }
            None => {
                // the first bytes tell an arrow stream (its continuation
                // marker) from RSF header text; a file is read again from
                // the start, a pipe's bytes are handed on
                let h = Handle::stdin()?;
                let mut head = Vec::with_capacity(4);
                h.as_file().take(4).read_to_end(&mut head)?;
                let arrow = head == MAGIC;
                if std_is_file(Std::In, &h) {
                    h.as_file().seek(SeekFrom::Current(-(head.len() as i64)))?;
                    head.clear();
                }
                if arrow {
                    let r: Box<dyn Read + Send> =
                        Box::new(io::Cursor::new(head).chain(io::stdin()));
                    return Ok(Reader::Arrow(ArrowIn::new(r, "stdin")?));
                }
                Ok(Reader::Rsf(RsfIn::open_after(None, head)?))
            }
        }
    }

    pub fn meta(&self) -> Meta {
        match self {
            Reader::Rsf(i) => i.header.meta(),
            Reader::Zarr(z) => z.meta.clone(),
            Reader::Arrow(a) => a.meta.clone(),
        }
    }

    /// What the input holds that was read as something else, one line
    /// each, for the tool to say once.
    pub fn notes(&self) -> Vec<String> {
        match self {
            Reader::Rsf(i) => i.notes(),
            Reader::Zarr(z) => z.notes.clone(),
            _ => Vec::new(),
        }
    }

    /// The samples' element type, as reads give them (host order).
    pub fn dtype(&self) -> Dtype {
        match self {
            Reader::Rsf(i) => i.header.dtype,
            Reader::Zarr(z) => z.dtype,
            Reader::Arrow(a) => a.dtype,
        }
    }

    /// Back to the first sample of an RSF binary held whole (mapped or
    /// parsed), for a second read of the same bytes; false for any other
    /// input, which would have to be opened again.
    pub fn rewind(&mut self) -> bool {
        match self {
            Reader::Rsf(i) => i.rewind(),
            _ => false,
        }
    }

    /// The files this input reads, which an output must not overwrite.
    pub fn files(&self) -> Vec<PathBuf> {
        match self {
            Reader::Rsf(i) => i
                .path
                .iter()
                .cloned()
                .chain(i.binary.iter().map(|(p, _)| p.clone()))
                .collect(),
            Reader::Zarr(z) => vec![z.path.clone()],
            Reader::Arrow(a) => a.path.iter().cloned().collect(),
        }
    }
}

impl Source for Reader {
    fn read(&mut self, buf: &mut [u8]) -> Result<()> {
        match self {
            Reader::Rsf(i) => i.read(buf),
            Reader::Zarr(z) => z.read(buf),
            Reader::Arrow(a) => a.read(buf),
        }
    }

    fn end(&mut self) -> Result<()> {
        match self {
            Reader::Rsf(i) => i.end(),
            Reader::Zarr(z) => z.end(),
            Reader::Arrow(a) => a.end(),
        }
    }
}

/// An output being written, in its container, every NaN written as the
/// one pattern unless [`Sink::nans`] says the samples were only moved.
pub struct Writer {
    out: Out,
    nans: Nans,
    dtype: Option<Dtype>,
}

#[allow(clippy::large_enum_variant, reason = "one per tool run")]
enum Out {
    Rsf(RsfOut),
    Zarr(ZarrOut),
    Arrow(ArrowOut),
}

impl Writer {
    /// The output at `path` (stdout for None) for a cube `meta` describes
    /// with samples of `dtype`,
    /// refused when it would overwrite one of `inputs`, in the container
    /// its name gives: see [`Writer::create_as`].
    pub fn create(
        path: Option<&Path>,
        meta: &Meta,
        dtype: Dtype,
        layout: Layout,
        inputs: &[PathBuf],
    ) -> Result<Writer> {
        Self::create_as(path, meta, dtype, None, layout, Encoding::Native, inputs)
    }

    /// The output at `path` (stdout for None) as `container`, refused when
    /// it would overwrite one of `inputs`. Without a container, a named
    /// output is a store, an arrow stream (`.arrows`) or RSF (`.rsf`), and
    /// stdout is an arrow stream unless an RSF layout or form, or
    /// `--format=rsf`, asks for RSF. Only RSF has
    /// layouts and forms (`form`, how its samples are spelled), and a store
    /// can't go to stdout. RSF also refuses a cube it can't hold (see
    /// [`check_writable`]) or samples its form can't spell (see
    /// [`check_encoding`]), before anything is created.
    #[allow(
        clippy::too_many_arguments,
        reason = "each says where or how the output is written"
    )]
    pub fn create_as(
        path: Option<&Path>,
        meta: &Meta,
        dtype: Dtype,
        container: Option<Container>,
        layout: Layout,
        form: Encoding,
        inputs: &[PathBuf],
    ) -> Result<Writer> {
        let kind = Self::kind(path, container, &layout, form)?;
        let refuse_input = |p: &Path| -> Result<()> {
            if inputs.iter().any(|i| same_file(i, p)) {
                bail!(
                    "'{}' is also an input; a tool cannot read and overwrite one file. write to another name, then mv",
                    p.display()
                );
            }
            Ok(())
        };
        match (kind, path) {
            (Container::Rsf, _) => {
                check_writable(meta, dtype)?;
                check_encoding(dtype, form)?;
                Ok(Writer::new(Out::Rsf(RsfOut::create_guarded(
                    path, layout, form, inputs,
                )?)))
            }
            (Container::Zarr, Some(p)) => Ok(Writer::new(Out::Zarr(ZarrOut::create(p, inputs)?))),
            (Container::Zarr, None) => {
                bail!(
                    "a zarr store is a directory, so it can't go to standard output; name the output"
                )
            }
            (Container::Arrow, Some(p)) => {
                refuse_input(p)?;
                let f = File::create(p)
                    .map_err(|e| Error::io(format!("cannot create '{}': {e}", p.display())))?;
                Ok(Writer::new(Out::Arrow(ArrowOut::new(
                    Box::new(BufWriter::with_capacity(1 << 20, f)),
                    Some(p),
                ))))
            }
            (Container::Arrow, None) => {
                refuse_terminal()?;
                if let Some(r) = Handle::stdout()
                    .ok()
                    .as_ref()
                    .and_then(|h| stream_path(Std::Out, h))
                {
                    refuse_input(&r)?;
                }
                Ok(Writer::new(Out::Arrow(ArrowOut::new(
                    Box::new(BufWriter::with_capacity(1 << 20, io::stdout())),
                    None,
                ))))
            }
        }
    }

    /// The container the output at `path` (stdout for None) is written
    /// as, refused when it is given a layout or a form and is not RSF.
    fn kind(
        path: Option<&Path>,
        container: Option<Container>,
        layout: &Layout,
        form: Encoding,
    ) -> Result<Container> {
        let kind = match (container, path) {
            (Some(c), _) => c,
            (None, Some(p)) if is_stream_name(p) => Container::Arrow,
            (None, Some(p)) if writes_store(p) => Container::Zarr,
            (None, Some(_)) => Container::Rsf,
            (None, None) if *layout != Layout::Auto || form != Encoding::Native => Container::Rsf,
            (None, None) => Container::Arrow,
        };
        if *layout != Layout::Auto && kind != Container::Rsf {
            let what = kind.what();
            match (container, path) {
                (None, Some(p)) => bail!(
                    "{} is {what}, which has no RSF datapath; name it .rsf for one",
                    p.display()
                ),
                _ => bail!("{what} has no RSF datapath; only RSF does"),
            }
        }
        if form != Encoding::Native && kind != Container::Rsf {
            bail!(
                "{} has no RSF form (xdr or ascii); only RSF does",
                kind.what()
            );
        }
        Ok(kind)
    }

    /// What [`Writer::create_as`] refuses of an output's options alone,
    /// with nothing made: a layout or a form on an output that is not RSF,
    /// and samples of `dtype` its form can't spell. A tool that makes its
    /// output once its input is read asks this before it reads.
    pub fn check_as(
        path: Option<&Path>,
        dtype: Dtype,
        container: Option<Container>,
        layout: &Layout,
        form: Encoding,
    ) -> Result<()> {
        if Self::kind(path, container, layout, form)? == Container::Rsf {
            check_encoding(dtype, form)?;
        }
        Ok(())
    }

    fn new(out: Out) -> Writer {
        Writer {
            out,
            nans: Nans::One,
            dtype: None,
        }
    }

    /// The bytes to the container, as they are.
    fn write_out(&mut self, bytes: &[u8]) -> Result<()> {
        match &mut self.out {
            Out::Rsf(o) => Sink::write(o, bytes),
            Out::Zarr(z) => z.write(bytes),
            Out::Arrow(a) => a.write(bytes),
        }
    }

    /// Where an RSF output's binary went, when worth saying.
    pub fn note(&self) -> Option<&str> {
        match &self.out {
            Out::Rsf(o) => o.note.as_deref(),
            _ => None,
        }
    }

    pub fn finish(self) -> Result<()> {
        match self.out {
            Out::Rsf(o) => o.finish(),
            Out::Zarr(z) => z.finish(),
            Out::Arrow(a) => a.finish(),
        }
    }
}

impl Sink for Writer {
    fn nans(&mut self, nans: Nans) {
        self.nans = nans;
    }

    fn start(&mut self, m: &Meta, dtype: Dtype) -> Result<()> {
        self.dtype = Some(dtype);
        match &mut self.out {
            Out::Rsf(o) => o.start(m, dtype),
            Out::Zarr(z) => z.start(m, dtype),
            Out::Arrow(a) => a.start(m, dtype),
        }
    }

    fn write(&mut self, bytes: &[u8]) -> Result<()> {
        match self.dtype {
            // bytes are borrowed, so the NaNs are fixed in a copy (every
            // tool that computes hands over blocks, so this is rare)
            Some(dtype) if self.nans == Nans::One => {
                let mut v = bytes.to_vec();
                one_nan(dtype, &mut v);
                self.write_out(&v)
            }
            _ => self.write_out(bytes),
        }
    }

    fn write_block(&mut self, mut b: Block) -> Result<()> {
        if self.nans == Nans::One {
            b.one_nan();
        }
        match &mut self.out {
            Out::Rsf(o) => o.write_block(b),
            Out::Zarr(z) => z.write_block(b),
            Out::Arrow(a) => a.write_block(b),
        }
    }
}

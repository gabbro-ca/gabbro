// an input or output that is RSF, a Zarr store or an Arrow stream, picked
// by name or by the caller (and on stdin by what arrives), so a tool reads
// and writes them all the same way.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use std::fs::File;
use std::io::{self, BufWriter, IsTerminal, Read, Seek, SeekFrom};
use std::path::{Path, PathBuf};

use same_file::Handle;

use super::arrow::{ArrowIn, ArrowOut, MAGIC};
use super::rsf::{Encoding, check_encoding, check_writable};
use super::stream::{
    Std, descriptor, duplicate, file_path, refuse_terminal, same_file, std_is_file, stream_path,
};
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
        Self::open_within(path, None)
    }

    /// [`Reader::open`] for a tool that may hold `mem` bytes (`--mem`;
    /// None is the default budget), which a compressed store's reads are
    /// held to as it opens ([`ZarrIn::open_within`]).
    pub fn open_within(path: Option<&Path>, mem: Option<u64>) -> Result<Reader> {
        match path {
            Some(p) if reads_store(p) => Ok(Reader::Zarr(ZarrIn::open_within(p, mem)?)),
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
    /// `--format=rsf`, asks for RSF. A path that names one of this
    /// process's descriptors (`/dev/stdout`, `/dev/fd/3`) is written
    /// through it. Only RSF has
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
        // an output named as one of this process's own descriptors
        // (-o /dev/stdout, /dev/fd/3) is written through that descriptor,
        // in the format its name gave it, and the name is never opened:
        // on Linux that open is a new one of the file behind it, which
        // making the output would empty. descriptor 1 is standard output
        // itself by another name, and any other is duplicated
        let own = path.map(own_descriptor).transpose()?.flatten();
        let held = match (path, own) {
            // standard output by its name is held to its rule for a
            // terminal, in words for a caller who did name an output
            (Some(p), Some(1)) if io::stdout().is_terminal() => bail!(
                "'{}' is standard output, which is a terminal and can't hold binary samples; name a file, or redirect \
                 or pipe it",
                p.display()
            ),
            (Some(p), Some(n)) if n != 1 => Some(duplicate(n, p)?),
            _ => None,
        };
        let path = path.filter(|_| own != Some(1));
        if let Some(r) = held.as_ref().and_then(file_path) {
            refuse_input(&r)?;
        }
        match (kind, path) {
            (Container::Rsf, _) => {
                check_writable(meta, dtype)?;
                check_encoding(dtype, form)?;
                Ok(Writer::new(Out::Rsf(match held {
                    Some(f) => RsfOut::onto(f, &layout, form)?,
                    None => RsfOut::create_guarded(path, layout, form, inputs)?,
                })))
            }
            (Container::Zarr, Some(p)) => Ok(Writer::new(Out::Zarr(ZarrOut::create(p, inputs)?))),
            (Container::Zarr, None) => {
                bail!(
                    "a zarr store is a directory, so it can't go to standard output; name the output"
                )
            }
            (Container::Arrow, Some(p)) => match held {
                // left as the run leaves it, as standard output is
                Some(f) => Ok(Writer::new(Out::Arrow(ArrowOut::new(Box::new(
                    BufWriter::with_capacity(1 << 20, f),
                ))))),
                None => {
                    refuse_input(p)?;
                    Ok(Writer::new(Out::Arrow(ArrowOut::create(p)?)))
                }
            },
            (Container::Arrow, None) => {
                refuse_terminal()?;
                if let Some(r) = Handle::stdout()
                    .ok()
                    .as_ref()
                    .and_then(|h| stream_path(Std::Out, h))
                {
                    refuse_input(&r)?;
                }
                Ok(Writer::new(Out::Arrow(ArrowOut::new(Box::new(
                    BufWriter::with_capacity(1 << 20, io::stdout()),
                )))))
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

/// The descriptor of this process that the output `path` names, if it
/// names one ([`descriptor`]). Standard input is read, and is refused.
fn own_descriptor(path: &Path) -> Result<Option<i32>> {
    match descriptor(path) {
        Some(0) => bail!(
            "'{}' is standard input, which a tool reads; name another output",
            path.display()
        ),
        n => Ok(n),
    }
}

/// A text output at `path` (a report: attr, disfil, in), made now. A path
/// that names one of this process's descriptors is written through it
/// and never opened, as [`Writer::create_as`] has it for samples.
pub fn create_text(path: &Path) -> Result<Box<dyn io::Write>> {
    Ok(match own_descriptor(path)? {
        Some(1) => Box::new(BufWriter::new(io::stdout())),
        Some(n) => Box::new(BufWriter::new(duplicate(n, path)?)),
        None => {
            let f = File::create(path)
                .map_err(|e| Error::io(format!("cannot create '{}': {e}", path.display())))?;
            Box::new(BufWriter::new(f))
        }
    })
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

#[cfg(all(test, unix))]
mod tests {
    use std::fs;

    use super::*;
    use crate::io::stream::passed_in;

    #[test]
    fn an_output_named_as_a_descriptor_is_written_through_it_and_empties_nothing() {
        let d = std::env::temp_dir().join(format!("gabbro-any-{}-descriptor", std::process::id()));
        let _ = fs::remove_dir_all(&d);
        fs::create_dir_all(&d).unwrap();
        let m = Meta::of_shape(&[4, 3]);
        let data = [1.0f32; 12];
        let make = |via: &Path, kind: Container, inputs: &[PathBuf]| {
            Writer::create_as(
                Some(via),
                &m,
                Dtype::F32,
                Some(kind),
                Layout::Auto,
                Encoding::Native,
                inputs,
            )
        };
        for (kind, name) in [(Container::Rsf, "rsf"), (Container::Arrow, "arrow")] {
            // the file as a shell's `3>> log` holds it, named as
            // `-o /dev/fd/3` names it
            let log = d.join(format!("{name}.log"));
            fs::write(&log, b"precious\n").unwrap();
            let shell = fs::OpenOptions::new().append(true).open(&log).unwrap();
            let via = PathBuf::from(format!("/dev/fd/{}", passed_in(&shell)));
            // the name is not opened again, so making the output empties
            // nothing (on Linux an open of it is a new one of the file)
            let mut out = make(&via, kind, &[]).unwrap();
            assert_eq!(
                fs::read(&log).unwrap(),
                b"precious\n",
                "{name}: as the output is made"
            );
            // a good run goes after what the file held
            out.start(&m, Dtype::F32).unwrap();
            out.write(bytemuck::cast_slice(&data)).unwrap();
            out.finish().unwrap();
            let whole = fs::read(&log).unwrap();
            assert!(
                whole.starts_with(b"precious\n") && whole.len() > 9 + 48,
                "{name}: {} bytes",
                whole.len()
            );
            // a failed run leaves what one to standard output leaves: RSF
            // cuts the file back to what it held, and an arrow stream is
            // left as the run leaves it
            let mut out = make(&via, kind, &[]).unwrap();
            out.start(&m, Dtype::F32).unwrap();
            out.write(bytemuck::cast_slice(&data[..4])).unwrap();
            drop(out);
            let after = fs::read(&log).unwrap();
            match kind {
                Container::Rsf => assert_eq!(
                    after.len(),
                    whole.len(),
                    "{name}: cut back to what the file held"
                ),
                _ => assert!(
                    after.starts_with(&whole),
                    "{name}: what the file held is still there"
                ),
            }
            // the file behind the descriptor is no input of the run
            let e = make(&via, kind, std::slice::from_ref(&log))
                .err()
                .expect("an input is refused");
            assert!(
                e.message().contains("is also an input"),
                "{name}: {}",
                e.message()
            );
            assert_eq!(
                fs::read(&log).unwrap(),
                after,
                "{name}: a refusal writes nothing"
            );
        }
        // a descriptor passed in for reading is refused as the output is
        // made, and its file is not this run's to clean up: an empty one
        // is not removed
        let empty = d.join("empty.txt");
        fs::write(&empty, b"").unwrap();
        let read = File::open(&empty).unwrap();
        let via = PathBuf::from(format!("/dev/fd/{}", passed_in(&read)));
        for kind in [Container::Rsf, Container::Arrow] {
            let e = make(&via, kind, &[]).err().expect("refused");
            assert!(
                e.message().contains("is not open for writing"),
                "{}",
                e.message()
            );
            assert!(empty.exists(), "{kind:?}: the file is left");
        }
        // a file this run opened itself is no descriptor of the caller's
        let own = File::create(d.join("own.rsf")).unwrap();
        let via = PathBuf::from(format!("/dev/fd/{}", std::os::fd::AsRawFd::as_raw_fd(&own)));
        let e = make(&via, Container::Rsf, &[]).err().expect("refused");
        assert!(
            e.message().contains("is not one the caller passed in"),
            "{}",
            e.message()
        );
        // a number no descriptor has, and standard input, which is read
        let e = make(Path::new("/dev/fd/9999"), Container::Rsf, &[])
            .err()
            .expect("refused");
        assert!(
            e.message().contains("descriptor 9999 is not open"),
            "{}",
            e.message()
        );
        let e = make(Path::new("/dev/stdin"), Container::Arrow, &[])
            .err()
            .expect("refused");
        assert!(e.message().contains("standard input"), "{}", e.message());
        let _ = fs::remove_dir_all(&d);
    }
}

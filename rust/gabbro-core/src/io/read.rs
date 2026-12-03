// reading an RSF file: the header, where the binary lives, and the samples.
// a seekable binary is memory-mapped; a pipe is read as a stream.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of src/libgb/file.c; implements docs/specs/rsf-v1.md.

use std::borrow::Cow;
use std::fs::File;
use std::io::{self, Read, Seek};
use std::path::{Path, PathBuf};

use memmap2::Mmap;
use same_file::Handle;

use crate::io::format::{Format, Precision, Sample, decode, fits, swap_bytes};
use crate::io::grammar::{self, Dict, HDR_MAX, SEP};
use crate::io::header::Header;
use crate::io::stream::{std_is_file, stream_path, Std};
use crate::{bail, Error, Result};

// ---- reading -------------------------------------------------------------

enum Source {
    /// The whole binary, mapped; `pos` is how far sequential reads got.
    Mapped { map: Option<Mmap>, off: usize, len: usize, pos: usize },
    /// A pipe: bytes taken past the header first, then the stream.
    Stream { push: Vec<u8>, push_pos: usize, r: Box<dyn Read> },
}

/// An RSF file open for reading.
pub struct Input {
    pub header: Header,
    /// The header's path, or None for stdin.
    pub path: Option<PathBuf>,
    /// Where the binary is on disk, as a file and a byte offset (the
    /// header itself for a packed file), when it is a file at all; another
    /// program can map it from there (numpy's memmap, say).
    pub binary: Option<(PathBuf, usize)>,
    src: Source,
}

/// Read header text from `r` up to the separator or the end. Returns the
/// text and, for an inline binary, the bytes already taken past it.
fn slurp(r: &mut dyn Read) -> Result<(Vec<u8>, Option<Vec<u8>>)> {
    let mut buf = Vec::with_capacity(8192);
    let mut chunk = vec![0u8; 65536];
    loop {
        let got = r.read(&mut chunk)?;
        if got == 0 {
            return Ok((buf, None));
        }
        let from = buf.len().saturating_sub(SEP.len() - 1);
        buf.extend_from_slice(&chunk[..got]);
        if let Some(at) = buf[from..].windows(SEP.len()).position(|w| w == SEP) {
            let at = from + at;
            let rest = buf.split_off(at + SEP.len());
            buf.truncate(at);
            if buf.len() > HDR_MAX {
                bail!("header exceeds 1 MiB, the cap, before any binary separator");
            }
            return Ok((buf, Some(rest)));
        }
        if buf.len() > HDR_MAX {
            bail!("header exceeds 1 MiB, the cap, before any binary separator");
        }
    }
}

fn map_file(f: &File) -> Result<Option<Mmap>> {
    if f.metadata()?.len() == 0 {
        return Ok(None);
    }
    // SAFETY: the map is read-only; like every mmap reader (numpy's
    // included) we accept that another process truncating the file under
    // us is undefined behaviour rather than defend against it.
    Ok(Some(unsafe { Mmap::map(f)? }))
}

impl Input {
    /// Open `path`, or stdin when None. The binary is located and, when
    /// it can be measured, held to the size the header declares.
    pub fn open(path: Option<&Path>) -> Result<Input> {
        let name = path.map(|p| p.display().to_string()).unwrap_or_else(|| "stdin".into());
        // a named file is opened and owned; stdin is borrowed through a
        // handle that never closes it
        let owned;
        let stdin;
        let (file, stream_path, seekable): (&File, Option<PathBuf>, bool) = match path {
            Some(p) => {
                owned = File::open(p).map_err(|e| Error::new(format!("cannot open '{}': {e}", p.display())))?;
                let regular = owned.metadata().map(|m| m.is_file()).unwrap_or(false);
                (&owned, Some(p.to_path_buf()), regular)
            }
            None => {
                stdin = Handle::stdin()?;
                (stdin.as_file(), stream_path(Std::In, &stdin), std_is_file(Std::In, &stdin))
            }
        };
        let start = if seekable { (&mut &*file).stream_position()? } else { 0 };
        let (text, rest) = slurp(&mut &*file)?;
        if let Some(nul) = text.iter().position(|&c| c == 0) {
            bail!("header holds a NUL byte at offset {nul}");
        }
        let mut header = Header::default();
        header.dict = Dict::new();
        header.history = grammar::parse(&mut header.dict, &text)?;
        header.format = match header.dict.get("data_format") {
            Some(f) => Format::parse(f)?,
            None => Format::NativeFloat,
        };
        header.guard()?;
        if header.ndim() == 0 {
            if text.is_empty() && rest.is_none() {
                bail!("'{name}' is empty (0 bytes); an output redirected onto its input is the usual cause");
            }
            bail!("'{name}' is not an RSF header (no n1= line)");
        }
        if header.format == Format::AsciiFloat {
            bail!("ascii_float is not supported by the rust spike; run dd first");
        }
        let want = (header.size().unwrap() as usize) * header.esize();

        let mut binary = None;
        let src = match rest {
            Some(rest) if seekable => {
                // packed and seekable: map the whole file, binary after the separator
                let off = start as usize + text.len() + SEP.len();
                let map = map_file(file)?;
                let have = map.as_ref().map(|m| m.len()).unwrap_or(0).saturating_sub(off);
                if have != want {
                    bail!("{name}: packed binary holds {have} bytes, header declares {want}");
                }
                drop(rest);
                binary = stream_path.clone().map(|p| (p, off));
                Source::Mapped { map, off, len: want, pos: 0 }
            }
            Some(rest) => Source::Stream {
                push: rest,
                push_pos: 0,
                r: Box::new(io::stdin().lock()),
            },
            None => {
                let in_val = header.dict.get("in").ok_or_else(|| Error::new("header has no in= key"))?;
                if in_val == "stdin" {
                    bail!("in=stdin but the stream holds no binary separator");
                }
                let resolve = |base: Option<&Path>| -> PathBuf {
                    let v = Path::new(in_val);
                    match base.and_then(Path::parent) {
                        Some(dir) if v.is_relative() && !dir.as_os_str().is_empty() => dir.join(v),
                        _ => v.to_path_buf(),
                    }
                };
                let mut bin_path = resolve(stream_path.as_deref());
                let bf = match File::open(&bin_path) {
                    Ok(f) => f,
                    Err(_) if path.is_none() => {
                        bin_path = PathBuf::from(in_val);
                        File::open(&bin_path).map_err(|e| {
                            Error::new(format!("cannot open binary '{}': {e}", bin_path.display()))
                        })?
                    }
                    Err(e) => bail!("cannot open binary '{}': {e}", bin_path.display()),
                };
                let have = bf.metadata()?.len() as usize;
                if have != want {
                    bail!(
                        "{name}: binary holds {have} bytes, header declares {want} ({})",
                        bin_path.display()
                    );
                }
                binary = Some((bin_path, 0));
                Source::Mapped { map: map_file(&bf)?, off: 0, len: want, pos: 0 }
            }
        };
        Ok(Input { header, path: path.map(Path::to_path_buf), binary, src })
    }

    /// The whole binary as one slice, when it is memory-mapped.
    pub fn mapped(&self) -> Option<&[u8]> {
        match &self.src {
            Source::Mapped { map, off, len, .. } => Some(match map {
                Some(m) => &m[*off..*off + *len],
                None => &[],
            }),
            Source::Stream { .. } => None,
        }
    }

    /// Fill `buf` with the next bytes of the binary, or fail if it ends.
    pub fn read_exact(&mut self, buf: &mut [u8]) -> Result<()> {
        match &mut self.src {
            Source::Mapped { map, off, len, pos } => {
                if *pos + buf.len() > *len {
                    bail!("the input ended early");
                }
                if !buf.is_empty() {
                    let m = map.as_ref().unwrap();
                    buf.copy_from_slice(&m[*off + *pos..*off + *pos + buf.len()]);
                }
                *pos += buf.len();
                Ok(())
            }
            Source::Stream { push, push_pos, r } => {
                let take = (push.len() - *push_pos).min(buf.len());
                buf[..take].copy_from_slice(&push[*push_pos..*push_pos + take]);
                *push_pos += take;
                r.read_exact(&mut buf[take..]).map_err(|e| match e.kind() {
                    io::ErrorKind::UnexpectedEof => Error::new("the input ended early"),
                    _ => Error::new(format!("cannot read binary: {e}")),
                })
            }
        }
    }

    /// Skip `n` bytes of the binary.
    pub fn skip(&mut self, n: usize) -> Result<()> {
        match &mut self.src {
            Source::Mapped { len, pos, .. } => {
                if *pos + n > *len {
                    bail!("the input ended early");
                }
                *pos += n;
                Ok(())
            }
            Source::Stream { .. } => {
                let mut sink = vec![0u8; n.min(1 << 20)];
                let mut left = n;
                while left > 0 {
                    let k = left.min(sink.len());
                    self.read_exact(&mut sink[..k])?;
                    left -= k;
                }
                Ok(())
            }
        }
    }

    /// The whole binary: borrowed from the map, or read from the pipe.
    pub fn bytes(&mut self) -> Result<Cow<'_, [u8]>> {
        let want = (self.header.size().unwrap() as usize) * self.header.esize();
        if self.mapped().is_some() {
            return Ok(Cow::Borrowed(self.mapped().unwrap()));
        }
        let mut v = vec![0u8; want];
        self.read_exact(&mut v)?;
        Ok(Cow::Owned(v))
    }

    /// The precision of a real-valued input (f32 for native and xdr
    /// floats, f64 for doubles), or an error naming the format.
    pub fn precision(&self) -> Result<Precision> {
        let fmt = self.header.format;
        Precision::of(fmt).ok_or_else(|| {
            Error::new(format!("real data only (float or double); run dd first (data_format is {})", fmt.name()))
        })
    }

    /// The whole binary as native samples of type `T`: f32 from native or
    /// xdr floats, f64 from native doubles.
    pub fn reals<T: Sample>(&mut self) -> Result<Vec<T>> {
        let fmt = self.header.format;
        if !fits::<T>(fmt) {
            bail!("data_format is {}, not {}", fmt.name(), T::FORMAT.name());
        }
        let bytes = self.bytes()?;
        Ok(decode::<T>(&bytes, fmt).into_owned())
    }

    /// The next `out.len()` samples, read straight into `out` (xdr
    /// swapped to native).
    pub fn read_reals<T: Sample>(&mut self, out: &mut [T]) -> Result<()> {
        let fmt = self.header.format;
        if !fits::<T>(fmt) {
            bail!("data_format is {}, not {}", fmt.name(), T::FORMAT.name());
        }
        self.read_exact(bytemuck::cast_slice_mut(out))?;
        if fmt != T::FORMAT {
            swap_bytes(out);
        }
        Ok(())
    }

    /// The whole binary as native floats (xdr swapped).
    pub fn floats(&mut self) -> Result<Vec<f32>> {
        let fmt = self.header.format;
        if !fmt.is_float() {
            bail!("float data only; run dd first (data_format is {})", fmt.name());
        }
        self.reals::<f32>()
    }
}


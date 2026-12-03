// reading and writing RSF files: the header, where the binary lives, and the
// bytes. a seekable binary is memory-mapped; a pipe is read as a stream.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of src/libgb/file.c and gb_copy_meta in src/cli/gbutil.c;
// implements docs/specs/rsf-v1.md and ADR 0013 (the binary layout).

use std::borrow::Cow;
use std::fs::{self, File};
use std::io::{self, BufWriter, Read, Seek, Write};
use std::path::{Component, Path, PathBuf, Prefix};

use filepath::FilePath;
use memmap2::Mmap;
use same_file::Handle;

use crate::fmt::{fmt_double, parse_double, parse_int, parse_int64};
use crate::format::{Axis, Format, MAX_DIM};
use crate::header::{self, Dict, HDR_MAX, SEP};
use crate::real::{Precision, Sample};
use crate::{bail, Error, Result};

const HOME_TAG: &str = "myhome";

// ---- the header ----------------------------------------------------------

/// A header's bindings, its history lines, and its element format.
#[derive(Debug, Clone, PartialEq)]
pub struct Header {
    pub dict: Dict,
    pub history: Vec<String>,
    pub format: Format,
}

impl Default for Header {
    fn default() -> Self {
        let mut h = Header { dict: Dict::new(), history: Vec::new(), format: Format::NativeFloat };
        h.set_format(Format::NativeFloat);
        h
    }
}

/// The keys the writer emits from the shape and the binary, last, so
/// that they win over any stray binding of the same name.
pub fn is_reserved(k: &str) -> bool {
    if k == "esize" || k == "data_format" || k == "in" {
        return true;
    }
    ["n", "d", "o", "label", "unit"].iter().any(|stem| {
        k.strip_prefix(stem)
            .map(|r| r.len() == 1 && (b'1'..=b'9').contains(&r.as_bytes()[0]))
            .unwrap_or(false)
    })
}

impl Header {
    /// The keys that are not the axes, the format or `in=`, in order:
    /// what a tool carries from input to output.
    pub fn keys(&self) -> impl Iterator<Item = (&str, &str)> {
        self.dict.iter().filter(|kv| !is_reserved(&kv.key)).map(|kv| (kv.key.as_str(), kv.val.as_str()))
    }

    /// The highest axis with a count bound.
    pub fn ndim(&self) -> usize {
        (1..=MAX_DIM)
            .filter(|i| {
                self.dict
                    .get(&format!("n{i}"))
                    .and_then(parse_int)
                    .map(|n| n >= 0)
                    .unwrap_or(false)
            })
            .max()
            .unwrap_or(0)
    }

    /// Axis `i` (1-based); an axis inside ndim with no binding is one sample.
    pub fn axis(&self, i: usize) -> Axis {
        let mut ax = Axis::default();
        if let Some(n) = self.dict.get(&format!("n{i}")).and_then(parse_int) {
            ax.n = n;
        }
        if let Some(d) = self.dict.get(&format!("d{i}")).and_then(parse_double) {
            ax.d = d;
        }
        if let Some(o) = self.dict.get(&format!("o{i}")).and_then(parse_double) {
            ax.o = o;
        }
        ax.label = self.dict.get(&format!("label{i}")).map(str::to_string);
        ax.unit = self.dict.get(&format!("unit{i}")).map(str::to_string);
        ax
    }

    pub fn axes(&self) -> Vec<Axis> {
        (1..=self.ndim()).map(|i| self.axis(i)).collect()
    }

    /// The counts n1..n_ndim, axis 1 first.
    pub fn shape(&self) -> Vec<usize> {
        self.axes().iter().map(|a| a.n.max(0) as usize).collect()
    }

    /// Elements in the file, or None when the product overflows.
    pub fn size(&self) -> Option<i64> {
        self.axes().iter().try_fold(1i64, |p, a| p.checked_mul(a.n as i64))
    }

    pub fn esize(&self) -> usize {
        self.format.esize()
    }

    pub fn get(&self, key: &str) -> Option<&str> {
        self.dict.get(key)
    }

    pub fn get_float(&self, key: &str) -> Option<f64> {
        self.dict.get(key).and_then(parse_double)
    }

    pub fn get_int(&self, key: &str) -> Option<i64> {
        self.dict.get(key).and_then(parse_int64)
    }

    pub fn set_axis(&mut self, i: usize, ax: &Axis) -> Result<()> {
        if !(1..=MAX_DIM).contains(&i) {
            bail!("axis {i} outside 1..{MAX_DIM}");
        }
        if ax.n < 0 {
            bail!("axis {i} has negative n {}", ax.n);
        }
        for s in [&ax.label, &ax.unit].into_iter().flatten() {
            if !header::value_ok(s) {
                bail!("the label or unit of axis {i} holds a newline or the binary separator");
            }
        }
        self.dict.set(&format!("n{i}"), &ax.n.to_string(), false);
        self.dict.set(&format!("d{i}"), &fmt_double(ax.d), false);
        self.dict.set(&format!("o{i}"), &fmt_double(ax.o), false);
        for (stem, v) in [("label", &ax.label), ("unit", &ax.unit)] {
            let key = format!("{stem}{i}");
            match v {
                Some(s) => self.dict.set(&key, s, true),
                None => {
                    self.dict.remove(&key);
                }
            }
        }
        Ok(())
    }

    /// Drop axis `i` and every axis key above it.
    pub fn truncate_axes(&mut self, nd: usize) {
        for i in nd + 1..=MAX_DIM {
            for stem in ["n", "d", "o", "label", "unit"] {
                self.dict.remove(&format!("{stem}{i}"));
            }
        }
    }

    pub fn set_format(&mut self, f: Format) {
        self.format = f;
        self.dict.set("data_format", f.name(), true);
        self.dict.set("esize", &f.esize().to_string(), false);
    }

    pub fn put_string(&mut self, key: &str, val: &str) -> Result<()> {
        if !header::value_ok(val) {
            bail!("the value of '{key}' holds a newline or the binary separator");
        }
        self.dict.set(key, val, true);
        Ok(())
    }

    pub fn put_float(&mut self, key: &str, val: f64) {
        self.dict.set(key, &fmt_double(val), false);
    }

    pub fn put_int(&mut self, key: &str, val: i64) {
        self.dict.set(key, &val.to_string(), false);
    }

    /// Copy the shape, the history, and the free keys of `from`, with
    /// its format; keys starting with `skip` are left behind.
    pub fn copy_meta(&mut self, from: &Header, skip: Option<&str>) -> Result<()> {
        self.set_format(from.format);
        for (i, ax) in from.axes().iter().enumerate() {
            self.set_axis(i + 1, ax)?;
        }
        self.history.extend(from.history.iter().cloned());
        for kv in from.dict.iter() {
            if is_reserved(&kv.key) || skip.map(|p| kv.key.starts_with(p)).unwrap_or(false) {
                continue;
            }
            self.put_string(&kv.key, &kv.val)?;
        }
        Ok(())
    }

    /// The checks every reader makes once, at open (rsf-v1, hostile headers).
    fn guard(&self) -> Result<()> {
        for i in 1..=MAX_DIM {
            if let Some(v) = self.dict.get(&format!("n{i}")) {
                match parse_int(v) {
                    None => bail!("axis {i} has n={v}, not a count"),
                    Some(n) if n < 0 => bail!("axis {i} has n={n}"),
                    _ => {}
                }
            }
        }
        if self.size().is_none() {
            bail!("the product of n1..n{} overflows int64", self.ndim());
        }
        if self.format != Format::AsciiFloat {
            if let Some(n) = self.dict.get("esize").and_then(parse_int)
                && n as usize != self.format.esize() {
                    bail!("esize={n} disagrees with {}", self.format.name());
                }
            if self.size().and_then(|s| s.checked_mul(self.esize() as i64)).is_none() {
                bail!("the byte count of the shape overflows int64");
            }
        }
        Ok(())
    }

    /// The header text as a writer emits it: history, free keys, then
    /// the shape keys, esize, data_format and in, which win.
    fn compose(&self, stamp: Option<&str>) -> Vec<u8> {
        let mut b = Vec::with_capacity(512);
        for line in self.history.iter().map(String::as_str).chain(stamp) {
            if line.starts_with("# ") {
                b.extend(line.bytes().map(|c| if c == b'"' { b'\'' } else { c }));
            } else {
                b.extend_from_slice(line.as_bytes());
            }
            b.push(b'\n');
        }
        let kv = |b: &mut Vec<u8>, key: &str, val: &str, quoted: bool| {
            b.extend_from_slice(key.as_bytes());
            b.push(b'=');
            if quoted {
                b.extend_from_slice(header::quote(val).as_bytes());
            } else {
                b.extend_from_slice(val.as_bytes());
            }
            b.push(b'\n');
        };
        for item in self.dict.iter().filter(|kv| !is_reserved(&kv.key)) {
            kv(&mut b, &item.key, &item.val, item.quoted);
        }
        let key_line = |b: &mut Vec<u8>, key: &str| {
            if let Some(v) = self.dict.get(key) {
                kv(b, key, v, self.dict.quoted(key));
            }
        };
        for i in 1..=self.ndim() {
            for stem in ["n", "d", "o", "label", "unit"] {
                key_line(&mut b, &format!("{stem}{i}"));
            }
        }
        for key in ["esize", "data_format", "in"] {
            key_line(&mut b, key);
        }
        b
    }
}

// ---- platform helpers ----------------------------------------------------
//
// three questions about the standard streams, answered portably: is it a
// regular file, which path is behind it (filepath: /proc/self/fd on Linux,
// F_GETPATH on macOS, GetFinalPathNameByHandleW on Windows), and is it the
// same file as a path (same-file: device and inode, or volume and index).

#[derive(Clone, Copy)]
enum Std {
    In,
    Out,
}

/// A standard stream is a regular file (one that can be mapped and has a
/// path), not a pipe or a console. On Windows a pipe's metadata also says
/// `is_file`, so there the handle's type is asked as well.
fn std_is_file(which: Std, h: &Handle) -> bool {
    let file = h.as_file().metadata().map(|m| m.is_file()).unwrap_or(false);
    #[cfg(windows)]
    let file = file && {
        use winapi_util::{file::typ, HandleRef};
        let r = match which {
            Std::In => HandleRef::stdin(),
            Std::Out => HandleRef::stdout(),
        };
        typ(r).map(|t| t.is_disk()).unwrap_or(false)
    };
    #[cfg(not(windows))]
    let _ = which;
    file
}

/// The path of the regular file behind a standard stream, when there is one.
fn stream_path(which: Std, h: &Handle) -> Option<PathBuf> {
    if !std_is_file(which, h) {
        return None;
    }
    h.as_file().path().ok().map(plain)
}

/// `path` names the regular file on standard input.
fn is_stdin(path: &Path) -> bool {
    let Ok(stdin) = Handle::stdin() else { return false };
    if !std_is_file(Std::In, &stdin) {
        return false;
    }
    Handle::from_path(path).map(|h| h == stdin).unwrap_or(false)
}

/// `p` in its ordinary form: on Windows, without the verbatim prefix that
/// `fs::canonicalize` and the handle queries return (`\\?\D:\x` -> `D:\x`,
/// `\\?\UNC\srv\share` -> `\\srv\share`), since these paths end up in `in=`
/// for other programs to read. Elsewhere, `p` itself.
fn plain(p: PathBuf) -> PathBuf {
    let mut c = p.components();
    if let Some(Component::Prefix(pre)) = c.next() {
        let rest = c.as_path();
        match pre.kind() {
            Prefix::VerbatimDisk(d) => return PathBuf::from(format!("{}:", char::from(d))).join(rest),
            Prefix::VerbatimUNC(server, share) => {
                let mut unc = std::ffi::OsString::from(r"\\");
                unc.push(server);
                unc.push(r"\");
                unc.push(share);
                return PathBuf::from(unc).join(rest);
            }
            _ => {}
        }
    }
    p
}

/// `fs::canonicalize`, in the ordinary form ([`plain`]).
fn resolve(p: &Path) -> io::Result<PathBuf> {
    fs::canonicalize(p).map(plain)
}

fn home_dir() -> Option<PathBuf> {
    std::env::home_dir()
}

/// Where a binary for a header in the absolute, resolved directory `dir`
/// goes under GB_DATAPATH, relative to it (ADR 0013): `myhome/<rest>`
/// under the home directory, else the whole path without its root. A
/// Windows drive becomes its letter (`D:\data` -> `D/data`), and a share
/// `unc/<server>/<share>`, so the result is always relative and joining
/// it never replaces the root.
fn mirror_rel(dir: &Path, home: Option<&Path>) -> PathBuf {
    if let Some(rest) = home.and_then(|h| dir.strip_prefix(h).ok()) {
        return Path::new(HOME_TAG).join(rest);
    }
    let mut rel = PathBuf::new();
    for c in dir.components() {
        match c {
            Component::Prefix(p) => match p.kind() {
                Prefix::Disk(d) | Prefix::VerbatimDisk(d) => rel.push(char::from(d).to_ascii_uppercase().to_string()),
                Prefix::UNC(server, share) | Prefix::VerbatimUNC(server, share) => {
                    rel.push("unc");
                    rel.push(server);
                    rel.push(share);
                }
                Prefix::Verbatim(x) | Prefix::DeviceNS(x) => rel.push(x),
            },
            Component::Normal(n) => rel.push(n),
            Component::RootDir | Component::CurDir | Component::ParentDir => {}
        }
    }
    rel
}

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
        header.history = header::parse(&mut header.dict, &text)?;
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

/// `fmt` holds samples of type `T`.
fn fits<T: Sample>(fmt: Format) -> bool {
    fmt == T::FORMAT || (T::FORMAT == Format::NativeFloat && fmt == Format::XdrFloat)
}

/// Reverse each sample's bytes: big-endian (xdr) to native, or back, on a
/// little-endian host. A big-endian host already has xdr's order.
fn swap_bytes<T: Sample>(data: &mut [T]) {
    if cfg!(target_endian = "little") {
        let n = size_of::<T>();
        bytemuck::cast_slice_mut::<T, u8>(data).chunks_exact_mut(n).for_each(<[u8]>::reverse);
    }
}

/// Samples from bytes in `fmt` (native, or big-endian for xdr): borrowed
/// in place when native and aligned, else copied once.
pub fn decode<T: Sample>(bytes: &[u8], fmt: Format) -> Cow<'_, [T]> {
    if fmt == T::FORMAT
        && let Ok(s) = bytemuck::try_cast_slice(bytes) {
            return Cow::Borrowed(s);
        }
    let mut v = vec![T::zero(); bytes.len() / size_of::<T>()];
    let n = size_of_val(v.as_slice());
    bytemuck::cast_slice_mut(&mut v).copy_from_slice(&bytes[..n]);
    if fmt != T::FORMAT {
        swap_bytes(&mut v);
    }
    Cow::Owned(v)
}

/// Bytes in `fmt` from samples: borrowed when `fmt` is native.
pub fn encode<T: Sample>(data: &[T], fmt: Format) -> Cow<'_, [u8]> {
    if fmt == T::FORMAT {
        return Cow::Borrowed(bytemuck::cast_slice(data));
    }
    let mut v = data.to_vec();
    swap_bytes(&mut v);
    Cow::Owned(bytemuck::cast_slice(&v).to_vec())
}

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
            finished: false,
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
                out.hdr_path = Some(p.to_path_buf());
                let f = File::create(p).map_err(|e| Error::new(format!("cannot create '{}': {e}", p.display())))?;
                out.hdr = Some(BufWriter::with_capacity(1 << 20, Box::new(f)));
            }
        }
        Ok(out)
    }

    fn plan_packed(&mut self) {
        self.inlined = true;
        self.in_val = "stdin".into();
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
        if !header::value_ok(line) {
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

#[cfg(test)]
mod tests {
    use super::*;

    #[cfg(unix)]
    #[test]
    fn mirror_unix() {
        let home = Path::new("/home/me");
        assert_eq!(mirror_rel(Path::new("/home/me/proj/a"), Some(home)), Path::new("myhome/proj/a"));
        assert_eq!(mirror_rel(Path::new("/home/me"), Some(home)), Path::new("myhome"));
        assert_eq!(mirror_rel(Path::new("/data/survey"), Some(home)), Path::new("data/survey"));
        assert_eq!(mirror_rel(Path::new("/home/meet"), Some(home)), Path::new("home/meet"));
        assert_eq!(mirror_rel(Path::new("/"), None), Path::new(""));
    }

    #[cfg(windows)]
    #[test]
    fn mirror_windows() {
        let home = Path::new(r"\\?\C:\Users\me");
        assert_eq!(mirror_rel(Path::new(r"\\?\C:\Users\me\proj"), Some(home)), Path::new(r"myhome\proj"));
        assert_eq!(mirror_rel(Path::new(r"\\?\D:\data\survey"), Some(home)), Path::new(r"D\data\survey"));
        assert_eq!(mirror_rel(Path::new(r"d:\data"), None), Path::new(r"D\data"));
        assert_eq!(mirror_rel(Path::new(r"\\?\UNC\srv\share\x"), None), Path::new(r"unc\srv\share\x"));
        assert_eq!(mirror_rel(Path::new(r"\\srv\share\x"), None), Path::new(r"unc\srv\share\x"));
        for d in [r"\\?\D:\data", r"\\?\UNC\srv\share\x"] {
            assert!(mirror_rel(Path::new(d), None).is_relative());
        }
    }

    #[cfg(windows)]
    #[test]
    fn plain_windows() {
        let p = |s: &str| plain(PathBuf::from(s));
        assert_eq!(p(r"\\?\D:\data\x.rsf"), Path::new(r"D:\data\x.rsf"));
        assert_eq!(p(r"\\?\UNC\srv\share\x"), Path::new(r"\\srv\share\x"));
        assert_eq!(p(r"D:\data"), Path::new(r"D:\data"));
        assert_eq!(p(r"\\?\Volume{abc}\x"), Path::new(r"\\?\Volume{abc}\x"));
    }

    #[test]
    fn plain_leaves_ordinary_paths() {
        for s in ["/data/x.rsf", "rel/x", "x"] {
            assert_eq!(plain(PathBuf::from(s)), Path::new(s));
        }
    }
}

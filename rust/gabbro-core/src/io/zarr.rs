// a hypercube as one Zarr v3 array: docs/specs/chunkstore-v1.md, read and
// written in rust (zarrs) the way gabbro.io.zarr_store does in python.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: implements docs/specs/chunkstore-v1.md.

//! The samples are the array, in storage order (axis 1, the fastest, is
//! the last zarr axis). The header is one attribute, `gabbro`: the store
//! version, the axes (axis 1 first, `d` and `o` as shortest-round-trip
//! decimal strings, `n` carried by the shape), the free keys and the
//! history. Chunks are whole traces: the array is cut only along its
//! slowest axis, so a pipeline's blocks read and write whole chunks.
//! Written chunks are raw samples with no compressor, as RSF's are
//! (compressed stores, zarr-python's zstd default among them, still read,
//! a row of chunks at a time).

use std::fs;
use std::path::{Path, PathBuf};
use std::sync::Arc;

use num_complex::Complex;
use rayon::prelude::*;
use serde_json::{Map, Value, json};
use zarrs::array::{Array, ArrayBuilder, ArrayBytes, CodecOptions, DataType, data_type};
use zarrs::filesystem::FilesystemStore;
use zarrs::storage::byte_range::ByteRangeIterator;
use zarrs::storage::{
    Bytes, MaybeBytesIterator, OffsetBytesIterator, ReadableStorageTraits, StorageError, StoreKey,
    StorePrefix, WritableStorageTraits,
};

use crate::Value as KeyValue;
use crate::axis::Axis;
use crate::io::dtype::Dtype;
use crate::io::stream::same_file;
use crate::io::{Sink, Source};
use crate::meta::{Kv, Meta, parse_double};
use crate::{Error, Result, bail, mem};

/// The attribute holding the header, and the spec version it follows.
pub(crate) const ATTR: &str = "gabbro";
const STORE_VERSION: u64 = 2;

/// Bytes a written chunk aims for: whole traces, cut along the slowest
/// axis only.
pub(crate) const CHUNK_BYTES: usize = 8 << 20;

type Store = LocalStore;

/// zarrs' filesystem store, with whole-key writes made without the fsync
/// it does after each one. The store's files then reach the disk when the
/// system writes them back, as an RSF binary's do; an fsync per chunk made
/// a write about 3x slower than RSF's (a full flush, on macOS).
struct LocalStore {
    fs: FilesystemStore,
    root: PathBuf,
}

impl LocalStore {
    fn new(root: &Path) -> Result<LocalStore> {
        let fs = FilesystemStore::new(root).map_err(|e| zerr(root, e))?;
        Ok(LocalStore {
            fs,
            root: root.to_path_buf(),
        })
    }
}

impl ReadableStorageTraits for LocalStore {
    fn get_partial_many<'a>(
        &'a self,
        key: &StoreKey,
        ranges: ByteRangeIterator<'a>,
    ) -> std::result::Result<MaybeBytesIterator<'a>, StorageError> {
        self.fs.get_partial_many(key, ranges)
    }

    fn size_key(&self, key: &StoreKey) -> std::result::Result<Option<u64>, StorageError> {
        self.fs.size_key(key)
    }

    fn supports_get_partial(&self) -> bool {
        self.fs.supports_get_partial()
    }
}

impl WritableStorageTraits for LocalStore {
    fn set(&self, key: &StoreKey, value: Bytes) -> std::result::Result<(), StorageError> {
        let path = self.root.join(key.as_str());
        if let Some(dir) = path.parent() {
            fs::create_dir_all(dir)?;
        }
        if key.as_str().ends_with("zarr.json") {
            // written whole and renamed over, so a crash mid-write can't
            // leave a torn header
            let tmp = path.with_extension("json.tmp");
            fs::write(&tmp, &value)?;
            fs::rename(&tmp, &path)?;
        } else {
            fs::write(path, &value)?;
        }
        Ok(())
    }

    fn set_partial_many(
        &self,
        key: &StoreKey,
        values: OffsetBytesIterator,
    ) -> std::result::Result<(), StorageError> {
        self.fs.set_partial_many(key, values)
    }

    fn erase(&self, key: &StoreKey) -> std::result::Result<(), StorageError> {
        self.fs.erase(key)
    }

    fn erase_prefix(&self, prefix: &StorePrefix) -> std::result::Result<(), StorageError> {
        self.fs.erase_prefix(prefix)
    }

    fn supports_set_partial(&self) -> bool {
        false
    }
}

/// Refuses a store whose `gabbro` attribute says `finished: false` (its
/// writer never closed: a run that died), and gives the count of chunks
/// its writer stored, when it says one (docs/specs/chunkstore-v1.md,
/// Round trip). A store with neither key reads as zarr has it.
pub(crate) fn check_finished(path: &Path, attrs: &Map<String, Value>) -> Result<Option<u64>> {
    let Some(a) = attrs.get(ATTR).and_then(Value::as_object) else {
        return Ok(None);
    };
    match a.get("finished") {
        None | Some(Value::Bool(true)) => {}
        Some(Value::Bool(false)) => bail!(
            "{}: the run writing it didn't finish (its {ATTR} attribute says finished: false), so samples it had not \
             written yet would read as zeros; run it again (docs/specs/chunkstore-v1.md, Round trip)",
            path.display()
        ),
        Some(_) => bail!(
            "{}: the {ATTR} attribute finished is not true or false",
            path.display()
        ),
    }
    match a.get("stored_chunks") {
        None => Ok(None),
        Some(v) => match v.as_u64() {
            Some(n) => Ok(Some(n)),
            None => bail!(
                "{}: the {ATTR} attribute stored_chunks is not a count",
                path.display()
            ),
        },
    }
}

/// The chunks stored in the local store at `path`: the files under `c/`
/// (zarr v3's default chunk keys) or named `c.` at its top (the dotted
/// ones), as zarr-python's `nchunks_initialized` counts them.
fn stored_chunks(path: &Path) -> Result<u64> {
    fn files(d: &Path) -> std::io::Result<u64> {
        let mut n = 0;
        for e in fs::read_dir(d)? {
            let e = e?;
            n += if e.file_type()?.is_dir() {
                files(&e.path())?
            } else {
                1
            };
        }
        Ok(n)
    }
    let mut n = 0;
    for e in fs::read_dir(path).map_err(|e| zerr(path, e))? {
        let e = e.map_err(|e| zerr(path, e))?;
        let name = e.file_name();
        let name = name.to_string_lossy();
        let dir = e.file_type().map_err(|e| zerr(path, e))?.is_dir();
        if dir && name == "c" {
            n += files(&e.path()).map_err(|e| zerr(path, e))?;
        } else if !dir && name.starts_with("c.") {
            n += 1;
        }
    }
    Ok(n)
}

/// The note for a store holding fewer chunks than its writer stored: a
/// chunk lost since (a partial copy, an object store's loss), or one
/// another writer filled with zeros and zarr-python then deleted, which
/// the count cannot tell apart, so the store is read and the tool says
/// so once.
fn check_chunks(path: &Path, want: u64) -> Result<Option<String>> {
    let have = stored_chunks(path)?;
    if have >= want {
        return Ok(None);
    }
    Ok(Some(format!(
        "{}: {} of the {want} chunks its writer stored are not there, and read as zeros: lost in a partial copy or by \
         an object store, or left out by another writer that filled them with zeros (zarr-python does); check a copy \
         against its source (docs/specs/chunkstore-v1.md, Round trip)",
        path.display(),
        want - have
    )))
}

/// Writes the array's `zarr.json` (the store writes it to a temporary
/// file and renames it over the old one).
fn write_metadata(path: &Path, array: &Array<Store>) -> Result<()> {
    array.store_metadata().map_err(|e| zerr(path, e))
}

/// Chunks read or written per call: one per thread, so the codecs run in
/// parallel.
fn batch() -> u64 {
    rayon::current_num_threads().clamp(1, 32) as u64
}

/// Bytes one read or write of a store holds: a chunk per thread, as
/// many as make about `CHUNK_BYTES` each, so a store's buffers stay near
/// the pipeline's own blocks however large a store's chunks are. What
/// can't be split is taken alone, and may be past it: one row of the
/// slowest axis, a chunk written, or a row of chunks decoded whole.
fn budget() -> usize {
    CHUNK_BYTES * batch() as usize
}

/// Rows of the slowest axis a read takes: a chunk per thread when that
/// fits `budget` bytes, else as many whole chunks as fit, else as many
/// rows as fit (at least one), which reads part of a chunk. Chunks that
/// must be decoded `whole` for any part of them are read whole: a row of
/// chunks at the least (the chunk's rows of the slowest axis, across
/// every chunk of the other axes), however far past `budget` that is,
/// which is why [`Grid::fit`] holds it to the tool's memory.
fn read_rows(chunk_rows: u64, row_bytes: usize, budget: usize, batch: u64, whole: bool) -> u64 {
    let fit = (budget / row_bytes.max(1)).max(1) as u64;
    match chunk_rows * batch {
        all if all <= fit => all,
        _ if fit >= chunk_rows || whole => (fit / chunk_rows).max(1) * chunk_rows,
        _ => fit,
    }
}

/// Whether zarrs decodes a whole chunk of `array` for any part of it
/// read: a bytes-to-bytes codec (zstd, zarr-python's default) compresses
/// the chunk as one, so reading it a part at a time decodes it once a part.
fn decodes_whole(array: &Array<Store>) -> bool {
    !array.codecs().bytes_to_bytes_codecs().is_empty()
}

/// The chunks of a compressed array as a read takes them: whole, so in
/// whole rows of chunks. A store chunked on every axis has many chunks
/// to a row of them (a 1000^3 float cube in 125^3 chunks reads
/// 125 x 1000 x 1000 floats, 64 chunks, at a time).
struct Grid {
    /// The slowest axis, counted from 1, and its rows in the array and
    /// in a chunk.
    axis: usize,
    rows: u64,
    chunk_rows: u64,
    /// Bytes of one row of the slowest axis, the whole of the others.
    row_bytes: usize,
    /// Chunks across the other axes (to a row of chunks), and the bytes
    /// of one decoded, at the grid's full chunk size: a chunk at an edge
    /// is decoded whole, past the array's end too.
    across: u64,
    chunk_bytes: f64,
}

impl Grid {
    /// Chunks zarrs decodes at once in a read of `k` rows of chunks: one
    /// a thread, and no more than the read has.
    fn at_once(&self, k: u64, threads: usize) -> u64 {
        k.saturating_mul(self.across).min(threads as u64)
    }

    /// Bytes a read of `k` rows of chunks holds on `threads` threads: the
    /// rows themselves, decoded, and beside them each chunk being decoded,
    /// held compressed and decoded. The compressed chunk is counted at its
    /// full size, the most it can be, so this is the figure when the
    /// samples do not compress and less is held when they do. Not counted:
    /// what the decompressor holds of its own while it works.
    fn held(&self, k: u64, threads: usize) -> f64 {
        // a read of one chunk is that chunk decoded, with no rows beside it
        if k == 1 && self.across == 1 {
            return 2.0 * self.chunk_bytes;
        }
        let rows = k.saturating_mul(self.chunk_rows).min(self.rows);
        rows as f64 * self.row_bytes as f64
            + self.at_once(k, threads) as f64 * 2.0 * self.chunk_bytes
    }

    /// Rows of chunks a read of the store at `path` takes: as many as
    /// `most` (what the store's own budget gives) that the `room` bytes
    /// the tool may hold have room for, and refused when they have none
    /// for one. The refusal names `--mem` when one was `given`; the
    /// default is most of what the machine allows, which a caller with no
    /// such option (a tool that takes none, the python bindings) cannot
    /// raise, so there it says to rewrite the store.
    fn fit(&self, path: &Path, most: u64, threads: usize, room: u64, given: bool) -> Result<u64> {
        let room = room.min(isize::MAX as u64) as f64;
        if let Some(k) = (1..=most.max(1))
            .rev()
            .find(|&k| self.held(k, threads) <= room)
        {
            return Ok(k);
        }
        let n = self.at_once(1, threads);
        let budget = if given {
            "; give a larger --mem (gigabytes), or"
        } else {
            ", the default (70 percent of the tightest memory limit);"
        };
        Err(Error::out_of_memory(format!(
            "{}: the array is compressed, so a read decodes whole chunks, a row of them at the least ({} samples \
             along axis {axis}, the slowest, by the whole of every other axis) plus the {n} chunk{} being decoded, \
             held compressed and decoded, about {} GB in all, more than the {} GB budget{budget} rewrite the store \
             with a shorter chunk along axis {axis} or with no compressor (docs/specs/chunkstore-v1.md, Choosing \
             chunks)",
            path.display(),
            self.chunk_rows,
            if n == 1 { "" } else { "s" },
            mem::gigabytes(self.held(1, threads), true),
            mem::gigabytes(room, false),
            axis = self.axis
        )))
    }
}

/// Chunks of `chunk_bytes` a write stores per call: one per thread, or as
/// many as fit `budget` bytes (at least one, since a chunk is stored whole).
fn write_chunks(chunk_bytes: usize, budget: usize, batch: u64) -> u64 {
    ((budget / chunk_bytes.max(1)) as u64).clamp(1, batch)
}

fn zerr(path: &Path, e: impl std::fmt::Display) -> Error {
    Error::io(format!("{}: {e}", path.display()))
}

/// What the zarr.json at `path` says the node is ("array" or "group"),
/// or None when there is none or it does not parse.
fn node_type(path: &Path) -> Option<String> {
    let v: Value = serde_json::from_str(&fs::read_to_string(path.join("zarr.json")).ok()?).ok()?;
    v.get("node_type")?.as_str().map(str::to_string)
}

/// A store's element type for samples of `dtype`.
fn data_type(dtype: Dtype) -> DataType {
    match dtype {
        Dtype::I8 => data_type::int8(),
        Dtype::I16 => data_type::int16(),
        Dtype::I32 => data_type::int32(),
        Dtype::I64 => data_type::int64(),
        Dtype::U8 => data_type::uint8(),
        Dtype::U16 => data_type::uint16(),
        Dtype::U32 => data_type::uint32(),
        Dtype::U64 => data_type::uint64(),
        Dtype::F32 => data_type::float32(),
        Dtype::F64 => data_type::float64(),
        Dtype::C32 => data_type::complex64(),
        Dtype::C64 => data_type::complex128(),
    }
}

/// The samples' type of a store's element type, or None for one gabbro
/// doesn't hold (bool, float16, strings and the like).
fn dtype_of(dt: &DataType) -> Option<Dtype> {
    Dtype::ALL.into_iter().find(|&d| data_type(d) == *dt)
}

/// The chunk shape of a store of `shape` (storage order) with `esize`-byte
/// samples: whole rows of the slowest axis, as many as make about
/// `CHUNK_BYTES` (at least one), and every other axis whole.
pub fn chunk_shape(shape: &[u64], esize: usize) -> Vec<u64> {
    let row_bytes = shape[1..].iter().product::<u64>() as usize * esize;
    let rows = (CHUNK_BYTES / row_bytes.max(1)).clamp(1, shape[0].max(1) as usize) as u64;
    std::iter::once(rows)
        .chain(shape[1..].iter().map(|&n| n.max(1)))
        .collect()
}

/// The `gabbro` attribute for a header, as JSON text (for writers outside
/// this crate, zarr-python's among them).
pub fn attribute_json(m: &Meta) -> String {
    attribute(m).to_string()
}

/// The header of a store of `shape` (storage order) whose attributes are
/// the JSON object `attrs`, refused as `ZarrIn::open` refuses it (an
/// attribute that does not parse, a run that didn't finish). `path`
/// names the store in messages. Its chunks are not counted: the array
/// may be anywhere, and the count is `ZarrIn::open`'s, for a local store.
pub fn meta_of_json(path: &Path, shape: &[u64], attrs: &str) -> Result<Meta> {
    let attrs: Map<String, Value> = serde_json::from_str(attrs).map_err(|e| {
        Error::new(format!(
            "{}: the attributes are not a JSON object: {e}",
            path.display()
        ))
    })?;
    let m = meta_of(path, shape, &attrs)?;
    check_finished(path, &attrs)?;
    Ok(m)
}

/// A float as JSON: a number, or for the values JSON has no number for,
/// the strings zarr uses for them ("NaN", "Infinity", "-Infinity").
fn json_float(v: f64) -> Value {
    if v.is_finite() {
        v.into()
    } else if v.is_nan() {
        "NaN".into()
    } else if v > 0.0 {
        "Infinity".into()
    } else {
        "-Infinity".into()
    }
}

/// A free key's value as JSON: a number or a string.
fn json_value(v: &KeyValue) -> Value {
    match v {
        KeyValue::Int(i) => (*i).into(),
        KeyValue::Float(f) => json_float(*f),
        KeyValue::Str(s) | KeyValue::Bare(s) => s.clone().into(),
    }
}

/// The `gabbro` attribute for a header.
pub(crate) fn attribute(m: &Meta) -> Value {
    let axes: Vec<Value> = m
        .axes
        .iter()
        .map(|a| {
            let mut e = Map::new();
            e.insert("d".into(), json_float(a.d));
            e.insert("o".into(), json_float(a.o));
            if let Some(l) = &a.label {
                e.insert("label".into(), l.clone().into());
            }
            if let Some(u) = &a.unit {
                e.insert("unit".into(), u.clone().into());
            }
            Value::Object(e)
        })
        .collect();
    let keys: Map<String, Value> = m
        .keys
        .iter()
        .map(|kv| (kv.key.clone(), json_value(&kv.val)))
        .collect();
    json!({ "store": STORE_VERSION, "axes": axes, "keys": keys, "history": m.history })
}

/// The `gabbro` attribute a writer stores: `finished` false while it
/// writes, then true with the count of chunks it stored.
fn attribute_written(m: &Meta, stored: Option<u64>) -> Value {
    let mut a = attribute(m);
    a["finished"] = stored.is_some().into();
    if let Some(n) = stored {
        a["stored_chunks"] = n.into();
    }
    a
}

/// The header a store's shape (storage order) and attribute say. A store
/// without the attribute has unit axes; one whose attribute does not
/// parse is refused by name.
pub(crate) fn meta_of(path: &Path, shape: &[u64], attrs: &Map<String, Value>) -> Result<Meta> {
    let counts: Vec<usize> = shape.iter().rev().map(|&n| n as usize).collect();
    let mut m = Meta::of_shape(&counts);
    let Some(a) = attrs.get(ATTR) else {
        return Ok(m);
    };
    let bad = |what: &str| Error::new(format!("{}: the {ATTR} attribute {what}", path.display()));
    let num = |v: Option<&Value>, default: f64| -> Result<f64> {
        match v {
            None => Ok(default),
            Some(Value::String(s)) => {
                parse_double(s).ok_or_else(|| bad("has an axis number that does not parse"))
            }
            Some(Value::Number(x)) => x
                .as_f64()
                .ok_or_else(|| bad("has an axis number that does not parse")),
            Some(_) => Err(bad(
                "has an axis number that is neither a number nor a decimal string",
            )),
        }
    };
    let text = |v: Option<&Value>| -> Result<Option<String>> {
        match v {
            None | Some(Value::Null) => Ok(None),
            Some(Value::String(s)) => Ok(Some(s.clone())),
            Some(_) => Err(bad("has a label or unit that is not a string")),
        }
    };
    if let Some(axes) = a.get("axes") {
        let axes = axes.as_array().ok_or_else(|| bad("axes is not a list"))?;
        if axes.len() != m.axes.len() {
            return Err(bad(&format!(
                "names {} axes for a {}-axis array",
                axes.len(),
                m.axes.len()
            )));
        }
        for (ax, e) in m.axes.iter_mut().zip(axes) {
            let e = e
                .as_object()
                .ok_or_else(|| bad("has an axis that is not a mapping"))?;
            *ax = Axis {
                n: ax.n,
                d: num(e.get("d"), 1.0)?,
                o: num(e.get("o"), 0.0)?,
                label: text(e.get("label"))?,
                unit: text(e.get("unit"))?,
            };
        }
    }
    if let Some(keys) = a.get("keys") {
        let keys = keys
            .as_object()
            .ok_or_else(|| bad("keys is not a mapping"))?;
        for (k, v) in keys {
            let val = match v {
                Value::String(s) => KeyValue::Str(s.clone()),
                Value::Number(x) => match (x.as_i64(), x.as_f64()) {
                    (Some(i), _) => KeyValue::Int(i),
                    (None, Some(f)) if !x.is_u64() => KeyValue::Float(f),
                    _ => {
                        return Err(bad(&format!(
                            "key {k} holds an integer past the range of an i64"
                        )));
                    }
                },
                _ => return Err(bad("keys hold something other than numbers and strings")),
            };
            m.keys.push(Kv {
                key: k.clone(),
                val,
            });
        }
    }
    if let Some(h) = a.get("history") {
        let h = h
            .as_array()
            .ok_or_else(|| bad("history is not a list of lines"))?;
        m.history = h
            .iter()
            .map(|l| l.as_str().map(str::to_string))
            .collect::<Option<_>>()
            .ok_or_else(|| bad("history is not a list of lines"))?;
    }
    Ok(m)
}

/// A store open for reading: its header, its samples' type, and the
/// samples in order, a run of chunks along the slowest axis at a time.
pub struct ZarrIn {
    pub path: PathBuf,
    pub meta: Meta,
    pub dtype: Dtype,
    /// What the store lacks that was read all the same (fewer chunks
    /// than its writer stored), for the tool to say once.
    pub notes: Vec<String>,
    array: Array<Store>,
    /// Rows of the slowest axis read so far, and how many a read takes.
    next: u64,
    rows: u64,
    buf: Vec<u8>,
    at: usize,
}

impl ZarrIn {
    /// Open the store at `path` for a tool that may hold the default
    /// budget (`mem::default_budget`).
    pub fn open(path: &Path) -> Result<ZarrIn> {
        Self::open_within(path, None)
    }

    /// [`ZarrIn::open`] for a tool that may hold `mem` bytes (`--mem`;
    /// None is the default budget, and `u64::MAX` no budget at all, for a
    /// caller that reads no sample). A compressed store is refused here,
    /// before any output exists, when the least a read of it holds
    /// ([`Grid::held`]: a row of its chunks, and the chunks being decoded
    /// beside it) is past that; within it, a read takes as many rows of
    /// chunks as fit.
    pub fn open_within(path: &Path, mem: Option<u64>) -> Result<ZarrIn> {
        if !path.join("zarr.json").is_file() {
            bail!("{} is not a zarr array (no zarr.json)", path.display());
        }
        let store = Arc::new(LocalStore::new(path)?);
        let array = Array::open(store, "/").map_err(|e| zerr(path, e))?;
        let shape = array.shape().to_vec();
        if shape.is_empty() {
            bail!("{}: a 0-axis array is not a hypercube", path.display());
        }
        let Some(dtype) = dtype_of(array.data_type()) else {
            bail!(
                "{}: gabbro holds no {} samples",
                path.display(),
                array.data_type()
            );
        };
        let meta = meta_of(path, &shape, array.attributes())?;
        // a chunk never written reads as the fill value, as zarr has it;
        // a run that died is refused, and fewer chunks than the writer
        // stored is a note
        let notes = match check_finished(path, array.attributes())? {
            Some(want) => check_chunks(path, want)?.into_iter().collect(),
            None => Vec::new(),
        };
        let chunk = array
            .chunk_shape(&vec![0; shape.len()])
            .map_err(|e| zerr(path, e))?;
        let chunk_rows = chunk[0].get();
        let row_bytes = shape[1..].iter().product::<u64>() as usize * dtype.size();
        let whole = decodes_whole(&array);
        let mut rows = read_rows(chunk_rows, row_bytes, budget(), batch(), whole);
        // no budget at all for a caller that reads no sample (gb in)
        if whole && mem != Some(u64::MAX) {
            let grid = Grid {
                axis: shape.len(),
                rows: shape[0],
                chunk_rows,
                row_bytes,
                across: shape[1..]
                    .iter()
                    .zip(&chunk[1..])
                    .map(|(&n, c)| n.div_ceil(c.get()))
                    .product(),
                chunk_bytes: chunk.iter().map(|c| c.get() as f64).product::<f64>()
                    * dtype.size() as f64,
            };
            let default = crate::mem::default_budget();
            let room = mem.unwrap_or(default);
            rows = grid.fit(
                path,
                rows / chunk_rows,
                rayon::current_num_threads(),
                room,
                room != default,
            )? * chunk_rows;
        }
        Ok(ZarrIn {
            path: path.to_path_buf(),
            meta,
            dtype,
            notes,
            array,
            next: 0,
            rows,
            buf: Vec::new(),
            at: 0,
        })
    }

    /// The next run of rows of the slowest axis (a batch of whole rows of
    /// chunks, which zarrs decodes in parallel, or part of one large chunk
    /// stored uncompressed), as the decoded bytes themselves, host order.
    fn fill(&mut self) -> Result<()> {
        let shape = self.array.shape();
        if self.next >= shape[0] {
            bail!("the input ended early");
        }
        let end = (self.next + self.rows).min(shape[0]);
        let ranges: Vec<std::ops::Range<u64>> = std::iter::once(self.next..end)
            .chain(shape[1..].iter().map(|&n| 0..n))
            .collect();
        // the rows read before go first: an assignment frees the old value
        // only once the new one is made, which would hold both
        self.buf = Vec::new();
        let got: ArrayBytes<'static> = self
            .array
            .retrieve_array_subset(&ranges)
            .map_err(|e| Error::io(e.to_string()))?;
        self.buf = got
            .into_fixed()
            .map_err(|e| Error::io(e.to_string()))?
            .into_owned();
        self.at = 0;
        self.next = end;
        Ok(())
    }
}

impl Source for ZarrIn {
    fn read(&mut self, mut out: &mut [u8]) -> Result<()> {
        while !out.is_empty() {
            if self.at == self.buf.len() {
                self.fill()?;
            }
            let k = out.len().min(self.buf.len() - self.at);
            out[..k].copy_from_slice(&self.buf[self.at..self.at + k]);
            self.at += k;
            out = &mut out[k..];
        }
        Ok(())
    }
}

/// A store open for writing. The array is made when the header comes
/// (`Sink::start`), then filled a chunk of whole traces at a time.
/// Dropped without `finish`, the store is removed.
pub struct ZarrOut {
    path: PathBuf,
    state: Option<Writing>,
    done: bool,
}

struct Writing {
    array: Array<Store>,
    /// The header, marked finished when `finish` stores it again.
    meta: Meta,
    /// Rows of the slowest axis written, per chunk, and bytes per row.
    next: u64,
    rows: u64,
    row_bytes: usize,
    /// Bytes stored per call: whole chunks, within `budget`.
    batch_bytes: usize,
    pending: Vec<u8>,
}

impl ZarrOut {
    /// A store to be written at `path`: refused when `path` exists and is
    /// not a zarr array (somebody's data, or a group of arrays); an
    /// existing array is replaced whole when the header comes.
    pub fn create(path: &Path, inputs: &[PathBuf]) -> Result<ZarrOut> {
        // the store itself, or one holding an input (a group around the array read)
        let holds = |i: &PathBuf| match (fs::canonicalize(i), fs::canonicalize(path)) {
            (Ok(i), Ok(o)) => i.starts_with(o),
            _ => false,
        };
        if inputs.iter().any(|i| same_file(i, path) || holds(i)) {
            bail!(
                "'{}' is also an input; a tool cannot read and overwrite one store. write to another name, then mv",
                path.display()
            );
        }
        if path.exists() {
            match node_type(path).as_deref() {
                Some("array") => {}
                Some("group") => bail!(
                    "{} is a zarr group (node_type \"group\" in its zarr.json), which may hold other arrays; \
                     refusing to replace it. write to another name",
                    path.display()
                ),
                _ => bail!(
                    "{} exists and is not a zarr array; refusing to replace it",
                    path.display()
                ),
            }
        }
        Ok(ZarrOut {
            path: path.to_path_buf(),
            state: None,
            done: false,
        })
    }

    /// Write `bytes`, whole rows of the slowest axis, after those written:
    /// whole chunks straight from the slice, in parallel, and a short last
    /// chunk through a subset write. Every chunk is stored, zeros too (by
    /// default zarr leaves out a chunk of fill values, which reads back the
    /// same, but a store gb wrote then has every chunk on disk).
    fn flush_rows(w: &mut Writing, bytes: &[u8]) -> Result<()> {
        let n = (bytes.len() / w.row_bytes.max(1)) as u64;
        let opts = CodecOptions::default().with_store_empty_chunks(true);
        let ioerr = |e: zarrs::array::ArrayError| Error::io(e.to_string());
        let chunk_bytes = w.rows as usize * w.row_bytes;
        let (whole, rest) = if w.next.is_multiple_of(w.rows) {
            bytes.split_at(bytes.len() / chunk_bytes * chunk_bytes)
        } else {
            bytes.split_at(0)
        };
        let first = w.next / w.rows;
        let a = &w.array;
        let tail = vec![0u64; a.shape().len() - 1];
        whole
            .par_chunks(chunk_bytes)
            .enumerate()
            .try_for_each(|(i, c)| {
                let idx: Vec<u64> = std::iter::once(first + i as u64)
                    .chain(tail.iter().copied())
                    .collect();
                a.store_chunk_opt(&idx, ArrayBytes::new_flen(c), &opts)
                    .map_err(ioerr)
            })?;
        if !rest.is_empty() {
            let from = w.next + (whole.len() / w.row_bytes) as u64;
            let ranges: Vec<std::ops::Range<u64>> = std::iter::once(from..w.next + n)
                .chain(a.shape()[1..].iter().map(|&k| 0..k))
                .collect();
            a.store_array_subset_opt(&ranges, ArrayBytes::new_flen(rest), &opts)
                .map_err(ioerr)?;
        }
        w.next += n;
        Ok(())
    }

    /// Write what is left and keep the store.
    pub fn finish(mut self) -> Result<()> {
        if let Some(w) = &mut self.state {
            let rest = std::mem::take(&mut w.pending);
            if !rest.is_empty() {
                Self::flush_rows(w, &rest)?;
            }
            if w.row_bytes == 0 {
                w.next = w.array.shape()[0];
            }
            if w.next != w.array.shape()[0] {
                bail!(
                    "{}: {} of {} rows written",
                    self.path.display(),
                    w.next,
                    w.array.shape()[0]
                );
            }
            // every row is in, and every chunk stored (zeros too): the
            // header says finished, with the count
            let stored = if w.row_bytes == 0 {
                0
            } else {
                w.array.shape()[0].div_ceil(w.rows)
            };
            w.array
                .attributes_mut()
                .insert(ATTR.into(), attribute_written(&w.meta, Some(stored)));
            write_metadata(&self.path, &w.array)?;
        } else {
            bail!("{}: no header was written", self.path.display());
        }
        self.done = true;
        Ok(())
    }
}

impl Sink for ZarrOut {
    fn start(&mut self, m: &Meta, dtype: Dtype) -> Result<()> {
        if m.axes.is_empty() {
            bail!("a store needs at least one axis");
        }
        let shape: Vec<u64> = m.counts().iter().rev().map(|&n| n as u64).collect();
        let row_bytes = shape[1..].iter().product::<u64>() as usize * dtype.size();
        let chunk = chunk_shape(&shape, dtype.size());
        let rows = chunk[0];
        // a store is replaced whole: stale chunks of another shape must not survive
        if self.path.exists() {
            fs::remove_dir_all(&self.path).map_err(|e| zerr(&self.path, e))?;
        }
        fs::create_dir_all(&self.path).map_err(|e| zerr(&self.path, e))?;
        let store = Arc::new(LocalStore::new(&self.path)?);
        // finished: false until `finish`, so a reader can tell a run that
        // died from a store with chunks never written
        let mut attrs = Map::new();
        attrs.insert(ATTR.into(), attribute_written(m, None));
        let fill: zarrs::array::FillValue = match dtype {
            Dtype::I8 => 0i8.into(),
            Dtype::I16 => 0i16.into(),
            Dtype::I32 => 0i32.into(),
            Dtype::I64 => 0i64.into(),
            Dtype::U8 => 0u8.into(),
            Dtype::U16 => 0u16.into(),
            Dtype::U32 => 0u32.into(),
            Dtype::U64 => 0u64.into(),
            Dtype::F32 => 0.0f32.into(),
            Dtype::F64 => 0.0f64.into(),
            Dtype::C32 => Complex::new(0.0f32, 0.0).into(),
            Dtype::C64 => Complex::new(0.0f64, 0.0).into(),
        };
        let array = ArrayBuilder::new(shape, chunk, data_type(dtype), fill)
            .attributes(attrs)
            .build(store, "/")
            .map_err(|e| zerr(&self.path, e))?;
        array.store_metadata().map_err(|e| zerr(&self.path, e))?;
        let chunk_bytes = rows as usize * row_bytes;
        let batch_bytes = write_chunks(chunk_bytes, budget(), batch()) as usize * chunk_bytes;
        self.state = Some(Writing {
            array,
            meta: m.clone(),
            next: 0,
            rows,
            row_bytes,
            batch_bytes,
            pending: Vec::new(),
        });
        Ok(())
    }

    fn write(&mut self, bytes: &[u8]) -> Result<()> {
        let Some(w) = &mut self.state else {
            bail!("{}: samples before the header", self.path.display())
        };
        // rows of no samples (an empty axis below the slowest) store
        // nothing; `finish` counts them
        if w.row_bytes == 0 {
            return Ok(());
        }
        // a batch of chunks at a time, which zarrs encodes in parallel,
        // straight from `bytes` where whole batches lie; only the rows of
        // a batch not yet complete wait in `pending`
        let batch_bytes = w.batch_bytes;
        let mut bytes = bytes;
        if !w.pending.is_empty() {
            let k = (batch_bytes - w.pending.len()).min(bytes.len());
            w.pending.extend_from_slice(&bytes[..k]);
            bytes = &bytes[k..];
            if w.pending.len() < batch_bytes {
                return Ok(());
            }
            let full = std::mem::take(&mut w.pending);
            Self::flush_rows(w, &full)?;
        }
        while bytes.len() >= batch_bytes {
            let (head, rest) = bytes.split_at(batch_bytes);
            Self::flush_rows(w, head)?;
            bytes = rest;
        }
        w.pending.extend_from_slice(bytes);
        Ok(())
    }
}

impl Drop for ZarrOut {
    fn drop(&mut self) {
        if !self.done && self.state.is_some() {
            let _ = fs::remove_dir_all(&self.path);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A fresh path for a store, under the system's temporary directory.
    fn store_path(name: &str) -> PathBuf {
        let d = std::env::temp_dir().join(format!("gabbro-zarr-{}-{name}", std::process::id()));
        let _ = fs::remove_dir_all(&d);
        d
    }

    fn meta() -> Meta {
        let mut m = Meta::of_shape(&[4, 3]);
        m.history = vec!["# window 0.1 < in.rsf".into()];
        m
    }

    #[test]
    fn a_killed_run_leaves_a_store_the_reader_refuses() {
        let p = store_path("killed");
        let mut out = ZarrOut::create(&p, &[]).unwrap();
        out.start(&meta(), Dtype::F32).unwrap();
        out.write(bytemuck::cast_slice(&[1.0f32; 4])).unwrap();
        // no Drop cleanup, as a hard kill leaves it
        std::mem::forget(out);
        let e = ZarrIn::open(&p)
            .err()
            .expect("an unfinished store is refused");
        assert!(
            e.message().contains("didn't finish") && e.message().contains("finished: false"),
            "{}",
            e.message()
        );
        let _ = fs::remove_dir_all(&p);
    }

    #[test]
    fn a_killed_run_with_no_history_is_refused_too() {
        let p = store_path("killed_bare");
        let mut out = ZarrOut::create(&p, &[]).unwrap();
        out.start(&Meta::of_shape(&[4, 3]), Dtype::F32).unwrap();
        out.write(bytemuck::cast_slice(&[1.0f32; 4])).unwrap();
        std::mem::forget(out);
        let e = ZarrIn::open(&p)
            .err()
            .expect("an unfinished store is refused");
        assert!(e.message().contains("didn't finish"), "{}", e.message());
        let _ = fs::remove_dir_all(&p);
    }

    #[test]
    fn a_finished_bare_store_has_no_history() {
        let p = store_path("finished_bare");
        let mut out = ZarrOut::create(&p, &[]).unwrap();
        out.start(&Meta::of_shape(&[4, 3]), Dtype::F32).unwrap();
        out.write(bytemuck::cast_slice(&[1.0f32; 12])).unwrap();
        out.finish().unwrap();
        assert!(ZarrIn::open(&p).unwrap().meta.history.is_empty());
        let _ = fs::remove_dir_all(&p);
    }

    #[test]
    fn rows_of_no_samples_finish_and_read_back() {
        let p = store_path("empty_rows");
        let mut out = ZarrOut::create(&p, &[]).unwrap();
        out.start(&Meta::of_shape(&[0, 3]), Dtype::F32).unwrap();
        out.write(&[]).unwrap();
        out.finish().unwrap();
        assert_eq!(ZarrIn::open(&p).unwrap().meta.counts(), vec![0, 3]);
        let _ = fs::remove_dir_all(&p);
    }

    #[test]
    fn an_output_holding_an_input_is_refused() {
        let p = store_path("holder");
        fs::create_dir_all(p.join("a")).unwrap();
        fs::write(p.join("zarr.json"), "{}").unwrap();
        fs::write(p.join("a").join("zarr.json"), "{}").unwrap();
        let e = ZarrOut::create(&p, &[p.join("a")]).err().expect("refused");
        assert!(e.message().contains("also an input"), "{}", e.message());
        let _ = fs::remove_dir_all(&p);
    }

    #[test]
    fn a_finished_store_whose_last_line_ends_in_unfinished_reads() {
        let p = store_path("named");
        let mut m = meta();
        m.history = vec!["# window < shots (unfinished)".into()];
        let mut out = ZarrOut::create(&p, &[]).unwrap();
        out.start(&m, Dtype::F32).unwrap();
        out.write(bytemuck::cast_slice(&[1.0f32; 12])).unwrap();
        out.finish().unwrap();
        assert_eq!(ZarrIn::open(&p).unwrap().meta.history, m.history);
        let _ = fs::remove_dir_all(&p);
    }

    /// The chunk files of the store at `p`.
    fn chunk_files(p: &Path) -> Vec<PathBuf> {
        fn walk(d: &Path, out: &mut Vec<PathBuf>) {
            for e in fs::read_dir(d).unwrap().map(|e| e.unwrap().path()) {
                if e.is_dir() {
                    walk(&e, out)
                } else {
                    out.push(e)
                }
            }
        }
        let mut v = Vec::new();
        walk(&p.join("c"), &mut v);
        v
    }

    #[test]
    fn a_chunk_lost_after_the_store_finished_is_a_note() {
        let p = store_path("lost");
        let mut out = ZarrOut::create(&p, &[]).unwrap();
        out.start(&meta(), Dtype::F32).unwrap();
        out.write(bytemuck::cast_slice(&[0.0f32; 12])).unwrap();
        out.finish().unwrap();
        let files = chunk_files(&p);
        assert_eq!(files.len(), 1, "a chunk of zeros is stored too");
        fs::remove_file(&files[0]).unwrap();
        // read all the same: zarr-python deletes a chunk another writer
        // fills with zeros, and the count cannot tell that from a loss
        let mut back = ZarrIn::open(&p).unwrap();
        assert_eq!(back.notes.len(), 1);
        assert!(
            back.notes[0].contains("1 of the 1 chunks its writer stored are not there"),
            "{}",
            back.notes[0]
        );
        let mut buf = vec![1u8; 48];
        back.read(&mut buf).unwrap();
        assert!(buf.iter().all(|&b| b == 0));
        let _ = fs::remove_dir_all(&p);
    }

    #[test]
    fn a_store_with_no_count_reads_a_chunk_never_written_as_zeros() {
        let p = store_path("nocount");
        let mut out = ZarrOut::create(&p, &[]).unwrap();
        out.start(&meta(), Dtype::F32).unwrap();
        out.write(bytemuck::cast_slice(&[0.0f32; 12])).unwrap();
        out.finish().unwrap();
        // as zarr-python writes it: no finished, no count, the chunk of zeros left out
        let zj = p.join("zarr.json");
        let mut doc: Value = serde_json::from_str(&fs::read_to_string(&zj).unwrap()).unwrap();
        let a = doc["attributes"][ATTR].as_object_mut().unwrap();
        a.remove("finished");
        a.remove("stored_chunks");
        fs::write(&zj, doc.to_string()).unwrap();
        fs::remove_file(&chunk_files(&p)[0]).unwrap();
        let mut back = ZarrIn::open(&p).unwrap();
        let mut buf = vec![0u8; 48];
        back.read(&mut buf).unwrap();
        assert!(buf.iter().all(|&b| b == 0));
        let _ = fs::remove_dir_all(&p);
    }

    #[test]
    fn a_finished_store_has_no_mark() {
        let p = store_path("finished");
        let mut out = ZarrOut::create(&p, &[]).unwrap();
        out.start(&meta(), Dtype::F32).unwrap();
        out.write(bytemuck::cast_slice(&[1.0f32; 12])).unwrap();
        out.finish().unwrap();
        let back = ZarrIn::open(&p).unwrap();
        assert_eq!(back.meta.history, meta().history);
        assert!(!p.join("zarr.json.tmp").exists());
        let a = &back.array.attributes()[ATTR];
        assert_eq!(
            (a["finished"].clone(), a["stored_chunks"].clone()),
            (json!(true), json!(1))
        );
        let _ = fs::remove_dir_all(&p);
    }

    #[test]
    fn axis_numbers_and_keys_are_native_json_and_read_back_exactly() {
        let mut m = Meta::of_shape(&[3, 2]);
        m.axes[0].d = 0.1 + 0.2;
        m.axes[0].o = f64::NAN;
        m.axes[1].d = 1e-300;
        m.set("line", 7i64).unwrap();
        m.set("scale", 2.0).unwrap();
        m.set("survey", "41").unwrap();
        let a = attribute(&m);
        assert_eq!(a["axes"][0]["d"], json!(0.30000000000000004));
        assert_eq!(a["axes"][0]["o"], json!("NaN"));
        assert_eq!(a["keys"], json!({"line": 7, "scale": 2.0, "survey": "41"}));
        let attrs = Map::from_iter([(ATTR.to_string(), a)]);
        let back = meta_of(Path::new("x"), &[2, 3], &attrs).unwrap();
        assert_eq!(back.axes[0].d.to_bits(), m.axes[0].d.to_bits());
        assert!(back.axes[0].o.is_nan());
        assert_eq!(back.axes[1].d, 1e-300);
        assert_eq!(back.keys, m.keys);
    }

    #[test]
    fn an_rsf_header_goes_to_a_store_and_back_with_every_character() {
        use crate::io::rsf::Header;
        let text = "n1=4\nz=42\nt0=1362117600.123456789\ndate=2013.10\nver=1.10\nrev=1234e56\nsta=NAN\nx=2.0\ny=1e5\nq=inf\n\
                    w=nan\nbig=1e20\nlong=12345678901234567891\nkey1=0.50\nkey2=1.0\nid=007\ndt=0.004\nm=-0.0\n\
                    name=\"AB 01\"\nnum=\"42\"\n";
        let mut m = Header::read(text.as_bytes()).unwrap().meta();
        for pass in 1..=2 {
            // the attribute as a store's zarr.json holds it
            let a: Value = serde_json::from_str(&attribute(&m).to_string()).unwrap();
            // a number in the writer's own spelling is a number, an int or
            // a float as it was; any other value is its text
            let want = json!({
                "z": 42, "t0": "1362117600.123456789", "date": "2013.10", "ver": "1.10", "rev": "1234e56", "sta": "NAN",
                "x": 2.0, "y": "1e5", "q": "inf", "w": "nan", "big": "1e20", "long": "12345678901234567891",
                "key1": "0.50", "key2": 1.0, "id": "007", "dt": 0.004, "m": -0.0, "name": "AB 01", "num": "42",
            });
            assert_eq!(a["keys"], want, "pass {pass}");
            let k = &a["keys"];
            assert!(
                k["z"].is_i64() && k["x"].is_f64() && k["key2"].is_f64() && k["m"].is_f64(),
                "pass {pass}: {k}"
            );
            assert!(
                k["m"].as_f64().is_some_and(|v| v.is_sign_negative()),
                "pass {pass}: the sign of -0.0"
            );
            let back = meta_of(
                Path::new("x"),
                &[4],
                &Map::from_iter([(ATTR.to_string(), a)]),
            )
            .unwrap();
            let mut h = Header::default();
            h.set_meta(&back).unwrap();
            let out = String::from_utf8(h.compose(None)).unwrap();
            // back in RSF: every character of every value, a number bare,
            // and what was bare and is no such number in quotes
            let got: Vec<&str> = out.lines().take_while(|l| !l.starts_with("n1=")).collect();
            let lines = [
                "z=42",
                "t0=\"1362117600.123456789\"",
                "date=\"2013.10\"",
                "ver=\"1.10\"",
                "rev=\"1234e56\"",
                "sta=\"NAN\"",
                "x=2.0",
                "y=\"1e5\"",
                "q=\"inf\"",
                "w=\"nan\"",
                "big=\"1e20\"",
                "long=\"12345678901234567891\"",
                "key1=\"0.50\"",
                "key2=1.0",
                "id=\"007\"",
                "dt=0.004",
                "m=-0.0",
                "name=\"AB 01\"",
                "num=\"42\"",
            ];
            assert_eq!(got, lines, "pass {pass}");
            m = Header::read(out.as_bytes()).unwrap().meta();
        }
    }

    #[test]
    fn a_store_with_decimal_strings_still_reads() {
        let a = json!({"axes": [{"d": "0.004", "o": "0"}], "keys": {"survey": "north"}});
        let attrs = Map::from_iter([(ATTR.to_string(), a)]);
        let m = meta_of(Path::new("x"), &[5], &attrs).unwrap();
        assert_eq!(m.axes[0].d, 0.004);
        assert_eq!(m.get("survey"), Some(&KeyValue::Str("north".into())));
    }

    #[test]
    fn a_zarr_group_is_never_replaced() {
        let p = store_path("group");
        fs::create_dir_all(p.join("vx")).unwrap();
        fs::write(
            p.join("zarr.json"),
            r#"{"zarr_format": 3, "node_type": "group"}"#,
        )
        .unwrap();
        fs::write(
            p.join("vx").join("zarr.json"),
            r#"{"zarr_format": 3, "node_type": "array"}"#,
        )
        .unwrap();
        let e = ZarrOut::create(&p, &[]).err().expect("a group is refused");
        assert!(e.message().contains("zarr group"), "{}", e.message());
        assert!(p.join("vx").join("zarr.json").is_file());
        let _ = fs::remove_dir_all(&p);
    }

    #[test]
    fn an_array_is_replaced_and_a_bad_zarr_json_is_refused() {
        let p = store_path("replace");
        let mut out = ZarrOut::create(&p, &[]).unwrap();
        out.start(&meta(), Dtype::F32).unwrap();
        out.write(bytemuck::cast_slice(&[1.0f32; 12])).unwrap();
        out.finish().unwrap();
        assert!(ZarrOut::create(&p, &[]).is_ok());
        fs::write(p.join("zarr.json"), "not json").unwrap();
        let e = ZarrOut::create(&p, &[]).err().expect("refused");
        assert!(e.message().contains("not a zarr array"), "{}", e.message());
        let _ = fs::remove_dir_all(&p);
    }

    #[test]
    fn a_read_or_write_holds_at_most_its_budget() {
        let mib = 1usize << 20;
        let budget = 256 * mib;
        // the rows a read takes and the chunks a write stores, each held
        // to the budget in bytes
        let read = |chunk_rows: u64, row_bytes: usize| {
            let rows = read_rows(chunk_rows, row_bytes, budget, 32, false);
            assert!(
                rows as usize * row_bytes <= budget,
                "{rows} rows of {row_bytes} bytes"
            );
            rows
        };
        let write = |chunk_bytes: usize| {
            let chunks = write_chunks(chunk_bytes, budget, 32);
            assert!(
                chunks as usize * chunk_bytes <= budget,
                "{chunks} chunks of {chunk_bytes} bytes"
            );
            chunks
        };
        // small chunks: one per thread, as before
        assert_eq!(read(4, 2 * mib), 128);
        assert_eq!(write(8 * mib), 32);
        // zarr-python's 125-row chunks of 12 MiB rows: part of one chunk
        assert_eq!(read(125, 12 * mib), 21);
        // chunks that fit only a few at a time: whole ones
        assert_eq!(read(10, 8 * mib), 30);
        assert_eq!(write(80 * mib), 3);
        // rows of no samples
        assert_eq!(read(4, 0), 128);
    }

    #[test]
    fn a_row_or_a_chunk_past_the_budget_is_taken_alone() {
        let mib = 1usize << 20;
        // 600 MiB rows under 256 MiB: a read takes whole rows and a write
        // whole chunks, so each takes one, which is past the budget
        assert_eq!(read_rows(1, 600 * mib, 256 * mib, 32, false), 1);
        assert_eq!(write_chunks(600 * mib, 256 * mib, 32), 1);
    }

    #[test]
    fn a_compressed_chunk_is_read_whole_however_large() {
        let mib = 1usize << 20;
        // zarr-python's 125-row chunks of 12 MiB rows, zstd: one whole row
        // of chunks, 1500 MiB
        assert_eq!(read_rows(125, 12 * mib, 256 * mib, 32, true), 125);
        // one chunk of the whole cube (64 rows of 3.8 MiB): all of it
        assert_eq!(read_rows(64, 4_000_000, 8 * mib, 1, true), 64);
        // what fits does not change: small chunks, or a few whole ones
        assert_eq!(read_rows(4, 2 * mib, 256 * mib, 32, true), 128);
        assert_eq!(read_rows(10, 8 * mib, 256 * mib, 32, true), 30);
    }

    #[test]
    fn a_zstd_store_decodes_whole_and_reads_back() {
        let p = store_path("zstd");
        fs::create_dir_all(&p).unwrap();
        let m = Meta::of_shape(&[3, 10]);
        let data: Vec<f32> = (0..30).map(|i| i as f32).collect();
        let mut attrs = Map::new();
        attrs.insert(ATTR.into(), attribute(&m));
        let codec = Arc::new(zarrs::array::codec::ZstdCodec::new(3, false));
        let array = ArrayBuilder::new(vec![10, 3], vec![10, 3], data_type(Dtype::F32), 0.0f32)
            .bytes_to_bytes_codecs(vec![codec])
            .attributes(attrs)
            .build(Arc::new(LocalStore::new(&p).unwrap()), "/")
            .unwrap();
        array.store_metadata().unwrap();
        array
            .store_chunk(
                &[0, 0],
                ArrayBytes::new_flen(bytemuck::cast_slice::<f32, u8>(&data)),
            )
            .unwrap();
        let mut zin = ZarrIn::open(&p).unwrap();
        assert!(decodes_whole(&zin.array));
        let mut back = vec![0f32; 30];
        zin.read(bytemuck::cast_slice_mut(&mut back)).unwrap();
        assert_eq!(back, data);
        // gb's own stores hold their chunks as they are
        let q = store_path("plain");
        let mut out = ZarrOut::create(&q, &[]).unwrap();
        out.start(&m, Dtype::F32).unwrap();
        out.write(bytemuck::cast_slice(&data)).unwrap();
        out.finish().unwrap();
        assert!(!decodes_whole(&ZarrIn::open(&q).unwrap().array));
        let _ = fs::remove_dir_all(&p);
        let _ = fs::remove_dir_all(&q);
    }

    /// A store of 8 x 6 x 5 floats in chunks of 2 x 3 x 5, as another
    /// writer chunks one on every axis, compressed (zstd) or not, and its
    /// samples.
    fn chunked_on_every_axis(name: &str, zstd: bool) -> (PathBuf, Vec<f32>) {
        let p = store_path(name);
        fs::create_dir_all(&p).unwrap();
        let data: Vec<f32> = (0..240).map(|i| i as f32).collect();
        let mut attrs = Map::new();
        attrs.insert(ATTR.into(), attribute(&Meta::of_shape(&[5, 6, 8])));
        let mut b = ArrayBuilder::new(vec![8, 6, 5], vec![2, 3, 5], data_type(Dtype::F32), 0.0f32);
        if zstd {
            b.bytes_to_bytes_codecs(vec![Arc::new(zarrs::array::codec::ZstdCodec::new(
                3, false,
            ))]);
        }
        let array = b
            .attributes(attrs)
            .build(Arc::new(LocalStore::new(&p).unwrap()), "/")
            .unwrap();
        array.store_metadata().unwrap();
        let all: Vec<std::ops::Range<u64>> = vec![0..8, 0..6, 0..5];
        array
            .store_array_subset(
                &all,
                ArrayBytes::new_flen(bytemuck::cast_slice::<f32, u8>(&data)),
            )
            .unwrap();
        (p, data)
    }

    #[test]
    fn a_read_of_compressed_chunks_holds_its_rows_and_the_chunks_being_decoded() {
        // a 1000^3 float cube in 125^3 chunks: a row of chunks is
        // 125 x 1000 x 1000 floats, in 64 chunks of 125^3
        let g = Grid {
            axis: 3,
            rows: 1000,
            chunk_rows: 125,
            row_bytes: 4_000_000,
            across: 64,
            chunk_bytes: 7_812_500.0,
        };
        let (row, chunk) = (500_000_000.0, 7_812_500.0);
        // a chunk being decoded is held compressed and decoded, one a thread
        assert_eq!(g.held(1, 1), row + 2.0 * chunk);
        assert_eq!(g.held(1, 8), row + 16.0 * chunk);
        // no more chunks at once than the read has, and the last rows of
        // chunks stop at the array's end
        assert_eq!(g.held(1, 100), row + 128.0 * chunk);
        assert_eq!(g.held(2, 100), 2.0 * row + 200.0 * chunk);
        assert_eq!(g.held(9, 8), 8.0 * row + 16.0 * chunk);
        // a chunk at an edge is decoded whole: 300 x 301 x 301 floats in
        // chunks of 75 x 300 x 300 have four chunks of 27 MB to a row of
        // chunks of 27.2 MB
        let edge = Grid {
            axis: 3,
            rows: 300,
            chunk_rows: 75,
            row_bytes: 301 * 301 * 4,
            across: 4,
            chunk_bytes: 27_000_000.0,
        };
        assert_eq!(edge.held(1, 4), 27_180_300.0 + 216_000_000.0);
        // one chunk to a row, the usual layout of traces: a read of one is
        // the chunk compressed and decoded, and of two, both and a chunk
        // a thread
        let one = Grid {
            axis: 3,
            rows: 300,
            chunk_rows: 75,
            row_bytes: 360_000,
            across: 1,
            chunk_bytes: 27_000_000.0,
        };
        assert_eq!(
            (one.held(1, 4), one.held(2, 4)),
            (54_000_000.0, 54_000_000.0 + 108_000_000.0)
        );
        // a read takes as many rows of chunks as the store's own budget
        // gives and the tool's memory holds, and one at the least
        let p = Path::new("cube.zarr");
        assert_eq!(g.fit(p, 4, 8, u64::MAX, true).unwrap(), 4);
        assert_eq!(g.fit(p, 4, 8, g.held(2, 8) as u64, true).unwrap(), 2);
        assert_eq!(g.fit(p, 4, 8, g.held(1, 8) as u64, true).unwrap(), 1);
        let e = g.fit(p, 4, 8, g.held(1, 8) as u64 - 1, true).unwrap_err();
        assert_eq!(e.kind(), crate::ErrorKind::OutOfMemory);
        assert_eq!(
            e.message(),
            "cube.zarr: the array is compressed, so a read decodes whole chunks, a row of them at the least (125 \
             samples along axis 3, the slowest, by the whole of every other axis) plus the 8 chunks being decoded, \
             held compressed and decoded, about 0.583 GB in all, more than the 0.582 GB budget; give a larger \
             --mem (gigabytes), or rewrite the store with a shorter chunk along axis 3 or with no compressor \
             (docs/specs/chunkstore-v1.md, Choosing chunks)"
        );
        // on one thread one chunk is decoded at a time; and against the
        // default budget, which no option of the caller's raises, the
        // refusal says to rewrite the store and names no --mem
        let e = g.fit(p, 4, 1, 1 << 20, false).unwrap_err();
        assert!(
            e.message().contains(
                "plus the 1 chunk being decoded, held compressed and decoded, about 0.481 GB in all"
            ),
            "{}",
            e.message()
        );
        assert!(
            e.message().ends_with(
                "more than the 0.000976 GB budget, the default (70 percent of the tightest memory limit); rewrite the \
                 store with a shorter chunk along axis 3 or with no compressor (docs/specs/chunkstore-v1.md, Choosing \
                 chunks)"
            ),
            "{}",
            e.message()
        );
        assert!(!e.message().contains("--mem"), "{}", e.message());
    }

    #[test]
    fn a_compressed_store_whose_row_of_chunks_is_past_the_budget_is_refused() {
        // a row of chunks is 2 of the 8 rows, each 6 x 5 floats across
        // two chunks of 120 bytes: 240 bytes, and a chunk twice over for
        // each thread that decodes one (two at the most)
        let (p, data) = chunked_on_every_axis("zstd_rows", true);
        let need = 240 + 240 * rayon::current_num_threads().min(2) as u64;
        let e = ZarrIn::open_within(&p, Some(need - 1))
            .err()
            .expect("a row of chunks past the budget is refused");
        assert!(
            e.message().starts_with(&format!(
                "{}: the array is compressed, so a read decodes whole chunks",
                p.display()
            )),
            "{}",
            e.message()
        );
        assert!(
            e.message()
                .contains("(2 samples along axis 3, the slowest,")
                && e.message().contains("--mem"),
            "{}",
            e.message()
        );
        // within the budget it reads back, one row of chunks at a time,
        // and more of them at a time with more room
        let mut zin = ZarrIn::open_within(&p, Some(need)).unwrap();
        assert_eq!(zin.rows, 2);
        let mut back = vec![0f32; 240];
        zin.read(bytemuck::cast_slice_mut(&mut back)).unwrap();
        assert_eq!(back, data);
        let mut zin = ZarrIn::open(&p).unwrap();
        assert_eq!(zin.rows, 2 * batch(), "a row of chunks a thread");
        zin.read(bytemuck::cast_slice_mut(&mut back)).unwrap();
        assert_eq!(back, data);
        // the same chunks with no compressor are read in part, so no
        // budget refuses them
        let (q, data) = chunked_on_every_axis("plain_rows", false);
        let mut zin = ZarrIn::open_within(&q, Some(1)).unwrap();
        zin.read(bytemuck::cast_slice_mut(&mut back)).unwrap();
        assert_eq!(back, data);
        let _ = fs::remove_dir_all(&p);
        let _ = fs::remove_dir_all(&q);
    }

    #[test]
    fn reads_of_part_of_a_chunk_give_the_samples_back() {
        let p = store_path("part");
        let m = Meta::of_shape(&[3, 10]);
        let data: Vec<f32> = (0..30).map(|i| i as f32).collect();
        let mut out = ZarrOut::create(&p, &[]).unwrap();
        out.start(&m, Dtype::F32).unwrap();
        out.write(bytemuck::cast_slice(&data)).unwrap();
        out.finish().unwrap();
        let mut zin = ZarrIn::open(&p).unwrap();
        // the 10 traces are one chunk; read them 3 at a time
        zin.rows = 3;
        let mut back = vec![0f32; 30];
        zin.read(bytemuck::cast_slice_mut(&mut back)).unwrap();
        assert_eq!(back, data);
        let _ = fs::remove_dir_all(&p);
    }
}

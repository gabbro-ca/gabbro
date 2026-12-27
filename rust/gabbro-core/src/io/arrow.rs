// a hypercube as an Arrow IPC stream: what a gb tool writes to a pipe, and
// what pyarrow, polars or duckdb read without knowing gabbro.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

//! One row per trace: a single non-null column, `trace`, a fixed-size
//! list of the trace's samples (axis 1). Rows run in storage order, axis
//! 2 fastest. The header is the schema's `gabbro` metadata, the JSON a
//! store's attribute holds, with each axis's `n` added (a stream has no
//! shape to carry them). Arrow has no complex type, so complex samples
//! are a list of `2 n1` floats (real, imaginary), marked by the field's
//! `gabbro:element` metadata.

use std::collections::HashMap;
use std::fs::{self, File};
use std::io::{BufWriter, Read, Write};
use std::path::{Path, PathBuf};
use std::sync::Arc;

use arrow_array::types::{
    Float32Type, Float64Type, Int8Type, Int16Type, Int32Type, Int64Type, UInt8Type, UInt16Type,
    UInt32Type, UInt64Type,
};
use arrow_array::{
    Array, ArrayRef, ArrowPrimitiveType, FixedSizeListArray, PrimitiveArray, RecordBatch,
};
use arrow_buffer::{Buffer, ScalarBuffer};
use arrow_ipc::reader::StreamReader;
use arrow_ipc::writer::StreamWriter;
use arrow_schema::{DataType, Field, FieldRef, Schema, SchemaRef};
use serde_json::{Map, Value};

use super::Block;
use super::dtype::Dtype;
use super::stream::names;
use super::zarr::{ATTR, CHUNK_BYTES, attribute, meta_of};
use super::{Sink, Source};
use crate::meta::Meta;
use crate::{Error, Result, bail};

/// The first bytes of an IPC stream message (the continuation marker).
pub const MAGIC: [u8; 4] = [0xff; 4];

/// The field metadata key marking complex samples.
const ELEMENT: &str = "gabbro:element";

fn aerr(name: &str, e: impl std::fmt::Display) -> Error {
    Error::io(format!("{name}: {e}"))
}

/// The arrow type of one stored value of `dtype`, and how many values a
/// sample takes (2 for complex).
fn arrow_type(dtype: Dtype) -> (DataType, usize) {
    match dtype {
        Dtype::I8 => (DataType::Int8, 1),
        Dtype::I16 => (DataType::Int16, 1),
        Dtype::I32 => (DataType::Int32, 1),
        Dtype::I64 => (DataType::Int64, 1),
        Dtype::U8 => (DataType::UInt8, 1),
        Dtype::U16 => (DataType::UInt16, 1),
        Dtype::U32 => (DataType::UInt32, 1),
        Dtype::U64 => (DataType::UInt64, 1),
        Dtype::F32 => (DataType::Float32, 1),
        Dtype::F64 => (DataType::Float64, 1),
        Dtype::C32 => (DataType::Float32, 2),
        Dtype::C64 => (DataType::Float64, 2),
    }
}

/// The gabbro metadata of a stream: a store's attribute with each axis's
/// `n` added (a stream has no shape to carry them).
fn attribute_with_counts(m: &Meta) -> Value {
    let mut attr = attribute(m);
    if let Some(axes) = attr.get_mut("axes").and_then(Value::as_array_mut) {
        for (e, a) in axes.iter_mut().zip(&m.axes) {
            e["n"] = a.n.into();
        }
    }
    attr
}

/// A stream open for reading.
pub struct ArrowIn {
    pub name: String,
    /// The file read, when it is one (stdin and other streams have none).
    pub path: Option<PathBuf>,
    pub meta: Meta,
    pub dtype: Dtype,
    reader: StreamReader<Tail>,
    /// The current batch's values (arrow's own buffer, not a copy), the
    /// byte range of them that is samples, and how far reads got.
    buf: Buffer,
    at: usize,
    end: usize,
    /// Traces of no samples the stream may carry: the header's count when
    /// n1 is 0, whose rows no read takes, and 0 otherwise.
    empty_rows: u64,
}

impl ArrowIn {
    /// Read the schema from `r`, which `name` names in messages.
    pub fn new(r: Box<dyn Read + Send>, name: &str) -> Result<ArrowIn> {
        let reader = StreamReader::try_new(
            Tail {
                inner: r,
                last: [0; 8],
            },
            None,
        )
        .map_err(|e| aerr(name, e))?;
        let schema = reader.schema();
        let bad = |what: &str| Error::new(format!("{name}: {what}"));
        let text = schema
            .metadata()
            .get(ATTR)
            .ok_or_else(|| bad("an arrow stream without the gabbro metadata"))?;
        let attr: Value = serde_json::from_str(text)
            .map_err(|e| bad(&format!("the gabbro metadata is not JSON: {e}")))?;
        let counts: Vec<u64> = attr
            .get("axes")
            .and_then(Value::as_array)
            .and_then(|a| {
                a.iter()
                    .map(|e| e.get("n").and_then(Value::as_u64))
                    .collect()
            })
            .ok_or_else(|| bad("the gabbro metadata gives no n for each axis"))?;
        if counts.is_empty() {
            return Err(bad("the gabbro metadata gives no axes"));
        }
        let shape: Vec<u64> = counts.iter().rev().copied().collect();
        let mut attrs = Map::new();
        attrs.insert(ATTR.into(), attr);
        let meta = meta_of(Path::new(name), &shape, &attrs)?;

        let [field] = &schema.fields()[..] else {
            return Err(bad("a stream of more than one column"));
        };
        let DataType::FixedSizeList(child, size) = field.data_type() else {
            return Err(bad("the column is not a fixed-size list of samples"));
        };
        let complex = field
            .metadata()
            .get(ELEMENT)
            .is_some_and(|e| e == "complex64" || e == "complex128");
        let dtype = Dtype::ALL
            .into_iter()
            .find(|&d| arrow_type(d) == (child.data_type().clone(), if complex { 2 } else { 1 }))
            .ok_or_else(|| {
                bad(&format!(
                    "samples of arrow type {}{} are not a sample type gabbro holds",
                    child.data_type(),
                    if complex { " (complex)" } else { "" }
                ))
            })?;
        let per = if complex { 2 } else { 1 };
        if *size as u64 != counts[0] * per {
            return Err(bad(&format!("lists of {size} values for n1={}", counts[0])));
        }
        let empty_rows = if counts[0] == 0 {
            counts[1..].iter().product()
        } else {
            0
        };
        let buf = Buffer::from_vec(Vec::<u8>::new());
        Ok(ArrowIn {
            name: name.to_string(),
            path: None,
            meta,
            dtype,
            reader,
            buf,
            at: 0,
            end: 0,
            empty_rows,
        })
    }

    /// The next batch's samples, as bytes.
    fn fill(&mut self) -> Result<()> {
        let batch = match self.reader.next() {
            Some(b) => b.map_err(|e| aerr(&self.name, e))?,
            None => bail!("the input ended early"),
        };
        let list = batch
            .column(0)
            .as_any()
            .downcast_ref::<FixedSizeListArray>()
            .ok_or_else(|| {
                Error::new(format!("{}: a batch whose column is not a list", self.name))
            })?;
        if list.null_count() > 0 || list.values().null_count() > 0 {
            bail!("{}: a stream with null traces or samples", self.name);
        }
        let values = list.values().to_data();
        let width = values.data_type().primitive_width().unwrap_or(1);
        let first = values.offset()
            + if list.is_empty() {
                0
            } else {
                list.value_offset_at(0)
            };
        let n = list.len() * list.value_length() as usize;
        if n > 0 {
            self.buf = values.buffers()[0].clone();
            (self.at, self.end) = (first * width, (first + n) * width);
        } else {
            (self.at, self.end) = (0, 0);
        }
        Ok(())
    }
}

impl Source for ArrowIn {
    fn read(&mut self, mut out: &mut [u8]) -> Result<()> {
        while !out.is_empty() {
            if self.at == self.end {
                self.fill()?;
            }
            let k = out.len().min(self.end - self.at);
            out[..k].copy_from_slice(&self.buf.as_slice()[self.at..self.at + k]);
            self.at += k;
            out = &mut out[k..];
        }
        Ok(())
    }

    /// The header's traces are all read: the stream must hold no more, and
    /// end with its end-of-stream marker. arrow takes a bare end of input
    /// as the end too, but a writer that finished always sends the marker,
    /// so without it the tool writing the stream died after its last batch.
    fn end(&mut self) -> Result<()> {
        let more = || {
            Error::new(format!(
                "{}: the stream has more traces than its header says",
                self.name
            ))
        };
        if self.at != self.end {
            return Err(more());
        }
        // traces of no samples are rows no read took
        let mut rows = 0u64;
        while let Some(b) = self.reader.next() {
            rows += b.map_err(|e| aerr(&self.name, e))?.num_rows() as u64;
            if rows > self.empty_rows {
                return Err(more());
            }
        }
        if self.reader.get_ref().last != EOS {
            bail!(
                "{}: the stream ended without its end marker; the tool writing it didn't finish",
                self.name
            );
        }
        Ok(())
    }
}

/// An IPC stream's end-of-stream marker: the continuation token and a
/// zero length.
const EOS: [u8; 8] = [0xff, 0xff, 0xff, 0xff, 0, 0, 0, 0];

/// The stream's bytes, passed through, keeping the last 8 read.
struct Tail {
    inner: Box<dyn Read + Send>,
    last: [u8; 8],
}

impl Read for Tail {
    fn read(&mut self, buf: &mut [u8]) -> std::io::Result<usize> {
        let n = self.inner.read(buf)?;
        if n >= 8 {
            self.last.copy_from_slice(&buf[n - 8..n]);
        } else {
            self.last.rotate_left(n);
            self.last[8 - n..].copy_from_slice(&buf[..n]);
        }
        Ok(n)
    }
}

/// A stream being written, to stdout or a named `.arrows` file. Dropped
/// without `finish`, a named file this run made is removed and a regular
/// file it overwrote is emptied; a pipe or a device is left alone. (An
/// output named as one of the process's descriptors, `-o /dev/stdout`,
/// never comes here by that name: `Writer::create_as` writes it through
/// the descriptor.)
pub struct ArrowOut {
    /// The named file a failed run cleans up; None for stdout and for
    /// what is left alone.
    file: Option<OutFile>,
    out: Option<Box<dyn Write + Send>>,
    state: Option<Writing>,
    done: bool,
}

/// The regular file a named stream is written to, by what a failed run
/// does to it. Each holds a handle of its own on the open file, so the
/// cleanup acts on the file the run wrote and never on another that has
/// its name by then (the file renamed, or replaced, during a long run).
enum OutFile {
    /// This run made it: removed by its name while the name still leads
    /// to it, and emptied otherwise. Through a link to nothing, the name
    /// is the link's target, and the link is left.
    Made(PathBuf, File),
    /// It was there before: emptied.
    Overwrote(File),
}

struct Writing {
    writer: StreamWriter<Box<dyn Write + Send>>,
    schema: SchemaRef,
    /// The list's value field (one sample, or half a complex one).
    child: FieldRef,
    dtype: Dtype,
    /// Values per trace, bytes per trace, traces per batch, and traces
    /// written of how many.
    size: i32,
    row_bytes: usize,
    rows: usize,
    written: u64,
    total: u64,
    pending: Vec<u8>,
}

impl ArrowOut {
    /// A stream to `out` (standard output), left as it is if the write
    /// fails.
    pub fn new(out: Box<dyn Write + Send>) -> ArrowOut {
        ArrowOut {
            file: None,
            out: Some(out),
            state: None,
            done: false,
        }
    }

    /// A stream to the file at `path`, created (or emptied) now.
    pub fn create(path: &Path) -> Result<ArrowOut> {
        let existed = fs::metadata(path).is_ok();
        let link = fs::symlink_metadata(path).is_ok_and(|m| m.file_type().is_symlink());
        let f = File::create(path)
            .map_err(|e| Error::io(format!("cannot create '{}': {e}", path.display())))?;
        // only a regular file is this run's to clean up, not a pipe or a
        // device: asked of the open file, wherever its path leads
        let ours = f.metadata().is_ok_and(|m| m.is_file());
        // a second handle on the open file (C's dup), for the cleanup.
        // without one (the process is out of descriptors) the run goes on
        // and a failed one leaves the file as far as it got
        let file = f.try_clone().ok().filter(|_| ours).map(|held| {
            // the name a file this run made is removed by: through a link
            // to nothing, the link's target, which `File::create` made
            let made = match (existed, link) {
                (true, _) => None,
                (false, true) => fs::canonicalize(path).ok(),
                (false, false) => Some(path.to_path_buf()),
            };
            match made {
                Some(p) => OutFile::Made(p, held),
                None => OutFile::Overwrote(held),
            }
        });
        let out = Box::new(BufWriter::with_capacity(1 << 20, f));
        Ok(ArrowOut {
            file,
            out: Some(out),
            state: None,
            done: false,
        })
    }

    /// The values array over `buf` (arrow's memory, shared, not copied).
    fn values(dtype: Dtype, buf: Buffer) -> ArrayRef {
        fn prim<T: ArrowPrimitiveType>(buf: Buffer) -> ArrayRef {
            let n = buf.len() / size_of::<T::Native>();
            Arc::new(PrimitiveArray::<T>::new(ScalarBuffer::new(buf, 0, n), None))
        }
        match dtype {
            Dtype::I8 => prim::<Int8Type>(buf),
            Dtype::I16 => prim::<Int16Type>(buf),
            Dtype::I32 => prim::<Int32Type>(buf),
            Dtype::I64 => prim::<Int64Type>(buf),
            Dtype::U8 => prim::<UInt8Type>(buf),
            Dtype::U16 => prim::<UInt16Type>(buf),
            Dtype::U32 => prim::<UInt32Type>(buf),
            Dtype::U64 => prim::<UInt64Type>(buf),
            Dtype::F32 | Dtype::C32 => prim::<Float32Type>(buf),
            Dtype::F64 | Dtype::C64 => prim::<Float64Type>(buf),
        }
    }

    /// Write `buf`, whole traces, as one batch.
    fn batch(w: &mut Writing, buf: Buffer) -> Result<()> {
        let n = buf.len().checked_div(w.row_bytes).unwrap_or(0);
        let list =
            FixedSizeListArray::try_new(w.child.clone(), w.size, Self::values(w.dtype, buf), None)
                .map_err(|e| Error::new(e.to_string()))?;
        let batch = RecordBatch::try_new(w.schema.clone(), vec![Arc::new(list)])
            .map_err(|e| Error::new(e.to_string()))?;
        w.writer
            .write(&batch)
            .map_err(|e| Error::io(e.to_string()))?;
        w.written += n as u64;
        Ok(())
    }

    /// Write what is left, end the stream and flush it.
    pub fn finish(mut self) -> Result<()> {
        let Some(w) = &mut self.state else {
            bail!("no header was written")
        };
        if w.row_bytes == 0 && w.written < w.total {
            // traces of no samples: one batch holds them all
            let list = FixedSizeListArray::try_new_with_length(
                w.child.clone(),
                0,
                // an empty buffer still needs its pointer aligned to the
                // sample type, which an empty Vec<u8>'s is not
                Self::values(w.dtype, Buffer::from_vec(Vec::<u64>::new())),
                None,
                w.total as usize,
            )
            .map_err(|e| Error::new(e.to_string()))?;
            let batch = RecordBatch::try_new(w.schema.clone(), vec![Arc::new(list)])
                .map_err(|e| Error::new(e.to_string()))?;
            w.writer
                .write(&batch)
                .map_err(|e| Error::io(e.to_string()))?;
            w.written = w.total;
        }
        let rest = std::mem::take(&mut w.pending);
        if !rest.is_empty() {
            Self::batch(w, Buffer::from(rest.as_slice()))?;
        }
        if w.written != w.total {
            bail!("{} of {} traces written", w.written, w.total);
        }
        w.writer.finish().map_err(|e| Error::io(e.to_string()))?;
        w.writer.get_mut().flush()?;
        self.done = true;
        Ok(())
    }
}

impl Sink for ArrowOut {
    fn start(&mut self, m: &Meta, dtype: Dtype) -> Result<()> {
        if m.axes.is_empty() {
            bail!("a stream needs at least one axis");
        }
        let (dt, per) = arrow_type(dtype);
        let n1 = m.axes[0].n;
        let size = i32::try_from(n1 * per)
            .map_err(|_| Error::new(format!("n1={n1} is past an arrow list's length")))?;
        let total: u64 = m.axes[1..].iter().map(|a| a.n as u64).product();
        let attr = attribute_with_counts(m);
        let child: FieldRef = Arc::new(Field::new("sample", dt, false));
        let mut field = Field::new_fixed_size_list("trace", child.clone(), size, false);
        if dtype.is_complex() {
            field = field.with_metadata(HashMap::from([(
                ELEMENT.to_string(),
                dtype.name().to_string(),
            )]));
        }
        let schema = Arc::new(
            Schema::new(vec![field])
                .with_metadata(HashMap::from([(ATTR.to_string(), attr.to_string())])),
        );
        let out = self
            .out
            .take()
            .ok_or_else(|| Error::new("the stream was started twice"))?;
        let writer = StreamWriter::try_new(out, &schema).map_err(|e| Error::io(e.to_string()))?;
        let row_bytes = n1 * dtype.size();
        let rows = (CHUNK_BYTES / row_bytes.max(1)).max(1);
        self.state = Some(Writing {
            writer,
            schema,
            child,
            dtype,
            size,
            row_bytes,
            rows,
            written: 0,
            total,
            pending: Vec::new(),
        });
        Ok(())
    }

    fn write(&mut self, bytes: &[u8]) -> Result<()> {
        let Some(w) = &mut self.state else {
            bail!("samples before the header")
        };
        if w.row_bytes == 0 {
            return Ok(());
        }
        // a batch of traces at a time, straight from `bytes` where whole
        // batches lie
        let batch_bytes = w.rows * w.row_bytes;
        let mut bytes = bytes;
        if !w.pending.is_empty() {
            let k = (batch_bytes - w.pending.len()).min(bytes.len());
            w.pending.extend_from_slice(&bytes[..k]);
            bytes = &bytes[k..];
            if w.pending.len() < batch_bytes {
                return Ok(());
            }
            let full = std::mem::take(&mut w.pending);
            Self::batch(w, Buffer::from(full.as_slice()))?;
        }
        while bytes.len() >= batch_bytes {
            let (head, rest) = bytes.split_at(batch_bytes);
            Self::batch(w, Buffer::from(head))?;
            bytes = rest;
        }
        w.pending.extend_from_slice(bytes);
        Ok(())
    }

    /// A block in its own type is the batch's memory as it stands (no
    /// copy), cut into batches of whole traces that share it. Anything
    /// else (raw elements, a block not whole traces, partial traces
    /// waiting) is written as bytes.
    fn write_block(&mut self, b: Block) -> Result<()> {
        let Some(w) = &mut self.state else {
            bail!("samples before the header")
        };
        if !w.pending.is_empty()
            || w.row_bytes == 0
            || !(b.bytes().len()).is_multiple_of(w.row_bytes)
        {
            return self.write(b.bytes());
        }
        let buf = match b {
            Block::F32(v) => Buffer::from_vec(v),
            Block::F64(v) => Buffer::from_vec(v),
            Block::C32(v) => match bytemuck::allocation::try_cast_vec::<_, f32>(v) {
                Ok(v) => Buffer::from_vec(v),
                Err((_, v)) => return self.write(bytemuck::cast_slice(&v)),
            },
            Block::C64(v) => match bytemuck::allocation::try_cast_vec::<_, f64>(v) {
                Ok(v) => Buffer::from_vec(v),
                Err((_, v)) => return self.write(bytemuck::cast_slice(&v)),
            },
            b => return self.write(b.bytes()),
        };
        let batch_bytes = w.rows * w.row_bytes;
        for at in (0..buf.len()).step_by(batch_bytes) {
            let part = buf.slice_with_length(at, batch_bytes.min(buf.len() - at));
            Self::batch(w, part)?;
        }
        Ok(())
    }
}

impl Drop for ArrowOut {
    fn drop(&mut self) {
        let Some(file) = self.file.take().filter(|_| !self.done) else {
            return;
        };
        // the streams first, so nothing they buffered reaches the file after
        self.state = None;
        self.out = None;
        match file {
            OutFile::Made(p, made) => {
                // a removal is by name, so the name is asked first whether
                // it still leads to the file this run made
                let removed = names(&p, &made) && fs::remove_file(&p).is_ok();
                if !removed {
                    let _ = made.set_len(0);
                }
            }
            // through the handle, wherever the file's name went
            OutFile::Overwrote(f) => {
                let _ = f.set_len(0);
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use std::sync::Mutex;

    use super::*;

    /// A writer whose bytes the test can take back after the stream is done.
    #[derive(Clone, Default)]
    struct Shared(Arc<Mutex<Vec<u8>>>);

    impl Write for Shared {
        fn write(&mut self, b: &[u8]) -> std::io::Result<usize> {
            self.0.lock().unwrap().extend_from_slice(b);
            Ok(b.len())
        }
        fn flush(&mut self) -> std::io::Result<()> {
            Ok(())
        }
    }

    fn meta(n2: usize) -> Meta {
        Meta::of_shape(&[4, n2])
    }

    /// A whole stream of `n2` traces of 4 samples.
    fn stream(n2: usize) -> Vec<u8> {
        let buf = Shared::default();
        let mut out = ArrowOut::new(Box::new(buf.clone()));
        out.start(&meta(n2), Dtype::F32).unwrap();
        let v: Vec<f32> = (0..4 * n2).map(|i| i as f32).collect();
        out.write(bytemuck::cast_slice(&v)).unwrap();
        out.finish().unwrap();
        buf.0.lock().unwrap().clone()
    }

    fn read_all(bytes: Vec<u8>, n: usize) -> ArrowIn {
        let mut inp = ArrowIn::new(Box::new(std::io::Cursor::new(bytes)), "s").unwrap();
        let mut v = vec![0u8; 4 * n];
        inp.read(&mut v).unwrap();
        inp
    }

    #[test]
    fn a_whole_stream_ends_cleanly() {
        read_all(stream(3), 12).end().unwrap();
    }

    #[test]
    fn a_stream_cut_before_its_end_marker_is_refused() {
        let mut s = stream(3);
        assert_eq!(s[s.len() - 8..], [0xff, 0xff, 0xff, 0xff, 0, 0, 0, 0]);
        s.truncate(s.len() - 8);
        let e = read_all(s, 12).end().unwrap_err();
        assert!(e.message().contains("end marker"), "{}", e.message());
    }

    #[test]
    fn a_stream_with_more_traces_than_its_header_is_refused() {
        // a header saying 2 traces over a batch of 3
        let attr = serde_json::to_string(&attribute_with_counts(&meta(2))).unwrap();
        let child: FieldRef = Arc::new(Field::new("sample", DataType::Float32, false));
        let field = Field::new_fixed_size_list("trace", child.clone(), 4, false);
        let schema = Arc::new(
            Schema::new(vec![field]).with_metadata(HashMap::from([(ATTR.to_string(), attr)])),
        );
        let values = Arc::new(PrimitiveArray::<Float32Type>::from(vec![1.0f32; 12]));
        let list = FixedSizeListArray::new(child, 4, values, None);
        let batch = RecordBatch::try_new(schema.clone(), vec![Arc::new(list)]).unwrap();
        let mut bytes = Vec::new();
        let mut w = StreamWriter::try_new(&mut bytes, &schema).unwrap();
        w.write(&batch).unwrap();
        w.finish().unwrap();
        drop(w);
        let e = read_all(bytes, 8).end().unwrap_err();
        assert!(
            e.message().contains("more traces than its header"),
            "{}",
            e.message()
        );
    }

    #[test]
    fn a_stream_whose_header_has_no_axes_is_refused() {
        let child: FieldRef = Arc::new(Field::new("sample", DataType::Float32, false));
        let field = Field::new_fixed_size_list("trace", child, 4, false);
        let attr = r#"{"axes": []}"#.to_string();
        let schema = Arc::new(
            Schema::new(vec![field]).with_metadata(HashMap::from([(ATTR.to_string(), attr)])),
        );
        let mut bytes = Vec::new();
        let mut w = StreamWriter::try_new(&mut bytes, &schema).unwrap();
        w.finish().unwrap();
        drop(w);
        let e = ArrowIn::new(Box::new(std::io::Cursor::new(bytes)), "s")
            .err()
            .expect("refused");
        assert!(e.message().contains("no axes"), "{}", e.message());
    }

    /// A fresh directory for one test's files.
    fn scratch(name: &str) -> PathBuf {
        let d = std::env::temp_dir().join(format!("gabbro-arrow-{}-{name}", std::process::id()));
        let _ = fs::remove_dir_all(&d);
        fs::create_dir_all(&d).unwrap();
        d
    }

    /// The start of a stream into `out`: the header, then less than its
    /// traces.
    fn begin(out: &mut ArrowOut) {
        out.start(&meta(3), Dtype::F32).unwrap();
        out.write(bytemuck::cast_slice(&[1.0f32; 4])).unwrap();
    }

    /// A stream to `p` that fails part way: the header, then no traces.
    fn fail_into(p: &Path) {
        begin(&mut ArrowOut::create(p).unwrap());
    }

    #[test]
    fn a_failed_run_removes_only_a_file_it_made() {
        let d = scratch("made");
        let p = d.join("new.arrows");
        fail_into(&p);
        assert!(!p.exists());
        let old = d.join("old.arrows");
        fs::write(&old, b"the user's file").unwrap();
        fail_into(&old);
        assert_eq!(
            fs::metadata(&old).unwrap().len(),
            0,
            "an overwritten file is emptied, not removed"
        );
        let _ = fs::remove_dir_all(&d);
    }

    #[cfg(unix)]
    #[test]
    fn a_failed_run_leaves_a_device_and_its_link_alone() {
        let d = scratch("device");
        let link = d.join("null.arrows");
        std::os::unix::fs::symlink("/dev/null", &link).unwrap();
        fail_into(&link);
        assert!(
            fs::symlink_metadata(&link).is_ok(),
            "the link to /dev/null is still there"
        );
        let _ = fs::remove_dir_all(&d);
    }

    #[cfg(unix)]
    #[test]
    fn a_failed_run_cleans_up_an_ordinary_file_whatever_its_path_looks_like() {
        // in a directory called dev, and reached through a link to a
        // directory: neither is a descriptor's name
        let d = scratch("ordinary");
        fs::create_dir_all(d.join("dev").join("fd")).unwrap();
        std::os::unix::fs::symlink("dev", d.join("linked")).unwrap();
        for name in ["dev/new.arrows", "dev/fd/1", "linked/other.arrows"] {
            fail_into(&d.join(name));
            assert!(
                !d.join(name).exists(),
                "{name}: a file the run made is removed"
            );
            fs::write(d.join(name), b"the user's file").unwrap();
            fail_into(&d.join(name));
            assert_eq!(
                fs::metadata(d.join(name)).unwrap().len(),
                0,
                "{name}: a file it overwrote is emptied"
            );
        }
        let _ = fs::remove_dir_all(&d);
    }

    #[cfg(target_os = "linux")]
    #[test]
    fn a_failed_run_cleans_up_a_file_in_the_memory_file_system_under_dev() {
        // /dev/shm holds ordinary files, widely used as scratch on a node
        let p = PathBuf::from(format!(
            "/dev/shm/gabbro-arrow-{}.arrows",
            std::process::id()
        ));
        if fs::write(&p, b"").is_err() {
            return;
        }
        fs::remove_file(&p).unwrap();
        fail_into(&p);
        assert!(!p.exists(), "a file the run made under /dev/shm is removed");
    }

    #[test]
    fn a_failed_run_empties_the_file_it_opened_and_not_the_one_at_its_name_by_then() {
        let d = scratch("renamed");
        let (old, moved) = (d.join("old.arrows"), d.join("moved.arrows"));
        fs::write(&old, b"the user's file").unwrap();
        let mut out = ArrowOut::create(&old).unwrap();
        begin(&mut out);
        // renamed, and another file put at its name, while the run goes on
        fs::rename(&old, &moved).unwrap();
        fs::write(&old, b"another file").unwrap();
        drop(out);
        assert_eq!(
            fs::read(&old).unwrap(),
            b"another file",
            "the file now at the name is not the run's"
        );
        assert_eq!(
            fs::metadata(&moved).unwrap().len(),
            0,
            "the file the run opened is emptied"
        );
        let _ = fs::remove_dir_all(&d);
    }

    #[test]
    fn a_failed_run_removes_the_file_it_made_only_while_its_name_leads_to_it() {
        let d = scratch("replaced");
        let (new, moved) = (d.join("new.arrows"), d.join("moved.arrows"));
        let mut out = ArrowOut::create(&new).unwrap();
        begin(&mut out);
        fs::rename(&new, &moved).unwrap();
        fs::write(&new, b"another file").unwrap();
        drop(out);
        assert_eq!(
            fs::read(&new).unwrap(),
            b"another file",
            "the file now at the name is not the run's"
        );
        assert_eq!(
            fs::metadata(&moved).unwrap().len(),
            0,
            "the file the run made is emptied where it went"
        );
        let _ = fs::remove_dir_all(&d);
    }

    #[cfg(unix)]
    #[test]
    fn a_failed_run_through_a_link_removes_only_what_it_made_behind_it() {
        let d = scratch("link");
        let target = d.join("target.arrows");
        let link = d.join("link.arrows");
        std::os::unix::fs::symlink(&target, &link).unwrap();
        fail_into(&link);
        assert!(
            fs::symlink_metadata(&link).is_ok(),
            "the link to nothing is the user's, and stays"
        );
        assert!(
            !target.exists(),
            "the file the run made behind the link is removed"
        );
        fs::write(&target, b"the user's file").unwrap();
        fail_into(&link);
        assert!(fs::symlink_metadata(&link).is_ok(), "the link stays");
        assert_eq!(
            fs::metadata(&target).unwrap().len(),
            0,
            "the file it names is emptied, not removed"
        );
        let _ = fs::remove_dir_all(&d);
    }
}

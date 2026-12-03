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
//! are a list of `2 n1` float32 (real, imaginary), marked by the field's
//! `gabbro:element` metadata.

use std::collections::HashMap;
use std::fs;
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::sync::Arc;

use arrow_array::types::{Float32Type, Float64Type, Int16Type, Int32Type, UInt8Type};
use arrow_array::{Array, ArrayRef, ArrowPrimitiveType, FixedSizeListArray, PrimitiveArray, RecordBatch};
use arrow_buffer::{Buffer, ScalarBuffer};
use arrow_ipc::reader::StreamReader;
use arrow_ipc::writer::StreamWriter;
use arrow_schema::{DataType, Field, FieldRef, Schema, SchemaRef};
use serde_json::{Map, Value};

use super::format::Format;
use super::Block;
use super::zarr::{attribute, meta_of, ATTR, CHUNK_BYTES};
use super::{Sink, Source};
use crate::meta::Meta;
use crate::{bail, Error, Result};

/// The first bytes of an IPC stream message (the continuation marker).
pub const MAGIC: [u8; 4] = [0xff; 4];

/// The field metadata key marking complex samples.
const ELEMENT: &str = "gabbro:element";

fn aerr(name: &str, e: impl std::fmt::Display) -> Error {
    Error::io(format!("{name}: {e}"))
}

/// The arrow type of one stored value for samples in `fmt`, how many
/// values a sample takes, and the format the samples must reach it in.
fn arrow_type(fmt: Format) -> Result<(DataType, usize, Format)> {
    Ok(match fmt {
        Format::NativeFloat | Format::XdrFloat => (DataType::Float32, 1, Format::NativeFloat),
        Format::NativeComplex => (DataType::Float32, 2, Format::NativeComplex),
        Format::NativeDoubleComplex => (DataType::Float64, 2, Format::NativeDoubleComplex),
        Format::NativeDouble => (DataType::Float64, 1, Format::NativeDouble),
        Format::NativeInt => (DataType::Int32, 1, Format::NativeInt),
        Format::NativeShort => (DataType::Int16, 1, Format::NativeShort),
        Format::NativeUchar => (DataType::UInt8, 1, Format::NativeUchar),
        Format::AsciiFloat => bail!("ascii_float has no arrow type; run dd first"),
    })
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
    pub meta: Meta,
    pub fmt: Format,
    reader: StreamReader<Tail>,
    /// The current batch's values (arrow's own buffer, not a copy), the
    /// byte range of them that is samples, and how far reads got.
    buf: Buffer,
    at: usize,
    end: usize,
}

impl ArrowIn {
    /// Read the schema from `r`, which `name` names in messages.
    pub fn new(r: Box<dyn Read + Send>, name: &str) -> Result<ArrowIn> {
        let reader = StreamReader::try_new(Tail { inner: r, last: [0; 8] }, None).map_err(|e| aerr(name, e))?;
        let schema = reader.schema();
        let bad = |what: &str| Error::new(format!("{name}: {what}"));
        let text = schema.metadata().get(ATTR).ok_or_else(|| bad("an arrow stream without the gabbro metadata"))?;
        let attr: Value = serde_json::from_str(text).map_err(|e| bad(&format!("the gabbro metadata is not JSON: {e}")))?;
        let counts: Vec<u64> = attr
            .get("axes")
            .and_then(Value::as_array)
            .and_then(|a| a.iter().map(|e| e.get("n").and_then(Value::as_u64)).collect())
            .ok_or_else(|| bad("the gabbro metadata gives no n for each axis"))?;
        let shape: Vec<u64> = counts.iter().rev().copied().collect();
        let mut attrs = Map::new();
        attrs.insert(ATTR.into(), attr);
        let meta = meta_of(Path::new(name), &shape, &attrs)?;

        let [field] = &schema.fields()[..] else { return Err(bad("a stream of more than one column")) };
        let DataType::FixedSizeList(child, size) = field.data_type() else {
            return Err(bad("the column is not a fixed-size list of samples"));
        };
        let complex = field.metadata().get(ELEMENT).is_some_and(|e| e == "complex64" || e == "complex128");
        let fmt = match (child.data_type(), complex) {
            (DataType::Float32, false) => Format::NativeFloat,
            (DataType::Float32, true) => Format::NativeComplex,
            (DataType::Float64, false) => Format::NativeDouble,
            (DataType::Float64, true) => Format::NativeDoubleComplex,
            (DataType::Int32, false) => Format::NativeInt,
            (DataType::Int16, false) => Format::NativeShort,
            (DataType::UInt8, false) => Format::NativeUchar,
            (t, _) => return Err(bad(&format!("samples of arrow type {t} have no RSF format"))),
        };
        let per = if complex { 2 } else { 1 };
        if *size as u64 != counts[0] * per {
            return Err(bad(&format!("lists of {size} values for n1={}", counts[0])));
        }
        Ok(ArrowIn { name: name.to_string(), meta, fmt, reader, buf: Buffer::from_vec(Vec::<u8>::new()), at: 0, end: 0 })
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
            .ok_or_else(|| Error::new(format!("{}: a batch whose column is not a list", self.name)))?;
        if list.null_count() > 0 || list.values().null_count() > 0 {
            bail!("{}: a stream with null traces or samples", self.name);
        }
        let values = list.values().to_data();
        let width = values.data_type().primitive_width().unwrap_or(1);
        let first = values.offset() + if list.is_empty() { 0 } else { list.value_offset_at(0) };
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
        let more = || Error::new(format!("{}: the stream has more traces than its header says", self.name));
        if self.at != self.end {
            return Err(more());
        }
        while let Some(b) = self.reader.next() {
            if b.map_err(|e| aerr(&self.name, e))?.num_rows() > 0 {
                return Err(more());
            }
        }
        if self.reader.get_ref().last != EOS {
            bail!("{}: the stream ended without its end marker; the tool writing it didn't finish", self.name);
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
/// without `finish`, a named file is removed.
pub struct ArrowOut {
    path: Option<PathBuf>,
    out: Option<Box<dyn Write + Send>>,
    state: Option<Writing>,
    done: bool,
}

struct Writing {
    writer: StreamWriter<Box<dyn Write + Send>>,
    schema: SchemaRef,
    /// The list's value field (one sample, or half a complex one).
    child: FieldRef,
    fmt: Format,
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
    /// A stream to `out`; `path` names it when it is a file (removed if
    /// the write fails).
    pub fn new(out: Box<dyn Write + Send>, path: Option<&Path>) -> ArrowOut {
        ArrowOut { path: path.map(Path::to_path_buf), out: Some(out), state: None, done: false }
    }

    /// The values array over `buf` (arrow's memory, shared, not copied).
    fn values(fmt: Format, buf: Buffer) -> ArrayRef {
        fn prim<T: ArrowPrimitiveType>(buf: Buffer) -> ArrayRef {
            let n = buf.len() / size_of::<T::Native>();
            Arc::new(PrimitiveArray::<T>::new(ScalarBuffer::new(buf, 0, n), None))
        }
        match fmt {
            Format::NativeDouble | Format::NativeDoubleComplex => prim::<Float64Type>(buf),
            Format::NativeInt => prim::<Int32Type>(buf),
            Format::NativeShort => prim::<Int16Type>(buf),
            Format::NativeUchar => prim::<UInt8Type>(buf),
            _ => prim::<Float32Type>(buf),
        }
    }

    /// Write `buf`, whole traces, as one batch.
    fn batch(w: &mut Writing, buf: Buffer) -> Result<()> {
        let n = buf.len().checked_div(w.row_bytes).unwrap_or(0);
        let list = FixedSizeListArray::try_new(w.child.clone(), w.size, Self::values(w.fmt, buf), None)
            .map_err(|e| Error::new(e.to_string()))?;
        let batch = RecordBatch::try_new(w.schema.clone(), vec![Arc::new(list)]).map_err(|e| Error::new(e.to_string()))?;
        w.writer.write(&batch).map_err(|e| Error::io(e.to_string()))?;
        w.written += n as u64;
        Ok(())
    }

    /// Write what is left, end the stream and flush it.
    pub fn finish(mut self) -> Result<()> {
        let Some(w) = &mut self.state else { bail!("no header was written") };
        if w.row_bytes == 0 && w.written < w.total {
            // traces of no samples: one batch holds them all
            let list = FixedSizeListArray::try_new_with_length(
                w.child.clone(),
                0,
                Self::values(w.fmt, Buffer::from_vec(Vec::<u8>::new())),
                None,
                w.total as usize,
            )
            .map_err(|e| Error::new(e.to_string()))?;
            let batch =
                RecordBatch::try_new(w.schema.clone(), vec![Arc::new(list)]).map_err(|e| Error::new(e.to_string()))?;
            w.writer.write(&batch).map_err(|e| Error::io(e.to_string()))?;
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
    fn start(&mut self, m: &Meta, fmt: Format) -> Result<Format> {
        if m.axes.is_empty() {
            bail!("a stream needs at least one axis");
        }
        let (dt, per, want) = arrow_type(fmt)?;
        let n1 = m.axes[0].n;
        let size = i32::try_from(n1 * per).map_err(|_| Error::new(format!("n1={n1} is past an arrow list's length")))?;
        let total: u64 = m.axes[1..].iter().map(|a| a.n as u64).product();
        let attr = attribute_with_counts(m);
        let child: FieldRef = Arc::new(Field::new("sample", dt, false));
        let mut field = Field::new_fixed_size_list("trace", child.clone(), size, false);
        let element = match want {
            Format::NativeComplex => Some("complex64"),
            Format::NativeDoubleComplex => Some("complex128"),
            _ => None,
        };
        if let Some(e) = element {
            field = field.with_metadata(HashMap::from([(ELEMENT.to_string(), e.to_string())]));
        }
        let schema = Arc::new(Schema::new(vec![field]).with_metadata(HashMap::from([(ATTR.to_string(), attr.to_string())])));
        let out = self.out.take().ok_or_else(|| Error::new("the stream was started twice"))?;
        let writer = StreamWriter::try_new(out, &schema).map_err(|e| Error::io(e.to_string()))?;
        let row_bytes = n1 * want.esize();
        let rows = (CHUNK_BYTES / row_bytes.max(1)).max(1);
        self.state = Some(Writing { writer, schema, child, fmt: want, size, row_bytes, rows, written: 0, total, pending: Vec::new() });
        Ok(want)
    }

    fn write(&mut self, bytes: &[u8]) -> Result<()> {
        let Some(w) = &mut self.state else { bail!("samples before the header") };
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
    /// else (xdr bytes, a block not whole traces, partial traces waiting)
    /// is written as bytes.
    fn write_block(&mut self, b: Block, fmt: Format) -> Result<()> {
        let Some(w) = &mut self.state else { bail!("samples before the header") };
        if !w.pending.is_empty() || w.row_bytes == 0 || !(b.bytes().len()).is_multiple_of(w.row_bytes) {
            return self.write(&b.encode(fmt));
        }
        let buf = match (b, fmt) {
            (Block::F32(v), Format::NativeFloat) => Buffer::from_vec(v),
            (Block::F64(v), Format::NativeDouble) => Buffer::from_vec(v),
            (Block::C32(v), Format::NativeComplex) => match bytemuck::allocation::try_cast_vec::<_, f32>(v) {
                Ok(v) => Buffer::from_vec(v),
                Err((_, v)) => return self.write(bytemuck::cast_slice(&v)),
            },
            (Block::C64(v), Format::NativeDoubleComplex) => match bytemuck::allocation::try_cast_vec::<_, f64>(v) {
                Ok(v) => Buffer::from_vec(v),
                Err((_, v)) => return self.write(bytemuck::cast_slice(&v)),
            },
            (b, fmt) => return self.write(&b.encode(fmt)),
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
        if let (false, Some(p)) = (self.done, &self.path) {
            let _ = fs::remove_file(p);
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
        Meta::of_shape(&[4, n2]).unwrap()
    }

    /// A whole stream of `n2` traces of 4 samples.
    fn stream(n2: usize) -> Vec<u8> {
        let buf = Shared::default();
        let mut out = ArrowOut::new(Box::new(buf.clone()), None);
        out.start(&meta(n2), Format::NativeFloat).unwrap();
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
        let schema = Arc::new(Schema::new(vec![field]).with_metadata(HashMap::from([(ATTR.to_string(), attr)])));
        let values = Arc::new(PrimitiveArray::<Float32Type>::from(vec![1.0f32; 12]));
        let list = FixedSizeListArray::new(child, 4, values, None);
        let batch = RecordBatch::try_new(schema.clone(), vec![Arc::new(list)]).unwrap();
        let mut bytes = Vec::new();
        let mut w = StreamWriter::try_new(&mut bytes, &schema).unwrap();
        w.write(&batch).unwrap();
        w.finish().unwrap();
        drop(w);
        let e = read_all(bytes, 8).end().unwrap_err();
        assert!(e.message().contains("more traces than its header"), "{}", e.message());
    }
}

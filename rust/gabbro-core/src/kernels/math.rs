// math: a formula over the input, its coordinates and bound files, one
// block of samples at a time.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/math/main.c, with complex values added.

use num_complex::Complex;

use crate::axis::Axis;
use crate::expr::{Eval, Kind, Values};
use crate::io::Block;
use crate::io::dtype::Dtype;
use crate::{Result, bail};

type C64 = Complex<f64>;

/// Samples a formula runs over at once: its registers stay in cache.
const CHUNK: usize = 1024;

/// What a name of the formula means.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Name {
    /// The input's samples.
    Input,
    /// The coordinate of axis `k`, counted from 1 (`x1`..`x9`).
    Coord(usize),
    /// A bound file, by its place among the formula's files.
    File(usize),
}

/// The meaning of each of `names`: `input`, `x1`..`x9`, or else a file,
/// numbered in the order the files first appear.
pub fn classify(names: &[String]) -> Vec<Name> {
    let mut files = 0;
    names
        .iter()
        .map(|n| match n.as_str() {
            "input" => Name::Input,
            _ => match coord(n) {
                Some(k) => Name::Coord(k),
                None => {
                    files += 1;
                    Name::File(files - 1)
                }
            },
        })
        .collect()
}

/// The axis `x1`..`x9` names.
fn coord(name: &str) -> Option<usize> {
    match name.as_bytes() {
        [b'x', k @ b'1'..=b'9'] => Some(usize::from(k - b'0')),
        _ => None,
    }
}

/// A coordinate among `names` past a frame of `nd` axes, refused: `x5`
/// on a 2-D frame was silently 0 in C once.
pub fn check_coords(names: &[Name], nd: usize) -> Result<()> {
    for n in names {
        if let Name::Coord(k) = *n
            && k > nd
        {
            bail!("x{k} names axis {k} but the frame has {nd}");
        }
    }
    Ok(())
}

/// The kind of samples of `dtype`, for a name bound to them.
pub fn kind_of(dtype: Dtype) -> Kind {
    if matches!(dtype, Dtype::C32 | Dtype::C64) {
        Kind::Complex
    } else {
        Kind::Real
    }
}

/// The output's type: the formula's kind, in double when any operand's
/// file is double (or complex double), and in float otherwise.
pub fn out_dtype(kind: Kind, double: bool) -> Dtype {
    match (kind, double) {
        (Kind::Real, false) => Dtype::F32,
        (Kind::Real, true) => Dtype::F64,
        (Kind::Complex, false) => Dtype::C32,
        (Kind::Complex, true) => Dtype::C64,
    }
}

/// A formula made ready for a frame: its program, what each name means,
/// and the frame's axes for the coordinates.
pub struct Math {
    eval: Eval,
    names: Vec<Name>,
    axes: Vec<Axis>,
    out: Dtype,
    /// Each name's values for a chunk, widened to double: reused.
    real: Vec<Vec<f64>>,
    complex: Vec<Vec<C64>>,
}

impl Math {
    /// `eval` over a frame of `axes`, its names meaning `names`, writing
    /// `out`. Every coordinate names an axis of the frame
    /// ([`check_coords`] refuses one that does not).
    pub fn new(eval: Eval, names: Vec<Name>, axes: &[Axis], out: Dtype) -> Math {
        assert!(
            check_coords(&names, axes.len()).is_ok(),
            "a coordinate past the frame"
        );
        let count = names.len();
        Math {
            eval,
            names,
            axes: axes.to_vec(),
            out,
            real: vec![Vec::new(); count],
            complex: vec![Vec::new(); count],
        }
    }

    /// The output's type.
    pub fn dtype(&self) -> Dtype {
        self.out
    }

    /// Samples in a trace of the frame.
    pub fn n1(&self) -> usize {
        self.axes.first().map_or(1, |a| a.n)
    }

    /// The formula's value at every sample of a block of whole traces,
    /// the first of them trace `first` of the frame: `input` is the
    /// input's block (not read unless the formula names it) and `files`
    /// the bound files' samples for the same traces, each the block's
    /// length.
    pub fn block(&mut self, first: usize, input: &Block, files: &[Block]) -> Block {
        let len = input.len();
        assert!(len.is_multiple_of(self.n1()), "a block of whole traces");
        for f in files {
            assert_eq!(f.len(), len, "a bound file's samples for every sample");
        }
        let mut out = Block::empty(self.out);
        let mut at = 0;
        while at < len {
            let n = CHUNK.min(len - at);
            self.fill(first, at, n, input, files);
            let (real, complex) = (&self.real, &self.complex);
            let vals: Vec<Values> = self
                .names
                .iter()
                .enumerate()
                .map(|(i, name)| {
                    let kind = match *name {
                        Name::Input => block_kind(input),
                        Name::File(j) => block_kind(&files[j]),
                        Name::Coord(_) => Kind::Real,
                    };
                    match kind {
                        Kind::Real => Values::Real(&real[i]),
                        Kind::Complex => Values::Complex(&complex[i]),
                    }
                })
                .collect();
            let v = self.eval.run(&vals, n);
            push(&mut out, v);
            at += n;
        }
        out
    }

    /// Each name's values for the `n` samples from sample `at` of a block
    /// whose first trace is `first`, widened to double.
    fn fill(&mut self, first: usize, at: usize, n: usize, input: &Block, files: &[Block]) {
        for (i, name) in self.names.iter().enumerate() {
            let (real, complex) = (&mut self.real[i], &mut self.complex[i]);
            match *name {
                Name::Input => widen(input, at, n, real, complex),
                Name::File(j) => widen(&files[j], at, n, real, complex),
                Name::Coord(k) => coords(&self.axes, k, first, at, n, real),
            }
        }
    }
}

fn block_kind(b: &Block) -> Kind {
    match b {
        Block::C32(_) | Block::C64(_) => Kind::Complex,
        _ => Kind::Real,
    }
}

/// `n` samples of `b` from `at`, widened into `real` or `complex` as
/// they are real or complex.
fn widen(b: &Block, at: usize, n: usize, real: &mut Vec<f64>, complex: &mut Vec<C64>) {
    real.clear();
    complex.clear();
    match b {
        Block::F32(v) => real.extend(v[at..at + n].iter().map(|&x| f64::from(x))),
        Block::F64(v) => real.extend_from_slice(&v[at..at + n]),
        Block::C32(v) => complex.extend(
            v[at..at + n]
                .iter()
                .map(|z| C64::new(f64::from(z.re), f64::from(z.im))),
        ),
        Block::C64(v) => complex.extend_from_slice(&v[at..at + n]),
        Block::Raw { .. } => unreachable!("math takes only float, double and complex samples"),
    }
}

/// The coordinate of axis `k` at the `n` samples from sample `at` of a
/// block whose first trace is trace `first` of a frame of `axes`: C's
/// `o + i*d`, the index `i` along axis `k`.
fn coords(axes: &[Axis], k: usize, first: usize, at: usize, n: usize, out: &mut Vec<f64>) {
    out.clear();
    let n1 = axes[0].n;
    let a = &axes[k - 1];
    // where the chunk starts: a sample of a trace
    let (mut t, mut i1) = (first + at / n1, at % n1);
    if k == 1 {
        while out.len() < n {
            let run = (n1 - i1).min(n - out.len());
            out.extend((i1..i1 + run).map(|i| a.o + i as f64 * a.d));
            i1 = 0;
        }
        return;
    }
    // the traces of axes 2..k-1 that one step along axis k spans
    let stride: usize = axes[1..k - 1].iter().map(|a| a.n).product();
    while out.len() < n {
        let run = (n1 - i1).min(n - out.len());
        let x = a.o + ((t / stride) % a.n) as f64 * a.d;
        out.extend(std::iter::repeat_n(x, run));
        i1 = 0;
        t += 1;
    }
}

/// A chunk's values onto the end of the output block, rounded once to
/// its type.
fn push(out: &mut Block, v: Values) {
    match (out, v) {
        (Block::F32(o), Values::Real(v)) => o.extend(v.iter().map(|&x| x as f32)),
        (Block::F64(o), Values::Real(v)) => o.extend_from_slice(v),
        (Block::C32(o), Values::Complex(v)) => {
            o.extend(v.iter().map(|z| Complex::new(z.re as f32, z.im as f32)))
        }
        (Block::C64(o), Values::Complex(v)) => o.extend_from_slice(v),
        _ => unreachable!("the output's type follows the formula's kind"),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::expr::Expr;

    fn math(src: &str, kinds: &[Kind], axes: &[Axis], out: Dtype) -> Math {
        let e = Expr::parse(src).unwrap();
        let names = classify(e.names());
        Math::new(Eval::new(e.program(kinds).unwrap()), names, axes, out)
    }

    #[test]
    fn names_are_the_input_a_coordinate_or_a_file() {
        let names: Vec<String> = ["input", "x1", "y", "x9", "x10", "x0", "z", "y2"]
            .iter()
            .map(|s| s.to_string())
            .collect();
        assert_eq!(
            classify(&names),
            [
                Name::Input,
                Name::Coord(1),
                Name::File(0),
                Name::Coord(9),
                Name::File(1),
                Name::File(2),
                Name::File(3),
                Name::File(4)
            ]
        );
    }

    #[test]
    fn the_coordinates_are_o_plus_i_d_on_every_axis() {
        let axes = [
            Axis::new(3, 0.5, 1.0),
            Axis::new(2, 2.0, -1.0),
            Axis::new(2, 10.0, 0.0),
        ];
        let mut m = math("x1 + 100*x2 + 1000*x3", &[Kind::Real; 3], &axes, Dtype::F64);
        let Block::F64(v) = m.block(1, &Block::F64(vec![0.0; 9]), &[]) else {
            panic!("a double block")
        };
        // traces 1, 2 and 3 of the frame: (i2, i3) = (1, 0), (0, 1), (1, 1)
        let want = [
            1.0 + 100.0,
            1.5 + 100.0,
            2.0 + 100.0,
            1.0 - 100.0 + 10000.0,
            1.5 - 100.0 + 10000.0,
            2.0 - 100.0 + 10000.0,
            1.0 + 100.0 + 10000.0,
            1.5 + 100.0 + 10000.0,
            2.0 + 100.0 + 10000.0,
        ];
        assert_eq!(v, want);
    }

    #[test]
    fn a_block_longer_than_a_chunk_gives_the_samples_one_chunk_would() {
        let axes = [Axis::new(700, 0.004, 0.0), Axis::new(5, 1.0, 0.0)];
        let x: Vec<f32> = (0..3500).map(|i| (i as f32 * 0.01).sin()).collect();
        let mut m = math("input*x1 - x2", &[Kind::Real; 3], &axes, Dtype::F32);
        let Block::F32(v) = m.block(0, &Block::F32(x.clone()), &[]) else {
            panic!("a float block")
        };
        for (s, (&got, &xi)) in v.iter().zip(&x).enumerate() {
            let want = (f64::from(xi) * (0.0 + (s % 700) as f64 * 0.004) - (s / 700) as f64) as f32;
            assert_eq!(got.to_bits(), want.to_bits(), "sample {s}");
        }
    }

    #[test]
    fn a_coordinate_past_the_frame_is_refused() {
        let names = classify(&["x1".to_string(), "x3".to_string()]);
        assert!(check_coords(&names, 3).is_ok());
        let err = check_coords(&names, 2).unwrap_err();
        assert_eq!(err.message(), "x3 names axis 3 but the frame has 2");
    }

    #[test]
    fn complex_arithmetic_is_in_double_and_rounded_once() {
        let axes = [Axis::new(2, 1.0, 0.0)];
        let mut m = math("input*y/3", &[Kind::Complex, Kind::Real], &axes, Dtype::C32);
        let z = [Complex::new(1.0f32, 0.1), Complex::new(-2.0, 1e-3)];
        let y = [7.0f32, 0.3];
        let Block::C32(v) = m.block(0, &Block::C32(z.to_vec()), &[Block::F32(y.to_vec())]) else {
            panic!("a complex block")
        };
        for i in 0..2 {
            let (zr, zi, y) = (f64::from(z[i].re), f64::from(z[i].im), f64::from(y[i]));
            assert_eq!(
                v[i],
                Complex::new((zr * y / 3.0) as f32, (zi * y / 3.0) as f32)
            );
        }
    }
}

// expr: the expression engine behind math (and headermath): a formula
// compiled once, its types checked, then run a block of samples at a time.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of src/cli/gbexpr.c, with complex values added.

//! A formula is parsed by [`Expr::parse`] into a postfix program, whose
//! free names ([`Expr::names`]) are the caller's to give a meaning: math
//! binds them to the input, a coordinate or a file. Given whether each
//! name is real or complex, [`Expr::program`] checks the types and gives
//! a [`Program`] of steps, each one loop over a block of samples, whose
//! value is real or complex as the formula makes it (`abs` of a complex
//! value is real). [`Eval`] runs it.
//!
//! The grammar is C's: `+ - * / ^`, with `^` right-associative and
//! outranking the unary minus (`-x^2` is `-(x^2)`, and `x^-2` parses),
//! parentheses, numbers, `pi`, and one-argument functions. Every sum,
//! product and function is in double (or complex double), and each
//! operation is its own loop, so no multiply and add fuse and a real
//! formula gives C's bits wherever the platform's math library does.
//!
//! Complex values follow these rules:
//!
//! * the value is complex when any operand is, and a real operand joins
//!   a complex one as the real part with no imaginary one: a real times a
//!   complex value scales both parts, and a real added shifts the real
//!   part only;
//! * a complex quotient is Smith's, which does not overflow where the
//!   textbook formula squares the divisor, and a quotient by zero is not
//!   a number;
//! * `re`, `im`, `abs` (the modulus) and `arg` give reals, and `conj` the
//!   conjugate; on a real value they give `x`, 0, `|x|`, 0 or pi, and `x`;
//! * `exp`, `log`, `log10`, `sqrt`, `^` and the trigonometric and
//!   hyperbolic functions take the principal branch. `arg` and the
//!   imaginary part of `log` are in `[-pi, pi]`: on the negative real
//!   axis they are pi, or -pi where the imaginary part is `-0`, and
//!   `sqrt` has a real part of zero or more. `z^w` is `exp(w log z)`,
//!   with `z^0` one, and `0^w` zero when the real part of `w` is positive
//!   and not a number otherwise;
//! * `floor` and `ceil` are refused on a complex value;
//! * a real formula stays real: `sqrt(-1)` is NaN, as in C, since no
//!   operand is complex.

use num_complex::Complex;

use crate::{Result, bail};

type C64 = Complex<f64>;

/// Parentheses, calls, signs and exponents the parser nests at most: a
/// formula nested deeper is refused in a sentence rather than overflowing
/// the stack.
const MAX_DEPTH: usize = 64;

/// Whether a value is real or complex.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Kind {
    Real,
    Complex,
}

impl Kind {
    fn join(self, other: Kind) -> Kind {
        if self == Kind::Complex || other == Kind::Complex {
            Kind::Complex
        } else {
            Kind::Real
        }
    }
}

/// A function of one argument.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Func {
    Sin,
    Cos,
    Tan,
    Asin,
    Acos,
    Atan,
    Sinh,
    Cosh,
    Tanh,
    Exp,
    Log,
    Log10,
    Sqrt,
    Abs,
    Floor,
    Ceil,
    Re,
    Im,
    Arg,
    Conj,
}

const FUNCS: [(&str, Func); 20] = [
    ("sin", Func::Sin),
    ("cos", Func::Cos),
    ("tan", Func::Tan),
    ("asin", Func::Asin),
    ("acos", Func::Acos),
    ("atan", Func::Atan),
    ("sinh", Func::Sinh),
    ("cosh", Func::Cosh),
    ("tanh", Func::Tanh),
    ("exp", Func::Exp),
    ("log", Func::Log),
    ("log10", Func::Log10),
    ("sqrt", Func::Sqrt),
    ("abs", Func::Abs),
    ("floor", Func::Floor),
    ("ceil", Func::Ceil),
    ("re", Func::Re),
    ("im", Func::Im),
    ("arg", Func::Arg),
    ("conj", Func::Conj),
];

impl Func {
    fn name(self) -> &'static str {
        FUNCS
            .iter()
            .find(|(_, f)| *f == self)
            .map(|(n, _)| *n)
            .expect("every function is in the table")
    }

    /// The kind of its value on an argument of kind `k`, or None where it
    /// takes no such argument.
    fn kind(self, k: Kind) -> Option<Kind> {
        match self {
            Func::Re | Func::Im | Func::Abs | Func::Arg => Some(Kind::Real),
            Func::Floor | Func::Ceil if k == Kind::Complex => None,
            _ => Some(k),
        }
    }

    fn real(self, x: f64) -> f64 {
        match self {
            Func::Sin => x.sin(),
            Func::Cos => x.cos(),
            Func::Tan => x.tan(),
            Func::Asin => x.asin(),
            Func::Acos => x.acos(),
            Func::Atan => x.atan(),
            Func::Sinh => x.sinh(),
            Func::Cosh => x.cosh(),
            Func::Tanh => x.tanh(),
            Func::Exp => x.exp(),
            Func::Log => x.ln(),
            Func::Log10 => x.log10(),
            Func::Sqrt => x.sqrt(),
            Func::Abs => x.abs(),
            Func::Floor => x.floor(),
            Func::Ceil => x.ceil(),
            Func::Re | Func::Conj => x,
            Func::Im => 0.0,
            Func::Arg => 0f64.atan2(x),
        }
    }

    /// Of a complex argument, for the functions whose value is complex.
    fn complex(self, z: C64) -> C64 {
        match self {
            Func::Sin => z.sin(),
            Func::Cos => z.cos(),
            Func::Tan => z.tan(),
            Func::Asin => z.asin(),
            Func::Acos => z.acos(),
            Func::Atan => z.atan(),
            Func::Sinh => z.sinh(),
            Func::Cosh => z.cosh(),
            Func::Tanh => z.tanh(),
            Func::Exp => z.exp(),
            Func::Log => z.ln(),
            Func::Log10 => z.log10(),
            Func::Sqrt => z.sqrt(),
            Func::Conj => z.conj(),
            Func::Abs | Func::Floor | Func::Ceil | Func::Re | Func::Im | Func::Arg => {
                unreachable!("{} of a complex value is real or refused", self.name())
            }
        }
    }

    /// Of a complex argument, for the functions whose value is real.
    fn complex_to_real(self, z: C64) -> f64 {
        match self {
            Func::Re => z.re,
            Func::Im => z.im,
            Func::Abs => z.norm(),
            Func::Arg => z.arg(),
            _ => unreachable!("{} of a complex value is complex or refused", self.name()),
        }
    }
}

/// An operation of two operands.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Bin {
    Add,
    Sub,
    Mul,
    Div,
    Pow,
}

impl Bin {
    fn complex(self, a: C64, b: C64) -> C64 {
        match self {
            Bin::Add => C64::new(a.re + b.re, a.im + b.im),
            Bin::Sub => C64::new(a.re - b.re, a.im - b.im),
            Bin::Mul => C64::new(a.re * b.re - a.im * b.im, a.re * b.im + a.im * b.re),
            Bin::Div => smith(a, b),
            Bin::Pow => cpow(a, b),
        }
    }

    /// A complex `a` with a real `b`: `b` is a real part alone, so the
    /// imaginary part of `a` is only scaled or kept.
    fn complex_real(self, a: C64, b: f64) -> C64 {
        match self {
            Bin::Add => C64::new(a.re + b, a.im),
            Bin::Sub => C64::new(a.re - b, a.im),
            Bin::Mul => C64::new(a.re * b, a.im * b),
            Bin::Div => C64::new(a.re / b, a.im / b),
            Bin::Pow => cpow(a, C64::new(b, 0.0)),
        }
    }

    /// A real `a` with a complex `b`.
    fn real_complex(self, a: f64, b: C64) -> C64 {
        match self {
            Bin::Add => C64::new(a + b.re, b.im),
            Bin::Sub => C64::new(a - b.re, -b.im),
            Bin::Mul => C64::new(a * b.re, a * b.im),
            Bin::Div => smith(C64::new(a, 0.0), b),
            Bin::Pow => cpow(C64::new(a, 0.0), b),
        }
    }
}

/// `a / b` by Smith's method: the ratio of the divisor's smaller part to
/// its larger, so nothing is squared and a divisor past 1e154 does not
/// overflow to a zero quotient.
fn smith(a: C64, b: C64) -> C64 {
    if b.re.abs() >= b.im.abs() {
        let r = b.im / b.re;
        let den = b.re + b.im * r;
        C64::new((a.re + a.im * r) / den, (a.im - a.re * r) / den)
    } else {
        let r = b.re / b.im;
        let den = b.re * r + b.im;
        C64::new((a.re * r + a.im) / den, (a.im * r - a.re) / den)
    }
}

/// `z^w` on the principal branch, `exp(w log z)`: one for `w` of zero,
/// and for `z` of zero, where the formula would take the log of zero,
/// zero when the real part of `w` is positive and not a number otherwise. A real `w` raises the modulus
/// and multiplies the angle.
fn cpow(z: C64, w: C64) -> C64 {
    if w.re == 0.0 && w.im == 0.0 {
        return C64::new(1.0, 0.0);
    }
    if z.re == 0.0 && z.im == 0.0 {
        return if w.re > 0.0 {
            C64::new(0.0, 0.0)
        } else {
            C64::new(f64::NAN, f64::NAN)
        };
    }
    if w.im == 0.0 {
        return z.powf(w.re);
    }
    let l = z.ln();
    C64::new(w.re * l.re - w.im * l.im, w.re * l.im + w.im * l.re).exp()
}

/// A step of the postfix program, as parsed.
#[derive(Debug, Clone, Copy, PartialEq)]
enum Op {
    Num(f64),
    Var(usize),
    Neg,
    Fun(Func),
    Bin(Bin),
}

/// A formula, parsed: its postfix program and its free names.
#[derive(Debug, Clone, PartialEq)]
pub struct Expr {
    ops: Vec<Op>,
    names: Vec<String>,
}

struct Parser<'a> {
    src: &'a str,
    at: usize,
    depth: usize,
    ops: Vec<Op>,
    names: Vec<String>,
}

impl Parser<'_> {
    fn rest(&self) -> &[u8] {
        &self.src.as_bytes()[self.at..]
    }

    fn peek(&self) -> Option<u8> {
        self.rest().first().copied()
    }

    fn skip_ws(&mut self) {
        while self.peek().is_some_and(|c| c.is_ascii_whitespace()) {
            self.at += 1;
        }
    }

    /// A refusal naming where it stopped: the next eight characters of
    /// the formula, or its end, as C's message has it.
    fn refuse<T>(&self, what: &str) -> Result<T> {
        let rest = &self.src[self.at..];
        let near = if rest.is_empty() {
            "end"
        } else {
            let cut = rest.char_indices().nth(8).map_or(rest.len(), |(i, _)| i);
            &rest[..cut]
        };
        bail!("{what} at '{near}' in \"{}\"", self.src)
    }

    /// One level deeper, or the refusal of a formula nested past
    /// [`MAX_DEPTH`].
    fn enter(&mut self) -> Result<()> {
        if self.depth == MAX_DEPTH {
            return self.refuse(&format!(
                "nested deeper than the parser allows ({MAX_DEPTH} levels)"
            ));
        }
        self.depth += 1;
        Ok(())
    }

    fn expr(&mut self) -> Result<()> {
        self.enter()?;
        self.term()?;
        loop {
            self.skip_ws();
            let op = match self.peek() {
                Some(b'+') => Bin::Add,
                Some(b'-') => Bin::Sub,
                _ => break,
            };
            self.at += 1;
            self.term()?;
            self.ops.push(Op::Bin(op));
        }
        self.depth -= 1;
        Ok(())
    }

    fn term(&mut self) -> Result<()> {
        self.factor()?;
        loop {
            self.skip_ws();
            let op = match self.peek() {
                Some(b'*') => Bin::Mul,
                Some(b'/') => Bin::Div,
                _ => return Ok(()),
            };
            self.at += 1;
            self.factor()?;
            self.ops.push(Op::Bin(op));
        }
    }

    /// A signed factor: the sign binds looser than `^`.
    fn factor(&mut self) -> Result<()> {
        self.skip_ws();
        if let Some(c @ (b'-' | b'+')) = self.peek() {
            self.at += 1;
            self.enter()?;
            self.factor()?;
            self.depth -= 1;
            if c == b'-' {
                self.ops.push(Op::Neg);
            }
            return Ok(());
        }
        self.power()
    }

    /// A primary, raised to a factor when `^` follows: right-associative,
    /// and `x^-2` parses.
    fn power(&mut self) -> Result<()> {
        self.primary()?;
        self.skip_ws();
        if self.peek() == Some(b'^') {
            self.at += 1;
            self.enter()?;
            self.factor()?;
            self.depth -= 1;
            self.ops.push(Op::Bin(Bin::Pow));
        }
        Ok(())
    }

    fn close(&mut self) -> Result<()> {
        self.skip_ws();
        if self.peek() != Some(b')') {
            return self.refuse("missing ')'");
        }
        self.at += 1;
        Ok(())
    }

    fn primary(&mut self) -> Result<()> {
        self.skip_ws();
        match self.peek() {
            Some(b'(') => {
                self.at += 1;
                self.expr()?;
                self.close()
            }
            Some(c) if c.is_ascii_digit() || c == b'.' => {
                let len = number_len(self.rest());
                match self.src[self.at..self.at + len].parse::<f64>() {
                    Ok(v) if len > 0 => {
                        self.at += len;
                        self.ops.push(Op::Num(v));
                        Ok(())
                    }
                    _ => self.refuse("bad number"),
                }
            }
            Some(c) if c.is_ascii_alphabetic() || c == b'_' => {
                let len = self
                    .rest()
                    .iter()
                    .take_while(|c| c.is_ascii_alphanumeric() || **c == b'_')
                    .count();
                let name = &self.src[self.at..self.at + len];
                self.at += len;
                self.skip_ws();
                if self.peek() == Some(b'(') {
                    let Some(&(_, f)) = FUNCS.iter().find(|(n, _)| *n == name) else {
                        return self.refuse("no such function");
                    };
                    self.at += 1;
                    self.expr()?;
                    self.close()?;
                    self.ops.push(Op::Fun(f));
                    return Ok(());
                }
                if name == "pi" {
                    self.ops.push(Op::Num(std::f64::consts::PI));
                    return Ok(());
                }
                let slot = match self.names.iter().position(|n| n == name) {
                    Some(i) => i,
                    None => {
                        self.names.push(name.to_string());
                        self.names.len() - 1
                    }
                };
                self.ops.push(Op::Var(slot));
                Ok(())
            }
            _ => self.refuse("expected a value"),
        }
    }
}

/// The length of the decimal number at the start of `s`: digits, a point
/// and digits, and an exponent when one follows whole (`1e-3`; the `e` of
/// `2e` is left for the parser to refuse as trailing text).
fn number_len(s: &[u8]) -> usize {
    let digits = |from: usize| s[from..].iter().take_while(|c| c.is_ascii_digit()).count();
    let mut n = digits(0);
    if s.get(n) == Some(&b'.') {
        n += 1 + digits(n + 1);
    }
    if matches!(s.get(n), Some(b'e' | b'E')) {
        let sign = usize::from(matches!(s.get(n + 1), Some(b'+' | b'-')));
        let exp = digits(n + 1 + sign);
        if exp > 0 {
            n += 1 + sign + exp;
        }
    }
    n
}

impl Expr {
    /// `src` parsed, or refused with the reason and where it stopped.
    pub fn parse(src: &str) -> Result<Expr> {
        let mut p = Parser {
            src,
            at: 0,
            depth: 0,
            ops: Vec::new(),
            names: Vec::new(),
        };
        p.expr()?;
        p.skip_ws();
        if p.at < src.len() {
            return p.refuse("trailing text");
        }
        Ok(Expr {
            ops: p.ops,
            names: p.names,
        })
    }

    /// The free names, in the order they first appear: the slots of the
    /// values a program is run on.
    pub fn names(&self) -> &[String] {
        &self.names
    }

    /// The program for names of the kinds `kinds` (one for each of
    /// [`names`](Expr::names)), its types checked: a function refused on
    /// a complex value is refused here, before any sample is read.
    pub fn program(&self, kinds: &[Kind]) -> Result<Program> {
        assert_eq!(kinds.len(), self.names.len(), "a kind for every name");
        let mut stack: Vec<Operand> = Vec::new();
        let mut steps = Vec::new();
        let mut regs = 0;
        let pop = |stack: &mut Vec<Operand>| {
            stack
                .pop()
                .expect("a parsed program never takes more than its stack holds")
        };
        for &op in &self.ops {
            match op {
                Op::Num(v) => stack.push(Operand {
                    src: Src::Num(v),
                    kind: Kind::Real,
                }),
                Op::Var(i) => stack.push(Operand {
                    src: Src::Var(i),
                    kind: kinds[i],
                }),
                Op::Neg | Op::Fun(_) => {
                    let a = pop(&mut stack);
                    let kind = match op {
                        Op::Fun(f) => match f.kind(a.kind) {
                            Some(k) => k,
                            None => bail!(
                                "{name}() takes a real value, and its argument is complex; take {name}(re(..)) \
                                 or {name}(abs(..))",
                                name = f.name()
                            ),
                        },
                        _ => a.kind,
                    };
                    let dst = stack.len();
                    steps.push(Step::Un { op, a, dst, kind });
                    stack.push(Operand {
                        src: Src::Reg(dst),
                        kind,
                    });
                    regs = regs.max(dst + 1);
                }
                Op::Bin(bin) => {
                    let b = pop(&mut stack);
                    let a = pop(&mut stack);
                    let kind = a.kind.join(b.kind);
                    let dst = stack.len();
                    steps.push(Step::Bin {
                        bin,
                        a,
                        b,
                        dst,
                        kind,
                    });
                    stack.push(Operand {
                        src: Src::Reg(dst),
                        kind,
                    });
                    regs = regs.max(dst + 1);
                }
            }
        }
        assert_eq!(stack.len(), 1, "a parsed program leaves one value");
        let top = stack[0];
        if top.src != Src::Reg(0) {
            // a lone number or name: its value is copied to the result
            steps.push(Step::Load { a: top });
            regs = regs.max(1);
        }
        Ok(Program {
            steps,
            regs,
            kind: top.kind,
            nvars: kinds.len(),
        })
    }
}

/// Where a step reads an operand: a number, a name's values, or the
/// result of an earlier step, held in a register.
#[derive(Debug, Clone, Copy, PartialEq)]
enum Src {
    Num(f64),
    Var(usize),
    Reg(usize),
}

#[derive(Debug, Clone, Copy, PartialEq)]
struct Operand {
    src: Src,
    kind: Kind,
}

/// A step of a program: one loop over a block, into register `dst` of
/// kind `kind`. Register `k` holds the value at depth `k` of the postfix
/// stack, so a step's first operand is its own register or a number or a
/// name, and its second one is the register above it: the loop may write
/// where it reads the first, and never where it reads the second.
#[derive(Debug, Clone, Copy, PartialEq)]
enum Step {
    /// A lone number or name copied into register 0, the result.
    Load { a: Operand },
    Un {
        op: Op,
        a: Operand,
        dst: usize,
        kind: Kind,
    },
    Bin {
        bin: Bin,
        a: Operand,
        b: Operand,
        dst: usize,
        kind: Kind,
    },
}

/// A formula's program for names of given kinds.
#[derive(Debug, Clone, PartialEq)]
pub struct Program {
    steps: Vec<Step>,
    regs: usize,
    kind: Kind,
    nvars: usize,
}

impl Program {
    /// Whether the formula's value is real or complex.
    pub fn kind(&self) -> Kind {
        self.kind
    }
}

/// The values of a name for a block, real or complex.
#[derive(Debug, Clone, Copy)]
pub enum Values<'a> {
    Real(&'a [f64]),
    Complex(&'a [C64]),
}

impl Values<'_> {
    fn len(&self) -> usize {
        match self {
            Values::Real(v) => v.len(),
            Values::Complex(v) => v.len(),
        }
    }
}

/// A program and the registers it runs in, kept from block to block.
#[derive(Debug, Clone)]
pub struct Eval {
    prog: Program,
    regs: Regs,
}

/// The registers a program runs in, one of each kind for each depth of
/// its stack.
#[derive(Debug, Clone)]
struct Regs {
    real: Vec<Vec<f64>>,
    complex: Vec<Vec<C64>>,
    /// Which registers a step writes of each kind, the only ones sized.
    writes: Vec<(usize, Kind)>,
}

/// An operand as a loop reads it.
#[derive(Clone, Copy)]
enum Arg<'a, T> {
    Slice(&'a [T]),
    Scalar(T),
}

/// `d[i] = f(a[i], b[i])`, each operand a slice or one value, in a loop
/// of its own for each case so the compiler can vectorize it.
#[inline(always)]
fn map2<A: Copy, B: Copy, D>(d: &mut [D], a: Arg<A>, b: Arg<B>, f: impl Fn(A, B) -> D) {
    let n = d.len();
    match (a, b) {
        (Arg::Slice(a), Arg::Slice(b)) => {
            assert!(
                a.len() == n && b.len() == n,
                "operands of the block's length"
            );
            for ((d, &a), &b) in d.iter_mut().zip(a).zip(b) {
                *d = f(a, b);
            }
        }
        (Arg::Slice(a), Arg::Scalar(b)) => {
            assert_eq!(a.len(), n, "an operand of the block's length");
            for (d, &a) in d.iter_mut().zip(a) {
                *d = f(a, b);
            }
        }
        (Arg::Scalar(a), Arg::Slice(b)) => {
            assert_eq!(b.len(), n, "an operand of the block's length");
            for (d, &b) in d.iter_mut().zip(b) {
                *d = f(a, b);
            }
        }
        (Arg::Scalar(a), Arg::Scalar(b)) => d.fill_with(|| f(a, b)),
    }
}

/// `d[i] = f(d[i], b[i])`: a step whose first operand is its own
/// register.
#[inline(always)]
fn map2_in<B: Copy, D: Copy>(d: &mut [D], b: Arg<B>, f: impl Fn(D, B) -> D) {
    match b {
        Arg::Slice(b) => {
            assert_eq!(d.len(), b.len(), "an operand of the block's length");
            for (d, &b) in d.iter_mut().zip(b) {
                *d = f(*d, b);
            }
        }
        Arg::Scalar(b) => {
            for d in d.iter_mut() {
                *d = f(*d, b);
            }
        }
    }
}

/// `d[i] = f(a[i])`.
#[inline(always)]
fn map1<A: Copy, D>(d: &mut [D], a: Arg<A>, f: impl Fn(A) -> D) {
    match a {
        Arg::Slice(a) => {
            assert_eq!(d.len(), a.len(), "an operand of the block's length");
            for (d, &a) in d.iter_mut().zip(a) {
                *d = f(a);
            }
        }
        Arg::Scalar(a) => d.fill_with(|| f(a)),
    }
}

impl Eval {
    pub fn new(prog: Program) -> Eval {
        let mut writes: Vec<(usize, Kind)> = prog
            .steps
            .iter()
            .map(|s| match *s {
                Step::Load { a } => (0, a.kind),
                Step::Un { dst, kind, .. } | Step::Bin { dst, kind, .. } => (dst, kind),
            })
            .collect();
        writes.sort_by_key(|&(k, kind)| (k, kind == Kind::Complex));
        writes.dedup();
        Eval {
            regs: Regs {
                real: vec![Vec::new(); prog.regs],
                complex: vec![Vec::new(); prog.regs],
                writes,
            },
            prog,
        }
    }

    /// Whether the value is real or complex.
    pub fn kind(&self) -> Kind {
        self.prog.kind
    }

    /// The program run on a block of `n` samples, `vars[i]` holding the
    /// values of name `i`, each of its kind and `n` long: the value of
    /// the formula at each sample, in the kind of [`Eval::kind`].
    pub fn run(&mut self, vars: &[Values], n: usize) -> Values<'_> {
        assert_eq!(vars.len(), self.prog.nvars, "values for every name");
        for v in vars {
            assert_eq!(v.len(), n, "values of a name for every sample");
        }
        let regs = &mut self.regs;
        for &(k, kind) in &regs.writes {
            match kind {
                Kind::Real => regs.real[k].resize(n, 0.0),
                Kind::Complex => regs.complex[k].resize(n, C64::new(0.0, 0.0)),
            }
        }
        for &step in &self.prog.steps {
            regs.step(step, vars);
        }
        match self.prog.kind {
            Kind::Real => Values::Real(&regs.real[0]),
            Kind::Complex => Values::Complex(&regs.complex[0]),
        }
    }
}

impl Regs {
    fn real_arg<'a>(&'a self, o: Operand, vars: &[Values<'a>]) -> Arg<'a, f64> {
        debug_assert_eq!(o.kind, Kind::Real);
        match o.src {
            Src::Num(v) => Arg::Scalar(v),
            Src::Var(i) => match vars[i] {
                Values::Real(v) => Arg::Slice(v),
                Values::Complex(_) => panic!("name {i} was given complex values for a real slot"),
            },
            Src::Reg(k) => Arg::Slice(&self.real[k]),
        }
    }

    fn complex_arg<'a>(&'a self, o: Operand, vars: &[Values<'a>]) -> Arg<'a, C64> {
        debug_assert_eq!(o.kind, Kind::Complex);
        match o.src {
            Src::Num(_) => unreachable!("a number is real"),
            Src::Var(i) => match vars[i] {
                Values::Complex(v) => Arg::Slice(v),
                Values::Real(_) => panic!("name {i} was given real values for a complex slot"),
            },
            Src::Reg(k) => Arg::Slice(&self.complex[k]),
        }
    }

    fn step(&mut self, step: Step, vars: &[Values]) {
        match step {
            Step::Load { a } => match a.kind {
                Kind::Real => {
                    let mut d = std::mem::take(&mut self.real[0]);
                    map1(&mut d, self.real_arg(a, vars), |x| x);
                    self.real[0] = d;
                }
                Kind::Complex => {
                    let mut d = std::mem::take(&mut self.complex[0]);
                    map1(&mut d, self.complex_arg(a, vars), |z| z);
                    self.complex[0] = d;
                }
            },
            Step::Un { op, a, dst, kind } => {
                // the register written is taken out while the loop runs,
                // so the operands are read from the rest
                let in_place = a.src == Src::Reg(dst) && a.kind == kind;
                match kind {
                    Kind::Real => {
                        let mut d = std::mem::take(&mut self.real[dst]);
                        // the operation is picked once, outside the loop, so
                        // the simple ones vectorize
                        macro_rules! un {
                            ($f:expr) => {
                                if in_place {
                                    d.iter_mut().for_each(|x| *x = $f(*x));
                                } else {
                                    map1(&mut d, self.real_arg(a, vars), $f);
                                }
                            };
                        }
                        if a.kind == Kind::Real {
                            match op {
                                Op::Neg => un!(|x: f64| -x),
                                Op::Fun(Func::Abs) => un!(f64::abs),
                                Op::Fun(Func::Floor) => un!(f64::floor),
                                Op::Fun(Func::Ceil) => un!(f64::ceil),
                                Op::Fun(Func::Re | Func::Conj) => un!(|x: f64| x),
                                Op::Fun(Func::Im) => un!(|_: f64| 0.0),
                                Op::Fun(f) => un!(|x: f64| f.real(x)),
                                _ => unreachable!("a unary step"),
                            }
                        } else {
                            let Op::Fun(g) = op else {
                                unreachable!("only a function takes a complex value to a real one")
                            };
                            map1(&mut d, self.complex_arg(a, vars), |z| g.complex_to_real(z));
                        }
                        self.real[dst] = d;
                    }
                    Kind::Complex => {
                        let mut d = std::mem::take(&mut self.complex[dst]);
                        let f = |z: C64| match op {
                            Op::Neg => -z,
                            Op::Fun(f) => f.complex(z),
                            _ => unreachable!("a unary step"),
                        };
                        if in_place {
                            d.iter_mut().for_each(|z| *z = f(*z));
                        } else {
                            map1(&mut d, self.complex_arg(a, vars), f);
                        }
                        self.complex[dst] = d;
                    }
                }
            }
            Step::Bin {
                bin,
                a,
                b,
                dst,
                kind,
            } => {
                let in_place = a.src == Src::Reg(dst) && a.kind == kind;
                match kind {
                    Kind::Real => {
                        let mut d = std::mem::take(&mut self.real[dst]);
                        let bv = self.real_arg(b, vars);
                        // each operation its own loop, as C's steps are
                        macro_rules! real {
                            ($f:expr) => {
                                if in_place {
                                    map2_in(&mut d, bv, $f)
                                } else {
                                    map2(&mut d, self.real_arg(a, vars), bv, $f)
                                }
                            };
                        }
                        match bin {
                            Bin::Add => real!(|x, y| x + y),
                            Bin::Sub => real!(|x, y| x - y),
                            Bin::Mul => real!(|x, y| x * y),
                            Bin::Div => real!(|x, y| x / y),
                            Bin::Pow => real!(|x: f64, y| x.powf(y)),
                        }
                        self.real[dst] = d;
                    }
                    Kind::Complex => {
                        let mut d = std::mem::take(&mut self.complex[dst]);
                        match (a.kind, b.kind) {
                            (Kind::Complex, Kind::Complex) => {
                                let bv = self.complex_arg(b, vars);
                                let f = |x, y| bin.complex(x, y);
                                if in_place {
                                    map2_in(&mut d, bv, f);
                                } else {
                                    map2(&mut d, self.complex_arg(a, vars), bv, f);
                                }
                            }
                            (Kind::Complex, Kind::Real) => {
                                let bv = self.real_arg(b, vars);
                                let f = |x, y| bin.complex_real(x, y);
                                if in_place {
                                    map2_in(&mut d, bv, f);
                                } else {
                                    map2(&mut d, self.complex_arg(a, vars), bv, f);
                                }
                            }
                            (Kind::Real, Kind::Complex) => {
                                let bv = self.complex_arg(b, vars);
                                map2(&mut d, self.real_arg(a, vars), bv, |x, y| {
                                    bin.real_complex(x, y)
                                });
                            }
                            (Kind::Real, Kind::Real) => unreachable!("two reals make a real"),
                        }
                        self.complex[dst] = d;
                    }
                }
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// `src` run once on the named real values (one sample each).
    fn real(src: &str, vals: &[(&str, f64)]) -> f64 {
        let e = Expr::parse(src).unwrap();
        let kinds = vec![Kind::Real; e.names().len()];
        let mut ev = Eval::new(e.program(&kinds).unwrap());
        let cols: Vec<Vec<f64>> = e
            .names()
            .iter()
            .map(|n| vec![vals.iter().find(|(k, _)| k == n).unwrap().1])
            .collect();
        let vars: Vec<Values> = cols.iter().map(|c| Values::Real(c)).collect();
        match ev.run(&vars, 1) {
            Values::Real(v) => v[0],
            Values::Complex(_) => panic!("a real formula gave complex values"),
        }
    }

    /// `src` run once with `z` complex and any other name real.
    fn cplx(src: &str, z: C64, vals: &[(&str, f64)]) -> Values<'static> {
        let e = Expr::parse(src).unwrap();
        let kinds: Vec<Kind> = e
            .names()
            .iter()
            .map(|n| if n == "z" { Kind::Complex } else { Kind::Real })
            .collect();
        let mut ev = Eval::new(e.program(&kinds).unwrap());
        let (zs, rs): (Vec<C64>, Vec<Vec<f64>>) = (
            vec![z],
            e.names()
                .iter()
                .map(|n| vec![vals.iter().find(|(k, _)| k == n).map_or(0.0, |v| v.1)])
                .collect(),
        );
        let vars: Vec<Values> = e
            .names()
            .iter()
            .zip(&rs)
            .map(|(n, r)| {
                if n == "z" {
                    Values::Complex(&zs)
                } else {
                    Values::Real(r)
                }
            })
            .collect();
        match ev.run(&vars, 1) {
            Values::Real(v) => Values::Real(Vec::leak(v.to_vec())),
            Values::Complex(v) => Values::Complex(Vec::leak(v.to_vec())),
        }
    }

    fn c(src: &str, z: C64) -> C64 {
        match cplx(src, z, &[]) {
            Values::Complex(v) => v[0],
            Values::Real(_) => panic!("{src} gave a real value"),
        }
    }

    fn r(src: &str, z: C64) -> f64 {
        match cplx(src, z, &[]) {
            Values::Real(v) => v[0],
            Values::Complex(_) => panic!("{src} gave a complex value"),
        }
    }

    #[test]
    fn the_grammar_is_cs() {
        assert_eq!(real("1+2*3", &[]), 7.0);
        assert_eq!(real("(1+2)*3", &[]), 9.0);
        assert_eq!(real("2^3^2", &[]), 512.0);
        assert_eq!(real("-2^2", &[]), -4.0);
        assert_eq!(real("2^-1", &[]), 0.5);
        assert_eq!(real("--3", &[]), 3.0);
        assert_eq!(real("+3", &[]), 3.0);
        assert_eq!(real("10-4-3", &[]), 3.0);
        assert_eq!(real("8/4/2", &[]), 1.0);
        assert_eq!(real(" 1.5e1 + .5 ", &[]), 15.5);
        assert_eq!(real("pi", &[]), std::f64::consts::PI);
        assert_eq!(real("sqrt(16)+abs(-2)+floor(1.5)+ceil(1.5)", &[]), 9.0);
        assert_eq!(real("x*y - x", &[("x", 3.0), ("y", 4.0)]), 9.0);
        assert!(real("sqrt(-1)", &[]).is_nan());
        assert_eq!(
            real("sin", &[("sin", 2.0)]),
            2.0,
            "a function's name alone is a name"
        );
    }

    #[test]
    fn names_are_slots_in_the_order_they_first_appear() {
        let e = Expr::parse("b + a*b + input + x1").unwrap();
        assert_eq!(e.names(), ["b", "a", "input", "x1"]);
    }

    #[test]
    fn a_bad_formula_is_refused_where_it_stopped() {
        let msg = |s: &str| Expr::parse(s).unwrap_err().message().to_string();
        assert_eq!(msg("1+"), "expected a value at 'end' in \"1+\"");
        assert_eq!(msg("(1+2"), "missing ')' at 'end' in \"(1+2\"");
        assert_eq!(msg("foo(1)"), "no such function at '(1)' in \"foo(1)\"");
        assert_eq!(msg("1 2"), "trailing text at '2' in \"1 2\"");
        assert_eq!(msg("2e"), "trailing text at 'e' in \"2e\"");
        assert_eq!(
            msg("a $ bcdefghijk"),
            "trailing text at '$ bcdefg' in \"a $ bcdefghijk\""
        );
        let deep = format!("{}1{}", "(".repeat(80), ")".repeat(80));
        assert!(msg(&deep).starts_with("nested deeper than the parser allows (64 levels)"));
        let signs = format!("{}1", "-".repeat(80));
        assert!(msg(&signs).starts_with("nested deeper"));
    }

    #[test]
    fn a_block_gives_each_samples_value_as_one_sample_alone_does() {
        let e = Expr::parse("a*b + 2*a - b/3 + sin(a)^2 - -b + x").unwrap();
        let mut ev = Eval::new(e.program(&[Kind::Real; 3]).unwrap());
        let a: Vec<f64> = (0..37).map(|i| f64::from(i) * 0.37 - 4.0).collect();
        let b: Vec<f64> = (0..37).map(|i| f64::from(i).cos() * 1e3).collect();
        let x: Vec<f64> = (0..37).map(|i| 1.0 / f64::from(i + 1)).collect();
        let got = match ev.run(&[Values::Real(&a), Values::Real(&b), Values::Real(&x)], 37) {
            Values::Real(v) => v.to_vec(),
            Values::Complex(_) => unreachable!(),
        };
        for i in 0..37 {
            let want = a[i] * b[i] + 2.0 * a[i] - b[i] / 3.0 + a[i].sin().powf(2.0) - -b[i] + x[i];
            assert_eq!(got[i].to_bits(), want.to_bits(), "sample {i}");
        }
    }

    #[test]
    fn a_lone_name_or_number_is_the_value() {
        assert_eq!(real("q", &[("q", -0.0)]).to_bits(), (-0.0f64).to_bits());
        assert_eq!(real("(3)", &[]), 3.0);
        assert_eq!(c("z", C64::new(1.0, -2.0)), C64::new(1.0, -2.0));
    }

    #[test]
    fn a_complex_operand_makes_the_value_complex() {
        let z = C64::new(3.0, 4.0);
        assert_eq!(c("z*2", z), C64::new(6.0, 8.0));
        assert_eq!(c("2*z", z), C64::new(6.0, 8.0));
        assert_eq!(c("z+1", z), C64::new(4.0, 4.0));
        assert_eq!(c("1-z", z), C64::new(-2.0, -4.0));
        assert_eq!(c("z*z", z), C64::new(-7.0, 24.0));
        assert_eq!(c("z/z", z), C64::new(1.0, 0.0));
        assert_eq!(c("25/z", z), C64::new(3.0, -4.0));
        assert_eq!(c("z/2", z), C64::new(1.5, 2.0));
        assert_eq!(c("-z", z), C64::new(-3.0, -4.0));
        assert_eq!(c("conj(z)", z), C64::new(3.0, -4.0));
        assert_eq!(r("abs(z)", z), 5.0);
        assert_eq!(r("re(z)", z), 3.0);
        assert_eq!(r("im(z)", z), 4.0);
        assert_eq!(r("arg(z)", z), 4f64.atan2(3.0));
        assert_eq!(r("abs(z)^2", z), 25.0);
        assert_eq!(r("re(z*conj(z))", z), 25.0);
    }

    #[test]
    fn a_real_times_a_complex_value_scales_both_parts_alone() {
        // the textbook product with a zero imaginary part makes inf*0 a NaN
        let z = C64::new(f64::INFINITY, 1.0);
        assert_eq!(c("z*2", z), C64::new(f64::INFINITY, 2.0));
        assert_eq!(c("z+x", C64::new(1.0, -0.0),), C64::new(1.0, -0.0));
    }

    #[test]
    fn smiths_quotient_does_not_overflow() {
        let big = C64::new(1e300, 1e300);
        let q = c("z/z", big);
        assert!((q.re - 1.0).abs() < 1e-15 && q.im.abs() < 1e-15, "{q}");
        let q = c("1/z", C64::new(0.0, 2.0));
        assert_eq!(q, C64::new(0.0, -0.5));
    }

    #[test]
    fn the_branches_are_principal() {
        let close = |a: C64, b: C64| (a - b).norm() < 1e-12;
        assert!(close(c("sqrt(z)", C64::new(-4.0, 0.0)), C64::new(0.0, 2.0)));
        assert!(close(
            c("sqrt(z)", C64::new(-4.0, -0.0)),
            C64::new(0.0, -2.0)
        ));
        assert!(close(
            c("log(z)", C64::new(-1.0, 0.0)),
            C64::new(0.0, std::f64::consts::PI)
        ));
        assert!(close(
            c("exp(z)", C64::new(0.0, std::f64::consts::PI)),
            C64::new(-1.0, 0.0)
        ));
        assert!(close(c("z^0.5", C64::new(-4.0, 0.0)), C64::new(0.0, 2.0)));
        assert!(close(c("z^2", C64::new(0.0, 1.0)), C64::new(-1.0, 0.0)));
        assert!(close(
            c("z^z", C64::new(0.0, 1.0)),
            C64::new((-std::f64::consts::FRAC_PI_2).exp(), 0.0)
        ));
        assert!(close(
            c("log10(z)", C64::new(-100.0, 0.0)),
            C64::new(2.0, std::f64::consts::PI / std::f64::consts::LN_10)
        ));
        assert_eq!(c("z^0", C64::new(0.0, 0.0)), C64::new(1.0, 0.0));
        assert_eq!(c("z^2", C64::new(0.0, 0.0)), C64::new(0.0, 0.0));
        assert_eq!(r("arg(x)", C64::new(0.0, 0.0)), 0.0);
        assert_eq!(real("arg(x)", &[("x", -2.0)]), std::f64::consts::PI);
        assert_eq!(real("im(x)", &[("x", -2.0)]), 0.0);
    }

    #[test]
    fn floor_and_ceil_are_refused_on_a_complex_value() {
        let e = Expr::parse("floor(z) + 1").unwrap();
        let msg = e
            .program(&[Kind::Complex])
            .unwrap_err()
            .message()
            .to_string();
        assert!(
            msg.starts_with("floor() takes a real value, and its argument is complex"),
            "{msg}"
        );
        assert!(
            Expr::parse("ceil(abs(z))")
                .unwrap()
                .program(&[Kind::Complex])
                .is_ok()
        );
    }

    #[test]
    fn the_value_is_real_where_the_formula_makes_it_real() {
        let kind = |s: &str| {
            let e = Expr::parse(s).unwrap();
            let kinds: Vec<Kind> = e
                .names()
                .iter()
                .map(|n| if n == "z" { Kind::Complex } else { Kind::Real })
                .collect();
            e.program(&kinds).unwrap().kind()
        };
        assert_eq!(kind("abs(z)"), Kind::Real);
        assert_eq!(kind("re(z)*x + im(z)"), Kind::Real);
        assert_eq!(kind("z*x"), Kind::Complex);
        assert_eq!(kind("x^2"), Kind::Real);
    }
}

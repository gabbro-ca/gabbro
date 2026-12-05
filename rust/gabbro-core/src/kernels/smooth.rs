// smooth: triangle smoothing along any set of axes.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/smooth/main.c (the sums are new: two running
// boxes in place of the C tool's direct sum over every lag).

use rayon::prelude::*;

use crate::{bail, Error, Real, Result};

/// Rows of one line a task runs its sums over. A task starts its sums
/// afresh (2m samples, m the reduced box of [`Boxes`]) at the top of its
/// range, so the ranges depend only on the line's length and the box, and
/// the result is the same however the array is laid out or how many
/// threads run it. A box longer than the mirrored line's period takes the
/// whole line, which it sums anyway.
fn rows_per_task(n: usize, r: usize) -> usize {
    let b = Boxes::new(n, r);
    if b.q > 0 { n } else { b.m.saturating_mul(4).max(1 << 12).min(n) }
}

/// Columns of a strided pass one task carries, at most, with a ring of m
/// rows of sums for each.
fn lanes(stride: usize, n: usize, r: usize) -> usize {
    stride.min(512).min(((1 << 15) / Boxes::new(n, r).m.max(1)).max(1))
}

/// A box of `r` samples on a mirrored line of `n`, which repeats every 2n:
/// `q` whole periods and a box of the `m` samples left over.
#[derive(Debug, Clone, Copy)]
struct Boxes {
    q: usize,
    m: usize,
}

impl Boxes {
    fn new(n: usize, r: usize) -> Boxes {
        let p = 2 * n;
        if r >= p { Boxes { q: r / p, m: r % p } } else { Boxes { q: 0, m: r } }
    }
}

/// Mirror an index into 0..n-1 about the half-sample outside each end
/// (-1 maps to 0, n maps to n-1); the mirrored line repeats with
/// period 2n, so any index lands in one step.
#[inline(always)]
fn reflect(i: isize, n: isize) -> usize {
    let p = 2 * n;
    let m = i.rem_euclid(p);
    (if m < n { m } else { p - 1 - m }) as usize
}

/// A running sum of finite values kept with its rounding error (Knuth's
/// two-sum), and how many NaNs, +infinities and -infinities it holds,
/// which never go into the sum (taking an infinity back out would leave a
/// NaN behind).
#[derive(Debug, Clone, Copy, Default)]
struct Acc {
    s: f64,
    c: f64,
    bad: [u32; 3],
}

impl Acc {
    #[inline(always)]
    fn add_finite(&mut self, x: f64) {
        let t = self.s + x;
        let z = t - self.s;
        self.c += (self.s - (t - z)) + (x - z);
        self.s = t;
    }

    /// Add `x / scale` (or count it), or take it away when `sign` is -1.
    #[inline(always)]
    fn push(&mut self, x: f64, scale: f64, sign: i32) {
        if x.is_finite() {
            self.add_finite(sign as f64 * (x / scale));
        } else {
            let k = if x.is_nan() { 0 } else if x > 0.0 { 1 } else { 2 };
            self.bad[k] = self.bad[k].wrapping_add_signed(sign);
        }
    }

    /// Add or take away another sum's value and counts.
    #[inline(always)]
    fn push_acc(&mut self, v: f64, bad: [u32; 3], sign: i32) {
        self.add_finite(sign as f64 * v);
        for (a, b) in self.bad.iter_mut().zip(bad) {
            *a = if sign > 0 { a.wrapping_add(b) } else { a.wrapping_sub(b) };
        }
    }

    fn value(&self) -> f64 {
        self.s + self.c
    }

    /// What a sum with these values and these non-finite ones comes to.
    fn total(&self) -> f64 {
        match self.bad {
            [0, 0, 0] => self.value(),
            [0, _, 0] => f64::INFINITY,
            [0, 0, _] => f64::NEG_INFINITY,
            _ => f64::NAN,
        }
    }
}

/// The sums of one task, reused from task to task.
#[derive(Default)]
struct Sums {
    s1: Vec<Acc>,
    s2: Vec<Acc>,
    period: Vec<Acc>,
    b: Vec<Acc>,
    ring: Vec<Acc>,
    out: Vec<f64>,
}

impl Sums {
    fn reset(&mut self, w: usize, m: usize) -> Result<()> {
        let oom = |_| Error::out_of_memory("out of memory for the running sums");
        for v in [&mut self.s1, &mut self.s2, &mut self.period, &mut self.b, &mut self.ring] {
            v.clear();
        }
        self.out.clear();
        self.ring.try_reserve(w * m).map_err(oom)?;
        self.ring.resize(w * m, Acc::default());
        for v in [&mut self.s1, &mut self.s2, &mut self.period, &mut self.b] {
            v.try_reserve(w).map_err(oom)?;
            v.resize(w, Acc::default());
        }
        self.out.try_reserve(w).map_err(oom)?;
        self.out.resize(w, 0.0);
        Ok(())
    }
}

/// Rows `i0..i1` of `w` side-by-side lines of length `n`, smoothed by a
/// triangle of half-width `r`: two boxes of length r, one after the other.
///
/// `B[j] = sum_{a=0}^{r-1} x[mirror(j+a-(r-1))]` and
/// `out[i] = sum_{c=0}^{r-1} B[i+c] / r^2`, which is the triangle
/// `sum_l (r-|l|)/r^2 x[mirror(i+l)]`. Each box is a running sum (add the
/// sample coming in, take away the one going out) carried with its
/// rounding error, so the cost is O(1) per sample whatever r is and a long
/// line does not drift. Every sample is divided by r on the way into each
/// box, so the sums stay the size of the samples.
///
/// The mirrored line repeats every 2n, so a box of r = q 2n + m samples is
/// q whole periods (sum P) and a box of m: `B = q P + B_m`, and
/// `out = (q P (r + m) + sum_{c<m} B_m[i+c]) / r^2`. Only the m-box runs,
/// so a box longer than the line costs no more than one as long as it.
///
/// A NaN or infinity is counted, not summed, so it reaches the 2r-1
/// outputs whose triangle holds it and no others. `row(k)` is the `w`
/// samples at line index k; `put(i, v)` takes output row i.
fn stream<'a, T: Real + 'a>(
    row: impl Fn(usize) -> &'a [T],
    n: usize,
    r: usize,
    (i0, i1): (usize, usize),
    sums: &mut Sums,
    mut put: impl FnMut(usize, &[f64]),
) {
    let ni = n as isize;
    let x = |j: isize| row(reflect(j, ni));
    let Boxes { q, m } = Boxes::new(n, r);
    let rf = r as f64;
    let Sums { s1, s2, period, b, ring, out } = sums;
    let w = b.len();
    // q whole periods: every sample twice per period, q (r + m) / r of
    // them in each output once both boxes have divided by r
    if q > 0 {
        for k in 0..n {
            for (p, &v) in period.iter_mut().zip(row(k)) {
                p.push(v.as_(), rf, 1);
                p.push(v.as_(), rf, 1);
            }
        }
        // (only whether a period holds a NaN or an infinity matters, so a
        // huge q can't wrap the counts)
        let times = q as f64 * ((r + m) as f64 / rf);
        for p in period.iter_mut() {
            let (v, bad) = (p.value() * times, p.bad.map(|b| u32::from(b > 0)));
            *p = Acc::default();
            p.push_acc(v, bad, 1);
        }
    }
    let emit = |out: &mut Vec<f64>, s2: &[Acc], period: &[Acc]| {
        for ((o, s), p) in out.iter_mut().zip(s2).zip(period) {
            let mut t = *s;
            t.push_acc(p.value(), p.bad, 1);
            *o = t.total();
        }
    };
    if m == 0 {
        // whole periods only: every output is the same
        emit(out, s2, period);
        for i in i0..i1 {
            put(i, out);
        }
        return;
    }
    let lag = m as isize - 1;
    for a in 0..m as isize {
        for (s, v) in s1.iter_mut().zip(x(i0 as isize + a - lag)) {
            s.push(v.as_(), rf, 1);
        }
    }
    for j in i0..i1 + m - 1 {
        let ji = j as isize;
        if j > i0 {
            // B[j] = B[j-1] + x[j] - x[j-m]
            for ((s, v), u) in s1.iter_mut().zip(x(ji)).zip(x(ji - m as isize)) {
                s.push(v.as_(), rf, 1);
                s.push(u.as_(), rf, -1);
            }
        }
        for (bv, s) in b.iter_mut().zip(s1.iter()) {
            *bv = Acc { s: s.value() / rf, c: 0.0, bad: s.bad };
        }
        let k = (j - i0) % m;
        let slot = &mut ring[k * w..(k + 1) * w];
        let full = j - i0 >= m;
        for ((s, bv), old) in s2.iter_mut().zip(b.iter()).zip(slot.iter_mut()) {
            if full {
                s.push_acc(old.s, old.bad, -1);
            }
            s.push_acc(bv.s, bv.bad, 1);
            *old = *bv;
        }
        if j - i0 + 1 >= m {
            emit(out, s2, period);
            put(j + 1 - m, out);
        }
    }
}

/// One pass of the triangle `r` along an axis of length `n` whose samples
/// are `stride` apart, `src` into `dst`.
fn pass<T: Real>(src: &[T], dst: &mut [T], stride: usize, n: usize, r: usize) -> Result<()> {
    let blk = stride * n;
    let rows = rows_per_task(n, r);
    let m = Boxes::new(n, r).m;
    if stride == 1 {
        // every task is a run of one line, contiguous in `dst`
        let tasks: Vec<(usize, usize, &mut [T])> = dst
            .chunks_mut(n)
            .enumerate()
            .flat_map(|(l, d)| d.chunks_mut(rows).enumerate().map(move |(q, d)| (l * n, q * rows, d)))
            .collect();
        return tasks.into_par_iter().try_for_each_init(Sums::default, |sums, (base, i0, d)| {
            sums.reset(1, m)?;
            let row = |k: usize| &src[base + k..base + k + 1];
            stream(row, n, r, (i0, i0 + d.len()), sums, |i, v| d[i - i0] = T::of_f64(v[0]));
            Ok(())
        });
    }
    // a strided axis: every task is a run of rows of a few columns, each
    // row its own slice of `dst`
    let w = lanes(stride, n, r);
    let mut tasks: Vec<(usize, usize, usize, Vec<&mut [T]>)> = Vec::new();
    for (bk, block) in dst.chunks_mut(blk).enumerate() {
        for (q, run) in block.chunks_mut(rows * stride).enumerate() {
            let first = tasks.len();
            for j0 in (0..stride).step_by(w) {
                tasks.push((bk * blk + j0, q * rows, run.len() / stride, Vec::new()));
            }
            for line in run.chunks_mut(stride) {
                for (t, cols) in line.chunks_mut(w).enumerate() {
                    tasks[first + t].3.push(cols);
                }
            }
        }
    }
    tasks.into_par_iter().try_for_each_init(Sums::default, |sums, (base, i0, len, mut out)| {
        let cols = out[0].len();
        sums.reset(cols, m)?;
        let row = |k: usize| &src[base + k * stride..base + k * stride + cols];
        stream(row, n, r, (i0, i0 + len), sums, |i, v| {
            for (o, &a) in out[i - i0].iter_mut().zip(v) {
                *o = T::of_f64(a);
            }
        });
        Ok(())
    })
}

/// Triangle smoothing of `data`, a contiguous array with axis 1 fastest with axis lengths `shape`, in place.
///
/// For each axis `k` whose `rect[k]` (r) is above 1, every line along
/// that axis becomes
///
/// `out[i] = sum_{l=-(r-1)}^{r-1} (r-|l|)/r^2 * in[mirror(i+l)]`
///
/// computed in f64 as two boxes of length r (see [`stream`]), O(1) per
/// sample whatever r is, and rounded to `T` once per sample per axis. The
/// edges mirror about the half-sample outside each end (-1 is 0, n is
/// n-1, periodic with period 2n), so a constant stays constant. Axes run
/// 1, 2, ... in turn, each on the previous result, and the whole sweep is
/// applied `repeat` times. The C tool `gb smooth` sums the 2r-1 lags
/// directly, so the two agree to rounding.
///
/// `rect` may be shorter than `shape` (missing axes are 1). Refused: an
/// empty array, a length that is not the product of `shape`, more
/// `rect` than axes, or a `rect` or `repeat` below 1.
pub fn smooth<T: Real>(data: &mut [T], shape: &[usize], rect: &[usize], repeat: usize) -> Result<()> {
    if rect.len() > shape.len() {
        bail!("axis {} outside the input's {}", rect.len(), shape.len());
    }
    for (k, &r) in rect.iter().enumerate() {
        if r < 1 {
            bail!("rect{}={r} must be positive", k + 1);
        }
    }
    if repeat < 1 {
        bail!("repeat={repeat} must be positive");
    }
    let total = shape.iter().try_fold(1usize, |a, &n| a.checked_mul(n));
    if total != Some(data.len()) {
        bail!("{} samples do not fill the shape {shape:?}", data.len());
    }
    if data.is_empty() {
        bail!("the input holds nothing to smooth");
    }
    if rect.iter().all(|&r| r == 1) {
        return Ok(());
    }

    let mut work: Vec<T> = Vec::new();
    if work.try_reserve_exact(data.len()).is_err() {
        return Err(Error::out_of_memory("out of memory for the working copy"));
    }
    work.resize(data.len(), T::zero());

    // each pass reads one buffer and writes the other
    let mut in_data = true;
    for _ in 0..repeat {
        for (k, &r) in rect.iter().enumerate() {
            if r == 1 {
                continue;
            }
            let n = shape[k];
            let stride: usize = shape[..k].iter().product();
            let (src, dst): (&[T], &mut [T]) = if in_data { (&*data, &mut work[..]) } else { (&work[..], &mut *data) };
            pass(src, dst, stride, n, r)?;
            in_data = !in_data;
        }
    }
    if !in_data {
        data.copy_from_slice(&work);
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn spike_becomes_triangle() {
        let mut d = vec![0.0f32, 0.0, 1.0, 0.0, 0.0];
        smooth(&mut d, &[5], &[2], 1).unwrap();
        assert_eq!(d, vec![0.0, 0.25, 0.5, 0.25, 0.0]);
    }

    #[test]
    fn double_is_the_same_sum_unrounded() {
        let a: Vec<f64> = (0..6 * 5).map(|k| ((k * 29) % 13) as f64 * 0.1 - 0.6).collect();
        let mut s: Vec<f32> = a.iter().map(|&v| v as f32).collect();
        let mut d = a.clone();
        smooth(&mut s, &[6, 5], &[3, 2], 2).unwrap();
        smooth(&mut d, &[6, 5], &[3, 2], 2).unwrap();
        for (x, y) in s.iter().zip(&d) {
            assert!((*x as f64 - y).abs() < 1e-6);
        }
        // a constant stays exactly constant in f64 too
        let mut c = vec![0.7f64; 30];
        smooth(&mut c, &[6, 5], &[4, 9], 1).unwrap();
        assert!(c.iter().all(|&v| (v - 0.7).abs() < 1e-15));
    }

    #[test]
    fn constant_stays_constant_and_axes_agree() {
        let mut c = vec![3.0f32; 4 * 3 * 2];
        smooth(&mut c, &[4, 3, 2], &[3, 5, 2], 2).unwrap();
        assert!(c.iter().all(|&v| v == 3.0));

        // smoothing axis 2 of a 2-D array is smoothing axis 1 of its transpose
        let (n1, n2) = (3, 7);
        let a: Vec<f32> = (0..n1 * n2).map(|k| ((k * 37) % 11) as f32 - 5.0).collect();
        let mut t: Vec<f32> = (0..n1 * n2).map(|k| a[(k % n2) * n1 + k / n2]).collect();
        let mut b = a.clone();
        smooth(&mut b, &[n1, n2], &[1, 4], 3).unwrap();
        smooth(&mut t, &[n2, n1], &[4], 3).unwrap();
        for (k, x) in t.iter().enumerate() {
            assert_eq!(b[(k % n2) * n1 + k / n2].to_bits(), x.to_bits());
        }
    }

    /// The triangle straight from its definition: every lag, mirrored edges.
    fn brute(x: &[f64], shape: &[usize], rect: &[usize]) -> Vec<f64> {
        let mut cur = x.to_vec();
        for (k, &r) in rect.iter().enumerate() {
            let n = shape[k];
            let stride: usize = shape[..k].iter().product();
            let rr = r as isize;
            let mut out = vec![0.0; cur.len()];
            for (p, o) in out.iter_mut().enumerate() {
                let (i, base) = ((p / stride) % n, p - ((p / stride) % n) * stride);
                *o = (1 - rr..rr)
                    .map(|l| (rr - l.abs()) as f64 / (r * r) as f64 * cur[base + reflect(i as isize + l, n as isize) * stride])
                    .sum();
            }
            cur = out;
        }
        cur
    }

    #[test]
    fn matches_the_triangle_on_every_axis_and_any_rect() {
        let shape = [7, 5, 4];
        let x: Vec<f64> = (0..140).map(|k| ((k * 7919) % 101) as f64 / 7.0 - 6.0).collect();
        for rect in [vec![3], vec![1, 4], vec![2, 1, 3], vec![9, 12, 1], vec![1, 1, 6]] {
            let mut d = x.clone();
            smooth(&mut d, &shape, &rect, 1).unwrap();
            for (a, b) in d.iter().zip(brute(&x, &shape, &rect)) {
                assert!((a - b).abs() < 1e-13, "rect {rect:?}: {a} vs {b}");
            }
        }
    }

    #[test]
    fn a_long_line_does_not_drift() {
        // a big offset under small wiggles, along a line much longer than
        // the box: the running sums must not lose the wiggles
        let n = 200_000;
        let x: Vec<f64> = (0..n).map(|k| 1e6 + ((k * 7919) % 1009) as f64 * 1e-3).collect();
        let mut d = x.clone();
        smooth(&mut d, &[n], &[37], 1).unwrap();
        let want = brute(&x[n - 400..], &[400], &[37]);
        for (a, b) in d[n - 300..n - 100].iter().zip(&want[100..300]) {
            assert!((a - b).abs() < 1e-9, "{a} vs {b}");
        }
        // across the seam where one task's run ends and the next begins
        let seam = rows_per_task(n, 37);
        let want = brute(&x[seam - 200..seam + 200], &[400], &[37]);
        for (a, b) in d[seam - 100..seam + 100].iter().zip(&want[100..300]) {
            assert!((a - b).abs() < 1e-9, "{a} vs {b}");
        }
    }

    #[test]
    fn many_columns_split_across_tasks() {
        // more columns than one task carries, and a box wide enough to
        // narrow the tasks further
        for (shape, rect) in [([600, 9], [1, 4]), ([70, 400], [1, 700])] {
            let x: Vec<f64> = (0..shape[0] * shape[1]).map(|k| ((k * 7919) % 101) as f64 - 50.0).collect();
            assert!(lanes(shape[0], shape[1], rect[1]) < shape[0]);
            let mut d = x.clone();
            smooth(&mut d, &shape, &rect, 1).unwrap();
            for (a, b) in d.iter().zip(brute(&x, &shape, &rect)) {
                assert!((a - b).abs() < 1e-11, "{shape:?} {rect:?}: {a} vs {b}");
            }
        }
    }

    #[test]
    fn a_bad_sample_stays_inside_its_triangle() {
        // a NaN or an infinity reaches the 2r-1 samples around it, as the
        // direct sum has it, and no further along the running sums
        for (bad, at, want) in [(f64::NAN, 10, f64::NAN), (f64::INFINITY, 10, f64::INFINITY), (f64::NEG_INFINITY, 500, f64::NEG_INFINITY)] {
            for (shape, rect) in [(vec![1000], vec![3]), (vec![4, 1000], vec![1, 3])] {
                let lanes = if shape.len() == 1 { 1 } else { shape[0] };
                let mut x = vec![1.0f64; shape.iter().product()];
                x[at * lanes] = bad;
                let want_all = brute(&x, &shape, &rect);
                let mut d = x.clone();
                smooth(&mut d, &shape, &rect, 1).unwrap();
                for (k, (a, b)) in d.iter().zip(&want_all).enumerate() {
                    let same = (a.is_nan() && b.is_nan()) || a == b || (a - b).abs() < 1e-12;
                    assert!(same, "{bad} {shape:?} sample {k}: {a} vs {b}");
                }
                assert_eq!(d.iter().filter(|v| !v.is_finite()).count(), 5, "{bad} {shape:?}");
                assert!(d[at * lanes].is_nan() == want.is_nan());
            }
        }
        // +inf and -inf in one triangle make a NaN, as the sum does
        let mut x = vec![0.0f64; 20];
        (x[5], x[6]) = (f64::INFINITY, f64::NEG_INFINITY);
        smooth(&mut x, &[20], &[2], 1).unwrap();
        assert!(x[5].is_nan() && x[4] == f64::INFINITY && x[7] == f64::NEG_INFINITY);
    }

    #[test]
    fn a_box_longer_than_the_line_is_whole_periods_and_the_rest() {
        // r = q 2n + m with m = 0 and m > 0, on axis 1 and a strided axis
        for (shape, rect) in [(vec![7], vec![30]), (vec![7], vec![28]), (vec![3, 5], vec![1, 9000]), (vec![4, 6], vec![13, 25])] {
            let x: Vec<f64> = (0..shape.iter().product()).map(|k| ((k * 7919) % 101) as f64 - 50.0).collect();
            let mut d = x.clone();
            smooth(&mut d, &shape, &rect, 1).unwrap();
            for (a, b) in d.iter().zip(brute(&x, &shape, &rect)) {
                assert!((a - b).abs() < 1e-11, "{shape:?} {rect:?}: {a} vs {b}");
            }
        }
    }

    #[test]
    fn huge_samples_do_not_overflow_the_sums() {
        let mut x = vec![1e306f64; 100];
        smooth(&mut x, &[100], &[50], 1).unwrap();
        assert!(x.iter().all(|&v| (v / 1e306 - 1.0).abs() < 1e-12), "{}", x[0]);
        let mut y = vec![2.0f32; 3];
        smooth(&mut y, &[3], &[1 << 33], 1).unwrap();
        assert!(y.iter().all(|&v| (v - 2.0).abs() < 1e-5), "{y:?}");
    }

    #[test]
    fn mirror_and_refusals() {
        assert_eq!(reflect(-1, 3), 0);
        assert_eq!(reflect(3, 3), 2);
        assert_eq!(reflect(-7, 3), 0);
        let mut d = vec![1.0f32; 4];
        assert!(smooth(&mut d, &[4], &[0], 1).is_err());
        assert!(smooth(&mut d, &[4], &[2], 0).is_err());
        assert!(smooth(&mut d, &[4], &[2, 2], 1).is_err());
        assert!(smooth(&mut d, &[5], &[2], 1).is_err());
        assert!(smooth::<f32>(&mut [], &[0], &[2], 1).is_err());
    }
}

// segment: every trace of axis 1 cut into segments of a length starting
// every hop samples, the segments a new axis 2.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/segment/main.c.

use std::num::NonZeroUsize;

use crate::axis::snap;
use crate::meta::numbered;
use crate::{Axis, Meta, Result, bail};

/// A cut of axis 1: `len` samples a segment, one starting every `hop`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Segment {
    pub len: NonZeroUsize,
    pub hop: NonZeroUsize,
}

impl Segment {
    /// The segments that fit whole in `n1` samples, or the refusal of a
    /// segment longer than the axis.
    pub fn count(&self, n1: usize) -> Result<usize> {
        let (len, hop) = (self.len.get(), self.hop.get());
        if len > n1 {
            bail!("--len={len} is more than the {n1} samples of axis 1");
        }
        Ok((n1 - len) / hop + 1)
    }

    /// The header of the cut: axis 1 the segment's own time from zero,
    /// axis 2 the segment starts (o1, every hop d1, labelled Window, in
    /// axis 1's unit), the axes above moved up by one. epoch<k> moves to
    /// epoch<k+1> with its axis, after the other keys, so axis 1 carries
    /// none; a key that only starts with epoch is kept as it is.
    pub fn meta(&self, m: &Meta) -> Result<Meta> {
        let ax1 = m.axes.first().cloned().unwrap_or_default();
        let nseg = self.count(ax1.n)?;
        let mut out = m.clone();
        let win = Axis {
            n: nseg,
            d: snap(self.hop.get() as f64 * ax1.d),
            o: ax1.o,
            label: Some("Window".into()),
            unit: ax1.unit.clone(),
        };
        let own = Axis {
            n: self.len.get(),
            o: 0.0,
            ..ax1
        };
        out.axes = [own, win]
            .into_iter()
            .chain(m.axes.iter().skip(1).cloned())
            .collect();
        let (epochs, mut keys): (Vec<_>, Vec<_>) = out
            .keys
            .drain(..)
            .partition(|kv| kv.key.starts_with("epoch"));
        for mut kv in epochs {
            // every numbered epoch moves up one, as its axis does, so one
            // that names no axis of the input names none of the output
            // either and no two take one name
            if let Some(i) = numbered(&kv.key, "epoch").and_then(|i| i.checked_add(1)) {
                kv.key = format!("epoch{i}");
            }
            keys.push(kv);
        }
        out.keys = keys;
        Ok(out)
    }

    /// The segments of one trace `tr`, `unit` (at least 1) elements of `T`
    /// a sample: as many as fit whole, [`count`](Segment::count) of them
    /// for a trace of n1 samples.
    pub fn pieces<'a, T>(&self, tr: &'a [T], unit: usize) -> impl Iterator<Item = &'a [T]> {
        tr.windows(self.len.get() * unit)
            .step_by(self.hop.get() * unit)
    }

    /// The segments of whole traces of `n1` samples, `unit` elements of
    /// `T` a sample, trace after trace.
    pub fn apply<T: Copy>(&self, v: &[T], n1: usize, unit: usize) -> Vec<T> {
        let len = self.len.get() * unit;
        let nseg = self.count(n1).unwrap_or(0);
        let mut out = Vec::with_capacity(v.len().checked_div(n1 * unit).unwrap_or(0) * nseg * len);
        for tr in v.chunks_exact((n1 * unit).max(1)) {
            self.pieces(tr, unit).for_each(|s| out.extend_from_slice(s));
        }
        out
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::Kv;

    fn seg(len: usize, hop: usize) -> Segment {
        Segment {
            len: NonZeroUsize::new(len).unwrap(),
            hop: NonZeroUsize::new(hop).unwrap(),
        }
    }

    #[test]
    fn segments_overlap_and_a_short_tail_is_dropped() {
        let v: Vec<i32> = (0..7).chain(10..17).collect();
        assert_eq!(
            seg(3, 2).apply(&v, 7, 1),
            [
                0, 1, 2, 2, 3, 4, 4, 5, 6, 10, 11, 12, 12, 13, 14, 14, 15, 16
            ]
        );
        assert_eq!(seg(4, 4).apply(&v, 7, 1), [0, 1, 2, 3, 10, 11, 12, 13]);
        assert!(seg(8, 1).count(7).is_err());
    }

    #[test]
    fn the_header_puts_the_starts_on_axis_2_and_moves_the_epochs() {
        let m = Meta {
            axes: vec![
                Axis {
                    label: Some("Time".into()),
                    unit: Some("s".into()),
                    ..Axis::new(10, 0.1, -1.0)
                },
                Axis::new(3, 2.0, 5.0),
            ],
            keys: vec![
                Kv::new("epoch1", "t1"),
                Kv::new("x", "1"),
                Kv::new("epoch2", "t2"),
                Kv::new("epochal", "k"),
            ],
            ..Meta::default()
        };
        let out = seg(4, 2).meta(&m).unwrap();
        let a: Vec<_> = out
            .axes
            .iter()
            .map(|a| (a.n, a.d, a.o, a.label.clone()))
            .collect();
        assert_eq!(
            a,
            [
                (4, 0.1, 0.0, Some("Time".into())),
                (4, 0.2, -1.0, Some("Window".into())),
                (3, 2.0, 5.0, None)
            ]
        );
        assert_eq!(out.axes[1].unit.as_deref(), Some("s"));
        let keys: Vec<_> = out.keys.iter().map(|kv| kv.key.as_str()).collect();
        assert_eq!(keys, ["x", "epoch2", "epoch3", "epochal"]);
        // an epoch naming no axis of the input (a stale epoch3 here) moves
        // past the output's axes too, never onto the name epoch2 takes
        let stale = Meta {
            keys: vec![
                Kv::new("epoch2", "t2"),
                Kv::new("epoch3", "old"),
                Kv::new(format!("epoch{}", usize::MAX), "z"),
            ],
            ..m
        };
        let out = seg(4, 2).meta(&stale).unwrap();
        let keys: Vec<_> = out
            .keys
            .iter()
            .map(|kv| format!("{}={}", kv.key, kv.val))
            .collect();
        assert_eq!(
            keys,
            [
                "epoch3=t2",
                "epoch4=old",
                format!("epoch{}=z", usize::MAX).as_str()
            ]
        );
    }
}

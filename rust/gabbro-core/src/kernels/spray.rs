// spray: replicate a hypercube along a new axis.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/spray/main.c.

use crate::axis::Axis;
use crate::kernels::pad::move_rows;
use crate::{MAX_AXES, Meta, Result, bail};

/// The new axis and where it goes (1-based): the axes from `axis` up
/// move up by one.
#[derive(Debug, Clone, PartialEq)]
pub struct Spray {
    pub axis: usize,
    pub new: Axis,
}

impl Spray {
    /// Refuses a place outside 1 to one past the input's last axis, and
    /// an input that already has the most axes a cube may have.
    pub fn check(&self, m: &Meta) -> Result<()> {
        if m.axes.len() >= MAX_AXES {
            bail!(
                "the input has {} axes, the most a cube may have, so there is no room for another",
                m.axes.len()
            );
        }
        let top = m.axes.len() + 1;
        if self.axis < 1 || self.axis > top {
            bail!("--axis={} outside 1..{top}", self.axis);
        }
        Ok(())
    }

    /// Whether the spray drops the names of a header table's rows: along
    /// axis 1 they move to axis 2, each repeated, and name nothing.
    pub fn drops_rows(&self, m: &Meta) -> bool {
        self.axis == 1 && m.has_row_names()
    }

    /// The output's header: the new axis in its place, and the keys bound
    /// to an axis by number moved with the axes above it (issue #367).
    /// One past the input's last axis moves up too, so it names no axis
    /// of the output either, never the new one or the name the last
    /// axis's key takes.
    pub fn meta(&self, m: &Meta) -> Meta {
        let mut out = m.clone();
        let to: Vec<usize> = (1..=MAX_AXES)
            .map(|ax| if ax < self.axis { ax } else { ax + 1 })
            .collect();
        out.move_axis_keys(&to);
        if self.axis == 1 {
            move_rows(&mut out, |_| None);
        }
        out.axes.insert(self.axis - 1, self.new.clone());
        out
    }

    /// Samples below the new axis, which are copied whole `n` times.
    pub fn group(&self, m: &Meta) -> usize {
        m.axes.iter().take(self.axis - 1).map(|a| a.n).product()
    }
}

/// Each run of `per` elements (of `unit` values each) of `v` written
/// `n` times in a row; a short run at the end is left out.
pub fn repeat_groups<T: Copy>(v: &[T], unit: usize, per: usize, n: usize) -> Vec<T> {
    let w = per * unit;
    if w == 0 {
        return Vec::new();
    }
    let mut out = Vec::with_capacity(v.len() / w * w * n);
    for g in v.chunks_exact(w) {
        for _ in 0..n {
            out.extend_from_slice(g);
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::Kv;

    fn spray(axis: usize, n: usize) -> Spray {
        Spray {
            axis,
            new: Axis::new(n, 1.0, 0.0),
        }
    }

    #[test]
    fn any_axis_a_cube_may_have_is_a_place() {
        assert!(spray(10, 2).check(&Meta::of_shape(&[2; 9])).is_ok());
        let full = Meta::of_shape(&[1; MAX_AXES]);
        for axis in [1, MAX_AXES, MAX_AXES + 1] {
            assert!(
                spray(axis, 2)
                    .check(&full)
                    .is_err_and(|e| e.to_string().contains("no room"))
            );
        }
    }

    #[test]
    fn groups_repeat_in_order() {
        assert_eq!(
            repeat_groups(&[1, 2, 3, 4], 1, 2, 2),
            [1, 2, 1, 2, 3, 4, 3, 4]
        );
        assert_eq!(
            repeat_groups(&[1u8, 2, 3, 4], 2, 1, 3),
            [1, 2, 1, 2, 1, 2, 3, 4, 3, 4, 3, 4]
        );
        assert_eq!(repeat_groups(&[1, 2, 3], 1, 2, 2), [1, 2, 1, 2]);
    }

    #[test]
    fn the_axes_above_move_up_with_their_keys() {
        let mut m = Meta::of_shape(&[6, 4]);
        m.keys = vec![
            Kv::new("epoch1", "t"),
            Kv::new("key1", "a"),
            Kv::new("keyword", "w"),
            Kv::new("x", "1"),
        ];
        let out = spray(1, 3).meta(&m);
        assert_eq!(out.counts(), [3, 6, 4]);
        let keys: Vec<_> = out
            .keys
            .iter()
            .map(|kv| format!("{}={}", kv.key, kv.val))
            .collect();
        assert_eq!(keys, ["epoch2=t", "x=1", "keyword=w"]);
        let out = spray(3, 2).meta(&m);
        assert_eq!(out.counts(), [6, 4, 2]);
        assert_eq!(out.keys, m.keys);
        assert_eq!(spray(3, 2).group(&m), 24);
    }

    #[test]
    fn a_key_past_the_last_axis_moves_up_and_takes_no_name_in_use() {
        let mut m = Meta::of_shape(&[6, 4]);
        let keys = [
            ("epoch2", "t2"),
            ("epoch3", "old"),
            ("coord3", "c.rsf"),
            ("coord_z", "z.rsf"),
            ("coord_z_axis", "3"),
            ("epoch9", "nine"),
        ];
        m.keys = keys.iter().map(|(k, v)| Kv::new(*k, *v)).collect();
        let listed = |out: &Meta| {
            out.keys
                .iter()
                .map(|kv| format!("{}={}", kv.key, kv.val))
                .collect::<Vec<_>>()
        };
        // epoch2 moves to 3, so the stale epoch3 moves past it to 4
        let out = spray(2, 5).meta(&m);
        assert_eq!(
            listed(&out),
            [
                "epoch3=t2",
                "epoch4=old",
                "coord4=c.rsf",
                "coord_z=z.rsf",
                "coord_z_axis=4",
                "epoch10=nine"
            ]
        );
        // a new last axis is never named by a key that named none before
        let out = spray(3, 5).meta(&m);
        assert_eq!(
            listed(&out),
            [
                "epoch2=t2",
                "epoch4=old",
                "coord4=c.rsf",
                "coord_z=z.rsf",
                "coord_z_axis=4",
                "epoch10=nine"
            ]
        );
    }

    #[test]
    fn a_place_past_one_beyond_the_last_axis_is_refused() {
        let m = Meta::of_shape(&[6, 4]);
        assert!(spray(3, 2).check(&m).is_ok());
        assert_eq!(
            spray(4, 2).check(&m).unwrap_err().to_string(),
            "--axis=4 outside 1..3"
        );
        assert!(spray(0, 2).check(&m).is_err());
    }
}

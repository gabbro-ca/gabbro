// the lanes of the fixed-order sums, chosen when the core is built.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

//! `GABBRO_SUM_LANES` sets the number of running sums a hot dot product
//! keeps (16 when unset or empty), for a build tuned to its own cluster (an
//! AVX-512 machine may want 32). The lanes are part of the result, so a
//! build with another count writes other last bits, and says so: its
//! version gains `+lanes<n>`, which `--version`, every history line and
//! the python module's `__version__` carry.

use std::{env, fs, path::Path};

const DEFAULT: usize = 16;

fn main() {
    println!("cargo:rerun-if-changed=build.rs");
    println!("cargo:rerun-if-env-changed=GABBRO_SUM_LANES");
    let lanes = match env::var("GABBRO_SUM_LANES") {
        Ok(v) if v.trim().is_empty() => DEFAULT,
        Ok(v) => match v.trim().parse::<usize>() {
            Ok(n) if n.is_power_of_two() && n <= 64 => n,
            _ => panic!("GABBRO_SUM_LANES={v}: the lanes are a power of two from 1 to 64"),
        },
        Err(env::VarError::NotPresent) => DEFAULT,
        Err(e) => panic!("GABBRO_SUM_LANES: {e}"),
    };
    let out = Path::new(&env::var("OUT_DIR").expect("cargo sets OUT_DIR")).join("lanes.rs");
    fs::write(
        out,
        format!("pub const LANES: usize = {lanes};\npub const DEFAULT_LANES: usize = {DEFAULT};\n"),
    )
    .expect("write lanes.rs");
    let version = env::var("CARGO_PKG_VERSION").expect("cargo sets CARGO_PKG_VERSION");
    let version = if lanes == DEFAULT {
        version
    } else {
        format!("{version}+lanes{lanes}")
    };
    println!("cargo:rustc-env=GABBRO_VERSION={version}");
}

// the memory a tool may hold: the tightest of the node, cgroup and SLURM
// limits, as the C tools reckon it, on every platform.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of gbcli_mem_budget in src/cli/gbutil.c (ADR 0045); the
// machine's figures come from the sysinfo crate, and gigabytes() follows
// fmt_gb in tools/smooth/main.c.

use sysinfo::{
    MemoryRefreshKind, ProcessRefreshKind, ProcessesToUpdate, RefreshKind, System, get_current_pid,
};

/// 70 percent of the tightest known limit, never under 64 MiB; 8 GiB when
/// no limit is known.
pub fn default_budget() -> u64 {
    let lim = [physical_limit(), cgroup_limit(), slurm_limit()]
        .into_iter()
        .flatten()
        .min()
        .unwrap_or(8 << 30);
    ((lim as f64 * 0.7) as u64).max(64 << 20)
}

/// `bytes` in gigabytes (2^30) for a message: three significant figures,
/// at least two decimals and no exponent, rounded up when `up` (a need)
/// and down otherwise (a budget), so a need past its budget never reads
/// as the same figure (as gbcli writes them, review U14).
pub fn gigabytes(bytes: f64, up: bool) -> String {
    let gb = bytes / (1u64 << 30) as f64;
    let (mut p, mut dec) = (100.0, 2usize);
    while dec > 0 && gb * p >= 1000.0 {
        p /= 10.0;
        dec -= 1;
    }
    while dec < 12 && gb > 0.0 && gb * p < 100.0 {
        p *= 10.0;
        dec += 1;
    }
    let mut v = (gb * p).trunc();
    if up && v < gb * p {
        v += 1.0;
    }
    format!("{:.*}", dec, v / p)
}

/// The machine's memory, read for RAM alone (Linux, macOS, Windows, the
/// BSDs).
fn ram() -> Option<System> {
    System::new_with_specifics(
        RefreshKind::nothing().with_memory(MemoryRefreshKind::nothing().with_ram()),
    )
    .ok()
}

/// Physical memory of the node.
pub fn physical_limit() -> Option<u64> {
    ram().map(|s| s.total_memory()).filter(|&t| t > 0)
}

/// Memory the node has free for new allocations right now. The budget
/// does not use it: it changes from moment to moment, and the budget is
/// meant to be the same for every run on a node.
pub fn available_memory() -> Option<u64> {
    ram().map(|s| s.available_memory()).filter(|&t| t > 0)
}

/// The memory limit of this process's cgroup: the tightest of its group
/// and every ancestor, v1 or v2, wherever the hierarchy is mounted (Linux;
/// elsewhere there is none).
pub fn cgroup_limit() -> Option<u64> {
    let pid = get_current_pid().ok()?;
    let mut s = System::new_with_specifics(RefreshKind::nothing()).ok()?;
    s.refresh_processes_specifics(
        ProcessesToUpdate::Some(&[pid]),
        false,
        ProcessRefreshKind::nothing(),
    );
    s.process(pid)?
        .cgroup_limits()
        .map(|c| c.total_memory)
        .filter(|&t| t > 0)
}

/// The SLURM allocation, from the job environment: megabytes, or a
/// number with a K, M, G or T suffix as SLURM writes them.
pub fn slurm_limit() -> Option<u64> {
    let env = |k: &str| std::env::var(k).ok().filter(|s| !s.is_empty());
    let mb = match env("SLURM_MEM_PER_NODE") {
        Some(n) => megabytes(&n)?,
        None => {
            megabytes(&env("SLURM_MEM_PER_CPU")?)?
                * env("SLURM_CPUS_ON_NODE")?.trim().parse::<f64>().ok()?
        }
    };
    (mb > 0.0).then_some((mb * 1048576.0) as u64)
}

/// A SLURM memory size in megabytes: a number, in megabytes unless it
/// ends in K, M, G or T (any case); anything else is not a size.
fn megabytes(s: &str) -> Option<f64> {
    let s = s.trim();
    let (num, scale) = match s.char_indices().last()? {
        (i, c) if c.is_ascii_alphabetic() => {
            let scale = match c.to_ascii_uppercase() {
                'K' => 1.0 / 1024.0,
                'M' => 1.0,
                'G' => 1024.0,
                'T' => 1024.0 * 1024.0,
                _ => return None,
            };
            (&s[..i], scale)
        }
        _ => (s, 1.0),
    };
    num.parse::<f64>().ok().map(|v| v * scale)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn gigabytes_read_without_an_exponent() {
        let gib = (1u64 << 30) as f64;
        // the reference suite's pair: 108 kB and its scratch, a 9.4e-5 GB budget
        assert_eq!(gigabytes(1.32e-4 * gib - 100.0, true), "0.000132");
        assert_eq!(gigabytes((9.4e-5 * gib).floor(), false), "0.0000939");
        assert_eq!(gigabytes(1.5 * gib, false), "1.50");
        assert_eq!(gigabytes(12.34 * gib, true), "12.4");
        assert_eq!(gigabytes(1234.5 * gib, true), "1235");
        assert_eq!(gigabytes(0.0, true), "0.00");
    }

    #[test]
    fn slurm_sizes() {
        assert_eq!(megabytes("4096"), Some(4096.0));
        assert_eq!(megabytes("4G"), Some(4096.0));
        assert_eq!(megabytes("4g"), Some(4096.0));
        assert_eq!(megabytes("512K"), Some(0.5));
        assert_eq!(megabytes("2T"), Some(2.0 * 1024.0 * 1024.0));
        assert_eq!(megabytes("1X"), None);
        assert_eq!(megabytes(""), None);
    }

    #[test]
    fn the_budget_is_bounded_by_what_the_machine_has() {
        let phys = physical_limit().expect("every supported platform reports its memory");
        let b = default_budget();
        assert!(b >= 64 << 20);
        assert!(b <= phys, "budget {b} past the node's {phys}");
        assert!(available_memory().is_some_and(|a| a <= phys));
    }
}

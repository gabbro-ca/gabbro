// the memory a tool may hold: the tightest of the node, cgroup and SLURM
// limits, as the C tools reckon it.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of gbcli_mem_budget in src/cli/gbutil.c (ADR 0045).

/// 70 percent of the tightest known limit, never under 64 MiB; 8 GiB when
/// no limit is known.
pub fn default_budget() -> u64 {
    let lim = [physical_limit(), cgroup_limit(), slurm_limit()].into_iter().flatten().min().unwrap_or(8 << 30);
    ((lim as f64 * 0.7) as u64).max(64 << 20)
}

/// Physical memory of the node (unix; elsewhere unknown, and the 8 GiB
/// default applies).
#[cfg(not(unix))]
pub fn physical_limit() -> Option<u64> {
    None
}

/// Physical memory of the node.
#[cfg(unix)]
pub fn physical_limit() -> Option<u64> {
    // SAFETY: sysconf only reads system configuration.
    let (pages, size) = unsafe { (libc::sysconf(libc::_SC_PHYS_PAGES), libc::sysconf(libc::_SC_PAGESIZE)) };
    (pages > 0 && size > 0).then(|| pages as u64 * size as u64)
}

/// The memory limit of this process's cgroup or the nearest ancestor
/// that sets one (v2 memory.max, else v1 memory.limit_in_bytes).
pub fn cgroup_limit() -> Option<u64> {
    let text = std::fs::read_to_string("/proc/self/cgroup").ok()?;
    let (mut group, mut v2) = (None, false);
    for line in text.lines() {
        if let Some(g) = line.strip_prefix("0::") {
            group = Some(g.to_string());
            v2 = true;
            break;
        }
        if let Some(p) = line.find(":memory:").or_else(|| line.find(",memory:")) {
            group = line[p + 1..].split_once(':').map(|(_, g)| g.to_string());
            break;
        }
    }
    let mut group = group?;
    loop {
        let path = if v2 {
            format!("/sys/fs/cgroup{group}/memory.max")
        } else {
            format!("/sys/fs/cgroup/memory{group}/memory.limit_in_bytes")
        };
        if let Some(v) = std::fs::read_to_string(path).ok().and_then(|s| s.trim().parse::<u64>().ok()) {
            if v > 0 && v < (1 << 60) {
                return Some(v);
            }
        }
        match group.rfind('/') {
            Some(i) if !group.is_empty() && group != "/" => group.truncate(i),
            _ => return None,
        }
    }
}

/// The SLURM allocation, from the job environment.
pub fn slurm_limit() -> Option<u64> {
    let env = |k: &str| std::env::var(k).ok().filter(|s| !s.is_empty());
    let num = |s: String| s.trim().trim_end_matches(|c: char| c.is_ascii_alphabetic()).parse::<f64>().ok();
    let mb = match env("SLURM_MEM_PER_NODE") {
        Some(n) => num(n)?,
        None => num(env("SLURM_MEM_PER_CPU")?)? * num(env("SLURM_CPUS_ON_NODE")?)?,
    };
    (mb > 0.0).then_some((mb * 1048576.0) as u64)
}

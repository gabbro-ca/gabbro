// the memory a tool may hold: the tightest of the node, cgroup and SLURM
// limits, as the C tools reckon it, on every platform.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of gbcli_mem_budget in src/cli/gbutil.c (ADR 0045); the
// machine's figures come from the sysinfo crate.

use sysinfo::{get_current_pid, MemoryRefreshKind, ProcessRefreshKind, ProcessesToUpdate, RefreshKind, System};

/// 70 percent of the tightest known limit, never under 64 MiB; 8 GiB when
/// no limit is known.
pub fn default_budget() -> u64 {
    let lim = [physical_limit(), cgroup_limit(), slurm_limit()].into_iter().flatten().min().unwrap_or(8 << 30);
    ((lim as f64 * 0.7) as u64).max(64 << 20)
}

/// The machine's memory, read for RAM alone (Linux, macOS, Windows, the
/// BSDs).
fn ram() -> Option<System> {
    System::new_with_specifics(RefreshKind::nothing().with_memory(MemoryRefreshKind::nothing().with_ram())).ok()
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
    s.refresh_processes_specifics(ProcessesToUpdate::Some(&[pid]), false, ProcessRefreshKind::nothing());
    s.process(pid)?.cgroup_limits().map(|c| c.total_memory).filter(|&t| t > 0)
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_budget_is_bounded_by_what_the_machine_has() {
        let phys = physical_limit().expect("every supported platform reports its memory");
        let b = default_budget();
        assert!(b >= 64 << 20);
        assert!(b <= phys, "budget {b} past the node's {phys}");
        assert!(available_memory().is_some_and(|a| a <= phys));
    }
}

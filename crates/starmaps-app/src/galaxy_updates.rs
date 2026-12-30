//! Scheduling and cell/band progress shared by the UI and deterministic tests.
use starmaps_catalog::structure::{DownloadProgress, StratumProgress};
use std::time::{Duration, Instant};

pub const POLL_INTERVAL: Duration = Duration::from_secs(5);
pub const RETRY_INTERVAL: Duration = Duration::from_secs(30);

#[derive(Default)]
pub struct RefreshGate {
    consumed_generation: u64,
    last_attempt: Option<(String, Instant)>,
}
impl RefreshGate {
    pub fn consume(&mut self, generation: u64) {
        self.consumed_generation = generation;
    }
    pub fn due(&mut self, generation: u64, now: Instant, observed: &str, loaded: &str) -> bool {
        if generation <= self.consumed_generation {
            return false;
        }
        self.consumed_generation = generation;
        if observed == loaded {
            return false;
        }
        if let Some((fingerprint, time)) = &self.last_attempt {
            if fingerprint == observed && now.duration_since(*time) < RETRY_INTERVAL {
                return false;
            }
        }
        self.last_attempt = Some((observed.to_owned(), now));
        true
    }
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum CellStatus {
    Pending,
    Partial,
    Deferred,
    Coverage,
    Detail,
    Empty,
}
pub fn cell_matrix(progress: &DownloadProgress) -> [[CellStatus; 192]; 9] {
    let mut result = [[CellStatus::Pending; 192]; 9];
    for p in &progress.strata {
        result[p.shell][p.cell] = if p.population_rows == 0 {
            CellStatus::Empty
        } else if p.detail_complete {
            CellStatus::Detail
        } else if p.coverage_complete {
            CellStatus::Coverage
        } else {
            CellStatus::Partial
        };
    }
    for id in &progress.deferred {
        if let Some((cell, shell)) = id
            .strip_prefix("cell-")
            .and_then(|s| s.split_once("-shell-"))
        {
            if let (Ok(cell), Ok(shell)) = (cell.parse::<usize>(), shell.parse::<usize>()) {
                if cell < 192 && shell < 9 {
                    result[shell][cell] = CellStatus::Deferred;
                }
            }
        }
    }
    result
}
pub fn cell_status(progress: &DownloadProgress, cell: usize, shell: usize) -> CellStatus {
    if let Some(p) = progress
        .strata
        .iter()
        .find(|p| p.cell == cell && p.shell == shell)
    {
        if p.population_rows == 0 {
            return CellStatus::Empty;
        }
        // A failed detail upgrade leaves the earlier coverage version usable.
        if progress.deferred.contains(&p.id) {
            return CellStatus::Deferred;
        }
        if p.detail_complete {
            CellStatus::Detail
        } else if p.coverage_complete {
            CellStatus::Coverage
        } else {
            CellStatus::Partial
        }
    } else if progress
        .deferred
        .contains(&format!("cell-{cell:02}-shell-{shell:02}"))
    {
        CellStatus::Deferred
    } else {
        CellStatus::Pending
    }
}
pub fn band_parts(
    progress: &DownloadProgress,
    shell: usize,
) -> impl Iterator<Item = &StratumProgress> {
    progress.strata.iter().filter(move |p| p.shell == shell)
}

#[cfg(test)]
mod tests {
    use super::*;
    use starmaps_catalog::structure::SamplingProgress;
    #[test]
    fn updates_coalesce_and_failures_back_off_until_new_progress_or_retry() {
        let t = Instant::now();
        let mut gate = RefreshGate::default();
        assert!(!gate.due(1, t, "a", "a"));
        assert!(gate.due(2, t, "b", "a"));
        assert!(!gate.due(2, t + POLL_INTERVAL, "b", "a"));
        assert!(!gate.due(3, t + POLL_INTERVAL, "b", "a"));
        assert!(gate.due(4, t + RETRY_INTERVAL, "b", "a"));
        assert!(gate.due(5, t + RETRY_INTERVAL, "c", "a"));
        gate.consume(6); // An import may read a newer checkpoint than its probe.
        assert!(!gate.due(6, t + RETRY_INTERVAL, "c", "d"));
        assert!(!gate.due(7, t + RETRY_INTERVAL, "d", "d"));
    }
    #[test]
    fn progress_distinguishes_empty_pending_deferred_coverage_and_detail() {
        let mut p = DownloadProgress {
            bulk: None,
            fingerprint: String::new(),
            rows: 8,
            sampling: SamplingProgress {
                coverage_quota: 8,
                final_quota: 256,
                coverage_complete_strata: 2,
                detail_complete_strata: 1,
            },
            strata: vec![
                StratumProgress {
                    id: "cell-00-shell-00".into(),
                    cell: 0,
                    shell: 0,
                    population_rows: 100,
                    sample_rows: 8,
                    coverage_complete: true,
                    detail_complete: false,
                },
                StratumProgress {
                    id: "cell-01-shell-00".into(),
                    cell: 1,
                    shell: 0,
                    population_rows: 0,
                    sample_rows: 0,
                    coverage_complete: true,
                    detail_complete: true,
                },
            ],
            phase: "downloading".into(),
            active_pass_quota: Some(8),
            deferred: vec!["cell-02-shell-00".into()],
            runner_active: None,
            retained_bytes: None,
            max_bytes: None,
            reserve_bytes: None,
            free_bytes: 0,
        };
        assert_eq!(cell_status(&p, 0, 0), CellStatus::Coverage);
        assert_eq!(cell_status(&p, 1, 0), CellStatus::Empty);
        assert_eq!(cell_status(&p, 2, 0), CellStatus::Deferred);
        assert_eq!(cell_status(&p, 3, 0), CellStatus::Pending);
        p.strata[0].coverage_complete = false;
        assert_eq!(cell_status(&p, 0, 0), CellStatus::Partial);
        assert_eq!(cell_matrix(&p)[0][0], CellStatus::Partial);
        p.strata[0].coverage_complete = true;
        p.strata[0].detail_complete = true;
        assert_eq!(cell_status(&p, 0, 0), CellStatus::Detail);
        p.deferred.push("cell-00-shell-00".into());
        assert_eq!(cell_status(&p, 0, 0), CellStatus::Deferred);
        assert_eq!(band_parts(&p, 0).count(), 2);
        assert_eq!(band_parts(&p, 1).count(), 0);
        let matrix = cell_matrix(&p);
        for shell in 0..9 {
            for cell in 0..192 {
                assert_eq!(matrix[shell][cell], cell_status(&p, cell, shell));
            }
        }
    }
}

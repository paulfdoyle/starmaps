//! Bounded image results with a reusable queue: live arrivals go ahead of the
//! remaining initial backlog. No worker joins or source I/O on the GUI thread.
use super::{Candidate, Finished, mini, thumbnails};
use eframe::egui;
use std::{
    collections::VecDeque,
    path::PathBuf,
    sync::{
        Arc, Condvar, Mutex,
        atomic::{AtomicBool, Ordering},
        mpsc,
    },
};
struct Shared {
    jobs: Mutex<VecDeque<Candidate>>,
    wake: Condvar,
    stop: AtomicBool,
}
impl Shared {
    fn next(&self) -> Option<Candidate> {
        let mut jobs = self.jobs.lock().unwrap();
        while jobs.is_empty() && !self.stop.load(Ordering::Acquire) {
            jobs = self.wake.wait(jobs).unwrap();
        }
        if self.stop.load(Ordering::Acquire) {
            None
        } else {
            jobs.pop_front()
        }
    }
}
pub(super) struct Pool {
    shared: Arc<Shared>,
}
impl Pool {
    pub fn start(
        store: PathBuf,
        root: Option<PathBuf>,
        ctx: egui::Context,
    ) -> (Self, mpsc::Receiver<Finished>) {
        let shared = Arc::new(Shared {
            jobs: Mutex::new(VecDeque::new()),
            wake: Condvar::new(),
            stop: AtomicBool::new(false),
        });
        let (send, receive) = mpsc::sync_channel(64);
        for _ in 0..4 {
            let shared = shared.clone();
            let send = send.clone();
            let store = store.clone();
            let root = root.clone();
            let ctx = ctx.clone();
            std::thread::spawn(move || {
                loop {
                    let Some(c) = shared.next() else { break };
                    let result = match root.as_deref() {
                        Some(root) => thumbnails::load_at(&store, &c, Some(root)),
                        None => thumbnails::load(&store, &c),
                    }
                    .map(mini)
                    .map_err(|e| format!("{e:#}"));
                    if send.send((c.pgc, result)).is_err() {
                        break;
                    }
                    ctx.request_repaint_after(std::time::Duration::from_millis(16));
                }
            });
        }
        (Self { shared }, receive)
    }
    pub fn submit(&self, candidates: Vec<Candidate>, priority: bool) {
        let mut jobs = self.shared.jobs.lock().unwrap();
        if priority {
            for c in candidates.into_iter().rev() {
                jobs.push_front(c);
            }
        } else {
            jobs.extend(candidates);
        }
        drop(jobs);
        self.shared.wake.notify_all();
    }
}
impl Drop for Pool {
    fn drop(&mut self) {
        // Serialize the stop predicate with Condvar::wait to avoid a lost
        // wakeup when a worker is about to become idle. No worker is joined.
        let jobs = self.shared.jobs.lock().unwrap();
        self.shared.stop.store(true, Ordering::Release);
        drop(jobs);
        self.shared.wake.notify_all();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{Duration, Instant};
    fn candidate(pgc: u64) -> Candidate {
        Candidate {
            pgc,
            native_pgc: Some(pgc),
            ra: 0.,
            dec: 0.,
            distance: Some(1.),
            units: "Mpc",
            semi_major_arcmin: 1.,
        }
    }
    #[test]
    fn arrivals_bypass_the_initial_backlog_and_idle_workers_cancel() {
        let shared = Arc::new(Shared {
            jobs: Mutex::new(VecDeque::new()),
            wake: Condvar::new(),
            stop: AtomicBool::new(false),
        });
        let pool = Pool {
            shared: shared.clone(),
        };
        pool.submit(vec![candidate(1), candidate(2), candidate(3)], false);
        let (seen, receive) = mpsc::channel();
        let (go, resume) = mpsc::channel();
        let worker = std::thread::spawn(move || {
            seen.send(shared.next().unwrap().pgc).unwrap();
            resume.recv().unwrap();
            for _ in 0..3 {
                seen.send(shared.next().unwrap().pgc).unwrap();
            }
            assert!(shared.next().is_none());
            seen.send(0).unwrap();
        });
        assert_eq!(receive.recv_timeout(Duration::from_secs(2)).unwrap(), 1);
        pool.submit(vec![candidate(9)], true);
        go.send(()).unwrap();
        for id in [9, 2, 3] {
            assert_eq!(receive.recv_timeout(Duration::from_secs(2)).unwrap(), id);
        }
        let now = Instant::now();
        drop(pool);
        assert!(now.elapsed() < Duration::from_millis(100));
        assert_eq!(receive.recv_timeout(Duration::from_secs(2)).unwrap(), 0);
        worker.join().unwrap();
    }
}

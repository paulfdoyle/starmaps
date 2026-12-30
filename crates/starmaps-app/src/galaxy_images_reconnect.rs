//! Bounded background volume probes. Never touch an external filesystem on
//! the render thread, or join a worker whose I/O may be waiting on a device.
use super::*;
use std::collections::BTreeMap;

pub(super) const INTERVAL: Duration = Duration::from_secs(1);
pub(super) type Snapshot = BTreeMap<PathBuf, Option<(u64, u64)>>;

pub(super) fn root(store: &Path) -> PathBuf {
    let mut parts = store.components();
    if parts.next() == Some(Component::RootDir)
        && parts.next().is_some_and(|p| p.as_os_str() == "Volumes")
    {
        if let Some(name) = parts.next() {
            return Path::new("/Volumes").join(name.as_os_str());
        }
    }
    store.to_path_buf()
}

pub(super) fn read(roots: Vec<PathBuf>) -> Snapshot {
    roots
        .into_iter()
        .map(|path| {
            let stamp = std::fs::metadata(&path)
                .ok()
                .filter(|m| m.is_dir())
                .map(|m| {
                    #[cfg(unix)]
                    {
                        use std::os::unix::fs::MetadataExt;
                        (m.dev(), m.ino())
                    }
                    #[cfg(not(unix))]
                    {
                        let _ = m;
                        (0, 0)
                    }
                });
            (path, stamp)
        })
        .collect()
}

pub(super) struct Watch {
    pub snapshot: Snapshot,
    pending: Option<mpsc::Receiver<Snapshot>>,
    last_probe: Instant,
}
impl Default for Watch {
    fn default() -> Self {
        Self {
            snapshot: Snapshot::new(),
            pending: None,
            last_probe: Instant::now() - INTERVAL,
        }
    }
}
impl Watch {
    /// Returns true on a disconnect, reconnect, or replacement of a mounted
    /// volume. The first successful probe also releases any early retry delay.
    pub fn accept(&mut self, next: Snapshot) -> bool {
        let changed = next.iter().any(|(path, stamp)| {
            self.snapshot
                .get(path)
                .map_or(stamp.is_some(), |old| old != stamp)
        });
        self.snapshot = next;
        changed
    }
    pub fn poll(&mut self, roots: Vec<PathBuf>, ctx: &egui::Context) -> bool {
        let mut changed = false;
        if let Some(receive) = &self.pending {
            match receive.try_recv() {
                Ok(next) => {
                    self.pending = None;
                    changed = self.accept(next);
                }
                Err(mpsc::TryRecvError::Disconnected) => self.pending = None,
                Err(mpsc::TryRecvError::Empty) => {}
            }
        }
        if !roots.is_empty() {
            ctx.request_repaint_after(INTERVAL);
            if self.pending.is_none() && self.last_probe.elapsed() >= INTERVAL {
                self.last_probe = Instant::now();
                let (send, receive) = mpsc::channel();
                let ctx = ctx.clone();
                std::thread::spawn(move || {
                    let _ = send.send(read(roots));
                    ctx.request_repaint();
                });
                self.pending = Some(receive);
            }
        }
        changed
    }
    pub fn missing(&self, store: &Path) -> bool {
        self.snapshot.get(&root(store)) == Some(&None)
    }
}

impl State {
    pub(super) fn image_store(&self, pgc: u64) -> Option<&Path> {
        if pgc >= 1_u64 << 62 {
            self.status["sga"]["store"].as_str().map(Path::new)
        } else {
            self.store.as_deref()
        }
    }
    pub(super) fn image_store_missing(&self, pgc: u64) -> bool {
        !self.atlas_pgcs.contains(&pgc)
            && self
                .image_store(pgc)
                .is_some_and(|p| self.volumes.missing(p))
    }
    pub(super) fn poll_reconnect(&mut self, ctx: &egui::Context) {
        let mut roots = self.store.iter().map(|p| root(p)).collect::<Vec<_>>();
        if let Some(store) = self.status["sga"]["store"].as_str() {
            roots.push(root(Path::new(store)));
        }
        roots.sort();
        roots.dedup();
        if self.volumes.poll(roots, ctx) {
            self.volume_changed();
        }
        // Retired jobs can finish after a reconnect, but must never publish
        // their stale error or image. Keep their slots counted until finished.
        self.retired_loads
            .retain(|p| matches!(p.try_recv(), Err(mpsc::TryRecvError::Empty)));
        let epoch = self.load_epoch.load(std::sync::atomic::Ordering::Acquire);
        if self.priority_pending.is_some()
            && self.priority_epoch != epoch
            && self.retired_loads.len() < 2
        {
            self.retired_loads
                .push(self.priority_pending.take().unwrap().1);
        }
        if self.pending.is_some() && self.pending_epoch != epoch && self.retired_loads.len() < 2 {
            self.retired_loads.push(self.pending.take().unwrap());
        }
    }
    pub(super) fn volume_changed(&mut self) {
        use std::sync::atomic::Ordering;
        self.load_epoch.fetch_add(1, Ordering::AcqRel);
        self.retry.clear();
        self.error.clear();
        self.last_probe = Instant::now() - Duration::from_secs(10);
        self.retire_image_loads();
    }
    pub(super) fn retire_image_loads(&mut self) {
        // At most two obsolete jobs plus the two normal slots, even if a
        // device read never returns and the cable is repeatedly reconnected.
        if self.retired_loads.len() < 2 {
            if let Some((_, p)) = self.priority_pending.take() {
                self.retired_loads.push(p);
            }
        }
        if self.retired_loads.len() < 2 {
            if let Some(p) = self.pending.take() {
                self.retired_loads.push(p);
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn volume_identity_detects_reconnect_and_replacement_without_index_changes() {
        assert_eq!(
            root(Path::new("/Volumes/Samsung_T5/starmaps/sga-2020")),
            Path::new("/Volumes/Samsung_T5")
        );
        let root = PathBuf::from("/Volumes/Samsung_T5");
        let mut watch = Watch::default();
        assert!(!watch.accept(Snapshot::from([(root.clone(), None)])));
        assert!(watch.missing(&root.join("starmaps")));
        assert!(watch.accept(Snapshot::from([(root.clone(), Some((1, 2)))])));
        assert!(!watch.accept(Snapshot::from([(root.clone(), Some((1, 2)))])));
        assert!(watch.accept(Snapshot::from([(root.clone(), Some((3, 4)))])));
        assert!(watch.accept(Snapshot::from([(root, None)])));
    }
    #[test]
    fn background_probe_sees_a_store_return_at_the_same_path() {
        let base = starmaps_app::repository().join("datasets");
        let temp = tempfile::tempdir_in(base).unwrap();
        let path = temp.path().join("observations");
        assert_eq!(read(vec![path.clone()])[&path], None);
        std::fs::create_dir(&path).unwrap();
        let first = read(vec![path.clone()]);
        assert!(first[&path].is_some());
        std::fs::rename(&path, temp.path().join("unplugged")).unwrap();
        assert_eq!(read(vec![path.clone()])[&path], None);
        std::fs::rename(temp.path().join("unplugged"), &path).unwrap();
        assert_eq!(read(vec![path.clone()]), first);
    }
}

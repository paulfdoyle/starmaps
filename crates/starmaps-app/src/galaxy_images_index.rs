//! Read, parse and retire image-index snapshots away from the render thread.
use super::*;

#[derive(Debug)]
pub(super) struct Snapshot {
    pub known: Option<HashSet<u64>>,
    pub store: Option<PathBuf>,
    pub status: Value,
}
fn read(control: &Path) -> Option<Snapshot> {
    let path = control.join("index.json");
    if std::fs::metadata(&path).ok()?.len() >= 8 * 1024 * 1024 {
        return None;
    }
    let mut status: Value = serde_json::from_slice(&std::fs::read(path).ok()?).ok()?;
    if status["format"] != "starmaps.galaxy-imaging.v1" {
        return None;
    }
    let mut known = status["available_pgcs"]
        .as_array()
        .map(|a| a.iter().filter_map(Value::as_u64).collect::<HashSet<_>>());
    let store = status["store"].as_str().map(starmaps_app::catalogue_path);
    let sga = starmaps_app::repository().join("datasets/sga-2020/index.json");
    if std::fs::metadata(&sga).is_ok_and(|m| m.len() < 16 * 1024 * 1024) {
        if let Ok(bytes) = std::fs::read(sga) {
            if let Ok(sga) = serde_json::from_slice::<Value>(&bytes) {
                if sga["format"] == "starmaps.galaxy-imaging.v1"
                    && sga["catalogue_id"] == "sga-2020"
                {
                    if let (Some(k), Some(a)) = (&mut known, sga["available_pgcs"].as_array()) {
                        k.extend(a.iter().filter_map(Value::as_u64).filter(|p| *p >= 1 << 62));
                    }
                    status["sga"] = sga;
                    if let Some(path) = status["sga"]["store"].as_str() {
                        status["sga"]["store"] = json!(starmaps_app::catalogue_path(path));
                    }
                }
            }
        }
    }
    Some(Snapshot {
        known,
        store,
        status,
    })
}
pub(super) struct Probe {
    pub receive: mpsc::Receiver<Option<Snapshot>>,
    pub retire: mpsc::Sender<Snapshot>,
}
impl Probe {
    pub fn start(control: PathBuf, ctx: egui::Context) -> Self {
        let (send, receive) = mpsc::channel();
        let (retire, retired) = mpsc::channel();
        std::thread::spawn(move || {
            let snapshot = read(&control);
            let has_snapshot = snapshot.is_some();
            if send.send(snapshot).is_ok() {
                ctx.request_repaint();
                if has_snapshot {
                    let _ = retired.recv();
                }
            }
            // Old large JSON/ID arrays are freed on this worker. Dropping the
            // GUI's probe cancels the acknowledgement wait without a join.
        });
        Self { receive, retire }
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn blocked_index_read_keeps_old_ids_and_publishes_atomically() {
        let ctx = egui::Context::default();
        let mut state = State::default();
        state.last_probe = Instant::now();
        state.known_pgcs = Some(HashSet::from([1]));
        state.status = json!({"epoch":"old"});
        let (send, receive) = mpsc::channel();
        let (retire, retired) = mpsc::channel();
        state.index_probe = Some(Probe { receive, retire });
        let started = Instant::now();
        state.poll(&ctx);
        assert!(started.elapsed() < Duration::from_millis(100));
        assert_eq!(state.known_pgcs.as_ref().unwrap(), &HashSet::from([1]));
        send.send(Some(Snapshot {
            known: Some(HashSet::from([2, 3])),
            store: Some("/new".into()),
            status: json!({"epoch":"new"}),
        }))
        .unwrap();
        state.poll(&ctx);
        assert_eq!(state.known_pgcs.as_ref().unwrap(), &HashSet::from([2, 3]));
        assert_eq!(state.status["epoch"], "new");
        assert_eq!(state.cache_revision, 1);
        assert_eq!(retired.try_recv().unwrap().status["epoch"], "old");
    }
    #[test]
    fn unavailable_index_does_not_clear_a_published_inventory() {
        let ctx = egui::Context::default();
        let mut state = State::default();
        state.last_probe = Instant::now();
        state.known_pgcs = Some(HashSet::from([7]));
        let (send, receive) = mpsc::channel();
        let (retire, _) = mpsc::channel();
        send.send(None).unwrap();
        state.index_probe = Some(Probe { receive, retire });
        state.poll(&ctx);
        assert_eq!(state.known_pgcs.as_ref().unwrap(), &HashSet::from([7]));
        assert_eq!(state.cache_revision, 0);
    }
}

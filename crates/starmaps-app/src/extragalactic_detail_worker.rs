//! One detail read plus one coalesced latest request, independent of map queries.
use super::*;
type Job = (u64, Record, Arc<Manifest>);
pub(super) struct Lane {
    send: mpsc::SyncSender<Job>,
    pending: Option<Job>,
}
impl Lane {
    pub fn start(ctx: egui::Context, events: mpsc::Sender<Event>) -> Self {
        let (send, receive) = mpsc::sync_channel::<Job>(1);
        std::thread::spawn(move || {
            let mut reader = None;
            let mut generation = String::new();
            while let Ok(mut job) = receive.recv() {
                while let Ok(newer) = receive.try_recv() {
                    job = newer;
                }
                let (epoch, record, manifest) = job;
                if manifest.generation != generation {
                    generation = manifest.generation.clone();
                    reader = Some(map::detail_index::Reader::new(manifest, None));
                }
                let reader = reader.as_mut().unwrap();
                let result = reader.detail(&record);
                if events.send(Event::Detail(epoch, result)).is_err() {
                    break;
                }
                let _ = events.send(Event::CacheStatus("detail", reader.audit()));
                ctx.request_repaint();
            }
        });
        Self {
            send,
            pending: None,
        }
    }
    pub fn schedule(&mut self, epoch: u64, record: Record, manifest: Arc<Manifest>) {
        self.pending = Some((epoch, record, manifest));
        self.flush();
    }
    pub fn flush(&mut self) {
        if let Some(job) = self.pending.take() {
            if let Err(mpsc::TrySendError::Full(job)) = self.send.try_send(job) {
                self.pending = Some(job);
            }
        }
    }
}

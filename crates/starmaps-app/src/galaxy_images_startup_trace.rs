//! Opt-in renderer diagnostics, disabled in normal builds. Write only after exit.
use std::{
    path::PathBuf,
    sync::{Arc, Mutex},
    time::Instant,
};
use tracing::{
    Event, Metadata, Subscriber,
    field::{Field, Visit},
    span::{Attributes, Id, Record},
    subscriber::Interest,
};

#[derive(serde::Serialize)]
struct Span {
    name: &'static str,
    detail: String,
    start_ms: f64,
    duration_ms: f64,
}
struct Visitor(String);
impl Visit for Visitor {
    fn record_debug(&mut self, field: &Field, value: &dyn std::fmt::Debug) {
        use std::fmt::Write;
        let _ = write!(&mut self.0, "{}={value:?} ", field.name());
    }
}
struct Capture {
    epoch: Instant,
    spans: Arc<Mutex<Vec<Span>>>,
}
impl Subscriber for Capture {
    fn enabled(&self, metadata: &Metadata<'_>) -> bool {
        self.epoch.elapsed().as_secs_f64() < 3.
            && (metadata.target().starts_with("eframe::")
                || metadata.target().starts_with("egui_wgpu::"))
    }
    fn register_callsite(&self, _: &'static Metadata<'static>) -> Interest {
        Interest::sometimes()
    }
    fn new_span(&self, attrs: &Attributes<'_>) -> Id {
        let mut detail = Visitor(String::new());
        attrs.record(&mut detail);
        let mut spans = self.spans.lock().unwrap();
        spans.push(Span {
            name: attrs.metadata().name(),
            detail: detail.0,
            start_ms: 0.,
            duration_ms: 0.,
        });
        Id::from_u64(spans.len() as u64)
    }
    fn record(&self, _: &Id, _: &Record<'_>) {}
    fn record_follows_from(&self, _: &Id, _: &Id) {}
    fn event(&self, _: &Event<'_>) {}
    fn enter(&self, id: &Id) {
        self.spans.lock().unwrap()[id.into_u64() as usize - 1].start_ms =
            self.epoch.elapsed().as_secs_f64() * 1000.;
    }
    fn exit(&self, id: &Id) {
        let now = self.epoch.elapsed().as_secs_f64() * 1000.;
        let mut spans = self.spans.lock().unwrap();
        let span = &mut spans[id.into_u64() as usize - 1];
        span.duration_ms = now - span.start_ms;
    }
}
pub(super) struct Guard {
    path: PathBuf,
    spans: Arc<Mutex<Vec<Span>>>,
}
pub(super) fn capture(path: PathBuf) -> Guard {
    let spans = Arc::new(Mutex::new(Vec::new()));
    tracing::subscriber::set_global_default(Capture {
        epoch: Instant::now(),
        spans: spans.clone(),
    })
    .unwrap();
    Guard { path, spans }
}
impl Drop for Guard {
    fn drop(&mut self) {
        let spans = self.spans.lock().unwrap();
        if let Ok(bytes) = serde_json::to_vec_pretty(&*spans) {
            let _ = std::fs::write(&self.path, bytes);
        }
    }
}

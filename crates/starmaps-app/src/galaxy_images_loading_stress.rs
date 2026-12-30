//! Measure the production cold image queue from the first interactive frame,
//! including live additions from the real download indexes. No prepared models.
use super::*;
use starmaps_app::extragalactic_camera::Pose;
use starmaps_core::Camera;
use std::sync::{
    Arc,
    atomic::{AtomicBool, AtomicU64, Ordering},
};
const TIMEOUT: f64 = 1200.;
#[cfg(feature = "startup-trace")]
#[path = "galaxy_images_startup_trace.rs"]
mod startup_trace;

#[cfg(target_os = "macos")]
fn current_qos() -> (u32, i32) {
    unsafe extern "C" {
        fn pthread_self() -> *mut std::ffi::c_void;
        fn pthread_get_qos_class_np(
            thread: *mut std::ffi::c_void,
            class: *mut u32,
            priority: *mut i32,
        ) -> i32;
    }
    let (mut class, mut priority) = (0, 0);
    // SAFETY: query this live thread using the SDK's pthread/qos.h ABI;
    // both out-pointers refer to valid local scalars.
    unsafe {
        pthread_get_qos_class_np(pthread_self(), &mut class, &mut priority);
    }
    (class, priority)
}
#[cfg(not(target_os = "macos"))]
fn current_qos() -> (u32, i32) {
    (0, 0)
}

fn native_app_active() -> Option<bool> {
    #[cfg(target_os = "macos")]
    {
        use objc2::{
            msg_send,
            runtime::{AnyClass, AnyObject, Bool},
        };
        let _main = objc2::MainThreadMarker::new()?;
        // SAFETY: winit owns the live NSApplication throughout App::update,
        // and this read-only AppKit query runs on its required main thread.
        unsafe {
            let class = AnyClass::get(c"NSApplication")?;
            let app: *mut AnyObject = msg_send![class, sharedApplication];
            if app.is_null() {
                return None;
            }
            let active: Bool = msg_send![app, isActive];
            Some(active.as_bool())
        }
    }
    #[cfg(not(target_os = "macos"))]
    {
        None
    }
}

pub(crate) fn run(output: PathBuf) -> anyhow::Result<()> {
    std::fs::create_dir_all(&output)?;
    #[cfg(feature = "startup-trace")]
    let _trace = startup_trace::capture(output.join("startup-renderer-trace.json"));
    anyhow::ensure!(
        !output.join("cold-thumbnails").exists(),
        "Use a new output directory for a genuinely empty derivative cache"
    );
    std::fs::write(
        output.join("STOP"),
        b"Native loading test; no acquisition requests",
    )?;
    let native = eframe::NativeOptions {
        renderer: eframe::Renderer::Wgpu,
        viewport: egui::ViewportBuilder::default()
            .with_inner_size([1440., 900.])
            .with_title("Starmaps — initial loading and live arrivals test")
            .with_active(false)
            .with_window_level(egui::WindowLevel::AlwaysOnBottom),
        ..Default::default()
    };
    eframe::run_native(
        "Starmaps",
        starmaps_app::native_window::background(native),
        Box::new(move |cc| Ok(Box::new(Run::new(cc, output)))),
    )
    .map_err(|e| anyhow::anyhow!("Loading native window: {e}"))
}
struct Update {
    candidates: Vec<Candidate>,
    initial: bool,
    metadata: Value,
}
fn inventory_worker(
    output: PathBuf,
    send: mpsc::SyncSender<Result<Update, String>>,
    stop: Arc<AtomicBool>,
) {
    let result = (|| -> anyhow::Result<()> {
        anyhow::ensure!(
            !output.join("STOP_TEST").exists(),
            "Diagnostic stop requested"
        );
        let root = starmaps_app::repository();
        let read = || -> anyhow::Result<(Vec<u8>, Value, Value)> {
            let bytes = std::fs::read(root.join("datasets/galaxy-images/index.json"))?;
            let h: Value = serde_json::from_slice(&bytes)?;
            let s: Value =
                serde_json::from_slice(&std::fs::read(root.join("datasets/sga-2020/index.json"))?)?;
            Ok((bytes, h, s))
        };
        let (initial_bytes, initial_h, initial_s) = read()?;
        std::fs::write(
            output.join("initial-indexes.json"),
            serde_json::to_vec_pretty(&json!({"hecate":initial_h,"sga":initial_s}))?,
        )?;
        std::fs::write(output.join("index.json"), &initial_bytes)?;
        // Both metadata loading and disposal remain inside the measured run.
        let objects = starmaps_app::sky_layers::shared().map_err(|e| anyhow::anyhow!(e))?;
        let map = objects
            .objects
            .iter()
            .filter_map(Candidate::from_object)
            .filter(|c| c.distance.is_some_and(|d| d > 0.) && c.semi_major_arcmin > 0.)
            .map(|mut c| {
                c.distance = c.distance.map(|d| d / 1e6);
                c.units = "Mpc";
                (c.pgc, c)
            })
            .collect::<HashMap<_, _>>();
        drop(objects);
        // Active image views retain the shared metadata cache in the product.
        // Do not force an unrelated eviction during the loading benchmark.
        let mut seen = HashSet::new();
        let mut first = true;
        loop {
            if output.join("STOP_TEST").exists() {
                anyhow::bail!("Diagnostic stop requested");
            }
            if stop.load(Ordering::Relaxed) {
                break;
            }
            let (bytes, h, s) = if first {
                (initial_bytes.clone(), initial_h.clone(), initial_s.clone())
            } else {
                read()?
            };
            let mut candidates = vec![];
            for id in h["available_pgcs"]
                .as_array()
                .into_iter()
                .flatten()
                .chain(s["available_pgcs"].as_array().into_iter().flatten())
                .filter_map(Value::as_u64)
            {
                if let Some(c) = map.get(&id) {
                    if seen.insert(id) {
                        candidates.push(c.clone());
                    }
                }
            }
            // Mirror the real HECATE index atomically into test control, retaining
            // its actual store. SGA uses the product's real index lookup as usual.
            std::fs::write(output.join("index.part"), bytes)?;
            std::fs::rename(output.join("index.part"), output.join("index.json"))?;
            candidates.sort_by_key(|c| c.pgc);
            let metadata = json!({"hecate_verified":h["verified_images"],"sga_verified":s["verified_images"],"hecate_updated_utc":h["updated_utc"],"sga_updated_utc":s["updated_utc"],"eligible_seen":seen.len()});
            if first || !candidates.is_empty() {
                if send
                    .send(Ok(Update {
                        candidates,
                        initial: first,
                        metadata,
                    }))
                    .is_err()
                {
                    break;
                }
            }
            first = false;
            for _ in 0..50 {
                if stop.load(Ordering::Relaxed) {
                    return Ok(());
                }
                std::thread::sleep(Duration::from_millis(100));
            }
        }
        Ok(())
    })();
    if let Err(e) = result {
        let _ = send.send(Err(format!("{e:#}")));
    }
}
#[derive(serde::Serialize)]
struct Sample {
    seconds: f64,
    phase: &'static str,
    frame_ms: f64,
    native_app_active: Option<bool>,
    integration_cpu_ms: f64,
    #[serde(skip_serializing_if = "Option::is_none")]
    startup_render_prepare_at_ms: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    startup_render_paint_at_ms: Option<f64>,
    draw_ms: f64,
    poll_ms: f64,
    update_ms: f64,
    gpu_pipeline_ms: f64,
    gpu_upload_ms: f64,
    gpu_prepare_ms: f64,
    pump_ms: f64,
    sync_ms: f64,
    loaded: usize,
    initial_loaded: usize,
    arrival_loaded: usize,
    arrival_known: usize,
    pending_images: usize,
    received: usize,
    pages_created: usize,
    texture_pages: usize,
    published: usize,
    drawn: usize,
    points: usize,
    geometry_pending: bool,
    publication: bool,
    generation: u64,
    candidate_count: usize,
    camera_right: [f64; 3],
    scale: f64,
    view: &'static str,
    target: Option<u64>,
    target_drawn: bool,
    inspection_points: usize,
    physical_size: [u32; 2],
}
// First-frame markers bracket surface acquisition without a profiler or any
// disk/console I/O on the rendering thread. All startup frames stay measured.
struct StartupProbe {
    started: Instant,
    prepare_ns: AtomicU64,
    paint_ns: AtomicU64,
}
struct StartupCallback(Arc<StartupProbe>);
impl eframe::egui_wgpu::CallbackTrait for StartupCallback {
    fn prepare(
        &self,
        _: &eframe::wgpu::Device,
        _: &eframe::wgpu::Queue,
        _: &eframe::egui_wgpu::ScreenDescriptor,
        _: &mut eframe::wgpu::CommandEncoder,
        _: &mut eframe::egui_wgpu::CallbackResources,
    ) -> Vec<eframe::wgpu::CommandBuffer> {
        self.0.prepare_ns.store(
            self.0.started.elapsed().as_nanos() as u64,
            Ordering::Relaxed,
        );
        vec![]
    }
    fn paint(
        &self,
        _: egui::PaintCallbackInfo,
        _: &mut eframe::wgpu::RenderPass<'static>,
        _: &eframe::egui_wgpu::CallbackResources,
    ) {
        self.0.paint_ns.store(
            self.0.started.elapsed().as_nanos() as u64,
            Ordering::Relaxed,
        );
    }
}
struct Run {
    output: PathBuf,
    updates: mpsc::Receiver<Result<Update, String>>,
    start_inventory: Option<mpsc::SyncSender<Result<Update, String>>>,
    render: eframe::egui_wgpu::RenderState,
    gpu_sequence: u64,
    stop: Arc<AtomicBool>,
    photos: State,
    candidates: Vec<Candidate>,
    initial: HashSet<u64>,
    arrivals: HashMap<u64, f64>,
    arrival_events: Vec<Value>,
    metadata: Value,
    started: Instant,
    last_start: Instant,
    previous: Option<Sample>,
    previous_probe: Option<Arc<StartupProbe>>,
    samples: Vec<Sample>,
    stable: Option<Instant>,
    finished: bool,
    report_saved: bool,
    screenshot: bool,
    error: String,
    gpu: String,
    target: Option<Candidate>,
    cycle: usize,
    base_scale: f64,
    _activity: starmaps_app::user_activity::UserActivity,
}
impl Run {
    fn new(cc: &eframe::CreationContext<'_>, output: PathBuf) -> Self {
        eprintln!("Native GUI thread QoS: {:?}", current_qos());
        let render = cc.wgpu_render_state.as_ref().unwrap();
        cc.egui_ctx.data_mut(|d| {
            d.insert_temp(
                egui::Id::new("galaxy-volume-target-format"),
                render.target_format,
            )
        });
        let (send, updates) = mpsc::sync_channel(2);
        let stop = Arc::new(AtomicBool::new(false));
        let mut photos = State::default();
        photos.all_images = true;
        photos.control = output.clone();
        photos.overview.thumbnail_root = Some(output.join("cold-thumbnails"));
        Self {
            output,
            updates,
            start_inventory: Some(send),
            render: render.clone(),
            gpu_sequence: 0,
            stop,
            photos,
            candidates: vec![],
            initial: HashSet::new(),
            arrivals: HashMap::new(),
            arrival_events: vec![],
            metadata: Value::Null,
            started: Instant::now(),
            last_start: Instant::now(),
            previous: None,
            previous_probe: None,
            samples: Vec::with_capacity(150_000),
            stable: None,
            finished: false,
            report_saved: false,
            screenshot: false,
            error: String::new(),
            gpu: format!("{:?}", render.adapter.get_info()),
            target: None,
            cycle: usize::MAX,
            base_scale: 500.,
            _activity: starmaps_app::user_activity::UserActivity::begin(
                "Measure initial galaxy loading and live arrivals without interrupting navigation",
            ),
        }
    }
    fn report(&mut self, complete: bool) {
        self.stop.store(true, Ordering::Relaxed);
        let stats = |rows: Vec<&Sample>| {
            let mut t: Vec<_> = rows.iter().map(|f| f.frame_ms).collect();
            t.sort_by(f64::total_cmp);
            let q = |x: f64| {
                t.get(((t.len().saturating_sub(1)) as f64 * x).ceil() as usize)
                    .copied()
                    .unwrap_or(0.)
            };
            json!({"frames":t.len(),"median_ms":q(0.5),"p95_ms":q(0.95),"p99_ms":q(0.99),"max_ms":q(1.),"over_16_ms":t.iter().filter(|v|**v>16.667).count(),"over_33_ms":t.iter().filter(|v|**v>33.333).count(),"over_50_ms":t.iter().filter(|v|**v>50.).count()})
        };
        let report = json!({"schema":"starmaps.initial-galaxy-load.v1","completed":complete,"background_window":!self.samples.iter().any(|s|s.native_app_active==Some(true)),"gpu":self.gpu,
            "no_warmup_excluded":true,"timing":"First native App::update to completion, including metadata load/disposal, empty derivative and shape caches, receipt/JPEG reads, masking, sampling, GUI atlas insertion, GPU atlas/geometry uploads, polling live indexes, actual new-source arrivals, orbit and zoom. Native window/Metal initialization before the first interactive update is outside this timer. OS/driver caches are not flushed. Screenshot/report serialization follow measurement.",
            "initial_eligible":self.initial.len(),"new_eligible":self.arrivals.len(),"metadata":self.metadata,"arrival_events":self.arrival_events,
            "overview":self.photos.overview.audit(),"error":self.error,"detail_error":self.photos.error,"builds":self.photos.lod.builds,
            "all_frames":stats(self.samples.iter().collect()),"metadata_loading":stats(self.samples.iter().filter(|s|s.phase=="metadata_loading").collect()),
            "initial_loading":stats(self.samples.iter().filter(|s|s.phase=="initial_loading").collect()),"with_new_arrivals":stats(self.samples.iter().filter(|s|s.arrival_known>0).collect()),
            "ingestion":stats(self.samples.iter().filter(|s|s.received>0).collect()),"atlas_page_allocation":stats(self.samples.iter().filter(|s|s.pages_created>0).collect()),
            "geometry_publication":stats(self.samples.iter().filter(|s|s.publication).collect()),"frames":self.samples});
        if let Err(e) = std::fs::write(
            self.output.join("report.json"),
            serde_json::to_vec_pretty(&report).unwrap(),
        ) {
            eprintln!("Save loading report: {e}");
        }
        self.report_saved = true;
    }
}
impl Drop for Run {
    fn drop(&mut self) {
        self.stop.store(true, Ordering::Relaxed);
        if !self.report_saved {
            self.report(false);
        }
    }
}
impl eframe::App for Run {
    fn update(&mut self, ctx: &egui::Context, frame: &mut eframe::Frame) {
        let now = Instant::now();
        let dt = now.duration_since(self.last_start).as_secs_f64();
        self.last_start = now;
        let seconds = self.started.elapsed().as_secs_f64();
        // Start after the initial window paint, like entering Galaxies from the
        // existing app. These startup frames are still recorded, not excluded.
        if seconds >= 0.2 {
            if let Some(send) = self.start_inventory.take() {
                let out = self.output.clone();
                let stop = self.stop.clone();
                std::thread::spawn(move || inventory_worker(out, send, stop));
            }
        }
        if let Some(mut sample) = self.previous.take() {
            sample.frame_ms = dt * 1000.;
            sample.integration_cpu_ms = frame.info().cpu_usage.unwrap_or_default() as f64 * 1000.;
            if let Some(probe) = self.previous_probe.take() {
                sample.startup_render_prepare_at_ms =
                    Some(probe.prepare_ns.load(Ordering::Relaxed) as f64 / 1e6);
                sample.startup_render_paint_at_ms =
                    Some(probe.paint_ns.load(Ordering::Relaxed) as f64 / 1e6);
            }
            if let Some(gpu) = self
                .render
                .renderer
                .read()
                .callback_resources
                .get::<lod::gpu::Timings>()
            {
                if gpu.sequence != self.gpu_sequence {
                    sample.gpu_pipeline_ms = gpu.pipeline_ms;
                    sample.gpu_upload_ms = gpu.upload_ms;
                    sample.gpu_prepare_ms = gpu.prepare_ms;
                    self.gpu_sequence = gpu.sequence;
                }
            }
            self.samples.push(sample);
        }
        while let Ok(update) = self.updates.try_recv() {
            match update {
                Ok(u) => {
                    if u.initial {
                        self.initial = u.candidates.iter().map(|c| c.pgc).collect();
                    } else {
                        for c in &u.candidates {
                            self.arrivals.insert(c.pgc, seconds);
                            self.arrival_events.push(json!({"render_key":c.pgc,"native_pgc":c.native_pgc,"discovered_seconds":seconds,"ra_deg":c.ra,"dec_deg":c.dec,"distance_mpc":c.distance,"loaded_seconds":null}));
                        }
                    }
                    self.candidates.extend(u.candidates);
                    self.base_scale = self
                        .candidates
                        .iter()
                        .filter_map(|c| c.distance)
                        .fold(0., f64::max)
                        * 1.5;
                    self.metadata = u.metadata;
                }
                Err(e) => self.error = e,
            }
        }
        for event in &mut self.arrival_events {
            if event["loaded_seconds"].is_null() {
                let id = event["render_key"].as_u64().unwrap();
                if let Some(e) = self.photos.overview.entries.get(&id) {
                    event["loaded_seconds"] = json!(seconds);
                    event["image_sha256"] = json!(e.sha256);
                    event["provider"] = json!(e.provider);
                }
            }
        }
        let arrival_loaded = self
            .arrivals
            .keys()
            .filter(|id| self.photos.overview.entries.contains_key(id))
            .count();
        let initial_loaded = self
            .photos
            .overview
            .entries
            .len()
            .saturating_sub(arrival_loaded);
        // Keep measuring new arrivals for at least 30 seconds after the complete
        // initial set has loaded. New index additions continue throughout.
        if !self.initial.is_empty() && initial_loaded == self.initial.len() && arrival_loaded > 0 {
            self.stable.get_or_insert(now);
        }
        let done = self
            .stable
            .is_some_and(|t| t.elapsed().as_secs_f64() >= 30.)
            && arrival_loaded >= 5;
        if !self.finished && (done || seconds >= TIMEOUT || !self.error.is_empty()) {
            self.finished = true;
            self.report(done);
        }
        let phase = if self.start_inventory.is_some() {
            "window_startup"
        } else if self.initial.is_empty() {
            "metadata_loading"
        } else if initial_loaded < self.initial.len() {
            "initial_loading"
        } else {
            "live_arrivals"
        };
        egui::SidePanel::left("loading-stress").exact_width(290.).show(ctx,|ui|{
            ui.heading("Initial loading test");ui.label("Real downloaded shapes · background");ui.label(format!("{seconds:.1}s · {phase} · {:.2} ms/frame",dt*1000.));
            ui.label(format!("Initial: {initial_loaded} / {}",self.initial.len()));ui.label(format!("New arrivals: {arrival_loaded} / {}",self.arrivals.len()));
            ui.label(format!("Image queue: {}",self.photos.overview.pending()));ui.label(format!("Published shapes: {}",self.photos.lod.records.len()));
            ui.label(format!("Atlas pages: {} · builds: {}",self.photos.overview.pages.len(),self.photos.lod.builds));
            ui.label("No preparation or warm-up excluded. Normal four-worker loading, atlas uploads and background geometry cache. Continuous orbit/zoom and detail passes.");
            if !self.error.is_empty(){ui.colored_label(Color32::RED,&self.error);}
        });
        let ratio = ctx.pixels_per_point();
        egui::CentralPanel::default()
            .frame(egui::Frame::NONE.fill(Color32::from_rgb(6, 10, 15)))
            .show(ctx, |ui| {
                let rect = ui.available_rect_before_wrap();
                let painter = ui.painter_at(rect);
                let cycle = (seconds / 24.) as usize;
                if cycle != self.cycle {
                    self.cycle = cycle;
                    self.target = self
                        .candidates
                        .iter()
                        .filter(|c| self.photos.overview.entries.contains_key(&c.pgc))
                        .filter(|c| self.photos.lod.by_pgc.contains_key(&c.pgc))
                        .find(|c| {
                            if cycle % 2 == 0 {
                                c.pgc < 1 << 62
                            } else {
                                c.pgc >= 1 << 62
                            }
                        })
                        .cloned()
                        .or_else(|| {
                            self.candidates
                                .iter()
                                .find(|c| self.photos.lod.by_pgc.contains_key(&c.pgc))
                                .cloned()
                        });
                }
                let close = seconds % 24. >= 12. && self.target.is_some();
                let mut camera = Camera::north_up(170., 35.);
                camera.turn(seconds * 0.16, (seconds * 0.13).sin() * 0.5);
                let mut pose = Pose {
                    camera,
                    target: [0.; 3],
                    scale: self.base_scale * (1. + 0.2 * (seconds * 0.6).sin()),
                    perspective: 1.,
                };
                let mut selected = None;
                if let Some(c) = self.target.as_ref().filter(|_| close) {
                    let local = seconds % 12.;
                    let diameter = 6.
                        * (256_f64 / 6.).powf(if local < 6. {
                            local / 6.
                        } else {
                            (12. - local) / 6.
                        });
                    pose.target = c.centre(false).unwrap();
                    pose.scale = 1.76
                        * (rect.width().min(rect.height()) as f64)
                        * c.distance.unwrap()
                        * volume::angular_radius(c)
                        / diameter;
                    pose.perspective = 0.;
                    if (5. ..7.).contains(&local) {
                        selected = Some(c.pgc);
                    }
                }
                let token = self.photos.lod.token;
                let drawn = self.photos.draw(
                    &painter,
                    rect,
                    false,
                    &pose.camera,
                    &self.candidates,
                    &HashSet::new(),
                    &|p| pose.project(p, [rect.width() as f64, rect.height() as f64]),
                    selected,
                );
                if !self.finished {
                    if seconds < 1. {
                        let probe = Arc::new(StartupProbe {
                            started: now,
                            prepare_ns: AtomicU64::new(0),
                            paint_ns: AtomicU64::new(0),
                        });
                        painter.add(eframe::egui_wgpu::Callback::new_paint_callback(
                            rect,
                            StartupCallback(probe.clone()),
                        ));
                        self.previous_probe = Some(probe);
                    }
                    let target = self.target.as_ref().filter(|_| close).map(|c| c.pgc);
                    let inspection_points = target
                        .and_then(|p| {
                            self.photos
                                .checks
                                .iter()
                                .find(|c| c["render_key"].as_u64() == Some(p))
                        })
                        .and_then(|v| v["model_points"].as_u64())
                        .unwrap_or(0) as usize;
                    self.previous = Some(Sample {
                        seconds,
                        phase,
                        frame_ms: 0.,
                        native_app_active: native_app_active(),
                        integration_cpu_ms: 0.,
                        startup_render_prepare_at_ms: None,
                        startup_render_paint_at_ms: None,
                        draw_ms: self.photos.render_ms,
                        poll_ms: self.photos.poll_ms,
                        update_ms: 0.,
                        gpu_pipeline_ms: 0.,
                        gpu_upload_ms: 0.,
                        gpu_prepare_ms: 0.,
                        pump_ms: self.photos.overview.last_pump_ms,
                        sync_ms: self.photos.lod.foreground_ms,
                        loaded: self.photos.overview.entries.len(),
                        initial_loaded,
                        arrival_loaded,
                        arrival_known: self.arrivals.len(),
                        pending_images: self.photos.overview.pending(),
                        received: self.photos.overview.received_this_frame,
                        pages_created: self.photos.overview.pages_created_this_frame,
                        texture_pages: self.photos.overview.pages.len(),
                        published: self.photos.lod.records.len(),
                        drawn: drawn.len(),
                        points: self.photos.drawn_points,
                        geometry_pending: self.photos.lod.pending(),
                        publication: token != self.photos.lod.token,
                        generation: self.photos.lod.generation,
                        candidate_count: self.candidates.len(),
                        camera_right: pose.camera.rows[0],
                        scale: pose.scale,
                        view: if close {
                            "detail_zoom"
                        } else {
                            "overview_orbit"
                        },
                        target,
                        target_drawn: target.is_some_and(|p| drawn.contains(&p)),
                        inspection_points,
                        physical_size: ctx.input(|i| {
                            [
                                (i.viewport_rect().width() * ratio) as u32,
                                (i.viewport_rect().height() * ratio) as u32,
                            ]
                        }),
                    });
                }
            });
        if self.finished && !self.screenshot {
            ctx.send_viewport_cmd(egui::ViewportCommand::Screenshot(egui::UserData::default()));
            self.screenshot = true;
        }
        let shot = ctx.input(|i| {
            i.events.iter().find_map(|e| {
                if let egui::Event::Screenshot { image, .. } = e {
                    Some(image.clone())
                } else {
                    None
                }
            })
        });
        if let Some(image) = shot {
            let bytes: Vec<_> = image.pixels.iter().flat_map(|p| p.to_array()).collect();
            let _ = image::save_buffer(
                self.output.join("native-window.png"),
                &bytes,
                image.size[0] as u32,
                image.size[1] as u32,
                image::ColorType::Rgba8,
            );
            ctx.send_viewport_cmd(egui::ViewportCommand::Close);
        }
        if let Some(sample) = self.previous.as_mut() {
            sample.update_ms = now.elapsed().as_secs_f64() * 1000.;
        }
        ctx.request_repaint();
    }
}

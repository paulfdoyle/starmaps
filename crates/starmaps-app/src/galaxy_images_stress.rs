//! Opt-in native-window integration test. Real catalogue centres; explicitly
//! illustrative light samples. Uses the production draw/cache/Metal path.
use super::*;
use starmaps_app::extragalactic_camera::Pose;
use starmaps_core::Camera;
use std::sync::Arc;

pub(crate) fn run(output: PathBuf) -> anyhow::Result<()> {
    anyhow::ensure!(
        output.join("fixture.bin").exists(),
        "Prepare fixture with scripts/verify_galaxy_live_stress.py OUTPUT_DIR"
    );
    let native = eframe::NativeOptions {
        renderer: eframe::Renderer::Wgpu,
        viewport: egui::ViewportBuilder::default()
            .with_inner_size([1440., 900.])
            .with_title("Starmaps — 200,000 galaxy live stress test")
            .with_active(std::env::var_os("STARMAPS_STRESS_BACKGROUND").is_none())
            .with_window_level(
                if std::env::var_os("STARMAPS_STRESS_BACKGROUND").is_some() {
                    egui::WindowLevel::AlwaysOnBottom
                } else {
                    egui::WindowLevel::Normal
                },
            ),
        ..Default::default()
    };
    eframe::run_native(
        "Starmaps",
        starmaps_app::native_window::background(native),
        Box::new(move |cc| Ok(Box::new(Run::new(cc, output)))),
    )
    .map_err(|e| anyhow::anyhow!("Live stress window: {e}"))
}

type Fixture = (Vec<Candidate>, HashMap<u64, overview::Entry>);
fn fixture(path: &Path) -> anyhow::Result<Fixture> {
    let data = std::fs::read(path)?;
    anyhow::ensure!(
        data.len() >= 12 && &data[..8] == b"GSTRESS1",
        "Invalid stress fixture"
    );
    let count = u32::from_le_bytes(data[8..12].try_into()?) as usize;
    anyhow::ensure!(
        count == 200_000 && data.len() == 12 + count * 64,
        "Expected 200,000 rows"
    );
    let mut candidates = Vec::with_capacity(count);
    let mut entries = HashMap::with_capacity(count);
    for row in data[12..].chunks_exact(64) {
        let pgc = u64::from_le_bytes(row[..8].try_into()?);
        let n: [f64; 7] = std::array::from_fn(|i| {
            f64::from_le_bytes(row[8 + i * 8..16 + i * 8].try_into().unwrap())
        });
        let c = Candidate {
            pgc,
            native_pgc: Some(pgc),
            ra: n[0],
            dec: n[1],
            distance: Some(n[2]),
            units: "Mpc",
            semi_major_arcmin: n[3],
        };
        let g = volume::shape(&c, &json!({"R1":n[3],"R2":n[4],"PA":n[5],"T":n[6]}));
        let model = Arc::new(
            starmaps_app::extragalactic_model::build(&g, volume::MINI_POINTS)
                .into_iter()
                .map(|p| volume::Point {
                    offset: p.offset.map(|v| v as f32),
                    rgb: p.rgb,
                    light: (p.light * 230.) as u8,
                })
                .collect(),
        );
        let source = Arc::new(lod::Source {
                proxy: None,
            points: Arc::clone(&model),
            provider: "native_stress_fixture".into(),
            hash: format!("illustrative-fixture:{pgc}"),
            credit: "HECATE native centres; illustrative test geometry".into(),
        });
        entries.insert(
            pgc,
            overview::Entry {
                page: 0,
                uv: Rect::EVERYTHING,
                fov: c.image_fov_deg(),
                provider: source.provider.clone(),
                pixels: 0,
                credit: source.credit.clone(),
                sha256: source.hash.clone(),
                model,
                source,
            },
        );
        candidates.push(c);
    }
    Ok((candidates, entries))
}
#[derive(serde::Serialize)]
struct Sample {
    seconds: f64,
    phase: &'static str,
    frame_ms: f64,
    draw_ms: f64,
    sync_ms: f64,
    capture_ms: f64,
    publish_ms: f64,
    worker_ms: f64,
    generation: u64,
    token: u64,
    published: usize,
    drawn: usize,
    pending: bool,
    refreshed: bool,
    published_this_frame: bool,
    physical_size: [u32; 2],
    view_scale_mpc: f64,
    camera_right: [f64; 3],
}
struct Run {
    output: PathBuf,
    loading: Option<mpsc::Receiver<anyhow::Result<Fixture>>>,
    error: String,
    photos: State,
    candidates: Vec<Candidate>,
    represented: HashSet<u64>,
    pose: Pose,
    base_scale: f64,
    zoom_factor: f64,
    last_start: Instant,
    ready: Option<Instant>,
    previous: Option<Sample>,
    samples: Vec<Sample>,
    last_refresh: f64,
    refreshes: usize,
    reported: bool,
    screenshot: bool,
    gpu: String,
    input_events: usize,
    _activity: starmaps_app::user_activity::UserActivity,
}
impl Run {
    fn new(cc: &eframe::CreationContext<'_>, output: PathBuf) -> Self {
        let render = cc.wgpu_render_state.as_ref().unwrap();
        cc.egui_ctx.data_mut(|d| {
            d.insert_temp(
                egui::Id::new("galaxy-volume-target-format"),
                render.target_format,
            )
        });
        let gpu = format!("{:?}", render.adapter.get_info());
        let (send, receive) = mpsc::channel();
        let path = output.join("fixture.bin");
        let ctx = cc.egui_ctx.clone();
        std::thread::spawn(move || {
            let _ = send.send(fixture(&path));
            ctx.request_repaint();
        });
        let mut photos = State::default();
        photos.all_images = true;
        // No real survey storage or acquisition queue is touched by this fixture.
        photos.control = output.clone();
        Self {
            output,
            loading: Some(receive),
            error: String::new(),
            photos,
            candidates: vec![],
            represented: HashSet::new(),
            pose: Pose {
                camera: Camera::north_up(0., 0.),
                target: [0.; 3],
                scale: 500.,
                perspective: 1.,
            },
            base_scale: 500.,
            zoom_factor: 1.,
            last_start: Instant::now(),
            ready: None,
            previous: None,
            samples: Vec::with_capacity(10_000),
            last_refresh: 8.,
            refreshes: 0,
            reported: false,
            screenshot: false,
            gpu,
            input_events: 0,
            _activity: starmaps_app::user_activity::UserActivity::begin(
                "Measure native galaxy renderer frame pacing",
            ),
        }
    }
    fn refresh(&mut self) {
        // Simulate arriving source geometry, not a camera-only invalidation.
        for c in self
            .candidates
            .iter()
            .skip(self.refreshes % 100)
            .step_by(2000)
        {
            let entry = self.photos.overview.entries.get_mut(&c.pgc).unwrap();
            let mut points = (*entry.source.points).clone();
            for p in &mut points {
                p.light = p.light.wrapping_add(1);
            }
            let source = Arc::new(lod::Source {
                proxy: None,
                points: Arc::new(points),
                provider: entry.source.provider.clone(),
                hash: format!(
                    "illustrative-fixture:{}:revision:{}",
                    c.pgc,
                    self.refreshes + 1
                ),
                credit: entry.source.credit.clone(),
            });
            entry.model = source.points.clone();
            entry.source = source;
        }
        self.photos.cache_revision += 1;
        self.refreshes += 1;
    }
    fn report(&mut self) {
        let stats = |rows: Vec<&Sample>| {
            let mut times: Vec<_> = rows.iter().map(|s| s.frame_ms).collect();
            times.sort_by(f64::total_cmp);
            let p = |v: f64| {
                times
                    .get(((times.len().saturating_sub(1)) as f64 * v).ceil() as usize)
                    .copied()
                    .unwrap_or(0.)
            };
            json!({"frames":times.len(),"median_ms":p(0.5),"p95_ms":p(0.95),"p99_ms":p(0.99),"max_ms":p(1.),
                "over_33_ms":times.iter().filter(|v|**v>33.333).count(),"over_50_ms":times.iter().filter(|v|**v>50.).count(),
                "max_sync_ms":rows.iter().map(|s|s.sync_ms).fold(0.,f64::max),
                "min_published":rows.iter().map(|s|s.published).min(),"min_drawn":rows.iter().map(|s|s.drawn).min()})
        };
        let summary = json!({"schema":"starmaps.native-galaxy-stress.v1","gpu":self.gpu,
            "scope":"Native eframe window, production State::draw and background cache, continuous scripted orbit and zoom",
            "fixture":serde_json::from_slice::<Value>(&std::fs::read(self.output.join("fixture.json")).unwrap()).unwrap(),
            "timing":"Start-to-start native update intervals including preceding draw/upload/present and event-loop scheduling. First three seconds after initial publication excluded. Screenshot and report saved after measurement.",
            "background_window":std::env::var_os("STARMAPS_STRESS_BACKGROUND").is_some(),
            "completed":self.ready.is_some_and(|t|t.elapsed().as_secs_f64()>=43.),
            "refreshes_requested":self.refreshes,"builds":self.photos.lod.builds,"native_input_frames":self.input_events,
            "baseline":stats(self.samples.iter().filter(|s|s.phase=="baseline").collect()),
            "refresh_phase":stats(self.samples.iter().filter(|s|s.phase=="refresh").collect()),
            "pending_frames":stats(self.samples.iter().filter(|s|s.phase=="refresh"&&s.pending).collect()),
            "publication_frames":stats(self.samples.iter().filter(|s|s.phase=="refresh"&&s.published_this_frame).collect()),
            "frames":self.samples});
        // Serialization and filesystem work are outside measured frames.
        if let Err(e) = std::fs::write(
            self.output.join("report.json"),
            serde_json::to_vec_pretty(&summary).unwrap(),
        ) {
            self.error = e.to_string();
        }
        self.reported = true;
    }
}
impl Drop for Run {
    fn drop(&mut self) {
        // Preserve an honest partial report if the native window is closed early.
        if !self.reported {
            self.report();
        }
    }
}
impl eframe::App for Run {
    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
        let now = Instant::now();
        let dt = now.duration_since(self.last_start).as_secs_f64();
        self.last_start = now;
        if let Some(mut sample) = self.previous.take() {
            sample.frame_ms = dt * 1000.;
            if !self.reported {
                self.samples.push(sample);
            }
        }
        if let Some(receive) = &self.loading {
            match receive.try_recv() {
                Ok(Ok((candidates, entries))) => {
                    self.base_scale = candidates
                        .iter()
                        .filter_map(|c| c.distance)
                        .fold(0., f64::max)
                        * 1.35;
                    self.photos.known_pgcs = Some(candidates.iter().map(|c| c.pgc).collect());
                    self.photos.overview.entries = entries;
                    self.candidates = candidates;
                    self.loading = None;
                }
                Ok(Err(e)) => {
                    self.error = format!("{e:#}");
                    self.loading = None;
                }
                _ => {}
            }
        }
        if self.ready.is_none()
            && self.photos.lod.records.len() == 200_000
            && !self.photos.lod.pending()
        {
            self.ready = Some(now);
        }
        let elapsed = self
            .ready
            .map(|t| t.elapsed().as_secs_f64() - 3.)
            .unwrap_or(-10.);
        let measured = (0. ..40.).contains(&elapsed);
        let pixel_ratio = ctx.pixels_per_point();
        let phase = if elapsed < 8. { "baseline" } else { "refresh" };
        let mut refreshed = false;
        if measured
            && elapsed >= 8.
            && elapsed - self.last_refresh >= 2.
            && !self.photos.lod.pending()
        {
            self.refresh();
            self.last_refresh = elapsed;
            refreshed = true;
        }
        if elapsed >= 40. && !self.reported {
            self.report();
        }
        egui::SidePanel::left("stress-controls").exact_width(290.).show(ctx,|ui| {
            ui.heading("200,000 galaxies");
            ui.label("Native-window performance test");
            ui.separator();ui.label("Real HECATE catalogue centres. Illustrative 3D geometry; these are not 200,000 survey photographs.");
            ui.separator();ui.label(format!("{} · {:0.1}s / 40s",if elapsed<0. {"Warming up"}else{phase},elapsed.max(0.)));
            ui.label(format!("Frame interval: {:0.2} ms",dt*1000.));
            ui.label(format!("Published: {}",self.photos.lod.records.len()));
            ui.label(format!("Visible shapes: {}",self.photos.drawn_images));
            ui.label(format!("Refreshes: {} · builds: {}",self.refreshes,self.photos.lod.builds));
            ui.label(format!("Refreshing: {}",self.photos.lod.pending()));
            ui.label(format!("Worker: {:0.2} ms",self.photos.lod.build_ms));
            ui.label(format!("Foreground: {:0.2} ms",self.photos.lod.foreground_ms));
            ui.separator();ui.label("Continuous orbit + zoom. Drag to add orbit; wheel to add zoom. R requests source refresh.");
            if self.reported {ui.colored_label(Color32::LIGHT_GREEN,"Measurement complete; report saved.");}
            if !self.error.is_empty(){ui.colored_label(Color32::RED,&self.error);}
        });
        egui::CentralPanel::default()
            .frame(egui::Frame::NONE.fill(Color32::from_rgb(6, 10, 15)))
            .show(ctx, |ui| {
                let (response, painter) =
                    ui.allocate_painter(ui.available_size(), egui::Sense::drag());
                let rect = response.rect;
                if !self.reported {
                    self.pose
                        .camera
                        .turn(dt.min(0.05) * 0.19, dt.min(0.05) * 0.07);
                    self.pose.scale = self.base_scale
                        * self.zoom_factor
                        * (1. + 0.22 * (elapsed.max(0.) * 0.6).sin());
                }
                let drag = response.drag_delta();
                let wheel = if response.hovered() {
                    ctx.input(|i| i.smooth_scroll_delta.y)
                } else {
                    0.
                };
                if drag != Vec2::ZERO || wheel != 0. {
                    self.input_events += 1;
                }
                self.pose
                    .camera
                    .turn(drag.x as f64 * 0.004, -drag.y as f64 * 0.004);
                let zoom = (-wheel as f64 * 0.002).exp();
                self.zoom_factor = (self.zoom_factor * zoom).clamp(0.01, 100.);
                self.pose.scale *= zoom;
                if ctx.input(|i| i.key_pressed(egui::Key::R)) {
                    self.refresh();
                    refreshed = true;
                }
                self.photos.last_probe = Instant::now();
                let token = self.photos.lod.token;
                let pose = self.pose.clone();
                let size = [rect.width() as f64, rect.height() as f64];
                self.photos.draw(
                    &painter,
                    rect,
                    false,
                    &pose.camera,
                    &self.candidates,
                    &self.represented,
                    &|p| pose.project(p, size),
                    None,
                );
                // Make the fixture's provenance explicit over the production footer.
                painter.rect_filled(
                    Rect::from_min_max(
                        rect.left_bottom() - Vec2::new(0., 52.),
                        rect.right_bottom(),
                    ),
                    0.,
                    Color32::from_rgb(6, 10, 15),
                );
                painter.text(
                    rect.left_bottom() + Vec2::new(8., -12.),
                    egui::Align2::LEFT_BOTTOM,
                    "HECATE native centres · illustrative test meshes · 3D octahedral LOD",
                    egui::FontId::proportional(12.),
                    Color32::LIGHT_BLUE,
                );
                if measured {
                    self.previous = Some(Sample {
                        seconds: elapsed,
                        phase,
                        frame_ms: 0.,
                        draw_ms: self.photos.render_ms,
                        sync_ms: self.photos.lod.foreground_ms,
                        capture_ms: self.photos.lod.capture_ms,
                        publish_ms: self.photos.lod.publish_ms,
                        worker_ms: self.photos.lod.build_ms,
                        generation: self.photos.lod.generation,
                        token: self.photos.lod.token,
                        published: self.photos.lod.records.len(),
                        drawn: self.photos.drawn_images,
                        pending: self.photos.lod.pending(),
                        refreshed,
                        published_this_frame: token != self.photos.lod.token,
                        view_scale_mpc: self.pose.scale,
                        camera_right: self.pose.camera.rows[0],
                        physical_size: ctx.input(|i| {
                            [
                                (i.viewport_rect().width() * pixel_ratio) as u32,
                                (i.viewport_rect().height() * pixel_ratio) as u32,
                            ]
                        }),
                    });
                }
            });
        if self.reported && !self.screenshot {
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
        ctx.request_repaint();
    }
}

//! Opt-in native-window temporal verification of the production galaxy view.
use super::*;
use serde_json::json;

pub fn run(output: std::path::PathBuf) -> anyhow::Result<()> {
    std::fs::create_dir_all(&output)?;
    let options = eframe::NativeOptions {
        renderer: eframe::Renderer::Wgpu,
        viewport: egui::ViewportBuilder::default()
            .with_inner_size([1440., 900.])
            .with_title("Starmaps — galaxy continuity verification"),
        ..Default::default()
    };
    eframe::run_native(
        "Starmaps continuity",
        options,
        Box::new(move |cc| {
            cc.egui_ctx.set_visuals(egui::Visuals::dark());
            Ok(Box::new(Run {
                state: State::default(),
                output,
                format: cc.wgpu_render_state.as_ref().unwrap().target_format,
                phase: 0,
                frame: 0,
                started: Instant::now(),
                last: Instant::now(),
                rows: vec![],
                failures: vec![],
                base: 0.,
                reported: false,
            }))
        }),
    )
    .map_err(|e| anyhow::anyhow!("{e}"))
}
struct Run {
    state: State,
    output: std::path::PathBuf,
    format: wgpu::TextureFormat,
    phase: usize,
    frame: usize,
    started: Instant,
    last: Instant,
    base: f64,
    rows: Vec<serde_json::Value>,
    failures: Vec<String>,
    reported: bool,
}
impl Run {
    fn save(&mut self, complete: bool) {
        let mut ms = self
            .rows
            .iter()
            .filter_map(|r| r["native_interval_ms"].as_f64())
            .collect::<Vec<_>>();
        ms.sort_by(f64::total_cmp);
        let n = ms.len();
        let report = json!({"complete":complete,"failures":self.failures,"frames":n,
            "scope":"Native production integrated view. Start-to-start update intervals include preceding presentation and event-loop scheduling, not GPU-only timings.",
            "median_ms":ms.get(n/2),"p95_ms":ms.get(n*95/100),"max_ms":ms.last(),
            "final":self.state.audit(),"samples":self.rows});
        std::fs::write(
            self.output.join("native-continuity.json"),
            serde_json::to_vec_pretty(&report).unwrap(),
        )
        .unwrap();
        self.reported = true;
    }
}
impl Drop for Run {
    fn drop(&mut self) {
        if !self.reported {
            self.save(false);
        }
    }
}
impl eframe::App for Run {
    fn update(&mut self, ctx: &egui::Context, _: &mut eframe::Frame) {
        let now = Instant::now();
        let dt = now.duration_since(self.last).as_secs_f64() * 1000.;
        self.last = now;
        if self.phase == 1 {
            // Three zoom reversals spanning Home through Local Group, while
            // orbiting continuously. Native centres and catalogue filters stay fixed.
            let t = self.frame as f64 / 180.;
            let k = (1. - (t * std::f64::consts::PI).cos()) * 0.5;
            self.state.scale = self.base * 12.5_f64.powf(k);
            self.state.camera = presentation::home_camera();
            self.state
                .camera
                .turn(0.35 * (t * 1.7).sin(), 0.18 * (t * 2.1).sin());
            self.state.changed();
        } else if self.phase == 3 {
            let t = self.frame as f64 / 480.;
            self.state
                .camera
                .turn(std::f64::consts::TAU / 480., 0.0015 * (t * 6.).sin());
            self.state.scale =
                self.base * (0.6 + 0.9 * (1. - (t * std::f64::consts::TAU * 2.).cos()));
            self.state.changed();
        }
        if self.phase == 5 {
            let t = self.frame as f64 / 600.;
            self.state.camera = Camera::galaxy_face_on();
            self.state.camera.turn(0.35, t * std::f64::consts::TAU);
            self.state.scale = self.base * (0.8 + 0.2 * (t * 12.).cos());
            self.state.changed();
        }
        self.state.show(ctx, self.format);
        if self.started.elapsed() > Duration::from_secs(120) && self.phase < 6 {
            self.failures
                .push(format!("Timed out in phase {}", self.phase));
            self.save(false);
            ctx.send_viewport_cmd(egui::ViewportCommand::Close);
            return;
        }
        if self.phase == 0
            && self.state.ready()
            && [17223, 3085]
                .iter()
                .all(|id| self.state.photos.model_cached(*id))
        {
            self.base = self.state.scale;
            self.phase = 1;
            self.frame = 0;
        }
        if self.phase == 2
            && self.state.ready()
            && self.state.flight.is_none()
            && self.state.photos.model_cached(2557)
        {
            self.base = self.state.scale;
            self.phase = 3;
            self.frame = 0;
        }
        if self.phase == 4 && self.state.ready() && self.state.flight.is_none() {
            self.base = self.state.scale;
            self.phase = 5;
            self.frame = 0;
        }
        if matches!(self.phase, 1 | 3 | 5) {
            let photos = self.state.photos.audit();
            let checks = photos["checks"].as_array().unwrap();
            for id in if self.phase == 1 {
                vec![17223, 3085]
            } else if self.phase == 3 {
                vec![2557]
            } else {
                vec![]
            } {
                if !checks
                    .iter()
                    .any(|c| c["pgc"] == id && c["photo_surfaces_in_scene"] == 1)
                {
                    self.failures.push(format!(
                        "Missing persistent surface for {id}, phase {}, frame {}",
                        self.phase, self.frame
                    ));
                }
            }
            if matches!(self.phase, 1 | 5) && self.state.home_drawn != 1 {
                self.failures.push(format!(
                    "Missing continuous MW volume on phase {} frame {}",
                    self.phase, self.frame
                ));
            }
            self.rows.push(json!({"phase":self.phase,"frame":self.frame,"native_interval_ms":dt,
                "width_mpc":self.state.view_width(),"camera":self.state.camera.rows,
                "milky_way_volume_draw_calls":self.state.home_drawn,"milky_way_point_glyphs":0,"surfaces":photos["photo_surfaces_in_3d"],"checks":checks.iter().map(|c|json!({"pgc":c["pgc"],"photo_surfaces":c["photo_surfaces_in_scene"],"photo_opacity":c["photo_opacity"],"diameter_pixels":c["diameter_pixels"],"centre_world":c["centre_world"],"image_sha256":c["image_sha256"]})).collect::<Vec<_>>(),
                "cache_bytes":photos["resident_image_bytes_estimate"],"query_pending":self.state.inflight}));
            if self.frame % 180 == 60 {
                ctx.send_viewport_cmd(egui::ViewportCommand::Screenshot(egui::UserData::new(
                    format!("phase-{}-{}.png", self.phase, self.frame),
                )));
            }
            self.frame += 1;
            if self.phase == 1 && self.frame >= 720 {
                let m31 = self
                    .state
                    .named
                    .iter()
                    .find(|n| n.pgc == 2557)
                    .unwrap()
                    .clone();
                self.state.focus_named(m31);
                self.phase = 2;
                self.frame = 0;
            } else if self.phase == 3 && self.frame >= 480 {
                self.state.landmark(0);
                self.phase = 4;
                self.frame = 0;
            } else if self.phase == 5 && self.frame >= 600 {
                self.phase = 6;
                self.save(true);
                ctx.send_viewport_cmd(egui::ViewportCommand::Close);
            }
        }
        for event in ctx.input(|i| i.events.clone()) {
            if let egui::Event::Screenshot {
                image, user_data, ..
            } = event
            {
                if let Some(name) = user_data
                    .data
                    .as_ref()
                    .and_then(|d| d.downcast_ref::<String>())
                {
                    let bytes = image
                        .pixels
                        .iter()
                        .flat_map(|p| p.to_array())
                        .collect::<Vec<_>>();
                    let _ = image::save_buffer(
                        self.output.join(name),
                        &bytes,
                        image.size[0] as u32,
                        image.size[1] as u32,
                        image::ColorType::Rgba8,
                    );
                }
            }
        }
        ctx.request_repaint();
    }
}

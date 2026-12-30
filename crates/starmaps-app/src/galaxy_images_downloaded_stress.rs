//! Native integration test using sealed downloaded images and production LOD.
use super::*;
use starmaps_app::extragalactic_camera::Pose;
use starmaps_core::Camera;
use std::sync::{
    Arc, Mutex,
    atomic::{AtomicUsize, Ordering},
};
const CYCLE: f64 = 12.;
const BASELINE: f64 = 6.;
const CYCLES: usize = 8; // Four distinct galaxies, cold then warm passes.
const SECONDS: f64 = BASELINE + CYCLE * CYCLES as f64;

pub(crate) fn run(output: PathBuf) -> anyhow::Result<()> {
    std::fs::create_dir_all(&output)?;
    // Fixture requests must never promote missing files to the real downloader.
    std::fs::write(
        output.join("STOP"),
        b"Native integration test; no acquisition",
    )?;
    let native = eframe::NativeOptions {
        renderer: eframe::Renderer::Wgpu,
        viewport: egui::ViewportBuilder::default()
            .with_inner_size([1440., 900.])
            .with_title("Starmaps — downloaded galaxy detail test")
            .with_active(false)
            .with_window_level(egui::WindowLevel::AlwaysOnBottom),
        ..Default::default()
    };
    eframe::run_native(
        "Starmaps",
        starmaps_app::native_window::background(native),
        Box::new(move |cc| Ok(Box::new(Run::new(cc, output)))),
    )
    .map_err(|e| anyhow::anyhow!("Downloaded galaxy native test: {e}"))
}
struct Inventory {
    candidates: Vec<Candidate>,
    entries: HashMap<u64, overview::Entry>,
    targets: Vec<Candidate>,
    store: PathBuf,
    metadata: Value,
}
fn prepare(output: &Path, progress: &AtomicUsize) -> anyhow::Result<Inventory> {
    let root = starmaps_app::repository();
    let hecate: Value = serde_json::from_slice(&std::fs::read(
        root.join("datasets/galaxy-images/index.json"),
    )?)?;
    let sga: Value =
        serde_json::from_slice(&std::fs::read(root.join("datasets/sga-2020/index.json"))?)?;
    let ids = |v: &Value| {
        v["available_pgcs"]
            .as_array()
            .unwrap()
            .iter()
            .filter_map(Value::as_u64)
            .collect::<HashSet<_>>()
    };
    let mut known = ids(&hecate);
    known.extend(ids(&sga));
    let objects = starmaps_app::sky_layers::shared().map_err(|e| anyhow::anyhow!(e))?;
    let mut candidates = objects
        .objects
        .iter()
        .filter_map(Candidate::from_object)
        .filter(|c| {
            known.contains(&c.pgc) && c.distance.is_some_and(|d| d > 0.) && c.semi_major_arcmin > 0.
        })
        .map(|mut c| {
            c.distance = c.distance.map(|d| d / 1e6);
            c.units = "Mpc";
            c
        })
        .collect::<Vec<_>>();
    candidates.sort_by_key(|c| c.pgc);
    drop(objects);
    starmaps_app::sky_layers::release_shared_cache();
    let eligible = candidates.len();
    let store = PathBuf::from(hecate["store"].as_str().unwrap());
    let jobs = Arc::new(Mutex::new(std::collections::VecDeque::from(
        candidates.clone(),
    )));
    let (send, receive) = mpsc::sync_channel(64);
    let started = Instant::now();
    std::thread::scope(|scope| {
        for _ in 0..4 {
            let jobs = jobs.clone();
            let send = send.clone();
            let store = store.clone();
            scope.spawn(move || {
                loop {
                    let Some(c) = jobs.lock().unwrap().pop_front() else {
                        break;
                    };
                    // Production validation/masking/32px resampling/sampling. Optional
                    // derivatives live locally; the original external files are read-only.
                    let result =
                        thumbnails::load_at(&store, &c, Some(&output.join("derived-thumbnails")))
                            .map(overview::model_entry)
                            .map_err(|e| format!("{}: {e:#}", c.pgc));
                    if send.send((c.pgc, result)).is_err() {
                        break;
                    }
                    progress.fetch_add(1, Ordering::Relaxed);
                }
            });
        }
        drop(send);
        let mut entries = HashMap::with_capacity(eligible);
        let mut errors = vec![];
        for (id, result) in receive {
            match result {
                Ok(e) => {
                    entries.insert(id, e);
                }
                Err(e) => errors.push(e),
            }
        }
        let empty = entries.values().filter(|e| e.model.is_empty()).count();
        let replacements = candidates
            .iter()
            .filter(|c| {
                c.pgc >= 1 << 62 && entries.get(&c.pgc).is_some_and(|e| !e.model.is_empty())
            })
            .filter_map(|c| c.native_pgc)
            .collect::<HashSet<_>>();
        let active = |c: &&Candidate| {
            entries.get(&c.pgc).is_some_and(|e| !e.model.is_empty())
                && (c.pgc >= 1 << 62 || !replacements.contains(&c.pgc))
        };
        let mut targets = vec![];
        for sga_target in [false, true] {
            let mut rows = candidates
                .iter()
                .filter(active)
                .filter(|c| (c.pgc >= 1 << 62) == sga_target)
                .cloned()
                .collect::<Vec<_>>();
            rows.sort_by_key(|c| {
                if c.pgc == 14563 || c.pgc == (1 << 62) + 2 {
                    0
                } else {
                    c.pgc
                }
            });
            targets.extend(rows.into_iter().take(2));
        }
        // All targets are among the first audited rows even while unselected.
        candidates.sort_by_key(|c| {
            (
                targets.iter().position(|t| t.pgc == c.pgc).unwrap_or(4),
                c.pgc,
            )
        });
        let provenance=targets.iter().map(|c|{let e=&entries[&c.pgc];json!({"render_key":c.pgc,"native_pgc":c.native_pgc,
            "catalogue":if c.pgc>=1<<62{"sga-2020"}else{"hecate-v1.1"},"ra_deg":c.ra,"dec_deg":c.dec,
            "distance_mpc":c.distance,"semi_major_arcmin":c.semi_major_arcmin,"source_sha256":e.sha256,"credit":e.credit})}).collect::<Vec<_>>();
        let metadata = json!({"downloaded_hecate":hecate["available_pgcs"].as_array().unwrap().len(),
            "downloaded_sga":sga["available_pgcs"].as_array().unwrap().len(),"eligible_native_3d":eligible,
            "validated_models":entries.len(),"empty_models":empty,"load_errors":errors,
            "hecate_duplicates_suppressed":replacements.iter().filter(|p|candidates.iter().any(|c|c.pgc==**p)).count(),
            "preparation_seconds":started.elapsed().as_secs_f64(),"targets":provenance,
            "scope":"All downloaded 3D-eligible native centres at snapshot time; unchanged sealed JPEGs; production overview samples and cold full-resolution detail loading. Unknown distances remain excluded. No synthetic source light or added distances.",
            "hecate_index_snapshot":hecate,"sga_index_snapshot":sga});
        std::fs::write(
            output.join("inventory.json"),
            serde_json::to_vec_pretty(&metadata)?,
        )?;
        anyhow::ensure!(
            targets.len() == 4,
            "Need two real HECATE and two SGA targets"
        );
        Ok(Inventory {
            candidates,
            entries,
            targets,
            store,
            metadata,
        })
    })
}
#[derive(serde::Serialize)]
struct Sample {
    seconds: f64,
    phase: &'static str,
    frame_ms: f64,
    draw_ms: f64,
    sync_ms: f64,
    published: usize,
    drawn: usize,
    proxies: usize,
    points: usize,
    pending: bool,
    published_this_frame: bool,
    generation: u64,
    requested_refresh: bool,
    source_reload_batches: usize,
    target: u64,
    selected: bool,
    diameter: f64,
    representation: String,
    model_points: usize,
    cached_limit: usize,
    target_drawn: bool,
    picked: Option<u64>,
    centre_error: f64,
    crossing: bool,
    physical_size: [u32; 2],
}
struct Run {
    output: PathBuf,
    loading: Option<mpsc::Receiver<anyhow::Result<Inventory>>>,
    progress: Arc<AtomicUsize>,
    photos: State,
    candidates: Vec<Candidate>,
    targets: Vec<Candidate>,
    metadata: Value,
    error: String,
    ready: Option<Instant>,
    last_start: Instant,
    previous: Option<Sample>,
    samples: Vec<Sample>,
    reload: Option<mpsc::Receiver<Vec<(u64, Result<overview::Entry, String>)>>>,
    last_reload: f64,
    reloads: usize,
    refreshes: usize,
    previous_band: Option<(u64, u8, bool)>,
    expected: usize,
    gpu: String,
    reported: bool,
    capture: usize,
    capture_requested: bool,
    capture_audits: Vec<Value>,
    capture_wait: usize,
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
        let progress = Arc::new(AtomicUsize::new(0));
        let p = progress.clone();
        let out = output.clone();
        let ctx = cc.egui_ctx.clone();
        let (send, receive) = mpsc::channel();
        std::thread::spawn(move || {
            let _ = send.send(prepare(&out, &p));
            ctx.request_repaint();
        });
        let mut photos = State::default();
        photos.all_images = true;
        photos.control = output.clone();
        Self {
            output,
            loading: Some(receive),
            progress,
            photos,
            candidates: vec![],
            targets: vec![],
            metadata: Value::Null,
            error: String::new(),
            ready: None,
            last_start: Instant::now(),
            previous: None,
            samples: Vec::with_capacity(16000),
            reload: None,
            last_reload: -1.,
            reloads: 0,
            refreshes: 0,
            previous_band: None,
            expected: 0,
            gpu: format!("{:?}", render.adapter.get_info()),
            reported: false,
            capture: 0,
            capture_requested: false,
            capture_audits: vec![],
            capture_wait: 0,
            _activity: starmaps_app::user_activity::UserActivity::begin(
                "Test downloaded galaxy LOD transitions in background",
            ),
        }
    }
    fn refresh(&mut self, c: &Candidate) {
        // Republishing immutable samples simulates revalidated source arrival;
        // hashes, original light, catalogue coordinates and radius stay exact.
        if let Some(e) = self.photos.overview.entries.get_mut(&c.pgc) {
            e.source = Arc::new(lod::Source {
                proxy: e.source.proxy,
                points: e.source.points.clone(),
                provider: e.source.provider.clone(),
                hash: e.source.hash.clone(),
                credit: e.source.credit.clone(),
            });
        }
        self.photos.cache_revision += 1;
        self.refreshes += 1;
    }
    fn poll_reload(&mut self, elapsed: f64) {
        if let Some(result) = self.reload.as_ref().and_then(|r| r.try_recv().ok()) {
            self.reload = None;
            self.reloads += 1;
            for (id, entry) in result {
                match entry {
                    Ok(e) => {
                        self.photos.overview.entries.insert(id, e);
                        self.photos.cache_revision += 1;
                    }
                    Err(e) => self.error = e,
                }
            }
        }
        if elapsed >= 0.
            && elapsed < SECONDS
            && elapsed - self.last_reload >= 1.
            && self.reload.is_none()
        {
            self.last_reload = elapsed;
            let targets = self.targets.clone();
            let store = self.photos.store.clone().unwrap();
            let out = self.output.join("derived-thumbnails");
            let (send, receive) = mpsc::channel();
            self.reload = Some(receive);
            std::thread::spawn(move || {
                let result = targets
                    .into_iter()
                    .map(|c| {
                        let id = c.pgc;
                        (
                            id,
                            thumbnails::load_at(&store, &c, Some(&out))
                                .map(overview::model_entry)
                                .map_err(|e| format!("{e:#}")),
                        )
                    })
                    .collect();
                let _ = send.send(result);
            });
        }
    }
    fn save_report(&mut self, completed: bool) {
        let stats = |rows: Vec<&Sample>| {
            let mut times: Vec<_> = rows.iter().map(|r| r.frame_ms).collect();
            times.sort_by(f64::total_cmp);
            let p = |q: f64| {
                times
                    .get(((times.len().saturating_sub(1)) as f64 * q).ceil() as usize)
                    .copied()
                    .unwrap_or(0.)
            };
            json!({"frames":times.len(),"median_ms":p(0.5),"p95_ms":p(0.95),"p99_ms":p(0.99),"max_ms":p(1.),"over_33_ms":times.iter().filter(|v|**v>33.333).count(),"over_50_ms":times.iter().filter(|v|**v>50.).count()})
        };
        let report = json!({"schema":"starmaps.downloaded-galaxy-live.v1","completed":completed,"background_window":true,
            "gpu":self.gpu,"inventory":self.metadata,"error":self.error,"published_expected":self.expected,
            "duration_seconds":SECONDS,"refresh_requests":self.refreshes,"source_reload_batches":self.reloads,"builds":self.photos.lod.builds,
            "timing":"Native start-to-start frame intervals including previous upload/present. Three-second initial warm-up excluded. Initial source validation is preparation; first-time preview and selected-detail reads remain measured. Captures/serialization follow measurement.",
            "all_frames":stats(self.samples.iter().collect()),"baseline":stats(self.samples.iter().filter(|s|s.phase=="overview").collect()),
            "transitions":stats(self.samples.iter().filter(|s|s.crossing).collect()),"pending":stats(self.samples.iter().filter(|s|s.pending).collect()),
            "publication":stats(self.samples.iter().filter(|s|s.published_this_frame).collect()),"captures":self.capture_audits,"frames":self.samples});
        if let Err(e) = std::fs::write(
            self.output.join("report.json"),
            serde_json::to_vec_pretty(&report).unwrap(),
        ) {
            eprintln!("Save report: {e}");
        }
        self.reported = true;
    }
}
impl Drop for Run {
    fn drop(&mut self) {
        if !self.reported {
            self.save_report(false);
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
            self.samples.push(sample);
        }
        if let Some(result) = self.loading.as_ref().and_then(|r| r.try_recv().ok()) {
            self.loading = None;
            match result {
                Ok(i) => {
                    self.photos.store = Some(i.store);
                    self.photos.known_pgcs = Some(i.candidates.iter().map(|c| c.pgc).collect());
                    self.photos.overview.entries = i.entries;
                    self.candidates = i.candidates;
                    self.targets = i.targets;
                    self.metadata = i.metadata;
                }
                Err(e) => {
                    self.error = format!("{e:#}");
                }
            }
        }
        if self.ready.is_none()
            && !self.candidates.is_empty()
            && self.photos.lod.token != 0
            && !self.photos.lod.pending()
        {
            self.expected = self.photos.lod.records.len();
            self.ready = Some(now);
        }
        let elapsed = self
            .ready
            .map(|t| t.elapsed().as_secs_f64() - 3.)
            .unwrap_or(-10.);
        let measured = (0. ..SECONDS).contains(&elapsed);
        let capture_mode = elapsed >= SECONDS;
        self.poll_reload(elapsed);
        egui::SidePanel::left("downloaded-test").exact_width(290.).show(ctx,|ui|{
            ui.heading("Downloaded galaxy shapes");ui.label("Background native-window test");
            ui.label(format!("Validated sources: {}",self.progress.load(Ordering::Relaxed)));
            ui.label(format!("Published shapes: {}",self.photos.lod.records.len()));
            ui.label(format!("Visible: {} · detailed points: {}",self.photos.drawn_images,self.photos.drawn_points));
            ui.label(format!("{:.1}s / {:.0}s · {:.2} ms/frame",elapsed.max(0.),SECONDS,dt*1000.));
            ui.label(format!("Cache builds: {} · revalidated batches: {}",self.photos.lod.builds,self.reloads));
            ui.label("Actual sealed JPEG colours. Estimated 3D depth. Cold/warm preview and selected-detail transitions.");
            if capture_mode {ui.label("Timing complete; capturing transition evidence.");}
            if !self.error.is_empty(){ui.colored_label(Color32::RED,&self.error);}
        });
        let pixel_ratio = ctx.pixels_per_point();
        egui::CentralPanel::default().frame(egui::Frame::NONE.fill(Color32::from_rgb(6,10,15))).show(ctx,|ui|{
            let rect=ui.available_rect_before_wrap();let painter=ui.painter_at(rect);
            if self.targets.is_empty(){return;}
            let cycle=((elapsed-BASELINE).max(0.)/CYCLE) as usize;
            let local=(elapsed-BASELINE).max(0.)%CYCLE;
            let (target_index,diameter,selected)=if capture_mode {
                let d=[10.,20.,80.,128.,10.][self.capture%5];((self.capture/5)*2,d,self.capture%5==3)
            }else{(cycle%4,if local<8.{6.*(256_f64/6.).powf(if local<4.{local/4.}else{(8.-local)/4.})}else if local<10.{80.}else{6.},(8. ..10.).contains(&local))};
            let c=self.targets[target_index.min(3)].clone();
            let radius=c.distance.unwrap()*volume::angular_radius(&c);
            let mut camera=Camera::north_up(c.ra,c.dec);camera.turn(elapsed.max(0.)*0.17,0.5+(elapsed.max(0.)*0.11).sin()*0.4);
            let overview=elapsed<BASELINE&&!capture_mode;
            let pose=Pose {camera,target:if overview{[0.;3]}else{c.centre(false).unwrap()},
                scale:if overview {self.candidates.iter().filter_map(|c|c.distance).fold(0.,f64::max)*1.5}else{1.76*(rect.width().min(rect.height()) as f64)*radius/diameter},perspective:if overview{1.}else{0.}};
            let band=if diameter<14.{0}else if diameter<32.{1}else{2};let current=(c.pgc,band,selected);
            let crossing=!overview&&self.previous_band.is_some_and(|p|p!=current);
            let mut refreshed=false;
            if measured&&(crossing||self.photos.tick%90==0){self.refresh(&c);refreshed=true;}
            self.previous_band=Some(current);
            self.photos.last_probe=Instant::now();let token=self.photos.lod.token;
            let drawn=self.photos.draw(&painter,rect,false,&pose.camera,&self.candidates,&HashSet::new(),&|p|pose.project(p,[rect.width() as f64,rect.height() as f64]),selected.then_some(c.pgc));
            let audit=self.photos.checks.iter().find(|r|r["render_key"].as_u64()==Some(c.pgc)).cloned().unwrap_or(Value::Null);
            let centre_error=self.photos.lod.by_pgc.get(&c.pgc).map(|i|self.photos.lod.records[*i].centre.iter().zip(c.centre(false).unwrap()).map(|(a,b)|(a-b).abs()).fold(0.,f64::max)).unwrap_or(f64::INFINITY);
            let picked=if overview {None}else{self.photos.pick(rect.center())};
            let limit=self.photos.cached.get(&c.pgc).map_or(0,|a|a.model_limit);
            if measured {
                self.previous=Some(Sample {seconds:elapsed,phase:if overview{"overview"}else{"detail_transitions"},frame_ms:0.,draw_ms:self.photos.render_ms,sync_ms:self.photos.lod.foreground_ms,
                    published:self.photos.lod.records.len(),drawn:drawn.len(),proxies:self.photos.drawn_proxies,points:self.photos.drawn_points,pending:self.photos.lod.pending(),published_this_frame:token!=self.photos.lod.token,
                    generation:self.photos.lod.generation,requested_refresh:refreshed,source_reload_batches:self.reloads,target:c.pgc,selected,diameter,
                    representation:audit["representation"].as_str().unwrap_or("missing").into(),model_points:audit["model_points"].as_u64().unwrap_or(0) as usize,
                    cached_limit:limit,target_drawn:drawn.contains(&c.pgc),picked,centre_error,crossing,
                    physical_size:ctx.input(|i|[(i.viewport_rect().width()*pixel_ratio) as u32,(i.viewport_rect().height()*pixel_ratio) as u32])});
            }
            if capture_mode&&!self.capture_requested {
                self.capture_wait+=1;
                if self.capture_wait>=10&&!self.photos.lod.pending()&&(!selected||limit==volume::DETAIL_POINTS) {
                    self.capture_audits.push(json!({"capture":self.capture,"target":c.pgc,"selected":selected,"diameter":diameter,"audit":audit,"picked":picked,"centre_error":centre_error}));
                    ctx.send_viewport_cmd(egui::ViewportCommand::Screenshot(egui::UserData::default()));self.capture_requested=true;
                }
            }
        });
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
                self.output.join(format!("transition-{}.png", self.capture)),
                &bytes,
                image.size[0] as u32,
                image.size[1] as u32,
                image::ColorType::Rgba8,
            );
            self.capture += 1;
            self.capture_requested = false;
            self.capture_wait = 0;
            if self.capture == 10 {
                self.save_report(true);
                ctx.send_viewport_cmd(egui::ViewportCommand::Close);
            }
        }
        ctx.request_repaint();
    }
}

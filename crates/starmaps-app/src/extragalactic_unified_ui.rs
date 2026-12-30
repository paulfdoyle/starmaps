//! One population map, with a single bounded background query worker.
use eframe::{
    egui::{self, Color32, Vec2},
    egui_wgpu, wgpu,
};
use starmaps_app::extragalactic_unified::{
    self as map, Manifest, Named, Record, Scene, Store, View,
};
use starmaps_core::Camera;
#[path = "extragalactic_galaxy_controls.rs"]
mod controls;
#[path = "extragalactic_galaxy_comparison.rs"]
mod comparison;
#[path = "extragalactic_galaxy_navigation.rs"]
mod navigation;
#[path = "extragalactic_galaxy_plane.rs"]
mod plane_guides;
#[path = "extragalactic_galaxy_grid.rs"]
mod grid;
#[path = "extragalactic_galaxy_annotations.rs"]
mod annotations;
#[path = "extragalactic_galaxy_overlays.rs"]
mod overlays;
#[path = "extragalactic_galaxy_evidence.rs"]
mod structure_evidence;
#[path = "extragalactic_galaxy_presentation.rs"]
mod presentation;
#[path = "extragalactic_milky_volume.rs"]
mod milky_volume;
#[path = "extragalactic_structure_guide.rs"]
mod structure_guide;
#[path = "extragalactic_galaxy_motion.rs"]
mod motion;
#[path = "extragalactic_galaxy_continuity.rs"]
pub mod continuity;
use navigation::{Bookmark, Display, Plane, Transition};
use std::{
    sync::{Arc, mpsc},
    time::{Duration, Instant},
};

#[path = "extragalactic_detail_worker.rs"]
mod detail_worker;

enum Request {
    Query(u64, View, bool),
    Detail(u64, Record),
    Retire(Arc<Scene>),
}
enum Event {
    Ready(Arc<Manifest>, Arc<Vec<Named>>),
    Home(Arc<Vec<starmaps_app::extragalactic_model::Particle>>,Arc<milky_volume::Volume>),
    Evidence(anyhow::Result<Arc<starmaps_app::extragalactic_structure::Data>>),
    Natural(Arc<Vec<presentation::Cloud>>),
    Scene(u64, Arc<Scene>),
    Detail(u64, anyhow::Result<serde_json::Value>),
    Error(String),
    CacheStatus(&'static str, serde_json::Value),
}
struct Worker {
    send: mpsc::Sender<Request>,
    receive: mpsc::Receiver<Event>,
}
fn signature() -> String {
    use std::hash::{Hash, Hasher};
    let mut h = std::collections::hash_map::DefaultHasher::new();
    for p in [
        "datasets/extragalactic-render/index.json",
        "datasets/sga-2020/render-source.json",
        "datasets/sga-2020/native-manifest.json",
    ] {
        std::fs::read(starmaps_app::repository().join(p))
            .ok()
            .hash(&mut h);
    }
    for p in [
        "datasets/galaxy_atlas/galaxies.json",
        "datasets/galaxy_atlas/raw/HECATE_v1.1.csv",
    ] {
        if let Ok(m) = std::fs::metadata(starmaps_app::repository().join(p)) {
            m.len().hash(&mut h);
            m.modified().ok().hash(&mut h);
        }
    }
    format!("{:x}", h.finish())
}
impl Worker {
    fn start(ctx: egui::Context) -> Self {
        Self::start_in(
            ctx,
            map::default_cache(),
            std::env::var_os("STARMAPS_UNIFIED_CACHE").is_none(),
        )
    }
    fn start_in(ctx: egui::Context, cache: std::path::PathBuf, automatic: bool) -> Self {
        let (send, receive_requests) = mpsc::channel();
        let (events, receive) = mpsc::channel();
        std::thread::spawn(move || {
            let points=Arc::new(starmaps_app::extragalactic_milky_way::build());
            let volume=Arc::new(milky_volume::build(&points));
            let _=events.send(Event::Home(points,volume));
            let data=starmaps_app::extragalactic_structure::load(
                &starmaps_app::repository().join("datasets/galaxy-structure-evidence/processed/v1")).map(Arc::new);
            let natural=data.as_ref().map(|d|presentation::clouds(d)).unwrap_or_default();
            let _ = events.send(Event::Evidence(data));
            let _ = events.send(Event::Natural(Arc::new(natural)));
            ctx.request_repaint();
            let mut store = None;
            let mut detail_manifest = None;
            let mut details = detail_worker::Lane::start(ctx.clone(), events.clone());
            let mut last_probe = Instant::now() - Duration::from_secs(60);
            let mut source_signature = String::new();
            let mut child: Option<std::process::Child> = None;
            let mut pending = None;
            let mut generation = String::new();
            loop {
                // Pointer and source checks, filesystem reads, cache building,
                // retirement, and row detail reads all stay off the UI thread.
                if last_probe.elapsed() >= Duration::from_secs(5) {
                    last_probe = Instant::now();
                    let pointer = std::fs::read(cache.join("index.json")).unwrap_or_default();
                    let next = String::from_utf8_lossy(&pointer).into_owned();
                    if next != generation && !next.is_empty() {
                        match Store::open(&cache) {
                            Ok(s) => {
                                let metadata=Arc::new(s.manifest.clone());
                                detail_manifest=Some(metadata.clone());
                                let _ = events.send(Event::Ready(
                                    metadata,
                                    Arc::new(s.named.clone()),
                                ));
                                store = Some(s);
                                generation = next;
                                ctx.request_repaint();
                            }
                            Err(e) => {
                                let _ = events.send(Event::Error(format!("Map index: {e:#}")));
                            }
                        }
                    }
                    if child.is_none() && automatic {
                        let current = signature();
                        if current != source_signature {
                            let root = starmaps_app::repository();
                            let _ = std::fs::create_dir_all(&cache);
                            let log = std::fs::File::create(cache.join("prepare.log"));
                            let mut command =
                                std::process::Command::new(root.join(".venv/bin/python"));
                            command
                                .arg(root.join("scripts/build_unified_galaxy_map.py"))
                                .arg("--output")
                                .arg(&cache)
                                .current_dir(&root)
                                .stdin(std::process::Stdio::null());
                            if let Ok(file) = log {
                                if let Ok(copy) = file.try_clone() {
                                    command.stdout(file).stderr(copy);
                                }
                            }
                            match command.spawn() {
                                Ok(c) => {
                                    child = Some(c);
                                    source_signature = current;
                                }
                                Err(e) => {
                                    let _ = events.send(Event::Error(format!(
                                        "Background map preparation: {e}"
                                    )));
                                }
                            }
                        }
                    }
                }
                if let Some(c) = &mut child {
                    if let Ok(Some(status)) = c.try_wait() {
                        child = None;
                        last_probe = Instant::now() - Duration::from_secs(10);
                        if !status.success() {
                            let _=events.send(Event::Error("Catalogue preparation paused: source storage may be unavailable. Reconnect storage and use Retry preparation. The last valid map is retained.".into()));
                        }
                        ctx.request_repaint();
                    }
                }
                match receive_requests.recv_timeout(Duration::from_millis(25)) {
                    Ok(Request::Query(id, v, natural)) => pending = Some((id, v, natural)),
                    Ok(Request::Detail(id, r)) => {
                        if let Some(m) = &detail_manifest { details.schedule(id,r,m.clone()); }
                    }
                    Ok(Request::Retire(old)) => drop(old),
                    Err(mpsc::RecvTimeoutError::Disconnected) => {
                        if let Some(mut c) = child {
                            let _ = c.kill();
                            let _ = c.wait();
                        }
                        break;
                    }
                    Err(mpsc::RecvTimeoutError::Timeout) => {}
                }
                // Coalesce camera requests before starting disk work. There is
                // at most one running query and one latest desired viewport.
                while let Ok(request) = receive_requests.try_recv() {
                    match request {
                        Request::Query(id, v, natural) => pending = Some((id, v, natural)),
                        Request::Detail(id, r) => {
                            if let Some(m) = &detail_manifest { details.schedule(id,r,m.clone()); }
                        }
                        Request::Retire(old) => drop(old),
                    }
                }
                details.flush();
                if let (Some((id, v, natural)), Some(s)) = (pending.take(), store.as_mut()) {
                    match if natural {s.query_natural(&v)}else{s.query(&v)} {
                        Ok(scene) => {
                            let _ = events.send(Event::Scene(id, Arc::new(scene)));
                            let _ = events.send(Event::CacheStatus("spatial",s.cache_audit()));
                        }
                        Err(e) => {
                            let _ = events.send(Event::Error(format!("Map query: {e:#}")));
                        }
                    }
                    ctx.request_repaint();
                }
            }
        });
        Self { send, receive }
    }
}
#[derive(Clone, Copy, PartialEq)]
pub enum Action {
    None,
    Photos,
    Native(&'static str),
}
pub struct State {
    worker: Option<Worker>,
    cache_stats: serde_json::Value,
    pub error: String,
    manifest: Option<Arc<Manifest>>,
    named: Arc<Vec<Named>>,
    scene: Option<Arc<Scene>>,
    camera: Camera,
    target: [f64; 3],
    scale: f64,
    mask: u8,
    nearest: bool,
    local_volume: bool,
    revision: u64,
    applied: u64,
    inflight: bool,
    dirty: bool,
    last_request: Instant,
    token: u64,
    selected: Option<u64>,
    selected_record: Option<Record>,
    inspector_open: bool,
    search_open: bool,
    search_focus: bool,
    comparison: comparison::Comparison,
    label_hits: Vec<(egui::Rect, Option<Named>)>,
    annotation_checks: Vec<serde_json::Value>,
    annotation_memory: annotations::Memory,
    selection_check: Option<serde_json::Value>,
    detail: Option<serde_json::Value>,
    detail_pending: bool,
    detail_epoch: u64,
    query: String,
    gpu_bytes: Arc<Vec<u8>>,
    photos: crate::galaxy_images_ui::State,
    fit_nearest: bool,
    pub plot_rect: [f32; 4],
    focus_label: String,
    focus_key: Option<u64>,
    history: Vec<Bookmark>,
    flight: Option<Transition>,
    return_scale: Option<f64>,
    grid: bool,
    grid_plane: Plane,
    depth: bool,
    depth_auto: bool,
    thickness: f64,
    slice_offset: f64,
    slice_plane: Plane,
    display: Display,
    labels: bool,
    legend: bool,
    nearby_quality: bool,
    initial_home: bool,
    framing_width: Option<f64>,
    home_points: Arc<Vec<starmaps_app::extragalactic_model::Particle>>,
    home_drawn: usize,
    home_light_points: usize,
    plane_guides_drawn: usize,
    plane_height_checks: Vec<serde_json::Value>,
    guide:structure_guide::Guide,
    motion:motion::Motion,
    home_volume:Option<Arc<milky_volume::Volume>>,
    labelled_objects: Vec<String>,
    evidence_settings: structure_evidence::Settings,
    structure_data: Option<Arc<starmaps_app::extragalactic_structure::Data>>,
    structure_pending: bool,
    structure_error: String,
    tracers_drawn: usize,
    natural_clouds: Arc<Vec<presentation::Cloud>>,
    natural_pending: bool,
    natural_clouds_drawn: usize,
}
impl Default for State {
    fn default() -> Self {
        Self {
            worker: None,
            cache_stats: serde_json::json!({}),
            error: String::new(),
            manifest: None,
            named: Arc::new(vec![]),
            scene: None,
            camera: comparison::camera(),
            target: starmaps_app::extragalactic_milky_way::centre(),
            scale: 0.066,
            mask: 15,
            nearest: false,
            local_volume: false,
            revision: 1,
            applied: 0,
            inflight: false,
            dirty: true,
            last_request: Instant::now() - Duration::from_secs(10),
            token: 1 << 62,
            selected: None,
            selected_record: None,
            inspector_open: false,
            search_open: false,
            search_focus: false,
            comparison: Default::default(),
            label_hits: vec![],
            annotation_checks: vec![],
            annotation_memory: Default::default(),
            selection_check: None,
            detail: None,
            detail_pending: false,
            detail_epoch: 0,
            query: String::new(),
            gpu_bytes: Arc::new(vec![]),
            photos: {
                let mut p = crate::galaxy_images_ui::State::default();
                p.all_images = false;
                p.detail_batch_limit = 2;
                p.point_budget = 240_000;
                p
            },
            fit_nearest: false,
            plot_rect: [0.; 4],
            focus_label: "Local Group neighbourhood".into(),
            focus_key: None,
            history: vec![],
            flight: None,
            return_scale: None,
            grid: true,
            grid_plane: Plane::Galactic,
            depth: false,
            depth_auto: true,
            thickness: 0.3,
            slice_offset: 0.,
            slice_plane: Plane::View,
            display: Display::Both,
            labels: true,
            legend: true,
            nearby_quality: true,
            initial_home: true,
            framing_width: None,
            home_points: Arc::new(vec![]),
            home_drawn: 0,
            home_light_points: 0,
            plane_guides_drawn: 0,
            plane_height_checks: vec![],
            guide:{let mut g=structure_guide::Guide::default();g.enabled=false;g.regions=false;g},
            motion:Default::default(),
            home_volume:None,
            labelled_objects: vec![],
            evidence_settings: Default::default(), structure_data: None,
            structure_pending: true, structure_error: String::new(), tracers_drawn: 0,
            natural_clouds: Arc::new(vec![]), natural_pending: true, natural_clouds_drawn: 0,
        }
    }
}
impl State {
    pub fn ready(&self) -> bool {
        self.scene.is_some() && !self.dirty && !self.inflight && !self.structure_pending && !self.natural_pending && self.photos.foreground_ready() && !self.motion.loading()
    }
    pub fn cached_bytes(&self) -> usize {
        if self.worker.is_none() {
            return 0;
        }
        self.motion.cached_bytes()+self.home_volume.as_ref().map_or(0,|v|v.rgba.len()*2)+self.natural_clouds.iter().map(presentation::Cloud::bytes).sum::<usize>() + self.structure_data.as_ref().map_or(0, |d|d.bytes()) + self.home_points.capacity()
            * std::mem::size_of::<starmaps_app::extragalactic_model::Particle>()
            + self.cache_stats["spatial"]["resident_bytes"].as_u64().map(|n|n as usize)
                .unwrap_or_else(||self.manifest.as_ref().map_or(0,|m|m.nodes*256)+34*1024*1024)
            + self.cache_stats["detail"]["resident_bytes"].as_u64().unwrap_or(0) as usize
            + self.gpu_bytes.len()
            + self.scene.as_ref().map_or(0, |s| {
                s.bytes.capacity() + s.items.capacity() * std::mem::size_of::<map::Item>()
            })
    }
    pub fn image_cache_bytes(&self) -> usize {
        self.photos.cached_bytes()
    }
    pub fn image_gpu_active(&self) -> bool {
        self.photos.uses_gpu_cache()
    }
    pub fn release_image_cache(&mut self) {
        self.photos.release_cache();
    }
    pub fn release_cache(&mut self) {
        if let (Some(s), Some(w)) = (self.scene.take(), &self.worker) {
            let _ = w.send.send(Request::Retire(s));
        }
        self.gpu_bytes = Arc::new(vec![]);
        self.home_volume=None;self.home_points=Arc::new(vec![]);
        self.motion.release_cache();
        self.worker = None;
        self.manifest = None;
        self.inflight = false;
        self.changed();
    }
    fn changed(&mut self) {
        self.revision = self.revision.wrapping_add(1);
        self.dirty = true;
    }
    fn select(&mut self, id: u64) {
        if self.selected != Some(id) {
            self.selected = Some(id);
            self.detail = None;
            self.detail_pending = false;
            self.detail_epoch = self.detail_epoch.wrapping_add(1);
        }
    }
    fn poll(&mut self, ctx: &egui::Context) {
        if self.worker.is_none() {
            self.worker = Some(Worker::start(ctx.clone()));
        }
        let mut events = vec![];
        if let Some(w) = &self.worker {
            while let Ok(e) = w.receive.try_recv() {
                events.push(e);
            }
        }
        for event in events {
            match event {
                Event::Home(points,volume) => {self.home_points = points;self.home_volume=Some(volume);},
                Event::Ready(m, n) => {
                    if self.manifest.as_ref().is_some_and(|old|old.generation!=m.generation){self.remap_history(&n);}
                    let old_pgc = self.selected.and_then(|id| {
                        self.named
                            .iter()
                            .find(|n| n.variants.iter().any(|v| v.id == id))
                            .map(|n| n.pgc)
                    });
                    let selection = if self.focus_key==Some(0) && self.selected.is_some() {Some(u64::MAX)} else if self
                        .manifest
                        .as_ref()
                        .is_some_and(|old| old.generation == m.generation)
                    {
                        self.selected
                    } else {
                        old_pgc
                            .and_then(|pgc| n.iter().find(|n| n.pgc == pgc))
                            .and_then(|n| {
                                n.variants
                                    .iter()
                                    .find(|v| v.masks & (1 << (self.mask & 7)) != 0)
                            })
                            .map(|v| v.id)
                    };
                    self.manifest = Some(m);
                    self.named = n;
                    self.photos
                        .use_prepared_atlas(self.named.iter().map(|n| n.pgc));
                    self.error.clear();
                    self.inflight = false;
                    self.selected = selection;
                    if let Some(record)=&mut self.selected_record {
                        if Some(record.id)!=selection {
                            if let Some(v)=self.named.iter().flat_map(|n|&n.variants).find(|v|Some(v.id)==selection) {
                                record.id=v.id;record.xyz=v.xyz;record.locator=v.locator;record.source=v.source;record.masks=v.masks;
                            }else{self.selected_record=None;}
                        }
                    }
                    self.detail = None;
                    self.detail_pending = false;
                    self.detail_epoch = self.detail_epoch.wrapping_add(1);
                    self.changed();
                }
                Event::Scene(id, s) => {
                    self.inflight = false;
                    if id >= self.applied
                        && s.nearby_quality == self.nearby_quality
                        && s.mask == self.mask
                        && s.nearest == self.nearest
                        && s.local_volume == self.local_volume
                        && self
                            .manifest
                            .as_ref()
                            .is_some_and(|m| m.generation == s.generation)
                    {
                        self.applied = id;
                        if let Some(selected)=self.selected {
                            if let Some(r)=s.resolved.iter().find(|r|r.record.id==selected) {
                                let mut record=r.record.clone();record.radius=r.radius;self.selected_record=Some(record);
                            }
                        }
                        self.dirty = id != self.revision;
                        self.token = self.token.wrapping_add(1);
                        self.gpu_bytes = Arc::new(s.bytes.clone());
                        if self.fit_nearest {
                            self.fit_nearest = false;
                            self.target = starmaps_app::extragalactic_milky_way::centre();
                            self.scale = s
                                .items
                                .iter()
                                .map(|i| starmaps_app::extragalactic_milky_way::distance(i.xyz))
                                .fold(0., f64::max)
                                .max(0.1)
                                * 1.12;
                            self.changed();
                        }
                        if let Some(old) = self.scene.replace(s) {
                            let _ = self
                                .worker
                                .as_ref()
                                .unwrap()
                                .send
                                .send(Request::Retire(old));
                        }
                    } else {
                        let _ = self.worker.as_ref().unwrap().send.send(Request::Retire(s));
                    }
                }
                Event::Detail(epoch, result) => {
                    if self.detail_epoch == epoch {
                        self.detail_pending = false;
                        match result {
                            Ok(d) => {
                                if self.focus_label == "Catalogue galaxy" {
                                    if let Some(name) = d["native_name"]
                                        .as_str()
                                        .filter(|s| !s.is_empty())
                                        .or_else(|| d["native_id"].as_str())
                                    {
                                        self.focus_label = name.into();
                                    }
                                }
                                self.detail = Some(d);
                            }
                            Err(e) => self.error = format!("Galaxy details: {e:#}"),
                        }
                    }
                }
                Event::Natural(clouds) => {self.natural_clouds=clouds;self.natural_pending=false;}
                Event::Evidence(result) => {
                    self.structure_pending=false;
                    match result {Ok(data)=>{self.structure_data=Some(data);self.structure_error.clear();},
                        Err(e)=>self.structure_error=format!("3D tracers unavailable: {e:#}")}
                }
                Event::CacheStatus(key,value) => { self.cache_stats[key]=value; }
                Event::Error(e) => {
                    self.error = e;
                    self.inflight = false;
                }
            }
        }
        if self.detail.is_none() && !self.detail_pending && self.focus_key != Some(0) {
            if let (Some(id), Some(s), Some(w)) = (self.selected, &self.scene, &self.worker) {
                if s.mask == self.mask
                    && self
                        .manifest
                        .as_ref()
                        .is_some_and(|m| m.generation == s.generation)
                {
                    if let Some(r) = s
                        .items
                        .iter()
                        .filter_map(|i| i.record.as_ref())
                        .chain(s.resolved.iter().map(|r| &r.record))
                        .find(|r| r.id == id)
                    {
                        self.detail_pending = true;
                        let _ = w.send.send(Request::Detail(self.detail_epoch, r.clone()));
                    }
                }
            }
        }
    }
    pub fn audit(&self) -> serde_json::Value {
        serde_json::json!({"view":"integrated_galaxy_map","cache_stats":self.cache_stats,"generation":self.manifest.as_ref().map(|m|&m.generation),
        "source_mask":self.mask,"nearest_1000":self.nearest,"local_volume":self.local_volume,"target_mpc":self.target,"view_scale_mpc":self.scale,
        "camera_rows":self.camera.rows,"plot_rect":self.plot_rect,"query_pending":self.inflight,"source_refresh_off_thread":true,
        "scene":self.scene.as_ref().map(|s|serde_json::json!({"active_source_mask":s.mask,"eligible_linked_entries":s.total,"represented_entries":s.represented,"draw_instances":s.bytes.len()/16,
            "query_ms":s.elapsed_ms,"leaf_bytes":s.leaf_bytes,"resolved_shapes":s.resolved.len(),"coarse_positions_approximate":!s.sampled_positions,"actual_position_sampling":s.sampled_positions})),
        "milky_way_representation":{"method":if self.comparison.enabled{"physical-scale point light model"}else{"continuous emissive 3D model volume"},"estimated":true,"draw_calls":self.home_drawn,"point_glyphs":self.home_light_points,"grid":milky_volume::SIZE,"cached_volume_bytes":self.home_volume.as_ref().map_or(0,|v|v.rgba.len()),"source_samples":self.home_volume.as_ref().map_or(0,|v|v.samples)},"structure_guide":self.guide_audit(),"motion":self.motion_audit(),"photos":self.photos.audit(),"structure_evidence":self.evidence_audit(),"annotations":self.annotation_checks,"selection_highlight":self.selection_check,"plane_guides":{"drawn":self.plane_guides_drawn,"reference":"Milky Way-centred, aligned to grid plane","checks":self.plane_height_checks},"comparison":{"enabled":self.comparison.enabled,"catalogue_context":self.comparison.catalogue,"distances":self.comparison.distances,"physical_sizes":true,"inspector_open":self.inspector_open},"navigation":self.navigation_audit(),"error":self.error})
    }
    pub fn show(&mut self, ctx: &egui::Context, format: wgpu::TextureFormat) -> Action {
        ctx.data_mut(|d|d.insert_temp(egui::Id::new("mw-volume-format"),format));
        self.tick_flight();
        self.poll(ctx);
        self.photos.poll(ctx);
        let action = self.controls(ctx);
        self.poll_motion(ctx);
        if !ctx.wants_keyboard_input() {
            if ctx.input(|i| i.key_pressed(egui::Key::Home)) {
                self.landmark(0);
            }
            if ctx.input(|i| i.key_pressed(egui::Key::Backspace)) {
                self.back();
            }
        }
        if let Some(id) = self.selected {
            egui::SidePanel::right("integrated-galaxy-inspector")
                .default_width(340.).resizable(true).show_animated(ctx, self.inspector_open, |ui| {
                egui::ScrollArea::vertical().show(ui, |ui| {
                    ui.horizontal(|ui|{ui.heading(&self.focus_label); if ui.small_button("×").on_hover_text("Hide information; keep orbiting this galaxy").clicked(){self.inspector_open=false;}});
                    self.comparison_facts(ui);
                    if self.focus_key == Some(0) {
                        ui.label("Milky Way structural reference");
                        if self.evidence_settings.scientific {self.evidence_description(ui, "MW");}
                        ui.small("Illustrative disc/bar/arms are optional under View. They are separate from distance tracers and are not a measured full-Galaxy census.");
                    } else {
                        let resolved = self.scene.as_ref().and_then(|s|
                            s.resolved.iter().find(|r| r.record.id == id)).cloned();
                        let shape = resolved.as_ref().and_then(|r|
                            r.shape.iter().chain(r.alternate_shape.iter())
                                .find(|s| self.photos.model_cached(s.render_key))
                                .or_else(|| r.shape.iter().chain(r.alternate_shape.iter())
                                    .find(|s| self.photos.available(s.render_key)))).cloned();
                        if let Some(shape) = shape {
                            let candidate = crate::galaxy_images_ui::Candidate {
                                pgc: shape.render_key, native_pgc: Some(shape.pgc),
                                ra: shape.ra, dec: shape.dec,
                                distance: resolved.as_ref().map(|r|
                                    r.record.xyz.iter().map(|v| v * v).sum::<f64>().sqrt()),
                                units: "Mpc", semi_major_arcmin: shape.major,
                            };
                            self.photos.request_inspection(&candidate, ctx);
                            self.photos.inspect_presentation(ui, shape.render_key,self.evidence_settings.scientific);
                            if let Some(host)=match shape.pgc {17223=>Some("LMC"),3085=>Some("SMC"),_=>None}{
                                if self.evidence_settings.scientific {self.evidence_description(ui,host);}
                                else {ui.small("The source photograph sets the light footprint and colour. Internal depth is unresolved; calibrated stellar-distance tracers are available under Accuracy & estimates.");}
                            }
                            if ui.button("Match photograph orientation").clicked() {
                                self.animate(starmaps_app::extragalactic_camera::Pose {
                                    camera: Camera::north_up(shape.ra, shape.dec), ..self.pose()
                                });
                            }
                        } else if self.inflight || self.dirty || self.flight.is_some() {
                            ui.label("Preparing this galaxy's photograph…");
                            ui.small("The catalogue view is refining around the selected object.");
                        } else {
                            ui.strong("No linked source photograph");
                            ui.label("This object is shown by its catalogue centre, not a reconstructed 3D galaxy.");
                            ui.small("No internal depth or member-star structure is measured here. Other light patches in the scene belong to neighbouring catalogue objects; they are not a model of this selection.");
                        }
                        ui.separator();
                        let measurements=|ui:&mut egui::Ui| {
                        ui.strong("Catalogue measurements");
                        if let Some(d) = &self.detail {
                            for (label, key) in [("Position source", "source"),
                                ("Native ID", "native_id"), ("Observer distance (Mpc)", "distance_mpc"),
                                ("Reported distance error (Mpc)", "error_mpc"), ("Method", "native_method")] {
                                ui.label(format!("{label}: {}", d[key].as_str().map(str::to_owned)
                                    .unwrap_or_else(|| d[key].to_string())));
                            }
                            ui.small("Distance uncertainty locates the galaxy centre; it is not the galaxy's physical depth.");
                        } else { ui.small(if self.detail_pending {"Loading catalogue measurements…"} else {"Additional catalogue measurements are unavailable; adopted position and size are shown above."}); }
                        };
                        if self.evidence_settings.scientific {measurements(ui);}
                        else {ui.collapsing("Catalogue details",measurements);}
                    }
                    ui.separator();
                    if ui.small_button("Hide information").clicked() { self.inspector_open=false; }
                });
            });
        }
        egui::CentralPanel::default()
            .frame(egui::Frame::NONE.fill(Color32::from_rgb(6, 10, 16)))
            .show(ctx, |ui| {
                let (response, painter) =
                    ui.allocate_painter(ui.available_size(), egui::Sense::click_and_drag());
                let rect = response.rect;
                let size = [rect.width() as f64, rect.height() as f64];
                if self.plot_rect[2..] != [rect.width(), rect.height()] {
                    self.changed();
                }
                self.plot_rect = [rect.min.x, rect.min.y, rect.width(), rect.height()];
                if let Some(w) = self.framing_width.take() {
                    if let Some(f) = &mut self.flight {
                        f.to.scale = navigation::scale_for_width(w, size);
                    }
                }
                if self.initial_home {
                    self.scale = navigation::scale_for_width(if self.comparison.enabled {comparison::WIDTH_MPC} else {presentation::HOME_WIDTH_MPC}, size);
                    if self.scene.is_some() {
                        self.initial_home = false;
                    }
                    self.changed();
                }
                if response.dragged() {
                    self.tick_flight();
                    self.flight = None;
                    let delta = ctx.input(|i| i.pointer.delta());
                    let pan = response.dragged_by(egui::PointerButton::Secondary)
                        || response.dragged_by(egui::PointerButton::Middle)
                        || ctx.input(|i| i.modifiers.shift);
                    if pan {
                        let per = self.scale / (size[0].min(size[1]) * 0.44);
                        for k in 0..3 {
                            self.target[k] -= per
                                * (self.camera.rows[0][k] * delta.x as f64
                                    + self.camera.rows[1][k] * delta.y as f64);
                        }
                    } else {
                        self.camera
                            .turn(delta.x as f64 * 0.004, -delta.y as f64 * 0.004);
                    }
                    self.changed();
                    ctx.request_repaint();
                }
                if response.hovered() {
                    let wheel = ctx.input(|i| i.raw_scroll_delta.y) as f64;
                    if wheel != 0. {
                        self.zoom(wheel);
                        ctx.request_repaint();
                    }
                }
                if self.dirty
                    && !self.inflight
                    && self.manifest.is_some()
                    && self.last_request.elapsed() >= Duration::from_millis(80)
                    && size[0] > 0.
                    && size[1] > 0.
                {
                    let v = View {
                        camera: self.camera.clone(),
                        target: self.target,
                        scale: self.scale,
                        size,
                        mask: self.mask,
                        nearest: self.nearest,
                        local_volume: self.local_volume,
                        slice: self.active_slice(),
                        nearby_quality: self.nearby_quality,
                    };
                    let _ = self
                        .worker
                        .as_ref()
                        .unwrap()
                        .send
                        .send(Request::Query(self.revision, v, !self.evidence_settings.scientific));
                    self.inflight = true;
                    self.last_request = Instant::now();
                }
                let camera = self.camera.clone();
                let target = self.target;
                let scale = self.scale;
                let project = |v| {
                    starmaps_app::extragalactic_catalogue::project(
                        &camera, v, target, size, scale, false, 60.,
                    )
                };
                let mut annotation_layout=annotations::Layout::new(rect);
                if !self.evidence_settings.universe {self.draw_grid(&painter, rect, &project, &mut annotation_layout);}
                self.draw_plane_guides(&painter,rect,&project,&mut annotation_layout);
                if let Some(s) = self.scene.clone().filter(|_|!self.evidence_settings.universe) {
                    let current = self
                        .manifest
                        .as_ref()
                        .is_some_and(|m| m.generation == s.generation)
                        && s.mask == self.mask;
                    let scene_selected = if current { self.selected } else { None };
                    let mut uniforms = Vec::with_capacity(24);
                    for row in camera.rows {
                        uniforms.extend(row.map(|v| v as f32));
                        uniforms.push(0.);
                    }
                    uniforms[3]=if self.evidence_settings.scientific {0.}else{1.};
                    uniforms.extend(target.map(|v| v as f32));
                    uniforms.push(scale as f32);
                    uniforms.extend([
                        rect.width(),
                        rect.height(),
                        0.,
                        60_f32.to_radians(),
                        0.65,
                        if self.comparison.enabled {0.5}else{0.8},
                        0.,
                        1.,
                    ]);
                    if !self.quiet_comparison() { painter.add(egui_wgpu::Callback::new_paint_callback(
                        rect,
                        crate::extragalactic_gpu::Points {
                            token: self.token,
                            bytes: self.gpu_bytes.clone(),
                            uniforms,
                            format,
                            fast_points: false,
                            density: self.evidence_settings.scientific && self.display != Display::Galaxies,
                            prepare_async: Some(ctx.clone()),
                        },
                    )); }
                    let mut candidates = vec![];
                    let mut centres = std::collections::HashMap::new();
                    let mut selected_key = None;
                    if !self.evidence_settings.scientific || self.display != Display::Structure {
                        let slice = self.active_slice();
                        let mut resolved=s.resolved.iter().collect::<Vec<_>>();
                        resolved.sort_by(|a,b| {
                            let priority=|r:&&map::Resolved|if scene_selected==Some(r.record.id){0}else if starmaps_core::dot(r.record.xyz,r.record.xyz)<=25.{1}else{2};
                            priority(&a).cmp(&priority(&b)).then_with(||starmaps_core::dot(a.record.xyz,a.record.xyz).total_cmp(&starmaps_core::dot(b.record.xyz,b.record.xyz)))
                        });
                        for r in resolved {
                            if !self.comparison_allows(r.shape.as_ref().map(|s|s.pgc)) && Some(r.record.id)!=self.selected {continue;}
                            if slice.as_ref().is_some_and(|s| !s.contains(r.record.xyz)) {
                                continue;
                            }
                            let Some(xy) = project(r.record.xyz) else {
                                continue;
                            };
                            let at = rect.min + Vec2::new(xy[0] as f32, xy[1] as f32);
                            let mut has_photo_model = false;
                            if let Some(shape) = r
                                .shape
                                .iter()
                                .chain(r.alternate_shape.iter())
                                .find(|s| self.photos.available(s.render_key))
                            {
                                let rim = std::array::from_fn(|k| {
                                    r.record.xyz[k] + camera.rows[0][k] * r.radius
                                });
                                let diameter =
                                    project(rim).map_or(0., |p| (p[0] - xy[0]).abs() * 2.);
                                if (diameter*self.image_boost(diameter) > 0.5 || scene_selected == Some(r.record.id))
                                    && rect.expand((diameter*self.image_boost(diameter)).max(64.)as f32).contains(at)
                                {
                                    has_photo_model = self.photos.model_cached(shape.render_key);
                                    let distance =
                                        r.record.xyz.iter().map(|v| v * v).sum::<f64>().sqrt();
                                    candidates.push(crate::galaxy_images_ui::Candidate {
                                        pgc: shape.render_key,
                                        native_pgc: Some(shape.pgc),
                                        ra: shape.ra,
                                        dec: shape.dec,
                                        distance: Some(distance),
                                        units: "Mpc",
                                        semi_major_arcmin: shape.major,
                                    });
                                    centres.insert(shape.render_key, r.record.xyz);
                                    if scene_selected == Some(r.record.id) {
                                        selected_key = Some(shape.render_key);
                                    }
                                }
                            }
                            if !has_photo_model {
                                draw_shape(&painter, rect, &camera, &project, r);
                            }
                        }
                        self.photos.comparison_points=self.comparison.enabled;
                        self.photos.draw_integrated(
                            &painter,
                            rect,
                            &camera,
                            &candidates,
                            centres,
                            &project,
                            selected_key,
                            self.evidence_settings.readable_images && !self.comparison.enabled,
                        );
                    } else {
                        self.photos.pause_geometry(ctx);
                    }
                    if !current || s.slice != self.active_slice() {
                        painter.text(
                            rect.left_top() + Vec2::new(12., 58.),
                            egui::Align2::LEFT_TOP,
                            "Updating selection · previous scene retained",
                            egui::FontId::proportional(11.),
                            Color32::YELLOW,
                        );
                    }
                }
                self.draw_comparison_guides(&painter, rect, &project, &mut annotation_layout);
                self.draw_home(&painter, rect, &project);
                self.draw_natural_clouds(&painter, rect, &project);
                self.draw_evidence(&painter, rect, &project);
                self.draw_guide_regions(&painter,rect,&project);
                self.draw_motion(&painter,rect,&project);
                self.draw_science_key(&painter, rect);
                self.draw_image_scale(&painter,rect);
                self.draw_universe(&painter, rect, &project);
                self.draw_selection_highlight(&painter,rect,&project);
                let named_hits = if self.evidence_settings.universe {vec![]} else {self.draw_labels(&painter, rect, &project, &mut annotation_layout)};
                self.annotation_checks.clear();
                for placed in annotation_layout.paint(&painter,&mut self.annotation_memory) {
                    let kind=match &placed.kind {annotations::Kind::Galaxy(_)=>"galaxy",annotations::Kind::Height=>"height",annotations::Kind::Grid=>"grid",annotations::Kind::Context=>"region",annotations::Kind::Measurement=>"measurement"};
                    self.annotation_checks.push(serde_json::json!({"id":placed.id.value(),"text":placed.text,"kind":kind,"selected":placed.selected,"opacity":placed.opacity,"slot":placed.slot,"relocation_pixels":placed.relocation_pixels,"bounds":[placed.bounds.left(),placed.bounds.top(),placed.bounds.right(),placed.bounds.bottom()]}));
                    match placed.kind {
                        annotations::Kind::Galaxy(named)=>{self.labelled_objects.push(placed.text); self.label_hits.push((placed.bounds.expand(2.),named));},
                        annotations::Kind::Context=>self.labelled_objects.push(placed.text),
                        _=>{}
                    }
                }
                if let Some(pointer)=response.hover_pos() {
                    let label=self.label_hits.iter().find(|(r,_)|r.contains(pointer)).map(|(_,n)|n);
                    let near=named_hits.iter().filter(|(p,_)|p.distance(pointer)<20.)
                        .min_by(|a,b|a.0.distance(pointer).total_cmp(&b.0.distance(pointer))).map(|(_,n)|n);
                    if let Some(n)=label.or(near) {
                        ctx.set_cursor_icon(egui::CursorIcon::PointingHand);
                        let name=n.as_ref().map_or("Milky Way",|n|n.label.as_str());
                        response.clone().on_hover_text(format!("{name} · click to approach · drag to orbit"));
                    }
                }

                if response.clicked() && self.flight.is_none() {
                    if let Some(click) = response.interact_pointer_pos() {
                        let mw = starmaps_app::extragalactic_milky_way::centre();
                        let mw_hit = project(mw)
                            .zip(project(std::array::from_fn(|k| {
                                mw[k]
                                    + camera.rows[0][k]
                                        * starmaps_app::extragalactic_milky_way::RADIUS_MPC
                            })))
                            .map_or(22., |(a, b)| {
                                {let diameter=(a[0]-b[0]).hypot(a[1]-b[1]);
                                    (diameter*self.image_boost(diameter)).clamp(22.,160.) as f32}
                            });
                        let label_pick=self.label_hits.iter().find(|(r,_)|r.contains(click)).map(|(_,n)|(click,n.clone()));
                        let named = label_pick.as_ref().or_else(||named_hits
                            .iter()
                            .filter(|(p, n)| {
                                p.distance(click) < if n.is_none() { mw_hit } else { 22. }
                            })
                            .min_by(|a, b| a.0.distance(click).total_cmp(&b.0.distance(click))));
                        let photo_pick=self.photos.pick(click).filter(|_|label_pick.is_none()).and_then(|key|self.scene.as_ref().and_then(|s|s.resolved.iter().find(|r|r.shape.iter().chain(r.alternate_shape.iter()).any(|shape|shape.render_key==key))).cloned());
                        if let Some(r)=photo_pick {
                            let shape=r.shape.iter().chain(r.alternate_shape.iter()).find(|shape|self.photos.available(shape.render_key));
                            let key=shape.map(|s|s.pgc);
                            let label=self.named.iter().find(|n|Some(n.pgc)==key).map_or("Catalogue galaxy".into(),|n|n.label.clone());
                            self.focus(r.record,label,key,r.radius);
                        }else if let Some((_, Some(n))) = named {
                            self.focus_named(n.clone());
                        } else if matches!(named, Some((_, None))) {
                            let centre = starmaps_app::extragalactic_milky_way::centre();
                            let radius = starmaps_app::extragalactic_milky_way::RADIUS_MPC;
                            self.focus(
                                Record {
                                    xyz: centre,
                                    radius,
                                    id: u64::MAX,
                                    locator: 0,
                                    masks: 0,
                                    source: 0,
                                    method: 0,
                                    nearest: false,
                                    members: 0,
                                },
                                "Milky Way".into(),
                                Some(0),
                                radius,
                            );
                        } else if let Some(s) = self.scene.clone().filter(|s| {
                            self.manifest
                                .as_ref()
                                .is_some_and(|m| m.generation == s.generation)
                                && s.mask == self.mask
                        }) {
                            let slice = self.active_slice();
                            let mut best = 1.;
                            let mut picked = None;
                            for item in &s.items {
                                if self.quiet_comparison() {continue;}
                                if slice.as_ref().is_some_and(|s| !s.contains(item.xyz)) {
                                    continue;
                                }
                                if let Some(p) = project(item.xyz) {
                                    let at = rect.min + Vec2::new(p[0] as f32, p[1] as f32);
                                    let rim = std::array::from_fn(|k| {
                                        item.xyz[k] + camera.rows[0][k] * item.radius
                                    });
                                    let radius = project(rim)
                                        .map_or(10., |q| (q[0] - p[0]).hypot(q[1] - p[1]))
                                        .clamp(10., 100.)
                                        as f32;
                                    let d = at.distance(click) / radius;
                                    if d < best {
                                        best = d;
                                        picked = Some(item);
                                    }
                                }
                            }
                            if let Some(item) = picked {
                                if let Some(r) = &item.record {
                                    let key = s
                                        .resolved
                                        .iter()
                                        .find(|x| x.record.id == r.id)
                                        .and_then(|x| x.shape.as_ref())
                                        .map(|x| x.render_key);
                                    let label = self
                                        .named
                                        .iter()
                                        .find(|n| n.variants.iter().any(|v| v.id == r.id))
                                        .map_or("Catalogue galaxy".into(), |n| n.label.clone());
                                    self.focus(r.clone(), label, key, item.radius);
                                } else {
                                    self.remember_region(item.xyz, item.radius);
                                }
                            }
                        }
                    }
                }
            });
        self.show_galaxy_search(ctx);
        self.show_structure_guide(ctx);
        self.show_motion_legend(ctx);
        ctx.request_repaint_after(Duration::from_millis(
            if self.inflight || self.dirty || self.flight.is_some() {
                16
            } else {
                500
            },
        ));
        action
    }
}
fn draw_shape(
    painter: &egui::Painter,
    rect: egui::Rect,
    _camera: &Camera,
    project: &dyn Fn([f64; 3]) -> Option<[f64; 2]>,
    r: &map::Resolved,
) {
    // A native apparent ellipse is an angular footprint, never a solid body.
    let Some(shape) = &r.shape else { return; };
    let axes = shape.axes();
    let mut previous = None;
    for i in 0..=48 {
        let angle = std::f64::consts::TAU * i as f64 / 48.;
        let v = std::array::from_fn(|k| r.record.xyz[k]
            + r.radius * (axes[0][k] * angle.cos() + axes[1][k] * angle.sin()));
        let at = project(v).map(|p| rect.min + Vec2::new(p[0] as f32, p[1] as f32));
        if let (Some(a), Some(b)) = (previous, at) {
            painter.line_segment([a, b], (0.7, Color32::from_rgba_unmultiplied(150, 164, 174, 100)));
        }
        previous = at;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn stale_generation_cannot_inspect_a_reassigned_identity() {
        fn manifest(generation: &str) -> Arc<Manifest> {
            Arc::new(Manifest {
                format: map::FORMAT.into(),
                generation: generation.into(),
                nodes: 0,
                variants: 0,
                totals: [0; 8],
                nearest_counts: [0; 8],
                shapes: 0,
                max_distances: [0.; 8],
                parts: vec![],
                coordinate_policy: String::new(),
                identity_policy: String::new(),
                nearest_policy: String::new(),
            })
        }
        fn named(id: u64) -> Arc<Vec<Named>> {
            Arc::new(vec![Named {
                label: "Galaxy A".into(),
                pgc: 1,
                aliases: vec![],
                variants: vec![map::NamedVariant {
                    id,
                    xyz: [0.; 3],
                    masks: 254,
                    locator: id,
                    source: 1,
                }],
            }])
        }
        fn scene(generation: &str, locator: u64) -> Arc<Scene> {
            Arc::new(Scene {
                generation: generation.into(),
                bytes: vec![],
                items: vec![map::Item {
                    xyz: [0.; 3],
                    count: 1,
                    radius: 0.01,
                    record: Some(Record {
                        xyz: [0.; 3],
                        radius: 0.01,
                        id: 2,
                        locator,
                        masks: 254,
                        source: 1,
                        method: 0,
                        nearest: true,
                        members: 1,
                    }),
                }],
                resolved: vec![],
                mask: 15,
                nearest: false,
                local_volume: false,
                slice: None,
                nearby_quality: true,
                sampled_positions: false,
                total: 1,
                represented: 1,
                leaf_bytes: 0,
                elapsed_ms: 0.,
            })
        }
        let (send, requests) = mpsc::channel();
        let (events, receive) = mpsc::channel();
        let mut state = State::default();
        state.worker = Some(Worker { send, receive });
        state.manifest = Some(manifest("old"));
        state.named = named(1);
        state.selected = Some(1);
        state.scene = Some(scene("old", 10));
        events
            .send(Event::Ready(manifest("new"), named(2)))
            .unwrap();
        events.send(Event::Scene(100, scene("old", 10))).unwrap();
        state.poll(&egui::Context::default());
        assert_eq!(state.selected, Some(2));
        assert_eq!(state.applied, 0, "Published a stale generation");
        while let Ok(request) = requests.try_recv() {
            assert!(
                !matches!(request, Request::Detail(..)),
                "Read a new identity using an old locator"
            );
        }
        events
            .send(Event::Scene(state.revision, scene("new", 20)))
            .unwrap();
        state.poll(&egui::Context::default());
        let mut detail = false;
        while let Ok(request) = requests.try_recv() {
            if let Request::Detail(_, r) = request {
                assert_eq!(r.locator, 20);
                detail = true;
            }
        }
        assert!(detail, "Did not request the matching-generation native row");
    }
    fn copy_generation(source: &std::path::Path, destination: &std::path::Path) {
        let p: serde_json::Value =
            serde_json::from_slice(&std::fs::read(source.join("index.json")).unwrap()).unwrap();
        let original = std::path::PathBuf::from(p["path"].as_str().unwrap());
        let root = destination.join(p["generation"].as_str().unwrap());
        std::fs::create_dir_all(&root).unwrap();
        for entry in std::fs::read_dir(original).unwrap() {
            let entry = entry.unwrap();
            if entry.file_type().unwrap().is_file() {
                std::fs::copy(entry.path(), root.join(entry.file_name())).unwrap();
            }
        }
        let mut p = p;
        p["path"] = root.display().to_string().into();
        std::fs::write(destination.join("index.tmp"), p.to_string()).unwrap();
        std::fs::rename(
            destination.join("index.tmp"),
            destination.join("index.json"),
        )
        .unwrap();
    }
    #[test]
    #[ignore = "Headless egui/worker timing test; first run scripts/verify_unified_galaxy_map.py --with-arrival"]
    fn integrated_headless_orbit_zoom_and_arrival() {
        let root = starmaps_app::repository().join("datasets/performance/unified-galaxies");
        let temporary = tempfile::tempdir().unwrap();
        copy_generation(&root.join("cache"), temporary.path());
        let ctx = egui::Context::default();
        let mut state = State::default();
        state.worker = Some(Worker::start_in(
            ctx.clone(),
            temporary.path().to_owned(),
            false,
        ));
        // This verifies the actual UI/query pipeline without a window or any
        // external image requests. Image volume tests cover the decoder path.
        state.photos.enabled = false;
        state.initial_home = false;
        state.depth = false;
        let mut samples = vec![];
        let mut initial = vec![];
        let mut generations = std::collections::HashSet::new();
        let mut arrival = None;
        let mut max_instances = 0;
        let mut resolved = 0;
        for i in 0..650 {
            if i == 200 {
                let source = root.join("arrival/cache");
                let dest = temporary.path().to_owned();
                arrival = Some(std::thread::spawn(move || copy_generation(&source, &dest)));
            }
            state.camera.turn(0.005, 0.001);
            state.scale = if i < 590 {
                200. * (0.0001_f64).powf((i % 100) as f64 / 99.)
            } else {
                200.
            };
            state.target = [0.56, 0.11, 0.51];
            state.mask = if i < 590 {
                [15, 7, 3, 1, 11, 13][(i / 60) % 6]
            } else {
                15
            };
            state.changed();
            let started = Instant::now();
            let _output = ctx.run(
                egui::RawInput {
                    screen_rect: Some(egui::Rect::from_min_size(
                        egui::Pos2::ZERO,
                        Vec2::new(1400., 900.),
                    )),
                    ..Default::default()
                },
                |ctx| {
                    state.show(ctx, wgpu::TextureFormat::Bgra8UnormSrgb);
                },
            );
            let elapsed = started.elapsed().as_secs_f64() * 1000.;
            if i < 20 {
                initial.push(elapsed);
            } else {
                samples.push(elapsed);
            }
            if let Some(m) = &state.manifest {
                generations.insert(m.generation.clone());
            }
            if let Some(s) = &state.scene {
                max_instances = max_instances.max(s.bytes.len() / 16);
                resolved = resolved.max(s.resolved.len());
            }
            std::thread::sleep(Duration::from_millis(12));
        }
        if let Some(t) = arrival {
            t.join().unwrap();
        }
        samples.sort_by(f64::total_cmp);
        let n = samples.len();
        let p95 = samples[n * 95 / 100];
        assert!(
            generations.len() >= 2,
            "Arrival generation was not published while orbiting"
        );
        assert_eq!(state.manifest.as_ref().unwrap().totals[7], 200_001);
        assert!(max_instances <= map::MAX_PRIMITIVES + 512);
        assert!(
            resolved > 0,
            "Did not cross individual-shape detail threshold"
        );
        let photos = state.photos.audit();
        assert_eq!(photos["overview"]["requested_population_images"], 0);
        assert_eq!(photos["resident_images"], 0);
        let report = serde_json::json!({"scope":"Headless egui frame construction with real background spatial worker, synthetic source arrival, orbit/zoom and masks; no window, native presentation, GPU callback execution or JPEG decoding",
            "frames":650,"initial_frame_ms":initial,"warm_median_ms":samples[n/2],"warm_p95_ms":p95,"warm_max_ms":samples[n-1],
            "generations_seen":generations.len(),"final_total":200_001,"max_draw_instances":max_instances,"max_resolved_shapes":resolved,"photos":photos});
        std::fs::write(
            root.join("headless-ui-report.json"),
            serde_json::to_vec_pretty(&report).unwrap(),
        )
        .unwrap();
        println!("{}", report);
        assert!(
            p95 < 16.7,
            "Warm UI construction p95 exceeded one 60Hz frame"
        );
    }
}

#[cfg(test)]
#[path = "extragalactic_unified_render_tests.rs"]
mod render_tests;

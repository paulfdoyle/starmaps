//! Galaxies: adaptive overview point volumes and isolated high-detail inspection.
use eframe::egui::{self, Color32, Pos2, Rect, Sense, Vec2};
use starmaps_app::extragalactic::{self, Collection, THUMB_SIZE};
use starmaps_app::extragalactic_camera::{FLIGHT_SECONDS, RETURN_SECONDS, Pose};
use starmaps_app::extragalactic_mesh as image_reference;
use starmaps_app::extragalactic_milky_way as milky_way;
use starmaps_app::extragalactic_model::{self, Particle};
use starmaps_app::extragalactic_nearby as nearby;
use starmaps_app::extragalactic_solar as solar;
use starmaps_core::Camera;
#[path = "extragalactic_catalogue_ui.rs"]
pub mod catalogues;
#[path = "extragalactic_unified_ui.rs"]
mod unified;
#[path = "extragalactic_planet_ui.rs"]
mod planetary;
#[path = "extragalactic_solar_render.rs"]
mod solar_render;
#[path = "extragalactic_stellar.rs"]
mod stellar;
#[path = "extragalactic_photo_ui.rs"]
mod photographs;
#[path = "extragalactic_explorer_ui.rs"]
mod explorer;
use std::{
    path::PathBuf,
    sync::{Arc, mpsc},
    time::{Duration, Instant},
};
#[derive(Clone, Copy, PartialEq)]
enum View {
    Map,
    Sky,
    Gallery,
}
enum Pick {
    Galaxy(usize),
    MilkyWay,
}
struct Flight {
    from: Pose,
    to: Pose,
    anchor: [f64; 3],
    started: Instant,
    duration_seconds: f64,
    returning: bool,
    to_milky_way: bool,
    to_sun: bool,
    to_system: bool,
    to_planet: bool,
}
pub struct State {
    pub catalogue: catalogues::State,
    integrated: unified::State,
    integrated_active: bool,
    pub layers: crate::sky_layers_ui::State,
    pub active: bool,
    explorer: explorer::State,
    small_bodies: crate::small_body_ui::State,
    root: PathBuf,
    data: Option<Arc<Collection>>,
    cache_evicted: bool,
    resume_pgc: Option<u64>,
    pending: Option<mpsc::Receiver<anyhow::Result<Collection>>>,
    textures: Vec<egui::TextureHandle>,
    original: Option<(usize, usize, egui::TextureHandle)>,
    selected_photo: usize,
    initial_inspect: Option<String>,
    focus_model: Vec<Particle>,
    detail_pending: Option<(usize, mpsc::Receiver<anyhow::Result<Vec<Particle>>>)>,
    detail_loaded: bool,
    inspection: bool,
    photo_focus: Option<photographs::Focus>,
    nearby_active: bool,
    star_selected: Option<usize>,
    star_parent: Option<Pose>,
    planet_selected: Option<usize>,
    moon_selected: Option<usize>,
    moon_system_active: bool,
    moon_parent: Option<Pose>,
    probe_selected: Option<usize>,
    photosphere_focus: bool,
    body_parent: Option<Pose>,
    system_days: f64,
    system_playing: bool,
    system_checks: serde_json::Value,
    star_query: String,
    star_marker: serde_json::Value,
    stellar_surface: serde_json::Value,
    nearby_parent: Option<Pose>,
    nearby_data: Option<nearby::Nearby>,
    nearby_points: Vec<Particle>,
    nearby_pending: Option<mpsc::Receiver<anyhow::Result<nearby::Nearby>>>,
    nearby_error: String,
    nearby_checks: Vec<serde_json::Value>,
    entry_scale: f64,
    milky_way_selected: bool,
    sun_marker: serde_json::Value,
    bookmark: Option<Pose>,
    perspective: f64,
    flight: Option<Flight>,
    flight_samples: Vec<serde_json::Value>,
    home_marker_visible: bool,
    milky_way_points: Vec<Particle>,
    milky_way_check: serde_json::Value,
    drag: Option<(Pos2, bool)>,
    point_size: f32,
    bar_filter: String,
    model_particles: usize,
    model_checks: Vec<serde_json::Value>,
    overview_models: std::collections::HashMap<usize, Vec<Particle>>,
    overview_pending: Option<(usize, mpsc::Receiver<anyhow::Result<Vec<Particle>>>)>,
    overview_failed: Vec<usize>,
    overview_checks: Vec<serde_json::Value>,
    error: String,
    last_probe: Instant,
    generation: String,
    camera: Camera,
    sky_camera: Camera,
    target: [f64; 3],
    scale: f64,
    fov: f64,
    view: View,
    selected: Option<usize>,
    query: String,
    kind: String,
    max_distance: f64,
    names: bool,
    intervals: bool,
    on_screen: usize,
    pub glyph_checks: Vec<serde_json::Value>,
    pub plot_rect: [f32; 4],
}
impl State {
    pub fn new(root: PathBuf, active: bool, view: &str) -> Self {
        Self {
            integrated: Default::default(),
            integrated_active: view == "map",
            catalogue: {
                let mut state =
                    catalogues::State::new(eframe::wgpu::TextureFormat::Bgra8UnormSrgb, view);
                state.active = false;
                state
            },
            layers: {
                let mut s = crate::sky_layers_ui::State::new(true);
                s.patterns = false;
                s.photos.show_markers = false;
                s.photos.all_images = true;
                s
            },
            active,
            root,
            data: None,
            cache_evicted:false, resume_pgc:None,
            pending: None,
            textures: Vec::new(),
            original: None,
            selected_photo: 0,
            initial_inspect: None,
            explorer: Default::default(),
            small_bodies: Default::default(),
            focus_model: Vec::new(),
            detail_pending: None,
            detail_loaded: false,
            inspection: false,
            photo_focus: None,
            nearby_active: false,
            star_selected: None,
            star_parent: None,
            planet_selected: None,
            moon_selected: None,
            moon_system_active: false,
            moon_parent: None,
            probe_selected: None,
            photosphere_focus: false,
            body_parent: None,
            system_days: 0.,
            system_playing: false,
            system_checks: serde_json::Value::Null,
            star_query: String::new(),
            star_marker: serde_json::Value::Null,
            stellar_surface: serde_json::Value::Null,
            nearby_parent: None,
            nearby_data: None,
            nearby_points: Vec::new(),
            nearby_pending: None,
            nearby_error: String::new(),
            nearby_checks: Vec::new(),
            entry_scale: 0.024,
            milky_way_selected: false,
            sun_marker: serde_json::Value::Null,
            bookmark: None,
            perspective: 1.,
            flight: None,
            flight_samples: Vec::new(),
            home_marker_visible: false,
            milky_way_points: milky_way::build(),
            milky_way_check: serde_json::Value::Null,
            drag: None,
            point_size: 1.15,
            bar_filter: "All".into(),
            model_particles: 0,
            model_checks: Vec::new(),
            overview_models: std::collections::HashMap::new(),
            overview_pending: None,
            overview_failed: Vec::new(),
            overview_checks: Vec::new(),
            error: String::new(),
            last_probe: Instant::now() - Duration::from_secs(10),
            generation: String::new(),
            camera: Camera::north_up(170., 35.),
            sky_camera: Camera::north_up(202.4695, 47.1952),
            target: milky_way::centre(),
            scale: 76.,
            fov: 60.,
            view: match view {
                "sky" => View::Sky,
                "images" => View::Gallery,
                _ => View::Map,
            },
            selected: None,
            query: String::new(),
            kind: "All".into(),
            max_distance: 80.,
            names: true,
            intervals: false,
            on_screen: 0,
            glyph_checks: Vec::new(),
            plot_rect: [0.; 4],
        }
    }
    pub fn uses_shared_layers(&self) -> bool {
        !self.integrated_active && !self.catalogue.active && !self.explorer.active
    }
    pub fn native_view_active(&self)->bool {self.active&&(self.catalogue.active||self.integrated_active)&&!self.explorer.active}
    pub fn integrated_view_active(&self)->bool {self.active&&self.integrated_active&&!self.catalogue.active&&!self.explorer.active}
    pub fn integrated_cached_bytes(&self)->usize {self.integrated.cached_bytes()}
    pub fn integrated_image_bytes(&self)->usize {self.integrated.image_cache_bytes()}
    pub fn integrated_image_gpu_active(&self)->bool {self.integrated.image_gpu_active()}
    pub fn release_integrated_cache(&mut self){self.integrated.release_cache();}
    pub fn release_integrated_images(&mut self){self.integrated.release_image_cache();}
    pub fn configure_initial_catalogue(&mut self,choice:&str){self.integrated_active=choice=="combined";self.catalogue.active=!matches!(choice,"combined"|"illustrated");if self.catalogue.active{self.catalogue.source=choice.into();}}
    pub fn explorer_view_active(&self)->bool {self.active&&self.explorer.active}
    pub fn explorer_cached_bytes(&self)->usize {self.explorer.cached_bytes()}
    pub fn release_explorer_cache(&mut self){self.explorer.release_cache();}
    pub fn cached_bytes(&self)->usize {
        self.data.as_ref().map_or(0,|d|d.models.iter().map(|m|m.capacity()*std::mem::size_of::<Particle>()).sum::<usize>()+d.images.iter().map(|i|i.rgba.capacity()).sum::<usize>())
            +self.textures.iter().map(|t|{let[w,h]=t.size();w*h*4}).sum::<usize>()
            +self.original.as_ref().map_or(0,|(_,_,t)|{let[w,h]=t.size();w*h*4})
            +self.focus_model.capacity()*std::mem::size_of::<Particle>()
            +self.overview_models.values().map(|m|m.capacity()*std::mem::size_of::<Particle>()).sum::<usize>()
            +self.nearby_points.capacity()*std::mem::size_of::<Particle>()
            +self.nearby_data.as_ref().map_or(0,|d|d.stars.capacity()*std::mem::size_of::<nearby::NearbyStar>())
    }
    pub fn release_cache(&mut self) {
        self.resume_pgc=self.data.as_ref().and_then(|d|self.selected.map(|i|d.rows[i].pgc));self.cache_evicted=true;
        self.data=None;self.pending=None;self.textures=vec![];self.original=None;
        self.focus_model=vec![];self.overview_models=Default::default();self.overview_pending=None;
        self.detail_pending=None;self.detail_loaded=false;self.nearby_data=None;self.nearby_points=vec![];self.nearby_pending=None;
        self.last_probe=Instant::now()-Duration::from_secs(10);self.error.clear();self.nearby_error.clear();
    }
    pub fn open_spacecraft_catalogue(&mut self){self.explorer.activate(0,None);}
    pub fn open_fiction_catalogue(&mut self){self.explorer.activate(2,None);}
    pub fn take_fiction_selection(&mut self)->Option<starmaps_app::science_fiction::Selection>{self.explorer.pending_subset.take()}
    pub fn ready(&self) -> bool {
        if self.explorer.active{return self.explorer.ready();}
        if self.integrated_active && !self.catalogue.active{return self.integrated.ready();}
        if self.catalogue.active {
            return self.catalogue.ready();
        }
        // Survey-photo inspection depends on its verified layer, not the
        // separate prepared 503-galaxy collection loading in the background.
        if let Some(focus) = &self.photo_focus {
            return self.flight.is_none() && self.layers.photos.ready_for(focus.candidate.pgc);
        }
        self.flight.is_none()
            && self.data.is_some()
            && self.layers.ready()
            && self.pending.is_none()
            && self.detail_pending.is_none()
            && self.overview_pending.is_none()
            && self.nearby_pending.is_none()
    }
    pub fn error(&self) -> &str {
        if self.integrated_active && !self.catalogue.active{return &self.integrated.error;}
        if self.catalogue.active {
            return &self.catalogue.error;
        }
        &self.error
    }
    pub fn inspect_on_load(&mut self, query: Option<String>) {
        // Existing explicit atlas/solar-system capture routes retain their
        // inspection behaviour. Normal map entry uses the integrated scene.
        if query.is_some(){self.integrated_active=false;}
        if self.catalogue.active {
            if let Some(query) = query {
                self.catalogue.inspect_on_load(query);
            }
            return;
        }
        if let (Some(q), Some(data)) = (&query, &self.data) {
            if let Some(i) = data
                .rows
                .iter()
                .position(|g| g.matches(&q.to_lowercase(), "All", f64::MAX))
            {
                self.activate(i);
                return;
            }
        }
        self.initial_inspect = query;
    }
    pub fn apply_layer_focus(&mut self, f: crate::sky_layers_ui::Focus) {
        self.clear_body();
        self.star_selected = None;
        self.star_parent = None;
        self.flight = None;
        self.inspection = false;
        self.nearby_active = false;
        self.target = f.target.map(|v| v / 1e6);
        self.scale = f.scale / 1e6;
        self.camera = Camera::north_up(f.ra, f.dec);
        self.sky_camera = self.camera.clone();
        self.fov = f.fov;
        if f.sky_only {
            self.view = View::Sky;
        }
    }
    fn poll(&mut self, ctx: &egui::Context) {
        if self.nearby_data.is_none()
            && self.nearby_pending.is_none()
            && self.nearby_error.is_empty()
        {
            let root = self.root.clone();
            let (send, recv) = mpsc::channel();
            std::thread::spawn(move || {
                let _ = send.send(nearby::Nearby::load(&root));
            });
            self.nearby_pending = Some(recv);
        }
        if let Some(result) = self.nearby_pending.as_ref().and_then(|r| r.try_recv().ok()) {
            self.nearby_pending = None;
            match result {
                Ok(data) => {
                    self.nearby_points = data.particles();
                    self.nearby_data = Some(data);
                }
                Err(e) => self.nearby_error = format!("{e:#}"),
            }
        }
        if let Some((index, result)) = self
            .overview_pending
            .as_ref()
            .and_then(|(i, r)| r.try_recv().ok().map(|r| (*i, r)))
        {
            self.overview_pending = None;
            match result {
                Ok(points) => {
                    self.overview_models.insert(index, points);
                }
                Err(_) => self.overview_failed.push(index),
            }
        }
        if let Some((index, result)) = self
            .detail_pending
            .as_ref()
            .and_then(|(i, r)| r.try_recv().ok().map(|r| (*i, r)))
        {
            self.detail_pending = None;
            if self.selected == Some(index) {
                match result {
                    Ok(points) => {
                        self.focus_model = points;
                        self.detail_loaded = true;
                    }
                    Err(e) => self.error = format!("Point model: {e:#}"),
                }
            }
        }
        if let Some(result) = self.pending.as_ref().and_then(|r| r.try_recv().ok()) {
            self.pending = None;
            match result {
                Ok(data) => {
                    let old = self
                        .data
                        .as_ref()
                        .and_then(|d| self.selected.map(|i| d.rows[i].pgc)).or(self.resume_pgc.take());
                    let selected = old
                        .and_then(|id| data.rows.iter().position(|g| g.pgc == id))
                        .or_else(|| data.rows.iter().position(|g| g.pgc == 2557))
                        .unwrap_or(0);
                    self.textures = data
                        .images
                        .iter()
                        .enumerate()
                        .map(|(i, image)| {
                            ctx.load_texture(
                                format!("galaxy-photo-{}-{i}", data.export_sha256),
                                egui::ColorImage::from_rgba_unmultiplied(
                                    [THUMB_SIZE as usize; 2],
                                    &image.rgba,
                                ),
                                egui::TextureOptions::LINEAR,
                            )
                        })
                        .collect();
                    if !self.cache_evicted && self.data.is_none() && self.scale == 76. {
                        self.scale =
                            data.rows.iter().map(|g| g.distance_mpc).fold(1., f64::max) * 1.08;
                    }
                    self.overview_models.clear();
                    self.overview_pending = None;
                    self.overview_failed.clear();
                    self.data = Some(Arc::new(data));
                    if self.cache_evicted {
                        self.selected=Some(selected);self.focus_model=self.data.as_ref().unwrap().models[selected].clone();self.cache_evicted=false;
                    } else {self.select(selected);}
                    self.error.clear();
                    if let Some(query) = self.initial_inspect.take() {
                        if query.starts_with("Photo:") || ["SolarSystem","SolarBelts","SolarVoyagers"].contains(&query.as_str()) || query.starts_with("Gaia:")
                            || query.starts_with("StarSurface:")
                            || query.starts_with("Planet:")
                        {
                            self.initial_inspect = Some(query);
                        } else if query.eq_ignore_ascii_case("Sun") {
                            if self.nearby_data.is_none() {
                                self.initial_inspect = Some(query);
                            } else {
                                self.activate_sun();
                            }
                        } else if query.eq_ignore_ascii_case("MilkyWay") {
                            self.activate_milky_way();
                        } else if let Some(i) = self.data.as_ref().and_then(|d| {
                            d.rows
                                .iter()
                                .position(|g| g.matches(&query.to_lowercase(), "All", 80.))
                        }) {
                            self.activate(i);
                        }
                    }
                }
                Err(e) => self.error = format!("{e:#}. Previous verified collection retained."),
            }
        }
        if let Some(pgc)=self.initial_inspect.as_deref().and_then(|q|q.strip_prefix("Photo:")).and_then(|p|p.parse::<u64>().ok()) {
            if let Some(object)=self.layers.galaxy(pgc).filter(|_|self.layers.photos.available(pgc)) {
                self.initial_inspect=None;self.activate_photo(object);
            }
        }
        if self.initial_inspect.as_deref().is_some_and(|q|["SolarSystem","SolarBelts","SolarVoyagers"].contains(&q)) && self.data.is_some() && self.nearby_data.is_some() {
            let query=self.initial_inspect.take().unwrap();self.activate_sun();
            if let Some(f)=self.flight.take(){self.set_pose(&f.to);}
            self.activate_solar_system();
            if query!="SolarSystem"{if let Some(f)=self.flight.take(){self.set_pose(&f.to);}self.fit_solar_extent(if query=="SolarBelts"{65.}else{250.});}
        }
        if self.initial_inspect.as_deref() == Some("Sun")
            && self.data.is_some()
            && self.nearby_data.is_some()
        {
            self.initial_inspect = None;
            self.activate_sun();
        }
        if self.initial_inspect.as_deref().is_some_and(|q| {
            q.starts_with("Gaia:") || q.starts_with("StarSurface:") || q.starts_with("Planet:")
        }) && self.data.is_some()
            && self.nearby_data.is_some()
        {
            let query = self.initial_inspect.take().unwrap();
            let mut parts = query.splitn(3, ':');
            let kind = parts.next().unwrap();
            let id = parts.next().unwrap_or("");
            let planet_name = parts.next();
            if let Some(index) = if id=="Sun" {Some(solar::INDEX)}else{self.nearby_data.as_ref().and_then(|d|d.stars.iter().position(|s|s.source_id==id))}
            {
                self.activate_sun();
                self.flight = None;
                self.target = [0.; 3];
                self.scale = nearby::VIEW_SCALE_MPC;
                self.perspective = 0.;
                self.activate_star(index);
                if kind != "Gaia" {
                    let end = self.flight.take().unwrap().to;
                    self.set_pose(&end);
                    if kind == "StarSurface" {
                        self.activate_photosphere();
                    } else if let Some(name)=planet_name.and_then(|n|n.strip_prefix("Moons/")){
                        if let Some(i)=self.current_star().and_then(|s|s.planetary_system.iter().position(|p|p.name==name)){self.activate_planet(i);if let Some(f)=self.flight.take(){self.set_pose(&f.to);}self.fit_moon_system();}
                    } else if let Some(name)=planet_name.and_then(|n|n.strip_prefix("Moon/")){
                        let found=self.current_star().and_then(|s|s.planetary_system.iter().enumerate().find_map(|(i,p)|p.moons.iter().position(|m|m.name==name).map(|j|(i,j))));
                        if let Some((i,j))=found{self.activate_planet(i);if let Some(f)=self.flight.take(){self.set_pose(&f.to);}self.activate_moon(j);}
                    } else if let Some(name)=planet_name.and_then(|n|n.strip_prefix("Craft/")){
                        if let Some(i)=solar::data().spacecraft.iter().position(|p|p.name==name){self.activate_probe(i);}
                    } else if let Some(p) = self.current_star().and_then(|s| {
                        s.planetary_system
                            .iter()
                            .position(|p| Some(p.name.as_str()) == planet_name)
                    }) {
                        self.activate_planet(p);
                    }
                }
            }
        }
        if self.last_probe.elapsed() < Duration::from_secs(5) {
            return;
        }
        self.last_probe = Instant::now();
        let fingerprint = std::fs::read(self.root.join("manifest.json"))
            .map(|b| extragalactic::hash(&b))
            .unwrap_or_default();
        if self.pending.is_none() && (self.data.is_none() || fingerprint != self.generation) {
            self.generation = fingerprint;
            let root = self.root.clone();
            let (send, recv) = mpsc::channel();
            std::thread::spawn(move || {
                let _ = send.send(extragalactic::load(&root));
            });
            self.pending = Some(recv);
        }
    }
    fn select(&mut self, index: usize) {
        self.milky_way_selected = false;
        self.selected = Some(index);
        self.original = None;
        self.selected_photo = 0;
        self.detail_pending = None;
        self.detail_loaded = false;
        if let Some(data) = &self.data {
            let g = &data.rows[index];
            self.sky_camera = Camera::north_up(g.ra_deg, g.dec_deg);
            self.focus_model = data.models[index].clone();
        }
    }
    fn request_detail(&mut self) {
        if self.detail_loaded || self.detail_pending.is_some() {
            return;
        }
        let Some(index) = self.selected else {
            return;
        };
        let Some(data) = &self.data else {
            return;
        };
        let g = data.rows[index].clone();
        let spec = data.guides[index].as_ref().map(|g| g.spec.clone());
        let root = self.root.clone();
        let (send, recv) = mpsc::channel();
        std::thread::spawn(move || {
            let result = if let Some(spec) = spec {
                image_reference::detail(&root, &spec)
                    .map(|p| extragalactic_model::from_image(&g, &p.grid, &p.rgba, p.size, 100_000))
            } else {
                Ok(Vec::new()) // No observed image: retain a catalogue marker, never synthesize a galaxy.
            };
            let _ = send.send(result);
        });
        self.detail_pending = Some((index, recv));
    }
    fn request_overview_detail(&mut self, wanted: &[usize]) {
        self.overview_models.retain(|i, _| wanted.contains(i));
        if self.overview_pending.is_some() {
            return;
        }
        let Some(&index) = wanted
            .iter()
            .find(|i| !self.overview_models.contains_key(i) && !self.overview_failed.contains(i))
        else {
            return;
        };
        let Some(data) = &self.data else {
            return;
        };
        let g = data.rows[index].clone();
        let root = self.root.clone();
        let (send, recv) = mpsc::channel();
        std::thread::spawn(move || {
            let result = if let Some(spec) = &g.details.image_model {
                image_reference::detail(&root, spec)
                    .map(|p| extragalactic_model::from_image(&g, &p.grid, &p.rgba, p.size, 100_000))
            } else {
                Ok(Vec::new()) // No observed image: no invented missing structure.
            };
            let _ = send.send(result);
        });
        self.overview_pending = Some((index, recv));
    }
    fn activate(&mut self, index: usize) {
        self.photo_focus = None;
        self.layers.selected = None;
        self.clear_body();
        self.star_selected = None;
        self.star_parent = None;
        if self.inspection
            && !self.milky_way_selected
            && self.selected == Some(index)
            && self.view == View::Map
            && !self.flight.as_ref().is_some_and(|f| f.returning)
        {
            return;
        }
        if self.selected != Some(index) {
            self.select(index);
        }
        self.nearby_active = false;
        self.nearby_parent = None;
        self.milky_way_selected = false;
        self.fly_to();
    }
    fn activate_milky_way(&mut self) {
        if self.inspection
            && self.milky_way_selected
            && !self.flight.as_ref().is_some_and(|f| f.returning)
        {
            return;
        }
        self.milky_way_selected = true;
        self.fly_to();
    }
    fn pose(&self) -> Pose {
        Pose {
            camera: self.camera.clone(),
            target: self.target,
            scale: self.scale,
            perspective: self.perspective,
        }
    }
    fn set_pose(&mut self, pose: &Pose) {
        self.camera = pose.camera.clone();
        self.target = pose.target;
        self.scale = pose.scale;
        self.perspective = pose.perspective;
    }
    fn start_flight(&mut self, to: Pose, returning: bool) {
        let anchor = self.photo_focus.as_ref().and_then(|f|f.candidate.centre(false)).or_else(||self.selected_body_position()).or_else(||self.current_star().map(|s|s.position_mpc())).unwrap_or_else(||if self.nearby_active{[0.;3]}else if self.milky_way_selected{milky_way::centre()}else{self.data.as_ref().and_then(|d|self.selected.map(|i|d.rows[i].position())).unwrap_or(to.target)});
        let from = self.pose();
        self.drag = None;
        self.flight_samples.clear();
        self.flight_samples.push(serde_json::json!({"progress":0.,"elapsed_seconds":0.,"scale":from.scale,"target":from.target,"camera_rows":from.camera.rows,"perspective":from.perspective}));
        let duration_seconds = if returning || to.scale > from.scale { RETURN_SECONDS } else { FLIGHT_SECONDS };
        self.flight = Some(Flight {
            duration_seconds,
            from,
            to,
            anchor,
            started: Instant::now(),
            returning,
            to_milky_way: returning && self.nearby_active && self.star_selected.is_none(),
            to_sun: returning && self.star_selected.is_some() && self.body_parent.is_none(),
            to_system: returning && self.body_parent.is_some(),
            to_planet: returning && self.moon_parent.is_some(),
        });
    }
    fn advance_flight(&mut self) {
        let Some(f) = &self.flight else {
            return;
        };
        let elapsed = f.started.elapsed().as_secs_f64();
        let t = (elapsed / f.duration_seconds).min(1.);
        let pose = f.from.between(&f.to, f.anchor, t);
        let returning = f.returning;
        let to_milky_way = f.to_milky_way;
        let to_sun = f.to_sun;
        let to_system = f.to_system;
        let to_planet = f.to_planet;
        self.set_pose(&pose);
        if self.flight_samples.len() < 127 || t >= 1. {
            self.flight_samples.push(serde_json::json!({"progress":t,"elapsed_seconds":elapsed,"scale":pose.scale,"target":pose.target,"camera_rows":pose.camera.rows,"perspective":pose.perspective}));
        }
        if t >= 1. {
            self.flight = None;
            if returning && self.photo_focus.is_some() {
                self.finish_photo_return();
            } else if returning && to_planet {
                self.moon_selected=None;self.moon_parent=None;self.entry_scale=self.scale;
            } else if returning && to_system {
                self.moon_system_active = false;
                self.planet_selected = None;
                self.moon_selected=None;self.moon_parent=None;self.probe_selected=None;
                self.photosphere_focus = false;
                self.body_parent = None;
                if let Some(star) = self.current_star() {
                    self.entry_scale = star.inspection_scale();
                }
            } else if returning && to_sun {
                self.clear_body();
                self.star_selected = None;
                self.star_parent = None;
                self.inspection = true;
                self.entry_scale = nearby::VIEW_SCALE_MPC;
            } else if returning && to_milky_way {
                self.nearby_active = false;
                self.nearby_parent = None;
                self.inspection = true;
                self.entry_scale = 0.024;
            } else if returning {
                self.inspection = false;
                self.bookmark = None;
            }
        }
    }
    fn star_at(&self, index: usize) -> Option<&nearby::NearbyStar> {
        if index == solar::INDEX { Some(solar::sun()) } else { self.nearby_data.as_ref()?.stars.get(index) }
    }
    fn current_star(&self) -> Option<&nearby::NearbyStar> {
        self.star_at(self.star_selected?)
    }
    fn activate_solar_system(&mut self) {
        if self.nearby_active { self.activate_star(solar::INDEX); }
    }
    fn activate_inner_planets(&mut self) {
        if self.star_selected!=Some(solar::INDEX)||self.body_parent.is_some(){return;}
        let scale=2.3*starmaps_app::extragalactic_planets::AU_MPC;
        self.entry_scale=scale;
        self.start_flight(Pose{camera:self.camera.clone(),target:[0.;3],scale,perspective:0.},false);
    }
    fn current_planet(&self) -> Option<&starmaps_app::extragalactic_planets::Planet> {
        let planet=self.current_star()?.planetary_system.get(self.planet_selected?)?;
        if let Some(i)=self.moon_selected{planet.moons.get(i)}else{Some(planet)}
    }
    fn selected_body_position(&self)->Option<[f64;3]>{
        if let Some(i)=self.probe_selected{return solar::data().spacecraft.get(i)?.position_mpc(self.system_days);}
        let star=self.current_star()?;let index=self.planet_selected?;let planet=star.planetary_system.get(index)?;
        if let Some(j)=self.moon_selected{planet.moon_position_mpc(star,index,j,self.system_days)}else{planet.position_mpc(star,index,self.system_days)}
    }
    fn activate_moon(&mut self,index:usize){
        let Some(star)=self.current_star()else{return;};let Some(parent)=self.planet_selected else{return;};let planet=&star.planetary_system[parent];
        let Some(target)=planet.moon_position_mpc(star,parent,index,self.system_days)else{return;};let Some(scale)=planet.moons[index].fit_scale()else{return;};
        let mut destination_camera=self.camera.clone();
        if let Some(model)=&planet.moons[index].surface_model {
            let b=model.inspection_basis(planet.moons[index].offset_au(star,index,self.system_days).unwrap_or([0.;3]),planet.radius_mpc().unwrap_or(0.)/starmaps_app::extragalactic_planets::AU_MPC);
            destination_camera.rows=[b[0],b[1].map(|v|-v),b[2].map(|v|-v)];
        }
        if self.moon_parent.is_none(){self.moon_parent=Some(self.pose());}
        self.moon_selected=Some(index);self.probe_selected=None;self.system_playing=false;self.entry_scale=scale;
        self.start_flight(Pose{camera:destination_camera,target,scale,perspective:0.},false);
    }
    fn activate_probe(&mut self,index:usize){
        if self.star_selected!=Some(solar::INDEX){return;}
        let Some(target)=solar::data().spacecraft.get(index).and_then(|p|p.position_mpc(self.system_days))else{return;};
        if self.body_parent.is_none(){self.body_parent=Some(self.pose());}
        self.planet_selected=None;self.moon_selected=None;self.moon_parent=None;self.probe_selected=Some(index);self.system_playing=false;
        let scale=0.02*starmaps_app::extragalactic_planets::AU_MPC;self.entry_scale=scale;
        self.start_flight(Pose{camera:self.camera.clone(),target,scale,perspective:0.},false);
    }
    fn fit_solar_extent(&mut self,au:f64){
        if self.star_selected!=Some(solar::INDEX)||self.body_parent.is_some(){return;}
        let scale=au*starmaps_app::extragalactic_planets::AU_MPC;self.entry_scale=scale;
        self.start_flight(Pose{camera:self.camera.clone(),target:[0.;3],scale,perspective:0.},false);
    }
    fn scroll_out_level(&mut self) {
        if self.moon_selected.is_none() && !self.moon_system_active && self.current_planet().is_some_and(|p| !p.moons.is_empty()) {
            self.fit_moon_system();
        } else { self.neighbourhood(); }
    }
    fn fit_moon_system(&mut self){
        let Some(star)=self.current_star()else{return;};let Some(i)=self.planet_selected else{return;};
        let p=&star.planetary_system[i];let Some(scale)=p.moon_system_scale()else{return;};let Some(target)=p.position_mpc(star,i,self.system_days)else{return;};
        self.moon_system_active=true;
        self.moon_selected=None;self.moon_parent=None;self.entry_scale=scale;
        self.start_flight(Pose{camera:self.camera.clone(),target,scale,perspective:0.},false);
    }
    fn clear_body(&mut self) {
        self.moon_system_active = false;
        self.moon_selected=None;self.moon_parent=None;self.probe_selected=None;
        self.planet_selected = None;
        self.photosphere_focus = false;
        self.body_parent = None;
        self.system_playing = false;
    }
    fn activate_planet(&mut self, index: usize) {
        let Some(star) = self.current_star() else {
            return;
        };
        let Some(planet) = star.planetary_system.get(index) else {
            return;
        };
        let Some(target) = planet.position_mpc(star, index, self.system_days) else {
            return;
        };
        let Some(scale) = planet.fit_scale() else {
            return;
        };
        let camera = if planet.body_class.as_deref()==Some("dwarf planet") {
            // Start the free-orbit inspection on the illuminated side of these faint bodies.
            let distance=target.iter().map(|v|v*v).sum::<f64>().sqrt();
            Camera::north_up(target[1].atan2(target[0]).to_degrees()+30.,(target[2]/distance).asin().to_degrees())
        } else { self.camera.clone() };
        if self.body_parent.is_none() {
            self.body_parent = Some(self.pose());
        }
        self.moon_selected=None;self.moon_parent=None;self.probe_selected=None;
        self.moon_system_active = false;
        self.planet_selected = Some(index);
        self.photosphere_focus = false;
        self.system_playing = false;
        self.entry_scale = scale;
        self.start_flight(
            Pose {
                camera,
                target,
                scale,
                perspective: 0.,
            },
            false,
        );
    }
    fn activate_photosphere(&mut self) {
        let Some(star) = self.current_star() else {
            return;
        };
        if star.radius_mpc().is_none() {
            return;
        }
        let scale = star.photosphere_scale();
        let target = star.position_mpc();
        let nested = star.system_radius_mpc().is_some();
        if nested && self.body_parent.is_none() {
            self.body_parent = Some(self.pose());
        }
        self.moon_selected=None;self.moon_parent=None;self.probe_selected=None;
        self.planet_selected = None;
        self.photosphere_focus = nested;
        self.system_playing = false;
        self.entry_scale = scale;
        self.start_flight(
            Pose {
                camera: self.camera.clone(),
                target,
                scale,
                perspective: 0.,
            },
            false,
        );
    }
    fn activate_star(&mut self, index: usize) {
        let Some(star) = self.star_at(index) else {
            return;
        };
        let target = star.position_mpc();
        let fit_scale = star.inspection_scale();
        let system = star.system_radius_mpc().is_some();
        let mut fitted_camera = if system {
            Camera::north_up(if index==solar::INDEX {270.}else{star.ra_deg.unwrap_or(0.)}, if index==solar::INDEX {66.56072}else{star.dec_deg.unwrap_or(0.)})
        } else {
            self.camera.clone()
        };
        if system {
            fitted_camera.turn(0.2, 0.5);
        }
        if self.star_selected != Some(index) {
            self.system_days = if index==solar::INDEX{solar::data().epoch_days}else{0.};
        }
        self.clear_body();
        if self.star_selected.is_none() {
            self.star_parent = Some(self.pose());
        }
        self.star_selected = Some(index);
        self.nearby_active = true;
        self.milky_way_selected = true;
        self.inspection = true;
        self.entry_scale = fit_scale;
        self.start_flight(
            Pose {
                camera: fitted_camera,
                target,
                scale: fit_scale,
                perspective: 0.,
            },
            false,
        );
    }
    fn activate_sun(&mut self) {
        if self.nearby_active || self.nearby_data.is_none() {
            return;
        }
        if !self.inspection {
            self.bookmark = Some(self.pose());
        }
        self.nearby_parent = Some(if self.inspection && self.milky_way_selected {
            self.pose()
        } else {
            Pose {
                camera: milky_way::inspection_camera(),
                target: milky_way::centre(),
                scale: 0.024,
                perspective: 0.,
            }
        });
        self.nearby_active = true;
        self.milky_way_selected = true;
        self.inspection = true;
        self.view = View::Map;
        self.entry_scale = nearby::VIEW_SCALE_MPC;
        self.start_flight(
            Pose {
                camera: self.camera.clone(),
                target: [0.; 3],
                scale: nearby::VIEW_SCALE_MPC,
                perspective: 0.,
            },
            false,
        );
    }
    fn nearby_mix(&self) -> f64 {
        if !self.nearby_active {
            return 0.;
        }
        let parent = self
            .nearby_parent
            .as_ref()
            .map(|p| p.scale)
            .unwrap_or(0.024)
            .max(nearby::VIEW_SCALE_MPC * 2.);
        ((parent / self.scale).ln() / (parent / nearby::VIEW_SCALE_MPC).ln()).clamp(0., 1.)
    }
    fn fly_to(&mut self) {
        if self.photo_focus.is_some(){self.fit_photo();return;}
        if let Some(i)=self.moon_selected{self.activate_moon(i);return;}
        if let Some(i)=self.probe_selected{self.activate_probe(i);return;}
        if let Some(index) = self.planet_selected {
            if self.moon_system_active { self.fit_moon_system(); return; }
            self.activate_planet(index);
            return;
        }
        if self.photosphere_focus {
            self.activate_photosphere();
            return;
        }
        if let Some(index) = self.star_selected {
            self.activate_star(index);
            return;
        }
        if self.nearby_active {
            self.entry_scale = nearby::VIEW_SCALE_MPC;
            self.start_flight(
                Pose {
                    camera: milky_way::inspection_camera(),
                    target: [0.; 3],
                    scale: nearby::VIEW_SCALE_MPC,
                    perspective: 0.,
                },
                false,
            );
            return;
        }
        if self.milky_way_selected {
            if !self.inspection {
                self.bookmark = Some(self.pose());
            }
            self.inspection = true;
            self.entry_scale = 0.024;
            self.view = View::Map;
            self.start_flight(
                Pose {
                    camera: milky_way::inspection_camera(),
                    target: milky_way::centre(),
                    scale: milky_way::DIAMETER_KPC / 1000. * 0.80,
                    perspective: 0.,
                },
                false,
            );
            return;
        }
        if let Some(g) = self
            .data
            .as_ref()
            .and_then(|d| self.selected.map(|i| &d.rows[i]))
        {
            let end = Pose {
                camera: extragalactic_model::inspection_camera(g),
                target: g.position(),
                scale: (g.physical_diameter_kpc / 1000. * 0.80).max(0.0005),
                perspective: 0.,
            };
            if !self.inspection {
                self.bookmark = Some(self.pose());
            }
            self.inspection = true;
            self.entry_scale = end.scale;
            self.view = View::Map;
            self.start_flight(end, false);
        }
        self.request_detail();
    }
    fn observed_angle(&mut self) {
        if self.milky_way_selected {
            return;
        }
        if !self.inspection {
            self.fly_to();
        }
        if let Some(g) = self
            .data
            .as_ref()
            .and_then(|d| self.selected.map(|i| &d.rows[i]))
        {
            let mut end = self
                .flight
                .as_ref()
                .filter(|f| !f.returning)
                .map(|f| f.to.clone())
                .unwrap_or_else(|| self.pose());
            end.camera = Camera::north_up(g.ra_deg, g.dec_deg);
            end.perspective = 0.;
            self.start_flight(end, false);
        }
    }
    fn reset(&mut self) {
        self.photo_focus = None;
        self.clear_body();
        self.star_selected = None;
        self.star_parent = None;
        self.nearby_active = false;
        self.nearby_parent = None;
        self.view = View::Map;
        self.inspection = false;
        self.milky_way_selected = false;
        self.bookmark = None;
        self.flight = None;
        self.perspective = 1.;
        self.target = milky_way::centre();
        self.camera = Camera::north_up(170., 35.);
        self.scale = self
            .data
            .as_ref()
            .map(|d| d.rows.iter().map(|g| g.distance_mpc).fold(1., f64::max) * 1.08)
            .unwrap_or(76.);
    }
    fn restore_overview(&mut self, animated: bool) {
        self.clear_body();
        self.star_selected = None;
        self.star_parent = None;
        self.nearby_active = false;
        self.nearby_parent = None;
        self.view = View::Map;
        if let Some(end) = self.bookmark.clone() {
            if animated {
                if self.flight.as_ref().is_some_and(|f| f.returning) {
                    return;
                }
                self.start_flight(end, true);
            } else {
                self.set_pose(&end);
                self.flight = None;
                self.inspection = false;
                self.bookmark = None;
                if self.photo_focus.is_some(){self.finish_photo_return();}
            }
        } else {
            self.reset();
        }
    }
    fn neighbourhood(&mut self) {
        if let Some(parent)=self.moon_parent.clone(){if !self.flight.as_ref().is_some_and(|f|f.returning){self.start_flight(parent,true);}return;}
        if let Some(parent) = self.body_parent.clone() {
            if !self.flight.as_ref().is_some_and(|f| f.returning) {
                self.start_flight(parent, true);
            }
            return;
        }
        if self.star_selected.is_some() {
            if self.flight.as_ref().is_some_and(|f| f.returning) {
                return;
            }
            if let Some(parent) = self.star_parent.clone() {
                self.start_flight(parent, true);
                return;
            }
        }
        if self.nearby_active {
            if self.flight.as_ref().is_some_and(|f| f.returning) {
                return;
            }
            if let Some(parent) = self.nearby_parent.clone() {
                self.start_flight(parent, true);
                return;
            }
        }
        self.restore_overview(true);
    }
    fn local_group(&mut self) {
        self.restore_overview(false);
        self.query.clear();
        self.kind = "All".into();
        self.bar_filter = "All".into();
        self.max_distance = 1.5;
        self.target = milky_way::centre();
        self.scale = 1.3;
    }
    fn inspector(&mut self, ctx: &egui::Context, data: &Arc<Collection>) {
        if let Some(i)=self.probe_selected {let craft=&solar::data().spacecraft[i];egui::SidePanel::right("external-galaxy-inspector").default_width(280.).show(ctx,|ui|{ui.heading(&craft.name);ui.label(format!("{} + {:.3} days",solar::data().epoch,self.system_days-solar::data().epoch_days));if ui.button("Back to Solar System").clicked(){self.neighbourhood();}if let Some(world)=craft.position_mpc(self.system_days){ui.label(format!("Distance from Sun: {:.3} AU",world.iter().map(|v|v*v).sum::<f64>().sqrt()/starmaps_app::extragalactic_planets::AU_MPC));}ui.hyperlink_to("JPL Horizons trajectory",craft.source["url"].as_str().unwrap_or("https://ssd.jpl.nasa.gov/horizons/"));ui.label(&craft.note);ui.small("No spacecraft mesh or physical-size estimate is invented; this is a location marker.");});return;}
        if let Some(planet) = self.current_planet().cloned() {
            let host = if self.star_selected==Some(solar::INDEX){planet.host_name.clone()}else{self.current_star().unwrap().label()};
            egui::SidePanel::right("external-galaxy-inspector").default_width(280.).width_range(250. ..=360.).resizable(true).show(ctx,|ui|{egui::ScrollArea::vertical().show(ui,|ui|{
                ui.heading(&planet.name);ui.label(format!("Host: {host}"));if self.star_selected==Some(solar::INDEX)&&["Moon","Mars","Venus","Titan"].contains(&planet.name.as_str())&&ui.button("Explore landing sites").clicked(){self.explorer.sites(&planet.name);}if ui.button(if self.moon_parent.is_some(){"Back to planet"}else{"Back to star system"}).clicked(){self.neighbourhood();}
                if !planet.moons.is_empty(){if ui.button("View moon orbits").clicked(){self.fit_moon_system();}for (j,moon)in planet.moons.iter().enumerate(){if ui.button(format!("Visit {}",moon.name)).clicked(){self.activate_moon(j);}}}
                for missing in &solar::data().unavailable_moons {if missing["parent"].as_str()==Some(planet.name.as_str()){ui.small(missing["reason"].as_str().unwrap_or("Moon orbit unavailable for this date"));}}
                if self.moon_system_active && self.moon_selected.is_none(){ui.label(format!("{} included moons · scroll out again for Solar System",planet.moons.len()));}
                if let Some(kind)=&planet.body_class{ui.label(kind);}
                if let Some(note)=&planet.surface_note{ui.small(note);}
                if let Some(model)=&planet.surface_model{ui.hyperlink_to(&model.credit,&model.source_page);}
                if let Some(centre)=&planet.orbit_center_name{ui.label(format!("Orbit centre: {centre}"));}
                if let Some(map)=&planet.observation{ui.separator();if let Some(texture)=solar_render::map_texture(ui.ctx(),map){let size=texture.size_vec2();let width=ui.available_width();ui.image((texture.id(),egui::vec2(width,width*size.y/size.x)));}ui.hyperlink_to(&map.credit,&map.source_page);ui.small(&map.note);}
                if let Some(map)=&planet.texture{ui.separator();if let Some(texture)=solar_render::texture(ui.ctx(),&planet){let width=ui.available_width();ui.image((texture.id(),egui::vec2(width,width/2.)));}ui.hyperlink_to(&map.credit,&map.source_page);ui.small(&map.note);}
                if let Some(url)=planet.state_source["url"].as_str(){ui.hyperlink_to("Dated JPL Horizons positions",url);}
                if planet.name=="Saturn"{if let Some(r)=&solar::data().rings{ui.hyperlink_to("Saturn ring dimensions",&r.source);ui.small(&r.note);}}
                if let Some(axes)=planet.shape_axes_km{ui.small(format!("Published reference semi-axes: {:.1} × {:.1} × {:.1} km",axes[0],axes[1],axes[2]));}
                if let Some(url)=&planet.shape_reference{ui.hyperlink_to("Published shape dimensions",url);}
                ui.separator();
                for(label,unit,q)in[("Radius","Earth radii",&planet.radius_earth),("Semi-major axis","AU",&planet.semi_major_au),("Orbital period","days",&planet.period_days),("Eccentricity","",&planet.eccentricity),("Inclination","°",&planet.inclination_deg),(if planet.mass_kind.as_deref()==Some("Msini"){"Minimum mass (M sin i)"}else{"Archive mass"},"Earth masses",&planet.mass_earth)]{
                    if let Some(q)=q{ui.strong(format!("{label}: {:.5} {unit}",q.value));if q.origin=="shape_derived"{ui.small("Radius derived from the archived mesh volume");}if q.origin=="archive_calculated"{ui.colored_label(Color32::LIGHT_YELLOW,"Archive estimate · not a measured value");}if let(Some(plus),Some(minus))=(q.error_plus,q.error_minus){ui.small(format!("+{plus:0.5} / −{:.5} {unit}",minus.abs()));}if let Some(url)=&q.reference_url{ui.hyperlink_to(&q.reference,url);}else{ui.small(&q.reference);}}else{ui.label(format!("{label}: not supplied"));}ui.add_space(5.);
                }
                if let Some(method)=&planet.discovery_method{ui.label(format!("Discovery: {method} · {}",planet.discovery_year.map(|y|y.to_string()).unwrap_or_default()));}
                if planet.controversial{ui.label("Archive controversy flag set");}
                ui.separator();ui.small(if planet.solar_orbit.is_some(){"Dated JPL Horizons positions. Satellite orbital distances are relative to the named parent; displayed orbital elements use the J2000 ecliptic. Body spin and texture registration are approximate."}else{"Orbital orientation and phase are illustrative; published inclination is used where available. Missing inclination uses a diagram plane; missing eccentricity uses a circular guide. This is not a current-position ephemeris."});ui.small("Spacecraft-derived maps may contain gaps or enhanced colour. Titan is shown in near-infrared. Locator rings are enlarged for picking; physical axes and orbital distances share one scale.");
            });});
            return;
        }

        if let Some(star) = self.current_star().cloned()
        {
            egui::SidePanel::right("external-galaxy-inspector").default_width(280.).width_range(250. ..=360.).resizable(true).show(ctx,|ui| {
                egui::ScrollArea::vertical().show(ui,|ui| {
                    ui.heading(if star.source_id=="Sun"{"Solar System".into()}else{star.label()});if star.source_id!="Sun"{ui.code(format!("Gaia {}",star.source_id));}else{ui.small(&solar::data().epoch);}
                    if star.source_id=="Sun" {self.small_bodies.controls(ui);}
                    if ui.button(if self.moon_parent.is_some(){"Back to planet"}else if self.body_parent.is_some(){"Back to star system"}else{"Back to Sun neighbourhood"}).clicked(){self.neighbourhood();}
                    if star.source_id=="Sun"&&self.body_parent.is_none(){ui.horizontal_wrapped(|ui|{if ui.button("Inner planets").clicked(){self.activate_inner_planets();}if ui.button("Kuiper belt").clicked(){self.fit_solar_extent(65.);}if ui.button("Voyager probes").clicked(){self.fit_solar_extent(250.);}});}
                    if star.system_radius_mpc().is_some(){if ui.button("View planetary system").clicked(){if self.body_parent.is_some(){self.neighbourhood();}else{self.activate_star(self.star_selected.unwrap());}}if star.radius_mpc().is_some()&&ui.button("View stellar photosphere").clicked(){self.activate_photosphere();}
                        if self.body_parent.is_none(){ui.horizontal(|ui|{if ui.button(if self.system_playing{"Pause orbits"}else{"Play orbits · 1 day/s"}).clicked(){self.system_playing=!self.system_playing;}if ui.button("Reset time").clicked(){self.system_days=if self.star_selected==Some(solar::INDEX){solar::data().epoch_days}else{0.};self.system_playing=false;}});ui.small(format!("{} · +{:.2} days",if star.source_id=="Sun"{solar::data().epoch.as_str()}else{"Illustrative phase"},if star.source_id=="Sun"{self.system_days-solar::data().epoch_days}else{self.system_days}));}
                        ui.small(if star.source_id=="Sun"{"Physical ellipsoids and spacecraft maps · dated JPL Horizons positions. Click a planet, then its moons. Surface registration and spin are approximate."}else{"Orbit distances and radii share one scale. Click the locator rings to approach a planet. Phase and ascending node are illustrative; missing inclination uses a diagram plane."});
                    }
                    for(index,planet)in star.planetary_system.iter().enumerate(){if star.source_id=="Sun"&&index==8{ui.separator();ui.heading("Dwarf planets");}if let Some(a)=&planet.semi_major_au {if ui.button(format!("{} · {:.5} AU",planet.name,a.value)).clicked(){self.activate_planet(index);}}else{ui.label(format!("{} · orbital distance unavailable",planet.name));}}
                    let value=|v:Option<f64>,suffix:&str|v.map(|n|format!("{n:0.5} {suffix}")).unwrap_or_else(||"Not provided".into());
                    if star.source_id=="Sun"{ui.separator();ui.heading("Spacecraft · dated positions");for craft in &solar::data().spacecraft{if ui.button(&craft.name).clicked(){self.explorer.activate(0,Some(craft.name.clone()));}}ui.small(&solar::data().belt_note);for b in &solar::data().belts{ui.hyperlink_to(format!("{} · {}–{} AU",b.name,b.inner_au,b.outer_au),&b.source);}for p in &solar::data().unavailable_spacecraft{ui.small(format!("{} · no trajectory for this date",p["name"].as_str().unwrap_or("")));}}
                    if star.source_id!="Sun" {
                    ui.separator();ui.heading(format!("{:.4} pc",star.distance_pc));ui.label(format!("{:.3} light-years from the Sun",star.distance_pc*3.26156));
                    if !star.names.is_empty(){ui.label(format!("Names: {}",star.names.join(" · ")));}
                    if let Some(source)=&star.name_source{ui.small(source);}
                    ui.separator();
                    for(label,text)in[("Right ascension",value(star.ra_deg,"°")),("Declination",value(star.dec_deg,"°")),("Gaia G",value(star.g_mag,"mag")),("Gaia BP",value(star.bp_mag,"mag")),("Gaia RP",value(star.rp_mag,"mag")),("Parallax",value(star.parallax_mas,"mas")),("Parallax error",value(star.parallax_error_mas,"mas")),("Formal distance σ",value(star.formal_sigma_pc,"pc")),("Review distance allowance",value(star.review_sigma_pc,"pc"))] {ui.label(format!("{label}: {text}"));}
                    if !star.planets.is_empty(){ui.separator();ui.label(format!("Linked planets: {}",star.planets.join(", ")));}
                    }
                    ui.separator();
                    ui.small(&star.colour_source);
                    if let Some(parameters)=&star.stellar_parameters {
                        if let Some(radius)=&parameters.radius_solar{ui.strong(format!("Radius: {:.4} R☉ · {:.0} km",radius.value,radius.value*695700.));ui.small(format!("+{} / −{} R☉",value(radius.error_plus,""),value(radius.error_minus.map(f64::abs),"")));if let Some(url)=&radius.reference_url{ui.hyperlink_to(&radius.reference,url);}}
                        else{ui.label("Radius unavailable · unresolved point");}
                        if let Some(temp)=&parameters.temperature_k{ui.label(format!("Effective temperature: {:.0} K",temp.value));if let Some(url)=&temp.reference_url{ui.hyperlink_to(&temp.reference,url);}}
                        if !parameters.spectral_types.is_empty(){ui.label(format!("Published spectral type: {}",parameters.spectral_types.join(" / ")));}
                    }else{ui.label("Radius and temperature unavailable · unresolved point");}
                    ui.separator();ui.small(if star.source_id=="Sun"{"Horizons geometric ICRF states at the displayed date; interpolation is bounded to the cached interval. Belts are illustrative samples. Surface spin and map registration are approximate."}else{"Distances follow the reviewed corrected-parallax policy. A source may represent an unresolved system. Photosphere texture and glow are illustrative."});
                    if star.source_id!="Sun"{if let Some(data)=&self.nearby_data{ui.small(&data.epoch);}}
                    ui.small("Drag to orbit this source · scroll out through Sun, Milky Way and galaxy overview.");
                });
            });
            return;
        }

        if self.nearby_active {
            egui::SidePanel::right("external-galaxy-inspector").default_width(280.).width_range(250. ..=360.).resizable(true).show(ctx,|ui| {
                ui.heading("Nearby Gaia stars");if ui.button("Visit our Solar System").clicked(){self.activate_solar_system();}ui.label(format!("{} verified stars within 50 pc of the Sun",self.nearby_points.len()));
                ui.label("Actual catalogue positions · rotate around the Sun · scroll out to return to the Milky Way, then out again for the galaxy overview.");
                if ui.button("Back to Milky Way").clicked(){self.neighbourhood();}
                ui.separator();ui.strong("Gaia reviewed nearby core");ui.label("A quality-selected local sample, not a complete census. Distances use the existing reviewed parallax policy. Point colours approximate Gaia BP–RP; point sizes do not encode physical stellar radii.");
                if let Some(data)=&self.nearby_data {ui.small(&data.epoch);}
            });
            return;
        }

        if self.milky_way_selected {
            egui::SidePanel::right("external-galaxy-inspector").default_width(280.).width_range(250. ..=360.).resizable(true).show(ctx,|ui| {
                ui.heading("Milky Way");ui.small("Our galaxy · structural reference");
                if ui.add_sized([ui.available_width(),30.],egui::Button::new("View 3D Milky Way")).clicked(){self.activate_milky_way();}
                ui.separator();ui.strong("Sun / Solar System");ui.label("Marked in gold at its fixed position, 8.2 kpc from the Galactic Centre.");
                ui.label("Click the Sun to visit nearby Gaia stars. Scroll out to return to your saved overview.");
                if ui.add_enabled(self.nearby_data.is_some(),egui::Button::new("Visit nearby Gaia stars")).clicked(){self.activate_sun();}
                if !self.nearby_error.is_empty(){ui.small(&self.nearby_error);}
                ui.separator();ui.heading("Barred spiral · 30 kpc reference disc");
                ui.label("100,000 light samples with a thick disc, central bar and rounded bulge. Arms, depth and colours are illustrative estimates.");
                ui.small("We view our galaxy from inside. This whole-galaxy model is separate from the measured stars in Milky Way (Gaia) mode.");
                ui.hyperlink_to("Disc reference: ESA","https://www.esa.int/articles/about-us/directorates/science/gaia/guide-to-our-galaxy");
                ui.hyperlink_to("Bar structure: MPE","https://www.mpe.mpg.de/6327456/StellarStructure");
            });
            return;
        }
        let Some(index) = self.selected else {
            return;
        };
        let g = &data.rows[index];
        let photos = &data.observations[index];
        if self.selected_photo >= photos.len().max(1) {
            self.selected_photo = 0;
        }
        egui::SidePanel::right("external-galaxy-inspector").default_width(280.).width_range(250. ..=360.).resizable(true).show(ctx,|ui| {
            egui::ScrollArea::vertical().show(ui,|ui| {
                ui.heading(&g.display_name);ui.small(format!("{} / PGC {}",g.name,g.pgc));
                if ui.add_sized([ui.available_width(),30.],egui::Button::new("View 3D galaxy")).clicked(){self.activate(index);}
                ui.separator();
                ui.strong("Observed astronomical images");
                if photos.len()>1 {
                    egui::ComboBox::from_id_salt("observed-galaxy-image").selected_text(&photos[self.selected_photo].record.title).show_ui(ui,|ui| {
                        for (i,p) in photos.iter().enumerate() {ui.selectable_value(&mut self.selected_photo,i,&p.record.title);}
                    });
                }
                let selected=photos.get(self.selected_photo);
                if self.original.as_ref().is_none_or(|(i,p,_)|*i!=index||*p!=self.selected_photo) {
                    let bytes=selected.map(|p|p.jpeg.as_slice()).unwrap_or(&data.images[index].original_jpeg);
                    if let Ok(image)=image::load_from_memory(bytes) {
                        let rgba=image.into_rgba8();
                        self.original=Some((index,self.selected_photo,ctx.load_texture(format!("observed-galaxy-{}-{}",g.pgc,self.selected_photo),egui::ColorImage::from_rgba_unmultiplied([rgba.width() as usize,rgba.height() as usize],rgba.as_raw()),egui::TextureOptions::LINEAR)));
                    }
                }
                if let Some((_,_,image))=&self.original {let width=ui.available_width().min(360.);ui.image((image.id(),Vec2::new(width,width*image.aspect_ratio().recip())));}
                let (credit,policy,source,band,coverage)=if let Some(p)=selected {
                    (&p.record.credit,&p.record.policy_url,&p.record.source_page,p.record.band.as_str(),p.record.coverage.as_str())
                }else{(&g.credit,&g.policy_url,&g.image_url,"Legacy Surveys optical composite","Original observed 512px survey cutout; may contain foreground sources and survey artefacts.")};
                ui.small(band);ui.small(coverage);
                ui.label(egui::RichText::new(credit).size(10.));
                ui.horizontal_wrapped(|ui|{ui.hyperlink_to("Image source",source);ui.hyperlink_to(selected.map(|p|p.record.license_label.as_str()).filter(|s|!s.is_empty()).unwrap_or("Image terms"),policy);});
                ui.separator();
                let c=&g.details.classification;
                ui.heading(if c.display.is_empty(){g.morphology.as_str()}else{c.display.as_str()});
                ui.label(format!("{} · {}",g.morphology,if c.bar.is_empty(){"Bar unknown"}else{&c.bar}));
                if !c.ring.is_empty() && c.ring!="Not recorded" {ui.small(&c.ring);}
                if !c.code.is_empty() {ui.small(format!("RC3 code {}{}",c.code,if c.uncertain {" · classification flagged uncertain"}else{""}));}
                if !c.source.is_empty() {ui.hyperlink_to(&c.source,&c.source_url);}
                ui.label(&g.details.description);
                ui.separator();ui.heading(format!("{:.4} Mpc",g.distance_mpc));
                ui.label(format!("{:.1} million light-years",g.distance_mpc*3.26156));
                if let (Some(lo),Some(hi))=(g.distance_lo68_mpc,g.distance_hi68_mpc) {ui.small(format!("68% interval: {lo:0.4}–{hi:0.4} Mpc"));}
                ui.small(format!("RA {:.5}° · Dec {:.5}°",g.ra_deg,g.dec_deg));
                ui.small(format!("D25 diameter {:.2} arcmin · {:.1} kpc",2.*g.semi_major_arcmin,g.physical_diameter_kpc));
                ui.small(format!("B {:.2} · distance method {} · {} measurements",g.b_mag,g.distance_method,g.distance_measurements));
                ui.separator();ui.strong("Point-based 3D estimate");
                if let Some(model)=starmaps_app::extragalactic_structure::disc(g.pgc) {
                    ui.colored_label(Color32::from_rgb(235,190,115),"Inferred 3D structure · constrained disc");
                    ui.small(format!("Approximate inclination {}°, PA {}°. Thickness and central rounding are bounded modelling assumptions, not individual star depths.",model.inclination_deg,model.pa_deg));
                    ui.hyperlink_to("Orientation / kinematic evidence",model.source);
                } else {ui.small("Photo-only light: internal depth is unresolved; this does not assert a physically flat galaxy.");}
                if let Some(guide)=&data.guides[index] {ui.small(format!("Colour reference: {}",guide.spec.source_observation_id));}
                if let Some(inc)=g.details.orientation.inclination_deg {ui.small(format!("HECATE inclination {inc:0.1}° · PA {:.1}°",g.details.orientation.position_angle_deg.unwrap_or(0.)));}
                for reference in &g.details.references {ui.hyperlink_to(&reference.title,&reference.url);}
                egui::CollapsingHeader::new("Source fields & sample limits").show(ui,|ui| {
                    ui.small(data.metadata["selection"].as_str().unwrap_or("Selected illustration sample; not a complete census"));
                    ui.small(&g.details.orientation.limitations);
                    if let Ok(v)=serde_json::from_str::<serde_json::Value>(&g.native_json) {ui.code(serde_json::to_string_pretty(&v).unwrap());}
                });
            });
        });
    }

    pub fn audit(&self) -> serde_json::Value {
        if self.integrated_active && !self.catalogue.active{return self.integrated.audit();}
        if self.explorer.active{return serde_json::json!({"explorer":self.explorer.audit()});}
        if self.catalogue.active {
            return self.catalogue.audit();
        }
        if self.photo_focus.is_some(){return serde_json::json!({"representation":if self.view==View::Sky{"registered_observed_plane"}else{"photo_light_plane"},"photo_focus":self.photo_audit(),"catalogue_layers":self.layers.audit(),"view":if self.view==View::Sky{"sky"}else{"map"},"view_scale_mpc":self.scale,"target_mpc":self.target,"camera_rows":if self.view==View::Sky{self.sky_camera.rows}else{self.camera.rows},"fov_deg":self.fov,"perspective_mix":self.perspective,"projection":if self.flight.is_some(){"hybrid_transition"}else{"orthographic_inspection"},"plot_rect":self.plot_rect,"transition_active":self.flight.is_some(),"transition_samples":self.flight_samples,"inspection":true,"selected_pgc":self.photo_focus.as_ref().map(|f|f.candidate.pgc),"generated_depth":self.layers.photos.audit()["generated_depth"],"model_particles":self.layers.photos.audit()["drawn_points"],"photo_surfaces_in_scene":if self.view==View::Sky{1}else{0},"physical_scale":true,"error":self.error});}
        self.data.as_ref().map(|d|serde_json::json!({"catalogue_layers":self.layers.audit(),"collection":d.audit(),"on_screen":self.on_screen,"textures":self.textures.len(),
            "view_scale_mpc":self.scale,"target_mpc":self.target,"camera_rows":if self.view==View::Sky {self.sky_camera.rows}else{self.camera.rows},"fov_deg":self.fov,
            "view":match self.view{View::Map=>"map",View::Sky=>"sky",View::Gallery=>"images"},"nearby_gaia":{"active":self.nearby_active,"stars":self.nearby_points.len(),"radius_pc":nearby::RADIUS_PC,"mix":self.nearby_mix(),"checks":self.nearby_checks,"error":self.nearby_error},"orbit_pivot_mpc":self.target,"scroll_out_returns":true,"selected_star":self.current_star(),"star_marker":self.star_marker,"selected_planet":self.current_planet(),"selected_moon":self.moon_selected,"selected_spacecraft":self.probe_selected.map(|i|&solar::data().spacecraft[i].name),"photosphere_focus":self.photosphere_focus,"planetary_system":self.system_checks,"stellar_surface":self.stellar_surface,"selected_pgc":if self.milky_way_selected{None}else{self.selected.map(|i|d.rows[i].pgc)},"milky_way_selected":self.milky_way_selected,"sun_marker":self.sun_marker,
            "plot_rect":self.plot_rect,"glyph_checks":self.glyph_checks,"stellar_filters_applied":false,"image_glyphs_enlarged":false,
            "representation":if self.inspection {"volumetric_points"}else if self.view==View::Gallery {"photo_gallery"}else if self.view==View::Map {"adaptive_volumetric_points"}else{"catalogue_markers"},
            "milky_way_model":self.milky_way_check,"default_orbit_pivot_mpc":milky_way::centre(),"flight_seconds":FLIGHT_SECONDS,"return_flight_seconds":RETURN_SECONDS,"moon_system_active":self.moon_system_active,"home_reference":{"label":"Milky Way centre","origin_mpc":milky_way::centre(),"sun_origin_mpc":[0.,0.,0.],"world_marker_visible":self.home_marker_visible,"locator_visible":self.view==View::Map&&self.selected.is_some()&&!self.milky_way_selected,"distance_mpc":self.selected.map(|i|milky_way::distance(d.rows[i].position())),"direction_right_down_forward":self.selected.map(|i|milky_way::direction(&self.camera,d.rows[i].position()))},"transition_active":self.flight.is_some(),"transition_samples":self.flight_samples,"perspective_mix":self.perspective,"projection":if self.flight.is_some(){"hybrid_transition"}else if self.inspection {"orthographic_inspection"}else{"perspective"},"inspection":self.inspection,"detail_ready":self.milky_way_selected||self.detail_loaded,
            "model_particles":self.model_particles,"generated_points":if self.nearby_active{self.nearby_points.len()}else if self.milky_way_selected{milky_way::POINTS}else{self.focus_model.len()},"model_checks":self.model_checks,"physical_scale":self.inspection,
            "point_size_logical_pixels":self.point_size,"overview_point_budget":extragalactic_model::OVERVIEW_POINT_BUDGET,"overview_models":self.overview_checks,"overview_detail_cached":self.overview_models.len(),"overview_detail_limit":extragalactic_model::OVERVIEW_DETAIL_LIMIT,"photo_surfaces_in_scene":0,
            "disc_points":self.focus_model.iter().filter(|p|p.component==0).count(),"bulge_points":self.focus_model.iter().filter(|p|p.component==1).count(),
            "selected_photo":self.selected_photo})).unwrap_or(serde_json::Value::Null)
    }
    pub fn app_view(&self) -> crate::app_navigation::View {
        use crate::app_navigation::View as AppView;
        if self.catalogue.active {
            if self.catalogue.images_open() { AppView::GalaxyPhotos } else { AppView::GalaxyCatalogues }
        } else if self.integrated_active { AppView::GalaxyAtlas }
        else { AppView::GalaxyIllustrated }
    }
    pub fn open_view(&mut self, view: crate::app_navigation::View) {
        use crate::app_navigation::View as AppView;
        match view {
            AppView::GalaxyAtlas => { if self.photo_focus.is_some(){self.restore_overview(false);}self.catalogue.cancel_work(); self.catalogue.active = false; self.integrated_active = true; self.view = View::Map; }
            AppView::GalaxyIllustrated => { self.catalogue.cancel_work(); self.catalogue.active=false; self.integrated_active=false; self.view=View::Map; }
            AppView::GalaxyPhotos => { self.catalogue.open_images(); }
            AppView::GalaxyCatalogues => { self.catalogue.open_catalogues(); }
            _ => {}
        }
    }
    pub fn show(&mut self, ctx: &egui::Context) -> Option<String> {
        if let Some(q)=self.initial_inspect.as_deref().and_then(|q|q.strip_prefix("Spacecraft:")).map(str::to_owned){self.initial_inspect=None;self.explorer.activate(0,Some(q));}
        if let Some(q)=self.initial_inspect.as_deref().and_then(|q|q.strip_prefix("LandingSite:")).map(str::to_owned){self.initial_inspect=None;self.explorer.activate(1,Some(q));}
        if self.initial_inspect.as_deref()==Some("ScienceFiction"){self.initial_inspect=None;self.explorer.activate(2,None);}
        if self.explorer.active {self.explorer.show(ctx);return None;}

        if self.catalogue.active || self.integrated_active {
            let mut switch = None;
            egui::TopBottomPanel::top("navigation").show(ctx, |ui| {
                ui.horizontal_wrapped(|ui| {
                    ui.strong("STARMAPS");
                    ui.separator();
                    if let Some(view)=crate::app_navigation::menu(ui,self.app_view()){switch=Some(view.route().into());}
                    ui.separator();
                    if self.integrated_active && !self.catalogue.active {
                        ui.weak("Galaxy view");
                    } else {
                    for (id, label) in starmaps_app::SOURCES
                        .into_iter()
                        .chain([("galaxy-preview", "Milky Way (Gaia)")])
                    {
                        if ui.button(label).clicked() {
                            switch = Some(id.to_owned());
                        }
                    }
                    if ui.button("Earth sky").clicked(){switch=Some("earth-sky".into());}
                    let _ = ui.selectable_label(true, "Galaxies · F5");
                    if ui.button("Spacecraft & landers").clicked(){self.explorer.activate(0,None);}
                    if ui.button("Science-fiction subsets").clicked(){self.explorer.activate(2,None);}
                    }
                });
            });
            if !ctx.wants_keyboard_input() {
                for (key, id) in [
                    (egui::Key::F1, "legacy"),
                    (egui::Key::F2, "hipparcos-1997"),
                    (egui::Key::F3, "gaia-dr4"),
                    (egui::Key::F4, "galaxy-preview"),
                ] {
                    if ctx.input(|i| i.key_pressed(key)) {
                        switch = Some(id.into());
                    }
                }
                if ctx.input(|i| i.key_pressed(egui::Key::Escape)) {
                    switch = Some(String::new());
                }
            }
            if self.integrated_active && !self.catalogue.active {
                match self.integrated.show(ctx,self.catalogue.format){
                    unified::Action::Photos=>self.catalogue.open_images(),
                    unified::Action::Native(source)=>{self.catalogue.open_catalogues();self.catalogue.source=source.into();self.catalogue.filter.sky=source=="sga";},
                    unified::Action::None=>{},
                }
            } else if self.catalogue.show(ctx) {
                self.catalogue.cancel_work();
                self.catalogue.active = false;
                self.integrated_active = true;
            }
            return switch;
        }
        self.layers.poll();
        self.layers.photos.poll(ctx);
        self.poll(ctx);
        if self.system_playing && self.flight.is_none() && self.body_parent.is_none() {
            self.system_days += ctx.input(|i| i.stable_dt.clamp(0., 0.1)) as f64;
            if self.star_selected==Some(solar::INDEX)&&self.system_days>=solar::data().valid_days.map(|r|r[1]).unwrap_or(solar::MAX_DAYS) {self.system_days=solar::data().valid_days.map(|r|r[1]).unwrap_or(solar::MAX_DAYS);self.system_playing=false;}
        }
        self.advance_flight();
        let mut switch = None;
        egui::TopBottomPanel::top("navigation").show(ctx, |ui| {
            ui.horizontal_wrapped(|ui| {
                ui.strong("STARMAPS");
                ui.separator();
                if let Some(view)=crate::app_navigation::menu(ui,self.app_view()){switch=Some(view.route().into());}
                ui.separator();
                for (id, label) in starmaps_app::SOURCES
                    .into_iter()
                    .chain([("galaxy-preview", "Milky Way (Gaia)")])
                {
                    if ui.button(label).clicked() {
                        switch = Some(id.to_owned());
                    }
                }
                if ui.button("Earth sky").clicked(){switch=Some("earth-sky".into());}
                    let _ = ui.selectable_label(true, "Galaxies · F5");
                    if ui.button("Spacecraft & landers").clicked(){self.explorer.activate(0,None);}
                    if ui.button("Science-fiction subsets").clicked(){self.explorer.activate(2,None);}
            });
        });
        if !ctx.wants_keyboard_input() {
            if self.view != View::Gallery {
                let (x, y, dt) = ctx.input(|i| {
                    (
                        i.key_down(egui::Key::ArrowRight) as u8 as f64
                            - i.key_down(egui::Key::ArrowLeft) as u8 as f64,
                        i.key_down(egui::Key::ArrowDown) as u8 as f64
                            - i.key_down(egui::Key::ArrowUp) as u8 as f64,
                        i.unstable_dt.clamp(0.001, 0.1) as f64,
                    )
                });
                if (x != 0. || y != 0.) && self.flight.is_none() {
                    let c = if self.view == View::Sky {
                        &mut self.sky_camera
                    } else {
                        &mut self.camera
                    };
                    c.turn(x * dt * 1.5, y * dt * 1.5);
                }
            }
            for (key, id) in [
                (egui::Key::F1, "legacy"),
                (egui::Key::F2, "hipparcos-1997"),
                (egui::Key::F3, "gaia-dr4"),
                (egui::Key::F4, "galaxy-preview"),
            ] {
                if ctx.input(|i| i.key_pressed(key)) {
                    switch = Some(id.into());
                }
            }
            if ctx.input(|i| i.key_pressed(egui::Key::Escape)) {
                if self.inspection {
                    self.neighbourhood();
                } else {
                    switch = Some(String::new());
                }
            }
            if ctx.input(|i| i.key_pressed(egui::Key::R)) {
                if self.inspection {
                    self.fly_to();
                } else {
                    self.reset();
                }
            }
        }
        if self.photo_focus.is_some(){self.show_photo(ctx);return switch;}
        let data = self.data.clone();
        let visible: Vec<usize> = data
            .as_ref()
            .map(|d| {
                d.rows
                    .iter()
                    .enumerate()
                    .filter(|(_, g)| {
                        g.matches(&self.query.to_lowercase(), &self.kind, self.max_distance)
                            && (self.bar_filter == "All"
                                || g.details.classification.bar == self.bar_filter)
                    })
                    .map(|(i, _)| i)
                    .collect()
            })
            .unwrap_or_default();
        if !self.milky_way_selected && self.selected.is_none_or(|i| !visible.contains(&i)) {
            if self.inspection {
                self.restore_overview(false);
            }
            if let Some(&i) = visible.first() {
                self.select(i);
            } else {
                self.selected = None;
                self.original = None;
            }
        }
        egui::TopBottomPanel::bottom("external-galaxy-status").show(ctx, |ui| {
            ui.horizontal_wrapped(|ui| {
                ui.small(if self.nearby_active {format!("{} Gaia stars · within 50 pc",self.nearby_points.len())}else{format!(
                    "{} prepared models · {}",
                    visible.len(), self.layers.photos.atlas_summary()
                )});
                ui.separator();
                ui.small(if self.planet_selected.is_some(){if self.star_selected==Some(solar::INDEX){if self.current_planet().is_some_and(|p|p.surface_model.is_some()){"Dated Horizons position · physical irregular mesh · source photographs in panel"}else{"Dated Horizons position · physical ellipsoid · spacecraft-derived surface map"}}else{"Catalogue orbit and radius provenance · illustrative neutral surface"}}else if self.body_parent.is_none()&&self.current_star().and_then(|s|s.system_radius_mpc()).is_some(){if self.star_selected==Some(solar::INDEX){"Physical scale · dated JPL positions · surface maps, moons and spacecraft"}else{"Physical orbit scale · illustrative orientation and phase · click planet locators"}}else if self.current_star().and_then(|s|s.radius_mpc()).is_some(){"Published stellar radius · measurement-based colour · illustrative photosphere"}else if self.nearby_active {"Verified nearby Gaia stars · catalogue positions · Sun marked"}else if self.inspection {
                    if self.milky_way_selected {"Milky Way · illustrative point model · Sun marked"}else{"Image-guided geometry · evidence and assumptions in inspector"}
                } else {
                    "Point models · adaptive detail · small visibility boost at wide scales · positions in Mpc"
                });
            });
        });
        egui::SidePanel::left("external-galaxy-controls")
            .default_width(220.)
            .width_range(190. ..=280.)
            .resizable(true)
            .show(ctx, |ui| {
                if ui.button("All verified galaxy catalogues").clicked(){self.catalogue.active=true;}
                if ui.button("All downloaded galaxy photographs").clicked(){self.catalogue.open_images();}
                if ui.button("Fit all verified galaxy images").clicked(){if let Some(extent)=self.layers.image_extent_pc(){self.restore_overview(false);self.scale=extent/1e6*1.12;}}
                ui.small("Images & detailed models; catalogue-only markers start hidden.");
                if let Some(f)=self.layers.controls(ui){
                    if let Some(object)=self.layers.selected_image(){self.activate_photo(object);}else{self.apply_layer_focus(f);}
                }
                ui.separator();
                if self.nearby_active {
                    ui.heading("Find a Gaia star");
                    ui.add(egui::TextEdit::singleline(&mut self.star_query).hint_text("Name or exact source ID"));
                    ui.small("Click a point or row to approach · scroll out to return one level.");
                    let query=self.star_query.trim().to_lowercase();let mut chosen=None;
                    if let Some(nearby)=&self.nearby_data {
                        let rows:Vec<_>=nearby.stars.iter().enumerate().filter(|(_,s)|query.is_empty()||s.source_id.contains(&query)||s.names.iter().any(|n|n.to_lowercase().contains(&query))).take(150).collect();
                        ui.small(format!("Showing {} of {} sources",rows.len(),nearby.stars.len()));
                        egui::ScrollArea::vertical().show(ui,|ui|{for(index,star)in rows{if ui.add_sized([ui.available_width(),42.],egui::Button::new(format!("{}\n{:.3} pc",star.label(),star.distance_pc)).selected(self.star_selected==Some(index))).clicked(){chosen=Some(index);}}});
                    }
                    if let Some(index)=chosen{self.activate_star(index);}return;
                }
                ui.heading("Photographed galaxies");
                ui.small("These filters select detailed models. Use the catalogue search above for all HECATE entries.");
                ui.add(egui::TextEdit::singleline(&mut self.query).hint_text("Name, alias or PGC"));
                let mut quick = None;
                ui.horizontal(|ui| {
                    for (label, pgc) in [("M31", 2557), ("LMC", 17223), ("SMC", 3085)] {
                        if ui.button(label).clicked() {
                            quick = Some(pgc);
                        }
                    }
                });
                if let Some(pgc) = quick {
                    self.query.clear();
                    self.kind = "All".into();
                    self.bar_filter = "All".into();
                    self.max_distance = 80.;
                    if let Some(i) = data
                        .as_ref()
                        .and_then(|d| d.rows.iter().position(|g| g.pgc == pgc))
                    {
                        self.activate(i);
                    }
                }
                egui::CollapsingHeader::new("Filters").show(ui, |ui| {
                    egui::ComboBox::from_label("Type")
                        .selected_text(&self.kind)
                        .show_ui(ui, |ui| {
                            for k in ["All", "Spiral", "Elliptical", "Lenticular", "Irregular"] {
                                ui.selectable_value(&mut self.kind, k.into(), k);
                            }
                        });
                    egui::ComboBox::from_label("Bar")
                        .selected_text(&self.bar_filter)
                        .show_ui(ui, |ui| {
                            for k in [
                                "All",
                                "Strong bar",
                                "Intermediate bar",
                                "Unbarred",
                                "Unknown",
                                "Not applicable",
                            ] {
                                ui.selectable_value(&mut self.bar_filter, k.into(), k);
                            }
                        });
                    ui.add(
                        egui::Slider::new(&mut self.max_distance, 0.01..=80.)
                            .logarithmic(true)
                            .text("≤ Mpc"),
                    );
                    if ui.button("Clear filters").clicked() {
                        self.query.clear();
                        self.kind = "All".into();
                        self.bar_filter = "All".into();
                        self.max_distance = 80.;
                    }
                });
                ui.horizontal(|ui| {
                    if ui.button("Local Group").clicked() {
                        self.local_group();
                    }
                    if ui.button("All galaxies").clicked() {
                        self.query.clear();
                        self.kind = "All".into();
                        self.bar_filter = "All".into();
                        self.max_distance = 80.;
                        self.reset();
                    }
                });
                if ui.button("Milky Way & Clouds").on_hover_text("Physical-size reference · orbit the Galactic Centre").clicked() {
                    self.local_group(); self.max_distance=0.15; self.scale=0.075;
                }
                egui::CollapsingHeader::new("Milky Way · reference model").show(ui,|ui| {
                    ui.small("30 kpc stellar disc · 8.2 kpc Sun–centre distance · Galactic plane orientation. 100,000 available points; detail increases on approach.");
                    ui.small("Bar at 27° to the Sun–centre line. Arms, thickness and colours are illustrative estimates; the Gaia measurements remain in Stars mode.");
                    ui.hyperlink_to("Disc size: ESA","https://www.esa.int/articles/about-us/directorates/science/gaia/guide-to-our-galaxy");
                    ui.hyperlink_to("Bar: MPE","https://www.mpe.mpg.de/6327456/StellarStructure");
                });
                if self.pending.is_some() {
                    ui.horizontal(|ui| {
                        ui.spinner();
                        ui.small("Loading local catalogue…");
                    });
                }
                if !self.error.is_empty() {
                    ui.colored_label(Color32::LIGHT_RED, &self.error);
                }
                ui.separator();
                let mut chosen = None;
                if let Some(data) = &data {
                    egui::ScrollArea::vertical()
                        .id_salt("galaxy-list")
                        .show_rows(ui, 46., visible.len(), |ui, range| {
                            for j in range {
                                let i = visible[j];
                                let g = &data.rows[i];
                                if ui
                                    .add_sized(
                                        [ui.available_width(), 42.],
                                        egui::Button::new(format!(
                                            "{}\n{:.3} Mpc · {}",
                                            g.display_name, g.distance_mpc, g.morphology
                                        ))
                                        .selected(!self.milky_way_selected && self.selected == Some(i)),
                                    )
                                    .clicked()
                                {
                                    chosen = Some(i);
                                }
                            }
                        });
                }
                if let Some(i) = chosen {
                    self.activate(i);
                }
            });
        if let Some(data) = &data {
            if self.layers.selected.is_none() {
                self.inspector(ctx, data);
            }
        }
        self.on_screen = 0;
        self.model_particles = 0;
        self.model_checks.clear();
        self.overview_checks.clear();
        self.layers.clear_frame();
        self.home_marker_visible = false;
        self.milky_way_check = serde_json::Value::Null;
        self.sun_marker = serde_json::Value::Null;
        self.star_marker = serde_json::Value::Null;
        self.stellar_surface = serde_json::Value::Null;
        self.system_checks = serde_json::Value::Null;
        self.glyph_checks.clear();
        let mut atlas_pick=None;
        egui::CentralPanel::default().frame(egui::Frame::NONE.fill(Color32::from_rgb(6,10,16))).show(ctx,|ui|{
            ui.horizontal_wrapped(|ui|{
                if ui.selectable_label(!self.inspection&&self.view==View::Map,if self.moon_parent.is_some(){"Planet"}else if self.body_parent.is_some(){"Star system"}else if self.star_selected.is_some(){"Sun neighbourhood"}else if self.nearby_active{"Milky Way"}else{"Overview"}).clicked(){self.neighbourhood();}
                if ui.selectable_label(self.view==View::Gallery,"Photos").clicked(){self.restore_overview(false);self.milky_way_selected=false;self.view=View::Gallery;}
                if ui.selectable_label(self.view==View::Sky,"Sky positions").clicked(){self.restore_overview(false);self.milky_way_selected=false;self.view=View::Sky;}
                if self.inspection {ui.separator();if ui.button(if self.moon_parent.is_some(){"Back to planet"}else if self.body_parent.is_some(){"Back to star system"}else if self.star_selected.is_some(){"Back to Sun neighbourhood"}else if self.nearby_active{"Back to Milky Way"}else{"Back to overview"}).clicked(){self.neighbourhood();}if ui.button("Reset model · R").clicked(){self.fly_to();}if !self.milky_way_selected&&ui.button("Observed angle").clicked(){self.observed_angle();}}
            });
            let Some(data)=&data else {ui.centered_and_justified(|ui|{ui.label("Loading the local galaxy collection…");});return;};
            ui.heading(if let Some(i)=self.probe_selected{solar::data().spacecraft[i].name.clone()}else if let Some(planet)=self.current_planet(){planet.name.clone()}else if let Some(star)=self.current_star() {format!("{} · {}",star.label(),if !self.photosphere_focus&&star.system_radius_mpc().is_some(){"planetary system"}else if star.source_id=="Sun"{"solar photosphere"}else{"Gaia source"})}else if self.nearby_active {"Nearby Gaia stars · Sun neighbourhood".into()}else if self.inspection&&self.milky_way_selected {"Milky Way · 3D point model".into()}else if self.inspection {self.selected.map(|i|format!("{} · 3D point model",data.rows[i].display_name)).unwrap_or_default()}else if self.view==View::Gallery {"Galaxy photographs".into()}else if self.view==View::Sky {"Celestial catalogue positions · ICRS".into()}else{"Galaxy overview".into()});
            ui.small(if self.moon_selected.is_some(){"Drag to orbit this moon · scroll out to the saved parent view"}else if self.moon_system_active&&self.planet_selected.is_some(){"Full included moon system · click a moon · scroll out again for Solar System"}else if self.planet_selected.is_some(){"Drag to orbit this body · scroll out through its moons to the saved star system"}else if self.photosphere_focus{"Stellar photosphere · scroll out to the star system"}else if self.star_selected.is_some(){"Click a planet or the star · scroll out to the saved Sun neighbourhood"}else if self.nearby_active {"Real Gaia catalogue stars · drag to orbit the Sun · scroll out to return to the Milky Way"}else if self.inspection&&self.milky_way_selected {"Drag to orbit the Galactic Centre · click Sun for nearby Gaia stars · scroll out to return to overview"}else if self.inspection {"Drag to orbit this galaxy · scroll out to return to overview · photograph and information on the right"}else{"Orbit centred on the Milky Way · click a galaxy to inspect · scroll out to return"});
            if visible.is_empty()&&!self.milky_way_selected{ui.label("No prepared models match. Catalogue objects remain available.");if self.view==View::Gallery||(!self.layers.galaxies&&!self.layers.planets&&!self.layers.tracers){return;}}
            if self.view==View::Gallery {
                let cols=((ui.available_width()/165.).floor()as usize).max(1);let width=(ui.available_width()/cols as f32-12.).clamp(32.,190.);let mut chosen=None;
                egui::ScrollArea::vertical().show_rows(ui,width+80.,visible.len().div_ceil(cols),|ui,range|{for row in range{ui.horizontal(|ui|{for j in row*cols..((row+1)*cols).min(visible.len()) {let i=visible[j];ui.vertical(|ui|{ui.set_width(width);if ui.add(egui::Button::image((self.textures[i].id(),Vec2::splat(width)))).clicked(){chosen=Some(i);}ui.small(&data.rows[i].display_name);ui.add(egui::Label::new(egui::RichText::new(&data.rows[i].credit).size(9.)).truncate()).on_hover_text(&data.rows[i].credit);self.on_screen+=1;});}});}});
                if let Some(i)=chosen{self.activate(i);}return;
            }
            ui.horizontal(|ui|{ui.set_min_height(24.);if self.inspection {if self.planet_selected.is_some(){ui.small(if self.current_planet().and_then(|p|p.radius_mpc()).is_some(){"Physical body dimensions · real imagery and radius sources in the information panel"}else{"Planet radius unavailable · unresolved marker"});}else if !self.photosphere_focus&&self.current_star().and_then(|s|s.system_radius_mpc()).is_some(){ui.small(if self.star_selected==Some(solar::INDEX){"Solar System · physical axes · dated JPL positions · belts are population samples"}else{"Planetary system · orbits in AU · illustrative phase and sky orientation"});}else if let Some(radius)=self.current_star().and_then(|s|s.stellar_parameters.as_ref()?.radius_solar.as_ref()){ui.small(format!("Photosphere · {:.4} R☉ · scroll to zoom",radius.value));}else if !self.milky_way_selected&&self.detail_pending.is_some(){ui.spinner();ui.small("Building dense point cloud…");}else{ui.small(format!("{} points",if self.nearby_active{self.nearby_points.len()}else if self.milky_way_selected{milky_way::POINTS}else{self.focus_model.len()}));}if self.current_star().and_then(|s|s.radius_mpc()).is_none(){ui.add(egui::Slider::new(&mut self.point_size,0.7..=1.8).text("Point size"));}}else{ui.small("Scroll to zoom around the Milky Way · click a galaxy to approach");}});
            let(response,painter)=ui.allocate_painter(ui.available_size(),Sense::click_and_drag());let rect=response.rect;let size=[rect.width()as f64,rect.height()as f64];self.plot_rect=[rect.min.x,rect.min.y,rect.width(),rect.height()];
            if self.flight.is_none() {for event in ctx.input(|i|i.events.clone()){match event{
                egui::Event::PointerButton{pos,pressed,..}=>{if pressed&&rect.contains(pos){self.drag=Some((pos,false));}if !pressed{self.drag=None;}},
                egui::Event::PointerMoved(pos)=>if let Some((last,pan))=self.drag {let delta=pos-last;self.drag=Some((pos,pan));let c=if self.view==View::Sky{&mut self.sky_camera}else{&mut self.camera};c.turn(delta.x as f64*0.004,-delta.y as f64*0.004);},
                egui::Event::PointerGone=>self.drag=None,_=>{}
            }}}
            if self.flight.is_none() && response.hovered(){let wheel=ctx.input(|i|i.raw_scroll_delta.y).clamp(-200.,200.)as f64;
                if self.view==View::Sky {self.fov=(self.fov*(-wheel*0.002).exp()).clamp(0.1,120.);}else if wheel.abs()>0. {
                    let r=if self.star_selected.is_some(){self.entry_scale}else if self.nearby_active{nearby::RADIUS_PC/1e6}else if self.milky_way_selected{milky_way::RADIUS_MPC}else{self.selected.map(|i|data.rows[i].physical_diameter_kpc/2000.).unwrap_or(0.01)};
                    let new_scale=(self.scale*(-wheel*if wheel<0. {0.001}else{0.002}).exp()).clamp(if self.inspection{r*0.03}else{0.00005},if self.inspection{r*8.}else{1000.});
                    self.scale=new_scale;
                    if self.inspection&&wheel<0.&&new_scale>self.entry_scale*1.6 {self.scroll_out_level();}
                }
            }
            if let Some(fov)=self.layers.fitted_fov(size){self.fov=fov;}
            let camera=if self.view==View::Sky {self.sky_camera.clone()}else{self.camera.clone()};let target=self.target;let inspection=self.inspection;let view=self.view;let fov=self.fov;
            let pose=self.pose();let transitioning=self.flight.is_some();let focus_mix=(1.-self.perspective).clamp(0.,1.);let nearby_mix=self.nearby_mix();
            let project=|v:[f64;3]|if view==View::Sky{camera.sky(v,size,fov)}else{pose.project(v,size)};
            let sun_hit=self.star_selected!=Some(solar::INDEX)&&!transitioning&&view==View::Map&&((inspection&&self.milky_way_selected)||size[0].min(size[1])*0.44*0.03/self.scale>35.)&&response.clicked()&&response.interact_pointer_pos().is_some_and(|click|project([0.;3]).is_some_and(|xy|{let actual=rect.min+Vec2::new(xy[0]as f32,xy[1]as f32);let bounds=rect.shrink2(Vec2::new(44.,24.));let p=Pos2::new(actual.x.clamp(bounds.left(),bounds.right()),actual.y.clamp(bounds.top(),bounds.bottom()));click.distance(p)<14.||(click.y>p.y&&click.y<p.y+24.&&click.x>p.x&&click.x<p.x+155.)}));
            if inspection && !transitioning {
                if self.milky_way_selected {
                    let(drawn,checks)=if nearby_mix>=0.999{(0,Vec::new())}else{paint_points(&painter,milky_way::centre(),None,&self.milky_way_points,milky_way::RADIUS_MPC,self.point_size,(1.-nearby_mix)as f32,rect,&camera,&project)};
                    self.model_particles=drawn;self.on_screen=1;
                    self.milky_way_check=serde_json::json!({"centre_mpc":milky_way::centre(),"diameter_kpc":milky_way::DIAMETER_KPC,"radius_mpc":milky_way::RADIUS_MPC,"diameter_pixels":milky_way::RADIUS_MPC*2.*size[0].min(size[1])*0.44/self.scale,"points":milky_way::POINTS,"drawn":drawn,"samples":checks,"illustrative":true,"size_boost":1.});
                } else if let Some(i)=self.selected {let g=&data.rows[i];let radius=g.physical_diameter_kpc/2000.;let(drawn,checks)=paint_points(&painter,g.position(),Some(g.pgc),&self.focus_model,radius,self.point_size,1.,rect,&camera,&project);self.model_particles=drawn;self.model_checks=checks;self.on_screen=1;
                    if let Some(xy)=project(g.position()){let p=rect.min+Vec2::new(xy[0]as f32,xy[1]as f32);self.glyph_checks.push(serde_json::json!({"pgc":g.pgc,"position_mpc":g.position(),"logical_xy":[p.x,p.y]}));}
                }
            }else{
                let mut nearest=None;
                if view==View::Map {
                    // Project centres once; estimate each model's physical screen diameter.
                    let mut entries:Vec<(usize,Pos2,f64,f64,usize)>=Vec::new();
                    for &i in &visible {if transitioning && (self.milky_way_selected||self.selected!=Some(i)) && focus_mix>0.999 {continue;}let g=&data.rows[i];let world=g.position();let Some(xy)=project(world)else{continue;};let p=rect.min+Vec2::new(xy[0]as f32,xy[1]as f32);
                        if !rect.expand(200.).contains(p){continue;}
                        let r=g.physical_diameter_kpc/2000.;let edge=std::array::from_fn(|k|world[k]+camera.rows[0][k]*r);
                        if let Some(q)=project(edge){let physical=2.*(q[0]-xy[0]).hypot(q[1]-xy[1]);if physical.is_finite()&&physical>0.{entries.push((i,p,physical,0.,0));}}
                    }
                    let positions:Vec<_>=entries.iter().map(|e|e.1).collect();
                    for (n,e) in entries.iter_mut().enumerate(){let spacing=positions.iter().enumerate().filter(|(j,_)|*j!=n).map(|(_,q)|q.distance(e.1)as f64).fold(f64::INFINITY,f64::min);e.3=extragalactic_model::overview_diameter(e.2,spacing);e.4=extragalactic_model::overview_points(e.3);if transitioning&&!self.milky_way_selected&&self.selected==Some(e.0){e.4=e.4.max((100_000.*focus_mix.powi(4)).round()as usize);}}
                    entries.sort_by(|a,b|b.3.total_cmp(&a.3));
                    let wanted:Vec<_>=entries.iter().filter(|e|e.4>extragalactic_model::OVERVIEW_BASE_POINTS).take(extragalactic_model::OVERVIEW_DETAIL_LIMIT).map(|e|e.0).collect();
                    if !transitioning {self.request_overview_detail(&wanted);}
                    let mw_centre=milky_way::centre();
                    let mw_projection=project(mw_centre).and_then(|xy|project(std::array::from_fn(|k|mw_centre[k]+camera.rows[0][k]*milky_way::RADIUS_MPC)).map(|edge|(xy,2.*(edge[0]-xy[0]).hypot(edge[1]-xy[1]))));
                    let mw_count=mw_projection.filter(|(xy,d)|*d>0.&&rect.expand(*d as f32).contains(rect.min+Vec2::new(xy[0]as f32,xy[1]as f32))).map(|(_,d)|extragalactic_model::overview_points(d).max(if transitioning&&self.milky_way_selected{(100_000.*focus_mix.powi(4)).round()as usize}else{0})).unwrap_or(0);
                    let mut remaining=extragalactic_model::OVERVIEW_POINT_BUDGET.saturating_sub(entries.len()*96+mw_count+if self.nearby_active{self.nearby_points.len()}else{0});let mut assigned=Vec::new();
                    for e in entries {let i=e.0;let points=if self.selected==Some(i)&&self.detail_loaded {self.focus_model.as_slice()}else{self.overview_models.get(&i).map(Vec::as_slice).unwrap_or(&data.models[i])};let count=e.4.min(points.len()).min(96+remaining);remaining=remaining.saturating_sub(count.saturating_sub(96));assigned.push((e,count));}
                    assigned.sort_by(|a,b|{let za=camera.rotate(std::array::from_fn(|k|data.rows[(a.0).0].position()[k]-target[k]))[2];let zb=camera.rotate(std::array::from_fn(|k|data.rows[(b.0).0].position()[k]-target[k]))[2];zb.total_cmp(&za)});
                    let selected_pos=self.selected.and_then(|i|project(data.rows[i].position())).map(|xy|rect.min+Vec2::new(xy[0]as f32,xy[1]as f32));
                    let mut labels:Vec<Pos2>=Vec::new();let mut best=1_f32;

                    if let Some((xy,diameter))=mw_projection {if mw_count>0 {
                        let(drawn,checks)=paint_points(&painter,mw_centre,None,&self.milky_way_points[..mw_count],milky_way::RADIUS_MPC,if self.milky_way_selected{0.8+focus_mix as f32*(self.point_size-0.8)}else{0.8},if self.milky_way_selected{(1.-nearby_mix)as f32}else{(1.-focus_mix)as f32},rect,&camera,&project);
                        self.model_particles+=drawn;
                        self.milky_way_check=serde_json::json!({"centre_mpc":mw_centre,"diameter_kpc":milky_way::DIAMETER_KPC,"radius_mpc":milky_way::RADIUS_MPC,"diameter_pixels":diameter,"points":mw_count,"drawn":drawn,"logical_xy":[rect.min.x+xy[0]as f32,rect.min.y+xy[1]as f32],"samples":checks,"illustrative":true,"size_boost":1.});
                        if !transitioning&&!sun_hit&&response.clicked(){if let Some(click)=response.interact_pointer_pos(){let p=rect.min+Vec2::new(xy[0]as f32,xy[1]as f32);let score=click.distance(p)/(diameter as f32*0.7).max(8.);if score<best{best=score;nearest=Some(Pick::MilkyWay);}}}
                    }}
                    for ((i,p,physical,diameter,_),count) in assigned {let g=&data.rows[i];let chosen=!self.milky_way_selected&&self.selected==Some(i);let points=if self.selected==Some(i)&&self.detail_loaded {self.focus_model.as_slice()}else{self.overview_models.get(&i).map(Vec::as_slice).unwrap_or(&data.models[i])};let radius=g.physical_diameter_kpc/2000.*diameter/physical;
                        let(drawn,checks)=paint_points(&painter,g.position(),Some(g.pgc),&points[..count],radius,if chosen {0.8+focus_mix as f32*(self.point_size-0.8)}else{0.8},if chosen{1.}else{(1.-focus_mix)as f32},rect,&camera,&project);self.model_particles+=drawn;
                        self.model_checks.extend(checks.into_iter().take(32_usize.saturating_sub(self.model_checks.len())));
                        self.overview_checks.push(serde_json::json!({"pgc":g.pgc,"points":count,"drawn":drawn,"diameter_pixels":diameter,"physical_diameter_pixels":physical,"display_radius_mpc":radius,"physical_radius_mpc":g.physical_diameter_kpc/2000.}));
                        if drawn>0 {self.on_screen+=1;}
                        if !transitioning && !sun_hit && response.clicked(){if let Some(click)=response.interact_pointer_pos(){let score=click.distance(p)/(diameter as f32*0.7).max(8.);if score<best{best=score;nearest=Some(Pick::Galaxy(i));}}}
                        if !rect.contains(p){continue;}
                        if self.names&&(chosen||([2557,17223,3085].contains(&g.pgc)&&project(milky_way::centre()).is_some_and(|xy|p.distance(rect.min+Vec2::new(xy[0]as f32,xy[1]as f32))>30.))||(labels.len()<8&&g.b_mag<10.&&project([0.;3]).is_none_or(|xy|p.distance(rect.min+Vec2::new(xy[0]as f32,xy[1]as f32))>130.)&&selected_pos.is_none_or(|q|q.distance(p)>110.)&&labels.iter().all(|q|q.distance(p)>95.))){painter.text(p+Vec2::new((diameter as f32*0.6).max(7.),if g.pgc==3085{24.}else{-12.}),egui::Align2::LEFT_BOTTOM,&g.display_name,egui::FontId::proportional(10.),if chosen{Color32::LIGHT_YELLOW}else{Color32::GRAY});labels.push(p);}
                        if self.intervals{if let(Some(lo),Some(hi))=(g.distance_lo68_mpc,g.distance_hi68_mpc){if let(Some(a),Some(b))=(project(g.direction().map(|v|v*lo)),project(g.direction().map(|v|v*hi))){painter.line_segment([rect.min+Vec2::new(a[0]as f32,a[1]as f32),rect.min+Vec2::new(b[0]as f32,b[1]as f32)],egui::Stroke::new(0.5,Color32::from_gray(40)));}}}
                        if self.glyph_checks.len()<64{self.glyph_checks.push(serde_json::json!({"pgc":g.pgc,"position_mpc":g.position(),"logical_xy":[p.x,p.y]}));}

                    }
                }else {
                let mut distance=9_f32;let mut labels:Vec<Pos2>=Vec::new();
                let selected_pos=self.selected.and_then(|i|project(data.rows[i].position())).map(|xy|rect.min+Vec2::new(xy[0]as f32,xy[1]as f32));
                if view==View::Map {if let Some(xy)=project([0.;3]){let p=rect.min+Vec2::new(xy[0]as f32,xy[1]as f32);painter.circle_filled(p,2.5,Color32::LIGHT_YELLOW);if selected_pos.is_none_or(|q|q.distance(p)>110.){painter.text(p+Vec2::new(7.,7.),egui::Align2::LEFT_TOP,"Milky Way",egui::FontId::proportional(10.),Color32::GRAY);labels.push(p);}}}
                for &i in &visible {let g=&data.rows[i];let Some(xy)=project(g.position())else{continue;};let p=rect.min+Vec2::new(xy[0]as f32,xy[1]as f32);if !rect.shrink(5.).contains(p){continue;}
                    let chosen=!self.milky_way_selected&&self.selected==Some(i);painter.circle_filled(p,if chosen{3.5}else{1.8},if chosen{Color32::from_rgb(239,211,154)}else{Color32::from_rgb(142,166,186)});
                    if self.names&&(chosen||([2557,17223,3085].contains(&g.pgc)&&project(milky_way::centre()).is_some_and(|xy|p.distance(rect.min+Vec2::new(xy[0]as f32,xy[1]as f32))>30.))||(labels.len()<8&&g.b_mag<10.&&project([0.;3]).is_none_or(|xy|p.distance(rect.min+Vec2::new(xy[0]as f32,xy[1]as f32))>130.)&&selected_pos.is_none_or(|q|q.distance(p)>110.)&&labels.iter().all(|q|q.distance(p)>95.))){painter.text(p+Vec2::new(7.,-4.),egui::Align2::LEFT_BOTTOM,&g.display_name,egui::FontId::proportional(10.),if chosen{Color32::LIGHT_YELLOW}else{Color32::GRAY});labels.push(p);}
                    if self.intervals{if let(Some(lo),Some(hi))=(g.distance_lo68_mpc,g.distance_hi68_mpc){if let(Some(a),Some(b))=(project(g.direction().map(|v|v*lo)),project(g.direction().map(|v|v*hi))){painter.line_segment([rect.min+Vec2::new(a[0]as f32,a[1]as f32),rect.min+Vec2::new(b[0]as f32,b[1]as f32)],egui::Stroke::new(0.5,Color32::from_gray(40)));}}}
                    self.on_screen+=1;if self.glyph_checks.len()<64{self.glyph_checks.push(serde_json::json!({"pgc":g.pgc,"position_mpc":g.position(),"logical_xy":[p.x,p.y]}));}
                    if !transitioning && !sun_hit && response.clicked(){if let Some(click)=response.interact_pointer_pos(){let d=click.distance(p);if d<distance{distance=d;nearest=Some(Pick::Galaxy(i));}}}
                }
                }
                atlas_pick=nearest;
            }
            if view==View::Map {
                self.nearby_checks.clear();
                if self.nearby_active&&nearby_mix>0.001 {
                    let(drawn,checks)=paint_points(&painter,[0.;3],None,&self.nearby_points,nearby::RADIUS_PC/1e6,self.point_size*1.6,nearby_mix as f32,rect,&camera,&project);
                    self.model_particles+=drawn;self.nearby_checks=checks;if nearby_mix>0.99{self.on_screen=drawn;}
                }
                let mut planet_clicked=false;
                if let Some(star)=self.current_star().cloned(){
                    if !star.planetary_system.is_empty(){self.system_checks=planetary::paint(&painter,rect,&star,self.system_days,self.planet_selected,self.moon_selected,&camera,self.scale,&project);self.stellar_surface=self.system_checks["host_surface"].clone();}
                }
                if !transitioning&&!sun_hit&&response.clicked(){if let Some(click)=response.interact_pointer_pos(){
                    if let Some(i)=planetary::pick(&self.system_checks["moons"],click,"moon_index"){self.activate_moon(i);planet_clicked=true;}
                    else if let Some(i)=planetary::pick(&self.system_checks["planets"],click,"index"){self.activate_planet(i);planet_clicked=true;}
                }}
                if !transitioning&&!sun_hit&&!planet_clicked&&response.clicked(){if let Some(click)=response.interact_pointer_pos(){let mut chosen=None;let mut best=7.;if let Some(checks)=self.system_checks["spacecraft"].as_array(){for check in checks{if let Some(xy)=check["logical_xy"].as_array(){let p=Pos2::new(xy[0].as_f64().unwrap()as f32,xy[1].as_f64().unwrap()as f32);let score=click.distance(p);if score<best{best=score;chosen=check["index"].as_u64().map(|i|i as usize);}}}}if let Some(i)=chosen{self.explorer.activate(0,Some(solar::data().spacecraft[i].name.clone()));planet_clicked=true;}}}
                if self.star_selected==Some(solar::INDEX)&&!transitioning&&!planet_clicked&&response.clicked()&&response.interact_pointer_pos().is_some_and(|p|project([0.;3]).is_some_and(|xy|p.distance(rect.min+Vec2::new(xy[0]as f32,xy[1]as f32))<8.)){self.activate_photosphere();}
                if self.nearby_active&&!transitioning&&!sun_hit&&!planet_clicked {
                    if let Some(pointer)=response.hover_pos(){
                        let mut best=8_f32;let mut pick=None;
                        if let Some(nearby)=&self.nearby_data{for(index,star)in nearby.stars.iter().enumerate(){if let Some(xy)=project(star.position_mpc()){let p=rect.min+Vec2::new(xy[0]as f32,xy[1]as f32);let d=p.distance(pointer);if rect.contains(p)&&d<best {best=d;pick=Some(index);}}}}
                        if let Some(index)=pick {
                            if let Some(star)=self.nearby_data.as_ref().and_then(|d|d.stars.get(index)){painter.text(pointer+Vec2::new(12.,-12.),egui::Align2::LEFT_BOTTOM,format!("{} · {:.3} pc",star.label(),star.distance_pc),egui::FontId::proportional(11.),Color32::LIGHT_YELLOW);}
                            if response.clicked(){if self.star_selected==Some(index){if self.body_parent.is_none()&&self.current_star().and_then(|s|s.system_radius_mpc()).is_some(){self.activate_photosphere();}}else{self.activate_star(index);}}
                        }
                    }
                }
                if let Some(star)=self.current_star().cloned() {
                    if star.planetary_system.is_empty(){self.stellar_surface=stellar::paint(&painter,rect,&star,&camera,&project);}
                    if let Some(xy)=project(star.position_mpc()){let p=rect.min+Vec2::new(xy[0]as f32,xy[1]as f32);if rect.contains(p){let radius=self.stellar_surface["radius_logical_pixels"].as_f64().unwrap_or(0.) as f32;let marker_radius=if radius>4.{radius+7.}else{7.};painter.circle_stroke(p,marker_radius,egui::Stroke::new(1.2,Color32::from_rgb(180,170,130)));painter.text(p+Vec2::new(marker_radius+8.,12.),egui::Align2::LEFT_TOP,star.label(),egui::FontId::proportional(11.),Color32::LIGHT_YELLOW);self.star_marker=serde_json::json!({"source_id":star.source_id,"world_position_mpc":star.position_mpc(),"logical_xy":[p.x,p.y]});}}
                }
                let selected=if self.milky_way_selected{None}else{self.selected.map(|i|&data.rows[i])};
                if !self.nearby_active&&(self.milky_way_selected||((!inspection||transitioning)&&focus_mix<0.7)) {
                    self.home_marker_visible=paint_home_marker(&painter,rect,selected,self.milky_way_check["diameter_pixels"].as_f64().unwrap_or(if inspection{100.}else{0.}) as f32,&project);
                }
                if self.star_selected!=Some(solar::INDEX)&&((self.milky_way_selected&&inspection)||self.milky_way_check["diameter_pixels"].as_f64().unwrap_or(0.)>35.) {self.sun_marker=paint_sun_marker(&painter,rect,&project);
                    if sun_hit{if self.star_selected==Some(solar::INDEX){self.activate_photosphere();}else if self.star_selected.is_some(){self.neighbourhood();}else if self.nearby_active{self.activate_solar_system();}else{self.activate_sun();}}}else{self.sun_marker=serde_json::Value::Null;}
                if !self.nearby_active {if let Some(g)=selected {paint_home_locator(&painter,rect,&camera,g);}}
            }
            // Convert the shared heliocentric pc layer to this atlas's Mpc camera.
            if self.view!=View::Gallery && !self.inspection && self.flight.is_none() {
                self.layers.represented_galaxies=if self.view==View::Map {
                    self.overview_checks.iter().filter(|v|v["drawn"].as_u64().unwrap_or(0)>0).filter_map(|v|v["pgc"].as_u64()).collect()
                }else{self.glyph_checks.iter().filter_map(|v|v["pgc"].as_u64()).collect()};
                self.layers.draw(&painter,rect,self.view==View::Sky,&camera,fov,
                    |v|project(v.map(|n|n/1e6)),if response.clicked(){response.interact_pointer_pos()}else{None});
            }
        });
        self.layers.inspector(ctx);
        if let Some(pgc)=self.layers.image_requested.take(){if let Some(i)=self.data.as_ref().and_then(|d|d.rows.iter().position(|g|g.pgc==pgc)){self.activate(i);}else if let Some(object)=self.layers.galaxy(pgc){self.activate_photo(object);}}
        else {match atlas_pick{Some(Pick::Galaxy(i))=>self.activate(i),Some(Pick::MilkyWay)=>self.activate_milky_way(),None=>{}}}
        if let Some(index)=self.layers.focus_requested.take(){if let Some(object)=self.layers.selected_image(){self.activate_photo(object);}else{let focus=self.layers.focus_object(index);self.apply_layer_focus(focus);}}
        if let Some(pgc) = self.layers.detail_pgc.take() {
            self.inspect_on_load(Some(format!("PGC {pgc}")));
        }
        ctx.request_repaint_after(Duration::from_millis(
            if self.flight.is_some() || self.system_playing {
                16
            } else if self.pending.is_some()
                || self.detail_pending.is_some()
                || self.overview_pending.is_some()
            {
                30
            } else {
                150
            },
        ));
        switch
    }
}
fn paint_sun_marker(
    painter: &egui::Painter,
    rect: Rect,
    project: &impl Fn([f64; 3]) -> Option<[f64; 2]>,
) -> serde_json::Value {
    let Some(xy) = project([0.; 3]) else {
        return serde_json::Value::Null;
    };
    let actual = rect.min + Vec2::new(xy[0] as f32, xy[1] as f32);
    let bounds = rect.shrink2(Vec2::new(44., 24.));
    let pos = Pos2::new(
        actual.x.clamp(bounds.left(), bounds.right()),
        actual.y.clamp(bounds.top(), bounds.bottom()),
    );
    let offscreen = pos.distance(actual) > 1.;
    let gold = Color32::from_rgb(255, 222, 135);
    painter.circle_filled(pos, 5., Color32::from_rgb(6, 10, 16));
    painter.circle_stroke(pos, 5., egui::Stroke::new(1.3, gold));
    painter.circle_filled(pos, 1.8, gold);
    if offscreen {
        painter.arrow(
            pos,
            (actual - pos).normalized() * 13.,
            egui::Stroke::new(1.3, gold),
        );
    }
    let galley = painter.layout_no_wrap(
        if offscreen {
            "Sun · off screen"
        } else {
            "Sun / Solar System"
        }
        .into(),
        egui::FontId::proportional(11.),
        gold,
    );
    let text = Pos2::new(
        (pos.x + 10.).min(rect.right() - galley.size().x - 6.),
        pos.y + 8.,
    );
    painter.rect_filled(
        Rect::from_min_size(text - Vec2::new(3., 2.), galley.size() + Vec2::new(6., 4.)),
        3.,
        Color32::from_rgba_unmultiplied(6, 10, 16, 230),
    );
    painter.galley(text, galley, gold);
    serde_json::json!({"world_position_mpc":[0.,0.,0.],"logical_xy":[actual.x,actual.y],"marker_xy":[pos.x,pos.y],"off_screen":offscreen,"visible":true})
}
fn paint_home_marker(
    painter: &egui::Painter,
    rect: Rect,
    selected: Option<&extragalactic::Galaxy>,
    diameter_pixels: f32,
    project: &impl Fn([f64; 3]) -> Option<[f64; 2]>,
) -> bool {
    let Some(xy) = project(milky_way::centre()) else {
        return false;
    };
    let home = rect.min + Vec2::new(xy[0] as f32, xy[1] as f32);
    if !rect.shrink(12.).contains(home) {
        return false;
    }
    let gold = Color32::from_rgb(241, 201, 119);
    if let Some(g) = selected {
        if let Some(xy) = project(g.position()) {
            let p = rect.min + Vec2::new(xy[0] as f32, xy[1] as f32);
            let vector = p - home;
            let length = vector.length();
            if rect.contains(p) && length > 30. {
                let direction = vector / length;
                for i in 0..((length / 14.) as usize).min(200) {
                    let d = 12. + i as f32 * 14.;
                    if d + 7. < length - 10. {
                        painter.line_segment(
                            [home + direction * d, home + direction * (d + 7.)],
                            egui::Stroke::new(
                                0.7,
                                Color32::from_rgba_unmultiplied(241, 201, 119, 90),
                            ),
                        );
                    }
                }
            }
        }
    }
    painter.circle_filled(home, if diameter_pixels > 4. { 1.5 } else { 2.5 }, gold);
    if diameter_pixels < 4. {
        painter.circle_stroke(home, 7., egui::Stroke::new(1.2, gold));
        for axis in [Vec2::X, Vec2::Y] {
            for sign in [-1., 1.] {
                painter.line_segment(
                    [home + axis * sign * 9., home + axis * sign * 12.],
                    egui::Stroke::new(1., gold),
                );
            }
        }
    }
    let galley = painter.layout_no_wrap(
        "Milky Way · Galactic Centre".into(),
        egui::FontId::proportional(11.),
        gold,
    );
    let pos = Pos2::new(
        (home.x + 12_f32.max(diameter_pixels * 0.52)).clamp(
            rect.left() + 4.,
            (rect.right() - galley.size().x - 6.).max(rect.left() + 4.),
        ),
        (home.y + 14.).min(rect.bottom() - galley.size().y - 4.),
    );
    painter.rect_filled(
        Rect::from_min_size(pos - Vec2::new(4., 2.), galley.size() + Vec2::new(8., 4.)),
        3.,
        Color32::from_rgba_unmultiplied(7, 13, 20, 225),
    );
    painter.galley(pos, galley, gold);
    true
}
fn paint_home_locator(
    painter: &egui::Painter,
    rect: Rect,
    camera: &Camera,
    g: &extragalactic::Galaxy,
) {
    let width = 204_f32.min(rect.width() - 16.);
    if width < 140. || rect.height() < 150. {
        return;
    }
    let panel = Rect::from_min_size(
        Pos2::new(rect.right() - width - 12., rect.bottom() - 116.),
        Vec2::new(width, 104.),
    );
    let gold = Color32::from_rgb(241, 201, 119);
    let muted = Color32::from_rgb(156, 174, 188);
    painter.rect_filled(panel, 5., Color32::from_rgba_unmultiplied(12, 21, 31, 238));
    painter.rect_stroke(
        panel,
        5.,
        egui::Stroke::new(0.7, Color32::from_rgb(91, 79, 51)),
        egui::StrokeKind::Inside,
    );
    let text = |offset: Vec2, label: &str, size: f32, colour: Color32| {
        painter.text(
            panel.min + offset,
            egui::Align2::LEFT_TOP,
            label,
            egui::FontId::proportional(size),
            colour,
        );
    };
    text(Vec2::new(12., 9.), "Milky Way centre", 12., gold);
    text(
        Vec2::new(12., 29.),
        &format!(
            "{:.3} Mpc · {:.2} Mly",
            milky_way::distance(g.position()),
            milky_way::distance(g.position()) * 3.26156
        ),
        10.,
        muted,
    );
    text(
        Vec2::new(12., 45.),
        "From selected galaxy · view axes",
        9.,
        muted,
    );
    let direction = milky_way::direction(camera, g.position());
    let plane = Vec2::new(direction[0] as f32, direction[1] as f32);
    let centre = panel.min + Vec2::new(27., 78.);
    painter.circle_stroke(
        centre,
        12.,
        egui::Stroke::new(0.8, Color32::from_rgb(91, 79, 51)),
    );
    if plane.length() > 0.1 {
        let d = plane.normalized();
        painter.arrow(centre - d * 7., d * 14., egui::Stroke::new(1.6, gold));
    } else if direction[2] < 0. {
        painter.circle_filled(centre, 2.5, gold);
    } else {
        for sign in [-1., 1.] {
            painter.line_segment(
                [
                    centre + Vec2::new(-4., -4. * sign),
                    centre + Vec2::new(4., 4. * sign),
                ],
                egui::Stroke::new(1.3, gold),
            );
        }
    }
    text(
        Vec2::new(48., 70.),
        if direction[2] < -0.1 {
            "Towards viewer"
        } else if direction[2] > 0.1 {
            "Away from viewer"
        } else {
            "In the view plane"
        },
        10.,
        gold,
    );
    text(
        Vec2::new(48., 85.),
        "Gold marker = Galactic Centre",
        8.,
        muted,
    );
}

fn paint_points(
    painter: &egui::Painter,
    centre: [f64; 3],
    pgc: Option<u64>,
    points: &[Particle],
    radius: f64,
    pixel_size: f32,
    opacity: f32,
    rect: Rect,
    camera: &Camera,
    project: &impl Fn([f64; 3]) -> Option<[f64; 2]>,
) -> (usize, Vec<serde_json::Value>) {
    let depths: Vec<f64> = points.iter().map(|p| camera.rotate(p.offset)[2]).collect();
    let mut order: Vec<usize> = (0..points.len()).collect();
    order.sort_unstable_by(|a, b| depths[*b].total_cmp(&depths[*a]));
    let mut mesh = egui::Mesh::default();
    mesh.vertices.reserve(points.len() * 4);
    mesh.indices.reserve(points.len() * 6);
    let mut checks = Vec::new();
    let mut drawn = 0;
    for i in order {
        let p = &points[i];
        let world = std::array::from_fn(|k| centre[k] + p.offset[k] * radius);
        let Some(xy) = project(world) else {
            continue;
        };
        let pos = rect.min + Vec2::new(xy[0] as f32, xy[1] as f32);
        if !rect.contains(pos) {
            continue;
        }
        if p.component == 3 {
            let colour = Color32::from_rgba_unmultiplied(
                p.rgb[0],
                p.rgb[1],
                p.rgb[2],
                (p.light * 230. * opacity) as u8,
            );
            let base = mesh.vertices.len() as u32;
            mesh.colored_vertex(pos, colour);
            for j in 0..8 {
                let a = j as f32 * std::f32::consts::TAU / 8.;
                mesh.colored_vertex(pos + Vec2::new(a.cos(), a.sin()) * pixel_size * 0.5, colour);
            }
            for j in 0..8 {
                mesh.add_triangle(base, base + 1 + j, base + 1 + (j + 1) % 8);
            }
        } else {
            mesh.add_colored_rect(
                Rect::from_center_size(pos, Vec2::splat(pixel_size)),
                Color32::from_rgba_unmultiplied(
                    p.rgb[0],
                    p.rgb[1],
                    p.rgb[2],
                    (p.light * 230. * opacity) as u8,
                ),
            );
        }
        drawn += 1;
        if checks.len() < 12 && i % 1000 == 0 {
            checks.push(serde_json::json!({"particle":i,"pgc":pgc,"world_position_mpc":world,"offset_unit":p.offset,"model_radius_mpc":radius,"logical_xy":[pos.x,pos.y],"component":p.component,"rgb":p.rgb}));
        }
    }
    painter.add(egui::Shape::mesh(mesh));
    (drawn, checks)
}
impl super::App {
    pub(super) fn capture_galaxies(&mut self, ctx: &egui::Context) {
        let Some(path) = &self.options.screenshot else {
            return;
        };
        if self.galaxies.ready() {
            self.ready_frames += 1;
            if self.ready_frames >= 5 && !self.requested {
                ctx.send_viewport_cmd(egui::ViewportCommand::Screenshot(egui::UserData::default()));
                self.requested = true;
            }
        }
        let image = ctx.input(|i| {
            i.events.iter().find_map(|e| {
                if let egui::Event::Screenshot { image, .. } = e {
                    Some(image.clone())
                } else {
                    None
                }
            })
        });
        if let Some(image) = image {
            if let Some(parent) = path.parent() {
                std::fs::create_dir_all(parent).unwrap();
            }
            let bytes: Vec<_> = image.pixels.iter().flat_map(|p| p.to_array()).collect();
            image::save_buffer(
                path,
                &bytes,
                image.size[0] as u32,
                image.size[1] as u32,
                image::ColorType::Rgba8,
            )
            .unwrap();
            let report = serde_json::json!({"status":"captured_native_rust_gpu_viewer","catalogue":"galaxies","gpu":self.gpu,
                "units":"Mpc","stellar_catalogue_retained":self.active,"stellar_scene_records_retained":self.scene.len(),"stellar_camera_rows_retained":self.camera.rows,
                "extragalactic":self.galaxies.audit(),"cache_budget":self.cache_budget.audit(),"pixels_per_point":ctx.pixels_per_point()});
            std::fs::write(
                path.with_extension("json"),
                serde_json::to_vec_pretty(&report).unwrap(),
            )
            .unwrap();
            self.saved.store(true, std::sync::atomic::Ordering::Relaxed);
            ctx.send_viewport_cmd(egui::ViewportCommand::Close);
        }
        if !self.galaxies.error().is_empty() && !self.galaxies.ready() {
            eprintln!("Galaxy load failed: {}", self.galaxies.error());
            ctx.send_viewport_cmd(egui::ViewportCommand::Close);
        }
    }
}

#[cfg(test)]
mod flight_tests {
    use super::*;
    #[test]
    fn unified_views_preserve_atlas_inspection_while_switching_catalogues_and_photos() {
        use crate::app_navigation::View as AppView;
        let mut state = State::new(PathBuf::new(), true, "images");
        state.camera.turn(0.3, -0.2);
        state.target = [0.1, 0.2, 0.3];
        state.scale = 0.015;
        state.query = "M31".into();
        state.selected = Some(12);
        state.system_days = 42.;
        let camera = state.camera.rows;
        let target = state.target;
        state.open_view(AppView::GalaxyPhotos);
        assert_eq!(state.app_view(), AppView::GalaxyPhotos);
        assert_eq!(state.catalogue.source, "hecate");
        state.open_view(AppView::GalaxyCatalogues);
        assert_eq!(state.app_view(), AppView::GalaxyCatalogues);
        state.open_view(AppView::GalaxyAtlas);
        assert_eq!(state.app_view(), AppView::GalaxyAtlas);
        assert!(state.view == View::Map);
        assert_eq!(state.camera.rows, camera);
        assert_eq!(state.target, target);
        assert_eq!(state.scale, 0.015);
        assert_eq!(state.query, "M31");
        assert_eq!(state.selected, Some(12));
        assert_eq!(state.system_days, 42.);
        state.open_view(AppView::GalaxyIllustrated);
        assert_eq!(state.app_view(),AppView::GalaxyIllustrated);
        assert!(!state.integrated_active);
        assert_eq!(state.selected,Some(12));
        assert_eq!(state.camera.rows,camera);
        assert_eq!(state.system_days,42.);
        state.open_view(AppView::GalaxyAtlas);
        assert!(state.integrated_active);
    }
    #[test]
    fn reversing_a_flight_keeps_the_saved_overview_and_restores_it_exactly() {
        let mut state = State::new(PathBuf::new(), true, "map");
        state.camera.turn(0.6, -0.2);
        state.target = [1., -2., 4.];
        state.scale = 3.25;
        let original = state.pose();
        state.bookmark = Some(original.clone());
        state.inspection = true;
        let end = Pose {
            camera: Camera::north_up(35., 42.),
            target: [0.5, 0.2, 0.4],
            scale: 0.03,
            perspective: 0.,
        };
        state.start_flight(end, false);
        state.flight.as_mut().unwrap().started =
            Instant::now() - Duration::from_secs_f64(FLIGHT_SECONDS * 0.4);
        state.advance_flight();
        let middle = state.pose();
        assert!(middle.scale > 0.03 && middle.scale < original.scale);
        state.neighbourhood();
        assert_eq!(state.pose().camera.rows, middle.camera.rows);
        assert_eq!(state.bookmark.as_ref().unwrap().target, original.target);
        assert!(state.inspection && state.flight.as_ref().unwrap().returning);
        state.flight.as_mut().unwrap().started =
            Instant::now() - Duration::from_secs_f64(FLIGHT_SECONDS * 2.);
        state.advance_flight();
        assert!(state.flight.is_none() && !state.inspection && state.bookmark.is_none());
        assert_eq!(state.camera.rows, original.camera.rows);
        assert_eq!(state.target, original.target);
        assert_eq!(state.scale, original.scale);
        assert_eq!(state.perspective, 1.);
    }
    #[test]
    fn milky_way_inspection_uses_its_own_anchor_and_restores_a_panned_rotated_overview() {
        let mut state = State::new(PathBuf::new(), true, "map");
        state.target = [0.1, -0.05, 0.2];
        state.scale = 0.36;
        state.camera.turn(0.7, -0.3);
        let original = state.pose();
        state.activate_milky_way();
        assert!(state.inspection && state.milky_way_selected);
        assert_eq!(state.flight.as_ref().unwrap().anchor, milky_way::centre());
        state.flight.as_mut().unwrap().started =
            Instant::now() - Duration::from_secs_f64(FLIGHT_SECONDS * 0.4);
        state.advance_flight();
        let middle = state.pose();
        state.neighbourhood();
        assert_eq!(state.pose().target, middle.target);
        assert_eq!(state.bookmark.as_ref().unwrap().target, original.target);
        state.flight.as_mut().unwrap().started =
            Instant::now() - Duration::from_secs_f64(FLIGHT_SECONDS * 2.);
        state.advance_flight();
        assert_eq!(state.pose().target, original.target);
        assert_eq!(state.camera.rows, original.camera.rows);
        assert_eq!(state.scale, original.scale);
        state.activate_milky_way();
        state.flight.as_mut().unwrap().started =
            Instant::now() - Duration::from_secs_f64(FLIGHT_SECONDS * 2.);
        state.advance_flight();
        assert_eq!(state.target, milky_way::centre());
        assert_eq!(state.scale, 0.024);
        state.camera.turn(0.9, -0.5);
        state.scale *= 0.6;
        state.neighbourhood();
        state.flight.as_mut().unwrap().started =
            Instant::now() - Duration::from_secs_f64(FLIGHT_SECONDS * 2.);
        state.advance_flight();
        assert!(!state.inspection && state.flight.is_none() && state.bookmark.is_none());
        assert_eq!(state.pose().target, original.target);
        assert_eq!(state.camera.rows, original.camera.rows);
        assert_eq!(state.scale, original.scale);
    }
    #[test]
    fn sun_drilldown_restores_both_nested_views_and_keeps_fixed_pivots() {
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../datasets/galaxy_atlas");
        let mut state = State::new(root.clone(), true, "map");
        state.nearby_data = Some(nearby::Nearby::load(&root).unwrap());
        state.nearby_points = state.nearby_data.as_ref().unwrap().particles();
        state.camera.turn(0.7, -0.2);
        state.scale = 0.075;
        let overview = state.pose();
        let finish = |s: &mut State| {
            s.flight.as_mut().unwrap().started =
                Instant::now() - Duration::from_secs_f64(FLIGHT_SECONDS * 2.);
            s.advance_flight();
        };
        state.activate_milky_way();
        finish(&mut state);
        state.camera.turn(-0.3, 0.2);
        let mw = state.pose();
        state.activate_sun();
        assert_eq!(state.flight.as_ref().unwrap().anchor, [0.; 3]);
        finish(&mut state);
        assert!(state.nearby_active);
        assert_eq!(state.target, [0.; 3]);
        assert_eq!(state.nearby_mix(), 1.);
        state.camera.turn(0.3, -0.7);
        state.neighbourhood();
        finish(&mut state);
        assert!(!state.nearby_active && state.inspection);
        assert_eq!(state.camera.rows, mw.camera.rows);
        assert_eq!(state.target, mw.target);
        assert_eq!(state.scale, mw.scale);
        state.neighbourhood();
        finish(&mut state);
        assert!(!state.inspection);
        assert_eq!(state.camera.rows, overview.camera.rows);
        assert_eq!(state.target, milky_way::centre());
        assert_eq!(state.scale, overview.scale);
    }
    #[test]
    fn individual_stars_preserve_every_parent_when_retargeted_or_reversed() {
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../datasets/galaxy_atlas");
        let mut state = State::new(root.clone(), true, "map");
        state.nearby_data = Some(nearby::Nearby::load(&root).unwrap());
        let finish = |s: &mut State| {
            s.flight.as_mut().unwrap().started =
                Instant::now() - Duration::from_secs_f64(FLIGHT_SECONDS * 2.);
            s.advance_flight();
        };
        let same = |s: &State, p: &Pose| {
            assert_eq!(s.target, p.target);
            assert_eq!(s.camera.rows, p.camera.rows);
            assert_eq!(s.scale, p.scale);
            assert_eq!(s.perspective, p.perspective);
        };
        state.camera.turn(0.7, -0.2);
        state.scale = 0.075;
        let overview = state.pose();
        state.activate_milky_way();
        finish(&mut state);
        state.camera.turn(-0.3, 0.2);
        let mw = state.pose();
        state.activate_sun();
        finish(&mut state);
        state.camera.turn(0.3, -0.7);
        state.scale *= 0.8;
        let sun = state.pose();
        state.activate_star(0);
        let position = state.nearby_data.as_ref().unwrap().stars[0].position_mpc();
        assert_eq!(state.flight.as_ref().unwrap().anchor, position);
        finish(&mut state);
        assert_eq!(state.target, position);
        assert_eq!(
            state.scale,
            state.nearby_data.as_ref().unwrap().stars[0].inspection_scale()
        );
        state.camera.turn(0.9, 0.5);
        state.activate_star(1);
        finish(&mut state);
        assert_eq!(
            state.star_parent.as_ref().unwrap().camera.rows,
            sun.camera.rows
        );
        state.neighbourhood();
        finish(&mut state);
        same(&state, &sun);
        assert!(state.star_selected.is_none() && state.nearby_active);
        state.activate_star(0);
        state.flight.as_mut().unwrap().started =
            Instant::now() - Duration::from_secs_f64(FLIGHT_SECONDS * 0.4);
        state.advance_flight();
        state.neighbourhood();
        finish(&mut state);
        same(&state, &sun);
        state.neighbourhood();
        finish(&mut state);
        same(&state, &mw);
        assert!(!state.nearby_active && state.inspection);
        state.neighbourhood();
        finish(&mut state);
        same(&state, &overview);
        assert!(!state.inspection && state.bookmark.is_none());
    }
    #[test]
    fn planet_and_photosphere_returns_preserve_the_entire_nested_chain() {
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../datasets/galaxy_atlas");
        let mut state = State::new(root.clone(), true, "map");
        state.nearby_data = Some(nearby::Nearby::load(&root).unwrap());
        let finish = |s: &mut State| {
            s.flight.as_mut().unwrap().started =
                Instant::now() - Duration::from_secs_f64(FLIGHT_SECONDS * 2.);
            s.advance_flight();
        };
        let same = |s: &State, p: &Pose| {
            assert_eq!(s.target, p.target);
            assert_eq!(s.scale, p.scale);
            assert_eq!(s.camera.rows, p.camera.rows);
            assert_eq!(s.perspective, p.perspective);
        };
        state.camera.turn(0.7, -0.2);
        state.scale = 0.075;
        let overview = state.pose();
        state.activate_milky_way();
        finish(&mut state);
        state.camera.turn(-0.2, 0.3);
        let mw = state.pose();
        state.activate_sun();
        finish(&mut state);
        state.camera.turn(0.4, -0.5);
        let sun = state.pose();
        let source = state
            .nearby_data
            .as_ref()
            .unwrap()
            .stars
            .iter()
            .position(|s| s.source_id == "5853498713190525696")
            .unwrap();
        state.activate_star(source);
        finish(&mut state);
        state.camera.turn(0.6, 0.2);
        state.scale *= 0.85;
        state.system_days = 3.25;
        let system = state.pose();
        state.system_playing = true;
        state.activate_planet(1);
        assert!(!state.system_playing);
        let expected = state.current_star().unwrap().planetary_system[1]
            .position_mpc(state.current_star().unwrap(), 1, 3.25)
            .unwrap();
        assert_eq!(state.flight.as_ref().unwrap().anchor, expected);
        finish(&mut state);
        assert_eq!(state.target, expected);
        assert!(
            state
                .current_planet()
                .unwrap()
                .radius_earth
                .as_ref()
                .unwrap()
                .origin
                == "archive_calculated"
        );
        state.camera.turn(0.3, 0.4);
        state.activate_planet(0);
        finish(&mut state);
        state.activate_photosphere();
        finish(&mut state);
        assert!(state.photosphere_focus && state.planet_selected.is_none());
        state.neighbourhood();
        finish(&mut state);
        same(&state, &system);
        assert_eq!(state.system_days, 3.25);
        state.activate_planet(1);
        state.flight.as_mut().unwrap().started =
            Instant::now() - Duration::from_secs_f64(FLIGHT_SECONDS * 0.4);
        state.advance_flight();
        state.neighbourhood();
        finish(&mut state);
        same(&state, &system);
        assert!(state.body_parent.is_none() && state.planet_selected.is_none());
        state.neighbourhood();
        finish(&mut state);
        same(&state, &sun);
        state.neighbourhood();
        finish(&mut state);
        same(&state, &mw);
        state.neighbourhood();
        finish(&mut state);
        same(&state, &overview);
        assert!(!state.inspection);
    }
    #[test]
    fn solar_planets_restore_the_entire_nested_chain() {
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../datasets/galaxy_atlas");
        let mut state = State::new(root.clone(), true, "map");
        state.nearby_data = Some(nearby::Nearby::load(&root).unwrap());
        let finish = |s: &mut State| {
            s.flight.as_mut().unwrap().started =
                Instant::now() - Duration::from_secs_f64(FLIGHT_SECONDS * 2.);
            s.advance_flight();
        };
        let same = |s: &State, p: &Pose| {
            assert_eq!(s.target, p.target);
            assert_eq!(s.scale, p.scale);
            assert_eq!(s.camera.rows, p.camera.rows);
            assert_eq!(s.perspective, p.perspective);
        };
        state.camera.turn(0.7, -0.2);
        state.scale = 0.075;
        let overview = state.pose();
        state.activate_milky_way();
        finish(&mut state);
        state.camera.turn(-0.2, 0.3);
        let mw = state.pose();
        state.activate_sun();
        finish(&mut state);
        state.camera.turn(0.4, -0.5);
        let sun = state.pose();
        state.activate_solar_system();
        finish(&mut state);
        state.camera.turn(0.6, 0.2);
        state.scale *= 0.85;
        state.system_days = 3.25;
        let system = state.pose();
        state.system_playing = true;
        state.activate_planet(1);
        assert!(!state.system_playing);
        let expected = state.current_star().unwrap().planetary_system[1]
            .position_mpc(state.current_star().unwrap(), 1, 3.25)
            .unwrap();
        assert_eq!(state.flight.as_ref().unwrap().anchor, expected);
        finish(&mut state);
        assert_eq!(state.target, expected);
        assert_eq!(state.current_planet().unwrap().name,"Venus");
        for index in 0..13 {
            state.activate_planet(index);finish(&mut state);
            let p=state.current_planet().unwrap();
            assert_eq!(p.host_name,"Sun");assert!(p.solar_orbit.is_some());
            assert_eq!(state.target,p.position_mpc(solar::sun(),index,3.25).unwrap());
        }
        state.camera.turn(0.3, 0.4);
        state.activate_planet(0);
        finish(&mut state);
        state.activate_photosphere();
        finish(&mut state);
        assert!(state.photosphere_focus && state.planet_selected.is_none());
        state.neighbourhood();
        finish(&mut state);
        same(&state, &system);
        assert_eq!(state.system_days, 3.25);
        state.activate_planet(1);
        state.flight.as_mut().unwrap().started =
            Instant::now() - Duration::from_secs_f64(FLIGHT_SECONDS * 0.4);
        state.advance_flight();
        state.neighbourhood();
        finish(&mut state);
        same(&state, &system);
        assert!(state.body_parent.is_none() && state.planet_selected.is_none());
        state.neighbourhood();
        finish(&mut state);
        same(&state, &sun);
        state.neighbourhood();
        finish(&mut state);
        same(&state, &mw);
        state.neighbourhood();
        finish(&mut state);
        same(&state, &overview);
        assert!(!state.inspection);
    }
    #[test]
    fn solar_moons_and_spacecraft_restore_every_saved_parent() {
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../datasets/galaxy_atlas");
        let mut state = State::new(root.clone(), true, "map");
        state.nearby_data = Some(nearby::Nearby::load(&root).unwrap());
        let finish = |s: &mut State| {
            s.flight.as_mut().unwrap().started =
                Instant::now() - Duration::from_secs_f64(FLIGHT_SECONDS * 2.);
            s.advance_flight();
        };
        let same = |s: &State, p: &Pose| {
            assert_eq!(s.target, p.target);
            assert_eq!(s.scale, p.scale);
            assert_eq!(s.camera.rows, p.camera.rows);
            assert_eq!(s.perspective, p.perspective);
        };
        state.camera.turn(0.7, -0.2);
        state.scale = 0.075;
        let overview = state.pose();
        state.activate_milky_way();
        finish(&mut state);
        state.camera.turn(-0.2, 0.3);
        let mw = state.pose();
        state.activate_sun();
        finish(&mut state);
        state.camera.turn(0.4, -0.5);
        let sun = state.pose();
        state.activate_solar_system();
        finish(&mut state);
        state.camera.turn(0.6, 0.2);
        state.scale *= 0.85;
        state.system_days = 3.25;
        let system = state.pose();
        state.activate_planet(5);finish(&mut state);
        state.scroll_out_level();
        assert!(state.moon_system_active);
        assert!(!state.flight.as_ref().unwrap().returning);
        assert_eq!(state.flight.as_ref().unwrap().duration_seconds, RETURN_SECONDS);
        finish(&mut state);
        assert_eq!(state.scale,solar::sun().planetary_system[5].moon_system_scale().unwrap());
        state.camera.turn(0.1,0.2);let planet=state.pose();
        // Mesh inspection starts on the registered photographic side, then
        // returns to the exact rotated parent rather than keeping that new basis.
        state.activate_moon(7);finish(&mut state);
        let basis=state.current_planet().unwrap().surface_model.as_ref().unwrap().basis_icrf;
        assert_eq!(state.camera.rows,[basis[0],basis[1].map(|v|-v),basis[2].map(|v|-v)]);
        state.camera.turn(0.8,-0.4);state.neighbourhood();finish(&mut state);same(&state,&planet);
        state.activate_moon(5);finish(&mut state);assert_eq!(state.current_planet().unwrap().name,"Titan");
        state.activate_moon(0);finish(&mut state);assert_eq!(state.current_planet().unwrap().name,"Mimas");
        state.neighbourhood();finish(&mut state);same(&state,&planet);assert!(state.moon_selected.is_none());
        state.activate_moon(5);state.flight.as_mut().unwrap().started=Instant::now()-Duration::from_secs_f64(FLIGHT_SECONDS*0.4);state.advance_flight();state.neighbourhood();finish(&mut state);same(&state,&planet);
        state.neighbourhood();finish(&mut state);same(&state,&system);
        state.system_days=solar::data().epoch_days;state.activate_probe(0);finish(&mut state);assert_eq!(state.probe_selected,Some(0));state.neighbourhood();finish(&mut state);same(&state,&system);
        state.neighbourhood();
        finish(&mut state);
        same(&state, &sun);
        state.neighbourhood();
        finish(&mut state);
        same(&state, &mw);
        state.neighbourhood();
        finish(&mut state);
        same(&state, &overview);
        assert!(!state.inspection);
    }
    #[test]
    fn default_and_reset_orbits_keep_the_galactic_centre_fixed_on_screen() {
        let mut state = State::new(PathBuf::new(), true, "map");
        assert_eq!(state.target, milky_way::centre());
        for (x, y) in [(0.8, 0.3), (-1.4, -0.5), (2.1, 0.9)] {
            state.camera.turn(x, y);
            let p = state
                .pose()
                .project(milky_way::centre(), [900., 700.])
                .unwrap();
            assert_eq!(p, [450., 350.]);
        }
        state.target = [1., 2., 3.];
        state.reset();
        assert_eq!(state.target, milky_way::centre());
    }
    #[test]
    fn local_group_cancels_an_active_return_and_stays_centred_on_home() {
        let mut state = State::new(PathBuf::new(), true, "map");
        let overview = state.pose();
        state.bookmark = Some(overview.clone());
        state.inspection = true;
        state.start_flight(overview, true);
        state.local_group();
        assert!(state.flight.is_none() && !state.inspection && state.bookmark.is_none());
        assert_eq!(state.target, milky_way::centre());
        assert_eq!(state.scale, 1.3);
        assert_eq!(state.max_distance, 1.5);
    }
}

/// Diagnostic native camera-path verification; does not modify catalogues.
pub fn run_continuity_review(output:std::path::PathBuf)->anyhow::Result<()> { unified::continuity::run(output) }

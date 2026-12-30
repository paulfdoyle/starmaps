//! Source-linked spacecraft, landing sites and science-fiction subsets.
//! This view owns its camera: closing it leaves the astronomical parent intact.
use eframe::egui::{self, Color32, Pos2, Rect, Sense, Vec2};
use serde::Deserialize;
use starmaps_app::extragalactic_surface::SurfaceData;
use starmaps_core::Camera;
use std::{
    collections::{BTreeMap, HashMap},
    sync::Arc,
    time::Instant,
};
#[derive(Clone, Default, Deserialize)]
struct Picture {
    path: String,
    #[serde(default)]
    sha256: String,
    #[serde(default)]
    credit: String,
    #[serde(default, alias = "source_page")]
    source_url: String,
    #[serde(default)]
    kind: String,
}
#[derive(Clone, Default, Deserialize)]
struct Association {
    work_id: String,
    source_url: String,
    #[serde(default)]
    locator: String,
}
#[derive(Clone, Default, Deserialize)]
struct Record {
    id: String,
    name: String,
    #[serde(default)]
    group: String,
    #[serde(default)]
    kind: String,
    #[serde(default, alias = "position_km", alias = "position_pc")]
    position: Option<[f64; 3]>,
    #[serde(default)]
    model_key: Option<String>,
    #[serde(default)]
    image: Option<Picture>,
    #[serde(default)]
    source_url: String,
    #[serde(default)]
    position_note: String,
    #[serde(default)]
    status: String,
    #[serde(default)]
    designator: String,
    #[serde(default)]
    latitude_deg: Option<f64>,
    #[serde(default)]
    longitude_east_deg: Option<f64>,
    #[serde(default)]
    work_ids: Vec<String>,
    #[serde(default)]
    universe_ids: Vec<String>,
    #[serde(default)]
    aliases: Vec<String>,
    #[serde(default)]
    note: String,
    #[serde(default)]
    associations: Vec<Association>,
}
#[derive(Clone, Default, Deserialize)]
struct Body {
    position_km: [f64; 3],
    radius_km: f64,
    #[serde(default)]
    texture: Option<Picture>,
    #[serde(default)]
    basis_icrf: Option<[[f64; 3]; 3]>,
}
#[derive(Default, Deserialize)]
struct Scope {
    id: String,
    title: String,
}
#[derive(Default, Deserialize)]
struct TraverseSegment {
    coordinates_lon_lat: Vec<[f64; 2]>,
}
#[derive(Default, Deserialize)]
struct Traverse {
    body: String,
    segments: Vec<TraverseSegment>,
}
#[derive(Default, Deserialize)]
struct Dataset {
    #[serde(default)]
    epoch_utc: String,
    #[serde(default)]
    coverage_note: String,
    records: Vec<Record>,
    #[serde(default)]
    bodies: BTreeMap<String, Body>,
    #[serde(default)]
    traverses: Vec<Traverse>,
    #[serde(default)]
    works: Vec<Scope>,
    #[serde(default)]
    universes: Vec<Scope>,
}
#[derive(Default, Deserialize)]
struct Model {
    path: String,
    sha256: String,
    #[serde(default)]
    credit: String,
    #[serde(default)]
    source_url: String,
    #[serde(default)]
    note: String,
    #[serde(default)]
    image: Option<Picture>,
}
#[derive(Clone)]
struct Pose {
    camera: Camera,
    centre: [f64; 3],
    span: f64,
}
struct Flight {
    from: Pose,
    to: Pose,
    started: Instant,
    returning: bool,
}
pub struct State {
    pub pending_subset:Option<starmaps_app::science_fiction::Selection>,
    pub active: bool,
    mode: u8,
    data: Option<Arc<Dataset>>,
    models: BTreeMap<String, Model>,
    mesh_cache: HashMap<String, Arc<SurfaceData>>,
    query: String,
    group: String,
    universe: String,
    work: String,
    combine: Vec<String>,
    all_works: bool,
    models_only: bool,
    selected: Option<usize>,
    camera: Camera,
    centre: [f64; 3],
    span: f64,
    entry_span: f64,
    bookmark: Option<Pose>,
    flight: Option<Flight>,
    error: String,
    notice: String,
    pending_name: Option<String>,
    audit: serde_json::Value,
}
impl Default for State {
    fn default() -> Self {
        Self {
            pending_subset:None,
            active: false,
            mode: 0,
            data: None,
            models: BTreeMap::new(),
            mesh_cache: HashMap::new(),
            query: String::new(),
            group: "Solar system".into(),
            universe: String::new(),
            work: String::new(),
            combine: Vec::new(),
            all_works: false,
            models_only: false,
            selected: None,
            camera: Camera::north_up(170., 25.),
            centre: [0.; 3],
            span: 1e10,
            entry_span: 1e10,
            bookmark: None,
            flight: None,
            error: String::new(),
            notice: String::new(),
            pending_name: None,
            audit: serde_json::Value::Null,
        }
    }
}
impl State {
    pub fn cached_bytes(&self)->usize {self.mesh_cache.values().map(|m|m.positions.capacity()*12+m.normals.capacity()*12+m.colours.capacity()*4+m.faces.capacity()*12).sum()}
    pub fn release_cache(&mut self){self.mesh_cache=HashMap::new();}
    pub fn activate(&mut self, mode: u8, name: Option<String>) {
        if self.mode != mode || self.data.is_none() {
            self.mode = mode;
            self.data = None;
            self.selected = None;
            self.bookmark = None;
            self.flight = None;
            self.query.clear();
            self.universe.clear();
            self.work.clear();
            self.combine.clear();
            self.models_only = false;
            self.group = if mode == 0 {
                "Solar system"
            } else if mode == 1 {
                "Moon"
            } else {
                "All"
            }
            .into();
        }
        self.active = true;
        self.pending_name = name;
    }
    pub fn sites(&mut self, body: &str) {
        self.activate(1, None);
        self.load();
        self.group = body.into();
        self.fit();
    }
    pub fn ready(&self) -> bool {
        (self.data.is_some() || !self.error.is_empty()) && self.flight.is_none()
    }
    pub fn audit(&self) -> serde_json::Value {
        self.audit.clone()
    }
    fn load(&mut self) {
        if self.data.is_some() {
            return;
        }
        let root = starmaps_app::repository().join("datasets/galaxy_atlas");
        let file = if self.mode == 2 {
            "scifi-stars.json"
        } else {
            "space-exploration.json"
        };
        let result = (|| -> anyhow::Result<Dataset> {
            let bytes = std::fs::read(root.join(file))?;
            Ok(serde_json::from_slice(&bytes)?)
        })();
        match result {
            Ok(data) => {
                self.data = Some(Arc::new(data));
                self.fit();
            }
            Err(e) => {
                self.error = format!("Cannot load {file}: {e}");
                return;
            }
        }
        if let Ok(bytes) = std::fs::read(root.join("spacecraft-models.json")) {
            if let Ok(v) = serde_json::from_slice::<serde_json::Value>(&bytes) {
                self.models = serde_json::from_value(v["models"].clone()).unwrap_or_default();
            }
        }
    }
    fn pose(&self) -> Pose {
        Pose {
            camera: self.camera.clone(),
            centre: self.centre,
            span: self.span,
        }
    }
    fn set_pose(&mut self, p: &Pose) {
        self.camera = p.camera.clone();
        self.centre = p.centre;
        self.span = p.span;
    }
    fn fits(&self, r: &Record) -> bool {
        (self.mode != 1 || r.kind == "landing_site" || r.kind == "rover")
            && (self.mode != 0 || r.kind != "landing_site")
            && (self.group == "All" || self.group == "Solar system" || r.group == self.group)
            && (!self.models_only
                || r.model_key
                    .as_ref()
                    .is_some_and(|k| self.models.contains_key(k)))
            && (self.universe.is_empty() || r.universe_ids.contains(&self.universe))
            && (self.work.is_empty() || r.work_ids.contains(&self.work))
            && (self.combine.is_empty()
                || if self.all_works {
                    self.combine.iter().all(|w| r.work_ids.contains(w))
                } else {
                    self.combine.iter().any(|w| r.work_ids.contains(w))
                })
            && (self.query.is_empty()
                || format!(
                    "{} {} {} {}",
                    r.name,
                    r.id,
                    r.designator,
                    r.aliases.join(" ")
                )
                .to_lowercase()
                .contains(&self.query.to_lowercase()))
    }
    fn fit(&mut self) {
        let Some(data) = &self.data else {
            return;
        };
        self.camera = Camera::north_up(170., 25.);
        self.selected = None;
        self.bookmark = None;
        self.flight = None;
        if let Some(b) = data.bodies.get(&self.group) {
            self.centre = b.position_km;
            if self.mode == 1 {
                let preferred = if self.group == "Moon" {
                    "Apollo 11"
                } else if self.group == "Mars" {
                    "Perseverance"
                } else {
                    ""
                };
                if let Some(r) = data.records.iter().find(|r| {
                    r.kind == "landing_site"
                        && r.group == self.group
                        && r.position.is_some()
                        && (preferred.is_empty() || r.name == preferred)
                }) {
                    let p = r.position.unwrap();
                    let d: [f64; 3] = std::array::from_fn(|k| p[k] - b.position_km[k]);
                    let length = d.iter().map(|x| x * x).sum::<f64>().sqrt();
                    self.camera = Camera::north_up(
                        d[1].atan2(d[0]).to_degrees() + 180.,
                        -(d[2] / length).asin().to_degrees(),
                    );
                }
            }
            self.span = if self.group == "Earth" {
                100000.
            } else if self.mode == 1 {
                b.radius_km * 1.35
            } else {
                b.radius_km * 12.
            };
            return;
        }
        self.centre = [0.; 3];
        self.span = data
            .records
            .iter()
            .filter(|r| self.fits(r))
            .filter_map(|r| r.position)
            .map(|p| p.iter().map(|x| x * x).sum::<f64>().sqrt())
            .reduce(f64::max)
            .unwrap_or(1.)
            .max(1.)
            * 1.15;
    }
    fn visit(&mut self, index: usize) {
        let Some(data) = &self.data else {
            return;
        };
        let Some(r) = data.records.get(index) else {
            return;
        };
        if self.bookmark.is_none() {
            self.bookmark = Some(self.pose());
        }
        let target = r.position.unwrap_or(self.centre);
        let mut target_camera = self.camera.clone();
        if r.kind == "landing_site" || r.kind == "rover" {
            if let Some(b) = data.bodies.get(&r.group) {
                let d: [f64; 3] = std::array::from_fn(|k| target[k] - b.position_km[k]);
                let length = d.iter().map(|x| x * x).sum::<f64>().sqrt();
                if length > 0. {
                    target_camera = Camera::north_up(
                        d[1].atan2(d[0]).to_degrees() + 180.,
                        -(d[2] / length).asin().to_degrees(),
                    );
                }
            }
        }
        let span = if self.mode == 2 {
            0.12
        } else if r.kind == "landing_site" || r.kind == "rover" {
            20.
        } else {
            100.
        };
        self.selected = Some(index);
        self.entry_span = span;
        self.flight = Some(Flight {
            from: self.pose(),
            to: Pose {
                camera: target_camera,
                centre: target,
                span,
            },
            started: Instant::now(),
            returning: false,
        });
    }
    fn back(&mut self) {
        if let Some(to) = self.bookmark.take() {
            self.flight = Some(Flight {
                from: self.pose(),
                to,
                started: Instant::now(),
                returning: true,
            });
        } else {
            self.active = false;
        }
    }
    fn advance(&mut self) {
        let Some(f) = &self.flight else {
            return;
        };
        let t =
            (f.started.elapsed().as_secs_f64() / if f.returning { 4.5 } else { 3. }).clamp(0., 1.);
        let a = starmaps_app::extragalactic_camera::Pose {
            camera: f.from.camera.clone(),
            target: f.from.centre,
            scale: f.from.span,
            perspective: 0.,
        };
        let b = starmaps_app::extragalactic_camera::Pose {
            camera: f.to.camera.clone(),
            target: f.to.centre,
            scale: f.to.span,
            perspective: 0.,
        };
        let interpolated = a.between(
            &b,
            if f.returning {
                f.from.centre
            } else {
                f.to.centre
            },
            t,
        );
        let pose = Pose {
            camera: interpolated.camera,
            centre: interpolated.target,
            span: interpolated.scale,
        };
        let done = t >= 1.;
        let returning = f.returning;
        self.set_pose(&pose);
        if done {
            self.flight = None;
            if returning {
                self.selected = None;
            }
        }
    }
    fn image(ctx: &egui::Context, p: &Picture) -> Option<egui::TextureHandle> {
        if !["spacecraft_images/", "solar_assets/"]
            .iter()
            .any(|prefix| p.path.starts_with(prefix))
            || p.path.contains("..")
        {
            return None;
        }
        let id = egui::Id::new(("explorer-image", &p.path));
        if let Some(t) = ctx.data(|d| d.get_temp::<egui::TextureHandle>(id)) {
            return Some(t);
        }
        let bytes = std::fs::read(
            starmaps_app::repository()
                .join("datasets/galaxy_atlas")
                .join(&p.path),
        )
        .ok()?;
        if !p.sha256.is_empty() && starmaps_app::extragalactic::hash(&bytes) != p.sha256 {
            return None;
        }
        let image = image::load_from_memory(&bytes).ok()?.to_rgba8();
        let t = ctx.load_texture(
            &p.path,
            egui::ColorImage::from_rgba_unmultiplied(
                [image.width() as usize, image.height() as usize],
                image.as_raw(),
            ),
            egui::TextureOptions::LINEAR,
        );
        ctx.data_mut(|d| d.insert_temp(id, t.clone()));
        Some(t)
    }
    fn model(&mut self, key: &str) -> Option<Arc<SurfaceData>> {
        if let Some(m) = self.mesh_cache.get(key) {
            return Some(m.clone());
        }
        let spec = self.models.get(key)?;
        if !spec.path.starts_with("spacecraft_models/") || spec.path.contains("..") {
            return None;
        }
        let path = starmaps_app::repository()
            .join("datasets/galaxy_atlas")
            .join(&spec.path);
        if std::fs::metadata(&path).ok()?.len() > 3000000 {
            return None;
        }
        let bytes = std::fs::read(path).ok()?;
        if starmaps_app::extragalactic::hash(&bytes) != spec.sha256 {
            return None;
        }
        let m = Arc::new(SurfaceData::decode(&bytes)?);
        self.mesh_cache.insert(key.into(), m.clone());
        Some(m)
    }
    pub fn show(&mut self, ctx: &egui::Context) {
        self.load();
        self.advance();
        let Some(data) = self.data.clone() else {
            egui::CentralPanel::default().show(ctx, |ui| {
                if ui.button("Back").clicked() {
                    self.active = false;
                }
                ui.label(&self.error);
            });
            return;
        };
        if let Some(name) = self.pending_name.take() {
            if let Some(i) = data
                .records
                .iter()
                .position(|r| r.name.eq_ignore_ascii_case(&name) || r.id == name)
            {
                if self.mode == 1 {
                    self.group = data.records[i].group.clone();
                    self.fit();
                }
                self.visit(i);
            } else {
                self.query = name;
            }
        }
        if !ctx.wants_keyboard_input() && ctx.input(|i| i.key_pressed(egui::Key::Escape)) {
            self.back();
        }
        egui::TopBottomPanel::top("explorer-navigation").show(ctx, |ui| {
            ui.horizontal_wrapped(|ui| {
                if ui
                    .button(if self.selected.is_some() {
                        "Back to saved overview"
                    } else {
                        "Back to Starmaps"
                    })
                    .clicked()
                {
                    self.back();
                }
                ui.separator();
                for (mode, label) in [
                    (0, "Spacecraft"),
                    (1, "Landing sites"),
                    (2, "Science-fiction subsets"),
                ] {
                    if ui.selectable_label(self.mode == mode, label).clicked() {
                        self.activate(mode, None);
                    }
                }
                ui.separator();
                ui.label(if self.mode == 2 {
                    "Real-star catalogue positions · fiction tags are separate metadata"
                } else {
                    "Dated snapshot · position sources and model provenance in the panel"
                });
            });
        });
        egui::SidePanel::left("explorer-list").default_width(260.).resizable(true).show(ctx,|ui|{
   ui.heading(if self.mode==2{"Science-fiction stars"}else if self.mode==1{"Landing sites & rovers"}else{"Spacecraft catalogue"});ui.text_edit_singleline(&mut self.query);
   let old=self.group.clone();if self.mode!=2{egui::ComboBox::from_id_salt("explorer-group").selected_text(&self.group).show_ui(ui,|ui|{for name in ["Solar system","Earth","Moon","Mars","Venus","Mercury","Jupiter","Saturn","Titan","Uranus","Neptune","All"]{ui.selectable_value(&mut self.group,name.into(),name);}});if old!=self.group{self.fit();}ui.checkbox(&mut self.models_only,"Published 3D models only");}else{
    let old_universe=self.universe.clone();let old_work=self.work.clone();
    egui::ComboBox::from_id_salt("fiction-universe").selected_text(data.universes.iter().find(|u|u.id==self.universe).map(|u|u.title.as_str()).unwrap_or("All universes")).show_ui(ui,|ui|{ui.selectable_value(&mut self.universe,String::new(),"All universes");for u in &data.universes{ui.selectable_value(&mut self.universe,u.id.clone(),&u.title);}});
    egui::ComboBox::from_id_salt("fiction-work").selected_text(data.works.iter().find(|u|u.id==self.work).map(|u|u.title.as_str()).unwrap_or("All books and films")).show_ui(ui,|ui|{ui.selectable_value(&mut self.work,String::new(),"All books and films");for u in &data.works{ui.selectable_value(&mut self.work,u.id.clone(),&u.title);}});
    if old_universe!=self.universe{self.work.clear();self.combine.clear();}else if old_work!=self.work{self.universe.clear();self.combine.clear();}
    egui::CollapsingHeader::new("Combine books / films").show(ui,|ui|{ui.horizontal(|ui|{ui.radio_value(&mut self.all_works,false,"Any");ui.radio_value(&mut self.all_works,true,"Every");});for w in &data.works{let mut checked=self.combine.contains(&w.id);if ui.checkbox(&mut checked,&w.title).changed(){self.work.clear();self.universe.clear();if checked{self.combine.push(w.id.clone());}else{self.combine.retain(|v|v!=&w.id);}}}});
    if ui.button("All tagged stars").clicked(){self.universe.clear();self.work.clear();self.combine.clear();self.query.clear();self.fit();}
    if ui.button("Highlight in main starmap").clicked(){self.pending_subset=Some(starmaps_app::science_fiction::Selection{universe:self.universe.clone(),work:self.work.clone(),combined_works:self.combine.clone(),match_all:self.all_works});self.active=false;}
    if ui.button("Export this subset").clicked(){let ids:Vec<_>=data.records.iter().filter(|r|self.fits(r)).map(|r|&r.id).collect();let p=starmaps_app::repository().join("datasets/galaxy_atlas/subsets/scifi-selected.json");let result=(||->anyhow::Result<()>{std::fs::create_dir_all(p.parent().unwrap())?;std::fs::write(&p,serde_json::to_vec_pretty(&serde_json::json!({"format":"starmaps.star-subset.v1","star_ids":ids,"universe":self.universe,"work":self.work,"combined_works":self.combine,"match_all":self.all_works}))?)?;Ok(())})();self.notice=match result{Ok(())=>format!("Saved {} stars to subsets/scifi-selected.json",ids.len()),Err(e)=>e.to_string()};}ui.small(&self.notice);
   }
   if ui.button("Fit filtered overview").clicked(){self.fit();}
   let mut matches:Vec<_>=data.records.iter().enumerate().filter(|(_,r)|self.fits(r)).map(|(i,_)|i).collect();matches.sort_by_key(|&i|(data.records[i].model_key.is_none(),data.records[i].position.is_none()));ui.small(format!("{} matches · {} with positions",matches.len(),matches.iter().filter(|&&i|data.records[i].position.is_some()).count()));ui.separator();
   egui::ScrollArea::vertical().show(ui,|ui|{for &i in matches.iter().take(180){let r=&data.records[i];let suffix=if r.position.is_none(){" · unplaced"}else if r.model_key.is_some(){" · 3D"}else{""};if ui.selectable_label(self.selected==Some(i),format!("{}{suffix}",r.name)).clicked(){self.visit(i);}}if matches.len()>180{ui.small("Search to narrow the list; every matching record is retained in the catalogue.");}});
  });
        egui::SidePanel::right("explorer-info").default_width(290.).width_range(250. ..=430.).resizable(true).show(ctx,|ui|{egui::ScrollArea::vertical().show(ui,|ui|{
   if let Some(i)=self.selected {let r=&data.records[i];ui.heading(&r.name);ui.label(format!("{} · {}",r.group,r.kind));if ui.button("Back to saved overview").clicked(){self.back();}if !r.designator.is_empty(){ui.label(&r.designator);}if !r.status.is_empty(){ui.small(format!("Status: {}",r.status));}ui.label(&r.position_note);ui.label(&r.note);
    if let(Some(lat),Some(lon))=(r.latitude_deg,r.longitude_east_deg){ui.label(format!("{lat:0.5}° N · {lon:0.5}° E"));}
    if let Some(p)=r.position {ui.small(format!("Position ({}) {:0.5}, {:0.5}, {:0.5}",if self.mode==2{"pc, ICRS"}else{"km, heliocentric ICRF"},p[0],p[1],p[2]));}else{ui.colored_label(Color32::LIGHT_YELLOW,"No verified position: this record is not plotted.");}
    if let Some(m)=r.model_key.as_ref().and_then(|k|self.models.get(k)){ui.separator();ui.strong("Published visualization model");ui.label(&m.note);ui.hyperlink_to(&m.credit,&m.source_url);}else if self.mode!=2{ui.label("No mission-specific published model matched. A generic satellite is not substituted.");}
    let picture=r.image.as_ref().or_else(||r.model_key.as_ref().and_then(|k|self.models.get(k)).and_then(|m|m.image.as_ref()));
    if let Some(p)=picture{if let Some(t)=Self::image(ctx,p){let w=ui.available_width();ui.image((t.id(),Vec2::new(w,w/t.aspect_ratio())));}ui.small(&p.kind);ui.hyperlink_to(&p.credit,&p.source_url);}
    if !r.source_url.is_empty(){ui.hyperlink_to("Record / association source",&r.source_url);}if self.mode==2{if let Some(p)=r.position{let distance=p.iter().map(|x|x*x).sum::<f64>().sqrt();ui.label(format!("{distance:.2} pc · {:.2} light-years",distance*3.26156));}ui.separator();for a in &r.associations{ui.hyperlink_to(data.works.iter().find(|s|s.id==a.work_id).map(|s|s.title.as_str()).unwrap_or(&a.work_id),&a.source_url);ui.small(&a.locator);}}
   }else{ui.heading("Catalogue coverage");ui.label(&data.coverage_note);if self.mode!=2{ui.label(format!("Snapshot: {}",data.epoch_utc));}ui.label("Select a point or search by name. Drag to rotate; scroll to zoom. Back restores the exact overview.");if self.mode!=2{ui.small("Spacecraft models are enlarged for inspection. Current attitude and engineering dimensions are not inferred from visualization assets.");}}
  });});
        egui::CentralPanel::default().show(ctx,|ui|{let rect=ui.available_rect_before_wrap();let response=ui.allocate_rect(rect,Sense::click_and_drag());let painter=ui.painter_at(rect);painter.rect_filled(rect,0.,Color32::from_rgb(6,12,18));
   if self.flight.is_none(){if response.dragged(){let delta=ctx.input(|i|i.pointer.delta());self.camera.turn(delta.x as f64*0.005,-delta.y as f64*0.005);}if response.hovered(){let scroll=ctx.input(|i|i.raw_scroll_delta.y);if scroll!=0.{self.span=(self.span*(-scroll as f64*0.002).exp()).clamp(if self.mode==2{0.0001}else{0.01},1e20);if self.selected.is_some()&&self.span>self.entry_span*2.5{self.back();}}}}
   let factor=rect.width().min(rect.height())as f64*0.44/self.span;let camera=self.camera.clone();let centre=self.centre;
   let project=|p:[f64;3]|{let q=camera.rotate(std::array::from_fn(|i|p[i]-centre[i]));(rect.center()+Vec2::new((q[0]*factor)as f32,(q[1]*factor)as f32),q[2])};
   // Planet context and body-fixed locations share the same dated frame.
   let mut globe_triangles=0;
   if self.mode!=2 { for (name,b) in &data.bodies {if name=="Sun"||self.selected.is_some()&&self.mode==0{continue;}let pixel_radius=b.radius_km*factor;if pixel_radius<2.||pixel_radius>rect.width().max(rect.height())as f64*30.{continue;}if self.group!="All"&&self.group!="Solar system"&&name!=&self.group{continue;}let texture=b.texture.as_ref().and_then(|p|Self::image(ctx,p));globe_triangles+=paint_globe(&painter,b,&camera,centre,rect,factor,texture.as_ref());let at=project(b.position_km).0;if rect.contains(at){painter.text(at+Vec2::new(0.,pixel_radius.min(200.)as f32+14.),egui::Align2::CENTER_TOP,name,egui::FontId::proportional(13.),Color32::LIGHT_GRAY);}} }
   if self.mode==1 {for traverse in &data.traverses{if traverse.body!=self.group{continue;}if let Some(b)=data.bodies.get(&traverse.body){for segment in &traverse.segments{let mut previous=None;for &[lon,lat]in &segment.coordinates_lon_lat{let(lat,lon)=(lat.to_radians(),lon.to_radians());let n=[lat.cos()*lon.cos(),lat.cos()*lon.sin(),lat.sin()];let local:[f64;3]=std::array::from_fn(|i|b.basis_icrf.map(|m|(0..3).map(|j|m[i][j]*n[j]).sum()).unwrap_or(n[i]));let world=std::array::from_fn(|i|b.position_km[i]+local[i]*b.radius_km*1.000002);let(at,_)=project(world);if camera.rotate(local)[2]>0.{previous=None;continue;}if let Some(prev)=previous{painter.line_segment([prev,at],egui::Stroke::new(1.3,Color32::from_rgb(112,188,171)));}previous=Some(at);}}}}}
   // Fixed-size locators, not kilometre-sized spacecraft models in overview.
   let mut label_rects:Vec<Rect>=Vec::new();let mut points=0;let mut pick=None;let mut best=12.;let mouse=response.interact_pointer_pos();let mut mesh=egui::Mesh::default();
   for (i,r)in data.records.iter().enumerate(){if !self.fits(r){continue;}let Some(p)=r.position else{continue;};let(at,z)=project(p);if !rect.contains(at){continue;}
    if self.mode!=2 {let hidden=data.bodies.iter().any(|(name,b)|{if name=="Sun"{return false;}let(bp,bz)=project(b.position_km);let radius=(b.radius_km*factor)as f32;let near_surface=(r.kind=="landing_site"||r.kind=="rover")&&name==&r.group;if near_surface{z>bz+0.001}else{z>bz&&at.distance(bp)<radius}});if hidden{continue;}}let colour=if self.mode==2{Color32::from_rgb(242,200,125)}else if r.kind=="landing_site"||r.kind=="rover"{Color32::from_rgb(241,187,94)}else if r.model_key.is_some(){Color32::from_rgb(124,219,215)}else{Color32::from_rgb(115,155,194)};
    mesh.add_colored_rect(Rect::from_center_size(at,Vec2::splat(if self.selected==Some(i){5.}else{2.3})),colour);points+=1;
    if self.mode==2{for dy in [0.,18.,-18.,36.,-36.,54.,-54.]{let label=Rect::from_min_size(at+Vec2::new(8.,-10.+dy),Vec2::new(100.,17.));if !rect.contains_rect(label)||label_rects.iter().any(|r|r.intersects(label)){continue;}painter.text(label.left_top(),egui::Align2::LEFT_TOP,&r.name,egui::FontId::proportional(12.),Color32::from_rgb(233,214,178));if mouse.is_some_and(|p|label.contains(p)){pick=Some(i);best=0.;}label_rects.push(label);break;}}
    if let Some(mouse)=mouse{let d=mouse.distance(at);if d<best{best=d;pick=Some(i);}}
   }
   painter.add(egui::Shape::mesh(mesh));
   if let Some(i)=pick {response.clone().on_hover_text(&data.records[i].name);}
   let mut selected_model=None;let mut model_faces=0;
   if let Some(i)=self.selected {let r=&data.records[i];let at=r.position.map(|p|project(p).0).unwrap_or(rect.center());painter.circle_stroke(at,7.,egui::Stroke::new(1.2,Color32::LIGHT_YELLOW));
    if let Some(key)=&r.model_key{if let Some(model)=self.model(key){let phase=self.flight.as_ref().map(|f|{let t=(f.started.elapsed().as_secs_f64()/if f.returning{4.5}else{3.}).clamp(0.,1.);if f.returning{1.-t}else{t}}).unwrap_or(1.);let alpha=((phase-0.55)/0.45).clamp(0.,1.)as f32;if alpha>0.{let radius=rect.width().min(rect.height())*0.35*(self.entry_span/self.span).clamp(0.05,6.)as f32;paint_model(&painter,&model,&self.camera,at,radius,alpha);selected_model=Some(key.clone());model_faces=model.faces.len();}}}
    painter.text(rect.left_top()+Vec2::new(14.,14.),egui::Align2::LEFT_TOP,&r.name,egui::FontId::proportional(21.),Color32::WHITE);
   }else{painter.text(rect.left_top()+Vec2::new(14.,14.),egui::Align2::LEFT_TOP,format!("{} · {}",if self.mode==2{"Tagged stars"}else{"Exploration overview"},self.group),egui::FontId::proportional(20.),Color32::WHITE);}
   if self.flight.is_none()&&response.clicked(){if let Some(i)=pick{self.visit(i);}}
   painter.text(rect.left_bottom()+Vec2::new(14.,-12.),egui::Align2::LEFT_BOTTOM,if self.selected.is_some()&&self.mode!=2{"Inspection model enlarged · attitude illustrative · positions are a dated snapshot"}else if self.mode==2{"ICRS parsecs · duplicate appearances share one real star · fictional/unresolved systems stay unplaced"}else{"Public positions only · unknown locations remain searchable · click a point to approach"},egui::FontId::proportional(11.),Color32::GRAY);
   self.audit=serde_json::json!({"active":true,"mode":self.mode,"records":data.records.len(),"drawn_points":points,"selected":self.selected.map(|i|&data.records[i].name),"selected_id":self.selected.map(|i|&data.records[i].id),"model":selected_model,"model_faces":model_faces,"globe_triangles":globe_triangles,"transitioning":self.flight.is_some(),"centre":self.centre,"span":self.span,"camera_rows":self.camera.rows,"plot_rect":[rect.left(),rect.top(),rect.width(),rect.height()],"epoch_utc":data.epoch_utc});
  });
        ctx.request_repaint();
    }
}
fn paint_model(
    p: &egui::Painter,
    m: &SurfaceData,
    camera: &Camera,
    at: Pos2,
    radius: f32,
    alpha: f32,
) {
    let mut mesh = egui::Mesh::default();
    let points: Vec<_> = m
        .positions
        .iter()
        .map(|v| camera.rotate(v.map(|x| x as f64)))
        .collect();
    for (i, q) in points.iter().enumerate() {
        let n = camera.rotate(m.normals[i].map(|x| x as f64));
        let shade = (0.35 + 0.65 * (n[0] * -0.3 + n[1] * -0.4 - n[2] * 0.866).abs().min(1.)) as f32;
        let c = m.colours[i];
        mesh.vertices.push(egui::epaint::Vertex {
            pos: at + Vec2::new(q[0] as f32 * radius, q[1] as f32 * radius),
            uv: egui::epaint::WHITE_UV,
            color: Color32::from_rgba_unmultiplied(
                (c[0] as f32 * shade) as u8,
                (c[1] as f32 * shade) as u8,
                (c[2] as f32 * shade) as u8,
                (alpha * 255.) as u8,
            ),
        });
    }
    let mut faces: Vec<_> = m
        .faces
        .iter()
        .map(|f| {
            (
                (points[f[0] as usize][2] + points[f[1] as usize][2] + points[f[2] as usize][2])
                    / 3.,
                *f,
            )
        })
        .collect();
    faces.sort_by(|a, b| b.0.total_cmp(&a.0));
    for (_, f) in faces {
        mesh.add_triangle(f[0], f[1], f[2]);
    }
    p.add(egui::Shape::mesh(mesh));
}

fn paint_globe(
    p: &egui::Painter,
    b: &Body,
    camera: &Camera,
    centre: [f64; 3],
    rect: Rect,
    factor: f64,
    texture: Option<&egui::TextureHandle>,
) -> usize {
    let rows = 32usize;
    let cols = 64usize;
    let mut mesh = texture
        .map(|t| egui::Mesh::with_texture(t.id()))
        .unwrap_or_default();
    let mut depth = Vec::new();
    let basis = b
        .basis_icrf
        .unwrap_or([[1., 0., 0.], [0., 1., 0.], [0., 0., 1.]]);
    for y in 0..=rows {
        let lat = std::f64::consts::FRAC_PI_2 - y as f64 / rows as f64 * std::f64::consts::PI;
        for x in 0..=cols {
            let u = x as f64 / cols as f64;
            let lon = (u - 0.5) * std::f64::consts::TAU;
            let n = [lat.cos() * lon.cos(), lat.cos() * lon.sin(), lat.sin()];
            let world: [f64; 3] = std::array::from_fn(|i| (0..3).map(|j| basis[i][j] * n[j]).sum());
            let q = camera.rotate(std::array::from_fn(|i| {
                b.position_km[i] - centre[i] + world[i] * b.radius_km
            }));
            let nn = camera.rotate(world);
            depth.push(nn[2]);
            let shade = (0.45 + 0.55 * (-nn[2]).max(0.)) as f32;
            let v = if texture.is_some() {
                egui::pos2(u as f32, y as f32 / rows as f32)
            } else {
                egui::epaint::WHITE_UV
            };
            mesh.vertices.push(egui::epaint::Vertex {
                pos: rect.center() + Vec2::new((q[0] * factor) as f32, (q[1] * factor) as f32),
                uv: v,
                color: Color32::from_gray((shade * 230.) as u8),
            });
        }
    }
    let mut count = 0;
    for y in 0..rows {
        for x in 0..cols {
            let a = (y * (cols + 1) + x) as u32;
            let b = a + 1;
            let c = a + (cols + 1) as u32;
            let d = c + 1;
            for f in [[a, c, b], [b, c, d]] {
                if f.iter().map(|&i| depth[i as usize]).sum::<f64>() < 0. {
                    mesh.add_triangle(f[0], f[1], f[2]);
                    count += 1;
                }
            }
        }
    }
    p.add(egui::Shape::mesh(mesh));
    count
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn acquired_catalogues_deserialize_and_official_models_decode() {
        let root = starmaps_app::repository().join("datasets/galaxy_atlas");
        for file in ["space-exploration.json", "scifi-stars.json"] {
            let bytes = std::fs::read(root.join(file)).unwrap();
            let data: Dataset = serde_json::from_slice(&bytes).unwrap();
            assert!(data.records.len() > 20);
        }
        let mut state = State::default();
        state.load();
        assert!(state.data.is_some(), "{}", state.error);
        for key in state.models.keys().cloned().collect::<Vec<_>>() {
            assert!(state.model(&key).is_some(), "{key}");
        }
    }
    #[test]
    fn changing_modes_does_not_apply_fiction_filters_to_spacecraft() {
        let mut state = State::default();
        state.mode = 2;
        state.universe = "bobiverse".into();
        state.work = "bob-1".into();
        state.combine = vec!["phm-book".into()];
        state.activate(0, None);
        assert!(state.universe.is_empty() && state.work.is_empty() && state.combine.is_empty());
    }
    #[test]
    fn inspect_rotate_and_return_restore_the_exact_saved_pose() {
        let mut state = State::default();
        state.mode = 2;
        state.group = "All".into();
        state.load();
        state.camera.turn(0.31, -0.23);
        state.centre = [1., 2., 3.];
        state.span = 70.;
        let saved = state.pose();
        let index = state
            .data
            .as_ref()
            .unwrap()
            .records
            .iter()
            .position(|r| r.name == "Tau Ceti")
            .unwrap();
        state.visit(index);
        state.flight.as_mut().unwrap().started =
            Instant::now() - std::time::Duration::from_secs_f64(3.1);
        state.advance();
        assert!(state.flight.is_none());
        state.camera.turn(-0.2, 0.12);
        state.back();
        state.flight.as_mut().unwrap().started =
            Instant::now() - std::time::Duration::from_secs_f64(4.6);
        state.advance();
        assert!(state.selected.is_none());
        assert_eq!(state.camera.rows, saved.camera.rows);
        assert_eq!(state.centre, saved.centre);
        assert_eq!(state.span, saved.span);
    }
    #[test]
    fn work_union_intersection_and_universe_keep_identity() {
        let mut state = State::default();
        state.mode = 2;
        state.group = "All".into();
        let r:Record=serde_json::from_value(serde_json::json!({"id":"hip:19849","name":"40 Eridani A","work_ids":["phm-book","bob-1"],"universe_ids":["phm","bobiverse"]})).unwrap();
        state.combine = vec!["phm-book".into(), "bob-1".into()];
        assert!(state.fits(&r));
        state.all_works = true;
        assert!(state.fits(&r));
        state.combine.push("contact".into());
        assert!(!state.fits(&r));
        state.combine.clear();
        state.universe = "bobiverse".into();
        assert!(state.fits(&r));
        state.universe = "dune".into();
        assert!(!state.fits(&r));
    }
}

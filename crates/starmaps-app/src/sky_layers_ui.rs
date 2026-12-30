//! Shared controls and projections for the Sun sky, stellar map and Mpc atlas.
use eframe::egui::{self, Color32, Pos2, Rect, Stroke, Vec2};
use serde_json::{Value, json};
use starmaps_app::sky_layers::{self, Dataset, Object};
use starmaps_core::Camera;
use std::sync::{Arc, mpsc};

pub struct Focus {
    pub ra: f64,
    pub dec: f64,
    pub fov: f64,
    pub target: [f64; 3],
    pub scale: f64,
    pub sky_only: bool,
}
pub struct State {
    pub data: Option<Arc<Dataset>>,
    pending: Option<mpsc::Receiver<Result<Arc<Dataset>, String>>>,
    initialized: bool,
    resume_object: Option<(String,String)>,
    resume_anchor: Option<(String,String,String)>,
    pub error: String,
    pub patterns: bool,
    pub active_pattern: String,
    pub selected_patterns: std::collections::BTreeSet<String>,
    pattern_filter: String,
    pub pattern_names: bool,
    pub base_sky_anchors: std::collections::HashSet<String>,
    pub constellation_backdrop: Option<egui::layers::ShapeIdx>,
    pub planets: bool,
    pub galaxies: bool,
    pub represented_galaxies: std::collections::HashSet<u64>,
    pub photos: crate::galaxy_images_ui::State,
    photo_candidates: Vec<crate::galaxy_images_ui::Candidate>,
    suppressed_galaxy_dots: usize,
    pub tracers: bool,
    pub population: String,
    pub profile: bool,
    pub intervals: bool,
    query: String,
    last_query: String,
    hits: Vec<usize>,
    anchor_hits: Vec<(usize, usize)>,
    pub selected: Option<usize>,
    pub selected_anchor: Option<(usize, usize)>,
    pub uncertain_patterns: bool,
    pub anchor_checks: Vec<Value>,
    pub fit_sky: bool,
    pub detail_pgc: Option<String>,
    pub focus_requested: Option<usize>,
    pub image_requested: Option<u64>,
    pub checks: Vec<Value>,
    pub edges_drawn: usize,
    pub visible: [usize; 3],
    pub inset_edges: usize,
    pub selected_visible: bool,
    marker_scale: f32,
}
impl Default for State {
    fn default() -> Self {
        Self::new(false)
    }
}
impl State {
    pub fn new(galaxies: bool) -> Self {
        Self {
            data: None,
            pending: None,
            initialized: false,
            resume_object:None, resume_anchor:None,
            error: String::new(),
            patterns: true,
            active_pattern: "ori".into(),
            selected_patterns: Default::default(),
            pattern_filter: String::new(),
            pattern_names: true,
            base_sky_anchors: Default::default(),
            constellation_backdrop: None,
            planets: false,
            galaxies,
            represented_galaxies: Default::default(),
            photos: Default::default(),
            photo_candidates: Vec::new(),
            suppressed_galaxy_dots: 0,
            tracers: false,
            population: "cepheid".into(),
            profile: true,
            intervals: false,
            query: String::new(),
            last_query: "\0".into(),
            hits: Vec::new(),
            anchor_hits: Vec::new(),
            selected_anchor: None,
            uncertain_patterns: true,
            anchor_checks: Vec::new(),
            selected: None,
            fit_sky: false,
            detail_pgc: None,
            focus_requested: None,
            image_requested: None,
            checks: Vec::new(),
            edges_drawn: 0,
            visible: [0; 3],
            inset_edges: 0,
            selected_visible: false,
            marker_scale: 0.6,
        }
    }
    pub fn poll(&mut self) {
        if self.pending.is_none()&&self.data.is_none()&&self.error.is_empty(){
            let(send,receive)=mpsc::channel();std::thread::spawn(move||{let _=send.send(sky_layers::shared());});self.pending=Some(receive);
        }
        if let Some(result) = self.pending.as_ref().and_then(|r| r.try_recv().ok()) {
            self.pending = None;
            match result {
                Ok(d) => {
                    if let Some((catalogue,id))=self.resume_object.take(){self.selected=d.objects.iter().position(|o|o.catalogue_id==catalogue&&o.source_id==id);}
                    if let Some((pattern,catalogue,id))=self.resume_anchor.take(){self.selected_anchor=d.patterns.iter().enumerate().find_map(|(i,p)|(p.id==pattern).then(||p.vertices.iter().position(|v|v.catalogue_id==catalogue&&v.source_id==id).map(|j|(i,j))).flatten());}
                    if !self.initialized {self.selected_patterns = d
                        .patterns
                        .iter()
                        .filter(|p| p.id != "big-dipper")
                        .map(|p| p.id.clone())
                        .collect();self.initialized=true;}
                    self.photo_candidates = d
                        .objects
                        .iter()
                        .filter_map(crate::galaxy_images_ui::Candidate::from_object)
                        .collect();
                    self.data = Some(d);
                }
                Err(e) => self.error = e,
            }
        }
    }
    pub fn release_metadata_cache(&mut self) {
        if let Some(data)=&self.data {
            self.resume_object=self.selected.and_then(|i|data.objects.get(i)).map(|o|(o.catalogue_id.clone(),o.source_id.clone()));
            self.resume_anchor=self.selected_anchor.and_then(|(i,j)|data.patterns.get(i).and_then(|p|p.vertices.get(j).map(|v|(p.id.clone(),v.catalogue_id.clone(),v.source_id.clone()))));
        }
        self.data=None;self.pending=None;self.photo_candidates=Vec::new();
        self.hits=Vec::new();self.anchor_hits=Vec::new();self.last_query="\0".into();
        self.error.clear();
    }
    pub fn ready(&self) -> bool {
        self.pending.is_none() && (!self.galaxies || self.photos.ready())
    }
    pub fn galaxy(&self,pgc:u64)->Option<Object>{self.data.as_ref()?.objects.iter().find(|o|crate::galaxy_images_ui::Candidate::from_object(o).is_some_and(|c|c.pgc==pgc)).cloned()}
    pub fn selected_image(&self)->Option<Object>{let o=self.data.as_ref()?.objects.get(self.selected?)?;let c=crate::galaxy_images_ui::Candidate::from_object(o)?;self.photos.available(c.pgc).then(||o.clone())}
    pub fn image_extent_pc(&self)->Option<f64>{self.photos.extent(&self.photo_candidates)}
    pub fn clear_frame(&mut self) {
        self.photos.clear_frame();
        self.checks.clear();
        self.visible = [0; 3];
        self.suppressed_galaxy_dots = 0;
    }
    fn enabled(&self, o: &Object) -> bool {
        match o.kind.as_str() {
            "exoplanet" => self.planets,
            "galaxy" => self.galaxies,
            _ => {
                self.tracers
                    && (self.population == "all" || self.population == o.population)
                    && (!self.profile || o.quality_eligible)
            }
        }
    }
    pub fn focus_pattern(&mut self, id: &str) -> Option<Focus> {
        self.selected = None;
        self.selected_anchor = None;
        self.patterns = true;
        self.active_pattern = id.into();
        self.selected_patterns.insert(id.into());
        self.fit_sky = true;
        let p = self.data.as_ref()?.patterns.iter().find(|p| p.id == id)?;
        let positions = p
            .vertices
            .iter()
            .filter_map(|v| v.pattern_position(self.uncertain_patterns))
            .collect::<Vec<_>>();
        let target = if positions.is_empty() {
            [0.; 3]
        } else {
            std::array::from_fn(|k| {
                positions.iter().map(|p| p[k]).sum::<f64>() / positions.len() as f64
            })
        };
        let scale = positions
            .iter()
            .map(|p| {
                p.iter()
                    .zip(target)
                    .map(|(a, b)| (a - b).powi(2))
                    .sum::<f64>()
                    .sqrt()
            })
            .fold(5_f64, f64::max)
            * 1.3;
        Some(Focus {
            ra: p.centre_ra_deg,
            dec: p.centre_dec_deg,
            fov: p.fov_deg,
            target,
            scale,
            sky_only: false,
        })
    }
    pub fn fitted_fov(&mut self, size: [f64; 2]) -> Option<f64> {
        if !self.fit_sky {
            return None;
        }
        self.fit_sky = false;
        let p = self
            .data
            .as_ref()?
            .patterns
            .iter()
            .find(|p| p.id == self.active_pattern)?;
        Some(figure_fov(p, size))
    }
    pub fn focus_object(&mut self, index: usize) -> Focus {
        self.selected_anchor = None;
        self.selected = Some(index);
        let o = &self.data.as_ref().unwrap().objects[index];
        match o.kind.as_str() {
            "exoplanet" => self.planets = true,
            "galaxy" => self.galaxies = true,
            _ => {
                self.tracers = true;
                self.population = o.population.clone();
                if !o.quality_eligible {
                    self.profile = false;
                }
            }
        }
        let galaxy_fov = o.measurements["R1"]
            .as_str()
            .and_then(|v| v.parse::<f64>().ok())
            .filter(|r| r.is_finite() && *r > 0.)
            .map(|r| (r * 2. * 1.4 / 60.).max(0.01));
        Focus {
            ra: o.ra_deg,
            dec: o.dec_deg,
            fov: if o.kind == "galaxy" {
                galaxy_fov.map_or(35., |v| (v * 1.5).clamp(0.02, 120.))
            } else {
                35.
            },
            target: o.position().unwrap_or([0.; 3]),
            scale: o
                .distance_pc
                .map(|d| {
                    if o.kind == "galaxy" {
                        galaxy_fov.map_or((d * 0.08).max(20000.), |f| {
                            d * (f.to_radians() / 2.).tan() * 1.7
                        })
                    } else {
                        (d * 0.15).max(10.)
                    }
                })
                .unwrap_or(100.),
            sky_only: o.distance_pc.is_none(),
        }
    }
    pub fn focus_anchor(&mut self, pattern: usize, vertex: usize) -> Option<Focus> {
        let d = self.data.clone()?;
        let p = d.patterns.get(pattern)?;
        let star = p.vertices.get(vertex)?;
        let mut focus = self.focus_pattern(&p.id)?;
        focus.sky_only = star.pattern_position(self.uncertain_patterns).is_none();
        self.selected_anchor = Some((pattern, vertex));
        // Selecting an anchor centres that star; the figure remains visible.
        focus.ra = star.ra_deg;
        focus.dec = star.dec_deg;
        self.fit_sky = false;
        Some(focus)
    }
    pub fn focus_query(&mut self, query: &str) -> Option<Focus> {
        let normalized = normalize_search(query);
        let query = normalized.as_str();
        let d = self.data.clone()?;
        if let Some(i) = d.objects.iter().position(|o| {
            o.name.eq_ignore_ascii_case(query)
                || format!("{}:{}", o.catalogue_id, o.source_id).eq_ignore_ascii_case(query)
        }) {
            return Some(self.focus_object(i));
        }
        for (pi, p) in d.patterns.iter().enumerate() {
            for (vi, v) in p.vertices.iter().enumerate() {
                if v.name.eq_ignore_ascii_case(query)
                    || format!("{}:{}", v.catalogue_id, v.source_id).eq_ignore_ascii_case(query)
                    || v.aliases.iter().any(|a| a.eq_ignore_ascii_case(query))
                {
                    return self.focus_anchor(pi, vi);
                }
            }
        }
        None
    }
    pub fn tracking_target(&self) -> Option<crate::earth_sky_ui::TrackingTarget> {
        use crate::earth_sky_ui::TrackingTarget;
        let d = self.data.as_ref()?;
        if let Some((pi, vi)) = self.selected_anchor {
            let v = d.patterns.get(pi)?.vertices.get(vi)?;
            return Some(TrackingTarget {name: v.name.clone(), kind: "star".into(),
                id: format!("{}:{}", v.catalogue_id, v.source_id), ra_deg: v.ra_deg, dec_deg: v.dec_deg});
        }
        if self.selected.is_some() { return None; }
        let p = d.patterns.iter().find(|p| p.id == self.active_pattern)?;
        Some(TrackingTarget {name: p.name.clone(), kind: "constellation".into(),
            id: p.id.clone(), ra_deg: p.centre_ra_deg, dec_deg: p.centre_dec_deg})
    }
    pub fn controls(&mut self, ui: &mut egui::Ui) -> Option<Focus> {
        self.poll();
        let mut focus = None;
        egui::CollapsingHeader::new("Sky patterns & catalogue objects").default_open(!self.galaxies).show(ui,|ui|{
            if self.pending.is_some(){ui.spinner();ui.small("Loading verified local layers…");return;}
            if !self.error.is_empty(){ui.colored_label(Color32::LIGHT_RED,&self.error);return;}
            ui.checkbox(&mut self.patterns,"Constellation figures");
            let Some(d)=self.data.clone()else{return;};
            if self.patterns {
                ui.horizontal(|ui|{if ui.small_button("All 88").clicked(){self.selected_patterns=d.patterns.iter().filter(|p|p.id!="big-dipper").map(|p|p.id.clone()).collect();}if ui.small_button("None").clicked(){self.selected_patterns.clear();}});
                ui.checkbox(&mut self.pattern_names,"Constellation names");
                ui.add(egui::TextEdit::singleline(&mut self.pattern_filter).hint_text("Filter constellation names"));
                egui::ScrollArea::vertical().id_salt("constellation-selection").max_height(155.).show(ui,|ui|{
                    let filter=self.pattern_filter.to_lowercase();for p in &d.patterns {if !filter.is_empty()&&!format!("{} {}",p.name,p.aliases.join(" ")).to_lowercase().contains(&filter){continue;}
                        ui.horizontal(|ui|{let mut checked=self.selected_patterns.contains(&p.id);if ui.checkbox(&mut checked,&p.name).changed(){if checked{self.selected_patterns.insert(p.id.clone());}else{self.selected_patterns.remove(&p.id);}}if ui.small_button("Centre").clicked(){focus=self.focus_pattern(&p.id);}if ui.small_button("Only").clicked(){self.selected_patterns.clear();focus=self.focus_pattern(&p.id);}});
                    }
                });
                ui.small(format!("{} selected · independent sky overlay · native star colours",self.selected_patterns.len()));
                if ui.small_button("Centre selected figure").clicked(){focus=self.focus_pattern(&self.active_pattern.clone());}
                if ui.checkbox(&mut self.uncertain_patterns,"Include uncertain pattern-star distances").changed(){focus=self.focus_pattern(&self.active_pattern.clone());}
                ui.small("Amber/dashed in 3D: lower-precision Hipparcos estimates. Reviewed star distances stay separate.");
                if let Some(p)=d.patterns.iter().find(|p|p.id==self.active_pattern){let reviewed=p.vertices.iter().filter(|v|v.distance_pc.is_some()).count();let visible=p.vertices.iter().filter(|v|v.pattern_position(self.uncertain_patterns).is_some()).count();ui.small(format!("3D anchors: {visible}/{} · {reviewed} reviewed · complete figure in sky",p.vertices.len()));}
            }
            let planets=d.counts.get("exoplanet").map_or(0,|n|n[0]);
            let galaxies=d.counts.get("galaxy").map_or(0,|n|n[0]);
            ui.checkbox(&mut self.planets,format!("Exoplanets · {planets}"));
            ui.checkbox(&mut self.galaxies,format!("HECATE galaxies · {galaxies}"));
            if self.galaxies {self.photos.controls(ui);}
            if ui.small_button("Fit all HECATE galaxies").clicked(){self.galaxies=true;let scale=d.galaxy_extent_pc*1.15;focus=Some(Focus{ra:180.,dec:20.,fov:100.,target:[0.;3],scale,sky_only:false});}
            if !d.populations.is_empty() {
                ui.checkbox(&mut self.tracers,"Independent structure tracers");
                if self.tracers {
                    egui::ComboBox::from_id_salt("tracer-population").selected_text(&self.population).show_ui(ui,|ui|{
                        ui.selectable_value(&mut self.population,"all".into(),"All independent populations");
                        for p in &d.populations {ui.selectable_value(&mut self.population,p.clone(),p);}
                    });
                    ui.checkbox(&mut self.profile,"Exploratory profile only");
                    ui.small("Pink Cepheids · blue clusters · yellow masers · green StarHorse · violet RR Lyrae · orange red clump");
                    ui.small("Profiles differ by population; inspect native quality/age/selection notes. Counts are catalogue entries, not additional unique stars.");
                    if ui.small_button("Fit Galactic tracers · 30 kpc").clicked(){focus=Some(Focus{ra:192.85948,dec:27.12825,fov:80.,target:starmaps_core::galactic_to_icrs([8200.,0.,0.]),scale:30000.,sky_only:false});}
                }
            }
            ui.checkbox(&mut self.intervals,"Native distance endpoints in 3D");
            if self.planets||self.galaxies||self.tracers{ui.add(egui::Slider::new(&mut self.marker_scale,0.2..=2.).text("Object marker size"));}
            ui.small("Planet markers locate host systems. Unknown distances remain sky-only. Galaxy points do not require photographs.");
            ui.label("Find any object or native ID");ui.text_edit_singleline(&mut self.query);
            if self.query!=self.last_query {
                self.last_query=self.query.clone();let q=normalize_search(&self.query);
                self.hits=if q.trim().is_empty(){Vec::new()}else{d.objects.iter().enumerate().filter(|(_,o)|o.search_key.contains(q.trim())).map(|(i,_)|i).collect()};
                self.anchor_hits=if q.trim().is_empty(){Vec::new()}else{d.patterns.iter().enumerate().flat_map(|(pi,p)|p.vertices.iter().enumerate().filter(|(_,v)|v.search_key.contains(q.trim())).map(move |(vi,_)|(pi,vi))).collect()};
            }
            if !self.query.trim().is_empty(){ui.small(format!("{} matching catalogue entries",self.hits.len()+self.anchor_hits.len()));
                egui::ScrollArea::vertical().id_salt("object-search").max_height(160.).show_rows(ui,20.,self.hits.len()+self.anchor_hits.len(),|ui,range|{
                    for row in range {if row<self.hits.len(){let i=self.hits[row];let o=&d.objects[i];if ui.selectable_label(self.selected==Some(i),format!("{} · {}",o.name,o.kind)).clicked(){focus=Some(self.focus_object(i));}}else{let (pi,vi)=self.anchor_hits[row-self.hits.len()];let p=&d.patterns[pi];let v=&p.vertices[vi];if ui.selectable_label(self.selected_anchor==Some((pi,vi)),format!("{} · {} star",v.name,p.name)).clicked(){focus=self.focus_anchor(pi,vi);}}}
                });
            }
        });
        focus
    }
    pub fn sync_base_sky_anchors(&mut self, catalogue: &starmaps_app::Catalogue, scene: &[usize]) {
        self.base_sky_anchors.clear();
        let Some(data) = &self.data else {
            return;
        };
        let threshold = (2_f64 / 60.).to_radians().cos();
        let mut visited = std::collections::HashSet::new();
        for p in &data.patterns {
            for v in &p.vertices {
                if !visited.insert(&v.source_id) {
                    continue;
                }
                let dir = v.direction();
                if scene
                    .iter()
                    .any(|i| starmaps_core::dot(catalogue.stars[*i].direction, dir) > threshold)
                {
                    self.base_sky_anchors.insert(v.source_id.clone());
                }
            }
        }
    }
    pub fn draw(
        &mut self,
        painter: &egui::Painter,
        rect: Rect,
        sky: bool,
        camera: &Camera,
        fov: f64,
        project: impl Fn([f64; 3]) -> Option<[f64; 2]>,
        click: Option<Pos2>,
    ) -> bool {
        self.photos.poll(painter.ctx());
        self.poll();
        self.checks.clear();
        self.anchor_checks.clear();
        self.edges_drawn = 0;
        self.inset_edges = 0;
        self.visible = [0; 3];
        self.selected_visible = false;
        let Some(d) = self.data.clone() else {
            return false;
        };
        let mut picked = None;
        let mut anchor_pick = None;
        let mut best = 81_f32;
        let point = |xy: [f64; 2]| rect.min + Vec2::new(xy[0] as f32, xy[1] as f32);
        let selected_pgc = self
            .selected
            .and_then(|i| d.objects.get(i))
            .filter(|o| o.kind == "galaxy")
            .and_then(crate::galaxy_images_ui::Candidate::from_object).map(|c|c.pgc);
        let mut photo_ids = if self.galaxies {
            self.photos.draw(
                painter,
                rect,
                sky,
                camera,
                &self.photo_candidates,
                &self.represented_galaxies,
                &project,
                selected_pgc,
            )
        } else {
            self.photos.pause_geometry(painter.ctx());
            Default::default()
        };
        let linked = self.photo_candidates.iter().filter(|c|photo_ids.contains(&c.pgc))
            .filter_map(|c|c.native_pgc).collect::<Vec<_>>();
        photo_ids.extend(linked);
        if let Some(pgc)=click.and_then(|p|self.photos.pick(p)) {
            picked=d.objects.iter().position(|o|crate::galaxy_images_ui::Candidate::from_object(o).is_some_and(|c|c.pgc==pgc));
            best=0.;
            if self.photos.all_images {self.image_requested=Some(pgc);}
        }
        self.suppressed_galaxy_dots = 0;
        // One mesh for all ordinary markers; no per-galaxy model generation.
        let mut mesh = egui::Mesh::default();
        for (i, o) in d.objects.iter().enumerate() {
            if !self.enabled(o) {
                continue;
            }
            let Some(xy) = (if sky {
                Some(o.direction())
            } else {
                o.position()
            })
            .and_then(&project) else {
                continue;
            };
            let p = point(xy);
            if !rect.shrink(2.).contains(p) {
                continue;
            }
            let (layer, color, r) = match o.kind.as_str() {
                "exoplanet" => (0, Color32::from_rgb(70, 210, 190), 2.),
                "galaxy" => (1, Color32::from_rgba_unmultiplied(235, 163, 91, 115), 1.2),
                "cepheid" => (2, Color32::from_rgb(238, 114, 191), 2.5),
                "cluster" => (2, Color32::from_rgb(110, 159, 251), 2.5),
                "maser" => (2, Color32::from_rgb(245, 215, 83), 2.5),
                "starhorse" => (2, Color32::from_rgb(142, 210, 145), 2.),
                "red-clump" => (2, Color32::from_rgb(227, 139, 94), 2.),
                _ => (2, Color32::from_rgb(188, 143, 226), 2.),
            };
            let replaced = crate::galaxy_images_ui::Candidate::from_object(o).is_some_and(|c| {
                photo_ids.contains(&c.pgc) || c.native_pgc.is_some_and(|p| self.represented_galaxies.contains(&p))
            });
            if replaced {
                self.suppressed_galaxy_dots += 1;
            } else {
                if o.kind == "galaxy" && !self.photos.show_markers && self.selected != Some(i) {
                    continue;
                }
                self.visible[layer] += 1;
            }
            if !sky && (self.intervals || self.selected == Some(i)) {
                if let (Some(lo), Some(hi)) = (o.lower_pc, o.upper_pc) {
                    if let (Some(a), Some(b)) = (
                        project(o.direction().map(|v| v * lo)),
                        project(o.direction().map(|v| v * hi)),
                    ) {
                        painter.line_segment(
                            [point(a), point(b)],
                            Stroke::new(0.7, Color32::from_gray(110)),
                        );
                    }
                }
            }
            if !replaced {
                if o.kind == "galaxy" {
                    // A hollow locator glyph, distinct from measured galaxy light.
                    let radius = (2.5 * self.marker_scale).max(1.5);
                    let start = mesh.vertices.len() as u32;
                    for scale in [1., 0.45] {
                        for offset in [Vec2::new(0.,-radius),Vec2::new(radius,0.),Vec2::new(0.,radius),Vec2::new(-radius,0.)] {
                            mesh.colored_vertex(p + offset * scale, Color32::from_rgba_unmultiplied(115,190,215,145));
                        }
                    }
                    for k in 0..4_u32 {
                        let next=(k+1)%4;
                        mesh.indices.extend([start+k,start+next,start+4+k,start+next,start+4+next,start+4+k]);
                    }
                } else {
                    mesh.add_colored_rect(Rect::from_center_size(p, Vec2::splat(r * self.marker_scale * 2.)), color);
                }
            }
            if self.selected == Some(i) {
                self.selected_visible = true;
                painter.circle_stroke(p, 7., Stroke::new(1.3, Color32::WHITE));
                painter.text(
                    p + Vec2::new(10., -9.),
                    egui::Align2::LEFT_BOTTOM,
                    &o.name,
                    egui::FontId::proportional(12.),
                    color,
                );
            }
            if self.checks.len() < 64 {
                self.checks.push(json!({"catalogue":o.catalogue_id,"id":o.source_id,"kind":o.kind,"logical_xy":[p.x,p.y],"duplicate_dot_suppressed":replaced}));
            }
            if let Some(c) = click {
                let distance = p.distance_sq(c);
                if distance < best {
                    best = distance;
                    picked = Some(i);
                }
            }
        }
        painter.add(egui::Shape::mesh(mesh));
        if self.galaxies {
            painter.text(rect.right_top()+Vec2::new(-8.,8.),egui::Align2::RIGHT_TOP,
                if self.photos.show_markers {"◇ Catalogue galaxy centre · photograph/model where available"}
                else {"Images & models · catalogue-only markers hidden"},
                egui::FontId::proportional(11.),Color32::from_rgb(150,195,210));
        }
        let mut background_lines = Vec::new();
        if self.patterns {
            let mut edges_seen = std::collections::HashSet::new();
            let mut anchors_seen = std::collections::HashSet::new();
            for (pi, p) in d.patterns.iter().enumerate().filter(|(_, p)| {
                if sky {
                    self.selected_patterns.contains(&p.id)
                } else {
                    p.id == self.active_pattern
                }
            }) {
                let include_uncertain = self.uncertain_patterns;
                let mut draw_graph = |canvas: Rect,
                                      angular: bool,
                                      projection: &dyn Fn([f64; 3]) -> Option<[f64; 2]>|
                 -> usize {
                    let clip = painter.with_clip_rect(canvas);
                    let xy = |v: &Object| {
                        (if angular {
                            Some(v.direction())
                        } else {
                            v.pattern_position(include_uncertain)
                        })
                        .and_then(projection)
                        .map(|p| canvas.min + Vec2::new(p[0] as f32, p[1] as f32))
                    };
                    let mut count = 0;
                    for [aid, bid] in &p.edges {
                        if sky && angular && canvas == rect {
                            let pair = if aid < bid {
                                (aid.clone(), bid.clone())
                            } else {
                                (bid.clone(), aid.clone())
                            };
                            if !edges_seen.insert(pair) {
                                continue;
                            }
                        }
                        let a = p.vertices.iter().find(|v| v.source_id == *aid).unwrap();
                        let b = p.vertices.iter().find(|v| v.source_id == *bid).unwrap();
                        if angular {
                            // Sample the angular arc so a horizon/near-plane crossing
                            // never connects two unrelated visible screen fragments.
                            let da = a.direction();
                            let db = b.direction();
                            let first = xy(a);
                            let last = xy(b);
                            let gap = if sky && canvas == rect {
                                6_f32.min(
                                    first
                                        .zip(last)
                                        .map(|(a, b)| a.distance(b) * 0.15)
                                        .unwrap_or(6.),
                                )
                            } else {
                                0.
                            };
                            let mut previous: Option<Pos2> = None;
                            let mut drawn = false;
                            for step in 0..=16 {
                                let t = step as f64 / 16.;
                                let v =
                                    starmaps_app::earth_sky::normalized(std::array::from_fn(|i| {
                                        da[i] * (1. - t) + db[i] * t
                                    }));
                                let current = projection(v)
                                    .map(|q| canvas.min + Vec2::new(q[0] as f32, q[1] as f32));
                                if let (Some(mut aa), Some(mut bb)) = (previous, current) {
                                    let mut valid = true;
                                    if let Some(first) = first {
                                        if bb.distance(first) < gap {
                                            valid = false;
                                        } else if aa.distance(first) < gap {
                                            aa = first + (bb - first).normalized() * gap;
                                        }
                                    }
                                    if let Some(last) = last {
                                        if aa.distance(last) < gap {
                                            valid = false;
                                        } else if bb.distance(last) < gap {
                                            bb = last + (aa - last).normalized() * gap;
                                        }
                                    }
                                    if valid
                                        && canvas.intersects(Rect::from_two_pos(aa, bb).expand(1.))
                                    {
                                        let line = egui::Shape::line_segment(
                                            [aa, bb],
                                            Stroke::new(
                                                0.9,
                                                Color32::from_rgba_unmultiplied(103, 173, 237, 155),
                                            ),
                                        );
                                        if sky && canvas == rect {
                                            background_lines.push(line);
                                        } else {
                                            clip.add(line);
                                        }
                                        drawn = true;
                                    }
                                }
                                previous = current;
                            }
                            if drawn {
                                count += 1;
                            }
                        } else if let (Some(aa), Some(bb)) = (xy(a), xy(b)) {
                            if canvas.intersects(Rect::from_two_pos(aa, bb).expand(1.)) {
                                if a.distance_pc.is_none() || b.distance_pc.is_none() {
                                    clip.extend(egui::Shape::dashed_line(
                                        &[aa, bb],
                                        Stroke::new(1.5, Color32::from_rgb(240, 178, 87)),
                                        6.,
                                        4.,
                                    ));
                                } else {
                                    clip.line_segment(
                                        [aa, bb],
                                        Stroke::new(1.5, Color32::from_rgb(103, 173, 237)),
                                    );
                                }
                                count += 1;
                            }
                        }
                    }
                    for v in &p.vertices {
                        if let Some(a) = xy(v) {
                            if canvas.contains(a) {
                                // Existing catalogue glyphs remain untouched. Only missing
                                // anchors are supplemented, using native spectral/B-V RGB.
                                if !(sky
                                    && canvas == rect
                                    && self.base_sky_anchors.contains(&v.source_id))
                                {
                                    let rgb = v.rgb.unwrap_or([202, 215, 255]);
                                    clip.circle_filled(
                                        a,
                                        2.7,
                                        Color32::from_rgb(rgb[0], rgb[1], rgb[2]),
                                    );
                                }
                                if !angular && v.distance_pc.is_none() {
                                    clip.circle_stroke(
                                        a,
                                        4.5,
                                        Stroke::new(1., Color32::from_rgb(240, 178, 87)),
                                    );
                                }
                                if !angular
                                    || (canvas.width() > 400. && self.selected_patterns.len() <= 1)
                                {
                                    clip.text(
                                        a + Vec2::new(6., -6.),
                                        egui::Align2::LEFT_BOTTOM,
                                        &v.name,
                                        egui::FontId::proportional(10.),
                                        Color32::LIGHT_GRAY,
                                    );
                                }
                            }
                        }
                    }
                    count
                };
                let projected = p
                    .vertices
                    .iter()
                    .filter_map(|v| v.pattern_position(include_uncertain).and_then(&project))
                    .collect::<Vec<_>>();
                let span = (0..2)
                    .map(|k| {
                        projected
                            .iter()
                            .map(|p| p[k])
                            .fold(f64::NEG_INFINITY, f64::max)
                            - projected.iter().map(|p| p[k]).fold(f64::INFINITY, f64::min)
                    })
                    .fold(0_f64, f64::max);
                if sky || span >= 32. {
                    self.edges_drawn += draw_graph(rect, sky, &project);
                    if sky && self.pattern_names {
                        if let Some(xy) = project(
                            starmaps_core::icrs_direction(
                                Some(p.centre_ra_deg),
                                Some(p.centre_dec_deg),
                            )
                            .unwrap(),
                        ) {
                            let pos = point(xy);
                            if rect.shrink(8.).contains(pos) {
                                painter.text(
                                    pos + Vec2::new(8., 8.),
                                    egui::Align2::LEFT_TOP,
                                    &p.name,
                                    egui::FontId::proportional(12.),
                                    Color32::from_rgb(112, 164, 203),
                                );
                            }
                        }
                    }
                    for (vi, v) in p.vertices.iter().enumerate() {
                        let vector = if sky {
                            Some(v.direction())
                        } else {
                            v.pattern_position(include_uncertain)
                        };
                        if let Some(xy) = vector.and_then(&project) {
                            let pos = point(xy);
                            if rect.contains(pos) {
                                if anchors_seen.insert(v.source_id.clone()) {
                                    self.anchor_checks.push(json!({"id":v.source_id,"name":v.name,"rgb":v.rgb,"catalogue_glyph_kept":self.base_sky_anchors.contains(&v.source_id),"uncertain_distance":v.distance_pc.is_none()&&v.pattern_estimate_pc.is_some(),"logical_xy":[pos.x,pos.y]}));
                                }
                                if self.selected_anchor == Some((pi, vi)) {
                                    self.selected_visible = true;
                                    painter.circle_stroke(
                                        pos,
                                        8.,
                                        Stroke::new(1.2, Color32::WHITE),
                                    );
                                }
                                if let Some(click) = click {
                                    let delta = pos.distance_sq(click);
                                    if delta < best {
                                        best = delta;
                                        anchor_pick = Some((pi, vi));
                                    }
                                }
                                if !sky
                                    && (self.intervals || self.selected_anchor == Some((pi, vi)))
                                {
                                    let bounds = if v.distance_pc.is_some() {
                                        (v.lower_pc, v.upper_pc)
                                    } else {
                                        (v.pattern_estimate_lower_pc, v.pattern_estimate_upper_pc)
                                    };
                                    if let (Some(lo), Some(hi)) = bounds {
                                        if let (Some(a), Some(b)) = (
                                            project(v.direction().map(|x| x * lo)),
                                            project(v.direction().map(|x| x * hi)),
                                        ) {
                                            painter.line_segment(
                                                [point(a), point(b)],
                                                Stroke::new(0.7, Color32::from_rgb(180, 135, 75)),
                                            );
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
                if !sky {
                    let inset = Rect::from_min_size(
                        rect.right_top() + Vec2::new(-270., 10.),
                        Vec2::new(260., 215.),
                    );
                    if rect.contains_rect(inset) {
                        painter.rect_filled(inset, 4., Color32::from_rgb(12, 21, 30));
                        painter.text(
                            inset.min + Vec2::new(8., 8.),
                            egui::Align2::LEFT_TOP,
                            format!("{} · Earth sky", p.name),
                            egui::FontId::proportional(12.),
                            Color32::LIGHT_BLUE,
                        );
                        let inner = inset.shrink2(Vec2::new(10., 28.));
                        let cam = Camera::north_up(p.centre_ra_deg, p.centre_dec_deg);
                        let size = [inner.width() as f64, inner.height() as f64];
                        let fov = figure_fov(p, size);
                        self.inset_edges = draw_graph(inner, true, &|v| cam.sky(v, size, fov));
                        painter.text(
                            inset.left_bottom() + Vec2::new(8., -6.),
                            egui::Align2::LEFT_BOTTOM,
                            "Angular reference · no inferred distances",
                            egui::FontId::proportional(10.),
                            Color32::GRAY,
                        );
                    }
                }
            }
        }
        if sky {
            if let Some(slot) = self.constellation_backdrop.take() {
                painter.set(slot, egui::Shape::Vec(background_lines));
            } else {
                painter.extend(background_lines);
            }
        }
        let _ = (camera, fov);
        if let Some(anchor) = anchor_pick {
            self.selected = None;
            self.selected_anchor = Some(anchor);
            true
        } else if let Some(i) = picked {
            self.selected_anchor = None;
            self.selected = Some(i);
            true
        } else {
            false
        }
    }
    pub fn inspector(&mut self, ctx: &egui::Context) {
        let Some(d) = self.data.clone() else {
            return;
        };
        let Some(o) = self.selected.map(|i| &d.objects[i]).or_else(|| {
            self.selected_anchor
                .map(|(pi, vi)| &d.patterns[pi].vertices[vi])
        }) else {
            return;
        };
        let mut open = true;
        let pc = |v: Option<f64>| v.map(|d| format!("{d:.1}")).unwrap_or("unknown".into());
        egui::Window::new("Catalogue object").id(egui::Id::new("sky-object-inspector")).open(&mut open).default_width(420.).show(ctx,|ui|{
            egui::ScrollArea::vertical().max_height(580.).show(ui,|ui|{
                ui.heading(&o.name);ui.label(format!("{} · {}:{}",o.kind,o.catalogue_id,o.source_id));
                ui.small(o.aliases.join(" · "));ui.label(format!("ICRS RA {:.6}° · Dec {:.6}°",o.ra_deg,o.dec_deg));
                ui.label(o.distance_pc.map(|d|if o.kind=="galaxy"{format!("{:.5} Mpc · {}",d/1e6,o.distance_method)}else{format!("{:.3} pc · {}",d,o.distance_method)}).or_else(||o.pattern_estimate_pc.map(|d|format!("Uncertain Hipparcos display estimate: {d:.1} pc"))).unwrap_or("Distance unknown · sky-only".into()));
                if o.pattern_estimate_pc.is_some(){ui.colored_label(Color32::from_rgb(240,178,87),"Lower-precision inverse parallax; not part of the reviewed 3D star set.");ui.small(format!("Formal-error transformed endpoints: {}–{} pc. Not a posterior interval.",pc(o.pattern_estimate_lower_pc),pc(o.pattern_estimate_upper_pc)));}
                if o.lower_pc.is_some()||o.upper_pc.is_some(){ui.small(format!("Native distance endpoints: {}–{} pc",pc(o.lower_pc),pc(o.upper_pc)));}
                if !o.epoch.is_empty(){ui.small(format!("{} · {}",o.frame,o.epoch));}
                for line in &o.summary{ui.label(line);}
                if o.kind=="exoplanet" {ui.small("Marker is at the host system, not a resolved planetary orbit. Co-located planets remain separate searchable records.");}
                if o.kind=="exoplanet" {if let Some(host)=o.measurements["hostname"].as_str(){ui.collapsing("Planets at this host",|ui|{for (j,other) in d.objects.iter().enumerate().filter(|(_,r)|r.kind=="exoplanet"&&r.measurements["hostname"].as_str()==Some(host)){if ui.selectable_label(self.selected==Some(j),&other.name).clicked(){self.selected=Some(j);}}});}}
                if o.kind=="galaxy"&&ui.button("Centre image / catalogue object").clicked(){self.focus_requested=self.selected;}
                if o.kind=="galaxy"&&ui.button("Open prepared 3D model if available").clicked(){self.detail_pgc=Some(o.source_id.clone());}
                if o.kind=="galaxy"{if let Ok(pgc)=o.source_id.parse(){self.photos.inspect(ui,pgc);}}
                ui.collapsing("Retained display measurements",|ui|{ui.code(serde_json::to_string_pretty(&o.measurements).unwrap_or_default());});
                ui.collapsing("Original catalogue",|ui|{ui.label(&o.native_path);ui.small("All native columns remain available through the read-only catalogue registry.");});
            });
        });
        if !open {
            self.selected = None;
            self.selected_anchor = None;
        }
    }
    pub fn audit(&self) -> Value {
        json!({"galaxy_images":self.photos.audit(),"duplicate_galaxy_dots_suppressed":self.suppressed_galaxy_dots,"ready":self.ready(),"error":self.error,"enabled":{"patterns":self.patterns,"planets":self.planets,"galaxies":self.galaxies,"tracers":self.tracers},"tracer_population":self.population,"exploratory_profile":self.profile,"distance_endpoints":self.intervals,"selected_marker_on_screen":self.selected_visible,"selected_constellations":self.selected_patterns,"native_star_colours_preserved":true,"uncertain_pattern_distances":self.uncertain_patterns,"pattern_anchor_checks":self.anchor_checks,"selected_pattern_star":self.selected_anchor.and_then(|(pi,vi)|self.data.as_ref().map(|d|&d.patterns[pi].vertices[vi].source_id)),"pattern":self.active_pattern,"pattern_edges_on_screen":self.edges_drawn,"earth_reference_edges":self.inset_edges,"visible_planet_galaxy_tracers":self.visible,"glyph_checks":self.checks,"catalogues":self.data.as_ref().map(|d|d.audit()),"selected":self.selected.and_then(|i|self.data.as_ref().map(|d|&d.objects[i].source_id))})
    }
}

fn normalize_search(query: &str) -> String {
    let q = query.trim().to_lowercase();
    if q == "beatlegause" {
        "betelgeuse".into()
    } else {
        q
    }
}
fn figure_fov(p: &starmaps_app::sky_layers::Pattern, size: [f64; 2]) -> f64 {
    let c = Camera::north_up(p.centre_ra_deg, p.centre_dec_deg);
    let extent = size[0].max(size[1]);
    let slope = p
        .vertices
        .iter()
        .map(|v| {
            let [x, y, z] = c.rotate(v.direction());
            (x.abs() * extent / size[0] / z).max(y.abs() * extent / size[1] / z)
        })
        .fold(0_f64, f64::max);
    (2. * (slope * 1.15).atan()).to_degrees().clamp(20., 160.)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn construction_defers_shared_dataset_loading_until_the_view_needs_it() {
        let state = State::default();
        assert!(state.data.is_none());
        assert!(state.pending.is_none());
    }
    #[test]
    fn model_replacement_suppresses_only_its_dot_and_never_removes_catalogue_rows() {
        let mut s = ready_state();
        s.patterns = false;
        s.galaxies = true;
        s.photos.enabled = false;
        let native = s
            .data
            .as_ref()
            .unwrap()
            .objects
            .iter()
            .find(|o| o.catalogue_id == "hecate-v1.1" && o.source_id == "2557")
            .unwrap()
            .clone();
        let count = s.data.as_ref().unwrap().objects.len();
        let camera = Camera::north_up(native.ra_deg, native.dec_deg);
        let ctx = egui::Context::default();
        let draw = |s: &mut State| {
            let _ = ctx.run(Default::default(), |ctx| {
                let painter = ctx.layer_painter(egui::LayerId::background());
                let rect = Rect::from_min_size(Pos2::ZERO, Vec2::new(800., 600.));
                s.draw(
                    &painter,
                    rect,
                    true,
                    &camera,
                    1.,
                    |v| camera.sky(v, [800., 600.], 1.),
                    None,
                );
            });
        };
        draw(&mut s);
        let before = s.visible[1];
        assert_eq!(s.suppressed_galaxy_dots, 0);
        s.represented_galaxies.insert(2557);
        draw(&mut s);
        assert_eq!(s.suppressed_galaxy_dots, 1);
        assert_eq!(s.visible[1] + 1, before);
        assert_eq!(s.data.as_ref().unwrap().objects.len(), count);
        let after = s
            .data
            .as_ref()
            .unwrap()
            .objects
            .iter()
            .find(|o| o.catalogue_id == "hecate-v1.1" && o.source_id == "2557")
            .unwrap();
        assert_eq!(after.ra_deg, native.ra_deg);
        assert_eq!(after.distance_pc, native.distance_pc);
        s.represented_galaxies.clear();
        draw(&mut s);
        assert_eq!(s.visible[1], before);
        s.photos.show_markers = false;
        draw(&mut s);
        assert_eq!(s.visible[1], 0);
        assert_eq!(s.data.as_ref().unwrap().objects.len(), count);
        assert_eq!(s.suppressed_galaxy_dots, 0);
        s.photos.show_markers = true;
        draw(&mut s);
        assert_eq!(s.visible[1], before);
    }
    fn ready_state() -> State {
        let mut s = State::default();
        s.pending = None;
        s.data = Some(sky_layers::shared().unwrap());
        s
    }
    #[test]
    fn constellation_choices_survive_metadata_eviction_and_reload() {
        let mut state=ready_state();state.initialized=true;
        state.selected_patterns=["ori".to_owned(),"umi".to_owned()].into_iter().collect();
        let count=state.data.as_ref().unwrap().objects.len();
        state.selected=Some(0);let identity=state.data.as_ref().unwrap().objects[0].source_id.clone();
        state.release_metadata_cache();
        let deadline=std::time::Instant::now()+std::time::Duration::from_secs(5);
        while state.data.is_none(){state.poll();assert!(std::time::Instant::now()<deadline);std::thread::sleep(std::time::Duration::from_millis(5));}
        assert_eq!(state.data.as_ref().unwrap().objects.len(),count);
        assert_eq!(state.data.as_ref().unwrap().objects[state.selected.unwrap()].source_id,identity);
        assert_eq!(state.selected_patterns,["ori".to_owned(),"umi".to_owned()].into_iter().collect());
    }
    #[test]
    fn all_figures_fit_landscape_and_portrait_canvases() {
        let d = sky_layers::shared().unwrap();
        for p in &d.patterns {
            for size in [[1200., 700.], [500., 1000.]] {
                let camera = Camera::north_up(p.centre_ra_deg, p.centre_dec_deg);
                let fov = figure_fov(p, size);
                for v in &p.vertices {
                    let xy = camera.sky(v.direction(), size, fov).unwrap();
                    assert!(
                        xy[0] > 0. && xy[0] < size[0] && xy[1] > 0. && xy[1] < size[1],
                        "{} {} {:?}",
                        p.id,
                        v.source_id,
                        xy
                    );
                }
            }
        }
    }
    #[test]
    fn dipper_focus_frames_the_measured_stars_instead_of_the_entire_solar_volume() {
        let mut s = ready_state();
        let f = s.focus_pattern("big-dipper").unwrap();
        assert!(f.scale < 50.);
        assert!(starmaps_core::dot(f.target, f.target).sqrt() > 10.);
        let d = s.data.as_ref().unwrap();
        let p = d.patterns.iter().find(|p| p.id == "big-dipper").unwrap();
        let camera = Camera::north_up(f.ra, f.dec);
        let size = [1200., 700.];
        let points = p
            .vertices
            .iter()
            .map(|v| {
                camera
                    .external_about(v.position().unwrap(), f.target, size, f.scale)
                    .unwrap()
            })
            .collect::<Vec<_>>();
        let span = (0..2)
            .map(|k| {
                points
                    .iter()
                    .map(|p| p[k])
                    .fold(f64::NEG_INFINITY, f64::max)
                    - points.iter().map(|p| p[k]).fold(f64::INFINITY, f64::min)
            })
            .fold(0_f64, f64::max);
        assert!(span > 200.);
    }
    #[test]
    fn sky_only_planets_survive_draw_and_selection() {
        let mut s = ready_state();
        s.patterns = false;
        s.planets = true;
        let i = s
            .data
            .as_ref()
            .unwrap()
            .objects
            .iter()
            .position(|o| o.name == "Kepler-1984 b")
            .unwrap();
        let f = s.focus_object(i);
        assert!(f.sky_only);
        let ctx = egui::Context::default();
        let camera = Camera::north_up(f.ra, f.dec);
        let _ = ctx.run(Default::default(), |ctx| {
            let painter = ctx.layer_painter(egui::LayerId::background());
            let rect = Rect::from_min_size(Pos2::ZERO, Vec2::new(800., 600.));
            s.draw(
                &painter,
                rect,
                false,
                &camera,
                60.,
                |_| Some([400., 300.]),
                None,
            );
            assert_eq!(s.visible[0], 6460);
            s.draw(
                &painter,
                rect,
                true,
                &camera,
                60.,
                |_| Some([400., 300.]),
                None,
            );
            assert_eq!(s.visible[0], 6488);
        });
    }
    #[test]
    fn tracking_target_uses_the_selected_figure_or_the_exact_selected_star() {
        let mut state = ready_state();
        state.focus_pattern("ori").unwrap();
        let figure = state.tracking_target().unwrap();
        assert_eq!(figure.name, "Orion");
        assert_eq!(figure.kind, "constellation");
        let focus = state.focus_query("Betelgeuse").unwrap();
        let star = state.tracking_target().unwrap();
        assert_eq!(star.name, "Betelgeuse");
        assert_eq!(star.kind, "star");
        assert_eq!((star.ra_deg, star.dec_deg), (focus.ra, focus.dec));
        assert!((star.ra_deg - figure.ra_deg).abs() > 0.1);
        let i = state.data.as_ref().unwrap().objects.iter().position(|o|o.kind=="galaxy").unwrap();
        state.focus_object(i);
        assert!(state.tracking_target().is_none());
    }
    #[test]
    fn betelgeuse_search_and_picking_work_in_both_views_without_changing_reviewed_distances() {
        let mut s = ready_state();
        let f = s.focus_query("Beatlegause").unwrap();
        let (pi, vi) = s.selected_anchor.unwrap();
        assert_eq!(
            s.data.as_ref().unwrap().patterns[pi].vertices[vi].name,
            "Betelgeuse"
        );
        assert!(!f.sky_only);
        s.planets = false;
        s.galaxies = false;
        s.tracers = false;
        let ctx = egui::Context::default();
        let camera = Camera::north_up(f.ra, f.dec);
        let size = [1200., 700.];
        let _ = ctx.run(Default::default(), |ctx| {
            let painter = ctx.layer_painter(egui::LayerId::background());
            let rect = Rect::from_min_size(Pos2::ZERO, Vec2::new(1200., 700.));
            s.draw(
                &painter,
                rect,
                false,
                &camera,
                60.,
                |p| camera.external_about(p, f.target, size, f.scale),
                None,
            );
            assert!(
                s.anchor_checks
                    .iter()
                    .any(|r| r["name"] == "Betelgeuse" && r["uncertain_distance"] == true)
            );
            assert!(s.selected_visible);
            let fov = figure_fov(&s.data.as_ref().unwrap().patterns[pi], size);
            s.draw(
                &painter,
                rect,
                true,
                &camera,
                fov,
                |p| camera.sky(p, size, fov),
                None,
            );
            assert!(s.anchor_checks.iter().any(|r| r["name"] == "Betelgeuse"));
            s.uncertain_patterns = false;
            s.draw(
                &painter,
                rect,
                false,
                &camera,
                60.,
                |p| camera.external_about(p, f.target, size, f.scale),
                None,
            );
            assert!(!s.anchor_checks.iter().any(|r| r["name"] == "Betelgeuse"));
        });
    }
    #[test]
    fn search_selection_reveals_held_profiles_without_losing_native_records() {
        let mut s = ready_state();
        let i = s
            .data
            .as_ref()
            .unwrap()
            .objects
            .iter()
            .position(|o| !o.population.is_empty() && !o.quality_eligible)
            .unwrap();
        s.focus_object(i);
        assert!(!s.profile);
        assert!(s.enabled(&s.data.as_ref().unwrap().objects[i]));
    }
}

impl super::App {
    pub fn sky_tracking_target(&self) -> Option<crate::earth_sky_ui::TrackingTarget> {
        use crate::earth_sky_ui::TrackingTarget;
        if let Some(star) = self.selected.and_then(|i| self.loaded.get(&self.active)?.stars.get(i)) {
            let [x, y, z] = star.direction;
            return Some(TrackingTarget {name: if star.name.is_empty() {star.id.clone()} else {star.name.clone()},
                kind: "star".into(), id: format!("{}:{}", self.active, star.id),
                ra_deg: y.atan2(x).to_degrees().rem_euclid(360.), dec_deg: z.clamp(-1., 1.).asin().to_degrees()});
        }
        self.sky_layers.tracking_target()
    }
    pub fn apply_sky_focus(&mut self, f: Focus) {
        if self.active == "galaxy-preview" && f.scale > starmaps_app::galaxy_view::MAX_VIEW_SCALE_PC
        {
            self.request("legacy");
        }
        if f.sky_only {
            if self.active == "galaxy-preview" {
                self.request("legacy");
            }
            self.options.sky = true;
        }
        self.camera = Camera::north_up(f.ra, f.dec);
        if self.options.sky && !self.options.inertial_sky {
            self.earth.focus_icrs(f.ra, f.dec);
        }
        self.fov = f.fov;
        self.options.radius = f.scale;
        self.selected = None;
        if self.active == "galaxy-preview" {
            self.options.galaxy_focus_sun = true;
            self.galaxy_pan = f.target;
        } else {
            self.regular_pan = f.target;
        }
        self.dirty = true;
    }
}

//! Full native galaxy collections, filtered off-thread and rendered as GPU points.
use eframe::{
    egui::{self, Color32, Vec2},
    egui_wgpu, wgpu,
};
use serde_json::{Value, json};
use starmaps_app::extragalactic_catalogue::{self as catalogue, Data, Filter, Index, Selection};
use starmaps_core::Camera;
use std::{
    sync::{Arc, mpsc, atomic::{AtomicBool, Ordering}},
    time::{Duration, Instant},
};

type Loaded = mpsc::Receiver<anyhow::Result<Data>>;
type Selected = mpsc::Receiver<anyhow::Result<(String,Filter,Selection,Vec<crate::galaxy_images_ui::Candidate>)>>;
type Details = mpsc::Receiver<(Arc<Data>, anyhow::Result<()>)>;
type Inspected = mpsc::Receiver<(Arc<Data>, anyhow::Result<Option<usize>>)>;
struct PickJob {
    selection: Arc<Selection>,
    bytes: Arc<Vec<u8>>,
    view: catalogue::PickView,
}
type Picked = mpsc::Receiver<(Arc<Selection>, Option<usize>, f64)>;
pub struct State {
    pub active: bool,
    pub error: String,
    pub source: String,
    pub filter: Filter,
    pub format: wgpu::TextureFormat,
    index_path: std::path::PathBuf,
    index: Option<Index>,
    data: Option<Arc<Data>>,
    data_bytes: usize,
    last_loaded_source: String,
    resume_source_row: Option<u64>,
    pending: Option<Loaded>,
    selection_pending: Option<Selected>,
    load_cancel: Option<Arc<AtomicBool>>,
    load_source: String,
    selection_cancel: Option<Arc<AtomicBool>>,
    selection_filter: Option<Filter>,
    details_pending: Option<Details>,
    detail_wanted: Vec<usize>,
    inspect_pending: Option<Inspected>,
    query_edited: Instant,
    selection: Option<Arc<Selection>>,
    gpu_bytes: Arc<Vec<u8>>,
    applied: Option<Filter>,
    token: u64,
    last_probe: Instant,
    load_generation: String,
    retry_after: Instant,
    camera: Camera,
    target: [f64; 3],
    scale: f64,
    fov: f64,
    point_size: f32,
    fast_points: bool,
    density: bool,
    pick_pending: Option<Picked>,
    pick_queued: Option<PickJob>,
    last_pick_ms: f64,
    opacity: f32,
    selected: Option<usize>,
    query: String,
    fit_pending: bool,
    refreshes: usize,
    pub plot_rect: [f32; 4],
    checks: Vec<Value>,
    native_inspect: Option<String>,
    photos: crate::galaxy_images_ui::State,
    photo_candidates: Vec<crate::galaxy_images_ui::Candidate>,
    base_gpu_bytes: Arc<Vec<u8>>,
    hidden_photo_ids: std::collections::HashSet<u64>,
    image_browser: bool,
    image_page: usize,
    browser_items: Vec<u64>,
    browser_total: usize,
    photo_rows: std::collections::HashMap<u64, usize>,
}
impl State {
    pub fn new(format: wgpu::TextureFormat, view: &str) -> Self {
        Self {
            active: true,
            error: String::new(),
            source: "ned".into(),
            filter: Filter {
                sky: view == "sky",
                ..Filter::default()
            },
            format,
            index_path: catalogue::default_index(),
            index: None,
            data: None,
            data_bytes: 0, last_loaded_source:String::new(), resume_source_row:None,
            pending: None,
            selection_pending: None,
            load_cancel: None, load_source: String::new(), selection_cancel: None, selection_filter: None,
            details_pending: None, detail_wanted: vec![], inspect_pending: None,
            query_edited: Instant::now()-Duration::from_secs(30),
            selection: None,
            gpu_bytes: Arc::new(Vec::new()),
            applied: None,
            token: 0,
            last_probe: Instant::now() - Duration::from_secs(10),
            load_generation: String::new(),
            retry_after: Instant::now(),
            camera: Camera::north_up(170., 35.),
            target: [0.; 3],
            scale: 1000.,
            fov: 60.,
            point_size: 0.65,
            fast_points: false,
            density: false,
            pick_pending: None,
            pick_queued: None,
            last_pick_ms: 0.,
            opacity: 0.5,
            selected: None,
            query: String::new(),
            fit_pending: true,
            refreshes: 0,
            plot_rect: [0.; 4],
            checks: Vec::new(),
            native_inspect: None,
            photos: Default::default(),
            photo_candidates: vec![],
            base_gpu_bytes: Arc::new(vec![]),
            hidden_photo_ids: Default::default(),
            image_browser: view == "images",
            image_page: 0,
            browser_items: vec![],
            browser_total: 0,
            photo_rows: Default::default(),
        }
    }
    pub fn ready(&self) -> bool {
        self.data.is_some()
            && (!matches!(self.source.as_str(),"hecate"|"sga") || self.photos.ready())
            && self.selection.is_some()
            && self.pending.is_none()
            && self.selection_pending.is_none()
            && self.applied.as_ref() == Some(&self.filter)
            && self.details_pending.is_none() && self.inspect_pending.is_none() && self.native_inspect.is_none()
    }
    pub fn cached_bytes(&self)->usize {self.data_bytes+self.gpu_bytes.capacity()+self.gpu_bytes.len()+self.selection.as_ref().map_or(0,|s|s.indices.capacity()*4)}
    pub fn image_cache_bytes(&self)->usize {self.photos.cached_bytes()}
    pub fn image_gpu_active(&self)->bool {self.photos.uses_gpu_cache()}
    pub fn release_image_cache(&mut self){self.photos.release_cache();}
    pub fn release_cache(&mut self) {
        self.resume_source_row=self.selected.and_then(|i|self.data.as_ref().and_then(|d|d.hot(i).map(|r|r.source_row)));
        self.cancel_work();let data=self.data.take();if data.is_some(){std::thread::spawn(move||drop(data));}self.data_bytes=0;self.selected=None;self.selection=None;
        self.gpu_bytes=Arc::new(vec![]);self.base_gpu_bytes=Arc::new(vec![]);self.applied=None;
        self.photo_candidates=Vec::new();self.photo_rows=Default::default();self.hidden_photo_ids.clear();
        self.pick_pending=None;self.pick_queued=None;
    }
    pub fn inspect_on_load(&mut self, query: String) {
        self.native_inspect = Some(query);
    }
    pub fn images_open(&self) -> bool { self.image_browser }
    pub fn open_catalogues(&mut self) { self.active = true; self.image_browser = false; }
    pub fn open_images(&mut self) {
        self.active = true;
        self.source = "hecate".into();
        self.image_browser = true;
        self.image_page = 0;
        self.query.clear();
        self.filter = Filter::default();
        self.selected = None;
    }
    fn queue_pick(&mut self, job: PickJob) {
        if self.pick_pending.is_some() { self.pick_queued = Some(job); return; }
        let (send, receive) = mpsc::channel();
        std::thread::spawn(move || {
            let start = Instant::now();
            let picked = catalogue::pick_uploaded(&job.bytes, &job.selection.indices, &job.view);
            let _ = send.send((job.selection, picked, start.elapsed().as_secs_f64()*1000.));
        });
        self.pick_pending = Some(receive);
    }
    pub fn cancel_work(&mut self) {
        if let Some(cancel)=self.load_cancel.take(){cancel.store(true,Ordering::Relaxed);}
        if let Some(cancel)=self.selection_cancel.take(){cancel.store(true,Ordering::Relaxed);}
        self.pending=None;self.selection_pending=None;self.selection_filter=None;
        self.inspect_pending=None;self.details_pending=None;self.detail_wanted.clear();
        self.load_generation.clear();self.retry_after=Instant::now();
    }
    fn detail(&mut self,i:usize)->Option<catalogue::Row> {
        let data=self.data.as_ref()?;
        let row=data.cached_row(i);
        if row.is_none() && !self.detail_wanted.contains(&i){self.detail_wanted.push(i);}
        row
    }
    fn request_details(&mut self) {
        if self.details_pending.is_some() || self.detail_wanted.is_empty(){return;}
        let Some(data)=self.data.clone()else{return;};
        let wanted=std::mem::take(&mut self.detail_wanted).into_iter().filter(|&i|data.cached_row(i).is_none()).collect::<Vec<_>>();
        if wanted.is_empty(){return;}
        let(send,receive)=mpsc::channel();
        std::thread::spawn(move||{let result=(||->anyhow::Result<()>{for i in wanted {data.row(i)?;}Ok(())})();let _=send.send((data,result));});
        self.details_pending=Some(receive);
    }
    fn poll(&mut self) {
        if self.pending.is_some()&&self.load_source!=self.source {self.cancel_work();self.load_generation.clear();}
        if self.selection_pending.is_some()&&self.selection_filter.as_ref()!=Some(&self.filter){
            if let Some(c)=self.selection_cancel.take(){c.store(true,Ordering::Relaxed);}self.selection_pending=None;
        }
        if let Some((data,result))=self.details_pending.as_ref().and_then(|r|r.try_recv().ok()) {
            self.details_pending=None;
            if self.data.as_ref().is_some_and(|d|Arc::ptr_eq(d,&data)){if let Err(e)=result {self.error=format!("Galaxy details: {e:#}");}}
        }
        if let Some((data,result))=self.inspect_pending.as_ref().and_then(|r|r.try_recv().ok()) {
            self.inspect_pending=None;
            if self.data.as_ref().is_some_and(|d|Arc::ptr_eq(d,&data)){match result {
                Ok(Some(i))=>{self.selected=Some(i);self.centre_selected();},
                Ok(None)=>self.error="No matching native identifier in this catalogue".into(),
                Err(e)=>self.error=format!("Galaxy lookup: {e:#}"),
            }}
        }
        if let Some((selection, picked, ms)) = self.pick_pending.as_ref().and_then(|r|r.try_recv().ok()) {
            self.pick_pending = None;
            if let Some(job) = self.pick_queued.take() { self.queue_pick(job); }
            else if self.selection.as_ref().is_some_and(|s|Arc::ptr_eq(s, &selection))
                && self.applied.as_ref() == Some(&self.filter) {
                self.selected = picked;
                self.last_pick_ms = ms;
            }
        }
        if self.last_probe.elapsed() >= Duration::from_secs(5) {
            self.last_probe = Instant::now();
            match catalogue::index(&self.index_path) {
                Ok(index) => {
                    self.index = Some(index);
                }
                Err(e) => self.error = format!("{e:#}"),
            }
        }
        if let Some(result) = self.pending.as_ref().and_then(|r| r.try_recv().ok()) {
            self.pending = None;
            match result {
                Ok(data) => {
                    let changed_source = self.last_loaded_source!=data.source.source;
                    if data.source.source == self.source {
                        let old = self
                            .selected
                            .and_then(|i| self.data.as_ref().and_then(|d|d.hot(i).map(|r|r.source_row))).or(self.resume_source_row.take());
                        self.selected = if changed_source {
                            None
                        } else {
                            old.and_then(|n| data.find_source_row(n))
                        };
                        self.photo_rows = if matches!(data.source.source.as_str(), "hecate" | "sga") {
                            data.rows
                                .iter()
                                .enumerate()
                                .filter_map(|(i, r)| r.id.parse::<u64>().ok().map(|p| (p + if data.source.source=="sga" {1_u64<<62}else{0}, i)))
                                .collect()
                        } else {
                            Default::default()
                        };
                        if changed_source {
                            self.density = data.source.records >= 5_000_000;
                            self.fast_points = self.density;
                            if data.source.source=="sga" {self.filter.sky=true;}
                            if !matches!(data.source.source.as_str(), "hecate" | "sga") { self.photos.show_markers = true; }
                        }
                        self.pick_queued = None;
                        self.last_loaded_source=data.source.source.clone();
                        self.data_bytes=data.estimated_resident_bytes();self.data = Some(Arc::new(data));
                        self.applied = None;
                        self.selection = None;
                        self.gpu_bytes = Arc::new(Vec::new());
                        self.base_gpu_bytes = Arc::new(vec![]);
                        self.hidden_photo_ids.clear();
                        self.photo_candidates.clear();
                        self.token = self.token.wrapping_add(1);
                        if changed_source {
                            self.fit_pending = true;
                            self.target = [0.; 3];
                        } else {
                            self.refreshes += 1;
                        }
                        self.error.clear();
                    }
                }
                Err(e) => {
                    self.error = format!("Catalogue load: {e:#}");
                    self.retry_after = Instant::now() + Duration::from_secs(30);
                }
            }
        }
        if let Some(result) = self
            .selection_pending
            .as_ref()
            .and_then(|r| r.try_recv().ok())
        {
            self.selection_pending = None;
            self.selection_cancel = None;
            match result { Err(e)=>self.error=format!("Catalogue selection: {e:#}"),
            Ok((generation,filter,selection,candidates))=>{
            if self
                .data
                .as_ref()
                .is_some_and(|d| d.source.generation() == generation)
                && filter == self.filter
            {
                let Selection {
                    gpu_bytes,
                    indices,
                    matched,
                    held,
                    max_distance,
                } = selection;
                self.gpu_bytes = Arc::new(gpu_bytes);
                self.base_gpu_bytes = self.gpu_bytes.clone();
                self.hidden_photo_ids.clear();
                self.photo_candidates = candidates;
                self.image_page = 0;
                self.selection = Some(Arc::new(Selection {
                    gpu_bytes: Vec::new(),
                    indices,
                    matched,
                    held,
                    max_distance,
                }));
                self.token = self.token.wrapping_add(1);
                self.applied = Some(filter);
                if self.fit_pending {
                    self.scale = max_distance * 1.12;
                    self.target = [0.; 3];
                    self.fit_pending = false;
                }
            }
        }
            }}
        if self.pending.is_none() {
            if let Some(source) = self
                .index
                .as_ref()
                .and_then(|i| i.collections.iter().find(|c| c.source == self.source))
            {
                let generation = source.generation();
                if self.data.as_ref().is_none_or(|d| {
                    d.source.source != self.source || d.source.generation() != generation
                }) && (self.load_generation != generation || Instant::now() >= self.retry_after)
                {
                    let source = source.clone();
                    self.load_generation = generation;
                    self.retry_after = Instant::now() + Duration::from_secs(30);
                    let (send, receive) = mpsc::channel();
                    let cancel=Arc::new(AtomicBool::new(false));self.load_cancel=Some(cancel.clone());self.load_source=self.source.clone();
                    std::thread::spawn(move || {
                        let _ = send.send(catalogue::load_for_view(&source,&cancel));
                    });
                    self.pending = Some(receive);
                }
            }
        }
        if self.pending.is_none()
            && self.selection_pending.is_none()
            && self.applied.as_ref() != Some(&self.filter)
            && (self.filter.query.is_empty() || self.query_edited.elapsed()>=Duration::from_millis(250))
        {
            if let Some(data) = self.data.clone() {
                let filter = self.filter.clone();
                let (send, receive) = mpsc::channel();
                let cancel=Arc::new(AtomicBool::new(false));self.selection_cancel=Some(cancel.clone());self.selection_filter=Some(filter.clone());
                std::thread::spawn(move || {
                    let result = catalogue::select_for_view(&data, &filter,&cancel).map(|result|{
                        let candidates=crate::galaxy_images_ui::native_candidates(&data,&filter);
                        (data.source.generation(),filter,result,candidates)});
                    let _ = send.send(result);
                });
                self.selection_pending = Some(receive);
            }
        }
        if self.pending.is_none()&&self.selection.is_some()&&self.inspect_pending.is_none() {
            if let (Some(query),Some(data))=(self.native_inspect.take(),self.data.clone()) {
                let(send,receive)=mpsc::channel();
                std::thread::spawn(move||{let result=data.find_label(&query).and_then(|i|{if let Some(i)=i{data.row(i)?;}Ok(i)});let _=send.send((data,result));});
                self.inspect_pending=Some(receive);
            }
        }
    }
    fn centre_selected(&mut self) {
        if let Some(row) = self
            .selected
            .and_then(|i| self.data.as_ref().and_then(|d| d.cached_row(i)))
        {
            if self.filter.sky {
                self.camera = Camera::north_up(row.ra, row.dec);
                self.fov = self
                    .photo_candidates
                    .iter()
                    .find(|c| row.id.parse::<u64>().ok() == Some(c.pgc))
                    .filter(|c| c.semi_major_arcmin.is_finite() && c.semi_major_arcmin > 0.)
                    .map_or(8., |c| {
                        (c.semi_major_arcmin * 2. * 1.4 / 60. * 1.7).clamp(0.1, 100.)
                    });
            } else if let Some(position) = row.position() {
                self.target = position;
                self.scale = (row.distance * 0.02).clamp(0.001, 100.);
                if matches!(self.source.as_str(), "hecate" | "sga") {
                    self.camera = Camera::north_up(row.ra, row.dec);
                    if let Some(c) = self
                        .photo_candidates
                        .iter()
                        .find(|c| row.id.parse::<u64>().ok() == Some(c.pgc))
                    {
                        if c.semi_major_arcmin.is_finite() && c.semi_major_arcmin > 0. {
                            self.scale = row.distance
                                * (c.semi_major_arcmin * 2. * 1.4 / 60.)
                                    .max(0.01)
                                    .to_radians()
                                    .mul_add(0.5, 0.)
                                    .tan()
                                * 1.7;
                        }
                    }
                }
            }
        }
    }
    pub fn audit(&self) -> Value {
        let selection = self.selection.as_ref();
        json!({"view":if self.image_browser{"images"}else if self.filter.sky{"sky"}else{"map"},"browser_verified_matches":self.browser_total,"browser_page_pgcs":self.browser_items,"galaxy_images":self.photos.audit(),"point_markers_replaced_by_images":self.hidden_photo_ids.len(),"representation":"native_catalogue_centres_gpu","catalogue":self.data.as_ref().map(|d|&d.source.source),
            "source":self.data.as_ref().map(|d|&d.source),"source_records_loaded":self.data.as_ref().map_or(0,|d|d.len()),
            "metadata_matches":selection.map_or(0,|s|s.matched),"submitted_native_records":selection.map_or(0,|s|s.indices.len()),
            "held_from_projection":selection.map_or(0,|s|s.held),"kind_filter":self.filter.kind,"quality_filter":self.filter.quality,
            "sky":self.filter.sky,"query":self.filter.query,"no_spatial_thinning":true,"draw_budget":null,
            "radial_coordinate":catalogue::BASIS,"positions_are_comoving":false,"world_units":"Mpc",
            "target_mpc":self.target,"view_scale_mpc":self.scale,"camera_rows":self.camera.rows,"fov_deg":self.fov,
            "clip_shape":"rectangle","plot_rect":self.plot_rect,"glyph_checks":self.checks,
            "generation":self.data.as_ref().map(|d|d.source.generation()),"automatic_refreshes":self.refreshes,
            "memory":self.data.as_ref().map(|d|d.memory_audit()),"cpu_point_bytes":self.gpu_bytes.capacity(),"selected":self.selected.and_then(|i|self.data.as_ref().and_then(|d|d.cached_row(i).map(|r|json!({"native_id":r.id,"source_row":r.source_row,"ra_deg":r.ra,"dec_deg":r.dec,"distance_mpc":r.distance,"error_mpc":r.error,"flags":r.flags,"native_type":d.types[r.native_type as usize],"native_method":d.methods[r.native_method as usize]})))),
            "synthetic_galaxies":0,"photographic_collection_retained":true,"marker_mode":if self.density {"density_all_records"}else if self.fast_points {"one_pixel_all_records"}else{"circular_all_records"},"density_uses_every_eligible_record":true,"density_grid_max_axis":2048,"vertices_per_record":if self.density {0}else if self.fast_points {1}else{6},"pick_pending":self.pick_pending.is_some(),"last_pick_ms":self.last_pick_ms,"idle_repaint_ms":1000,"error":self.error})
    }
    /// Returns true only when the user explicitly opens the illustrated atlas.
    pub fn show(&mut self, ctx: &egui::Context) -> bool {
        if matches!(self.source.as_str(),"hecate"|"sga") {self.photos.poll(ctx);}
        self.poll();
        let mut illustrated = false;
        egui::SidePanel::left("complete-galaxy-controls").default_width(255.).width_range(235. ..=370.).show(ctx,|ui|{
            egui::ScrollArea::vertical().id_salt("complete-galaxy-sidebar").show(ui,|ui|{
            ui.heading("Galaxy catalogues");
            let before=self.source.clone();
            egui::ComboBox::from_id_salt("complete-galaxy-source").selected_text(self.index.as_ref().and_then(|i|i.collections.iter().find(|s|s.source==self.source)).map(|s|s.label.as_str()).unwrap_or("Loading catalogues…")).show_ui(ui,|ui|{
                if let Some(index)=&self.index{for source in &index.collections {ui.selectable_value(&mut self.source,source.source.clone(),format!("{} · {}",source.label,source.records));}}
            });
            if before!=self.source {self.selected=None;self.query.clear();self.filter.query.clear();self.load_generation.clear();self.image_browser=false;}
            if ui.button("Detailed models · Andromeda & 502 more").clicked(){illustrated=true;}
            if ui.button("Browse all downloaded galaxy images").clicked(){self.open_images();}
            ui.small("One catalogue at a time · overlaps stay separate.");
            ui.separator();
            ui.horizontal_wrapped(|ui|{
                if ui.selectable_label(!self.image_browser&&!self.filter.sky,"Distance map").clicked(){self.image_browser=false;self.filter.sky=false;}
                if ui.selectable_label(!self.image_browser&&self.filter.sky,"Sky").clicked(){self.image_browser=false;self.filter.sky=true;}
                if matches!(self.source.as_str(),"hecate"|"sga")&&ui.selectable_label(self.image_browser,"Images").clicked(){self.image_browser=true;}
            });
            if self.filter.sky{ui.small("Fixed observer · native J2000 directions");}
            if ui.add(egui::TextEdit::singleline(&mut self.query).hint_text("Name / native catalogue ID")).on_hover_text("Search native IDs, names and supplied aliases; source records remain in storage").changed(){self.filter.query=self.query.trim().to_ascii_lowercase();self.query_edited=Instant::now();}
            egui::ComboBox::from_id_salt("galaxy-native-kind").selected_text(["Galaxies (G / galaxy lenses)","Galaxies & galaxy systems","Quasars","All source object types"][self.filter.kind as usize]).show_ui(ui,|ui|{
                for(i,label)in ["Galaxies (G / galaxy lenses)","Galaxies & galaxy systems","Quasars","All source object types"].iter().enumerate(){ui.selectable_value(&mut self.filter.kind,i as u8,*label);}
            });
            egui::ComboBox::from_id_salt("galaxy-native-quality").selected_text(["All native distance estimates","Exclude unreliable redshift distances","Distance-based estimates","Reported relative error ≤30%"][self.filter.quality as usize]).show_ui(ui,|ui|{
                for(i,label)in ["All native distance estimates","Exclude unreliable redshift distances","Distance-based estimates","Reported relative error ≤30%"].iter().enumerate(){ui.selectable_value(&mut self.filter.quality,i as u8,*label);}
            });
            egui::CollapsingHeader::new("Quality & coordinate notes").show(ui,|ui|{
                ui.small("Reported error cuts are selections, not guarantees of accuracy. Unknown quality stays labelled. The redshift-quality filter retains independent distances even if their redshift is flagged.");
                ui.small(catalogue::BASIS);
                ui.small("Rows are catalogue measurements, not a count of distinct physical galaxies across catalogues. Unknown distances remain available in Sky.");
            });
            ui.horizontal(|ui|{
                if ui.button("Fit selected catalogue").clicked(){if let Some(s)=&self.selection{self.scale=s.max_distance*1.12;self.target=[0.;3];}self.selected=None;}
                if ui.button("Clear filters").clicked(){let sky=self.filter.sky;self.filter=Filter{sky,..Filter::default()};self.query.clear();}
            });
            if !self.filter.sky&&!self.image_browser{ui.add(egui::Slider::new(&mut self.scale,0.0001..=1e7).logarithmic(true).text("View scale Mpc"));}
            egui::CollapsingHeader::new("Appearance & method legend").show(ui,|ui|{
                ui.checkbox(&mut self.density,"Density overview · count every galaxy");
                if self.density {ui.small("Log brightness shows galaxies per screen pixel. No sampling; zoom or click to inspect.");}
                if !self.density {ui.checkbox(&mut self.fast_points,"Small markers · one pixel per galaxy");
                    if self.data.as_ref().is_some_and(|d|d.len()>=5_000_000){ui.small("Individual markers can be slow at the full-catalogue overview. Density mode counts all galaxies efficiently.");}}
                ui.add_enabled(!self.fast_points&&!self.density,egui::Slider::new(&mut self.point_size,0.3..=1.5).text("Marker radius px"));
                ui.add(egui::Slider::new(&mut self.opacity,0.1..=0.9).text("Marker opacity"));
                ui.small("Marker colour = distance method; not measured galaxy colour.");
                for(label,color)in [("Distance-based",Color32::LIGHT_BLUE),("Spectroscopic redshift",Color32::LIGHT_GREEN),("Photometric redshift",Color32::from_rgb(240,150,90)),("Other redshift / native method",Color32::from_rgb(174,145,201)),("Unspecified",Color32::GRAY)]{ui.colored_label(color,label);}
            });
            if matches!(self.source.as_str(),"hecate"|"sga")&&!self.image_browser{self.photos.controls(ui);}
            if self.pending.is_some()||self.selection_pending.is_some(){ui.horizontal(|ui|{ui.spinner();ui.label("Loading / filtering verified records…");});}
            if let Some(data)=&self.data{if data.is_lazy(){ui.small("Full catalogue index · native details loaded on demand");}}
            if self.pick_pending.is_some(){ui.horizontal(|ui|{ui.spinner();ui.small("Finding nearest galaxy…");});}
            if !self.error.is_empty(){ui.colored_label(Color32::LIGHT_RED,&self.error);}
            if let Some(index)=&self.index {if let Some(source)=index.collections.iter().find(|s|s.source==self.source){ui.small(format!("{} / {} native rows verified",source.records,source.target_records));}}
            ui.separator();
            if self.image_browser {ui.small("Verified photographs only. Other catalogue entries remain available in Distance map and Sky.");}
            if !self.image_browser {if let(Some(data),Some(selection))=(self.data.clone(),self.selection.clone()){
                ui.small(format!("{} eligible · {} held from this projection",selection.indices.len(),selection.held));
                let mut picked=None;
                egui::ScrollArea::vertical().id_salt("complete-galaxy-results").max_height(280.).show_rows(ui,22.,selection.indices.len().min(300),|ui,range|{
                    for j in range {let i=selection.indices[j]as usize;let label=self.detail(i).map(|r|r.label()).unwrap_or_else(||format!("Source record {} · loading details…",data.hot(i).unwrap().source_row));if ui.selectable_label(self.selected==Some(i),label).clicked(){picked=Some(i);}}
                });
                if selection.indices.len()>300 {ui.small("First 300 listed; every eligible centre is submitted to the GPU. Search or click the map to inspect.");}
                if let Some(i)=picked{self.selected=Some(i);}
            }}
            });
        });
        if let Some(i) = self.selected {
            if let Some(data) = self.data.clone() {
                if let Some(row) = self.detail(i) {
                egui::SidePanel::right("complete-galaxy-inspector").default_width(270.).resizable(true).show(ctx,|ui|{
                egui::ScrollArea::vertical().id_salt("complete-galaxy-inspector-scroll").show(ui,|ui|{
                ui.heading(row.label());ui.label(&data.source.label);ui.label(format!("Native type: {}",data.types[row.native_type as usize]));
                ui.label(format!("RA {:.9}° · Dec {:.9}°",row.ra,row.dec));
                if row.distance.is_finite(){ui.label(format!("Native distance: {:.6} Mpc",row.distance));}else{ui.label("Native distance unknown · sky only");}
                if row.flags&catalogue::ERROR!=0{ui.label(format!("Reported distance error: {:.6} Mpc",row.error));}else{ui.label("Usable reported distance error unknown");}
                if row.lower.is_finite()&&row.upper.is_finite(){ui.label(format!("Native 68% interval: {:.6}–{:.6} Mpc",row.lower,row.upper));}
                ui.label(format!("Native method / flag: {}",data.methods[row.native_method as usize]));
                ui.small(catalogue::METHODS[row.method as usize]);
                if row.redshift.is_finite(){ui.label(format!("Native redshift: {:.9}",row.redshift));}
                if row.redshift_error.is_finite(){ui.label(format!("Redshift error: {:.9}",row.redshift_error));}
                if row.flags&catalogue::UNRELIABLE!=0{ui.colored_label(Color32::YELLOW,"Source flags this redshift as unreliable");}
                if row.flags&catalogue::QUALITY_UNKNOWN!=0{ui.small("No adopted source reliability flag in this display; native measurements remain available.");}
                if row.flags&catalogue::UNRESOLVED!=0{ui.colored_label(Color32::YELLOW,"Source identity unresolved · held from distance map");}
                if ui.button("Centre this catalogue object").clicked(){self.centre_selected();}
                if ui.button("Close inspection").clicked(){self.selected=None;}
                if matches!(self.source.as_str(),"hecate"|"sga"){if let Ok(pgc)=row.id.parse(){self.photos.inspect(ui,pgc);}}
                ui.separator();ui.small("A point marks the supplied centre. No unmeasured galaxy shape, stars or distance is generated.");
                ui.small(catalogue::BASIS);ui.small(format!("Source record locator: {}",row.source_row));
                ui.hyperlink_to("Catalogue documentation",match data.source.source.as_str(){"ned"=>"https://ned.ipac.caltech.edu/NED::LVS/","glade"=>"https://glade.elte.hu/","sga"=>"https://www.legacysurvey.org/sga/sga2020/",_=>"https://hecate.ia.forth.gr/catalog.php"});
                egui::CollapsingHeader::new("Verified native source files").show(ui,|ui|{for p in &data.source.parts{ui.small(p.source_parquet.display().to_string());ui.small(format!("SHA256 {}",p.source_parquet_sha256));}});
                });
            });
                } else {egui::SidePanel::right("complete-galaxy-inspector").show(ctx,|ui|{ui.spinner();ui.label("Loading native galaxy details…");});}
            }
        }
        egui::TopBottomPanel::bottom("complete-galaxy-footer").show(ctx, |ui| {
            ui.horizontal_wrapped(|ui| {
                if let Some(data) = &self.data {
                    ui.label(format!(
                        "{} · {} native rows loaded",
                        data.source.label,
                        data.len()
                    ));
                }
                if self.image_browser {
                    ui.label(format!("{} verified image matches", self.browser_total));
                } else if let Some(s) = &self.selection {
                    ui.label(format!(
                        "{} eligible centres · {} held · no spatial thinning",
                        s.indices.len(),
                        s.held
                    ));
                }
                ui.small(if self.image_browser {
                    "Search or click a photograph · Next / Previous for all images"
                } else {
                    "Left-drag orbit · right/middle/Shift-drag pan · wheel zoom · click inspect"
                });
            });
        });
        if self.image_browser && matches!(self.source.as_str(), "hecate" | "sga") {
            self.photos.clear_frame();
            self.show_images(ctx);
            ctx.request_repaint_after(Duration::from_millis(100));
            return illustrated;
        }
        egui::CentralPanel::default().frame(egui::Frame::NONE.fill(Color32::from_rgb(6,10,16))).show(ctx,|ui|{
            ui.heading(if self.filter.sky{"Verified catalogue sky"}else{"Verified galaxy catalogue · native distance coordinates"});
            ui.colored_label(Color32::LIGHT_BLUE,if self.density {"Density of catalogue centres · every eligible galaxy counted · colour = distance method"}else if self.photos.show_markers{"Markers = catalogue centres; object type in inspector. Colour = distance method, not galaxy colour."}else{"Observed images · catalogue-only markers hidden (enable them in image controls)"});
            ui.small(if self.filter.sky{"Native angular directions · fixed observer"}else{catalogue::BASIS});
            let(response,painter)=ui.allocate_painter(ui.available_size(),egui::Sense::click_and_drag());
            let rect=response.rect;let size=[rect.width()as f64,rect.height()as f64];self.plot_rect=[rect.min.x,rect.min.y,rect.width(),rect.height()];
            if self.applied.as_ref().is_some_and(|f|f.sky!=self.filter.sky){painter.text(rect.center(),egui::Align2::CENTER_CENTER,"Updating catalogue projection…",egui::FontId::proportional(16.),Color32::LIGHT_GRAY);return;}
            let pan=response.dragged_by(egui::PointerButton::Secondary)||response.dragged_by(egui::PointerButton::Middle)||(response.dragged_by(egui::PointerButton::Primary)&&ctx.input(|i|i.modifiers.shift));
            if response.dragged(){ctx.request_repaint();let delta=ctx.input(|i|i.pointer.delta());
                if pan&&!self.filter.sky {let per=self.scale/(size[0].min(size[1])*0.44);for k in 0..3{self.target[k]-=per*(self.camera.rows[0][k]*delta.x as f64+self.camera.rows[1][k]*delta.y as f64);}}
                else{self.camera.turn(delta.x as f64*0.004,-delta.y as f64*0.004);}
            }
            if response.hovered(){let wheel=ctx.input(|i|i.raw_scroll_delta.y)as f64;
                if self.filter.sky{self.fov=(self.fov*(-wheel*0.002).exp()).clamp(0.1,100.);}else{self.scale=(self.scale*(-wheel*0.002).exp()).clamp(0.0001,1e7);}}
            if !ctx.wants_keyboard_input(){let (x,y,dt)=ctx.input(|i|((i.key_down(egui::Key::ArrowRight)as u8 as f64-i.key_down(egui::Key::ArrowLeft)as u8 as f64),(i.key_down(egui::Key::ArrowDown)as u8 as f64-i.key_down(egui::Key::ArrowUp)as u8 as f64),i.unstable_dt as f64));if x!=0.||y!=0.{ctx.request_repaint();self.camera.turn(x*dt.min(0.1),y*dt.min(0.1));}}
            let mut uniforms=Vec::with_capacity(24);for row in self.camera.rows{uniforms.extend(row.map(|v|v as f32));uniforms.push(0.);}
            uniforms.extend(self.target.map(|v|v as f32));uniforms.push(self.scale as f32);
            uniforms.extend([rect.width(),rect.height(),u8::from(self.filter.sky)as f32,self.fov.to_radians()as f32]);uniforms.extend([self.point_size,self.opacity,if self.fast_points {1.} else {0.},0.]);
            let points_placeholder=painter.add(egui::Shape::Noop);
            let view_camera=self.camera.clone();let view_target=self.target;let view_scale=self.scale;let view_sky=self.filter.sky;let view_fov=self.fov;
            let project=|v|catalogue::project(&view_camera,v,view_target,size,view_scale,view_sky,view_fov);
            let selected_pgc=self.selected.and_then(|i|self.data.as_ref().and_then(|d|d.cached_row(i).and_then(|r|r.id.parse::<u64>().ok().map(|p|p+if d.source.source=="sga" {1_u64<<62}else{0}))));
            let photo_ids=if matches!(self.source.as_str(),"hecate"|"sga") {self.photos.draw(&painter,rect,self.filter.sky,&view_camera,&self.photo_candidates,&Default::default(),&project,selected_pgc)}else{Default::default()};
            if photo_ids!=self.hidden_photo_ids {
                let mut bytes=(*self.base_gpu_bytes).clone();
                if let(Some(data),Some(selection))=(&self.data,&self.selection){for(j,&i)in selection.indices.iter().enumerate(){if data.rows[i as usize].id.parse::<u64>().ok().is_some_and(|p|photo_ids.contains(&p)){bytes[j*16+12..j*16+16].copy_from_slice(&(-1_f32).to_ne_bytes());}}}
                self.gpu_bytes=Arc::new(bytes);self.hidden_photo_ids=photo_ids;self.token=self.token.wrapping_add(1);
            }
            if self.photos.show_markers {painter.set(points_placeholder,egui_wgpu::Callback::new_paint_callback(rect,crate::extragalactic_gpu::Points{token:self.token,bytes:self.gpu_bytes.clone(),uniforms,format:self.format,fast_points:self.fast_points,density:self.density,prepare_async:None}));}
            self.checks.clear();
            if response.clicked(){if let(Some(click),Some(selection))=(response.interact_pointer_pos(),self.selection.clone()){
                if self.photos.show_markers {
                    self.queue_pick(PickJob {selection,bytes:self.base_gpu_bytes.clone(),view:catalogue::PickView {
                        camera:self.camera.clone(),target:self.target,size,scale:self.scale,sky:self.filter.sky,fov:self.fov,
                        click:[(click.x-rect.left())as f64,(click.y-rect.top())as f64]}});
                } else if let Some(data)=&self.data {
                    // With centre markers hidden, only the bounded visible photo set is pickable.
                    let mut best=100.;let mut picked=None;
                    for pgc in &self.hidden_photo_ids {if let Some(&i)=self.photo_rows.get(pgc){let row=&data.rows[i];
                        let world=if self.filter.sky {row.direction()}else{row.position()};
                        if let Some(xy)=world.and_then(&project){let p=rect.min+Vec2::new(xy[0]as f32,xy[1]as f32);
                            let d=p.distance_sq(click);if rect.contains(p)&&d<best {best=d;picked=Some(i);}}
                    }}self.selected=picked;
                }
            }}
            if let(Some(data),Some(s))=(&self.data,&self.selection){
                // Audit sample only: the GPU receives every eligible centre.
                for &index in s.indices.iter().step_by((s.indices.len()/64).max(1)).take(64){let r=data.hot(index as usize).unwrap();let v=if self.filter.sky{r.direction()}else{r.position()};
                    if let Some((v,xy))=v.and_then(|v|project(v).map(|p|(v,p))){self.checks.push(json!({"id":data.cached_row(index as usize).map(|r|r.id),"source_row":r.source_row,"native_distance_mpc":r.distance,"world":v,"local_xy":xy,"inside_rectangle":xy[0]>=0.&&xy[1]>=0.&&xy[0]<size[0]&&xy[1]<size[1]}));}
                }
                if let Some(row)=self.selected.and_then(|i|data.cached_row(i)){let v=if self.filter.sky{row.direction()}else{row.position()};if let Some(xy)=v.and_then(&project){let p=rect.min+Vec2::new(xy[0]as f32,xy[1]as f32);painter.circle_stroke(p,7.,egui::Stroke::new(1.2,Color32::WHITE));painter.text(p+Vec2::new(10.,-10.),egui::Align2::LEFT_BOTTOM,&row.id,egui::FontId::proportional(13.),Color32::WHITE);}}
            }
            if !self.filter.sky {if let Some(xy)=project([0.;3]){let p=rect.min+Vec2::new(xy[0]as f32,xy[1]as f32);if rect.contains(p){painter.circle_stroke(p,5.,egui::Stroke::new(1.,Color32::LIGHT_YELLOW));painter.text(p+Vec2::new(9.,8.),egui::Align2::LEFT_TOP,"Observer · Milky Way",egui::FontId::proportional(11.),Color32::LIGHT_YELLOW);}}}
        });
        self.request_details();
        ctx.request_repaint_after(Duration::from_millis(
            if self.pending.is_some() || self.selection_pending.is_some() || self.pick_pending.is_some() || self.details_pending.is_some() || self.inspect_pending.is_some() || self.applied.as_ref()!=Some(&self.filter) {
                30
            } else {
                1000
            },
        ));
        illustrated
    }
    fn show_images(&mut self, ctx: &egui::Context) {
        let data = self.data.clone().filter(|d| matches!(d.source.source.as_str(), "hecate" | "sga"));
        let mut available = self
            .photo_candidates
            .iter()
            .filter(|c| self.photos.available(c.pgc) && self.photo_rows.contains_key(&c.pgc))
            .collect::<Vec<_>>();
        available.sort_by(|a, b| {
            let size = |c: &&crate::galaxy_images_ui::Candidate| {
                if c.semi_major_arcmin.is_finite() {
                    c.semi_major_arcmin
                } else {
                    -1.
                }
            };
            size(b).total_cmp(&size(a)).then_with(|| a.pgc.cmp(&b.pgc))
        });
        self.browser_total = available.len();
        let pages = available.len().div_ceil(24).max(1);
        self.image_page = self.image_page.min(pages - 1);
        let mut chosen = None;
        egui::CentralPanel::default().frame(egui::Frame::NONE.fill(Color32::from_rgb(6,10,16))).show(ctx,|ui|{
            ui.heading("Downloaded galaxy photographs");
            ui.label(format!("{} verified observations match your filters · refreshed automatically",available.len()));
            ui.small("Click a photograph to approach its catalogue position. Original survey cutouts; foreground stars can remain. Depth is unknown.");
            ui.small("Largest supplied angular sizes first · all verified images remain accessible");
            ui.horizontal(|ui|{
                if ui.add_enabled(self.image_page>0,egui::Button::new("Previous 24")).clicked(){self.image_page-=1;}
                ui.label(format!("Page {} / {}",self.image_page+1,pages));
                if ui.add_enabled(self.image_page+1<pages,egui::Button::new("Next 24")).clicked(){self.image_page+=1;}
            });
            let page=available.iter().skip(self.image_page*24).take(24).map(|c|(*c).clone()).collect::<Vec<_>>();
            self.browser_items=page.iter().map(|c|c.pgc).collect();
            self.photos.request_thumbnails(&page);
            if page.is_empty(){ui.label("No verified photographs match yet. Clear filters or browse the detailed models; other catalogue records remain available in the distance map and sky.");}
            let cols=((ui.available_width()/180.).floor()as usize).max(1);
            let width=(ui.available_width()/cols as f32-14.).clamp(48.,200.);
            egui::ScrollArea::vertical().id_salt("downloaded-galaxy-photos").show(ui,|ui|{
                for group in page.chunks(cols){ui.horizontal_top(|ui|{for c in group{ui.vertical(|ui|{
                    ui.set_width(width);
                    let index=self.photo_rows[&c.pgc];
                    if self.photos.thumbnail(ui,c,width){chosen=Some(index);}
                    if let Some(data)=&data{ui.add(egui::Label::new(data.rows[index].label()).truncate());}
                    ui.small(c.distance.map_or(if self.source=="sga" {"No native SGA radial distance".into()}else{"Distance unknown · sky only".into()},|d|format!("{d:.4} Mpc")));
                });}});}
            });
            if !self.photos.error.is_empty(){ui.colored_label(Color32::LIGHT_RED,&self.photos.error);}
        });
        if let Some(i) = chosen {
            self.selected = Some(i);
            self.image_browser = false;
            self.photos.show_markers = false;
            if self.data.as_ref().unwrap().rows[i].position().is_none() {
                self.filter.sky = true;
            }
            self.centre_selected();
        }
    }
}

#[cfg(test)]
mod catalogue_refresh_tests {
    use super::*;

    #[test]
    #[ignore="Uses a bounded fixture copied from the local GLADE cache"]
    fn evicted_catalogue_restores_selection_filter_and_camera_on_reload() {
        use arrow_array::{UInt8Array, Array};
        let registry=catalogue::index(&catalogue::default_index()).unwrap();
        let mut source=registry.collections.into_iter().find(|s|s.source=="glade").unwrap();
        let original=source.parts[0].clone();
        let mut reader=arrow_ipc::reader::FileReader::try_new(std::fs::File::open(&original.path).unwrap(),None).unwrap();
        let batch=reader.next().unwrap().unwrap().slice(0,32);
        let temp=tempfile::Builder::new().prefix("eviction-test-").tempdir_in(starmaps_app::repository().join("datasets")).unwrap();
        let path=temp.path().join("fixture.arrow");
        let mut writer=arrow_ipc::writer::FileWriter::try_new(std::fs::File::create(&path).unwrap(),batch.schema().as_ref()).unwrap();
        writer.write(&batch).unwrap();writer.finish().unwrap();drop(writer);
        let bytes=std::fs::read(&path).unwrap();
        let kinds=batch.column_by_name("kind").unwrap().as_any().downcast_ref::<UInt8Array>().unwrap();
        source.galaxy_records=(0..32).filter(|&i|kinds.value(i)==0).count();source.records=32;source.target_records=32;
        source.parts=vec![catalogue::Part{path,sha256:starmaps_app::extragalactic::hash(&bytes),bytes:bytes.len() as u64,rows:32,..original}];
        let data=catalogue::load(&source).unwrap();let expected=data.rows[3].source_row;
        let mut state=State::new(wgpu::TextureFormat::Bgra8UnormSrgb,"sky");
        state.source="glade".into();state.last_loaded_source="glade".into();state.data=Some(Arc::new(data));state.selected=Some(3);
        state.fit_pending=false;state.scale=42.;state.target=[1.,2.,3.];let camera=state.camera.rows;
        state.release_cache();assert!(state.data.is_none());assert_eq!(state.resume_source_row,Some(expected));
        let(send,receive)=mpsc::channel();state.pending=Some(receive);state.load_source="glade".into();state.last_probe=Instant::now();
        send.send(Ok(catalogue::load(&source).unwrap())).ok().unwrap();state.poll();
        assert_eq!(state.data.as_ref().unwrap().hot(state.selected.unwrap()).unwrap().source_row,expected);
        assert!(state.filter.sky);assert_eq!(state.scale,42.);assert_eq!(state.target,[1.,2.,3.]);assert_eq!(state.camera.rows,camera);
        assert!(!state.fit_pending);state.cancel_work();
    }

    #[test]
    #[ignore = "Reads the actual sealed HECATE catalogue and a bounded page of real images"]
    fn image_browser_keeps_all_verified_identities_and_unknown_distances_sky_only() {
        let index = catalogue::index(&catalogue::default_index()).unwrap();
        let source = index
            .collections
            .iter()
            .find(|c| c.source == "hecate")
            .unwrap();
        let data = catalogue::load(source).unwrap();
        let candidates = crate::galaxy_images_ui::native_candidates(&data, &Filter::default());
        assert_eq!(candidates.len(), 204733);
        let unknown = candidates
            .iter()
            .filter(|c| c.distance.is_none())
            .collect::<Vec<_>>();
        assert_eq!(unknown.len(), 13);
        for c in unknown {
            assert!(c.centre(false).is_none());
            assert!(c.centre(true).is_some());
        }
        let mut state = State::new(wgpu::TextureFormat::Bgra8UnormSrgb, "images");
        state.open_images();
        state.photo_rows = data
            .rows
            .iter()
            .enumerate()
            .map(|(i, r)| (r.id.parse().unwrap(), i))
            .collect();
        state.data = Some(Arc::new(data));
        state.photo_candidates = candidates;
        let ctx = egui::Context::default();
        state.photos.poll(&ctx);
        let _ = ctx.run(Default::default(), |ctx| state.show_images(ctx));
        assert!(state.browser_total > 503);
        assert_eq!(
            state.browser_total,
            state.photos.audit()["verified_images"].as_u64().unwrap() as usize
        );
        let first = state.browser_items.clone();
        assert_eq!(first.len(), 24);
        assert_eq!(
            first.iter().collect::<std::collections::HashSet<_>>().len(),
            24
        );
        state.image_page = 1;
        let _ = ctx.run(Default::default(), |ctx| state.show_images(ctx));
        assert_eq!(state.browser_items.len(), 24);
        assert!(state.browser_items.iter().all(|p| !first.contains(p)));
        for c in &state.photo_candidates {
            let row = &state.data.as_ref().unwrap().rows[state.photo_rows[&c.pgc]];
            assert_eq!(c.ra, row.ra);
            assert_eq!(c.dec, row.dec);
            assert_eq!(c.distance, row.position().map(|_| row.distance));
        }
    }

    fn wait_for_rows(state: &mut State, expected: usize) {
        let deadline = Instant::now() + Duration::from_secs(60);
        loop {
            state.poll();
            assert!(state.error.is_empty(), "{}", state.error);
            if state.ready() && state.data.as_ref().unwrap().rows.len() == expected {
                break;
            }
            assert!(
                Instant::now() < deadline,
                "Timed out loading verified catalogue rows"
            );
            std::thread::sleep(Duration::from_millis(20));
        }
    }

    #[test]
    #[ignore = "Integration check reads two real verified GLADE partitions from the external disk"]
    fn verified_partition_refresh_preserves_camera_and_selection_and_replaces_gpu_points() {
        let mut index: Value =
            serde_json::from_slice(&std::fs::read(catalogue::default_index()).unwrap()).unwrap();
        let collection = index["collections"]
            .as_array()
            .unwrap()
            .iter()
            .find(|c| c["source"] == "glade")
            .unwrap()
            .clone();
        assert!(collection["parts"].as_array().unwrap().len() >= 2);
        let parts = collection["parts"].as_array().unwrap();
        let work = starmaps_app::repository().join("datasets/extragalactic-render");
        let temporary = tempfile::tempdir_in(work).unwrap();
        let path = temporary.path().join("index.json");
        let publish = |index: &mut Value, count: usize| {
            let mut source = collection.clone();
            source["parts"] = json!(&parts[..count]);
            source["records"] = json!(
                parts[..count]
                    .iter()
                    .map(|p| p["rows"].as_u64().unwrap())
                    .sum::<u64>()
            );
            source["galaxy_records"] = json!(
                parts[..count]
                    .iter()
                    .map(|p| p["counts"]["galaxy_records"].as_u64().unwrap())
                    .sum::<u64>()
            );
            index["collections"] = json!([source]);
            let pending = path.with_extension("pending");
            std::fs::write(&pending, serde_json::to_vec(index).unwrap()).unwrap();
            std::fs::rename(pending, &path).unwrap();
        };
        publish(&mut index, 1);
        let mut state = State::new(wgpu::TextureFormat::Bgra8UnormSrgb, "map");
        state.index_path = path.clone();
        state.source = "glade".into();
        wait_for_rows(&mut state, parts[0]["rows"].as_u64().unwrap() as usize);
        state.selected = state
            .selection
            .as_ref()
            .unwrap()
            .indices
            .first()
            .map(|i| *i as usize);
        let selected = state.data.as_ref().unwrap().rows[state.selected.unwrap()].source_row;
        state.target = [1., 2., 3.];
        state.scale = 5.125;
        state.camera.turn(0.3, -0.2);
        let camera = state.camera.rows;
        let old_token = state.token;
        let old_points = state.gpu_bytes.len();
        publish(&mut index, 2);
        state.last_probe = Instant::now() - Duration::from_secs(10);
        wait_for_rows(
            &mut state,
            parts[..2]
                .iter()
                .map(|p| p["rows"].as_u64().unwrap() as usize)
                .sum(),
        );
        assert_eq!(state.refreshes, 1);
        assert!(state.token > old_token);
        assert!(state.gpu_bytes.len() > old_points);
        assert_eq!(
            state.gpu_bytes.len(),
            state.selection.as_ref().unwrap().indices.len() * 16
        );
        assert_eq!(state.target, [1., 2., 3.]);
        assert_eq!(state.scale, 5.125);
        assert_eq!(state.camera.rows, camera);
        assert_eq!(
            state.data.as_ref().unwrap().rows[state.selected.unwrap()].source_row,
            selected
        );
    }
}

#[cfg(test)]
mod interaction_tests {
    use super::*;
    fn job(selection: Arc<Selection>, click: [f64;2]) -> PickJob {
        let mut bytes=Vec::new();
        for p in [[0_f32,0.,0.,1.],[10.,0.,0.,1.]] {for v in p {bytes.extend(v.to_ne_bytes());}}
        PickJob {selection,bytes:Arc::new(bytes),view:catalogue::PickView {
            camera:Camera {rows:[[1.,0.,0.],[0.,1.,0.],[0.,0.,1.]]}, target:[0.;3],size:[800.,600.],scale:100.,sky:false,fov:60.,click}}
    }
    fn selection()->Arc<Selection> {
        Arc::new(Selection {indices:vec![123,456],gpu_bytes:vec![],matched:2,held:0,max_distance:10.})
    }
    fn finish(state:&mut State) {
        for _ in 0..200 {state.poll();if state.pick_pending.is_none(){return;}
            std::thread::sleep(Duration::from_millis(1));}
        panic!("Picking worker did not finish");
    }
    #[test]
    fn picking_coalesces_to_latest_click_and_discards_replaced_selections() {
        let mut state=State::new(wgpu::TextureFormat::Bgra8UnormSrgb,"map");
        state.index_path=std::env::temp_dir().join("starmaps-no-catalogue-pick-test.json");
        state.applied=Some(state.filter.clone());
        let current=selection();state.selection=Some(current.clone());
        state.queue_pick(job(current.clone(),[400.,300.]));
        state.queue_pick(job(current,[426.4,300.]));
        finish(&mut state);assert_eq!(state.selected,Some(456));
        state.queue_pick(job(state.selection.clone().unwrap(),[400.,300.]));
        state.selection=Some(selection());
        finish(&mut state);assert_eq!(state.selected,Some(456),"A stale worker must not select from a replaced catalogue");
    }
}

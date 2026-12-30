//! Highlight rings in the main starmap; the base catalogue is never modified.
use eframe::egui::{self, Color32, Rect, Vec2};
use starmaps_app::science_fiction::{Dataset, Selection};

#[derive(Default)]
pub struct State {
    pub enabled: bool,
    pub selection: Selection,
    pub fit_requested: bool,
    data: Option<Dataset>,
    error: String,
    selected: Option<usize>,
    glyphs: Vec<serde_json::Value>,
}
impl State {
    fn load(&mut self) {
        if self.data.is_none() && self.error.is_empty() {
            match Dataset::load() {
                Ok(d) => self.data = Some(d),
                Err(e) => self.error = e.to_string(),
            }
        }
    }
    pub fn apply(&mut self, selection: Selection) {
        self.load();
        self.selection = selection;
        self.enabled = true;
        self.fit_requested = true;
        self.selected = None;
    }
    pub fn fit(&mut self) -> Option<([f64; 3], f64)> {
        self.load();
        self.fit_requested = false;
        self.data.as_ref()?.bounds(&self.selection)
    }
    pub fn controls(&mut self, ui: &mut egui::Ui) {
        self.load();
        egui::CollapsingHeader::new("Science-fiction highlights").default_open(self.enabled).show(ui,|ui|{
            ui.checkbox(&mut self.enabled,"Highlight fiction subset");
            if !self.error.is_empty(){ui.label(&self.error);return;}
            let Some(d)=&self.data else{return;};
            let before=self.selection.clone();
            egui::ComboBox::from_id_salt("main-fiction-universe").selected_text(d.universes.iter().find(|u|u.id==self.selection.universe).map(|u|u.title.as_str()).unwrap_or("All universes")).show_ui(ui,|ui|{
                ui.selectable_value(&mut self.selection.universe,String::new(),"All universes");for u in &d.universes{ui.selectable_value(&mut self.selection.universe,u.id.clone(),&u.title);}
            });
            if before.universe!=self.selection.universe{self.selection.work.clear();self.selection.combined_works.clear();}
            egui::ComboBox::from_id_salt("main-fiction-work").selected_text(d.works.iter().find(|w|w.id==self.selection.work).map(|w|w.title.as_str()).unwrap_or("All books / films")).show_ui(ui,|ui|{
                ui.selectable_value(&mut self.selection.work,String::new(),"All books / films");for w in &d.works{if self.selection.universe.is_empty()||w.universe_id==self.selection.universe{ui.selectable_value(&mut self.selection.work,w.id.clone(),&w.title);}}
            });
            if before.work!=self.selection.work{self.selection.combined_works.clear();}
            if before!=self.selection{self.enabled=true;self.selected=None;}
            let count=d.members(&self.selection).count();let placed=d.members(&self.selection).filter(|r|r.position_pc.is_some()).count();
            ui.small(format!("{placed} placed / {count} indexed · source-linked, partial coverage"));
            if let Some(w)=d.works.iter().find(|w|w.id==self.selection.work){ui.small(&w.coverage);}
            ui.horizontal(|ui|{if ui.button("Fit highlighted stars").clicked(){self.enabled=true;self.fit_requested=true;}if ui.button("Clear").clicked(){self.enabled=false;self.selected=None;}});
            ui.small("Gold rings mark independent Hipparcos reference positions. Native Gaia positions and colours stay unchanged; references can include stars absent from this display sample.");
            egui::CollapsingHeader::new("Subset members / references").show(ui,|ui|{egui::ScrollArea::vertical().id_salt("main-fiction-members").max_height(180.).show(ui,|ui|{for(i,r)in d.records.iter().enumerate().filter(|(_,r)|self.selection.matches(r)){if ui.selectable_label(self.selected==Some(i),format!("{}{}",r.name,if r.position_pc.is_none(){" · unplaced"}else{""})).clicked(){self.selected=Some(i);}}});});
        });
    }
    pub fn paint(
        &mut self,
        p: &egui::Painter,
        rect: Rect,
        project: impl Fn([f64; 3]) -> Option<[f64; 2]>,
        clicked: Option<egui::Pos2>,
    ) -> bool {
        self.glyphs.clear();
        if !self.enabled {
            return false;
        }
        self.load();
        let Some(d) = &self.data else {
            return false;
        };
        let mut labels: Vec<Rect> = Vec::new();
        let mut picked = false;
        for (i, r) in d
            .records
            .iter()
            .enumerate()
            .filter(|(_, r)| self.selection.matches(r))
        {
            let Some(position) = r.position_pc else {
                continue;
            };
            let Some(xy) = project(position) else {
                continue;
            };
            let at = rect.min + Vec2::new(xy[0] as f32, xy[1] as f32);
            if !rect.shrink(8.).contains(at) {
                continue;
            }
            let radius = if self.selected == Some(i) { 9. } else { 6. };
            p.circle_stroke(
                at,
                radius,
                egui::Stroke::new(1.5, Color32::from_rgb(255, 195, 91)),
            );
            p.circle_filled(at, 1.3, Color32::from_rgb(255, 223, 160));
            if clicked.is_some_and(|c| c.distance(at) < 12.) {
                self.selected = Some(i);
                picked = true;
            }
            let mut label = None;
            for offset in [0., 18., -18., 36., -36., 54., -54.] {
                let target =
                    Rect::from_min_size(at + Vec2::new(10., -9. + offset), Vec2::new(130., 17.));
                if rect.contains_rect(target) && !labels.iter().any(|r| r.intersects(target)) {
                    p.text(
                        target.left_top(),
                        egui::Align2::LEFT_TOP,
                        &r.name,
                        egui::FontId::proportional(12.),
                        Color32::from_rgb(248, 215, 155),
                    );
                    if clicked.is_some_and(|c| target.contains(c)) {
                        self.selected = Some(i);
                        picked = true;
                    }
                    labels.push(target);
                    label = Some(target);
                    break;
                }
            }
            self.glyphs.push(serde_json::json!({"id":r.id,"name":r.name,"position_pc":position,"logical_xy":[at.x,at.y],"label_visible":label.is_some()}));
        }
        picked
    }
    pub fn inspector(&mut self, ctx: &egui::Context) {
        let Some((r, d)) = self
            .selected
            .and_then(|i| self.data.as_ref().map(|d| (&d.records[i], d)))
        else {
            return;
        };
        let mut open = true;
        egui::Window::new("Fiction reference")
            .id(egui::Id::new("main-fiction-inspector"))
            .default_width(330.)
            .open(&mut open)
            .show(ctx, |ui| {
                ui.heading(&r.name);
                ui.label(&r.id);
                if let Some(p) = r.position_pc {
                    let distance = p.iter().map(|v| v * v).sum::<f64>().sqrt();
                    ui.label(format!(
                        "{distance:.2} pc · {:.2} light-years",
                        distance * 3.26156
                    ));
                } else {
                    ui.label("Unplaced reference: no verified physical coordinates.");
                }
                ui.small(&r.position_note);
                ui.small(&r.note);
                if !r.astrometry_source.is_empty() {
                    ui.hyperlink_to("Astrometric source", &r.astrometry_source);
                }
                ui.separator();
                for a in &r.associations {
                    ui.hyperlink_to(
                        d.works
                            .iter()
                            .find(|w| w.id == a.work_id)
                            .map(|w| w.title.as_str())
                            .unwrap_or(&a.work_id),
                        &a.source_url,
                    );
                    ui.small(format!("{} · {}", a.confidence, a.association_type));
                    ui.small(&a.locator);
                }
            });
        if !open {
            self.selected = None;
        }
    }
    pub fn audit(&self) -> serde_json::Value {
        serde_json::json!({"enabled":self.enabled,"selection":self.selection,"indexed_records":self.data.as_ref().map(|d|d.members(&self.selection).count()),"placed_records":self.data.as_ref().map(|d|d.members(&self.selection).filter(|r|r.position_pc.is_some()).count()),"glyphs":self.glyphs,"selected":self.selected.and_then(|i|self.data.as_ref().map(|d|&d.records[i].id)),"base_catalogue_modified":false,"native_star_colours_preserved":true,"astrometry_epoch":"J2016.0 · Hipparcos reference layer"})
    }
}

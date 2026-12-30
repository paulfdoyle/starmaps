//! A separate radio-region overlay; Gaia stars and source counts stay intact.
use eframe::egui::{self, Color32, Pos2, Rect, Stroke, Vec2};
use serde_json::{Value, json};
use starmaps_app::maser::{self, Dataset};
use std::path::PathBuf;

pub struct State {
    pub enabled: bool,
    pub catalogue: String,
    pub min_snr: f64,
    pub include_evolved: bool,
    pub intervals: bool,
    pub arm: String,
    pub selected: Option<usize>,
    pub cache: PathBuf,
    pub data: Option<Dataset>,
    pub error: String,
    pub glyphs: Vec<Value>,
}
impl State {
    pub fn new(
        cache: PathBuf,
        enabled: bool,
        catalogue: String,
        min_snr: f64,
        include_evolved: bool,
    ) -> Self {
        let mut s = Self {
            enabled,
            catalogue,
            min_snr,
            include_evolved,
            intervals: false,
            arm: "ALL".into(),
            selected: None,
            cache,
            data: None,
            error: String::new(),
            glyphs: Vec::new(),
        };
        if enabled {
            s.load();
        }
        s
    }
    fn load(&mut self) {
        match maser::load(&self.cache) {
            Ok(d) => {
                self.data = Some(d);
                self.error.clear();
            }
            Err(e) => self.error = format!("{e:#}"),
        }
    }
    pub fn audit(&self) -> Value {
        if !self.enabled {
            return json!({"enabled":false});
        }
        let Some(d) = &self.data else {
            return json!({"enabled":true,"error":self.error});
        };
        let mut report = d.audit(
            &self.catalogue,
            self.min_snr,
            self.include_evolved,
            &self.arm,
        );
        report["on_screen_markers"] = json!(self.glyphs.len());
        report["glyph_checks"] = json!(self.glyphs);
        report["selected_id"] = json!(self.selected.map(|i| &d.rows[i].id));
        report
    }
    pub fn controls(&mut self, ui: &mut egui::Ui) -> Option<f64> {
        let mut fit = None;
        egui::CollapsingHeader::new("Radio spiral tracers · BeSSeL / VERA").default_open(self.enabled).show(ui,|ui|{
            if ui.checkbox(&mut self.enabled,"Show measured maser tracers").changed() && self.enabled && self.data.is_none(){self.load();}
            if !self.enabled{return;}
            if !self.error.is_empty(){ui.colored_label(Color32::LIGHT_RED,&self.error);if ui.button("Retry verified tracer load").clicked(){self.load();}return;}
            let before=(self.catalogue.clone(),self.min_snr,self.include_evolved,self.arm.clone());
            egui::ComboBox::from_id_salt("radio-catalogue").selected_text(if self.catalogue=="reid2019"{"Reid 2019 · BeSSeL + VERA"}else{"VERA 2020 · SFR measurements"}).show_ui(ui,|ui|{
                ui.selectable_value(&mut self.catalogue,"reid2019".into(),"Reid 2019 · BeSSeL + VERA");
                ui.selectable_value(&mut self.catalogue,"vera2020".into(),"VERA 2020 · SFR measurements");
            });
            if before.0!=self.catalogue {self.arm="ALL".into();}
            ui.add(egui::Slider::new(&mut self.min_snr,0. ..=20.).text("Parallax S/N ≥"));
            if self.catalogue=="vera2020"{ui.checkbox(&mut self.include_evolved,"Include AGB/RSG masers · diagnostic");}
            if let Some(d)=&self.data {
                if self.catalogue=="reid2019" {
                    let arms=d.rows.iter().filter(|r|r.catalogue=="reid2019").filter_map(|r|r.native_arm.clone()).collect::<std::collections::BTreeSet<_>>();
                    egui::ComboBox::from_id_salt("radio-arm").selected_text(format!("Published arm: {}",self.arm)).show_ui(ui,|ui|{
                        ui.selectable_value(&mut self.arm,"ALL".into(),"All published assignments");for arm in arms{ui.selectable_value(&mut self.arm,arm.clone(),arm);}
                    });
                }
                let selected=d.selected(&self.catalogue,self.min_snr,self.include_evolved,&self.arm);
                ui.small(format!("{} qualifying / {} catalogue entries",selected.len(),if self.catalogue=="reid2019"{199}else{99}));
                ui.small("Diamonds: radio tracers; points: Gaia. These are not added to Gaia's star count.");
                ui.checkbox(&mut self.intervals,"Show radio distance-error endpoints");
                if ui.button("Fit radio footprint · Galactic centre").clicked(){
                    let radius=selected.iter().filter_map(|i|d.rows[*i].position_icrs_pc).map(|p|{
                        let g=starmaps_app::gc_selection::Volume::galactic(p);starmaps_core::dot(g,g).sqrt()
                    }).fold(0_f64,f64::max);fit=Some((radius*1.25).clamp(6000.,100000.));
                }
            }
            if before!=(self.catalogue.clone(),self.min_snr,self.include_evolved,self.arm.clone()){self.selected=None;}
            ui.small("The compilation already includes VERA. Select publications separately; no averaging or inferred Gaia matches.");
            ui.hyperlink_to("Native data, distance policy & sources", "https://doi.org/10.3847/1538-4357/ab4a11");
        });
        fit
    }
    pub fn draw(
        &mut self,
        painter: &egui::Painter,
        rect: Rect,
        project: impl Fn([f64; 3]) -> Option<[f64; 2]>,
        click: Option<Pos2>,
    ) -> bool {
        self.glyphs.clear();
        if !self.enabled {
            return false;
        }
        let Some(d) = &self.data else {
            return false;
        };
        let mut nearest = None;
        let mut best = 100_f32;
        for i in d.selected(
            &self.catalogue,
            self.min_snr,
            self.include_evolved,
            &self.arm,
        ) {
            let r = &d.rows[i];
            let Some(xy) = r.position_icrs_pc.and_then(&project) else {
                continue;
            };
            let p = rect.min + Vec2::new(xy[0] as f32, xy[1] as f32);
            if !rect.shrink(5.).contains(p) {
                continue;
            }
            let color = arm_colour(r.native_arm.as_deref());
            if self.intervals || self.selected == Some(i) {
                if let (Some(lo), Some(hi)) = (r.lower_pc, r.upper_pc) {
                    if let (Some(a), Some(b)) = (
                        project(r.direction.map(|v| v * lo)),
                        project(r.direction.map(|v| v * hi)),
                    ) {
                        painter.line_segment(
                            [
                                rect.min + Vec2::new(a[0] as f32, a[1] as f32),
                                rect.min + Vec2::new(b[0] as f32, b[1] as f32),
                            ],
                            Stroke::new(1., color.gamma_multiply(0.6)),
                        );
                    }
                }
            }
            painter.add(egui::Shape::convex_polygon(
                vec![
                    p + Vec2::new(0., -5.),
                    p + Vec2::new(5., 0.),
                    p + Vec2::new(0., 5.),
                    p + Vec2::new(-5., 0.),
                ],
                color.gamma_multiply(0.22),
                Stroke::new(1.5, color),
            ));
            if self.selected == Some(i) {
                painter.circle_stroke(p, 9., Stroke::new(1.5, Color32::WHITE));
            }
            self.glyphs.push(json!({"id":r.id,"catalogue":r.catalogue,"name":r.name,"native_arm":r.native_arm,"logical_xy":[p.x,p.y]}));
            if let Some(c) = click {
                let delta = c.distance_sq(p);
                if delta < best {
                    best = delta;
                    nearest = Some(i);
                }
            }
        }
        if !self.glyphs.is_empty() {
            painter.text(
                rect.right_top() + Vec2::new(-10., 10.),
                egui::Align2::RIGHT_TOP,
                format!("◇ {} radio tracers · separate from Gaia", self.glyphs.len()),
                egui::FontId::proportional(12.),
                Color32::from_rgb(95, 235, 225),
            );
        }
        if nearest.is_some() {
            self.selected = nearest;
            return true;
        }
        false
    }
    pub fn inspector(&mut self, ctx: &egui::Context) {
        if !self.enabled {
            return;
        }
        let Some(i) = self.selected else {
            return;
        };
        let Some(d) = &self.data else {
            return;
        };
        let r = &d.rows[i];
        let mut open = true;
        egui::Window::new("Radio maser measurements").open(&mut open).default_width(360.).vscroll(true).show(ctx,|ui|{
            ui.strong(&r.name);ui.small(format!("{} · entry {}",r.catalogue,r.native_row));
            ui.label(format!("Native type: {}",r.native_type.as_deref().unwrap_or("not separately supplied")));ui.label(format!("Published arm: {}",r.native_arm.as_deref().unwrap_or("not supplied")));
            if let (Some(p),Some(e))=(r.parallax_mas,r.parallax_error_mas){ui.label(format!("Parallax {p:.4} ± {e:.4} mas"));}
            if let Some(d)=r.distance_pc{ui.label(format!("Inverse-parallax point distance {:.3} kpc",d/1000.));}
            if let (Some(lo),Some(hi))=(r.lower_pc,r.upper_pc){ui.label(format!("Mapped error endpoints {:.3}–{:.3} kpc",lo/1000.,hi/1000.));}else{ui.small("No finite two-sided distance interval.");}
            ui.small("These are transformed reported parallax-error limits, not Bayesian distance percentiles. Calibration and source-structure systematics remain.");
            ui.small(format!("J2000 RA {} · Dec {}",r.ra_hms,r.dec_dms));ui.small("Coordinate observation epoch unspecified; no epoch propagation.");
            let value=|v:Option<f64>|v.map(|x|format!("{x:.3}")).unwrap_or_else(||"not supplied".into());
            ui.small(format!("Proper motion east/north: {} / {} mas/yr",value(r.pmra_cosdec_masyr),value(r.pmdec_masyr)));
            ui.small(format!("Reported PM errors: {} / {} mas/yr",value(r.pmra_error_masyr),value(r.pmdec_error_masyr)));
            ui.small(format!("VLSR {} ± {} km/s",value(r.vlsr_kms),value(r.vlsr_error_kms)));
            ui.small(format!("Native references: {}",r.reference_codes.as_deref().unwrap_or("not supplied")));
            ui.hyperlink_to("Publication",format!("https://doi.org/{}",r.publication_doi));
            ui.small("Maser/region association is not a matched Gaia star. Published arm labels are retained, not newly inferred.");
        });
        if !open {
            self.selected = None;
        }
    }
}
fn arm_colour(arm: Option<&str>) -> Color32 {
    match arm.unwrap_or("") {
        "Loc" | "LoS" => Color32::from_rgb(90, 240, 240),
        "Per" => Color32::from_rgb(255, 140, 200),
        "Out" | "OSC" => Color32::from_rgb(155, 190, 255),
        "SgN" | "SgF" | "CrN" => Color32::from_rgb(120, 245, 130),
        "ScN" | "ScF" | "CtN" | "Nor" => Color32::from_rgb(255, 185, 90),
        "???" => Color32::LIGHT_GRAY,
        _ => Color32::from_rgb(200, 165, 255),
    }
}

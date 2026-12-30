//! Separate, explicitly inferred all-source diagnostic image view.
use crate::viewer_ui::number;
use eframe::egui::{self, Color32, Pos2, Rect, Sense, Vec2};
use starmaps_app::gaia_light::{self, Manifest};

pub struct State {
    pub open: bool,
    pub method: String,
    pub axis: String,
    data: Option<Manifest>,
    texture: Option<egui::TextureHandle>,
    values: Vec<f64>,
    image_key: String,
    error: String,
    zoom: f32,
    pan: Vec2,
    exposure: f64,
    canvas: Option<[f32; 4]>,
    viewport: Option<[f32; 4]>,
}
impl State {
    pub fn cached_bytes(&self)->usize {self.values.capacity()*8+self.texture.as_ref().map_or(0,|t|{let[w,h]=t.size();w*h*4})}
    pub fn release_cache(&mut self){self.values=vec![];self.texture=None;self.image_key.clear();}
    pub fn new(open: bool, method: String, axis: String) -> Self {
        Self {
            open,
            method,
            axis,
            data: None,
            texture: None,
            values: Vec::new(),
            image_key: String::new(),
            error: String::new(),
            zoom: 2.,
            pan: Vec2::ZERO,
            exposure: 1.,
            canvas: None,
            viewport: None,
        }
    }
    pub fn ready(&self) -> bool {
        self.data.is_some() && self.texture.is_some() && self.error.is_empty()
    }
    pub fn audit(&self) -> serde_json::Value {
        serde_json::json!({"open":self.open,"ready":self.ready(),"method":self.method,"axis":self.axis,"error":self.error,
            "native_source_rows":self.data.as_ref().map(|d|d.native_source_rows),
            "source_accounting":self.data.as_ref().map(|d|&d.counts),
            "method_metrics":self.data.as_ref().map(|d|&d.metrics),
            "frame":self.data.as_ref().and_then(|d|d.frames.iter().find(|f|f.id==format!("{}_{}",self.method,self.axis))),
            "experimental_inferred_positions":true,"prior_lengths_kpc":[1.35,5.],"spiral_prior":false,
            "zoom":self.zoom,"canvas":self.canvas,"viewport":self.viewport,"sampling_or_draw_budget":false})
    }
    fn load(&mut self) {
        match gaia_light::load_manifest(&gaia_light::default_cache()) {
            Ok(d) => {
                self.data = Some(d);
                self.error.clear();
                self.image_key.clear();
            }
            Err(e) => self.error = format!("{e:#}"),
        }
    }
    fn image(&mut self, ctx: &egui::Context) {
        let Some(d) = &self.data else {
            return;
        };
        let id = format!("{}_{}", self.method, self.axis);
        let key = format!("{id}-{}", self.exposure);
        if self.image_key == key {
            return;
        }
        let Some(frame) = d.frames.iter().find(|f| f.id == id) else {
            self.error = "Unknown diagnostic method".into();
            return;
        };
        match gaia_light::load_frame(&gaia_light::default_cache(), frame) {
            Ok(values) => {
                let maximum = (1. + frame.maximum).ln().max(1.);
                let pixels = (0..800 * 800)
                    .map(|p| {
                        let value = values[(799 - p / 800) * 800 + p % 800];
                        let t = (((1. + value).ln() / maximum) * self.exposure).clamp(0., 1.);
                        colour(t)
                    })
                    .collect();
                self.texture = Some(ctx.load_texture(
                    format!("Gaia inference {key}"),
                    egui::ColorImage::new([800, 800], pixels),
                    egui::TextureOptions::NEAREST,
                ));
                self.values = values;
                self.image_key = key;
            }
            Err(e) => self.error = format!("{e:#}"),
        }
    }
    pub fn show(&mut self, ctx: &egui::Context) {
        if !self.open {
            return;
        }
        if self.data.is_none() && self.error.is_empty() {
            self.load();
        }
        self.image(ctx);
        let mut open = self.open;
        // Quantitative image colours should not depend on a fade-in animation.
        egui::Window::new("Gaia · all-source distance diagnostics").fade_in(false).open(&mut open)
            .default_pos(Pos2::new(90.,45.)).default_size(Vec2::new(1100.,780.)).resizable(true).show(ctx,|ui|{
            if !self.error.is_empty(){ui.colored_label(Color32::LIGHT_RED,&self.error);if ui.button("Retry completed diagnostic product").clicked(){self.load();}return;}
            let Some(d)=&self.data else{return;};
            ui.heading(format!("{} Gaia sources · experimental reconstruction",number(d.native_source_rows)));
            ui.colored_label(Color32::from_rgb(255,199,112),"Best guesses depend on distance assumptions. This is a diagnostic image, not a measured complete Galaxy.");
            let before=format!("{}_{}",self.method,self.axis);
            ui.horizontal_wrapped(|ui|{
                egui::ComboBox::from_id_salt("Gaia distance method").selected_text(&d.methods[&self.method]).width(570.).show_ui(ui,|ui|{
                    for (id,label) in &d.methods{ui.selectable_value(&mut self.method,id.clone(),label);}
                });
                ui.selectable_value(&mut self.axis,"face".into(),"Face-on");
                ui.selectable_value(&mut self.axis,"edge".into(),"Edge-on");
                if ui.button("Central 60 kpc").clicked(){self.zoom=2.;self.pan=Vec2::ZERO;}
                if ui.button("Full 120 kpc").clicked(){self.zoom=1.;self.pan=Vec2::ZERO;}
                ui.add(egui::Slider::new(&mut self.exposure,0.5..=2.).text("Contrast"));
            });
            let id=format!("{}_{}",self.method,self.axis);
            let f=d.frames.iter().find(|f|f.id==id).unwrap();
            let metric=&d.metrics[&self.method];
            let rows=metric["rows"].as_f64().unwrap_or(0.);
            let near=metric["within_5_kpc"].as_f64().unwrap_or(0.);
            ui.label(format!("{} source-equivalents · {:.2}% within 5 kpc of Sun · {} outside full frame",number(format!("{rows:.0}")),100.*near/rows.max(1.),number(format!("{:.0}",f.rows_outside_frame))));
            ui.small(format!("Parallax: {} · native fallback: {} · no distance evidence, prior only: {}",number(&d.counts["usable_parallax"]),number(&d.counts["native_distance_fallback"]),number(&d.counts["prior_only"])));
            ui.small("L=1.35 and 5 kpc are alternative exponential-space-density priors, not calibrated Galactic models. Missing-distance sources are spread along their sky directions using the prior.");
            ui.small("Weak-data modes can pile up near 2L; rings/grids may be inference or quadrature artifacts. Compare supported/uncertain/fallback panels. Nonstellar sources remain in all-source images.");
            if before!=id{self.image_key.clear();ctx.request_repaint();}
            let (rect,response)=ui.allocate_exact_size(Vec2::new(ui.available_width().max(300.),ui.available_height().max(220.)),Sense::drag());
            let viewport=Rect::from_center_size(rect.center(),Vec2::splat(rect.width().min(rect.height())));
            self.viewport=Some([viewport.min.x,viewport.min.y,viewport.width(),viewport.height()]);
            if response.dragged(){self.pan+=ui.input(|s|s.pointer.delta());}
            if response.hovered(){let scroll=ui.input(|s|s.smooth_scroll_delta.y);if scroll!=0.{self.zoom=(self.zoom*(scroll*0.003).exp()).clamp(1.,16.);}}
            let side=rect.width().min(rect.height())*self.zoom;
            let image_rect=Rect::from_center_size(rect.center()+self.pan,Vec2::splat(side));
            let painter=ui.painter().with_clip_rect(rect);
            let image_painter=ui.painter().with_clip_rect(viewport);
            painter.rect_filled(rect,0.,Color32::from_rgb(6,10,14));
            if let Some(texture)=&self.texture{image_painter.image(texture.id(),image_rect,Rect::from_min_max(Pos2::ZERO,Pos2::new(1.,1.)),Color32::WHITE);}
            self.canvas=Some([image_rect.min.x,image_rect.min.y,image_rect.width(),image_rect.height()]);
            let project=|x:f32,y:f32|Pos2::new(image_rect.left()+(x+60.)/120.*side,image_rect.bottom()-(y+60.)/120.*side);
            for (x,label,color) in [(-8.2,"Sun",Color32::LIGHT_BLUE),(0.,"GC guide",Color32::LIGHT_GREEN)]{
                let p=project(x,0.);if viewport.contains(p){image_painter.circle_stroke(p,4.,egui::Stroke::new(1.,color));image_painter.text(p+Vec2::new(7.,-4.),egui::Align2::LEFT_BOTTOM,label,egui::FontId::proportional(12.),color);}
            }
            painter.text(rect.left_bottom()+Vec2::new(8.,-6.),egui::Align2::LEFT_BOTTOM,"Galactic x → · y ↑ (face-on) / z ↑ (edge-on) · kpc · logarithmic source-equivalents / 150 pc pixel",egui::FontId::proportional(11.),Color32::LIGHT_GRAY);
            if let Some(p)=response.hover_pos(){
                let x=((p.x-image_rect.left())/side*800.).floor()as i32;
                let y=((image_rect.bottom()-p.y)/side*800.).floor()as i32;
                if viewport.contains(p)&&(0..800).contains(&x)&&(0..800).contains(&y)&&self.values.len()==640000{
                    response.on_hover_text(format!("x={:.2} kpc · {}={:.2} kpc\n{:.4} source-equivalents in this pixel",(x as f64+0.5)*0.15-60.,if self.axis=="face"{"y"}else{"z"},(y as f64+0.5)*0.15-60.,self.values[y as usize*800+x as usize]));
                }
            }
        });
        self.open = open;
    }
}
fn colour(t: f64) -> Color32 {
    let stops: [[f64; 3]; 5] = [
        [6., 10., 14.],
        [42., 26., 80.],
        [155., 44., 110.],
        [242., 121., 64.],
        [255., 244., 177.],
    ];
    let p = t * 4.;
    let i = (p.floor() as usize).min(3);
    let f = p - i as f64;
    let c: [u8; 3] = std::array::from_fn(|j| (stops[i][j] * (1. - f) + stops[i + 1][j] * f) as u8);
    Color32::from_rgb(c[0], c[1], c[2])
}

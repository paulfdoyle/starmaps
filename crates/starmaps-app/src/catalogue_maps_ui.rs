//! An extra image view over every eligible source, not the live star sample.
use eframe::egui::{self, Color32, Pos2, Rect, Sense, Stroke, Vec2};
use serde_json::{Value, json};
use starmaps_app::catalogue_maps::{self, Dataset};
use std::path::PathBuf;

pub struct State {
    pub open: bool,
    pub frame: String,
    cache: PathBuf,
    data: Option<Dataset>,
    textures: Vec<egui::TextureHandle>,
    error: String,
    zoom: f32,
    pan: Vec2,
    canvas: Option<[f32; 4]>,
}
impl State {
    pub fn new(cache: PathBuf, open: bool, frame: String) -> Self {
        Self {
            open,
            frame,
            cache,
            data: None,
            textures: Vec::new(),
            error: String::new(),
            zoom: 1.,
            pan: Vec2::ZERO,
            canvas: None,
        }
    }
    pub fn ready(&self) -> bool {
        self.data.is_some() && self.error.is_empty()
    }
    pub fn audit(&self) -> Value {
        let Some(d) = &self.data else {
            return json!({"open":self.open,"ready":false,"error":self.error});
        };
        let f = d
            .manifest
            .frames
            .iter()
            .find(|f| f.id == self.frame)
            .unwrap();
        json!({"open":self.open,"ready":true,"catalogue_id":d.manifest.catalogue_id,
            "parent_rows":d.manifest.parent_rows,"native_source_rows":d.manifest.native_source_rows,
            "frame":f,"zoom":self.zoom,"pan_logical_px":[self.pan.x,self.pan.y],"canvas":self.canvas,
            "smoothing":false,"thinning":false,"pixel_filter":"nearest","colour_quantity":"log10 native records per pixel",
            "independent_of_viewer_draw_limit_and_GC_selection":true})
    }
    fn load(&mut self, ctx: &egui::Context) {
        match catalogue_maps::load(&self.cache) {
            Ok(data) => {
                self.textures.clear();
                for (i, f) in data.manifest.frames.iter().enumerate() {
                    let maximum = (f.maximum_pixel_count.max(1) as f64).log10().ceil().max(1.);
                    let pixels = (0..f.width * f.height)
                        .map(|p| {
                            let x = p % f.width;
                            let y = f.height - 1 - p / f.width;
                            let count = data.counts[i][y * f.width + x];
                            if count == 0 {
                                Color32::from_rgb(6, 10, 14)
                            } else {
                                palette((count as f64).log10() / maximum)
                            }
                        })
                        .collect();
                    self.textures.push(ctx.load_texture(
                        format!("full-catalogue-{}", f.id),
                        egui::ColorImage::new([f.width, f.height], pixels),
                        egui::TextureOptions::NEAREST,
                    ));
                }
                self.data = Some(data);
                self.error.clear();
            }
            Err(error) => self.error = format!("{error:#}"),
        }
    }
    pub fn show(&mut self, ctx: &egui::Context) {
        if !self.open {
            return;
        }
        if self.data.is_none() && self.error.is_empty() {
            self.load(ctx);
        }
        let mut open = self.open;
        egui::Window::new("Full-catalogue maps · Gaia").open(&mut open).default_pos(Pos2::new(95.,45.))
            .default_width(1110.).default_height(780.).resizable(true).show(ctx,|ui|{
                if !self.error.is_empty(){ui.colored_label(Color32::LIGHT_RED,&self.error);if ui.button("Retry verified map load").clicked(){self.load(ctx);}return;}
                let Some(data)=&self.data else{return;};
                ui.heading(format!("{} eligible Gaia model positions · full population",number(data.manifest.parent_rows)));
                ui.small(format!("From {} native source entries · unknown/invalid 3D distances stay held · completed {}",number(data.manifest.native_source_rows),data.manifest.completed_utc));
                let before=self.frame.clone();
                ui.horizontal_wrapped(|ui|{
                    let detail=self.frame.starts_with("detail_");let edge=self.frame.ends_with("edge");
                    if ui.selectable_label(!edge,"Face-on · x/y").clicked(){self.frame=if detail{"detail_face"}else{"full_face"}.into();}
                    if ui.selectable_label(edge,"Edge-on · x/z").clicked(){self.frame=if detail{"detail_edge"}else{"full_edge"}.into();}
                    ui.separator();
                    if ui.selectable_label(!detail,"Entire extent · 200 pc pixels").clicked(){self.frame=if edge{"full_edge"}else{"full_face"}.into();}
                    if ui.selectable_label(detail,"Central 60 kpc · 50 pc pixels").clicked(){self.frame=if edge{"detail_edge"}else{"detail_face"}.into();}
                    if ui.button("Fit image").clicked(){self.zoom=1.;self.pan=Vec2::ZERO;}
                });
                if self.frame!=before{self.zoom=1.;self.pan=Vec2::ZERO;}
                let i=data.manifest.frames.iter().position(|f|f.id==self.frame).unwrap_or(0);
                let frame=&data.manifest.frames[i];
                ui.label(format!("{} records in this frame · {} outside this 2D crop · no 3D radius/height cut",number(frame.records_in_frame),number(frame.records_outside_frame)));
                ui.small("Actual counts / pixel · logarithmic colour · no smoothing, spatial thinning, N/k weights or filled gaps. Sidebar filters and draw budgets do not change this image.");
                ui.small("GSP-Phot model distances retain survey, extinction and model biases. This is not a flux photograph or a confirmed spiral-arm reconstruction.");
                let size=Vec2::new(ui.available_width().max(300.),ui.available_height().max(290.));
                let (outer,response)=ui.allocate_exact_size(size,Sense::drag());
                let viewport=outer.shrink2(Vec2::new(50.,28.));
                if response.dragged(){self.pan+=ui.input(|s|s.pointer.delta());}
                if response.hovered(){let scroll=ui.input(|s|s.smooth_scroll_delta.y);if scroll!=0.{
                    let old=self.zoom;self.zoom=(old*(scroll*0.003).exp()).clamp(1.,32.);
                    if let Some(mouse)=response.hover_pos(){let offset=mouse-viewport.center();self.pan=offset-(offset-self.pan)*(self.zoom/old);}
                }}
                let side=viewport.width().min(viewport.height())*self.zoom;
                let image_rect=Rect::from_center_size(viewport.center()+self.pan,Vec2::splat(side));
                self.canvas=Some([image_rect.left(),image_rect.top(),image_rect.width(),image_rect.height()]);
                let painter=ui.painter().with_clip_rect(viewport);
                painter.rect_filled(viewport,0.,Color32::from_rgb(6,10,14));
                painter.image(self.textures[i].id(),image_rect,Rect::from_min_max(Pos2::ZERO,Pos2::new(1.,1.)),Color32::WHITE);
                let world=|x:f64,y:f64|->Pos2{let [x0,x1,y0,y1]=frame.bounds_kpc;Pos2::new(image_rect.left()+((x-x0)/(x1-x0)) as f32*side,image_rect.bottom()-((y-y0)/(y1-y0)) as f32*side)};
                for (x,label,colour) in [(-8.2,"Sun",Color32::YELLOW),(0.,"GC guide",Color32::from_rgb(70,235,240))]{
                    let p=world(x,0.);painter.circle_stroke(p,5.,Stroke::new(1.5,colour));painter.text(p+Vec2::new(7.,-7.),egui::Align2::LEFT_BOTTOM,label,egui::FontId::proportional(11.),colour);
                }
                let font=egui::FontId::proportional(10.);
                let [x0,x1,y0,y1]=frame.bounds_kpc;
                for t in [0.,0.25,0.5,0.75,1.]{
                    let x=x0+(x1-x0)*t;let y=y0+(y1-y0)*t;let px=world(x,0.).x;let py=world(0.,y).y;
                    if px>=viewport.left() && px<=viewport.right(){ui.painter().text(Pos2::new(px,viewport.bottom()+4.),egui::Align2::CENTER_TOP,format!("{x:.1}"),font.clone(),Color32::LIGHT_GRAY);}
                    if py>=viewport.top() && py<=viewport.bottom(){ui.painter().text(Pos2::new(viewport.left()-5.,py),egui::Align2::RIGHT_CENTER,format!("{y:.1}"),font.clone(),Color32::LIGHT_GRAY);}
                }
                ui.painter().text(Pos2::new(viewport.center().x,outer.bottom()-8.),egui::Align2::CENTER_CENTER,"GC-frame x (kpc) · drag pan · wheel zoom · hover for exact counts",font.clone(),Color32::LIGHT_GRAY);
                ui.painter().text(viewport.left_top()-Vec2::new(0.,14.),egui::Align2::LEFT_CENTER,if frame.axis==1{"Galactic y (kpc)"}else{"Galactic z (kpc)"},font.clone(),Color32::LIGHT_GRAY);
                let max=(frame.maximum_pixel_count.max(1) as f64).log10().ceil().max(1.);
                for n in 0..100 {let t=n as f32/100.;let r=Rect::from_min_size(Pos2::new(viewport.right()+8.,viewport.bottom()-viewport.height()*t),Vec2::new(9.,viewport.height()/100.+1.));ui.painter().rect_filled(r,0.,palette(t as f64));}
                for n in 0..=max as usize{ui.painter().text(Pos2::new(viewport.right()+20.,viewport.bottom()-viewport.height()*n as f32/max as f32),egui::Align2::LEFT_CENTER,format!("10^{n}"),font.clone(),Color32::LIGHT_GRAY);}
                if let Some(pos)=response.hover_pos().filter(|p|viewport.contains(*p)){
                    let x=x0+(pos.x-image_rect.left()) as f64/side as f64*(x1-x0);
                    let y=y0+(image_rect.bottom()-pos.y) as f64/side as f64*(y1-y0);
                    if let Some((ix,iy,index))=catalogue_maps::cell(frame,x,y){response.on_hover_ui(|ui|{
                        ui.label(format!("x {x:.3}, {} {y:.3} kpc",if frame.axis==1{"y"}else{"z"}));
                        ui.strong(format!("{} native source records in pixel ({ix}, {iy})",number(data.counts[i][index])));
                        ui.small(format!("{} pc pixel width · integrates the complete third coordinate",frame.pixel_width_pc));
                    });}
                }
            });
        self.open = open;
    }
}
fn number(n: u64) -> String {
    crate::viewer_ui::number(n as usize)
}
fn palette(t: f64) -> Color32 {
    let c = [
        [0., 0., 4.],
        [28., 16., 68.],
        [79., 18., 123.],
        [129., 37., 129.],
        [183., 55., 121.],
        [230., 93., 93.],
        [251., 135., 97.],
        [254., 203., 141.],
        [252., 253., 191.],
    ];
    let x = t.clamp(0., 1.) * (c.len() - 1) as f64;
    let i = (x.floor() as usize).min(c.len() - 2);
    let f = x - i as f64;
    let v: [u8; 3] = std::array::from_fn(|k| (c[i][k] * (1. - f) + c[i + 1][k] * f).round() as u8);
    Color32::from_rgb(v[0], v[1], v[2])
}

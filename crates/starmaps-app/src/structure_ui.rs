//! Unsmoothed, scientifically labelled face/edge-on diagnostic histograms.
use eframe::egui::{self,Color32,Pos2,Rect,Sense,Vec2};
use starmaps_app::Catalogue;
use starmaps_core::{ICRS_TO_GALACTIC,dot};
use std::sync::{Arc,mpsc};

const N:usize=240;
struct Maps {
    key:String,extent:f64,source_rows:usize,held:usize,archive:bool,population:bool,young:bool,
    values:[[Vec<f64>;2];2],
}
fn build(c:&Catalogue,rows:&[usize],extent:f64,key:String)->Maps {
    let p=c.galaxy.as_ref().expect("Gaia model sample required");
    let mut values=std::array::from_fn(|_|std::array::from_fn(|_|vec![0.;N*N]));
    let mut held=0;
    let mut source_rows=0;
    for &index in rows {
        let Some(r)=p.records.get(index) else {continue;};source_rows+=1;
        let Some(v)=r.position else {held+=1;continue;};
        let mut xyz=ICRS_TO_GALACTIC.map(|axis|dot(axis,v)/1000.);xyz[0]-=8.2;
        for (row,y) in [xyz[1],xyz[2]].into_iter().enumerate() {
            let x=(xyz[0]+extent)/(2.*extent)*N as f64;
            let y=(y+extent)/(2.*extent)*N as f64;
            if x>=0. && y>=0. && x<N as f64 && y<N as f64 {
                let i=y.floor() as usize*N+x.floor() as usize;
                values[row][0][i]+=1.;values[row][1][i]+=r.population_weight;
            }
        }
    }
    Maps{key,extent,source_rows,held,archive:c.archive.is_some(),population:c.archive_population(),young:c.young.is_some(),values}
}
fn palette(t:f64)->Color32 {
    let anchors=[[0.,0.,4.],[28.,16.,68.],[79.,18.,123.],[129.,37.,129.],[183.,55.,121.],[230.,93.,93.],[251.,135.,97.],[254.,203.,141.],[252.,253.,191.]];
    let x=t.clamp(0.,1.)*(anchors.len()-1) as f64;let i=(x.floor() as usize).min(anchors.len()-2);let f=x-i as f64;
    let c:[u8;3]=std::array::from_fn(|k|(anchors[i][k]*(1.-f)+anchors[i+1][k]*f).round() as u8);
    Color32::from_rgb(c[0],c[1],c[2])
}
fn max_power(v:&[f64])->f64 {v.iter().copied().fold(1_f64,f64::max).log10().ceil().max(1.)}
fn image(v:&[f64])->egui::ColorImage {
    let max=max_power(v);
    let pixels=(0..N*N).map(|i| {let x=i%N;let y=N-1-i/N;let z=v[y*N+x];if z>0. {palette(z.log10()/max)}else{Color32::from_rgb(6,10,14)}}).collect();
    egui::ColorImage::new([N,N],pixels)
}

pub struct State {
    pub open:bool,extent:f64,maps:Option<Maps>,pending:Option<mpsc::Receiver<Maps>>,
    textures:Vec<egui::TextureHandle>,
}
impl Default for State {
    fn default()->Self {Self{open:false,extent:30.,maps:None,pending:None,textures:Vec::new()}}
}
impl State {
    pub fn ready(&self)->bool {self.maps.is_some() && self.pending.is_none()}
    pub fn audit(&self)->serde_json::Value {
        self.maps.as_ref().map(|m|serde_json::json!({"input_rows":m.source_rows,"held_rows":m.held,"extent_kpc":m.extent,"pixels_per_axis":N,"smoothing":false,"gaia_model_only":true,"source_key":m.key,
            "pixel_width_kpc":2.*m.extent/N as f64,"face_sample_sum":m.values[0][0].iter().sum::<f64>(),"face_weighted_sum":m.values[0][1].iter().sum::<f64>(),"edge_sample_sum":m.values[1][0].iter().sum::<f64>(),"edge_weighted_sum":m.values[1][1].iter().sum::<f64>()})).unwrap_or(serde_json::Value::Null)
    }
    pub fn show(&mut self,ctx:&egui::Context,c:Option<Arc<Catalogue>>,rows:&[usize],generation:u64) {
        if !self.open {return;}
        if let Some(m)=self.pending.as_ref().and_then(|r|r.try_recv().ok()) {
            self.textures.clear();
            for row in 0..2 {for col in 0..2 {self.textures.push(ctx.load_texture(format!("structure-{row}-{col}"),image(&m.values[row][col]),egui::TextureOptions::NEAREST));}}
            self.maps=Some(m);self.pending=None;
        }
        if let Some(c)=c {
            if let Some(p)=&c.galaxy {
                let key=format!("{}-{}-{generation}",p.summary.input_sha256,self.extent.to_bits());
                if self.pending.is_none() && self.maps.as_ref().is_none_or(|m|m.key!=key) {
                    let (send,recv)=mpsc::channel();let extent=self.extent;let rows=rows.to_vec();
                    self.maps=None;self.textures.clear();
                    std::thread::spawn(move||{let _=send.send(build(&c,&rows,extent,key));});self.pending=Some(recv);
                }
            }
        }
        let mut open=self.open;
        egui::Window::new("Structure analysis · verified Gaia model sample").open(&mut open)
            .default_width(1030.).default_height(800.).default_pos(Pos2::new(295.,40.)).resizable(true).vscroll(true).show(ctx,|ui| {
                ui.horizontal(|ui| {ui.label("Extent ±kpc:");ui.add(egui::DragValue::new(&mut self.extent).range(5. ..=100.).speed(1.));
                    if self.pending.is_some() {ui.spinner();ui.small("Updating verified histograms…");}});
                ui.small("Unchanged Gaia model positions · no smoothing · Sun (−8.2,0), Galactic-centre guide (0,0)");
                let Some(m)=&self.maps else {ui.label("Load Galaxy preview to analyse verified positions.");return;};
                ui.small(if m.young {"Declared young-tracer candidates · unit weights; no population expansion"}else if m.population {"Observed random sample · original survey weights retained"}else if m.archive {"GC spatial sample · original voxel weights retained"}else{"Original sky/distance sample · acquisition weights retained"});
                ui.label(format!("{} selected native records before draw limit · {} held · {:.3} kpc pixels",crate::viewer_ui::number(m.source_rows),m.held,2.*m.extent/N as f64));
                let width=((ui.available_width()-18.)/2.).max(260.);
                let max_side=((ctx.content_rect().height()-355.)/2.).clamp(170.,340.);
                egui::Grid::new("structure-four-panels").spacing(Vec2::new(18.,12.)).show(ui,|ui| {
                    for row in 0..2 {
                        for col in 0..2 {ui.vertical(|ui| {
                            ui.set_width(width);
                            draw(ui,m,row,col,&self.textures[row*2+col],width,max_side);
                        });}
                        ui.end_row();
                    }
                });
                ui.small("Volume, type and quality selections match the star view; draw limit does not affect these maps. Weights are not recalibrated for subsets and do not correct extinction, incompleteness or distance bias.");
                ui.small("No data in a pixel means no retained evidence, not proof of empty space. Hover a pixel for counts and physical coordinates.");
            });
        self.open=open;
    }
}
fn draw(ui:&mut egui::Ui,m:&Maps,row:usize,col:usize,texture:&egui::TextureHandle,width:f32,max_side:f32) {
    let plane=if row==0 {"Face-on"} else {"Edge-on"};
    ui.strong(format!("{plane} · {}",if col==0 {"selected sample"}else if m.young {"selected counts · unit weights"}else{"original survey weights"}));
    ui.small(if col==0 || m.young {"Selected records / pixel"}else{"Sum of original N/k / pixel"});
    let side=(width-95.).clamp(170.,max_side);
    let (outer,_)=ui.allocate_exact_size(Vec2::new(width,side+43.),Sense::hover());
    let rect=Rect::from_min_size(outer.min+Vec2::new(35.,3.),Vec2::splat(side));
    let painter=ui.painter();
    painter.image(texture.id(),rect,Rect::from_min_max(Pos2::ZERO,Pos2::new(1.,1.)),Color32::WHITE);
    let font=egui::FontId::proportional(10.);let gray=Color32::LIGHT_GRAY;
    for f in [0.,0.25,0.5,0.75,1.] {
        let label=format!("{:.0}",-m.extent+2.*m.extent*f as f64);
        painter.text(Pos2::new(rect.left()+side*f,rect.bottom()+4.),egui::Align2::CENTER_TOP,&label,font.clone(),gray);
        painter.text(Pos2::new(rect.left()-4.,rect.bottom()-side*f),egui::Align2::RIGHT_CENTER,label,font.clone(),gray);
    }
    painter.text(Pos2::new(rect.center().x,rect.bottom()+21.),egui::Align2::CENTER_TOP,"Galactic x (kpc)",font.clone(),gray);
    painter.text(Pos2::new(rect.left(),rect.top()-1.),egui::Align2::LEFT_BOTTOM,if row==0 {"y (kpc)"}else{"z (kpc)"},font.clone(),gray);
    let maximum=max_power(&m.values[row][col]);
    for i in 0..100 {let f=i as f32/100.;let bar=Rect::from_min_size(Pos2::new(rect.right()+9.,rect.top()+side*f),Vec2::new(10.,side/100.+1.));painter.rect_filled(bar,0.,palette(1.-f as f64));}
    for i in 0..=maximum as usize {
        let y=rect.bottom()-side*i as f32/maximum as f32;
        painter.text(Pos2::new(rect.right()+22.,y),egui::Align2::LEFT_CENTER,format!("10^{i}"),font.clone(),gray);
    }
    for (x,is_sun) in [(-8.2,true),(0.,false)] {
        if x>=-m.extent && x<=m.extent {
            let p=Pos2::new(rect.left()+((x+m.extent)/(2.*m.extent)) as f32*side,rect.center().y);
            let c=Color32::from_rgb(64,220,235);
            if is_sun {painter.circle_stroke(p,3.,egui::Stroke::new(1.,c));}else{
                painter.line_segment([p-Vec2::new(4.,0.),p+Vec2::new(4.,0.)],egui::Stroke::new(1.,c));
                painter.line_segment([p-Vec2::new(0.,4.),p+Vec2::new(0.,4.)],egui::Stroke::new(1.,c));
            }
        }
    }
    let hover=ui.interact(rect,ui.id().with((row,col)),Sense::hover());
    if let Some(pos)=hover.hover_pos() {
        let ix=(((pos.x-rect.left())/side*N as f32) as usize).min(N-1);
        let iy=N-1-(((pos.y-rect.top())/side*N as f32) as usize).min(N-1);let i=iy*N+ix;
        let unit=2.*m.extent/N as f64;
        hover.on_hover_ui(|ui| {
            ui.label(format!("x {:.2}, {} {:.2} kpc",-m.extent+(ix as f64+0.5)*unit,if row==0{"y"}else{"z"},-m.extent+(iy as f64+0.5)*unit));
            ui.label(format!("{} sample records; {:.1} N/k-expanded survey sources",m.values[row][0][i] as u64,m.values[row][1][i]));
        });
    }
}

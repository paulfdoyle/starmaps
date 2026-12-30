//! Named catalogues use one visible-volume radius; Galaxy keeps its own selection.
use super::App;
use eframe::egui::{self,Color32,Rect,Vec2};
use starmaps_app::galaxy_view;

impl App {
    pub fn view_scale(&self)->f64 {
        self.options.radius
    }
    pub fn orbit_target(&self)->[f64;3] {
        let galaxy=self.active=="galaxy-preview";
        let base=if galaxy {galaxy_view::target(self.options.galaxy_focus_sun)} else {[0.;3]};
        let pan=if galaxy {self.galaxy_pan} else {self.regular_pan};
        std::array::from_fn(|i|base[i]+pan[i])
    }
    pub fn pointer_motion(&mut self,ctx:&egui::Context,response:&egui::Response,size:[f64;2]) {
        if !response.hovered() {return;}
        let pan=response.dragged_by(egui::PointerButton::Secondary) || response.dragged_by(egui::PointerButton::Middle)
            || (response.dragged_by(egui::PointerButton::Primary) && ctx.input(|i|i.modifiers.shift));
        if response.dragged() {
            let d=ctx.input(|i|i.pointer.delta());
            if !self.options.sky && pan {
                let per_pixel=self.view_scale()/(size[0].min(size[1])*0.44);
                let offset=if self.active=="galaxy-preview" {&mut self.galaxy_pan} else {&mut self.regular_pan};
                for (i,v) in offset.iter_mut().enumerate() {
                    *v-=per_pixel*(self.camera.rows[0][i]*d.x as f64+self.camera.rows[1][i]*d.y as f64);
                }
            } else if self.options.sky&&!self.options.inertial_sky{
                let focal=size[0].max(size[1])/(2.*(self.fov.to_radians()/2.).tan());
                self.earth.turn((-d.x as f64/focal).to_degrees(),(d.y as f64/focal).to_degrees());
            } else {
                let focal=size[0].max(size[1])/(2.*(self.fov.to_radians()/2.).tan());
                self.camera.turn(d.x as f64/focal,-d.y as f64/focal);
            }
        }
        let wheel=ctx.input(|i|i.raw_scroll_delta.y);
        if wheel!=0. {
            if self.options.sky {self.fov=(self.fov*(-wheel as f64*0.002).exp()).clamp(20.,160.);}
            else if self.active=="galaxy-preview" {self.options.radius=galaxy_view::zoom(self.options.radius,wheel as f64);}
            else {
                self.options.radius=if self.sky_layers.galaxies || self.sky_layers.planets || self.sky_layers.tracers {(self.options.radius*(-wheel as f64*0.002).exp()).clamp(galaxy_view::MIN_VIEW_SCALE_PC,1e9)}else{galaxy_view::zoom(self.options.radius,wheel as f64)};
                self.dirty=true;
            }
        }
    }
    /// Three labelled-coordinate great circles, drawn as independent segments.
    /// Do not bridge invisible pieces across a near-plane gap during dolly.
    pub fn distance_guides(&self,painter:&egui::Painter,rect:Rect,size:[f64;2]) {
        if !self.show_guides {return;}
        let target=self.orbit_target();let scale=self.view_scale();
        for plane in 0..3 {
            let mut last:Option<[f64;2]>=None;
            for i in 0..=192 {
                let angle=i as f64/192.*std::f64::consts::TAU;let mut v=[0.;3];
                v[plane]=self.options.radius*angle.cos();v[(plane+1)%3]=self.options.radius*angle.sin();
                let xy=galaxy_view::project(&self.camera,v,target,size,scale);
                if let (Some(a),Some(b))=(last,xy) {
                    let near=self.camera.rotate(v)[2]<0.;
                    if near || i%2==0 {
                        painter.line_segment([rect.min+Vec2::new(a[0] as f32,a[1] as f32),rect.min+Vec2::new(b[0] as f32,b[1] as f32)],
                            egui::Stroke::new(if near {0.8}else{0.5},Color32::from_rgb(25,if near {100}else{51},if near {122}else{68})));
                    }
                }
                last=xy;
            }
        }
    }
}

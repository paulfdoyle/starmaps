//! Natural overview styling. Published positions and original image RGB are retained.
use super::*;
use starmaps_app::{extragalactic_model::Particle, extragalactic_structure::Data};
pub(super) const HOME_WIDTH_MPC:f64=0.24;
/// A camera-only composition: keep the Galactic plane oblique while avoiding
/// an edge-on view of both Clouds' registered photographic footprints.
pub(super) fn home_camera()->Camera {
    let mut camera=starmaps_app::extragalactic_milky_way::inspection_camera();
    camera.turn(0.5,-0.85);
    camera
}
pub(super) struct Cloud {
    pub key:u64,
    pub centre:[f64;3],
    pub radius:f64,
    pub points:Vec<Particle>,
    pub photo_sha256:String,
    pub credit:String,
}
impl Cloud {
    pub fn bytes(&self)->usize {self.points.capacity()*std::mem::size_of::<Particle>()+self.photo_sha256.capacity()+self.credit.capacity()}
}
/// Runs once on the spatial worker, never on a frame. Colour is sampled from
/// the verified source photo; each light retains an actual OGLE point position.
/// This is a photo-coloured tracer illustration, not calibrated galaxy flux.
pub(super) fn clouds(data:&Data)->Vec<Cloud> {
    let root=starmaps_app::repository().join("datasets/galaxy_atlas");
    [(17223,"LMC"),(3085,"SMC")].into_iter().filter_map(|(key,host)|{
        let (g,guide)=starmaps_app::extragalactic::load_single_guide(&root,key).ok()?;
        let centre=g.position();let radius=g.distance_mpc*(g.semi_major_arcmin/60.).to_radians().tan();
        if !radius.is_finite()||radius<=0. {return None;}
        let(a,d)=(g.ra_deg.to_radians(),g.dec_deg.to_radians());
        let east=[-a.sin(),a.cos(),0.];let north=[-d.sin()*a.cos(),-d.sin()*a.sin(),d.cos()];let line=g.direction();
        let half=(g.fov_deg.to_radians()*0.5).tan();
        let side=starmaps_app::extragalactic::THUMB_SIZE as usize;
        let mut points=vec![];
        for p in data.rows.iter().filter(|p|p.host==host&&p.source=="ogle-cepheids-2016"&&p.eligible) {
            let direction=p.xyz_mpc.map(|v|v/p.distance_mpc);
            let denominator=starmaps_core::dot(direction,line);
            if denominator<=0. {continue;}
            let u=(1.-starmaps_core::dot(direction,east)/denominator/half)*0.5;
            let v=(1.-starmaps_core::dot(direction,north)/denominator/half)*0.5;
            if !(0. ..1.).contains(&u)||!(0. ..1.).contains(&v){continue;}
            let pixel=((v*side as f64)as usize*side+(u*side as f64)as usize)*4;
            let rgba=&guide.preview_rgba[pixel..pixel+4];
            // The map's photo mask changes opacity, never original RGB or XYZ.
            let light=rgba[3]as f32/255.;
            if light<=0. {continue;}
            points.push(Particle{offset:std::array::from_fn(|k|(p.xyz_mpc[k]-centre[k])/radius),
                rgb:[rgba[0],rgba[1],rgba[2]],light,component:3});
        }
        if points.is_empty(){return None;}
        Some(Cloud{key,centre,radius,points,photo_sha256:guide.spec.source_image_sha256,credit:guide.spec.credit})
    }).collect()
}
/// Small soft light splats, with no coloured diagnostic symbols. Subpixel halo
/// is a display kernel; it never stretches positions or changes physical size.
fn lights(painter:&egui::Painter,rect:egui::Rect,points:&[Particle],centre:[f64;3],radius:f64,
    pixel_radius:f32,opacity:f32,boost:f64,project:&impl Fn([f64;3])->Option<[f64;2]>,slice:Option<&map::Slice>)->usize {
    let mut mesh=egui::Mesh::default();let mut drawn=0;
    let Some(anchor)=project(centre)else{return 0;};
    for p in points {
        let world=std::array::from_fn(|k|centre[k]+p.offset[k]*radius);
        if slice.is_some_and(|s|!s.contains(world)){continue;}
        let Some(xy)=project(world)else{continue;};let at=rect.min+Vec2::new((anchor[0]+(xy[0]-anchor[0])*boost)as f32,(anchor[1]+(xy[1]-anchor[1])*boost)as f32);
        if !rect.expand(pixel_radius).contains(at){continue;}
        let base=mesh.vertices.len()as u32;
        // Dense, small light samples follow the web renderer's appearance;
        // retain the source RGB and existing component luminosities.
        let exposure=if p.component==1 {0.20}else if p.component==0 {0.75}else{1.};
        let alpha=(p.light*opacity*exposure*255.).clamp(0.,255.)as u8;
        mesh.colored_vertex(at,Color32::from_rgba_unmultiplied(p.rgb[0],p.rgb[1],p.rgb[2],alpha));
        for j in 0..6 {let a=j as f32*std::f32::consts::TAU/6.;mesh.colored_vertex(at+Vec2::new(a.cos(),a.sin())*pixel_radius,Color32::TRANSPARENT);}
        for j in 0..6{mesh.add_triangle(base,base+1+j,base+1+(j+1)%6);}
        drawn+=1;
    }
    painter.add(egui::Shape::mesh(mesh));drawn
}
impl State {
    pub(super) fn image_boost(&self,diameter:f64)->f64 {
        starmaps_app::extragalactic_model::recognition_boost(diameter,self.evidence_settings.readable_images && !self.comparison.enabled)
    }
    pub(super) fn draw_natural_clouds(&mut self,painter:&egui::Painter,rect:egui::Rect,
        project:&impl Fn([f64;3])->Option<[f64;2]>) {
        self.natural_clouds_drawn=0;
        if !self.evidence_settings.scientific || !self.evidence_settings.photo_tracers || self.evidence_settings.universe || self.display==Display::Structure || self.view_width()>3. {return;}
        let slice=self.active_slice();
        for cloud in self.natural_clouds.iter() {
            let Some(p)=project(cloud.centre)else{continue;};
            let rim=std::array::from_fn(|k|cloud.centre[k]+self.camera.rows[0][k]*cloud.radius);
            let diameter=project(rim).map_or(0.,|q|2.*(q[0]-p[0]).hypot(q[1]-p[1]));
            if diameter<2. {continue;}
            let dot=(diameter.sqrt()*0.3).clamp(1.3,3.8)as f32;
            self.natural_clouds_drawn+=lights(painter,rect,&cloud.points,cloud.centre,cloud.radius,dot,0.9,1.,project,slice.as_ref());
        }
    }
    pub(super) fn draw_natural_milky_way(&mut self,painter:&egui::Painter,rect:egui::Rect,
        project:&impl Fn([f64;3])->Option<[f64;2]>) {
        self.home_drawn=0;
        self.home_light_points=0;
        if !self.evidence_settings.illustration||self.evidence_settings.universe
            ||(self.evidence_settings.scientific&&self.display==Display::Structure){return;}
        let centre=starmaps_app::extragalactic_milky_way::centre();let radius=starmaps_app::extragalactic_milky_way::RADIUS_MPC;
        let Some(p)=project(centre)else{return;};let rim=std::array::from_fn(|k|centre[k]+self.camera.rows[0][k]*radius);
        let diameter=project(rim).map_or(0.,|q|2.*(q[0]-p[0]).hypot(q[1]-p[1]));
        let boost=self.image_boost(diameter);let displayed=diameter*boost;
        let t=((displayed-1.)/4.).clamp(0.,1.)as f32;
        let visibility=t*t*(3.-2.*t);
        if visibility<=0. {return;}
        if self.comparison.enabled {
            let count=(2200.+displayed.max(1.).powf(1.35)*24.).min(self.home_points.len()as f64)as usize;
            let kernel=if displayed<100. {0.8}else{1.05};
            let points=&self.home_points[..count.min(self.home_points.len())];
            self.home_light_points=lights(painter,rect,points,centre,radius,kernel,0.9,1.,project,self.active_slice().as_ref());
            self.home_drawn=usize::from(!points.is_empty());
            return;
        }
        let Some(volume)=&self.home_volume else{return;};
        let to_local=|v:[f64;3]|starmaps_core::ICRS_TO_GALACTIC.map(|axis|starmaps_core::dot(axis,v));
        let r=radius*boost;
        let eye=to_local(std::array::from_fn(|k|(self.target[k]-centre[k]-self.camera.rows[2][k]*self.scale*3.)/r));
        let mut uniforms=Vec::with_capacity(32);
        for v in [eye,to_local(self.camera.rows[0]),to_local(self.camera.rows[1]),to_local(self.camera.rows[2])] {
            uniforms.extend(v.map(|v|v as f32));uniforms.push(0.);
        }
        uniforms.extend([rect.width(),rect.height(),visibility,0.]);
        let mut corners=Vec::new();let mut crossing=false;
        for x in [-1.,1.] {for y in [-1.,1.] {for z in [-1.,1.] {
            let local=[x*milky_volume::HALF[0],y*milky_volume::HALF[1],z*milky_volume::HALF[2]];
            let offset=starmaps_core::galactic_to_icrs(local);
            let world=std::array::from_fn(|k|centre[k]+offset[k]*r);
            if let Some(p)=project(world){corners.push(egui::pos2(p[0]as f32,p[1]as f32));}else{crossing=true;}
        }}}
        let bounds=if crossing{egui::Rect::from_min_size(egui::Pos2::ZERO,rect.size())}
            else{egui::Rect::from_points(&corners).intersect(egui::Rect::from_min_size(egui::Pos2::ZERO,rect.size()))};
        if !bounds.is_positive(){return;}
        uniforms.extend([bounds.left()/rect.width()*2.-1.,1.-bounds.bottom()/rect.height()*2.,
            bounds.right()/rect.width()*2.-1.,1.-bounds.top()/rect.height()*2.]);
        let slice=self.active_slice();
        if let Some(slice)=&slice {
            let n=std::array::from_fn::<_,3,_>(|k| {let mut a=[0.;3];a[k]=1.;starmaps_core::dot(starmaps_core::galactic_to_icrs(a),slice.normal)*radius});
            uniforms.extend(n.map(|v|v as f32));uniforms.push(starmaps_core::dot(std::array::from_fn(|k|centre[k]-slice.origin[k]),slice.normal)as f32);
        }else{uniforms.extend([0.;4]);}
        uniforms.extend([slice.as_ref().map_or(1e20,|s|s.half_width as f32),0.,0.,0.]);
        let format=painter.ctx().data(|d|d.get_temp::<wgpu::TextureFormat>(egui::Id::new("mw-volume-format"))).unwrap_or(wgpu::TextureFormat::Bgra8UnormSrgb);
        painter.add(egui_wgpu::Callback::new_paint_callback(rect,milky_volume::Draw{volume:volume.clone(),uniforms,format}));
        self.home_drawn=1;
    }
    pub(super) fn draw_image_scale(&self,painter:&egui::Painter,rect:egui::Rect) {
        if self.comparison.enabled || self.evidence_settings.universe || (self.evidence_settings.scientific&&self.display==Display::Structure){return;}
        let text=if self.evidence_settings.readable_images {
            "Galaxy portraits · small images enlarged ≤×8 · centres/distances unchanged"
        }else{"True physical galaxy sizes"};
        painter.text(rect.right_top()+Vec2::new(-12.,12.),egui::Align2::RIGHT_TOP,
            text,egui::FontId::proportional(12.),Color32::GRAY);
    }

    pub(super) fn draw_science_key(&self,painter:&egui::Painter,rect:egui::Rect) {
        if !self.evidence_settings.scientific||!self.legend||self.evidence_settings.universe{return;}
        let width=850_f32.min(rect.width()-24.);
        let panel=egui::Rect::from_min_size(egui::pos2(rect.right()-width-12.,rect.top()+82.),Vec2::new(width,82.));
        painter.rect_filled(panel,5.,Color32::from_black_alpha(220));
        painter.text(panel.min+Vec2::new(10.,7.),egui::Align2::LEFT_TOP,"SCIENTIFIC OVERLAY · distance methods and estimation",egui::FontId::proportional(11.),Color32::LIGHT_GRAY);
        let rows=[("Cyan: geometric tracers   Green: calibrated distances   Purple: optional RR Lyrae",Color32::from_rgb(130,210,185)),
            ("Galaxy centres: blue independent · green spectroscopic · orange photometric · grey unknown",Color32::LIGHT_GRAY),
            ("MW guide / photo-coloured tracers: illustrative. Error bars: formal only; shared systematics remain.",Color32::from_rgb(201,187,155))];
        for(i,(text,colour))in rows.into_iter().enumerate(){painter.text(panel.min+Vec2::new(10.,25.+i as f32*17.),egui::Align2::LEFT_TOP,text,egui::FontId::proportional(10.),colour);}
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn selection_does_not_instantly_shrink_the_photographic_layer() {
        let mut state=State::default();state.comparison.enabled=false;state.plot_rect=[0.,0.,1200.,800.];state.scale=1.;
        let before=state.image_boost(16.);assert!(before>5. && before<8.);
        state.selected=Some(123);assert_eq!(state.image_boost(16.),before);
        state.scale=0.01;assert!(state.image_boost(800.)<1.000001);
    }
    #[test]
    fn natural_cloud_lights_retain_native_tracer_positions_and_source_colours() {
        let data=starmaps_app::extragalactic_structure::load(&starmaps_app::repository().join("datasets/galaxy-structure-evidence/processed/v1")).unwrap();
        let clouds=clouds(&data);assert_eq!(clouds.len(),2);
        assert!(clouds.iter().map(|c|c.points.len()).sum::<usize>()<9000);
        for c in clouds {
            assert!(c.points.len()>1000);assert!(!c.photo_sha256.is_empty());
            let distance=c.centre.iter().map(|v|v*v).sum::<f64>().sqrt();
            assert!(starmaps_core::dot(home_camera().rows[2],c.centre.map(|v|v/distance)).abs()>0.4,
                "Home must not start with the source-photo footprint effectively edge-on");
            let host=if c.key==17223{"LMC"}else{"SMC"};
            let positions=data.rows.iter().filter(|p|p.host==host&&p.source=="ogle-cepheids-2016"&&p.eligible).map(|p|p.xyz_mpc).collect::<Vec<_>>();
            for p in c.points.iter().step_by(101){let world=std::array::from_fn::<_,3,_>(|k|c.centre[k]+p.offset[k]*c.radius);
                assert!(positions.iter().any(|q|(0..3).all(|k|(q[k]-world[k]).abs()<1e-12)));}
        }
    }
}

//! Bounded rendering of unchanged distance tracers and a separate horizon reference.
use super::*;
use starmaps_app::extragalactic_structure::{self as evidence, Method};
#[derive(Clone, Debug)]
pub(super) struct Settings {
    pub mask:u8,
    pub scientific:bool,
    pub readable_images:bool,
    pub photo_tracers:bool,
    pub illustration:bool,
    pub errors:bool,
    pub universe:bool,
}
impl Default for Settings {
    fn default()->Self {Self{mask:7,scientific:false,readable_images:true,photo_tracers:false,illustration:true,errors:true,universe:false}}
}
pub(super) fn admitted(p:&evidence::Point,mask:u8)->bool {
    p.eligible && mask & match (p.host.as_str(),p.method,p.source.as_str()) {
        ("MW",Method::Geometric,_)=>1,
        ("MW",Method::StandardCandle,_)=>2,
        (_,_,"ogle-rrlyrae-2017")=>8,
        _=>4,
    } != 0
}
impl State {
    pub(super) fn evidence_description(&self,ui:&mut egui::Ui,host:&str) {
        ui.strong("Internal structure evidence");
        if let Some(data)=&self.structure_data {
            let geometric=data.rows.iter().filter(|p|p.host==host&&admitted(p,self.evidence_settings.mask)&&p.method==Method::Geometric).count();
            let candles=data.rows.iter().filter(|p|p.host==host&&admitted(p,self.evidence_settings.mask)&&p.method==Method::StandardCandle).count();
            ui.label(format!("{geometric} geometric-distance entries · {candles} calibrated stellar-distance entries enabled"));
            ui.small("Actual catalogue point estimates; no random depth, fitted solid shape or filled gaps. Scatter includes distance errors and systematic calibration; this is a selected tracer population, not the whole galaxy.");
            if host!="MW" {
                ui.hyperlink_to("OGLE Cepheid distances · 2016", "https://ogle.astrouw.edu.pl/cont/4_main/str/3_dim_str/");
                ui.small("Cepheids trace younger populations. RR Lyrae trace older populations; crowding/blending can create false central structure and are why that layer is optional.");
                ui.hyperlink_to("OGLE RR Lyrae distances · 2017", "https://ogle.astrouw.edu.pl/cont/4_main/str/3_dim_rrl/");
                ui.small("Native distance zero points are retained; tracer centres can differ from the photo's adopted catalogue distance. No recentering is applied.");
                ui.small("Gaia host-membership/prior depth realisations remain in their diagnostic view; they are not used as independent 3D evidence here.");
            } else {
                ui.hyperlink_to("Radio parallaxes · Reid 2019", "https://arxiv.org/abs/1910.03357");
                ui.hyperlink_to("MW Cepheid distances · Skowron 2025", "https://doi.org/10.3847/1538-4365/adc3f3");
                ui.small("Radio publications overlap; entries are not a deduplicated star count. Complete Gaia views and their distance/selection diagnostics remain under Views.");
            }
        } else {ui.small(if self.structure_pending{"Loading verified distance tracers…"}else{&self.structure_error});}
        ui.separator();
    }
    pub(super) fn draw_evidence(&mut self,painter:&egui::Painter,rect:egui::Rect,
        project:&impl Fn([f64;3])->Option<[f64;2]>) {
        self.tracers_drawn=0;
        if !self.evidence_settings.scientific || self.evidence_settings.universe || self.display==Display::Structure || self.view_width()>3. {return;}
        let Some(data)=&self.structure_data else {return;};
        let slice=self.active_slice();
        let mut mesh=egui::Mesh::default();let mut errors=0;
        // Stable identity thinning only when necessary; no copied points or density expansion.
        let enabled=data.rows.iter().filter(|p|admitted(p,self.evidence_settings.mask)).count();
        let stride=enabled.div_ceil(12_000).max(1);
        for p in data.rows.iter().filter(|p|admitted(p,self.evidence_settings.mask)).step_by(stride) {
            if slice.as_ref().is_some_and(|s|!s.contains(p.xyz_mpc)){continue;}
            let Some(xy)=project(p.xyz_mpc)else{continue;};
            let at=rect.min+Vec2::new(xy[0]as f32,xy[1]as f32);
            if !rect.contains(at){continue;}
            let colour=if p.method==Method::Geometric{Color32::from_rgb(90,220,245)}
                else if p.source=="ogle-rrlyrae-2017"{Color32::from_rgb(185,151,240)}else{Color32::from_rgb(130,220,153)};
            let size=if p.method==Method::Geometric{2.1}else{1.15};
            let base=mesh.vertices.len()as u32;
            for offset in [Vec2::new(-size,0.),Vec2::new(0.,-size),Vec2::new(size,0.),Vec2::new(0.,size)]{mesh.colored_vertex(at+offset,colour);}
            mesh.add_triangle(base,base+1,base+2);mesh.add_triangle(base,base+2,base+3);
            self.tracers_drawn+=1;
            if self.evidence_settings.errors && errors<128 {
                let a=p.xyz_mpc.map(|v|v*(1.-p.error_mpc/p.distance_mpc));
                let b=p.xyz_mpc.map(|v|v*(1.+p.error_mpc/p.distance_mpc));
                if let(Some(a),Some(b))=(project(a),project(b)){
                    painter.line_segment([rect.min+Vec2::new(a[0]as f32,a[1]as f32),rect.min+Vec2::new(b[0]as f32,b[1]as f32)],(0.6,colour.gamma_multiply(0.4)));errors+=1;
                }
            }
        }
        painter.add(egui::Shape::mesh(mesh));
    }
    pub(super) fn draw_universe(&self,painter:&egui::Painter,rect:egui::Rect,
        project:&impl Fn([f64;3])->Option<[f64;2]>) {
        if !self.evidence_settings.universe{return;}
        let radius=evidence::OBSERVABLE_RADIUS_MPC;
        for axis in 0..3 {
            let mut last=None;
            for i in 0..=192 {
                let a=std::f64::consts::TAU*i as f64/192.;let mut v=[0.;3];
                v[(axis+1)%3]=radius*a.cos();v[(axis+2)%3]=radius*a.sin();
                let p=project(v).map(|p|rect.min+Vec2::new(p[0]as f32,p[1]as f32));
                if let(Some(a),Some(b))=(last,p){painter.line_segment([a,b],(0.8,Color32::from_rgb(66,108,136)));}last=p;
            }
        }
        if let Some(p)=project([0.;3]){let at=rect.min+Vec2::new(p[0]as f32,p[1]as f32);painter.circle_filled(at,3.,Color32::GOLD);painter.text(at+Vec2::new(9.,9.),egui::Align2::LEFT_TOP,"Earth observer",egui::FontId::proportional(13.),Color32::GOLD);}
        let text="Observable universe · scale reference\nApprox. radius 46.5 billion light-years · diameter 93 billion light-years\nPresent-day comoving particle horizon; cosmology dependent. Not a physical wall.\nCatalogue positions hidden here: native distances have mixed conventions, not a common comoving reconstruction.\nUse Full catalogue or Back to return to the data.";
        painter.text(rect.left_top()+Vec2::splat(18.),egui::Align2::LEFT_TOP,text,egui::FontId::proportional(13.),Color32::LIGHT_GRAY);
    }
    pub(super) fn evidence_audit(&self)->serde_json::Value {
        serde_json::json!({"loaded":self.structure_data.is_some(),"scientific_overlay":self.evidence_settings.scientific,
            "natural_clouds_drawn":self.natural_clouds_drawn,"natural_clouds_loaded":self.natural_clouds.len(),"diagnostic_cloud_keys":self.natural_clouds.iter().map(|c|c.key).collect::<Vec<_>>(),
            "photo_coloured_tracer_overlay":self.evidence_settings.photo_tracers,"natural_cloud_colour":"optional diagnostic only; not a whole-galaxy appearance or size model","pending":self.structure_pending,"error":self.structure_error,
            "source_counts":self.structure_data.as_ref().map(|d|&d.counts),"enabled_mask":self.evidence_settings.mask,
            "drawn":self.tracers_drawn,"point_budget":12000,"new_synthetic_depth":false,"illustrative_mw":self.evidence_settings.illustration,
            "universe_reference":self.evidence_settings.universe,"observer_icrs_mpc":[0.,0.,0.],"horizon_radius_mpc":evidence::OBSERVABLE_RADIUS_MPC,
            "horizon_radius_gly":evidence::OBSERVABLE_RADIUS_GLY,"horizon_diameter_gly":2.*evidence::OBSERVABLE_RADIUS_GLY,
            "horizon_convention":"approximate present-day comoving particle horizon; scale reference only; catalogue positions hidden"})
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn overview_starts_natural_without_disabling_scientific_data() {
        let settings=Settings::default();
        assert!(!settings.scientific);
        assert!(!settings.photo_tracers,"Selected stellar populations must not replace the default galaxy appearance");
        assert_eq!(settings.mask,7);
        assert!(settings.illustration&&settings.errors);
    }
    #[test]
    fn independent_tracers_and_optional_prior_sensitive_population_are_distinct() {
        let mut p=evidence::Point{id:"test".into(),host:"LMC".into(),source:"ogle-rrlyrae-2017".into(),
            method:Method::StandardCandle,ra_deg:0.,dec_deg:0.,distance_mpc:0.05,error_mpc:0.001,
            xyz_mpc:[0.05,0.,0.],eligible:true};
        assert!(!admitted(&p,Settings::default().mask));assert!(admitted(&p,8));
        p.eligible=false;assert!(!admitted(&p,15));
        p.eligible=true;p.host="MW".into();p.source="reid2019".into();p.method=Method::Geometric;
        assert!(admitted(&p,1));assert!(!admitted(&p,2));
    }
}

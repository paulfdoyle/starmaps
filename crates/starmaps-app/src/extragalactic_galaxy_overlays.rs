//! Bounded reference geometry and labels; no catalogue I/O or coordinate edits.
use super::*;
use starmaps_app::extragalactic_milky_way as milky_way;
pub(super) fn clip_near(camera:&Camera,target:[f64;3],scale:f64,mut a:[f64;3],mut b:[f64;3])->Option<([f64;3],[f64;3])>{
    let depth=|p:[f64;3]|3.*scale+(0..3).map(|k|(p[k]-target[k])*camera.rows[2][k]).sum::<f64>();
    let (da,db)=(depth(a),depth(b));let near=0.011*scale;
    if da<near&&db<near{return None;}
    if da<near{let t=(near-da)/(db-da);a=std::array::from_fn(|k|a[k]+t*(b[k]-a[k]));}
    else if db<near{let t=(near-db)/(da-db);b=std::array::from_fn(|k|b[k]+t*(a[k]-b[k]));}
    Some((a,b))
}
impl State {
    fn selection_record_for_overlay(&self)->Option<&Record> {
        let id=self.selected?;
        self.selected_record.as_ref().filter(|r|r.id==id).or_else(||self.scene.as_ref()
            .and_then(|s|s.items.iter().filter_map(|i|i.record.as_ref()).find(|r|r.id==id)))
    }
    fn selection_anchor(&self,rect:egui::Rect,project:&impl Fn([f64;3])->Option<[f64;2]>)->Option<(egui::Pos2,f32,bool)> {
        let record=self.selection_record_for_overlay()?;
        let screen=project(record.xyz).map(|p|rect.min+Vec2::new(p[0]as f32,p[1]as f32));
        if let Some(at)=screen.filter(|p|rect.shrink(16.).contains(*p)) {
            let rim=std::array::from_fn(|k|record.xyz[k]+self.camera.rows[0][k]*record.radius);
            let radius=project(rim).map_or(8.,|p|(p[0]as f32+rect.left()-at.x).abs());
            return Some((at,radius,false));
        }
        let q=self.camera.rotate(std::array::from_fn(|k|record.xyz[k]-self.target[k]));
        let mut direction=Vec2::new(q[0]as f32,q[1]as f32).normalized();
        if !direction.is_finite() || direction.length_sq()<0.1 {direction=Vec2::new(0.,-1.);}
        let safe=egui::Rect::from_min_max(rect.min+Vec2::new(30.,65.),rect.max-Vec2::new(30.,35.));
        let half=safe.size()*0.5;
        let length=(half.x/direction.x.abs().max(0.001)).min(half.y/direction.y.abs().max(0.001));
        Some((safe.center()+direction*length,8.,true))
    }
    pub(super) fn draw_selection_highlight(&mut self,painter:&egui::Painter,rect:egui::Rect,project:&impl Fn([f64;3])->Option<[f64;2]>) {
        self.selection_check=None;
        if self.evidence_settings.universe {return;}
        let Some((at,radius,offscreen))=self.selection_anchor(rect,project) else{return;};
        // Brackets are a UI selection cue, never a new astronomical extent.
        let radius=(radius+7.).clamp(10.,rect.width().min(rect.height())*0.42);
        let length=(radius*0.24).clamp(5.,14.);
        let colour=annotations::SELECTED_COLOUR;
        if offscreen {
            let direction=(at-rect.center()).normalized();
            painter.arrow(at-direction*16.,direction*12.,(1.6,colour));
        }else{
            for x in [-1.,1.] {for y in [-1.,1.] {
                let corner=at+Vec2::new(x*radius,y*radius);
                painter.line_segment([corner,corner-Vec2::new(x*length,0.)],(1.2,colour));
                painter.line_segment([corner,corner-Vec2::new(0.,y*length)],(1.2,colour));
            }}
            painter.circle_stroke(at,3.,(0.9,colour.gamma_multiply(0.85)));
        }
        let record=self.selection_record_for_overlay().unwrap();
        self.selection_check=Some(serde_json::json!({"id":record.id,"centre":record.xyz,"logical_anchor":[at.x,at.y],"radius_pixels":radius,"offscreen":offscreen,"during_flight":self.flight.is_some()}));
    }
    pub(super) fn draw_home(
        &mut self,
        painter: &egui::Painter,
        rect: egui::Rect,
        project: &impl Fn([f64; 3]) -> Option<[f64; 2]>,
    ) {
        self.draw_natural_milky_way(painter,rect,project);
    }
    /// Visible, source-qualified named landmarks also remain pickable while a
    /// spatial query is refining. No missing radial placement is invented.
    pub(super) fn draw_labels(
        &mut self,
        painter: &egui::Painter,
        rect: egui::Rect,
        project: &impl Fn([f64; 3]) -> Option<[f64; 2]>,
        labels: &mut annotations::Layout,
    ) -> Vec<(egui::Pos2, Option<Named>)> {
        self.labelled_objects.clear();
        self.label_hits.clear();
        let mut selected_name_added=false;
        if let Some((at,radius,false))=self.selection_anchor(rect,project) {
            labels.reserve(egui::Rect::from_center_size(at,Vec2::splat(radius.clamp(3.,rect.height()*0.35)*2.)));
        }
        let mut hits = vec![];
        let mut occupied = vec![];
        let slice = self.active_slice();
        let visible = |v: [f64; 3]| slice.as_ref().is_none_or(|s| s.contains(v));
        let home = milky_way::centre();
        if visible(home) {
            if let Some(p) = project(home) {
                let at = rect.min + Vec2::new(p[0] as f32, p[1] as f32);
                if rect.contains(at) {
                    painter.circle_stroke(at, 4., (1., if self.evidence_settings.scientific {Color32::GOLD}else{Color32::from_rgb(205,201,187)}));
                    let selected_home=self.selected.is_some() && self.focus_key==Some(0);
                    if self.labels || selected_home {
                        let rim=std::array::from_fn(|k|home[k]+self.camera.rows[0][k]*milky_way::RADIUS_MPC);
                        let clearance=project(rim).map_or(28.,|q|{let radius=(q[0]-p[0]).abs();(radius*self.image_boost(radius*2.))as f32})
                            .clamp(22.,rect.height()*0.35)+10.;
                        labels.reserve(egui::Rect::from_center_size(at,Vec2::splat((clearance-10.).max(4.)*2.)));
                        if selected_home {
                            labels.selected_name(painter,"Milky Way",at,clearance,Vec2::new(-28.,-clearance),annotations::Kind::Galaxy(None));
                            selected_name_added=true;
                        }else {labels.name(painter,"Milky Way",if self.evidence_settings.scientific {Color32::GOLD}else{Color32::from_rgb(205,201,187)},
                            at,clearance,Vec2::new(-28.,-clearance),1,annotations::Kind::Galaxy(None));}
                    }
                    occupied.push(at);
                    hits.push((at, None));
                }
            }
        }
        let mut named = self
            .named
            .iter()
            .filter(|n|self.comparison_allows(Some(n.pgc)))
            .filter(|n|self.evidence_settings.scientific || self.focus_label!="Milky Way neighbourhood" || self.view_width()>1. || matches!(n.pgc,17223|3085))
            .filter_map(|n| {
                let v = n
                    .variants
                    .iter()
                    .find(|v| v.masks & (1 << (self.mask & 7)) != 0)?;
                if !visible(v.xyz) {
                    return None;
                }
                let p = project(v.xyz)?;
                let at = rect.min + Vec2::new(p[0] as f32, p[1] as f32);
                if !rect.contains(at) {
                    return None;
                }
                let selected = self.selected == Some(v.id);
                let priority = selected || [17223, 3085, 2557, 5818].contains(&n.pgc);
                Some((!selected, !priority, starmaps_core::dot(v.xyz,v.xyz), at, n))
            })
            .collect::<Vec<_>>();
        named.sort_by(|a,b|a.0.cmp(&b.0).then(a.1.cmp(&b.1)).then_with(||a.2.total_cmp(&b.2)));
        for (not_selected, ordinary, _, at, n) in named {
            if occupied.len() >= 24 {
                break;
            }
            hits.push((at, Some(n.clone())));
            occupied.push(at);
            let selected=!not_selected || (self.selected.is_some() && self.focus_key==Some(n.pgc));
            if self.labels || selected {
                let label = if n.pgc == 17223 {
                    "Large Magellanic Cloud"
                } else if n.pgc == 3085 {
                    "Small Magellanic Cloud"
                } else {
                    &n.label
                };
                let offset=if self.comparison.enabled {
                    match n.pgc {17223=>Vec2::new(-200.,52.),3085=>Vec2::new(-180.,88.),_=>Vec2::new(18.,-20.)}
                }else if matches!(n.pgc,17223|3085){Vec2::new(38.,0.)}else{Vec2::new(9.,-12.)};
                let clearance=self.scene.as_ref().and_then(|s|s.resolved.iter().find(|r|r.shape.as_ref().is_some_and(|shape|shape.pgc==n.pgc)))
                    .and_then(|r|{let rim=std::array::from_fn(|k|r.record.xyz[k]+self.camera.rows[0][k]*r.radius);let centre=project(r.record.xyz)?;let edge=project(rim)?;Some(((edge[0]-centre[0]).abs() as f32).clamp(3.,rect.height()*0.35))}).unwrap_or(4.);
                // A tiny open diamond identifies a location, not the physical
                // extent. The photograph-coloured galaxy keeps its native size.
                let nearby=n.variants.iter().any(|v|starmaps_core::dot(v.xyz,v.xyz)<=25.);
                if self.comparison.enabled && nearby && clearance<5. {
                    let corners=[Vec2::new(0.,-4.),Vec2::new(4.,0.),Vec2::new(0.,4.),Vec2::new(-4.,0.)];
                    for i in 0..4 {painter.line_segment([at+corners[i],at+corners[(i+1)%4]],(0.65,Color32::from_rgba_unmultiplied(121,167,184,155)));}
                }
                labels.reserve(egui::Rect::from_center_size(at,Vec2::splat(clearance*2.)));
                if selected {
                    labels.selected_name(painter,label,at,clearance,offset,annotations::Kind::Galaxy(Some(n.clone())));
                    selected_name_added=true;
                }else{labels.name(painter,label,if ordinary{Color32::from_rgb(155,177,192)}else if self.evidence_settings.scientific{Color32::LIGHT_BLUE}else{Color32::from_rgb(205,215,223)},
                    at,clearance,offset,if ordinary{10}else{2},annotations::Kind::Galaxy(Some(n.clone())));}
            }
        }
        if !selected_name_added {
            if let Some((at,radius,offscreen))=self.selection_anchor(rect,project) {
                let kind=if self.focus_key==Some(0) {annotations::Kind::Galaxy(None)}else{self.named.iter().find(|n|Some(n.pgc)==self.focus_key).cloned().map_or(annotations::Kind::Context,|n|annotations::Kind::Galaxy(Some(n)))};
                labels.selected_name(painter,&self.focus_label,at,radius.clamp(4.,rect.height()*0.35),
                    if offscreen{Vec2::new(-120.,-15.)}else{Vec2::new(18.,-20.)},kind);
            }
        }
        if self.labels && !self.quiet_comparison() && self.view_width() > 10. {
            for region in map::REGIONS {
                if !visible(region.target()) {
                    continue;
                }
                if let Some(p) = project(region.target()) {
                    let at = rect.min + Vec2::new(p[0] as f32, p[1] as f32);
                    if rect.contains(at) && occupied.iter().all(|q| q.distance(at) > 100.) {
                        labels.name(painter,region.label,Color32::from_rgb(149,173,169),at,0.,Vec2::new(0.,18.),35,annotations::Kind::Context);
                        occupied.push(at);
                    }
                }
            }
        }
        // A persistent location cue even when Home is behind/off the screen.
        if !hits.iter().any(|(_, n)| n.is_none()) {
            let q = self
                .camera
                .rotate(std::array::from_fn(|k| home[k] - self.target[k]));
            let direction = Vec2::new(q[0] as f32, q[1] as f32).normalized();
            let direction = if direction.is_finite() {
                direction
            } else {
                Vec2::new(0., 1.)
            };
            let centre = rect.right_top() + Vec2::new(-115., 32.);
            labels.reserve(egui::Rect::from_center_size(centre+Vec2::new(0.,15.),Vec2::new(220.,65.)));
            painter.arrow(centre, direction * 22., (1.5, if self.evidence_settings.scientific {Color32::GOLD}else{Color32::from_rgb(205,201,187)}));
            painter.text(
                centre + Vec2::new(0., 25.),
                egui::Align2::CENTER_TOP,
                "Milky Way Home",
                egui::FontId::proportional(11.),
                if self.evidence_settings.scientific {Color32::GOLD}else{Color32::from_rgb(205,201,187)},
            );
        }
        painter.text(
            rect.left_top() + Vec2::splat(12.),
            egui::Align2::LEFT_TOP,
            if self.comparison.enabled && self.focus_key.is_none() && self.selected.is_none() {"Orbiting Milky Way"} else {&self.focus_label},
            egui::FontId::proportional(16.),
            if self.selected.is_some(){annotations::SELECTED_COLOUR}else{Color32::from_rgb(204, 218, 229)},
        );
        if !self.evidence_settings.scientific && !self.comparison.enabled {
            painter.text(rect.left_top()+Vec2::new(12.,34.),egui::Align2::LEFT_TOP,
                if self.view_width()<1. {"Milky Way: estimated 3D light model · other galaxies: source photographs / constrained models"}
                else {"Native catalogue distances · survey coverage is incomplete"},egui::FontId::proportional(10.),Color32::from_rgb(115,119,124));
        } else if let Some(model)=self.focus_key.filter(|_|self.evidence_settings.scientific).and_then(starmaps_app::extragalactic_structure::disc) {
            painter.text(rect.left_top()+Vec2::new(12.,34.),egui::Align2::LEFT_TOP,
                format!("INFERRED 3D · {}: orientation constrained; thickness modelled · source photo in sidebar",model.name),
                egui::FontId::proportional(11.),Color32::from_rgb(235,190,115));
        } else if self.evidence_settings.scientific && matches!(self.focus_key,Some(17223|3085)) && self.structure_data.is_some() {
            painter.text(rect.left_top()+Vec2::new(12.,34.),egui::Align2::LEFT_TOP,
                "3D STELLAR TRACERS · calibrated distances with errors · incomplete selected population",
                egui::FontId::proportional(11.),Color32::from_rgb(130,220,153));
        } else if self.evidence_settings.scientific && self.home_drawn > 0 {
            painter.text(
                rect.left_top() + Vec2::new(12., 34.),
                egui::Align2::LEFT_TOP,
                "Milky Way: illustrative guide + separate distance tracers · galaxy geometry labelled by evidence",
                egui::FontId::proportional(11.),
                Color32::GRAY,
            );
        }
        hits
    }
}

#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn grid_lines_crossing_the_camera_near_plane_are_clipped_not_dropped(){
        let c=Camera{rows:[[1.,0.,0.],[0.,1.,0.],[0.,0.,1.]]};
        let (a,b)=clip_near(&c,[0.;3],1.,[-1.,0.,-4.],[1.,0.,0.]).unwrap();
        assert!((a[2]+2.989).abs()<1e-12);assert_eq!(b,[1.,0.,0.]);
        assert!(clip_near(&c,[0.;3],1.,[-1.,0.,-4.],[1.,0.,-4.]).is_none());
        let p=starmaps_app::extragalactic_camera::Pose{camera:c,target:[0.;3],scale:1.,perspective:1.};
        assert!(p.project(a,[1400.,900.]).is_some());assert!(p.project(b,[1400.,900.]).is_some());
    }
    #[test]
    fn selected_galaxy_stays_highlighted_in_flight_without_names_or_scene_metadata(){
        let mut s=State::default();
        s.labels=false;
        s.selected=Some(42);
        s.focus_key=Some(1234);
        s.focus_label="Selected galaxy".into();
        s.selected_record=Some(Record{xyz:s.target,radius:0.02,id:42,locator:0,masks:0,source:0,method:0,nearest:false,members:0});
        s.animate(s.pose());
        let rect=egui::Rect::from_min_size(egui::Pos2::ZERO,Vec2::new(1200.,800.));
        let pose=s.pose();
        let project=|p|pose.project(p,[1200.,800.]);
        let ctx=egui::Context::default();
        let _=ctx.run(Default::default(),|ctx|{
            let painter=ctx.layer_painter(egui::LayerId::background());
            let mut labels=annotations::Layout::new(rect);
            s.draw_selection_highlight(&painter,rect,&project);
            s.draw_labels(&painter,rect,&project,&mut labels);
            let placed=labels.paint(&painter,&mut s.annotation_memory);
            assert!(s.selection_check.as_ref().unwrap()["during_flight"].as_bool().unwrap());
            assert!(placed.iter().any(|p|p.selected && p.text=="Selected galaxy"));
            s.selected=None;
            s.draw_selection_highlight(&painter,rect,&project);
            assert!(s.selection_check.is_none(),"Returning to an unselected overview must clear the highlight");
        });
    }
}
